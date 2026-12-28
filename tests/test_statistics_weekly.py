"""统计数据周报章节：窗口比较、缺失隔离与渲染。"""

from __future__ import annotations

import datetime

import pytest

from src.modules.market import statistics_refresh, statistics_weekly


def _payload(dates, series, funds=None):
    return {"dates": dates, "series": series, "funds": funds or []}


WEEK_START = datetime.date(2026, 12, 21)
WEEK_END = datetime.date(2026, 12, 25)


def _fake_loader(monkeypatch, table):
    def fake(db, group, days=90, **kwargs):
        value = table.get(group)
        if isinstance(value, Exception):
            raise value
        if value is None:
            raise RuntimeError("no data")
        return value

    monkeypatch.setattr(statistics_refresh, "load_group_curve", fake)


def test_collect_compares_this_week_with_previous_week(monkeypatch):
    """日度指标按本周最后一点与上周最后一点比较；周均指标取区间均值。"""
    _fake_loader(
        monkeypatch,
        {
            "coalPrice": _payload(
                ["2026-12-18", "2026-12-24", "2026-12-25"],
                {"cci_5500": [758.0, 759.0, 760.0]},
            ),
            "threeGorges": _payload(
                ["2026-12-15", "2026-12-16", "2026-12-22", "2026-12-23"],
                {"inflow": [10000.0, 12000.0, 11000.0, 11400.0]},
            ),
            "hs300": _payload(
                ["2026-12-18", "2026-12-24", "2026-12-25"],
                {},
                funds=[
                    {
                        "code": "510300",
                        "name": "沪深300ETF华泰柏瑞",
                        "latest": 110.0,
                        "delta": 2.0,
                        "values": [100.0, 105.0, 110.0],
                    }
                ],
            ),
        },
    )

    data = statistics_weekly.collect(_NoopDB(), WEEK_START, WEEK_END)
    rows = {row["label"]: row for row in data["rows"]}

    coal = rows["CCI5500 动力煤现货"]
    assert coal["value_text"] == "760 元/吨"
    assert coal["change_text"] == "+2（+0.3%）"
    assert coal["as_of"] == "2026-12-25"

    inflow = rows["三峡入库流量（周均）"]
    assert inflow["value_text"] == "11,200 立方米/秒"
    # 上周均值 (10000+12000)/2 = 11000 → +200
    assert inflow["change_text"].startswith("+200")

    assert data["flows"][0]["label"] == "大盘宽基"
    assert data["flows"][0]["change_yi"] == 10.0
    assert data["flow_total_yi"] == 10.0


def test_collect_isolates_group_failures(monkeypatch):
    """单组异常或空数据只记录缺失，不影响其余指标。"""
    _fake_loader(
        monkeypatch,
        {
            "coalPrice": _payload(["2026-12-25"], {"cci_5500": [760.0]}),
            "aluminum": RuntimeError("boom"),
        },
    )
    data = statistics_weekly.collect(_NoopDB(), WEEK_START, WEEK_END)
    labels = {row["label"] for row in data["rows"]}
    assert "CCI5500 动力煤现货" in labels
    missing = "、".join(data["missing"])
    assert "A00 铝现货" in missing
    assert "能繁母猪存栏" in missing


def test_monthly_series_falls_back_to_latest_period(monkeypatch):
    """月度指标本周无数据时，退回最新一期与上期比较，并标注真实数据日期。"""
    _fake_loader(
        monkeypatch,
        {
            "coalLtc": _payload(
                ["2026-11", "2026-12"],
                {"ltc_5500": [730.0, 728.0]},
            )
        },
    )
    data = statistics_weekly.collect(_NoopDB(), WEEK_START, WEEK_END)
    row = next(r for r in data["rows"] if r["label"] == "动力煤长协价 5500")
    assert row["value_text"] == "728 元/吨"
    assert row["change_text"] == "-2（-0.3%）"
    assert row["as_of"] == "2026-12"


def test_flow_summary_and_grouping():
    data = {
        "flows": [
            {"label": "大盘宽基", "change_yi": 12.3},
            {"label": "中小盘", "change_yi": -4.5},
            {"label": "成长", "change_yi": None},
        ],
        "flow_total_yi": 7.8,
        "rows": [
            {"label": "CCI5500 动力煤现货", "value_text": "760 元/吨", "change_text": "+2", "as_of": "2026-12-25"},
            {"label": "A00 铝现货", "value_text": "19,760 元/吨", "change_text": "+80", "as_of": "2026-12-25"},
            {"label": "生猪出场价", "value_text": "10.45 元/公斤", "change_text": "-0.20", "as_of": "2026-10-31"},
        ],
    }
    assert (
        statistics_weekly.flow_summary(data)
        == "大盘宽基 +12.3 亿份、中小盘 -4.5 亿份；合计 +7.8 亿份"
    )
    grouped = statistics_weekly.group_by_theme(data)
    assert [row["label"] for row in grouped["煤炭"]] == ["CCI5500 动力煤现货"]
    assert [row["label"] for row in grouped["电解铝"]] == ["A00 铝现货"]
    assert [row["label"] for row in grouped["生猪"]] == ["生猪出场价"]


def test_is_empty_and_missing_only():
    assert statistics_weekly.is_empty({}) is True
    assert statistics_weekly.is_empty({"rows": []}) is True
    assert statistics_weekly.is_empty({"rows": [{"label": "x"}]}) is False
    assert statistics_weekly.flow_summary({}) == statistics_weekly.NO_DATA
    assert statistics_weekly.indicator_lines({"rows": []}) == []


class _NoopDB:
    """占位 Session：本模块只把 db 透传给 load_group_curve。"""

    def close(self):  # pragma: no cover - 兼容接口
        return None


@pytest.mark.parametrize("digits", [0, 2])
def test_fmt_value_handles_none(digits):
    assert statistics_weekly._fmt_value(None, digits) == statistics_weekly.NO_DATA
    assert statistics_weekly._fmt_change(None, None, digits, False) == "—"
