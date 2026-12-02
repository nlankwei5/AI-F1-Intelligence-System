"""
Stream processor: consumes the runner's messages and drives the decision loop.

For each "step" message:
  1. apply decisions the user has taken since the last step
  2. let the domain pack update its state  (features, models, events, options)
  3. persist the step, events and recommendations; expire stale ones
  4. pause the session if a decision is now waiting (pause_on_decision)
  5. push everything to browsers over WebSockets
  6. queue AI briefings for new recommendations

Domain state lives in memory, but every step is logged (StepRecord), so after a
restart the processor rebuilds a session's state by replaying its log together
with the decisions. That replay is deterministic: same steps + same decisions
give the same state.
"""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor

from django.db import close_old_connections, connections, transaction
from django.utils import timezone

from .models import Decision, Entity, Event, Outcome, Recommendation, Session, StepRecord
from .packs import all_packs, get_pack, topic_for
from .realtime import apush
from .serializers import EventSerializer, RecommendationSerializer

log = logging.getLogger(__name__)


class Processor:
    def __init__(self):
        self.states: dict[str, object] = {}

    # ------------------------------------------------------------------ helpers
    def topics(self):
        return [topic_for(name, ch) for name, pack in all_packs().items() for ch in pack.channels]

    @staticmethod
    def parse_topic(topic: str):
        domain, _, channel = topic.rpartition(".")
        return domain, channel

    def rebuild(self, session: Session):
        """Recreate in-memory state from the step log and the decisions."""
        pack = get_pack(session.domain)
        state = pack.new_state(session)
        decisions = list(Decision.objects.filter(session=session, applied_step__isnull=False).order_by("applied_step", "created_at"))
        for record in StepRecord.objects.filter(session=session).order_by("step", "id"):
            for d in [d for d in decisions if d.applied_step == record.step]:
                pack.apply_decision(state, d)
            pack.process_step(state, record.payload, live=False)
        if decisions or session.current_step:
            log.info("Rebuilt state for %s at step %s", session.id, session.current_step)
        return state

    def state_for(self, session: Session):
        key = str(session.id)
        if key not in self.states:
            self.states[key] = self.rebuild(session)
        return self.states[key]

    # ------------------------------------------------------------------ handling
    def handle(self, topic: str, key: str, value: dict) -> list[tuple[str, str, object]]:
        """Synchronous (ORM) handling. Returns realtime pushes: (session_id, kind, data)."""
        domain, channel = self.parse_topic(topic)
        try:
            session = Session.objects.get(id=value.get("session_id") or key)
        except Session.DoesNotExist:
            log.warning("Message for unknown session %s", key)
            return []
        if session.status in (Session.Status.FINISHED, Session.Status.FAILED):
            return []
        pack = get_pack(domain)
        sid = str(session.id)

        if channel != "step":
            return [(sid, kind, data) for kind, data in pack.handle_aux(session, channel, value)]

        if value.get("type") == "error":
            session.status = Session.Status.FAILED
            session.error = value.get("error", "unknown error")
            session.save(update_fields=["status", "error"])
            return [(sid, "status", self.status_payload(session))]

        step = int(value["step"])
        if step <= session.current_step and StepRecord.objects.filter(session=session, step=step).exists():
            return []  # duplicate delivery (e.g. runner resumed)

        try:
            return self.handle_step(session, pack, value, step)
        except Exception as exc:  # keep the processor alive; fail just this session
            log.exception("Step %s failed for %s", step, sid)
            session.status = Session.Status.FAILED
            session.error = f"Processing step {step}: {exc}"
            session.save(update_fields=["status", "error"])
            self.states.pop(sid, None)
            return [(sid, "status", self.status_payload(session))]

    def handle_step(self, session, pack, value, step):
        sid = str(session.id)
        state = self.state_for(session)
        pushes: list[tuple[str, str, object]] = []

        # 1. decisions taken since the last step
        for decision in Decision.objects.filter(session=session, applied_step__isnull=True).order_by("created_at"):
            for spec in pack.apply_decision(state, decision) or []:
                ev = self._create_event(session, step, spec)
                pushes.append((sid, "event", EventSerializer(ev).data))
            decision.applied_step = step
            decision.save(update_fields=["applied_step"])

        # 2. domain logic
        result = pack.process_step(state, value)

        # 3. persistence
        new_recs = []
        with transaction.atomic():
            StepRecord.objects.create(session=session, step=step, kind=value.get("type", "step"), payload=value)
            pack.persist_step(session, state, value)
            for spec in result.entities:
                Entity.objects.update_or_create(
                    session=session, key=spec.key,
                    defaults={"label": spec.label, "controlled": spec.controlled, "meta": spec.meta},
                )
            events = [self._create_event(session, step, spec) for spec in result.events]
            pushes += [(sid, "event", EventSerializer(ev).data) for ev in events]

            # expire recommendations nobody answered in time
            for rec in Recommendation.objects.filter(session=session, status=Recommendation.Status.PENDING, expires_step__lte=step):
                rec.status = Recommendation.Status.EXPIRED
                rec.save(update_fields=["status"])
                Decision.objects.create(
                    session=session, entity=rec.entity, recommendation=rec, step=step,
                    option_key="", action={"type": "none"}, source=Decision.Source.TIMEOUT,
                    followed_recommendation=False, applied_step=step,
                )
                pushes.append((sid, "recommendation", RecommendationSerializer(rec).data))

            for spec in result.recommendations:
                entity = Entity.objects.get(session=session, key=spec.entity)
                superseded = Recommendation.objects.filter(session=session, entity=entity, status=Recommendation.Status.PENDING)
                for old in superseded:
                    old.status = Recommendation.Status.SUPERSEDED
                    old.save(update_fields=["status"])
                    pushes.append((sid, "recommendation", RecommendationSerializer(old).data))
                rec = Recommendation.objects.create(
                    session=session, entity=entity, step=step, expires_step=step + spec.expires_in,
                    event=events[spec.event_index] if spec.event_index is not None else None,
                    kind=spec.kind, title=spec.title, summary=spec.summary, options=spec.options,
                    recommended_key=spec.recommended_key, confidence=spec.confidence,
                )
                new_recs.append(rec)
                pushes.append((sid, "recommendation", RecommendationSerializer(rec).data))

            session.refresh_from_db(fields=["status", "pause_on_decision", "speed"])
            session.current_step = step
            if result.snapshot:
                session.snapshot = result.snapshot
            if result.meta:
                session.meta = {**session.meta, **result.meta}
            if result.title:
                session.title = result.title
            if result.total_steps is not None:
                session.total_steps = result.total_steps
            if session.status == Session.Status.LOADING:
                session.status = Session.Status.RUNNING
                session.started_at = timezone.now()
            if new_recs and session.pause_on_decision and session.status == Session.Status.RUNNING:
                session.status = Session.Status.AWAITING_DECISION

            if result.finished:
                self._finish(session, pack, state)
            session.save()

        if result.snapshot:
            pushes.append((sid, "snapshot", result.snapshot))
        pushes += [(sid, kind, data) for kind, data in result.pushes]
        pushes.append((sid, "status", self.status_payload(session)))
        if result.finished:
            pushes.append((sid, "debrief", session.meta.get("debrief", {})))
            self.states.pop(sid, None)

        # 6. AI briefings (async, outside the transaction)
        if new_recs:
            from analytics.tasks import generate_briefing

            for rec in new_recs:
                try:
                    generate_briefing.delay(str(rec.id))
                except Exception:  # broker down: briefings are a nice-to-have
                    log.warning("Could not queue briefing for %s", rec.id)
        return pushes

    def _create_event(self, session, step, spec):
        entity = Entity.objects.filter(session=session, key=spec.entity).first() if spec.entity else None
        return Event.objects.create(
            session=session, entity=entity, step=step, kind=spec.kind, severity=spec.severity,
            title=spec.title, detail=spec.detail, payload=spec.payload,
        )

    def _finish(self, session, pack, state):
        for rec in Recommendation.objects.filter(session=session, status=Recommendation.Status.PENDING):
            rec.status = Recommendation.Status.EXPIRED
            rec.save(update_fields=["status"])
        decisions = list(Decision.objects.filter(session=session).select_related("entity", "recommendation"))
        debrief, outcomes = pack.finalize(state, decisions)
        for decision in decisions:
            spec = outcomes.get(str(decision.id))
            if spec:
                Outcome.objects.update_or_create(
                    decision=decision,
                    defaults={"evaluated_step": session.current_step, "actual": spec.actual,
                              "within_prediction": spec.within_prediction, "summary": spec.summary},
                )
        session.meta = {**session.meta, "debrief": debrief}
        session.status = Session.Status.FINISHED
        session.finished_at = timezone.now()

    @staticmethod
    def status_payload(session):
        return {
            "status": session.status, "current_step": session.current_step,
            "total_steps": session.total_steps, "speed": session.speed,
            "pause_on_decision": session.pause_on_decision, "error": session.error,
        }

    # ------------------------------------------------------------------ loop
    async def consume(self, bus, topics=None):
        """Consume forever. All ORM work runs on one worker thread, in order."""
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="processor")
        loop = asyncio.get_running_loop()

        def work(topic, key, value):
            close_old_connections()  # long-running worker: drop broken/stale DB connections
            return self.handle(topic, key, value)

        try:
            async for topic, key, value in bus.messages(topics or self.topics()):
                pushes = await loop.run_in_executor(executor, work, topic, key, value)
                for sid, kind, data in pushes:
                    try:
                        await apush(sid, kind, data)
                    except Exception:
                        log.warning("Realtime push failed (%s)", kind)
        finally:
            executor.submit(connections.close_all).result()
            executor.shutdown()
