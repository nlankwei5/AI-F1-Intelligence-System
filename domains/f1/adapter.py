"""
FastF1 adapter: turns a historical race into the message stream the engine
expects.

  step 0          init: drivers, team, circuit outline, lap count
  per lap L       telemetry chunks for the team's two cars, spread across the lap
                  then the lap step: every car's lap L timing, track status,
                  race control messages, weather
  last lap        carries final=True and the official classification

Timing data (not throttle traces) is what strategy runs on, so the step message
carries the whole field. Car telemetry is the secondary, high-volume
'engineering' channel.
"""

from __future__ import annotations

import logging
import math

import numpy as np
import pandas as pd
from django.conf import settings

from engine.packs import Message

log = logging.getLogger(__name__)

TELEMETRY_STRIDE = 6      # keep every Nth car-data sample (~2-3 Hz)
TELEMETRY_CHUNKS = 6      # chunks per lap per car


class RaceDataUnavailable(RuntimeError):
    """FastF1 could not get this race's timing data."""


NEEDS_LOGIN = (
    "F1's timing archive didn't return data for this race. Formula 1 now requires an "
    "F1 TV account to download timing data: set F1_USERNAME and F1_PASSWORD (see the README), "
    "or pick a race marked 'downloaded'."
)

_configured = False


def _fastf1():
    global _configured
    import fastf1

    if not _configured:
        fastf1.Cache.configure(cache_dir=settings.FASTF1_CACHE_DIR)
        _configured = True
    return fastf1


def f1_login_configured() -> bool:
    import os

    return bool(os.environ.get("F1_USERNAME") and os.environ.get("F1_PASSWORD"))


def _sec(value):
    if value is None or pd.isna(value):
        return None
    return round(value.total_seconds(), 3)


def _num(value, cast=float):
    if value is None or pd.isna(value):
        return None
    return cast(value)


def load_session(year, round_or_name):
    fastf1 = _fastf1()
    session = fastf1.get_session(int(year), round_or_name, "R")
    session.load(laps=True, telemetry=True, weather=True, messages=True)
    # FastF1 logs failed downloads as warnings and carries on, so check the timing data arrived.
    try:
        laps = session.laps
    except Exception:
        laps = None
    if laps is None or laps.empty or laps["LapTime"].notna().sum() == 0:
        reason = "" if f1_login_configured() else " " + NEEDS_LOGIN
        raise RaceDataUnavailable(f"No timing data for {year} round {round_or_name}.{reason}")
    return session


def _rotate(xy, angle_deg):
    a = math.radians(angle_deg)
    rot = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    return xy @ rot.T


def circuit_outline(session):
    try:
        lap = session.laps.pick_fastest()
        pos = lap.get_pos_data()
        xy = pos[["X", "Y"]].to_numpy(dtype=float)
        try:
            rotation = float(session.get_circuit_info().rotation)
        except Exception:
            rotation = 0.0
        xy = _rotate(xy, rotation)[:: max(1, len(xy) // 400)]
        return [[round(float(x), 1), round(float(y), 1)] for x, y in xy], rotation
    except Exception as exc:
        log.warning("No circuit outline: %s", exc)
        return [], 0.0


def stream(session_obj):
    """Generator of Messages for an engine Session (config: year, round, team)."""
    cfg = session_obj.config
    year, rnd, team = cfg["year"], cfg["round"], cfg["team"]
    session = load_session(year, rnd)
    laps = session.laps
    results = session.results
    team_rows = results[results["TeamName"] == team]
    if team_rows.empty:
        raise ValueError(f"{team} did not race in {year} round {rnd}")
    team_drivers = list(team_rows["Abbreviation"])
    color = team_rows.iloc[0].get("TeamColor") or "888888"

    drivers = []
    for _, r in results.iterrows():
        drivers.append({
            "abbr": r["Abbreviation"], "number": str(r["DriverNumber"]), "name": r.get("FullName") or r["Abbreviation"],
            "team": r["TeamName"], "color": f"#{r.get('TeamColor') or '888888'}",
            "grid": _num(r.get("GridPosition"), int),
        })

    outline, rotation = circuit_outline(session)
    total_laps = int(session.total_laps or laps["LapNumber"].max())
    yield Message("step", {
        "type": "init", "step": 0, "year": int(year), "round": int(session.event["RoundNumber"]),
        "event_name": session.event["EventName"], "country": session.event.get("Country", ""),
        "circuit": session.event.get("Location", ""), "total_laps": total_laps,
        "team": team, "team_color": f"#{color}", "team_drivers": team_drivers, "drivers": drivers,
        "circuit_outline": outline, "compounds": sorted(set(laps["Compound"].dropna().astype(str))),
    })

    weather = session.weather_data
    rcm = session.race_control_messages
    max_lap = int(laps["LapNumber"].max())

    for lap_no in range(1, max_lap + 1):
        lap_rows = laps[laps["LapNumber"] == lap_no]
        if lap_rows.empty:
            continue
        rows, durations = [], []
        for _, lap in lap_rows.iterrows():
            lt = _sec(lap["LapTime"])
            t = _sec(lap["Time"])
            if lt is None and pd.isna(lap["Position"]):
                t = None  # lap never completed (crash/retirement): FastF1 fills in a partial end time
            if lt is None and t is not None and not pd.isna(lap["LapStartTime"]):
                lt = round(t - _sec(lap["LapStartTime"]), 3)
            if lt:
                durations.append(lt)
            rows.append({
                "d": lap["Driver"], "lt": lt, "t": t,
                "cmp": str(lap["Compound"]) if not pd.isna(lap["Compound"]) else None,
                "age": _num(lap["TyreLife"]), "stint": _num(lap["Stint"], int),
                "pin": not pd.isna(lap["PitInTime"]), "pout": not pd.isna(lap["PitOutTime"]),
                "pos": _num(lap["Position"], int), "ts": str(lap["TrackStatus"] or "1"),
                "acc": bool(lap["IsAccurate"]),
            })
        duration = float(np.clip(np.median(durations) if durations else 90.0, 60, 200))

        leader = lap_rows.sort_values("Time").iloc[0]
        lap_end = leader["Time"]
        track_status = "".join(sorted(set("".join(str(s) for s in lap_rows["TrackStatus"].dropna()))))
        w = {}
        if weather is not None and not weather.empty and not pd.isna(lap_end):
            sample = weather[weather["Time"] <= lap_end].tail(1)
            if not sample.empty:
                s = sample.iloc[0]
                w = {"air": _num(s["AirTemp"]), "track": _num(s["TrackTemp"]), "humidity": _num(s["Humidity"]),
                     "rain": bool(s["Rainfall"]), "wind": _num(s["WindSpeed"])}
        messages = []
        if rcm is not None and not rcm.empty and "Lap" in rcm:
            for _, m in rcm[rcm["Lap"] == lap_no].iterrows():
                messages.append({"message": str(m["Message"]), "category": str(m["Category"]),
                                 "flag": None if pd.isna(m.get("Flag")) else str(m.get("Flag"))})

        # --- telemetry for the team's cars during this lap --------------------------
        chunks = []
        for d in team_drivers:
            row = lap_rows[lap_rows["Driver"] == d]
            if row.empty:
                continue
            try:
                tel = laps.loc[row.index[0]].get_telemetry()
            except Exception:
                continue
            if tel is None or tel.empty:
                continue
            tel = tel.iloc[::TELEMETRY_STRIDE]
            t0 = tel["SessionTime"].iloc[0]
            pts = []
            xy = _rotate(tel[["X", "Y"]].to_numpy(dtype=float), rotation) if {"X", "Y"} <= set(tel.columns) else None
            for i, (_, p) in enumerate(tel.iterrows()):
                pts.append({
                    "t": round((p["SessionTime"] - t0).total_seconds(), 2),
                    "speed": _num(p["Speed"]), "throttle": _num(p["Throttle"]),
                    "brake": bool(p["Brake"]), "gear": _num(p["nGear"], int), "rpm": _num(p["RPM"], int),
                    "drs": bool((_num(p["DRS"]) or 0) >= 10),
                    "x": round(float(xy[i][0]), 1) if xy is not None else None,
                    "y": round(float(xy[i][1]), 1) if xy is not None else None,
                    "distance": _num(p.get("Distance")),
                })
            size = max(1, math.ceil(len(pts) / TELEMETRY_CHUNKS))
            for k in range(0, len(pts), size):
                part = pts[k:k + size]
                chunks.append((part[-1]["t"] / max(pts[-1]["t"], 1e-3) * duration, d, part))
        chunks.sort(key=lambda c: c[0])
        elapsed = 0.0
        for at, d, part in chunks:
            yield Message("telemetry", {"type": "telemetry", "step": lap_no, "lap": lap_no, "driver": d, "points": part},
                          delay=max(0.0, at - elapsed))
            elapsed = max(elapsed, at)

        payload = {
            "type": "lap", "step": lap_no, "lap": lap_no, "duration": duration, "track_status": track_status,
            "rows": rows, "weather": w, "race_control": messages,
        }
        if lap_no == max_lap:
            payload["final"] = True
            payload["results"] = [
                {"abbr": r["Abbreviation"], "position": _num(r.get("Position"), int),
                 "classified": str(r.get("ClassifiedPosition") or ""), "status": str(r.get("Status") or ""),
                 "points": _num(r.get("Points"))}
                for _, r in results.iterrows()
            ]
        yield Message("step", payload, delay=max(0.0, duration - elapsed))
