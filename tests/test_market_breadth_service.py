"""东财涨跌统计的解析、缓存与接口测试。"""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from zoneinfo import ZoneInfo

from src.modules.market import market_breadth_service as service
from src.modules.market.api import discovery as discovery_api
from src.platform.persistence.database import Base

_CN = ZoneInfo("Asia/Shanghai")


def _payload(**overrides):
    """东财 getTopicZDFenBu 的真实响应骨架（-11 跌停、0 平盘、11 涨停）。"""
    fenbu = [
        {"-11": 46}, {"-10": 9}, {"-9": 9}, {"-8": 14}, {"-7": 37}, {"-6": 51},
        {"-5": 87}, {"-4": 211}, {"-3": 532}, {"-2": 1065}, {"-1": 1211},
        {"0": 180},
        {"1": 988}, {"2": 477}, {"3": 185}, {"4": 104}, {"5": 47}, {"6": 29},
        {"7": 21}, {"8": 15}, {"9": 7}, {"10": 15}, {"11": 44},
    ]
    data = {"qdate": 20261228, "fenbu": fenbu}
    data.update(overrides)
    return {"rc": 0, "data": data}


@pytest.fixture(autouse=True)
def _clear_cache():
    service.clear_cache()
    yield
    service.clear_cache()


def test_解析涨跌分布并汇总涨跌家数():
    """23 个整数档位逐档保留，上涨/下跌/平盘与涨跌停从档位汇总。"""

    result = service.parse_fenbu(_payload())

    assert result is not None
    assert result["as_of"] == "2026-12-28"
    assert result["total"] == 5384
    assert result["up"] == 1932
    assert result["down"] == 3272
    assert result["flat"] == 180
    assert result["limit_up"] == 44
    assert result["limit_down"] == 46
    assert result["max_count"] == 1211
    assert [b["pct"] for b in result["buckets"]] == list(range(-11, 12))
    assert next(b for b in result["buckets"] if b["pct"] == 0) == {"pct": 0, "count": 180}
    assert result["updated_at"] > 0


def test_缺失档位补零且兼容dict与字符串键():
    """缺档按 0 计数，键写成字符串或顺序打乱都不影响结果。"""

    result = service.parse_fenbu(
        {
            "data": {
                "qdate": "20261226",
                "fenbu": [{"1": "5"}, {"-11": 2}, {"0": 1}, {"bad": 9}, {"12": 30}, "oops"],
            }
        }
    )

    assert result is not None
    assert result["as_of"] == "2026-12-26"
    assert len(result["buckets"]) == 23
    assert result["up"] == 5
    assert result["down"] == 2
    assert result["flat"] == 1
    assert result["total"] == 8
    assert result["limit_down"] == 2
    assert result["limit_up"] == 0


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        {"data": None},
        {"data": {"qdate": 20261228, "fenbu": []}},
        {"data": {"qdate": 20261228, "fenbu": [{"0": 0}]}},
        {"data": {"fenbu": [{"1": 3}]}},
    ],
)
def test_不可用响应返回None(payload):
    """结构缺失、无交易日、全零都视为不可用，由路由映射为 503。"""

    assert service.parse_fenbu(payload) is None


def test_拉取带ut与dpt参数(monkeypatch):
    """请求东财 push2ex 时带 ut/dpt，且按 host 节流。"""

    captured: dict = {}

    def fake_get(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return _payload()

    monkeypatch.setattr(service, "market_get", fake_get)

    result = service.fetch_fenbu()

    assert result is not None and result["total"] == 5384
    assert captured["url"] == service._URL
    assert captured["kwargs"]["host_key"] == "push2ex.eastmoney.com"
    assert captured["kwargs"]["params"] == {"ut": service._UT, "dpt": service._DPT}
    assert captured["kwargs"]["parse"] == "json"


def test_快照缓存与不可用抛异常(monkeypatch):
    """同一进程内二次取数命中缓存；数据源为空时抛 MarketBreadthUnavailable。"""

    calls: list[int] = []

    def fake_fetch():
        calls.append(1)
        return service.parse_fenbu(_payload())

    monkeypatch.setattr(service, "fetch_fenbu", fake_fetch)

    first = service.build_snapshot()
    second = service.build_snapshot()

    assert first is second
    assert len(calls) == 1

    service.clear_cache()
    monkeypatch.setattr(service, "fetch_fenbu", lambda: None)
    with pytest.raises(service.MarketBreadthUnavailable):
        service.build_snapshot()


def test_涨跌统计接口与错误映射(monkeypatch):
    """接口直接返回快照；数据源异常映射为 503。"""

    app = FastAPI()
    app.include_router(discovery_api.router, prefix="/api/discovery")
    client = TestClient(app)

    payload = service.parse_fenbu(_payload())
    monkeypatch.setattr(service, "build_snapshot", lambda db=None: payload)

    response = client.get("/api/discovery/market-breadth")

    assert response.status_code == 200
    body = response.json()
    assert body["up"] == 1932 and body["limit_down"] == 46

    def boom(db=None):
        raise service.MarketBreadthUnavailable("down")

    monkeypatch.setattr(service, "build_snapshot", boom)
    unavailable = client.get("/api/discovery/market-breadth")
    assert unavailable.status_code == 503
    assert unavailable.json()["detail"]["code"] == "market_breadth_unavailable"


def _mem_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        ("2026-12-28 09:29", None),
        ("2026-12-28 09:30", 570),
        ("2026-12-28 11:30", 690),
        ("2026-12-28 12:00", None),
        ("2026-12-28 13:00", 780),
        ("2026-12-28 15:00", 900),
        ("2026-12-28 15:01", None),
    ],
)
def test_采样分钟只在连续竞价时段内(now, expected):
    """09:30–11:30、13:00–15:00 按分钟采样，午休与盘后不采。"""

    instant = datetime.fromisoformat(now).replace(tzinfo=_CN)

    assert service.sample_minute(instant) == expected


def test_盘中采样落库并按分钟覆盖():
    """同一分钟重复采样只保留一条，序列按时间升序返回 HH:MM。"""

    db = _mem_db()
    payload = service.parse_fenbu(_payload(qdate=20261228))

    assert service.record_sample(db, payload, datetime(2026, 12, 28, 10, 0, tzinfo=_CN)) is True
    payload["up"] = 2000
    assert service.record_sample(db, payload, datetime(2026, 12, 28, 10, 0, 30, tzinfo=_CN)) is True
    assert service.record_sample(db, payload, datetime(2026, 12, 28, 10, 1, tzinfo=_CN)) is True

    series = service.load_series(db, "2026-12-28")
    assert [point["t"] for point in series] == ["10:00", "10:01"]
    assert series[0]["up"] == 2000 and series[0]["down"] == 3272
    assert series[0]["limit_up"] == 44 and series[0]["limit_down"] == 46
    assert series[0]["flat"] == 180


def test_非当日快照与非交易时段不采样():
    """收盘后、非交易日或东财返回的仍是上一交易日时，都不写入采样表。"""

    db = _mem_db()
    payload = service.parse_fenbu(_payload(qdate=20261225))

    assert service.record_sample(db, payload, datetime(2026, 12, 28, 10, 0, tzinfo=_CN)) is False
    assert service.load_series(db, "2026-12-25") == []

    today = service.parse_fenbu(_payload(qdate=20261228))
    assert service.record_sample(db, today, datetime(2026, 12, 28, 16, 0, tzinfo=_CN)) is False
    assert service.load_series(db, "2026-12-28") == []


def test_带库快照附带当日曲线(monkeypatch):
    """build_snapshot(db) 落一条采样并返回 series；无 db 时保持原返回。"""

    db = _mem_db()
    monkeypatch.setattr(service, "_fetch_snapshot", lambda: service.parse_fenbu(_payload()))

    plain = service.build_snapshot()
    assert "series" not in plain

    class _FixedClock:
        @staticmethod
        def now(tz=None):
            return datetime(2026, 12, 28, 14, 30, tzinfo=_CN)

    monkeypatch.setattr(service, "datetime", _FixedClock)
    with_db = service.build_snapshot(db)
    assert with_db["up"] == 1932
    assert [point["t"] for point in with_db["series"]] == ["14:30"]
    assert with_db["series"][0]["up"] == 1932


def test_采样写入失败不影响快照(monkeypatch):
    """采样表不可写时只记日志，快照照常返回（无曲线）。"""

    class _BrokenDb:
        def query(self, *args, **kwargs):
            raise RuntimeError("database is locked")

        def rollback(self):
            self.rolled_back = True

    monkeypatch.setattr(service, "_fetch_snapshot", lambda: service.parse_fenbu(_payload()))
    monkeypatch.setattr(
        service, "datetime", type("_N", (), {"now": staticmethod(lambda tz=None: datetime(2026, 12, 28, 10, 0, tzinfo=_CN))})
    )
    db = _BrokenDb()

    assert service.record_sample(db, service.parse_fenbu(_payload())) is False
    assert db.rolled_back is True
    with_db = service.build_snapshot(db)
    assert with_db["up"] == 1932 and with_db["series"] == []
