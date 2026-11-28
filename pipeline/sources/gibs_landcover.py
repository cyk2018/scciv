"""Land cover: NASA GIBS, MODIS Combined L3 IGBP Land Cover Type (annual).

GIBS serves the MODIS Aqua+Terra IGBP classification as 512 px PNG tiles in
geographic coordinates.  Level 7 of the "500m" tile matrix covers 2.25° per
tile, i.e. about 430 m per pixel over Sichuan.  The classification is the
standard 17-class IGBP scheme, which maps cleanly onto the map's land-cover
palette.
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo

LAYER = "MODIS_Combined_L3_IGBP_Land_Cover_Type_Annual"
TILE_MATRIX_SET = "500m"
LEVEL = 7
TIME = "2024-01-01"

COLORMAP_URL = "https://gibs.earthdata.nasa.gov/colormaps/v1.3/MODIS_IGBP_Land_Cover_Type.xml"
URL = (
    "https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/" + LAYER + f"/default/{TIME}/{TILE_MATRIX_SET}/{{level}}/{{row}}/{{col}}.png"
)

# lon_min, lat_min, lon_max, lat_max — Sichuan plus the neighbouring provinces.
BBOX = (96.2, 25.5, 109.1, 34.9)


def matrix_size(level: int) -> tuple[int, int]:
    """Tile matrix width/height: level 5 is 40x20 tiles, every level doubles."""
    k = 1 << (level - 5)
    return 40 * k, 20 * k


def tile_range(level: int, bbox: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
    lon0, lat0, lon1, lat1 = bbox
    cols, rows = matrix_size(level)
    tw, th = 360.0 / cols, 180.0 / rows
    x0, x1 = int((lon0 + 180.0) / tw), int((lon1 + 180.0) / tw)
    y0, y1 = int((90.0 - lat1) / th), int((90.0 - lat0) / th)
    return x0, x1, y0, y1


class GibsLandcover(Source):
    info = SourceInfo(
        id="gibs_landcover",
        title="MODIS 陆地覆盖（IGBP 分类，逐年）",
        publisher="NASA EOSDIS GIBS（戈达德交互可视化系统）与 LP DAAC",
        homepage="https://gibs.earthdata.nasa.gov/",
        license="公有领域（NASA）",
        description=(
            "覆盖整个地图范围的 MODIS IGBP 陆地覆盖分类（17 类：各类森林、灌丛、稀树草原、草地、湿地、耕地、"
            "城镇、镶嵌地、冰雪、裸地与水体），2024 年，四川境内约 430 米一个像元。"
        ),
        used_for=["土地覆盖", "每个六边形的土地覆盖占比", "地形绘制"],
    )

    def fetch(self, force: bool = False) -> None:
        x0, x1, y0, y1 = tile_range(LEVEL, BBOX)
        for col in range(x0, x1 + 1):
            for row in range(y0, y1 + 1):
                self.download(
                    URL.format(level=LEVEL, row=row, col=col),
                    f"igbp/{LEVEL}/{row}/{col}.png",
                    force=force,
                )
        self.download(COLORMAP_URL, "colormap.xml", force=force)

    def process(self) -> dict:
        x0, x1, y0, y1 = tile_range(LEVEL, BBOX)
        tiles = []
        for col in range(x0, x1 + 1):
            for row in range(y0, y1 + 1):
                path = self.raw_dir / "igbp" / str(LEVEL) / str(row) / f"{col}.png"
                if path.exists():
                    tiles.append({"row": row, "col": col, "file": f"igbp/{LEVEL}/{row}/{col}.png"})
        cols, rows = matrix_size(LEVEL)
        return {
            "vintage": f"MODIS 组合 L3 IGBP 陆地覆盖，{TIME}",
            "level": LEVEL,
            "tile_matrix_set": TILE_MATRIX_SET,
            "matrix_width": cols,
            "matrix_height": rows,
            "time": TIME,
            "tiles": tiles,
            "_files": [t["file"] for t in tiles] + ["colormap.xml"],
        }
