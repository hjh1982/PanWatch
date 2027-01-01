from __future__ import annotations

from src.modules.market import enso_service, etf_share_service, statistics_refresh

WKSST_SAMPLE = """ Weekly SST data starts week centered on 2Sept1981

                Nino1+2      Nino3        Nino34        Nino4
 Week          SST SSTA     SST SSTA     SST SSTA     SST SSTA
 02SEP1981     20.6-0.1     24.8-0.1     26.5-0.2     28.3-0.3
 09DEC2026     29.0 6.4     29.9 4.8     30.2 3.6     29.9 1.4
 23DEC2026     28.4 5.2     30.1 4.9     30.2 3.6     29.7 1.4
"""

REL_SAMPLE = """Weekly Relative SST data starts week centered on 9Sept1981

                Nino1+2      Nino3      Nino34     Nino4
 Week             SSTA       SSTA       SSTA       SSTA
 09SEP1981        -0.3       -0.1        0.0        0.0
 16DEC2026         5.3        4.1        2.6        0.0
 23DEC2026         4.6        4.1        2.6        0.0
"""

ONI_SAMPLE = """ SEAS  YR   TOTAL   ANOM
  DJF 1950  25.01  -1.32
  MJJ 2026  29.02   1.39
  JJA 2026  29.09   1.80
  SON 2026  29.44   2.73
"""

RONI_SAMPLE = """SEAS   YR  ANOM
DJF  1950 -1.19
MJJ  2026  0.97
JJA  2026  1.36
SON  2026  2.15
"""

SOI_SAMPLE = """(STAND TAHITI - STAND DARWIN)  SEA LEVEL PRESS
                        ANOMALY
YEAR   JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC
2025   0.3   0.9   2.8   0.9   0.7   0.5   1.0   0.7   0.1   1.9   1.8  -0.0
2026   1.8   2.4   2.0  -1.1  -1.5  -2.4  -4.0  -1.8  -3.3  -1.7  -1.9-999.9
2027-999.9-999.9-999.9-999.9-999.9-999.9-999.9-999.9-999.9-999.9-999.9-999.9
(STAND TAHITI - STAND DARWIN)  SEA LEVEL PRESS
                    STANDARDIZED    DATA
YEAR   JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC
2025   0.1   0.2   0.5   0.1   0.2   0.1   0.2   0.2   0.1   0.3   0.3  -0.0
2026   1.1   1.4   1.2  -0.6  -0.9  -1.4  -2.4  -1.1  -2.0  -1.1  -1.1-999.9
"""

OLR_SAMPLE = """ YR   MON   CPOLR
1979   1   -18.05
2026  10   -43.54
2026  11   -44.64
"""


class _MemoryStore:
    def __init__(self):
        self.data = {}

    def get(self, key, *, allow_stale=False):
        return self.data.get(key)

    def set(self, key, value, ttl_sec=None):
        self.data[key] = value


def test_parse_weekly_absolute_extracts_ssta_columns():
    parsed = enso_service.parse_weekly_absolute(WKSST_SAMPLE)
    assert parsed["dates"] == ["1981-09-02", "2026-12-09", "2026-12-23"]
    assert parsed["ssta"]["nino34"] == [-0.2, 3.6, 3.6]
    assert parsed["ssta"]["nino12"] == [-0.1, 6.4, 5.2]
    assert parsed["ssta"]["nino4"] == [-0.3, 1.4, 1.4]


def test_parse_weekly_relative_four_columns():
    parsed = enso_service.parse_weekly_relative(REL_SAMPLE)
    assert parsed["dates"] == ["1981-09-09", "2026-12-16", "2026-12-23"]
    assert parsed["ssta"]["nino34"] == [0.0, 2.6, 2.6]
    assert parsed["ssta"]["nino12"] == [-0.3, 5.3, 4.6]


def test_parse_oni_four_cols_and_roni_three_cols():
    oni = enso_service.parse_oni(ONI_SAMPLE)["rows"]
    roni = enso_service.parse_roni(RONI_SAMPLE)["rows"]
    assert [r["label"] for r in oni] == ["DJF 1950", "MJJ 2026", "JJA 2026", "SON 2026"]
    assert oni[-1]["anom"] == 2.73
    assert roni[-1] == {"label": "SON 2026", "anom": 2.15, "total": None}


def test_parse_soi_second_table_standardized_and_skips_missing():
    parsed = enso_service.parse_soi(SOI_SAMPLE)
    assert parsed["dates"][-1] == "2026-11"
    assert parsed["values"][-1] == -1.1  # 第 2 张标准化表，而非首表的 -1.9 气压距平
    assert -1.9 not in parsed["values"][-11:]
    assert parsed["values"][0] == 0.1
    assert "2026-12" not in parsed["dates"]
    assert "2027-01" not in parsed["dates"]
    assert len(parsed["dates"]) == 23  # 2025 全年 12 + 2026 前 11 个月（第 2 张表）


def test_parse_olr():
    parsed = enso_service.parse_olr(OLR_SAMPLE)
    assert parsed["dates"] == ["1979-01", "2026-10", "2026-11"]
    assert parsed["values"] == [-18.05, -43.54, -44.64]


def _all_rows():
    return {
        "wksst": enso_service.parse_weekly_absolute(WKSST_SAMPLE),
        "rel_wksst": enso_service.parse_weekly_relative(REL_SAMPLE),
        "oni": enso_service.parse_oni(ONI_SAMPLE),
        "roni": enso_service.parse_roni(RONI_SAMPLE),
        "soi": enso_service.parse_soi(SOI_SAMPLE),
        "olr": enso_service.parse_olr(OLR_SAMPLE),
    }


def test_build_payload_aligns_weeks_and_seasons():
    payload = enso_service.build_payload(_all_rows(), 90)
    assert payload["group"] == "enso"
    enso = payload["enso"]
    weekly = enso["weekly"]
    # 并集：1981-09-02, 1981-09-09, 2026-12-09, 2026-12-16, 2026-12-23
    assert weekly["dates"] == [
        "1981-09-02",
        "1981-09-09",
        "2026-12-09",
        "2026-12-16",
        "2026-12-23",
    ]
    # rel 在 1981-09-02 缺失，在 2026-12-09 缺失
    assert weekly["rel"]["nino34"][0] is None
    assert weekly["rel"]["nino34"][-1] == 2.6
    assert weekly["abs"]["nino34"][-1] == 3.6

    seasonal = enso["seasonal"]
    assert seasonal["labels"] == ["DJF 1950", "MJJ 2026", "JJA 2026", "SON 2026"]
    assert seasonal["oni_streak"] == 3  # DJF 1950 为 -1.32，近 3 季 >= 0.5
    assert seasonal["lanina_streak"] == 0

    metrics = {m["id"]: m for m in payload["metrics"]}
    assert metrics["nino34_abs"]["latest"] == 3.6
    assert metrics["nino34_abs"]["delta"] == 0.0
    assert metrics["nino34_rel"]["prior"] == 2.6
    assert metrics["oni"]["latest_date"] == "SON 2026"
    assert metrics["soi"]["latest_date"] == "2026-11"
    assert all(m["delta_pct"] is None for m in payload["metrics"])


def test_load_data_falls_back_to_stale_cache(monkeypatch):
    store = _MemoryStore()
    cached_wksst = enso_service.parse_weekly_absolute(WKSST_SAMPLE)
    store.set("wksst", cached_wksst)
    monkeypatch.setattr(enso_service, "_store", store)
    monkeypatch.setattr(enso_service, "_fetch_many", lambda urls: {key: None for key in urls})

    data = enso_service.load_data(force=True)
    assert data["wksst"] == cached_wksst
    assert data["oni"] == {}

    # 非强制模式优先读未过期缓存，不再抓 wksst
    seen_urls = {}

    def fake_fetch(urls):
        seen_urls.update(urls)
        return {}

    monkeypatch.setattr(enso_service, "_fetch_many", fake_fetch)
    enso_service.load_data(force=False)
    assert "wksst" not in seen_urls
    assert "oni" in seen_urls


def test_load_group_curve_dispatches_enso(monkeypatch):
    calls = {}

    def fake(group, days, *, force):
        calls.update(group=group, days=days, force=force)
        return {"group": group}

    monkeypatch.setattr(enso_service, "get_curve_payload", fake)
    result = statistics_refresh.load_group_curve(None, "enso", 90, force=True)
    assert result == {"group": "enso"}
    assert calls == {"group": "enso", "days": 90, "force": True}


def test_enso_group_registered_in_other_category():
    group = next(g for g in etf_share_service.GROUPS if g.id == "enso")
    assert group.label == "厄尔尼诺监测"
    assert group.category == "other"
    assert group.available is True
