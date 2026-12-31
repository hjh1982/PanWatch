"""涨跌统计调度器：盘中每分钟采样一次全市场涨跌家数，用于绘制分时曲线。

东财不提供涨跌家数的历史或分时数据，曲线只能由本地采样累积；非交易时段不请求。

兜底：采样是否有效以数据源自己给出的交易日（``as_of``）为准，而不是只看本地
交易日历。日历未公布新年度、或节假日排期调整导致日历判为休市时，只要东财的
``as_of`` 是当天，仍然照常采样；反过来，日历判为开市但东财返回的仍是上一交易日，
则按真实休市处理，当天只做有限次探测后就停止请求。
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.modules.market import market_breadth_service
from src.platform.persistence.database import SessionLocal
from src.platform.scheduling.trading_calendar import market_eligible

logger = logging.getLogger(__name__)

_CN_TZ = ZoneInfo("Asia/Shanghai")
# 日历判休市时的探测间隔：宁可多确认几次，也不要整条曲线归零。
PROBE_INTERVAL_SECONDS = 300
# 开盘后多久才允许把“数据源仍非当日”认定为休市，避免 09:30 刚开盘时 as_of 尚未切换。
CLOSE_CONFIRM_MINUTES = 10


def _confirm_delay_elapsed(minute: int) -> bool:
    """当前分钟是否已越过开盘后的确认延迟（09:40 / 13:10）。"""
    if minute <= 11 * 60 + 30:
        return minute >= 9 * 60 + 30 + CLOSE_CONFIRM_MINUTES
    return minute >= 13 * 60 + CLOSE_CONFIRM_MINUTES


class MarketBreadthScheduler:
    def __init__(
        self,
        timezone: str = "Asia/Shanghai",
        interval_seconds: int = 60,
        probe_interval_seconds: int = PROBE_INTERVAL_SECONDS,
        retry_delay_seconds: float = 10.0,
    ):
        self.scheduler = AsyncIOScheduler(timezone=timezone)
        self.interval_seconds = max(15, int(interval_seconds))
        self.probe_interval_seconds = max(60, int(probe_interval_seconds))
        self.retry_delay_seconds = max(0.0, float(retry_delay_seconds))
        self._running = False
        # 数据源确认当天为交易日的本地日期：日历判休市也不影响后续每分钟采样。
        self._open_date: date | None = None
        # 数据源确认当天休市的本地日期：当天不再请求，次日自动复位。
        self._closed_date: date | None = None
        self._last_probe: datetime | None = None

    def _probe_due(self, now: datetime) -> bool:
        if self._last_probe is None or self._last_probe.date() != now.date():
            return True
        return (now - self._last_probe).total_seconds() >= self.probe_interval_seconds

    def _note_result(self, now: datetime, trade_date: str, *, calendar_open: bool) -> None:
        """按数据源的 as_of 校正当天的开市判断。"""
        today = now.date()
        if trade_date == today.isoformat():
            if self._open_date != today:
                self._open_date = today
                self._closed_date = None
                if not calendar_open:
                    logger.info(
                        "[涨跌统计] 交易日历判定 %s 休市，但数据源返回当日数据，按开市继续采样",
                        today.isoformat(),
                    )
            return
        if calendar_open or self._open_date == today:
            # 日历说开市、数据源还没切到今天：开盘瞬间的正常现象，不据此判定休市。
            return
        minute = market_breadth_service.sample_minute(now)
        if minute is None or not _confirm_delay_elapsed(minute):
            return
        if self._closed_date != today:
            self._closed_date = today
            logger.info(
                "[涨跌统计] 数据源最近交易日为 %s 而非 %s，判定当天休市，今日不再采样",
                trade_date or "未知",
                today.isoformat(),
            )

    async def _sample_once(self) -> dict:
        def run() -> dict:
            db = SessionLocal()
            try:
                return market_breadth_service.build_snapshot(db)
            finally:
                db.close()

        return await asyncio.to_thread(run)

    async def _tick(self, now: datetime | None = None):
        if self._running:
            return
        now = (now or datetime.now(_CN_TZ)).astimezone(_CN_TZ)
        # 夜间、午休与盘后直接返回，不请求数据源。
        if market_breadth_service.sample_minute(now) is None:
            return
        today = now.date()
        if self._closed_date == today:
            return
        calendar_open = market_eligible("CN", now, phase="trading")
        unverified = not calendar_open and self._open_date != today
        if unverified and not self._probe_due(now):
            return
        if unverified:
            self._last_probe = now
        self._running = True
        try:
            try:
                snapshot = await self._sample_once()
            except Exception as exc:  # noqa: BLE001 - 单次采样失败不影响后续
                logger.debug("[涨跌统计] 本轮采样失败，%ss 后重试一次: %s", self.retry_delay_seconds, exc)
                await asyncio.sleep(self.retry_delay_seconds)
                snapshot = await self._sample_once()
        except Exception as exc:  # noqa: BLE001 - 重试仍失败只跳过本轮
            logger.debug("[涨跌统计] 重试仍失败: %s", exc)
            return
        finally:
            self._running = False
        self._note_result(now, str((snapshot or {}).get("as_of") or ""), calendar_open=calendar_open)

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
