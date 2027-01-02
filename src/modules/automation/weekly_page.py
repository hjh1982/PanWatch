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
CCY_SYMBOL = {"HKD": "HK$", "USD": "$"}
CCY_UNIT = {"HKD": "港币", "USD": "美元"}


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


def _fmt_signed_money(value: Any) -> str:
    try:
        return f"{float(value):+,.2f}"
    except (TypeError, ValueError):
        return NO_DATA


def _fmt_price(value: Any) -> str:
    try:
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return NO_DATA


def _fmt_price_cur(value: Any, currency: Any = "CNY") -> str:
    text = _fmt_price(value)
    if text == NO_DATA:
        return text
    prefix = CCY_SYMBOL.get(str(currency or "CNY"), "")
    return f"{prefix}{text}"


def _fmt_quantity(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return NO_DATA
    if number.is_integer():
        return f"{int(number):,}"
    return f"{number:,.4f}".rstrip("0").rstrip(".")


def _fmt_signed_qty(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return NO_DATA
    if abs(number) < 1e-9:
        return "0股"
    label = "净买入" if number > 0 else "净卖出"
    return f"{label} {_fmt_quantity(abs(number))}股"


def _fmt_net_cash(value: Any, currency: Any = "CNY") -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return NO_DATA
    unit = CCY_UNIT.get(str(currency or "CNY"), "元")
    if number >= 0:
        return f"资金净回笼 {_fmt_money(number)} {unit}"
    return f"资金净投入 {_fmt_money(abs(number))} {unit}"


def _pct_class(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if number > 0:
        return "up"
    if number < 0:
        return "down"
    return ""


def _cls(*parts: Any) -> str:
    return " ".join(str(part) for part in parts if part)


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
    """一句话概括本周市场：领涨/领跌宽基、分化幅度，附本周领涨行业与成交额。"""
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

    leading_names = _industry_names(data.get("leading_industries") or [])
    if leading_names:
        parts.append(f"本周领涨行业：{leading_names}")
    turnover = data.get("turnover_yi")
    if turnover is not None:
        try:
            turnover_day = str(data.get("turnover_as_of") or "")
            if turnover_day and turnover_day != str(data.get("week_end") or ""):
                parts.append(f"两市成交额约 {float(turnover):,.0f} 亿元（{turnover_day}）")
            else:
                parts.append(f"{_weekday_label(data.get('week_end'))}两市成交额约 {float(turnover):,.0f} 亿元")
        except (TypeError, ValueError):
            pass
    return "；".join(parts) if parts else "本周市场数据暂无"


def push_summary(data: dict, title: str = "") -> str:
    """Bark 推送正文：核心结论摘要（链接通过 Bark url 参数点击打开）。"""
    data = data or {}
    lines: list[str] = []
    subtitle = str(data.get("subtitle") or "").strip()
    if subtitle:
        lines.append(subtitle)
    else:
        summary = market_summary(data)
        if summary and summary != "本周市场数据暂无":
            lines.append(summary)
    portfolio = data.get("portfolio") or {}
    metrics = portfolio.get("metrics") or {}
    if metrics.get("portfolio_return") is not None and metrics.get("benchmark_return") is not None:
        bench_label = str(metrics.get("benchmark_label") or "沪深300")
        p_ret = float(metrics["portfolio_return"])
        b_ret = float(metrics["benchmark_return"])
        excess_num = round(p_ret - b_ret, 2)
        lines.append(
            f"组合回溯 {_fmt_pct(p_ret)}，{bench_label} {_fmt_pct(b_ret)}，"
            f"超额 {_fmt_pct(excess_num)}"
        )
    summary_tx = data.get("transaction_summary") or {}
    if data.get("transactions") or summary_tx.get("buy_amount") or summary_tx.get("sell_amount"):
        buy = summary_tx.get("buy_amount") or 0.0
        sell = summary_tx.get("sell_amount") or 0.0
        net = summary_tx.get("net_cash_flow")
        net_val = sell - buy if net is None else float(net)
        unit = CCY_UNIT.get(str(summary_tx.get("currency") or "CNY"), "元")
        lines.append(
            f"本周买卖：买 {_fmt_money(buy)} / 卖 {_fmt_money(sell)} {unit}，"
            + ("净回笼 " if net_val >= 0 else "净投入 ")
            + f"{_fmt_money(abs(net_val))}"
        )
    stats = data.get("statistics") or {}
    for row in (stats.get("rows") or []) + (stats.get("low_rows") or []):
        if str(row.get("label") or "").startswith("生猪出场价"):
            change_label = row.get("change_label") or "周变化"
            lines.append(
                f"生猪出场价 {row.get('value_text')}（{change_label} {row.get('change_text')}）"
            )
            break
    if not lines:
        lines.append(title or "本周周报已生成")
    return "\n".join(lines)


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


def _metrics_excess(metrics: dict) -> Any:
    p_ret = metrics.get("portfolio_return")
    b_ret = metrics.get("benchmark_return")
    if p_ret is not None and b_ret is not None:
        return round(float(p_ret) - float(b_ret), 2)
    return metrics.get("excess_return")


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
            ("本周组合回溯收益", _fmt_pct(metrics.get("portfolio_return"))),
            (f"{metrics.get('benchmark_label') or '沪深300'} 同期", _fmt_pct(metrics.get("benchmark_return"))),
            ("超额收益", _fmt_pct(_metrics_excess(metrics))),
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


PORTFOLIO_NOTE = (
    "口径：组合收益为按当前持仓数量与当前可用现金静态回溯的总资产变化"
    "（非券商含出入金的资金加权 TWR），超额收益=组合回溯收益−基准收益；"
    "持仓成本为摊薄成本（含历史已实现盈亏，可能≤0），非逐笔摊平买入成本。"
)


def _transaction_summary_text(summary: dict) -> str:
    currency = str(summary.get("currency") or "CNY")
    unit = CCY_UNIT.get(currency, "元")
    buy = summary.get("buy_amount") or 0.0
    sell = summary.get("sell_amount") or 0.0
    net = summary.get("net_cash_flow")
    net_val = sell - buy if net is None else net
    text = (
        f"买入金额 {_fmt_money(buy)} {unit}、"
        f"卖出金额 {_fmt_money(sell)} {unit}、"
        f"{_fmt_net_cash(net_val, currency)}、"
        f"手续费 {_fmt_money(summary.get('fee'))} {unit}"
    )
    if summary.get("mixed_currency"):
        text += "（含多币种流水，汇总仅计人民币部分）"
    return text


def _t_trade_text(summary: dict) -> str:
    groups = int(summary.get("t_trade_groups") or 0)
    if groups > 0:
        return f"识别到 {groups} 组（同账户同标的同日买卖，仅作标记不代表精确配对盈亏）"
    return "未识别到做T"


def _event_line(event: dict) -> str:
    name = str(event.get("name") or "")
    symbol = str(event.get("symbol") or "")
    target = f"{name}（{symbol}）" if name and symbol else (name or symbol or "全市场")
    title = str(event.get("title") or "")
    detail = str(event.get("detail") or "")
    suffix = f"：{title}" + (f"（{detail}）" if detail else "") if title else (f"：{detail}" if detail else "")
    return f"{event.get('date', '')} {target}{suffix}"


def _pnl_cell_text(item: dict) -> tuple[str, str]:
    """返回（浮盈展示文本, 数值符号 class）。"""
    if item.get("pnl_pct") is not None:
        return _fmt_pct(item.get("pnl_pct")), _pct_class(item.get("pnl_pct"))
    cost = item.get("cost_price")
    pnl_amt = item.get("pnl_amount_cny")
    if pnl_amt is not None and (cost is None or float(cost) <= 0):
        return f"浮盈金额 {_fmt_signed_money(pnl_amt)} 元", _pct_class(pnl_amt)
    return NO_DATA, ""


def _holding_line(item: dict) -> str:
    name = str(item.get("name") or item.get("symbol") or "")
    symbol = str(item.get("symbol") or "")
    currency = item.get("currency") or "CNY"
    current = _fmt_price_cur(item.get("current_price"), currency)
    cost = _fmt_price_cur(item.get("cost_price"), currency)
    pnl_text, _ = _pnl_cell_text(item)
    return f"{name}（{symbol}）：现价 {current} / 摊薄成本 {cost} / 浮盈 {pnl_text}"


def _by_symbol_list(data: dict) -> list[dict]:
    existing = data.get("transactions_by_symbol")
    if existing:
        return list(existing)
    agg: dict[tuple[str, str, str], dict] = {}
    for row in data.get("transactions") or []:
        market = str(row.get("market") or "CN")
        key = (market, str(row.get("symbol") or ""), str(row.get("currency") or "CNY"))
        item = agg.setdefault(key, {
            "symbol": str(row.get("symbol") or ""),
            "name": str(row.get("name") or ""),
            "market": market,
            "currency": str(row.get("currency") or "CNY"),
            "buy_qty": 0.0, "buy_amount": 0.0,
            "sell_qty": 0.0, "sell_amount": 0.0,
        })
        if row.get("side") == "buy":
            item["buy_qty"] += float(row.get("quantity") or 0)
            item["buy_amount"] += float(row.get("amount") or 0)
        else:
            item["sell_qty"] += float(row.get("quantity") or 0)
            item["sell_amount"] += float(row.get("amount") or 0)
    out: list[dict] = []
    for item in agg.values():
        bq, sq = item["buy_qty"], item["sell_qty"]
        ba, sa = item["buy_amount"], item["sell_amount"]
        out.append({
            **item,
            "buy_amount": round(ba, 2),
            "sell_amount": round(sa, 2),
            "buy_avg": round(ba / bq, 2) if bq else None,
            "sell_avg": round(sa / sq, 2) if sq else None,
            "net_qty": bq - sq,
            "net_cash": round(sa - ba, 2),
            "both_sides": bq > 0 and sq > 0,
        })
    out.sort(key=lambda item: abs(item["net_cash"]), reverse=True)
    return out


def _traded_watch_list(data: dict) -> list[dict]:
    if data.get("traded_watch"):
        return list(data["traded_watch"])
    quotes = {
        f"{item.get('market') or 'CN'}:{item.get('symbol')}": item
        for item in (data.get("holdings_top") or [])
    }
    out = []
    for item in _by_symbol_list(data):
        merged = dict(item)
        quote = quotes.get(f"{item.get('market') or 'CN'}:{item.get('symbol')}") or {}
        merged["current_price"] = item.get("current_price", quote.get("current_price"))
        out.append(merged)
    return out


def _watch_track_text(item: dict) -> str:
    ccy = item.get("currency") or "CNY"
    parts: list[str] = [_fmt_signed_qty(item.get("net_qty"))]
    net_cash = item.get("net_cash")
    if net_cash is not None and abs(float(net_cash)) > 0:
        unit = CCY_UNIT.get(str(ccy), "元")
        parts.append(f"净回笼 {_fmt_money(net_cash)} {unit}" if float(net_cash) > 0 else f"净投入 {_fmt_money(abs(float(net_cash)))} {unit}")
    detail = "，".join(parts)
    if item.get("both_sides") and item.get("buy_avg") is not None and item.get("sell_avg") is not None:
        detail += f"（买均价 {_fmt_price(item['buy_avg'])} / 卖均价 {_fmt_price(item['sell_avg'])}）"
    cur = _fmt_price_cur(item.get("current_price"), ccy)
    detail += f"；现价 {cur}" if cur != NO_DATA else f"；现价 {NO_DATA}"
    return detail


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
    if turnover is not None:
        turnover_line = f"· 两市成交额：{float(turnover):,.0f} 亿元"
        t_day = str(data.get("turnover_as_of") or "")
        if t_day and t_day != str(data.get("week_end") or ""):
            turnover_line += f"（数据日期 {t_day}）"
        lines.append(turnover_line)
    else:
        lines.append(f"· 两市成交额：{NO_DATA}")
    leading = _industry_values(data.get("leading_industries") or [])
    lagging = _industry_values(data.get("lagging_industries") or [])
    lines.append(f"· 领涨行业：{leading or NO_DATA}")
    if not lagging and leading and data.get("industry_basis"):
        lines.append("· 领跌行业：本周统计行业全部上涨，无下跌行业")
    else:
        lines.append(f"· 领跌行业：{lagging or NO_DATA}")

    lines.extend(["", "**二、账户 / 持仓表现**"])
    for label, value in _portfolio_rows(data):
        lines.append(f"· {label}：{value}")
    holdings = data.get("holdings_top") or []
    if holdings:
        for item in holdings:
            lines.append(f"· 持仓：{_holding_line(item)}")
    else:
        lines.append(f"· 当前持仓概览：{NO_DATA}")
    lines.append(f"· 口径：{PORTFOLIO_NOTE}")

    lines.extend(["", "**三、本周操作回顾**"])
    txns = data.get("transactions") or []
    txn_summary = data.get("transaction_summary") or {}
    if not txns:
        lines.append("· 流水：本周无买卖记录")
        lines.append(f"· 做T：{_t_trade_text(txn_summary)}")
    else:
        lines.append(f"· 汇总：{_transaction_summary_text(txn_summary)}")
        lines.append(f"· 做T：{_t_trade_text(txn_summary)}")
        for item in _by_symbol_list(data):
            lines.append(f"· 分标的：{_watch_track_text(item)}（{item['name']} {item['symbol']}）")
        for txn in txns:
            side = txn.get("side_label") or ("买入" if txn.get("side") == "buy" else "卖出")
            detail = (
                f"{txn.get('traded_at', '')} {txn.get('account', '')} {side} "
                f"{txn.get('symbol', '')} {txn.get('name', '')} "
                f"{_fmt_quantity(txn.get('quantity'))}股 @{_fmt_price_cur(txn.get('price'), txn.get('currency'))} "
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
    stat_summary = statistics_weekly.summary_text(statistics)
    if stat_summary:
        lines.append(f"· 数据小结：{stat_summary}")
    lines.append(f"· ETF 份额周变化（跟踪分组口径）：{statistics_weekly.flow_summary(statistics)}")
    stat_lines = statistics_weekly.indicator_lines(statistics, "rows")
    if stat_lines:
        lines.extend(stat_lines)
    else:
        lines.append(f"· 行业与资金周度指标：{NO_DATA}")
    low_lines = statistics_weekly.indicator_lines(statistics, "low_rows")
    if low_lines:
        lines.append("· 月度/季度及本周无更新指标（较上期）：")
        lines.extend(low_lines)
    if statistics.get("missing"):
        lines.append(f"· 本次缺失：{'、'.join(statistics.get('missing') or [])}")
    lines.append(
        "· 口径：周变化取本周区间内最后一点与上周末前最后一点比较（周均指标与前一周均值比）；"
        "月度/季度指标及本周无更新的滞后指标单列，按较上期比较并标注真实数据日期。"
    )

    lines.extend(["", "**五、下周关注**"])
    next_days = data.get("next_week_trading_days") or []
    lines.append(f"· 下周交易日：{'、'.join(next_days) if next_days else NO_DATA}")
    events = data.get("next_week_events") or []
    if events:
        for event in events:
            lines.append(f"· 事件：{_event_line(event)}")
    elif data.get("next_week_events_error"):
        lines.append(f"· 持仓事件：{NO_DATA}（下周事件获取失败，非确认无事件）")
    else:
        lines.append("· 持仓事件：下周暂无已知的持仓分红、解禁或财报事件")
    watch = _traded_watch_list(data)
    if watch:
        for item in watch:
            lines.append(f"· 操作跟踪：{item.get('name')}（{item.get('symbol')}）{_watch_track_text(item)}")
    else:
        lines.append("· 操作跟踪：本周无买卖操作")

    as_of = data.get("as_of") or NO_DATA
    lines.extend([
        "",
        "**六、风险提示**",
        f"· 免责声明：{DISCLAIMER}",
        f"· 口径说明：数据截至 {as_of}；组合收益为静态回溯估算，持仓成本为摊薄成本；交易流水时间按北京时间显示，金额为成交原币。",
        "· 数据来源：公开行情与账户记录，缺失项标注暂无数据。",
    ])
    return "\n".join(lines)


def _cell(text: Any, **extra: Any) -> dict[str, Any]:
    cell: dict[str, Any] = {"text": NO_DATA if text is None else str(text)}
    cell.update({key: value for key, value in extra.items() if value})
    return cell


def _stat_table_rows(rows: list[dict]) -> list[list[dict[str, Any]]]:
    out: list[list[dict[str, Any]]] = []
    for row in rows or []:
        delta = row.get("delta")
        out.append([
            _cell(row.get("label")),
            _cell(row.get("value_text"), **{"class": "num"}),
            _cell(row.get("change_text") or "—", **{"class": _cls("num", _pct_class(delta))}),
            _cell(row.get("as_of"), **{"class": "when"}),
        ])
    return out


def build_weekly_sections(data: dict) -> list[dict[str, Any]]:
    """结构化六段式分区，供公开报告页渲染。"""
    trading_days = data.get("trading_days") or []
    market_rows: list[list[dict[str, Any]]] = []
    if trading_days:
        market_rows.append([
            _cell("交易日"),
            _cell(f"{trading_days[0]} ~ {trading_days[-1]}", **{"class": "when"}),
            _cell(f"{len(trading_days)} 个交易日"),
        ])
    for idx in data.get("indices") or []:
        pct = idx.get("weekly_pct")
        market_rows.append([
            _cell(idx.get("name") or idx.get("code")),
            _cell(_fmt_pct(pct), **{"class": _cls("num", _pct_class(pct))}),
            _cell(f"收盘 {_fmt_price(idx.get('close'))}" if idx.get("close") is not None else "", **{"class": "num"}),
        ])
    turnover = data.get("turnover_yi")
    t_day = str(data.get("turnover_as_of") or "")
    t_note = _weekday_label(data.get("week_end")) if turnover is not None else ""
    if t_day and t_day != str(data.get("week_end") or ""):
        t_note = f"数据日期 {t_day}"
    market_rows.append([
        _cell("两市成交额"),
        _cell(f"{float(turnover):,.0f} 亿元" if turnover is not None else NO_DATA, **{"class": "num"}),
        _cell(t_note),
    ])
    leading = data.get("leading_industries") or []
    lagging = data.get("lagging_industries") or []
    market_rows.append([
        _cell("领涨行业"),
        _cell(_industry_names(leading) or NO_DATA),
        _cell(_industry_values(leading, limit=3) or ""),
    ])
    lagging_text = _industry_values(lagging, limit=3)
    if not lagging and leading and data.get("industry_basis"):
        lagging_names = "全部上涨"
        lagging_text = "统计行业本周无下跌"
    else:
        lagging_names = _industry_names(lagging) or NO_DATA
    market_rows.append([
        _cell("领跌行业"),
        _cell(lagging_names),
        _cell(lagging_text),
    ])
    sec1_paragraphs = [f"行业口径：{data['industry_basis']}（区间周涨跌幅）"] if data.get("industry_basis") else []
    sections: list[dict[str, Any]] = [{
        "heading": "一、本周市场一句话",
        "table": {"class": "plain", "headers": ["项目", "数值", "说明"], "rows": market_rows},
        "paragraphs": sec1_paragraphs,
    }]

    metric_labels = {
        "本周组合回溯收益",
        f"{((data.get('portfolio') or {}).get('metrics') or {}).get('benchmark_label') or '沪深300'} 同期",
        "超额收益",
    }
    portfolio_rows: list[list[dict[str, Any]]] = []
    for label, value in _portfolio_rows(data):
        value_cls = ""
        if label in metric_labels and value.startswith(("+", "-")):
            value_cls = _cls("num", _pct_class(value))
        portfolio_rows.append([_cell(label), _cell(value, **{"class": value_cls})])
    portfolio_section: dict[str, Any] = {
        "heading": "二、账户 / 持仓表现",
        "table": {"class": "plain", "headers": ["项目", "数值/内容"], "rows": portfolio_rows},
        "paragraphs": [PORTFOLIO_NOTE],
    }
    metrics = (data.get("portfolio") or {}).get("metrics") or {}
    curve = metrics.get("curve")
    if curve and len(curve) >= 2:
        portfolio_section["curve"] = curve
    holdings = data.get("holdings_top") or []
    if holdings:
        hold_rows: list[list[dict[str, Any]]] = []
        for item in holdings:
            ccy = item.get("currency") or "CNY"
            pnl_text, pnl_cls = _pnl_cell_text(item)
            hold_rows.append([
                _cell(f"{item.get('name') or ''}（{item.get('symbol') or ''}）"),
                _cell(_fmt_price_cur(item.get("current_price"), ccy), **{"class": "num"}),
                _cell(_fmt_price_cur(item.get("cost_price"), ccy), **{"class": "num"}),
                _cell(pnl_text, **{"class": _cls("num", pnl_cls)}),
            ])
        has_foreign = any((item.get("currency") or "CNY") != "CNY" for item in holdings)
        sub = "当前主要持仓（按人民币市值前 10" + ("；HK$ 为港币原币，其余人民币元" if has_foreign else "") + "）"
        portfolio_section["tables"] = [{
            "subheading": sub,
            "table": {
                "class": "plain dense",
                "headers": ["标的", "现价", "摊薄成本", "浮盈"],
                "rows": hold_rows,
            },
        }]
    sections.append(portfolio_section)

    txns = data.get("transactions") or []
    txn_summary = data.get("transaction_summary") or {}
    txn_paragraphs_before = [
        f"汇总：{_transaction_summary_text(txn_summary)}" if txns else "本周无买卖记录",
        f"做T：{_t_trade_text(txn_summary)}",
    ]
    txn_section: dict[str, Any] = {
        "heading": "三、本周操作回顾",
        "paragraphs_before": txn_paragraphs_before,
    }
    txn_notes: list[str] = []
    if txns:
        accounts_seen = sorted({str(t.get("account") or "") for t in txns if t.get("account")})
        if accounts_seen:
            txn_notes.append("涉及账户：" + "、".join(accounts_seen) + "；单笔金额不含手续费，手续费合计见上方汇总。")
        txn_rows = []
        for txn in txns:
            side = txn.get("side_label") or ("买入" if txn.get("side") == "buy" else "卖出")
            side_cls = "up" if txn.get("side") == "buy" else "down"
            note = str(txn.get("note") or "").strip()
            if note:
                txn_notes.append(f"备注 {str(txn.get('traded_at') or '')[:16]} {txn.get('name', '')}：{note}")
            raw_time = str(txn.get("traded_at") or "")
            short_time = raw_time[5:16] if len(raw_time) >= 16 else raw_time
            txn_rows.append([
                _cell(short_time, **{"class": "when"}),
                _cell(f"{txn.get('name', '')}（{txn.get('symbol', '')}）"),
                _cell(side, **{"class": side_cls}, badge="做T" if txn.get("t_trade") else ""),
                _cell(_fmt_quantity(txn.get("quantity")), **{"class": "num"}),
                _cell(_fmt_price_cur(txn.get("price"), txn.get("currency")), **{"class": "num"}),
                _cell(_fmt_money(txn.get("amount")), **{"class": "num"}),
            ])
        txn_section["table"] = {
            "class": "plain dense",
            "headers": ["时间", "标的", "方向", "数量", "价格", "金额"],
            "rows": txn_rows,
        }
        by_symbol_rows = []
        for item in _by_symbol_list(data):
            unit = CCY_UNIT.get(str(item.get("currency") or "CNY"), "元")
            bcell = f"{_fmt_quantity(item.get('buy_qty'))}股 / {_fmt_money(item.get('buy_amount'))}" if item.get("buy_qty") else "—"
            scell = f"{_fmt_quantity(item.get('sell_qty'))}股 / {_fmt_money(item.get('sell_amount'))}" if item.get("sell_qty") else "—"
            ncell = f"{_fmt_quantity(abs(float(item.get('net_qty') or 0)))}股"
            raw_net_qty = float(item.get("net_qty") or 0)
            if raw_net_qty > 0:
                ncell = "+" + ncell
            elif raw_net_qty < 0:
                ncell = "-" + ncell
            cash_val = float(item.get("net_cash") or 0)
            net_cash_text = (f"+{_fmt_money(cash_val)}" if cash_val >= 0 else _fmt_money(cash_val))
            by_symbol_rows.append([
                _cell(f"{item.get('name', '')}（{item.get('symbol', '')}）"),
                _cell(bcell, **{"class": "num"}),
                _cell(scell, **{"class": "num"}),
                _cell(ncell, **{"class": "num"}),
                _cell(net_cash_text + f" {unit}", **{"class": "num"}),
            ])
        txn_section["tables"] = [{
            "subheading": "分标的买卖汇总（净回笼=卖出金额−买入金额，原币口径）",
            "table": {
                "class": "plain dense",
                "headers": ["标的", "买入量/金额", "卖出量/金额", "净股数", "净回笼"],
                "rows": by_symbol_rows,
            },
        }]
    txn_section["paragraphs"] = txn_notes
    sections.append(txn_section)

    statistics = data.get("statistics") or {}
    stat_paragraphs = []
    if statistics.get("missing"):
        stat_paragraphs.append(f"本次缺失：{'、'.join(statistics.get('missing') or [])}")
    stat_paragraphs.append(
        "口径：周变化取本周区间内最后一点与上周末前最后一点比较（周均指标与前一周均值比）；"
        "月度/季度指标及本周无更新的滞后指标列入「较上期」表，标注真实数据日期，不作为周度信号。"
    )
    stat_section: dict[str, Any] = {
        "heading": "四、统计数据周度回顾",
        "paragraphs_before": [
            f"ETF 份额周变化（跟踪分组口径）：{statistics_weekly.flow_summary(statistics)}"
        ],
        "paragraphs": stat_paragraphs,
    }
    main_stat_rows = statistics.get("rows") or []
    if main_stat_rows:
        stat_section["table"] = {
            "class": "plain",
            "headers": ["指标", "最新值", "周变化", "数据日期"],
            "rows": _stat_table_rows(main_stat_rows),
        }
    else:
        stat_section["table"] = {
            "class": "plain",
            "headers": ["指标", "最新值", "周变化", "数据日期"],
            "rows": [[_cell("行业与资金周度指标"), _cell(NO_DATA), _cell("—"), _cell("—")]],
        }
    stat_summary = statistics_weekly.summary_text(statistics)
    if stat_summary:
        stat_section["summary_box"] = stat_summary
    low_rows = statistics.get("low_rows") or []
    if low_rows:
        stat_section["tables"] = [{
            "subheading": "月度 / 季度与本周无更新指标（较上期变化）",
            "table": {
                "class": "plain",
                "headers": ["指标", "最新值", "较上期", "数据期"],
                "rows": _stat_table_rows(low_rows),
            },
        }]
    sections.append(stat_section)

    next_days = data.get("next_week_trading_days") or []
    events = data.get("next_week_events") or []
    next_day_text = "、".join(next_days) if next_days else NO_DATA
    if next_days:
        next_day_text += f"（共 {len(next_days)} 个交易日）"
    watch_rows: list[list[dict[str, Any]]] = []
    if events:
        for event in events:
            name = str(event.get("name") or "")
            symbol = str(event.get("symbol") or "")
            target = f"{name}（{symbol}）" if name and symbol else (name or symbol or "全市场")
            title = str(event.get("title") or "")
            detail = str(event.get("detail") or "")
            body = f"{target}：{title}" + (f"（{detail}）" if detail else "") if title else (f"{target}：{detail}" if detail else target)
            watch_rows.append([
                _cell("事件"),
                _cell(event.get("date"), **{"class": "when"}),
                _cell(body or NO_DATA),
            ])
    elif data.get("next_week_events_error"):
        watch_rows.append([_cell("事件"), _cell("—"), _cell("下周事件获取失败，非确认无事件，请稍后在持仓事件日历查看")])
    else:
        watch_rows.append([_cell("事件"), _cell("—"), _cell("下周暂无已知的持仓分红、解禁或财报事件")])

    watch_items = _traded_watch_list(data)
    if watch_items:
        for item in watch_items:
            watch_rows.append([
                _cell("操作跟踪"),
                _cell(f"{item.get('name') or ''}（{item.get('symbol') or ''}）"),
                _cell(_watch_track_text(item)),
            ])
    else:
        watch_rows.append([_cell("操作跟踪"), _cell("—"), _cell("本周无买卖操作")])

    sections.append({
        "heading": "五、下周关注",
        "paragraphs_before": [f"下周 A 股交易日：{next_day_text}"],
        "table": {"class": "plain", "headers": ["类型", "日期 / 标的", "内容"], "rows": watch_rows},
    })

    as_of = data.get("as_of") or NO_DATA
    sections.append({
        "heading": "六、风险提示",
        "paragraphs": [
            DISCLAIMER,
            f"口径说明：数据截至 {as_of}；组合收益为期末持仓静态回溯估算（非资金加权 TWR），持仓成本为摊薄成本；交易流水时间按北京时间显示，金额为成交原币。",
            "数据来源：公开指数与行业指数行情（腾讯/新浪兜底）、本机统计数据模块、账户持仓与交易记录；缺失项标注暂无数据。",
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
