import argparse
import json
from datetime import datetime
from pathlib import Path
from uuid import UUID

from alembic.util import CommandError
from sqlalchemy.exc import SQLAlchemyError

from sonaris.config import Settings
from sonaris.geospatial import MAX_INPUT, Location, Options, SpatialError
from sonaris.inference import Config, InferenceError, Request
from sonaris.storage import Diagnostics, diagnose, initialize


def main() -> int:
    parser = argparse.ArgumentParser(prog="sonaris")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    commands.add_parser("doctor")
    worker = commands.add_parser("worker")
    worker.add_argument("--once", action="store_true")
    commands.add_parser("status")
    for action in ("job", "cancel"):
        commands.add_parser(action).add_argument("--id", type=UUID, required=True)
    for action in ("backup", "restore"):
        commands.add_parser(action).add_argument(
            "--directory", type=Path, required=True
        )
    commands.add_parser("demo").add_argument("--seed", type=int, required=True)
    simulation = commands.add_parser("simulate")
    simulation.add_argument("--scenario", type=Path, required=True)
    simulation.add_argument("--seed", type=int, required=True)
    sample = commands.add_parser("sample")
    sample.add_argument("--reconstruction", type=UUID, required=True)
    sample.add_argument("--policy", required=True)
    sample.add_argument("--budget", type=float, required=True)
    sample.add_argument("--seed", type=int, required=True)
    sample.add_argument("--candidates", type=Path)
    benchmark = commands.add_parser("benchmark")
    benchmark.add_argument("--config", type=Path, required=True)
    benchmark.add_argument("--seed", type=int, required=True)
    benchmark.add_argument("--output", type=Path, required=True)
    reconstruction = commands.add_parser("reconstruct")
    reconstruction.add_argument("--environment", type=UUID, required=True)
    reconstruction.add_argument("--config", type=Path, required=True)
    reconstruction.add_argument("--seed", type=int, required=True)
    geo = commands.add_parser("import-env")
    geo.add_argument("--input", type=Path, required=True)
    geo.add_argument("--name", required=True)
    geo.add_argument("--attribution", required=True)
    geo.add_argument("--cell-size-m", type=float, default=25)
    geo.add_argument("--sigma-m", type=float, default=50)
    install_parser = (
        commands.add_parser("model").add_subparsers(required=True).add_parser("install")
    )
    install_parser.add_argument("--source", type=Path, required=True)
    install_parser.add_argument("--version", required=True)
    install_parser.add_argument("--sha256", required=True)
    install_parser.add_argument("--taxonomy", type=Path, required=True)
    analysis = commands.add_parser("analyze")
    analysis.add_argument("--input", type=Path, required=True)
    analysis.add_argument("--model", type=UUID)
    analysis.add_argument("--environment", type=UUID)
    analysis.add_argument("--observed-at", type=datetime.fromisoformat)
    analysis.add_argument("--longitude", type=float)
    analysis.add_argument("--latitude", type=float)
    analysis.add_argument("--retain-raw", action="store_true")
    analysis.add_argument("--synthetic-input", action="store_true")
    analysis.add_argument("--onset", type=float, default=0.5)
    analysis.add_argument("--offset", type=float, default=0.3)
    analysis.add_argument("--minimum-ms", type=int, default=100)
    args = parser.parse_args()
    from sonaris.acoustic.audio import AudioError, decode
    from sonaris.acoustic.models import Grouping, Yamnet, install
    from sonaris.storage.audio import analyze

    try:
        settings = Settings.load()
        if args.command == "worker":
            from sonaris.application.worker import serve

            serve(settings, args.once)
            return 0
        if args.command in ("status", "job", "cancel"):
            from sonaris.application import queue

            if args.command == "status":
                print(queue.status(settings).model_dump_json())
            else:
                print(
                    (queue.get if args.command == "job" else queue.cancel)(
                        settings, args.id
                    ).model_dump_json()
                )
            return 0
        if args.command in ("backup", "restore"):
            from sonaris.storage.backup import backup, restore

            print(
                json.dumps(
                    {
                        "files": (backup if args.command == "backup" else restore)(
                            settings, args.directory
                        )
                    }
                )
            )
            return 0
        if args.command == "demo":
            from sonaris.sdk import Local

            print(Local(settings).demo(args.seed).model_dump_json())
            return 0
        if args.command == "simulate":
            from sonaris.simulation import MAX_BYTES, Scenario
            from sonaris.storage import scenarios
            from sonaris.storage.sampling import read_local

            try:
                data = json.loads(read_local(args.scenario, MAX_BYTES))
                if (
                    not isinstance(data, dict)
                    or data.get("seed", args.seed) != args.seed
                ):
                    raise ValueError("Conflicting seed")
                data.setdefault("seed", args.seed)
                spec = Scenario.model_validate(data)
            except (ValueError, RecursionError):
                print(json.dumps({"code": "INVALID_SCENARIO"}))
                return 1
            sid = scenarios.save(settings, spec).scenario_id
            scenarios.run(settings, sid)
            print(scenarios.result(settings, sid).model_dump_json())
            return 0
        if args.command in ("sample", "benchmark"):
            from sonaris.sampling import Plan, Pool
            from sonaris.storage.sampling import read_local, recommend

            try:
                if args.command == "sample":
                    pool = (
                        Pool.model_validate_json(read_local(args.candidates, 2_000_000))
                        if args.candidates
                        else Pool(candidates=(), held_out=frozenset())
                    )
                    plan = Plan(policy=args.policy, budget=args.budget, seed=args.seed)
                    print(
                        recommend(
                            settings, args.reconstruction, plan, pool
                        ).model_dump_json()
                    )
                else:
                    from benchmark.runner import run
                    from benchmark.synth import Settings as Experiment

                    cfg = Experiment.model_validate_json(read_local(args.config, 16384))
                    print(json.dumps(run(settings, cfg, args.seed, args.output)))
                return 0
            except FileExistsError as exc:
                raise InferenceError("OUTPUT_EXISTS", 409) from exc
            except ImportError as exc:
                raise InferenceError("BENCHMARK_DEPENDENCIES_UNAVAILABLE", 503) from exc
            except InferenceError:
                raise
            except ValueError as exc:
                raise InferenceError("INVALID_EXPERIMENT_OR_CANDIDATES") from exc
        if args.command == "reconstruct":
            from sonaris.config import checked
            from sonaris.storage.reconstruction import reconstruct

            if (
                str(args.config).startswith(("\\\\", "//"))
                or ".." in args.config.parts
                or not checked(args.config.absolute()).is_file()
                or args.config.stat().st_size > 16384
            ):
                raise InferenceError("INVALID_CONFIG")
            with args.config.open("rb") as stream:
                raw = stream.read(16385)
            try:
                request = Request(
                    environment_id=args.environment,
                    seed=args.seed,
                    config=Config.model_validate_json(raw),
                )
            except ValueError as exc:
                raise InferenceError("INVALID_CONFIG") from exc
            print(reconstruct(settings, request).model_dump_json())
            return 0
        if args.command == "import-env":
            from sonaris.config import checked
            from sonaris.storage.spatial import import_environment

            if (
                str(args.input).startswith(("\\\\", "//"))
                or ".." in args.input.parts
                or not checked(args.input.absolute()).is_file()
            ):
                raise SpatialError("INVALID_LOCAL_FILE")
            with args.input.open("rb") as stream:
                raw = stream.read(MAX_INPUT + 1)
            print(
                import_environment(
                    settings,
                    raw,
                    Options(
                        name=args.name,
                        attribution=args.attribution,
                        cell_size_m=args.cell_size_m,
                        sigma_m=args.sigma_m,
                    ),
                ).model_dump_json()
            )
            return 0
        if args.command == "model":
            print(
                json.dumps(
                    {
                        "model_id": str(
                            install(
                                settings,
                                args.source,
                                args.sha256,
                                args.version,
                                args.taxonomy,
                            )
                        )
                    }
                )
            )
            return 0
        if args.command == "analyze":
            if not args.environment and (
                args.longitude is not None or args.latitude is not None
            ):
                raise SpatialError("ENVIRONMENT_REQUIRED")
            location = (
                Location(
                    environment_id=args.environment,
                    longitude=args.longitude,
                    latitude=args.latitude,
                )
                if args.environment
                else None
            )
            from sonaris.storage.sampling import read_local

            data = read_local(args.input, settings.max_bytes)
            decode(data, settings.max_bytes, settings.max_seconds)
            grouping = Grouping(
                onset=args.onset, offset=args.offset, minimum_ms=args.minimum_ms
            )
            print(
                analyze(
                    settings,
                    data,
                    Yamnet(settings, args.model),
                    grouping,
                    retain=args.retain_raw,
                    synthetic_input=args.synthetic_input,
                    location=location,
                    observed_at=args.observed_at,
                ).model_dump_json()
            )
            return 0
        if args.command == "init":
            initialize(settings)
        report = diagnose(settings)
    except (AudioError, SpatialError, InferenceError) as exc:
        print(json.dumps({"code": exc.code}))
        return 1
    except (
        ValueError,
        OSError,
        RuntimeError,
        SQLAlchemyError,
        CommandError,
        KeyError,
        TypeError,
    ):
        report = Diagnostics(status="unavailable")
    print(report.model_dump_json())
    return 0 if report.status == "ready" else 1
