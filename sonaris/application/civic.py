"""CIVICSCENE Block v1 subset. Only semantic ground-floor boxes, never files."""

import json
import math
from typing import Annotated, Literal

from pydantic import Field, StrictFloat, TypeAdapter

from sonaris.geospatial import SpatialError
from sonaris.geospatial.importer import parse
from sonaris.physics import Frozen

type Dimension = Annotated[StrictFloat, Field(gt=0, le=1000)]


class Block(Frozen):
    schemaVersion: Literal[1] = 1
    id: str = Field(pattern=r"^[A-Za-z0-9_ -]{1,60}$")
    kind: Literal["wall", "obstacle"]
    floor: Literal[0]
    center: tuple[StrictFloat, StrictFloat, StrictFloat]
    size: tuple[Dimension, Dimension, Dimension]
    color: str = Field(pattern=r"^#[0-9a-f]{6}$")
    heightM: StrictFloat = Field(default=2.2, gt=0, le=4)
    sourceNode: None = None
    sourcePath: None = None
    triangles: None = None
    footprint: None = None


def civic_geojson(
    blocks: list[object],
    *,
    longitude: float,
    latitude: float,
    attribution: str,
    license_text: str,
) -> bytes:
    """Convert verified extras.civicscene records with caller-supplied ENU anchor."""
    from pyproj import Geod

    if (
        not 1 <= len(blocks) <= 999
        or not -180 <= longitude < 180
        or not -80 <= latitude <= 84
    ):
        raise SpatialError("CIVIC_EXTENT")
    boxes = TypeAdapter(list[Block]).validate_python(blocks)
    if len({b.id for b in boxes}) != len(boxes):
        raise SpatialError("CIVIC_DUPLICATE")
    geod = Geod(ellps="WGS84")

    def feature(
        x: float, y: float, w: float, d: float, h: float | None
    ) -> dict[str, object]:
        ring = []
        for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)):
            e, n = x + dx * w / 2, y + dy * d / 2
            lon, lat, _ = geod.fwd(
                longitude, latitude, math.degrees(math.atan2(e, n)), math.hypot(e, n)
            )
            ring.append((lon, lat))
        return {
            "type": "Feature",
            "properties": {"kind": "building" if h else "boundary", "height_m": h},
            "geometry": {"type": "Polygon", "coordinates": [ring]},
        }

    extent = 0.0
    features = []
    for box in boxes:
        x, y, z = box.center
        w, d, h = box.size
        extent = max(extent, abs(x) + w / 2, abs(y) + d / 2)
        if abs(z - h / 2) > 0.001 or extent > 4900:
            raise SpatialError("CIVIC_EXTENT")
        features.append(feature(x, y, w, d, h))
    side = 2 * (extent + 10)
    features.insert(0, feature(0, 0, side, side, None))
    raw = json.dumps(
        {
            "type": "FeatureCollection",
            "crs": "EPSG:4326",
            "source": attribution,
            "license": license_text,
            "features": features,
        },
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode()
    parse(raw)
    return raw
