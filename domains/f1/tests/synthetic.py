"""A small, deterministic synthetic race in the adapter's message format (no FastF1, no network)."""

import numpy as np

from engine.packs import Message

TEAM = "Alpha"
PIT_LOSS = 21.0


def race(laps=30, sc_lap=15, sc_len=3, seed=1, drivers=20):
    rng = np.random.default_rng(seed)
    abbrs = [f"D{i:02d}" for i in range(1, drivers + 1)]
    teams = {d: (TEAM if d in ("D03", "D04") else f"Team{(i // 2) + 1}") for i, d in enumerate(abbrs)}
    pace = {d: 90 + i * 0.12 for i, d in enumerate(abbrs)}
    slope = {"SOFT": 0.10, "MEDIUM": 0.06, "HARD": 0.035}
    offset = {"SOFT": -0.5, "MEDIUM": 0.0, "HARD": 0.4}
    stop_lap = {d: 11 + (i % 7) for i, d in enumerate(abbrs)}  # real one-stop strategies
    stop_lap["D03"], stop_lap["D04"] = 19, 20

    init = {
        "type": "init", "step": 0, "year": 2024, "round": 1, "event_name": "Synthetic Grand Prix",
        "country": "Nowhere", "circuit": "Test", "total_laps": laps, "team": TEAM, "team_color": "#3366ff",
        "team_drivers": ["D03", "D04"],
        "drivers": [{"abbr": d, "number": str(i + 1), "name": f"Driver {d}", "team": teams[d],
                     "color": "#888888", "grid": i + 1} for i, d in enumerate(abbrs)],
        "circuit_outline": [[0, 0], [100, 0], [100, 50], [0, 50]], "compounds": ["HARD", "MEDIUM"],
    }
    msgs = [Message("step", init)]

    t = {d: 3000.0 + i * 0.6 for i, d in enumerate(abbrs)}
    cmp = {d: "MEDIUM" for d in abbrs}
    age = {d: 0 for d in abbrs}
    stint = {d: 1 for d in abbrs}
    for lap in range(1, laps + 1):
        sc = sc_lap is not None and sc_lap <= lap < sc_lap + sc_len
        status = "4" if sc else "1"
        prev = dict(t)
        rows = []
        leader_prev = min(prev.values())
        for d in abbrs:
            age[d] += 1
            pin = stop_lap[d] == lap
            pout = stop_lap[d] == lap - 1
            if pout:
                cmp[d], age[d], stint[d] = "HARD", 1, 2
            lt = pace[d] - 0.04 * lap + offset[cmp[d]] + slope[cmp[d]] * age[d] + rng.normal(0, 0.15)
            if lap == 1:
                lt += 4
            if pin:
                lt += PIT_LOSS * 0.35
            if pout:
                lt += PIT_LOSS * 0.65
            if sc:
                lt = 125.0 + (PIT_LOSS * 0.5 if pin or pout else 0)
            t[d] = prev[d] + lt
            rows.append({"d": d, "lt": round(lt, 3), "t": None, "cmp": cmp[d], "age": age[d], "stint": stint[d],
                         "pin": pin, "pout": pout, "pos": None, "ts": status, "acc": not (pin or pout or sc)})
        if sc:  # the field bunches up behind the safety car
            order = sorted(abbrs, key=lambda d: t[d])
            lead = t[order[0]]
            for k, d in enumerate(order):
                t[d] = min(t[d], lead + 0.9 * k + (t[d] - lead) * 0.3)
        order = sorted(abbrs, key=lambda d: t[d])
        for row in rows:
            row["t"] = round(t[row["d"]], 3)
            row["lt"] = round(t[row["d"]] - prev[row["d"]], 3)
            row["pos"] = order.index(row["d"]) + 1
        payload = {"type": "lap", "step": lap, "lap": lap, "duration": 90.0, "track_status": status,
                   "rows": rows, "weather": {"air": 25, "track": 40, "rain": False}, "race_control": []}
        if lap == laps:
            payload["final"] = True
            payload["results"] = [{"abbr": d, "position": order.index(d) + 1, "status": "Finished"} for d in abbrs]
        # one telemetry chunk for a team car each lap
        msgs.append(Message("telemetry", {"type": "telemetry", "step": lap, "lap": lap, "driver": "D03",
                                          "points": [{"t": 0.0, "speed": 280.0, "throttle": 100.0, "brake": False,
                                                      "gear": 8, "rpm": 11000, "drs": False, "x": 1.0, "y": 2.0,
                                                      "distance": 10.0}]}, delay=45))
        msgs.append(Message("step", payload, delay=45))
    return msgs


def steps(**kw):
    return [m.payload for m in race(**kw) if m.channel == "step"]
