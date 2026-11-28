"""Earthquakes in and around Sichuan, from the USGS ComCat catalogue.

ComCat is the public catalogue of the US Geological Survey: one CSV with every
event since 1900, its place, depth and magnitude.
"""

from __future__ import annotations

import csv
import io

from ..core.source import Source, SourceInfo

URL = (
    "https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv"
    "&starttime=1900-01-01&endtime=2026-12-31&minmagnitude=4.0"
    "&minlatitude=25.0&maxlatitude=35.5&minlongitude=95.5&maxlongitude=110.0"
)


class UsgsQuakes(Source):
    info = SourceInfo(
        id="usgs_quakes",
        title="地震目录（USGS ComCat）",
        publisher="美国地质调查局（USGS）",
        homepage="https://earthquake.usgs.gov/earthquakes/feed/",
        license="公有领域（美国政府作品）",
        description=(
            "1900–2026 年四川及邻区 4.0 级以上地震的日期、震级、深度与震中。"
        ),
        used_for=["地震透镜", "城市视图灾害"],
    )

    def fetch(self, force: bool = False) -> None:
        self.download(URL, "comcat_sichuan.csv", force=force)

    def process(self) -> dict:
        text = (self.raw_dir / "comcat_sichuan.csv").read_text(encoding="utf-8", errors="replace")
        rows = []
        reader = csv.DictReader(io.StringIO(text))
        for r in reader:
            try:
                lat = float(r["latitude"])
                lon = float(r["longitude"])
                mag = float(r["mag"]) if r.get("mag") else None
                depth = float(r["depth"]) if r.get("depth") else None
            except (TypeError, ValueError):
                continue
            rows.append({
                "time": r.get("time"),
                "lat": lat,
                "lon": lon,
                "mag": mag,
                "depth_km": depth,
                "place": r.get("place"),
                "id": r.get("id"),
            })
        rows.sort(key=lambda x: (x["time"] or ""))
        return {
            "vintage": "USGS ComCat 目录，1900–2026 年，M4.0 以上",
            "quakes": rows,
            "_files": ["comcat_sichuan.csv"],
        }
