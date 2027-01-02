"""统计数据周度回顾：为每周周报拼装「统计数据」章节。

复用 statistics_refresh.load_group_curve 的统一取数入口，按周比较：
- ETF 份额：分组（大盘 / 中小盘 / 成长 / 红利 / 有色）本周份额变化；
- 行业景气：煤炭、电解铝、水电、生猪的周度水平与周变化；
- 资金与运价：融资余额、股息率与 10Y 国债的利差、SCFI。

周度指标取「本周区间内最后一点」与「上周末前最后一点」比较；月度/季度指标以及
本周无更新的滞后指标单独放进 low_rows，按「较上期」比较并展示真实数据日期，
避免把月度或断更数据当成周度信号。单组失败只记录缺失，不抛异常。
"""

from __future__ import annotations

import datetime
import logging
import re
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
    cadence: str = "weekly"  # weekly：按周比较；monthly/quarterly：低频指标进「较上期」区


INDICATORS: tuple[Indicator, ...] = (
    Indicator("CCI5500 动力煤现货", "coalPrice", "cci_5500", "元/吨"),
    Indicator("喷吹煤·晋城", "coalPci", "jincheng", "元/吨"),
    Indicator("动力煤长协价 5500", "coalLtc", "ltc_5500", "元/吨", cadence="monthly"),
    Indicator("A00 铝现货", "aluminum", "a00_avg", "元/吨"),
    Indicator("山西氧化铝", "aluminum", "alumina_avg", "元/吨"),
    Indicator("铝锭社会库存", "aluminumInventory", "social", "万吨", 1),
    Indicator("铝厂厂内库存", "aluminumInventory", "factory", "万吨", 1),
    Indicator("三峡坝前水位", "threeGorges", "level", "米", 2),
    Indicator("三峡入库流量", "threeGorges", "inflow", "立方米/秒", 0, agg="mean"),
    Indicator("生猪出场价", "hogCycle", "hog_price", "元/公斤", 2),
    Indicator("猪粮比", "hogCycle", "corn_hog_ratio", ":1", 2),
    Indicator("能繁母猪存栏", "hogCycle", "sow", "万头", 0, cadence="quarterly"),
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
                last_value, last_day, base_value, _ = _pick_points(
                    dates, fund.get("values") or [], week_start, week_end
                )
                if last_value is None:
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


def _series_source(payload: dict[str, Any], spec: Indicator) -> tuple[list[str], list[Any], str]:
    """按指标选择最匹配的序列：生猪价格/猪粮比用日度，能繁母猪用季度序列，其余用主 series。

    返回 (dates, values, cadence)；cadence 用于判定变化是周变化还是较上期变化。
    """
    if spec.group == "hogCycle" and spec.metric in ("hog_price", "corn_hog_ratio"):
        daily = payload.get("daily") or {}
        key = "hog_price" if spec.metric == "hog_price" else "ratio"
        values = daily.get(key) or []
        if any(_to_float(v) is not None for v in values):
            return [str(d)[:10] for d in daily.get("dates") or []], values, "daily"
    if spec.group == "hogCycle" and spec.metric == "sow":
        quarterly = payload.get("quarterly") or {}
        values = quarterly.get("sow") or []
        if any(_to_float(v) is not None for v in values):
            return [str(d)[:10] for d in quarterly.get("dates") or []], values, "quarterly"
    dates = [str(d)[:10] for d in payload.get("dates") or []]
    values = (payload.get("series") or {}).get(spec.metric) or []
    return dates, values, spec.cadence


def _collect_indicators(
    db: Session, week_start: str, week_end: str, days: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    cache: dict[str, dict[str, Any] | None] = {}
    rows: list[dict[str, Any]] = []
    low_rows: list[dict[str, Any]] = []
    missing: list[str] = []

    def place(row: dict[str, Any], *, in_week: bool, cadence: str) -> None:
        is_low = cadence in ("monthly", "quarterly") or not in_week
        row["low_freq"] = is_low
        row["change_label"] = "较上期" if is_low else "周变化"
        if is_low:
            low_rows.append(row)
        else:
            rows.append(row)

    for spec in INDICATORS:
        if spec.group not in cache:
            cache[spec.group] = _load(db, spec.group, days)
        payload = cache[spec.group]
        if not payload:
            missing.append(spec.label)
            continue
        dates, series, cadence = _series_source(payload, spec)
        series = series or []
        if not series or not any(_to_float(v) is not None for v in series):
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
            as_of = str(snapshot.get("latest_date") or "")[:10]
            row = {
                "label": spec.label,
                "value_text": _value_text(value, spec.digits, spec.unit),
                "change_text": "—",
                "as_of": as_of or NO_DATA,
                "delta": None,
                "delta_pct": None,
                "stale": bool(as_of) and as_of < week_end,
            }
            in_week = bool(as_of) and week_start <= as_of <= week_end
            place(row, in_week=in_week, cadence=spec.cadence)
            continue
        if spec.agg == "mean":
            week_values = _window_values(dates, series, week_start, week_end)
            if not week_values:
                missing.append(spec.label)
                continue
            _, last_day, _, _ = _pick_points(dates, series, week_start, week_end)
            value = sum(week_values) / len(week_values)
            prev_end = (
                datetime.date.fromisoformat(week_start) - datetime.timedelta(days=1)
            ).isoformat()
            prev_start = (
                datetime.date.fromisoformat(week_start) - datetime.timedelta(days=7)
            ).isoformat()
            prev_values = _window_values(dates, series, prev_start, prev_end)
            base = sum(prev_values) / len(prev_values) if prev_values else None
            label_suffix = "（周均）"
            in_week = True
        else:
            value, last_day, base, _ = _pick_points(dates, series, week_start, week_end)
            label_suffix = ""
            in_week = bool(last_day) and week_start <= last_day <= week_end
        if value is None:
            missing.append(spec.label)
            continue
        delta = None if base is None else value - base
        delta_pct = (
            round(delta / base * 100, 2)
            if (delta is not None and base not in (None, 0) and not spec.percent)
            else None
        )
        as_of = last_day or NO_DATA
        row = {
            "label": spec.label + label_suffix,
            "value_text": _value_text(value, spec.digits, spec.unit),
            "change_text": _fmt_change(delta, base, spec.digits, spec.percent),
            "as_of": as_of,
            "delta": delta,
            "delta_pct": delta_pct,
            "stale": not in_week,
        }
        place(row, in_week=in_week, cadence=cadence)
    return rows, low_rows, missing


def collect(db: Session, week_start: datetime.date, week_end: datetime.date) -> dict[str, Any]:
    """采集周报「统计数据」章节数据；任何单组失败都不影响整体。"""
    start = week_start.isoformat()
    end = week_end.isoformat()
    # 多取一些历史，保证上周基准点能落在窗口内（月度/季度指标也能取到上期）
    days = max(60, (week_end - week_start).days + 45)
    flows, flow_total = _collect_flows(db, start, end, days)
    rows, low_rows, missing = _collect_indicators(db, start, end, days)
    if missing:
        logger.info("[统计数据周报] 缺失指标: %s", "、".join(missing))
    return {
        "week_start": start,
        "week_end": end,
        "flows": flows,
        "flow_total_yi": flow_total,
        "rows": rows,
        "low_rows": low_rows,
        "missing": missing,
    }


def is_empty(data: dict[str, Any] | None) -> bool:
    if not data:
        return True
    return not (data.get("rows") or data.get("low_rows") or [])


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


def indicator_lines(data: dict[str, Any] | None, key: str = "rows") -> list[str]:
    """文本版指标行：标签：值（周变化/较上期，数据日期）。"""
    if not data:
        return []
    lines: list[str] = []
    for row in data.get(key) or []:
        change_label = row.get("change_label") or "周变化"
        lines.append(
            f"· {row.get('label')}：{row.get('value_text')}"
            f"（{change_label} {row.get('change_text')}，数据日期 {row.get('as_of')}）"
        )
    return lines


def table_rows(data: dict[str, Any] | None, key: str = "rows") -> list[list[str]]:
    rows: list[list[str]] = []
    for row in (data or {}).get(key) or []:
        rows.append(
            [
                str(row.get("label") or ""),
                str(row.get("value_text") or NO_DATA),
                str(row.get("change_text") or "—"),
                str(row.get("as_of") or NO_DATA),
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


_SHORT_LABELS: dict[str, str] = {
    "CCI5500 动力煤现货": "CCI5500",
    "喷吹煤·晋城": "喷吹煤",
    "动力煤长协价 5500": "长协价",
    "A00 铝现货": "A00 铝",
    "山西氧化铝": "氧化铝",
    "铝锭社会库存": "铝锭社库",
    "铝厂厂内库存": "铝厂库",
    "三峡坝前水位": "三峡水位",
    "三峡入库流量": "三峡入库",
    "生猪出场价": "生猪出场价",
    "猪粮比": "猪粮比",
    "能繁母猪存栏": "能繁母猪",
    "融资融券余额": "融资余额",
    "A股股息率-10Y国债": "股息率-国债利差",
    "SCFI 综合指数": "SCFI",
}

_THEME_ORDER = ("煤炭", "电解铝", "生猪", "水电", "资金", "运价")
_THEME_LABELS = {"资金": "资金相关", "运价": "集运运价"}


def _short_label(label: Any) -> str:
    text = str(label or "").strip()
    bare = text.removesuffix("（周均）")
    short = _SHORT_LABELS.get(bare, bare)
    return f"{short}周均" if "（周均）" in text and short == bare else short


def _compact_change(row: dict[str, Any]) -> str:
    change_text = str(row.get("change_text") or "")
    if change_text == "持平":
        return "持平"
    delta_pct = row.get("delta_pct")
    if delta_pct is not None:
        return f"{float(delta_pct):+.1f}%"
    match = re.search(r"（([+-]?\d+(?:\.\d+)?%)）", change_text)
    if match:
        return match.group(1)
    return change_text.strip() if change_text and change_text != "—" else NO_DATA


def _flow_sentence(data: dict[str, Any]) -> str:
    items = [
        (str(f.get("label") or ""), float(f["change_yi"]))
        for f in data.get("flows") or []
        if f.get("change_yi") is not None and f.get("label")
    ]
    if not items:
        return ""
    total = data.get("flow_total_yi")
    total_val = float(total) if total is not None else sum(v for _, v in items)
    if abs(total_val) < 0.05:
        head = "ETF 份额合计基本持平"
    else:
        verb = "净申购" if total_val > 0 else "净赎回"
        head = f"ETF 份额合计{verb} {abs(total_val):.1f} 亿份"
    notes: list[str] = []
    out_min = min(items, key=lambda kv: kv[1])
    in_max = max(items, key=lambda kv: kv[1])
    if out_min[1] < 0:
        notes.append(f"{out_min[0]}流出 {abs(out_min[1]):.1f} 亿份")
    if in_max[1] > 0 and (not notes or in_max[0] != out_min[0]):
        notes.append(f"{in_max[0]}流入 {in_max[1]:.1f} 亿份")
    if notes:
        head += "（" + "，".join(notes) + "）"
    return head + "。"


def _theme_sentence(data: dict[str, Any]) -> str:
    grouped = group_by_theme(data)
    non_flat: list[str] = []
    flat_notes: list[str] = []
    for theme in _THEME_ORDER:
        rows = [r for r in grouped.get(theme) or [] if str(r.get("change_text") or "—") not in ("—", "")]
        if not rows:
            continue
        pos = sum(1 for r in rows if (r.get("delta") or 0) > 0)
        neg = sum(1 for r in rows if (r.get("delta") or 0) < 0)
        tlabel = _THEME_LABELS.get(theme, theme)
        detail_rows = [r for r in rows if (r.get("delta") or 0) != 0][:2]
        if not detail_rows:
            detail_rows = rows[:2]
        detail = "、".join(f"{_short_label(r.get('label'))} {_compact_change(r)}" for r in detail_rows)
        if pos == 0 and neg == 0:
            flat_notes.append(f"{tlabel}持平")
            continue
        if pos > neg:
            direction = "偏强"
        elif neg > pos:
            direction = "偏弱"
        else:
            direction = "分化"
        non_flat.append(f"{tlabel}{direction}（{detail}）")
    if not non_flat and not flat_notes:
        return ""
    parts = non_flat[:4]
    extra = len(non_flat) - len(parts)
    sentence = "、".join(parts)
    if extra > 0:
        sentence += f"等 {len(non_flat)} 类方向变化"
    if flat_notes:
        sentence += ("；" if parts else "") + "、".join(flat_notes)
    return "周度指标：" + sentence + "。"


def summary_text(data: dict[str, Any] | None) -> str:
    """用确定性规则归纳统计数据：ETF 份额方向、周度主题强弱、低频较上期要点与缺失。"""
    if not data:
        return ""
    sentences: list[str] = []
    flow_s = _flow_sentence(data)
    if flow_s:
        sentences.append(flow_s)
    theme_s = _theme_sentence(data)
    if theme_s:
        sentences.append(theme_s)
    low_rows = data.get("low_rows") or []
    if low_rows:
        movers = [r for r in low_rows if str(r.get("change_text") or "") not in ("", "—", "持平")][:2]
        tail = f"另有 {len(low_rows)} 项月度/季度或本周未更新指标按「较上期」列示"
        if movers:
            tail += "（" + "，".join(f"{_short_label(r.get('label'))} {_compact_change(r)}" for r in movers) + "）"
        sentences.append(tail + "。")
    missing = [str(m) for m in data.get("missing") or [] if m]
    if missing:
        shown = "、".join(missing[:3]) + (f" 等 {len(missing)} 项" if len(missing) > 3 else "")
        sentences.append(f"{shown}本次缺失，未纳入总结。")
    return "".join(sentences)
