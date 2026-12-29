"""统计数据分组：曲线分发与「刷新全部」。"""

from __future__ import annotations

from src.modules.market import (
    coal_price_service,
    etf_share_service,
    hog_cycle_service,
    margin_service,
    statistics_refresh,
    us_compare_service,
)


class _FakeDb:
    def __init__(self):
        self.rolled_back = 0

    def rollback(self):
        self.rolled_back += 1


def test_load_group_curve_routes_to_owning_service(monkeypatch):
    """分组按 id 分发到对应 service，并透传 force/full。"""
    calls = {}

    def fake_margin(group, days, *, force):
        calls["margin"] = (group, days, force)
        return {"ok": "margin"}

    def fake_hog(group, days, *, force):
        calls["hog"] = (group, days, force)
        return {"ok": "hog"}

    def fake_coal(db, group, days, *, force, full):
        calls["coal"] = (group, days, force, full)
        return {"ok": "coal"}

    def fake_etf(db, group, days, *, force):
        calls["etf"] = (group, days, force)
        return {"ok": "etf"}

    monkeypatch.setattr(margin_service, "get_curve_payload", fake_margin)
    monkeypatch.setattr(hog_cycle_service, "get_curve_payload", fake_hog)
    monkeypatch.setattr(coal_price_service, "get_curve_payload", fake_coal)
    monkeypatch.setattr(etf_share_service, "get_curve_payload", fake_etf)

    db = _FakeDb()
    assert statistics_refresh.load_group_curve(
        db, "coalPrice", 120, force=True, full=True
    ) == {"ok": "coal"}
    assert calls["coal"] == ("coalPrice", 120, True, True)
    assert statistics_refresh.load_group_curve(db, "margin", 30, force=True) == {"ok": "margin"}
    assert statistics_refresh.load_group_curve(db, "hogCycle", 30) == {"ok": "hog"}
    assert statistics_refresh.load_group_curve(db, "hs300", 90) == {"ok": "etf"}
    assert calls["etf"] == ("hs300", 90, False)


def test_load_group_curve_us_compare_uses_default_symbols(monkeypatch):
    """美股对比分组固定用默认标的与 ytd 区间。"""
    seen = {}

    def fake(symbols, period, *, force):
        seen.update(symbols=symbols, period=period, force=force)
        return {"ok": "us"}

    monkeypatch.setattr(us_compare_service, "get_compare_payload", fake)
    payload = statistics_refresh.load_group_curve(
        _FakeDb(), "usCompare", 90, force=True
    )
    assert payload == {"ok": "us"}
    assert seen == {
        "symbols": ",".join(us_compare_service.DEFAULT_SYMBOLS),
        "period": "ytd",
        "force": True,
    }


def test_refresh_all_covers_available_groups_and_isolates_failures(monkeypatch):
    """刷新全部覆盖每个在用分组（跳过已下线分组）；单组失败不中断，其余组继续刷新。"""
    db = _FakeDb()
    attempted = []

    def fake_load(db_, group, days, *, force, full):
        attempted.append((group, days, force, full))
        if group == "hogCycle":
            raise RuntimeError("农业农村部超时")
        return {"group": group}

    monkeypatch.setattr(statistics_refresh, "load_group_curve", fake_load)
    summary = statistics_refresh.refresh_all(db, 120)

    expected = [
        group.id
        for group in etf_share_service.GROUPS
        if group.available and group.id not in etf_share_service.RETIRED_GROUP_IDS
    ]
    assert [item[0] for item in attempted] == expected
    assert "globalCoal" not in [item[0] for item in attempted]
    assert all(item[2] is True for item in attempted)
    full_ids = {item[0] for item in attempted if item[3]}
    assert full_ids == statistics_refresh.FULL_HISTORY_GROUP_IDS
    assert summary["total"] == len(expected)
    assert summary["failed"] == {"hogCycle": "农业农村部超时"}
    assert set(summary["refreshed"]) == set(expected) - {"hogCycle"}
    assert db.rolled_back == 1


def test_refresh_all_reports_duration(monkeypatch):
    monkeypatch.setattr(statistics_refresh, "load_group_curve", lambda *a, **k: {})
    summary = statistics_refresh.refresh_all(_FakeDb())
    assert summary["failed"] == {}
    assert summary["duration_s"] >= 0
