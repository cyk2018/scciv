"""resources.json — the real sites on the tiles: power stations, mines, airports,
universities, ports and scenic places, each with a published number.

Every type states its own selection rule and unit; the numbers come from the
statistical bulletins, the energy authority and OpenStreetMap.
"""

from __future__ import annotations

from ..core.store import load_interim, save_interim, write_web
from . import sc_common
from .sc_geo import grid, land_cell_for, projection, world

REQUIRES = ["_world", "datav_boundaries", "osm_features"]
PRODUCES = ["resources.json"]

TYPES = [
    {"id": "hydro", "name": "水电站", "category": "energy", "emoji": "💧", "icon": "r-hydro", "color": "#3fa7d6", "unit": "MW",
     "description": "四川省境内装机容量最大的常规水电站，容量为公开的装机容量（MW）。抽水蓄能电站单独标注。", "source": "energy_bulletin"},
    {"id": "coal_plant", "name": "煤电站", "category": "energy", "emoji": "🔥", "icon": "r-coal_plant", "color": "#4a4038", "unit": "MW",
     "description": "燃煤火力发电厂的装机容量（MW）。", "source": "energy_bulletin"},
    {"id": "gas_plant", "name": "燃气电站", "category": "energy", "emoji": "🔥", "icon": "r-gas_plant", "color": "#8a5a3b", "unit": "MW",
     "description": "燃气电厂的装机容量（MW）。", "source": "energy_bulletin"},
    {"id": "wind", "name": "风电场", "category": "energy", "emoji": "🌬️", "icon": "r-wind", "color": "#8fc7d6", "unit": "MW",
     "description": "风电场的装机容量（MW）。", "source": "energy_bulletin"},
    {"id": "solar", "name": "光伏电站", "category": "energy", "emoji": "☀️", "icon": "r-solar", "color": "#d8b84a", "unit": "MW",
     "description": "光伏电站的装机容量（MW）。", "source": "energy_bulletin"},
    {"id": "coal_mine", "name": "煤矿", "category": "mineral", "emoji": "⛏️", "icon": "r-coal_mine", "color": "#4a4038", "unit": "万吨/年",
     "description": "年产量在 100 万吨以上的煤矿，数值是公开的年产能（万吨）。", "source": "mining_bulletin"},
    {"id": "gas_field", "name": "天然气田", "category": "mineral", "emoji": "⛽", "icon": "r-gas_field", "color": "#c9a45c", "unit": "亿立方米/年",
     "description": "页岩气或常规气田的年产量（亿立方米）。", "source": "mining_bulletin"},
    {"id": "iron_mine", "name": "铁矿", "category": "mineral", "emoji": "🧱", "icon": "r-iron_mine", "color": "#8a6a5a", "unit": "万吨/年",
     "description": "铁矿（钒钛磁铁矿等）的年产量或年产能（万吨）。", "source": "mining_bulletin"},
    {"id": "lithium_mine", "name": "锂矿", "category": "mineral", "emoji": "🔋", "icon": "r-lithium_mine", "color": "#9fb6c9", "unit": "万吨/年",
     "description": "锂矿的年产量（万吨锂氧化物当量或矿石量，标注在名称中）。", "source": "mining_bulletin"},
    {"id": "phosphate_mine", "name": "磷矿", "category": "mineral", "emoji": "🧪", "icon": "r-phosphate_mine", "color": "#b8a06a", "unit": "万吨/年",
     "description": "磷矿的年产量（万吨）。", "source": "mining_bulletin"},
    {"id": "salt_mine", "name": "井矿盐", "category": "mineral", "emoji": "🧂", "icon": "r-salt_mine", "color": "#cfd6da", "unit": "万吨/年",
     "description": "井矿盐矿区的年产量（万吨）。自贡、南充是中国的井矿盐之乡。", "source": "mining_bulletin"},
    {"id": "gold_mine", "name": "金矿", "category": "mineral", "emoji": "🥇", "icon": "r-gold_mine", "color": "#d4af37", "unit": "吨/年",
     "description": "岩金矿的年产量（吨）。", "source": "mining_bulletin"},
    {"id": "port", "name": "港口", "category": "trade", "emoji": "⚓", "icon": "r-port", "color": "#4f8ab0", "unit": "万吨",
     "description": "长江上游主要港口的货物吞吐量（万吨），取自年度统计公报。", "source": "port_bulletin"},
    {"id": "airport", "name": "机场", "category": "trade", "emoji": "✈️", "icon": "r-airport", "color": "#7f8fa6", "unit": "万人次",
     "description": "民用机场的年旅客吞吐量（万人次）。", "source": "caac_bulletin"},
    {"id": "university", "name": "高等学校", "category": "knowledge", "emoji": "🎓", "icon": "r-university", "color": "#6f8fd0", "unit": "所",
     "description": "普通高等学校（本科与专科）数量。", "source": "sc_yearbook"},
    {"id": "scenic", "name": "风景名胜", "category": "knowledge", "emoji": "🏞️", "icon": "r-scenic", "color": "#7fae6a", "unit": "处",
     "description": "国家 A 级旅游景区等公开名录中的景区数量。", "source": "tourism_bulletin"},
]

# research key → resource type id
RESOURCE_MAP = {
    "hydro": "hydro",
    "coal_plant": "coal_plant",
    "gas_plant": "gas_plant",
    "wind": "wind",
    "solar": "solar",
    "coal_mine": "coal_mine",
    "gas_field": "gas_field",
    "iron_mine": "iron_mine",
    "lithium_mine": "lithium_mine",
    "phosphate_mine": "phosphate_mine",
    "salt_mine": "salt_mine",
    "gold_mine": "gold_mine",
    "ports": "port",
}

TYPE_BY_ID = {t["id"]: t for t in TYPES}


def _status(unit: str, note: str = "") -> str:
    """Operating / under construction / planned / policy target.

    Read off the published unit string (「在建装机容量」「规划装机容量」) and note,
    so a planned plant is never presented as an operating one.
    """
    text = f"{unit or ''} {note or ''}"
    if "目标" in text or "基数" in text:
        return "target"
    if "在建" in text:
        return "construction"
    if "规划" in text or "核准" in text or "开工" in text:
        return "planned"
    if "已投运" in text or "并网" in text or "装机容量" in text or "在运" in text or "产量" in text:
        return "operating"
    return "unknown"


def _county_lookup(w):
    """County name (normalised) → (code, cell, prefecture name)."""
    out = {}
    for idx, code in enumerate(w["county_codes"]):
        name = w["county_names"][code]
        out[sc_common.norm_name(name)] = code
        out[name] = code
    return out


def _county_at(w, cell: int):
    """County-level id of the county that owns `cell` (None off the map)."""
    if cell is None or cell < 0:
        return None
    idx = w["county"][cell]
    if idx < 0 or idx >= len(w["county_codes"]):
        return None
    return w["county_codes"][idx]


def build() -> None:
    w = world()
    g = grid(w)
    proj = projection(w)
    bounds = load_interim("datav_boundaries")
    osm = load_interim("osm_features")
    research = sc_common.load_research("wonders_resources")
    res = research.get("resources") or {}
    lookup = _county_lookup(w)
    county_centres = {}
    for code, feat in bounds["counties"].items():
        c = feat.get("center")
        if c:
            county_centres[code] = (float(c[0]), float(c[1]))
    prefecture_centres = {}
    for code, feat in bounds["prefectures"].items():
        c = feat.get("center")
        if c:
            prefecture_centres[code] = (float(c[0]), float(c[1]))
    prefecture_by_name = {}
    for code, feat in bounds["prefectures"].items():
        prefecture_by_name[sc_common.norm_name(feat["name"])] = code

    def place_for(county_name, city_name=None):
        """(lon, lat, cell, prefecture, precision) for a named place, best effort.

        A county centre gives a county-level point.  When only the prefecture is
        published (several energy projects), fall back to the prefecture seat and
        label the point as approximate instead of dropping the row.
        """
        for key in (county_name, city_name):
            if not key:
                continue
            code = lookup.get(sc_common.norm_name(key)) or lookup.get(key)
            if code and code in county_centres:
                lon, lat = county_centres[code]
                cell = land_cell_for(g, w, lon, lat)
                return lon, lat, cell, w["county_prefecture"].get(code), "county"
        code = prefecture_by_name.get(sc_common.norm_name(city_name or ""))
        if code and code in prefecture_centres:
            lon, lat = prefecture_centres[code]
            cell = land_cell_for(g, w, lon, lat)
            return lon, lat, cell, code, "prefecture"
        return None

    items = []
    unplaced = []
    for key, type_id in RESOURCE_MAP.items():
        for row in res.get(key) or []:
            if not isinstance(row, dict):
                continue
            place = place_for(row.get("county"), row.get("city"))
            if not place:
                if row.get("value") is not None:
                    unplaced.append({
                        "type": type_id,
                        "name": row.get("name") or "",
                        "city": row.get("city"),
                        "county": row.get("county"),
                        "value": row.get("value"),
                        "unit": row.get("unit"),
                        "year": row.get("year"),
                        "note": row.get("note"),
                        "scope": "province" if (row.get("city") in (None, "四川省")) else "unknown",
                        "status": _status(row.get("unit"), row.get("note")),
                    })
                continue
            lon, lat, cell, pref_code, precision = place
            value = row.get("value")
            if value is None:
                continue
            x, y = proj(lon, lat)
            detail = " · ".join(x for x in [row.get("unit"), (str(row.get("year")) if row.get("year") else None), row.get("note")] if x)
            if precision == "prefecture":
                detail += "（市州驻地近似：来源只公布到市州）"
            items.append({
                "type": type_id,
                "name": row.get("name") or row.get("city") or "",
                "x": round(x, 2),
                "y": round(y, 2),
                "cell": cell,
                "value": value,
                "detail": detail,
                "state": sc_common.norm_name(w["prefecture_names"].get(pref_code, "")),
                # A prefecture-only source locates the project no more precisely than the
                # prefecture seat, so it must not be presented as a fact about the county
                # that happens to contain that seat.
                "cbsa": _county_at(w, cell) if precision == "county" else None,
                "precision": precision,
                "status": _status(row.get("unit"), row.get("note")),
            })

    # Airports and universities from OpenStreetMap (position only; the numbers
    # come from the research files where available).
    airport_numbers = {}
    for row in (res.get("airports") or []):
        airport_numbers[sc_common.norm_name(row.get("name") or "")] = row.get("value")
    for a in osm.get("airports") or []:
        name = a.get("name") or ""
        if not name:
            continue
        lon, lat = a["lon"], a["lat"]
        x, y = proj(lon, lat)
        cell = land_cell_for(g, w, lon, lat)
        pref = w["owner"][cell] if cell >= 0 else -1
        if pref < 0:
            continue  # outside Sichuan: not part of this map
        value = airport_numbers.get(sc_common.norm_name(name))
        items.append({
            "type": "airport",
            "name": name,
            "x": round(x, 2),
            "y": round(y, 2),
            "cell": cell,
            "value": value if value is not None else 1,
            "detail": "位置来自 OpenStreetMap" + ("；吞吐量见统计公报" if value else ""),
            "state": sc_common.norm_name(w["prefecture_names"][w["prefecture_codes"][pref]]) if pref >= 0 else "",
            "cbsa": _county_at(w, cell),
        })

    for c in osm.get("campuses") or []:
        name = c.get("name") or "高等学校"
        lon, lat = c["lon"], c["lat"]
        x, y = proj(lon, lat)
        cell = land_cell_for(g, w, lon, lat)
        pref = w["owner"][cell] if cell >= 0 else -1
        if pref < 0:
            continue  # outside Sichuan: not part of this map
        items.append({
            "type": "university",
            "name": name,
            "x": round(x, 2),
            "y": round(y, 2),
            "cell": cell,
            "value": 1,
            "detail": "位置来自 OpenStreetMap",
            "state": sc_common.norm_name(w["prefecture_names"][w["prefecture_codes"][pref]]) if pref >= 0 else "",
            "cbsa": _county_at(w, cell),
        })

    national = {}
    for t in TYPES:
        vals = [i["value"] for i in items if i["type"] == t["id"]]
        national[t["id"]] = {"count": len(vals), "value": sum(vals) if vals else None, "unit": t["unit"]}
    states_summary = {}
    for i in items:
        st = i.get("state") or ""
        if not st:
            continue
        bucket = states_summary.setdefault(st, {})
        b = bucket.setdefault(i["type"], {"count": 0, "value": 0, "unit": TYPE_BY_ID[i["type"]]["unit"]})
        b["count"] += 1
        b["value"] += i["value"] or 0

    summary = {
        "note": "只统计地图上画出来的地点，每一类资源都有自己的门槛与口径；数值是公开的装机容量、产量或吞吐量。",
        "national": national,
        "states": states_summary,
        "unplaced": unplaced,
        "precision_note": "县名可查的项目落在县行政中心；只公布到市州的项目落在市州驻地，并在明细里标注「市州驻地近似」。",
    }

    doc = {"types": TYPES, "items": items, "summary": summary}
    write_web("resources.json", doc)
    save_interim("_resources", {**doc, "units": {t["id"]: t["unit"] for t in TYPES}})
