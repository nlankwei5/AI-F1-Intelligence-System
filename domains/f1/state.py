"""
Race state and the ghost-car model.

The other 18 cars replay exactly as history happened. The user's two cars are
"ghosts": they mirror their real counterparts until the user takes a decision,
then they are simulated:

    lap_time = field_ref(lap)            the lap's real pace for a 'zero-effect' tyre:
                                         captures fuel burn, track evolution, SC/VSC, rain
             + driver_offset             the driver's pace relative to the field
             + tyre.effect(compound, age)
             + pace-mode delta
             + pit loss (in-lap)
             + traffic / safety-car bunching corrections

Because every term is anchored on the real lap, the ghost inherits everything
that actually happened in the race and only the user's choices differ.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field

from .constants import DRY, WET, is_neutralised, lookup, SC_PER_LAP, DEFAULT_SC_PER_LAP, status_label
from .strategy.pitloss import DOUBLE_STACK, PitLossModel
from .strategy.tyres import TyreModel

PACE_MODES = {
    # mode: (lap time delta, tyre wear rate)
    "push": (-0.25, 1.35),
    "normal": (0.0, 1.0),
    "save": (0.35, 0.65),
}
OVERTAKE_MARGIN = 0.8  # pace advantage needed to pass the car ahead in one lap
HELD_GAP = 0.4         # gap when stuck behind
SC_GAP = 0.8           # minimum gap behind the car ahead under a safety car


@dataclass
class RealLap:
    driver: str
    lap: int
    lap_time: float | None
    time: float | None  # session time at the end of this lap
    compound: str
    age: float
    stint: int
    pit_in: bool
    pit_out: bool
    position: int | None
    track: str
    accurate: bool

    @classmethod
    def from_row(cls, lap, row):
        return cls(
            driver=row["d"], lap=lap, lap_time=row.get("lt"), time=row.get("t"),
            compound=row.get("cmp") or "UNKNOWN", age=float(row.get("age") or 0), stint=int(row.get("stint") or 1),
            pit_in=bool(row.get("pin")), pit_out=bool(row.get("pout")), position=row.get("pos"),
            track=row.get("ts") or "1", accurate=bool(row.get("acc")),
        )


@dataclass
class GhostCar:
    driver: str
    control: str = "mirror"  # mirror | user
    retired: bool = False
    compound: str = "UNKNOWN"
    age: float = 0.0
    stint: int = 1
    used: set = field(default_factory=set)
    time: float | None = None
    lap: int = 0
    last_lap_time: float | None = None
    pace_mode: str = "normal"
    pending_pit: dict | None = None
    stops: list = field(default_factory=list)
    took_control_lap: int | None = None
    held_up_laps: int = 0
    history: list = field(default_factory=list)


class RaceState:
    def __init__(self, config):
        self.config = config
        self.team = config.get("team")
        self.team_drivers: list[str] = []
        self.drivers: dict[str, dict] = {}
        self.total_laps = 0
        self.event_name = ""
        self.meta: dict = {}
        self.laps: dict[int, dict[str, RealLap]] = {}
        self.track: dict[int, str] = {}
        self.weather: dict[int, dict] = {}
        self.race_control: dict[int, list] = {}
        self.field_ref: dict[int, float] = {}
        self.lap_median: dict[int, float] = {}
        self.offset_samples: dict[str, list[float]] = {}
        self.offsets: dict[str, float] = {}
        self.tyres = TyreModel()
        self.pit = PitLossModel()
        self.ghosts: dict[str, GhostCar] = {}
        self.current_lap = 0
        self.classification: list[dict] = []
        self.prev_classification: list[dict] = []
        self.results: list[dict] = []
        self.finished = False
        self.sc_per_lap = DEFAULT_SC_PER_LAP
        # detector memory
        self.last_rec_lap: dict[str, int] = {}
        self.flags: set = set()

    # ------------------------------------------------------------------ init
    def init(self, payload):
        self.total_laps = int(payload["total_laps"])
        self.event_name = payload.get("event_name", "")
        self.team_drivers = list(payload["team_drivers"])
        self.drivers = {d["abbr"]: d for d in payload["drivers"]}
        self.pit = PitLossModel(self.event_name)
        self.sc_per_lap = lookup(SC_PER_LAP, self.event_name, DEFAULT_SC_PER_LAP)
        for d in self.team_drivers:
            self.ghosts[d] = GhostCar(driver=d)
        self.meta = {k: payload.get(k) for k in (
            "year", "round", "event_name", "country", "circuit", "total_laps", "team", "team_color",
            "team_drivers", "drivers", "circuit_outline", "compounds",
        )}

    # ------------------------------------------------------------------ helpers
    def real(self, lap, driver) -> RealLap | None:
        return self.laps.get(lap, {}).get(driver)

    def track_label(self, lap=None):
        return status_label(self.track.get(lap or self.current_lap, "1"))

    def raining(self, lap=None):
        return bool(self.weather.get(lap or self.current_lap, {}).get("rain"))

    def offset(self, driver):
        return self.offsets.get(driver, 0.0)

    def is_clean(self, r: RealLap, median_lap):
        return (
            r.lap > 1 and r.lap_time is not None and not r.pit_in and not r.pit_out
            and set(r.track) <= {"1", "2"} and r.compound in DRY + WET and r.age > 0
            and median_lap is not None and r.lap_time < median_lap * 1.07
        )

    # ------------------------------------------------------------------ main update
    def advance(self, payload):
        """Ingest one lap of the real race, update models, move the ghosts."""
        lap = int(payload["lap"])
        self.current_lap = lap
        rows = {row["d"]: RealLap.from_row(lap, row) for row in payload["rows"]}
        self.laps[lap] = rows
        self.track[lap] = payload.get("track_status") or "1"
        self.weather[lap] = payload.get("weather") or self.weather.get(lap - 1, {})
        self.race_control[lap] = payload.get("race_control") or []

        valid = [r.lap_time for r in rows.values() if r.lap_time and not r.pit_in and not r.pit_out]
        median_lap = statistics.median(valid) if valid else None
        if median_lap is not None:
            self.lap_median[lap] = median_lap
        clean = [r for r in rows.values() if self.is_clean(r, median_lap)]

        # 1. tyre model: degradation relative to this lap's field
        if len(clean) >= 5:
            field_median = statistics.median(r.lap_time for r in clean)
            for r in clean:
                self.tyres.add(r.driver, r.stint, r.compound, r.age, r.lap_time - field_median)
            self.tyres.refit()

        # 2. field reference pace for this lap
        wet = self.raining(lap)
        basis = clean if len(clean) >= 3 else [
            r for r in rows.values() if r.lap_time and not r.pit_in and not r.pit_out
        ]
        if basis:
            self.field_ref[lap] = statistics.median(
                r.lap_time - self.tyres.effect(r.compound, r.age, wet) for r in basis
            )
        elif lap - 1 in self.field_ref:
            self.field_ref[lap] = self.field_ref[lap - 1]

        # 3. driver pace offsets
        for r in clean:
            if lap in self.field_ref:
                resid = r.lap_time - self.tyres.effect(r.compound, r.age, wet) - self.field_ref[lap]
                samples = self.offset_samples.setdefault(r.driver, [])
                samples.append(resid)
                self.offsets[r.driver] = statistics.median(samples[-15:])

        # 4. pit loss from completed green-flag stops (in-lap lap-1, out-lap lap)
        for r in rows.values():
            prev = self.real(lap - 1, r.driver)
            if r.pit_out and prev and prev.pit_in and prev.lap_time and r.lap_time:
                if not is_neutralised(prev.track + r.track) and lap - 1 in self.field_ref and lap in self.field_ref:
                    expected = (
                        self.field_ref[lap - 1] + self.tyres.effect(prev.compound, prev.age)
                        + self.field_ref[lap] + self.tyres.effect(r.compound, r.age)
                        + 2 * self.offset(r.driver)
                    )
                    self.pit.add(prev.lap_time + r.lap_time - expected)

        # 5. ghosts
        pitting_now = []
        for d in self.team_drivers:
            g = self.ghosts[d]
            if g.retired:
                continue
            if g.control == "mirror":
                self._mirror(g, rows.get(d), lap)
            else:
                self._simulate(g, rows.get(d), lap, pitting_now)

        # 6. classification (positions, gaps) with ghosts in place of the real team cars
        self.prev_classification = self.classification
        self.classification = self._classify(lap)
        for entry in self.classification:
            g = self.ghosts.get(entry["driver"])
            if g and g.history and g.history[-1]["lap"] == lap:
                g.history[-1].update({
                    "position": entry["position"], "gap_ahead": entry.get("interval"),
                    "ahead": entry.get("ahead"), "gap_leader": entry.get("gap_leader"),
                })

        if payload.get("final"):
            self.finished = True
            self.results = payload.get("results") or []

    # ------------------------------------------------------------------ ghosts
    def _mirror(self, g: GhostCar, r: RealLap | None, lap):
        if r is None or r.time is None:
            if lap < self.total_laps - 2:
                g.retired = True
            return
        pitted = r.pit_in
        if r.pit_out and g.compound != r.compound and g.lap:
            g.stops.append({"lap": lap - 1, "from": g.compound, "to": r.compound, "track": self.track_label(lap - 1)})
        g.compound, g.age, g.stint = r.compound, r.age, r.stint
        g.used.add(r.compound)
        g.last_lap_time = r.lap_time if r.lap_time else (r.time - g.time if g.time else None)
        g.time, g.lap = r.time, lap
        self._record(g, lap, r, pitted)

    def take_control(self, driver):
        g = self.ghosts[driver]
        if g.control != "user":
            g.control = "user"
            g.took_control_lap = self.current_lap

    def _simulate(self, g: GhostCar, r: RealLap | None, lap, pitting_now):
        ref = self.field_ref.get(lap)
        if ref is None or g.time is None:
            return
        track = self.track_label(lap)
        neutral = track in ("SC", "VSC", "VSC_ENDING", "RED")
        damp = 0.3 if neutral else 1.0
        delta, wear = PACE_MODES.get(g.pace_mode, PACE_MODES["normal"])
        g.age += wear
        wet = self.raining(lap)
        field_lap = self.lap_median.get(lap)
        own_lap_ok = (r is not None and r.lap_time and not r.pit_in and not r.pit_out
                      and (field_lap is None or r.lap_time <= field_lap + 3.0))  # not a damaged/incident lap
        if neutral and own_lap_ok:
            # Under SC/VSC lap times depend on where a car was when it was deployed, not on
            # tyres; the real car's own neutralised lap is the best baseline.
            lap_time = r.lap_time
        elif neutral and field_lap is not None:
            lap_time = field_lap
        else:
            lap_time = ref + (self.offset(g.driver) + self.tyres.effect(g.compound, g.age, wet) + delta) * damp

        pitted = False
        if g.pending_pit and g.pending_pit["lap"] <= lap:
            loss = self.pit.loss(track)
            if pitting_now:  # team-mate is already in the box this lap
                loss += DOUBLE_STACK
            lap_time += loss
            pitting_now.append(g.driver)
            g.stops.append({"lap": lap, "from": g.compound, "to": g.pending_pit["compound"], "track": track,
                            "loss": round(loss, 2)})
            g.compound = g.pending_pit["compound"]
            g.used.add(g.compound)
            g.age = 0.0
            g.stint += 1
            g.pending_pit = None
            pitted = True

        new_time = g.time + lap_time
        new_time = self._interact(g, lap, new_time, lap_time, track, pitted)
        g.last_lap_time = new_time - g.time
        g.time, g.lap = new_time, lap
        self._record(g, lap, r, pitted)

    def _interact(self, g: GhostCar, lap, new_time, lap_time, track, pitted):
        """Traffic and safety-car bunching against the car directly ahead."""
        neutral = track in ("SC", "VSC", "VSC_ENDING", "RED")
        others = self._times_at(lap, exclude=g.driver)
        ahead = [(t, d) for d, t in others.items() if t < new_time]
        if track == "SC" and ahead:  # a VSC freezes gaps; only a full safety car bunches the field
            t_ahead, _ = max(ahead)
            gap = new_time - t_ahead
            if gap > SC_GAP:
                return t_ahead + max(SC_GAP, gap * 0.4)
            return new_time
        if pitted or neutral:
            return new_time
        # Did we just pass the car that was ahead of us last lap?
        prev = self._times_at(lap - 1, exclude=g.driver)
        prev_ahead = [(t, d) for d, t in prev.items() if g.time is not None and t < g.time]
        if not prev_ahead:
            return new_time
        _, rival = max(prev_ahead)
        rival_now = others.get(rival)
        rival_lap = self.real(lap, rival)
        if rival_now is None or rival_now <= new_time or (rival_lap and rival_lap.pit_in):
            return new_time
        rival_lap_time = rival_now - prev[rival]
        if rival_lap_time - lap_time < OVERTAKE_MARGIN:
            g.held_up_laps += 1
            return rival_now + HELD_GAP
        return new_time

    def _times_at(self, lap, exclude=None):
        times = {}
        for d, r in self.laps.get(lap, {}).items():
            if d in self.ghosts or d == exclude or r.time is None:
                continue
            times[d] = r.time
        for d, g in self.ghosts.items():
            if d == exclude or g.retired:
                continue
            entry = next((h for h in g.history if h["lap"] == lap), None)
            if entry:
                times[d] = entry["time"]
        return times

    def _record(self, g: GhostCar, lap, r: RealLap | None, pitted):
        g.history.append({
            "lap": lap, "time": g.time, "lap_time": g.last_lap_time, "compound": g.compound,
            "age": round(g.age, 1), "pitted": pitted, "pace_mode": g.pace_mode, "control": g.control,
            "real_position": r.position if r else None, "real_lap_time": r.lap_time if r else None,
            "real_compound": r.compound if r else None, "real_pitted": r.pit_in if r else False,
            "track": self.track_label(lap),
        })

    # ------------------------------------------------------------------ classification
    def _classify(self, lap):
        """Order the field at the end of `lap` (ghosts replace the real team cars)."""
        running, behind = [], []
        last_seen = {}
        for l in range(max(1, lap - 3), lap + 1):
            for d, r in self.laps.get(l, {}).items():
                if r.time is not None:
                    last_seen[d] = (l, r.time)
        for d in self.drivers:
            if d in self.ghosts:
                g = self.ghosts[d]
                if g.retired or g.time is None:
                    behind.append({"driver": d, "laps": g.lap, "time": g.time or 0, "status": "OUT"})
                else:
                    running.append({"driver": d, "laps": g.lap, "time": g.time, "status": "RUN"})
                continue
            r = self.real(lap, d)
            if r and r.time is not None:
                running.append({"driver": d, "laps": lap, "time": r.time, "status": "PIT" if r.pit_in else "RUN"})
            else:
                l, t = last_seen.get(d, (0, 0))
                status = "LAPPED" if lap >= self.total_laps - 2 and l >= lap - 2 and l > 0 else "OUT"
                behind.append({"driver": d, "laps": l, "time": t, "status": status})
        running.sort(key=lambda e: e["time"])
        behind.sort(key=lambda e: (e["status"] == "OUT", -e["laps"], e["time"]))
        order = running + behind
        leader_time = running[0]["time"] if running else None
        out = []
        for i, e in enumerate(order):
            entry = {**e, "position": i + 1, "ghost": e["driver"] in self.ghosts}
            if e["status"] in ("RUN", "PIT") and leader_time is not None:
                entry["gap_leader"] = round(e["time"] - leader_time, 3)
                if i > 0 and order[i - 1]["status"] in ("RUN", "PIT"):
                    entry["interval"] = round(e["time"] - order[i - 1]["time"], 3)
                    entry["ahead"] = order[i - 1]["driver"]
            out.append(entry)
        for i, entry in enumerate(out[:-1]):
            if out[i + 1].get("interval") is not None:
                entry["behind"] = out[i + 1]["driver"]
                entry["gap_behind"] = out[i + 1]["interval"]
        return out

    def position_of(self, driver):
        return next((e["position"] for e in self.classification if e["driver"] == driver), None)

    def entry(self, driver):
        return next((e for e in self.classification if e["driver"] == driver), None)

    # ------------------------------------------------------------------ car view used by projections
    def car_state(self, driver):
        """Compound / age / time / stops for any car at the current lap."""
        lap = self.current_lap
        if driver in self.ghosts:
            g = self.ghosts[driver]
            if g.retired or g.time is None:
                return None
            return {"driver": driver, "time": g.time, "compound": g.compound, "age": g.age,
                    "used": set(g.used), "stops": len(g.stops), "ghost": True,
                    "pace_mode": g.pace_mode, "pending_pit": g.pending_pit, "in_pit": False}
        r = self.real(lap, driver)
        if r is None or r.time is None:
            return None
        used = {x.compound for l in range(1, lap + 1) if (x := self.real(l, driver)) and x.compound}
        stops = sum(1 for l in range(1, lap + 1) if (x := self.real(l, driver)) and x.pit_in)
        return {"driver": driver, "time": r.time, "compound": r.compound, "age": r.age, "used": used,
                "stops": stops, "ghost": False, "pace_mode": "normal", "pending_pit": None, "in_pit": r.pit_in}

    def wet_race(self):
        return any(g.compound in WET for g in self.ghosts.values()) or self.raining()
