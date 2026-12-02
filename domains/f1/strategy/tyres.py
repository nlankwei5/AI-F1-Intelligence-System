"""
Tyre model: time cost of a compound at a given tyre age, relative to a
'zero-effect' reference tyre.

    effect(c, age) = offset_c + slope_c * age + CLIFF_K * max(0, age - life_c)^2

Offsets and cliff lives come from priors. Degradation slopes are learned live
from the race itself with a pooled *within-stint* regression: each stint's lap
times are centred on their own mean, so driver and car pace cancel out and only
the time lost per lap of tyre age is left. The learned slope is shrunk towards
the prior until enough laps have been seen.
"""

from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

PRIORS = {
    #               offset  slope   life
    "SOFT":         (-0.55, 0.095, 20),
    "MEDIUM":       (0.00, 0.060, 30),
    "HARD":         (0.40, 0.040, 42),
    "INTERMEDIATE": (0.00, 0.050, 35),
    "WET":          (0.80, 0.040, 45),
}
CLIFF_K = 0.02
PRIOR_WEIGHT = 60  # laps of evidence the prior is worth
WET_PENALTY = {"dry_on_wet_track": 6.0, "wet_on_dry_track": 3.5}


class TyreModel:
    def __init__(self):
        self.samples: dict[tuple, list[tuple[float, float]]] = defaultdict(list)  # (driver, stint, compound) -> [(age, y)]
        self.slope = {c: p[1] for c, p in PRIORS.items()}
        self.slope_sd = {c: p[1] * 0.35 for c, p in PRIORS.items()}
        self.n = {c: 0 for c in PRIORS}
        self.offset = {c: p[0] for c, p in PRIORS.items()}
        self.offset_n = {c: 0 for c in PRIORS}

    # ------------------------------------------------------------------ learning
    def add(self, driver, stint, compound, age, y):
        """y = lap time minus the lap's field reference (removes fuel, track evolution, SC)."""
        if compound in PRIORS:
            self.samples[(driver, stint, compound)].append((float(age), float(y)))

    def refit(self):
        by_compound = defaultdict(lambda: ([], []))
        for (_, _, compound), pts in self.samples.items():
            if len(pts) < 3:
                continue
            ages = np.array([p[0] for p in pts])
            ys = np.array([p[1] for p in pts])
            # drop outliers inside a stint (traffic, mistakes)
            keep = np.abs(ys - np.median(ys)) < 1.5
            if keep.sum() < 3:
                continue
            ages, ys = ages[keep], ys[keep]
            xs, rs = by_compound[compound]
            xs.extend(ages - ages.mean())
            rs.extend(ys - ys.mean())
        for compound, (xs, rs) in by_compound.items():
            xs, rs = np.array(xs), np.array(rs)
            sxx = float((xs**2).sum())
            n = len(xs)
            if n < 6 or sxx < 1e-6:
                continue
            fitted = float((xs * rs).sum() / sxx)
            resid = rs - fitted * xs
            se = math.sqrt(max(float((resid**2).sum()) / max(n - 2, 1), 1e-6) / sxx)
            prior = PRIORS[compound][1]
            w = n / (n + PRIOR_WEIGHT)
            self.slope[compound] = float(np.clip(w * fitted + (1 - w) * prior, 0.0, 0.35))
            self.slope_sd[compound] = float(max(w * se + (1 - w) * prior * 0.35, 0.005))
            self.n[compound] = n
        self._refit_offsets()

    def _refit_offsets(self):
        """Compound pace offsets vs MEDIUM, from drivers who have run both (their own pace cancels out)."""
        level = defaultdict(dict)  # driver -> compound -> mean(y - slope*age)
        for (driver, _, compound), pts in self.samples.items():
            if len(pts) < 3:
                continue
            vals = [y - self.slope[compound] * a for a, y in pts]
            prev = level[driver].get(compound)
            level[driver][compound] = float(np.median(vals)) if prev is None else (prev + float(np.median(vals))) / 2
        for compound in ("SOFT", "HARD"):
            diffs = [lv[compound] - lv["MEDIUM"] for lv in level.values() if compound in lv and "MEDIUM" in lv]
            n = len(diffs)
            if n:
                w = n / (n + 4)
                learned = float(np.clip(np.median(diffs), -2.0, 2.0))
                self.offset[compound] = w * learned + (1 - w) * PRIORS[compound][0]
                self.offset_n[compound] = n

    # ------------------------------------------------------------------ queries
    def life(self, compound):
        base_slope = PRIORS.get(compound, PRIORS["MEDIUM"])[1]
        life = PRIORS.get(compound, PRIORS["MEDIUM"])[2]
        # tyres that wear faster than usual fall off earlier (bounded: low wear does not mean infinite life)
        ratio = math.sqrt(base_slope / max(self.slope.get(compound, base_slope), 1e-3))
        return life * min(max(ratio, 0.6), 1.5)

    def effect(self, compound, age, wet_track=False):
        offset = self.offset.get(compound, 0.0)
        slope = self.slope.get(compound, PRIORS["MEDIUM"][1])
        cliff = max(0.0, age - self.life(compound))
        value = offset + slope * age + CLIFF_K * cliff * cliff
        wet_tyre = compound in ("INTERMEDIATE", "WET")
        if wet_track and not wet_tyre:
            value += WET_PENALTY["dry_on_wet_track"]
        elif not wet_track and wet_tyre:
            value += WET_PENALTY["wet_on_dry_track"]
        return value

    def cumulative(self, compound, max_age, wet_track=False):
        """E[a] = sum of effect for ages 1..a (E[0] = 0), for fast stint sums."""
        ages = np.arange(1, max_age + 1)
        eff = np.array([self.effect(compound, a, wet_track) for a in ages])
        return np.concatenate([[0.0], np.cumsum(eff)])

    def summary(self):
        return {
            c: {"offset": round(self.offset[c], 3), "slope": round(self.slope[c], 4), "slope_sd": round(self.slope_sd[c], 4),
                "life": round(self.life(c), 1), "laps_observed": self.n[c]}
            for c in PRIORS
        }
