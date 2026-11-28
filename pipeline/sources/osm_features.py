"""OpenStreetMap features for the map, read from vector tiles.

The tiles are the OpenFreeMap planet build of the OpenMapTiles schema
(https://tiles.openfreemap.org) - no key, no rate limit, and the Chinese
place names are in the tiles ("name:zh" / "name:nonlatin").  Only what the
map needs is kept: expressways and trunk/primary roads, main-line railway,
named rivers, lakes, cities and towns, industrial land, military land,
universities, parks and airports.
"""

from __future__ import annotations

import json
import math
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from ..core.fetch import file_record, record_files
from ..core.mvt import decode_tile
from ..core.source import Source, SourceInfo

ZOOM = 9
TILE_SIZE = 4096

# lon_min, lat_min, lon_max, lat_max - Sichuan plus a margin.
BBOX = (96.4, 25.6, 109.0, 34.8)

BASE = "https://tiles.openfreemap.org/planet/20250122_001001_pt/{z}/{x}/{y}.pbf"
USER_AGENT = "scciv/1.0 (Sichuan civ map; open-data build)"


def ll_to_tile(lon: float, lat: float, zoom: int) -> tuple[int, int]:
    n = 1 << zoom
    x = int((lon + 180.0) / 360.0 * n)
    rad = math.radians(lat)
    y = int((1.0 - math.asinh(math.tan(rad)) / math.pi) / 2.0 * n)
    return x, y


def tile_lonlat(x: int, y: int, px: float, py: float, zoom: int) -> tuple[float, float]:
    n = 1 << zoom
    lon = (x * TILE_SIZE + px) / TILE_SIZE / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y * TILE_SIZE + py) / TILE_SIZE / n))))
    return lon, lat


class OsmFeatures(Source):
    info = SourceInfo(
        id="osm_features",
        title="OpenStreetMap 四川地物（矢量瓦片）",
        publisher="OpenStreetMap 贡献者（ODbL 1.0），由 OpenFreeMap 提供",
        homepage="https://openfreemap.org / https://www.openstreetmap.org/copyright",
        license="ODbL 1.0（需署名）",
        description=(
            "高速公路、国道与主干道、干线铁路、具名河流与湖泊、城市与乡镇、工业用地、军事用地、"
            "高校、公园和机场，取自 OpenStreetMap 并按 OpenMapTiles 模式整理。"
        ),
        used_for=["河流", "公路与铁路", "湖泊", "资源点位", "城市落位"],
    )

    def fetch(self, force: bool = False) -> None:
        x0, y0 = ll_to_tile(BBOX[0], BBOX[3], ZOOM)
        x1, y1 = ll_to_tile(BBOX[2], BBOX[1], ZOOM)
        todo = [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]

        def get(xy):
            x, y = xy
            path = self.raw_dir / "tiles" / str(ZOOM) / str(x) / f"{y}.pbf"
            if path.exists() and path.stat().st_size > 0:
                return
            url = BASE.format(z=ZOOM, x=x, y=y)
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(req, timeout=90) as r:
                    data = r.read()
            except Exception:
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(get, todo))

        records = {}
        for x, y in todo:
            path = self.raw_dir / "tiles" / str(ZOOM) / str(x) / f"{y}.pbf"
            if path.exists() and path.stat().st_size > 0:
                rel = path.relative_to(self.raw_dir).as_posix()
                records[rel] = file_record(path, BASE.format(z=ZOOM, x=x, y=y))
        record_files(self.id, records)

    def process(self) -> dict:
        roads, rail, rivers = [], [], []
        lakes, places = [], []
        industrial, military, campuses, parks, airports, peaks = [], [], [], [], [], []

        for path in sorted((self.raw_dir / "tiles").rglob("*.pbf")):
            try:
                layers = decode_tile(path.read_bytes())
            except Exception:
                continue
            x, y = int(path.parent.name), int(path.stem)

            def to_lonlat(ring):
                return [tile_lonlat(x, y, px, py, ZOOM) for px, py in ring]

            for feat in layers.get("transportation", []):
                attrs = feat["attrs"]
                cls = attrs.get("class")
                if cls not in ("motorway", "trunk", "primary", "rail"):
                    continue
                pts = [to_lonlat(r) for r in feat["rings"]]
                pts = [p for p in pts if len(p) > 1]
                if not pts:
                    continue
                name = attrs.get("name:zh") or attrs.get("name:nonlatin") or attrs.get("name") or ""
                if cls == "rail":
                    rail.append({"id": feat.get("id"), "name": name, "pts": pts[0]})
                else:
                    roads.append({"id": feat.get("id"), "highway": cls, "name": name, "ref": attrs.get("ref", ""), "pts": pts[0]})

            for feat in layers.get("waterway", []):
                attrs = feat["attrs"]
                name = attrs.get("name:zh") or attrs.get("name:nonlatin") or attrs.get("name") or ""
                if not name:
                    continue
                pts = [to_lonlat(r) for r in feat["rings"]]
                pts = [p for p in pts if len(p) > 1]
                if pts:
                    rivers.append({"name": name, "pts": pts[0]})

            for feat in layers.get("water", []):
                attrs = feat["attrs"]
                if attrs.get("class") not in ("lake", "pond"):
                    continue
                ring = feat["rings"][0] if feat["rings"] else []
                if len(ring) < 3:
                    continue
                pts = to_lonlat(ring)
                lakes.append({
                    "lon": pts[0][0],
                    "lat": pts[0][1],
                    "name": attrs.get("name:zh") or attrs.get("name:nonlatin") or attrs.get("name") or "",
                    "pts": pts,
                })

            for feat in layers.get("place", []):
                attrs = feat["attrs"]
                cls = attrs.get("class")
                if cls not in ("city", "town", "village"):
                    continue
                ring = feat["rings"][0] if feat["rings"] else []
                if not ring:
                    continue
                lon, lat = to_lonlat(ring)[0]
                places.append({
                    "lon": lon,
                    "lat": lat,
                    "place": cls,
                    "name": attrs.get("name:zh") or attrs.get("name:nonlatin") or attrs.get("name") or "",
                    "rank": attrs.get("rank"),
                    "population": attrs.get("population"),
                })

            for feat in layers.get("landuse", []):
                cls = feat["attrs"].get("class")
                ring = feat["rings"][0] if feat["rings"] else []
                if not ring:
                    continue
                lon, lat = to_lonlat(ring)[0]
                item = {"lon": lon, "lat": lat, "name": feat["attrs"].get("name:zh") or ""}
                if cls == "industrial":
                    industrial.append(item)
                elif cls == "military":
                    military.append(item)
                elif cls in ("university", "college"):
                    campuses.append(item)

            for feat in layers.get("park", []):
                ring = feat["rings"][0] if feat["rings"] else []
                if not ring:
                    continue
                lon, lat = to_lonlat(ring)[0]
                parks.append({"lon": lon, "lat": lat, "name": feat["attrs"].get("name:zh") or ""})

            for layer, bucket in (("aerodrome_label", airports), ("mountain_peak", peaks)):
                for feat in layers.get(layer, []):
                    ring = feat["rings"][0] if feat["rings"] else []
                    if not ring:
                        continue
                    lon, lat = to_lonlat(ring)[0]
                    attrs = feat["attrs"]
                    bucket.append({
                        "lon": lon,
                        "lat": lat,
                        "name": attrs.get("name:zh") or attrs.get("name:nonlatin") or attrs.get("name") or "",
                        "ele": attrs.get("ele"),
                    })

        return {
            "vintage": "OpenStreetMap（经 OpenFreeMap 全球矢量瓦片，2025-01-22 构建）",
            "roads": roads,
            "rail": rail,
            "rivers": rivers,
            "lakes": lakes,
            "places": places,
            "industrial": industrial,
            "military": military,
            "campuses": campuses,
            "parks": parks,
            "airports": airports,
            "peaks": peaks,
            "_files": [p.relative_to(self.raw_dir).as_posix() for p in (self.raw_dir / "tiles").rglob("*.pbf")],
        }
