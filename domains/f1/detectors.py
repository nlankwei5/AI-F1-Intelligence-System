"""
Event detection: turn a lap of race state into things the pit wall should know
(events) and moments that need a call (triggers -> recommendations).

Detection only looks at state up to the current lap, and is deterministic, so
rebuilding a session's state reproduces the same detector memory.
"""

from __future__ import annotations

from dataclasses import dataclass

from engine.packs import EventSpec

from .constants import DRY, WET
from .state import RaceState
from .strategy.projection import best_plan

COOLDOWN = 3
PRIORITY = ["safety_car", "vsc", "rain", "drying", "rival_pit", "pit_window", "tyre_wear"]
URGENT = {"safety_car", "vsc", "rain", "drying"}


@dataclass
class Trigger:
    driver: str
    kind: str
    title: str
    detail: str
    event_index: int


def detect(state: RaceState) -> tuple[list[EventSpec], list[Trigger]]:
    lap = state.current_lap
    events: list[EventSpec] = []
    triggers: list[Trigger] = []

    def event(**kw):
        events.append(EventSpec(**kw))
        return len(events) - 1

    track, prev_track = state.track_label(lap), state.track_label(lap - 1) if lap > 1 else "GREEN"
    rain, prev_rain = state.raining(lap), state.raining(lap - 1) if lap > 1 else False

    # --- race-wide events -----------------------------------------------------
    sc_event = vsc_event = None
    if track == "SC" and prev_track != "SC":
        sc_event = event(kind="safety_car", severity="critical", title=f"Lap {lap}: Safety Car deployed",
                         detail="Pit loss is roughly halved while the field is neutralised.")
    elif track == "VSC" and prev_track not in ("VSC", "SC"):
        vsc_event = event(kind="vsc", severity="critical", title=f"Lap {lap}: Virtual Safety Car",
                          detail="A cheaper pit stop is available while the VSC is out.")
    elif track == "RED" and prev_track != "RED":
        event(kind="red_flag", severity="critical", title=f"Lap {lap}: Red flag")
    elif track == "GREEN" and prev_track in ("SC", "VSC", "VSC_ENDING", "RED"):
        event(kind="green", title=f"Lap {lap}: Green flag, racing resumes")

    rain_event = dry_event = None
    if rain and not prev_rain:
        rain_event = event(kind="rain", severity="critical", title=f"Lap {lap}: Rain reported on track")
    elif not rain and prev_rain and lap > 3 and not any(state.raining(l) for l in range(lap - 2, lap)):
        dry_event = event(kind="drying", severity="warning", title=f"Lap {lap}: Rain has stopped, track drying")

    numbers = {state.drivers[d].get("number"): d for d in state.team_drivers if d in state.drivers}
    for msg in state.race_control.get(lap, []):
        text = msg.get("message", "")
        if any(f"CAR {n} " in text + " " for n in numbers if n):
            event(kind="race_control", severity="warning", title=text[:280], payload=msg)

    # retirements across the field (real cars)
    for d in state.drivers:
        if d in state.ghosts:
            continue
        if state.real(lap - 1, d) and not state.real(lap, d) and lap < state.total_laps - 2:
            event(kind="retirement", title=f"{d} has stopped (lap {lap})")

    # --- per controlled car ------------------------------------------------------
    for d in state.team_drivers:
        g = state.ghosts[d]
        if g.retired:
            if g.history and not any(e.kind == "ghost_out" for e in events) and g.lap == lap - 1:
                event(kind="ghost_out", entity=d, severity="critical", title=f"{d} is out of the race")
            continue
        entry = state.entry(d)
        if not entry:
            continue
        pos = entry["position"]
        prev_entry = next((e for e in state.prev_classification if e["driver"] == d), None)
        if prev_entry and lap > 1:
            change = prev_entry["position"] - pos
            if change > 0:
                event(kind="position", entity=d, title=f"{d} up to P{pos} (+{change})")
            elif change < 0:
                event(kind="position", entity=d, severity="warning", title=f"{d} down to P{pos} ({change})")

        real = state.real(lap, d)
        if g.control == "user" and real and real.pit_in:
            event(kind="history", entity=d,
                  title=f"History: the real {state.team} team pitted {d} on lap {lap}",
                  detail="Your car is following your strategy, not theirs.")

        last_stop = g.stops[-1] if g.stops else None
        if last_stop and last_stop["lap"] == lap and g.control == "user":
            event(kind="pit_stop", entity=d,
                  title=f"{d} pitted: {last_stop['from']} -> {last_stop['to']} (lap {lap})",
                  detail=f"Stop cost about {last_stop.get('loss', 0):.1f}s ({last_stop['track']}).")

        if lap >= state.total_laps - 1:
            continue  # too late for a strategy call

        cooled = lap - state.last_rec_lap.get(d, -99) >= COOLDOWN
        candidates = []

        if sc_event is not None and g.compound in DRY + WET:
            candidates.append(("safety_car", sc_event, f"Safety Car: box {d}?",
                               "The field is neutralised; a stop now costs about half the usual time."))
        if vsc_event is not None:
            candidates.append(("vsc", vsc_event, f"VSC: box {d}?", "A stop under the VSC is cheaper than under green."))
        if rain_event is not None and g.compound in DRY:
            candidates.append(("rain", rain_event, f"Rain: switch {d} to intermediates?",
                               "Slicks lose seconds per lap on a wet track."))
        if dry_event is not None and g.compound in WET:
            candidates.append(("drying", dry_event, f"Drying track: {d} back to slicks?",
                               "Wet tyres overheat and lose time on a drying track."))

        if cooled and not g.pending_pit:
            # rival in the undercut window pitted this lap
            for neighbour, gap in ((entry.get("ahead"), entry.get("interval")), (entry.get("behind"), entry.get("gap_behind"))):
                if neighbour and gap is not None and gap < 2.5:
                    nr = state.real(lap, neighbour)
                    if nr and nr.pit_in and neighbour not in state.ghosts:
                        where = "ahead" if neighbour == entry.get("ahead") else "behind"
                        idx = event(kind="rival_pit", entity=d, severity="warning",
                                    title=f"{neighbour} ({where}, {gap:.1f}s) has pitted")
                        verb = "overcut" if where == "ahead" else "undercut"
                        candidates.append(("rival_pit", idx, f"{neighbour} pitted: respond with {d}?",
                                           f"Cover the {verb} or stay out on track position."))
                        break

            stint_key = f"{d}:stint{g.stint}"
            early = lap < max(6, round(state.total_laps * 0.15)) or g.age < 5  # too little data to trust the model
            if f"window:{stint_key}" not in state.flags and not early:
                plan = best_plan(state, state.car_state(d))
                if plan.stops and plan.stops[0][0] <= lap + 2:
                    state.flags.add(f"window:{stint_key}")
                    idx = event(kind="pit_window", entity=d, title=f"{d}: pit window open",
                                detail=f"Model's optimal stop is lap {plan.stops[0][0]} for {plan.stops[0][1]}.")
                    candidates.append(("pit_window", idx, f"Pit window: when do we box {d}?",
                                       "The strategy model says the optimal stop is now or within two laps."))
            if f"wear:{stint_key}" not in state.flags and g.age >= state.tyres.life(g.compound) * 0.9:
                state.flags.add(f"wear:{stint_key}")
                idx = event(kind="tyre_wear", entity=d, severity="warning",
                            title=f"{d}: {g.compound}s are {g.age:.0f} laps old, near the cliff")
                candidates.append(("tyre_wear", idx, f"Tyre wear: box {d}?",
                                   "Lap time loss accelerates past this point."))

        candidates = [c for c in candidates if c[0] in URGENT or cooled]
        if candidates:
            candidates.sort(key=lambda c: PRIORITY.index(c[0]))
            kind, idx, title, detail = candidates[0]
            state.last_rec_lap[d] = lap
            triggers.append(Trigger(driver=d, kind=kind, title=title, detail=detail, event_index=idx))
    return events, triggers
