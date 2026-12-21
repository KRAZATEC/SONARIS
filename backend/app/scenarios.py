from uuid import UUID

from fastapi import FastAPI, HTTPException

from backend.app.platform import Key
from sonaris.application import Simulation, Ticket, queue
from sonaris.config import Settings
from sonaris.simulation import Comparison, Scenario
from sonaris.storage import scenarios as store


def scenario_routes(app: FastAPI, settings: Settings) -> None:
    @app.post("/api/v1/scenarios", status_code=201)
    def create_scenario(spec: Scenario, key: Key = None) -> store.Saved:
        return store.save(settings, spec, key)

    @app.post("/api/v1/scenarios/{scenario_id}/run", status_code=202)
    def run_scenario(scenario_id: UUID, key: Key = None) -> Ticket:
        try:
            store.load(settings, scenario_id)
        except store.MissingScenario as exc:
            raise HTTPException(404) from exc
        return queue.submit(
            settings, "simulation", Simulation(scenario_id=scenario_id), key
        )

    @app.get("/api/v1/scenarios/{scenario_id}/compare")
    def comparison(scenario_id: UUID) -> Comparison:
        try:
            return store.result(settings, scenario_id)
        except store.MissingScenario as exc:
            raise HTTPException(404) from exc
        except LookupError as exc:
            raise HTTPException(409) from exc
