# 数据契约（Data contracts）

管线（Python）与浏览器（`web/js`）就 `web/data/` 下的这些文件达成一致。要改一个字段，
先改这份文档，再同时改管线与前端。所有坐标都是**地图公里**：Albers 等积投影，原点在左上角，
y 轴**向下**（见 `pipeline/core/geo.py`）。按格子的数组长度是 `grid.cols * grid.rows`，
下标为 `row * cols + col`（尖顶、奇数行错列的六边形网格，见 `pipeline/core/hexgrid.py`
⇄ `web/js/hex.js`）。`null` 永远表示「没有数据」，**不能**用 `0` 代替「不知道」。

四川版与美国版（usaciv）共享同一套前端与同一套管线骨架，因此本文件与上游
`docs/DATA_CONTRACTS.md` 一一对应；凡是四川没有对应公开数据的地方，写明「留白」而不是填数。

## 管线约定

* **数据源**（`pipeline/sources/*.py`）自动发现：任何带 `info = SourceInfo(...)` 的 `Source` 子类。
  `process()` 返回一个 dict，可以带 `"vintage"`（口径说明）和 `"_files"`（本次处理真正用到的
  原始文件，相对 `data/raw/<id>/`；年鉴只引用这些文件）。
* **构建器**（`pipeline/build/*.py`）自动发现：带 `REQUIRES`、`PRODUCES` 和 `build()` 的模块。
  它们按依赖顺序执行。构建器产出的中间文件以 `_` 开头。没有 `build()` 的辅助模块
  （如 `sc_common.py`）很正常。
* **`_world` 中间文件**包含：`grid`、`projection`、`owner`、`county`、`states`（市州代码，顺序
  与 world.json 一致）、`counties`（县市区代码）、`water`、`cover`、`pct`。判断某个格子是否
  属于四川，必须用 `owner[cell] >= 0`。
* Python **只用标准库**。下载统一走 `Source.download()`，缓存在 `data/raw/<id>/`，
  并把出处记进 `manifest.json`。`--offline` 时源跳过探测请求、直接使用最新的完整缓存，
  缺失文件抛 `OfflineError`。
* **构建器自检。** `pipeline/build/` 下任意模块可以定义 `check(web_dir: Path) -> list[(level, message)]`，
  level 为 `PASS`、`NOTE`、`WARN`、`FAIL` 之一。`pipeline check` 在跑完自己的检查后会自动发现并
  执行它们（每行以模块名开头），所以新增构建器不必改 `pipeline/check.py`。规则：只读 `web_dir`
  （测试会把它指向一个极小的合成数据集）；**缺失的输出记 NOTE**（不能 WARN/FAIL：单元测试会用
  一份没有你文件的数据集跑一遍所有检查）；检查函数抛异常记 FAIL。除了校验文件结构
  （键、类型、null 规则、格子下标是否落在 world.json 范围内），再补几行数据质量小结（数量、覆盖率）。
* **人工整理的调研数据**（`data/research/counties.json`、`prefectures.json` 及 `counties.md`）
  是四川版的「原始数据账本」：中国不提供可编程下载的县级年鉴表，因此这些文件由人工从
  《四川统计年鉴》、各市县统计公报、七普公报中逐条抄录，并在 `counties.md` 里写明出处。
  管线只从这些文件读取数字，`sources.json` 记录它们的口径。

## world.json

```jsonc
{
  "version": 2,
  "grid": {"radius": 20.0, "cols": 35, "rows": 36},
  "width": 1169.5, "height": 1041.6, "margin": 60.0,
  "projection": {"type": "albers", "lat1": 28.0, "lat2": 34.0, "lat0": 30.0, "lon0": 104.0,
                  "min_x": -619.9, "max_y": 484.1},
  "owner":  [int],   // -1 水面/空白，-2 邻省境内（画成 40% 不透明的「境外」），>=0 是市州下标
  "county": [int],   // 县市区下标，-1 表示没有县市区落在这一格
  "elev":   [int],   // 米。陆地取陆地采样点的均值；水面取该格高程采样点的均值（<= 0）
  "elev_max": [int], // 可选：该格陆地采样点的最高高程（水面为 0），画雪线用
  "water":  [int],   // 0 陆地，1 海洋，2 海岸，3 湖泊与水库
  "relief": [int],   // 0 平原，1 丘陵，2 山地，3 高山。水面为 0
  "cover":  [int],   // 土地覆盖编号，见下表。0 = 未知/无
  "pct": {           // 该格陆地采样点的占比，0..100 整数
    "forest": [int], "crop": [int], "pasture": [int], "grass": [int], "shrub": [int],
    "wetland": [int], "developed": [int]
  },
  "tables": {"water": [...], "relief": [...], "cover": [...], "notes": {...}},
  "states":   [{"fips": "510100", "abbr": "成都", "name": "成都市"}],   // 21 个市州
  "counties": [{"geoid": "510104", "name": "锦江区"}],                    // 183 个县市区
  "rivers":   [{"name": "黑河", "rank": 1, "pts": [x0, y0, x1, y1, ...]}] // 90 条河流
}
```

陆地归属由**行政边界**（DataV.GeoAtlas）判定：采样点落在四川省内即为四川省陆地，落在邻省
境内记为 -2（画成 40% 不透明的「境外」），其余为空白。湖泊与水库按 MODIS 陆地覆盖的水体类别判定。
高程来自 SRTM（AWS terrarium 瓦片，zoom 8），每格按约 1.1 公里取样；较低的 60% 采样点都在
400 米以下且高差不足 60 米的格子按谷底处理，地貌等级下调一级。

土地覆盖编号（固定）：1 落叶阔叶林 · 2 常绿针叶林 · 3 针阔混交林 · 4 灌丛与疏林 · 5 草地 ·
6 牧场 · 7 耕地 · 8 湿地 · 9 城镇 · 10 裸岩与荒地 · 11 冰雪。

## cities.json

183 个县（市、区）级「城市」，按常住人口**降序**排列：

```jsonc
{
  "id": "510107",                 // 六位行政区划代码
  "name": "武侯区", "full": "武侯区（成都市）",
  "states": ["成都市"], "metro": false, "capital": false,  // capital：只有省政府所在地 青羊区 为 true
  "x": 123.4, "y": 567.8,         // 县市区驻地的真实位置（地图公里）
  "cell": 456,                    // 所在陆地格子的下标
  "population": 1201234, "employed": 456789,
  "yields": {"food": 15523, "production": 105925, "gold": 2.1e12, "science": 14708, "culture": 2524},
  "median_income": 68000, "median_rent": null, "home_value": null, "unemployment": 0.0578,
  "rent_burden": null,
  "gdp": 2.1e12, "gdp_year": 2024,          // 元；年份逐县标注（四川各县 GDP 年份不统一）
  "gdp_undisclosed": null,
  "growth": 0.0174, "growth_years": [2020, 2024],
  "counties": ["510107"],
  "footprint": [3721, 3722, 3845, "..."],   // 该县市区在地图上的格子
  "urban_rate": 0.87,
  "tourism_revenue_yi": 123.4
}
```

每个县的**就业行业表**另放在 **`jobs.json`** 里：这张表只被城市面板、城市视图与顾问团读，
地图首屏用不到，因此不塞进 `cities.json`（它会让首屏数据几乎翻倍）。首帧画出来之后，
应用以低优先级取回 `jobs.json`，把每个县的那一行写回城市记录上的 `jobs` 字段，
所以读 `city.jobs` 的地方照常工作（取不到就当没有，不影响面板打开）：

```jsonc
{
  "industries": ["agriculture", "mining", "construction", "manufacturing", "..."],  // 行业顺序
  "jobs": {"510107": [19582, 9058, 51331, 241560, "..."]}                          // 每个县一行，顺序同上
}
```

行的下标与 `industries` 一一对应：第 i 个数字是第 i 个行业的就业人数。某行业没有数据时
写 `0`（表本身就是「有多少人」，不是「知不知道」）。`states.json` 与 `nation.json` 里的
`jobs` 是对象形式，留在原处不动。

五个只给「城市视图」用的字段另放在 **`cities-detail.json`** 里，地图首屏用不到它们，
打开一个城市时才取（`app.loadCityDetail()` 把它们并回城市记录）：

```jsonc
{
  "510107": {
    "gdp_by_industry": {"manufacturing": 1.2e11, "...": null},
    "gdp_estimated": ["agriculture", "manufacturing", "construction", "mining"],  // 行业口径为推算值
    "pop_series": {"2020": 1000000, "2024": 1201234},
    "ranks": {"population": 12, "gdp": 20, "gdp_per_capita": 1, "growth": 301,
              "food": 1, "production": 1, "gold": 1, "science": 1, "culture": 1},
    "peers": ["510116", "510116", "..."]      // 与本县人口最接近的 5 个县市区
  }
}
```

* **`growth`**：人口增长率，`population(2024) / population(2020) - 1`，窗口固定为
  `growth_years = [2020, 2024]`（2020 为七普，2024 为各市县最新公报）。**绝对值超过 25% 时置
  `null`**：两年之间人口变动四分之一只能是口径问题（边界调整或两套统计标准），不是真实增长
  （与上游 `pipeline/build/growth.py` 同规则）。当前 183 个县市区全部有值，最大 +5.98%。
* **`ranks`**：在 183 个县市区里的名次，1 = 最高；`growth` 是 1 = 增长最快。**并列按人口顺序
  打破**——列表本身按人口降序，排序是稳定排序，所以同样的数值里，大的县排在前面。
  值为 `null` 的项名次也是 `null`。名次口径与上游 `add_ranks()` 完全一致。
* **`peers`**：与本县人口比值最接近（|log(p/q)|）的另外 5 个县市区。
* **`gdp_by_industry`**：三次产业增加值按全省产业结构拆分到 19 个行业，**是推算值**，
  页面上一律带 `≈`。`gdp_estimated` 列出哪些行业属于推算口径。
* **`median_income` / `median_rent` / `home_value` / `unemployment` / `rent_burden`**：四川不公布
  县级口径，一律 `null`（留白），前端不会渲染这些行。

## states.json

21 个市州，形状与城市一致：

```jsonc
{
  "fips": "510100", "abbr": "成都", "name": "成都市",
  "population": 21401234, "yields": {...}, "jobs": {...}, "employed": 9123456,
  "median_income": 68000, "median_rent": null, "home_value": null,
  "unemployment": null, "rent_burden": null,
  "gdp": 2.1e12, "gdp_year": 2023, "gdp_by_industry": {...},
  "growth": 0.0123, "growth_years": [2020, 2024],
  "urban_rate": 0.745,
  "ranks": {"food": 3, "production": 2, "gold": 1, "science": 5, "culture": 4},
  "label": {"x": 123.4, "y": 567.8, "angle": 0.0, "size": 40.0},  // 地图上的地名锚点
  "land": {"forest": 0.4, "crop": 0.2, "...": 0.0},   // 市州境内格子的土地覆盖占比
  "energy": {"total": 30000, "...": 0},                // 市州境内已标注的装机容量（MW）
  "tourism_revenue_yi": 8000.0, "universities_count": 54, "import_export_yi": 5000.0
}
```

`ranks` 只对五类产出排名（与上游 `states.json` 一致），**并列按列表顺序**（市州代码顺序）打破。
`growth` 的 25% 上限与城市一致。

## nation.json

四川整体，顶栏的产出与行业列表都来自这里：

```jsonc
{
  "vintage": "四川统计年鉴 2023 与各市州统计公报",
  "year": 2023,
  "gdp_vintage": "四川统计年鉴 2023（地区生产总值）",
  "nation": {"population": 8368, "yields": {...}, "jobs": {...}, "employed": 4100,
             "median_income": 65000, "urban_rate": 0.575, "gdp": 60132.9e8,
             "gdp_year": 2023, "gdp_by_industry": {...},
             "growth": -0.00038, "growth_years": [2020, 2024]},
  "yields": [...],          // 五类产出的定义（键、名称、说明）
  "industries": {"agriculture": "农业", "...": "..."},
  "rural_income_yuan": 21000
}
```

全省 `growth` 由 183 个县的 `pop_series` 汇总而来，同样受 25% 上限约束。

## lenses.json

19 个内置透镜，分 6 组：

```jsonc
{
  "vintage": "...",
  "groups": [{"id": "people", "name": "人口"}, {"id": "prosperity", "name": "财富"}, ...],
  "lenses": [{
    "id": "gdp_per_capita", "group": "prosperity", "name": "人均 GDP",
    "unit": "元/人", "format": "usd", "scale": "log", "ramp": ["#...", "#..."],
    "domain": [0.0, 200000.0],
    "source": "sc_yearbook", "description": "..."
  }]
}
```

每个透镜的 `values`（每格一个值，长度 = `grid.cols * grid.rows`）另放在
**`lenses/<id>.json`** 里：地图打开时是地形，不需要任何数值，点了哪个透镜才去取那一个文件。
`null` 表示该格没有该指标。`domain` 是色标的
取值区间，`scale` 为 `linear` 或 `log`。每个透镜的 `source` 必须是 `sources.json` 里存在的 id。

| 组 | 透镜 |
| --- | --- |
| 人口 | `density`、`population` |
| 财富 | `gdp`、`gdp_per_capita`、`income`、`urban_rate`、`tourism` |
| 知识 | `universities`、`science_jobs`、`culture_jobs` |
| 生活 | `employment`、`agri_jobs`、`industry_jobs` |
| 灾害 | `quakes` |
| 土地 | `forest`、`farmland`、`developed`、`grassland`、`elevation` |

## counties.json

县市区表格（视图「县市区」）：列式存储，前端按 `columns` 读。

```jsonc
{
  "vintage": "第七次全国人口普查（2020）、四川统计年鉴 2024/2025 与各市县统计公报",
  "fields": [{"key": "gdp", "label": "地区生产总值", "format": "money", "unit": "元",
              "higher_is": "neutral", "source": "sc_yearbook", "description": "..."}],
  "columns": ["geoid", "name", "state", "population", "pop_year", "land_km2", "density",
              "gdp", "gdp_year", "gdp_per_capita", "urban_rate", "grain_10k_t",
              "tourism_revenue_yi", "forest", "crop", "pasture", "developed", "cell"],
  "rows": [["510104", "锦江区", "成都市", 926000, "2024", "..."]]
}
```

18 列、183 行，行内下标与 `columns` 一一对应。`fields` 给出每一列的中文标签、单位、格式、
「越大越好还是越小越好」和来源 id。`tourism_revenue_yi` 全省没有县级口径，183 行全为 `null`；
`forest`/`crop`/`pasture`/`developed`/`cell` 对没有落到格子的 40 个县市区为 `null`
（35×36 的网格放不下它们，`cell` 也就没有位置）。

第 12 列的键是一个不透明的内部键（`fields` 里它的标签是「粮食产量」、单位「万吨」，
口径为《四川统计年鉴》的全年粮食总产量）；键名不参与计算，前端一律按 `fields` 的标签显示，
所以改键名不影响界面，但**改键名必须同时改** `pipeline/build/counties_sc.py`、
`data/research/*.json` 与本文件。

## resources.json

16 类资源、55 个已定位点位：

```jsonc
{
  "types": [{"id": "hydro", "name": "水电站", "unit": "MW", "source": "energy_bulletin", "...": "..."}],
  "items": [{"type": "hydro", "name": "白鹤滩水电站", "x": 556.8, "y": 869.9, "cell": 1066,
             "value": 16000, "detail": "MW（装机容量） · 2025 · ...", "state": "凉山州",
             "cbsa": "513426", "precision": "county", "status": "operating"}],
  "summary": {"note": "...", "national": {...}, "states": {...},
              "unplaced": [...], "precision_note": "县名可查的项目落在县行政中心；..."}
}
```

`precision` 是 `county` 或 `prefecture`：`county` 的点位要落在对应县市区内，`prefecture` 的
点位落在市州驻地近似位置，并在明细里标注「市州驻地近似」。`summary.unplaced` 是**查不到
具体格子**的项目（仍然列出来，不假装定位成功）。

## citizens.json

居民画像（城市视图的「居民」行）：

```jsonc
{
  "version": 1, "vintage": "第七次全国人口普查（2020年11月1日零时标准时点；公报发布于2021年）",
  "year": 2020, "sources": ["census_2020", "sc_yearbook"],
  "figures": {"age": 10, "education": 10, "workforce": 12},   // 每一行的图标总数
  "rows": {"age": "age", "education": "education", "workforce": "workforce"},
  "groups": {"age": [{"key": "child", "label": "少年儿童（0—14 岁）", "icon": "c-child", "lines": "..."}],
             "education": [...], "workforce": [...]},
  "rule": {"specialist_high": 1.5, "specialist_low": 0.67, "min_share": 0.01, "max_high": 4, "max_low": 2,
           "text": "图标数量用最大余数法取整，每一行的图标总数固定，前端只负责画。..."},
  "national": {"age": {...}, "education": {...}, "workforce": {...}, "specialists": []},
  "cities": {"510116": {"age": {...}, "education": {...}, "workforce": {...}, "specialists": [...]}}
}
```

图标数量用**最大余数法**取整，每一行的图标总数固定，前端只负责画。年龄与受教育程度来自
七普公报；**县市区不单独公布**这两项，城市视图里显示的是**所属市州的结构按本县常住人口等比
缩放**的推算值。就业结构用本县自己的行业人数汇总。

## districts.json

街区专业化（城市视图的「街区」行）：

```jsonc
{
  "version": 1, "vintage": "...",
  "rule": {"min_lq": 1.25, "min_jobs": 3000, "min_share": 0.01, "specialty_lq": 3.0,
           "specialty_jobs": 1500, "specialty_share": 0.004, "max_per_city": 5,
           "harbor_needs_water": true, "badge_lq": 4.0, "badge_share": 0.03,
           "text": "..."},
  "catalog": [{"id": "campus", "name": "科教园区", "icon": "d-campus", "color": "#4a7bd0",
               "naics": ["professional", "information", "education"], "own": [1], "sub": {...},
               "badge": {"id": "scientific", "label": "知识之城", "labels": {...}}, "description": "..."}],
  "industries": {"agriculture": {"name": "农业", "short": "农"}, "...": "..."},
  "cities": {"510116": {"districts": [...], "type": {...}, "badge": {...}}}
}
```

四川没有分行业建制单位的逐县就业表，因此街区按**本项目为每个县市区推导的行业就业人数**计算。
区位商 = 该县市区在街区各行业中的就业占比 ÷ 全省同一占比。街区按「超出全省常规水平的就业人数」
排序，每个城市最多 5 个。10 个街区类型的定义、配色与徽章都在 `catalog` 里。

## infrastructure.json

```jsonc
{
  "version": 1,
  "vintage": {"roads": "...", "rail": "...", "ports": "...", "airports": "..."},
  "rules": {"roads": "OpenStreetMap 中的 motorway、trunk 与 primary 道路，每 4 公里采样一次...",
            "rail": "...", "ports": "...", "airports": "..."},
  "road_classes": [{"id": "expressway", "name": "高速公路"}, {"id": "trunk", "name": "国道与主干道"}],
  "rail_tiers": [{"id": "main", "name": "干线铁路"}, {"id": "secondary", "name": "支线铁路"}],
  "hubs": {"L": "大型枢纽机场", "M": "中型枢纽机场", "S": "小型枢纽机场", "N": "非枢纽机场"},
  "roads": [[cellA, cellB, class, "..."], "..."],   // 148 条
  "rail":  [[cellA, cellB, tier], "..."],            // 5 条
  "ports": [{"name": "泸州港", "...": "..."}],         // 2 个
  "airports": [{"name": "成都双流国际机场", "...": "..."}]  // 18 个
}
```

道路与铁路来自 OpenStreetMap，是**地图艺术，不是交通量统计**；港口吞吐量来自交通运输部
《港口货物、集装箱吞吐量》2024 年全年表；机场吞吐量来自中国民航局 2025 年排名，位置取自
OurAirports 的真实跑道坐标。

## trade.json

```jsonc
{
  "version": 1, "rule": "四川没有公开的起讫点货运调查，因此本文件是按公开指标构造的示意流量...",
  "path_note": "路径是画线辅助，不是货运实际走线...",
  "units": {"value_musd": "百万元人民币（构造值）", "tons_k": "千吨（构造值）", "tmiles_m": "百万吨公里（构造值）"},
  "modes": [...], "commodities": {"01": "..."},
  "national_musd": {"domestic": 0.0, "import": 0.0, "export": 0.0},
  "zones": [{"id": "510100", "...": "..."}],   // 21 个城市圈
  "routes": [{"from": "510100", "to": "510700", "...": "..."}]  // 40 条通道
}
```

做法：以各市州的地区生产总值、第二产业增加值、进出口总额、社会消费品零售总额和公路里程
构造「经济规模 × 距离衰减」的引力模型（流量 ∝ 规模i × 规模j ÷ 距离^1.1），两方向相加后取最大的
40 对市州；再把 40 条通道的合计**校准到全省 GDP 的 8%**（一个明确写出的假设），
运输方式按距离与是否沿江、是否有铁路、是否有机场分配货值份额，商品构成按两市的产业结构抽取。
**数值只用于表达相对强弱，不能当作统计数字引用。**

## military.json

```jsonc
{
  "version": 1,
  "rule": "驻军城市只在有公开军用机场、且该场站落在本市州范围内时标注；没有现役军人居民统计，占比一律留空。",
  "rules": {"tier": "级别只按公开的机场类型与沿革划分，不按人数...", "names": "..."},
  "components": [...], "installations": [{"name": "...", "cell": 123, "tier": "base", "...": "..."}],
  "ranges": [], "states": {"成都": {...}}, "national": {"personnel": null, "spending": null, "...": null},
  "cities": {"510129": {...}}
}
```

中国不公布单个军事设施的人数、面积与经费，本文件也不推算：这些字段一律留空。场站只收录公开
资料能定位的军用机场；地图上的圆点表示机场位置，不代表边界范围。`ranges` 为空，
`national` 的人数、经费、退役军人数均为 `null`。

## wonders.json

```jsonc
{
  "version": 1,
  "vintage": {"scenic": "...", "heritage": "...", "universities": "...", "landmarks": "..."},
  "rules": [{"id": "scenic", "kind": "natural", "year": 2025, "text": "..."},
            {"id": "heritage", "kind": "monument", "...": "..."},
            {"id": "research_university", "kind": "university", "...": "..."},
            {"id": "landmark", "kind": "landmark", "curated": true, "text": "人工挑选，不按任何数据排名..."}],
  "national": {"park_visits": 0, "r1_universities": 0, "protected_sites": {...}, "...": "..."},
  "wonders": [{"kind": "natural", "name": "...", "cell": 123, "value": 0, "...": "..."}]  // 16 个
}
```

`kind` 只有 `natural`、`monument`、`university`、`landmark` 四种，前端只认这四种。
`landmark` 是**人工挑选**（水电工程、机场、港口、高速路网），不参与任何排名。

## disasters.json

```jsonc
{
  "version": 1,
  "fema": {"window": ["1900-01-01", "2026-11-01"], "as_of": "...",
           "rule": "四川没有公开的「灾害宣告」登记册。这里统计的是中国地震台网正式测定并收入官方目录的四川 5.0 级以上...",
           "types": [{"id": "earthquake", "name": "地震", "incident_types": ["Earthquake"]}],
           "counties": {"510104": 1}, "states": {"510100": 3}, "recent_days": 0, "recent": [],
           "events": [{"date": "...", "name": "...", "...": "..."}],   // 12 个事件
           "province_losses": {...}, "city_losses": {...}},
  "noaa": {"years": [2020, 2025], "final": true, "unit": "...",
           "rule": "...", "types": [...], "states": {"510100": {...}}, "national": {...}}
}
```

`fema` 与 `noaa` 两个命名沿用上游（美国 FEMA / NOAA 灾害登记册）的**字段结构**，以便前端
零改动复用灾害图层；四川的数据来自中国地震台网目录与省政府公开记述。含义是「被记录的事件数」，
不是损失程度；未公布金额的事件只计入事件数，不进入成本合计。市州层面的年度灾害损失与事件目录
口径不同，**不可相加**。

## sources.json

13 条来源记录：`{id, title, publisher, homepage, license, description, used_for, vintage,
files: [{file, url, retrieved, sha256, bytes}]}`。`files` 只列出最近一次 `process()` 真正用到的
文件（`_files`）。`sc_yearbook`、`census_2020` 等人工整理的来源没有可下载的原始文件，
`files` 为空，出处写在 `description` 与 `data/research/counties.md` 里。

## 浏览器模块边界（web/js）

* `world.js`：`prepareWorld(world, cities, extras) → w`，含 `w.grid`、`w.raw`、`w.stateColor[]`、
  `w.cityByCell: Map<cell, city>`；`applyLens(w, lens, band = null)` 设置 `w.colors`/`w.rgb`；
  导出 `WATER = -1`、`FOREIGN = -2`。
* `camera.js`：`Camera`，含 `fit()`、`toScreen()`、`toWorld()`、`zoomAt()`、`panBy()`、`centerOn()`、
  `flyTo(x, y, scale, ms)`、`step(dt) → bool stillMoving`、`view()`。
* `render/*` 负责绘制地图与旗帜，`main.js` 负责输入、状态与连线，`ui/*` 负责 DOM 面板。
* 状态对象 `state`（由 `main.js` 拥有）：`cities`、`lens`（lenses.json 里的一条，或 null = 地形）、
  `band`（归一化 0..1 的区间，或 null）、`hoverCell`、`selectedCity`、`selectedState`、
  `showResources`。
* 扩展位于 `web/js/ext/<name>/index.js`，导出 `install(app)`；`ext/index.js` 加载 `cityView`、
  `advisors` 等扩展。

### 首屏加载顺序

浏览器打开页面时并行取两样东西：`index.html` 里 `<link rel="modulepreload">` 列出的全部模块，
以及页头内联脚本发起的关键数据（`world` / `cities` / `nation` / `states` / `lenses` /
`resources`）。首帧画出来之后再在后台取：`sources.json`（年鉴与顾问团才读）、
`jobs.json`（就业行业表，低优先级取回）、`cities-detail.json`（城市视图才读）、
`infrastructure` / `military` / `wonders` / `trade`
（图层开关才读）。透镜的数值在点到那个透镜时才取 `lenses/<id>.json`。

## 留白规则（什么时候是 `null`）

四川没有公开对应数据的地方一律留空，前端不显示、不猜测、不用 0 代替：

| 字段 | 原因 |
| --- | --- |
| `median_income` / `median_rent` / `home_value` / `unemployment` / `rent_burden`（县级） | 中国不公布县级口径 |
| `gdp_undisclosed`、`states.json` 的 `gdp_estimated` | 四川口径没有「隐匿值」概念 |
| `military.json` 的 `national.personnel` / `spending` / `veterans` / `armed_forces_resident` | 不公布，也不推算 |
| `military.json` 的 `ranges` | 不画推算的射程 |
| `wonders.json` 中未公开客流的景区 | 没有来源就不写数 |
| `resources.json` 中查不到格子位置的项目 | 放进 `summary.unplaced`，不假装定位 |
| `counties.json` 的 `tourism_revenue_yi` | 没有县级旅游收入口径 |
| `cities.json` 中无格子的 40 个县市区 | 35×36 网格放不下，`cell` 与土地覆盖占比为 `null` |

推算值一律带 `≈` 或在 `rule.text` 里写明（例如行业 GDP 拆分、贸易通道的引力模型、
县级年龄与受教育程度按市州结构缩放）。

