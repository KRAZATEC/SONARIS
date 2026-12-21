import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from hypothesis import given
from hypothesis import strategies as st
from pydantic import TypeAdapter, ValidationError

from backend.app import Error, create_app
from sonaris.cli import main
from sonaris.config import Settings
from sonaris.contracts import Job, ProvenanceKind, ScoreKind, UncertaintyKind
from sonaris.storage import diagnose, initialize


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("SONARIS_DATA_ROOT", str(tmp_path / "local #1%"))
    return Settings.load()


def test_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SONARIS_DATA_ROOT", raising=False)
    assert Settings.load().root == tmp_path / "data"


@pytest.mark.parametrize(
    "name",
    ["", " ", "../x", r"..\x", "//host/share", "C:relative", "a\0b", "/", "data:ads"],
)
def test_invalid_root(name: str) -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({"root": name})


@given(st.uuids())
def test_artifact_id(value: UUID) -> None:
    config = Settings(root=Path("data"))
    assert config.artifact(str(value)) == config.root / "artifacts" / str(value)


@pytest.mark.parametrize("name", ["../bad", "a/b", r"C:\data", "/etc", uuid4().hex])
def test_reject_filename(settings: Settings, name: str) -> None:
    with pytest.raises(ValueError):
        settings.artifact(name)


def test_link_escape(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    original = Path.is_symlink

    def linked(path: Path) -> bool:
        return path.name == "artifacts" or original(path)

    monkeypatch.setattr(Path, "is_symlink", linked)
    with pytest.raises(ValueError):
        settings.artifact(str(uuid4()))


def test_wire_values() -> None:
    fixture = json.loads(
        (Path(__file__).parents[1] / "fixtures/evidence.json").read_text()
    )
    for key, kind in [
        ("provenance_kind", ProvenanceKind),
        ("score_kind", ScoreKind),
        ("uncertainty_kind", UncertaintyKind),
    ]:
        adapter = TypeAdapter(kind)
        assert (
            json.loads(adapter.dump_json(adapter.validate_python(fixture[key])))
            == fixture[key]
        )
        for value in kind:
            assert adapter.validate_json(adapter.dump_json(value)) is value


def test_job_contract() -> None:
    fields = {
        "id": uuid4(),
        "type": "test",
        "status": "queued",
        "attempts": 0,
        "progress": 0,
        "input_fingerprint": "a" * 64,
        "created_at": "2026-01-01T01:00:00+01:00",
        "updated_at": "2026-01-01T00:00:00Z",
    }
    assert (
        Job.model_validate(fields).model_dump(mode="json")["created_at"]
        == "2026-01-01T00:00:00Z"
    )
    invalid_fields: list[dict[str, object]] = [
        {"progress": float("nan")},
        {"progress": 1.1},
        {"status": "unknown"},
        {"attempts": -1},
    ]
    for invalid in invalid_fields:
        with pytest.raises(ValidationError):
            Job.model_validate(fields | invalid)


def test_cli(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for command, result, status in [
        ("doctor", 1, "uninitialized"),
        ("init", 0, "ready"),
        ("doctor", 0, "ready"),
    ]:
        monkeypatch.setattr(sys, "argv", ["sonaris", command])
        assert main() == result
        assert json.loads(capsys.readouterr().out)["status"] == status


def test_migration(settings: Settings) -> None:
    initialize(settings)
    with closing(sqlite3.connect(settings.database)) as db:
        before = db.execute("select * from workspace").fetchall()
        assert len(before) == 1
        assert db.execute("pragma journal_mode").fetchone() == ("wal",)
    initialize(settings)
    with closing(sqlite3.connect(settings.database)) as db:
        assert db.execute("select * from workspace").fetchall() == before
        db.execute("update alembic_version set version_num='future'")
        db.commit()
    assert diagnose(settings).status == "unavailable"


def test_corruption(settings: Settings) -> None:
    settings.root.mkdir()
    settings.database.write_bytes(b"invalid database")
    assert diagnose(settings).status == "unavailable"


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_api(settings: Settings, anyio_backend: str) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://127.0.0.1"
    ) as client:
        assert (await client.get("/api/v1/healthz")).json() == {
            "status": "ok",
            "schema_version": 1,
        }
        for path, status in [("readyz", 503), ("missing", 404)]:
            response = await client.get("/api/v1/" + path)
            assert response.status_code == status
            Error.model_validate(response.json())
        assert not settings.database.exists()
        initialize(settings)
        assert (await client.get("/api/v1/readyz")).json()["revision"] == "0006"
        for headers in [{"host": "example.org"}, {"origin": "http://example.org"}]:
            assert (
                await client.get("/api/v1/healthz", headers=headers)
            ).status_code == 403
        assert (
            "/api/v1/healthz"
            in (await client.get("/api/v1/openapi.json")).json()["paths"]
        )
