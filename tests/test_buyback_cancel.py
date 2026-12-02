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
    def test_sync_upserts_and_lists_latest_per_symbol(self, db, monkeypatch):
        """同步幂等，列表按公司只保留最新一条公告"""
        old = _record("A1", "关于回购注销部分限制性股票的公告", days_ago=5)
        new = _record("A2", "关于部分回购股份注销完成暨股份变动的公告", days_ago=1)
        db.add_all([old, new])
        db.commit()

        texts = {
            "A1": "本次回购注销比例为1.00%，尚需提交公司股东会审议。",
            "A2": "本次注销的回购股份数量为1,950,427股，占注销前总股本的0.64%，涉及回购注销金额23,668,633.73元。",
        }
        monkeypatch.setattr(buyback, "fetch_fulltext", lambda art_code: texts.get(art_code, ""))
        stats = buyback.sync_records(db, days=30, limit=10)
        assert stats["candidates"] == 2
        assert stats["saved"] == 2
        assert db.query(BuybackCancelRecord).count() == 2

        buyback.sync_records(db, days=30, limit=10)
        assert db.query(BuybackCancelRecord).count() == 2

        payload = buyback.list_events(db, days=30)
        assert payload["count"] == 1
        item = payload["items"][0]
        assert item["art_code"] == "A2"
        assert item["ratio_pct"] == 0.64
        assert item["progress"] == "completed"
        assert payload["summary"]["completed"] == 1