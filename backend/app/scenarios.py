import asyncio
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from sonaris.config import Settings
from sonaris.simulation import MAX_BYTES, Comparison, Scenario
from sonaris.storage import scenarios as store


def scenario_routes(app: FastAPI, settings: Settings) -> None:
    busy = asyncio.Lock()

    @app.post(
        "/api/v1/scenarios",
        status_code=201,
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/Scenario"}
                    }
                },
            }
        },
    )
    async def create_scenario(request: Request) -> store.Saved:
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > MAX_BYTES:
                raise HTTPException(413)
            raw.extend(chunk)
        try:
            spec = Scenario.model_validate_json(raw)
        except ValidationError as exc:
            raise HTTPException(422) from exc
        return await run_in_threadpool(store.save, settings, spec)

    @app.post("/api/v1/scenarios/{scenario_id}/run")
    async def run_scenario(scenario_id: UUID) -> store.Completed:
        if busy.locked():
            raise HTTPException(409)
        async with busy:
            try:
                return await run_in_threadpool(store.run, settings, scenario_id)
            except store.MissingScenario as exc:
                raise HTTPException(404) from exc

    @app.get("/api/v1/scenarios/{scenario_id}/compare")
    def comparison(scenario_id: UUID) -> Comparison:
        try:
            return store.result(settings, scenario_id)
        except store.MissingScenario as exc:
            raise HTTPException(404) from exc
        except LookupError as exc:
            raise HTTPException(409) from exc
