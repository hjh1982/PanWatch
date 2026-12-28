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
    assert "2026-12-28" in out["next_week_trading_days"]
    assert "2027-01-02" not in out["next_week_trading_days"]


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
    assert "周五领涨行业：半导体、军工" in text
    assert "两市成交额：12,346 亿元" in text
    assert "· 上证指数：+1.23%" in text
    assert "· 深证成指：-0.50%" in text
    assert "· 创业板指：暂无数据" in text
    assert "本周收益（含现金总资产 TWR）：+1.50%" in text
    assert "沪深300 同期：+0.80%" in text
    assert "超额收益：+0.70%" in text
    assert "贡献前三：平安银行 +1.26%（权重 30.0%，涨跌 +4.20%）、万科A +0.05%" in text
    assert "拖累前三：浦发银行 -0.42%（权重 20.0%，涨跌 -2.10%）、招商银行 -0.12%" in text
    assert "被剔除持仓（数据不足）：AAPL" in text
    assert "识别到 1 组（同账户同标的同日买卖）" in text
    assert "平安银行 100股 @10.00 金额 1,000.00 手续费 5.00【做T】" in text
    assert "备注：做T卖出" in text
    assert "2026-12-29 平安银行（000001）：分红登记（每10股派1元）" in text
    assert "平安银行（000001）：现价 11.20 / 成本 10.00 / 浮盈 +12.00%" in text
    assert "数据截至 2026-12-25" in text


def test_statistics_section_lists_indicators_and_missing():
    """统计数据章节：先给 ETF 份额周变化，再逐项列指标与数据日期，缺失项单独标注。"""
    data = _sample_data()
    text = weekly_page.render_weekly_text(data)
    assert "**四、统计数据周度回顾**" in text
    assert (
        "· ETF 份额周变化：大盘宽基 +12.3 亿份、中小盘 -4.5 亿份；合计 +7.8 亿份"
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
    assert stat["paragraphs"][0].startswith("ETF 份额周变化：")
    assert stat["paragraphs"][1] == "本次缺失：能繁母猪存栏"


def test_statistics_section_marks_no_data_when_empty():
    """统计数据为空时写「暂无数据」，不编造指标。"""
    text = weekly_page.render_weekly_text(_empty_data())
    assert "· ETF 份额周变化：暂无数据" in text
    assert "· 行业与资金指标：暂无数据" in text


def test_render_text_marks_missing_data_without_fabrication():
    """无账户、无持仓、无操作、无事件时明确写「暂无数据」，不编造数值。"""
    data = _empty_data()
    text = weekly_page.render_weekly_text(data)
    assert "· 账户/持仓：暂无数据" in text
    assert "· 流水：本周无买卖记录" in text
    assert "· 做T：未识别到做T" in text
    assert "· 持仓事件：暂无数据" in text
    assert "· 重点持仓价位：暂无数据" in text
    assert "· 上证指数：暂无数据" in text
    assert "· 领涨行业：暂无数据" in text
    assert "· 两市成交额：暂无数据" in text
    assert "本周市场数据暂无" in text


def test_build_sections_returns_six_sections_with_tables():
    """结构化分区为六段，操作回顾带流水表并给做T行加徽标。"""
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
    assert sections[1]["table"]["headers"] == ["项目", "数值/内容"]
    assert sections[2]["paragraphs"][0].startswith("汇总：买入金额 1,000.00 元")
    txn_table = sections[2]["table"]
    assert txn_table["headers"] == ["时间", "账户", "标的", "方向", "数量", "价格", "金额", "手续费", "备注"]
    assert txn_table["rows"][0][0]["text"] == "2026-12-22 10:00"
    assert txn_table["rows"][0][2]["text"] == "平安银行（000001）"
    assert txn_table["rows"][0][8]["text"] == "做T"
    assert txn_table["rows"][1][8]["badge"] == "做T"
    assert txn_table["rows"][1][8]["text"] == "做T卖出"
    assert sections[4]["table"]["headers"] == ["类型", "日期/代码", "标的", "内容"]
    assert sections[4]["table"]["rows"][0][0]["text"] == "交易日"
    watch_types = [row[0]["text"] for row in sections[4]["table"]["rows"]]
    assert watch_types.count("事件") == 1 and watch_types.count("持仓") == 1
    assert len(sections[5]["paragraphs"]) == 3


def test_build_sections_missing_data_cells_show_no_data():
    """空数据分区表格保留占位行并写「暂无数据」。"""
    sections = weekly_page.build_weekly_sections(_empty_data())
    assert sections[1]["table"]["rows"] == [[{"text": "账户/持仓"}, {"text": "暂无数据"}]]
    watch_rows = sections[4]["table"]["rows"]
    assert all(row[-1]["text"] == "暂无数据" for row in watch_rows)
    assert sections[2]["paragraphs"][0] == "本周无买卖记录"
    assert sections[2]["paragraphs"][1] == "做T：未识别到做T"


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
    summary = out["transaction_summary"]
    assert summary == {
        "buy_amount": 2000.0,
        "sell_amount": 2070.0,
        "realized_pnl": 55.0,
        "fee": 20.0,
        "t_trade_groups": 1,
    }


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
    result = _result(subtitle="本周提要", week_start="2026-12-21", as_of="2026-12-25")
    out = asyncio.run(wr.WeeklyReportAgent().send_notification(_context(), result))
    assert out == {"success": True}
    assert sent["key"] == "k"
    assert sent["title"] == "【每周周报】12月25日（12.21–12.25）"
    assert sent["body"] == "查看报告：http://panwatch.local:8000/reports/abc"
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
