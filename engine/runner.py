"""
Session runner: plays a pack's adapter stream onto the bus in (scaled) real time.

- Picks up queued sessions and resumes active ones after a restart.
- Waits `delay / speed` between messages, re-reading speed every tick.
- Holds while the session is paused or awaiting a decision.
- Back-pressure: never sends step N (or its telemetry) until the processor has
  finished step N-1, so a slow processor never gets flooded.

Kept out of Celery on purpose: a replay is a long-lived, pausable stream, not a
fire-and-forget job, and it must not tie up a task worker for an hour.
"""

from __future__ import annotations

import asyncio
import logging

from asgiref.sync import sync_to_async
from django.db import OperationalError, close_old_connections

from .models import Session
from .packs import get_pack, topic_for
from .realtime import apush

log = logging.getLogger(__name__)

TICK = 0.1
_END = object()


@sync_to_async
def _load(session_id):
    close_old_connections()
    return Session.objects.filter(id=session_id).values("status", "speed", "current_step").first()


@sync_to_async
def _set_status(session_id, status, error=""):
    Session.objects.filter(id=session_id).update(status=status, error=error)


@sync_to_async
def _claimable():
    close_old_connections()
    return list(
        Session.objects.filter(status__in=[Session.Status.QUEUED, *Session.ACTIVE_STATUSES]).values_list("id", flat=True)
    )


class SessionStopped(Exception):
    pass


class Runner:
    def __init__(self, bus):
        self.bus = bus
        self.tasks: dict[str, asyncio.Task] = {}

    async def run_forever(self, poll=1.0):
        while True:
            try:
                claimable = await _claimable()
            except OperationalError as exc:  # database restarting: keep the runner alive
                log.warning("Runner: database unavailable (%s); retrying", exc.__class__.__name__)
                await sync_to_async(close_old_connections)()
                await asyncio.sleep(5)
                continue
            for sid in claimable:
                sid = str(sid)
                if sid not in self.tasks or self.tasks[sid].done():
                    self.tasks[sid] = asyncio.create_task(self.run_session(sid))
            await asyncio.sleep(poll)

    async def run_session(self, session_id: str):
        session = await sync_to_async(Session.objects.get)(id=session_id)
        pack = get_pack(session.domain)
        resuming = session.status in (Session.Status.RUNNING, Session.Status.PAUSED, Session.Status.AWAITING_DECISION)
        resume_after = session.current_step if resuming else -1
        if not resuming:
            await _set_status(session_id, Session.Status.LOADING)
            await apush(session_id, "status", {"status": "loading", "current_step": 0})
        log.info("Runner: starting %s (%s)%s", session_id, session.title,
                 f", resuming after step {resume_after}" if resume_after >= 0 else "")

        stream = pack.stream(session)
        try:
            while True:
                msg = await asyncio.to_thread(next, stream, _END)
                if msg is _END:
                    break
                step = int(msg.payload.get("step", 0))
                if step <= resume_after:
                    continue  # already processed before a restart
                if step > 0:
                    await self._gate(session_id, step)
                    await self._sleep(session_id, msg.delay)
                payload = {**msg.payload, "session_id": session_id}
                await self.bus.publish(topic_for(session.domain, msg.channel), session_id, payload)
            log.info("Runner: finished streaming %s", session_id)
        except SessionStopped:
            log.info("Runner: %s stopped", session_id)
        except Exception as exc:
            log.exception("Runner: %s failed", session_id)
            await _set_status(session_id, Session.Status.FAILED, f"Data adapter: {exc}")
            await apush(session_id, "status", {"status": "failed", "error": str(exc)})

    async def _gate(self, session_id, step):
        """Wait until the processor has finished step-1 and the session is running."""
        while True:
            row = await _load(session_id)
            if row is None or row["status"] in (Session.Status.FINISHED, Session.Status.FAILED):
                raise SessionStopped()
            if row["current_step"] >= step - 1 and row["status"] == Session.Status.RUNNING:
                return
            await asyncio.sleep(TICK)

    async def _sleep(self, session_id, delay):
        """Sleep `delay` domain-seconds, scaled by the live speed; pause-aware."""
        remaining = float(delay or 0)
        while remaining > 0:
            row = await _load(session_id)
            if row is None or row["status"] in (Session.Status.FINISHED, Session.Status.FAILED):
                raise SessionStopped()
            if row["status"] != Session.Status.RUNNING:
                await asyncio.sleep(TICK)
                continue
            speed = max(float(row["speed"] or 1), 0.1)
            tick = min(TICK, remaining / speed)
            await asyncio.sleep(tick)
            remaining -= tick * speed
