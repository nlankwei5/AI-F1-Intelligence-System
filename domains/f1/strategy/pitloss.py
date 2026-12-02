"""Pit-stop time loss: a circuit prior, refined by stops observed in the race."""

import statistics

from ..constants import DEFAULT_PIT_LOSS, PIT_LOSS_PRIORS, lookup

SC_FACTOR = 0.55   # pitting under a safety car costs roughly half
VSC_FACTOR = 0.65
PRIOR_WEIGHT = 3
DOUBLE_STACK = 3.0  # second car waits while the first is serviced


class PitLossModel:
    def __init__(self, event_name=""):
        self.prior = lookup(PIT_LOSS_PRIORS, event_name, DEFAULT_PIT_LOSS)
        self.samples: list[float] = []

    def add(self, loss):
        # ignore slow stops / penalties / garage visits
        if 0.5 * self.prior < loss < 1.6 * self.prior:
            self.samples.append(float(loss))

    @property
    def green(self):
        if not self.samples:
            return self.prior
        n = len(self.samples)
        return (statistics.median(self.samples) * n + self.prior * PRIOR_WEIGHT) / (n + PRIOR_WEIGHT)

    def loss(self, track="GREEN"):
        if track == "SC":
            return self.green * SC_FACTOR
        if track in ("VSC", "VSC_ENDING"):
            return self.green * VSC_FACTOR
        return self.green

    def summary(self):
        return {"green": round(self.green, 2), "prior": self.prior, "observed_stops": len(self.samples),
                "under_sc": round(self.loss("SC"), 2), "under_vsc": round(self.loss("VSC"), 2)}
