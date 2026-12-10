"""Engine integration tests: processor + API + runner, driven by the synthetic F1 race."""

import asyncio
from unittest import mock

from asgiref.sync import sync_to_async
from django.db import connections
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from domains.f1.models import GhostLap, LapRecord
from domains.f1.tests.synthetic import TEAM, race
from engine.bus import MemoryBus
from engine.models import Decision, Entity, Event, Outcome, Recommendation, Session, StepRecord
from engine.processor import Processor
from engine.runner import Runner
from ingestion.models import TelemetryData


def make_session(**kw):
    defaults = {"domain": "f1", "config": {"year": 2024, "round": 1, "team": TEAM}, "status": Session.Status.LOADING}
    return Session.objects.create(**{**defaults, **kw})


def feed(processor, session, messages, until=None):
    for m in messages:
        if until is not None and m.payload["step"] > until:
            break
        topic = f"f1.{m.channel}"
        processor.handle(topic, str(session.id), {**m.payload, "session_id": str(session.id)})


class ProcessorTests(TestCase):
    def setUp(self):
        self.msgs = race(sc_lap=15)
        self.processor = Processor()
        self.api = APIClient()

    def test_full_decision_loop(self):
        session = make_session(pause_on_decision=True)
        feed(self.processor, session, self.msgs, until=15)
        session.refresh_from_db()

        # init created entities, laps were persisted
        self.assertEqual(Entity.objects.filter(session=session, controlled=True).count(), 2)
        self.assertEqual(session.title, "2024 Synthetic Grand Prix - Alpha")
        self.assertEqual(LapRecord.objects.filter(session=session, lap=15).count(), 20)
        self.assertEqual(GhostLap.objects.filter(session=session).count(), 30)
        self.assertTrue(TelemetryData.objects.filter(session_id=str(session.id)).exists())

        # the safety car produced a pending recommendation and paused the session
        self.assertTrue(Event.objects.filter(session=session, kind="safety_car").exists())
        rec = Recommendation.objects.get(session=session, entity__key="D03", status="pending")
        self.assertEqual(session.status, Session.Status.AWAITING_DECISION)
        self.assertEqual(session.snapshot["lap"], 15)

        # decide via the API
        url = f"/api/v1/sessions/{session.id}/decide/"
        r = self.api.post(url, {"recommendation": str(rec.id), "option_key": rec.recommended_key}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(r.data["followed_recommendation"])
        r = self.api.post(url, {"recommendation": str(rec.id), "option_key": "STAY_OUT"}, format="json")
        self.assertEqual(r.status_code, 409)  # already decided
        other = Recommendation.objects.get(session=session, entity__key="D04", status="pending")
        self.api.post(url, {"entity": "D04", "action": {"type": "stay_out"}}, format="json")
        other.refresh_from_db()
        self.assertEqual(other.status, "decided")
        session.refresh_from_db()
        self.assertEqual(session.status, Session.Status.RUNNING)

        # manual call validation
        bad = self.api.post(url, {"entity": "D03", "action": {"type": "pit", "compound": "ULTRASOFT"}}, format="json")
        self.assertEqual(bad.status_code, 409)
        not_mine = self.api.post(url, {"entity": "D01", "action": {"type": "stay_out"}}, format="json")
        self.assertEqual(not_mine.status_code, 409)

        # the decisions take effect on the next lap
        feed(self.processor, session, [m for m in self.msgs if m.payload["step"] >= 16])
        session.refresh_from_db()
        self.assertEqual(session.status, Session.Status.FINISHED)
        ghost = GhostLap.objects.get(session=session, driver="D03", lap=16)
        self.assertTrue(ghost.pitted)
        self.assertEqual(ghost.control, "user")

        # debrief + outcomes
        r = self.api.get(f"/api/v1/sessions/{session.id}/debrief/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("D03", r.data["drivers"])
        self.assertEqual(r.data["decisions_made"], 2)
        self.assertTrue(Outcome.objects.filter(decision__session=session).exists())
        self.assertEqual(len(r.data["drivers"]["D03"]["lap_chart"]), 30)

    def test_state_rebuild_after_restart_is_identical(self):
        session = make_session(pause_on_decision=False)
        feed(self.processor, session, self.msgs, until=10)
        Decision.objects.create(session=session, entity=Entity.objects.get(session=session, key="D03"), step=10,
                                action={"type": "pit", "compound": "HARD"}, source="manual")
        feed(self.processor, session, [m for m in self.msgs if 11 <= m.payload["step"] <= 20])
        expected = self.processor.states[str(session.id)].ghosts["D03"].time

        restarted = Processor()
        rebuilt = restarted.rebuild(Session.objects.get(id=session.id))
        self.assertAlmostEqual(rebuilt.ghosts["D03"].time, expected)
        self.assertEqual(rebuilt.ghosts["D03"].control, "user")

    def test_unanswered_recommendations_expire_without_pausing(self):
        session = make_session(pause_on_decision=False)
        feed(self.processor, session, self.msgs, until=17)
        session.refresh_from_db()
        self.assertEqual(session.status, Session.Status.RUNNING)
        self.assertTrue(Recommendation.objects.filter(session=session, status="expired").exists())
        self.assertTrue(Decision.objects.filter(session=session, source="timeout").exists())

    def test_duplicate_steps_are_ignored(self):
        session = make_session()
        feed(self.processor, session, self.msgs, until=3)
        feed(self.processor, session, [m for m in self.msgs if m.payload["step"] == 3])
        self.assertEqual(StepRecord.objects.filter(session=session, step=3).count(), 1)


class ApiTests(TestCase):
    def setUp(self):
        self.api = APIClient()

    def test_create_session_validates_config(self):
        r = self.api.post("/api/v1/sessions/", {"domain": "f1", "config": {"year": 2024}}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.api.post("/api/v1/sessions/", {"domain": "f1", "config": {"year": 2024, "round": 6, "team": "McLaren"},
                                                "speed": 20}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["status"], "queued")
        self.assertEqual(r.data["speed"], 20)
        r = self.api.post("/api/v1/sessions/", {"domain": "logistics", "config": {}}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_controls(self):
        session = make_session(status=Session.Status.RUNNING)
        url = f"/api/v1/sessions/{session.id}/control/"
        self.assertEqual(self.api.post(url, {"action": "pause"}, format="json").data["status"], "paused")
        self.assertEqual(self.api.post(url, {"action": "resume"}, format="json").data["status"], "running")
        self.assertEqual(self.api.post(url, {"action": "speed", "speed": 60}, format="json").data["speed"], 60)
        self.assertEqual(self.api.post(url, {"action": "stop"}, format="json").data["status"], "failed")
        self.assertEqual(self.api.post(url, {"action": "resume"}, format="json").status_code, 409)

    def test_ask_falls_back_without_api_key(self):
        session = make_session(status=Session.Status.RUNNING)
        with self.settings(LLM_PROVIDER="none"):
            r = self.api.post(f"/api/v1/sessions/{session.id}/ask/", {"question": "Should we pit?"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["status"], "fallback")


class RunnerPipelineTests(TransactionTestCase):
    """Runner -> bus -> processor, end to end, with time compressed."""

    def test_runner_streams_a_whole_race(self):
        session = Session.objects.create(domain="f1", config={"year": 2024, "round": 1, "team": TEAM},
                                         speed=200, pause_on_decision=False)
        msgs = race(laps=12, sc_lap=6)

        async def go():
            bus = MemoryBus()
            processor = Processor()
            runner = Runner(bus)
            consumer = asyncio.create_task(processor.consume(bus, topics=["f1.step", "f1.telemetry"]))
            with mock.patch("domains.f1.pack.adapter.stream", return_value=iter(msgs)):
                await asyncio.wait_for(runner.run_session(str(session.id)), timeout=60)
            for _ in range(200):
                status = await sync_to_async(lambda: Session.objects.get(id=session.id).status)()
                if status == Session.Status.FINISHED:
                    break
                await asyncio.sleep(0.05)
            consumer.cancel()
            await asyncio.gather(consumer, return_exceptions=True)
            await sync_to_async(connections.close_all)()

        asyncio.run(go())
        session.refresh_from_db()
        self.assertEqual(session.status, Session.Status.FINISHED)
        self.assertEqual(session.current_step, 12)
        self.assertIn("debrief", session.meta)
