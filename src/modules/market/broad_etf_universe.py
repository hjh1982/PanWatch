"""国家队监测池：15 只宽基 ETF、国家队重仓核心子集与类别定义。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.modules.market.etf_share_service import NATIONAL_TEAM_FUNDS
from src.modules.market.intraday_flow_service import (
    ATTRIBUTION_CATEGORIES,
    ETF_POOL,
    INDEX_DEFS,
)

BROAD_ETF_GROUP_ID = "broadEtf"
CORE_CODES = frozenset(fund.code for fund in NATIONAL_TEAM_FUNDS)
CATEGORY_LABELS: dict[str, str] = dict(ATTRIBUTION_CATEGORIES)
CATEGORY_ORDER: tuple[str, ...] = tuple(key for key, _label in ATTRIBUTION_CATEGORIES)


@dataclass(frozen=True, slots=True)
class BroadFund:
    code: str
    name: str
    category: str
    category_label: str
    venue: str
    is_core: bool

    def as_pool_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "category": self.category,
            "category_label": self.category_label,
            "venue": self.venue,
            "is_core": self.is_core,
        }


def _venue(code: str) -> str:
    return "SZSE" if code.startswith(("15", "16")) else "SSE"


def _build_pool() -> tuple[BroadFund, ...]:
    pool: list[BroadFund] = []
    for item in ETF_POOL:
        pool.append(
            BroadFund(
                code=item.code,
                name=item.name,
                category=item.category,
                category_label=CATEGORY_LABELS.get(item.category, item.category),
                venue=_venue(item.code),
                is_core=item.code in CORE_CODES,
            )
        )
    return tuple(pool)


BROAD_ETF_POOL: tuple[BroadFund, ...] = _build_pool()
CORE_FUNDS: tuple[BroadFund, ...] = tuple(f for f in BROAD_ETF_POOL if f.is_core)
BROAD_CODES: tuple[str, ...] = tuple(f.code for f in BROAD_ETF_POOL)
CORE_FUND_CODES: tuple[str, ...] = tuple(f.code for f in CORE_FUNDS)
BROAD_INDEX_DEFS = INDEX_DEFS


def pool_dicts(*, core_only: bool = False) -> list[dict[str, Any]]:
    funds = CORE_FUNDS if core_only else BROAD_ETF_POOL
    return [fund.as_pool_dict() for fund in funds]


def categories_for(codes: tuple[str, ...] | list[str]) -> list[dict[str, str]]:
    selected = set(codes)
    present = {fund.category for fund in BROAD_ETF_POOL if fund.code in selected}
    return [
        {"id": key, "label": CATEGORY_LABELS[key]}
        for key in CATEGORY_ORDER
        if key in present
    ]
