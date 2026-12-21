from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient
from hypothesis import given
from hypothesis import settings as examples
from hypothesis import strategies as st
from pydantic import ValidationError
from test_audio import FixtureModel, encode, signal
from test_spatial import OPTIONS, point

from backend.app import create_app
from fixtures.neighbourhood import neighbourhood
from sonaris.acoustic.audio import Wave
from sonaris.acoustic.models import Frame, Grouping
from sonaris.config import Settings
from sonaris.contracts import ProvenanceKind as P
from sonaris.contracts import UncertaintyKind
from sonaris.geospatial import Bundle, Edge, Location
from sonaris.geospatial.grid import compile_grid
from sonaris.inference import (
    Config,
    InferenceError,
    Method,
    Page,
    Parameters,
    Request,
    Sample,
)
from sonaris.inference.estimators import fit
from sonaris.inference.evaluation import evaluate
from sonaris.inference.field import pack, unpack
from sonaris.storage import initialize
from sonaris.storage import reconstruction as store
from sonaris.storage.audio import analyze, delete, observations
from sonaris.storage.spatial import import_environment


def chain() -> Bundle:
    bundle = compile_grid(neighbourhood(50), OPTIONS)
    for i, c in enumerate(bundle.cells):
        c.id = UUID(int=i + 1)
        c.centroid_m = (25.0 * i, 0.0)
    bundle.edges = [
        Edge(source=bundle.cells[i].id, target=bundle.cells[i + 1].id, weight=1)
        for i in range(2)
    ]
    return bundle


def label(i: int, value: float, n: int = 1) -> Sample:
    return Sample(cell_id=UUID(int=i + 1), score=value, count=n, provenance=P.SIMULATED)


@pytest.mark.parametrize("method", list(Method))
def test_components(method: Method) -> None:
    bundle = chain()
    params = Parameters(method=method)
    train = [label(0, 0), label(2, 1)]
    result = fit(bundle, train, params, 42)
    assert result == fit(bundle, train[::-1], params, 42)
    assert result.diagnostics.unsupported_components == 1
    rows = result.predict()
    assert rows[0].observed_score == 0 and rows[0].observed_provenance == P.SIMULATED
    assert rows[1].provenance_kind == P.INFERRED and rows[1].nearest_m == 25
    assert all(p.estimate is not None and 0 <= p.estimate <= 1 for p in rows[:3])
    assert rows[3].estimate is None and rows[3].uncertainty is None
    assert (
        rows[3].provenance_kind == P.INSUFFICIENT_EVIDENCE
        and rows[3].support_count == 0
    )
    assert unpack(pack(rows), 0, 4) == rows
    assert all(c.estimate is None for c in fit(bundle, [], params, 42).cells)
    if method != Method.GP:
        assert all(c.uncertainty_kind == UncertaintyKind.NONE for c in rows)
    limited = fit(bundle, train, Parameters(method=method, max_distance_m=20), 42)
    assert (
        limited.cells[1].reason == "DISTANCE_LIMIT"
        and limited.cells[1].uncertainty is None
    )


def test_analytic_graph(monkeypatch: pytest.MonkeyPatch) -> None:
    params = Parameters(method=Method.GRAPH)
    train = [label(0, 0), label(2, 1), label(3, 0.6)]
    fitted = fit(chain(), train, params, 0)
    assert [c.estimate for c in fitted.cells] == pytest.approx([0.25, 0.5, 0.75, 0.6])
    assert fitted.diagnostics.solved_components == 2
    assert (
        fitted.diagnostics.max_relative_residual is not None
        and fitted.diagnostics.max_relative_residual < 1e-12
    )
    weighted = fit(chain(), [label(0, 0, 2), label(2, 1)], params, 0)
    assert weighted.cells[1].estimate == pytest.approx(3 / 7)
    monkeypatch.setattr(
        "sonaris.inference.estimators.spsolve", lambda a, b: np.zeros_like(b)
    )
    with pytest.raises(InferenceError, match="RESIDUAL"):
        fit(chain(), train, params, 0)


@given(st.floats(0, 1), st.floats(0, 1), st.integers(1, 20))
@examples(max_examples=20, deadline=None, derandomize=True)
def test_exact_and_ties(a: float, b: float, n: int) -> None:
    bundle = chain()
    samples = [label(2, b), label(0, a, n)]
    idw = fit(bundle, samples, Parameters(method=Method.IDW), 0)
    assert idw.cells[0].estimate == a and idw.cells[2].estimate == b
    assert idw.cells[1].estimate == pytest.approx((a * n + b) / (n + 1))
    nearest = fit(bundle, samples, Parameters(method=Method.NEAREST), 0)
    assert nearest.cells[1].estimate == a
    assert (
        fit(bundle, samples, Parameters(method=Method.IDW, neighbors=1), 0)
        .cells[1]
        .estimate
        == a
    )


def test_gp() -> None:
    params = Parameters(method=Method.GP, gp_cap=1, noise_sd=0.1)
    with pytest.raises(InferenceError, match="GP_CAP"):
        fit(chain(), [label(0, 0), label(2, 1)], params, 0)
    field = fit(chain(), [label(0, 1)], params, 0).cells
    assert field[0].estimate == pytest.approx(0.5 + 0.5 * 0.0625 / 0.0725)
    assert field[0].uncertainty == pytest.approx(np.sqrt(0.0625 - 0.0625**2 / 0.0725))
    assert field[0].uncertainty_kind == UncertaintyKind.GP_POSTERIOR_SD
    assert field[0].uncertainty is not None and field[2].uncertainty is not None
    assert field[2].uncertainty > field[0].uncertainty


@pytest.mark.parametrize(
    "invalid",
    [
        {"gp_cap": 257},
        {"neighbors": 0},
        {"power": float("nan")},
        {"noise_sd": 0},
        {"length_m": float("inf")},
        {"regularization": -1},
        {"max_distance_m": 0},
    ],
)
def test_invalid(invalid: dict[str, float]) -> None:
    with pytest.raises(ValidationError):
        Parameters.model_validate({"method": "gp", **invalid})


def test_invalid_training() -> None:
    for value in [float("nan"), float("inf"), -0.1, 1.1]:
        with pytest.raises(ValidationError):
            label(0, value)
    for train in [[label(0, 0), label(0, 0)], [label(8, 0)]]:
        with pytest.raises(InferenceError):
            fit(chain(), train, Parameters(method=Method.IDW), 0)


def test_holdout() -> None:
    params = Parameters(method=Method.GP)
    training = [label(0, 0.5)]
    with pytest.raises(ValueError, match="disjoint"):
        evaluate(chain(), training, {UUID(int=1): 0.2}, params, 0)
    report = evaluate(
        chain(), training, {UUID(int=2): 0.4, UUID(int=4): 0.9}, params, 0
    )
    assert report.coverage == 0.5 and report.abstained == 1
    assert report.mae == pytest.approx(0.1) and report.rmse == pytest.approx(0.1)
    assert report.gp_95_coverage == 1
    unsupported = evaluate(chain(), training, {UUID(int=4): 0.2}, params, 0)
    assert unsupported.mae is None and unsupported.gp_95_coverage is None


class Overlap(FixtureModel):
    def predict(self, waveform: Wave, sample_rate: int) -> list[Frame]:
        first = super().predict(waveform, sample_rate)[0]
        return [
            first.model_copy(update={"end_ms": 750}),
            first.model_copy(update={"start_ms": 250}),
        ]


@pytest.fixture
def workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Settings, Request, UUID]:
    monkeypatch.setenv("SONARIS_DATA_ROOT", str(tmp_path / "data"))
    settings = Settings.load()
    initialize(settings)
    env = import_environment(settings, neighbourhood(50), OPTIONS)
    lon, lat = point(1, 1)
    loc = Location(environment_id=env.id, longitude=lon, latitude=lat)
    when = datetime(2026, 1, 1, tzinfo=UTC)
    end = when + timedelta(hours=1)
    first = analyze(
        settings,
        encode(signal(440)),
        Overlap(),
        Grouping(),
        location=loc,
        observed_at=when,
    )
    analyze(
        settings,
        encode(signal()),
        FixtureModel(),
        Grouping(),
        location=loc,
        observed_at=when + timedelta(minutes=30),
    )
    analyze(
        settings,
        encode(signal()),
        FixtureModel(),
        Grouping(),
        location=loc,
        observed_at=end,
    )
    analyze(
        settings,
        encode(signal()),
        FixtureModel(),
        Grouping(),
        location=loc,
        observed_at=when,
        synthetic_input=True,
    )
    analyze(settings, encode(signal()), FixtureModel(), Grouping(), location=loc)
    config = Config(
        class_id="music",
        model_id=first.model.id,
        input_origin="unspecified",
        start=when,
        end=end,
        parameters=Parameters(method=Method.GP),
    )
    return (
        settings,
        Request(environment_id=env.id, config=config, seed=1),
        first.recording_id,
    )


def test_sampling_persistence(workspace: tuple[Settings, Request, UUID]) -> None:
    from sonaris.sampling import Candidate, Plan, Policy, Pool
    from sonaris.storage import engine_for
    from sonaris.storage.sampling import recommend

    settings, request, rid = workspace
    manifest = store.reconstruct(settings, request)
    cells = store.page(settings, manifest.run_id).cells
    pool = Pool(
        candidates=tuple(
            Candidate(
                cell_id=p.cell_id, cost=1, accessible=True, private=False, unsafe=False
            )
            for p in cells
        ),
        held_out=frozenset([cells[-1].cell_id]),
    )
    ranking = recommend(
        settings,
        manifest.run_id,
        Plan(policy=Policy.DIVERSITY, seed=41, budget=4),
        pool,
    )
    assert {c.cell_id for c in ranking.choices} == {cells[1].cell_id, cells[2].cell_id}
    with engine_for(settings).connect() as db:
        assert (
            db.exec_driver_sql("SELECT ranking FROM sampling_runs").scalar_one()
            == ranking.model_dump_json()
        )
    delete(settings, rid)
    with engine_for(settings).connect() as db:
        assert (
            db.exec_driver_sql("SELECT COUNT(*) FROM sampling_runs").scalar_one() == 0
        )


def test_inputs_and_cleanup(workspace: tuple[Settings, Request, UUID]) -> None:
    settings, request, rid = workspace
    manifest = store.reconstruct(settings, request)
    assert manifest.recordings == 2 and manifest.observed_cells == 1
    assert observations(settings, rid).observed_at_utc == request.config.start
    assert sorted(
        s.frame_count for s in store.sources_page(settings, manifest.run_id, 0, 20)
    ) == [1, 2]
    first = store.page(Settings.load(), manifest.run_id).cells[0]
    assert first.evidence_count == 2 and first.observed_score == pytest.approx(
        0.5, abs=0.001
    )
    path = settings.artifact(str(manifest.artifact_id))
    path.write_bytes(b"corrupt")
    with pytest.raises(InferenceError, match="DAMAGED"):
        store.page(settings, manifest.run_id)
    delete(settings, rid)
    assert not path.exists()
    with pytest.raises(InferenceError, match="NOT_FOUND"):
        store.get_manifest(settings, manifest.run_id)


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_http(
    workspace: tuple[Settings, Request, UUID], anyio_backend: str
) -> None:
    settings, request, _ = workspace
    url = "http://localhost/api/v1/"
    payload = request.model_dump(mode="json")
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url=url
    ) as client:
        from sonaris.application import queue, worker

        owner = uuid4()
        assert queue.register(settings, owner, False)
        response = await client.post("reconstructions", json=payload)
        assert response.status_code == 202
        assert worker.step(settings, owner)
        job = queue.get(settings, UUID(response.json()["job_id"]))
        assert job.result_id
        manifest = store.get_manifest(settings, job.result_id)
        for bad in [
            {"start": payload["config"]["end"]},
            {"end": "2026-02-01T00:00:00"},
            {"class_id": "unknown"},
            {"parameters": {"method": "gp", "gp_cap": 999}},
        ]:
            invalid = {**payload, "config": {**payload["config"], **bad}}
            assert (
                await client.post("reconstructions", json=invalid)
            ).status_code == 422
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url=url
    ) as client:
        route = "reconstructions/" + str(manifest.run_id)
        page = Page.model_validate(
            (await client.get(route + "?offset=1&limit=2")).json()
        )
        assert (
            page.manifest == manifest
            and page.cells == store.page(settings, manifest.run_id, 1, 2).cells
        )
        assert (await client.get(route + "/artifact")).content == store.read_field(
            settings, manifest
        )
        assert (await client.get(route + "/uncertainty")).json()["calibrated"] is False
        assert len((await client.get(route + "/sources")).json()) == 2
        assert (await client.get(route + "?limit=501")).status_code == 422
        assert (await client.get("reconstructions/" + str(uuid4()))).status_code == 404
