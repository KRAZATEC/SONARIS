from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from backend.app import create_app
from sonaris.acoustic.audio import decode
from sonaris.application import studio
from sonaris.config import Settings
from sonaris.contracts import ProvenanceKind
from sonaris.storage import initialize, transaction


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_demo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, anyio_backend: str
) -> None:
    monkeypatch.setenv("SONARIS_DATA_ROOT", str(tmp_path / "workspace"))
    cfg = Settings.load()
    initialize(cfg)
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://localhost/api/v1/"
    ) as client:
        preview = studio.Demo.model_validate((await client.get("studio/demo")).json())
        assert preview.provenance == ProvenanceKind.SIMULATED
        assert not preview.environment_id and len(preview.stations) == 24
        wav = (await client.get("studio/fixture")).content
        assert decode(wav, cfg.max_bytes, cfg.max_seconds).meta.duration_ms == 4000
        with transaction(cfg) as db:
            assert (
                db.exec_driver_sql("SELECT count(*) FROM recordings").scalar_one() == 0
            )
        path = f"studio/demo/{uuid4()}"
        first = (await client.post(path)).raise_for_status().json()
        assert (await client.post(path)).json() == first
        assert first["environment_id"]
        station = first["stations"][5]
        rid = station["recording_id"]
        result = (await client.get(f"recordings/{rid}/observations")).json()
        assert result["artifact_id"] is None and result["location"]["cell_id"]
        assert result["model"]["provenance_kind"] == "SIMULATED"
        assert result["model"]["adapter"] == "Synthetic tone bands"
        frames = result["frames"]
        assert station["scores"]["music"] == pytest.approx(
            sum(f["scores"]["music"] for f in frames) / len(frames)
        )
        spec = (await client.get(f"recordings/{rid}/spectrogram")).json()
        assert 0 < len(spec["waveform_peak"]) == len(spec["frames"]) <= 512
        with transaction(cfg) as db:
            assert (
                db.exec_driver_sql("SELECT count(*) FROM recordings").scalar_one() == 24
            )
            assert (
                db.exec_driver_sql(
                    "SELECT count(DISTINCT location_id) FROM recordings"
                ).scalar_one()
                == 12
            )
