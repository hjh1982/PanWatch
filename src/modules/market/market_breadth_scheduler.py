"""涨跌统计调度器：盘中每分钟采样一次全市场涨跌家数，用于绘制分时曲线。

东财不提供涨跌家数的历史或分时数据，曲线只能由本地采样累积；非交易时段不请求。
"""

from __future__ import annotations

import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.modules.market import market_breadth_service
from src.platform.persistence.database import SessionLocal
from src.platform.scheduling.trading_calendar import market_eligible

logger = logging.getLogger(__name__)


class MarketBreadthScheduler:
    def __init__(self, timezone: str = "Asia/Shanghai", interval_seconds: int = 60):
        self.scheduler = AsyncIOScheduler(timezone=timezone)
        self.interval_seconds = max(15, int(interval_seconds))
        self._running = False

    async def _tick(self):
        if self._running:
            return
        if not market_eligible("CN", phase="trading"):
            return
        self._running = True

        def run():
            db = SessionLocal()
            try:
                market_breadth_service.build_snapshot(db)
            finally:
                db.close()

        try:
            await asyncio.to_thread(run)
        except Exception as exc:  # noqa: BLE001 - 单次采样失败不影响后续
            logger.debug("[涨跌统计] 本轮采样失败: %s", exc)
        finally:
            self._running = False

    def start(self):
        self.scheduler.add_job(
            self._tick,
            "interval",
            seconds=self.interval_seconds,
            jitter=10,
            id="market_breadth_sample",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
        )
        self.scheduler.start()
        from src.platform.scheduling.scheduler_registry import register

        register("market_breadth", self.scheduler)
        logger.info("涨跌统计调度器已启动，采样间隔 %ss（仅盘中）", self.interval_seconds)

    def shutdown(self):
        try:
            self.scheduler.shutdown(wait=False)
        except Exception:
            pass
        logger.info("涨跌统计调度器已关闭")
