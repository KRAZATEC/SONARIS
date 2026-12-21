import subprocess
import sys
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from httpx import ASGITransport, AsyncClient
from test_audio import FixtureModel, encode, signal

from backend.app import create_app
from sonaris.application import Experiment, queue, worker
from sonaris.config import Settings
from sonaris.inference import InferenceError
from sonaris.sdk import Local
from sonaris.simulation import Scenario
from sonaris.storage import (
    diagnose,
    engine_for,
    initialize,
    migrations,
    scenarios,
    transaction,
)
from sonaris.storage.backup import backup, restore


@pytest.fixture
def local(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("SONARIS_DATA_ROOT", str(tmp_path / "local"))
    settings = Settings.load()
    initialize(settings)
    return settings


def test_upgrade(tmp_path: Path) -> None:
    settings = Settings(root=tmp_path)
    with engine_for(settings, create=True).begin() as db:
        cfg = migrations()
        cfg.attributes["connection"] = db
        command.upgrade(cfg, "0006")
        original = db.exec_driver_sql("SELECT id FROM workspace").scalar_one()
    initialize(settings)
    with transaction(settings) as db:
        assert db.exec_driver_sql("SELECT id FROM workspace").scalar_one() == original
        assert db.exec_driver_sql("PRAGMA foreign_key_check").first() is None
    assert diagnose(settings).revision == "0007"


def test_process_death(local: Settings) -> None:
    sdk = Local(local)
    owner = uuid4()
    assert queue.register(local, owner, False)
    spec = Scenario.model_validate_json(Path("fixtures/scenario.json").read_bytes())
    ticket = sdk.submit_scenario(spec, "kill")
    # Pause the worker inside the output transaction after inserting the result.
    script = """
from sonaris.application import queue,worker
from sonaris.config import Settings
from uuid import UUID
import sys,time
def pause(*args):
    print("inside",flush=True)
    time.sleep(120)
queue.finish=pause
worker.step(Settings.load(),UUID(sys.argv[1]))
"""
    with subprocess.Popen(
        [sys.executable, "-c", script, str(owner)], stdout=subprocess.PIPE, text=True
    ) as child:
        try:
            assert child.stdout and child.stdout.readline().strip() == "inside"
            assert sdk.job(ticket.job_id).status == "running"
        finally:
            child.kill()
            child.wait(timeout=15)
    with transaction(local) as db:
        assert (
            db.exec_driver_sql("SELECT count(*) FROM simulation_results").scalar_one()
            == 0
        )
        db.exec_driver_sql("UPDATE worker SET expires=0")
        db.exec_driver_sql("UPDATE jobs SET expires=0")
    worker.serve(local, once=True)
    job = sdk.job(ticket.job_id)
    assert job.status == "succeeded" and job.attempts == 2 and job.result_id
    assert scenarios.result(local, job.result_id).spec == spec
    assert sdk.submit_scenario(spec, "kill") == ticket
    with transaction(local) as db:
        assert (
            db.exec_driver_sql("SELECT count(*) FROM simulation_results").scalar_one()
            == 1
        )


def test_cancel_and_fencing(local: Settings) -> None:
    owner = uuid4()
    assert queue.register(local, owner, False)
    assert not queue.register(local, uuid4(), False)
    sdk = Local(local)
    spec = Scenario.model_validate_json(Path("fixtures/scenario.json").read_bytes())
    jid = sdk.submit_scenario(spec).job_id
    row = queue.claim(local, owner)
    assert row and not queue.claim(local, owner)
    assert queue.register(local, owner, False) and sdk.job(jid).heartbeat_at
    assert sdk.cancel(jid).status == "cancelled"
    with pytest.raises(InferenceError), transaction(local) as db:
        queue.finish(db, row, str(uuid4()))
    assert not sdk.job(jid).result_id
    for seed in range(queue.LIMIT):
        sdk.experiment(Experiment.model_validate({"seed": seed, "config": {}}))
    with pytest.raises(InferenceError, match="QUEUE_FULL"):
        sdk.experiment(Experiment.model_validate({"seed": 100, "config": {}}))


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_platform(
    local: Settings, monkeypatch: pytest.MonkeyPatch, anyio_backend: str, tmp_path: Path
) -> None:
    owner = uuid4()
    assert queue.register(local, owner, True)
    monkeypatch.setattr(worker, "Yamnet", lambda *_: FixtureModel())
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://localhost/api/v1/"
    ) as c:
        for headers in [
            {"origin": "http://localhost"},
            {"sec-fetch-site": "cross-site"},
            {"host": "localhost:80@evil"},
            {"origin": "null"},
        ]:
            assert (await c.post("experiments", headers=headers)).status_code == 403
        assert (
            await c.post(
                "experiments",
                json={},
                headers={"origin": "http://localhost", "x-sonaris-request": "1"},
            )
        ).status_code == 422
        env = (
            (
                await c.post(
                    "environments?name=Demo&attribution=Original&cell_size_m=100",
                    headers={"content-type": "application/geo+json"},
                    content=Path("fixtures/neighbourhood.geojson").read_bytes(),
                )
            )
            .raise_for_status()
            .json()["id"]
        )
        files = {"file": ("tone.wav", encode(signal(440)))}
        upload = (
            (
                await c.post(
                    "recordings", files=files, headers={"Idempotency-Key": "upload"}
                )
            )
            .raise_for_status()
            .json()
        )
        rid = upload["recording_id"]
        route = f"recordings/{rid}"
        options = {
            "retain_raw": True,
            "synthetic_input": True,
            "location": {"environment_id": env, "longitude": 3.002, "latitude": 9.05},
            "observed_at": "2026-01-01T10:00:00Z",
        }
        headers = {"Idempotency-Key": "analysis"}
        a = await c.post(route + "/analyze", json=options, headers=headers)
        assert (
            a.status_code == 202
            and (await c.post(route + "/analyze", json=options, headers=headers)).json()
            == a.json()
        )
        assert (
            await c.post(route + "/analyze", json={}, headers=headers)
        ).status_code == 409
        assert worker.step(local, owner)
        assert not list((local.root / "processing").iterdir())
        assert (await c.get("jobs/" + a.json()["job_id"])).json()["result_id"] == rid
        result = (await c.get(route + "/observations")).raise_for_status().json()
        aid = result["artifact_id"]
        assert (await c.get("artifacts/" + aid)).status_code == 404
        assert (await c.get(route + "/spectrogram")).json()["frames"]
        page = (
            (await c.get(f"observations?environment_id={env}&limit=1"))
            .raise_for_status()
            .json()
        )
        assert len(page["items"]) == 1 and page["next_cursor"]
        assert (await c.get("observations?cursor=" + str(page["next_cursor"]))).json()[
            "items"
        ]
        request = {
            "environment_id": env,
            "seed": 41,
            "config": {
                "input_origin": "synthetic",
                "class_id": "music",
                "model_id": result["model"]["id"],
                "start": "2026-01-01T00:00:00Z",
                "end": "2026-01-02T00:00:00Z",
                "parameters": {"method": "nearest"},
            },
        }
        job = (await c.post("reconstructions", json=request)).raise_for_status().json()
        assert worker.step(local, owner)
        run_id = (await c.get("jobs/" + job["job_id"])).json()["result_id"]
        field = (await c.get("reconstructions/" + run_id)).raise_for_status().json()
        field_id = field["manifest"]["artifact_id"]
        assert (await c.get("artifacts/" + field_id)).status_code == 200
        pool = [
            {
                "cell_id": cell["cell_id"],
                "cost": 1,
                "private": False,
                "accessible": True,
                "unsafe": False,
            }
            for cell in field["cells"][:5]
        ]
        plan = {
            "reconstruction_id": run_id,
            "pool": {"candidates": pool, "held_out": []},
            "plan": {"policy": "random", "budget": 2, "seed": 1},
        }
        ranking = (
            (
                await c.post(
                    "sampling/recommend", json=plan, headers={"Idempotency-Key": "rank"}
                )
            )
            .raise_for_status()
            .json()
        )
        assert len(ranking["choices"]) == 2
        assert (
            await c.post(
                "sampling/recommend", json=plan, headers={"Idempotency-Key": "rank"}
            )
        ).json() == ranking
        assert queue.register(local, owner, True)
        exp = {"seed": 41, "config": {"side": 8, "layouts": 1, "budget": 1}}
        t = (await c.post("experiments", json=exp)).raise_for_status().json()
        assert worker.step(local, owner)
        eid = (await c.get("jobs/" + t["job_id"])).json()["result_id"]
        out = (await c.get(f"experiments/{eid}/results")).raise_for_status().json()
        assert out["metrics"]["overall"]
        assert (await c.get("artifacts/" + out["parquet_id"])).content.startswith(
            b"PAR1"
        )
        with transaction(local) as db:
            db.exec_driver_sql("DELETE FROM worker")
        target = tmp_path / "backup"
        n = backup(local, target)
        restored = Settings(root=tmp_path / "restored")
        assert restore(restored, target) == n and diagnose(restored).status == "ready"
        assert restored.artifact(aid).read_bytes() == files["file"][1]
        assert Local(restored).observations(UUID(rid)).recording_id == UUID(rid)
        (target / "artifacts" / aid).write_bytes(b"corrupt")
        with pytest.raises(ValueError, match="checksum"):
            restore(Settings(root=tmp_path / "bad"), target)
        assert not (tmp_path / "bad").exists()
        assert (await c.delete(route + "?confirm=true")).status_code == 204
        assert (
            not local.artifact(aid).exists() and not local.artifact(field_id).exists()
        )
        assert (await c.get("reconstructions/" + run_id)).status_code == 404
        assert (await c.get(route + "/spectrogram")).status_code == 404
        assert (await c.get("jobs/" + job["job_id"])).status_code == 404
        with transaction(local) as db:
            assert (
                db.exec_driver_sql("SELECT count(*) FROM sampling_runs").scalar_one()
                == 0
            )


def test_private_spool_and_failure(
    local: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sonaris.acoustic.audio import AudioError
    from sonaris.application import Options

    sdk = Local(local)
    owner = uuid4()
    assert queue.register(local, owner, True)
    raw = encode(signal(440))
    a = sdk.analyze(uuid4(), raw, Options())
    assert queue.spool(local, a.job_id).exists()
    assert sdk.cancel(a.job_id).status == "cancelled"
    assert not queue.spool(local, a.job_id).exists()

    def fail(*args: object) -> None:
        raise AudioError("MODEL_UNAVAILABLE", 503)

    monkeypatch.setattr(worker, "Yamnet", fail)
    b = sdk.analyze(uuid4(), raw, Options())
    assert worker.step(local, owner)
    assert (
        sdk.job(b.job_id).status == "failed"
        and sdk.job(b.job_id).error_code == "MODEL_UNAVAILABLE"
    )
    assert not queue.spool(local, b.job_id).exists()
    rid = uuid4()
    c = sdk.analyze(rid, raw, Options())
    sdk.delete(rid, confirm=True)
    assert sdk.job(c.job_id).status == "cancelled"
    assert not list((local.root / "processing").iterdir())


def test_lease_expiry_and_staging(local: Settings) -> None:
    sdk = Local(local)
    owner = uuid4()
    assert queue.register(local, owner, False)
    ticket = sdk.experiment(
        Experiment.model_validate({"seed": 1, "config": {"layouts": 1, "budget": 1}})
    )
    first = queue.claim(local, owner)
    assert first
    aid = queue.artifact_id(ticket.job_id, 1)
    stage = local.root / f".experiment-{aid}-interrupted" / "outputs"
    stage.mkdir(parents=True)
    (stage / "curves.json").write_bytes(b"unfinished")
    with transaction(local) as db:
        db.exec_driver_sql("UPDATE jobs SET expires=0")
    assert queue.claim(local, owner)
    with pytest.raises(InferenceError), transaction(local) as db:
        queue.finish(db, first, str(uuid4()))
    worker.cleanup(local)
    assert not stage.exists()
    assert sdk.cancel(ticket.job_id).status == "cancelled"
    with transaction(local) as db:
        assert (
            db.exec_driver_sql("SELECT count(*) FROM experiment_runs").scalar_one() == 0
        )


def test_links(local: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    from sonaris.storage.sampling import read_local

    original = Path.is_symlink
    target = local.root / "link"
    monkeypatch.setattr(
        Path, "is_symlink", lambda path: path == target or original(path)
    )
    with pytest.raises(ValueError):
        read_local(target / "asset", 42)
    with pytest.raises(InferenceError):
        read_local(Path("../escape"), 42)
    with pytest.raises(InferenceError):
        read_local(Path("//remote/asset"), 42)


def test_sdk_and_heartbeat(local: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    from time import sleep

    from sqlalchemy import RowMapping

    sdk = Local(local)
    sdk.init()
    assert sdk.demo(41).spec == Scenario.model_validate_json(
        Path("fixtures/scenario.json").read_bytes()
    )
    spec = sdk.demo(3).spec
    owner = uuid4()
    assert queue.register(local, owner, False) and sdk.status().worker_available
    ticket = sdk.submit_scenario(spec)
    original = worker.execute

    def delayed(settings: Settings, row: RowMapping) -> None:
        sleep(1.3)
        original(settings, row)

    monkeypatch.setattr(queue, "LEASE", 1)
    monkeypatch.setattr(worker, "execute", delayed)
    worker.serve(local, once=True, owner=owner)
    job = sdk.job(ticket.job_id)
    assert job.heartbeat_at and job.heartbeat_at > job.created_at
    assert job.status == "succeeded" and job.result_id
    assert sdk.compare(job.result_id).spec == spec
    assert not sdk.status().worker_available


def test_timeout_and_abandoned_attempt(local: Settings) -> None:
    from sonaris.application import Options

    sdk = Local(local)
    owner = uuid4()
    assert queue.register(local, owner, True)
    jid = sdk.analyze(uuid4(), encode(signal(440)), Options()).job_id
    with transaction(local) as db:
        db.exec_driver_sql("UPDATE jobs SET created=0")
    assert queue.register(local, owner, True)
    assert sdk.job(jid).error_code == "JOB_TIMEOUT"
    assert not queue.spool(local, jid).exists()
    jid = sdk.analyze(uuid4(), encode(signal(440)), Options()).job_id
    for _ in range(3):
        assert queue.claim(local, owner)
        with transaction(local) as db:
            db.exec_driver_sql("UPDATE jobs SET expires=0")
    assert not queue.claim(local, owner)
    assert sdk.job(jid).error_code == "LEASE_EXHAUSTED"
    assert not queue.spool(local, jid).exists()
