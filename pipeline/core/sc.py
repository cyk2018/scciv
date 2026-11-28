"""The Sichuan map's shared geometry: projection, hex grid and the sampling
lattice.  Both the map builder and the raster-backed sources use it, so they
agree on where every hex is."""

from __future__ import annotations

from .geo import Albers, MapProjection
from .hexgrid import HexGrid, hex_lattice

HEX_RADIUS_KM = 20.0
MARGIN_KM = 60.0
SAMPLE_STEP_KM = 1.1

# Albers equal-area conic with standard parallels through the province.
PROJ = Albers(lat1=28.0, lat2=34.0, lat0=30.0, lon0=104.0)


def province_extent(rings) -> tuple[float, float, float, float]:
    """(min_x, max_x, min_y, max_y) of the projected province outline."""
    xs, ys = [], []
    for ring in rings:
        for lon, lat in ring:
            x, y = PROJ(lon, lat)
            xs.append(x)
            ys.append(y)
    return min(xs), max(xs), min(ys), max(ys)


def make_grid(rings):
    """The hex grid covering the province, with the map projection."""
    min_x, max_x, min_y, max_y = province_extent(rings)
    proj = MapProjection(min_x=min_x, max_y=max_y, margin=MARGIN_KM, projection=PROJ)
    width = (max_x - min_x) + 2 * MARGIN_KM
    height = (max_y - min_y) + 2 * MARGIN_KM
    grid = HexGrid.covering(width, height, HEX_RADIUS_KM)
    return grid, proj, {"min_x": min_x, "max_y": max_y, "width": width, "height": height}


def lattice() -> list[tuple[float, float]]:
    return hex_lattice(HEX_RADIUS_KM, SAMPLE_STEP_KM)


def cell_centres(grid, proj) -> list[tuple[float, float]]:
    """(lon, lat) of every cell centre."""
    out = []
    for i in range(grid.size):
        x, y = grid.center(*grid.col_row(i))
        out.append(proj.inverse(x, y))
    return out
