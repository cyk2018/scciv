"""military.json — the PLA airfields and garrisons of Sichuan that public sources locate.

China publishes no installation-level headcounts or base-boundary inventory, so this file contains
only what public data actually locates:

* airfields from OurAirports whose name marks them as a military air base (Air Base) or a military
  heliport, inside the province's hexes — coordinates are the real runway coordinates;
* a short curated list of airfields that public references (Wikipedia, local gazetteers) describe as
  military, matched to the OurAirports coordinates.

No area, no personnel, no dollar figures are invented: they stay null. The "tier" is a map-art label
derived from the airfield's published type and length of record, not from a headcount.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

from ..core.geo import Shape, ShapeIndex
from ..core.store import load_interim, write_web
from . import sc_common
from .sc_geo import grid, land_cell_for, projection, world

REQUIRES = ["_world", "datav_boundaries", "cities.json"]
PRODUCES = ["military.json"]

ROOT = Path(__file__).resolve().parents[2]
AIRPORTS_CSV = ROOT.parents[1] / "work" / "airports.csv"  # shared download, used read-only

COMPONENTS = [
    {"id": "army", "name": "陆军", "codes": ["pla-army"]},
    {"id": "air_force", "name": "空军", "codes": ["plaaf"]},
    {"id": "navy", "name": "海军", "codes": []},
    {"id": "marines", "name": "海军陆战队", "codes": []},
    {"id": "army_reserve", "name": "陆军预备役", "codes": []},
    {"id": "navy_reserve", "name": "海军预备役", "codes": []},
    {"id": "air_force_reserve", "name": "空军预备役", "codes": []},
    {"id": "marine_reserve", "name": "海军陆战队预备役", "codes": []},
    {"id": "army_guard", "name": "省军区/民兵", "codes": []},
    {"id": "air_guard", "name": "空军地勤", "codes": []},
    {"id": "other", "name": "其他", "codes": []},
]

RULES = {
    "tier": "级别只按公开的机场类型与沿革划分，不按人数：军用机场为「基地」，直升机机场与小型场站为「设施」，"
            "公开资料明确为大型军用机场的为「大型」。没有任何人数、面积或经费的推算。",
    "ranges": "四川没有公开的靶场边界数据，因此靶场表为空；这一栏留白而不是编造。",
    "encampment": "驻军城市只在有公开军用机场、且该场站落在本市州范围内时标注；没有现役军人居民统计，占比一律留空。",
    "installations": "只收录 OurAirports 中名称标注为军用的机场（基地或军用直升机机场）且坐标落在四川地图上的场站，"
                     "外加公开资料明确为军用的机场。坐标是真实跑道坐标；边界面积未公开，留空。",
    "names": "名称采用公开资料中的中文常用名；原始英文名仅保留在数据文件中，不在界面显示。",
}

# Public references describe these as military airfields; the coordinates come from OurAirports.
CURATED = {
    "Chengdu Huangtianba Air Base": ("成都黄田坝机场", "air_force", "base", "成都飞机工业集团试飞场，公开资料称军用"),
    "Qionglai Air Base": ("邛崃机场", "air_force", "major", "公开资料列为空军机场"),
    "Chengdu Fenghuangshan Air Base": ("成都凤凰山机场", "army", "base", "公开资料列为军用直升机机场"),
    "Pengshan Air Base": ("彭山机场", "air_force", "base", "公开资料列为空军机场"),
    "Chengdu Taipingsi Airport": ("成都太平寺机场", "air_force", "site", "公开资料列为军用机场"),
    "Zhongjiang Military Heliport": ("中江军用直升机机场", "army", "site", "OurAirports 标注为军用直升机机场"),
    "Leshan Jiajiang Airport": ("夹江机场", "air_force", "site", "公开资料列为军用机场"),
    "Guanghan Airport": ("广汉机场", "air_force", "base", "中国民航飞行学院广汉机场，公开资料称兼作军用"),
}

BOUNDS = (97.0, 26.0, 109.5, 35.0)


def _rows():
    if not AIRPORTS_CSV.exists():
        return []
    with AIRPORTS_CSV.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _inside(lon, lat):
    return BOUNDS[0] <= lon <= BOUNDS[2] and BOUNDS[1] <= lat <= BOUNDS[3]


def _shape(rings, proj) -> Shape:
    return Shape([[proj(lon, lat) for lon, lat in ring] for ring in rings])


def build() -> None:
    w = world()
    g = grid(w)
    proj = projection(w)
    bounds = load_interim("datav_boundaries")
    province = _shape(bounds["province"]["rings"], proj)
    county_codes = sorted(bounds["counties"])
    county_index = ShapeIndex([_shape(bounds["counties"][c]["rings"], proj) for c in county_codes], cell_km=50.0)
    cities = json.loads((Path("web/data/cities.json")).read_text(encoding="utf-8"))

    installations = []
    seen = set()
    for r in _rows():
        name = (r.get("name") or "").strip()
        if not name:
            continue
        try:
            lon, lat = float(r["longitude_deg"]), float(r["latitude_deg"])
        except (TypeError, ValueError, KeyError):
            continue
        if not _inside(lon, lat):
            continue
        is_mil = ("Air Base" in name) or ("Military" in name) or name in CURATED
        if not is_mil:
            continue
        if name in seen:
            continue
        x, y = proj(lon, lat)
        # Airports in Chongqing, Guizhou and other neighbours sit inside the map
        # frame; only keep points that actually fall in Sichuan.
        if not province.contains(x, y):
            continue
        ci = county_index.locate(x, y)
        if ci < 0:
            continue
        code = county_codes[ci]
        cell = land_cell_for(g, w, lon, lat)
        if cell < 0 or w["owner"][cell] < 0:
            continue
        seen.add(name)
        pref = w["county_prefecture"].get(code)
        pref_name = sc_common.norm_name(w["prefecture_names"].get(pref, ""))
        cn, comp, tier, note = CURATED.get(name, (name, "air_force", "base" if "Air Base" in name else "site",
                                                 "OurAirports 标注为军用场站"))
        installations.append({
            "id": name.lower().replace(" ", "-"),
            "name": cn,
            "name_en": name,
            "component": comp,
            "joint": False,
            "status": "act",
            "tier": tier,
            "curated": name in CURATED,
            "area_km2": None,
            "cells": None,
            "x": round(x, 1), "y": round(y, 1), "cell": cell,
            "county": code,
            "cbsa": code,
            "state": pref_name,
            "state_filed": pref_name,
            "note": note,
        })

    order = {"major": 0, "base": 1, "site": 2}
    installations.sort(key=lambda i: (order[i["tier"]], i["name"]))

    cities_out = {}
    for it in installations:
        cid = it["cbsa"]
        if not cid:
            continue
        row = cities_out.setdefault(cid, {
            "tier": "garrison", "armed_forces": None, "share": None, "naval": False,
            "installations": [], "installation_count": 0,
        })
        row["installations"].append(it["id"])
        row["installation_count"] += 1
        if it["tier"] == "major":
            row["tier"] = "fortress"

    states = {}
    for it in installations:
        s = states.setdefault(it["state"], {"personnel": None, "spending": None,
                                            "installations": 0, "airfields": []})
        s["installations"] += 1
        s["airfields"].append(it["name"])

    doc = {
        "version": 1,
        "vintage": {
            "installations": "OurAirports 机场主数据（2025 下载）与公开资料中的军用机场",
            "personnel": "未公布（中国不发布设施级兵力）",
            "spending": "未公布",
            "acs": "无对应的居民调查",
        },
        "sources": ["osm_features", "datav_boundaries"],
        "rule": RULES["encampment"],
        "rules": RULES,
        "flagships": [],
        "caveats": "中国不公布单个军事设施的人数、面积与经费，本文件也不推算：这些字段一律留空。"
                   "场站只收录公开资料能定位的军用机场；地图上的圆点表示机场位置，不代表边界范围。",
        "components": COMPONENTS,
        "installations": installations,
        "ranges": [],
        "states": states,
        "national": {
            "personnel": None,
            "personnel_scope": "中国不公布分省现役人数",
            "spending": None,
            "veterans": None,
            "armed_forces_resident": None,
            "acs_scope": "无对应的居民调查",
        },
        "cities": cities_out,
    }
    write_web("military.json", doc)
    print("    military: %d airfields in %d prefectures" % (len(installations), len(states)))


def check(web_dir: Path) -> list:
    web_dir = Path(web_dir)
    p = web_dir / "military.json"
    if not p.exists():
        return [("NOTE", "military.json: missing (optional, skipped)")]
    out = []
    bad = lambda m: out.append(("FAIL", "military.json: " + m))  # noqa: E731
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [("FAIL", "military.json: invalid JSON (%s)" % exc)]
    for k in ("version", "vintage", "sources", "rule", "rules", "components", "installations", "ranges",
              "states", "national", "cities"):
        if k not in doc:
            bad("missing key %r" % k)
    if out:
        return out
    comps = {c["id"] for c in doc["components"]}
    wpath = web_dir / "world.json"
    owner = None
    if wpath.exists():
        owner = json.loads(wpath.read_text(encoding="utf-8"))["owner"]
    ids = set()
    for it in doc["installations"]:
        if it["id"] in ids:
            bad("duplicate installation id %r" % it["id"])
        ids.add(it["id"])
        if it.get("component") not in comps:
            bad("%s: unknown component %r" % (it["id"], it.get("component")))
        if it.get("tier") not in ("major", "base", "site"):
            bad("%s: bad tier %r" % (it["id"], it.get("tier")))
        if owner is not None and not (0 <= it.get("cell", -1) < len(owner) and owner[it["cell"]] >= 0):
            bad("%s: cell is not Sichuan land" % it["id"])
    out.append(("PASS", "military.json: %d installations, %d garrison cities" % (
        len(doc["installations"]), len(doc["cities"]))))
    return out
