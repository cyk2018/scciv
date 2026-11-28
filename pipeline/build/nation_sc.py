"""nation.json — Sichuan as a whole: the top bar's yields and the industry list."""

from __future__ import annotations

import json

from ..core.paths import WEB_DATA
from ..core.store import write_web
from . import sc_common

REQUIRES = ["_world", "cities.json", "states.json"]
PRODUCES = ["nation.json"]

YEAR = 2023
# A province that "grew" by more than a quarter between two published figures is a
# data artefact, not growth, so the rate is published as null.
MAX_GROWTH = 0.25


def build() -> None:
    cities = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))
    pref_research = sc_common.load_research("prefectures").get("prefectures", {})

    population = 0.0
    gdp = 0.0
    employed = 0.0
    sectors = {"primary": 0.0, "secondary": 0.0, "tertiary": 0.0}
    jobs = {k: 0 for k in sc_common.INDUSTRIES}
    for row in pref_research.values():
        population += float(row.get("pop_10k") or 0) * 10000
        gdp += float(row.get("gdp_yi") or 0) * 1e8
        employed += float(row.get("employment_10k") or 0) * 10000
        for key, field in (("primary", "value_add_primary_yi"), ("secondary", "value_add_secondary_yi"), ("tertiary", "value_add_tertiary_yi")):
            sectors[key] += float(row.get(field) or 0)
    if not population:
        population = sum(float(c.get("population") or 0) for c in cities)
    if not gdp:
        gdp = sum(float(c.get("gdp") or 0) for c in cities)
    if not employed:
        employed = sum(float(c.get("employed") or 0) for c in cities)
    for c in cities:
        for k, v in (c.get("jobs") or {}).items():
            jobs[k] = jobs.get(k, 0) + int(v)

    yields = sc_common.yields_from_jobs(jobs, int(gdp) if gdp else None)

    # GDP by industry: the published three-sector split, then the province's
    # industry mix inside each sector (see the Almanac rule).
    gdp_by_industry = {}
    if sum(sectors.values()):
        gdp_by_industry["agriculture"] = sectors["primary"]
        for k, share in sc_common.SECONDARY_MIX.items():
            gdp_by_industry[k] = sectors["secondary"] * share
        mix = sc_common.TERTIARY_MIX
        scale = sum(mix.values()) or 1.0
        for k, share in mix.items():
            gdp_by_industry[k] = sectors["tertiary"] * share / scale
        # sectors are published in 亿元; the web contract wants 元.
        gdp_by_industry = {k: int(round(v * 1e8)) for k, v in gdp_by_industry.items() if v}
    elif gdp:
        # No published sector split: fall back to the province's industry mix, in 元.
        for key, share in (("agriculture", 0.09), ("manufacturing", 0.25), ("construction", 0.06), ("mining", 0.01)):
            gdp_by_industry[key] = int(gdp * share)
        rest = gdp * 0.59
        mix = sc_common.TERTIARY_MIX
        scale = sum(mix.values()) or 1.0
        for key, share in mix.items():
            gdp_by_industry[key] = int(rest * share / scale)

    total_pop_10k = sum(float(r.get("pop_10k") or 0) for r in pref_research.values())
    income = sum(float(r.get("urban_income_yuan") or 0) * float(r.get("pop_10k") or 0) for r in pref_research.values())
    median_income = int(income / total_pop_10k) if income and total_pop_10k else None
    rural = sum(float(r.get("rural_income_yuan") or 0) * float(r.get("pop_10k") or 0) for r in pref_research.values())
    # Urban share, population-weighted across the 21 prefectures.
    urban = sum(float(r.get("urban_rate") or 0) * float(r.get("pop_10k") or 0) for r in pref_research.values())
    urban_pop = sum(float(r.get("pop_10k") or 0) for r in pref_research.values() if r.get("urban_rate") is not None)
    urban_rate = round(urban / urban_pop, 4) if urban and urban_pop else None
    # Population change 2020 → 2024 from the same county series the cities file carries.
    series = [c.get("pop_series") or {} for c in cities]
    p0 = sum(float(s.get("2020") or 0) for s in series)
    p1 = sum(float(s.get("2024") or 0) for s in series)
    growth = None
    if p0 and p1:
        rate = p1 / p0 - 1
        growth = round(rate, 5) if abs(rate) <= MAX_GROWTH else None

    write_web("nation.json", {
        "vintage": f"四川统计年鉴 {YEAR} 与各市州统计公报",
        "year": YEAR,
        "gdp_vintage": f"四川统计年鉴 {YEAR}（地区生产总值）",
        "nation": {
            "population": int(population) if population else None,
            "yields": yields,
            "jobs": jobs,
            "employed": int(employed) if employed else None,
            "median_income": median_income,
            "median_rent": None,
            "home_value": None,
            "unemployment": None,
            "rent_burden": None,
            "urban_rate": urban_rate,
            "gdp": int(gdp) if gdp else None,
            "gdp_year": YEAR,
            "gdp_by_industry": gdp_by_industry,
            "gdp_undisclosed": None,
            "gdp_estimated": None,
            "growth": growth,
            "growth_years": [2020, 2024] if growth is not None else None,
        },
        "yields": sc_common.YIELDS,
        "industries": sc_common.INDUSTRIES,
        "rural_income_yuan": int(rural / total_pop_10k) if rural and total_pop_10k else None,
    })
