"""Original synthetic district drawn in metres, with no basemap or real survey."""

import json
from pathlib import Path

from pyproj import Transformer


def neighbourhood(size: int = 1000) -> bytes:
    inverse = Transformer.from_crs(32631, 4326, always_xy=True)
    features = []

    def add(kind: str, coords: list[tuple[int, int]], **properties: object) -> None:
        points = [inverse.transform(500000 + x, 1000000 + y) for x, y in coords]
        road = kind == "road"
        features.append(
            {
                "type": "Feature",
                "properties": {"kind": kind, **properties},
                "geometry": {
                    "type": "LineString" if road else "Polygon",
                    "coordinates": points if road else [points],
                },
            }
        )

    def rectangle(
        kind: str, x: int, y: int, w: int, h: int, **properties: object
    ) -> None:
        add(
            kind, [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)], **properties
        )

    rectangle("boundary", 0, 0, size, size)
    if size == 1000:
        for i in (125, 375, 625, 875):
            add("road", [(i, 0), (i, 1000)])
            add("road", [(0, i), (1000, i)])
        rectangle("land_use", 0, 0, 500, 1000, category="residential")
        rectangle("land_use", 500, 0, 500, 1000, category="mixed")
        rectangle("vegetation", 400, 400, 200, 200)
        for i in range(10):
            for j in range(10):
                if i in (4, 5) and j in (4, 5):
                    continue
                rectangle(
                    "building",
                    i * 100 + 40,
                    j * 100 + 40,
                    40,
                    35,
                    height_m=None if (i + j) % 4 == 0 else 6 + 3 * ((2 * i + j) % 5),
                )
    return json.dumps(
        {
            "type": "FeatureCollection",
            "crs": {"type": "name", "properties": {"name": "EPSG:4326"}},
            "source": "SONARIS synthetic neighbourhood v1",
            "synthetic": True,
            "license": "Original project fixture, license pending",
            "features": features,
        },
        separators=(",", ":"),
    ).encode()


if __name__ == "__main__":
    with Path(__file__).with_suffix(".geojson").open("xb") as dest:
        dest.write(neighbourhood())
