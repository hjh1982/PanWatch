"""公告规则分类：声明式 include/exclude 正则，替代按标题散落的 if-else。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

IMPORTANCE_LABELS = {0: "例行", 1: "一般", 2: "关注", 3: "重要"}

HIGH_IMPORTANCE = (
    "重大", "业绩预告", "业绩快报", "年报", "半年报", "重组", "停牌", "复牌",
    "要约收购", "现金选择权", "举牌", "控制权", "退市",
)
MEDIUM_IMPORTANCE = (
    "季报", "分红", "派息", "回购", "增持", "减持", "问询函", "处罚", "立案",
    "非公开", "定增", "配股", "收购", "诉讼", "仲裁", "摘帽",
)
ROUTINE_KEYWORDS = (
    "股东大会通知", "召开", "监事会决议", "独立董事", "董事会秘书",
    "公司章程", "议事规则", "募集资金存放", "募集资金使用", "续聘", "换届",
)


@dataclass(frozen=True)
class Rule:
    key: str
    title: str
    include: tuple[str, ...]
    exclude: tuple[str, ...] = ()
    importance: int = 2
    mail: bool = False
    suppress: bool = False

    def match(self, title: str) -> bool:
        text = title or ""
        if not self.include:
            return False
        if not all(re.search(pattern, text) for pattern in self.include):
            return False
        return not any(re.search(pattern, text) for pattern in self.exclude)


DEFAULT_RULES: tuple[Rule, ...] = (
    Rule("cash_option", "无风险套利", (r"要约收购|现金选择权",), (r"免于|豁免",), 3, mail=True),
    Rule("stabilize_price", "稳定股价", (r"稳定股价",), importance=2, mail=True),
    Rule("stake_sweep", "举牌", (r"举牌",), importance=3, mail=True),
    Rule("convertible_bond", "可转债", (r"可转换", r"募集说明书"), importance=2, mail=True),
    Rule("increase", "增持", (r"增持",), (r"减持",), 2, mail=True),
    Rule("decrease", "减持", (r"减持",), importance=2),
    Rule("private_placement", "定增", (r"(非公开|特定对象)", r"批复"), (r"可转换|可转债",), 2, mail=True),
    Rule("earnings", "重要报表", (r"年报|半年报|季报|业绩预|业绩快报|盈利预测",), importance=3, mail=True),
    Rule("restructuring", "重大资产重组", (r"重大资产重组|重组",), importance=3, mail=True),
    Rule("rename", "变更简称", (r"变更证券简称",), importance=1, mail=True),
    Rule("unstar", "摘帽", (r"撤销", r"风险"), importance=2, mail=True),
    Rule("board_resolution", "董事会决议", (r"董事会", r"决议"), importance=1, mail=True),
    Rule("dividend", "分红派息", (r"分红|派息|权益分派",), importance=2),
    Rule("buyback", "回购", (r"回购",), importance=2),
    Rule("suspension", "停复牌", (r"停牌|复牌",), importance=3, mail=True),
    Rule("regulatory", "监管处罚", (r"问询函|立案|处罚|监管函|纪律处分",), importance=2, mail=True),
    Rule("routine", "例行公告", (r"股东大会|监事会|独立董事|董事会秘书|公司章程|议事规则|募集资金",),
         importance=0, suppress=True),
)

MAIL_CATEGORIES = tuple(rule.key for rule in DEFAULT_RULES if rule.mail)
CATEGORY_TITLES = {rule.key: rule.title for rule in DEFAULT_RULES}


def guess_importance(title: str, column_names: Iterable[str] = ()) -> int:
    text = title or ""
    if any(keyword in text for keyword in HIGH_IMPORTANCE):
        return 3
    if any(keyword in text for keyword in MEDIUM_IMPORTANCE):
        return 2
    if any("临时" in str(column) for column in column_names or ()):
        return 1
    return 0


def guess_event_type(title: str) -> str:
    text = title or ""
    mapping = (
        ("earnings", ("业绩预告", "业绩快报", "年报", "半年报", "季报", "一季报", "三季报")),
        ("dividend", ("分红", "派息", "除权", "除息", "送转", "股权登记")),
        ("suspension", ("停牌", "复牌")),
        ("repurchase", ("回购",)),
        ("financing", ("增发", "配股", "定向增发", "非公开", "发行")),
        ("insider", ("减持", "增持", "股东", "董监高", "持股变动")),
        ("regulatory", ("诉讼", "仲裁", "立案", "处罚", "监管", "问询函")),
        ("restructuring", ("重组", "并购", "收购", "出售资产", "重大资产")),
    )
    for event_type, keywords in mapping:
        if any(keyword in text for keyword in keywords):
            return event_type
    return "notice"


def is_routine(title: str) -> bool:
    return any(keyword in (title or "") for keyword in ROUTINE_KEYWORDS)


GOVERNANCE_DOC_KEYWORDS = ("制度", "工作细则", "议事规则", "投资者关系活动记录")
GOVERNANCE_EXEMPT_KEYWORDS = ("重组", "要约", "停牌", "复牌", "退市")


def is_governance_doc(title: str) -> bool:
    """内部制度/投资者关系记录等公司治理文件，标题常含“重大”但属于例行披露。"""
    text = title or ""
    return (
        any(keyword in text for keyword in GOVERNANCE_DOC_KEYWORDS)
        and not any(keyword in text for keyword in GOVERNANCE_EXEMPT_KEYWORDS)
    )


def classify(title: str, importance: int = 0, column_names: Iterable[str] = ()) -> tuple[list[str], int, bool]:
    """返回 (categories, importance, suppressed)。"""
    if is_governance_doc(title):
        return ["routine"], min(max(0, int(importance or 0)), 1), True
    matched = [rule for rule in DEFAULT_RULES if rule.match(title)]
    categories = [rule.key for rule in matched]
    level = max([importance, *[rule.importance for rule in matched]])
    actionable = [rule for rule in matched if not rule.suppress]
    if matched and not actionable:
        return categories, level, True
    if not matched and is_routine(title):
        categories = ["routine"]
        return categories, level, level <= 1
    return categories, level, False
