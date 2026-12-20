import json
import math
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient
from hypothesis import given
from hypothesis import settings as property_settings
from hypothesis import strategies as st
from pydantic import ValidationError
from pyproj import Transformer
from shapely.geometry import shape
from sqlalchemy.exc import IntegrityError
from test_audio import FixtureModel, encode, signal

from backend.app import create_app
from fixtures.neighbourhood import neighbourhood
from sonaris.acoustic.models import Grouping
from sonaris.config import Settings
from sonaris.geospatial import MAX_INPUT, Bundle, Location, Options, SpatialError
from sonaris.geospatial.grid import compile_grid, export
from sonaris.geospatial.importer import parse
from sonaris.graph import matrices
from sonaris.storage import engine_for, initialize, spatial
from sonaris.storage.audio import analyze, observations

OPTIONS = Options(name="Synthetic", attribution="SONARIS")
INVERSE = Transformer.from_crs(32631, 4326, always_xy=True)


def point(x: float, y: float) -> tuple[float, float]:
    return INVERSE.transform(500000 + x, 1000000 + y)


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("SONARIS_DATA_ROOT", str(tmp_path / "spatial"))
    config = Settings.load()
    initialize(config)
    return config


@pytest.fixture(scope="module")
def full() -> Bundle:
    return compile_grid(Path("fixtures/neighbourhood.geojson").read_bytes(), OPTIONS)


def check_graph(b: Bundle) -> None:
    assert all(
        e.source < e.target and math.isfinite(e.weight) and 0 < e.weight <= 1
        for e in b.edges
    )
    assert len({(e.source, e.target) for e in b.edges}) == len(b.edges)
    w, l = matrices(b.cells, b.edges)
    assert (w - w.T).nnz == 0 and w.nnz == 2 * len(b.edges)
    assert not w.diagonal().any() and (l - l.T).nnz == 0
    assert np.allclose(l @ np.ones(len(b.cells)), 0, atol=1e-12)


def test_full(full: Bundle) -> None:
    env = full.environment
    assert len(full.cells) == 1600 and env.projected_crs == "EPSG:32631"
    assert env.graph.components == 1 and env.graph.isolated == 0
    assert len(full.edges) == 3120
    assert sum(c.area_m2 for c in full.cells) == pytest.approx(1e6, abs=0.001)
    assert math.dist(
        full.cells[0].centroid_m, full.cells[1].centroid_m
    ) == pytest.approx(25, abs=1e-6)
    assert full.cells[0].context.road_distance_m == pytest.approx(112.5, abs=1e-6)
    assert full.cells[0].context.building_fraction == 0
    assert full.cells[41].context.building_fraction == pytest.approx(
        100 / 625, abs=1e-6
    )
    assert full.cells[41].context.max_known_height_m is None
    assert "building_heights" in full.cells[41].context.missing
    assert full.cells[45].context.max_known_height_m == 12
    assert full.cells[20 * 40 + 20].context.vegetation_fraction == pytest.approx(1)
    assert full.cells[-1].context.land_use == "mixed"
    check_graph(full)
    assert len({round(e.weight, 5) for e in full.edges}) > 2
    doc = json.loads(export(full))
    assert doc["type"] == "FeatureCollection" and len(doc["features"]) == 1600
    assert all(shape(f["geometry"]).is_valid for f in doc["features"])


@given(st.integers(15, 105), st.integers(10, 55))
@property_settings(max_examples=14, deadline=None, derandomize=True)
def test_repeat_and_clip(size: int, cell: int) -> None:
    raw = neighbourhood(size)
    options = Options(name="a", attribution="test", cell_size_m=cell)
    first = compile_grid(raw, options)
    second = compile_grid(raw, options)
    assert first == second
    assert len(first.cells) == math.ceil(size / cell) ** 2
    assert sum(c.area_m2 for c in first.cells) == pytest.approx(size**2, abs=1e-5)
    check_graph(first)


def test_stable_grid() -> None:
    raw = neighbourhood(50)
    first = compile_grid(raw, OPTIONS)
    second = compile_grid(
        raw,
        Options(
            name="Synthetic", attribution="SONARIS", cell_size_m=25.0, sigma_m=50.0
        ),
    )
    assert first == second
    assert first.cells[0].context.building_fraction is None
    assert first.cells[0].context.road_distance_m is None
    assert first.edges[0].weight == pytest.approx(math.exp(-0.125))
    with pytest.raises(ValueError):
        matrices(first.cells, [first.edges[0]] * 2)


def test_disjoint(workspace: Settings) -> None:
    doc = json.loads(neighbourhood(50))

    def square(x: int) -> list[list[tuple[float, float]]]:
        return [
            [point(x, 0), point(x + 5, 0), point(x + 5, 5), point(x, 5), point(x, 0)]
        ]

    doc["features"][0]["geometry"] = {
        "type": "MultiPolygon",
        "coordinates": [square(0), square(10), square(50)],
    }
    raw = json.dumps(doc).encode()
    env = spatial.import_environment(workspace, raw, OPTIONS)
    b = spatial.load(workspace, env.id)
    assert len(b.cells) == env.graph.isolated == env.graph.components == 3
    assert not b.edges
    check_graph(b)
    x, y = point(7, 2)
    with pytest.raises(SpatialError, match="OUTSIDE_ENVIRONMENT"):
        spatial.locate(
            workspace, Location(environment_id=env.id, longitude=x, latitude=y)
        )


@pytest.mark.parametrize(
    "bad",
    [
        "latitude",
        "longitude",
        "open",
        "crossing",
        "nan",
        "type",
        "zone",
        "wide",
        "height",
        "license",
        "crs",
        "duplicate",
        "empty",
        "missing",
        "extra",
    ],
)
def test_invalid(bad: str) -> None:
    doc = json.loads(neighbourhood(50))
    feature = doc["features"][0]
    ring = feature["geometry"]["coordinates"][0]
    match bad:
        case "latitude":
            ring[1][1] = 95
        case "longitude":
            ring[1][0] = 185
        case "open":
            ring.pop()
        case "crossing":
            ring[1], ring[2] = ring[2], ring[1]
        case "nan":
            ring[1][0] = float("nan")
        case "type":
            feature["geometry"]["type"] = "Point"
        case "zone":
            ring[1][0] = 6.1
        case "wide":
            ring[1][0] = 3.2
        case "height":
            feature["properties"]["height_m"] = -5
        case "license":
            doc["license"] = " "
        case "crs":
            doc["crs"] = "EPSG:3857"
        case "duplicate":
            doc["features"].append(feature)
        case "empty":
            doc["features"] = []
        case "missing":
            del doc["crs"]
        case "extra":
            feature["properties"]["url"] = "https://example.invalid"
    with pytest.raises(SpatialError):
        parse(json.dumps(doc).encode())


def test_limits() -> None:
    doc = json.loads(neighbourhood(50))
    doc["features"] *= 1001
    for raw in [b"x" * (MAX_INPUT + 1), json.dumps(doc).encode(), neighbourhood(51)]:
        with pytest.raises(SpatialError) as exc:
            compile_grid(raw, OPTIONS, 4)
        assert exc.value.status == 413
    with pytest.raises(ValidationError):
        Options(name="A", attribution=" ")
    with pytest.raises(ValidationError):
        Location(environment_id=uuid4(), longitude=3)


def test_roundtrip(workspace: Settings) -> None:
    raw = neighbourhood(50)
    env = spatial.import_environment(workspace, raw, OPTIONS)
    initialize(workspace)
    assert spatial.import_environment(workspace, raw, OPTIONS) == env
    b = spatial.load(Settings.load(), env.id)
    assert b == compile_grid(raw, OPTIONS)
    assert b.environment == env
    assert json.loads(export(b)) == json.loads(
        spatial.artifact(workspace, env.export_artifact_id)
    )
    assert spatial.artifact(workspace, env.geometry_artifact_id) == raw
    assert len(b.edges) == 4
    with engine_for(workspace).begin() as db, pytest.raises(IntegrityError):
        db.exec_driver_sql("INSERT INTO spatial_edges SELECT * FROM spatial_edges")
    path = workspace.artifact(str(env.export_artifact_id))
    path.write_bytes(b"x" * path.stat().st_size)
    with pytest.raises(SpatialError, match="DAMAGED"):
        spatial.artifact(workspace, env.export_artifact_id)


def test_hole_and_overlay(workspace: Settings) -> None:
    doc = json.loads(neighbourhood(50))
    hole = [point(5, 5), point(5, 15), point(15, 15), point(15, 5), point(5, 5)]
    doc["features"][0]["geometry"]["coordinates"].append(hole)
    footprint = [point(30, 5), point(40, 5), point(40, 15), point(30, 15), point(30, 5)]
    for h in [None, 12]:
        doc["features"].append(
            {
                "type": "Feature",
                "geometry": {"type": "Polygon", "coordinates": [footprint]},
                "properties": {"kind": "building", "height_m": h},
            }
        )
    env = spatial.import_environment(workspace, json.dumps(doc).encode(), OPTIONS)
    b = spatial.load(workspace, env.id)
    assert sum(c.area_m2 for c in b.cells) == pytest.approx(2400, abs=1e-5)
    context = b.cells[1].context
    assert context.building_fraction == pytest.approx(100 / 625)
    assert context.max_known_height_m == 12 and "building_heights" in context.missing
    lon, lat = point(10, 10)
    with pytest.raises(SpatialError, match="OUTSIDE_ENVIRONMENT"):
        spatial.locate(
            workspace, Location(environment_id=env.id, longitude=lon, latitude=lat)
        )


def test_analysis_with_location(workspace: Settings) -> None:
    env = spatial.import_environment(workspace, neighbourhood(50), OPTIONS)
    lon, lat = point(10, 10)
    loc = Location(environment_id=env.id, longitude=lon, latitude=lat)
    raw = encode(signal(440))
    result = analyze(workspace, raw, FixtureModel(), Grouping(), location=loc)
    assert (
        result.location
        and result.location.cell_id == spatial.cells(workspace, env.id, 0, 1)[0].id
    )
    assert observations(workspace, result.recording_id) == result
    with pytest.raises(SpatialError):
        analyze(
            workspace,
            raw,
            FixtureModel(),
            Grouping(),
            location=Location(environment_id=env.id, longitude=0, latitude=0),
        )
    with engine_for(workspace).connect() as db:
        assert db.exec_driver_sql("SELECT count(*) FROM recordings").scalar() == 1


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_api_spatial(workspace: Settings, anyio_backend: str) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://localhost/api/v1/"
    ) as client:
        url = "environments?name=Test&attribution=Original"
        headers = {"content-type": "application/geo+json"}
        for data, status in [(b"[]", 422), (b"x" * (MAX_INPUT + 1), 413)]:
            assert (
                await client.post(url, headers=headers, content=data)
            ).status_code == status
        response = await client.post(url, headers=headers, content=neighbourhood(50))
        assert response.status_code == 201
        env = response.json()
        route = "environments/" + env["id"]
        assert (await client.get(route)).json() == env
        cells = (await client.get(route + "/cells")).json()
        assert len(cells) == 4
        assert (await client.get(route + "/edges?limit=501")).status_code == 422
        assert len((await client.get(route + "/edges?offset=3")).json()) == 1
        assert (
            await client.get("artifacts/" + env["export_artifact_id"])
        ).status_code == 200
        assert (await client.get("artifacts/unsafe")).status_code == 422
        audio = analyze(
            workspace, encode(signal(440)), FixtureModel(), Grouping(), retain=True
        )
        assert (
            await client.get("artifacts/" + str(audio.artifact_id))
        ).status_code == 404
        assert observations(workspace, audio.recording_id).location is None
        endpoint = f"recordings/{audio.recording_id}/location"
        for x, y, index in [(25, 25, 0), (50, 50, 3), (0, 25, 0), (25.1, 1, 1)]:
            lon, lat = point(x, y)
            res = await client.put(
                endpoint,
                json={"environment_id": env["id"], "longitude": lon, "latitude": lat},
            )
            assert res.json()["cell_id"] == cells[index]["id"]
        bad = await client.put(
            endpoint, json={"environment_id": env["id"], "longitude": 0, "latitude": 0}
        )
        assert bad.status_code == 422 and bad.json()["code"] == "OUTSIDE_ENVIRONMENT"
        stored = observations(workspace, audio.recording_id)
        assert stored.location and str(stored.location.cell_id) == cells[1]["id"]
        await client.put(endpoint, json={"environment_id": env["id"]})
        updated = observations(workspace, audio.recording_id)
        assert updated.location and updated.location.cell_id is None
        assert updated.frames == audio.frames
