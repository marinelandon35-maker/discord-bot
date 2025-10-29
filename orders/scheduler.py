"""Async order scheduling using APScheduler."""
from __future__ import annotations

from datetime import datetime
from typing import Awaitable, Callable

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.date import DateTrigger

from .models import FavoriteOrder, ScheduledOrder, generate_uuid, now_utc
from .storage import OrderStorage


class OrderScheduler:
    """Schedule Uber Eats orders via callbacks."""

    def __init__(
        self,
        storage: OrderStorage,
        *,
        submit_callback: Callable[[FavoriteOrder, ScheduledOrder], Awaitable[None]],
    ) -> None:
        self.storage = storage
        self.submit_callback = submit_callback
        self.scheduler = AsyncIOScheduler()

    # ------------------------------------------------------------------
    def start(self) -> None:
        if not self.scheduler.running:
            self.scheduler.start()
            self._restore_jobs()

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    # ------------------------------------------------------------------
    def _restore_jobs(self) -> None:
        now = now_utc()
        for scheduled in self.storage.list_scheduled():
            if scheduled.run_at <= now:
                # Skip jobs in the past
                self.storage.remove_scheduled(scheduled.id)
                continue
            self._schedule_job(scheduled)

    def _schedule_job(self, scheduled: ScheduledOrder) -> None:
        trigger = DateTrigger(run_date=scheduled.run_at)
        self.scheduler.add_job(
            self._create_job_wrapper(scheduled.id),
            trigger=trigger,
            id=scheduled.id,
            misfire_grace_time=60,
            replace_existing=True,
        )

    def _create_job_wrapper(self, scheduled_id: str):
        async def runner() -> None:
            scheduled = self.storage.get_scheduled(scheduled_id)
            if not scheduled:
                return
            favorite = self.storage.get_favorite(scheduled.favorite_id)
            if not favorite:
                self.storage.remove_scheduled(scheduled.id)
                return
            await self.submit_callback(favorite, scheduled)
            self.storage.remove_scheduled(scheduled.id)

        return runner

    # ------------------------------------------------------------------
    def schedule(
        self,
        favorite: FavoriteOrder,
        run_at: datetime,
        channel_id: int,
        guild_id: int,
    ) -> ScheduledOrder:
        scheduled = ScheduledOrder(
            id=generate_uuid(),
            favorite_id=favorite.id,
            run_at=run_at,
            channel_id=channel_id,
            guild_id=guild_id,
            created_at=now_utc(),
        )
        self.storage.add_scheduled(scheduled)
        self._schedule_job(scheduled)
        return scheduled

    def cancel(self, scheduled_id: str) -> bool:
        cancelled = self.storage.remove_scheduled(scheduled_id)
        if cancelled and self.scheduler.get_job(scheduled_id):
            self.scheduler.remove_job(scheduled_id)
        return cancelled
