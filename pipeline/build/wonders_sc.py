"""wonders.json — Sichuan's scenic areas, heritage sites, research universities and
big engineering works, each picked by a published rule.

* scenic / heritage: the places with a published annual visitor count (statistical
  bulletins), plus the province-wide counts of protected sites (kept as a single
  province row, never attributed to a county).
* research_university: Sichuan University's published research funding and
  UESTC's published enrolment; the prefecture-level university R&D clusters are
  also listed, clearly labelled as clusters (never a single-school ranking).
* landmark: a hand-picked list of iconic engineering works (hydropower, airports,
  ports), marked curated.

Writes web/data/wonders.json (loaded eagerly; a few tens of kB).
"""

from __future__ import annotations

from ..core.store import load_interim, save_interim, write_web
from . import sc_common
from .sc_geo import grid, land_cell_for, projection, world

REQUIRES = ["_world", "datav_boundaries", "cities.json"]
PRODUCES = ["wonders.json"]

VISIT_KINDS = ["natural", "recreation", "coastal", "monument"]
ALL_KINDS = ["natural", "recreation", "coastal", "monument", "university", "landmark"]

# Hand-picked engineering landmarks: (research key, name, motif, short).
LANDMARK_PICKS = [
    ("hydro", "白鹤滩水电站", "dam", "白鹤滩"),
    ("hydro", "溪洛渡水电站", "dam", "溪洛渡"),
    ("hydro", "乌东德水电站", "dam", "乌东德"),
    ("hydro", "向家坝水电站", "dam", "向家坝"),
    ("hydro", "锦屏一级水电站", "dam", "锦屏一级"),
    ("hydro", "二滩水电站", "dam", "二滩"),
    ("hydro", "两河口水电站", "dam", "两河口"),
    ("hydro", "瀑布沟水电站", "dam", "瀑布沟"),
    ("engineering", "成都天府国际机场", "gantry", "天府机场"),
    ("engineering", "成都双流国际机场", "gantry", "双流机场"),
    ("ports", "泸州港", "port", "泸州港"),
    ("ports", "宜宾港", "port", "宜宾港"),
]

# Which map art a scenic place gets.
SCENIC_MOTIF = {
    "九寨沟景区": "forest",
    "黄龙景区": "geyser",
    "峨眉山景区": "peak",
    "乐山大佛景区": "carved",
    "青城山—都江堰景区": "forest",
    "都江堰市A级景区群": "forest",
    "阿坝州A级景区群": "peak",
    "三星堆博物馆新馆": "obelisk",
    "乐山大佛世界遗产地": "carved",
    "都江堰世界文化遗产地": "dam",
}


def _rules() -> list[dict]:
    return [
        {"id": "scenic", "kind": "natural", "kinds": VISIT_KINDS, "year": 2025,
         "text": "四川 5A 级景区与世界遗产组成地中，有当地统计公报公布「年接待游客」的单一景区。数值为来源公布的全年游客接待量；"
                 "市（州）A 级景区聚合另列，并注明它不是单一景区。"},
        {"id": "heritage", "kind": "monument", "kinds": VISIT_KINDS, "year": 2025,
         "text": "有可引用年客流的代表性博物馆或遗产景区；另有四川省统计公报公布的全国重点文物保护单位、世界遗产、"
                 "非物质文化遗产与博物馆的年末数量，作为全省合计单列，不摊到任何县。"},
        {"id": "research_university", "kind": "university", "year": 2024,
         "text": "逐校优先用学校公开的科研总经费（四川大学 2024 年到校科研总经费）；电子科技大学只有官方学生规模，"
                 "作为知识地标补充，明确不用于经费排序。市（州）普通高等学校 R&D 经费是「高等学校合计」，不是单校排名。"},
        {"id": "landmark", "kind": "landmark", "curated": True,
         "text": "人工挑选，不按任何数据排名：四川最有代表性的水电工程、机场、港口与高速路网。数值为公开的装机容量、"
                 "旅客吞吐量或货物吞吐量；地标数量少，按名称排序。"},
    ]


def build() -> None:
    w = world()
    g = grid(w)
    proj = projection(w)
    bounds = load_interim("datav_boundaries")
    research = sc_common.load_research("wonders_resources")
    won = research.get("wonders") or {}

    # county name → (code, center)
    name_to_code = {}
    for code, feat in bounds["counties"].items():
        nm = w["county_names"].get(code) or feat.get("name") or ""
        name_to_code[nm] = code
        name_to_code[sc_common.norm_name(nm)] = code
    centers = {code: f["center"] for code, f in bounds["counties"].items() if f.get("center")}

    def place(county, city):
        for key in (county, city):
            if not key:
                continue
            code = name_to_code.get(key) or name_to_code.get(sc_common.norm_name(key))
            if code and code in centers:
                lon, lat = centers[code]
                cell = land_cell_for(g, w, lon, lat)
                if cell >= 0:
                    x, y = proj(lon, lat)
                    return {"x": round(x, 2), "y": round(y, 2), "cell": cell,
                            "county": code, "state": sc_common.norm_name(w["prefecture_names"][w["county_prefecture"][code]])}
        return None

    wonders = []
    rules = _rules()

    # ---- scenic places (single areas with a published annual visitor count)
    seen = set()
    rank = 0
    scenic_rows = [r for r in (won.get("scenic") or []) if "聚合" not in (r.get("name") or "")]
    for row in sorted(scenic_rows, key=lambda r: -(r.get("value") or 0)):
        name = row.get("name") or ""
        if name in seen:
            continue
        spot = place(row.get("county"), row.get("city"))
        if not spot:
            continue
        seen.add(name)
        rank += 1
        wonders.append({
            "id": f"sc-scenic-{rank:02d}",
            "name": name,
            "short": name.replace("景区", "").replace("博物馆新馆", ""),
            "kind": "natural",
            "rule": "scenic",
            "rank": rank,
            "metrics": {"visits": row.get("value"), "year": row.get("year"),
                        "ticket_revenue_yi": row.get("ticket_revenue"),
                        "category": row.get("category"), "note": row.get("note")},
            **spot,
            "cells": None,
            "cbsa": None,
            "curated": False,
        })

    # ---- heritage (single sites with a visitor count; province totals kept apart)
    hrank = 0
    for row in (won.get("heritage") or []):
        name = row.get("name") or ""
        if row.get("county") is None:
            continue
        if name in seen:
            continue
        spot = place(row.get("county"), row.get("city"))
        if not spot:
            continue
        seen.add(name)
        hrank += 1
        wonders.append({
            "id": f"sc-heritage-{hrank:02d}",
            "name": name,
            "short": name.replace("博物馆新馆", "").replace("世界遗产地", "").replace("世界文化遗产地", ""),
            "kind": "monument",
            "rule": "heritage",
            "rank": hrank,
            "metrics": {"visits": row.get("value"), "year": row.get("year"),
                        "category": row.get("category"), "note": row.get("note")},
            **spot,
            "cells": None,
            "cbsa": None,
            "curated": False,
        })

    # ---- universities
    unis = won.get("universities") or []
    picks = {r.get("name"): r for r in unis}
    urank = 0
    for name, short in (("四川大学", "四川大学"), ("电子科技大学", "电子科大")):
        row = picks.get(name)
        if not row:
            continue
        spot = place(row.get("county"), row.get("city")) or place("武侯区", "成都市") if name == "四川大学" else None
        spot = spot or place("成华区", "成都市")
        if not spot:
            continue
        urank += 1
        is_rd = "R&D" in (row.get("unit") or "") or "科研" in (row.get("unit") or "")
        metrics = {"year": row.get("year"), "category": row.get("category"), "note": row.get("note"),
                   "enrollment": None, "rd_usd": None}
        if is_rd:
            metrics["rd_usd"] = round(float(row["value"]) * 1e8) if row.get("value") is not None else None
        else:
            metrics["enrollment"] = int(float(row["value"]) * 10000) if row.get("value") is not None else None
        wonders.append({
            "id": f"sc-univ-{urank:02d}",
            "name": name,
            "short": short,
            "kind": "university",
            "rule": "research_university",
            "rank": urank,
            "metrics": metrics,
            **spot,
            "cells": None,
            "cbsa": None,
            "curated": False,
        })

    # ---- curated landmarks
    by_name = {}
    for key in ("hydro", "engineering", "ports"):
        for row in (won.get(key) or []):
            by_name.setdefault(row.get("name"), row)
    lrank = 0
    for key, name, motif, short in sorted(LANDMARK_PICKS, key=lambda t: t[1]):
        row = by_name.get(name)
        if not row:
            continue
        county = row.get("county") or ("江安县" if name == "向家坝水电站" else None)
        spot = place(county, row.get("city"))
        if not spot and name in ("白鹤滩水电站", "叶巴滩水电站"):
            spot = place("宁南县", "凉山彝族自治州") if name == "白鹤滩水电站" else place("白玉县", "甘孜藏族自治州")
        if not spot and name in ("两河口水电站", "杨房沟水电站", "双江口水电站"):
            spot = place("雅江县", "甘孜藏族自治州") if name != "双江口水电站" else place("马尔康市", "阿坝藏族羌族自治州")
        if not spot and name == "四川省高速公路网络":
            spot = place("武侯区", "成都市")
        if not spot:
            continue
        lrank += 1
        unit = row.get("unit") or ""
        value = row.get("value")
        metrics = {"year": row.get("year"), "unit": unit, "category": row.get("category"), "note": row.get("note")}
        if "MW" in unit:
            metrics["capacity_mw"] = value
        elif "万人次" in unit:
            metrics["passengers_10k"] = value
        elif "万吨" in unit:
            metrics["cargo_10k_t"] = value
        elif "公里" in unit:
            metrics["length_km"] = value
        else:
            metrics["value"] = value
        wonders.append({
            "id": f"sc-landmark-{lrank:02d}",
            "name": name,
            "short": short,
            "kind": "landmark",
            "rule": "landmark",
            "rank": lrank,
            "metrics": metrics,
            "motif": motif,
            **spot,
            "cells": None,
            "cbsa": None,
            "curated": True,
        })

    # Province-wide protected-site counts, never placed on a county.
    prov = {}
    for row in (won.get("heritage") or []):
        if row.get("county") is not None:
            continue
        unit = row.get("unit") or ""
        prov[row.get("name")] = {"value": row.get("value"), "unit": unit, "year": row.get("year"), "category": row.get("category")}
    prov_univ = {}
    for row in unis:
        if row.get("county") is None or "全省" in (row.get("name") or ""):
            prov_univ[row.get("name")] = {"value": row.get("value"), "unit": row.get("unit"), "year": row.get("year")}

    # National headline numbers. park_visits = the sum of the single scenic areas'
    # published visits (a lower bound: it counts only the places listed).
    visits = [r.get("value") for r in scenic_rows if r.get("value") is not None]
    clusters = []
    for row in unis:
        if "高等学校合计" in (row.get("name") or ""):
            clusters.append({"prefecture": sc_common.norm_name(row.get("city") or ""), "rd_yi": row.get("value"),
                             "year": row.get("year"), "note": row.get("note")})

    out = {
        "version": 1,
        "vintage": {"scenic": "各市州 2025 年统计公报（年接待游客）", "heritage": "四川省 2025 年统计公报（文保单位、非遗、博物馆）",
                    "universities": "四川统计年鉴 2025（高校 R&D 经费）与学校公开数据", "landmarks": "四川省「十四五」能源规划、民航局 2025 年机场吞吐量表、交通运输部 2025 年港口统计"},
        "sources": ["datav_boundaries", "osm_features"],
        "rules": rules,
        "national": {
            "park_visits": round(sum(visits)) if visits else None,
            "park_visits_year": 2025,
            "park_visits_note": "只把下面列出的单一景区年接待游客相加，是下限，不是全省旅游人次。",
            "r1_universities": 2,
            "protected_sites": prov,
            "university_totals": prov_univ,
            "university_clusters": clusters,
        },
        "wonders": wonders,
    }
    write_web("wonders.json", out)
    save_interim("_wonders", out)
