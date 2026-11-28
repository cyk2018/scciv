"""The game-concept → real-data mapping for Sichuan, in one place.

Each yield is defined once here and exported to the browser, so the UI and the
Almanac always describe exactly what was computed.  Gold is 地区生产总值 (GDP);
the other yields count workers by industry, derived from the published
employment structure with a rule that is quoted in the Almanac.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core.paths import ROOT

RESEARCH = ROOT / "data" / "research"

# The 19 industry keys the app expects, with Chinese names.
INDUSTRIES = {
    "agriculture": "农、林、牧、渔业",
    "mining": "采矿业",
    "construction": "建筑业",
    "manufacturing": "制造业",
    "wholesale": "批发业",
    "retail": "零售业",
    "transportation": "交通运输、仓储和邮政业",
    "utilities": "电力、热力、燃气及水生产和供应业",
    "information": "信息传输、软件和信息技术服务业",
    "finance": "金融业",
    "real_estate": "房地产业",
    "professional": "科学研究和技术服务业",
    "management": "企业法人单位管理",
    "admin": "租赁和商务服务业",
    "education": "教育",
    "health": "卫生和社会工作",
    "arts": "文化、体育和娱乐业",
    "accommodation": "住宿和餐饮业",
    "other": "居民服务和其他服务业",
    "public_admin": "公共管理、社会保障和社会组织",
}

YIELDS = [
    {
        "key": "food",
        "icon": "y-food",
        "emoji": "🌾",
        "label": "粮食",
        "color": "#7fbf3f",
        "unit": "workers",
        "industries": ["agriculture"],
        "description": "第一产业（农、林、牧、渔业）从业人员人数。",
    },
    {
        "key": "production",
        "icon": "y-production",
        "emoji": "⚙️",
        "label": "产能",
        "color": "#d9823b",
        "unit": "workers",
        "industries": ["manufacturing", "construction", "mining"],
        "description": "第二产业从业人员人数（制造业、建筑业、采矿业）。",
    },
    {
        "key": "gold",
        "icon": "y-gold",
        "emoji": "💰",
        "label": "财富",
        "color": "#c9a45c",
        "unit": "usd",
        "industries": [],
        "description": "地区生产总值（当年价格，人民币），即地图上的「金币」。",
    },
    {
        "key": "science",
        "icon": "y-science",
        "emoji": "🔬",
        "label": "科技",
        "color": "#5aa9e6",
        "unit": "workers",
        "industries": ["professional", "information"],
        "description": "科学研究和技术服务业、信息传输软件和信息技术服务业从业人员人数。",
    },
    {
        "key": "culture",
        "icon": "y-culture",
        "emoji": "🎭",
        "label": "文教",
        "color": "#b07fd4",
        "unit": "workers",
        "industries": ["arts", "education"],
        "description": "文化体育娱乐业与教育从业人员人数。",
    },
]

# The published rule the derivation follows, quoted verbatim in the Almanac.
JOB_RULE = (
    "四川没有逐县的「按行业统计就业人数」公开数据，因此就业人数按下面的公开规则推导："
    "①总就业人数取各市州/县市区公布的年末就业人员；没有公布时，用常住人口 × 劳动参与率（全省统一系数）推算；"
    "②第一、第二、第三产业的从业人员比重，优先用公布的「三次产业从业人员」；没有公布时，用三次产业增加值比重代替"
    "（规则写明这是近似值）；"
    "③第二产业内部按采矿、制造业、建筑业的增加值比重拆分；没有公布时用全省结构（采矿业 3%、制造业 80%、建筑业 17%）；"
    "④第三产业内部按全省城镇单位就业人员的行业结构拆分，并按本地的三个信号调整："
    "旅游收入高则住宿餐饮与文娱上调，有高等学校则教育上调，人均产值高则金融、房地产与商务服务上调；"
    "⑤所有行业人数为四舍五入的估计值。"
)

# Fallback tertiary structure (share of tertiary employment) for the province.
TERTIARY_MIX = {
    "retail": 0.155,
    "wholesale": 0.055,
    "transportation": 0.085,
    "utilities": 0.028,
    "information": 0.045,
    "finance": 0.035,
    "real_estate": 0.030,
    "professional": 0.035,
    "management": 0.060,
    "admin": 0.045,
    "education": 0.135,
    "health": 0.105,
    "arts": 0.012,
    "accommodation": 0.085,
    "other": 0.095,
    "public_admin": 0.080,
}

SECONDARY_MIX = {"mining": 0.03, "manufacturing": 0.80, "construction": 0.17}

# Share of the population that works, used when no employment figure exists.
EMPLOYMENT_RATE = 0.46


def load_research(name: str) -> dict:
    """Load one of the researched statistics files (data/research/<name>.json)."""
    path = RESEARCH / f"{name}.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def research_files() -> list[Path]:
    if not RESEARCH.exists():
        return []
    return sorted(p for p in RESEARCH.glob("*.json") if p.name != "county_codes.json")


def norm_name(name: str) -> str:
    """'阿坝藏族羌族自治州' → '阿坝州'; '成都市' → '成都'."""
    for suffix in ("藏族羌族自治州", "藏族自治州", "彝族自治州", "回族自治州", "苗族自治州", "自治州"):
        if name.endswith(suffix):
            return name[: -len(suffix)] + "州"
    for suffix in ("地区", "市"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def derive_jobs(population, employed, sector_employment, value_added, tourism_per_capita=None, universities=None, gdp_per_capita=None):
    """Split a place's workers across the 19 industries (see JOB_RULE)."""
    pop = population or 0
    total = employed if employed else pop * EMPLOYMENT_RATE
    va = value_added or {}
    sector_employment = sector_employment or {}

    def sector_share(key):
        v = sector_employment.get(key)
        if v is not None:
            return float(v) / total if total else None
        if va.get(key) is not None and va.get("_total"):
            return float(va[key]) / float(va["_total"])
        return None

    s1 = sector_share("primary")
    s2 = sector_share("secondary")
    s3 = sector_share("tertiary")
    if s1 is None and s2 is None and s3 is None:
        s1, s2, s3 = 0.2, 0.35, 0.45
    if s1 is None:
        s1 = max(0.0, 1 - (s2 or 0) - (s3 or 0))
    if s2 is None:
        s2 = max(0.0, 1 - (s1 or 0) - (s3 or 0))
    if s3 is None:
        s3 = max(0.0, 1 - (s1 or 0) - (s2 or 0))
    total_share = s1 + s2 + s3 or 1.0
    s1, s2, s3 = s1 / total_share, s2 / total_share, s3 / total_share

    jobs = {k: 0.0 for k in INDUSTRIES}
    jobs["agriculture"] = total * s1

    mix = dict(SECONDARY_MIX)
    ind = va.get("industry_detail") or {}
    known = sum(v for v in ind.values() if v)
    if known and ind.get("manufacturing"):
        m_share = ind["manufacturing"] / known
        mix = {"mining": 0.03, "manufacturing": m_share, "construction": max(0.02, 0.97 - 0.03 - m_share)}
    for k, share in mix.items():
        jobs[k] = total * s2 * share

    mix3 = dict(TERTIARY_MIX)
    if tourism_per_capita is not None and tourism_per_capita > 800:
        boost = min(0.06, (tourism_per_capita - 800) / 20000)
        mix3["accommodation"] += boost
        mix3["arts"] += boost / 3
        mix3["retail"] += boost / 3
    if universities:
        mix3["education"] += min(0.05, universities * 0.004)
    if gdp_per_capita is not None and gdp_per_capita > 60000:
        mix3["finance"] += 0.02
        mix3["real_estate"] += 0.015
        mix3["management"] += 0.01
    scale = sum(mix3.values()) or 1.0
    for k, share in mix3.items():
        jobs[k] = total * s3 * (share / scale)
    return {"jobs": jobs, "estimated": True}


def yields_from_jobs(jobs: dict, gdp):
    """The five map yields from a jobs breakdown and a GDP figure."""
    def total(*keys):
        return int(round(sum(jobs.get(k, 0) for k in keys))) if jobs else 0

    return {
        "food": total("agriculture"),
        "production": total("manufacturing", "construction", "mining"),
        "gold": gdp,
        "science": total("professional", "information"),
        "culture": total("arts", "education"),
    }
