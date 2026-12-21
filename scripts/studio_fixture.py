"""Generate the original fictional Meridian district, metres in UTM 31N."""

import json
import math
from pathlib import Path
from random import Random
from typing import Any

from pyproj import Transformer
from shapely import affinity
from shapely.geometry import LineString, MultiPolygon, box, mapping
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from sonaris.geospatial.importer import reproject


def main() -> None:
    rng = Random(41)
    project = Transformer.from_crs(32631, 4326, always_xy=True)
    features: list[dict[str, Any]] = []

    def add(g: BaseGeometry, kind: str, **props: object) -> None:
        geom = reproject(affinity.translate(g, 500000, 1000000), project)
        features.append(
            {
                "type": "Feature",
                "geometry": mapping(geom),
                "properties": {"kind": kind, **props},
            }
        )

    add(box(0, 0, 1200, 900), "boundary")
    box(-520, -520, 1720, 1420)
    river = LineString(
        [
            (676 + 0.42 * (y - 450) + 70 * math.sin((y - 220) / 195), y)
            for y in range(-600, 1500, 30)
        ]
    )
    water = river.buffer(52, quad_segs=2)
    add(water, "land_use", category="water")
    park = affinity.rotate(box(92, 488, 351, 710), 12)
    parks = [
        park,
        affinity.rotate(box(891, 91, 1116, 228), -21),
        box(1143, 684, 1330, 860),
    ]
    for region in parks:
        add(region, "vegetation")
    corridors = [
        LineString(
            [(-500, 5), (120, 198), (450, 401), (618, 460), (1010, 470), (1730, 741)]
        ),
        LineString([(170, -500), (366, 327), (446, 778), (715, 1490)]),
        LineString([(-450, 995), (235, 803), (545, 726), (803, 698), (1660, 1100)]),
        LineString([(520, -500), (846, 110), (1010, 470), (1200, 1000), (1560, 1390)]),
    ]
    for road in corridors:
        add(road, "road")
    exclusion = unary_union(
        [water.buffer(18), *parks, *[r.buffer(17) for r in corridors]]
    )
    buildings = []
    for side, angle in [(0, 12), (1, -21)]:
        half = box(-520, -520, 1720, 1420).difference(water)
        assert isinstance(half, MultiPolygon)
        bank = sorted(half.geoms, key=lambda p: p.centroid.x)[side]
        for i in range(-13, 14):
            for horizontal in [True, False]:
                x = i * (70 if horizontal else 105)
                street: BaseGeometry = LineString(
                    [(-1800, x), (1800, x)] if horizontal else [(x, -1800), (x, 1800)]
                )
                street = affinity.translate(
                    affinity.rotate(street, angle, origin=(0, 0)), 600, 450
                ).intersection(bank.buffer(-7))
                if (
                    street.geom_type == "LineString"
                    and not street.is_empty
                    and street.length > 30
                ):
                    add(street, "road")
        for i in range(-13, 14):
            for j in range(-17, 18):
                for k in range(3):
                    x, y = 105 * i + 9 + 30 * k, 70 * j + 9
                    b = box(x, y, x + rng.randint(16, 27), y + rng.randint(28, 52))
                    b = affinity.translate(
                        affinity.rotate(b, angle, origin=(0, 0)), 600, 450
                    )
                    if (
                        bank.contains(b)
                        and not exclusion.intersects(b)
                        and rng.random() > 0.09
                    ):
                        buildings.append(b)
    for b in buildings:
        if b.intersects(box(-70, -70, 1270, 970)):
            add(b, "building", height_m=rng.randint(4, 32))
    assert len(features) < 1000
    data = {
        "type": "FeatureCollection",
        "crs": "EPSG:4326",
        "synthetic": True,
        "source": "Meridian · SONARIS seed 41",
        "license": "Original synthetic geometry",
        "features": features,
    }
    Path("sonaris/application/meridian.geojson").write_text(
        json.dumps(data, separators=(",", ":")), encoding="utf8"
    )


if __name__ == "__main__":
    main()
