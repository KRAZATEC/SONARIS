import base64
import json
import math
import struct
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from backend.app import create_app
from sonaris.application import world
from sonaris.application.civic import civic_geojson
from sonaris.config import Settings
from sonaris.geospatial import Options, SpatialError
from sonaris.simulation import compare
from sonaris.storage import initialize, scenarios, spatial


def test_enu_exchange() -> None:
    w = world.fixture()
    a = w.asset
    assert world.render((1, 2, 3)) == (1, 3, -2)
    assert world.render(w.sources[0]) == pytest.approx(
        (-150.0608, 1.5, 49.0174), abs=0.001
    )
    assert world.render(w.listener) == pytest.approx(
        (-125.0504, 1.5, 25.0081), abs=0.001
    )
    assert math.dist(w.listener, w.sources[0]) == pytest.approx(
        math.hypot(25, 24), rel=0.0005
    )
    raw = base64.b64decode(a.glb_base64, validate=True)
    assert sha256(raw).hexdigest() == a.mesh_sha256
    magic, v, size, n, kind = struct.unpack_from("<4sIII4s", raw)
    assert (magic, v, size, kind) == (b"glTF", 2, len(raw), b"JSON")
    header = json.loads(raw[20 : 20 + n])
    assert header["buffers"] == [{"byteLength": len(raw) - n - 28}]
    assert header["accessors"][0]["count"] * 12 == len(raw) - n - 28
    first = next(s for s in w.shapes if s.kind == "building")
    assert struct.unpack_from("<3f", raw, n + 28 + 6 * 12) == pytest.approx(
        world.render(first.rings[0][0])
    )
    assert world.import_scene(world.Asset.model_validate_json(a.model_dump_json())) == w
    updates: list[dict[str, object]] = [
        {"origin_wgs84": (0, 0, 0)},
        {"glb_base64": base64.b64encode(b'{"uri":"https://example.invalid"}').decode()},
        {"mesh_sha256": "wrong"},
    ]
    for update in updates:
        with pytest.raises(SpatialError, match="SCENE_INTEGRITY"):
            world.import_scene(a.model_copy(update=update))
    with pytest.raises(SpatialError, match="SCENE_LIMIT"):
        world.build(b"x" * 500001, w.result)
    with pytest.raises(SpatialError, match="FRAME_MISMATCH"):
        world.build(a.geojson.encode() + b" ", w.result)


def test_reject_unrenderable_exchange() -> None:
    asset = world.fixture().asset
    with pytest.raises(SpatialError, match="BUILDINGS_REQUIRED"):
        world.glb([])
    with pytest.raises(SpatialError, match="INVALID_MESH"):
        world.glb(
            [
                world.Shape(
                    kind="building",
                    rings=[[(0, 0, 0), (1, 1, 0), (0, 1, 0), (1, 0, 0), (0, 0, 0)]],
                    height_m=5,
                )
            ]
        )
    baseline = asset.scenario.baseline
    for x, db, error in [
        (500450, 181, "INVALID_SCENE_LEVEL"),
        (500450 + 20000, 75, "OUTSIDE_SCENE"),
        (500450 + 8000, 75, "OUTSIDE_SCENE"),
    ]:
        source = baseline.sources[0].model_copy(
            update={"xyz_m": (x, 1000401, 1.5), "level_db": db}
        )
        spec = asset.scenario.model_copy(
            update={"baseline": baseline.model_copy(update={"sources": (source,)})}
        )
        with pytest.raises(SpatialError, match=error):
            world.import_scene(asset.model_copy(update={"scenario": spec}))
    unsafe = asset.scenario.model_copy(update={"seed": 2**53})
    with pytest.raises(SpatialError, match="UNSUPPORTED_SCENE_PROFILE"):
        world.import_scene(asset.model_copy(update={"scenario": unsafe}))


def test_civic_ground_box() -> None:
    block = {
        "id": "Test",
        "color": "#fababc",
        "kind": "wall",
        "floor": 0,
        "center": [2, 4, 1],
        "size": [8, 0.5, 2],
    }

    def convert(item: object) -> bytes:
        return civic_geojson(
            [item],
            longitude=3,
            latitude=9,
            attribution="Test",
            license_text="Synthetic",
        )

    raw = convert(block)
    for blocks in ([], [block, block]):
        with pytest.raises(SpatialError):
            civic_geojson(
                list(blocks),
                longitude=3,
                latitude=9,
                attribution="Test",
                license_text="Synthetic",
            )
    spec = world.fixture().result.spec
    from pyproj import Transformer

    x, y = Transformer.from_crs(4326, 32631, always_xy=True).transform(3, 9)
    b = spec.baseline
    b = b.model_copy(
        update={
            "version": sha256(raw).hexdigest(),
            "sources": (b.sources[0].model_copy(update={"xyz_m": (x, y, 1.0)}),),
            "receivers": (
                b.receivers[0].model_copy(update={"xyz_m": (x + 1, y, 1.0)}),
            ),
        }
    )
    w = world.build(raw, compare(spec.model_copy(update={"baseline": b})))
    assert w.shapes[1].height_m == 2
    assert w.shapes[1].rings[0][0] == pytest.approx((-2, 3.75, 0), abs=0.001)
    assert world.import_scene(w.asset) == w
    changes: list[dict[str, object]] = [
        {"floor": 1},
        {"sourcePath": [0]},
        {"uri": "file:///bad"},
        {"kind": "lift"},
    ]
    for change in changes:
        with pytest.raises(ValidationError):
            convert({**block, **change})
    with pytest.raises(SpatialError):
        convert({**block, "center": [1, 2, 3]})


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_world_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, anyio_backend: str
) -> None:
    monkeypatch.setenv("SONARIS_DATA_ROOT", str(tmp_path / "work"))
    cfg = Settings.load()
    initialize(cfg)
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://localhost/api/v1/"
    ) as client:
        data = (await client.get("world")).raise_for_status().json()
        a = data["asset"]
        replay = await client.post("world/import", json=a)
        assert replay.raise_for_status().json() == data
        for change in [
            {"units": "ft"},
            {"media_type": "text/html"},
            {"glb_base64": "x" * 1400001},
            {"geojson": "{}"},
            {"uri": "../file"},
            {"glb_base64": a["glb_base64"][:-2] + "!?"},
        ]:
            bad = await client.post("world/import", json={**a, **change})
            assert bad.status_code in (413, 422)
        assert (await client.get(f"world?scenario_id={uuid4()}")).status_code == 404
        env = spatial.import_environment(
            cfg,
            a["geojson"].encode(),
            Options(name="World", attribution="Synthetic", cell_size_m=50),
        )
        a["scenario"]["baseline"]["id"] = str(env.id)
        sid = scenarios.save(cfg, world.Asset.model_validate(a).scenario).scenario_id
        path = f"world?scenario_id={sid}"
        assert (await client.get(path)).status_code == 409
        scenarios.run(cfg, sid)
        result = (await client.get(path)).raise_for_status().json()
        assert result["scenario_id"] == str(sid)
        assert result["asset"] == a
        assert result["result"]["cells"] == data["result"]["cells"]
