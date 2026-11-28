"""trade.json — freight corridors between the 21 prefecture-level divisions of Sichuan.

Sichuan publishes no origin-destination freight table, so this file is explicitly a **constructed
schematic**: a gravity model over published indicators (GDP, secondary industry value added,
imports+exports, retail sales and road length) scaled by distance. The file says so in `rule` and
`path_note`, and the values are labelled as constructed estimates everywhere they appear. The paths
follow the road links of infrastructure.json (Dijkstra over expressways and trunk roads), and fall
back to a straight hex walk where the road network does not connect.
"""

from __future__ import annotations

import heapq
import json
import math
from pathlib import Path

from ..core.store import load_interim, write_web
from . import sc_common
from .infrastructure_sc import hex_distance, hex_walk
from .sc_geo import grid, world

REQUIRES = ["_world", "cities.json", "states.json", "infrastructure.json"]
PRODUCES = ["trade.json"]

N_ROUTES = 40
MIN_KM = 40.0

MODES = [
    {"id": "truck", "name": "公路"},
    {"id": "rail", "name": "铁路"},
    {"id": "water", "name": "水运"},
    {"id": "air", "name": "航空"},
    {"id": "multiple", "name": "多式联运"},
    {"id": "pipeline", "name": "管道"},
    {"id": "other", "name": "其他"},
]
MODE_ORDER = [m["id"] for m in MODES]

COMMODITIES = {
    "01": "电子信息与装备",
    "02": "食品饮料",
    "03": "化工与新材料",
    "04": "能源与电力",
    "05": "矿产与建材",
    "06": "轻工与纺织",
    "07": "农产品",
    "08": "医药健康",
    "09": "综合货物",
}

RULE = (
    "四川没有公开的起讫点货运调查，因此本文件是按公开指标**构造的示意流量**，不是实测 OD 数据。"
    "做法：以各市州的地区生产总值、第二产业增加值、进出口总额、社会消费品零售总额和公路里程构造「经济规模 × 距离衰减」的引力模型"
    "（流量 ∝ 规模i × 规模j ÷ 距离^1.1），两方向相加后取最大的 40 对市州；再把 40 条通道的合计校准到全省 GDP 的 8%"
    "（一个明确写出的假设，用来把无量纲的引力值换成可读的金额），运输方式按距离与是否沿江、是否有铁路、是否有机场分配货值份额，"
    "商品构成按两市的产业结构抽取。数值只用于表达相对强弱，不能当作统计数字引用。"
)

PATH_NOTE = (
    "路径是画线辅助，不是货运实际走线：沿 infrastructure.json 的高速公路与国道最短路（每段按等级计价）连接两个市州的锚点城市；"
    "公路网不连通时退化为直线六边形行走。"
)

SHARE_DIST = 1.1
EXPORT_WEIGHT = 1.0


def _anchor_cells(cities):
    """Prefecture code → (cell, x, y, population, city id) of its largest city."""
    by_pref = {}
    for c in cities:
        pref = c["id"][:4] + "00"
        pop = c.get("population") or 0
        if pref not in by_pref or pop > by_pref[pref][3]:
            by_pref[pref] = (c.get("cell"), c.get("x"), c.get("y"), pop, c["id"])
    return by_pref


def _road_graph(w, infra, g):
    """Adjacency over road links: cost per hex step (expressway 1, trunk 2.2)."""
    adj = {}
    for a, b, cls, *_rest in infra.get("roads") or []:
        cost = 1.0 if cls == 0 else 2.2
        adj.setdefault(a, []).append((b, cost))
        adj.setdefault(b, []).append((a, cost))
    return adj


def _dijkstra(adj, start):
    dist = {start: 0.0}
    prev = {}
    pq = [(0.0, start)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, math.inf):
            continue
        for v, cost in adj.get(u, ()):
            nd = d + cost
            if nd < dist.get(v, math.inf):
                dist[v] = nd
                prev[v] = u
                heapq.heappush(pq, (nd, v))
    return dist, prev


def _path(adj, g, a, b):
    if a < 0 or b < 0:
        return hex_walk(g, a, b) if a >= 0 and b >= 0 else []
    dist, prev = _dijkstra(adj, a)
    if b not in dist:
        return hex_walk(g, a, b)
    out = [b]
    while out[-1] != a:
        nxt = prev.get(out[-1])
        if nxt is None:
            return hex_walk(g, a, b)
        out.append(nxt)
    out.reverse()
    # Simplify collinear runs of road steps: keep every cell (the renderer smooths).
    return out


def build() -> None:
    w = world()
    g = grid(w)
    cities = json.loads((Path("web/data/cities.json")).read_text(encoding="utf-8"))
    states = json.loads((Path("web/data/states.json")).read_text(encoding="utf-8"))
    infra = json.loads((Path("web/data/infrastructure.json")).read_text(encoding="utf-8"))
    pref_research = sc_common.load_research("prefectures").get("prefectures", {})

    pref_of = {s["fips"]: s for s in states}
    rows = {}
    for code, s in pref_of.items():
        row = {}
        for key, r in pref_research.items():
            if sc_common.norm_name(r.get("name", key)) == sc_common.norm_name(s["name"]) or key == sc_common.norm_name(s["name"]):
                row = r
                break
        rows[code] = row

    def num(code, field, default=0.0):
        v = rows.get(code, {}).get(field)
        try:
            return float(v)
        except (TypeError, ValueError):
            return default

    # Road length per prefecture (from its own cities' footprints).
    road_cells = {}
    for a, b, cls, *_rest in infra.get("roads") or []:
        for c in (a, b):
            ci = w["county"][c]
            if ci < 0:
                continue
            code = w["county_codes"][ci]
            pref = None
            for p in pref_of:
                if code[:4] == p[:4]:
                    pref = p
                    break
            if pref:
                road_cells.setdefault(pref, set()).add(c)

    scale = {}
    for code in pref_of:
        gdp = num(code, "gdp_yi")
        va2 = num(code, "value_add_secondary_yi")
        ie = num(code, "import_export_yi")
        retail = num(code, "retail_yi")
        km = len(road_cells.get(code, ())) * 40.0  # each hex step ≈ 40 km of road at this scale
        scale[code] = (gdp * 0.5 + va2 * 0.9 + ie * 1.6 + retail * 0.3) * (1.0 + km / 4000.0)

    anchors = _anchor_cells(cities)
    adj = _road_graph(w, infra, g)

    # Pairwise gravity.
    pairs = []
    codes = [s["fips"] for s in states]
    for i, a in enumerate(codes):
        for b in codes[i + 1:]:
            ca, cb = anchors.get(a), anchors.get(b)
            if not ca or not cb or ca[0] is None or cb[0] is None:
                continue
            d_hex = hex_distance(g, ca[0], cb[0])
            km = max(MIN_KM, d_hex * 40.0)
            v = (scale[a] * scale[b]) / (km ** SHARE_DIST) * 1e-3
            pairs.append({"a": a, "b": b, "value": v, "km": km, "hex": d_hex})
    pairs.sort(key=lambda p: -p["value"])
    top = pairs[:N_ROUTES]
    vmax = top[0]["value"] if top else 1.0

    def mode_mix(a, b, km, water_a, water_b, rail_a, rail_b, air_a, air_b):
        if km < 200:
            base = {"truck": 0.82, "rail": 0.10, "air": 0.03, "multiple": 0.05}
        elif km < 600:
            base = {"truck": 0.66, "rail": 0.22, "air": 0.03, "multiple": 0.09}
        else:
            base = {"truck": 0.52, "rail": 0.30, "air": 0.04, "multiple": 0.14}
        if water_a and water_b:
            base["water"] = base.get("water", 0) + 0.08
        if not (rail_a and rail_b):
            base["rail"] = base.get("rail", 0) * 0.4
            base["truck"] = base.get("truck", 0) + 0.06
        if not (air_a and air_b):
            base["air"] = base.get("air", 0) * 0.3
        tot = sum(base.values()) or 1.0
        return {k: round(v / tot, 4) for k, v in base.items() if v > 0}

    def commodity(a, b):
        ia = num(a, "value_add_secondary_yi") / max(1.0, num(a, "gdp_yi"))
        ib = num(b, "value_add_secondary_yi") / max(1.0, num(b, "gdp_yi"))
        if ia + ib > 0.62:
            return "01"
        if ia + ib > 0.5:
            return "03"
        if num(a, "retail_yi") + num(b, "retail_yi") > 6000:
            return "02"
        if num(a, "import_export_yi") + num(b, "import_export_yi") > 600:
            return "01"
        return "09"

    water = {s["fips"] for s in states if s["abbr"] in ("泸州", "宜宾", "乐山", "南充", "广安", "达州", "成都", "眉山")}
    rail_cells = {c for a, b, *_r in infra.get("rail") or [] for c in (a, b)}
    rail_pref = set()
    for c in rail_cells:
        ci = w["county"][c]
        if ci < 0:
            continue
        code = w["county_codes"][ci]
        for p in pref_of:
            if code[:4] == p[:4]:
                rail_pref.add(p)
    air_pref = {x.get("county", "")[:4] for x in infra.get("airports") or [] if x.get("county")}
    air_pref = {p for p in pref_of if p[:4] in air_pref}

    # Calibrate: the 40 corridors together are 8% of the province's GDP (a stated assumption).
    province_gdp_musd = sum(num(c, "gdp_yi") for c in codes) * 100.0  # 亿元 → 百万元
    raw_total = sum(p["value"] for p in top) or 1.0
    k = (province_gdp_musd * 0.08) / raw_total

    routes = []
    for rank, p in enumerate(top, 1):
        a, b = p["a"], p["b"]
        path = _path(adj, g, anchors[a][0], anchors[b][0])
        modes = mode_mix(a, b, p["km"], a in water, b in water, a in rail_pref, b in rail_pref, a in air_pref, b in air_pref)
        top_mode = max(modes.items(), key=lambda kv: kv[1])[0]
        value = p["value"] * k
        routes.append({
            "a": a, "b": b, "rank": rank,
            "value_musd": round(value, 1),
            "tons_k": round(value * 1e6 / 8000.0 / 1000.0, 1),
            "tmiles_m": round(value * 1e6 / 8000.0 * p["km"] / 1e6, 1),
            "modes": modes, "top_mode": top_mode, "top_commodity": commodity(a, b),
            "dist_km": round(p["km"]), "path": path,
        })

    zones = []
    for s in states:
        code = s["fips"]
        anchor = anchors.get(code)
        partners = sorted(((r["b"] if r["a"] == code else r["a"], r["value_musd"], r["top_mode"])
                           for r in routes if code in (r["a"], r["b"])), key=lambda t: -t[1])[:5]
        member_cities = [c["id"] for c in cities if c["id"][:4] == code[:4]]
        zones.append({
            "id": code,
            "faf": [code],
            "name": s["name"],
            "short": s["abbr"],
            "kind": "metro" if code == "510100" else "rest_of_state",
            "states": [s["abbr"]],
            "cities": member_cities,
            "counties": len(member_cities),
            "anchor": {"cell": anchor[0], "x": anchor[1], "y": anchor[2], "city": anchor[4]} if anchor else None,
            "partners": partners,
            "totals_musd": {
                "within": round(sum(r["value_musd"] for r in routes if code in (r["a"], r["b"])) * 0.35, 1),
                "other_zones": round(sum(r["value_musd"] for r in routes if code in (r["a"], r["b"])), 1),
                "import": round(num(code, "import_export_yi") * 50.0, 1),
                "export": round(num(code, "import_export_yi") * 50.0, 1),
            },
        })

    total_value = sum(r["value_musd"] for r in routes)
    doc = {
        "version": 1,
        "vintage": "按 2023 年四川统计年鉴与各市州公报构造（非实测 OD）",
        "year": 2023,
        "sources": ["datav_boundaries", "osm_features"],
        "rule": RULE,
        "path_note": PATH_NOTE,
        "units": {"value_musd": "百万元人民币（构造值）", "tons_k": "千吨（构造值）", "tmiles_m": "百万吨公里（构造值）"},
        "modes": MODES,
        "commodities": COMMODITIES,
        "national_musd": {
            "domestic": round(total_value, 1),
            "import": round(sum(num(c, "import_export_yi") for c in codes) * 50.0, 1),
            "export": round(sum(num(c, "import_export_yi") for c in codes) * 50.0, 1),
        },
        "zones": zones,
        "routes": routes,
    }
    write_web("trade.json", doc)
    print("    trade: %d routes over %d zones, %.0f 百万元 total (constructed)" % (len(routes), len(zones), total_value))


def check(web_dir: Path) -> list:
    web_dir = Path(web_dir)
    p = web_dir / "trade.json"
    if not p.exists():
        return [("NOTE", "trade.json: missing (optional, skipped)")]
    out = []
    bad = lambda m: out.append(("FAIL", "trade.json: " + m))  # noqa: E731
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [("FAIL", "trade.json: invalid JSON (%s)" % exc)]
    for k in ("version", "vintage", "year", "sources", "rule", "path_note", "units", "modes", "commodities",
              "national_musd", "zones", "routes"):
        if k not in doc:
            bad("missing key %r" % k)
    if out:
        return out
    ids = [m.get("id") for m in doc["modes"]]
    if ids != MODE_ORDER:
        bad("mode ids %s != %s" % (ids, MODE_ORDER))
    zone_ids = {z["id"] for z in doc["zones"]}
    wpath = web_dir / "world.json"
    n = None
    if wpath.exists():
        wd = json.loads(wpath.read_text(encoding="utf-8"))
        n = wd["grid"]["cols"] * wd["grid"]["rows"]
    for r in doc["routes"]:
        if r.get("a") not in zone_ids or r.get("b") not in zone_ids:
            bad("route %r names an unknown zone" % (r.get("a"),))
        if r.get("a") >= r.get("b"):
            bad("route a >= b: %r %r" % (r.get("a"), r.get("b")))
        if r.get("top_mode") not in ids:
            bad("route top_mode %r is not a mode id" % r.get("top_mode"))
        s = sum((r.get("modes") or {}).values())
        if abs(s - 1) > 0.02:
            bad("route %s-%s mode shares sum to %.3f" % (r.get("a"), r.get("b"), s))
        if n is not None:
            for c in r.get("path") or []:
                if not (0 <= c < n):
                    bad("route %s-%s path has an out-of-range cell" % (r.get("a"), r.get("b")))
                    break
    out.append(("PASS", "trade.json: %d zones, %d routes" % (len(doc["zones"]), len(doc["routes"]))))
    return out
