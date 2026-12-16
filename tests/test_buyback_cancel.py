"""回购注销机会：标题筛选、全文解析与按公司去重。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.modules.research.announcements import buyback
from src.modules.research.announcements.models import AnnouncementBase, AnnouncementRecord, BuybackCancelRecord


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'buyback.db'}")
    AnnouncementBase.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


def _record(art_code: str, title: str, *, symbol="002669", name="康达新材", days_ago=1) -> AnnouncementRecord:
    return AnnouncementRecord(
        art_code=art_code,
        symbols=[symbol],
        names=[name],
        title=title,
        notice_date=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days_ago),
    )


class TestTitleFilter:
    def test_include_buyback_cancel_titles(self):
        """回购注销/变更用途注销类公告进入候选"""
        assert buyback.is_buyback_cancel_title("康达新材:关于部分回购股份注销完成暨股份变动的公告")
        assert buyback.is_buyback_cancel_title("新开源:关于变更回购股份用途并注销暨减少注册资本的公告")
        assert buyback.is_buyback_cancel_title("格林美:关于回购注销部分限制性股票减少注册资本暨通知债权人的公告")

    def test_exclude_routine_and_opinion_titles(self):
        """募集资金专户、法律意见、股票期权注销不算回购注销"""
        assert not buyback.is_buyback_cancel_title("德林海关于注销部分募集资金专户的公告")
        assert not buyback.is_buyback_cancel_title("龙竹科技关于回购注销部分限制性股票的法律意见")
        assert not buyback.is_buyback_cancel_title("关于注销部分股票期权的公告")


class TestParse:
    def test_parse_completed_buyback(self):
        """完成公告解析比例与涉及回购注销金额"""
        text = (
            "本次注销的回购股份数量为1,950,427股，占注销前康达新材料（集团）股份有限公司"
            "（以下简称“公司”）总股本的0.64%，涉及回购注销金额23,668,633.73元。"
        )
        parsed = buyback.parse_buyback_text("关于部分回购股份注销完成暨股份变动的公告", text)
        assert parsed["ratio_pct"] == 0.64
        assert parsed["amount_yuan"] == 23668633.73
        assert parsed["progress"] == "completed"

    def test_parse_use_change_amount_from_actual_buyback(self):
        """变更用途公告取实际累计成交金额，进度待股东会"""
        text = (
            "本次拟变更回购股份用途并注销股份数为16,001,000股，占公司当前总股本的比例为2.77%。"
            "累计成交总金额29,872.00万元人民币（不含交易费用）。"
            "本次变更回购股份用途并注销事项尚需提交公司股东会审议通过后实施。"
        )
        parsed = buyback.parse_buyback_text("关于变更回购股份用途并注销的公告", text)
        assert parsed["ratio_pct"] == 2.77
        assert parsed["amount_yuan"] == 298720000.0
        assert parsed["progress"] == "pending_agm"

    def test_parse_ratio_from_shares_when_absent(self):
        """无显式比例时用注销股数/注销前总股本推算"""
        text = (
            "公司决定对限制性股票进行回购注销，共计87.3782万股。"
            "公司股份总数将由5,102,359,661股变更为5,101,485,879股。"
        )
        parsed = buyback.parse_buyback_text("关于回购注销部分限制性股票减少注册资本暨通知债权人的公告", text)
        assert parsed["ratio_pct"] == pytest.approx(0.0171, abs=1e-4)
        assert parsed["amount_yuan"] is None
        assert parsed["progress"] == "implementing"

    def test_ratio_from_total_change_across_batches(self):
        """多批次注销时按总股本差额计算，避免只取第一批"""
        text = (
            "本次注销股份的有关情况：202603批次3,743.82万股，202605批次3,476.80万股。"
            "本次注销完成后，公司总股本将由16,213,786,279股减少至16,141,580,079股。"
        )
        parsed = buyback.parse_buyback_text("关于部分限制性股票回购注销实施公告", text)
        assert parsed["ratio_pct"] == pytest.approx(0.4453, abs=1e-4)
        assert parsed["progress"] == "implementing"

    def test_ratio_none_when_cancel_quantity_capped(self):
        """注销数量只给「不高于回购总量」上限时不填比例和金额"""
        text = (
            "公司累计回购公司股份10,760,095股，占公司总股本的比例为1.9613%，"
            "支付的资金总额为人民币99,936,452.94元。"
            "拟用于注销减少注册资本的股份数量不高于回购总量的50%。"
        )
        parsed = buyback.parse_buyback_text("关于回购股份部分用于注销并减少注册资本通知债权人的公告", text)
        assert parsed["ratio_pct"] is None
        assert parsed["amount_yuan"] is None

    def test_amount_none_when_partial_cancel(self):
        """只注销部分已回购股份时，不能把整个回购计划金额当作注销金额"""
        text = (
            "公司累计回购公司股份4,411,800股，占公司当时总股本比例的1.32%，"
            "支付总金额为人民币39,904,383.05元（不含交易费用）。"
            "公司拟注销上述已回购的部分股份，共注销3,330,000股。"
        )
        parsed = buyback.parse_buyback_text("关于注销公司部分已回购股份并减少注册资本的公告", text)
        assert parsed["amount_yuan"] is None

    def test_amount_ignores_sell_proceeds(self):
        """出售回购股份的成交金额不是回购金额"""
        text = (
            "公司累计出售回购股份364.30万股，成交金额为1,591.30万元。"
            "公司回购专用证券账户中剩余回购股份6,468.2601万股，占公司总股本的1.89%。"
        )
        parsed = buyback.parse_buyback_text("关于变更回购股份用途并注销暨减少注册资本的公告", text)
        assert parsed["amount_yuan"] is None

    def test_parse_purpose_explicit(self):
        """正文明确披露回购用途时取披露值"""
        text = "公司拟将回购股份用途由员工持股计划变更为注销并减少注册资本。"
        parsed = buyback.parse_buyback_text("关于变更回购股份用途并注销的公告", text)
        assert parsed["purpose"] == "注销并减少注册资本"

    def test_parse_purpose_fallback_by_title(self):
        """无明确披露时按公告类型归类用途"""
        assert buyback.parse_buyback_text(
            "关于回购注销部分限制性股票减少注册资本暨通知债权人的公告", ""
        )["purpose"] == "限制性股票回购注销"
        assert buyback.parse_buyback_text(
            "关于变更回购股份用途并注销暨减少注册资本的公告", ""
        )["purpose"] == "注销并减少注册资本"


class TestProgress:
    def test_progress_against_range_upper_bound(self):
        """计划金额为区间时按上限计算，分子用整个回购计划的累计成交金额"""
        text = (
            "本次回购注销的回购股份数量为1,950,427股，占注销前公司总股本的0.64%，"
            "涉及回购注销金额23,668,633.73元。"
            "本次回购资金总额不低于人民币7,500万元（含）且不超过人民币15,000万元（含）。"
            "截至公告日，公司累计回购股份数量为8,242,400股，成交总金额为100,022,378元（不含交易费用），"
            "本次回购股份方案已实施完毕。"
        )
        parsed = buyback.parse_buyback_text("关于部分回购股份注销完成暨股份变动的公告", text)
        assert parsed["amount_yuan"] == 23668633.73
        assert parsed["progress_pct"] == pytest.approx(66.68, abs=0.01)

    def test_progress_against_single_cap(self):
        """计划金额只披露上限时按该值计算"""
        text = (
            "公司以集中竞价方式回购股份，回购资金总额不超过2.1亿元（含），"
            "使用资金总额16,299.22万元（不含交易费用）。"
        )
        parsed = buyback.parse_buyback_text("关于注销回购股份并减少注册资本的公告", text)
        assert parsed["progress_pct"] == pytest.approx(77.62, abs=0.01)

    def test_progress_single_actual_amount_completed(self):
        """仅披露本次回购资金总额且已完成，视为 100%"""
        text = "本次回购资金总额为727,048.18元，本次回购注销已完成。"
        parsed = buyback.parse_buyback_text("关于部分股权激励限制性股票回购注销完成的公告", text)
        assert parsed["progress"] == "completed"
        assert parsed["progress_pct"] == 100.0

    def test_progress_missing_plan(self):
        """未披露计划回购金额时进度留空"""
        text = "本次注销的回购股份数量为1,950,427股，占注销前总股本的0.64%，涉及回购注销金额23,668,633.73元。"
        parsed = buyback.parse_buyback_text("关于部分回购股份注销完成暨股份变动的公告", text)
        assert parsed["progress_pct"] is None


class TestSyncAndList:
    def test_sync_skips_completed_and_lists_latest_per_symbol(self, db, monkeypatch):
        """已完成注销的公司不入库、不统计，列表按公司只保留最新一条"""
        old = _record("A1", "关于回购注销部分限制性股票的公告", days_ago=5)
        new = _record("A2", "关于部分回购股份注销完成暨股份变动的公告", days_ago=1)
        other = _record("B1", "关于变更回购股份用途并注销的公告", symbol="300109", name="新开源", days_ago=1)
        db.add_all([old, new, other])
        db.commit()

        texts = {
            "A1": "本次回购注销比例为1.00%，尚需提交公司股东会审议。",
            "A2": "本次注销的回购股份数量为1,950,427股，占注销前总股本的0.64%，涉及回购注销金额23,668,633.73元。",
            "B1": "本次拟注销股份数为16,001,000股，占公司当前总股本的比例为2.77%。本次注销尚需提交公司股东会审议。",
        }
        monkeypatch.setattr(buyback, "fetch_fulltext", lambda art_code: texts.get(art_code, ""))
        stats = buyback.sync_records(db, days=30, limit=10)
        assert stats["candidates"] == 3
        assert stats["saved"] == 1
        assert db.query(BuybackCancelRecord).count() == 1
        assert db.get(BuybackCancelRecord, "A2") is None
        assert db.get(BuybackCancelRecord, "A1") is None

        buyback.sync_records(db, days=30, limit=10)
        assert db.query(BuybackCancelRecord).count() == 1

        payload = buyback.list_events(db, days=30)
        assert payload["count"] == 1
        item = payload["items"][0]
        assert item["code"] == "300109"
        assert item["ratio_pct"] == 2.77
        assert item["progress"] == "pending_agm"
        assert "completed" not in payload["summary"]
        assert payload["summary"]["pending_agm"] == 1

    def test_sync_removes_stale_non_candidate_records(self, db, monkeypatch):
        """标题不再符合条件（如募集资金专户）的旧记录会被清理"""
        keep = _record("KEEP", "关于变更回购股份用途并注销的公告", days_ago=1)
        stale_ann = _record("OLD", "关于注销部分募集资金专户的公告", days_ago=1)
        db.add_all([keep, stale_ann])
        db.add(
            BuybackCancelRecord(
                art_code="OLD",
                symbol="002669",
                name="康达新材",
                title="关于注销部分募集资金专户的公告",
                notice_date=stale_ann.notice_date,
                progress="announced",
            )
        )
        db.commit()
        monkeypatch.setattr(buyback, "fetch_fulltext", lambda art_code: "本次注销股份数量为1000股。")
        stats = buyback.sync_records(db, days=30, limit=10)
        assert stats["removed"] >= 1
        assert db.get(BuybackCancelRecord, "OLD") is None
        assert db.get(BuybackCancelRecord, "KEEP") is not None

    def test_list_excludes_completed_rows(self, db):
        """列表与统计都排除已完成注销"""
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add_all(
            [
                BuybackCancelRecord(art_code="C1", symbol="000001", name="甲", title="完成", notice_date=now, progress="completed"),
                BuybackCancelRecord(art_code="C2", symbol="000002", name="乙", title="实施", notice_date=now, progress="implementing"),
            ]
        )
        db.commit()
        payload = buyback.list_events(db, days=30)
        assert [item["code"] for item in payload["items"]] == ["000002"]
        assert payload["summary"] == {"implementing": 1, "pending_agm": 0, "board": 0, "announced": 0}

    def test_update_event_persists_and_sync_keeps_manual_edit(self, db, monkeypatch):
        """手动编辑后字段落库，后续同步不再覆盖"""
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        ann = _record("M1", "关于变更回购股份用途并注销的公告", days_ago=1)
        db.add(ann)
        db.add(
            BuybackCancelRecord(
                art_code="M1",
                symbol="002669",
                name="康达新材",
                title=ann.title,
                notice_date=ann.notice_date,
                progress="announced",
                purpose="回购股份注销",
            )
        )
        db.commit()
        event = buyback.update_event(
            db,
            "M1",
            purpose="注销并减少注册资本",
            ratio_pct=1.23,
            amount_yuan=1000000,
            progress_pct=80.5,
            progress="board",
        )
        assert event.manual_edited is True
        assert event.purpose == "注销并减少注册资本"
        assert event.progress == "board"

        monkeypatch.setattr(buyback, "fetch_fulltext", lambda art_code: "本次回购注销比例为9.99%。")
        buyback.sync_records(db, days=30, limit=10)
        db.refresh(event)
        assert event.purpose == "注销并减少注册资本"
        assert event.ratio_pct == 1.23
        assert event.progress == "board"

    def test_delete_event_hides_row_and_sync_does_not_restore(self, db, monkeypatch):
        """删除整条记录后列表不展示，刷新公告也不会重新入库"""
        ann = _record("D1", "关于变更回购股份用途并注销的公告", days_ago=1)
        db.add(ann)
        db.add(
            BuybackCancelRecord(
                art_code="D1",
                symbol="002669",
                name="康达新材",
                title=ann.title,
                notice_date=ann.notice_date,
                progress="pending_agm",
            )
        )
        db.commit()
        buyback.delete_event(db, "D1")
        assert buyback.list_events(db, days=30)["count"] == 0

        monkeypatch.setattr(buyback, "fetch_fulltext", lambda art_code: "本次注销尚需股东大会审议。")
        buyback.sync_records(db, days=30, limit=10)
        assert buyback.list_events(db, days=30)["count"] == 0
        assert db.get(BuybackCancelRecord, "D1").deleted is True

    def test_update_event_validates_input(self, db):
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add(
            BuybackCancelRecord(
                art_code="V1",
                symbol="002669",
                name="康达新材",
                title="t",
                notice_date=now,
                progress="announced",
            )
        )
        db.commit()
        with pytest.raises(ValueError):
            buyback.update_event(db, "V1", progress="unknown")
        with pytest.raises(ValueError):
            buyback.update_event(db, "V1", ratio_pct=150)
        with pytest.raises(LookupError):
            buyback.update_event(db, "MISSING", purpose="x")