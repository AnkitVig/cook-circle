"""Background worker: outbox relay, job runner and scheduler (D-032, D-094).

Runs as the worker database role. Every handler must be idempotent: jobs are retried with
backoff and dead-lettered after `max_attempts`; outbox events are marked processed after all
topic handlers succeed.
"""

import asyncio
import json
import signal
import time
import traceback
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.analytics import catalog as analytics
from cookcircle_api.billing import jobs as billing_jobs
from cookcircle_api.chat import jobs as chat_jobs
from cookcircle_api.common import housekeeping
from cookcircle_api.common.ops import utcnow
from cookcircle_api.db import worker_session
from cookcircle_api.media import jobs as media_jobs
from cookcircle_api.moderation import jobs as moderation_jobs
from cookcircle_api.notifications import inbox as notification_jobs
from cookcircle_api.planning import jobs as planning_jobs
from cookcircle_api.privacy import jobs as privacy_jobs
from cookcircle_api.receipts import jobs as receipt_jobs
from cookcircle_api.recommendations import jobs as rec_jobs
from cookcircle_api.social import jobs as social_jobs
from cookcircle_api.ugc import jobs as ugc_jobs

log = structlog.get_logger()

Handler = Callable[[AsyncSession, dict[str, Any]], Awaitable[None]]

JOB_HANDLERS: dict[str, Handler] = {
    **rec_jobs.JOB_HANDLERS,
    **privacy_jobs.JOB_HANDLERS,
    **housekeeping.JOB_HANDLERS,
    **media_jobs.JOB_HANDLERS,
    **billing_jobs.JOB_HANDLERS,
    **receipt_jobs.JOB_HANDLERS,
    **planning_jobs.JOB_HANDLERS,
    **social_jobs.JOB_HANDLERS,
    **notification_jobs.JOB_HANDLERS,
    **ugc_jobs.JOB_HANDLERS,
    **chat_jobs.JOB_HANDLERS,
}
TOPIC_HANDLERS: dict[str, list[Handler]] = {}
for _source in (
    rec_jobs.TOPIC_HANDLERS,
    analytics.TOPIC_HANDLERS,
    planning_jobs.TOPIC_HANDLERS,
    social_jobs.TOPIC_HANDLERS,
    notification_jobs.TOPIC_HANDLERS,
    moderation_jobs.TOPIC_HANDLERS,
    chat_jobs.TOPIC_HANDLERS,
):
    for _topic, _handlers in _source.items():
        TOPIC_HANDLERS.setdefault(_topic, []).extend(_handlers)
SCHEDULE: list[tuple[str, int]] = [
    *rec_jobs.SCHEDULE,
    *housekeeping.SCHEDULE,
    *media_jobs.SCHEDULE,
    *receipt_jobs.SCHEDULE,
    *social_jobs.SCHEDULE,
    *chat_jobs.SCHEDULE,
]

LEASE = timedelta(minutes=5)


def register(
    jobs: dict[str, Handler] | None = None,
    topics: dict[str, list[Handler]] | None = None,
    schedule: list[tuple[str, int]] | None = None,
) -> None:
    JOB_HANDLERS.update(jobs or {})
    for topic, handlers in (topics or {}).items():
        TOPIC_HANDLERS.setdefault(topic, []).extend(handlers)
    SCHEDULE.extend(schedule or [])


async def relay_outbox(batch: int = 100) -> int:
    async with worker_session() as session:
        events = (
            await session.execute(
                text(
                    "select id, topic, payload, user_id, household_id from app.outbox_events"
                    " where processed_at is null order by created_at limit :n for update skip locked"
                ),
                {"n": batch},
            )
        ).all()
        for ev in events:
            payload = dict(ev.payload)
            payload.setdefault("user_id", str(ev.user_id) if ev.user_id else None)
            payload.setdefault("household_id", str(ev.household_id) if ev.household_id else None)
            for handler in TOPIC_HANDLERS.get(ev.topic, []):
                async with session.begin_nested():
                    await handler(session, payload)
            await session.execute(
                text("update app.outbox_events set processed_at = now() where id = :i"), {"i": ev.id}
            )
        return len(events)


async def run_one_job() -> bool:
    async with worker_session() as session:
        job = (
            await session.execute(
                text(
                    "select id, kind, payload, attempts, max_attempts from app.jobs"
                    " where status = 'pending' and available_at <= now()"
                    " order by available_at limit 1 for update skip locked"
                )
            )
        ).first()
        if job is None:
            return False
        await session.execute(
            text(
                "update app.jobs set status = 'running', lease_until = :l, attempts = attempts + 1 where id = :i"
            ),
            {"i": job.id, "l": utcnow() + LEASE},
        )
    handler = JOB_HANDLERS.get(job.kind)
    try:
        if handler is None:
            raise RuntimeError(f"no handler for job kind {job.kind}")
        async with worker_session() as session:
            await handler(session, dict(job.payload))
        async with worker_session() as session:
            # Sensitive payloads (e.g. an invite address) are dropped once the job succeeds.
            await session.execute(
                text(
                    "update app.jobs set status = 'done', lease_until = null, payload = '{}'::jsonb where id = :i"
                ),
                {"i": job.id},
            )
        log.info("job.done", kind=job.kind)
    except Exception as exc:
        attempts = job.attempts + 1
        dead = attempts >= job.max_attempts
        backoff = timedelta(seconds=min(3600, 2**attempts * 10))
        async with worker_session() as session:
            await session.execute(
                text(
                    "update app.jobs set status = :s, available_at = :a, lease_until = null, last_error = :e"
                    " where id = :i"
                ),
                {
                    "i": job.id,
                    "s": "dead" if dead else "pending",
                    "a": utcnow() + backoff,
                    "e": f"{type(exc).__name__}: {exc}"[:2000],
                },
            )
        log.warning("job.failed", kind=job.kind, attempts=attempts, dead=dead, error=type(exc).__name__)
        if dead:
            log.error("job.dead", kind=job.kind, trace=traceback.format_exc(limit=3))
    return True


async def schedule_periodic() -> None:
    now = time.time()
    async with worker_session() as session:
        for kind, period in SCHEDULE:
            bucket = int(now // period)
            await session.execute(
                text(
                    "insert into app.jobs (kind, payload, dedupe_key) values (:k, cast(:p as jsonb), :d)"
                    " on conflict (dedupe_key) do nothing"
                ),
                {"k": kind, "p": json.dumps({}), "d": f"{kind}:{bucket}"},
            )
        # Recover jobs whose worker died mid-run.
        await session.execute(
            text("update app.jobs set status = 'pending' where status = 'running' and lease_until < now()")
        )


async def run_forever(poll_seconds: float = 1.0) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    log.info("worker.start", jobs=sorted(JOB_HANDLERS), topics=sorted(TOPIC_HANDLERS))
    last_schedule = 0.0
    while not stop.is_set():
        if time.monotonic() - last_schedule > 30:
            await schedule_periodic()
            last_schedule = time.monotonic()
        relayed = await relay_outbox()
        ran = await run_one_job()
        if not relayed and not ran:
            try:
                await asyncio.wait_for(stop.wait(), timeout=poll_seconds)
            except TimeoutError:
                pass
    log.info("worker.stop")


async def drain(max_iterations: int = 200) -> None:
    """Process everything currently due (tests and one-off runs)."""
    for _ in range(max_iterations):
        relayed = await relay_outbox()
        ran = await run_one_job()
        if not relayed and not ran:
            return


def main() -> None:
    asyncio.run(run_forever())


if __name__ == "__main__":
    main()
