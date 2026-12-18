"""国家队 ETF 监控：行情解析、配置校验、规模/净申购口径与异动推送的单元测试。"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.modules.market import national_team_service as service
from src.modules.market.api import etf_shares as etf_shares_api
from src.platform.persistence.database import Base, get_db
from src.platform.persistence.models import (
    EtfNavSnapshot,
    EtfShareSnapshot,
    NationalTeamAlert,
)


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _quote_line(code: str, *, price: str, iopv: str, turnover_yi: float, volume_ratio: str) -> str:
    parts = ["0"] * 90
    parts[1] = "沪深300ETF华泰柏瑞"
    parts[2] = code
    parts[3] = price
    parts[4] = "4.060"
    parts[5] = "4.060"
    parts[6] = "1000000"
    parts[30] = "20261217103000"
    parts[31] = "0.010"
    parts[32] = "0.25"
    parts[35] = f"{price}/1000000/{turnover_yi * 100_000_000:.0f}"
    parts[37] = f"{turnover_yi * 10000:.0f}"
    parts[49] = volume_ratio
    parts[78] = iopv
    parts[81] = "4.0700"
    return f'v_sh{code}="' + "~".join(parts) + '";'


def test_解析腾讯行情含成交额量比与IOPV溢价():
    line = _quote_line("510300", price="4.071", iopv="4.0716", turnover_yi=39.27, volume_ratio="1.14")
    quote = service.parse_quote_line(line)
    assert quote is not None
    assert quote["code"] == "510300"
    assert quote["price"] == pytest.approx(4.071)
    assert quote["change_pct"] == pytest.approx(0.25)
    assert quote["turnover_yi"] == pytest.approx(39.27, abs=0.01)
    assert quote["volume_ratio"] == pytest.approx(1.14)
    assert quote["iopv"] == pytest.approx(4.0716)
    assert quote["premium_pct"] == pytest.approx(-0.0147, abs=0.001)
    assert quote["quote_time"] == "2026-12-17T10:30:00"
    assert service.parse_quote_line('v_sh510300=""') is None


def test_解析东财基金净值():
    payload = {
        "Data": {
            "LSJZList": [
                {"FSRQ": "2026-12-16", "DWJZ": "4.0711"},
                {"FSRQ": "2026-12-15", "DWJZ": "4.0666"},
                {"FSRQ": "2026-12-14", "DWJZ": None},
            ]
        }
    }
    rows = service.parse_nav_payload(payload)
    assert rows == [("2026-12-16", 4.0711), ("2026-12-15", 4.0666)]
    assert service.parse_nav_payload({"Data": "bad"}) == []


def test_配置校验与持久化(db):
    saved = service.save_config(db, {"volume_ratio_threshold": 3.0, "enabled": False})
    assert saved["volume_ratio_threshold"] == 3.0
    assert saved["enabled"] is False
    assert saved["premium_threshold_pct"] == service.DEFAULT_CONFIG["premium_threshold_pct"]
    loaded = service.load_config(db)
    assert loaded["volume_ratio_threshold"] == 3.0
    assert loaded["enabled"] is False
    with pytest.raises(ValueError):
        service.save_config(db, {"premium_threshold_pct": 99})
    with pytest.raises(ValueError):
        service.save_config(db, {"cooldown_minutes": 0})


def test_异动判定需同时满足成交额门槛():
    config = dict(service.DEFAULT_CONFIG)
    quote = {"turnover_yi": 12.0, "volume_ratio": 3.0, "premium_pct": 0.05}
    kind, reasons = service.evaluate_quote(quote, config)
    assert kind == "volume"
    assert reasons == ["volume"]
    # 成交额不足时不触发
    small = {"turnover_yi": 5.0, "volume_ratio": 5.0, "premium_pct": 0.9}
    assert service.evaluate_quote(small, config) == (None, [])
    # 量比与溢价同时命中
    double = {"turnover_yi": 20.0, "volume_ratio": 3.0, "premium_pct": -0.6}
    assert service.evaluate_quote(double, config)[0] == "volume+premium"


def _seed_pool_day(db, day: str, shares: dict[str, float], navs: dict[str, float]) -> None:
    for code, value in shares.items():
        db.add(
            EtfShareSnapshot(
                trade_date=day,
                code=code,
                name=code,
                shares_yi=value,
            )
        )
    for code, value in navs.items():
        db.add(EtfNavSnapshot(trade_date=day, code=code, nav=value))


def test_规模与净申购口径计算(db):
    pool = service._pool_codes()
    base = {code: 100.0 for code in pool}
    navs = {code: 2.0 for code in pool}
    _seed_pool_day(db, "2026-12-14", base, navs)
    day2 = {code: 100.0 for code in pool}
    day2["510300"] = 105.0
    day2["510050"] = 98.0
    _seed_pool_day(db, "2026-12-15", day2, navs)
    db.commit()

    payload = service.build_payload(db, ["2026-12-14", "2026-12-15"])
    assert payload["dates"] == ["2026-12-14", "2026-12-15"]
    assert payload["as_of"] == "2026-12-15"
    # 15 日总规模 = (105 + 98 + 9*100) * 2 = 2206 亿
    assert payload["series"]["scale_total"] == [2200.0, 2206.0]
    # 净申购 = (5 - 2 + 7*0) * 2 = 6 亿
    assert payload["series"]["net_buy_daily"] == [None, 6.0]
    assert payload["series"]["net_buy_cumulative"] == [0.0, 6.0]
    metrics = {item["id"]: item for item in payload["metrics"]}
    assert metrics["scale_total"]["latest"] == pytest.approx(2206.0)
    assert metrics["net_buy_daily"]["latest"] == pytest.approx(6.0)
    fund = next(item for item in payload["funds"] if item["code"] == "510300")
    assert fund["latest"] == pytest.approx(105.0)
    assert fund["delta"] == pytest.approx(5.0)
    assert fund["nav"] == pytest.approx(2.0)
    assert fund["scale_yi"] == pytest.approx(210.0)
    assert fund["net_buy_yi"] == pytest.approx(10.0)
    assert payload["coverage"]["complete"] is True


def test_净值按页补齐历史(db, monkeypatch):
    from datetime import date

    pool = service._pool_codes()
    targets = service.etf_share_service.target_trade_dates(45, end=date(2026, 12, 16))
    for day in targets[-20:]:
        for code in pool:
            db.add(EtfNavSnapshot(trade_date=day, code=code, nav=1.0))
    db.commit()

    calls: list[tuple[str, int]] = []

    def fake_fetch(code: str, page_index: int = 1):
        calls.append((code, page_index))
        if page_index == 1:
            return [(day, 1.0) for day in targets[-20:]]
        if page_index == 2:
            return [(day, 1.0) for day in targets[-40:-20]]
        if page_index == 3:
            return [(day, 1.0) for day in targets[:-40]]
        return []

    monkeypatch.setattr(service, "fetch_fund_nav", fake_fetch)
    monkeypatch.setattr(service, "_claim_attempt", lambda *a, **k: True)

    service.sync_nav(db, targets)
    assert all(page == 2 for _, page in calls)
    assert len(calls) == len(pool)
    assert db.query(EtfNavSnapshot).count() == len(pool) * 40

    calls.clear()
    service.sync_nav(db, targets)
    assert all(page == 3 for _, page in calls)
    assert db.query(EtfNavSnapshot).count() == len(pool) * 45


def test_缺成分数据时不展示残缺总规模(db):
    pool = service._pool_codes()
    only = pool[0]
    db.add(
        EtfShareSnapshot(
            trade_date="2026-12-14", code=only, name=only, shares_yi=100.0
        )
    )
    db.add(EtfNavSnapshot(trade_date="2026-12-14", code=only, nav=2.0))
    _seed_pool_day(
        db,
        "2026-12-15",
        {code: 100.0 for code in pool},
        {code: 2.0 for code in pool},
    )
    db.commit()

    payload = service.build_payload(db, ["2026-12-14", "2026-12-15"])

    assert payload["series"]["scale_total"] == [None, 2200.0]
    assert payload["series"]["net_buy_daily"] == [None, None]
    assert payload["series"]["net_buy_cumulative"] == [None, None]
    assert payload["coverage"]["trading_days"] == 1
    assert payload["coverage"]["complete"] is False


def test_盘中扫描去重与推送(db, monkeypatch):
    class _SessionFactory:
        def __call__(self):
            return db

    # 同一个 session 被服务内多次 close，用可复用工厂包装
    class _KeepOpenSession:
        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def commit(self):
            self._inner.commit()

        def flush(self):
            self._inner.flush()

        def close(self):
            pass

        def get(self, *args, **kwargs):
            return self._inner.get(*args, **kwargs)

        def add(self, *args, **kwargs):
            return self._inner.add(*args, **kwargs)

        def query(self, *args, **kwargs):
            return self._inner.query(*args, **kwargs)

    monkeypatch.setattr(service, "SessionLocal", lambda: _KeepOpenSession(db))
    monkeypatch.setattr(service, "market_status", lambda *a, **k: "trading")
    quote = service.parse_quote_line(
        _quote_line("510300", price="4.10", iopv="4.00", turnover_yi=30.0, volume_ratio="3.2")
    )
    monkeypatch.setattr(service, "fetch_etf_quotes", lambda codes: {"510300": quote})
    sent: list[tuple[str, str]] = []

    async def fake_deliver(channels, title, content):
        sent.append((title, content))
        return {"success": True, "channels": 1}

    monkeypatch.setattr(service, "_deliver", fake_deliver)
    monkeypatch.setattr(service, "save_config", lambda session, updates: {**service.DEFAULT_CONFIG, **updates})
    now = datetime(2026, 12, 17, 2, 30, tzinfo=timezone.utc)

    result = asyncio.run(service.scan_intraday_once(now=now))
    assert result["triggered"] == 1
    assert len(sent) == 1
    assert "国家队ETF异动" in sent[0][0]
    rows = db.query(NationalTeamAlert).all()
    assert len(rows) == 1
    assert rows[0].kind == "volume+premium"
    assert rows[0].notified is True

    # 冷却期内同只 ETF 不再重复推送
    again = asyncio.run(service.scan_intraday_once(now=now))
    assert again["triggered"] == 0


def test_国家队接口_配置与实时行情(db, monkeypatch):
    app = FastAPI()
    app.include_router(etf_shares_api.router, prefix="/api/etf-shares")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    response = client.put(
        "/api/etf-shares/national-team/config",
        json={"volume_ratio_threshold": 4.0},
    )
    assert response.status_code == 200
    assert response.json()["volume_ratio_threshold"] == 4.0

    bad = client.put(
        "/api/etf-shares/national-team/config",
        json={"daily_net_buy_threshold_yi": 99999},
    )
    assert bad.status_code == 400

    monkeypatch.setattr(service, "fetch_etf_quotes", lambda codes: {})
    live = client.get("/api/etf-shares/national-team/live")
    assert live.status_code == 200
    body = live.json()
    assert body["config"]["volume_ratio_threshold"] == 4.0
    assert len(body["funds"]) == 11

    async def fake_test(session):
        return {"success": False, "error": "没有可用的通知渠道", "channels": 0}

    monkeypatch.setattr(service, "send_test_notification", fake_test)
    test_res = client.post("/api/etf-shares/national-team/test-notify")
    assert test_res.status_code == 200
    assert test_res.json()["success"] is False
