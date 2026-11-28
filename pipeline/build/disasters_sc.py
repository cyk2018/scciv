"""disasters.json — Sichuan's catalogued major disasters, by county and prefecture.

Sichuan has no public "disaster declaration" register, so this file is built from
the province's own official record:

* fema  → 重大自然灾害事件目录 (the 2008–2025 earthquakes in the official CENC
  catalogue plus the province's two documented flood years). `counties` counts how
  many catalogued events named each county; it is a count of recorded events, not
  of damage.
* noaa  → the same catalogue as a time series of direct economic loss (元), with
  the province's annual disaster losses in `province_losses`.

Nothing is invented: an unknown death toll or loss is null, and a county that no
catalogued event named is a real zero. The legacy key names `fema` / `noaa` are
kept because the Disasters advisor and the City View read them.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

from ..core.paths import WEB_DATA
from ..core.store import load_interim, save_interim, write_web
from . import sc_common
from .sc_geo import grid, land_cell_for, projection, world

REQUIRES = ["_world", "datav_boundaries", "cities.json"]
PRODUCES = ["disasters.json"]

AS_OF = "2026-11-27"
RECENT_DAYS = 365
WINDOW_START = "2008-01-01"

EVENT_TYPES = [
    {"id": "earthquake", "name": "地震", "incident_types": ["Earthquake"]},
    {"id": "flood", "name": "洪涝", "incident_types": ["Flood"]},
    {"id": "landslide", "name": "山洪与地质灾害", "incident_types": ["Mud/Landslide"]},
    {"id": "drought", "name": "干旱", "incident_types": ["Drought"]},
    {"id": "hail", "name": "风雹与低温", "incident_types": ["Hail", "Freeze"]},
    {"id": "other", "name": "其他", "incident_types": []},
]
TYPE_IDS = [t["id"] for t in EVENT_TYPES]

# Which type each catalogued event belongs to (by the research `type` text).
def _event_type(text: str) -> str:
    text = text or ""
    if "地震" in text:
        return "earthquake"
    if "山洪" in text or "地质" in text or "泥石流" in text:
        return "landslide"
    if "洪涝" in text or "暴雨" in text or "降雨" in text:
        return "flood"
    if "干旱" in text:
        return "drought"
    if "风雹" in text or "低温" in text or "雪" in text:
        return "hail"
    return "other"


def _find_county(text: str, county_names: dict[str, str]) -> str | None:
    """The 6-digit code of the first county named in a free-text place string."""
    if not text:
        return None
    best = None
    for code, name in county_names.items():
        stem = name[:-1] if name.endswith(("县", "市", "区")) else name
        if len(stem) < 2:
            continue
        if stem in text:
            if best is None or len(stem) > len(county_names[best]):
                best = code
    return best


def build() -> None:
    w = world()
    g = grid(w)
    proj = projection(w)
    bounds = load_interim("datav_boundaries")
    research = sc_common.load_research("disasters_sichuan")

    county_names = dict(w["county_names"])
    name_to_code = {}
    for code, name in county_names.items():
        name_to_code[name] = code
        name_to_code[sc_common.norm_name(name)] = code
    pref_of = w["county_prefecture"]
    pref_abbr = {code: sc_common.norm_name(w["prefecture_names"][code]) for code in w["prefecture_codes"]}

    # ---- the catalogue ------------------------------------------------------
    events = []
    for q in research.get("earthquakes") or []:
        code = _find_county(q.get("place") or "", county_names)
        pref = pref_abbr.get(pref_of.get(code)) if code else None
        events.append({
            "id": f"eq-{q.get('date')}",
            "type": "earthquake",
            "incident_type": "Earthquake",
            "title": q.get("name") or "地震",
            "date": q.get("date"),
            "state": pref,
            "county": code,
            "place": q.get("place"),
            "magnitude": q.get("magnitude"),
            "depth_km": q.get("depth_km"),
            "deaths": q.get("deaths"),
            "missing": q.get("missing"),
            "injured": q.get("injured"),
            "affected": q.get("affected"),
            "loss_yuan": q.get("direct_loss_yuan"),
            "note": q.get("note"),
            "x": None, "y": None, "cell": None,
        })
    for e in research.get("events") or []:
        code = _find_county(e.get("detail") or "", county_names)
        pref = pref_abbr.get(pref_of.get(code)) if code else None
        events.append({
            "id": f"ev-{e.get('date')}-{(e.get('name') or '')[:6]}",
            "type": _event_type((e.get("type") or "") + (e.get("name") or "")),
            "incident_type": e.get("type"),
            "title": e.get("name"),
            "date": e.get("date"),
            "state": pref,
            "county": code,
            "place": e.get("scope"),
            "deaths": e.get("deaths"),
            "missing": None,
            "injured": None,
            "affected": None,
            "loss_yuan": e.get("loss_yuan"),
            "note": e.get("detail"),
            "x": None, "y": None, "cell": None,
        })

    # Place each event that names a county.
    centers = {code: f["center"] for code, f in bounds["counties"].items() if f.get("center")}
    for ev in events:
        code = ev["county"]
        if code and code in centers:
            lon, lat = centers[code]
            cell = land_cell_for(g, w, lon, lat)
            if cell >= 0:
                x, y = proj(lon, lat)
                ev["x"], ev["y"], ev["cell"] = round(x, 2), round(y, 2), cell
    events.sort(key=lambda e: e.get("date") or "")

    # ---- fema: county rows ------------------------------------------------
    per_county = {code: {"total": 0, **{t: 0 for t in TYPE_IDS}, "last_date": None} for code in county_names}
    for ev in events:
        code = ev["county"]
        if code in per_county:
            rec = per_county[code]
            rec["total"] += 1
            rec[ev["type"]] = rec.get(ev["type"], 0) + 1
            if ev.get("date") and (rec["last_date"] is None or ev["date"] > rec["last_date"]):
                rec["last_date"] = ev["date"]
    columns = ["geoid", "total", *TYPE_IDS, "last_date"]
    rows = [[code, rec["total"], *(rec.get(t, 0) for t in TYPE_IDS), rec["last_date"]] for code, rec in per_county.items()]

    # ---- fema: prefecture rows -------------------------------------------
    states = {}
    for abbr in pref_abbr.values():
        states[abbr] = {"total": 0, "statewide": 0, "by_type": {t: 0 for t in TYPE_IDS}}
    for ev in events:
        st = ev.get("state")
        if st and st in states:
            states[st]["total"] += 1
            states[st]["by_type"][ev["type"]] += 1

    recent_cut = (date.fromisoformat(AS_OF) - timedelta(days=RECENT_DAYS)).isoformat()
    recent = []
    for ev in reversed(events):
        if (ev.get("date") or "") < recent_cut:
            continue
        recent.append({
            "disaster": ev["id"],
            "type": ev["type"],
            "incident_type": ev["incident_type"],
            "title": ev["title"],
            "date": ev["date"],
            "state": ev.get("state"),
            "counties": [ev["county"]] if ev.get("county") else [],
            "statewide": not ev.get("county"),
            "areas": 1,
            "deaths": ev.get("deaths"),
            "loss_yuan": ev.get("loss_yuan"),
        })

    fema = {
        "window": [WINDOW_START, AS_OF],
        "as_of": AS_OF,
        "rule": "四川没有公开的「灾害宣告」登记册。这里统计的是中国地震台网正式测定并收入官方目录的"
                "四川 5.0 级以上（含少数有重大影响的 4.5–4.9 级）地震，以及省政府与统计公报明确记述的重大洪涝年份，"
                "按事件命中的县市区计数；同一事件只计一次。这是「被记录的事件数」，不是损失程度，也不等于灾害发生次数。"
                "未命中具体县市区的事件只计入市州与全省合计。",
        "types": EVENT_TYPES,
        "counties": {"columns": columns, "rows": rows},
        "states": states,
        "recent_days": RECENT_DAYS,
        "recent": recent,
        "events": events,
        "province_losses": research.get("province_losses") or {},
        "city_losses": research.get("city_losses") or {},
        "notes": research.get("notes"),
    }

    # ---- noaa: the same catalogue as a loss series ------------------------
    by_year = {}
    for ev in events:
        year = (ev.get("date") or "")[:4]
        if not year:
            continue
        rec = by_year.setdefault(year, {"year": int(year), "events": 0, "cost_usd": 0.0, "deaths": 0, "cost_known": 0})
        rec["events"] += 1
        if ev.get("loss_yuan") is not None:
            rec["cost_usd"] += float(ev["loss_yuan"])
            rec["cost_known"] += 1
        if ev.get("deaths") is not None:
            rec["deaths"] += int(ev["deaths"])
    series = [by_year[y] for y in sorted(by_year)]
    for rec in series:
        if not rec["cost_known"]:
            rec["cost_usd"] = None
        rec["unit"] = "元（直接经济损失）"

    costliest = sorted((e for e in events if e.get("loss_yuan") is not None), key=lambda e: -float(e["loss_yuan"]))[:10]
    national = {
        "events": len(events),
        "cost_usd": sum(float(e["loss_yuan"]) for e in events if e.get("loss_yuan") is not None),
        "deaths": sum(int(e["deaths"]) for e in events if e.get("deaths") is not None),
        "by_year": series,
        "costliest": [{"name": e["title"], "type": e["incident_type"] or e["type"], "begin": e["date"],
                       "cost_usd": e["loss_yuan"], "deaths": e.get("deaths")} for e in costliest],
        "cost_note": "直接经济损失只对来源公布过数值的事件求和；未公布的事件按 null 处理，不计入合计。",
    }
    # Per-prefecture loss from the same catalogue.
    nstates = {}
    for abbr in pref_abbr.values():
        nstates[abbr] = {"count": {t: 0 for t in TYPE_IDS}, "cost_usd": {t: 0.0 for t in TYPE_IDS}}
    for ev in events:
        st = ev.get("state")
        if st and st in nstates:
            nstates[st]["count"][ev["type"]] += 1
            if ev.get("loss_yuan") is not None:
                nstates[st]["cost_usd"][ev["type"]] += float(ev["loss_yuan"])
    for st in nstates.values():
        st["cost_usd"] = {k: (v if v else None) for k, v in st["cost_usd"].items()}

    noaa = {
        "years": [2008, 2025],
        "final": False,
        "unit": "元（直接经济损失，当年价格）",
        "rule": "四川省官方目录中的重大地震与重大洪涝年份，按事件发生年份汇总直接经济损失。只把来源公布过金额的事件相加；"
                "未公布金额的事件保留在事件数里、不进入成本合计。四川省层面的年度灾害损失与这里的"
                "事件目录口径不同，不可与市州数字相加。",
        "types": [{"id": t["id"], "name": t["name"]} for t in EVENT_TYPES],
        "states": nstates,
        "national": national,
    }

    out = {
        "version": 1,
        "vintage": {"fema": f"中国地震台网正式测定目录 2008–2025；省政府与统计公报重大洪涝记述（截至 {AS_OF}）",
                    "noaa": "同一事件目录的直接经济损失汇总；四川省 2023–2025 年度灾害损失"},
        "sources": ["datav_boundaries", "usgs_quakes"],
        "fema": fema,
        "noaa": noaa,
    }
    write_web("disasters.json", out)
    save_interim("_disasters", out)
