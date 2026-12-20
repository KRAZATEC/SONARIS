"""Validated input profile and projection for small local study areas."""

import json
from dataclasses import dataclass
from typing import Annotated, Literal, Self

import numpy as np
from numpy.typing import NDArray
from pydantic import Field, StrictBool, StrictFloat, model_validator
from pyproj import Transformer
from shapely import get_num_coordinates, transform
from shapely.errors import GEOSException
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

from . import MAX_INPUT, Contract, SpatialError, Text

type PointXY = tuple[
    Annotated[StrictFloat, Field(ge=-180, lt=180)],
    Annotated[StrictFloat, Field(ge=-80, le=84)],
]
type Ring = Annotated[list[PointXY], Field(min_length=4, max_length=2048)]
type Surface = Annotated[list[Ring], Field(min_length=1, max_length=64)]


class Line(Contract):
    type: Literal["LineString"]
    coordinates: list[PointXY] = Field(min_length=2, max_length=2048)


class PolygonInput(Contract):
    type: Literal["Polygon"]
    coordinates: Surface


class Multi(Contract):
    type: Literal["MultiPolygon"]
    coordinates: list[Surface] = Field(min_length=1, max_length=128)


class Properties(Contract):
    kind: Literal["boundary", "road", "building", "vegetation", "land_use"]
    height_m: StrictFloat | None = Field(default=None, gt=0, le=1000)
    category: Text | None = None


class Feature(Contract):
    type: Literal["Feature"]
    properties: Properties
    geometry: Line | PolygonInput | Multi = Field(discriminator="type")

    @model_validator(mode="after")
    def coherent(self) -> Self:
        p = self.properties
        if (
            (p.kind == "road") != isinstance(self.geometry, Line)
            or (p.kind == "land_use") != (p.category is not None)
            or (p.height_m is not None and p.kind != "building")
        ):
            raise ValueError("Incompatible feature")
        if not isinstance(self.geometry, Line):
            parts = (
                [self.geometry.coordinates]
                if isinstance(self.geometry, PolygonInput)
                else self.geometry.coordinates
            )
            if any(r[0] != r[-1] for part in parts for r in part):
                raise ValueError("Ring must be closed")
        return self


class Collection(Contract):
    type: Literal["FeatureCollection"]
    crs: Literal["EPSG:4326", "OGC:CRS84"]
    source: Text
    license: Text
    synthetic: StrictBool = False
    features: list[Feature]


@dataclass
class Projected:
    source: Collection
    crs: str
    boundary: BaseGeometry
    layers: dict[str, list[tuple[BaseGeometry, Properties]]]


def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate key")
    return result


def reproject[G: BaseGeometry](geometry: G, transformer: Transformer) -> G:
    def xy(coords: NDArray[np.float64]) -> NDArray[np.float64]:
        x, y = transformer.transform(coords[:, 0], coords[:, 1])
        return np.column_stack((x, y))

    return transform(geometry, xy)


def parse(raw: bytes) -> Projected:
    if len(raw) > MAX_INPUT:
        raise SpatialError("GEOMETRY_LIMIT", 413)
    try:
        obj = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
        if (
            isinstance(obj, dict)
            and isinstance(obj.get("features"), list)
            and len(obj["features"]) > 1000
        ):
            raise SpatialError("FEATURE_LIMIT", 413)
        if isinstance(obj, dict) and isinstance(obj.get("crs"), dict):
            crs = obj["crs"]
            if crs.get("type") == "name" and isinstance(crs.get("properties"), dict):
                obj["crs"] = crs["properties"].get("name")
        collection = Collection.model_validate(obj)
        if sum(f.properties.kind == "boundary" for f in collection.features) != 1:
            raise SpatialError("BOUNDARY_REQUIRED")
        geoms = [shape(f.geometry.model_dump()) for f in collection.features]

        if sum(int(get_num_coordinates(g)) for g in geoms) > 30000:
            raise SpatialError("VERTEX_LIMIT", 413)
        if any(g.is_empty or not g.is_valid or not g.is_simple for g in geoms):
            raise SpatialError("INVALID_TOPOLOGY")
        zones = {
            (int((lon + 180) // 6), lat < 0)
            for g in geoms
            for lon, lat in (g.bounds[:2], g.bounds[2:])
        }
        if len(zones) != 1:
            raise SpatialError("UNSUPPORTED_EXTENT")
        zone, south = zones.pop()
        crs = f"EPSG:{(32701 if south else 32601) + zone}"
        project = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
        metric = [reproject(g, project) for g in geoms]
        if any(not g.is_valid or g.is_empty for g in metric):
            raise SpatialError("INVALID_TOPOLOGY")
        if any(
            max(g.bounds[i + 2] for g in metric) - min(g.bounds[i] for g in metric)
            > 10000.000001
            for i in (0, 1)
        ):
            raise SpatialError("UNSUPPORTED_EXTENT")
        layers: dict[str, list[tuple[BaseGeometry, Properties]]] = {}
        for feature, geometry in zip(collection.features, metric, strict=True):
            layers.setdefault(feature.properties.kind, []).append(
                (geometry, feature.properties)
            )
        boundary = layers.pop("boundary")[0][0]
        if boundary.area < 1:
            raise SpatialError("INVALID_BOUNDARY")
        return Projected(collection, crs, boundary, layers)
    except (ValueError, TypeError, OverflowError, RecursionError, GEOSException) as exc:
        raise SpatialError("INVALID_GEOJSON") from exc
