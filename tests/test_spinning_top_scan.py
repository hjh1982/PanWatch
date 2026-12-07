"""全A螺旋桨扫描服务：清单过滤、命中判定与后台任务状态。"""

from __future__ import annotations

import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.modules.market import spinning_top_scan_service as svc
from src.modules.market.api import klines as klines_api
from src.platform.marketdata.collectors.kline_collector import KlineData


@pytest.fixture(autouse=True)
def _reset_state(monkeypatch):
    monkeypatch.setattr(svc, "_STATE", None)
    monkeypatch.setattr(svc, "_CONSECUTIVE_ERRORS", 0)
    yield


def _flat_bars(count: int) -> list[KlineData]:
    return [
        KlineData(date=f"2026-01-{i % 28 + 1:02d}", open=100.0, close=100.0, high=100.5, low=99.5, volume=1e6)
        for i in range(count)
    ]


def _spinning_top_bars() -> list[KlineData]:
    bars = _flat_bars(29)
    # 小实体(0.45) + 上下影各约 1.05/1.5 + 振幅 3.0 ≥ 1.2×ATR(1.0)
    bars.append(KlineData(date="2026-02-01", open=100.0, close=100.45, high=101.5, low=98.5, volume=2e6))
    return bars


def test_build_scan_universe_filters_market_and_prefix(monkeypatch):
    monkeypatch.setattr(svc, "get_stock_list", lambda: [
        {"symbol": "600900", "name": "长江电力", "market": "CN"},
        {"symbol": "000001", "name": "平安银行", "market": "CN"},
        {"symbol": "300750", "name": "宁德时代", "market": "CN"},
        {"symbol": "688981", "name": "中芯国际", "market": "CN"},
        {"symbol": "920113", "name": "邦泽创科", "market": "CN"},
        {"symbol": "430047", "name": "诺思兰德", "market": "CN"},
        {"symbol": "873771", "name": "海容股份", "market": "CN"},
        {"symbol": "00700", "name": "腾讯控股", "market": "HK"},
        {"symbol": "600900", "name": "长江电力(重复)", "market": "CN"},
    ])
    universe = svc.build_scan_universe()
    symbols = [item["symbol"] for item in universe]
    assert symbols == ["600900", "000001", "300750", "688981", "920113"]


def test_evaluate_symbol_detects_spinning_top(monkeypatch):
    monkeypatch.setattr(svc, "_fetch_scan_klines", lambda symbol: _spinning_top_bars())
    outcome, hit = svc._evaluate_symbol("600900")
    assert outcome == "hit"
    assert hit is not None
    assert hit["symbol"] == "600900"
    assert hit["close"] == 100.45
    assert hit["change_pct"] == 0.45


def test_evaluate_symbol_misses_large_body(monkeypatch):
    bars = _flat_bars(30)
    bars[-1] = KlineData(date="2026-02-01", open=100.0, close=104.0, high=104.2, low=99.8, volume=2e6)
    monkeypatch.setattr(svc, "_fetch_scan_klines", lambda symbol: bars)
    outcome, hit = svc._evaluate_symbol("600900")
    assert outcome == "miss"
    assert hit is None


def test_evaluate_symbol_errors_on_short_history(monkeypatch):
    monkeypatch.setattr(svc, "_fetch_scan_klines", lambda symbol: _flat_bars(10))
    outcome, hit = svc._evaluate_symbol("600900")
    assert outcome == "error"
    assert hit is None


def test_start_scan_collects_hits_in_background(monkeypatch):
    universe = [
        {"symbol": "600900", "name": "长江电力"},
        {"symbol": "000001", "name": "平安银行"},
    ]
    monkeypatch.setattr(svc, "build_scan_universe", lambda: universe)

    def fake_fetch(symbol: str) -> list[KlineData]:
        return _spinning_top_bars() if symbol == "600900" else _flat_bars(30)

    monkeypatch.setattr(svc, "_fetch_scan_klines", fake_fetch)

    started = svc.start_scan()
    assert started["status"] == "running"
    assert started["total"] == 2

    deadline = time.time() + 5
    state = started
    while state["status"] == "running" and time.time() < deadline:
        time.sleep(0.05)
        state = svc.get_state()

    assert state["status"] == "done"
    assert state["scanned"] == 2
    assert [hit["name"] for hit in state["hits"]] == ["长江电力"]


def test_scan_trips_breaker_when_source_dead(monkeypatch):
    universe = [{"symbol": f"6000{i:02d}", "name": f"股{i}"} for i in range(10)]
    monkeypatch.setattr(svc, "build_scan_universe", lambda: universe)
    monkeypatch.setattr(svc, "_BREAKER_CONSECUTIVE_ERRORS", 5)
    monkeypatch.setattr(svc, "_ERROR_RETRIES", 1)
    monkeypatch.setattr(svc, "_fetch_scan_klines", lambda symbol: _flat_bars(5))

    svc.start_scan()
    deadline = time.time() + 5
    state = svc.get_state()
    while state["status"] == "running" and time.time() < deadline:
        time.sleep(0.05)
        state = svc.get_state()

    assert state["status"] == "failed"
    assert state["errors"] >= 5


def test_scan_pauses_between_batches(monkeypatch):
    """参考 share 的节流节奏:每抓一批暂停一次,期间状态提示防限流暂停。"""
    universe = [{"symbol": f"6000{i:02d}", "name": f"股{i}"} for i in range(3)]
    monkeypatch.setattr(svc, "build_scan_universe", lambda: universe)
    monkeypatch.setattr(svc, "_PAUSE_EVERY", 2)
    monkeypatch.setattr(svc, "_PAUSE_SECONDS", 0.3)
    monkeypatch.setattr(svc, "_fetch_scan_klines", lambda symbol: _flat_bars(30))

    svc.start_scan()
    seen_pause = False
    deadline = time.time() + 5
    state = svc.get_state()
    while state["status"] == "running" and time.time() < deadline:
        if "暂停" in state["message"]:
            seen_pause = True
        time.sleep(0.02)
        state = svc.get_state()

    assert state["status"] == "done"
    assert state["scanned"] == 3
    assert seen_pause
    assert state["message"] == ""


def test_consecutive_errors_reset_after_successful_fetch(monkeypatch):
    import threading

    monkeypatch.setattr(svc, "_STATE", {
        "id": "t", "status": "running", "total": 3, "scanned": 0, "hits": [],
        "errors": 0, "started_at": None, "finished_at": None, "message": "",
    })
    stop = threading.Event()

    svc._record_result("600001", "甲", "error", None, stop)
    svc._record_result("600002", "乙", "error", None, stop)
    assert svc._CONSECUTIVE_ERRORS == 2

    svc._record_result("600003", "丙", "miss", None, stop)
    assert svc._CONSECUTIVE_ERRORS == 0
    assert stop.is_set() is False


def test_start_scan_returns_current_when_already_running(monkeypatch):
    import threading

    gate = threading.Event()
    monkeypatch.setattr(svc, "build_scan_universe", lambda: [{"symbol": "600900", "name": "长江电力"}])

    def slow_fetch(symbol: str) -> list[KlineData]:
        gate.wait(3)
        return _flat_bars(30)

    monkeypatch.setattr(svc, "_fetch_scan_klines", slow_fetch)

    first = svc.start_scan()
    second = svc.start_scan()
    assert first["id"] == second["id"]
    assert second["status"] == "running"
    gate.set()

    deadline = time.time() + 5
    state = svc.get_state()
    while state["status"] == "running" and time.time() < deadline:
        time.sleep(0.05)
        state = svc.get_state()
    assert state["status"] == "done"


def test_scan_endpoints_route_through_service(monkeypatch):
    monkeypatch.setattr(svc, "build_scan_universe", lambda: [{"symbol": "600900", "name": "长江电力"}])
    monkeypatch.setattr(svc, "_fetch_scan_klines", lambda symbol: _spinning_top_bars())

    app = FastAPI()
    app.include_router(klines_api.router, prefix="/api/klines")
    client = TestClient(app)

    def unwrap(resp):
        body = resp.json()
        return body.get("data", body) if isinstance(body, dict) else body

    started = unwrap(client.post("/api/klines/spinning-top-scan/start"))
    assert started["status"] == "running"
    assert started["total"] == 1

    deadline = time.time() + 5
    state = started
    while state["status"] == "running" and time.time() < deadline:
        time.sleep(0.05)
        state = unwrap(client.get("/api/klines/spinning-top-scan/status"))

    assert state["status"] == "done"
    assert state["hits"][0]["symbol"] == "600900"
