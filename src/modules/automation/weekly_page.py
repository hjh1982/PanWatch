"""把每周周报数据渲染为文本与 PanWatch 公开报告页（纯数据拼装，不调用 AI）。"""

from __future__ import annotations

import datetime
from typing import Any

from src.modules.automation.morning_page import FOOTER
from src.modules.market import statistics_weekly
from src.platform.persistence.database import SessionLocal
from src.platform.reports import (
    create_report,
    public_base_url,
    render_report_document,
    report_url,
)

NO_DATA = "暂无数据"
DISCLAIMER = (
    "本报告由程序基于公开数据自动拼装，未做主观研判，仅供参考，不构成投资建议；"
    "市场有风险，投资需谨慎。"
)
WEEKDAY_LABELS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def _fmt_pct(value: Any, digits: int = 2) -> str:
    try:
        return f"{float(value):+.{digits}f}%"
    except (TypeError, ValueError):
        return NO_DATA


def _fmt_money(value: Any) -> str:
    try:
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return NO_DATA


def _fmt_price(value: Any) -> str:
    try:
        return f"{float(value):.2f}"
    except (TypeError, ValueError):
        return NO_DATA


def _fmt_quantity(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return NO_DATA
    if number.is_integer():
        return str(int(number))
    return f"{number:g}"


def _parse_date(value: Any) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _weekday_label(value: Any) -> str:
    parsed = _parse_date(value)
    return WEEKDAY_LABELS[parsed.weekday()] if parsed else "最新交易日"


def _industry_value(item: dict) -> str:
    name = str(item.get("name") or "").strip()
    if not name:
        return ""
    pct = item.get("pct")
    return f"{name} {pct:+.1f}%" if pct is not None else name


def _industry_names(items: list[dict], limit: int = 3) -> str:
    names = [str(item.get("name") or "").strip() for item in (items or [])[:limit]]
    return "、".join(name for name in names if name)


def _industry_values(items: list[dict], limit: int = 5) -> str:
    values = [_industry_value(item) for item in (items or [])[:limit]]
    return "、".join(value for value in values if value)


def market_summary(data: dict) -> str:
    """一句话概括本周市场：领涨/领跌宽基、分化幅度，附最新交易日行业与成交额。"""
    indices = [
        idx for idx in (data.get("indices") or [])
        if idx.get("weekly_pct") is not None
    ]
    parts: list[str] = []
    if len(indices) >= 2:
        best = max(indices, key=lambda item: float(item["weekly_pct"]))
        worst = min(indices, key=lambda item: float(item["weekly_pct"]))
        spread = float(best["weekly_pct"]) - float(worst["weekly_pct"])
        parts.append(
            f"本周{best['name']}最强 {float(best['weekly_pct']):+.1f}%、"
            f"{worst['name']}最弱 {float(worst['weekly_pct']):+.1f}%，"
            f"分化 {spread:.1f} 个百分点"
        )
    elif len(indices) == 1:
        item = indices[0]
        parts.append(f"本周{item['name']} {float(item['weekly_pct']):+.1f}%")

    day_label = _weekday_label(data.get("week_end"))
    leading_names = _industry_names(data.get("leading_industries") or [])
    if leading_names:
        parts.append(f"{day_label}领涨行业：{leading_names}")
    turnover = data.get("turnover_yi")
    if turnover is not None:
        try:
            parts.append(f"{day_label}两市成交额约 {float(turnover):,.0f} 亿元")
        except (TypeError, ValueError):
            pass
    return "；".join(parts) if parts else "本周市场数据暂无"


def weekly_title(data: dict) -> str:
    start = _parse_date(data.get("week_start"))
    end = _parse_date(data.get("week_end") or data.get("as_of"))
    if not start or not end:
        return "【每周周报】"
    return (
        f"【每周周报】{end.month}月{end.day}日"
        f"（{start.month}.{start.day}–{end.month}.{end.day}）"
    )


def weekly_report_title(title: str, as_of: str = "") -> str:
    base = (title or "").strip()
    if base.startswith("【") and "】" in base:
        name, rest = base[1:].split("】", 1)
        base = f"{name} {rest.strip()}".strip()
    if not base:
        base = f"每周周报 {as_of}".strip()
    return base


def _attribution_groups(data: dict) -> tuple[list[dict], list[dict]]:
    attribution = (data.get("portfolio") or {}).get("attribution") or data.get("attribution") or []
    top = sorted(
        [item for item in attribution if float(item.get("contribution_pct") or 0) > 0],
        key=lambda item: float(item.get("contribution_pct") or 0),
        reverse=True,
    )[:3]
    bottom = sorted(
        [item for item in attribution if float(item.get("contribution_pct") or 0) < 0],
        key=lambda item: float(item.get("contribution_pct") or 0),
    )[:3]
    return top, bottom


def _fmt_attribution(items: list[dict]) -> str:
    if not items:
        return NO_DATA
    return "、".join(
        f"{item.get('name') or item.get('symbol') or ''} "
        f"{float(item.get('contribution_pct') or 0):+.2f}%"
        f"（权重 {float(item.get('weight_pct') or 0):.1f}%，"
        f"涨跌 {float(item.get('return_pct') or 0):+.2f}%）"
        for item in items
    )


def _portfolio_rows(data: dict) -> list[tuple[str, str]]:
    portfolio = data.get("portfolio") or {}
    metrics = portfolio.get("metrics") or {}
    has_accounts = bool(portfolio.get("has_accounts"))
    has_holdings = bool(portfolio.get("has_holdings"))
    if not has_accounts:
        return [("账户/持仓", NO_DATA)]
    rows = [
        ("总资产（含现金）", f"{_fmt_money(portfolio.get('total_assets'))} 元"),
        ("可用资金", f"{_fmt_money(portfolio.get('available_funds'))} 元"),
        ("持仓市值", f"{_fmt_money(portfolio.get('total_market_value'))} 元"),
    ]
    if has_holdings and metrics:
        rows.extend([
            ("本周收益（含现金总资产 TWR）", _fmt_pct(metrics.get("portfolio_return"))),
            (f"{metrics.get('benchmark_label') or '沪深300'} 同期", _fmt_pct(metrics.get("benchmark_return"))),
            ("超额收益", _fmt_pct(metrics.get("excess_return"))),
        ])
    else:
        rows.append(("组合表现", NO_DATA))
    top, bottom = _attribution_groups(data)
    rows.append(("贡献前三", _fmt_attribution(top)))
    rows.append(("拖累前三", _fmt_attribution(bottom)))
    excluded = metrics.get("excluded") or []
    if excluded:
        rows.append(("被剔除持仓（数据不足）", "、".join(str(s) for s in excluded)))
    return rows


def _transaction_summary_text(summary: dict) -> str:
    return (
        f"买入金额 {_fmt_money(summary.get('buy_amount'))} 元、"
        f"卖出金额 {_fmt_money(summary.get('sell_amount'))} 元、"
        f"已实现盈亏 {_fmt_money(summary.get('realized_pnl'))} 元、"
        f"手续费 {_fmt_money(summary.get('fee'))} 元"
    )


def _t_trade_text(summary: dict) -> str:
    groups = int(summary.get("t_trade_groups") or 0)
    if groups > 0:
        return f"识别到 {groups} 组（同账户同标的同日买卖）"
    return "未识别到做T"


def _event_line(event: dict) -> str:
    name = str(event.get("name") or "")
    symbol = str(event.get("symbol") or "")
    target = f"{name}（{symbol}）" if name and symbol else (name or symbol or "全市场")
    title = str(event.get("title") or "")
    detail = str(event.get("detail") or "")
    suffix = f"：{title}" + (f"（{detail}）" if detail else "") if title else (f"：{detail}" if detail else "")
    return f"{event.get('date', '')} {target}{suffix}"


def _holding_line(item: dict) -> str:
    name = str(item.get("name") or item.get("symbol") or "")
    symbol = str(item.get("symbol") or "")
    current = _fmt_price(item.get("current_price"))
    cost = _fmt_price(item.get("cost_price"))
    pnl = _fmt_pct(item.get("pnl_pct"))
    return f"{name}（{symbol}）：现价 {current} / 成本 {cost} / 浮盈 {pnl}"


def render_weekly_text(data: dict) -> str:
    """生成固定六段式文本周报，分区标题与「· 主题：内容」兼容 morning_page.brief_sections。"""
    summary = market_summary(data)
    trading_days = data.get("trading_days") or []
    lines: list[str] = ["**一、本周市场一句话**", f"· 一句话：{summary}"]
    if trading_days:
        lines.append(
            f"· 交易日：{trading_days[0]} 至 {trading_days[-1]}（{len(trading_days)} 个交易日）"
        )
    else:
        lines.append(f"· 交易日：{NO_DATA}")
    for idx in data.get("indices") or []:
        lines.append(f"· {idx.get('name') or idx.get('code')}：{_fmt_pct(idx.get('weekly_pct'))}")
    turnover = data.get("turnover_yi")
    lines.append(
        f"· 两市成交额：{float(turnover):,.0f} 亿元" if turnover is not None else f"· 两市成交额：{NO_DATA}"
    )
    leading = _industry_values(data.get("leading_industries") or [])
    lagging = _industry_values(data.get("lagging_industries") or [])
    lines.append(f"· 领涨行业：{leading or NO_DATA}")
    lines.append(f"· 领跌行业：{lagging or NO_DATA}")

    lines.extend(["", "**二、账户 / 持仓表现**"])
    for label, value in _portfolio_rows(data):
        lines.append(f"· {label}：{value}")
    lines.append("· 口径：含现金总资产 TWR，按当前持仓数量回溯")

    lines.extend(["", "**三、本周操作回顾**"])
    txns = data.get("transactions") or []
    txn_summary = data.get("transaction_summary") or {}
    if not txns:
        lines.append("· 流水：本周无买卖记录")
        lines.append(f"· 做T：{_t_trade_text(txn_summary)}")
    else:
        lines.append(f"· 汇总：{_transaction_summary_text(txn_summary)}")
        lines.append(f"· 做T：{_t_trade_text(txn_summary)}")
        for txn in txns:
            side = txn.get("side_label") or ("买入" if txn.get("side") == "buy" else "卖出")
            detail = (
                f"{txn.get('traded_at', '')} {txn.get('account', '')} {side} "
                f"{txn.get('symbol', '')} {txn.get('name', '')} "
                f"{_fmt_quantity(txn.get('quantity'))}股 @{_fmt_price(txn.get('price'))} "
                f"金额 {_fmt_money(txn.get('amount'))} 手续费 {_fmt_money(txn.get('fee'))}"
            )
            if txn.get("t_trade"):
                detail += "【做T】"
            note = str(txn.get("note") or "").strip()
            if note:
                detail += f" 备注：{note}"
            lines.append(f"· 操作：{detail}")

    lines.extend(["", "**四、统计数据周度回顾**"])
    statistics = data.get("statistics") or {}
    lines.append(f"· ETF 份额周变化：{statistics_weekly.flow_summary(statistics)}")
    stat_lines = statistics_weekly.indicator_lines(statistics)
    if stat_lines:
        lines.extend(stat_lines)
    else:
        lines.append(f"· 行业与资金指标：{NO_DATA}")
    if statistics.get("missing"):
        lines.append(f"· 本次缺失：{'、'.join(statistics.get('missing') or [])}")
    lines.append(
        "· 口径：取本周最后交易日与上周最后交易日比较；"
        "月末/季末更新项按最新一期与上期比较。"
    )

    lines.extend(["", "**五、下周关注**"])
    next_days = data.get("next_week_trading_days") or []
    lines.append(f"· 下周交易日：{'、'.join(next_days) if next_days else NO_DATA}")
    events = data.get("next_week_events") or []
    if events:
        for event in events:
            lines.append(f"· 事件：{_event_line(event)}")
    else:
        lines.append(f"· 持仓事件：{NO_DATA}")
    holdings = data.get("holdings_top") or []
    if holdings:
        for item in holdings:
            lines.append(f"· 持仓：{_holding_line(item)}")
    else:
        lines.append(f"· 重点持仓价位：{NO_DATA}")

    as_of = data.get("as_of") or NO_DATA
    lines.extend([
        "",
        "**六、风险提示**",
        f"· 免责声明：{DISCLAIMER}",
        f"· 口径说明：数据截至 {as_of}；组合收益为含现金总资产 TWR，按当前持仓数量回溯。",
        "· 数据来源：公开行情与账户记录，缺失项标注暂无数据。",
    ])
    return "\n".join(lines)


def _cell(text: Any, **extra: Any) -> dict[str, Any]:
    cell: dict[str, Any] = {"text": NO_DATA if text is None else str(text)}
    cell.update({key: value for key, value in extra.items() if value})
    return cell


def build_weekly_sections(data: dict) -> list[dict[str, Any]]:
    """结构化六段式分区，供公开报告页渲染。"""
    summary = market_summary(data)
    trading_days = data.get("trading_days") or []
    market_rows: list[list[dict[str, Any]]] = [
        [_cell("一句话"), _cell(summary), _cell("")]
    ]
    if trading_days:
        market_rows.append([
            _cell("交易日"),
            _cell(f"{trading_days[0]} 至 {trading_days[-1]}"),
            _cell(f"{len(trading_days)} 个交易日"),
        ])
    for idx in data.get("indices") or []:
        market_rows.append([
            _cell(idx.get("name") or idx.get("code")),
            _cell(_fmt_pct(idx.get("weekly_pct"))),
            _cell(f"收盘 {_fmt_price(idx.get('close'))}" if idx.get("close") is not None else ""),
        ])
    turnover = data.get("turnover_yi")
    market_rows.append([
        _cell("两市成交额"),
        _cell(f"{float(turnover):,.0f} 亿元" if turnover is not None else NO_DATA),
        _cell(_weekday_label(data.get("week_end")) if turnover is not None else ""),
    ])
    leading = data.get("leading_industries") or []
    lagging = data.get("lagging_industries") or []
    market_rows.append([
        _cell("领涨行业"),
        _cell(_industry_names(leading) or NO_DATA),
        _cell(_industry_values(leading) or ""),
    ])
    market_rows.append([
        _cell("领跌行业"),
        _cell(_industry_names(lagging) or NO_DATA),
        _cell(_industry_values(lagging) or ""),
    ])
    sections: list[dict[str, Any]] = [{
        "heading": "一、本周市场一句话",
        "table": {"headers": ["项目", "数值", "说明"], "rows": market_rows},
    }]

    portfolio_rows = [
        [_cell(label), _cell(value)] for label, value in _portfolio_rows(data)
    ]
    sections.append({
        "heading": "二、账户 / 持仓表现",
        "table": {"headers": ["项目", "数值/内容"], "rows": portfolio_rows},
        "paragraphs": ["口径：含现金总资产 TWR，按当前持仓数量回溯。"],
    })

    txns = data.get("transactions") or []
    txn_summary = data.get("transaction_summary") or {}
    txn_paragraphs = [
        f"汇总：{_transaction_summary_text(txn_summary)}" if txns else "本周无买卖记录",
        f"做T：{_t_trade_text(txn_summary)}",
    ]
    txn_section: dict[str, Any] = {
        "heading": "三、本周操作回顾",
        "paragraphs": txn_paragraphs,
    }
    if txns:
        txn_rows = []
        for txn in txns:
            side = txn.get("side_label") or ("买入" if txn.get("side") == "buy" else "卖出")
            note = str(txn.get("note") or "").strip()
            badge = "做T" if txn.get("t_trade") and note else ""
            note_text = note or ("做T" if txn.get("t_trade") else "")
            txn_rows.append([
                _cell(txn.get("traded_at"), **{"class": "when"}),
                _cell(txn.get("account"), **{"class": "company"}),
                _cell(f"{txn.get('name', '')}（{txn.get('symbol', '')}）"),
                _cell(side),
                _cell(_fmt_quantity(txn.get("quantity"))),
                _cell(_fmt_price(txn.get("price"))),
                _cell(_fmt_money(txn.get("amount"))),
                _cell(_fmt_money(txn.get("fee"))),
                _cell(note_text, badge=badge),
            ])
        txn_section["table"] = {
            "headers": ["时间", "账户", "标的", "方向", "数量", "价格", "金额", "手续费", "备注"],
            "rows": txn_rows,
        }
    sections.append(txn_section)

    next_days = data.get("next_week_trading_days") or []
    events = data.get("next_week_events") or []
    holdings = data.get("holdings_top") or []
    statistics = data.get("statistics") or {}
    stat_paragraphs = [f"ETF 份额周变化：{statistics_weekly.flow_summary(statistics)}"]
    if statistics.get("missing"):
        stat_paragraphs.append(f"本次缺失：{'、'.join(statistics.get('missing') or [])}")
    stat_paragraphs.append(
        "口径：取本周最后交易日与上周最后交易日比较；月末/季末更新项按最新一期与上期比较。"
    )
    sections.append({
        "heading": "四、统计数据周度回顾",
        "table": {
            "headers": ["指标", "最新值", "周变化", "数据日期"],
            "rows": [
                [_cell(cell) for cell in row]
                for row in statistics_weekly.table_rows(statistics)
            ],
        },
        "paragraphs": stat_paragraphs,
    })

    watch_rows: list[list[dict[str, Any]]] = []
    if next_days:
        watch_rows.append([
            _cell("交易日"),
            _cell(f"{next_days[0]} 至 {next_days[-1]}"),
            _cell("A股"),
            _cell(f"共 {len(next_days)} 个交易日"),
        ])
    else:
        watch_rows.append([_cell("交易日"), _cell("—"), _cell("A股"), _cell(NO_DATA)])
    if events:
        for event in events:
            name = str(event.get("name") or "")
            symbol = str(event.get("symbol") or "")
            target = f"{name}（{symbol}）" if name and symbol else (name or symbol or "全市场")
            detail = " ".join(
                part for part in [str(event.get("title") or ""), str(event.get("detail") or "")] if part
            )
            watch_rows.append([
                _cell("事件"),
                _cell(event.get("date"), **{"class": "when"}),
                _cell(target, **{"class": "company"}),
                _cell(detail or NO_DATA),
            ])
    else:
        watch_rows.append([_cell("事件"), _cell("—"), _cell("—"), _cell(NO_DATA)])
    if holdings:
        for item in holdings:
            watch_rows.append([
                _cell("持仓"),
                _cell(item.get("symbol"), **{"class": "when"}),
                _cell(item.get("name"), **{"class": "company"}),
                _cell(
                    f"现价 {_fmt_price(item.get('current_price'))} / "
                    f"成本 {_fmt_price(item.get('cost_price'))} / "
                    f"浮盈 {_fmt_pct(item.get('pnl_pct'))}"
                ),
            ])
    else:
        watch_rows.append([_cell("持仓"), _cell("—"), _cell("—"), _cell(NO_DATA)])
    sections.append({
        "heading": "五、下周关注",
        "table": {"headers": ["类型", "日期/代码", "标的", "内容"], "rows": watch_rows},
    })

    as_of = data.get("as_of") or NO_DATA
    sections.append({
        "heading": "六、风险提示",
        "paragraphs": [
            DISCLAIMER,
            f"口径说明：数据截至 {as_of}；组合收益为含现金总资产 TWR，按当前持仓数量回溯。",
            "数据来源：公开行情与账户记录，缺失项标注暂无数据。",
        ],
    })
    return sections


def create_weekly_page(data: dict) -> str:
    """未配置公开地址时返回空串，由调用方回退纯文本推送。"""
    db = SessionLocal()
    try:
        base = public_base_url(db)
        if not base:
            return ""
        as_of = str(data.get("as_of") or datetime.date.today().isoformat())
        title = weekly_report_title(str(data.get("title") or ""), as_of=as_of)
        subtitle = str(data.get("subtitle") or market_summary(data))
        callout = [{"text": "每周周报速览", "class": "lead"}]
        if subtitle:
            callout.append({"text": subtitle})
        callout.append({
            "text": f"数据截至 {as_of} · 生成日期 {datetime.date.today().isoformat()}",
            "class": "muted",
        })
        html = render_report_document(
            kicker="PanWatch · 每周周报",
            title=title,
            callout=callout,
            sections=build_weekly_sections(data),
            footer=FOOTER,
            empty_text="本周周报正文为空。",
        )
        token = create_report(db, kind="weekly_report", title=title, html=html)
        db.commit()
        return report_url(token, base)
    finally:
        db.close()
