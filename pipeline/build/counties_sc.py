"""counties.json — the 183 county-level divisions, column-oriented.

This is what the Explorer's county table and the county-level lenses read.
Every column is a published figure or a documented derivation; missing data is
null, never zero.
"""

from __future__ import annotations

from ..core.store import load_interim, write_web
from . import sc_common
from .sc_geo import county_cells, grid, projection, world

REQUIRES = ["_world", "datav_boundaries"]
PRODUCES = ["counties.json"]

VINTAGE = "第七次全国人口普查（2020）、四川统计年鉴 2024/2025 与各市县统计公报"


def build() -> None:
    w = world()
    g = grid(w)
    proj = projection(w)
    bounds = load_interim("datav_boundaries")
    cells_of = county_cells(w)

    def ring_area_km2(rings):
        """Polygon area in km² from lon/lat rings, via the map projection (shoelace)."""
        total = 0.0
        for ring in rings or []:
            pts = [proj(float(a), float(b)) for a, b in ring]
            if len(pts) < 3:
                continue
            acc = 0.0
            for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
                acc += x1 * y2 - x2 * y1
            total += abs(acc) / 2.0
        return total or None
    research = sc_common.load_research("counties").get("counties", {})
    prefecture_codes = w["prefecture_codes"]
    pref_index = {c: i for i, c in enumerate(prefecture_codes)}

    fields = [
        {"key": "geoid", "label": "行政区划代码", "format": "text", "unit": None, "higher_is": "neutral", "source": "datav_boundaries", "description": "国家统计局公布的六位行政区划代码。"},
        {"key": "name", "label": "名称", "format": "text", "unit": None, "higher_is": "neutral", "source": "datav_boundaries", "description": "县市区名称。"},
        {"key": "state", "label": "市州", "format": "text", "unit": None, "higher_is": "neutral", "source": "datav_boundaries", "description": "所属地级市（州）。"},
        {"key": "population", "label": "常住人口", "format": "int", "unit": "人", "higher_is": "neutral", "source": "census_2020", "description": "第七次全国人口普查（2020）常住人口；若有更新的常住人口则取新值。"},
        {"key": "pop_year", "label": "人口年份", "format": "text", "unit": None, "higher_is": "neutral", "source": "census_2020", "description": "上面这个人口数字对应的年份。"},
        {"key": "land_km2", "label": "面积", "format": "km2", "unit": "平方公里", "higher_is": "neutral", "source": "datav_boundaries", "description": "行政区划面积（平方公里）。"},
        {"key": "density", "label": "人口密度", "format": "float", "unit": "人/平方公里", "higher_is": "neutral", "source": "census_2020", "description": "常住人口 ÷ 行政区面积。"},
        {"key": "gdp", "label": "地区生产总值", "format": "money", "unit": "元", "higher_is": "neutral", "source": "sc_yearbook", "description": "县市区当年价格的生产总值（当年价）。"},
        {"key": "gdp_year", "label": "GDP 年份", "format": "text", "unit": None, "higher_is": "neutral", "source": "sc_yearbook", "description": "地区生产总值对应的年份。"},
        {"key": "gdp_per_capita", "label": "人均生产总值", "format": "usd", "unit": "元/人", "higher_is": "good", "source": "sc_yearbook", "description": "地区生产总值 ÷ 常住人口。"},
        {"key": "urban_rate", "label": "城镇化率", "format": "pct", "unit": "0..1", "higher_is": "neutral", "source": "sc_yearbook", "description": "城镇人口占常住人口的比重。"},
        {"key": "grain_10k_t", "label": "粮食产量", "format": "float", "unit": "万吨", "higher_is": "good", "source": "sc_yearbook", "description": "全年粮食总产量。"},
        {"key": "tourism_revenue_yi", "label": "旅游收入", "format": "float", "unit": "亿元", "higher_is": "good", "source": "sc_yearbook", "description": "全年接待游客所实现的旅游收入。"},
        {"key": "forest", "label": "森林覆盖", "format": "pct", "unit": "0..1", "higher_is": "good", "source": "modis_landcover", "description": "格子上 MODIS 陆地覆盖中森林类别的平均占比。"},
        {"key": "crop", "label": "耕地比重", "format": "pct", "unit": "0..1", "higher_is": "neutral", "source": "modis_landcover", "description": "格子上 MODIS 陆地覆盖中耕地类别的平均占比。"},
        {"key": "pasture", "label": "草地比重", "format": "pct", "unit": "0..1", "higher_is": "neutral", "source": "modis_landcover", "description": "格子上草地类别的平均占比。"},
        {"key": "developed", "label": "城镇建设用地", "format": "pct", "unit": "0..1", "higher_is": "neutral", "source": "modis_landcover", "description": "格子上城镇用地类别的平均占比。"},
        {"key": "cell", "label": "地图格子", "format": "int", "unit": None, "higher_is": "neutral", "source": "scciv", "description": "该县市区在地图上的代表格子。"},
    ]

    columns = [f["key"] for f in fields]
    rows = []
    for idx, code in enumerate(w["county_codes"]):
        row = research.get(code, {})
        name = w["county_names"].get(code, code)
        pref_code = w["county_prefecture"].get(code)
        cells = cells_of.get(idx, [])
        pop = row.get("pop_latest") or row.get("pop_2020")
        pop_year = row.get("pop_year") or (2020 if row.get("pop_2020") else None)
        gdp_yi = row.get("gdp_yi")
        gdp = float(gdp_yi) * 1e8 if gdp_yi is not None else None
        feat = bounds["counties"].get(code) or {}
        land_km2 = row.get("area_km2") or row.get("land_km2") or ring_area_km2(feat.get("rings"))
        density = (float(pop) / float(land_km2)) if (pop and land_km2) else None
        cell = cells[0] if cells else None
        pct = w["pct"]
        def share(key):
            vals = [pct[key][c] for c in cells if pct.get(key) and pct[key][c] is not None]
            return round(sum(vals) / len(vals) / 100.0, 4) if vals else None
        rows.append([
            code,
            name,
            w["prefecture_names"].get(pref_code, ""),
            int(pop) if pop else None,
            str(pop_year) if pop_year else None,
            float(land_km2) if land_km2 else None,
            round(density, 1) if density else None,
            int(gdp) if gdp else None,
            str(row.get("gdp_year")) if row.get("gdp_year") else None,
            int(gdp / pop) if (gdp and pop) else None,
            row.get("urban_rate"),
            row.get("grain_10k_t"),
            row.get("tourism_revenue_yi"),
            share("forest"),
            share("crop"),
            share("pasture"),
            share("developed"),
            cell,
        ])

    write_web("counties.json", {"vintage": VINTAGE, "fields": fields, "columns": columns, "rows": rows})
