"""The F1 domain pack: plugs the race replay, strategy models and ghost cars into the engine."""

from __future__ import annotations

import logging

from engine.packs import DomainPack, EntitySpec, EventSpec, OutcomeSpec, StepResult

from . import adapter, advisor
from .constants import COMPOUNDS
from .detectors import detect
from .state import PACE_MODES, RaceState

log = logging.getLogger(__name__)


class F1Pack(DomainPack):
    name = "f1"
    channels = ("step", "telemetry")
    ai_role = "race strategist on a Formula 1 pit wall"

    # ------------------------------------------------------------------ config
    def validate_config(self, config):
        try:
            year, rnd = int(config["year"]), int(config["round"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("config needs integer 'year' and 'round'") from None
        team = (config.get("team") or "").strip()
        if not team:
            raise ValueError("config needs a 'team'")
        if year < 2018:
            raise ValueError("FastF1 timing data starts in 2018")
        return {"year": year, "round": rnd, "team": team}

    def title_for(self, config):
        return f"{config['year']} Round {config['round']} - {config['team']}"

    # ------------------------------------------------------------------ adapter
    def stream(self, session):
        return adapter.stream(session)

    # ------------------------------------------------------------------ state
    def new_state(self, session):
        return RaceState(session.config)

    def process_step(self, state: RaceState, payload, live=True):
        if payload["type"] == "init":
            state.init(payload)
            entities = [
                EntitySpec(key=d["abbr"], label=d["name"], controlled=d["abbr"] in state.team_drivers,
                           meta={"team": d["team"], "color": d["color"], "number": d["number"], "grid": d["grid"]})
                for d in payload["drivers"]
            ]
            return StepResult(
                entities=entities, meta=state.meta, total_steps=state.total_laps,
                title=f"{payload['year']} {payload['event_name']} - {payload['team']}",
                snapshot=self.snapshot(state),
            )

        state.advance(payload)
        events, triggers = detect(state)
        recs = []
        if live:
            for trig in triggers:
                try:
                    spec = advisor.build(state, trig)
                except Exception:
                    log.exception("Could not build options for %s", trig)
                    spec = None
                if spec:
                    recs.append(spec)
        lap_rows = {d: state.ghosts[d].history[-1] for d in state.team_drivers
                    if state.ghosts[d].history and state.ghosts[d].history[-1]["lap"] == state.current_lap}
        return StepResult(
            snapshot=self.snapshot(state) if live else {},
            events=events, recommendations=recs, finished=state.finished,
            pushes=[("lap", {"lap": state.current_lap, "cars": lap_rows})] if live else [],
        )

    def snapshot(self, state: RaceState):
        tower = []
        for e in state.classification:
            car = state.car_state(e["driver"]) or {}
            info = state.drivers.get(e["driver"], {})
            r = state.real(state.current_lap, e["driver"])
            g = state.ghosts.get(e["driver"])
            tower.append({
                "position": e["position"], "driver": e["driver"], "team": info.get("team"), "color": info.get("color"),
                "status": e["status"], "gap_leader": e.get("gap_leader"), "interval": e.get("interval"),
                "compound": car.get("compound"), "tyre_age": round(car["age"], 1) if car.get("age") is not None else None,
                "stops": car.get("stops"), "ghost": e["ghost"],
                "last_lap": (g.last_lap_time if g else (r.lap_time if r else None)),
            })
        cars = {}
        for d in state.team_drivers:
            g = state.ghosts.get(d)
            if not g:
                continue
            e = state.entry(d) or {}
            r = state.real(state.current_lap, d)
            cars[d] = {
                "driver": d, "name": state.drivers.get(d, {}).get("name", d),
                "position": e.get("position"), "real_position": r.position if r else None,
                "gap_ahead": e.get("interval"), "ahead": e.get("ahead"),
                "gap_behind": e.get("gap_behind"), "behind": e.get("behind"), "gap_leader": e.get("gap_leader"),
                "compound": g.compound, "tyre_age": round(g.age, 1),
                "tyre_life": round(state.tyres.life(g.compound), 1) if g.compound in COMPOUNDS else None,
                "used": sorted(g.used), "stops": g.stops, "pace_mode": g.pace_mode, "control": g.control,
                "pending_pit": g.pending_pit, "last_lap_time": g.last_lap_time,
                "real_last_lap_time": r.lap_time if r else None, "real_compound": r.compound if r else None,
                "retired": g.retired, "pace_offset": round(state.offset(d), 3),
                "took_control_lap": g.took_control_lap, "held_up_laps": g.held_up_laps,
            }
        return {
            "lap": state.current_lap, "total_laps": state.total_laps, "event_name": state.event_name,
            "track": state.track_label(), "weather": state.weather.get(state.current_lap, {}),
            "tower": tower, "cars": cars,
            "models": {
                "tyres": state.tyres.summary(), "pit_loss": state.pit.summary(),
                "sc_per_lap": state.sc_per_lap,
                "field_ref": round(state.field_ref[state.current_lap], 3) if state.current_lap in state.field_ref else None,
            },
        }

    def persist_step(self, session, state: RaceState, payload):
        if payload.get("type") != "lap":
            return
        from .models import GhostLap, LapRecord

        lap = int(payload["lap"])
        LapRecord.objects.bulk_create([
            LapRecord(session=session, driver=r.driver, lap=lap, lap_time=r.lap_time, session_time=r.time,
                      compound=r.compound or "", tyre_age=r.age, stint=r.stint, pit_in=r.pit_in, pit_out=r.pit_out,
                      position=r.position, track_status=r.track[:10])
            for r in state.laps.get(lap, {}).values()
        ], ignore_conflicts=True)
        ghost_rows = []
        for d in state.team_drivers:
            g = state.ghosts[d]
            h = g.history[-1] if g.history and g.history[-1]["lap"] == lap else None
            if not h:
                continue
            ghost_rows.append(GhostLap(
                session=session, driver=d, lap=lap, lap_time=h["lap_time"], session_time=h["time"],
                position=h.get("position"), real_position=h.get("real_position"), real_lap_time=h.get("real_lap_time"),
                compound=h["compound"] or "", real_compound=h.get("real_compound") or "", tyre_age=h["age"],
                gap_ahead=h.get("gap_ahead"), pitted=h["pitted"], real_pitted=bool(h.get("real_pitted")),
                pace_mode=h["pace_mode"], control=h["control"], track=h["track"],
            ))
        GhostLap.objects.bulk_create(ghost_rows, ignore_conflicts=True)

    def handle_aux(self, session, channel, payload):
        if channel != "telemetry":
            return []
        from ingestion.models import TelemetryData

        team = session.config.get("team", "")
        TelemetryData.objects.bulk_create([
            TelemetryData(
                driver_name=payload["driver"], team=team, circuit_name=session.meta.get("event_name", ""),
                lap=payload["lap"], speed=p["speed"] or 0, throttle=p["throttle"] or 0, brake=1.0 if p["brake"] else 0.0,
                gear=p["gear"] or 0, rpm=p["rpm"] or 0, drs=p["drs"], x=p.get("x"), y=p.get("y"),
                distance=p.get("distance"), session_type="R", session_id=str(session.id),
            )
            for p in payload["points"]
        ])
        return [("telemetry", {"driver": payload["driver"], "lap": payload["lap"], "points": payload["points"]})]

    # ------------------------------------------------------------------ decisions
    def validate_action(self, session, entity, action):
        kind = action.get("type")
        if kind == "pit":
            compound = str(action.get("compound", "")).upper()
            if compound not in COMPOUNDS:
                raise ValueError(f"compound must be one of {COMPOUNDS}")
            return {"type": "pit", "compound": compound}
        if kind == "pace":
            mode = action.get("mode")
            if mode not in PACE_MODES:
                raise ValueError(f"mode must be one of {list(PACE_MODES)}")
            return {"type": "pace", "mode": mode}
        if kind in ("stay_out", "cancel_pit"):
            return {"type": kind}
        raise ValueError("action type must be pit, pace, stay_out or cancel_pit")

    def apply_decision(self, state: RaceState, decision):
        action = decision.action or {}
        kind = action.get("type")
        d = decision.entity.key
        g = state.ghosts.get(d)
        if not g or g.retired or kind in (None, "none"):
            return []
        state.take_control(d)
        lap = state.current_lap
        if kind == "pit":
            g.pending_pit = {"compound": action["compound"], "lap": lap + 1}
            title = f"Your call: box {d} on lap {lap + 1} for {action['compound']}"
        elif kind == "stay_out":
            g.pending_pit = None
            title = f"Your call: {d} stays out"
        elif kind == "cancel_pit":
            g.pending_pit = None
            title = f"Your call: pit stop for {d} cancelled"
        elif kind == "pace":
            g.pace_mode = action["mode"]
            title = f"Your call: {d} pace mode {action['mode'].upper()}"
        else:
            return []
        return [EventSpec(kind="decision", entity=d, title=title, payload={"decision": str(decision.id)})]

    # ------------------------------------------------------------------ debrief
    def finalize(self, state: RaceState, decisions):
        real_results = {r["abbr"]: r for r in state.results}
        drivers = {}
        for d in state.team_drivers:
            g = state.ghosts[d]
            real_stops = []
            prev = None
            for lap in range(1, state.current_lap + 1):
                r = state.real(lap, d)
                if r is None:
                    continue
                if prev and r.pit_out and prev.compound != r.compound:
                    real_stops.append({"lap": lap - 1, "from": prev.compound, "to": r.compound})
                prev = r
            last_real = max((l for l in state.laps if state.real(l, d) and state.real(l, d).time), default=None)
            real_time = state.real(last_real, d).time if last_real else None
            ghost_pos = state.position_of(d)
            rr = real_results.get(d, {})
            real_pos = rr.get("position")
            delta = (g.time - real_time) if (g.time and real_time and g.lap == last_real) else None
            drivers[d] = {
                "ghost_position": ghost_pos, "real_position": real_pos, "real_status": rr.get("status"),
                "positions_gained": (real_pos - ghost_pos) if (real_pos and ghost_pos) else None,
                "time_delta": round(delta, 2) if delta is not None else None,
                "ghost_stops": g.stops, "real_stops": real_stops, "took_control_lap": g.took_control_lap,
                "held_up_laps": g.held_up_laps, "retired": g.retired,
                "lap_chart": [
                    {"lap": h["lap"], "position": h.get("position"), "real_position": h.get("real_position"),
                     "lap_time": h.get("lap_time"), "real_lap_time": h.get("real_lap_time"),
                     "compound": h.get("compound"), "real_compound": h.get("real_compound"), "track": h.get("track")}
                    for h in g.history
                ],
            }

        outcomes = {}
        scored = within = 0
        for dec in decisions:
            if dec.source == "timeout":
                continue
            res = drivers.get(dec.entity.key)
            if not res:
                continue
            actual = res["ghost_position"]
            pred = dec.predicted or {}
            ok = None
            if pred.get("p10") is not None and actual is not None:
                ok = pred["p10"] <= actual <= pred["p90"]
                scored += 1
                within += int(ok)
                summary = (f"Predicted P{pred['median_position']} (P{pred['p10']}-P{pred['p90']}), "
                           f"finished P{actual}: {'within' if ok else 'outside'} the projected range.")
            else:
                summary = f"Manual call; finished P{actual}." if actual else "Car did not finish."
            outcomes[str(dec.id)] = OutcomeSpec(actual={"final_position": actual}, within_prediction=ok, summary=summary)

        made = [dec for dec in decisions if dec.source != "timeout"]
        lines = []
        for d, res in drivers.items():
            if res["ghost_position"] and res["real_position"]:
                diff = res["positions_gained"]
                verdict = "matched" if diff == 0 else ("beat" if diff > 0 else "fell short of")
                lines.append(f"{d}: you finished P{res['ghost_position']}, the real team got P{res['real_position']} "
                             f"({verdict} them{'' if diff == 0 else f' by {abs(diff)}'}).")
        debrief = {
            "event_name": state.event_name, "team": state.team, "total_laps": state.total_laps,
            "drivers": drivers, "decisions_made": len(made),
            "followed_recommendation": sum(1 for dec in made if dec.followed_recommendation),
            "calibration": {"scored": scored, "within_range": within},
            "summary": " ".join(lines) or "Race complete.",
        }
        return debrief, outcomes
