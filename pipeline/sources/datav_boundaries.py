"""Administrative boundaries of Sichuan and its neighbours.

Source: DataV.GeoAtlas (阿里云 DataV 地图选择器), which serves the official
administrative divisions of the People's Republic of China as GeoJSON with
6-digit adcodes.  No API key, no registration.
"""

from __future__ import annotations

import json

from ..core.source import Source, SourceInfo

PROVINCE = 510000

# The provinces and municipalities that border Sichuan, drawn as "foreign land".
NEIGHBOURS = {
    500000: "重庆市",
    520000: "贵州省",
    530000: "云南省",
    540000: "青海省",
    610000: "陕西省",
    620000: "甘肃省",
    630000: "西藏自治区",
}

BASE = "https://geo.datav.aliyun.com/areas_v3/bound/"


def _rings(geom: dict) -> list[list[tuple[float, float]]]:
    t, c = geom["type"], geom["coordinates"]
    polys = [c] if t == "Polygon" else c if t == "MultiPolygon" else []
    return [[(round(x, 5), round(y, 5)) for x, y in ring] for poly in polys for ring in poly]


class DatavBoundaries(Source):
    info = SourceInfo(
        id="datav_boundaries",
        title="四川行政区划边界（DataV.GeoAtlas）",
        publisher="DataV.GeoAtlas / 阿里云（区划代码来自民政部）",
        homepage="https://geo.datav.aliyun.com/areas_v3/bound/510000_full.json",
        license="可免费使用，需署名（公开行政区划代码）",
        description=(
            "四川省轮廓、21 个市州与 183 个县市区的 GeoJSON 边界，以及重庆、贵州、云南、青海、"
            "陕西、甘肃、西藏 7 个相邻省级行政区的轮廓。"
        ),
        used_for=["陆地与水域", "市州与县市区边界", "城市落位"],
    )

    def fetch(self, force: bool = False) -> None:
        self.download(f"{BASE}{PROVINCE}.json", "sichuan.json", force=force)
        self.download(f"{BASE}{PROVINCE}_full.json", "sichuan_full.json", force=force)
        for code in self._prefecture_codes():
            self.download(f"{BASE}{code}_full.json", f"prefecture_{code}_full.json", force=force)
        for code in NEIGHBOURS:
            self.download(f"{BASE}{code}.json", f"neighbour_{code}.json", force=force)

    def _prefecture_codes(self) -> list[int]:
        path = self.raw_dir / "sichuan_full.json"
        if not path.exists():
            return []
        raw = json.loads(path.read_text(encoding="utf-8"))
        return sorted(f["properties"]["adcode"] for f in raw["features"])

    def process(self) -> dict:
        raw = json.loads((self.raw_dir / "sichuan_full.json").read_text(encoding="utf-8"))
        prefectures: dict[str, dict] = {}
        counties: dict[str, dict] = {}

        for feat in raw["features"]:
            props = feat["properties"]
            code = str(props["adcode"])
            rings = _rings(feat["geometry"])
            if props.get("level") == "city":
                prefectures[code] = {
                    "code": code,
                    "name": props["name"],
                    "center": props.get("center"),
                    "rings": rings,
                }

        for code in sorted(prefectures):
            path = self.raw_dir / f"prefecture_{code}_full.json"
            if not path.exists():
                continue
            sub = json.loads(path.read_text(encoding="utf-8"))
            for feat in sub["features"]:
                props = feat["properties"]
                if props.get("level") != "district":
                    continue
                ccode = str(props["adcode"])
                counties[ccode] = {
                    "code": ccode,
                    "name": props["name"],
                    "prefecture": code,
                    "center": props.get("center"),
                    "rings": _rings(feat["geometry"]),
                }

        province_rings: list[list[tuple[float, float]]] = []
        prov_path = self.raw_dir / "sichuan.json"
        if prov_path.exists():
            prov = json.loads(prov_path.read_text(encoding="utf-8"))["features"][0]
            province_rings = _rings(prov["geometry"])

        neighbours = {}
        for code in NEIGHBOURS:
            path = self.raw_dir / f"neighbour_{code}.json"
            if not path.exists():
                continue
            feat = json.loads(path.read_text(encoding="utf-8"))["features"][0]
            neighbours[str(code)] = {
                "code": str(code),
                "name": feat["properties"]["name"],
                "rings": _rings(feat["geometry"]),
            }

        return {
            "vintage": "DataV.GeoAtlas 行政区划边界（2024 年区划代码）",
            "province": {"code": str(PROVINCE), "name": "四川省", "rings": province_rings},
            "prefectures": prefectures,
            "counties": counties,
            "neighbours": neighbours,
            "_files": [
                p.relative_to(self.raw_dir).as_posix()
                for p in self.raw_dir.glob("*.json")
                if p.name != "manifest.json"
            ],
        }
