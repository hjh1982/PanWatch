"""申万一级行业股息率：对齐、指标、缓存与接口转发。"""

from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.modules.market import sector_dividend_yield_service as service
from src.modules.market.api import etf_shares as etf_shares_api
from src.platform.persistence.database import get_db


def test_行业payload按日期对齐并计算30天变化():
    industries = {
        "801010": {"2026-09-30": 1.0, "2026-10-30": 1.2},
        "801780": {"2026-09-30": 4.4, "2026-10-30": 4.5},
    }

    payload = service.build_payload(industries)

    assert payload["group"] == "sectorDividendYield"
    assert payload["dates"] == ["2026-09-30", "2026-10-30"]
    assert payload["series"]["801010"] == [1.0, 1.2]
    assert payload["series"]["801780"] == [4.4, 4.5]
    metrics = {item["id"]: item for item in payload["metrics"]}
    assert metrics["801010"]["label"] == "农林牧渔"
    assert metrics["801010"]["delta"] == 0.2
    assert metrics["801010"]["percentile"] == 100.0
    assert metrics["801780"]["latest"] == 4.5
    assert payload["coverage"] == {
        "trading_days": 2,
        "target": 2,
        "complete": True,
    }
    assert payload["sources"][0]["start"] == "2026-09-30"
    assert payload["sources"][0]["latest"] == "2026-10-30"


def test_空数据payload():
    payload = service.build_payload({})

    assert payload["dates"] == []
    assert payload["series"] == {}
    assert payload["metrics"] == []
    assert payload["as_of"] is None
    assert payload["coverage"]["complete"] is True


def test_曲线接口转发行业股息率分组(monkeypatch):
    calls = []

    def fake_payload(group_id, days, *, force=False):
        calls.append((group_id, days, force))
        return {"group": group_id}

    monkeypatch.setattr(service, "get_curve_payload", fake_payload)
    app = FastAPI()
    app.include_router(etf_shares_api.router, prefix="/api/etf-shares")
    app.dependency_overrides[get_db] = lambda: None

    response = TestClient(app).get(
        "/api/etf-shares/curve?group=sectorDividendYield&days=90"
    )

    assert response.status_code == 200
    assert calls == [("sectorDividendYield", 90, False)]


def test_首次加载缓存后不再抓取(monkeypatch, statistics_db):
    fetch = Mock(return_value={"2026-10-30": 1.8})
    monkeypatch.setattr(service, "_fetch_industry", fetch)

    first = service.load_rows()
    assert set(first["industries"]) == {code for code, _ in service.INDUSTRIES}
    assert fetch.call_count == len(service.INDUSTRIES)

    fetch.reset_mock()
    second = service.load_rows()

    assert second == first
    fetch.assert_not_called()
