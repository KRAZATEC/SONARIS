"""Typed local SDK for a trusted single-user workspace."""

import json
from importlib.resources import files
from uuid import UUID

from sonaris.acoustic.audio import decode
from sonaris.application import (
    Analysis,
    Availability,
    Experiment,
    ExperimentResult,
    Sampling,
    Simulation,
    Ticket,
    queue,
)
from sonaris.application import Options as AnalysisOptions
from sonaris.config import Settings
from sonaris.contracts import Job
from sonaris.geospatial import Environment, Options
from sonaris.inference import InferenceError, Page, Request
from sonaris.simulation import Comparison, Scenario
from sonaris.storage import (
    audio,
    engine_for,
    initialize,
    reconstruction,
    sampling,
    scenarios,
    spatial,
)


class Local:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or Settings.load()

    def init(self) -> None:
        initialize(self.settings)

    def demo(self, seed: int) -> Comparison:
        spec = Scenario.model_validate_json(
            files("sonaris.simulation").joinpath("demo.json").read_bytes()
        )
        return self.simulate(
            Scenario.model_validate(spec.model_dump() | {"seed": seed})
        )

    def simulate(self, spec: Scenario) -> Comparison:
        sid = scenarios.save(self.settings, spec).scenario_id
        scenarios.run(self.settings, sid)
        return scenarios.result(self.settings, sid)

    def submit_scenario(self, spec: Scenario, key: str | None = None) -> Ticket:
        saved = scenarios.save(self.settings, spec)
        return queue.submit(
            self.settings, "simulation", Simulation(scenario_id=saved.scenario_id), key
        )

    def experiment(self, spec: Experiment, key: str | None = None) -> Ticket:
        return queue.submit(self.settings, "experiment", spec, key)

    def job(self, jid: UUID) -> Job:
        return queue.get(self.settings, jid)

    def cancel(self, jid: UUID) -> Job:
        return queue.cancel(self.settings, jid)

    def environment(self, data: bytes, options: Options) -> Environment:
        return spatial.import_environment(self.settings, data, options)

    def status(self) -> Availability:
        return queue.status(self.settings)

    def analyze(
        self,
        recording_id: UUID,
        data: bytes,
        options: AnalysisOptions,
        key: str | None = None,
    ) -> Ticket:
        meta = decode(data, self.settings.max_bytes, self.settings.max_seconds).meta
        return queue.submit(
            self.settings,
            "analysis",
            Analysis(recording_id=recording_id, options=options, sha256=meta.sha256),
            key,
            data,
        )

    def delete(self, rid: UUID, *, confirm: bool) -> None:
        if confirm is not True:
            raise InferenceError("CONFIRM_REQUIRED", 409)
        audio.delete(self.settings, rid)

    def compare(self, scenario_id: UUID) -> Comparison:
        return scenarios.result(self.settings, scenario_id)

    def observations(self, rid: UUID) -> audio.Result:
        return audio.observations(self.settings, rid)

    def reconstruct(self, request: Request, key: str | None = None) -> Ticket:
        with engine_for(self.settings).connect() as db:
            _, sources, _ = reconstruction.inputs(db, request)
        return queue.submit(
            self.settings,
            "reconstruction",
            request,
            key,
            version=reconstruction.source_digest(sources),
        )

    def page(self, run_id: UUID, offset: int = 0, limit: int = 100) -> Page:
        return reconstruction.page(self.settings, run_id, offset, limit)

    def recommend(self, spec: Sampling, key: str | None = None) -> sampling.Ranking:
        return sampling.recommend(
            self.settings, spec.reconstruction_id, spec.plan, spec.pool, key=key
        )

    def results(self, experiment_id: UUID) -> ExperimentResult:
        with engine_for(self.settings).connect() as db:
            row = db.exec_driver_sql(
                "SELECT manifest,metrics,f.id FROM experiment_runs r LEFT JOIN experiment_files f ON r.id=f.experiment_id WHERE r.id=?",
                (str(experiment_id),),
            ).first()
        if not row:
            raise InferenceError("EXPERIMENT_NOT_FOUND", 404)
        return ExperimentResult(
            experiment_id=experiment_id,
            manifest=json.loads(row[0]),
            metrics=json.loads(row[1]),
            parquet_id=row[2],
        )
