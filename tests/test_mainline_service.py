"""主线日历的板块解析、横截面打分、当日刷新、月度聚合与接口测试。"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.modules.market import mainline_service as service
from src.modules.market.api import mainlines as mainlines_api
from src.platform.persistence.database import Base, get_db
from src.platform.persistence.models import MarketMainlineDay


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


def test_解析概念板块页并过滤噪声板块():
    """gn.html 取 BK 链接最多的概念块，剔除昨日/指数/预增等非题材板块。"""
    html = (
        '<div class="pop-cont"><a href="/bkzj/BK0546.html">玻璃玻纤</a></div>'
        '<div class="pop-cont" style="display:none">'
        '<a href="/bkzj/BK0689.html">阿里概念</a>'
        '<a href="/bkzj/BK1127.html">AI芯片</a>'
        '<a href="/bkzj/BK1768.html">昨日龙虎榜</a>'
        '<a href="/bkzj/BK1700.html">2026中报预增</a>'
        '<a href="/bkzj/BK0500.html">融资融券</a>'
        '<a href="/bkzj/BK0501.html">微盘股</a>'
        '<a href="/bkzj/BK0502.html">MSCI中国</a>'
        '<a href="/bkzj/BK0503.html">机构重仓</a>'
        '<a href="/bkzj/BK0504.html">增发预案指数</a>'
        '</div>'
        '<div class="pop-cont"><a href="/bkzj/BK0149.html">安徽板块</a></div>'
    )

    boards = service.parse_gn_html(html)

    assert boards == [
        {"code": "BK0689", "name": "阿里概念"},
        {"code": "BK1127", "name": "AI芯片"},
    ]


def test_解析clist与日线payload():
    """clist 兼容 list/dict diff；日线解析字段并忽略坏行。"""
    clist = {
        "data": {
            "diff": {
                "0": {"f12": "BK0689", "f14": "阿里概念"},
                "1": {"f12": "BK1768", "f14": "昨日龙虎榜"},
            }
        }
    }
    assert service.parse_clist_payload(clist) == [{"code": "BK0689", "name": "阿里概念"}]

    kline = {
        "data": {
            "klines": [
                "2026-12-08,100.0,104.0,105.0,99.0,1000,3000000,5.0,5.0,4.0,10.0",
                "bad-row",
                "2026-12-09,104.0,-,106.0,102.0,1000,2000000,4.0,1.0,1.0,6.0",
            ]
        }
    }
    bars = service.parse_kline_payload(kline)

    assert len(bars) == 1
    assert bars[0]["date"] == "2026-12-08"
    assert bars[0]["close"] == 104.0
    assert bars[0]["change_pct"] == 5.0
    assert bars[0]["turnover"] == 10.0
    assert service.parse_kline_payload({"data": {"klines": "bad"}}) == []


def test_百分位排名并列取均值():
    assert service.percentile_ranks([1.0, 2.0, 3.0]) == [0.0, 50.0, 100.0]
    assert service.percentile_ranks([1.0, 2.0, 2.0, 3.0]) == [0.0, 50.0, 50.0, 100.0]
    assert service.percentile_ranks([3.0]) == [100.0]


def _flat_bars(
    days: list[str],
    *,
    strong_day: str | None = None,
    strong: tuple[float, float, float, float] | None = None,
) -> list[dict]:
    bars: list[dict] = []
    for day in days:
        close, change, amount, turnover = 100.0, 0.0, 100.0, 1.0
        if strong_day and strong and day == strong_day:
            close, change, amount, turnover = strong
        elif strong_day and strong and day > strong_day:
            close = strong[0]
        bars.append(
            {
                "date": day,
                "open": close,
                "close": close,
                "high": close,
                "low": close,
                "volume": 1000.0,
                "amount": amount,
                "amplitude": 0.0,
                "change_pct": change,
                "change_amount": 0.0,
                "turnover": turnover,
            }
        )
    return bars


def test_横截面打分选出主线且最多两条():
    days = [f"2026-12-{day:02d}" for day in range(1, 11)]
    boards: dict[str, dict] = {}
    for index in range(60):
        code = f"BK{1000 + index}"
        name = f"题材{index}"
        if index == 0:
            bars = _flat_bars(days, strong_day="2026-12-08", strong=(105.0, 5.0, 300.0, 10.0))
        elif index == 1:
            bars = _flat_bars(days, strong_day="2026-12-08", strong=(104.0, 4.0, 250.0, 8.0))
        else:
            bars = _flat_bars(days)
        boards[code] = {"code": code, "name": name, "bars": bars}

    results = service.compute_days(boards, ["2026-12-07", "2026-12-08"])

    quiet = results["2026-12-07"]
    assert quiet["has_mainline"] is False
    assert quiet["items"] == []
    assert len(quiet["candidates"]) == 5

    strong = results["2026-12-08"]
    assert strong["has_mainline"] is True
    assert [item["rank"] for item in strong["items"]] == [1, 2]
    assert [item["name"] for item in strong["items"]] == ["题材0", "题材1"]
    first = strong["items"][0]
    assert first["score"] == pytest.approx(100.0)
    assert first["ret1"] == pytest.approx(5.0)
    assert first["ret3"] == pytest.approx(5.0)
    assert first["amount_ratio"] == pytest.approx(3.0)
    assert len(strong["candidates"]) == 5
    assert strong["candidates"][0]["name"] == "题材0"
    assert strong["board_count"] == 60


def test_月度聚合(db):
    service.save_days(
        db,
        {
            "2026-12-24": {
                "has_mainline": True,
                "board_count": 500,
                "items": [{"rank": 1, "code": "BK1158", "name": "减速器"}],
                "candidates": [{"code": "BK1158", "name": "减速器"}],
            },
            "2026-12-25": {
                "has_mainline": False,
                "board_count": 500,
                "items": [],
                "candidates": [{"code": "BK0689", "name": "阿里概念"}],
            },
        },
    )

    payload = service.month_payload(db, "2026-12", datetime(2026, 12, 25, 16, 0))

    assert payload["month"] == "2026-12"
    assert payload["trading_days"] == 19
    assert payload["covered_days"] == 2
    assert payload["mainline_days"] == 1
    by_date = {day["date"]: day for day in payload["days"]}
    assert by_date["2026-12-24"]["weekday"] == 4
    assert by_date["2026-12-24"]["has_mainline"] is True
    assert by_date["2026-12-24"]["items"][0]["name"] == "减速器"
    assert by_date["2026-12-25"]["covered"] is True
    assert by_date["2026-12-25"]["has_mainline"] is False
    assert by_date["2026-12-01"]["covered"] is False
    assert by_date["2026-12-01"]["candidates"] == []

    with pytest.raises(ValueError):
        service.month_payload(db, "2026-13")
    assert service.month_payload(db, "2027-01", datetime(2026, 12, 25, 16, 0))["days"] == []


def test_收盘前取上一交易日():
    assert service.latest_scorable_date(datetime(2026, 12, 25, 14, 30)) == date(2026, 12, 24)
    assert service.latest_scorable_date(datetime(2026, 12, 25, 15, 10)) == date(2026, 12, 25)
    assert service.latest_scorable_date(datetime(2026, 12, 27, 10, 0)) == date(2026, 12, 25)


def test_当日刷新在板块列表为空时标记不可用(monkeypatch):
    monkeypatch.setattr(service, "latest_scorable_date", lambda now=None: date(2026, 12, 24))
    monkeypatch.setattr(service, "fetch_concept_boards", lambda: [])

    with pytest.raises(service.MainlineUnavailable):
        service.refresh_latest_day()


def test_当日刷新在日线连续失败时标记不可用(monkeypatch):
    monkeypatch.setattr(service, "latest_scorable_date", lambda now=None: date(2026, 12, 24))
    monkeypatch.setattr(service, "fetch_concept_boards", lambda: [{"code": f"BK{i:04d}", "name": f"题材{i}"} for i in range(20)])
    monkeypatch.setattr(service, "fetch_board_klines", lambda code, beg, end: [])

    with pytest.raises(service.MainlineUnavailable):
        service.refresh_latest_day()


def test_刷新指定交易日并写库(db, monkeypatch):
    monkeypatch.setattr(service, "fetch_concept_boards", lambda: [{"code": "BK1158", "name": "减速器"}])
    bars = [
        {"date": f"2026-12-{15 + i:02d}", "close": 100.0 + i, "amount": 100.0, "turnover": 1.0}
        for i in range(8)
    ]
    bars.append({"date": "2026-12-24", "close": 112.0, "amount": 260.0, "turnover": 2.6})
    monkeypatch.setattr(service, "fetch_board_klines", lambda code, beg, end: bars)

    result = service.refresh_day(date(2026, 12, 24), db=db)

    assert result["trade_date"] == "2026-12-24"
    assert service.month_payload(db, "2026-12", datetime(2026, 12, 24, 16, 0))["covered_days"] == 1


def test_回填整月只写日线中存在的交易日(db, monkeypatch):
    fixed_now = datetime(2026, 12, 25, 16, 0)
    monkeypatch.setattr(service, "fetch_concept_boards", lambda: [{"code": "BK1158", "name": "减速器"}])
    bars = [
        {"date": f"2026-12-{19 + i:02d}", "close": 100.0 + i, "amount": 100.0, "turnover": 1.0}
        for i in range(5)
    ]
    bars.append({"date": "2026-12-24", "close": 112.0, "amount": 260.0, "turnover": 2.6})
    monkeypatch.setattr(service, "fetch_board_klines", lambda code, beg, end: bars)

    result = service.refresh_month("2026-12", now=fixed_now, db=db)

    assert result["month"] == "2026-12"
    assert result["days"] == ["2026-12-24"]
    payload = service.month_payload(db, "2026-12", fixed_now)
    assert payload["covered_days"] == 1
    assert payload["mainline_days"] == 1


def test_回填空区间返回空结果(db, monkeypatch):
    fixed_now = datetime(2026, 12, 25, 16, 0)
    result = service.refresh_month("2027-01", now=fixed_now, db=db)
    assert result["days"] == []
    assert result["updated"] == 0


def test_当日刷新只写入最新交易日(db, monkeypatch):
    monkeypatch.setattr(service, "latest_scorable_date", lambda now=None: date(2026, 12, 24))
    monkeypatch.setattr(service, "fetch_concept_boards", lambda: [{"code": "BK1158", "name": "减速器"}])
    bars = [
        {"date": f"2026-12-{15 + i:02d}", "close": 100.0 + i, "amount": 100.0, "turnover": 1.0}
        for i in range(8)
    ]
    bars.append({"date": "2026-12-24", "close": 112.0, "amount": 260.0, "turnover": 2.6})
    monkeypatch.setattr(service, "fetch_board_klines", lambda code, beg, end: bars)
    monkeypatch.setattr(service, "SessionLocal", lambda: db)

    result = service.refresh_latest_day()

    assert result["trade_date"] == "2026-12-24"
    assert result["board_count"] == 1
    assert service.month_payload(db, "2026-12", datetime(2026, 12, 24, 16, 0))["covered_days"] == 1


def test_月度接口(db, monkeypatch):
    fixed_now = datetime(2026, 12, 25, 16, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    monkeypatch.setattr(service, "_local_now", lambda: fixed_now)
    app = FastAPI()
    app.include_router(mainlines_api.router, prefix="/api/market-mainlines")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    response = client.get("/api/market-mainlines/month?month=2026-12")

    assert response.status_code == 200
    assert response.json()["month"] == "2026-12"
    assert client.get("/api/market-mainlines/month?month=2026-13").status_code == 400


def test_刷新当日与回填整月接口(db, monkeypatch):
    fixed_now = datetime(2026, 12, 25, 16, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    monkeypatch.setattr(service, "_local_now", lambda: fixed_now)
    monkeypatch.setattr(service, "fetch_concept_boards", lambda: [{"code": "BK1158", "name": "减速器"}])
    bars = [
        {"date": f"2026-12-{15 + i:02d}", "close": 100.0 + i, "amount": 100.0, "turnover": 1.0}
        for i in range(8)
    ]
    bars.append({"date": "2026-12-24", "close": 112.0, "amount": 260.0, "turnover": 2.6})
    monkeypatch.setattr(service, "fetch_board_klines", lambda code, beg, end: bars)

    app = FastAPI()
    app.include_router(mainlines_api.router, prefix="/api/market-mainlines")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    day_response = client.post("/api/market-mainlines/refresh", json={"day": "2026-12-24"})
    assert day_response.status_code == 200
    assert day_response.json()["trade_date"] == "2026-12-24"

    month_response = client.post("/api/market-mainlines/refresh-month", json={"month": "2026-12"})
    assert month_response.status_code == 200
    assert month_response.json()["month"] == "2026-12"

    assert client.post("/api/market-mainlines/refresh-month", json={"month": "2026-13"}).status_code == 400


def test_刷新接口数据源不可用返回503(db, monkeypatch):
    monkeypatch.setattr(service, "latest_scorable_date", lambda now=None: date(2026, 12, 24))
    monkeypatch.setattr(service, "fetch_concept_boards", lambda: [])

    app = FastAPI()
    app.include_router(mainlines_api.router, prefix="/api/market-mainlines")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    response = client.post("/api/market-mainlines/refresh", json={})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "mainline_source_unavailable"

