"""公告分析模块：抓取解析、规则分类、入库幂等、摘要与 AI 解读。"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import src.platform.persistence.models  # noqa: F401 注册 ORM 模型
from src.modules.research.announcements import collector, service
from src.modules.research.announcements.models import AnnouncementBase
from src.modules.research.announcements.rules import classify
from src.platform.persistence.database import Base


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'announcements.db'}")
    Base.metadata.create_all(engine)
    AnnouncementBase.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    session = sessions()
    yield session
    session.close()
    engine.dispose()


def _payload(art_code="AN202611260001", title="关于重大资产重组的进展公告", codes=None):
    return {
        "data": {
            "total_hits": 1,
            "list": [
                {
                    "art_code": art_code,
                    "title": title,
                    "notice_date": "2026-11-26 09:30:00",
                    "codes": codes if codes is not None else [{"stock_code": "600000", "short_name": "浦发银行"}],
                    "columns": [{"column_name": "重大事项"}],
                }
            ],
        }
    }


def _item(db, **overrides):
    payload = _payload(**{k: v for k, v in overrides.items() if k in ("art_code", "title", "codes")})
    item = collector.parse_items(payload)[0]
    if "notice_date" in overrides:
        item.notice_date = overrides["notice_date"]
    return item


class TestParsing:
    def test_multi_codes_and_beijing_time(self):
        """多代码全部保留，披露时间按北京时间转 UTC"""
        items = collector.parse_items(
            _payload(codes=[{"stock_code": "600000", "short_name": "浦发银行"},
                            {"stock_code": "600001", "short_name": "邯郸钢铁"}])
        )
        assert len(items) == 1
        item = items[0]
        assert item.symbols == ["600000", "600001"]
        assert item.names == ["浦发银行", "邯郸钢铁"]
        assert item.notice_date == datetime(2026, 11, 26, 1, 30)
        assert item.importance == 3
        assert item.event_type == "restructuring"
        assert item.pdf_url.endswith("AN202611260001_1.pdf")

    def test_invalid_items_are_skipped(self):
        """缺编号/坏时间不进入结果"""
        payload = {"data": {"list": [
            {"art_code": "", "title": "缺编号", "notice_date": "2026-11-26"},
            {"art_code": "X", "title": "坏时间", "notice_date": "not-a-date"},
        ]}}
        assert collector.parse_items(payload) == []
        assert collector.parse_items(None) == []


class TestRules:
    def test_cash_option_and_exclude(self):
        """要约收购命中，免于要约被排除"""
        categories, importance, suppressed = classify("关于要约收购报告书的公告")
        assert "cash_option" in categories
        assert importance == 3 and not suppressed
        categories, _, _ = classify("关于免于要约收购的公告")
        assert "cash_option" not in categories

    def test_routine_suppressed(self):
        """仅命中例行规则时折叠"""
        categories, _, suppressed = classify("2026年第一次临时股东大会通知")
        assert categories == ["routine"]
        assert suppressed is True

    def test_governance_docs_are_routine(self):
        """内部制度/投资者关系记录属于例行披露，不因“重大”字样升级"""
        for title in (
            "重大事项内部报告制度(2026年11月)",
            "年报信息披露重大差错责任追究制度",
            "南网能源:2026年11月25日投资者关系活动记录表",
        ):
            categories, importance, suppressed = classify(title)
            assert categories == ["routine"]
            assert importance <= 1 and suppressed is True
        categories, importance, suppressed = classify("关于披露重大资产重组预案暨复牌的提示性公告")
        assert "restructuring" in categories and importance == 3 and not suppressed


class TestStorage:
    def test_upsert_idempotent_and_preserves_analysis(self, db, monkeypatch):
        """重复入库不新增，AI 字段不被空值覆盖"""
        item = _item(db)
        assert service.upsert_items(db, [item]) == {"fetched": 1, "inserted": 1, "updated": 0}
        record = db.get(service.AnnouncementRecord, item.art_code)
        record.summary = "已解读"
        record.tone = "利好"
        db.commit()

        assert service.upsert_items(db, [item])["inserted"] == 0
        record = db.get(service.AnnouncementRecord, item.art_code)
        assert record.summary == "已解读"
        assert record.tone == "利好"
        assert db.query(service.AnnouncementRecord).count() == 1

    def test_query_filters(self, db):
        """列表按代码/分类/关键词过滤，count 同步"""
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        a1 = _item(db, art_code="A1", title="关于股东增持公司股份的公告", codes=[{"stock_code": "600000", "short_name": "A"}])
        a2 = _item(db, art_code="A2", title="2026年第一次临时股东大会通知", codes=[{"stock_code": "600001", "short_name": "B"}])
        for item in (a1, a2):
            item.notice_date = now - timedelta(hours=1)
        service.upsert_items(db, [a1, a2])

        result = service.query_records(db, days=1)
        assert result["total"] == 1  # 例行公告默认隐藏
        assert result["items"][0]["art_code"] == "A1"
        assert service.query_records(db, days=1, include_suppressed=True)["total"] == 2
        assert service.query_records(db, days=1, symbols=["600000"])["total"] == 1
        assert service.query_records(db, days=1, categories=["increase"])["total"] == 1
        assert service.query_records(db, days=1, keyword="增持")["total"] == 1
        assert service.query_records(db, days=1, keyword="600001", include_suppressed=True)["total"] == 1

        a3 = _item(db, art_code="A3", title="关于获得政府补助的公告", codes=[{"stock_code": "600002", "short_name": "C"}])
        a3.notice_date = now - timedelta(minutes=5)
        service.upsert_items(db, [a3])
        record = db.get(service.AnnouncementRecord, "A3")
        record.importance = 1
        record.suppressed = False
        db.commit()

        assert service.query_records(db, days=1)["items"][0]["art_code"] == "A1"
        assert service.query_records(db, days=1, include_suppressed=True)["items"][0]["art_code"] == "A3"

    def test_stats_and_digest(self, db, monkeypatch):
        """统计与摘要分区（持仓优先、例行折叠）"""
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        held = _item(db, art_code="H1", title="关于股东增持公司股份的公告",
                     codes=[{"stock_code": "600000", "short_name": "浦发银行"}])
        watched = _item(db, art_code="W1", title="业绩预告",
                        codes=[{"stock_code": "000001", "short_name": "平安银行"}])
        big = _item(db, art_code="I1", title="重大资产重组进展",
                    codes=[{"stock_code": "600004", "short_name": "白云机场"}])
        routine = _item(db, art_code="R1", title="2026年第一次临时股东大会通知",
                        codes=[{"stock_code": "600000", "short_name": "浦发银行"}])
        for item in (held, watched, big, routine):
            item.notice_date = now - timedelta(hours=1)
        service.upsert_items(db, [held, watched, big, routine])
        monkeypatch.setattr(service, "portfolio_symbols", lambda: {"holdings": ["600000"], "watch": ["600000", "000001"]})

        data = service.stats(db, days=1)
        assert data["total"] == 3 and data["routine"] == 1 and data["important"] == 2

        digest = service.build_digest(db, days=1)
        keys = [section["key"] for section in digest["sections"]]
        assert keys[0] == "holdings" and "watchlist" in keys and "important" in keys
        holdings = digest["sections"][0]
        assert holdings["title"] == "持仓股公告"
        assert {row["art_code"] for row in holdings["items"]} == {"H1", "R1"}
        assert digest["routine"] == 1
        text = service.render_text(digest)
        assert "持仓股公告" in text and "浦发银行(600000)" in text

    def test_push_digest_uses_enabled_default_channel(self, db, monkeypatch):
        """推送只走启用且默认的渠道，正文含摘要标题"""
        item = _item(db)
        item.notice_date = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
        service.upsert_items(db, [item])
        db.add(service.NotifyChannel(name="bark", type="bark", config={"device_key": "k"}, enabled=True, is_default=True))
        db.add(service.NotifyChannel(name="off", type="bark", config={"device_key": "x"}, enabled=False, is_default=True))
        db.commit()

        sent = {}

        class FakeManager:
            def add_channel(self, channel_type, config):
                sent.setdefault("channels", []).append((channel_type, config))

            async def notify_with_result(self, title, content):
                sent["title"], sent["content"] = title, content
                return {"success": True}

        monkeypatch.setattr(service, "NotifierManager", FakeManager)
        monkeypatch.setattr(service, "MainSessionLocal", sessionmaker(bind=db.get_bind()))
        result = asyncio.run(service.push_digest(db, days=1))
        assert result["channels"] == 1
        assert sent["channels"] == [("bark", {"device_key": "k"})]
        assert "公告摘要" in sent["title"]
        assert "关于重大资产重组的进展公告" in sent["content"]

        from src.platform.persistence.models import NotificationEvent

        db.expire_all()
        event = db.query(NotificationEvent).filter_by(source="announcement").one()
        assert event.event_type == "announcement_digest"
        assert event.template_params["total"] >= 1
        assert event.subject_kind == "announcement_digest"

    def test_push_digest_pushes_report_page_url(self, db, monkeypatch):
        """配置公开地址后生成报告页并推送链接，通知中心带上报告地址"""
        from src.platform.persistence.models import AppSettings, NotificationEvent, ReportPage

        item = _item(db)
        item.notice_date = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
        service.upsert_items(db, [item])
        db.add(service.NotifyChannel(name="bark", type="bark", config={"device_key": "k"}, enabled=True, is_default=True))
        db.add(AppSettings(key="panwatch_base_url", value="http://panwatch.local:8000/"))
        db.commit()

        sent = {}

        class FakeManager:
            def add_channel(self, channel_type, config):
                pass

            async def notify_with_result(self, title, content):
                sent["title"], sent["content"] = title, content
                return {"success": True}

        monkeypatch.setattr(service, "NotifierManager", FakeManager)
        monkeypatch.setattr(service, "MainSessionLocal", sessionmaker(bind=db.get_bind()))

        result = asyncio.run(service.push_digest(db, days=1))
        url = result["report_url"]
        assert url.startswith("http://panwatch.local:8000/reports/")
        assert "报告页面：%s" % url in sent["content"]
        assert "关于重大资产重组的进展公告" not in sent["content"]

        db.expire_all()
        event = db.query(NotificationEvent).filter_by(source="announcement").one()
        assert event.template_params["url"] == url
        token = url.rsplit("/", 1)[-1]
        page = db.query(ReportPage).filter_by(token=token).one()
        assert page.kind == "announcement_digest"
        assert "关于重大资产重组的进展公告" in page.html
        assert "<table>" in page.html
        assert "公告日期" in page.html and "公司" in page.html and "公告" in page.html
        assert page.html.index("公告日期") < page.html.index("公司") < page.html.index("公告</th>")
        assert '<td class="when">' in page.html and '<td class="company">' in page.html

    def test_push_digest_falls_back_to_text_without_base_url(self, db, monkeypatch):
        """未配置公开地址时报告链接无法在外部打开，回退全文推送"""
        from src.platform.persistence.models import NotificationEvent, ReportPage

        item = _item(db)
        item.notice_date = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
        service.upsert_items(db, [item])
        db.add(service.NotifyChannel(name="bark", type="bark", config={"device_key": "k"}, enabled=True, is_default=True))
        db.commit()

        sent = {}

        class FakeManager:
            def add_channel(self, channel_type, config):
                pass

            async def notify_with_result(self, title, content):
                sent["content"] = content
                return {"success": True}

        monkeypatch.setattr(service, "NotifierManager", FakeManager)
        monkeypatch.setattr(service, "MainSessionLocal", sessionmaker(bind=db.get_bind()))

        result = asyncio.run(service.push_digest(db, days=1))
        assert result["report_url"] == ""
        assert "关于重大资产重组的进展公告" in sent["content"]
        assert "报告页面：" not in sent["content"]

        db.expire_all()
        event = db.query(NotificationEvent).filter_by(source="announcement").one()
        assert event.template_params["url"].startswith("/reports/")
        assert db.query(ReportPage).count() == 1

    def test_push_digest_without_channel(self, db, monkeypatch):
        monkeypatch.setattr(service, "MainSessionLocal", sessionmaker(bind=db.get_bind()))
        result = asyncio.run(service.push_digest(db, days=1))
        assert result["channels"] == 0
        assert result["result"]["success"] is False
        from src.platform.persistence.models import NotificationEvent

        assert db.query(NotificationEvent).filter_by(source="announcement").count() == 0


class TestAnalysis:
    def test_parse_llm_json_variants(self):
        """兼容代码围栏与前后说明"""
        assert service.parse_llm_json('```json\n{"tone": "利好"}\n```') == {"tone": "利好"}
        assert service.parse_llm_json('说明：{"tone": "利空"} 完') == {"tone": "利空"}
        assert service.parse_llm_json("没有 JSON") is None

    def test_analyze_record_applies_llm_result(self, db, monkeypatch):
        """单条解读补全文并写入 AI 结果"""
        item = _item(db)
        service.upsert_items(db, [item])
        monkeypatch.setattr(service, "fetch_fulltext", lambda art_code: "公告正文内容")

        class FakeClient:
            used_model_label = "fake/model"

            async def chat(self, system_prompt, user_content, temperature=0.2):
                assert "公告正文内容" in user_content
                return '{"tone": "利好", "importance": 3, "category": "重组", "summary": "重组推进", "impact": "偏正面"}'

        result = asyncio.run(service.analyze_record(db, item.art_code, FakeClient()))
        assert result["tone"] == "利好"
        assert result["summary"] == "重组推进"
        assert result["analyzed"] is True
        record = db.get(service.AnnouncementRecord, item.art_code)
        assert record.fulltext == "公告正文内容"
        assert "重组" in record.categories
        assert record.llm_model == "fake/model"

    def test_refresh_uses_fetch_and_upsert(self, db, monkeypatch):
        """刷新按日期抓取后落库"""
        item = _item(db)

        captured = {}

        def fake_fetch(begin, end, stock_list=None):
            captured.update(begin=str(begin), end=str(end))
            return [item]

        monkeypatch.setattr(service, "fetch_announcements", fake_fetch)
        stats = service.refresh(db, days=2)
        assert stats["inserted"] == 1
        assert db.query(service.AnnouncementRecord).count() == 1
        # 默认窗口：昨天 ~ 明天，盘后披露的次日公告一并抓取
        assert captured["begin"] == str(date.today() - timedelta(days=1))
        assert captured["end"] == str(date.today() + timedelta(days=1))


class TestRunDaily:
    def test_pipeline_refresh_analyze_push(self, db, monkeypatch):
        """手动/定时共用流程：抓取 → 解读 → 推送"""
        from src.modules.research.announcements import scheduler

        calls = {}

        def fake_refresh(days):
            calls["refresh_days"] = days
            return {"fetched": 2, "inserted": 1, "updated": 1}

        async def fake_analyze(_db, _client, *, days, limit):
            calls["analyze"] = (days, limit)
            return {"candidates": 1, "analyzed": 1, "failed": 0}

        async def fake_push(_db, *, days):
            calls["push_days"] = days
            return {"channels": 1, "result": {"success": True}}

        monkeypatch.setattr(scheduler, "SessionLocal", lambda: db)
        monkeypatch.setattr(scheduler, "_refresh", fake_refresh)
        monkeypatch.setattr(scheduler, "_build_ai_client", lambda: object())
        monkeypatch.setattr(scheduler.buyback, "sync_recent", lambda **_: {"saved": 1})
        monkeypatch.setattr(service, "analyze_recent", fake_analyze)
        monkeypatch.setattr(service, "push_digest", fake_push)

        result = asyncio.run(scheduler.run_daily(days=2, analyze_limit=10))
        assert result["refresh"]["inserted"] == 1
        assert result["analyze"]["analyzed"] == 1
        assert result["push"]["channels"] == 1
        assert calls == {"refresh_days": 2, "analyze": (2, 10), "push_days": 1}
