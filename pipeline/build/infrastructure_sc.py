"""infrastructure.json — roads, rail, ports and airports of Sichuan.

Roads and rail come from the OpenStreetMap vector tiles: each line is sampled
every 4 km, snapped to hex-centre links, and drawn as hex-to-hex segments.
Ports are the Yangtze river ports in the Ministry of Transport's annual
throughput table; airports are the CAAC 2025 passenger ranking joined to the
OurAirports master list for their true position.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from ..core.store import load_interim, write_web
from . import sc_common
from .sc_geo import grid, projection, world

REQUIRES = ["_world", "osm_features", "datav_boundaries", "cities.json"]
PRODUCES = ["infrastructure.json"]

SAMPLE_KM = 1.5
STITCH_DEG = 0.0015  # ~150 m: vector tiles clip lines at tile edges
SITE_RINGS = 2
ROAD_CLASSES = [{"id": "expressway", "name": "高速公路"}, {"id": "trunk", "name": "国道与主干道"}]
RAIL_TIERS = [{"id": "main", "name": "干线铁路"}, {"id": "secondary", "name": "支线铁路"}]
HUBS = {"L": "大型枢纽机场", "M": "中型枢纽机场", "S": "小型枢纽机场", "N": "非枢纽机场"}

RULES = {
    "roads": "OpenStreetMap 中的 motorway（高速公路）、trunk（国道）与 primary（省道主干）道路，"
             "每 4 公里采样一次并吸附到相邻格子中心的连线上。0 类为 motorway，1 类为 trunk 与 primary。"
             "OpenStreetMap 的道路走向是地图艺术，不是交通量统计。",
    "rail": "OpenStreetMap 中的铁路（rail）线路，每 4 公里采样一次并吸附到格子连线。"
            "OpenStreetMap 只收录了部分铁路，且不含运量数据。",
    "ports": "交通运输部《港口货物、集装箱吞吐量》2024 年全年表中四川省的港口行："
             "泸州港、宜宾港。数值为货物吞吐量（万吨）与集装箱吞吐量（万标准箱）。",
    "airports": "中国民航局《2025 年全国民用运输机场吞吐量排名》中四川省的机场，"
                "位置取自 OurAirports 机场主数据（真实跑道坐标）。吞吐量为 2025 年旅客吞吐量（人次）。",
}

# 2024 年交通运输部港口表：四川全省 4 988 万吨、外贸 165 万吨、集装箱 36 万标准箱。
# 表中列出的四川港口（万吨 / 万标准箱）。
PORT_ROWS = [
    {"id": "luzhou", "name": "泸州港", "tons": 902.0, "containers": 23.0, "lon": 105.4433, "lat": 28.8777},
    {"id": "yibin", "name": "宜宾港", "tons": 957.0, "containers": 12.0, "lon": 104.6226, "lat": 28.7668},
]

# 2025 年民航局吞吐量排名（人次），与 OurAirports 的位置配对。
AIRPORTS = [
    {"id": "TFU", "name": "成都天府国际机场", "city": "成都", "hub": "L", "enplanements": 56686738, "prev": 54905784,
     "cargo_kg": 434634738, "lon": 104.441284, "lat": 30.31252, "iata": "TFU"},
    {"id": "CTU", "name": "成都双流国际机场", "city": "成都", "hub": "L", "enplanements": 33518945, "prev": 32430354,
     "cargo_kg": 735575732, "lon": 103.945966, "lat": 30.558257, "iata": "CTU"},
    {"id": "MIG", "name": "绵阳南郊机场", "city": "绵阳", "hub": "M", "enplanements": 3286383, "prev": 3020074,
     "cargo_kg": 7492756, "lon": 104.740997, "lat": 31.428101, "iata": "MIG"},
    {"id": "LZO", "name": "泸州云龙机场", "city": "泸州", "hub": "M", "enplanements": 2382039, "prev": 2435108,
     "cargo_kg": 7007430, "lon": 105.468407, "lat": 29.030357, "iata": "LZO"},
    {"id": "YBP", "name": "宜宾五粮液机场", "city": "宜宾", "hub": "M", "enplanements": 2091670, "prev": 2092465,
     "cargo_kg": 7611320, "lon": 104.526157, "lat": 28.858431, "iata": "YBP"},
    {"id": "DZH", "name": "达州金垭机场", "city": "达州", "hub": "S", "enplanements": 1143396, "prev": 1364864,
     "cargo_kg": 927243, "lon": 107.435646, "lat": 31.048815, "iata": "DZH"},
    {"id": "NAO", "name": "南充高坪机场", "city": "南充", "hub": "S", "enplanements": 1073038, "prev": 920934,
     "cargo_kg": 2480251, "lon": 106.16415, "lat": 30.798104, "iata": "NAO"},
    {"id": "XIC", "name": "西昌青山机场", "city": "西昌", "hub": "S", "enplanements": 955046, "prev": 970431,
     "cargo_kg": 1022088, "lon": 102.183998, "lat": 27.9891, "iata": "XIC"},
    {"id": "GYS", "name": "广元盘龙机场", "city": "广元", "hub": "S", "enplanements": 595464, "prev": 573302,
     "cargo_kg": 195420, "lon": 105.694571, "lat": 32.390254, "iata": "GYS"},
    {"id": "BZX", "name": "巴中恩阳机场", "city": "巴中", "hub": "S", "enplanements": 563754, "prev": 507804,
     "cargo_kg": 54149, "lon": 106.644872, "lat": 31.73842, "iata": "BZX"},
    {"id": "LZG", "name": "阆中古城机场", "city": "南充", "hub": "S", "enplanements": 213036, "prev": 170354,
     "cargo_kg": 163000, "lon": 106.034417, "lat": 31.50191, "iata": "LZG"},
    {"id": "PZI", "name": "攀枝花保安营机场", "city": "攀枝花", "hub": "N", "enplanements": 167476, "prev": 128175,
     "cargo_kg": 167760, "lon": 101.79852, "lat": 26.54, "iata": "PZI"},
    {"id": "DCY", "name": "稻城亚丁机场", "city": "甘孜", "hub": "N", "enplanements": 89635, "prev": 121392,
     "cargo_kg": 131596, "lon": 100.060317, "lat": 29.31632, "iata": "DCY"},
    {"id": "GZG", "name": "甘孜格萨尔机场", "city": "甘孜", "hub": "N", "enplanements": 53896, "prev": 57755,
     "cargo_kg": 7481, "lon": 99.554167, "lat": 31.7575, "iata": "GZG"},
    {"id": "JZH", "name": "九寨黄龙机场", "city": "阿坝", "hub": "N", "enplanements": 32011, "prev": 95072,
     "cargo_kg": 263, "lon": 103.682222, "lat": 32.853333, "iata": "JZH"},
    {"id": "AHJ", "name": "阿坝红原机场", "city": "阿坝", "hub": "N", "enplanements": 28107, "prev": 30987,
     "cargo_kg": 221000, "lon": 102.35224, "lat": 32.53154, "iata": "AHJ"},
    {"id": "KGT", "name": "甘孜康定机场", "city": "甘孜", "hub": "N", "enplanements": 6430, "prev": 10556,
     "cargo_kg": 2079, "lon": 101.73872, "lat": 30.142464, "iata": "KGT"},
    {"id": "LSG", "name": "乐山机场", "city": "乐山", "hub": None, "enplanements": None, "prev": None,
     "cargo_kg": None, "lon": 103.749218, "lat": 29.438627, "iata": "LSG"},
]


def _axial(grid_obj, cell):
    col, row = grid_obj.col_row(cell)
    return col - (row - (row & 1)) // 2, row


def _from_axial(grid_obj, q, r):
    col = q + (r - (r & 1)) // 2
    if 0 <= col < grid_obj.cols and 0 <= r < grid_obj.rows:
        return grid_obj.index(col, r)
    return -1


def hex_distance(grid_obj, a, b):
    (q1, r1), (q2, r2) = _axial(grid_obj, a), _axial(grid_obj, b)
    return (abs(q1 - q2) + abs(r1 - r2) + abs((q1 + r1) - (q2 + r2))) // 2


def hex_walk(grid_obj, a, b):
    n = hex_distance(grid_obj, a, b)
    if n <= 1:
        return [a, b] if a != b else [a]
    (q1, r1), (q2, r2) = _axial(grid_obj, a), _axial(grid_obj, b)
    out = []
    for i in range(n + 1):
        t = i / n
        x = q1 + (q2 - q1) * t + 1e-6
        z = r1 + (r2 - r1) * t + 1e-6
        y = -x - z
        rx, ry, rz = round(x), round(y), round(z)
        dx, dy, dz = abs(rx - x), abs(ry - y), abs(rz - z)
        if dx > dy and dx > dz:
            rx = -ry - rz
        elif dy <= dz:
            rz = -rx - ry
        c = _from_axial(grid_obj, rx, rz)
        if c >= 0 and (not out or out[-1] != c):
            out.append(c)
    return out


def sample_cells(grid_obj, pts, keep=None):
    runs, run = [], []

    def add(x, y):
        nonlocal run
        if keep is not None and not keep(x, y):
            if len(run) > 1:
                runs.append(run)
            run = []
            return
        c = grid_obj.cell_at(x, y)
        if c < 0:
            return
        if not run or run[-1] != c:
            run.append(c)

    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        steps = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / SAMPLE_KM))
        for i in range(steps):
            t = i / steps
            add(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
    if pts:
        add(*pts[-1])
    if len(run) > 1:
        runs.append(run)
    return runs


def straighten(grid_obj, run):
    out = []
    for c in run:
        while len(out) >= 2 and c in grid_obj.neighbours(out[-2]):
            out.pop()
        if not out or out[-1] != c:
            out.append(c)
    return out


def links_of(grid_obj, run):
    out = []
    walk = [run[0]]
    for a, b in zip(run, run[1:]):
        walk.extend(hex_walk(grid_obj, a, b)[1:])
    walk = straighten(grid_obj, walk)
    for a, b in zip(walk, walk[1:]):
        for u, v in zip(hex_walk(grid_obj, a, b), hex_walk(grid_obj, a, b)[1:]):
            if u != v:
                out.append((u, v) if u < v else (v, u))
    return out


def _pt_key(lon, lat, q=5):
    return (round(lon, q), round(lat, q))


def stitch(features, key_of):
    """Join tile-clipped fragments of one road or rail line back into whole lines.

    The OpenFreeMap tiles cut every line at each tile edge, so a highway arrives as
    hundreds of 1-2 km pieces.  Fragments that share an endpoint (within STITCH_DEG)
    and the same `key_of` are chained end to end.
    """
    groups = defaultdict(list)
    for f in features:
        pts = f.get("pts") or []
        if len(pts) >= 2:
            groups[key_of(f)].append(pts)

    def close(a, b):
        return abs(a[0] - b[0]) <= STITCH_DEG and abs(a[1] - b[1]) <= STITCH_DEG

    out = []
    for key, frags in groups.items():
        pool = [list(p) for p in frags]
        # endpoint index: rounded point -> fragment indices touching it
        while pool:
            cur = pool.pop()
            changed = True
            while changed:
                changed = False
                for i in range(len(pool) - 1, -1, -1):
                    cand = pool[i]
                    if close(cur[-1], cand[0]):
                        cur = cur + cand[1:]
                    elif close(cur[-1], cand[-1]):
                        cur = cur + list(reversed(cand))[1:]
                    elif close(cur[0], cand[-1]):
                        cur = cand[:-1] + cur
                    elif close(cur[0], cand[0]):
                        cur = list(reversed(cand))[:-1] + cur
                    else:
                        continue
                    pool.pop(i)
                    changed = True
            out.append((key, cur))
    return out


def build_roads(grid_obj, proj, owner, osm):
    cls_of = defaultdict(lambda: 9)
    names = defaultdict(Counter)
    lines = stitch(osm["roads"], lambda f: (f.get("id") or (f.get("highway"), f.get("ref") or "", f.get("name") or ""), f.get("highway"), f.get("ref") or "", f.get("name") or ""))
    for (_fid, hw, ref, name), pts_ll in lines:
        cls = 0 if hw == "motorway" else 1
        name = (ref or name or "").strip() or None
        pts = [proj(lon, lat) for lon, lat in pts_ll]
        if len(pts) < 2:
            continue
        for run in sample_cells(grid_obj, pts):
            for a, b in links_of(grid_obj, run):
                if owner[a] < 0 and owner[b] < 0:
                    continue
                if owner[a] == -2 or owner[b] == -2:
                    continue
                if cls < cls_of[(a, b)]:
                    cls_of[(a, b)] = cls
                    names[(a, b)].clear()
                if cls == cls_of[(a, b)] and name:
                    names[(a, b)][name] += 1
    roads = []
    for (a, b), cls in sorted(cls_of.items()):
        nm = names[(a, b)].most_common(1)[0][0] if names[(a, b)] else None
        roads.append([a, b, cls, nm])
    return roads


def build_rail(grid_obj, proj, owner, osm):
    tier_of = {}
    lines = stitch(osm["rail"], lambda f: (f.get("id") or ("rail", f.get("name") or ""),))
    for _key, pts_ll in lines:
        pts = [proj(lon, lat) for lon, lat in pts_ll]
        if len(pts) < 2:
            continue
        for run in sample_cells(grid_obj, pts):
            for a, b in links_of(grid_obj, run):
                if owner[a] == -2 or owner[b] == -2 or (owner[a] < 0 and owner[b] < 0):
                    continue
                tier_of[(a, b)] = 0
    return [[a, b, t] for (a, b), t in sorted(tier_of.items())]


def build() -> None:
    w = world()
    g = grid(w)
    proj = projection(w)
    owner = w["owner"]
    osm = load_interim("osm_features")
    bounds = load_interim("datav_boundaries")

    roads = build_roads(g, proj, owner, osm)
    rail = build_rail(g, proj, owner, osm)

    county_centres = {}
    for code, feat in bounds["counties"].items():
        c = feat.get("center")
        if c:
            county_centres[code] = (float(c[0]), float(c[1]))

    def place(lon, lat):
        x, y = proj(lon, lat)
        cell = g.cell_at(x, y)
        if cell < 0:
            return None
        if owner[cell] < 0:
            seen, frontier = {cell}, [cell]
            found = -1
            for _ in range(SITE_RINGS):
                ring = [n for c in frontier for n in g.neighbours(c) if n not in seen]
                ring = list(dict.fromkeys(ring))
                seen.update(ring)
                land = [n for n in ring if owner[n] >= 0]
                if land:
                    found = min(land, key=lambda n: math.dist(g.center(*g.col_row(n)), (x, y)))
                    break
                frontier = ring
            if found < 0:
                return None
            cell = found
        ci = w["county"][cell]
        code = w["county_codes"][ci] if ci >= 0 else None
        return {"x": round(x, 1), "y": round(y, 1), "cell": cell, "county": code,
                "cbsa": code, "state": sc_common.norm_name(w["prefecture_names"].get(w["county_prefecture"].get(code), ""))}

    ports = []
    for i, p in enumerate(PORT_ROWS):
        at = place(p["lon"], p["lat"])
        if at is None:
            continue
        ports.append({
            "id": p["id"], "name": p["name"], "type": "inland", "rank": i + 1,
            "tons": int(p["tons"] * 10000), "domestic": None, "foreign": None,
            "imports": None, "exports": None, "containers_teu": int(p["containers"] * 10000),
            "year": 2024, **at,
        })

    airports = []
    for a in AIRPORTS:
        at = place(a["lon"], a["lat"])
        if at is None:
            continue
        airports.append({
            "id": a["id"], "name": a["name"], "city": a["city"], "hub": a["hub"],
            "enplanements": a["enplanements"], "enplanements_prev": a["prev"],
            "cargo_kg": a["cargo_kg"], "year": 2025, **at,
        })
    airports.sort(key=lambda a: -(a["enplanements"] or 0))

    write_web("infrastructure.json", {
        "version": 1,
        "vintage": {
            "roads": "OpenStreetMap（OpenFreeMap 2025-01-22 星球构建）",
            "rail": "OpenStreetMap（OpenFreeMap 2025-01-22 星球构建）",
            "ports": "交通运输部《港口货物、集装箱吞吐量》2024 年全年",
            "airports": "中国民航局 2025 年全国民用运输机场吞吐量排名；坐标来自 OurAirports",
        },
        "sources": ["osm_features", "datav_boundaries"],
        "rules": RULES,
        "road_classes": ROAD_CLASSES,
        "rail_tiers": RAIL_TIERS,
        "hubs": HUBS,
        "roads": roads,
        "rail": rail,
        "ports": ports,
        "airports": airports,
    })

    road_cells = {c for a, b, *_ in roads for c in (a, b) if owner[c] >= 0}
    rail_cells = {c for a, b, _ in rail for c in (a, b) if owner[c] >= 0}
    land = sum(1 for o in owner if o >= 0)
    n0 = sum(1 for r in roads if r[2] == 0)
    print("    roads: %d 高速 + %d 主干 links on %d of %d land hexes; rail: %d links on %d hexes; %d ports, %d airports"
          % (n0, len(roads) - n0, len(road_cells), land, len(rail), len(rail_cells), len(ports), len(airports)))


def check(web_dir) -> list:
    web_dir = Path(web_dir)
    p = web_dir / "infrastructure.json"
    if not p.exists():
        return [("NOTE", "infrastructure.json: missing (optional, skipped)")]
    out = []
    bad = lambda m: out.append(("FAIL", "infrastructure.json: " + m))  # noqa: E731
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [("FAIL", "infrastructure.json: invalid JSON (%s)" % exc)]
    for key in ("version", "vintage", "sources", "road_classes", "rail_tiers", "roads", "rail", "ports", "airports"):
        if key not in doc:
            bad("missing %r" % key)
    if out:
        return out
    wpath = web_dir / "world.json"
    if not wpath.exists():
        return out + [("NOTE", "infrastructure.json: world.json unavailable, cell checks skipped")]
    world_doc = json.loads(wpath.read_text(encoding="utf-8"))
    n = world_doc["grid"]["cols"] * world_doc["grid"]["rows"]
    owner = world_doc.get("owner") or []
    for key in ("roads", "rail"):
        links = doc[key]
        seen = set()
        bad_links = []
        for link in links:
            if not isinstance(link, list) or len(link) < 3:
                bad_links.append(link)
                continue
            a, b = link[0], link[1]
            if not (0 <= a < b < n):
                bad_links.append(link)
                continue
            if (a, b) in seen:
                bad_links.append(link)
            seen.add((a, b))
            if len(owner) == n and owner[a] < 0 and owner[b] < 0:
                bad_links.append(link)
        if bad_links:
            bad("%s: %d invalid links" % (key, len(bad_links)))
        else:
            cells = {c for link in links for c in link[:2]}
            out.append(("PASS", "infrastructure.json %s: %d links on %d hexes" % (key, len(links), len(cells))))
    for key in ("ports", "airports"):
        for s in doc[key]:
            c = s.get("cell")
            if not isinstance(c, int) or not 0 <= c < n or (len(owner) == n and owner[c] < 0):
                bad("%s %r: cell %r is not Sichuan land" % (key, s.get("id"), c))
    out.append(("NOTE", "infrastructure.json: %d ports, %d airports" % (len(doc["ports"]), len(doc["airports"]))))
    return out
