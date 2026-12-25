"""盘中放量簇监测的解析、聚类、归因与接口单元测试。"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.modules.market import intraday_flow_service as service
from src.modules.market.api import etf_shares as etf_shares_api

YI = 1e8
DATES = [
    "2026-12-21",
    "2026-12-22",
    "2026-12-23",
    "2026-12-24",
    "2026-12-25",
]


def _parsed(amounts: dict[str, float] | None = None, prices: dict[str, float] | None = None):
    return service.ParsedDay(prices=prices or {}, amounts=amounts or {})


def _base_pool_days() -> dict[str, dict[str, service.ParsedDay]]:
    """前 4 日每分钟 510300/159915 各 1 亿，构建 2 亿总基线。"""
    times = ["09:30", "09:31", "09:32", "09:33", "14:59"]
    return {
        "510300": {day: _parsed({t: 1 * YI for t in times}) for day in DATES[:4]},
        "159915": {day: _parsed({t: 1 * YI for t in times}) for day in DATES[:4]},
    }


def _base_index_days() -> dict[str, dict[str, service.ParsedDay]]:
    return {
        "000300": {
            DATES[0]: _parsed(prices={"14:59": 100.0}),
            DATES[1]: _parsed(prices={"14:59": 100.0}),
            DATES[2]: _parsed(prices={"14:59": 100.0}),
            DATES[3]: _parsed(prices={"14:59": 100.0}),
            DATES[4]: _parsed(prices={"09:30": 100.0, "09:31": 101.0, "14:59": 99.0}),
        }
    }


def _selected_pool_days() -> dict[str, dict[str, service.ParsedDay]]:
    days = _base_pool_days()
    days["510300"][DATES[4]] = _parsed(
        {
            "09:30": 1 * YI,
            "09:31": 5 * YI,
            "09:32": 4 * YI,
            "09:33": 1 * YI,
            "14:59": 10 * YI,
        }
    )
    days["159915"][DATES[4]] = _parsed(
        {t: 1 * YI for t in ["09:30", "09:31", "09:32", "09:33", "14:59"]}
    )
    return days


def test_解析腾讯五日分时_差分成交额并裁掉盘后():
    payload = {
        "data": {
            "sh510300": {
                "qt": {"sh510300": ["1", "300ETF", "510300", "4.0", "3.9"]},
                "data": [
                    {
                        "date": "20261225",
                        "data": [
                            "0930 4.00 100 100000000.00",
                            "0931 4.01 200 250000000.00",
                            "1130 4.02 300 500000000.00",
                            "1300 4.02 300 500000000.00",
                            "1301 4.03 350 560000000.00",
                            "1500 4.04 400 700000000.00",
                            "1501 4.04 500 800000000.00",
                            "1530 4.04 600 900000000.00",
                        ],
                    }
                ],
            }
        }
    }

    days, prev_close = service.parse_tencent_days(payload, "sh510300")

    assert prev_close == pytest.approx(3.9)
    assert list(days) == ["2026-12-25"]
    day = days["2026-12-25"]
    assert "15:01" not in day.prices
    assert "15:30" not in day.prices
    assert day.amounts["09:30"] == pytest.approx(100000000.0)
    assert day.amounts["09:31"] == pytest.approx(150000000.0)
    assert day.amounts["13:00"] == pytest.approx(0.0)
    assert day.amounts["13:01"] == pytest.approx(60000000.0)
    assert day.amounts["15:00"] == pytest.approx(140000000.0)
    assert service.parse_tencent_days(None, "sh510300") == ({}, None)


def test_解析东方财富指数兜底分时():
    payload = {
        "data": {
            "preClose": 2500.5,
            "trends": [
                "2026-12-24 09:30,2500.0,2501.0",
                "2026-12-24 09:31,2501.0,2502.0",
                "2026-12-25 14:59,2510.0,2511.0",
            ],
        }
    }

    days, prev_close = service.parse_eastmoney_days(payload)

    assert prev_close == pytest.approx(2500.5)
    assert days["2026-12-24"].prices == {"09:30": 2501.0, "09:31": 2502.0}
    assert days["2026-12-25"].prices == {"14:59": 2511.0}


def test_放量簇合并_排名_归因与指数走势():
    payload = service.compute_payload(
        _selected_pool_days(),
        _base_index_days(),
        {},
    )

    assert payload["date"] == "2026-12-25"
    assert payload["dates"] == DATES[1:]
    assert payload["summary"]["baseline_days"] == 4
    assert payload["summary"]["pool_available"] == 2
    assert payload["summary"]["cluster_count"] == 2
    assert payload["summary"]["total_clusters"] == 2
    assert payload["summary"]["net_excess_yi"] == pytest.approx(16.0)
    assert payload["summary"]["cluster_total_yi"] == pytest.approx(16.0)
    assert payload["summary"]["cluster_share_of_net_excess"] == pytest.approx(100.0)

    series_by_time = {item["time"]: item for item in payload["series"]}
    assert series_by_time["09:30"]["ratio"] == pytest.approx(1.0)
    assert series_by_time["09:30"]["qualified"] is False
    assert series_by_time["09:31"]["amount_yi"] == pytest.approx(6.0)
    assert series_by_time["09:31"]["baseline_yi"] == pytest.approx(2.0)
    assert series_by_time["09:31"]["ratio"] == pytest.approx(3.0)
    assert series_by_time["09:31"]["qualified"] is True

    clusters = payload["clusters"]
    assert [(c["start"], c["end"]) for c in clusters] == [
        ("09:31", "09:32"),
        ("14:59", "14:59"),
    ]
    assert [c["label"] for c in clusters] == ["②", "①"]
    assert [c["rank"] for c in clusters] == [2, 1]
    first, second = clusters
    assert first["minutes"] == 2
    assert first["excess_yi"] == pytest.approx(7.0)
    assert first["peak_ratio"] == pytest.approx(3.0)
    assert first["net_excess_share"] == pytest.approx(43.8)
    assert first["attribution"] == [
        {"category": "hs300", "label": "沪深300", "share": 100.0, "amount_yi": 7.0}
    ]
    assert second["excess_yi"] == pytest.approx(9.0)
    assert second["peak_ratio"] == pytest.approx(5.5)
    assert second["attribution"][0]["amount_yi"] == pytest.approx(9.0)

    assert payload["attribution"] == [
        {"category": "hs300", "label": "沪深300", "share": 100.0, "amount_yi": 16.0}
    ]

    indices = payload["indices"]
    assert [item["code"] for item in indices] == ["000300"]
    assert indices[0]["points"] == [
        ["09:30", 0.0],
        ["09:31", 1.0],
        ["14:59", -1.0],
    ]
    missing_codes = {item["code"] for item in payload["missing_indices"]}
    assert {"000001", "932000"} <= missing_codes


def test_可切换日期并重新按前几日计算基线():
    payload = service.compute_payload(
        _selected_pool_days(),
        _base_index_days(),
        {},
        requested_date="2026-12-23",
    )

    assert payload["date"] == "2026-12-23"
    assert payload["summary"]["baseline_days"] == 2
    assert payload["summary"]["cluster_count"] == 0
    assert payload["clusters"] == []
    assert payload["series"][1]["amount_yi"] == pytest.approx(2.0)


def test_超过八簇时只保留峰值前八并按时间排序():
    times = [f"10:{minute:02d}" for minute in range(20)]
    days: dict[str, dict[str, service.ParsedDay]] = {
        "510300": {
            day: _parsed({t: 1 * YI for t in times}) for day in DATES[:4]
        },
        "159915": {
            day: _parsed({t: 1 * YI for t in times}) for day in DATES[:4]
        },
    }
    selected_510300: dict[str, float] = {}
    selected_159915: dict[str, float] = {}
    for index, clock in enumerate(times):
        if index % 2 == 0:
            burst = (5 + index // 2) * YI
            selected_510300[clock] = burst
        else:
            selected_510300[clock] = 1 * YI
        selected_159915[clock] = 1 * YI
    days["510300"][DATES[4]] = _parsed(selected_510300)
    days["159915"][DATES[4]] = _parsed(selected_159915)

    payload = service.compute_payload(days, {}, {})

    assert payload["summary"]["total_clusters"] == 10
    clusters = payload["clusters"]
    assert len(clusters) == 8
    assert {c["label"] for c in clusters} == set(service.CLUSTER_LABELS)
    assert [c["start"] for c in clusters] == sorted(c["start"] for c in clusters)
    assert clusters[0]["start"] == "10:04"
    assert clusters[0]["rank"] == 8
    assert clusters[-1]["start"] == "10:18"
    assert clusters[-1]["rank"] == 1
    assert clusters[-1]["peak_ratio"] == pytest.approx(7.5)


def test_请求日期非法或不在五日窗口时拒绝():
    with pytest.raises(service.InvalidFlowDate):
        service.compute_payload(_selected_pool_days(), {}, {}, requested_date="2026-12-30")
    with pytest.raises(service.InvalidFlowDate):
        service.compute_payload(_selected_pool_days(), {}, {}, requested_date="not-a-date")


def test_盘中放量接口转发日期与刷新参数(monkeypatch):
    calls: list[tuple[str | None, bool]] = []

    def fake_payload(requested_date=None, *, force=False):
        calls.append((requested_date, force))
        return {"group": "intradayFlow", "date": requested_date, "clusters": []}

    monkeypatch.setattr(service, "get_payload", fake_payload)
    app = FastAPI()
    app.include_router(etf_shares_api.router, prefix="/api/etf-shares")

    response = TestClient(app).get(
        "/api/etf-shares/intraday-flow?date=2026-12-24&refresh=1"
    )

    assert response.status_code == 200
    assert response.json()["date"] == "2026-12-24"
    assert calls == [("2026-12-24", True)]


def test_盘中放量接口日期错误返回四百(monkeypatch):
    def fake_payload(requested_date=None, *, force=False):
        raise service.InvalidFlowDate("所选日期不在五日分时数据窗口内")

    monkeypatch.setattr(service, "get_payload", fake_payload)
    app = FastAPI()
    app.include_router(etf_shares_api.router, prefix="/api/etf-shares")

    response = TestClient(app).get("/api/etf-shares/intraday-flow?date=2026-12-30")

    assert response.status_code == 400
