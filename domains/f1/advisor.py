"""
Turn a trigger into a recommendation: two to four concrete options, each with
a projected outcome, a confidence and a plain-language rationale.

Numbers come from the strategy models; the LLM only narrates them later.
"""

from __future__ import annotations

import numpy as np

from engine.packs import RecommendationSpec

from .constants import DRY, WET
from .detectors import Trigger
from .state import RaceState
from .strategy.projection import best_plan, candidate_compounds, rejoin, simulate

STAY = "STAY_OUT"


def _fmt_plan(stops):
    if not stops:
        return "no further stops"
    return ", then ".join(f"box lap {lap} for {c}" for lap, c in stops)


def build(state: RaceState, trig: Trigger) -> RecommendationSpec | None:
    d = trig.driver
    car = state.car_state(d)
    if not car:
        return None
    lap = state.current_lap
    track = state.track_label(lap)
    wet = state.raining()
    pit_lap = lap + 1  # "box this lap": the in-lap is the lap being driven now

    # stay-out baseline: the best plan that does not stop this lap
    plans = {STAY: best_plan(state, car, wet=wet)}
    compounds = candidate_compounds(state, wet)
    pit_options = {}
    for c in compounds:
        if c == car["compound"] and c in DRY and car["age"] < 8:
            continue  # same fresh-ish tyre: pointless stop
        pit_options[f"PIT_{c}"] = best_plan(state, car, forced_first=(pit_lap, c), wet=wet)
    # keep the two most promising pit options by deterministic time
    for key, plan in sorted(pit_options.items(), key=lambda kv: kv[1].time)[:2]:
        plans[key] = plan

    # Under SC/VSC, the actual loss is lower than the green-flag figure the optimiser used.
    sim_plans = {k: p.stops for k, p in plans.items()}
    stats = simulate(state, d, sim_plans)
    if not stats:
        return None

    stay_time = plans[STAY].time
    now_loss = state.pit.loss(track)
    green_loss = state.pit.loss("GREEN")
    rejoin_info = rejoin(state, d, track)
    current_effect = state.tyres.effect(car["compound"], car["age"] + 1, wet)

    options = []
    for key, plan in plans.items():
        st = stats[key]
        # discount: a stop under SC/VSC saves (green - now) seconds vs. the optimiser's assumption
        time_adj = plan.time - (green_loss - now_loss if key != STAY else 0.0)
        if key == STAY:
            label = "Stay out"
            action = {"type": "stay_out"}
            rationale = f"Keep track position on {car['compound']}s ({car['age']:.0f} laps old); best plan after that: {_fmt_plan(plan.stops)}."
        else:
            c = key.removeprefix("PIT_")
            label = f"Box now for {c}"
            action = {"type": "pit", "compound": c}
            gain = current_effect - state.tyres.effect(c, 1, wet)
            rj = rejoin_info or {}
            rejoin_txt = f" Rejoin about P{rj['position']}" + (f", {rj['gap_to_car_ahead']:.1f}s behind {rj['behind_car']}" if rj.get("behind_car") else "") + "." if rj else ""
            rationale = (
                f"Fresh {c}s are about {abs(gain):.1f}s/lap {'quicker' if gain >= 0 else 'slower'} than the current tyres; stop costs ~{now_loss:.0f}s"
                f"{' (cheap under ' + track + ')' if now_loss < green_loss - 1 else ''}.{rejoin_txt}"
                f" Then: {_fmt_plan(plan.stops[1:])}."
            )
        options.append({
            "key": key, "label": label, "action": action, "rationale": rationale,
            "plan": [{"lap": l, "compound": c} for l, c in plan.stops],
            "legal": plan.legal,
            "projection": {
                **{k: v for k, v in st.items() if not k.startswith("_")},
                "expected_time_delta": round(time_adj - stay_time, 1),
                "rejoin": rejoin_info if key != STAY else None,
            },
        })

    # recommend: best expected finishing position; race time breaks near-ties
    # (~50s of race time is worth one expected position here)
    def score(o):
        p = o["projection"]
        return p["expected_position"] + 0.02 * p["expected_time_delta"]

    options.sort(key=score)
    best = options[0]
    # confidence: share of simulated races where the pick finishes at least as well as every alternative
    best_pos = stats[best["key"]]["_positions"]
    others = [stats[o["key"]]["_positions"] for o in options[1:]]
    confidence = float(np.mean(np.all([best_pos <= o for o in others], axis=0))) if others else 1.0

    p = best["projection"]
    summary = (
        f"{best['label']}: projected P{p['median_position']} (P{p['p10']}-P{p['p90']}), "
        f"{p['prob_gain'] * 100:.0f}% chance to gain places. {trig.detail}"
    )
    return RecommendationSpec(
        entity=d, kind=trig.kind, title=trig.title, summary=summary, options=options,
        recommended_key=best["key"], confidence=round(confidence, 2),
        expires_in=1 if trig.kind in ("safety_car", "vsc", "rival_pit") else 2,
        event_index=trig.event_index,
    )
