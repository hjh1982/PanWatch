"""异动板块云图的行情解析、异动分、选板块与接口测试。"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.modules.market import anomaly_board_service as service
from src.modules.market.api import discovery as discovery_api


def _board(code, name, **overrides):
    row = {
        "code": code,
        "name": name,
        "change_pct": 3.0,
        "speed": 1.0,
        "amount": 5e9,
        "float_market_value": 8e10,
        "total_market_value": 9e10,
        "main_inflow": 2.5e8,
        "up": 30,
        "down": 10,
        "lead_stock": "领涨股",
        "lead_pct": 10.0,
    }
    row.update(overrides)
    return row


def _stock(symbol, name, pct, *, cap=1e10, amount=5e8):
    return {
        "symbol": symbol,
        "market": "CN",
        "name": name,
        "price": 10.0,
        "change_pct": pct,
        "change_amount": round(pct / 10, 2),
        "amount": amount,
        "turnover_rate": 3.2,
        "total_market_value": cap * 1.1,
        "float_market_value": cap,
        "main_inflow": amount * 0.05,
    }


@pytest.fixture(autouse=True)
def _clear_cache():
    service.clear_cache()
    yield
    service.clear_cache()


def test_解析概念板块行情并保留异动字段():
    """clist 的 diff 兼容 dict/list，坏行丢弃，涨速/主力/涨跌家数/领涨股原样解析。"""
    payload = {
        "data": {
            "diff": {
                "0": {
                    "f12": "BK1127", "f14": "AI芯片", "f3": 4.2, "f22": 1.5, "f6": 1.2e10,
                    "f21": 2e11, "f20": 2.2e11, "f62": 9e8, "f104": 66, "f105": 12,
                    "f128": "寒武纪-U", "f136": 12.34,
                },
                "1": {"f12": "bad", "f14": "坏代码", "f3": 1},
                "2": {"f12": "BK0001", "f14": ""},
            }
        }
    }

    rows = service.parse_board_payload(payload)

    assert len(rows) == 1
    row = rows[0]
    assert row["code"] == "BK1127"
    assert row["name"] == "AI芯片"
    assert row["change_pct"] == 4.2
    assert row["speed"] == 1.5
    assert row["amount"] == 1.2e10
    assert row["float_market_value"] == 2e11
    assert row["main_inflow"] == 9e8
    assert row["up"] == 66 and row["down"] == 12
    assert row["lead_stock"] == "寒武纪-U"
    assert row["lead_pct"] == 12.34


def test_解析成分股payload():
    """成分股 payload 解析出价格/涨跌幅/成交额/换手/流通市值，total 取接口值或条数。"""
    payload = {
        "data": {
            "total": 3,
            "diff": [
                {"f2": 25.5, "f3": 3.1, "f4": 0.77, "f6": 2.3e9, "f8": 4.5, "f12": "688256", "f14": "寒武纪-U", "f20": 1.1e11, "f21": 1.0e11, "f62": 2e8},
                {"f12": "", "f14": "坏行"},
                {"f12": "688041", "f14": "海光信息", "f2": 130.0, "f3": -1.2, "f21": 2e11},
            ],
        }
    }

    res = service.parse_stock_payload(payload)

    assert res["total"] == 3
    assert [s["symbol"] for s in res["stocks"]] == ["688256", "688041"]
    first = res["stocks"][0]
    assert first["name"] == "寒武纪-U"
    assert first["price"] == 25.5
    assert first["change_pct"] == 3.1
    assert first["float_market_value"] == 1.0e11
    assert first["turnover_rate"] == 4.5
    assert first["market"] == "CN"


def test_异动分按权重归一化并有封顶():
    """涨跌6%+涨速3%+主力净占比10%+涨跌家数失衡0.75 => 60.0 分。"""
    board = _board(
        "BK1127", "AI芯片",
        change_pct=6.0, speed=3.0, amount=1e10, main_inflow=1e9, up=70, down=10,
    )

    scored = service.score_board(board)

    assert scored["score"] == 60.0
    assert scored["main_ratio"] == 10.0
    assert scored["parts"] == {"pct": 0.225, "speed": 0.2, "main": 0.1, "breadth": 0.075}

    capped = service.score_board(
        _board("BK0002", "封顶", change_pct=99.0, speed=99.0, amount=1e10, main_inflow=9e9, up=100, down=0)
    )
    assert capped["score"] == 100.0


def test_选板块剔除噪声与低门槛并按异动分排序():
    """噪声板块、低成交额、少涨跌家数被淘汰；方向过滤只留对应涨跌；按异动分取前 N。"""
    rows = [
        _board("BK0001", "融资融券", change_pct=9.0, speed=3.0, amount=9e10, main_inflow=9e9),
        _board("BK0002", "小成交", change_pct=9.0, speed=3.0, amount=1e8, main_inflow=1e7),
        _board("BK0003", "家数太少", change_pct=9.0, speed=3.0, up=3, down=2),
        _board("BK0004", "强拉升", change_pct=5.0, speed=2.0, amount=2e10, main_inflow=1.2e9, up=50, down=10),
        _board("BK0005", "跳水大跌", change_pct=-4.0, speed=-1.0, amount=1.5e10, main_inflow=-8e8, up=8, down=52),
        _board("BK0006", "温和小涨", change_pct=2.0, speed=0.5, amount=8e9, main_inflow=2e8, up=30, down=20),
    ]

    selected, stats = service.select_boards(rows, direction="all", limit=2)

    assert stats["total_boards"] == 6
    assert stats["theme_boards"] == 5
    assert stats["eligible"] == 3
    assert stats["up_boards"] == 2
    assert stats["down_boards"] == 1
    assert [b["code"] for b in selected] == ["BK0004", "BK0005"]
    assert stats["matched"] == 3 and stats["selected"] == 2
    assert selected[0]["score"] > selected[1]["score"] > 0

    up, up_stats = service.select_boards(rows, direction="up", limit=10)
    assert up_stats["matched"] == 2
    assert [b["code"] for b in up] == ["BK0004", "BK0006"]
    assert all(b["change_pct"] > 0 for b in up)

    down, _ = service.select_boards(rows, direction="down", limit=10)
    assert [b["code"] for b in down] == ["BK0005"]


def test_limit与方向入参归一化():
    """limit 收敛到 1-24；未知方向回落到 all。"""
    assert service.clamp_limit(None) == 16
    assert service.clamp_limit(0) == 1
    assert service.clamp_limit(999) == 24
    assert service.clamp_limit("abc") == 16
    assert service.normalize_direction("UP") == "up"
    assert service.normalize_direction("bogus") == "all"


def test_组装快照并缓存成分股请求(monkeypatch):
    """快照包含入选板块的异动分与成分股；同参数二次调用命中缓存不重复拉取。"""
    quotes = [
        _board("BK1127", "AI芯片", change_pct=5.0, speed=2.0, amount=2e10, main_inflow=1.2e9, up=50, down=10),
        _board("BK0005", "跳水", change_pct=-4.0, speed=-1.0, amount=1.5e10, main_inflow=-8e8, up=8, down=52),
    ]
    stock_calls: list[str] = []

    monkeypatch.setattr(service, "fetch_board_quotes", lambda: quotes)

    def fake_stocks(code: str, *, limit=service.STOCKS_PER_BOARD):
        stock_calls.append(code)
        return {
            "stocks": [_stock("688256", f"{code}龙头", 8.0), _stock("688041", f"{code}跟风", -1.0)],
            "total": 88,
        }

    monkeypatch.setattr(service, "fetch_board_stocks", fake_stocks)

    payload = service.build_snapshot(limit=2, direction="all")

    assert [g["code"] for g in payload["groups"]] == ["BK1127", "BK0005"]
    assert stock_calls == ["BK1127", "BK0005"]
    group = payload["groups"][0]
    assert group["name"] == "AI芯片"
    assert group["score"] > 0 and set(group["parts"]) == {"pct", "speed", "main", "breadth"}
    assert group["main_ratio"] == 6.0
    assert group["stock_total"] == 88
    assert [s["name"] for s in group["stocks"]] == ["BK1127龙头", "BK1127跟风"]
    stats = payload["stats"]
    assert stats["selected"] == 2 and stats["matched"] == 2
    assert stats["direction"] == "all" and stats["limit"] == 2
    assert stats["min_amount"] == service.MIN_AMOUNT
    assert stats["as_of"] > 0

    again = service.build_snapshot(limit=2, direction="all")
    assert again is payload
    assert stock_calls == ["BK1127", "BK0005"]


def test_行情不可用抛异常(monkeypatch):
    """板块行情拉不到时抛 AnomalyBoardUnavailable，由路由映射为 503。"""
    monkeypatch.setattr(service, "fetch_board_quotes", lambda: [])

    with pytest.raises(service.AnomalyBoardUnavailable):
        service.build_snapshot(limit=16, direction="all")


def test_拉取板块列表保持fs原始写法(monkeypatch):
    """请求东财时 fs 的 '+' 不被二次编码，且带上异动所需字段。"""
    captured: dict = {}

    def fake_get(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return {"data": {"diff": [{"f12": "BK1127", "f14": "AI芯片", "f3": 1.2}]}}

    monkeypatch.setattr(service, "market_get", fake_get)

    rows = service.fetch_board_quotes()

    assert rows and rows[0]["code"] == "BK1127"
    assert "fs=m:90+t:3+f:!50" in captured["url"]
    assert "f22" in captured["url"] and "f62" in captured["url"] and "f104" in captured["url"]
    assert captured["kwargs"]["host_key"] == "push2delay.eastmoney.com"


def test_异动板块接口与错误映射(monkeypatch):
    """接口透传 limit/direction；非法方向 400；数据源异常 503。"""
    app = FastAPI()
    app.include_router(discovery_api.router, prefix="/api/discovery")
    client = TestClient(app)
    called: dict = {}

    def fake_snapshot(*, limit=16, direction="all"):
        called.update(limit=limit, direction=direction)
        return {"groups": [], "stats": {"selected": 0, "direction": direction, "limit": limit}}

    monkeypatch.setattr(service, "build_snapshot", fake_snapshot)

    response = client.get("/api/discovery/anomaly-boards?limit=12&direction=up")

    assert response.status_code == 200
    assert called == {"limit": 12, "direction": "up"}
    assert response.json()["stats"]["selected"] == 0

    bad = client.get("/api/discovery/anomaly-boards?direction=sideways")
    assert bad.status_code == 400
    assert bad.json()["detail"]["code"] == "anomaly_boards_direction_invalid"

    def boom(*, limit=16, direction="all"):
        raise service.AnomalyBoardUnavailable("down")

    monkeypatch.setattr(service, "build_snapshot", boom)
    unavailable = client.get("/api/discovery/anomaly-boards")
    assert unavailable.status_code == 503
    assert unavailable.json()["detail"]["code"] == "anomaly_boards_unavailable"
