"""sources.json – the Almanac's bibliography, generated from the registry + manifests.

Each source cites only the raw files its latest process() used (interim "files"),
or every manifest entry if it did not say. Statistical publications that this
project transcribed by hand are appended as reference entries (no raw files).
"""

from ..core.fetch import read_manifest
from ..core.store import load_interim_payload, write_web
from ..sources import SOURCES

REQUIRES: list[str] = []
PRODUCES = ["sources.json"]
RUN_LAST = True

# Hand-transcribed statistical publications: cited by the web data but not downloaded by a Source.
REFERENCE = [
    {
        "id": "sc_yearbook", "title": "四川统计年鉴", "publisher": "四川省统计局 · 中国统计出版社",
        "homepage": "https://tjj.sc.gov.cn/", "license": "政府公开信息（合理引用）",
        "description": "全省与 21 个市州的地区生产总值、三次产业增加值、就业人员、居民收入、城镇化率、旅游收入、进出口与土地利用等年度指标。",
        "vintage": "2023 卷（2022 年数据）与 2025 卷（2024 年数据）", "files": [],
    },
    {
        "id": "census_2020", "title": "第七次全国人口普查公报", "publisher": "四川省统计局 · 四川省第七次全国人口普查领导小组办公室",
        "homepage": "https://tjj.sc.gov.cn/", "license": "政府公开信息（合理引用）",
        "description": "2020 年 11 月 1 日零时的常住人口、年龄结构、受教育程度与城乡分布，按市州与县市区发布。",
        "vintage": "2020 年普查；后续年份取各市州统计公报的常住人口", "files": [],
    },
    {
        "id": "energy_bulletin", "title": "四川省能源与电力公开资料", "publisher": "四川省能源局 · 国网四川省电力公司 · 各电站公开资料",
        "homepage": "https://fgw.sc.gov.cn/", "license": "政府公开信息与企业公开资料（合理引用）",
        "description": "大型水电站、火电、风电与光伏电站的装机容量（MW），只收录超过规模门槛、且能公开定位的电站。",
        "vintage": "2025 年", "files": [],
    },
    {
        "id": "mining_bulletin", "title": "四川省矿产资源与矿山公开资料", "publisher": "四川省自然资源厅 · 各矿业企业公告",
        "homepage": "https://dnr.sc.gov.cn/", "license": "政府公开信息与企业公开资料（合理引用）",
        "description": "煤矿、天然气田、铁矿、锂矿、磷矿、井矿盐与金矿的年产量或年产能，单位见各条目。",
        "vintage": "2024–2025 年", "files": [],
    },
    {
        "id": "port_bulletin", "title": "港口货物、集装箱吞吐量", "publisher": "交通运输部",
        "homepage": "https://www.mot.gov.cn/", "license": "政府公开信息（合理引用）",
        "description": "泸州港与宜宾港的年度货物吞吐量与集装箱吞吐量。",
        "vintage": "2024 年全年", "files": [],
    },
    {
        "id": "caac_bulletin", "title": "全国民用运输机场吞吐量排名", "publisher": "中国民用航空局",
        "homepage": "https://www.caac.gov.cn/", "license": "政府公开信息（合理引用）",
        "description": "四川省内民用运输机场的旅客吞吐量与货邮吞吐量；机场坐标取自 OurAirports。",
        "vintage": "2025 年", "files": [],
    },
    {
        "id": "tourism_bulletin", "title": "四川省文化与旅游公开统计", "publisher": "四川省文化和旅游厅 · 各市州统计公报",
        "homepage": "https://wlt.sc.gov.cn/", "license": "政府公开信息（合理引用）",
        "description": "5A 级景区、世界遗产组成地与博物馆的年度接待游客量，以及市州旅游收入。",
        "vintage": "2025 年", "files": [],
    },
    {
        "id": "scciv", "title": "scciv 派生数据", "publisher": "本项目（由上述来源计算）",
        "homepage": "", "license": "MIT（代码）",
        "description": "由边界、高程、土地覆盖与统计资料派生的六边形归属、代表格子与地图标注。",
        "vintage": "2026-11", "files": [],
    },
]

# Display titles for the downloaded sources (ids stay the file contract).
TITLE_ZH = {
    "datav_boundaries": ("四川行政区划边界（DataV.GeoAtlas）", "DataV.GeoAtlas / 阿里云（区划代码来自民政部）",
                         "四川省 21 个市州与 183 个县市区的行政边界，用于投影、六边形归属与面积计算。"),
    "gibs_landcover": ("MODIS 土地覆盖（IGBP 分类，逐年）", "NASA EOSDIS GIBS / LP DAAC",
                       "2024 年土地覆盖分类，重采样到六边形后得到森林、耕地、草地、灌丛、湿地与建设用地的占比。"),
    "osm_features": ("OpenStreetMap 四川地物", "OpenStreetMap 贡献者（ODbL 1.0），由 OpenFreeMap 提供",
                     "公路、铁路、机场与高校等点位；道路走向是地图美术，不是交通量统计。"),
    "terrain_tiles": ("地形高程瓦片（SRTM）", "AWS Open Data（Mapzen terrarium，NASA SRTM 源数据）",
                      "每个六边形内部采样点的平均高程与起伏，用于地形着色、阴影与海拔透镜。"),
    "usgs_quakes": ("地震目录（USGS ComCat）", "美国地质调查局（USGS）",
                    "1900–2026 年四川及邻区 4.0 级以上地震的日期、震级、深度与震中。"),
}


def build() -> None:
    out = []
    for s in SOURCES:
        try:
            payload = load_interim_payload(s.id)
        except FileNotFoundError:
            payload = {}
        manifest = read_manifest(s.id)
        # Raw files the latest process() said it used, else cite every manifest entry.
        # Paths are normalized because Windows globs return backslashes.
        used = payload.get("files")
        used = None if used is None else sorted({str(f).replace("\\", "/") for f in used})
        names = [f for f in sorted(manifest) if f != "manifest.json"] if used is None else [f for f in used if f in manifest]
        if used is not None:
            missing = [f for f in used if f not in manifest]
            if missing:
                print(f"    ! {s.id}: {len(missing)} used file(s) missing from manifest")
        files = [
            {"file": name, "url": m["url"], "retrieved": m["retrieved"], "sha256": m["sha256"], "bytes": m["bytes"]}
            for name in names
            for m in [manifest[name]]
        ]
        vintage = payload.get("vintage")
        info = s.info.to_dict()
        zh = TITLE_ZH.get(s.id)
        if zh:
            info["title"], info["publisher"], info["description"] = zh
        out.append({**info, "vintage": vintage, "files": files})
    known = {s["id"] for s in out}
    out.extend(r for r in REFERENCE if r["id"] not in known)
    write_web("sources.json", out)
