import json
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from backend.app import create_app
from sonaris.cli import main
from sonaris.config import Settings
from sonaris.physics import Screen, energy_sum
from sonaris.simulation import Scenario, compare
from sonaris.storage import initialize, scenarios, transaction

PATH = Path("fixtures/scenario.json")
SPEC = Scenario.model_validate_json(PATH.read_bytes())
B = SPEC.baseline
U = B.unit


def data() -> dict[str, Any]:
    return SPEC.model_dump(mode="json")


def test_reference() -> None:
    source = B.sources[0]
    p = B.propagation
    assert p.level(source, 0) == p.level(source, 1) == 70
    assert p.level(source, 2) == pytest.approx(70 - 6.02059991328)
    assert p.model_copy(update={"atmospheric_db_per_m": 0.1}).level(
        source, 2
    ) == pytest.approx(63.87940008672)
    assert energy_sum([(U, 70), (U, 70)]) == pytest.approx(73.01029995664)
    assert energy_sum([(U, -10000), (U, 10000)]) == 10000
    assert energy_sum([]) is None
    with pytest.raises(ValueError):
        energy_sum([(U, 70), (U.model_copy(update={"weighting": "C"}), 50)])
    for d in [-1, float("nan"), float("inf")]:
        with pytest.raises(ValueError):
            p.level(source, d)


def test_replay() -> None:
    result = compare(SPEC)
    assert result == compare(Scenario.model_validate_json(SPEC.model_dump_json()))
    assert result.provenance == "SIMULATED" and result.assumptions
    assert tuple(c.cell_id for c in result.cells) == tuple(
        r.cell_id for r in B.receivers
    )
    assert [c.delta_db for c in result.cells[:3]] == pytest.approx(
        [-3.01029995664, -3.01029995664, -8.01029995664]
    )
    assert (
        result.cells[3].scenario.state == "unsupported"
        and result.cells[3].delta_db is None
    )
    with pytest.raises(ValidationError):
        B.sources[0].level_db = 80


@given(st.floats(min_value=0, max_value=1, allow_nan=False))
def test_monotone(f: float) -> None:
    raw = data()
    raw["replacement_screens"] = None
    raw["edits"][0]["energy_factor"] = f
    for c in compare(Scenario.model_validate(raw)).cells[:3]:
        assert c.delta_db is not None and c.delta_db <= 1e-12


def test_schedule_empty_identity() -> None:
    raw = data()
    raw.pop("replacement_screens")
    raw["edits"] = []
    assert all(c.delta_db == 0 for c in compare(Scenario.model_validate(raw)).cells[:3])
    raw["hour_utc"] = 12
    raw["edits"] = [
        {
            "source_id": str(B.sources[0].id),
            "active_hours_utc": [12],
            "energy_factor": 0.5,
        }
    ]
    c = compare(Scenario.model_validate(raw)).cells[0]
    assert c.baseline.state == "silence" and c.delta_db is None
    assert c.scenario.level_db == pytest.approx(66.98970004336)
    raw["edits"][0]["energy_factor"] = 0
    assert compare(Scenario.model_validate(raw)).cells[0].scenario.state == "silence"
    raw["baseline"]["sources"] = []
    raw["edits"] = []
    empty = compare(Scenario.model_validate(raw)).cells[0]
    assert empty.baseline.level_db is None and empty.scenario.state == "silence"


@pytest.mark.parametrize("factor", [-0.01, 1.001, float("nan"), True, "1"])
def test_invalid_factor(factor: object) -> None:
    raw = data()
    raw["edits"][0]["energy_factor"] = factor
    with pytest.raises(ValidationError):
        Scenario.model_validate(raw)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("reference_distance_m", 0),
        ("reference_distance_m", -1),
        ("active_hours_utc", [24]),
        ("class_score", 0.7),
        ("unit", {"reference": "dBFS", "weighting": "A", "band": "broadband"}),
        ("unit", U.model_dump() | {"band": "125 Hz"}),
    ],
)
def test_bad_source(key: str, value: object) -> None:
    raw = data()
    raw["baseline"]["sources"][0][key] = value
    with pytest.raises(ValidationError):
        Scenario.model_validate(raw)


def test_limits() -> None:
    raw = data()
    raw["baseline"]["receivers"] *= 401
    with pytest.raises(ValidationError):
        Scenario.model_validate(raw)
    raw = data()
    raw["edits"] *= 2
    with pytest.raises(ValidationError):
        Scenario.model_validate(raw)
    raw = data()
    raw["baseline"]["sources"] *= 2
    with pytest.raises(ValidationError):
        Scenario.model_validate(raw)


def test_occlusion() -> None:
    wall = SPEC.variant[0]
    assert wall.intersects((0, 0, 1), (6, 0, 3))
    assert not wall.intersects((0, 0, 1), (6, 0, 4))
    assert not wall.intersects((0, 2, 1), (6, 2, 1))
    assert wall.intersects((3, -3, 1), (3, 3, 1))
    box = Screen(
        id=uuid4(), kind="building", a_m=(3, 2), b_m=(2, -2), height_m=4, loss_db=12
    )
    assert box.intersects((0, 0, 1), (5, 0, 1))
    assert not box.intersects((0, 3, 1), (5, 3, 1))
    assert not box.intersects((0, 0, 6), (5, 0, 6))
    raw = data()
    raw["baseline"]["screens"] = [box.model_dump()]
    raw["replacement_screens"] = []
    raw["edits"] = []
    assert compare(Scenario.model_validate(raw)).cells[2].delta_db == pytest.approx(12)
    with pytest.raises(ValidationError):
        Screen.model_validate(box.model_dump() | {"a_m": box.b_m})


def test_result_checksum(tmp_path: Path) -> None:
    settings = Settings(root=tmp_path)
    initialize(settings)
    sid = scenarios.save(settings, SPEC).scenario_id
    scenarios.run(settings, sid)
    with transaction(settings) as db:
        db.exec_driver_sql("UPDATE simulation_results SET comparison='{}'")
    with pytest.raises(RuntimeError, match="checksum"):
        scenarios.result(settings, sid)


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_api_cli(
    anyio_backend: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("SONARIS_DATA_ROOT", str(tmp_path / "local"))
    initialize(Settings.load())
    url = "/api/v1/scenarios"
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://localhost"
    ) as client:
        schema = (await client.get("/api/v1/openapi.json")).json()
        ref = schema["paths"][url]["post"]["requestBody"]["content"][
            "application/json"
        ]["schema"]["$ref"]
        assert (
            "baseline"
            in schema["components"]["schemas"][ref.split("/")[-1]]["properties"]
        )
        assert (await client.post(url, json={})).status_code == 422
        assert (await client.post(url, content=b"x" * 2_000_001)).status_code == 413
        assert (await client.post(f"{url}/{uuid4()}/run")).status_code == 404
        saved = await client.post(url, json=data())
        assert saved.status_code == 201
        assert (await client.post(url, json=data())).json() == saved.json()
        path = url + "/" + saved.json()["scenario_id"]
        assert (await client.get(path + "/compare")).status_code == 409
        from sonaris.application import queue, worker

        assert (await client.post(path + "/run")).status_code == 503
        owner = uuid4()
        assert queue.register(Settings.load(), owner, False)
        job = (await client.post(path + "/run")).json()
        assert worker.step(Settings.load(), owner)
        assert (await client.get("/api/v1/jobs/" + job["job_id"])).json()[
            "status"
        ] == "succeeded"
        assert (await client.post(path + "/run")).json() == job
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://localhost"
    ) as restarted:
        assert (await restarted.get(path + "/compare")).json() == compare(
            SPEC
        ).model_dump(mode="json")
    monkeypatch.setattr(
        sys, "argv", ["sonaris", "simulate", "--scenario", str(PATH), "--seed", "41"]
    )
    assert main() == 0
    assert json.loads(capsys.readouterr().out) == compare(SPEC).model_dump(mode="json")
    sys.argv[-1] = "42"
    assert main() == 1
