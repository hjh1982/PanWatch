"""服务端渲染的报告网页（浅蓝概览框 + 分区表格 / 段落），移动端优先、无需外部资源。"""

from __future__ import annotations

from html import escape
from typing import Any

STYLE = """
:root { color-scheme: light dark; }
* { box-sizing: border-box; }
body { margin: 0; padding: 20px 14px 48px; background: #f5f6f8; color: #1f2329;
  font: 15px/1.65 -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif; }
.page { max-width: 780px; margin: 0 auto; }
.kicker { margin: 0 0 4px; font-size: 12px; letter-spacing: .08em; text-transform: uppercase; color: #8a8f99; }
h1 { margin: 0 0 4px; font-size: 24px; line-height: 1.3; }
.meta { margin: 0 0 18px; font-size: 13px; color: #8a8f99; }
.callout { background: #eaf2ff; border-left: 3px solid #3370ff; border-radius: 8px;
  padding: 14px 16px; margin: 0 0 22px; }
.callout p { margin: 0; font-size: 14px; }
.callout p + p { margin-top: 4px; }
.callout .lead { font-weight: 600; font-size: 15px; }
.callout .muted { color: #646a73; font-size: 12px; }
section { margin: 0 0 26px; }
h2 { margin: 0 0 10px; font-size: 17px; line-height: 1.4; }
.twrap { width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch;
  border-radius: 8px; margin: 0 0 10px; }
table { width: 100%; border-collapse: collapse; background: #fff; border-radius: 8px; overflow: hidden;
  box-shadow: 0 1px 2px rgba(31, 35, 41, .06); margin: 0 0 10px; }
.twrap table { margin: 0; }
th, td { padding: 9px 12px; text-align: left; vertical-align: top; border-bottom: 1px solid #eef0f3; }
th { background: #f7f8fa; font-size: 12px; color: #646a73; font-weight: 600; white-space: nowrap; }
td:first-child { width: 34%; font-weight: 600; word-break: break-word; }
td.when { width: 17%; font-weight: 500; color: #646a73; white-space: nowrap; }
td.company { width: 22%; font-weight: 600; word-break: break-word; }
table.plain td:first-child { width: auto; white-space: nowrap; }
table.plain td.when { width: auto; white-space: nowrap; }
table.dense th, table.dense td { font-size: 12.5px; padding: 8px 9px; }
td.num { white-space: nowrap; font-variant-numeric: tabular-nums; }
td.up { color: #d4380d; font-weight: 600; }
td.down { color: #0b8a3e; font-weight: 600; }
h3.sub { margin: 14px 0 8px; font-size: 14px; color: #3c4048; }
.chart { display: block; width: 100%; height: auto; background: #fff; border-radius: 8px;
  padding: 8px 6px 4px; box-shadow: 0 1px 2px rgba(31, 35, 41, .06); margin: 0 0 10px; }
td a { color: #072f9a; text-decoration: none; }
td a:hover { text-decoration: underline; }
tr:last-child td { border-bottom: none; }
.badge { display: inline-block; white-space: nowrap; margin-left: 6px; padding: 0 6px; border-radius: 4px;
  font-size: 11px; font-weight: 600; vertical-align: 1px; background: #fff1e8; color: #d4380d; }
.badge.lv3 { background: #ffece8; color: #cf1322; }
section p { margin: 0 0 8px; }
footer { margin-top: 32px; padding-top: 12px; border-top: 1px solid #e5e6eb;
  font-size: 12px; color: #8a8f99; }
@media (max-width: 520px) {
  body { padding: 14px 10px 36px; font-size: 14px; }
  h1 { font-size: 21px; }
  th, td { padding: 8px 9px; }
  td:first-child { width: 30%; }
  table.plain td:first-child { width: auto; white-space: nowrap; }
  td.when { width: 20%; white-space: nowrap; }
  table.plain td.when { width: auto; }
  td.company { width: 24%; }
}
@media (prefers-color-scheme: dark) {
  body { background: #17181c; color: #e8e9eb; }
  table { background: #1f2024; box-shadow: none; }
  th { background: #26272c; color: #a6a9b1; }
  th, td { border-bottom-color: #2b2c31; }
  td.when { color: #9a9da6; }
  td.up { color: #ff7a66; }
  td.down { color: #4ade80; }
  h3.sub { color: #d0d3d8; }
  .chart { background: #1f2024; }
  td a { color: #7aa2ff; }
  .callout { background: #1c2a45; border-left-color: #6c93ff; }
  .callout .muted, .meta, .kicker, footer { color: #9a9da6; }
  footer { border-top-color: #2b2c31; }
  .badge { background: #4a2a1c; color: #ffb08a; }
  .badge.lv3 { background: #4d1f1c; color: #ff9c8f; }
}
"""


def _esc(value: Any) -> str:
    return escape(str(value or ""), quote=True)


def _cell_html(cell: dict[str, Any]) -> str:
    text = _esc(cell.get("text"))
    if not text:
        return ""
    url = str(cell.get("url") or "").strip()
    if url.lower().startswith(("http://", "https://")):
        text = '<a href="%s" target="_blank" rel="noreferrer noopener">%s</a>' % (
            _esc(url), text,
        )
    badge = cell.get("badge") or ""
    if badge:
        level = " lv3" if cell.get("level", 0) >= 3 else ""
        text += '<span class="badge%s">%s</span>' % (level, _esc(badge))
    return text


def _table_html(table: dict[str, Any]) -> str:
    if not table or not table.get("rows"):
        return ""
    tclass = str(table.get("class") or "").strip()
    parts = ["<div class=\"twrap\"><table%s><thead><tr>" % (' class="%s"' % _esc(tclass) if tclass else "")]
    parts.extend("<th>%s</th>" % _esc(header) for header in table.get("headers") or [])
    parts.append("</tr></thead><tbody>")
    for row in table["rows"]:
        parts.append("<tr>")
        for cell in row:
            css = str(cell.get("class") or "").strip()
            parts.append("<td%s>%s</td>" % (' class="%s"' % _esc(css) if css else "", _cell_html(cell)))
        parts.append("</tr>")
    parts.append("</tbody></table></div>")
    return "".join(parts)


def _curve_svg(curve: Any) -> str:
    """组合 vs 基准归一化曲线（纯数值与日期标签拼装，无外部输入 HTML）。"""
    points: list[tuple[str, float, float]] = []
    for item in curve or []:
        try:
            p = float(item["portfolio"])
            b = float(item["benchmark"])
        except (KeyError, TypeError, ValueError):
            continue
        points.append((str(item.get("date") or "")[5:10], p, b))
    if len(points) < 2:
        return ""
    width, height = 680, 190
    left, right, top, bottom = 20, 24, 28, 26
    vals = [v for _, p, b in points for v in (p, b)] + [100.0]
    vmin, vmax = min(vals), max(vals)
    pad = max((vmax - vmin) * 0.15, 0.5)
    lo, hi = vmin - pad, vmax + pad
    span = hi - lo

    def xy(i: int, v: float) -> str:
        x = left + i * (width - left - right) / (len(points) - 1)
        y = top + (hi - v) * (height - top - bottom) / span
        return "%.1f,%.1f" % (x, y)

    p_pts = " ".join(xy(i, p) for i, (_, p, _) in enumerate(points))
    b_pts = " ".join(xy(i, b) for i, (_, _, b) in enumerate(points))
    y100 = xy(0, 100.0).split(",")[1]
    last_date, last_p, last_b = points[-1]
    mid_date = points[len(points) // 2][0]
    p_label = "组合 %.2f" % last_p
    b_label = "基准 %.2f" % last_b
    return (
        '<svg class="chart" viewBox="0 0 %d %d" role="img" aria-label="本周组合与基准归一化净值">'
        '<line x1="%d" y1="%s" x2="%d" y2="%s" stroke="#b8bec8" stroke-dasharray="4 4" stroke-width="1"/>'
        '<polyline fill="none" stroke="#3370ff" stroke-width="2.2" points="%s"/>'
        '<polyline fill="none" stroke="#fa8c16" stroke-width="2" points="%s"/>'
        '<circle cx="16" cy="11" r="4" fill="#3370ff"/><text x="24" y="15" font-size="12" fill="currentColor">%s</text>'
        '<circle cx="166" cy="11" r="4" fill="#fa8c16"/><text x="174" y="15" font-size="12" fill="currentColor">%s</text>'
        '<text x="%d" y="%d" font-size="11" fill="currentColor" opacity="0.6">%s</text>'
        '<text x="%d" y="%d" font-size="11" fill="currentColor" opacity="0.6" text-anchor="middle">%s</text>'
        '<text x="%d" y="%d" font-size="11" fill="currentColor" opacity="0.6" text-anchor="end">%s</text>'
        "</svg>"
    ) % (
        width, height,
        left, y100, width - right, y100,
        p_pts, b_pts,
        _esc(p_label), _esc(b_label),
        left, height - 8, _esc(points[0][0]),
        (left + width - right) // 2, height - 8, _esc(mid_date),
        width - right, height - 8, _esc(last_date),
    )


def _section_html(section: dict[str, Any]) -> str:
    parts = ["<section>"]
    if section.get("heading"):
        parts.append("<h2>%s</h2>" % _esc(section["heading"]))
    if section.get("summary_box"):
        parts.append(
            '<div class="callout"><p class="lead">数据小结</p><p>%s</p></div>'
            % _esc(section["summary_box"])
        )
    for paragraph in section.get("paragraphs_before") or []:
        parts.append("<p>%s</p>" % _esc(paragraph))
    parts.append(_table_html(section.get("table")))
    if section.get("curve"):
        parts.append(_curve_svg(section.get("curve")))
    for item in section.get("tables") or []:
        if item.get("subheading"):
            parts.append("<h3 class=\"sub\">%s</h3>" % _esc(item["subheading"]))
        parts.append(_table_html(item.get("table") or item))
    for paragraph in section.get("paragraphs") or []:
        parts.append("<p>%s</p>" % _esc(paragraph))
    parts.append("</section>")
    return "".join(parts)


def render_report_document(
    *,
    kicker: str,
    title: str,
    callout: list[dict[str, Any]],
    sections: list[dict[str, Any]],
    footer: str,
    empty_text: str = "暂无内容。",
) -> str:
    """返回完整 HTML 文档；所有文本都会被转义，链接仅允许调用方传入的 URL。"""
    callout_html = "".join(
        '<p class="%s">%s</p>' % (_esc(line.get("class") or ""), _esc(line.get("text")))
        for line in callout
        if line.get("text")
    )
    body = "".join(_section_html(section) for section in sections) if sections else (
        "<section><p>%s</p></section>" % _esc(empty_text)
    )
    return (
        "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        "<meta name=\"robots\" content=\"noindex, nofollow\">"
        "<title>%(title)s</title><style>%(style)s</style></head><body><main class=\"page\">"
        "<p class=\"kicker\">%(kicker)s</p><h1>%(title)s</h1>"
        "<div class=\"callout\">%(callout)s</div>%(body)s"
        "<footer>%(footer)s</footer></main></body></html>"
    ) % {
        "title": _esc(title),
        "style": STYLE,
        "kicker": _esc(kicker),
        "callout": callout_html,
        "body": body,
        "footer": _esc(footer),
    }
