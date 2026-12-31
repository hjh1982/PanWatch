"""Published equity-market closures, available without network access.

Update the covered year when exchanges publish their next annual calendars.
Weekend makeup workdays are never exchange trading days.

Sources:
CN 2025: https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20241223_10767110.shtml
CN 2026: https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20251222_10802510.shtml
CN 2027: https://www.sse.com.cn/disclosure/announcement/general/c/c_20261223_10841920.shtml
HK 2026: https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2025/ce_SEHK_CT_075_2025.pdf
HK 2027: https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2026/ce_SEHK_CT_077_2026.pdf
US 2026/2027: https://www.nyse.com/markets/hours-calendars
"""

from datetime import date, time, timedelta


def _dates(*ranges: tuple[str, str]) -> frozenset[date]:
    result = set()
    for start, end in ranges:
        current, last = date.fromisoformat(start), date.fromisoformat(end)
        while current <= last:
            result.add(current)
            current += timedelta(days=1)
    return frozenset(result)


HOLIDAYS = {
    ("CN", 2025): _dates(
        ("2025-01-01", "2025-01-01"), ("2025-01-28", "2025-02-04"),
        ("2025-04-04", "2025-04-06"), ("2025-05-01", "2025-05-05"),
        ("2025-05-31", "2025-06-02"), ("2025-10-01", "2025-10-08"),
    ),
    ("CN", 2026): _dates(
        ("2026-01-01", "2026-01-03"), ("2026-02-15", "2026-02-23"),
        ("2026-04-04", "2026-04-06"), ("2026-05-01", "2026-05-05"),
        ("2026-06-19", "2026-06-21"), ("2026-09-25", "2026-09-27"),
        ("2026-10-01", "2026-10-07"),
    ),
    ("CN", 2027): _dates(
        ("2027-01-01", "2027-01-03"), ("2027-01-31", "2027-01-31"),
        ("2027-02-05", "2027-02-14"), ("2027-04-03", "2027-04-05"),
        ("2027-05-01", "2027-05-05"), ("2027-05-08", "2027-05-08"),
        ("2027-06-09", "2027-06-09"), ("2027-09-15", "2027-09-15"),
        ("2027-09-26", "2027-09-26"), ("2027-10-01", "2027-10-07"),
        ("2027-10-09", "2027-10-09"),
    ),
    ("HK", 2026): frozenset(date.fromisoformat(d) for d in (
        "2026-01-01", "2026-02-17", "2026-02-18", "2026-02-19",
        "2026-04-03", "2026-04-06", "2026-04-07", "2026-05-01",
        "2026-05-25", "2026-06-19", "2026-07-01", "2026-10-01",
        "2026-10-19", "2026-12-25",
    )),
    ("US", 2026): frozenset(date.fromisoformat(d) for d in (
        "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03",
        "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07",
        "2026-11-26", "2026-12-25",
    )),
    ("HK", 2027): frozenset(date.fromisoformat(d) for d in (
        "2027-01-01", "2027-02-08", "2027-02-09", "2027-03-26",
        "2027-03-29", "2027-04-05", "2027-05-13", "2027-06-09",
        "2027-07-01", "2027-09-16", "2027-10-01", "2027-10-08",
        "2027-12-27",
    )),
    ("US", 2027): frozenset(date.fromisoformat(d) for d in (
        "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26",
        "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06",
        "2027-11-25", "2027-12-24",
    )),
}

EARLY_CLOSES = {
    ("HK", date(2026, 2, 16)): time(12),
    ("HK", date(2026, 12, 24)): time(12),
    ("HK", date(2026, 12, 31)): time(12),
    ("HK", date(2027, 2, 5)): time(12),
    ("HK", date(2027, 12, 24)): time(12),
    ("US", date(2026, 11, 27)): time(13),
    ("US", date(2026, 12, 24)): time(13),
    ("US", date(2027, 11, 26)): time(13),
}
