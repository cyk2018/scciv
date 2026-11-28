"""states.json — the 21 prefecture-level divisions of Sichuan (the map's regions).

Same economic shape as a city, aggregated from the yearbook and the public
bulletins, plus the land-cover shares of the prefecture's hexes and its
mapped power stations.
"""

from __future__ import annotations

import math

from ..core.store import load_interim, write_web
from . import sc_common
from .sc_geo import grid, prefecture_cells, projection, world

REQUIRES = ["_world", "datav_boundaries", "resources.json"]
PRODUCES = ["states.json"]

YEAR = 2023
# A prefecture that "grew" by more than a quarter between two published figures is a
# data artefact, not growth, so the rate is published as null.
MAX_GROWTH = 0.25


def build() -> None:
    w = world()
    g = grid(w)
    proj = projection(w)
    pref_research = sc_common.load_research("prefectures").get("prefectures", {})
    counties_research = sc_common.load_research("counties").get("counties", {})
    cells_of = prefecture_cells(w)
    resources = None
    try:
        resources = load_interim("_resources")
    except FileNotFoundError:
        resources = None

    states = []
    for i, code in enumerate(w["prefecture_codes"]):
        name = w["prefecture_names"][code]
        code_pref = code
        row = {}
        for key, r in pref_research.items():
            if sc_common.norm_name(r.get("name", key)) == sc_common.norm_name(name) or key == sc_common.norm_name(name):
                row = r
                break
        cells = cells_of.get(i, [])
        va = {}
        for key, field in (("primary", "value_add_primary_yi"), ("secondary", "value_add_secondary_yi"), ("tertiary", "value_add_tertiary_yi")):
            v = row.get(field)
            if v is not None:
                va[key] = float(v)
        if va:
            va["_total"] = sum(va.values())
        emp_sector = {}
        raw = row.get("employment_by_sector") or {}
        for key, names in (("primary", ("第一产业",)), ("secondary", ("第二产业",)), ("tertiary", ("第三产业",))):
            for n in names:
                if raw.get(n) is not None:
                    emp_sector[key] = float(raw[n]) * 10000.0
                    break
        pop = row.get("pop_10k")
        population = int(float(pop) * 10000) if pop else None
        employed = None
        if row.get("employment_10k"):
            employed = float(row["employment_10k"]) * 10000.0
        gdp_yi = row.get("gdp_yi")
        gdp = float(gdp_yi) * 1e8 if gdp_yi is not None else None
        gdp_pc = (gdp / population) if (gdp and population) else None
        tourism_pc = None
        if row.get("tourism_revenue_yi") and population:
            tourism_pc = float(row["tourism_revenue_yi"]) * 1e8 / population
        derived = sc_common.derive_jobs(population, employed, emp_sector, va, tourism_pc, row.get("universities_count"), gdp_pc)
        jobs = {k: int(round(v)) for k, v in derived["jobs"].items()}
        yields = sc_common.yields_from_jobs(jobs, gdp)

        # label anchor: the middle of the prefecture's hexes
        if cells:
            xs = [g.center(*g.col_row(c))[0] for c in cells]
            ys = [g.center(*g.col_row(c))[1] for c in cells]
            label = {"x": round(sum(xs) / len(xs), 1), "y": round(sum(ys) / len(ys), 1), "angle": 0.0, "size": 40.0}
        else:
            label = None

        pop_series = {}
        for ccode, r in counties_research.items():
            if w["county_prefecture"].get(ccode) != code_pref:
                continue
            if r.get("pop_2020"):
                pop_series["2020"] = pop_series.get("2020", 0) + int(r["pop_2020"])
            if r.get("pop_latest"):
                y = str(r.get("pop_year") or YEAR)
                pop_series[y] = pop_series.get(y, 0) + int(r["pop_latest"])
        growth = None
        growth_years = None
        if len(pop_series) > 1:
            ys = sorted(int(y) for y in pop_series)
            first = pop_series[str(ys[0])]
            if first:
                rate = pop_series[str(ys[-1])] / first - 1
                # Outside +/- MAX_GROWTH the change is a data artefact, not growth.
                growth = round(rate, 4) if abs(rate) <= MAX_GROWTH else None
            growth_years = [ys[0], ys[-1]]

        states.append({
            "fips": code,
            "abbr": sc_common.norm_name(name),
            "name": name,
            "population": population,
            "yields": yields,
            "jobs": jobs,
            "employed": int(employed) if employed else int(round(sum(jobs.values()))),
            "median_income": row.get("urban_income_yuan"),
            "median_rent": None,
            "home_value": None,
            "unemployment": row.get("unemployment_rate"),
            "rent_burden": None,
            "gdp": int(gdp) if gdp else None,
            "gdp_year": row.get("gdp_year") or (YEAR if gdp else None),
            "gdp_by_industry": _gdp_by_industry(va),
            "gdp_undisclosed": None,
            "gdp_estimated": None,
            "growth": growth,
            "growth_years": growth_years,
            "urban_rate": row.get("urban_rate"),
            "ranks": {},
            "label": label,
            "land": _land_shares(w, cells),
            "energy": _energy(resources, cells),
            "tourism_revenue_yi": row.get("tourism_revenue_yi"),
            "universities_count": row.get("universities_count"),
            "grain_10k_t": row.get("grain_10k_t"),
            "import_export_yi": row.get("import_export_yi"),
        })

    for key in ("food", "production", "gold", "science", "culture"):
        # Stable sort: a tie keeps the prefecture order of the list, as upstream does.
        ranked = sorted((s for s in states if s["yields"].get(key) is not None), key=lambda s: -(s["yields"][key] or 0))
        for r, s in enumerate(ranked, 1):
            s["ranks"][key] = r
        for s in states:
            s["ranks"].setdefault(key, None)

    write_web("states.json", states)


def _gdp_by_industry(va):
    """Split a prefecture's GDP across the 19 industries (approximation, see the Almanac rule).

    Uses the published three-sector value added; inside the secondary sector the
    province's mining/manufacturing/construction mix, and inside the tertiary
    sector the province's service-industry mix. Null when the sectors are unknown.
    """
    if not va or not va.get("_total"):
        return None
    total = float(va["_total"])
    out = {}
    out["agriculture"] = float(va.get("primary") or 0)
    secondary = float(va.get("secondary") or 0)
    for k, share in sc_common.SECONDARY_MIX.items():
        out[k] = secondary * share
    tertiary = float(va.get("tertiary") or 0)
    mix = sc_common.TERTIARY_MIX
    scale = sum(mix.values()) or 1.0
    for k, share in mix.items():
        out[k] = tertiary * share / scale
    return {k: int(round(v * 1e8)) for k, v in out.items() if v}


def _land_shares(w, cells):
    keys = ("forest", "crop", "pasture", "grass", "shrub", "wetland", "developed")
    out = {}
    for k in keys:
        arr = w["pct"].get(k) or []
        vals = [arr[c] for c in cells if arr[c] is not None]
        out[k] = round(sum(vals) / len(vals) / 100.0, 4) if vals else None
    return out


def _energy(resources, cells):
    if not resources:
        return None
    cellset = set(cells or [])
    units = resources.get("units") or {}
    by_type = {}
    sites = {}
    for item in resources.get("items", []):
        if item.get("cell") not in cellset:
            continue
        t = item.get("type")
        # Only operating capacity is summed: construction and planned projects are
        # drawn as hollow rings but must not inflate a prefecture's installed total.
        if t in ("hydro", "coal_plant", "gas_plant", "wind", "solar") and item.get("status") not in ("operating", None):
            continue
        if t not in by_type:
            by_type[t] = 0
            sites[t] = 0
        sites[t] += 1
        if item.get("value") and units.get(t) == "MW":
            by_type[t] += item["value"]
    return {
        "unit": "MW",
        "total": sum(by_type.values()),
        "by_type": by_type,
        "sites": sites,
        "note": "只统计地图上画出来的在运电站（按每类资源设定的门槛筛选），在建与规划项目不计入；这不是全省的发电装机总量。",
    }
