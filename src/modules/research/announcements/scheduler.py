"""公告定时任务：每日抓取、AI 解读重要公告并推送摘要。"""

from __future__ import annotations

import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.platform.ai.ai_failover import get_configured_failover_client
from src.platform.persistence.database import SessionLocal

from . import service

logger = logging.getLogger(__name__)


class AnnouncementScheduler:
    def __init__(
        self,
        timezone: str = "UTC",
        hour: int = 19,
        minute: int = 0,
        days: int = 2,
        analyze_limit: int = 10,
    ):
        self.scheduler = AsyncIOScheduler(timezone=timezone)
        self.hour = max(0, min(23, int(hour)))
        self.minute = max(0, min(59, int(minute)))
        self.days = max(1, min(30, int(days)))
        self.analyze_limit = max(0, int(analyze_limit))
        self._running = False

    def _refresh(self) -> dict:
        db = SessionLocal()
        try:
            return service.refresh(db, days=self.days)
        finally:
            db.close()

    async def run_once(self) -> dict:
        stats = await asyncio.to_thread(self._refresh)
        result: dict = {"refresh": stats}
        db = SessionLocal()
        try:
            if self.analyze_limit:
                try:
                    client = get_configured_failover_client(db)
                    result["analyze"] = await service.analyze_recent(
                        db,
                        client,
                        days=self.days,
                        limit=self.analyze_limit,
                    )
                except Exception as exc:
                    logger.warning("[公告] AI 解读跳过: %s", exc)
                    result["analyze"] = {"error": str(exc)}
            try:
                result["push"] = await service.push_digest(db, days=1)
            except Exception as exc:
                logger.warning("[公告] 摘要推送失败: %s", exc)
                result["push"] = {"error": str(exc)}
        finally:
            db.close()
        return result

    async def _job(self):
        if self._running:
            logger.debug("[公告] 上一轮仍在执行，跳过本轮")
            return
        self._running = True
        try:
            result = await self.run_once()
            logger.info("[公告] 每日任务完成: %s", result)
        except Exception as exc:
            logger.exception("[公告] 每日任务异常: %s", exc)
        finally:
            self._running = False

    def start(self) -> None:
        self.scheduler.add_job(
            self._job,
            "cron",
            hour=self.hour,
            minute=self.minute,
            jitter=180,
            id="announcement_daily",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
        )
        self.scheduler.start()
        from src.platform.scheduling.scheduler_registry import register

        register("announcements", self.scheduler)
        logger.info("公告调度器已启动（每日 %02d:%02d，回溯 %s 天）", self.hour, self.minute, self.days)

    def shutdown(self) -> None:
        try:
            self.scheduler.shutdown(wait=False)
        except Exception:
            pass
        logger.info("公告调度器已关闭")
