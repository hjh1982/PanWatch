"""国家队监测：统一 15 只池、盘后全池/核心口径、分段聚合、告警去重与调度。"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.modules.market import broad_etf_service as service
from src.modules.market import (
    broad_etf_universe as universe,
    etf_share_service,
    intraday_flow_service,
    national_team_service as old_service,
    statistics_refresh,
)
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


class _KeepOpenSession:
    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def close(self):
        pass


def _keep_open(db):
    return lambda: _KeepOpenSession(db)


def _seed_day(db, day: str, codes, shares: dict[str, float], navs: dict[str, float]):
    for code in codes:
        db.add(
            EtfShareSnapshot(
                trade_date=day,
                code=code,
                name=code,
                shares_yi=shares.get(code, 100.0),
            )
        )
        db.add(
            EtfNavSnapshot(
                trade_date=day,
                code=code,
                nav=navs.get(code, 2.0),
            )
        )


def test_统一池包含旧11只与放量15只且核心标记正确():
    assert len(universe.BROAD_ETF_POOL) == 15
    assert set(universe.BROAD_CODES) == {item.code for item in intraday_flow_service.ETF_POOL}
    assert set(universe.CORE_FUND_CODES) == {
        fund.code for fund in etf_share_service.NATIONAL_TEAM_FUNDS
    }
    assert len(universe.CORE_FUND_CODES) == 11
    assert len(universe.pool_dicts()) == 15
    assert len(universe.pool_dicts(core_only=True)) == 11
    assert set(universe.BROAD_CODES) >= {"563360", "159338", "563300", "159531"}
    assert len(universe.categories_for(universe.BROAD_CODES)) == 8
    assert len(universe.categories_for(universe.CORE_FUND_CODES)) == 6
    fund = next(item for item in universe.pool_dicts() if item["code"] == "563360")
    assert fund["is_core"] is False
    assert fund["venue"] == "SSE"
    fund_sz = next(item for item in universe.pool_dicts() if item["code"] == "159338")
    assert fund_sz["venue"] == "SZSE"


def test_盘后全池与核心口径及类别序列(db):
    codes = list(universe.BROAD_CODES)
    _seed_day(db, "2026-12-14", codes, {c: 100.0 for c in codes}, {c: 2.0 for c in codes})
    day2 = {c: 100.0 for c in codes}
    day2["510300"] = 110.0
    day2["563360"] = 130.0
    day2["563300"] = 90.0
    _seed_day(db, "2026-12-15", codes, day2, {c: 2.0 for c in codes})
    db.commit()
    targets = ["2026-12-14", "2026-12-15"]

    all_scope = service.build_scope_payload(db, targets, universe.pool_dicts())
    core_scope = service.build_scope_payload(
        db, targets, universe.pool_dicts(core_only=True)
    )

    assert all_scope["fund_count"] == 15
    assert all_scope["valid_fund_count"] == 15
    assert core_scope["fund_count"] == 11
    assert core_scope["valid_fund_count"] == 11
    assert all_scope["as_of"] == "2026-12-15"

    # 全池：510300 +10、563360 +30、563300 -10，各 × 2 = +60 亿
    assert all_scope["series"]["net_buy_daily"] == [None, 60.0]
    # 核心：仅 510300 +10 × 2 = +20 亿
    assert core_scope["series"]["net_buy_daily"] == [None, 20.0]
    assert all_scope["series"]["scale_total"] == [3000.0, 3060.0]
    assert core_scope["series"]["scale_total"] == [2200.0, 2220.0]
    assert len([k for k in all_scope["series"] if k.startswith("scale_") and k != "scale_total"]) == 8
    assert len([k for k in core_scope["series"] if k.startswith("scale_") and k != "scale_total"]) == 6
    assert all_scope["coverage"]["complete"] is True
    metrics = {item["id"]: item for item in all_scope["metrics"]}
    assert metrics["scale_total"]["label"] == "池内 ETF 总规模"
    assert metrics["net_buy_daily"]["latest"] == pytest.approx(60.0)
    fund = next(item for item in all_scope["funds"] if item["code"] == "563360")
    assert fund["is_core"] is False
    assert fund["latest"] == pytest.approx(130.0)
    assert fund["delta"] == pytest.approx(30.0)
    assert fund["net_buy_yi"] == pytest.approx(60.0)


def test_缺失份额或净值不补零并标记缺口(db):
    codes = list(universe.BROAD_CODES)
    # 563300 全程缺净值；563360 次日缺份额与净值
    missing = "563360"
    no_nav = "563300"
    for code in codes:
        db.add(
            EtfShareSnapshot(
                trade_date="2026-12-14", code=code, name=code, shares_yi=100.0
            )
        )
        if code != no_nav:
            db.add(EtfNavSnapshot(trade_date="2026-12-14", code=code, nav=2.0))
        if code == missing:
            continue
        db.add(
            EtfShareSnapshot(
                trade_date="2026-12-15", code=code, name=code, shares_yi=100.0
            )
        )
        if code != no_nav:
            db.add(EtfNavSnapshot(trade_date="2026-12-15", code=code, nav=2.0))
    db.commit()

    scope = service.build_scope_payload(
        db, ["2026-12-14", "2026-12-15"], universe.pool_dicts()
    )

    assert scope["coverage"]["complete"] is False
    assert scope["valid_fund_count"] == 13
    assert set(scope["missing_codes"]) == {missing, no_nav}
    assert scope["series"]["valid_fund_count"] == [14, 13]
    # 有效基金数计算，不把缺失基金按 0 计入
    assert scope["series"]["scale_total"][-1] == pytest.approx(13 * 100.0 * 2.0)
    missing_fund = next(f for f in scope["funds"] if f["code"] == missing)
    assert missing_fund["latest_date"] == "2026-12-14"
    assert missing_fund["values"][-1] is None
    no_nav_fund = next(f for f in scope["funds"] if f["code"] == no_nav)
    assert no_nav_fund["latest"] == pytest.approx(100.0)
    assert no_nav_fund["nav"] is None
    assert no_nav_fund["scale_yi"] is None


def _fake_intraday_payload():
    return {
        "group": "intradayFlow",
        "date": "2026-12-25",
        "dates": ["2026-12-25", "2026-12-24"],
        "updated_at": "2026-12-25T14:32:00+08:00",
        "is_live": True,
        "times": ["09:31"],
        "indices": [],
        "series": {},
        "clusters": [],
        "attribution": {},
        "summary": {},
        "missing_indices": [],
        "missing_funds": [],
    }


def test_dashboard分段聚合与盘后同步(db, monkeypatch):
    monkeypatch.setattr(
        intraday_flow_service, "get_payload", lambda date=None, force=False: _fake_intraday_payload()
    )
    monkeypatch.setattr(
        service,
        "live_payload",
        lambda db, now=None: {"updated_at": "2026-12-25T14:32:00+08:00", "funds": [], "alerts": []},
    )
    calls: list[list[str]] = []

    def fake_maybe_sync(session, targets, *, force=False):
        calls.append(list(targets))
        return {"running": True, "state": "running"}

    monkeypatch.setattr(service, "_maybe_start_sync", fake_maybe_sync)
    monkeypatch.setattr(
        etf_share_service,
        "target_trade_dates",
        lambda days=90, end=None: ["2026-12-24", "2026-12-25"],
    )
    codes = list(universe.BROAD_CODES)
    _seed_day(db, "2026-12-24", codes, {c: 100.0 for c in codes}, {c: 2.0 for c in codes})
    _seed_day(db, "2026-12-25", codes, {c: 100.0 for c in codes}, {c: 2.0 for c in codes})
    db.commit()

    payload = service.get_dashboard(
        db, sections=["meta", "intraday", "post_close", "config"]
    )
    assert payload["group"] == "broadEtf"
    assert payload["meta"]["group_id"] == "broadEtf"
    assert payload["meta"]["method_versions"]["intraday"] == "cluster_v1"
    assert payload["intraday"]["group"] == "broadEtf"
    assert "live" not in payload
    assert payload["post_close"]["scopes"]["all"]["fund_count"] == 15
    assert payload["post_close"]["scopes"]["core"]["fund_count"] == 11
    assert payload["config"]["enabled"] is True
    assert payload["coverage"]["share_sync"]["running"] is True
    assert calls and calls[0] == ["2026-12-24", "2026-12-25"]

    only_live = service.get_dashboard(db, sections=["live"])
    assert "live" in only_live
    assert "meta" not in only_live
    assert "intraday" not in only_live
    assert "post_close" not in only_live


def test_实时行情15只并区分异动(db, monkeypatch):
    def fake_quotes(codes):
        assert len(list(codes)) == 15
        return {
            "563360": {
                "code": "563360",
                "price": 1.2,
                "change_pct": 1.0,
                "turnover_yi": 20.0,
                "volume_ratio": 3.0,
                "premium_pct": 0.1,
                "quote_time": "2026-12-25T10:00:00",
            }
        }

    monkeypatch.setattr(service, "fetch_etf_quotes", fake_quotes)
    payload = service.live_payload(
        db, now=datetime(2026, 12, 25, 2, 0, tzinfo=timezone.utc)
    )
    assert len(payload["funds"]) == 15
    assert payload["anomaly_count"] == 1
    hit = next(f for f in payload["funds"] if f["code"] == "563360")
    assert hit["anomaly"] == "volume"
    assert hit["is_core"] is False


def _quote(code: str, *, price=4.10, iopv=4.00, turnover_yi=30.0, volume_ratio="3.2"):
    parts = ["0"] * 90
    parts[1] = "测试ETF"
    parts[2] = code
    parts[3] = str(price)
    parts[4] = "4.060"
    parts[5] = "4.060"
    parts[6] = "1000000"
    parts[30] = "20261225103000"
    parts[31] = "0.010"
    parts[32] = "0.25"
    parts[35] = f"{price}/1000000/{turnover_yi * 100_000_000:.0f}"
    parts[37] = f"{turnover_yi * 10000:.0f}"
    parts[49] = volume_ratio
    parts[78] = str(iopv)
    parts[81] = "4.0700"
    return old_service.parse_quote_line("v_sh" + code + '="' + "~".join(parts) + '";')


def test_盘中扫描覆盖15只并与旧扫描去重(db, monkeypatch):
    monkeypatch.setattr(service, "SessionLocal", _keep_open(db))
    monkeypatch.setattr(old_service, "SessionLocal", _keep_open(db))
    monkeypatch.setattr(service, "market_status", lambda *a, **k: "trading")
    monkeypatch.setattr(old_service, "market_status", lambda *a, **k: "trading")
    quotes = {
        "510300": _quote("510300"),
        "563360": _quote("563360"),
    }
    monkeypatch.setattr(service, "fetch_etf_quotes", lambda codes: quotes)
    monkeypatch.setattr(old_service, "fetch_etf_quotes", lambda codes: quotes)
    sent: list[tuple[str, str]] = []

    async def fake_deliver(channels, title, content):
        sent.append((title, content))
        return {"success": True, "channels": 1}

    monkeypatch.setattr(service, "_deliver", fake_deliver)
    monkeypatch.setattr(old_service, "_deliver", fake_deliver)
    now = datetime(2026, 12, 25, 2, 30, tzinfo=timezone.utc)

    result = asyncio.run(service.scan_intraday_once(now=now))
    assert result["triggered"] == 2
    assert len(sent) == 1
    assert "国家队监测异动" in sent[0][0]
    rows = db.query(NationalTeamAlert).all()
    assert len(rows) == 2

    # 再次扫描：冷却期内不重复
    again = asyncio.run(service.scan_intraday_once(now=now))
    assert again["triggered"] == 0
    # 旧国家队扫描复用同一张表，不再为 510300 重复推送
    old_result = asyncio.run(old_service.scan_intraday_once(now=now))
    assert old_result["triggered"] == 0
    assert db.query(NationalTeamAlert).count() == 2
    assert len(sent) == 1


def test_盘后摘要全池推送并与旧digest共用去重key(db, monkeypatch):
    monkeypatch.setattr(service, "SessionLocal", _keep_open(db))
    monkeypatch.setattr(old_service, "SessionLocal", _keep_open(db))
    monkeypatch.setattr(service, "is_trading_day", lambda *a, **k: True)
    monkeypatch.setattr(old_service, "is_trading_day", lambda *a, **k: True)
    monkeypatch.setattr(service, "_sync_share_data", lambda *a, **k: None)
    monkeypatch.setattr(etf_share_service, "target_trade_dates", lambda days=5, end=None: ["2026-12-24", "2026-12-25"])

    codes = list(universe.BROAD_CODES)
    _seed_day(db, "2026-12-24", codes, {c: 100.0 for c in codes}, {c: 2.0 for c in codes})
    day2 = {c: 100.0 for c in codes}
    day2["563360"] = 130.0
    _seed_day(db, "2026-12-25", codes, day2, {c: 2.0 for c in codes})
    db.commit()
    sent: list[tuple[str, str]] = []

    async def fake_deliver(channels, title, content):
        sent.append((title, content))
        return {"success": True, "channels": 1}

    monkeypatch.setattr(service, "_deliver", fake_deliver)
    now = datetime(2026, 12, 25, 9, 30, tzinfo=timezone.utc)  # 17:30 北京

    result = asyncio.run(service.post_close_digest_once(now=now))
    assert result["triggered"] is True
    assert len(sent) == 1
    assert "【国家队监测】" in sent[0][0]
    assert "全池 15 只估算净申购 +60.0 亿元" in sent[0][1]
    assert "核心 11 只 +0.0 亿元" in sent[0][1]
    alert = db.query(NationalTeamAlert).filter_by(kind="daily_share").one()
    assert alert.code == "POOL"
    assert alert.detail["scope"] == "broad_etf"
    assert alert.detail["core_net_buy_yi"] == pytest.approx(0.0)

    old = asyncio.run(old_service.post_close_digest_once(now=now))
    assert old.get("skipped") == "already_checked"
    assert len(sent) == 1


def test_盘后摘要缺失新基金时不推送且不占用旧digest(db, monkeypatch):
    monkeypatch.setattr(service, "SessionLocal", _keep_open(db))
    monkeypatch.setattr(service, "is_trading_day", lambda *a, **k: True)
    monkeypatch.setattr(service, "_sync_share_data", lambda *a, **k: None)
    monkeypatch.setattr(etf_share_service, "target_trade_dates", lambda days=5, end=None: ["2026-12-24", "2026-12-25"])
    core = list(universe.CORE_FUND_CODES)
    _seed_day(db, "2026-12-24", core, {c: 100.0 for c in core}, {c: 2.0 for c in core})
    day2 = {c: 100.0 for c in core}
    day2["510300"] = 130.0
    _seed_day(db, "2026-12-25", core, day2, {c: 2.0 for c in core})
    db.commit()
    sent = []

    async def fake_deliver(channels, title, content):
        sent.append(title)
        return {"success": True, "channels": 1}

    monkeypatch.setattr(service, "_deliver", fake_deliver)
    now = datetime(2026, 12, 25, 9, 30, tzinfo=timezone.utc)
    result = asyncio.run(service.post_close_digest_once(now=now))
    assert result["skipped"] == "partial"
    assert sent == []
    assert old_service._get_setting(db, old_service._DAILY_DIGEST_KEY) == ""


def test_宽基接口配置与分段读取(db, monkeypatch):
    app = FastAPI()
    app.include_router(etf_shares_api.router, prefix="/api/etf-shares")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    assert client.get("/api/etf-shares/broad-etf/config").json()["enabled"] is True
    response = client.put(
        "/api/etf-shares/broad-etf/config",
        json={"volume_ratio_threshold": 3.5, "daily_net_buy_threshold_yi": 40},
    )
    assert response.status_code == 200
    assert response.json()["volume_ratio_threshold"] == 3.5
    assert response.json()["daily_net_buy_threshold_yi"] == 40.0
    bad = client.put(
        "/api/etf-shares/broad-etf/config",
        json={"cooldown_minutes": 0},
    )
    assert bad.status_code == 400

    monkeypatch.setattr(
        intraday_flow_service,
        "get_payload",
        lambda date=None, force=False: _fake_intraday_payload(),
    )
    monkeypatch.setattr(service, "live_payload", lambda db, now=None: {"funds": [], "alerts": []})
    monkeypatch.setattr(
        service, "_maybe_start_sync", lambda *a, **k: {"running": False, "state": "idle"}
    )
    monkeypatch.setattr(
        etf_share_service,
        "target_trade_dates",
        lambda days=90, end=None: ["2026-12-25"],
    )
    codes = list(universe.BROAD_CODES)
    _seed_day(db, "2026-12-25", codes, {c: 100.0 for c in codes}, {c: 2.0 for c in codes})
    db.commit()
    payload = client.get(
        "/api/etf-shares/broad-etf/dashboard?days=30&sections=meta,intraday,post_close"
    )
    assert payload.status_code == 200
    body = payload.json()
    assert body["meta"]["group_id"] == "broadEtf"
    assert body["intraday"]["group"] == "broadEtf"
    assert body["post_close"]["scopes"]["all"]["fund_count"] == 15
    assert "live" not in body
    refreshed = client.post(
        "/api/etf-shares/broad-etf/refresh?days=30&sections=meta,post_close"
    )
    assert refreshed.status_code == 200

    async def fake_test(session):
        return {"success": False, "error": "没有可用的通知渠道", "channels": 0}

    monkeypatch.setattr(service, "send_test_notification", fake_test)
    test_res = client.post("/api/etf-shares/broad-etf/test-notify")
    assert test_res.status_code == 200
    assert test_res.json()["success"] is False


def test_统计刷新分发宽基分组(db, monkeypatch):
    captured: dict[str, object] = {}

    def fake_dashboard(session, *, days=90, sections=None, force=False, **kwargs):
        captured["sections"] = tuple(sections)
        captured["force"] = force
        return {"group": "broadEtf"}

    monkeypatch.setattr(service, "get_dashboard", fake_dashboard)
    result = statistics_refresh.load_group_curve(
        db, "broadEtf", 60, force=True
    )
    assert result == {"group": "broadEtf"}
    assert captured["force"] is True
    assert "intraday" in captured["sections"]


def test_调度器只执行国家队监测扫描与盘后摘要(db, monkeypatch):
    from src.modules.market import national_team_scheduler as scheduler_module

    calls: list[str] = []

    async def broad_scan(**kwargs):
        calls.append("broad_scan")
        return {"triggered": 0}

    async def broad_digest(**kwargs):
        calls.append("broad_digest")
        return {}

    monkeypatch.setattr(service, "scan_intraday_once", broad_scan)
    monkeypatch.setattr(service, "post_close_digest_once", broad_digest)
    scheduler = scheduler_module.NationalTeamScheduler()
    asyncio.run(scheduler._tick())
    assert calls == ["broad_scan", "broad_digest"]

    calls.clear()

    async def boom(**kwargs):
        calls.append("broad_scan_fail")
        raise RuntimeError("boom")

    monkeypatch.setattr(service, "scan_intraday_once", boom)
    asyncio.run(scheduler._tick())
    assert calls == ["broad_scan_fail", "broad_digest"]
