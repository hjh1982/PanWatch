"""东财公告抓取：分页、全量代码保留、art_code 去重，统一走 market_get 代理/重试。"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from math import ceil
from typing import Any, Iterable

from src.platform.marketdata.collectors.events_collector import fetch_announcement_fulltext
from src.platform.marketdata.collectors.market_http import market_get

from .rules import classify, guess_event_type, guess_importance

logger = logging.getLogger(__name__)

ANN_API_URL = "https://np-anotice-stock.eastmoney.com/api/security/ann"
PDF_URL_TEMPLATE = "https://pdf.dfcfw.com/pdf/H2_{art_code}_1.pdf"
DETAIL_URL_TEMPLATE = "https://data.eastmoney.com/notices/detail/{symbol}/{art_code}.html"
HOST_KEY = "np-anotice-stock.eastmoney.com"
HEADERS = {"User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")}
BEIJING = timezone(timedelta(hours=8))


@dataclass
class AnnouncementItem:
    art_code: str
    title: str
    notice_date: datetime  # naive UTC
    symbols: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    column_type: str = ""
    event_type: str = "notice"
    importance: int = 0
    categories: list[str] = field(default_factory=list)
    suppressed: bool = False
    url: str = ""
    pdf_url: str = ""

    @property
    def primary_symbol(self) -> str:
        return self.symbols[0] if self.symbols else ""


def parse_notice_datetime(value: Any) -> datetime | None:
    """东财披露时间为北京时间，转为 naive UTC；无法解析返回 None。"""
    if isinstance(value, datetime):
        moment = value
    else:
        text = str(value or "").strip()
        if not text:
            return None
        moment = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d"):
            try:
                moment = datetime.strptime(text[:19] if "%H" in fmt else text[:10], fmt)
                break
            except ValueError:
                continue
        if moment is None:
            return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=BEIJING)
    return moment.astimezone(timezone.utc).replace(tzinfo=None)


def _column_names(item: dict[str, Any]) -> list[str]:
    names = []
    for column in item.get("columns") or []:
        if isinstance(column, dict):
            name = str(column.get("column_name") or "").strip()
            if name:
                names.append(name)
    return names


def parse_items(payload: Any) -> list[AnnouncementItem]:
    data = (payload or {}).get("data") or {}
    raw_items = data.get("list") or []
    result: list[AnnouncementItem] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        art_code = str(item.get("art_code") or "").strip()
        title = str(item.get("title") or "").strip()
        notice_date = parse_notice_datetime(item.get("notice_date"))
        if not art_code or not title or notice_date is None:
            continue

        symbols: list[str] = []
        names: list[str] = []
        for code_item in item.get("codes") or []:
            if not isinstance(code_item, dict):
                continue
            symbol = str(code_item.get("stock_code") or "").strip()
            if not symbol:
                continue
            symbols.append(symbol)
            names.append(str(code_item.get("short_name") or "").strip())

        columns = _column_names(item)
        categories, importance, suppressed = classify(title, guess_importance(title, columns), columns)
        first_symbol = symbols[0] if symbols else ""
        result.append(
            AnnouncementItem(
                art_code=art_code,
                title=title,
                notice_date=notice_date,
                symbols=symbols,
                names=names,
                column_type=",".join(columns),
                event_type=guess_event_type(title),
                importance=importance,
                categories=categories,
                suppressed=suppressed,
                url=DETAIL_URL_TEMPLATE.format(symbol=first_symbol, art_code=art_code),
                pdf_url=PDF_URL_TEMPLATE.format(art_code=art_code),
            )
        )
    return result


def total_hits(payload: Any) -> int:
    data = (payload or {}).get("data") or {}
    try:
        return int(data.get("total_hits") or 0)
    except (TypeError, ValueError):
        return 0


def fetch_announcements(
    begin_date: date | str,
    end_date: date | str,
    *,
    stock_list: Iterable[str] | None = None,
    page_size: int = 100,
    max_pages: int = 200,
) -> list[AnnouncementItem]:
    """抓取 [begin_date, end_date] 的 A 股公告，art_code 去重后按时间倒序。"""
    begin_str = str(begin_date)[:10]
    end_str = str(end_date)[:10]
    params: dict[str, Any] = {
        "page_size": int(page_size),
        "page_index": 1,
        "ann_type": "A",
        "client_source": "web",
        "begin_time": begin_str,
        "end_time": end_str,
        "sr": -1,
    }
    codes = [str(code).strip() for code in (stock_list or []) if str(code).strip()]
    if codes:
        params["stock_list"] = ",".join(codes)

    collected: dict[str, AnnouncementItem] = {}
    pages = 1
    for page in range(1, max_pages + 1):
        params["page_index"] = page
        payload = market_get(
            ANN_API_URL,
            host_key=HOST_KEY,
            params=params,
            headers=HEADERS,
            parse="json",
            min_interval_s=0.2,
            timeout=15.0,
            total_timeout=45.0,
            symbol=codes[0] if len(codes) == 1 else "",
            log_label="东财公告列表",
        )
        if page == 1:
            hits = total_hits(payload)
            pages = max(1, int(ceil(hits / float(page_size)))) if hits else 1
            pages = min(pages, max_pages)
        items = parse_items(payload)
        if not items and page > 1:
            break
        for item in items:
            collected.setdefault(item.art_code, item)
        if page >= pages:
            break

    result = sorted(collected.values(), key=lambda item: item.notice_date, reverse=True)
    logger.info("公告抓取完成 %s~%s：%s 条（%s 页）", begin_str, end_str, len(result), pages)
    return result


def fetch_fulltext(art_code: str) -> str:
    return fetch_announcement_fulltext(art_code)
