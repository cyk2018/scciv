"""districts.json — industry specialisation of every county-level city, as strategy-game districts.

Sichuan publishes no establishment-level employment table, so the specialisation is computed from
the industry jobs this project derives for every county-level city (cities.json `jobs`, see
sc_common.JOB_RULE). The location quotient compares a city's share of jobs in a district's
industries with the same share for the whole province.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web
from . import sc_common
from .sc_geo import world

REQUIRES = ["_world", "cities.json", "infrastructure.json"]
PRODUCES = ["districts.json"]

MIN_LQ = 1.25
MIN_JOBS = 3000
MIN_SHARE = 0.01
SPECIALTY_LQ = 3.0
SPECIALTY_JOBS = 1500
SPECIALTY_SHARE = 0.004
MAX_PER_CITY = 5
TOP_INDUSTRIES = 8
BADGE_LQ = 4.0
BADGE_SHARE = 0.03

IDS = ["campus", "commercial_hub", "industrial_zone", "harbor", "theater_square",
       "entertainment_complex", "aerodrome", "government_plaza", "encampment", "aqueduct"]

RULE_TEXT = (
    "四川没有分行业建制单位的逐县就业表，因此街区按本项目为每个县市区推导的行业就业人数计算"
    "（推导规则见 Almanac 的就业说明）。区位商 = 该县市区在街区各行业中的就业占比 ÷ 全省同一占比。"
    f"当街区的区位商不低于 {MIN_LQ:g} 且就业不少于 {MIN_JOBS:,} 人或占本市就业的 {MIN_SHARE:.0%} 以上时入选；"
    f"或者当街区列出的某一专长行业的区位商不低于 {SPECIALTY_LQ:g}、就业不少于 {SPECIALTY_JOBS:,} 人"
    f"（或占 {SPECIALTY_SHARE:.1%}）时，以该专长入选。街区按「超出全省常规水平的就业人数」排序"
    f"（就业 − 就业 ÷ 区位商），每个城市最多 {MAX_PER_CITY} 个。港口街区还要求本市有长江干流或支流经过、"
    "或紧邻水面；空港街区要求本市范围内有民航机场。城市类型取自最强的街区；若某个街区区位商不低于 "
    f"{BADGE_LQ:g} 且占本市就业 {BADGE_SHARE:.0%} 以上，则取其中最强的那个。类型名称取该街区中最强的专长行业，"
    "说明里的就业占比与区位商也按该专长行业计算。没有街区达标即「多元化」。"
)


def _district(id, name, color, industries, sub, badge, labels, description, caveat=None):
    return {
        "id": id, "name": name, "icon": "d-" + id.replace("_", "-"), "color": color,
        "naics": list(industries), "own": [1],
        "sub": sub,
        "badge": {"id": badge[0], "label": badge[1], "labels": labels},
        "description": description, "caveat": caveat,
    }


CATALOG = [
    _district("campus", "科教园区", "#4a7bd0", ["professional", "information", "education"],
              {"professional": "科研机构", "information": "软件与信息服务", "education": "高等学校"},
              ("scientific", "知识之城"),
              {"professional": "科研之城", "information": "科技之城", "education": "大学城"},
              "科学研究、软件与信息服务、高等教育：实验室、高校与信息企业集中的城区。"),
    _district("commercial_hub", "金融商务区", "#d0a23a", ["finance", "real_estate", "admin"],
              {"finance": "金融业", "real_estate": "房地产业", "admin": "商务服务"},
              ("commercial", "金融之城"),
              {"finance": "金融中心", "real_estate": "置业之城", "admin": "商务之城"},
              "银行、证券、保险、房地产与商务服务：城市的经济指挥中枢。"),
    _district("industrial_zone", "工业园区", "#c2643a", ["manufacturing", "mining"],
              {"manufacturing": "制造业", "mining": "采矿业"},
              ("industrial", "工业重镇"),
              {"manufacturing": "制造之城", "mining": "矿业之城"},
              "制造业与采矿业：从电子信息、装备制造到钒钛、锂矿的工厂与矿山。"),
    _district("harbor", "港口区", "#3f7fa8", ["transportation"],
              {"transportation": "水上运输"},
              ("maritime", "港口城市"),
              {"transportation": "港口城市"},
              "长江上游的水运枢纽：泸州港、宜宾港与沿江的货运码头。",
              "只有本市范围内有河流或水面时才会出现。"),
    _district("theater_square", "文创街区", "#a05ab8", ["arts", "information"],
              {"arts": "文化体育娱乐", "information": "数字内容"},
              ("cultural", "文创之城"),
              {"arts": "艺术之城", "information": "数字文创之城"},
              "文化、体育、娱乐与数字内容：剧院、博物馆、影视与游戏企业。"),
    _district("entertainment_complex", "休闲度假区", "#d0703a", ["accommodation", "retail", "arts"],
              {"accommodation": "住宿餐饮", "arts": "娱乐", "retail": "零售"},
              ("entertainment", "度假之城"),
              {"accommodation": "度假之城", "arts": "游乐之城", "retail": "消费之城"},
              "住宿餐饮、零售与娱乐：围绕景区与城市商圈的休闲消费。"),
    _district("aerodrome", "空港经济区", "#7f8fa6", ["transportation", "wholesale"],
              {"transportation": "航空运输", "wholesale": "批发贸易"},
              ("aviation", "航空枢纽"),
              {"transportation": "航空之城", "wholesale": "商贸之城"},
              "航空运输与围绕机场的批发、物流与临空产业。",
              "只有本市范围内有民航机场时才会出现。"),
    _district("government_plaza", "政务中心", "#6a7a8a", ["public_admin", "management"],
              {"public_admin": "公共管理", "management": "公共事务"},
              ("governmental", "政务之城"),
              {"public_admin": "省会/州府", "management": "政务之城"},
              "公共管理与社会组织：市州、县市区的行政中心。"),
    _district("encampment", "驻军地", "#8a4a3a", [], {}, ("militaristic", "军事城镇"),
              {"": "驻军地"},
              "军事设施与驻军：由 military.json 补充，不参与就业区位商排序。"),
    _district("aqueduct", "水电基地", "#3fa7d6", ["utilities"],
              {"utilities": "电力生产与供应"},
              ("utility", "水电之城"),
              {"utilities": "水电之城"},
              "电力、热力、燃气与水生产供应：川西的水电基地与各地的能源企业。"),
]


def _water_cities(w, cities):
    """Cities whose footprint touches water or has a mapped river inside it."""
    out = set()
    owner = w["owner"]
    grid = None
    for c in cities:
        for cell in c.get("footprint") or []:
            for nb in (cell - 1, cell + 1, cell - w["grid"]["cols"], cell + w["grid"]["cols"]):
                if 0 <= nb < len(owner) and owner[nb] == -1:
                    out.add(c["id"])
                    break
            if c["id"] in out:
                break
    # A river drawn through the city's cells also counts.
    if not grid:
        from .sc_geo import grid as make_grid
        grid = make_grid(w)
    for r in w.get("rivers") or []:
        pts = r.get("pts") or []
        for i in range(0, len(pts) - 3, 2):
            cell = grid.cell_at(pts[i], pts[i + 1])
            if cell < 0:
                continue
            ci = w["county"][cell]
            if ci >= 0:
                code = w["county_codes"][ci]
                out.add(code)
    return out


def _airport_cities():
    try:
        infra = json.loads((WEB_DATA / "infrastructure.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return set()
    return {a.get("county") for a in infra.get("airports") or [] if a.get("county")}


def build() -> None:
    w = world()
    cities = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))
    industries = dict(sc_common.INDUSTRIES)
    province = {k: 0 for k in industries}
    for c in cities:
        for k, v in (c.get("jobs") or {}).items():
            if k in province:
                province[k] += int(v or 0)
    prov_total = sum(province.values()) or 1
    prov_share = {k: province[k] / prov_total for k in industries}

    def lq(emp_in, emp_total, keys):
        if not emp_total or not keys:
            return None
        share = emp_in / emp_total
        base = sum(prov_share.get(k, 0) for k in keys)
        return (share / base) if base else None

    water = _water_cities(w, cities)
    airports = _airport_cities()
    catalog = CATALOG
    out_cities = {}
    out_counties = {}

    for c in cities:
        jobs = {k: int(v or 0) for k, v in (c.get("jobs") or {}).items()}
        total = sum(jobs.values())
        if total <= 0:
            out_cities[c["id"]] = None
            continue
        top = []
        for key in industries:
            emp = jobs.get(key, 0)
            if emp < max(300, total * 0.004):
                continue
            v = lq(emp, total, [key])
            if v is None:
                continue
            top.append({"naics": key, "emp": emp, "lq": round(v, 2), "avg_pay": None,
                        "oty_pct": None, "suppressed": 0, "lower_bound": False})
        top.sort(key=lambda r: -r["lq"])

        dists = []
        for d in catalog:
            keys = d["naics"]
            if not keys:
                continue
            if d["id"] == "harbor" and c["id"] not in water:
                continue
            if d["id"] == "aerodrome" and c["id"] not in airports:
                continue
            emp = sum(jobs.get(k, 0) for k in keys)
            if emp <= 0:
                continue
            v = lq(emp, total, keys)
            if v is None:
                continue
            share = emp / total
            # strongest speciality inside the district
            sub = sub_lq = sub_emp = None
            for sk, name in d["sub"].items():
                se = jobs.get(sk, 0)
                if se <= 0:
                    continue
                sv = lq(se, total, [sk])
                if sv is None:
                    continue
                if sub_lq is None or sv > sub_lq:
                    sub, sub_lq, sub_emp = sk, sv, se
            broad = v >= MIN_LQ and (emp >= MIN_JOBS or share >= MIN_SHARE)
            spec = bool(sub and sub_lq and sub_lq >= SPECIALTY_LQ and sub_emp and
                        (sub_emp >= SPECIALTY_JOBS or sub_emp / total >= SPECIALTY_SHARE) and emp >= MIN_JOBS / 2)
            if not (broad or spec):
                continue
            strength = max(emp - emp / v if v else 0,
                           (sub_emp - sub_emp / sub_lq) if (sub_emp and sub_lq) else 0)
            dists.append({
                "id": d["id"], "lq": round(v, 2), "emp": emp, "share": round(share, 4),
                "avg_pay": None,
                "sub": sub, "sub_lq": round(sub_lq, 2) if sub_lq else None,
                "sub_emp": sub_emp, "sub_lower_bound": False,
                "via": "broad" if broad else "specialty",
                "strength": int(round(strength)), "suppressed": 0, "lower_bound": False,
            })
        dists.sort(key=lambda x: -x["strength"])
        dists = dists[:MAX_PER_CITY]

        badge = None
        if dists:
            strong = [x for x in dists if x["lq"] >= BADGE_LQ and x["share"] >= BADGE_SHARE]
            pick = (strong or dists)[0]
            d = next(x for x in catalog if x["id"] == pick["id"])
            label = d["badge"]["label"]
            basis = "jobs"
            if pick["sub"]:
                label = d["badge"]["labels"].get(pick["sub"], label)
                if pick["sub_lq"] and pick["sub_lq"] >= SPECIALTY_LQ:
                    basis = "specialty"
            if d["id"] == "government_plaza" and c.get("capital"):
                label = "省会"
            sub_name = d["sub"].get(pick["sub"], "") if pick["sub"] else ""
            if pick["sub"] and pick["sub_lq"] and pick["sub_emp"]:
                text = (f"{sub_name}：占本市就业的 {pick['sub_emp'] / total * 100:.1f}%，"
                        f"为全省同一行业占比的 {pick['sub_lq']:.1f} 倍")
            else:
                text = (f"{d['name']}：占本市就业的 {pick['share'] * 100:.1f}%，"
                        f"为全省同一行业占比的 {pick['lq']:.1f} 倍")
            badge = {"id": d["badge"]["id"], "label": label, "district": d["id"],
                     "basis": basis, "text": text}

        row = {
            "emp": total,
            "avg_pay": None,
            "counties": [1, 1],
            "top": top[:TOP_INDUSTRIES],
            "districts": dists,
            "badge": badge,
        }
        out_cities[c["id"]] = row
        out_counties[c["id"]] = {"emp": total,
                                 "districts": [[d["id"], d["lq"], d["emp"]] for d in dists]}

    industries_out = {k: {"title": v, "emp": province[k]} for k, v in industries.items()}

    doc = {
        "version": 1,
        "vintage": "四川统计年鉴 2024（2023 年）与各县市区统计公报；行业就业按公开规则推导",
        "year": 2023,
        "sources": ["datav_boundaries", "osm_features"],
        "rule": {
            "min_lq": MIN_LQ, "min_jobs": MIN_JOBS, "min_share": MIN_SHARE,
            "specialty_lq": SPECIALTY_LQ, "specialty_jobs": SPECIALTY_JOBS,
            "specialty_share": SPECIALTY_SHARE, "max_per_city": MAX_PER_CITY,
            "harbor_needs_water": True, "badge_lq": BADGE_LQ, "badge_share": BADGE_SHARE,
            "college_share": None, "text": RULE_TEXT,
            "county_note": "县级沿用同一规则，但不设港口的水面检验。",
        },
        "catalog": catalog,
        "industries": industries_out,
        "national": {"emp": prov_total, "avg_pay": None},
        "cities": out_cities,
        "counties": out_counties,
    }
    write_web("districts.json", doc)
    n_badge = sum(1 for r in out_cities.values() if r and r["badge"])
    print(f"    districts: {len(out_cities)} cities, {n_badge} with a city type, "
          f"{sum(len(r['districts']) for r in out_cities.values() if r)} districts")


def check(web_dir: Path) -> list:
    web_dir = Path(web_dir)
    p = web_dir / "districts.json"
    if not p.exists():
        return [("NOTE", "districts.json: missing (optional, skipped)")]
    out = []
    bad = lambda m: out.append(("FAIL", "districts.json: " + m))  # noqa: E731
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [("FAIL", "districts.json: invalid JSON (%s)" % exc)]
    for k in ("version", "vintage", "year", "sources", "rule", "catalog", "industries", "national", "cities", "counties"):
        if k not in doc:
            bad("missing key %r" % k)
    if out:
        return out
    ids = [d.get("id") for d in doc["catalog"]]
    if ids != IDS:
        bad("catalog ids %s != %s" % (ids, IDS))
    cities_path = web_dir / "cities.json"
    city_ids = {c["id"] for c in json.loads(cities_path.read_text(encoding="utf-8"))} if cities_path.exists() else None
    if city_ids is not None and city_ids != set(doc["cities"]):
        bad("cities keys differ from cities.json")
    counts = {}
    for cid, row in doc["cities"].items():
        if row is None:
            continue
        if not isinstance(row.get("emp"), int) or row["emp"] <= 0:
            bad("city %s: emp must be a positive int" % cid)
        for d in row.get("districts") or []:
            counts[d.get("id")] = counts.get(d.get("id"), 0) + 1
            if d.get("id") not in ids:
                bad("city %s: unknown district %r" % (cid, d.get("id")))
        b = row.get("badge")
        if b and b.get("district") not in {d.get("id") for d in row.get("districts") or []}:
            bad("city %s: badge names a district it does not have" % cid)
        for t in row.get("top") or []:
            if t.get("naics") not in doc["industries"]:
                bad("city %s: top industry %r not in industries" % (cid, t.get("naics")))
    out.append(("PASS", "districts.json: %d cities, %d districts" % (
        len([r for r in doc["cities"].values() if r]), sum(counts.values()))))
    out.append(("NOTE", "districts.json: " + ", ".join("%s %d" % (k, v) for k, v in counts.items())))
    return out
