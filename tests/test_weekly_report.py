"""每周周报：纯数据拼装、六段式报告页、Bark 推送与全局调度注册。"""

from __future__ import annotations

import asyncio
import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import src.platform.persistence.models  # noqa: F401  注册 ORM 模型
from src.modules.automation import agent_catalog, weekly_page, weekly_report as wr
from src.modules.automation import agent_scheduler
from src.modules.automation import base as automation_base
from src.modules.automation.base import AgentContext, AnalysisResult
from src.platform.persistence.database import Base
from src.platform.persistence.models import (
    Account,
    AccountTransaction,
    AgentConfig,
    AppSettings,
    ReportPage,
    Stock,
)
from src.platform.runtime.config import AppConfig, Settings

_TODAY = datetime.date(2026, 12, 25)
_NOW = datetime.datetime(2026, 12, 25, 16, 0)


def _sessions(tmp_path, name="weekly.db"):
    engine = create_engine(f"sqlite:///{tmp_path / name}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    return engine, sessions


def _context(ai_client=None) -> AgentContext:
    if ai_client is None:
        ai_client = Mock(chat=AsyncMock(side_effect=AssertionError("周报不应调用 AI")))
        ai_client.used_model_label = ""
    return AgentContext(
        ai_client=ai_client,
        notifier=Mock(),
        config=AppConfig(settings=Settings(), watchlist=[]),
    )


def _sample_data() -> dict:
    return {
        "week_start": "2026-12-21",
        "week_end": "2026-12-25",
        "as_of": "2026-12-25",
        "trading_days": [
            "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25",
        ],
        "indices": [
            {"code": "000001", "name": "上证指数", "weekly_pct": 1.23, "close": 3456.78},
            {"code": "399001", "name": "深证成指", "weekly_pct": -0.5, "close": 11000.0},
            {"code": "399006", "name": "创业板指", "weekly_pct": None, "close": None},
        ],
        "turnover_yi": 12345.6,
        "leading_industries": [
            {"name": "半导体", "pct": 3.2},
            {"name": "军工", "pct": 2.1},
        ],
        "lagging_industries": [{"name": "煤炭", "pct": -2.4}],
        "portfolio": {
            "has_accounts": True,
            "has_holdings": True,
            "total_assets": 123456.78,
            "available_funds": 20000.0,
            "total_market_value": 103456.78,
            "metrics": {
                "portfolio_return": 1.5,
                "benchmark_return": 0.8,
                "excess_return": 0.7,
                "benchmark_label": "沪深300",
                "excluded": ["AAPL"],
                "curve": [
                    {"date": "2026-12-21", "portfolio": 100.0, "benchmark": 100.0},
                    {"date": "2026-12-22", "portfolio": 100.6, "benchmark": 100.3},
                    {"date": "2026-12-23", "portfolio": 100.2, "benchmark": 100.5},
                    {"date": "2026-12-25", "portfolio": 101.5, "benchmark": 100.8},
                ],
            },
            "attribution": [
                {"symbol": "000001", "name": "平安银行", "return_pct": 4.2, "weight_pct": 30.0, "contribution_pct": 1.26},
                {"symbol": "000002", "name": "万科A", "return_pct": 0.5, "weight_pct": 10.0, "contribution_pct": 0.05},
                {"symbol": "600000", "name": "浦发银行", "return_pct": -2.1, "weight_pct": 20.0, "contribution_pct": -0.42},
                {"symbol": "600036", "name": "招商银行", "return_pct": -1.2, "weight_pct": 10.0, "contribution_pct": -0.12},
                {"symbol": "000003", "name": "零贡献", "return_pct": 0.0, "weight_pct": 0.0, "contribution_pct": 0.0},
            ],
        },
        "holdings_top": [{
            "symbol": "000001", "name": "平安银行",
            "current_price": 11.2, "cost_price": 10.0, "pnl_pct": 12.0,
            "market_value_cny": 3360.0,
        }],
        "transactions": [
            {
                "account": "测试账户", "traded_at": "2026-12-22 10:00",
                "symbol": "000001", "name": "平安银行",
                "side": "buy", "side_label": "买入",
                "quantity": 100, "price": 10.0, "amount": 1000.0, "fee": 5.0,
                "note": "", "t_trade": True,
            },
            {
                "account": "测试账户", "traded_at": "2026-12-22 14:00",
                "symbol": "000001", "name": "平安银行",
                "side": "sell", "side_label": "卖出",
                "quantity": 100, "price": 10.5, "amount": 1050.0, "fee": 5.0,
                "note": "做T卖出", "t_trade": True,
            },
        ],
        "transaction_summary": {
            "buy_amount": 1000.0, "sell_amount": 1050.0,
            "realized_pnl": 45.0, "fee": 10.0, "t_trade_groups": 1,
        },
        "statistics": {
            "week_start": "2026-12-21",
            "week_end": "2026-12-25",
            "flows": [
                {"label": "大盘宽基", "change_yi": 12.3, "as_of": "2026-12-25"},
                {"label": "中小盘", "change_yi": -4.5, "as_of": "2026-12-25"},
            ],
            "flow_total_yi": 7.8,
            "rows": [
                {
                    "label": "CCI5500 动力煤现货",
                    "value_text": "760 元/吨",
                    "change_text": "+2（+0.3%）",
                    "as_of": "2026-12-25",
                    "delta": 2.0,
                },
                {
                    "label": "三峡入库流量（周均）",
                    "value_text": "11,200 立方米/秒",
                    "change_text": "-300（-2.6%）",
                    "as_of": "2026-12-25",
                    "delta": -300.0,
                },
            ],
            "low_rows": [
                {
                    "label": "动力煤长协价 5500",
                    "value_text": "728 元/吨",
                    "change_text": "-2（-0.3%）",
                    "as_of": "2026-12",
                    "delta": -2.0,
                    "change_label": "较上期",
                },
            ],
            "missing": ["能繁母猪存栏"],
        },
        "next_week_trading_days": ["2026-12-28", "2026-12-29"],
        "next_week_events": [{
            "date": "2026-12-29", "type": "dividend",
            "symbol": "000001", "name": "平安银行",
            "title": "分红登记", "detail": "每10股派1元",
        }],
    }


def _empty_data() -> dict:
    return {
        "week_start": "2026-12-21",
        "week_end": "2026-12-25",
        "as_of": "2026-12-25",
        "trading_days": ["2026-12-25"],
        "indices": [{"code": "000001", "name": "上证指数", "weekly_pct": None, "close": None}],
        "portfolio": {"has_accounts": False},
        "transactions": [],
        "transaction_summary": {},
        "next_week_events": [],
        "holdings_top": [],
        "statistics": {},
    }


# ---------------------------------------------------------------------------
# 1. 周区间、交易日与下周事件
# ---------------------------------------------------------------------------

def test_collect_uses_week_window_and_next_week_events(monkeypatch):
    """正常五交易日周：窗口为周一至周五，组合回溯 6 天，下周事件按日期过滤。"""
    monkeypatch.setattr(wr, "_today", lambda: _TODAY)
    monkeypatch.setattr(wr, "_now", lambda: _NOW)
    captured = {}

    def fake_market(days):
        captured["market_days"] = [day.isoformat() for day in days]
        return {"indices": [], "turnover_yi": None, "leading_industries": [], "lagging_industries": []}

    def fake_portfolio(days):
        captured["portfolio_days"] = days
        return {"portfolio": {"has_accounts": False}, "holdings_top": []}

    def fake_tx(start, end):
        captured["tx"] = (start.isoformat(), end.isoformat(), end.hour)
        return {"transactions": [], "transaction_summary": {}}

    def fake_next(start, end):
        captured["next"] = (start.isoformat(), end.isoformat())
        return {"next_week_trading_days": ["2026-12-28"], "next_week_events": []}

    def fake_statistics(start, end):
        captured["statistics"] = (start.isoformat(), end.isoformat())
        return {"rows": [], "flows": [], "missing": []}

    monkeypatch.setattr(wr, "_collect_market", fake_market)
    monkeypatch.setattr(wr, "_collect_portfolio", fake_portfolio)
    monkeypatch.setattr(wr, "_collect_transactions", fake_tx)
    monkeypatch.setattr(wr, "_collect_next_week", fake_next)
    monkeypatch.setattr(wr, "_collect_statistics", fake_statistics)

    data = asyncio.run(wr.WeeklyReportAgent().collect(_context()))
    assert not data.get("skipped")
    assert data["week_start"] == "2026-12-21"
    assert data["week_end"] == "2026-12-25"
    assert data["as_of"] == "2026-12-25"
    assert data["trading_days"] == [
        "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25",
    ]
    assert data["days_window"] == 6
    assert captured["portfolio_days"] == 6
    assert captured["tx"] == ("2026-12-21", "2026-12-25T16:00:00", 16)
    assert captured["next"] == ("2026-12-28", "2027-01-03")
    assert captured["statistics"] == ("2026-12-21", "2026-12-25")
    assert data["statistics"]["rows"] == []


def test_collect_skips_week_without_trading_days(monkeypatch):
    """整周无交易日（长假）时跳过周报，不采集数据、不推送。"""
    monkeypatch.setattr(wr, "_today", lambda: _TODAY)
    monkeypatch.setattr(wr, "_is_cn_trading_day", lambda day: False)
    for name in (
        "_collect_market",
        "_collect_portfolio",
        "_collect_transactions",
        "_collect_statistics",
        "_collect_next_week",
    ):
        monkeypatch.setattr(wr, name, Mock(side_effect=AssertionError("不应采集")))

    agent = wr.WeeklyReportAgent()
    data = asyncio.run(agent.collect(_context()))
    assert data["skipped"] is True
    assert "无 A 股交易日" in data["reason"]
    result = asyncio.run(agent.analyze(_context(), data))
    assert result.raw_data["skipped"] is True
    assert asyncio.run(agent.should_notify(result)) is False


def test_cn_trading_day_falls_back_to_weekday_for_unknown_year():
    """已知年份按交易日历（2026-10-01 国庆休市）；未知年份回退工作日判断。"""
    assert wr._is_cn_trading_day(datetime.date(2026, 10, 1)) is False
    assert wr._is_cn_trading_day(datetime.date(2026, 12, 25)) is True
    assert wr._is_cn_trading_day(datetime.date(2027, 1, 4)) is True
    assert wr._is_cn_trading_day(datetime.date(2027, 1, 2)) is False


def test_weekly_pct_requires_base_and_target_close():
    """周涨跌幅 = 本周前一交易日收盘 → 本周最后交易日收盘；缺首尾数据返回 None。"""
    def bar(day, close):
        return SimpleNamespace(date=day, close=close)

    bars = [
        bar("2026-12-18", 100.0),
        bar("2026-12-21", 101.0),
        bar("2026-12-25", 105.0),
    ]
    assert wr._weekly_pct(bars, datetime.date(2026, 12, 21), datetime.date(2026, 12, 25)) == (5.0, 105.0)
    # 缺少周内最后交易日 K 线 → 不计算
    assert wr._weekly_pct(bars[:-1], datetime.date(2026, 12, 21), datetime.date(2026, 12, 25)) == (None, None)
    # 缺少本周前基准收盘 → 不计算
    assert wr._weekly_pct(bars[1:], datetime.date(2026, 12, 21), datetime.date(2026, 12, 25)) == (None, None)


def test_collect_next_week_filters_events_to_next_week(monkeypatch):
    """下周关注只保留下周日期内的事件，并按日期排序。"""
    monkeypatch.setattr(wr, "_today", lambda: datetime.date(2026, 12, 25))
    monkeypatch.setattr(
        wr, "SessionLocal", lambda: SimpleNamespace(close=lambda: None)
    )
    monkeypatch.setattr(
        wr.upcoming_events, "collect_portfolio_events",
        lambda db, today=None: [
            {"date": "2026-12-27", "type": "lift", "symbol": "000001", "name": "平安银行", "title": "解禁", "detail": ""},
            {"date": "2026-12-29", "type": "dividend", "symbol": "000001", "name": "平安银行", "title": "分红", "detail": ""},
            {"date": "2026-12-28", "type": "disclosure", "symbol": "000001", "name": "平安银行", "title": "财报", "detail": ""},
            {"date": "2027-01-05", "type": "lift", "symbol": "000001", "name": "平安银行", "title": "解禁", "detail": ""},
        ],
    )
    out = wr._collect_next_week(datetime.date(2026, 12, 28), datetime.date(2027, 1, 3))
    assert [event["date"] for event in out["next_week_events"]] == ["2026-12-28", "2026-12-29"]
    assert out["next_week_events_error"] is False
    assert "2026-12-28" in out["next_week_trading_days"]
    assert "2027-01-02" not in out["next_week_trading_days"]


def test_collect_next_week_flags_error_on_failure(monkeypatch):
    """下周事件采集异常时显式标记 next_week_events_error，区分真无事件与取数失败。"""
    monkeypatch.setattr(wr, "_today", lambda: datetime.date(2026, 12, 25))
    monkeypatch.setattr(wr, "SessionLocal", lambda: SimpleNamespace(close=lambda: None))

    def boom(db, today=None):
        raise RuntimeError("calendar down")

    monkeypatch.setattr(wr.upcoming_events, "collect_portfolio_events", boom)
    out = wr._collect_next_week(datetime.date(2026, 12, 28), datetime.date(2027, 1, 3))
    assert out["next_week_events"] == []
    assert out["next_week_events_error"] is True


# ---------------------------------------------------------------------------
# 2. 六段式文本与分区、缺失数据、做T识别
# ---------------------------------------------------------------------------

def test_render_text_has_six_fixed_sections_and_formatting():
    """文本周报固定六段，涨跌幅带正负号与两位小数，做T标记在对应流水行。"""
    data = _sample_data()
    text = weekly_page.render_weekly_text(data)
    headings = [
        "**一、本周市场一句话**",
        "**二、账户 / 持仓表现**",
        "**三、本周操作回顾**",
        "**四、统计数据周度回顾**",
        "**五、下周关注**",
        "**六、风险提示**",
    ]
    positions = [text.index(heading) for heading in headings]
    assert positions == sorted(positions)
    assert "本周上证指数最强 +1.2%、深证成指最弱 -0.5%，分化 1.7 个百分点" in text
    assert "本周领涨行业：半导体、军工" in text
    assert "两市成交额：12,346 亿元" in text
    assert "· 上证指数：+1.23%" in text
    assert "· 深证成指：-0.50%" in text
    assert "· 创业板指：暂无数据" in text
    assert "本周组合回溯收益：+1.50%" in text
    assert "沪深300 同期：+0.80%" in text
    assert "超额收益：+0.70%" in text
    assert "贡献前三：平安银行 +1.26%（权重 30.0%，涨跌 +4.20%）、万科A +0.05%" in text
    assert "拖累前三：浦发银行 -0.42%（权重 20.0%，涨跌 -2.10%）、招商银行 -0.12%" in text
    assert "被剔除持仓（数据不足）：AAPL" in text
    assert "识别到 1 组（同账户同标的同日买卖" in text
    assert "平安银行 100股 @10.00 金额 1,000.00 手续费 5.00【做T】" in text
    assert "备注：做T卖出" in text
    assert "2026-12-29 平安银行（000001）：分红登记（每10股派1元）" in text
    assert "平安银行（000001）：现价 11.20 / 摊薄成本 10.00 / 浮盈 +12.00%" in text
    assert "操作跟踪：" in text
    assert "数据截至 2026-12-25" in text


def test_statistics_section_lists_indicators_and_missing():
    """统计数据章节：先给 ETF 份额周变化，再逐项列指标与数据日期，缺失项单独标注。"""
    data = _sample_data()
    text = weekly_page.render_weekly_text(data)
    assert "**四、统计数据周度回顾**" in text
    assert (
        "· ETF 份额周变化（跟踪分组口径）：大盘宽基 +12.3 亿份、中小盘 -4.5 亿份；合计 +7.8 亿份"
        in text
    )
    assert (
        "· CCI5500 动力煤现货：760 元/吨（周变化 +2（+0.3%），数据日期 2026-12-25）"
        in text
    )
    assert "· 本次缺失：能繁母猪存栏" in text

    sections = weekly_page.build_weekly_sections(data)
    stat = sections[3]
    assert stat["heading"] == "四、统计数据周度回顾"
    assert stat["table"]["headers"] == ["指标", "最新值", "周变化", "数据日期"]
    assert stat["table"]["rows"][0][0]["text"] == "CCI5500 动力煤现货"
    assert stat["table"]["rows"][0][1]["text"] == "760 元/吨"
    assert stat["table"]["rows"][0][2]["class"] == "num up"
    assert stat["table"]["rows"][1][2]["class"] == "num down"
    assert stat["paragraphs_before"][0].startswith("ETF 份额周变化（跟踪分组口径）：")
    assert stat["paragraphs"][0] == "本次缺失：能繁母猪存栏"
    assert "较上期" in stat["tables"][0]["subheading"]
    assert stat["tables"][0]["table"]["rows"][0][0]["text"] == "动力煤长协价 5500"


def test_statistics_section_marks_no_data_when_empty():
    """统计数据为空时写「暂无数据」，不编造指标。"""
    text = weekly_page.render_weekly_text(_empty_data())
    assert "· ETF 份额周变化（跟踪分组口径）：暂无数据" in text
    assert "· 行业与资金周度指标：暂无数据" in text


def test_render_text_marks_missing_data_without_fabrication():
    """无账户、无持仓、无操作、无事件时明确写「暂无数据」或明确无事件说明，不编造数值。"""
    data = _empty_data()
    text = weekly_page.render_weekly_text(data)
    assert "· 账户/持仓：暂无数据" in text
    assert "· 流水：本周无买卖记录" in text
    assert "· 做T：未识别到做T" in text
    assert "· 持仓事件：下周暂无已知的持仓分红、解禁或财报事件" in text
    assert "· 当前持仓概览：暂无数据" in text
    assert "· 操作跟踪：本周无买卖操作" in text
    assert "· 上证指数：暂无数据" in text
    assert "· 领涨行业：暂无数据" in text
    assert "· 两市成交额：暂无数据" in text
    assert "本周市场数据暂无" in text


def test_build_sections_returns_six_sections_with_tables():
    """结构化分区为六段：一句话不重复、持仓表在第二区、交易紧凑表带做T徽标与分标的表、第五区只放事件与跟踪。"""
    sections = weekly_page.build_weekly_sections(_sample_data())
    assert [section["heading"] for section in sections] == [
        "一、本周市场一句话",
        "二、账户 / 持仓表现",
        "三、本周操作回顾",
        "四、统计数据周度回顾",
        "五、下周关注",
        "六、风险提示",
    ]
    assert sections[0]["table"]["headers"] == ["项目", "数值", "说明"]
    assert all(row[0]["text"] != "一句话" for row in sections[0]["table"]["rows"])
    assert sections[0]["table"]["rows"][1][1]["class"] == "num up"
    assert sections[0]["table"]["rows"][2][1]["class"] == "num down"

    assert sections[1]["table"]["headers"] == ["项目", "数值/内容"]
    assert len(sections[1]["curve"]) == 4
    hold_table = sections[1]["tables"][0]["table"]
    assert hold_table["headers"] == ["标的", "现价", "摊薄成本", "浮盈"]

    assert sections[2]["paragraphs_before"][0].startswith("汇总：买入金额 1,000.00 元")
    assert "资金净回笼 50.00" in sections[2]["paragraphs_before"][0]
    txn_table = sections[2]["table"]
    assert txn_table["headers"] == ["时间", "标的", "方向", "数量", "价格", "金额"]
    assert "dense" in txn_table["class"]
    assert txn_table["rows"][0][0]["text"] == "12-22 10:00"
    assert txn_table["rows"][0][1]["text"] == "平安银行（000001）"
    assert txn_table["rows"][0][2]["class"] == "up" and txn_table["rows"][0][2]["badge"] == "做T"
    assert txn_table["rows"][1][2]["class"] == "down" and txn_table["rows"][1][2]["badge"] == "做T"
    assert txn_table["rows"][0][5]["class"] == "num"
    assert sections[2]["tables"][0]["subheading"].startswith("分标的买卖汇总")
    assert sections[2]["tables"][0]["table"]["rows"][0][3]["text"] == "0股"

    assert sections[4]["table"]["headers"] == ["类型", "日期 / 标的", "内容"]
    watch_types = [row[0]["text"] for row in sections[4]["table"]["rows"]]
    assert watch_types.count("事件") == 1 and watch_types.count("操作跟踪") == 1
    assert "持仓" not in watch_types and "交易日" not in watch_types
    assert "下周 A 股交易日：" in sections[4]["paragraphs_before"][0]
    assert "现价 11.20" in sections[4]["table"]["rows"][1][2]["text"]
    assert len(sections[5]["paragraphs"]) == 3


def test_build_sections_missing_data_cells_show_no_data():
    """空数据分区表格保留占位行并写明状态。"""
    sections = weekly_page.build_weekly_sections(_empty_data())
    assert sections[1]["table"]["rows"] == [[{"text": "账户/持仓"}, {"text": "暂无数据"}]]
    watch_rows = sections[4]["table"]["rows"]
    assert all(str(row[-1]["text"]).strip() for row in watch_rows)
    assert "下周暂无已知" in watch_rows[0][-1]["text"]
    assert watch_rows[-1][-1]["text"] == "本周无买卖操作"
    assert sections[2]["paragraphs_before"][0] == "本周无买卖记录"
    assert sections[2]["paragraphs_before"][1] == "做T：未识别到做T"


def test_collect_transactions_detects_t_trades_by_account_stock_day(tmp_path, monkeypatch):
    """做T按同账户+同标的+同自然日同时存在买卖识别；不同账户/单边买卖不算。"""
    engine, sessions = _sessions(tmp_path, "tx.db")
    try:
        with sessions() as db:
            account1 = Account(name="测试账户A", enabled=True)
            account2 = Account(name="测试账户B", enabled=True)
            disabled = Account(name="停用账户", enabled=False)
            stock1 = Stock(symbol="000001", name="平安银行", market="CN")
            stock2 = Stock(symbol="600000", name="浦发银行", market="CN")
            db.add_all([account1, account2, disabled, stock1, stock2])
            db.flush()
            rows = [
                (account1.id, stock1.id, "buy", 100, 10.0, 1000.0, 5.0, None, datetime.datetime(2026, 12, 22, 10, 0), ""),
                (account1.id, stock1.id, "sell", 100, 10.5, 1050.0, 5.0, 45.0, datetime.datetime(2026, 12, 22, 14, 0), "做T"),
                (account1.id, stock2.id, "buy", 200, 5.0, 1000.0, 5.0, None, datetime.datetime(2026, 12, 23, 10, 0), ""),
                (account2.id, stock1.id, "sell", 100, 10.2, 1020.0, 5.0, 10.0, datetime.datetime(2026, 12, 22, 11, 0), ""),
                (account1.id, stock1.id, "buy", 100, 9.0, 900.0, 5.0, None, datetime.datetime(2026, 12, 19, 10, 0), ""),
                (disabled.id, stock1.id, "buy", 100, 9.0, 900.0, 5.0, None, datetime.datetime(2026, 12, 22, 10, 0), ""),
                (account1.id, stock1.id, "buy", 100, 10.1, 1010.0, 5.0, None, datetime.datetime(2026, 12, 25, 17, 0), ""),
            ]
            for acc_id, stock_id, side, qty, price, amount, fee, pnl, traded_at, note in rows:
                db.add(AccountTransaction(
                    account_id=acc_id, stock_id=stock_id, side=side,
                    quantity=qty, price=price, amount=amount, fee=fee,
                    realized_pnl=pnl, traded_at=traded_at, note=note,
                ))
            db.commit()
        monkeypatch.setattr(wr, "SessionLocal", sessions)
        out = wr._collect_transactions(
            datetime.date(2026, 12, 21), datetime.datetime(2026, 12, 25, 16, 0)
        )
    finally:
        engine.dispose()

    txns = out["transactions"]
    assert [(row["account"], row["symbol"], row["side"]) for row in txns] == [
        ("测试账户A", "000001", "buy"),
        ("测试账户B", "000001", "sell"),
        ("测试账户A", "000001", "sell"),
        ("测试账户A", "600000", "buy"),
    ]
    assert [row["t_trade"] for row in txns] == [True, False, True, False]
    assert txns[0]["side_label"] == "买入" and txns[2]["side_label"] == "卖出"
    assert txns[2]["realized_pnl"] == 45.0
    # naive traded_at 按 UTC 转北京时间展示（+8 小时）
    assert txns[0]["traded_at"] == "2026-12-22 18:00"
    assert txns[0]["traded_date"] == "2026-12-22"
    summary = out["transaction_summary"]
    assert summary == {
        "buy_amount": 2000.0,
        "sell_amount": 2070.0,
        "net_cash_flow": 70.0,
        "realized_pnl": 55.0,
        "fee": 20.0,
        "t_trade_groups": 1,
        "currency": "CNY",
        "mixed_currency": False,
    }
    assert len(out["transactions_by_symbol"]) == 2


def test_collect_transactions_utc_boundary_and_by_symbol(tmp_path, monkeypatch):
    """UTC 周日傍晚流水对应北京时间周一凌晨，应计入本周并归入周一交易日；同标的汇总正确。"""
    engine, sessions = _sessions(tmp_path, "tx_tz.db")
    try:
        with sessions() as db:
            acc = Account(name="A", enabled=True)
            s1 = Stock(symbol="600863", name="华能蒙电", market="CN")
            s2 = Stock(symbol="00700", name="腾讯控股", market="HK")
            db.add_all([acc, s1, s2])
            db.flush()
            db.add_all([
                AccountTransaction(
                    account_id=acc.id, stock_id=s1.id, side="sell", quantity=20000, price=7.9,
                    amount=158000.0, fee=20.0, realized_pnl=284000.0,
                    traded_at=datetime.datetime(2026, 12, 27, 17, 0),  # UTC → 北京时间 12-28 01:00
                ),
                AccountTransaction(
                    account_id=acc.id, stock_id=s1.id, side="sell", quantity=5000, price=7.8,
                    amount=39000.0, fee=5.0, realized_pnl=70000.0,
                    traded_at=datetime.datetime(2026, 12, 29, 2, 0),  # UTC → 北京时间 12-29 10:00
                ),
                AccountTransaction(
                    account_id=acc.id, stock_id=s2.id, side="buy", quantity=1000, price=380.0,
                    amount=380000.0, fee=100.0, realized_pnl=None,
                    traded_at=datetime.datetime(2026, 12, 28, 5, 28),  # UTC → 北京时间 12-28 13:28
                ),
            ])
            db.commit()
        monkeypatch.setattr(wr, "SessionLocal", sessions)
        out = wr._collect_transactions(
            datetime.date(2026, 12, 28), datetime.datetime(2026, 12, 31, 23, 59)
        )
    finally:
        engine.dispose()
    txns = out["transactions"]
    assert [t["traded_at"] for t in txns] == ["2026-12-28 01:00", "2026-12-28 13:28", "2026-12-29 10:00"]
    assert txns[0]["traded_date"] == "2026-12-28"
    assert txns[1]["currency"] == "HKD"
    summary = out["transaction_summary"]
    assert summary["buy_amount"] == 0.0
    assert summary["sell_amount"] == 197000.0
    assert summary["net_cash_flow"] == 197000.0
    assert summary["currency"] == "CNY" and summary["mixed_currency"] is True
    by_sym = {row["symbol"]: row for row in out["transactions_by_symbol"]}
    assert by_sym["600863"]["net_qty"] == -25000
    assert by_sym["00700"]["net_qty"] == 1000 and by_sym["00700"]["currency"] == "HKD"


# ---------------------------------------------------------------------------
# 3. 纯数据拼装与公开报告页
# ---------------------------------------------------------------------------

def test_analyze_does_not_call_ai_and_saves_history(monkeypatch):
    """analyze 不调用 ai_client.chat，保存历史并返回六段式文本。"""
    assert wr.WeeklyReportAgent.uses_ai is False
    saved = {}

    def fake_save(**kwargs):
        saved.update(kwargs)
        return True

    monkeypatch.setattr(wr, "save_analysis", fake_save)
    data = _sample_data()
    result = asyncio.run(wr.WeeklyReportAgent().analyze(_context(), data))
    assert saved["agent_name"] == "weekly_report"
    assert saved["stock_symbol"] == "*"
    assert saved["title"] == "【每周周报】12月25日（12.21–12.25）"
    assert saved["content"] == result.content
    assert result.title == saved["title"]
    assert "**一、本周市场一句话**" in result.content
    assert "AI:" not in result.content
    assert result.raw_data["subtitle"].startswith("本周上证指数最强")
    assert asyncio.run(wr.WeeklyReportAgent().should_notify(result)) is True


def test_create_weekly_page_renders_six_sections(tmp_path, monkeypatch):
    """配置公开地址时生成 weekly_report 类型公开页并返回绝对链接。"""
    engine, sessions = _sessions(tmp_path, "page.db")
    try:
        with sessions() as db:
            db.add(AppSettings(key="panwatch_base_url", value="http://panwatch.local:8000"))
            db.commit()
        monkeypatch.setattr(weekly_page, "SessionLocal", sessions)
        data = _sample_data()
        data["title"] = weekly_page.weekly_title(data)
        url = weekly_page.create_weekly_page(data)
        assert url.startswith("http://panwatch.local:8000/reports/")
        with sessions() as db:
            page = db.query(ReportPage).one()
            assert page.kind == "weekly_report"
            assert page.title == "每周周报 12月25日（12.21–12.25）"
            for heading in ("一、本周市场一句话", "二、账户 / 持仓表现", "三、本周操作回顾", "四、统计数据周度回顾", "五、下周关注", "六、风险提示"):
                assert heading in page.html
            assert "每周周报速览" in page.html
            assert "PanWatch 自动生成" in page.html
    finally:
        engine.dispose()


def test_create_weekly_page_skips_without_public_base(tmp_path, monkeypatch):
    """未配置公开地址时不建报告页，返回空串由调用方回退纯文本。"""
    engine, sessions = _sessions(tmp_path, "page_no_base.db")
    try:
        monkeypatch.setattr(weekly_page, "SessionLocal", sessions)
        monkeypatch.setattr(weekly_page, "public_base_url", lambda db: "")
        assert weekly_page.create_weekly_page(_sample_data()) == ""
        with sessions() as db:
            assert db.query(ReportPage).count() == 0
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# 4. Bark 通知与历史保存
# ---------------------------------------------------------------------------

def _result(**raw_data):
    return AnalysisResult(
        agent_name="weekly_report",
        title="【每周周报】12月25日（12.21–12.25）",
        content="**一、本周市场一句话**\n· 一句话：测试",
        raw_data=raw_data,
    )


def test_send_notification_pushes_bark_with_group_and_page_url(monkeypatch):
    """有 Bark 渠道时推送标题/副标题/分组「周报」，正文给报告链接。"""
    sent = {}

    async def fake_send(key, title, body, **kwargs):
        sent.update(key=key, title=title, body=body, **kwargs)
        return {"success": True}

    page_data = {}
    monkeypatch.setattr(wr.bark, "send", fake_send)
    monkeypatch.setattr(
        wr, "resolve_bark_channel",
        lambda name: SimpleNamespace(type="bark", config={"device_key": "k", "server_url": "https://bark.example.com"}),
    )

    def fake_page(data):
        page_data.update(data)
        return "http://panwatch.local:8000/reports/abc"

    monkeypatch.setattr(wr.weekly_page, "create_weekly_page", fake_page)
    result = _result(
        subtitle="本周提要", week_start="2026-12-21", as_of="2026-12-25",
        portfolio={"has_accounts": True, "has_holdings": True, "metrics": {
            "portfolio_return": 2.17, "benchmark_return": 2.13, "excess_return": 0.05,
        }},
    )
    out = asyncio.run(wr.WeeklyReportAgent().send_notification(_context(), result))
    assert out == {"success": True}
    assert sent["key"] == "k"
    assert sent["title"] == "【每周周报】12月25日（12.21–12.25）"
    assert "本周提要" in sent["body"]
    assert "超额 +0.04%" in sent["body"]
    assert "查看报告：" not in sent["body"]
    assert sent["subtitle"] == "本周提要"
    assert sent["group"] == "周报"
    assert sent["url"] == "http://panwatch.local:8000/reports/abc"
    assert sent["server"] == "https://bark.example.com"
    assert result.raw_data["report_url"] == "http://panwatch.local:8000/reports/abc"
    assert page_data["title"] == result.title and page_data["subtitle"] == "本周提要"


def test_send_notification_falls_back_to_text_without_page_url(monkeypatch):
    """公开地址缺失/建页失败时，按纯文本推送且不带链接。"""
    sent = {}

    async def fake_send(key, title, body, **kwargs):
        sent.update(key=key, title=title, body=body, **kwargs)
        return {"success": True}

    monkeypatch.setattr(wr.bark, "send", fake_send)
    monkeypatch.setattr(
        wr, "resolve_bark_channel",
        lambda name: SimpleNamespace(type="bark", config={"device_key": "k"}),
    )
    monkeypatch.setattr(wr.weekly_page, "create_weekly_page", lambda data: "")
    result = _result(subtitle="本周提要")
    out = asyncio.run(wr.WeeklyReportAgent().send_notification(_context(), result))
    assert out == {"success": True}
    assert sent["body"] == result.content
    assert "url" not in sent
    assert "report_url" not in result.raw_data


def test_send_notification_skips_without_bark_channel(monkeypatch):
    """未配置 Bark 渠道时返回 skipped，不调用发送。"""
    called = False

    async def fake_send(*args, **kwargs):
        nonlocal called
        called = True
        return {"success": True}

    monkeypatch.setattr(wr.bark, "send", fake_send)
    monkeypatch.setattr(wr, "resolve_bark_channel", lambda name: None)
    out = asyncio.run(wr.WeeklyReportAgent().send_notification(_context(), _result()))
    assert out == {"success": False, "skipped": "no_bark_channel"}
    assert called is False


def test_run_saves_history_even_without_bark_channel(monkeypatch):
    """无 Bark 渠道时仍保存历史（内容可查），只是跳过推送。"""
    saved = {}
    monkeypatch.setattr(wr, "save_analysis", lambda **kwargs: saved.update(kwargs) or True)
    monkeypatch.setattr(automation_base, "check_and_mark_notify", lambda **kwargs: True)
    monkeypatch.setattr(wr, "resolve_bark_channel", lambda name: None)
    monkeypatch.setattr(wr.WeeklyReportAgent, "collect", AsyncMock(return_value=_sample_data()))
    result = asyncio.run(wr.WeeklyReportAgent().run(_context()))
    assert saved["agent_name"] == "weekly_report"
    assert result.raw_data["notified"] is False
    assert result.raw_data["notify_skipped"] == "no_bark_channel"


# ---------------------------------------------------------------------------
# 5. 调度注册、手动触发与 Agent API
# ---------------------------------------------------------------------------
def test_catalog_seed_spec_and_global_names():
    """目录种子默认禁用、周五 16:00 批次执行，且标记为全局 Agent。"""
    spec = next(spec for spec in agent_catalog.AGENT_SEED_SPECS if spec.name == "weekly_report")
    assert spec.display_name == "每周周报"
    assert spec.enabled is False
    assert spec.schedule == "0 16 * * 5"
    assert spec.execution_mode == "batch"
    assert spec.kind == agent_catalog.AGENT_KIND_WORKFLOW
    assert spec.visible is True
    assert spec.display_order == 35
    assert "weekly_report" in agent_catalog.WORKFLOW_AGENT_NAMES
    assert "weekly_report" in agent_catalog.GLOBAL_AGENT_NAMES


def test_build_scheduler_registers_global_without_stock_bindings(tmp_path, monkeypatch):
    """全局周报无绑定也能注册；普通 Agent 无绑定仍不注册。"""
    import server

    engine, sessions = _sessions(tmp_path, "scheduler.db")
    try:
        with sessions() as db:
            db.add_all([
                AgentConfig(
                    name="weekly_report", display_name="每周周报", enabled=True,
                    schedule="0 16 * * 5", execution_mode="batch",
                    kind="workflow", visible=True,
                ),
                AgentConfig(
                    name="daily_report", display_name="收盘复盘", enabled=True,
                    schedule="30 15 * * 1-5", execution_mode="batch",
                    kind="workflow", visible=True,
                ),
            ])
            db.commit()
        monkeypatch.setattr(server, "SessionLocal", sessions)
        sched = server.build_scheduler()
        assert "weekly_report" in sched.agents
        assert sched.execution_modes["weekly_report"] == "batch"
        assert "daily_report" not in sched.agents
    finally:
        engine.dispose()


def test_build_scheduler_skips_global_without_schedule(tmp_path, monkeypatch):
    """全局 Agent 缺调度表达式时不注册，避免误报可执行。"""
    import server

    engine, sessions = _sessions(tmp_path, "scheduler_no_schedule.db")
    try:
        with sessions() as db:
            db.add(AgentConfig(
                name="weekly_report", display_name="每周周报", enabled=True,
                schedule="", execution_mode="batch", kind="workflow", visible=True,
            ))
            db.commit()
        monkeypatch.setattr(server, "SessionLocal", sessions)
        sched = server.build_scheduler()
        assert "weekly_report" not in sched.agents
        assert "weekly_report" not in sched.execution_modes
    finally:
        engine.dispose()


def test_trigger_agent_allows_global_without_watchlist(monkeypatch):
    """手动触发周报不要求自选股绑定，并把报告链接/副标题记录到运行历史。"""
    import server

    class FakeWeekly:
        name = "weekly_report"
        uses_ai = False

        async def run(self, context):
            return AnalysisResult(
                agent_name="weekly_report",
                title="【每周周报】12月25日",
                content="周报正文",
                raw_data={
                    "notified": True,
                    "subtitle": "本周提要",
                    "report_url": "http://panwatch.local:8000/reports/r",
                },
            )

    monkeypatch.setitem(server.AGENT_REGISTRY, "weekly_report", FakeWeekly)
    monkeypatch.setattr(server, "load_watchlist_for_agent", lambda name: [])
    monkeypatch.setattr(server, "resolve_ai_model", lambda *args, **kwargs: (None, None))
    monkeypatch.setattr(server, "resolve_notify_channels", lambda *args, **kwargs: [])
    monkeypatch.setattr(server, "build_context", lambda name: _context())
    monkeypatch.setattr(server, "get_agent_execution_mode", lambda name: "batch")
    monkeypatch.setattr(server, "get_agent_config", lambda name: {})
    record = Mock()
    monkeypatch.setattr(server, "record_agent_run", record)

    assert asyncio.run(server.trigger_agent("weekly_report")) == "周报正文"
    record.assert_called_once()
    kwargs = record.call_args.kwargs
    assert kwargs["agent_name"] == "weekly_report"
    assert kwargs["status"] == "success"
    assert kwargs["trigger_source"] == "manual"
    assert kwargs["report_url"] == "http://panwatch.local:8000/reports/r"
    assert kwargs["report_subtitle"] == "本周提要"
    assert kwargs["notify_sent"] is True


def test_trigger_agent_still_requires_watchlist_for_normal_agent(monkeypatch):
    """非全局 Agent 无自选仍然拒绝触发。"""
    import server

    class FakeDaily:
        name = "daily_report"
        uses_ai = False

        async def run(self, context):  # pragma: no cover - 不应执行
            raise AssertionError("不应执行")

    monkeypatch.setitem(server.AGENT_REGISTRY, "daily_report", FakeDaily)
    monkeypatch.setattr(server, "load_watchlist_for_agent", lambda name: [])
    assert asyncio.run(server.trigger_agent("daily_report")) == "Agent daily_report 没有关联的自选股"


def test_global_agent_scheduler_bypasses_auto_ai_gate_and_market_filter(monkeypatch):
    """全局纯数据 Agent 不受自动 AI 开关与市场时段限制，按批次执行并记录报告元数据。"""
    result = SimpleNamespace(
        content="周报正文",
        raw_data={
            "notified": True,
            "report_url": "http://panwatch.local:8000/reports/t",
            "subtitle": "本周提要",
        },
    )
    agent = SimpleNamespace(
        name="weekly_report", display_name="每周周报", uses_ai=False,
        run=AsyncMock(return_value=result),
    )
    context = SimpleNamespace(
        model_label="", report_language="zh-CN", suppress_notify=False,
        watchlist=[], notifier=SimpleNamespace(notify_with_result=AsyncMock()),
    )
    scheduler = agent_scheduler.AgentScheduler()
    scheduler.agents["weekly_report"] = agent
    scheduler.execution_modes["weekly_report"] = "batch"
    scheduler.set_context_builder(lambda name: context)
    monkeypatch.setattr(agent_scheduler, "is_ai_auto_enabled", lambda db=None: False)
    record = Mock()
    monkeypatch.setattr(agent_scheduler, "record_agent_run", record)

    asyncio.run(scheduler._run_agent("weekly_report"))
    agent.run.assert_awaited_once_with(context)
    record.assert_called_once()
    kwargs = record.call_args.kwargs
    assert kwargs["agent_name"] == "weekly_report"
    assert kwargs["status"] == "success"
    assert kwargs["result"] == "周报正文"
    assert kwargs["notify_attempted"] is True and kwargs["notify_sent"] is True
    assert kwargs["report_url"] == "http://panwatch.local:8000/reports/t"
    assert kwargs["report_subtitle"] == "本周提要"


def test_agents_api_preview_and_health_for_global_agent(tmp_path, monkeypatch):
    """Agent 管理 API：全局周报预览不做市场过滤，健康概览给出下次运行且无绑定警告。"""
    from src.modules.automation.api import agents as agents_api

    engine, sessions = _sessions(tmp_path, "api.db")
    try:
        with sessions() as db:
            db.add(AgentConfig(
                name="weekly_report", display_name="每周周报", enabled=True,
                schedule="0 16 * * 5", execution_mode="batch",
                kind="workflow", visible=True, display_order=35,
            ))
            db.commit()
            preview = agents_api.preview_agent_schedule("weekly_report", count=3, db=db)
            assert preview["calendar_filtered"] is False
            assert preview["schedule"] == "0 16 * * 5"
            assert len(preview["next_runs"]) == 3

            expr = agents_api.preview_schedule_expr(
                "0 16 * * 5", count=2, agent_name="weekly_report", market="", db=db
            )
            assert expr["calendar_filtered"] is False
            assert len(expr["next_runs"]) == 2

            monkeypatch.setattr(agents_api, "_scheduler_agent_names", lambda: {"weekly_report"})
            health = agents_api.agents_health(include_internal=False, db=db)
            item = next(a for a in health["agents"] if a["name"] == "weekly_report")
            assert item["scheduled"] is True
            assert item["warnings"] == []
            assert len(item["next_runs"]) == 3
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# 6. 持仓事件日历复用回归
# ---------------------------------------------------------------------------

def test_portfolio_calendar_uses_collect_portfolio_events(monkeypatch):
    """持仓事件日历复用统一 collect_portfolio_events，并保留 60 秒缓存语义。"""
    from src.modules.portfolio import upcoming_events
    from src.modules.portfolio.api import accounts as portfolio_api

    events = [{"date": "2026-12-29", "type": "dividend", "symbol": "000001", "name": "平安银行", "title": "分红", "detail": ""}]
    calls = []

    def fake_collect(db, today=None):
        calls.append(today)
        return events

    monkeypatch.setattr(upcoming_events, "collect_portfolio_events", fake_collect)
    monkeypatch.setattr(portfolio_api, "_calendar_cache", {"ts": 0, "data": None})
    out = portfolio_api.portfolio_calendar(db=object())
    assert out == {"events": events}
    assert calls == [None]
    # 第二次命中缓存，不再调用采集
    assert portfolio_api.portfolio_calendar(db=object()) == {"events": events}
    assert len(calls) == 1


def test_weekly_report_api_flow_history_and_public_page(tmp_path, monkeypatch):
    """启用→预览→手动触发→历史可查→公开报告页六段渲染（临时库+合成数据，不发送真实推送）。"""
    from fastapi.testclient import TestClient

    from src.modules.administration.api.auth import get_current_user
    from src.modules.automation import agent_runs
    from src.modules.research import analysis_history
    from src.platform.persistence.database import get_db

    import server

    engine = create_engine(
        f"sqlite:///{tmp_path / 'api_flow.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    with sessions() as db:
        db.add_all([
            AgentConfig(
                name="weekly_report", display_name="每周周报", enabled=False,
                schedule="0 16 * * 5", execution_mode="batch",
                kind="workflow", visible=True, display_order=35,
            ),
            AppSettings(key="panwatch_base_url", value="http://testserver"),
        ])
        db.commit()

    def database():
        with sessions() as db:
            yield db

    monkeypatch.setitem(server.app.dependency_overrides, get_db, database)
    monkeypatch.setitem(server.app.dependency_overrides, get_current_user, lambda: "test")
    monkeypatch.setattr(server, "SessionLocal", sessions)
    monkeypatch.setattr(agent_runs, "SessionLocal", sessions)
    monkeypatch.setattr(analysis_history, "SessionLocal", sessions)
    monkeypatch.setattr(weekly_page, "SessionLocal", sessions)
    monkeypatch.setattr(server, "load_watchlist_for_agent", lambda name: [])
    monkeypatch.setattr(server, "resolve_ai_model", lambda *args, **kwargs: (None, None))
    monkeypatch.setattr(server, "resolve_notify_channels", lambda *args, **kwargs: [])
    monkeypatch.setattr(server, "build_context", lambda name: _context())
    monkeypatch.setattr(server, "get_agent_execution_mode", lambda name: "batch")
    monkeypatch.setattr(server, "get_agent_config", lambda name: {})
    monotonic_clock = __import__("time").monotonic()
    monkeypatch.setattr(server, "time", SimpleNamespace(
        monotonic=lambda: monotonic_clock, time=lambda: 1.0,
    ))
    monkeypatch.setattr(
        wr,
        "resolve_bark_channel",
        lambda name: SimpleNamespace(
            type="bark", config={"device_key": "test-key"}
        ),
    )
    monkeypatch.setattr(wr.bark, "send", AsyncMock(return_value={"success": True}))
    monkeypatch.setattr(wr.WeeklyReportAgent, "collect", AsyncMock(return_value=_sample_data()))

    def _data(response):
        body = response.json()
        return body.get("data", body) if isinstance(body, dict) and "data" in body else body

    client = TestClient(server.app)
    try:
        listed = client.get("/api/agents")
        assert listed.status_code == 200, listed.text
        listing = _data(listed)
        assert isinstance(listing, list), listing
        names = {item["name"] for item in listing}
        assert "weekly_report" in names

        updated = client.put(
            "/api/agents/weekly_report",
            json={"enabled": True, "schedule": "0 16 * * 5"},
        )
        assert updated.status_code == 200, updated.text
        assert _data(updated)["enabled"] is True

        preview = client.get("/api/agents/weekly_report/schedule/preview?count=3")
        assert preview.status_code == 200, preview.text
        preview_body = _data(preview)
        assert preview_body["calendar_filtered"] is False
        assert len(preview_body["next_runs"]) == 3

        triggered = client.post("/api/agents/weekly_report/trigger?wait=true")
        assert triggered.status_code == 200, triggered.text
        payload = _data(triggered)
        assert payload["ok"] is True and payload["queued"] is False
        assert "**一、本周市场一句话**" in payload["message"]
        assert "**六、风险提示**" in payload["message"]

        history = client.get("/api/history?agent_name=weekly_report&kind=workflow&limit=5")
        assert history.status_code == 200, history.text
        records = _data(history)
        assert len(records) == 1
        assert records[0]["agent_name"] == "weekly_report"
        assert records[0]["stock_symbol"] == "*"
        assert records[0]["title"] == "【每周周报】12月25日（12.21–12.25）"
        assert "**一、本周市场一句话**" in records[0]["content"]

        with sessions() as db:
            page = db.query(ReportPage).filter_by(kind="weekly_report").one()
            token = page.token
        report = client.get(f"/reports/{token}")
        assert report.status_code == 200
        assert report.headers["content-type"].startswith("text/html")
        for heading in ("一、本周市场一句话", "二、账户 / 持仓表现", "三、本周操作回顾", "四、统计数据周度回顾", "五、下周关注", "六、风险提示"):
            assert heading in report.text
        assert "每周周报速览" in report.text
    finally:
        client.close()
        server.app.dependency_overrides.pop(get_db, None)
        server.app.dependency_overrides.pop(get_current_user, None)
        engine.dispose()


# ---------------------------------------------------------------------------
# 7. 本轮修复回归：原币持仓、行情兜底、超额自洽与 HTML 渲染特性
# ---------------------------------------------------------------------------

def test_to_cn_naive_converts_naive_utc_and_aware():
    naive_utc = datetime.datetime(2027, 1, 1, 5, 28)
    aware = datetime.datetime(2027, 1, 1, 5, 28, tzinfo=datetime.timezone.utc)
    expected = datetime.datetime(2027, 1, 1, 13, 28)
    assert wr._to_cn_naive(naive_utc) == expected
    assert wr._to_cn_naive(aware) == expected


def test_top_holdings_hk_native_currency_and_negative_cost():
    accounts = [{
        "positions": [
            {
                "symbol": "00700", "name": "腾讯控股", "market": "HK",
                "quantity": 1000, "cost_price": 120.0, "current_price": 135.0,
                "market_value_cny": 135000.0 * 0.92, "exchange_rate": 0.92,
            },
            {
                "symbol": "600863", "name": "华能蒙电", "market": "CN",
                "quantity": 10000, "cost_price": -11.61, "current_price": 8.0,
                "market_value_cny": 80000.0, "exchange_rate": None,
            },
        ]
    }]
    rows = {r["symbol"]: r for r in wr._top_holdings(accounts)}
    hk = rows["00700"]
    assert hk["currency"] == "HKD"
    assert hk["cost_price"] == 120.0  # 港币成本不再折成人民币，与港币现价同口径
    assert hk["current_price"] == 135.0
    assert hk["pnl_pct"] == pytest.approx((135 - 120) / 120 * 100, abs=0.01)

    cn = rows["600863"]
    assert cn["pnl_pct"] is None and cn["cost_price"] == -11.61
    assert cn["pnl_amount_cny"] > 0
    line = weekly_page._holding_line(cn)
    assert "摊薄成本 -11.61" in line and "浮盈金额 +" in line and "暂无数据" not in line
    text = weekly_page.render_weekly_text(_sample_data() | {"holdings_top": list(rows.values())})
    assert "HK$135.00" in text and "HK$120.00" in text


def _quote_line(sym: str, name: str, stamp: str, amount_wan: float) -> str:
    fields = ["0"] * 88
    fields[1] = name
    fields[30] = stamp
    fields[37] = str(int(amount_wan))
    return f'v_{sym}="' + "~".join(fields) + '";'


def _kline_text(tsym: str, bars: list[tuple[str, float]]) -> str:
    import json as _json
    payload = {"data": {tsym: {"day": [[day, "0", str(close), "0", "0", "0"] for day, close in bars]}}}
    return "kline_dayqfq=" + _json.dumps(payload)


def test_fetch_market_extras_tencent_turnover_and_csi_weekly(monkeypatch):
    """成交额取腾讯 sh000001+sz399106 且校验行情日期；行业取中证一级周涨跌，普涨时不把上涨写成领跌。"""
    monkeypatch.setattr(wr, "_today", lambda: datetime.date(2026, 12, 31))

    def fake_get(url, **kwargs):
        assert kwargs.get("trust_env") is False
        if "qt.gtimg.cn" in url:
            return "\n".join([
                _quote_line("sh000001", "上证指数", "20261231161427", 60412151),
                _quote_line("sz399106", "深证综指", "20261231161409", 70526047),
            ])
        if "ifzq.gtimg.cn" in url:
            sym = kwargs["params"]["param"].split(",")[0]
            code = sym[2:]
            base_pct = wr.CSI_INDUSTRIES.index(next(c for c in wr.CSI_INDUSTRIES if c[0] == code)) + 1
            return _kline_text(sym, [("2026-12-25", 100.0), ("2026-12-31", 100.0 + base_pct)])
        raise AssertionError(f"unexpected url {url}")

    monkeypatch.setattr(wr, "market_get", fake_get)
    extras = wr._fetch_market_extras(datetime.date(2026, 12, 28), datetime.date(2026, 12, 31))
    assert extras["turnover_yi"] == pytest.approx(6041.2151 + 7052.6047, abs=0.01)
    assert extras["turnover_as_of"] == "2026-12-31"
    assert len(extras["leading_industries"]) == 5
    assert extras["leading_industries"][0]["name"] == "公用事业"
    assert extras["leading_industries"][0]["pct"] == 10.0
    assert extras["lagging_industries"] == []  # 全涨时不伪造领跌


def test_fetch_turnover_rejects_mismatched_quote_date(monkeypatch):
    """腾讯行情日期不等于本周最后交易日时不采用，且超 5 天不拿新浪今日值顶替。"""
    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        if "qt.gtimg.cn" in url:
            return "\n".join([
                _quote_line("sh000001", "上证指数", "20261230161427", 50000000),
                _quote_line("sz399106", "深证综指", "20261230161409", 60000000),
            ])
        raise AssertionError("不应请求新浪兜底")

    monkeypatch.setattr(wr, "market_get", fake_get)
    monkeypatch.setattr(wr, "_today", lambda: datetime.date(2027, 1, 2))
    value, as_of = wr._fetch_turnover(datetime.date(2026, 12, 25))
    assert value is None and as_of == ""
    assert len(calls) == 1


def test_collect_portfolio_recomputes_excess_consistently(monkeypatch):
    monkeypatch.setattr(wr, "SessionLocal", lambda: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(
        wr.portfolio_accounts, "get_portfolio_summary",
        lambda **kwargs: {"accounts": [{"positions": [{"symbol": "000001", "market": "CN"}]}], "total": {"total_assets": 1.0}},
    )
    monkeypatch.setattr(wr.portfolio_accounts, "_gather_holdings", lambda db: [{"symbol": "000001"}])
    monkeypatch.setattr(wr.portfolio_accounts, "_enabled_available_funds", lambda db: 0.0)
    monkeypatch.setattr(
        wr, "build_portfolio_benchmark",
        lambda *a, **kw: {"portfolio_return": 2.17, "benchmark_return": 2.13, "excess_return": 0.05},
    )
    monkeypatch.setattr(wr, "build_attribution", lambda *a, **kw: [])
    out = wr._collect_portfolio(6)
    assert out["portfolio"]["metrics"]["excess_return"] == 0.04
    labels = dict(weekly_page._portfolio_rows({"portfolio": out["portfolio"]}))
    assert labels["超额收益"] == "+0.04%"


def test_excess_consistency_applied_to_legacy_raw_data():
    data = _sample_data()
    data["portfolio"]["metrics"].update({"portfolio_return": 2.17, "benchmark_return": 2.13, "excess_return": 0.05})
    text = weekly_page.render_weekly_text(data)
    assert "超额收益：+0.04%" in text


def test_render_report_html_wraps_tables_colors_and_svg():
    from src.platform.reports import render_report_document

    html = render_report_document(
        kicker="test", title="周报", callout=[{"text": "速览"}],
        sections=weekly_page.build_weekly_sections(_sample_data()), footer="foot",
    )
    assert '<div class="twrap"><table class="plain' in html
    assert "num up" in html and "num down" in html
    assert '<svg class="chart"' in html
    sec3_start = html.index("三、本周操作回顾")
    p_idx = html.index("汇总：买入金额", sec3_start)
    table_idx = html.index("<table", sec3_start)
    assert p_idx < table_idx  # paragraphs_before 渲染在表格之前
    assert 'badge">做T</span>' in html


def test_push_summary_handles_minimal_data():
    summary = weekly_page.push_summary({"subtitle": "本周提要"})
    assert summary == "本周提要"
    rich = weekly_page.push_summary(_sample_data(), "title")
    assert "本周上证指数最强" in rich
    assert "生猪出场价" in rich or "组合回溯" in rich
