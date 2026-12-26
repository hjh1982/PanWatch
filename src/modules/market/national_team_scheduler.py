"""国家队监测调度器：盘中异动扫描 + 盘后份额变动检查。"""

from __future__ import annotations

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.modules.market import broad_etf_service

logger = logging.getLogger(__name__)


class NationalTeamScheduler:
    def __init__(self, timezone: str = "UTC", interval_seconds: int = 60):
        self.scheduler = AsyncIOScheduler(timezone=timezone)
        self.interval_seconds = max(15, int(interval_seconds))
        self._running = False

    async def _tick(self):
        if self._running:
            return
        self._running = True
        try:
            try:
                await broad_etf_service.scan_intraday_once()
            except Exception:
                logger.exception("[国家队监测] 异动扫描失败")
            try:
                await broad_etf_service.post_close_digest_once()
            except Exception:
                logger.exception("[国家队监测] 盘后推送失败")
        finally:
            self._running = False

    def start(self):
        self.scheduler.add_job(
            self._tick,
            "interval",
            seconds=self.interval_seconds,
            jitter=20,
            id="national_team_etf_scan",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
        )
        self.scheduler.start()
        from src.platform.scheduling.scheduler_registry import register

        register("national_team_etf", self.scheduler)
        logger.info("国家队监测调度器已启动，扫描间隔 %ss", self.interval_seconds)

    def shutdown(self):
        try:
            self.scheduler.shutdown(wait=False)
        except Exception:
            pass
        logger.info("国家队监测调度器已关闭")
