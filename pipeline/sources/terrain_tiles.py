"""Elevation tiles (AWS "terrarium", derived from SRTM).

The map is a ~20 km hex grid, so the elevation source only has to be good
enough to classify relief and to put a snow line on the ranges: a 20 km hex is
sampled on a ~1.5 km lattice, and zoom 8 tiles carry ~550 m of ground per
pixel.  Tiles are the public AWS Open Data mirror of Mapzen's terrain tiles,
which need no key.
"""

from __future__ import annotations

import math

from ..core.source import Source, SourceInfo

ZOOM = 8
TILE = 256

# lon_min, lat_min, lon_max, lat_max — Sichuan plus the neighbouring provinces.
BBOX = (96.2, 25.5, 109.1, 34.9)

URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"


def lon_to_tile_x(lon: float, zoom: int) -> int:
    return int((lon + 180.0) / 360.0 * (1 << zoom))


def lat_to_tile_y(lat: float, zoom: int) -> int:
    rad = math.radians(lat)
    return int((1.0 - math.asinh(math.tan(rad)) / math.pi) / 2.0 * (1 << zoom))


def tile_range(zoom: int, bbox: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
    lon0, lat0, lon1, lat1 = bbox
    x0, x1 = lon_to_tile_x(lon0, zoom), lon_to_tile_x(lon1, zoom)
    y0, y1 = lat_to_tile_y(lat1, zoom), lat_to_tile_y(lat0, zoom)
    return x0, x1, y0, y1


class TerrainTiles(Source):
    info = SourceInfo(
        id="terrain_tiles",
        title="地形高程瓦片（terrarium / SRTM）",
        publisher="AWS 开放数据（Mapzen 地形瓦片，源数据为 NASA SRTM）",
        homepage="https://registry.opendata.aws/terrain-tiles/",
        license="公有领域（SRTM）；瓦片按 AWS 开放数据条款发布",
        description=(
            "整个地图范围的高程 PNG 瓦片，采用 terrarium 编码（高程 = R×256 + G + B/256 − 32768 米），"
            "缩放级别 8，覆盖四川与相邻省级行政区。"
        ),
        used_for=["高程", "地貌起伏", "雪线"],
    )

    def fetch(self, force: bool = False) -> None:
        x0, x1, y0, y1 = tile_range(ZOOM, BBOX)
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                self.download(URL.format(z=ZOOM, x=x, y=y), f"terrarium/{ZOOM}/{x}/{y}.png", force=force)

    def process(self) -> dict:
        x0, x1, y0, y1 = tile_range(ZOOM, BBOX)
        tiles = []
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                path = self.raw_dir / "terrarium" / str(ZOOM) / str(x) / f"{y}.png"
                if path.exists():
                    tiles.append({"x": x, "y": y, "file": f"terrarium/{ZOOM}/{x}/{y}.png"})
        return {
            "vintage": "SRTM（经 AWS terrarium 瓦片，缩放级别 8）",
            "zoom": ZOOM,
            "tile_size": TILE,
            "bbox": list(BBOX),
            "encoding": "terrarium",
            "tiles": tiles,
            "_files": [t["file"] for t in tiles],
        }
