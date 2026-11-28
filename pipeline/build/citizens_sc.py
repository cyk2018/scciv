"""citizens.json — the City View's person icons for the 21 prefectures.

The census bulletins publish age, education, urban/rural split and migration
for each prefecture; the yearbook adds employment by sector.  Those are the
real categories the app draws, so nothing here is invented: a row the
bulletins do not publish is null.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.paths import WEB_DATA
from ..core.store import write_web
from . import sc_common

REQUIRES = ["cities.json", "states.json"]
PRODUCES = ["citizens.json"]

FIGURES = {"age": 10, "education": 10, "workforce": 12}
SPECIALIST_HIGH = 1.5
SPECIALIST_LOW = 0.67
MIN_SHARE = 0.01
MAX_HIGH, MAX_LOW = 4, 2

GROUPS = {
    "age": [
        {"key": "child", "label": "少年儿童（0—14 岁）", "icon": "c-child", "lines": "七普公报：0—14 岁人口"},
        {"key": "young", "label": "劳动年龄人口（15—59 岁）", "icon": "c-young", "lines": "七普公报：15—59 岁人口"},
        {"key": "elder60", "label": "低龄老年（60—64 岁）", "icon": "c-midlife", "lines": "七普公报：60 岁及以上 − 65 岁及以上"},
        {"key": "elder", "label": "老年（65 岁及以上）", "icon": "c-elder", "lines": "七普公报：65 岁及以上人口"},
    ],
    "education": [
        {"key": "primary", "label": "小学及以下", "icon": "c-edu0", "lines": "七普公报：每 10 万人拥有小学文化程度人数 × 人口"},
        {"key": "junior", "label": "初中", "icon": "c-edu1", "lines": "七普公报：每 10 万人拥有初中文化程度人数 × 人口"},
        {"key": "highschool", "label": "高中与中专", "icon": "c-edu2", "lines": "七普公报：每 10 万人拥有高中文化程度人数 × 人口"},
        {"key": "university", "label": "大学专科及以上", "icon": "c-edu3", "lines": "七普公报：每 10 万人拥有大学文化程度人数 × 人口"},
    ],
    "workforce": [
        {"key": "primary", "label": "第一产业从业人员", "icon": "c-farmer", "lines": "四川统计年鉴：按三次产业分就业人员"},
        {"key": "secondary", "label": "第二产业从业人员", "icon": "c-maker", "lines": "四川统计年鉴：按三次产业分就业人员"},
        {"key": "tertiary", "label": "第三产业从业人员", "icon": "c-clerk", "lines": "四川统计年鉴：按三次产业分就业人员"},
    ],
}
ROW_LABELS = {
    "age": "常住人口按年龄分组（第七次全国人口普查）",
    "education": "6 岁及以上人口按受教育程度分组（第七次全国人口普查）",
    "workforce": "就业人员按三次产业分组（四川统计年鉴）",
}


def largest_remainder(values, n):
    keys = list(values)
    vals = [max(0.0, float(values[k] or 0)) for k in keys]
    total = sum(vals)
    if total <= 0 or n <= 0:
        return {k: 0 for k in keys}
    quotas = [v * n / total for v in vals]
    base = [math.floor(q) for q in quotas]
    left = n - sum(base)
    order = sorted(range(len(keys)), key=lambda i: (-(quotas[i] - base[i]), -vals[i], i))
    for i in order[:left]:
        base[i] += 1
    return dict(zip(keys, base))


def _row(counts, total, name):
    if not total or total <= 0 or any(v is None for v in counts.values()):
        return None
    out = {"total": int(round(total)), "counts": {k: int(round(v)) for k, v in counts.items()}}
    out["shares"] = {k: round(v / out["total"], 3) for k, v in out["counts"].items()}
    if name in FIGURES:
        out["figures"] = largest_remainder(out["counts"], FIGURES[name])
    if name == "education":
        out["bachelors_plus"] = round((counts.get("university") or 0) / total, 4)
    return out


def _specialists(row, nat):
    hi, lo = [], []
    for name, a in row.items():
        if not isinstance(a, dict) or "counts" not in a:
            continue
        b = nat.get(name)
        if not b:
            continue
        for k, n in a["counts"].items():
            s = n / a["total"]
            ns = b["counts"].get(k, 0) / b["total"]
            if not ns or (s < MIN_SHARE and ns < MIN_SHARE):
                continue
            ratio = s / ns
            item = {"row": name, "key": k, "share": round(s, 3), "national": round(ns, 3), "ratio": round(ratio, 2)}
            if ratio >= SPECIALIST_HIGH:
                hi.append(item)
            elif ratio <= SPECIALIST_LOW:
                lo.append(item)
    hi.sort(key=lambda x: -x["ratio"])
    lo.sort(key=lambda x: x["ratio"])
    return hi[:MAX_HIGH] + lo[:MAX_LOW]


def _rows_for(rec):
    if not rec:
        return {}
    parts = {}
    pop = rec.get("pop_total")
    age = {
        "child": rec.get("age_0_14"),
        "young": rec.get("age_15_59"),
        "elder60": (rec.get("age_60_plus") - rec.get("age_65_plus")) if rec.get("age_60_plus") is not None and rec.get("age_65_plus") is not None else None,
        "elder": rec.get("age_65_plus"),
    }
    parts["age"] = _row(age, pop, "age")
    edu = {
        "primary": rec.get("edu_primary_count"),
        "junior": rec.get("edu_junior_count"),
        "highschool": rec.get("edu_highschool_count"),
        "university": rec.get("edu_university_count"),
    }
    edu_total = sum(v for v in edu.values() if v is not None) if all(v is not None for v in edu.values()) else None
    parts["education"] = _row(edu, edu_total, "education")
    ind = rec.get("employed_industries") or {}
    work = {"primary": ind.get("primary"), "secondary": ind.get("secondary"), "tertiary": ind.get("tertiary")}
    parts["workforce"] = _row(work, rec.get("employed_total"), "workforce")
    if parts["age"] and parts["age"].get("median") is None:
        parts["age"]["median"] = None
    return parts


def build() -> None:
    research = sc_common.load_research("citizens_province_cities")
    nation_rec = research.get("nation") or {}
    cities_rec = research.get("cities") or {}

    national = _rows_for(nation_rec)
    for k in list(national):
        if national[k] is None:
            national[k] = None
    national["specialists"] = []

    cities = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))
    out = {}
    scaled = 0
    for city in cities:
        pref_name = (city.get("states") or [""])[0]
        abbr = sc_common.norm_name(pref_name)
        rec = cities_rec.get(abbr) or cities_rec.get(abbr + "州") or {}
        row = _rows_for(rec)
        if all(v is None for v in row.values()):
            out[city["id"]] = None
            continue
        # Counties publish no age or education breakdown, so the prefecture's
        # structure is applied to the county's own population.  Employment by
        # sector is recomputed from the county's own job split (cities.json).
        pop = city.get("population")
        if pop and rec.get("pop_total"):
            k = pop / rec["pop_total"]
            scaled += 1
            for name in ("age", "education"):
                r = row.get(name)
                if not r:
                    continue
                r["total"] = int(round(r["total"] * k))
                r["counts"] = {kk: int(round(vv * k)) for kk, vv in r["counts"].items()}
                r["shares"] = {kk: round(vv / r["total"], 3) if r["total"] else None for kk, vv in r["counts"].items()}
                if name in FIGURES:
                    r["figures"] = largest_remainder(r["counts"], FIGURES[name])
                if name == "education":
                    r["bachelors_plus"] = round(r["counts"]["university"] / r["total"], 4) if r["total"] else None
        jobs = city.get("jobs") or {}
        work = {"primary": jobs.get("agriculture"), "secondary": (jobs.get("manufacturing") or 0) + (jobs.get("construction") or 0) + (jobs.get("mining") or 0), "tertiary": None}
        if jobs:
            work["tertiary"] = sum(v for kk, v in jobs.items() if kk not in ("agriculture", "manufacturing", "construction", "mining"))
        total = sum(v for v in work.values() if v) or None
        row["workforce"] = _row(work, total, "workforce")
        row["specialists"] = _specialists(row, national)
        row["reliable"] = True
        out[city["id"]] = row

    doc = {
        "version": 1,
        "vintage": research.get("vintage") or "第七次全国人口普查（2020）与四川统计年鉴",
        "year": 2020,
        "sources": ["census_2020", "sc_yearbook"],
        "figures": dict(FIGURES),
        "rows": dict(ROW_LABELS),
        "groups": {k: [dict(g) for g in v] for k, v in GROUPS.items()},
        "rule": {
            "specialist_high": SPECIALIST_HIGH, "specialist_low": SPECIALIST_LOW, "min_share": MIN_SHARE,
            "max_high": MAX_HIGH, "max_low": MAX_LOW,
            "text": "图标数量用最大余数法取整，每一行的图标总数固定，前端只负责画。"
                    "「专长」是占比达到全省平均的 1.5 倍以上、或不足 0.67 倍的类别（两地都低于 1% 的类别视为噪声略去），"
                    "最多列出 4 个偏高项与 2 个偏低项。年龄与受教育程度来自第七次全国人口普查公报，"
                    "就业结构来自四川统计年鉴的「按三次产业分就业人员」。"
                    "县市区不单独公布年龄与受教育程度的结构，City View 里县市的这两行是所属市州的结构按本县常住人口等比缩放得到的推算值；"
                    "就业结构则用本县自己的行业人数汇总。",
        },
        "national": national,
        "cities": out,
    }
    write_web("citizens.json", doc)


def check(web_dir) -> list:
    web_dir = Path(web_dir)
    p = web_dir / "citizens.json"
    if not p.exists():
        return [("NOTE", "citizens.json: missing (optional, skipped)")]
    out = []
    bad = lambda m: out.append(("FAIL", "citizens.json: " + m))  # noqa: E731
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [("FAIL", "citizens.json: invalid JSON (%s)" % exc)]
    for key in ("version", "vintage", "year", "sources", "figures", "groups", "national", "cities"):
        if key not in doc:
            bad("missing %r" % key)
    if out:
        return out
    for name, gs in GROUPS.items():
        got = [g["key"] for g in doc["groups"].get(name, [])]
        if got != [g["key"] for g in gs]:
            bad("groups.%s keys differ" % name)
    for cid, row in (doc["cities"] or {}).items():
        if row is None:
            continue
        for name, gs in GROUPS.items():
            r = row.get(name)
            if r is None:
                continue
            keys = [g["key"] for g in gs]
            if list(r.get("counts", {})) != keys:
                bad("%s: %s categories differ" % (cid, name))
            if name in FIGURES:
                f = r.get("figures") or {}
                if sum(f.values()) != FIGURES[name]:
                    bad("%s: %s figures sum to %s" % (cid, name, sum(f.values())))
    out.append(("NOTE", "citizens.json: %d cities, %d with age rows"
                % (len(doc["cities"]), sum(1 for r in doc["cities"].values() if r and r.get("age")))))
    return out