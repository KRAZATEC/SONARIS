"""Bounded static GLB exchange. No file names, external resources or network loader."""

import base64
import itertools
import json
import math
import struct
from hashlib import sha256
from pathlib import Path
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import Field

from sonaris.config import Settings
from sonaris.geospatial import SpatialError, Text
from sonaris.physics import Frozen, Propagation, Source, Unit
from sonaris.simulation import Baseline, Comparison, Edit, Receiver, Scenario, compare
from sonaris.storage import scenarios, spatial

type P = tuple[float, float, float]
AXES = ((1, 0, 0), (0, 0, 1), (0, -1, 0))
LIMIT = 1_950_000


def render(p: P) -> P:
    e, n, u = p
    return e, u, -n


class Shape(Frozen):
    kind: Literal["building", "road", "vegetation", "water", "boundary"]
    rings: list[list[P]]
    height_m: float


class Asset(Frozen):
    schema_version: Literal["sonaris-city-1"]
    units: Literal["m"]
    axes: Literal["ENU to glTF +X east +Y up -Z north"]
    enu_to_render: tuple[tuple[int, int, int], ...]
    origin_wgs84: P
    bounds_enu: tuple[P, P]
    geometry_sha256: str
    mesh_sha256: str
    media_type: Literal["model/gltf-binary"]
    glb_base64: str = Field(max_length=1400000)
    geojson: str = Field(max_length=500000)
    attribution: Text
    license: Text
    scenario: Scenario


class World(Frozen):
    asset: Asset
    result: Comparison
    scenario_id: UUID | None
    shapes: list[Shape]
    receivers: list[P]
    sources: list[P]
    listener: P
    audio_credit: Literal["SONARIS procedural filtered noise v1 / CC0-1.0"] = (
        "SONARIS procedural filtered noise v1 / CC0-1.0"
    )
    assumptions: tuple[str, ...] = (
        "Illustrative simulated auralization. No recorded or recovered sound.",
        "Flat terrain. Missing building heights use 12 m. A building crossing adds one illustrative 900 Hz low-pass filter.",
        "Field levels use the point model. Listening gain is relative, limited and uncalibrated.",
    )


def glb(shapes: list[Shape]) -> bytes:
    from shapely import constrained_delaunay_triangles
    from shapely.errors import GEOSException
    from shapely.geometry import Polygon

    vertices: list[P] = []
    for shape in shapes:
        if shape.kind != "building":
            continue
        h = shape.height_m
        poly = Polygon(shape.rings[0], shape.rings[1:])
        if not poly.is_valid or poly.is_empty:
            raise SpatialError("INVALID_MESH")
        try:
            triangles = constrained_delaunay_triangles(poly)
        except GEOSException as exc:
            raise SpatialError("INVALID_MESH") from exc
        for face in triangles.geoms:
            assert isinstance(face, Polygon)
            vertices.extend(
                render((x, y, h)) for x, y, *_ in list(face.exterior.coords)[:3]
            )
        for ring in shape.rings:
            for a, b in itertools.pairwise(ring):
                top_a = (a[0], a[1], h)
                top_b = (b[0], b[1], h)
                vertices.extend(map(render, (a, b, top_a, top_a, b, top_b)))
        if len(vertices) > 81000:
            raise SpatialError("MESH_LIMIT", 413)
    if not vertices:
        raise SpatialError("BUILDINGS_REQUIRED")
    raw = b"".join(struct.pack("<3f", *v) for v in vertices)
    coords = list(zip(*struct.iter_unpack("<3f", raw), strict=True))
    doc = {
        "asset": {"version": "2.0", "generator": "SONARIS city 1"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "material": 0}]}],
        "materials": [{"doubleSided": True}],
        "buffers": [{"byteLength": len(raw)}],
        "bufferViews": [{"buffer": 0, "byteLength": len(raw), "target": 34962}],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": len(vertices),
                "type": "VEC3",
                "min": list(map(min, coords)),
                "max": list(map(max, coords)),
            }
        ],
    }
    data = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode()
    data += b" " * (-len(data) % 4)
    return (
        struct.pack(
            "<4sIII4s", b"glTF", 2, 28 + len(data) + len(raw), len(data), b"JSON"
        )
        + data
        + struct.pack("<I4s", len(raw), b"BIN\0")
        + raw
    )


def build(raw: bytes, result: Comparison, sid: UUID | None = None) -> World:
    from pyproj import Geod, Transformer
    from shapely.geometry import LineString, Polygon

    from sonaris.geospatial.importer import parse

    if len(raw) > 500000:
        raise SpatialError("SCENE_LIMIT", 413)
    region = parse(raw)
    spec = result.spec
    b = spec.baseline
    if b.frame != region.crs or b.version != sha256(raw).hexdigest():
        raise SpatialError("FRAME_MISMATCH")
    if (
        spec.seed > 2**53 - 1
        or not 1 <= len(b.sources) <= 8
        or b.screens
        or spec.variant
        or any(r.xyz_m is None for r in b.receivers)
    ):
        raise SpatialError("UNSUPPORTED_SCENE_PROFILE")
    if any(
        s.reference_distance_m > 100 or s.level_db < -100 or s.level_db > 180
        for s in b.sources
    ):
        raise SpatialError("INVALID_SCENE_LEVEL")
    inv = Transformer.from_crs(region.crs, 4326, always_xy=True)
    lon, lat = inv.transform(region.boundary.centroid.x, region.boundary.centroid.y)
    geod = Geod(ellps="WGS84")

    def local(x: float, y: float, z: float = 0) -> P:

        direction, _, distance = geod.inv(lon, lat, *inv.transform(x, y))
        if not math.isfinite(distance) or distance > 15000:
            raise SpatialError("OUTSIDE_SCENE")
        angle = math.radians(direction)
        return (
            round(distance * math.sin(angle), 4),
            round(distance * math.cos(angle), 4),
            z,
        )

    shapes: list[Shape] = []

    def rings(g: Polygon | LineString) -> list[list[P]]:
        lines = [g] if isinstance(g, LineString) else [g.exterior, *g.interiors]
        return [[local(x, y) for x, y in line.coords] for line in lines]

    for part in getattr(region.boundary, "geoms", [region.boundary]):
        shapes.append(Shape(kind="boundary", rings=rings(part), height_m=0))
    for kind, layer in region.layers.items():
        for geom, props in layer:
            if props.kind == "land_use" and props.category != "water":
                continue
            for part in getattr(geom, "geoms", [geom]):
                shapes.append(
                    Shape(
                        kind="water" if props.kind == "land_use" else props.kind,
                        rings=rings(part),
                        height_m=(props.height_m or 12) if kind == "building" else 0,
                    )
                )
    points = [p for shape in shapes for ring in shape.rings for p in ring]
    if len(points) > 15000:
        raise SpatialError("SCENE_LIMIT", 413)
    east, north, _ = zip(*points, strict=True)
    bounds = (
        (min(east), min(north), 0.0),
        (max(east), max(north), max(s.height_m for s in shapes)),
    )
    sources = [local(*s.xyz_m) for s in b.sources]
    receivers = [local(*r.xyz_m) for r in b.receivers if r.xyz_m]
    for p in sources + receivers:
        if not all(bounds[0][i] - 0.1 <= p[i] <= bounds[1][i] + 0.1 for i in (0, 1)):
            raise SpatialError("OUTSIDE_SCENE")
    mesh = glb(shapes)
    asset = Asset(
        schema_version="sonaris-city-1",
        units="m",
        axes="ENU to glTF +X east +Y up -Z north",
        enu_to_render=AXES,
        origin_wgs84=(lon, lat, 0),
        bounds_enu=bounds,
        geometry_sha256=b.version,
        mesh_sha256=sha256(mesh).hexdigest(),
        media_type="model/gltf-binary",
        glb_base64=base64.b64encode(mesh).decode(),
        geojson=raw.decode(),
        attribution=b.attribution,
        license=region.source.license,
        scenario=spec,
    )
    if len(asset.model_dump_json().encode()) > LIMIT:
        raise SpatialError("SCENE_LIMIT", 413)

    listener = min(receivers, key=lambda p: abs(math.dist(p, sources[0]) - 35))
    return World(
        asset=asset,
        result=result,
        scenario_id=sid,
        shapes=shapes,
        sources=sources,
        receivers=receivers,
        listener=listener,
    )


def import_scene(asset: Asset) -> World:
    # Recompile the bounded semantic input, then require byte-exact canonical GLB.
    # Untrusted GLB JSON, URIs, accessor offsets etc. are never passed to a loader.
    if len(asset.model_dump_json().encode()) > LIMIT:
        raise SpatialError("SCENE_LIMIT", 413)
    world = build(asset.geojson.encode(), compare(asset.scenario))
    if world.asset != asset:
        raise SpatialError("SCENE_INTEGRITY")
    return world


def from_run(settings: Settings, sid: UUID) -> World:
    result = scenarios.result(settings, sid)
    env = spatial.environment(settings, result.spec.baseline.id)
    return build(spatial.artifact(settings, env.geometry_artifact_id), result, sid)


def fixture() -> World:
    raw = Path(__file__).with_name("meridian.geojson").read_bytes()
    frame = uuid5(NAMESPACE_URL, "sonaris:meridian-41")
    unit = Unit(reference="dB SPL re 20 uPa", weighting="A", band="broadband")
    source = Source(
        id=uuid5(frame, "engine"),
        xyz_m=(500450, 1000401, 1.5),
        unit=unit,
        level_db=75,
        reference_distance_m=1,
        active_hours_utc=(8,),
    )
    b = Baseline(
        id=frame,
        version=sha256(raw).hexdigest(),
        frame="EPSG:32631",
        attribution="SONARIS Meridian / seed 41",
        origin="synthetic",
        unit=unit,
        propagation=Propagation(minimum_distance_m=1),
        sources=(source,),
        receivers=tuple(
            Receiver(
                cell_id=uuid5(frame, f"{x}-{y}"), xyz_m=(500000 + x, 1000000 + y, 1.5)
            )
            for x in range(25, 1200, 50)
            for y in range(25, 900, 50)
        ),
    )
    return build(
        raw,
        compare(
            Scenario(
                seed=41,
                hour_utc=8,
                baseline=b,
                edits=(Edit(source_id=source.id, energy_factor=0.25),),
            )
        ),
    )
