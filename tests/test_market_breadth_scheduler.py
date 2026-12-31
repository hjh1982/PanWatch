"""涨跌统计采样调度器：日历判休市时的采样兜底。"""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from src.modules.market import market_breadth_service as service
from src.modules.market import market_breadth_scheduler as scheduler_module
from src.modules.market.market_breadth_scheduler import MarketBreadthScheduler

_CN = ZoneInfo("Asia/Shanghai")


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=_CN)


class _Recorder:
    """记录 build_snapshot 调用，按顺序返回预设的 as_of。"""

    def __init__(self, dates: list[str]):
        self.dates = list(dates)
        self.calls: list[datetime] = []
        self.raise_next: Exception | None = None

    def __call__(self, db=None):
        self.calls.append(len(self.calls))
        if self.raise_next is not None:
            exc, self.raise_next = self.raise_next, None
            raise exc
        trade_date = self.dates.pop(0) if self.dates else ""
        return {"as_of": trade_date, "up": 1, "down": 1, "flat": 0, "series": []}


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    service.clear_cache()
    # 调度器内部自建会话：测试里换成不连库的占位。
    monkeypatch.setattr(scheduler_module, "SessionLocal", lambda: type("_S", (), {"close": lambda self: None})())
    yield
    service.clear_cache()


def _scheduler() -> MarketBreadthScheduler:
    return MarketBreadthScheduler(
        timezone="Asia/Shanghai",
        interval_seconds=60,
        probe_interval_seconds=300,
        retry_delay_seconds=0,
    )


def test_夜间与午休不请求数据源(monkeypatch):
    recorder = _Recorder(["2026-12-31"])
    monkeypatch.setattr(service, "build_snapshot", recorder)
    monkeypatch.setattr(scheduler_module, "market_eligible", lambda *a, **k: True)
    sched = _scheduler()

    asyncio.run(sched._tick(_at("2026-12-31 22:00")))
    asyncio.run(sched._tick(_at("2026-12-31 12:10")))

    assert recorder.calls == []


def test_正常交易日按分钟采样(monkeypatch):
    recorder = _Recorder(["2026-12-31", "2026-12-31"])
    monkeypatch.setattr(service, "build_snapshot", recorder)
    monkeypatch.setattr(scheduler_module, "market_eligible", lambda *a, **k: True)
    sched = _scheduler()

    asyncio.run(sched._tick(_at("2026-12-31 10:00")))
    asyncio.run(sched._tick(_at("2026-12-31 10:01")))

    assert len(recorder.calls) == 2
    assert sched._open_date == date(2026, 12, 31)


def test_日历判休市但数据源为当日仍采样(monkeypatch):
    """新年度日历缺失时，只要东财 as_of 是当天就继续按分钟采样。"""

    recorder = _Recorder(["2027-01-04", "2027-01-04"])
    monkeypatch.setattr(service, "build_snapshot", recorder)
    monkeypatch.setattr(scheduler_module, "market_eligible", lambda *a, **k: False)
    sched = _scheduler()

    asyncio.run(sched._tick(_at("2027-01-04 10:00")))
    asyncio.run(sched._tick(_at("2027-01-04 10:01")))

    assert len(recorder.calls) == 2  # 第一次确认后不再受探测间隔限制
    assert sched._open_date == date(2027, 1, 4)
    assert sched._closed_date is None


def test_数据源确认休市后退避并当天停止(monkeypatch):
    """日历判休市且 as_of 仍非当日：开盘确认延迟后再判休市，当天不再请求。"""

    recorder = _Recorder(["2026-12-30", "2026-12-30", "2026-12-30", "2026-12-30"])
    monkeypatch.setattr(service, "build_snapshot", recorder)
    monkeypatch.setattr(scheduler_module, "market_eligible", lambda *a, **k: False)
    sched = _scheduler()

    asyncio.run(sched._tick(_at("2026-12-31 09:31")))  # 确认延迟内：不判休市
    asyncio.run(sched._tick(_at("2026-12-31 09:33")))  # 探测间隔未到：直接跳过
    asyncio.run(sched._tick(_at("2026-12-31 09:36")))  # 探测一次
    asyncio.run(sched._tick(_at("2026-12-31 09:41")))  # 越过 09:40 → 判休市
    asyncio.run(sched._tick(_at("2026-12-31 09:45")))  # 当天不再请求

    assert len(recorder.calls) == 3
    assert sched._closed_date == date(2026, 12, 31)
    assert sched._open_date is None


def test_日历开市但数据源尚未切换不判休市(monkeypatch):
    """开盘瞬间东财仍是上一交易日，属于正常现象，不会把当天锁死。"""

    recorder = _Recorder(["2026-12-30", "2026-12-31"])
    monkeypatch.setattr(service, "build_snapshot", recorder)
    monkeypatch.setattr(scheduler_module, "market_eligible", lambda *a, **k: True)
    sched = _scheduler()

    asyncio.run(sched._tick(_at("2026-12-31 09:30")))
    assert sched._closed_date is None

    asyncio.run(sched._tick(_at("2026-12-31 10:00")))
    assert sched._open_date == date(2026, 12, 31)


def test_采样失败立即重试一次且明日自动复位(monkeypatch):
    """单次拉取失败不再丢一分钟：同分钟内重试一次；休市标记次日失效。"""

    recorder = _Recorder(["2026-12-30", "2026-12-30"])
    recorder.raise_next = RuntimeError("boom")
    monkeypatch.setattr(service, "build_snapshot", recorder)
    monkeypatch.setattr(scheduler_module, "market_eligible", lambda *a, **k: False)
    sched = _scheduler()

    asyncio.run(sched._tick(_at("2026-12-31 09:41")))
    assert sched._running is False
    assert len(recorder.calls) == 2  # 失败 1 次 + 重试 1 次

    # 次日（新交易日）休市标记自动失效，重新探测。
    asyncio.run(sched._tick(_at("2027-01-04 09:41")))
    assert len(recorder.calls) == 3
