"""Wait for Postgres and Kafka before a long-running process starts.

In Docker the app containers can start before the database or broker accepts
connections (e.g. after a machine restart, when depends_on isn't re-checked).
Retrying here keeps the logs to one line per attempt instead of a crash loop.
"""

import asyncio
import logging

from asgiref.sync import sync_to_async
from django.db import OperationalError, connection

log = logging.getLogger(__name__)


def _db_ready():
    try:
        connection.ensure_connection()
        return True
    except OperationalError:
        connection.close()
        return False


async def wait_for_db(timeout=120):
    delay = 1.0
    for _ in range(int(timeout)):
        if await sync_to_async(_db_ready, thread_sensitive=True)():
            return
        log.warning("Database not reachable yet - retrying in %.0fs", delay)
        await asyncio.sleep(delay)
        delay = min(delay * 2, 10)
    raise RuntimeError("Database still unreachable; giving up")


async def retry(what, func, timeout=120):
    """Call an async func until it succeeds, with backoff (for Kafka bootstrap)."""
    delay, waited = 1.0, 0.0
    while True:
        try:
            return await func()
        except Exception as exc:
            if waited >= timeout:
                raise
            log.warning("%s not ready (%s) - retrying in %.0fs", what, exc.__class__.__name__, delay)
            await asyncio.sleep(delay)
            waited += delay
            delay = min(delay * 2, 10)
