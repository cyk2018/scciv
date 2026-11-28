"""The map: hex grid, land and water, relief, land cover, prefectures, counties, rivers.

Also saves the interim "_world" (grid, projection and the per-cell arrays) so
the other builders can drop their data onto the same hexes.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from ..core.geo import Albers, MapProjection, Shape, ShapeIndex
from ..core.hexgrid import SQRT3, HexGrid, hex_lattice
from ..core.paths import RAW
from ..core.rasters import Igbp, Terrarium
from ..core.store import load_interim, save_interim, write_web

REQUIRES = ["datav_boundaries", "terrain_tiles", "gibs_landcover", "osm_features"]
PRODUCES = ["_world", "world.json"]

HEX_RADIUS_KM = 20.0
MARGIN_KM = 60.0
SAMPLE_STEP_KM = 1.1

# Cell owner codes (besides prefecture index >= 0)
WATER, FOREIGN = -1, -2

PROJ = Albers(lat1=28.0, lat2=34.0, lat0=30.0, lon0=104.0)

LAND, OCEAN, COAST, LAKE = range(4)
WATER_TABLE = [
    {"id": LAND, "name": "陆地"},
    {"id": OCEAN, "name": "海洋", "color": "#1b4266", "rule": "四川省为内陆省份，没有海洋。"},
    {"id": COAST, "name": "海岸", "color": "#2d6d97", "rule": "四川省为内陆省份，没有海岸。"},
    {
        "id": LAKE,
        "name": "湖泊与水库",
        "color": "#3a80b0",
        "rule": "格子内 40% 以上的采样点落在 MODIS 陆地覆盖的「水体」类（17）中才算湖泊；"
        "长江等河流本身以线条绘制，不占格子。",
    },
]
WATER_NOTE = (
    "格子是否算陆地，由行政边界（DataV.GeoAtlas）决定：采样点落在四川省内即为四川省陆地，"
    "落在邻省境内为邻省（画成 40% 不透明的“境外”），其余为空白。"
    "湖泊与水库按 MODIS 陆地覆盖的水体类别判定。"
)

FLAT, HILLS, MOUNTAINS, PEAKS = range(4)
RELIEF_TABLE = [
    {"id": FLAT, "name": "平原", "rule": "格内高程标准差小于 60 米。"},
    {"id": HILLS, "name": "丘陵", "rule": "格内高程标准差不小于 60 米。"},
    {"id": MOUNTAINS, "name": "山地", "rule": "格内高程标准差不小于 220 米，或平均高程不小于 2,000 米。"},
    {"id": PEAKS, "name": "高山", "rule": "格内平均高程不小于 4,500 米（川西高原的雪线带）。"},
]
RELIEF_NOTE = (
    "高程来自 SRTM（AWS terrarium 瓦片，zoom 8，约 550 米/像素），"
    "每个格子按约 1.1 公里的网格取样后统计。若格子内较低的 60% 采样点都在 400 米以下且高差不足 60 米，"
    "则按谷底处理，地貌等级下调一级。"
)

URBAN_MIN_PCT = 30
COVER = [
    (1, "forest_deciduous", "落叶阔叶林", "#4f7a35", [3, 4], "落叶林（3 落叶针叶林、4 落叶阔叶林）占比最大。"),
    (2, "forest_evergreen", "常绿针叶林", "#2f5a3a", [1, 2], "常绿针叶林（1、2）占比最大。"),
    (3, "forest_mixed", "针阔混交林", "#43703f", [5], "混交林（5）占比最大。"),
    (4, "scrub", "灌丛与疏林", "#c9b07a", [6, 7, 8], "灌丛（6、7）与疏林（8）占比最大。"),
    (5, "grassland", "草地", "#a9b35a", [9, 10], "稀树草原（9）与草地（10）占比最大。"),
    (6, "pasture", "牧场", "#8fb04e", [], "MODIS IGBP 分类没有牧场类别，牧场归入草地。"),
    (7, "cropland", "耕地", "#c2b84e", [12, 14], "耕地（12）与耕地/自然镶嵌（14）占比最大。"),
    (8, "wetland", "湿地", "#4f8a6e", [11], "永久湿地（11）占比最大。"),
    (9, "urban", "城镇", "#8a8378", [13], "城镇用地（13）达到格内陆地采样点的 30% 以上。"),
    (10, "barren", "裸岩与荒地", "#bfae95", [16], "裸岩荒地（16）占比最大。"),
    (11, "ice", "冰雪", "#e8eef2", [15], "永久冰雪（15）占比最大。"),
]
COVER_NOTE = (
    "来自 MODIS 组合 L3 IGBP 陆地覆盖（NASA GIBS，2024 年，地理坐标 500 米级瓦片），"
    "在每个格子上按约 1.1 公里取样；水体（17）不计入陆地份额。城镇的判定用的是取样点占比，"
    "与图上其余比例一样取整到百分数。"
)
GROUPS = {
    "forest": (1, 2, 3, 4, 5),
    "crop": (12, 14),
    "grass": (9, 10),
    "shrub": (6, 7, 8),
    "wetland": (11,),
    "developed": (13,),
}
FOREST_ID = {1: 2, 2: 2, 3: 1, 4: 1, 5: 3}
GROUP_ID = {"scrub": 4, "shrub": 4, "grass": 5, "crop": 7, "wetland": 8, "developed": 9}
URBAN_ID = 9
PCT = {
    "forest": (1, 2, 3, 4, 5),
    "crop": (12, 14),
    "pasture": (),
    "grass": (9, 10),
    "shrub": (6, 7, 8),
    "wetland": (11,),
    "developed": (13,),
}

# IGBP class -> land-cover id
IGBP_TO_COVER = {
    1: 2, 2: 2, 3: 1, 4: 1, 5: 3, 6: 4, 7: 4, 8: 4, 9: 5, 10: 5,
    11: 8, 12: 7, 13: 9, 14: 7, 15: 11, 16: 10,
}
WATER_CLASS = 17


def classify_relief(mean: float, std: float) -> int:
    if mean >= 4500:
        return PEAKS
    if std >= 220 or mean >= 2000:
        return MOUNTAINS
    if std >= 60:
        return HILLS
    return FLAT


def is_valley_floor(samples: list[float]) -> bool:
    """True when the lower 60% of a hex's samples is flat lowland (within 60 m, under 400 m)."""
    if len(samples) < 6:
        return False
    v = sorted(samples)
    lo = v[: max(3, int(len(v) * 0.6))]
    return lo[-1] < 400 and lo[-1] - lo[0] < 60


def dominant_cover(counts: Counter, land: int) -> int:
    if not land:
        return 0
    if round(100 * counts[13] / land) >= URBAN_MIN_PCT:
        return URBAN_ID
    best, best_n = None, 0
    for g, classes in GROUPS.items():
        n = sum(counts[c] for c in classes)
        if n > best_n:
            best, best_n = g, n
    if best is None:
        return 0
    if best == "forest":
        return FOREST_ID[max((1, 2, 3, 4, 5), key=lambda c: counts[c])]
    return GROUP_ID[best]


def _project_shape(rings: list[list[tuple[float, float]]], proj: MapProjection) -> Shape:
    out = []
    for ring in rings:
        out.append([proj(lon, lat) for lon, lat in ring])
    return Shape(out)


def _abbr(name: str) -> str:
    for suffix in ("藏族羌族自治州", "藏族自治州", "彝族自治州", "回族自治州", "苗族自治州", "自治州", "地区", "市"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return name[:3] or name


def build() -> None:
    bounds = load_interim("datav_boundaries")
    terrain_meta = load_interim("terrain_tiles")
    cover_meta = load_interim("gibs_landcover")
    osm = load_interim("osm_features")

    # --- projection ------------------------------------------------------
    province_rings = bounds["province"]["rings"]
    xs, ys = [], []
    for ring in province_rings:
        for lon, lat in ring:
            x, y = PROJ(lon, lat)
            xs.append(x)
            ys.append(y)
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    proj = MapProjection(min_x=min_x, max_y=max_y, margin=MARGIN_KM, projection=PROJ)
    width = (max_x - min_x) + 2 * MARGIN_KM
    height = (max_y - min_y) + 2 * MARGIN_KM
    grid = HexGrid.covering(width, height, HEX_RADIUS_KM)

    # --- shapes ----------------------------------------------------------
    prefecture_codes = sorted(bounds["prefectures"])
    prefecture_names = {c: bounds["prefectures"][c]["name"] for c in prefecture_codes}
    prefecture_shapes = [_project_shape(bounds["prefectures"][c]["rings"], proj) for c in prefecture_codes]
    prefecture_index = ShapeIndex(prefecture_shapes, cell_km=50.0)

    county_codes = sorted(bounds["counties"])
    county_names = {c: bounds["counties"][c]["name"] for c in county_codes}
    county_prefecture = {c: bounds["counties"][c].get("prefecture") for c in county_codes}
    county_shapes = [_project_shape(bounds["counties"][c]["rings"], proj) for c in county_codes]
    county_index = ShapeIndex(county_shapes, cell_km=50.0)

    neighbour_shapes = [_project_shape(v["rings"], proj) for v in bounds["neighbours"].values()]
    neighbour_index = ShapeIndex(neighbour_shapes, cell_km=100.0)

    # --- rasters ---------------------------------------------------------
    terr = Terrarium(RAW / "terrain_tiles" / "terrarium", terrain_meta["zoom"])
    igbp = Igbp(RAW / "gibs_landcover" / "igbp", cover_meta["level"])
    rgb_class = _colormap_classes()

    # --- per-cell sampling ----------------------------------------------
    lattice = hex_lattice(HEX_RADIUS_KM, SAMPLE_STEP_KM)
    owner = [-1] * grid.size
    county = [-1] * grid.size
    elev = [-4000] * grid.size
    elev_max = [0] * grid.size
    water = [0] * grid.size
    relief = [0] * grid.size
    cover = [0] * grid.size
    pct = {k: [0] * grid.size for k in PCT}
    county_samples: list[list[int]] = [[] for _ in range(grid.size)]
    cell_samples: list[int] = [0] * grid.size

    for idx in range(grid.size):
        col, row = grid.col_row(idx)
        cx, cy = grid.center(col, row)
        # --- ownership: the centre and the six hex corners decide which
        # prefecture (and county) owns the cell.
        own_points = [(cx, cy)] + [
            (cx + HEX_RADIUS_KM * math.cos(math.radians(60 * k - 30)),
             cy + HEX_RADIUS_KM * math.sin(math.radians(60 * k - 30)))
            for k in range(6)
        ]
        pref_votes = Counter()
        county_votes = Counter()
        sc_points = 0
        neighbour_points = 0
        counties_hit: set[int] = set()
        for px, py in own_points:
            p = prefecture_index.locate(px, py)
            if p >= 0:
                pref_votes[p] += 1
                sc_points += 1
                c = county_index.locate(px, py)
                if c >= 0:
                    county_votes[c] += 1
                    counties_hit.add(c)
            elif neighbour_index.locate(px, py) >= 0:
                neighbour_points += 1

        if pref_votes and sc_points * 2 >= len(own_points):
            owner[idx] = pref_votes.most_common(1)[0][0]
        elif neighbour_points or sc_points:
            owner[idx] = FOREIGN
        if county_votes and owner[idx] >= 0:
            # Only counties inside the winning prefecture may own the hex: the
            # county layer is finer than the hex, so a corner sample can fall in
            # a neighbouring county across a prefecture line.
            pref_code = prefecture_codes[owner[idx]]
            local = {c: n for c, n in county_votes.items()
                     if county_prefecture.get(county_codes[c]) == pref_code}
            if local:
                county[idx] = max(local.items(), key=lambda kv: (kv[1], -kv[0]))[0]

        if not (sc_points or neighbour_points):
            continue  # nothing of ours here

        samples = []
        classes = Counter()
        land_pts = 0
        water_pts = 0
        for dx, dy in lattice:
            px, py = cx + dx, cy + dy
            lon, lat = proj.inverse(px, py)
            z = terr.elevation(lon, lat)
            if z is None:
                continue
            rgb = igbp.rgb_at(lon, lat)
            cls = rgb_class.get(rgb) if rgb else None
            if cls == WATER_CLASS:
                water_pts += 1
                continue
            if cls:
                classes[cls] += 1
            land_pts += 1
            samples.append(z)

        cell_samples[idx] = land_pts
        county_samples[idx] = sorted(counties_hit)
        if not samples:
            continue
        mean = sum(samples) / len(samples)
        std = math.sqrt(sum((s - mean) ** 2 for s in samples) / len(samples))
        elev[idx] = int(round(mean))
        elev_max[idx] = int(round(max(samples)))
        rel = classify_relief(mean, std)
        if rel > FLAT and is_valley_floor(samples):
            rel -= 1
        relief[idx] = rel
        if land_pts and water_pts >= 0.4 * (land_pts + water_pts):
            water[idx] = LAKE
            owner[idx] = -1
            county[idx] = -1
            cover[idx] = 0
            continue
        cover[idx] = dominant_cover(classes, land_pts)
        for key, class_list in PCT.items():
            if not class_list:
                continue
            n = sum(classes[c] for c in class_list)
            pct[key][idx] = int(round(100 * n / land_pts)) if land_pts else 0

    # --- rivers ----------------------------------------------------------
    # Vector tiles follow every bend at metre-level precision.  Map art only
    # needs the course, so retain points at least 4 km apart; this keeps the
    # 120 largest named rivers crisp but light enough for a first frame.
    rivers = []
    for r in osm["rivers"]:
        raw_pts = [proj(lon, lat) for lon, lat in r["pts"]]
        if len(raw_pts) < 2:
            continue
        length = sum(math.dist(a, b) for a, b in zip(raw_pts, raw_pts[1:]))
        if length < 25.0:
            continue
        pts = [raw_pts[0]]
        for p in raw_pts[1:-1]:
            if math.dist(pts[-1], p) >= 4.0:
                pts.append(p)
        if pts[-1] != raw_pts[-1]:
            pts.append(raw_pts[-1])
        rivers.append({"name": r["name"] or "无名河", "pts": [c for p in pts for c in p], "length": length})
    rivers.sort(key=lambda r: -r["length"])
    rivers = rivers[:90]
    for i, r in enumerate(rivers):
        r["rank"] = i + 1
        del r["length"]

    # --- output ----------------------------------------------------------
    states = [
        {"fips": code, "abbr": _abbr(prefecture_names[code]), "name": prefecture_names[code]}
        for code in prefecture_codes
    ]
    counties = [{"geoid": code, "name": county_names[code]} for code in county_codes]

    save_interim(
        "_world",
        {
            "vintage": "Sichuan hex map (20 km hexes)",
            "grid": grid.to_dict(),
            "width": width,
            "height": height,
            "margin": MARGIN_KM,
            "projection": {"type": "albers", "lat1": 28.0, "lat2": 34.0, "lat0": 30.0, "lon0": 104.0,
                           "min_x": min_x, "max_y": max_y},
            "owner": owner,
            "county": county,
            "elev": elev,
            "elev_max": elev_max,
            "water": water,
            "relief": relief,
            "cover": cover,
            "pct": pct,
            "county_samples": county_samples,
            "cell_samples": cell_samples,
            "prefecture_codes": prefecture_codes,
            "county_codes": county_codes,
            "prefecture_names": prefecture_names,
            "county_names": county_names,
            "county_prefecture": {c: bounds["counties"][c]["prefecture"] for c in county_codes},
        },
    )

    write_web(
        "world.json",
        {
            "version": 2,
            "grid": grid.to_dict(),
            "width": width,
            "height": height,
            "margin": MARGIN_KM,
            "projection": {"type": "albers", "lat1": 28.0, "lat2": 34.0, "lat0": 30.0, "lon0": 104.0,
                           "min_x": min_x, "max_y": max_y},
            "owner": owner,
            "county": county,
            "elev": elev,
            "elev_max": elev_max,
            "water": water,
            "relief": relief,
            "cover": cover,
            "pct": pct,
            "tables": {
                "water": WATER_TABLE,
                "relief": RELIEF_TABLE,
                "cover": [
                    {"id": cid, "key": key, "name": name, "color": color, "igbp": igbp_classes, "rule": rule}
                    for cid, key, name, color, igbp_classes, rule in COVER
                ],
                "notes": {
                    "water": WATER_NOTE,
                    "relief": RELIEF_NOTE,
                    "cover": COVER_NOTE,
                },
            },
            "states": states,
            "counties": counties,
            "rivers": rivers,
        },
    )


_COLORMAP = None


def _colormap_classes() -> dict:
    """RGB -> IGBP class, from the GIBS colour map saved with the land-cover tiles."""
    global _COLORMAP
    if _COLORMAP is not None:
        return _COLORMAP
    import xml.etree.ElementTree as ET

    from ..core.paths import RAW

    path = RAW / "gibs_landcover" / "colormap.xml"
    table: dict[tuple[int, int, int], int] = {}
    if path.exists():
        root = ET.fromstring(path.read_text(encoding="utf-8"))
        for entry in root.iter("ColorMapEntry"):
            rgb = entry.get("rgb")
            src = entry.get("sourceValue")
            if not rgb or not src:
                continue
            r, g, b = (int(v) for v in rgb.split(","))
            for part in src.split(","):
                part = part.strip()
                if part.isdigit():
                    table[(r, g, b)] = int(part)
    _COLORMAP = table
    return table
