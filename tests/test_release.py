import json
from pathlib import Path
from threading import Event

import pytest
from httpx import ASGITransport, AsyncClient

from backend.local import application
from benchmark.config import Settings as Experiment
from benchmark.runner import run
from benchmark.validation import validate
from sonaris.application import queue, worker
from sonaris.config import Settings
from sonaris.storage import initialize


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_local_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, anyio_backend: str
) -> None:
    monkeypatch.setenv("SONARIS_DATA_ROOT", str(tmp_path / "private"))
    settings = Settings.load()
    initialize(settings)
    studio = tmp_path / "studio"
    with pytest.raises(ValueError):
        application(studio)
    studio.mkdir()
    (studio / "index.html").write_text("Studio", encoding="utf8")
    async with AsyncClient(
        transport=ASGITransport(app=application(studio)),
        base_url="http://127.0.0.1:8000",
    ) as c:
        assert (await c.get("/")).text == "Studio"
        assert (await c.get("/api/v1/readyz")).status_code == 200
        assert (
            await c.get("/", headers={"Host": "external.invalid"})
        ).status_code == 403
        assert (await c.get("/%2e%2e/private/sonaris.sqlite3")).status_code == 404
    stop = Event()
    stop.set()
    worker.serve(settings, stop=stop)
    assert not queue.status(settings).worker_available


def test_validation_replay(tmp_path: Path) -> None:
    settings = Settings(root=tmp_path / "data")
    initialize(settings)
    out = tmp_path / "benchmark"
    run(settings, Experiment(layouts=2, side=8, budget=2), 41, out)
    validate(out)
    report = json.loads((out / "inference.json").read_bytes())
    assert len(report["layout_intervals"]) == 7
    assert report["layout_intervals"]["gp"]["mae"]["n"] == 2
    (out / "layout-00-split.json").write_text("{}")
    with pytest.raises(ValueError, match="Split mismatch"):
        validate(out)
