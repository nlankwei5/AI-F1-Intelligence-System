"""Unit tests for the F1 strategy models and ghost cars (pure Python, no DB)."""

from types import SimpleNamespace

import numpy as np
from django.test import SimpleTestCase

from domains.f1 import advisor
from domains.f1.detectors import detect
from domains.f1.pack import F1Pack
from domains.f1.state import RaceState
from domains.f1.strategy.pitloss import PitLossModel
from domains.f1.strategy.projection import best_plan, simulate
from domains.f1.strategy.tyres import TyreModel

from .synthetic import steps


def run(until=None, decisions=None, **kw):
    """Play synthetic steps into a RaceState; decisions = {lap: (driver, action)} applied after that lap."""
    pack = F1Pack()
    state = RaceState({"year": 2024, "round": 1, "team": "Alpha"})
    all_events, all_triggers = [], []
    for payload in steps(**kw):
        if until is not None and payload["step"] > until:
            break
        if payload["type"] == "init":
            state.init(payload)
            continue
        state.advance(payload)
        events, triggers = detect(state)
        all_events += events
        all_triggers += triggers
        for lap, (driver, action) in (decisions or {}).items():
            if lap == state.current_lap:
                pack.apply_decision(state, SimpleNamespace(action=action, entity=SimpleNamespace(key=driver), id="x"))
    return state, all_events, all_triggers


class TyreModelTests(SimpleTestCase):
    def test_learns_degradation_and_ignores_driver_pace(self):
        model = TyreModel()
        rng = np.random.default_rng(0)
        for driver in range(10):
            pace = driver * 0.3  # different car speeds must not leak into the slope
            for age in range(1, 20):
                model.add(driver, 1, "MEDIUM", age, pace + 0.08 * age + rng.normal(0, 0.05))
        model.refit()
        self.assertAlmostEqual(model.slope["MEDIUM"], 0.08 * 190 / 250 + 0.06 * 60 / 250, delta=0.01)
        self.assertGreater(model.n["MEDIUM"], 100)

    def test_cliff_after_tyre_life(self):
        model = TyreModel()
        life = model.life("SOFT")
        before = model.effect("SOFT", life) - model.effect("SOFT", life - 1)
        after = model.effect("SOFT", life + 8) - model.effect("SOFT", life + 7)
        self.assertGreater(after, before * 2)


class PitLossTests(SimpleTestCase):
    def test_prior_then_observed(self):
        m = PitLossModel("Miami Grand Prix")
        self.assertEqual(m.green, 20.5)
        for x in (24.0, 24.2, 23.8, 24.0):
            m.add(x)
        self.assertAlmostEqual(m.green, (24.0 * 4 + 20.5 * 3) / 7)  # median of 4 stops blended with prior (weight 3)
        self.assertLess(m.loss("SC"), m.green * 0.6)
        m.add(80)  # drive-through / slow stop: ignored
        self.assertEqual(len(m.samples), 4)


class GhostCarTests(SimpleTestCase):
    def test_ghost_mirrors_reality_until_a_decision(self):
        state, _, _ = run(until=10)
        for d in ("D03", "D04"):
            g = state.ghosts[d]
            real = state.real(10, d)
            self.assertEqual(g.control, "mirror")
            self.assertAlmostEqual(g.time, real.time)
            self.assertEqual(state.position_of(d), real.position)

    def test_pit_decision_costs_about_one_pit_loss(self):
        base, _, _ = run(until=11)
        state, _, _ = run(until=11, decisions={10: ("D03", {"type": "pit", "compound": "HARD"})})
        g = state.ghosts["D03"]
        self.assertEqual(g.compound, "HARD")
        self.assertEqual(g.stops[-1]["lap"], 11)
        lost = g.time - base.ghosts["D03"].time
        self.assertGreater(lost, state.pit.green * 0.7)
        self.assertLess(lost, state.pit.green * 1.3)
        self.assertEqual(g.control, "user")
        self.assertEqual(base.ghosts["D04"].time, state.ghosts["D04"].time)  # team-mate untouched

    def test_pitting_under_safety_car_is_cheaper(self):
        green, _, _ = run(until=13, decisions={11: ("D03", {"type": "pit", "compound": "HARD"})}, sc_lap=None)
        green_base, _, _ = run(until=13, decisions={11: ("D03", {"type": "stay_out"})}, sc_lap=None)
        sc, _, _ = run(until=16, decisions={14: ("D03", {"type": "pit", "compound": "HARD"})}, sc_lap=15)
        sc_base, _, _ = run(until=16, decisions={14: ("D03", {"type": "stay_out"})}, sc_lap=15)
        green_cost = green.ghosts["D03"].time - green_base.ghosts["D03"].time
        sc_cost = sc.ghosts["D03"].time - sc_base.ghosts["D03"].time
        self.assertLess(sc_cost, green_cost * 0.75)

    def test_pace_modes_trade_time_for_tyres(self):
        push, _, _ = run(until=14, decisions={5: ("D03", {"type": "pace", "mode": "push"})})
        save, _, _ = run(until=14, decisions={5: ("D03", {"type": "pace", "mode": "save"})})
        self.assertLess(push.ghosts["D03"].time, save.ghosts["D03"].time)
        self.assertGreater(push.ghosts["D03"].age, save.ghosts["D03"].age)


class DetectionAndAdviceTests(SimpleTestCase):
    def test_safety_car_triggers_a_recommendation_for_both_cars(self):
        state, events, triggers = run(until=15, sc_lap=15)
        self.assertTrue(any(e.kind == "safety_car" for e in events))
        sc_triggers = [t for t in triggers if t.kind == "safety_car"]
        self.assertEqual({t.driver for t in sc_triggers}, {"D03", "D04"})
        spec = advisor.build(state, sc_triggers[0])
        keys = [o["key"] for o in spec.options]
        self.assertIn("STAY_OUT", keys)
        self.assertTrue(any(k.startswith("PIT_") for k in keys))
        self.assertTrue(0 <= spec.confidence <= 1)
        rec = spec.options[0]
        self.assertEqual(rec["key"], spec.recommended_key)
        proj = rec["projection"]
        self.assertLessEqual(proj["p10"], proj["median_position"])
        self.assertLessEqual(proj["median_position"], proj["p90"])
        self.assertAlmostEqual(sum(proj["distribution"].values()), 1.0, delta=0.01)

    def test_cheap_stop_under_sc_is_recommended_when_a_stop_is_still_needed(self):
        state, _, triggers = run(until=15, sc_lap=15)
        trig = next(t for t in triggers if t.kind == "safety_car" and t.driver == "D03")
        spec = advisor.build(state, trig)
        self.assertTrue(spec.recommended_key.startswith("PIT_"), spec.options)

    def test_pit_window_fires_once_per_stint(self):
        _, events, _ = run(sc_lap=None)
        windows = [e for e in events if e.kind == "pit_window" and e.entity == "D03"]
        self.assertLessEqual(len(windows), 2)

    def test_optimiser_respects_two_compound_rule(self):
        state, _, _ = run(until=8, sc_lap=None)
        plan = best_plan(state, state.car_state("D03"))
        self.assertTrue(plan.legal)
        self.assertTrue(plan.stops)
        self.assertNotEqual(plan.stops[0][1], "MEDIUM")  # must switch to a different dry compound

    def test_projection_is_reproducible(self):
        state, _, _ = run(until=12, sc_lap=None)
        plans = {"A": [], "B": [(13, "HARD")]}
        a = simulate(state, "D03", plans)
        b = simulate(state, "D03", plans)
        self.assertEqual(a["B"]["distribution"], b["B"]["distribution"])
