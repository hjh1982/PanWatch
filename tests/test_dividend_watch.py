"""个股股息率监控：指标计算、持仓初始化、列表维护与路由分发测试。"""

from __future__ import annotations

from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.modules.market import dividend_watch_service as service
from src.modules.market.api import etf_shares as etf_shares_api
from src.platform.persistence.database import Base, get_db
from src.platform.persistence.models import (
    AppSettings,
    DividendWatchItem,
    Position,
    Stock,
)

_TODAY = date(2026, 12, 2)

_ROWS_SHENHUA = [
    {
        "SECURITY_CODE": "601088",
        "PRETAX_BONUS_RMB": 10.3,
        "REPORT_DATE": "2025-12-31 00:00:00",
        "EX_DIVIDEND_DATE": "2026-07-13 00:00:00",
        "ASSIGN_PROGRESS": "实施分配",
        "BASIC_EPS": 2.66,
    },
    {
        "SECURITY_CODE": "601088",
        "PRETAX_BONUS_RMB": 9.8,
        "REPORT_DATE": "2025-06-30 00:00:00",
        "EX_DIVIDEND_DATE": "2025-11-10 00:00:00",
        "ASSIGN_PROGRESS": "实施分配",
        "BASIC_EPS": 1.24,
    },
    {
        "SECURITY_CODE": "601088",
        "PRETAX_BONUS_RMB": 9.8,
        "REPORT_DATE": "2026-06-30 00:00:00",
        "EX_DIVIDEND_DATE": "2026-10-26 00:00:00",
        "ASSIGN_PROGRESS": "实施分配",
        "BASIC_EPS": 1.339,
    },
    {
        "SECURITY_CODE": "601088",
        "PRETAX_BONUS_RMB": 30,
        "REPORT_DATE": "2026-06-30 00:00:00",
        "EX_DIVIDEND_DATE": None,
        "ASSIGN_PROGRESS": "董事会预案",
        "BASIC_EPS": 1.339,
    },
]


@pytest.fixture
def db_session():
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


@pytest.fixture
def api_client(db_session, monkeypatch):
    monkeypatch.setattr(
        service,
        "_fetch_prices",
        lambda symbols: {
            symbol: {"name": f"名称{symbol}", "price": 49.7} for symbol in symbols
        },
    )
    monkeypatch.setattr(
        service,
        "_fetch_dividends",
        lambda symbols: {symbol: list(_ROWS_SHENHUA) for symbol in symbols},
    )
    app = FastAPI()
    app.include_router(etf_shares_api.router, prefix="/api/etf-shares")
    app.dependency_overrides[get_db] = lambda: db_session
    return TestClient(app)


def test_股息率按近12个月除息分红计算_实际分红比例按最近年报年度():
    metrics = service.compute_metrics(
        "601088", 49.7, _ROWS_SHENHUA, _TODAY
    )

    assert metrics["dividend_per_share_ttm"] == 2.01
    assert metrics["dividend_yield"] == 4.04
    assert metrics["payout_ratio"] == 75.56
    assert metrics["payout_year"] == 2025


def test_未实施预案不计入且缺少年报时不给分红比例():
    rows = [
        {
            "PRETAX_BONUS_RMB": 10,
            "REPORT_DATE": "2026-06-30",
            "EX_DIVIDEND_DATE": None,
            "ASSIGN_PROGRESS": "董事会预案",
            "BASIC_EPS": 2,
        },
        {
            "PRETAX_BONUS_RMB": 10,
            "REPORT_DATE": "2025-09-30",
            "EX_DIVIDEND_DATE": "2026-02-11",
            "ASSIGN_PROGRESS": "实施分配",
            "BASIC_EPS": 1.5,
        },
    ]

    metrics = service.compute_metrics("600900", None, rows, _TODAY)

    assert metrics["dividend_per_share_ttm"] == 1.0
    assert metrics["dividend_yield"] is None
    assert metrics["payout_ratio"] is None
    assert metrics["payout_year"] is None


def test_首次读取按持仓A股初始化并跳过ETF与港股(db_session):
    stocks = [
        Stock(symbol="600900", name="长江电力", market="CN", sort_order=0),
        Stock(symbol="159915", name="创业板ETF", market="CN", sort_order=1),
        Stock(symbol="00700", name="腾讯控股", market="HK", sort_order=2),
    ]
    db_session.add_all(stocks)
    db_session.flush()
    for stock in stocks:
        db_session.add(
            Position(
                account_id=1,
                stock_id=stock.id,
                cost_price=1,
                quantity=1,
            )
        )
    db_session.commit()

    items = service.list_items(db_session)

    assert [item.symbol for item in items] == ["600900"]
    assert (
        db_session.query(AppSettings)
        .filter(AppSettings.key == service._SEED_MARKER_KEY)
        .first()
        is not None
    )


def test_删除全部后不会再次按持仓回填(db_session):
    stock = Stock(symbol="600900", name="长江电力", market="CN")
    db_session.add(stock)
    db_session.flush()
    db_session.add(Position(account_id=1, stock_id=stock.id, cost_price=1, quantity=1))
    db_session.commit()

    first = service.list_items(db_session)
    assert len(first) == 1
    service.remove_item(db_session, first[0].id)

    assert service.list_items(db_session) == []


def test_添加与更新承诺分红比例与到期年份(db_session, monkeypatch):
    monkeypatch.setattr(service, "_fetch_prices", lambda symbols: {})
    item = service.add_item(db_session, "601088", "中国神华")

    assert item.symbol == "601088"
    assert item.committed_payout_ratio is None
    assert item.committed_expiry_year is None

    with pytest.raises(service.DividendWatchExists):
        service.add_item(db_session, "601088", "中国神华")

    updated = service.update_item(db_session, item.id, 65.0)
    assert updated.committed_payout_ratio == 65.0

    year_updated = service.update_item(db_session, item.id, committed_expiry_year=2027)
    assert year_updated.committed_expiry_year == 2027
    assert year_updated.committed_payout_ratio == 65.0

    with pytest.raises(service.DividendWatchError):
        service.update_item(db_session, item.id, 120)

    with pytest.raises(service.DividendWatchError):
        service.update_item(db_session, item.id, committed_expiry_year=1999)

    with pytest.raises(service.DividendWatchError):
        service.update_item(db_session, item.id, committed_expiry_year=2101)

    with pytest.raises(service.DividendWatchError):
        service.add_item(db_session, "159915", "创业板ETF")


def test_列表接口返回指标并可维护自选(api_client):
    created = api_client.post(
        "/api/etf-shares/dividend-watch/items",
        json={"symbol": "601088", "name": "中国神华", "market": "CN"},
    )
    assert created.status_code == 200

    payload = api_client.get(
        "/api/etf-shares/curve?group=dividendWatch&days=90"
    ).json()
    assert payload["group"] == "dividendWatch"
    assert len(payload["rows"]) == 1
    row = payload["rows"][0]
    assert row["symbol"] == "601088"
    assert row["dividend_yield"] == 4.04
    assert row["payout_ratio"] == 75.56
    assert row["committed_payout_ratio"] is None
    assert row["committed_expiry_year"] is None

    updated = api_client.patch(
        f"/api/etf-shares/dividend-watch/items/{row['id']}",
        json={"committed_payout_ratio": 65},
    )
    assert updated.status_code == 200
    assert updated.json()["committed_payout_ratio"] == 65.0

    year_updated = api_client.patch(
        f"/api/etf-shares/dividend-watch/items/{row['id']}",
        json={"committed_expiry_year": 2027},
    )
    assert year_updated.status_code == 200
    assert year_updated.json()["committed_expiry_year"] == 2027
    assert year_updated.json()["committed_payout_ratio"] == 65.0

    duplicate = api_client.post(
        "/api/etf-shares/dividend-watch/items",
        json={"symbol": "601088", "name": "中国神华", "market": "CN"},
    )
    assert duplicate.status_code == 409

    removed = api_client.delete(
        f"/api/etf-shares/dividend-watch/items/{row['id']}"
    )
    assert removed.status_code == 200
    assert api_client.get(
        "/api/etf-shares/curve?group=dividendWatch&days=90"
    ).json()["rows"] == []
