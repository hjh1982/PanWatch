"""统计数据分组：统一的曲线加载分发与全量刷新。

ETF 份额页每个选项卡对应一个分组，由各自的 service 提供曲线；这里集中按
分组 id 分发，并为「刷新全部」提供顺序执行、单组失败隔离的入口，供晨报等
后台任务复用。
"""

from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy.orm import Session

from src.modules.market import (
    aluminum_inventory_service,
    aluminum_service,
    auto_sales_service,
    broad_etf_service,
    coal_ltc_service,
    coal_monthly_service,
    coal_pci_service,
    coal_price_service,
    dividend_watch_service,
    dividend_yield_service,
    enso_service,
    etf_share_service,
    global_coal_service,
    gold_reserves_service,
    hog_cycle_service,
    hydropower_service,
    margin_service,
    scfi_service,
    sector_dividend_yield_service,
    three_gorges_service,
    us_compare_service,
    us_m2_gold_service,
)

logger = logging.getLogger(__name__)

DEFAULT_DAYS = 90

# 与前端「刷新全部」一致：煤炭与铝锭库存分组需要回填全量历史。
FULL_HISTORY_GROUP_IDS = frozenset(
    {
        "coalPrice",
        "coalLtc",
        "coalMonthly",
        "coalPowerProfit",
        "aluminumInventory",
    }
)


def load_group_curve(
    db: Session,
    group: str,
    days: int = DEFAULT_DAYS,
    *,
    force: bool = False,
    full: bool = False,
) -> dict[str, Any]:
    if group == margin_service.MARGIN_GROUP_ID:
        return margin_service.get_curve_payload(group, days, force=force)
    if group == coal_price_service.COAL_GROUP_ID:
        return coal_price_service.get_curve_payload(
            db, group, days, force=force, full=full
        )
    if group == coal_ltc_service.COAL_LTC_GROUP_ID:
        return coal_ltc_service.get_curve_payload(
            db, group, days, force=force, full=full
        )
    if group in (
        coal_monthly_service.COAL_MONTHLY_GROUP_ID,
        coal_monthly_service.COAL_POWER_GROUP_ID,
    ):
        return coal_monthly_service.get_curve_payload(
            db, group, days, force=force, full=full
        )
    if group == aluminum_service.ALUMINUM_GROUP_ID:
        return aluminum_service.get_curve_payload(db, group, days, force=force)
    if group == aluminum_inventory_service.ALUMINUM_INVENTORY_GROUP_ID:
        return aluminum_inventory_service.get_curve_payload(
            db, group, days, force=force, full=full
        )
    if group == three_gorges_service.THREE_GORGES_GROUP_ID:
        return three_gorges_service.get_curve_payload(
            db, group, days, force=force
        )
    if group == global_coal_service.GLOBAL_COAL_GROUP_ID:
        return global_coal_service.get_curve_payload(
            group, days, force=force
        )
    if group == coal_pci_service.COAL_PCI_GROUP_ID:
        return coal_pci_service.get_curve_payload(group, days, force=force)
    if group == auto_sales_service.AUTO_SALES_GROUP_ID:
        return auto_sales_service.get_curve_payload(
            group, days, force=force
        )
    if group == us_m2_gold_service.US_M2_GOLD_GROUP_ID:
        return us_m2_gold_service.get_curve_payload(
            group, days, force=force
        )
    if group == dividend_yield_service.DIVIDEND_YIELD_GROUP_ID:
        return dividend_yield_service.get_curve_payload(
            group, days, force=force
        )
    if group == sector_dividend_yield_service.SECTOR_DIVIDEND_YIELD_GROUP_ID:
        return sector_dividend_yield_service.get_curve_payload(
            group, days, force=force
        )
    if group == dividend_watch_service.DIVIDEND_WATCH_GROUP_ID:
        return dividend_watch_service.get_payload(db, force=force)
    if group == gold_reserves_service.GOLD_RESERVES_GROUP_ID:
        return gold_reserves_service.get_curve_payload(
            group, days, force=force
        )
    if group == scfi_service.SCFI_GROUP_ID:
        return scfi_service.get_curve_payload(group, days, force=force)
    if group == hydropower_service.HYDROPOWER_GROUP_ID:
        return hydropower_service.get_curve_payload(group, days, force=force)
    if group == hog_cycle_service.HOG_CYCLE_GROUP_ID:
        return hog_cycle_service.get_curve_payload(group, days, force=force)
    if group == enso_service.ENSO_GROUP_ID:
        return enso_service.get_curve_payload(group, days, force=force)
    if group == us_compare_service.US_COMPARE_GROUP_ID:
        return us_compare_service.get_compare_payload(
            ",".join(us_compare_service.DEFAULT_SYMBOLS),
            "ytd",
            force=force,
        )
    if group == broad_etf_service.GROUP_ID:
        return broad_etf_service.get_dashboard(
            db,
            days=days,
            sections=("meta", "intraday", "post_close", "config"),
            force=force,
        )
    return etf_share_service.get_curve_payload(db, group, days, force=force)


def refresh_all(db: Session, days: int = DEFAULT_DAYS) -> dict[str, Any]:
    """顺序强制刷新全部可用分组，单组失败只记录，不影响其余分组。"""
    started = time.monotonic()
    groups = [
        group
        for group in etf_share_service.GROUPS
        if group.available and group.id not in etf_share_service.RETIRED_GROUP_IDS
    ]
    refreshed: list[str] = []
    failed: dict[str, str] = {}
    for group in groups:
        try:
            load_group_curve(
                db,
                group.id,
                days,
                force=True,
                full=group.id in FULL_HISTORY_GROUP_IDS,
            )
        except Exception as exc:
            failed[group.id] = str(exc) or exc.__class__.__name__
            logger.warning("[统计数据] 刷新 %s（%s）失败: %s", group.label, group.id, exc)
            db.rollback()
        else:
            refreshed.append(group.id)
    return {
        "total": len(groups),
        "refreshed": refreshed,
        "failed": failed,
        "duration_s": round(time.monotonic() - started, 1),
    }
