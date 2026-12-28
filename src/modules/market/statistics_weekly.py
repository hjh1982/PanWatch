"""统计数据周度回顾：为每周周报拼装「统计数据」章节。

复用 statistics_refresh.load_group_curve 的统一取数入口，按周比较：
- ETF 份额：分组（大盘 / 中小盘 / 成长 / 红利 / 有色）本周份额变化；
- 行业景气：煤炭、电解铝、水电、生猪的周度水平与周变化；
- 资金与运价：融资余额、股息率与 10Y 国债的利差、SCFI。

所有指标都取「本周最后一个交易日」与「上周最后一个交易日」两点比较；月度 /
季度指标（长协价、能繁母猪存栏）按最新一期值与上期比较，并在数据日期里标出
真实口径日期，避免把滞后数据当成周度信号。单组失败只记录缺失，不抛异常。
"""

from __future__ import annotations

import datetime
import logging
from dataclasses import dataclass
from typing import Any, Iterable

from sqlalchemy.orm import Session

from src.modules.market import statistics_refresh

logger = logging.getLogger(__name__)

NO_DATA = "暂无数据"

# 资金流向：把 7 个 ETF 份额分组按风格合并成 5 个桶。
FLOW_BUCKETS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("大盘宽基", ("hs300", "sz50")),
    ("中小盘", ("zz500",)),
    ("成长", ("cyb50", "kc50")),
    ("红利", ("dividend",)),
    ("有色", ("nonferrous",)),
)


@dataclass(frozen=True, slots=True)
class Indicator:
    """一个周报指标的取数口径。"""

    label: str
    group: str
    metric: str
    unit: str
    digits: int = 0
    agg: str = "last"  # last：取区间末值；mean：取区间均值
    percent: bool = False  # 变化用百分点表述（股息率一类）


INDICATORS: tuple[Indicator, ...] = (
    Indicator("CCI5500 动力煤现货", "coalPrice", "cci_5500", "元/吨"),
    Indicator("喷吹煤·晋城", "coalPci", "jincheng", "元/吨"),
    Indicator("动力煤长协价 5500", "coalLtc", "ltc_5500", "元/吨"),
    Indicator("A00 铝现货", "aluminum", "a00_avg", "元/吨"),
    Indicator("山西氧化铝", "aluminum", "alumina_avg", "元/吨"),
    Indicator("铝锭社会库存", "aluminumInventory", "social", "万吨", 1),
    Indicator("铝厂厂内库存", "aluminumInventory", "factory", "万吨", 1),
    Indicator("三峡坝前水位", "threeGorges", "level", "米", 2),
    Indicator("三峡入库流量", "threeGorges", "inflow", "立方米/秒", 0, agg="mean"),
    Indicator("生猪出场价", "hogCycle", "hog_price", "元/公斤", 2),
    Indicator("猪粮比", "hogCycle", "corn_hog_ratio", ":1", 2),
    Indicator("能繁母猪存栏", "hogCycle", "sow", "万头", 0),
    Indicator("融资融券余额", "margin", "total_balance", "亿元", 0),
    Indicator(
        "A股股息率-10Y国债", "dividendYield", "spread", "个百分点", 2, percent=True
    ),
    Indicator("SCFI 综合指数", "scfi", "scfi", "点", 1),
)


def _to_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None  # 过滤 NaN


def _value_text(value: float | None, digits: int, unit: str) -> str:
    text = _fmt_value(value, digits)
    if text == NO_DATA:
        return NO_DATA
    return f"{text}{unit}" if unit.startswith((":", "%")) else f"{text} {unit}".strip()


def _fmt_value(value: float | None, digits: int) -> str:
    if value is None:
        return NO_DATA
    return f"{value:,.{digits}f}"


def _fmt_change(delta: float | None, base: float | None, digits: int, percent: bool) -> str:
    if delta is None:
        return "—"
    if abs(delta) < 10 ** (-digits):
        return "持平"
    if percent:
        return f"{delta:+.{digits}f} 个百分点"
    text = f"{delta:+,.{digits}f}"
    if base not in (None, 0):
        text += f"（{delta / base * 100:+.1f}%）"
    return text


def _pick_points(
    dates: list[str], values: list[Any], week_start: str, week_end: str
) -> tuple[float | None, str, float | None, str]:
    """返回（本周值, 本周日期, 上周值, 上周日期）。

    本周值取 week_start..week_end 内的点，上周值取 week_start 之前的最后一点；
    若本周区间内没有数据（周度/月度/季度指标），退回使用最新一点并按其日期比较。
    """
    points: list[tuple[str, float]] = []
    for day, raw in zip(dates, values):
        number = _to_float(raw)
        if number is None:
            continue
        day_text = str(day)[:10]
        points.append((day_text, number))
    if not points:
        return None, "", None, ""
    points.sort(key=lambda item: item[0])
    in_week = [item for item in points if week_start <= item[0] <= week_end]
    if in_week:
        last_day, last_value = in_week[-1]
        before = [item for item in points if item[0] < week_start]
        base_day, base_value = before[-1] if before else ("", None)
        return last_value, last_day, base_value, base_day
    last_day, last_value = points[-1]
    earlier = [item for item in points[:-1] if item[0] < last_day]
    base_day, base_value = earlier[-1] if earlier else ("", None)
    return last_value, last_day, base_value, base_day


def _window_values(dates: list[str], values: list[Any], start: str, end: str) -> list[float]:
    picked: list[float] = []
    for day, raw in zip(dates, values):
        number = _to_float(raw)
        if number is None:
            continue
        day_text = str(day)[:10]
        if start <= day_text <= end:
            picked.append(number)
    return picked


def _load(db: Session, group: str, days: int) -> dict[str, Any] | None:
    try:
        return statistics_refresh.load_group_curve(db, group, days)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[统计数据周报] 读取 %s 失败: %s", group, exc)
        return None


def _collect_flows(
    db: Session, week_start: str, week_end: str, days: int
) -> tuple[list[dict[str, Any]], float | None]:
    payloads: dict[str, dict[str, Any]] = {}
    buckets: list[dict[str, Any]] = []
    total: float | None = None
    for label, group_ids in FLOW_BUCKETS:
        change = 0.0
        touched = False
        as_of = ""
        for group_id in group_ids:
            payload = payloads.get(group_id)
            if payload is None:
                payload = _load(db, group_id, days) or {}
                payloads[group_id] = payload
            dates = payload.get("dates") or []
            for fund in payload.get("funds") or []:
                _, last_day, base_value, _ = _pick_points(
                    dates, fund.get("values") or [], week_start, week_end
                )
                last_value = _to_float(fund.get("latest"))
                if last_value is None:
                    continue
                if base_value is None:
                    # 没有上周基准时退回用接口给的日变化，避免整桶缺失
                    base_value = last_value - (_to_float(fund.get("delta")) or 0.0)
                change += last_value - base_value
                touched = True
                as_of = max(as_of, last_day)
        if not touched:
            buckets.append({"label": label, "change_yi": None, "as_of": as_of})
            continue
        buckets.append({"label": label, "change_yi": round(change, 2), "as_of": as_of})
        total = change if total is None else total + change
    return buckets, (round(total, 2) if total is not None else None)


def _collect_indicators(
    db: Session, week_start: str, week_end: str, days: int
) -> tuple[list[dict[str, Any]], list[str]]:
    cache: dict[str, dict[str, Any] | None] = {}
    rows: list[dict[str, Any]] = []
    missing: list[str] = []
    for spec in INDICATORS:
        if spec.group not in cache:
            cache[spec.group] = _load(db, spec.group, days)
        payload = cache[spec.group]
        if not payload:
            missing.append(spec.label)
            continue
        dates = [str(day)[:10] for day in payload.get("dates") or []]
        series = (payload.get("series") or {}).get(spec.metric) or []
        if not series:
            snapshot = next(
                (
                    item
                    for item in payload.get("metrics") or []
                    if item.get("id") == spec.metric
                ),
                None,
            )
            value = _to_float((snapshot or {}).get("latest"))
            if value is None:
                missing.append(spec.label)
                continue
            rows.append(
                {
                    "label": spec.label,
                    "value_text": _value_text(value, spec.digits, spec.unit),
                    "change_text": "—",
                    "as_of": str(snapshot.get("latest_date") or NO_DATA)[:10],
                    "delta": None,
                    "stale": str(snapshot.get("latest_date") or "")[:10] < week_end,
                }
            )
            continue
        if spec.agg == "mean":
            week_values = _window_values(dates, series, week_start, week_end)
            _, last_day, base_value, _ = _pick_points(
                dates, series, week_start, week_end
            )
            if not week_values:
                missing.append(spec.label)
                continue
            value = sum(week_values) / len(week_values)
            # 上周均值作为基准
            prev_day = (
                datetime.date.fromisoformat(week_start) - datetime.timedelta(days=7)
            ).isoformat()
            prev_values = _window_values(dates, series, prev_day, week_start)
            base = sum(prev_values) / len(prev_values) if prev_values else None
            label_suffix = "（周均）"
        else:
            value, last_day, base, _ = _pick_points(dates, series, week_start, week_end)
            label_suffix = ""
        if value is None:
            missing.append(spec.label)
            continue
        delta = None if base is None else value - base
        as_of = last_day or NO_DATA
        rows.append(
            {
                "label": spec.label + label_suffix,
                "value_text": _value_text(value, spec.digits, spec.unit),
                "change_text": _fmt_change(delta, base, spec.digits, spec.percent),
                "as_of": as_of,
                "delta": delta,
                "stale": as_of < week_end,
            }
        )
    return rows, missing


def collect(db: Session, week_start: datetime.date, week_end: datetime.date) -> dict[str, Any]:
    """采集周报「统计数据」章节数据；任何单组失败都不影响整体。"""
    start = week_start.isoformat()
    end = week_end.isoformat()
    # 多取一些历史，保证上周基准点能落在窗口内（月度/季度指标也能取到上期）
    days = max(60, (week_end - week_start).days + 45)
    flows, flow_total = _collect_flows(db, start, end, days)
    rows, missing = _collect_indicators(db, start, end, days)
    if missing:
        logger.info("[统计数据周报] 缺失指标: %s", "、".join(missing))
    return {
        "week_start": start,
        "week_end": end,
        "flows": flows,
        "flow_total_yi": flow_total,
        "rows": rows,
        "missing": missing,
    }


def is_empty(data: dict[str, Any] | None) -> bool:
    if not data:
        return True
    return not (data.get("rows") or [])


def flow_summary(data: dict[str, Any] | None) -> str:
    """一句话概括 ETF 份额周变化。"""
    if not data:
        return NO_DATA
    parts: list[str] = []
    for item in data.get("flows") or []:
        change = item.get("change_yi")
        if change is None:
            continue
        parts.append(f"{item.get('label')} {change:+.1f} 亿份")
    total = data.get("flow_total_yi")
    if not parts:
        return NO_DATA
    text = "、".join(parts)
    if total is not None:
        text += f"；合计 {total:+.1f} 亿份"
    return text


def indicator_lines(data: dict[str, Any] | None) -> list[str]:
    """文本版指标行：标签：值（周变化，数据日期）。"""
    if not data:
        return []
    lines: list[str] = []
    for row in data.get("rows") or []:
        as_of = f"{row.get('as_of')}（滞后）" if row.get("stale") else row.get("as_of")
        lines.append(
            f"· {row.get('label')}：{row.get('value_text')}"
            f"（周变化 {row.get('change_text')}，数据日期 {as_of}）"
        )
    return lines


def table_rows(data: dict[str, Any] | None) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in (data or {}).get("rows") or []:
        as_of = str(row.get("as_of") or NO_DATA)
        if row.get("stale"):
            as_of = f"{as_of}（滞后）"
        rows.append(
            [
                str(row.get("label") or ""),
                str(row.get("value_text") or NO_DATA),
                str(row.get("change_text") or "—"),
                as_of,
            ]
        )
    return rows


def group_by_theme(data: dict[str, Any] | None) -> dict[str, list[dict[str, Any]]]:
    """按主题归组，便于文本版分段渲染。"""
    themes: dict[str, Iterable[str]] = {
        "煤炭": ("CCI5500", "喷吹煤", "长协"),
        "电解铝": ("铝", "氧化铝"),
        "水电": ("三峡",),
        "生猪": ("生猪", "猪粮比", "能繁"),
        "资金": ("融资融券", "股息率"),
        "运价": ("SCFI",),
    }
    grouped: dict[str, list[dict[str, Any]]] = {key: [] for key in themes}
    for row in (data or {}).get("rows") or []:
        label = str(row.get("label") or "")
        for theme, keywords in themes.items():
            if any(keyword in label for keyword in keywords):
                grouped[theme].append(row)
                break
    return {key: value for key, value in grouped.items() if value}
