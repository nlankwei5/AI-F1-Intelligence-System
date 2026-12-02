"""Seasons, races and teams for the setup screen (cached; FastF1 is slow the first time)."""

import datetime as dt

import pandas as pd
from django.core.cache import cache

from .adapter import _fastf1

FIRST_SEASON = 2018  # FastF1 timing data coverage
DAY = 60 * 60 * 24


def seasons():
    return list(range(dt.date.today().year, FIRST_SEASON - 1, -1))


def races(year: int):
    key = f"f1:races:{year}"
    if (cached := cache.get(key)) is not None:
        return cached
    schedule = _fastf1().get_event_schedule(int(year), include_testing=False)
    today = pd.Timestamp.now(tz="UTC").tz_localize(None)
    out = []
    for _, e in schedule.iterrows():
        date = e.get("Session5DateUtc") if not pd.isna(e.get("Session5DateUtc")) else e.get("EventDate")
        if pd.isna(date) or pd.Timestamp(date) > today:
            continue
        out.append({"round": int(e["RoundNumber"]), "name": e["EventName"], "country": e["Country"],
                    "location": e["Location"], "date": pd.Timestamp(date).date().isoformat()})
    cache.set(key, out, DAY)
    return out


def teams(year: int, rnd: int):
    key = f"f1:teams:{year}:{rnd}"
    if (cached := cache.get(key)) is not None:
        return cached
    session = _fastf1().get_session(int(year), int(rnd), "R")
    session.load(laps=False, telemetry=False, weather=False, messages=False)
    out = {}
    for _, r in session.results.iterrows():
        team = out.setdefault(r["TeamName"], {"name": r["TeamName"], "color": f"#{r.get('TeamColor') or '888888'}", "drivers": []})
        team["drivers"].append({
            "abbr": r["Abbreviation"], "name": r.get("FullName") or r["Abbreviation"], "number": str(r["DriverNumber"]),
            "grid": None if pd.isna(r.get("GridPosition")) else int(r["GridPosition"]),
        })
    result = sorted(out.values(), key=lambda t: min((d["grid"] or 99) for d in t["drivers"]))
    cache.set(key, result, DAY * 30)
    return result
