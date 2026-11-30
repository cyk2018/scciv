"""cities.json — the 183 county-level cities of Sichuan, on the map.

A "city" here is a county-level division (县市区) and its government seat:
183 of them, which gives the map a consistent banner density across the
province.  Every figure comes from the census and the statistical yearbook;
the industry breakdown follows the published rule in sc_common.JOB_RULE.
"""

from __future__ import annotations

import math

from ..core.store import load_interim, save_interim, write_web
from . import sc_common
from .sc_geo import county_cells, grid, land_cell_for, projection, world

REQUIRES = ["_world", "datav_boundaries", "osm_features"]
PRODUCES = ["cities.json", "cities-detail.json", "jobs.json"]

YEAR = 2023
# The provincial government sits in 青羊区 (510105); marking every Chengdu county as "capital" would put the
# capitol landmark on 20 city tiles at once.
CAPITAL_CODE = "510105"
# A county that "grew" by more than a quarter between two published population
# figures is a data artefact, not growth, so the rate is published as null.
MAX_GROWTH = 0.25
# Every ranked value in the city view: 1 = highest (for growth: 1 = fastest).
RANK_KEYS = ("population", "gdp", "gdp_per_capita", "growth", "food", "production", "gold", "science", "culture")

# Five fields of a city record that only the City View screen reads (its rank in the provincial
# tables, the five counties with the closest population, the population series and the industry
# split of its GDP).  They are a third of cities.json, and the map's first paint does not need
# them, so they live in their own file and are fetched when a city is opened.
DETAIL_FIELDS = ("ranks", "peers", "pop_series", "gdp_by_industry", "gdp_estimated")


def _research_counties():
    """The researched county table, keyed by 6-digit code."""
    data = sc_common.load_research("counties")
    rows = data.get("counties") or {}
    out = {}
    for code, row in rows.items():
        if isinstance(row, dict):
            out[str(code)] = row
    return out


def _sector_va(row):
    """Three-sector value added (亿元) as a dict, with the total for shares."""
    va = {}
    for key, field in (("primary", "value_add_primary_yi"), ("secondary", "value_add_secondary_yi"), ("tertiary", "value_add_tertiary_yi")):
        v = row.get(field)
        if v is not None:
            va[key] = float(v)
    if va:
        va["_total"] = sum(va.values())
    return va


def _employment_sector(row):
    """Employment by sector (万人 → 人), when published."""
    raw = row.get("employment_by_sector") or {}
    out = {}
    for key, names in (
        ("primary", ("第一产业", "primary")),
        ("secondary", ("第二产业", "secondary")),
        ("tertiary", ("第三产业", "tertiary")),
    ):
        v = None
        for n in names:
            if raw.get(n) is not None:
                v = float(raw[n])
                break
        if v is not None:
            out[key] = v * 10000.0
    return out


def build() -> None:
    w = world()
    g = grid(w)
    proj = projection(w)
    bounds = load_interim("datav_boundaries")
    counties_research = _research_counties()
    pref_research = sc_common.load_research("prefectures").get("prefectures", {})
    cells_of = county_cells(w)
    county_codes = w["county_codes"]
    prefecture_codes = w["prefecture_codes"]
    pref_index_of = {c: i for i, c in enumerate(prefecture_codes)}
    county_pref = w["county_prefecture"]

    cities = []
    for code in county_codes:
        row = counties_research.get(code, {})
        name = w["county_names"].get(code, code)
        pref_code = county_pref.get(code)
        pref_name = w["prefecture_names"].get(pref_code, "")
        center = None
        for feat in bounds["counties"].values():
            if feat["code"] == code:
                center = feat.get("center")
                break
        if center:
            lon, lat = float(center[0]), float(center[1])
        else:
            lon, lat = 104.0, 30.5
        x, y = proj(lon, lat)
        cell = land_cell_for(g, w, lon, lat)
        my_cells = cells_of.get(county_codes.index(code), [])

        pop = row.get("pop_latest")
        pop_year = row.get("pop_year")
        if pop is None:
            pop = row.get("pop_2020")
            pop_year = 2020
        gdp_yi = row.get("gdp_yi")
        gdp_year = row.get("gdp_year")
        va = _sector_va(row)
        emp_sector = _employment_sector(row)
        employed = row.get("employed")
        if employed is None and row.get("employment_10k"):
            employed = float(row["employment_10k"]) * 10000.0
        gdp = float(gdp_yi) * 1e8 if gdp_yi is not None else None
        gdp_pc = (gdp / pop) if (gdp and pop) else None
        tourism_pc = None
        if row.get("tourism_revenue_yi") and pop:
            tourism_pc = float(row["tourism_revenue_yi"]) * 1e8 / pop
        derived = sc_common.derive_jobs(pop, employed, emp_sector, va, tourism_pc, row.get("universities_count"), gdp_pc)
        jobs = {k: int(round(v)) for k, v in derived["jobs"].items()}
        yields = sc_common.yields_from_jobs(jobs, gdp)

        cities.append({
            "id": code,
            "name": name,
            "full": f"{name}（{pref_name}）",
            "states": [w["prefecture_names"].get(pref_code, "")],
            "metro": False,
            "capital": code == CAPITAL_CODE,
            "x": round(x, 2),
            "y": round(y, 2),
            "cell": cell,
            "population": int(pop) if pop else None,
            "employed": int(employed) if employed else (int(round(sum(jobs.values())))),
            "yields": yields,
            "jobs": jobs,
            "median_income": row.get("income_yuan") or row.get("per_capita_income_yuan"),
            "median_rent": row.get("rent_yuan"),
            "home_value": row.get("home_value_yuan"),
            "unemployment": row.get("unemployment_rate"),
            "rent_burden": row.get("rent_burden"),
            "gdp": int(gdp) if gdp else None,
            "gdp_year": gdp_year or (YEAR if gdp else None),
            "gdp_by_industry": _gdp_by_industry(va),
            "gdp_undisclosed": None,
            "gdp_estimated": ["agriculture", "manufacturing", "construction", "mining"] if gdp else None,
            "growth": _growth(_pop_series(row)),
            "growth_years": [2020, int(row.get("pop_year") or YEAR)] if _pop_series(row) and len(_pop_series(row)) > 1 else None,
            "counties": [code],
            "footprint": sorted(my_cells),
            "pop_series": _pop_series(row),
            "urban_rate": row.get("urban_rate"),
            "tourism_revenue_yi": row.get("tourism_revenue_yi"),
            "grain_10k_t": row.get("grain_10k_t"),
            "ranks": {},
            "peers": [],
        })

    # ranks and peers. Every rank is 1 = highest (for growth: 1 = fastest).
    # The cities list is sorted by population and the sort below is stable, so a tie
    # keeps population order -- the same rule the upstream pipeline uses.
    cities.sort(key=lambda c: -(c["population"] or 0))

    def rank_by(key):
        """One rank per city for `key`, descending; ties keep population order."""

        def value(c):
            if key == "gdp_per_capita":
                return c["gdp"] / c["population"] if c.get("gdp") and c.get("population") else None
            if key in ("population", "gdp", "growth"):
                return c.get(key)
            return c["yields"].get(key)

        have = [c for c in cities if value(c) is not None]
        have.sort(key=lambda c: -value(c))  # stable: ties stay in population order
        return {c["id"]: i for i, c in enumerate(have, 1)}

    ranks = {key: rank_by(key) for key in RANK_KEYS}
    for c in cities:
        c["ranks"] = {k: ranks.get(k, {}).get(c["id"]) for k in RANK_KEYS}

    pops = sorted((c["population"] or 0, c["id"]) for c in cities)
    for c in cities:
        p = c["population"] or 1
        scored = sorted(((abs(math.log(p / max(q, 1))), cid) for q, cid in pops if cid != c["id"]))
        c["peers"] = [cid for _, cid in scored[:5]]

    # The City View's fields move out of the map's city list.
    detail = {}
    for c in cities:
        detail[c["id"]] = {k: c.pop(k) for k in DETAIL_FIELDS if k in c}

    # The employment table (where residents work) is its own file: only the detail screens read it.
    # The app fetches it after the first frame, so the map's own data stays small.  The industry order
    # travels with the numbers, so the file says which column is which industry.
    job_rows = {}
    for c in cities:
        jobs = c.get("jobs") or {}
        job_rows[c["id"]] = [int(jobs.get(k) or 0) for k in sc_common.INDUSTRIES]

    write_web("cities.json", [{k: v for k, v in c.items() if k != "jobs"} for c in cities])
    write_web("cities-detail.json", detail)
    write_web("jobs.json", {"industries": list(sc_common.INDUSTRIES), "jobs": job_rows})
    save_interim("_cities", {"cities": cities, "year": YEAR})


def _growth(series):
    """Population change between the first and last year of the series.

    None if either end is missing, or if the rate is outside +/- MAX_GROWTH: a county
    that "grew" by a quarter between two published figures is a data artefact (a
    boundary change or two vintages), not growth -- the same rule as the upstream
    pipeline (pipeline/build/growth.py).
    """
    if not series or len(series) < 2:
        return None
    years = sorted(int(y) for y in series)
    first, last = series[str(years[0])], series[str(years[-1])]
    if not first:
        return None
    rate = last / first - 1
    return round(rate, 4) if abs(rate) <= MAX_GROWTH else None


def _pop_series(row):
    series = {}
    if row.get("pop_2020"):
        series["2020"] = int(row["pop_2020"])
    if row.get("pop_latest"):
        series[str(row.get("pop_year") or YEAR)] = int(row["pop_latest"])
    return series or None


def _gdp_by_industry(va):
    """Three-sector value added (亿元) mapped onto the app's industry keys, in 元.

    The secondary sector is split with the province's mining/manufacturing/
    construction mix and the tertiary sector with its service mix, both
    normalised to the published sector total (see the Almanac rule).
    """
    if not va:
        return None
    out = {}
    if va.get("primary") is not None:
        out["agriculture"] = va["primary"] * 1e8
    if va.get("secondary") is not None:
        for key, share in sc_common.SECONDARY_MIX.items():
            out[key] = va["secondary"] * 1e8 * share
    if va.get("tertiary") is not None:
        mix = sc_common.TERTIARY_MIX
        scale = sum(mix.values()) or 1.0
        for key, share in sc_common.TERTIARY_MIX.items():
            out[key] = va["tertiary"] * 1e8 * share / scale
    return {k: int(round(v)) for k, v in out.items() if v} or None
