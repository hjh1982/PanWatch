"""每日晨报：数据解析、提要拆分、非交易日跳过、Bark 直连推送。"""

import asyncio
import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from src.modules.automation import morning_page
from src.modules.automation import morning_report as mr
from src.modules.automation.base import AgentContext
from src.platform.persistence.database import Base
from src.platform.notifications import bark

_REAL_CREATE_PAGE = morning_page.create_morning_page
from src.platform.notifications import channels as notify_channels
from src.platform.runtime.config import AppConfig, Settings

# 收集阶段捕获真实实现（conftest 会在 setup 阶段把 bark.send 换成 no-op）
_REAL_BARK_SEND = bark.send


@pytest.fixture(autouse=True)
def _no_report_page(monkeypatch):
    """默认不建报告页，避免测试触达真实数据库；需要时在用例内覆盖。"""

    def _empty(**kwargs):
        return ""

    monkeypatch.setattr(mr.morning_page, "create_morning_page", _empty)


def _context(**settings_overrides) -> AgentContext:
    settings = Settings(**settings_overrides)
    return AgentContext(
        ai_client=Mock(chat=AsyncMock(return_value="")),
        notifier=Mock(),
        config=AppConfig(settings=settings, watchlist=[]),
    )


def _sample_data() -> dict:
    return {
        "us": ["道琼斯 +0.5%（来源：新浪行情）"],
        "tech": ["英伟达 100 (+1%)"],
        "cn": ["阿里巴巴 80 (+0.5%)"],
        "comm": ["纽约黄金 2600 (+0.50%)"],
        "fx": ["离岸人民币(USD/CNH) 7.1"],
        "nikkei": "日经225 +0.3%",
        "news": ["11-10 08:00 测试快讯"],
        "ashare": ["两融余额 18000 亿（2026-11-09，较前日 +50 亿，来源：东财）"],
        "coal": ["CCTD秦皇岛动力煤5500 700元/吨"],
        "alu": ["沪铝主力 20000 (+0.50%)"],
        "hog": ["外三元生猪 15.20 元/公斤（2026-11-09，较前日 +0.50%，来源：中国养猪网）"],
        "rumors": ["韭研公社·八卦猫（12-21）热点传闻：测试传闻"],
        "timestamp": "2026-11-10T08:00:00",
    }


def test_sina_hq_parses_gb18030_lines(monkeypatch):
    """新浪行情文本按 code 解析为字段列表，空行/空值跳过。"""
    text = (
        'var hq_str_gb_dia="道琼斯,100.5,0.50,2026-11-10";\n'
        'var hq_str_gb_qqq="";\n'
        'var hq_str_hf_GC="2600.5,,2601,2602,2610,2590,08:00:00,2580.0,2595,0,0,0,0,纽约黄金";\n'    )
    monkeypatch.setattr(mr, "market_get", lambda *a, **k: text)
    d = mr._sina_hq(["gb_dia", "gb_qqq", "hf_GC"])
    assert d["gb_dia"][2] == "0.50"
    assert "gb_qqq" not in d
    assert d["hf_GC"][13] == "纽约黄金"


def test_us_market_missing_items_marked_unavailable(monkeypatch):
    """未获取的行情项标注「暂未获取」，不编造。"""
    monkeypatch.setattr(mr, "_local_quotes", lambda symbols, market: {})
    monkeypatch.setattr(mr, "_sina_hq", lambda codes: {})
    us, tech, cn = mr._fetch_us_market()
    assert all("暂未获取" in line for line in us + tech + cn)
    assert len(us) == 3 and len(tech) == 7 and len(cn) == 4
    assert any(line.startswith("Anthropic ") for line in tech)


def test_us_market_prefers_local_quotes(monkeypatch):
    """本地行情覆盖全部美股/科技/中概时，不再调用新浪行情。"""
    quotes = {}
    for sym, name, _ in mr.US_INDICES + mr.US_TECHS + mr.CN_STOCKS:
        quotes[sym] = {"symbol": sym, "name": name, "current_price": 100.0, "change_pct": 1.25}

    monkeypatch.setattr(mr, "_local_quotes", lambda symbols, market: quotes)

    def fail(codes):
        raise AssertionError("本地齐全时不应调用新浪")

    monkeypatch.setattr(mr, "_sina_hq", fail)
    us, tech, cn = mr._fetch_us_market()
    assert us[0] == "道琼斯 +1.25%（来源：本地行情）"
    assert tech[0] == "英伟达 100.00 (+1.25%)"
    assert cn[0] == "阿里巴巴 100.00 (+1.25%)"


def test_us_market_falls_back_to_sina_for_missing_only(monkeypatch):
    """本地缺失项才回退新浪，且只请求缺失的代码。"""
    quotes = {".DJI": {"symbol": ".DJI", "current_price": 49799.83, "change_pct": 0.45}}
    captured = {}

    def fake_local(symbols, market):
        assert market == "US"
        return quotes

    def fake_sina(codes):
        captured["codes"] = codes
        return {}

    monkeypatch.setattr(mr, "_local_quotes", fake_local)
    monkeypatch.setattr(mr, "_sina_hq", fake_sina)
    us, tech, cn = mr._fetch_us_market()
    assert us[0].startswith("道琼斯 +0.45%（来源：本地行情）")
    assert us[1] == "纳斯达克 暂未获取"
    assert "gb_dia" not in captured["codes"]
    assert "NVDA" not in captured["codes"] and "gb_nvda" in captured["codes"]


def test_commodities_change_pct(monkeypatch):
    """商品涨跌幅按最新价与昨收（字段7）计算；本地无 XAU 时回退新浪。"""
    fields = [""] * 14
    fields[0], fields[7], fields[13] = "2600", "2580", "纽约黄金"
    monkeypatch.setattr(mr, "_local_commodities", lambda: [])
    monkeypatch.setattr(mr, "_sina_hq", lambda codes: {c: fields for c in codes})
    lines = mr._fetch_commodities()
    assert lines[0] == "纽约黄金 2600 (+0.78%)"


def test_commodities_prefers_local_gold(monkeypatch):
    """伦敦金现货优先用本地商品行情，本地齐全时不再向新浪要 hf_XAU。"""
    fields = [""] * 14
    fields[0], fields[7], fields[13] = "2600", "2580", "纽约黄金"
    captured = {}

    def fake_sina(codes):
        captured["codes"] = codes
        return {c: fields for c in codes}

    monkeypatch.setattr(mr, "_local_commodities", lambda: [
        {"symbol": "XAU", "name": "伦金", "current_price": 3606.72, "change_pct": -0.33},
    ])
    monkeypatch.setattr(mr, "_sina_hq", fake_sina)
    lines = mr._fetch_commodities()
    assert lines[-1] == "伦敦金现货 3606.72 (-0.33%)"
    assert "hf_XAU" not in captured["codes"]


def test_coal_prices_come_from_database(monkeypatch):
    """动力煤价格读取煤炭价格页维护的数据库数据，不再抓 CCTD。"""
    from src.modules.market import coal_ltc_service, coal_price_service

    monkeypatch.setattr(
        coal_price_service, "load_price_rows",
        lambda db: {"2026-11-05": 1015.0, "2026-11-06": 1018.0},
    )
    monkeypatch.setattr(
        coal_ltc_service, "load_points",
        lambda db: [{"month": "2026-11", "price_5500": 727.0, "price_5000": 661.0, "price_4500": 595.0}],
    )
    lines = mr._fetch_coal_from_db()
    assert lines[0] == "CCI5500 动力煤 1018元/吨（2026-11-06，较前值 +0.30%，来源：本地数据库）"
    assert lines[1] == "长协价 2026-11：5500大卡 727元/吨，5000大卡 661元/吨，4500大卡 595元/吨"


def test_coal_prices_marked_unavailable_when_db_empty(monkeypatch):
    """数据库没有煤炭数据时标注暂未获取。"""
    from src.modules.market import coal_ltc_service, coal_price_service

    monkeypatch.setattr(coal_price_service, "load_price_rows", lambda db: {})
    monkeypatch.setattr(coal_ltc_service, "load_points", lambda db: [])
    assert mr._fetch_coal_from_db() == ["CCI5500 动力煤：暂未获取", "动力煤长协价：暂未获取"]


def test_sina_7x24_stops_at_window_edge(monkeypatch):
    """7x24 翻页遇到超出时间窗的快讯即停止。"""
    import datetime

    now = datetime.datetime.now()
    fresh = now.strftime("%Y-%m-%d %H:%M:%S")
    old = (now - datetime.timedelta(hours=30)).strftime("%Y-%m-%d %H:%M:%S")
    pages = {
        1: {"result": {"data": {"feed": {"list": [
            {"create_time": fresh, "rich_text": "新鲜快讯"},
        ]}}}},
        2: {"result": {"data": {"feed": {"list": [
            {"create_time": old, "rich_text": "过期快讯"},
        ]}}}},
    }
    calls = []

    def fake_get(url, *, params, **kwargs):
        calls.append(params["page"])
        return pages[params["page"]]

    monkeypatch.setattr(mr, "market_get", fake_get)
    items = mr._sina_7x24(hours=24, max_pages=40)
    assert [t for _, t in items] == ["新鲜快讯"]
    assert calls == [1, 2]


def test_margin_lines_from_market_rows(monkeypatch):
    """昨日复盘用两融：余额、较前日变化与融资/融券余额，全部换算为亿。"""
    from src.modules.market import margin_service

    monkeypatch.setattr(margin_service, "load_rows", lambda **kwargs: {
        "2026-11-07": {"total_balance": 17900.0, "rz_balance": 17700.0, "rq_balance": 200.0},
        "2026-11-08": {"total_balance": 18050.4, "rz_balance": 17840.2, "rq_balance": 210.2},
    })
    lines = mr._fetch_margin()
    assert lines[0] == "两融余额 18050 亿（2026-11-08，较前日 +150 亿，来源：东财）"
    assert lines[1] == "融资余额 17840 亿"
    assert lines[2] == "融券余额 210.2 亿"


def test_margin_lines_marked_unavailable_without_rows(monkeypatch):
    from src.modules.market import margin_service

    monkeypatch.setattr(margin_service, "load_rows", lambda **kwargs: {})
    assert mr._fetch_margin() == ["两融余额 暂未获取"]


def test_hog_lines_include_price_ratio_and_sow(monkeypatch):
    """生猪跟踪：日度价格、猪粮比、官方与钢联样本能繁、第三方动态与行业动态。"""
    from src.modules.market import hog_cycle_service

    monkeypatch.setattr(hog_cycle_service, "get_curve_payload", lambda group_id, days: {
        "daily": {
            "dates": ["2026-11-08", "2026-11-09"],
            "hog_price": [15.12, 15.20],
            "ratio": [6.4, 6.45],
        },
        "metrics": [
            {"id": "sow", "latest": 4035.0, "latest_date": "2026-10-31"},
        ],
        "third_party": {
            "month": "2026-11",
            "total": 463.9,
            "mom_pct": -1.55,
            "yoy_pct": -10.77,
            "source": "上海钢联（Mysteel）",
        },
    })
    monkeypatch.setattr(mr, "_keyword_news", lambda hours, keywords, limit: ["四川启动猪肉收储"])
    monkeypatch.setattr(mr, "_hog_third_party_mentions", lambda: ["第三方口径动态：12-18 涌益咨询样本能繁环比下降"])
    lines = mr._fetch_hog()
    assert lines[0] == "外三元生猪 15.20 元/公斤（2026-11-09，较前日 +0.53%，来源：中国养猪网）"
    assert lines[1].startswith("猪粮比 6.45:1")
    assert lines[2] == "能繁母猪存栏 4035 万头（2026-10，来源：农业农村部）"
    assert lines[3] == "能繁母猪（钢联样本）463.9 万头（2026-11，环比 -1.55%，同比 -10.77%，来源：上海钢联）"
    assert lines[4].startswith("第三方口径动态：")
    assert lines[5] == "生猪行业动态：四川启动猪肉收储"


def test_hog_third_party_mentions_filters_orgs(monkeypatch):
    """能繁母猪第三方口径动态只保留近 7 天提及涌益/卓创的本地新闻。"""
    import datetime
    from types import SimpleNamespace
    from src.platform.marketdata import marketdata_client

    now = datetime.datetime.now(datetime.timezone.utc)
    old = now - datetime.timedelta(days=10)
    articles = [
        SimpleNamespace(
            title="涌益咨询：11月样本能繁母猪存栏环比下降",
            content="涌益咨询数据显示环比下降1.2%",
            publish_time=now,
        ),
        SimpleNamespace(
            title="卓创资讯：能繁母猪去化延续",
            content="卓创资讯监测环比下降",
            publish_time=now - datetime.timedelta(hours=2),
        ),
        SimpleNamespace(title="能繁母猪新闻", content="不含机构名", publish_time=now),
        SimpleNamespace(title="涌益旧闻", content="涌益", publish_time=old),
    ]
    monkeypatch.setattr(marketdata_client, "md_news_by_keyword", lambda kw: articles)
    lines = mr._hog_third_party_mentions(limit=2)
    assert len(lines) == 2
    assert all(line.startswith("第三方口径动态：") for line in lines)
    assert any("卓创" in line for line in lines)
    assert all("旧闻" not in line for line in lines)


def test_fx_uses_homepage_dollar_index_and_drops_us10y(monkeypatch):
    """汇率区美元指数取首页商品行情接口，不再输出美债10年收益率。"""
    from src.modules.market.api import market as market_api

    monkeypatch.setattr(mr, "_sina_hq", lambda codes: {
        "fx_susdcnh": ["", "7.10"],
        "fx_susdcny": ["", "7.08"],
    })
    monkeypatch.setattr(market_api, "build_commodities", lambda: [
        {"symbol": "USDX", "name": "美元指数", "current_price": 98.5, "change_pct": 0.12},
    ])
    lines = mr._fetch_fx()
    assert lines[0].startswith("离岸人民币(USD/CNH) 7.10")
    assert lines[1].startswith("在岸人民币(USD/CNY) 7.08")
    assert lines[2] == "美元指数 98.50 (+0.12%)（来源：本地行情）"
    assert not any("美债" in line for line in lines)


def test_fx_prefers_local_cnh(monkeypatch):
    """本地有离岸人民币时不请求新浪 fx_susdcnh，仅取在岸人民币。"""
    from src.modules.market.api import market as market_api

    captured = {}

    def fake_sina(codes):
        captured["codes"] = codes
        return {"fx_susdcny": ["", "7.08"]}

    monkeypatch.setattr(mr, "_sina_hq", fake_sina)
    monkeypatch.setattr(market_api, "build_commodities", lambda: [
        {"symbol": "CNH", "name": "离岸人民币", "current_price": 7.1012, "change_pct": 0.05},
        {"symbol": "USDX", "name": "美元指数", "current_price": 98.5, "change_pct": 0.12},
    ])
    lines = mr._fetch_fx()
    assert lines[0] == "离岸人民币(USD/CNH) 7.1012（来源：本地行情）"
    assert captured["codes"] == ["fx_susdcny"]


def test_fx_dollar_index_marked_unavailable(monkeypatch):
    from src.modules.market.api import market as market_api

    monkeypatch.setattr(mr, "_sina_hq", lambda codes: {})
    monkeypatch.setattr(market_api, "build_commodities", lambda: [])
    lines = mr._fetch_fx()
    assert lines[-1] == "美元指数 暂未获取"


def test_aluminum_inventory_uses_statistics_data(monkeypatch):
    """电解铝社会库存取统计数据「铝锭库存」分组，不再抓 akshare 库存。"""
    from src.modules.market import aluminum_inventory_service
    from src.platform.persistence import database

    class FakeSession:
        def close(self):
            pass

    captured = {}

    def fake_payload(db, group_id, days):
        captured["group_id"] = group_id
        return {
            "metrics": [
                {
                    "id": "social",
                    "latest": 53.1,
                    "latest_date": "2026-10-22",
                    "delta": -3.5,
                }
            ]
        }

    monkeypatch.setattr(database, "SessionLocal", FakeSession)
    monkeypatch.setattr(aluminum_inventory_service, "get_curve_payload", fake_payload)
    lines = mr._fetch_aluminum_inventory()
    assert captured["group_id"] == "aluminumInventory"
    assert lines == ["社会库存 53.1 万吨（2026-10-22，较上期 -3.5 万吨，来源：Mysteel）"]


def test_aluminum_inventory_marked_unavailable_without_social(monkeypatch):
    from src.modules.market import aluminum_inventory_service
    from src.platform.persistence import database

    class FakeSession:
        def close(self):
            pass

    monkeypatch.setattr(database, "SessionLocal", FakeSession)
    monkeypatch.setattr(
        aluminum_inventory_service,
        "get_curve_payload",
        lambda db, group_id, days: {"metrics": []},
    )
    assert mr._fetch_aluminum_inventory() == ["社会库存 暂未获取"]


def test_collect_skips_non_trading_day(monkeypatch):
    """非交易日直接跳过，不发起任何抓取，也不刷新统计数据。"""
    monkeypatch.setattr(mr, "is_trading_day", lambda market: False)

    def fail(*a, **k):
        raise AssertionError("非交易日不应抓取")

    monkeypatch.setattr(mr, "_fetch_us_market", fail)
    monkeypatch.setattr(mr, "_refresh_statistics", fail)
    data = asyncio.run(mr.MorningReportAgent().collect(_context()))
    assert data["skipped"] is True


def test_collect_refreshes_statistics_before_fetch(monkeypatch):
    """发送晨报前先强制刷新全部统计数据，再抓取行情。"""
    events = []

    def mark(name, value):
        def fn(*a, **k):
            events.append(name)
            return value
        return fn

    monkeypatch.setattr(mr, "is_trading_day", lambda market: True)
    monkeypatch.setattr(
        mr, "_refresh_statistics",
        lambda: events.append("refresh") or {
            "total": 2, "refreshed": ["margin"], "failed": {}, "duration_s": 0.1,
        },
    )
    monkeypatch.setattr(mr, "_fetch_us_market", mark("fetch", (["u"], ["t"], ["c"])))
    monkeypatch.setattr(mr, "_fetch_commodities", mark("fetch", ["comm"]))
    monkeypatch.setattr(mr, "_fetch_fx", mark("fetch", ["fx"]))
    monkeypatch.setattr(mr, "_fetch_nikkei", mark("fetch", "nikkei"))
    monkeypatch.setattr(mr, "_fetch_news", mark("fetch", ["news"]))
    monkeypatch.setattr(mr, "_fetch_a_share", mark("fetch", ["ashare"]))
    monkeypatch.setattr(
        mr, "_fetch_commodity_industry", mark("fetch", (["coal"], ["alu"], ["hog"]))
    )
    monkeypatch.setattr(mr, "_fetch_rumors", mark("fetch", ["rumors"]))

    data = asyncio.run(mr.MorningReportAgent().collect(_context()))
    assert events[0] == "refresh"
    assert set(events[1:]) == {"fetch"}
    assert data["statistics_refresh"]["total"] == 2
    assert data["hog"] == ["hog"]
    assert data["rumors"] == ["rumors"]


def test_refresh_statistics_closes_session(monkeypatch):
    """刷新入口自行开合数据库会话，刷新失败也不外抛。"""
    from src.modules.market import statistics_refresh
    from src.platform.persistence import database

    closed = []

    class FakeSession:
        def close(self):
            closed.append(True)

    monkeypatch.setattr(database, "SessionLocal", FakeSession)
    monkeypatch.setattr(
        statistics_refresh, "refresh_all",
        lambda db: {"total": 0, "refreshed": [], "failed": {}, "duration_s": 0.0},
    )
    assert mr._refresh_statistics()["total"] == 0

    def boom(db):
        raise RuntimeError("db locked")

    monkeypatch.setattr(statistics_refresh, "refresh_all", boom)
    assert mr._refresh_statistics() == {}
    assert len(closed) == 2


def test_build_prompt_contains_all_sections():
    """Prompt 包含全部数据分区，系统提示词内置于代码。"""
    system, user = mr.MorningReportAgent().build_prompt(_sample_data(), _context())
    assert "A股盘前策略分析师" in system
    assert "**五、市场小作文**" in system
    assert "**六、今日关注与策略**" in system
    for section in [
        "隔夜美股", "商品", "汇率", "亚太早盘", "国内快讯", "A股昨日",
        "动力煤", "电解铝", "生猪", "市场小作文",
    ]:
        assert section in user
    assert "测试快讯" in user
    assert "测试传闻" in user


def test_analyze_splits_subtitle_and_saves_history(monkeypatch):
    """首行提要与正文拆分，标题带日期星期，全文存历史记录。"""
    saved = {}
    monkeypatch.setattr(mr, "save_analysis", lambda **kw: saved.update(kw) or True)
    ctx = _context()
    ctx.ai_client.chat = AsyncMock(return_value="美股收涨，关注算力\n\n**一、隔夜全球市场**\n· 道指 +0.5%")
    result = asyncio.run(mr.MorningReportAgent().analyze(ctx, _sample_data()))
    assert result.raw_data["subtitle"] == "美股收涨，关注算力"
    assert result.notify_content.startswith("**一、隔夜全球市场**")
    assert result.title.startswith("【A股晨报】")
    assert "星期" in result.title
    assert saved["agent_name"] == "morning_report"
    assert saved["stock_symbol"] == "*"
    assert saved["content"] == result.content


def test_analyze_skipped_does_not_notify(monkeypatch):
    """非交易日结果不触发通知。"""
    agent = mr.MorningReportAgent()
    result = asyncio.run(agent.analyze(_context(), {"skipped": True}))
    assert result.raw_data["skipped"] is True
    assert asyncio.run(agent.should_notify(result)) is False


def test_send_notification_uses_bark_channel_config(monkeypatch):
    """晨报走通知渠道里的 Bark 配置：副标题、分组「晨报」、历史页链接。"""
    sent = {}

    async def fake_send(key, title, body, **kwargs):
        sent.update(key=key, title=title, body=body, **kwargs)
        return {"success": True}

    monkeypatch.setattr(mr.bark, "send", fake_send)
    monkeypatch.setattr(
        mr, "resolve_bark_channel",
        lambda name: SimpleNamespace(type="bark", config={"device_key": "test-key", "server_url": "https://bark.example"}),
    )
    ctx = _context()
    result = mr.AnalysisResult(
        agent_name="morning_report", title="【A股晨报】11月10日 星期一",
        content="提要\n\n正文", notify_content="正文", raw_data={"subtitle": "提要"},
    )
    out = asyncio.run(mr.MorningReportAgent().send_notification(ctx, result))
    assert out["success"] is True
    assert sent["key"] == "test-key"
    assert sent["server"] == "https://bark.example"
    assert sent["body"] == "正文"
    assert sent["subtitle"] == "提要"
    assert sent["group"] == "晨报"
    assert "url" not in sent


def test_send_notification_has_no_url(monkeypatch):
    """不带网页链接：点击通知直接回到 Bark。"""
    sent = {}

    async def fake_send(key, title, body, **kwargs):
        sent.update(kwargs)
        return {"success": True}

    monkeypatch.setattr(mr.bark, "send", fake_send)
    monkeypatch.setattr(
        mr, "resolve_bark_channel",
        lambda name: SimpleNamespace(type="bark", config={"device_key": "test-key"}),
    )
    result = mr.AnalysisResult(agent_name="morning_report", title="t", content="b")
    asyncio.run(mr.MorningReportAgent().send_notification(_context(), result))
    assert "url" not in sent
    assert sent["server"] == bark.DEFAULT_SERVER


def test_send_notification_without_bark_channel_skips(monkeypatch):
    """未绑定/未启用 Bark 渠道时视为关闭推送，不发请求也不报错。"""
    monkeypatch.setattr(mr, "resolve_bark_channel", lambda name: None)
    called = False

    async def fake_send(*args, **kwargs):
        nonlocal called
        called = True
        return {"success": True}

    monkeypatch.setattr(mr.bark, "send", fake_send)
    result = mr.AnalysisResult(agent_name="morning_report", title="t", content="b")
    out = asyncio.run(mr.MorningReportAgent().send_notification(_context(), result))
    assert out == {"success": False, "skipped": "no_bark_channel"}
    assert called is False


def test_brief_sections_bullets_become_topic_table():
    """「· 主题：内容」转成 主题/内容 两列表格，标题去掉 **。"""
    content = "\n".join([
        "一句话提要",
        "",
        "**一、隔夜全球市场**",
        "· 美股：道指 +0.5%",
        "· 商品：金油铜齐涨",
        "",
        "**五、市场小作文**",
        "· 传闻：寒武纪回应小作文，消息不实",
        "",
        "**六、今日关注与策略**",
        "维持均衡配置，关注煤炭与电解铝。",
        "以上内容由AI生成，仅供参考，不构成投资建议",
    ])
    sections = morning_page.brief_sections(content)
    assert [s["heading"] for s in sections] == [
        "一、隔夜全球市场", "五、市场小作文", "六、今日关注与策略",
    ]
    first = sections[0]
    assert "table" in first and "paragraphs" not in first
    rows = first["table"]["rows"]
    assert rows[0] == [{"text": "美股"}, {"text": "道指 +0.5%"}]
    assert rows[1] == [{"text": "商品"}, {"text": "金油铜齐涨"}]
    rumor = sections[1]
    assert rumor["table"]["rows"] == [
        [{"text": "传闻"}, {"text": "寒武纪回应小作文，消息不实"}],
    ]
    last = sections[2]
    assert "table" not in last
    assert last["paragraphs"] == ["维持均衡配置，关注煤炭与电解铝。"]


def test_brief_sections_default_topic_without_colon():
    """没有冒号的要点归入「要点」列。"""
    sections = morning_page.brief_sections("**三、昨日A股复盘**\n· 上证指数 +0.10%")
    row = sections[0]["table"]["rows"][0]
    assert row == [{"text": "要点"}, {"text": "上证指数 +0.10%"}]


def test_report_title_keeps_date_without_duplication():
    """标题自带日期时不再追加 ISO 日期；缺日期时补上。"""
    today = datetime.date.today()
    md = today.strftime("%m月%d日")
    titled = "【A股晨报】%s 星期二" % md
    assert morning_page.report_title(titled) == "A股晨报 %s 星期二" % md
    assert morning_page.report_title("A股晨报") == "A股晨报 %s" % today.isoformat()


def test_send_notification_pushes_report_link(monkeypatch):
    """生成报告页成功时，Bark 正文给报告链接，并带上 url。"""
    sent = {}

    async def fake_send(key, title, body, **kwargs):
        sent.update(key=key, title=title, body=body, **kwargs)
        return {"success": True}

    def fake_page(**kwargs):
        assert kwargs["subtitle"] == "提要"
        assert kwargs["content"] == "正文"
        return "http://panwatch.local:8000/reports/abc"

    monkeypatch.setattr(mr.bark, "send", fake_send)
    monkeypatch.setattr(mr.morning_page, "create_morning_page", fake_page)
    monkeypatch.setattr(
        mr, "resolve_bark_channel",
        lambda name: SimpleNamespace(type="bark", config={"device_key": "k"}),
    )
    result = mr.AnalysisResult(
        agent_name="morning_report", title="【A股晨报】11月10日 星期一",
        content="提要\n\n正文", notify_content="正文", raw_data={"subtitle": "提要"},
    )
    out = asyncio.run(mr.MorningReportAgent().send_notification(_context(), result))
    assert out["success"] is True
    assert sent["body"] == "查看报告：http://panwatch.local:8000/reports/abc"
    assert sent["url"] == "http://panwatch.local:8000/reports/abc"
    assert sent["subtitle"] == "提要" and sent["group"] == "晨报"
    assert result.raw_data["report_url"] == "http://panwatch.local:8000/reports/abc"


def test_send_notification_falls_back_to_text_without_report(monkeypatch):
    """未配置公开地址或建报告页失败时，仍按原文推送且不带链接。"""
    sent = {}

    async def fake_send(key, title, body, **kwargs):
        sent.update(body=body, **kwargs)
        return {"success": True}

    monkeypatch.setattr(mr.bark, "send", fake_send)
    monkeypatch.setattr(
        mr, "resolve_bark_channel",
        lambda name: SimpleNamespace(type="bark", config={"device_key": "k"}),
    )
    result = mr.AnalysisResult(agent_name="morning_report", title="t", content="正文")
    asyncio.run(mr.MorningReportAgent().send_notification(_context(), result))
    assert sent["body"] == "正文"
    assert "url" not in sent


def test_create_morning_page_renders_public_report(tmp_path, monkeypatch):
    """配置了公开地址时保存报告页并返回绝对链接。"""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from src.platform.persistence.models import AppSettings, ReportPage

    engine = create_engine(f"sqlite:///{tmp_path / 'reports.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    db = sessions()
    db.add(AppSettings(key="panwatch_base_url", value="http://panwatch.local:8000"))
    db.commit()
    monkeypatch.setattr(morning_page, "SessionLocal", sessions)
    monkeypatch.setattr(morning_page, "create_morning_page", _REAL_CREATE_PAGE)

    url = morning_page.create_morning_page(
        title="【A股晨报】12月10日 星期三",
        content="**一、隔夜全球市场**\n· 美股：道指 +0.5%",
        subtitle="提要",
    )
    assert url.startswith("http://panwatch.local:8000/reports/")
    page = db.query(ReportPage).one()
    assert page.kind == "morning_report"
    assert "道指 +0.5%" in page.html and "A股晨报速览" in page.html
    db.close()
    engine.dispose()


def test_create_morning_page_skips_without_public_base(tmp_path, monkeypatch):
    """未配置公开地址时不建报告页，由调用方回退纯文本。"""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from src.platform.persistence.models import ReportPage

    engine = create_engine(f"sqlite:///{tmp_path / 'reports.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(morning_page, "SessionLocal", sessions)
    monkeypatch.setattr(morning_page, "public_base_url", lambda db: "")
    monkeypatch.setattr(morning_page, "create_morning_page", _REAL_CREATE_PAGE)

    assert morning_page.create_morning_page(title="t", content="正文") == ""
    db = sessions()
    assert db.query(ReportPage).count() == 0
    db.close()
    engine.dispose()


def test_send_notification_skipped_does_not_create_page(monkeypatch):
    """非交易日跳过时不建报告页。"""
    created = False

    def fake_page(**kwargs):
        nonlocal created
        created = True
        return "http://panwatch.local:8000/reports/x"

    async def fake_send(key, title, body, **kwargs):
        return {"success": True}

    monkeypatch.setattr(mr.bark, "send", fake_send)
    monkeypatch.setattr(mr.morning_page, "create_morning_page", fake_page)
    monkeypatch.setattr(
        mr, "resolve_bark_channel",
        lambda name: SimpleNamespace(type="bark", config={"device_key": "k"}),
    )
    result = mr.AnalysisResult(
        agent_name="morning_report", title="t", content="跳过", raw_data={"skipped": True},
    )
    asyncio.run(mr.MorningReportAgent().send_notification(_context(), result))
    assert created is False


def test_resolve_bark_channel_skips_other_types_and_empty_keys(monkeypatch):
    """只挑 Bark 渠道，且必须带 device_key。"""
    monkeypatch.setattr(
        notify_channels, "resolve_notify_channels",
        lambda *args, **kwargs: [
            SimpleNamespace(type="telegram", config={"bot_token": "x"}),
            SimpleNamespace(type="bark", config={"device_key": ""}),
            SimpleNamespace(type="bark", config={"device_key": "k"}),
        ],
    )
    assert notify_channels.resolve_bark_channel("morning_report").config["device_key"] == "k"


def test_bark_send_requires_key(monkeypatch):
    """未配置 key 时返回失败而不是发请求。"""
    monkeypatch.setattr(bark, "send", _REAL_BARK_SEND)
    out = asyncio.run(bark.send("", "标题", "正文"))
    assert out["success"] is False
    assert "Bark 密钥" in out["error"]


def test_bark_send_payload_and_truncation(monkeypatch):
    """Bark payload 含副标题/分组/链接；超长正文按字节截断。"""
    monkeypatch.setattr(bark, "send", _REAL_BARK_SEND)
    captured = {}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"code": 200, "message": "success"}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json):
            captured["url"] = url
            captured["payload"] = json
            return FakeResponse()

    monkeypatch.setattr(bark.httpx, "AsyncClient", FakeClient)
    body = "字" * 3000  # 9000 字节 > 4800 上限
    out = asyncio.run(bark.send(
        "key123", "标题", body, subtitle="提要", url="http://x/history", group="晨报",
    ))
    assert out["success"] is True
    assert captured["url"] == "https://api.day.app/key123"
    payload = captured["payload"]
    assert payload["subtitle"] == "提要"
    assert payload["group"] == "晨报"
    assert payload["url"] == "http://x/history"
    assert len(payload["body"].encode("utf-8")) <= bark.MAX_BODY + len("\n…(内容过长已截断)".encode("utf-8"))
    assert payload["body"].endswith("…(内容过长已截断)")


def test_fetch_news_prefers_local_when_window_covered(monkeypatch):
    """本地快讯覆盖近 24 小时时不再请求新浪 7x24。"""
    now = mr._cn_now()
    local = [
        (now - datetime.timedelta(hours=1), "本地快讯一"),
        (now - datetime.timedelta(hours=25), "本地快讯二"),
    ]
    called = []
    monkeypatch.setattr(mr, "_local_flash_news", lambda **kwargs: local)
    monkeypatch.setattr(mr, "_sina_7x24", lambda **kwargs: called.append(1) or [])
    news = mr._fetch_news()
    assert called == []
    assert news == [
        f"{local[0][0]:%m-%d %H:%M} 本地快讯一",
        f"{local[1][0]:%m-%d %H:%M} 本地快讯二",
    ]


def test_fetch_news_merges_external_when_local_gap(monkeypatch):
    """本地最早一条落在 24 小时窗口内（未覆盖窗口起点）时补抓新浪并去重。"""
    now = mr._cn_now()
    local = [(now - datetime.timedelta(hours=1), "本地快讯A")]
    external = [
        (now - datetime.timedelta(hours=2), "新浪快讯B"),
        (now - datetime.timedelta(hours=3), "本地快讯A"),
    ]
    monkeypatch.setattr(mr, "_local_flash_news", lambda **kwargs: local)
    monkeypatch.setattr(mr, "_sina_7x24", lambda **kwargs: external)
    news = mr._fetch_news()
    assert news == [
        f"{local[0][0]:%m-%d %H:%M} 本地快讯A",
        f"{external[0][0]:%m-%d %H:%M} 新浪快讯B",
    ]


def test_keyword_news_prefers_local_articles(monkeypatch):
    """关键词新闻本地有结果时不再回退新浪。"""
    from src.platform.marketdata import marketdata_client

    now = datetime.datetime.now(datetime.timezone.utc)
    article = SimpleNamespace(
        title="煤矿事故通报", content="详情", publish_time=now, external_id="1",
    )
    monkeypatch.setattr(
        marketdata_client, "md_news_by_keyword",
        lambda kw: [article] if kw == "矿难" else [],
    )
    monkeypatch.setattr(mr, "_fetch_keyword_news", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("本地有结果不应走新浪")
    ))
    assert mr._keyword_news(72, ["矿难"], 3) == ["煤矿事故通报"]


def test_keyword_news_falls_back_to_sina(monkeypatch):
    from src.platform.marketdata import marketdata_client

    monkeypatch.setattr(marketdata_client, "md_news_by_keyword", lambda kw: [])
    captured = {}

    def fake(hours, keywords, limit, max_pages=20):
        captured["args"] = (hours, keywords, limit, max_pages)
        return ["新浪兜底新闻"]

    monkeypatch.setattr(mr, "_fetch_keyword_news", fake)
    assert mr._keyword_news(72, ["矿难"], 2, max_pages=5) == ["新浪兜底新闻"]
    assert captured["args"] == (72, ["矿难"], 2, 5)


def test_extract_jyg_body_picks_rumor_section():
    """韭研公社正文从 __NUXT__ 转义 HTML 提取「热点传闻」段，遇下一小节停止。"""
    html = (
        "<p>免责声明</p>"
        "<p>热点传闻</p>"
        "<p>传某公司大模型订单落地</p>"
        "<p>个股信息差</p>"
        "<p>其他内容</p>"
    )
    escaped = (
        html.replace("<", r"\u003C")
        .replace(">", r"\u003E")
        .replace("/", r"\u002F")
        .replace('"', r"\"")
    )
    page = f'window.__NUXT__={{content:"{escaped}",url:"https://x"}}'
    assert mr._extract_jyg_body(page) == "传某公司大模型订单落地"
    assert mr._extract_jyg_body("") == ""
    assert mr._extract_jyg_body("<html>no nuxt</html>") == ""


def test_fetch_rumors_combines_post_and_local_news(monkeypatch):
    now = mr._cn_now()
    article = SimpleNamespace(
        title="关于小作文的澄清", content="公司公告：网传不实", publish_time=now,
    )
    monkeypatch.setattr(mr, "_fetch_jiuyangongshe_rumors", lambda: "韭研公社·八卦猫（12-21）热点传闻：传A公司订单")
    monkeypatch.setattr(mr, "_local_articles", lambda keywords, hours: [(now, article)])
    lines = mr._fetch_rumors()
    assert lines[0] == "韭研公社·八卦猫（12-21）热点传闻：传A公司订单"
    assert lines[1] == f"{now:%m-%d %H:%M} 关于小作文的澄清｜公司公告：网传不实"


def test_fetch_rumors_fallback_unavailable(monkeypatch):
    monkeypatch.setattr(mr, "_fetch_jiuyangongshe_rumors", lambda: "")
    monkeypatch.setattr(mr, "_local_articles", lambda keywords, hours: [])
    assert mr._fetch_rumors() == ["暂未获取"]


def test_coal_safety_news_merges_channels_and_filters(monkeypatch):
    """煤炭安全多渠道合并：矿山安监局、国际煤炭网、本地关键词并过滤无关标题。"""
    today = datetime.date.today()
    recent = (today - datetime.timedelta(days=1)).isoformat()
    old = (today - datetime.timedelta(days=20)).isoformat()
    pages = {
        mr._CHINAMINE_URL: (
            f'<li><a href="./202612/t2.shtml">旧通知<span>{old}</span></a></li>'
            f'<li><a href="./202612/t1.shtml">国家矿山安全监察局部署岁末年初煤矿安全工作<span>{recent}</span></a></li>'
        ),
        mr._INEN_COAL_SECURITY_URL: (
            f'<h5><a href="https://coal.in-en.com/html/1.shtml">山西某煤矿发生事故被通报</a></h5>'
            f'<i>{recent}</i> 来源：国际煤炭网</li>'
        ),
    }
    monkeypatch.setattr(mr, "market_get", lambda url, **kwargs: pages.get(url, ""))
    monkeypatch.setattr(mr, "_keyword_news", lambda hours, keywords, limit: [
        "某地煤矿事故造成3人伤亡",
        "人工智能+煤炭产业大会召开",
        "山西某煤矿发生事故被通报",
    ])
    lines = mr._fetch_coal_safety_news(hours=72, limit=4)
    assert lines[0] == f"国家矿山安全监察局：国家矿山安全监察局部署岁末年初煤矿安全工作（{recent}）"
    assert lines[1] == f"国际煤炭网：山西某煤矿发生事故被通报（{recent}）"
    assert "某地煤矿事故造成3人伤亡" in lines
    assert "山西某煤矿发生事故被通报" in lines
    assert not any("人工智能" in line for line in lines)


def test_a_share_prefers_local_stats_and_boards(monkeypatch):
    monkeypatch.setattr(mr, "_fetch_margin", lambda: ["两融余额 18000 亿（2026-11-09，来源：东财）"])
    monkeypatch.setattr(mr, "_local_market_map_stats", lambda: {
        "amount": 123456789000, "up": 3200, "down": 1800,
    })
    monkeypatch.setattr(mr, "_local_industry_boards", lambda: (
        ["煤炭", "有色", "钢铁", "银行", "电力"],
        ["传媒", "计算机", "通信", "电子", "医药"],
    ))
    lines = mr._fetch_a_share()
    assert lines[0].startswith("两融余额")
    assert lines[1] == "两市成交额约 1235 亿，上涨 3200 家/下跌 1800 家（来源：本地行情）"
    assert lines[2] == "领涨行业：煤炭、有色、钢铁、银行、电力"
    assert lines[3] == "领跌行业：传媒、计算机、通信、电子、医药"


def test_local_industry_boards_ignores_synthetic_fallback(monkeypatch):
    from src.modules.market.api import discovery
    from src.platform.persistence import database

    class FakeSession:
        def close(self):
            pass

    real = [
        {"code": f"BK{i:04d}", "name": f"行业{i}", "change_pct": float(i)}
        for i in range(1, 7)
    ]
    synthetic = {"code": "CN_GAINERS", "name": "A股涨幅领先", "change_pct": 9.9}
    boards = [*real, synthetic]

    async def fake_hot_boards(market, mode, limit, db):
        return boards

    monkeypatch.setattr(database, "SessionLocal", FakeSession)
    monkeypatch.setattr(discovery, "get_hot_boards", fake_hot_boards)
    lead, lag = mr._local_industry_boards()
    assert not any("A股涨幅领先" in name for name in lead + lag)
    assert lead == ["行业6", "行业5", "行业4", "行业3", "行业2"]
    assert lag == ["行业5", "行业4", "行业3", "行业2", "行业1"]

    async def fewer_real(market, mode, limit, db):
        return real[:4] + [synthetic]

    monkeypatch.setattr(discovery, "get_hot_boards", fewer_real)
    assert mr._local_industry_boards() is None