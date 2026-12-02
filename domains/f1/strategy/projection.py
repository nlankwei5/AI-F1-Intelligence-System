"""
Strategy projection: what happens to the rest of the race under each option.

Two layers:

1. `best_plan()`: a fast deterministic optimiser. Given where a car is now and
   an optional forced first stop, it searches every 0/1/2-stop plan (stop laps x
   compounds) for the lowest expected race time, using prefix sums so each plan
   costs O(1). It respects the dry-race rule that two different dry compounds
   must be used.

2. `simulate()`: a Monte Carlo of the remaining laps for the whole field, run
   with common random numbers so options can be compared fairly. Each sample
   draws its own tyre degradation, pace noise and whether (and when) a safety
   car appears. Cars due a stop take it under the safety car, and the field
   bunches up. The output is a distribution of finishing positions, not a single
   guess.

The projection only sees information available at the current lap; it never
reads ahead in the replay.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..constants import DRY, WET
from ..state import HELD_GAP, OVERTAKE_MARGIN, PACE_MODES, RaceState
from .pitloss import SC_FACTOR, VSC_FACTOR

SAMPLES = 400
SC_LENGTH = 4
SC_LAP_FACTOR = 1.4
LAP_NOISE = 0.35
PACE_NOISE = 0.25  # per-car pace uncertainty (s/lap), held for a whole simulated race


@dataclass
class Plan:
    stops: list  # [(lap, compound)]
    time: float  # expected time for remaining laps (deterministic)
    legal: bool = True


def ref_forecast(state: RaceState, laps_ahead: int):
    lap = state.current_lap
    greens = [state.field_ref[l] for l in range(max(2, lap - 8), lap + 1)
              if l in state.field_ref and state.track_label(l) in ("GREEN", "YELLOW")]
    base = float(np.median(greens)) if greens else float(np.median(list(state.field_ref.values()) or [90.0]))
    fuel_gain = 0.035  # cars get lighter (seconds per lap)
    return base - fuel_gain * np.arange(1, laps_ahead + 1)


def needs_two_compounds(used, wet):
    return not wet and len({c for c in used if c in DRY}) < 2 and not any(c in WET for c in used)


def candidate_compounds(state: RaceState, wet=None):
    wet = state.raining() if wet is None else wet
    return ["INTERMEDIATE", "WET"] if wet else list(DRY)


def best_plan(state: RaceState, car: dict, forced_first: tuple | None = None, max_stops=2, wet=None) -> Plan:
    """Lowest-time plan for the remaining laps of one car."""
    lap, total = state.current_lap, state.total_laps
    rem = total - lap
    if rem <= 0:
        return Plan([], 0.0)
    wet = state.raining() if wet is None else wet
    refs = ref_forecast(state, rem)
    ref_sum = float(refs.sum())
    _, wear = PACE_MODES.get(car.get("pace_mode", "normal"), PACE_MODES["normal"])
    pace_delta = PACE_MODES.get(car.get("pace_mode", "normal"), PACE_MODES["normal"])[0]
    base = ref_sum + rem * (state.offset(car["driver"]) + pace_delta)
    loss = state.pit.loss("GREEN")
    compounds = candidate_compounds(state, wet)
    size = int(car["age"]) + rem * 2 + 2
    cum = {c: state.tyres.cumulative(c, size, wet) for c in set(compounds) | {car["compound"]}}

    def stint(c, start_age, n):
        if n <= 0:
            return 0.0
        a0 = int(round(start_age))
        e = cum.get(c)
        if e is None:
            e = cum[c] = state.tyres.cumulative(c, size, wet)
        # wear rate scales the age reached; approximate by scaling the stint length
        a1 = int(round(a0 + n * wear))
        a1 = min(a1, len(e) - 1)
        return float(e[a1] - e[a0]) / max(wear, 1e-6)

    used0 = set(car["used"]) | {car["compound"]}
    cur, age0 = car["compound"], car["age"]
    best = Plan([], math.inf, legal=False)

    def consider(stops):
        nonlocal best
        used = set(used0) | {c for _, c in stops}
        legal = not needs_two_compounds(used, wet)
        t = base + loss * len(stops)
        prev_lap, comp, age = lap, cur, age0
        for s_lap, s_comp in stops:
            t += stint(comp, age, s_lap - prev_lap)
            prev_lap, comp, age = s_lap, s_comp, 0
        t += stint(comp, age, total - prev_lap)
        if not legal:
            t += 60.0  # disqualification-level penalty, keeps illegal plans last
        if t < best.time:
            best = Plan(list(stops), t, legal)

    first_laps = [forced_first[0]] if forced_first else range(lap + 2, total)
    first_comps = [forced_first[1]] if forced_first else compounds
    if not forced_first:
        consider([])
    for s1 in first_laps:
        for c1 in first_comps:
            consider([(s1, c1)])
            if max_stops >= 2 and total - s1 > 8:
                for s2 in range(s1 + 5, total - 1, 2 if rem > 30 else 1):
                    for c2 in compounds:
                        consider([(s1, c1), (s2, c2)])
    return best


def _field(state: RaceState):
    cars = []
    for e in state.classification:
        if e["status"] not in ("RUN", "PIT"):
            continue
        car = state.car_state(e["driver"])
        if car:
            cars.append(car)
    return cars


def _plan_others(state: RaceState, car, wet):
    """Assume rivals make the stop they still need, around the end of tyre life."""
    lap, total = state.current_lap, state.total_laps
    life = state.tyres.life(car["compound"])
    laps_left_on_tyre = max(1, int(life - car["age"]))
    must = needs_two_compounds(car["used"], wet)
    tired = car["age"] + (total - lap) > life * 1.5
    if car["in_pit"]:
        return [(lap + 1, "HARD" if total - lap > 20 else "MEDIUM")]
    if must or tired:
        s = min(lap + laps_left_on_tyre, total - 2)
        if s <= lap:
            s = lap + 1
        new = "HARD" if total - s > 22 else "MEDIUM"
        if new == car["compound"] and must:
            new = "MEDIUM" if car["compound"] == "HARD" else "HARD"
        return [(s, new)] if s < total else []
    return []


def simulate(state: RaceState, target: str, plans: dict[str, list], samples=SAMPLES, seed=None):
    """Monte Carlo the rest of the race for each candidate plan of `target`.

    plans: {option_key: [(lap, compound), ...]}. Returns {option_key: stats}.
    All options share the same random draws (common random numbers).
    """
    lap, total = state.current_lap, state.total_laps
    rem = total - lap
    cars = _field(state)
    idx = {c["driver"]: i for i, c in enumerate(cars)}
    if target not in idx or rem <= 0:
        return {}
    wet = state.raining()
    C = len(cars)
    rng = np.random.default_rng(seed if seed is not None else lap * 1000 + sum(map(ord, target)))
    refs = ref_forecast(state, rem)
    compounds = sorted({c["compound"] for c in cars} | set(DRY) | set(WET))
    cidx = {c: i for i, c in enumerate(compounds)}
    offs = np.array([state.tyres.effect(c, 0, wet) for c in compounds])
    slopes = np.array([state.tyres.slope.get(c, 0.06) for c in compounds])
    slope_sd = np.array([state.tyres.slope_sd.get(c, 0.02) for c in compounds])
    lives = np.array([state.tyres.life(c) for c in compounds])
    base_slope_term = slopes  # effect(c,0) already includes the offset (and wet penalty)

    # shared random draws
    slope_mult = np.clip(1 + rng.standard_normal((samples, len(compounds))) * (slope_sd / np.maximum(slopes, 1e-3)), 0.2, 2.5)
    pace = rng.standard_normal((samples, C)) * PACE_NOISE
    noise = rng.standard_normal((rem, samples, C)) * LAP_NOISE
    p_sc = 1 - (1 - state.sc_per_lap) ** max(rem - 3, 0)
    has_sc = rng.random(samples) < p_sc
    sc_lap = np.where(has_sc, rng.integers(lap + 1, max(lap + 2, total - 2), samples), -1)

    t0 = np.array([c["time"] for c in cars])
    offset = np.array([state.offset(c["driver"]) for c in cars])
    green_loss = state.pit.loss("GREEN")
    out_share = 0.6  # a car already in the pit lane still has the out-lap part of the loss
    # a safety car / VSC that is out right now continues for a lap or two in every sample
    now_track = state.track_label()
    ongoing_until = lap + (2 if now_track == "SC" else 1 if now_track in ("VSC", "VSC_ENDING") else 0)
    now_factor = SC_FACTOR if now_track == "SC" else VSC_FACTOR

    other_plans = {c["driver"]: _plan_others(state, c, wet) for c in cars if c["driver"] != target}
    team_plans = {}
    for d in state.team_drivers:
        if d != target and d in idx:
            g = state.ghosts[d]
            mate = state.car_state(d)
            forced = (g.pending_pit["lap"], g.pending_pit["compound"]) if g.pending_pit else None
            team_plans[d] = best_plan(state, mate, forced_first=forced, wet=wet).stops

    results = {}
    for key, plan in plans.items():
        stops = {c["driver"]: list(other_plans.get(c["driver"], [])) for c in cars}
        stops.update(team_plans)
        stops[target] = list(plan)
        # arrays for up to two stops per car
        s1 = np.full(C, 10_000)
        c1 = np.zeros(C, dtype=int)
        s2 = np.full(C, 10_000)
        c2 = np.zeros(C, dtype=int)
        for d, st in stops.items():
            i = idx[d]
            if st:
                s1[i], c1[i] = st[0][0], cidx.get(st[0][1], 0)
            if len(st) > 1:
                s2[i], c2[i] = st[1][0], cidx.get(st[1][1], 0)
        s1 = np.tile(s1, (samples, 1))
        s2 = np.tile(s2, (samples, 1))
        comp = np.tile(np.array([cidx.get(c["compound"], 0) for c in cars]), (samples, 1))
        age = np.tile(np.array([float(c["age"]) for c in cars]), (samples, 1))
        wear = np.ones(C)
        delta = np.zeros(C)
        for c in cars:
            if c["ghost"]:
                delta[idx[c["driver"]]], wear[idx[c["driver"]]] = PACE_MODES.get(c["pace_mode"], PACE_MODES["normal"])
        cum = np.tile(t0, (samples, 1)).astype(float)
        cum += np.array([green_loss * out_share if c["in_pit"] else 0.0 for c in cars])
        rows = np.arange(samples)[:, None]
        # cars that still owe the mandatory compound change take any cheap stop that comes along
        must = np.array([needs_two_compounds(c["used"], wet) for c in cars])[None, :]
        tgt = idx[target]

        for k in range(rem):
            L = lap + 1 + k
            sampled = (sc_lap <= L) & (L < sc_lap + SC_LENGTH)
            ongoing = L <= ongoing_until
            under = sampled | ongoing
            sc_start = (sc_lap == L) | (ongoing and now_track == "SC" and L == lap + 1)
            # opportunistic stops under a safety car
            due_soon = sc_start[:, None] & (s1 >= L) & ((s1 - L <= 12) | must)
            # the target's call for the current neutralisation is the option itself
            due_soon[:, tgt] &= sc_lap == L
            s1 = np.where(due_soon, L, s1)
            age = age + wear
            ci = comp
            life = lives[ci]
            eff = offs[ci] + base_slope_term[ci] * slope_mult[rows, ci] * age + 0.02 * np.maximum(0, age - life) ** 2
            lt = refs[k] + offset + delta + pace + eff + noise[k]
            lt = np.where(under[:, None], refs[k] * SC_LAP_FACTOR + 0.3 * (offset + eff), lt)
            pit1 = s1 == L
            pit2 = s2 == L
            pitting = pit1 | pit2
            loss = np.where(sampled[:, None], green_loss * SC_FACTOR, green_loss * now_factor if ongoing else green_loss)
            lt = lt + pitting * loss
            comp = np.where(pit1, c1, np.where(pit2, c2, comp))
            age = np.where(pitting, 0.0, age)
            new = cum + lt
            # traffic: passing the car directly ahead needs a clear pace advantage
            order = np.argsort(cum, axis=1)
            ahead = np.full((samples, C), -1)
            np.put_along_axis(ahead, order[:, 1:], order[:, :-1], axis=1)
            has_ahead = ahead >= 0
            a = np.where(has_ahead, ahead, 0)
            new_ahead = np.take_along_axis(new, a, axis=1)
            lt_ahead = np.take_along_axis(lt, a, axis=1)
            ahead_pitting = np.take_along_axis(pitting, a, axis=1)
            held = (has_ahead & (new < new_ahead) & ~ahead_pitting & ~pitting & ~under[:, None]
                    & (lt_ahead - lt < OVERTAKE_MARGIN))
            cum = np.where(held, new_ahead + HELD_GAP, new)
            if sc_start.any():
                r = np.where(sc_start)[0]
                order = np.argsort(cum[r], axis=1)
                ranks = np.argsort(order, axis=1)
                leader = np.take_along_axis(cum[r], order[:, :1], axis=1)
                cum[r] = leader + ranks * 0.9

        pos = (cum < cum[:, [idx[target]]]).sum(axis=1) + 1
        results[key] = {"positions": pos, "time": cum[:, idx[target]]}

    current = state.position_of(target) or 0
    out = {}
    for key, res in results.items():
        pos = res["positions"]
        counts = np.bincount(pos, minlength=C + 2)
        out[key] = {
            "expected_position": round(float(pos.mean()), 2),
            "median_position": int(np.median(pos)),
            "p10": int(np.percentile(pos, 10)),
            "p90": int(np.percentile(pos, 90)),
            "prob_gain": round(float((pos < current).mean()), 3),
            "prob_lose": round(float((pos > current).mean()), 3),
            "distribution": {str(p): round(float(counts[p] / samples), 3) for p in range(1, C + 1) if counts[p]},
            "sc_probability": round(float(p_sc), 3),
            "_positions": pos,
        }
    return out


def rejoin(state: RaceState, driver: str, track="GREEN"):
    """Where a car would come out if it pitted now (deterministic)."""
    car = state.car_state(driver)
    if not car:
        return None
    loss = state.pit.loss(track)
    t = car["time"] + loss
    field = sorted(
        (c["time"], c["driver"]) for e in state.classification
        if e["status"] in ("RUN", "PIT") and e["driver"] != driver and (c := state.car_state(e["driver"]))
    )
    ahead = [(tt, d) for tt, d in field if tt < t]
    behind = [(tt, d) for tt, d in field if tt >= t]
    out = {"position": len(ahead) + 1, "loss": round(loss, 1)}
    if ahead:
        out["behind_car"], out["gap_to_car_ahead"] = ahead[-1][1], round(t - ahead[-1][0], 2)
    if behind:
        out["ahead_of"], out["gap_to_car_behind"] = behind[0][1], round(behind[0][0] - t, 2)
    return out
