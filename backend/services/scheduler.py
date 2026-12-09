"""Persistent SQLite-backed async recurring scheduler with restart recovery."""

import asyncio
from datetime import datetime, timedelta, timezone
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.models import MonitoringSchedule
from backend.services.monitor import DuplicateRunError, MonitoringOrchestrator

logger = logging.getLogger("pricewatch.scheduler")


class PersistentSchedulerService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        orchestrator: MonitoringOrchestrator,
        *,
        poll_seconds: int = 15,
    ) -> None:
        self._session_factory = session_factory
        self._orchestrator = orchestrator
        self._poll_seconds = max(2, poll_seconds)
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        if not self.is_running:
            self._stop_event.clear()
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def tick_once(self) -> int:
        """Evaluates due schedules once and triggers non-overlapping runs."""
        now = datetime.now(timezone.utc)
        triggered = 0
        async with self._session_factory() as session:
            due_schedules = list(
                (
                    await session.scalars(
                        select(MonitoringSchedule)
                        .where(
                            MonitoringSchedule.is_enabled.is_(True),
                            MonitoringSchedule.next_run_at <= now,
                        )
                        .order_by(MonitoringSchedule.next_run_at.asc())
                    )
                ).all()
            )

            for sched in due_schedules:
                try:
                    run = await self._orchestrator.execute_run(
                        trigger_source=f"schedule:{sched.id}",
                        supplier_filter_id=sched.supplier_filter_id,
                        schedule_id=sched.id,
                    )
                    sched.last_run_at = datetime.now(timezone.utc)
                    sched.last_run_status = run.status
                    sched.next_run_at = datetime.now(timezone.utc) + timedelta(minutes=max(5, sched.interval_minutes))
                    await session.commit()
                    triggered += 1
                except DuplicateRunError:
                    # Active run already in flight; defer cleanly without marking schedule failed
                    logger.info("Deferred schedule %s because a monitoring run is active.", sched.id)
                    break
        return triggered

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self.tick_once()
            except Exception as exc:  # pragma: no cover
                logger.warning("Scheduler poll encountered error: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self._poll_seconds)
            except asyncio.TimeoutError:
                continue
