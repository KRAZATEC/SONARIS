# SONARIS

## Phase 9 · Run the local application

Use Python 3.12, uv 0.9.2 and Node 22. From the source root, run once

```sh
uv sync --locked
npm --prefix frontend ci
npm --prefix frontend run build
```

Choose a private, dedicated SONARIS_DATA_ROOT (defaults to ./data).
The single command below migrates that workspace, starts one worker and
serves the compiled Studio and API together. Stop with Ctrl+C.

```sh
uv run --locked python -m backend.local
```

Open [Studio](http://127.0.0.1:8000). Follow the
[demonstration sequence](docs/RELEASE.md) and [release checklist](docs/CHECKLIST.md).
The default study is procedural. For a real model on generated audio use
[the ML instructions](docs/AUDIO.md) and add `--extra ml` to uv run.
One launcher per workspace. No developer servers are needed for the built app.

### Reproduce the square-kilometre study and research

With the launcher stopped, run in the source root with fresh output paths.
The study imports the 1 km² district, fits a GP on 64 synthetic scores,
selects five new sites, reveals only those observations and evaluates
before and after against a separate 320-cell strip. Open its city.json
in Acoustic World for the conditional scenario. Audio analysis is an
independent demonstration. No classifier scores enter the physical model.

```sh
uv run --locked python scripts/release_demo.py data/square
uv run --locked sonaris benchmark --config fixtures/benchmark.json --seed 9401 --output data/replay
uv run --locked python -m benchmark.validation data/replay
uv run --locked python scripts/profile_release.py grid data/grid.json
```

Optional after installing the pinned model, run
`uv run --locked --extra ml python scripts/profile_release.py audio data/audio.json data/yamnet.tflite`.
See the [research report](research/REPORT.md) for actual results and limits.
Output directories and profile files must be new. Compare split and row
digests across runs, excluding runtime and experiment UUID.

### Private application kit and optional Compose

After the source build, run these commands once with a new output directory

```sh
uv build --no-build-isolation
uv run --locked python scripts/package_local.py dist/sonaris-studio
```

Extract dist/sonaris-studio.zip in a trusted folder and follow RELEASE.md
inside. To check an extracted install from that directory, run its
interpreter with `-I /absolute/path/to/SONARIS/scripts/verify_kit.py`.
The library wheel is also installable by itself with no UI dependency.
The source checkout is needed for the full development and research suite.

Alternatively, after staging dist/sonaris-studio, run
`docker compose up --build --wait` and open http://127.0.0.1:8099.
Docker needs network on the first build for the base image and hashed
wheels. The non-root container has a dedicated named volume for data.
Keep the Compose network private. Stop with `docker compose stop`.
Never remove the volume to perform an upgrade.

## Phase 8 - Acoustic World

Follow the Studio startup commands below, then open
[Acoustic World](http://127.0.0.1:5173/#/acoustic-world). Explore the
procedural city or open a completed Scenario Lab run. Press Play to
enable illustrative synthesized audio. See the [scene guide](docs/WORLD.md)
for local import, limits and the optional CIVICSCENE adapter.

## Phase 7 · 2D Acoustic Studio

Start in the project root with Python 3.12, uv and Node 22.

```sh
uv sync --locked
npm --prefix frontend ci
uv run --locked sonaris init
uv run --locked sonaris worker
```

Leave the worker running. In two more terminals in the same directory,
start the API and the studio respectively.

```sh
uv run --locked uvicorn backend.app:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
npm --prefix frontend run dev
```

Open [the studio](http://127.0.0.1:5173) and select **Create demo**.
The synthetic study uses local geometry and generated tone bands. For
authorized audio with YAMNet, use the [studio guide](docs/STUDIO.md)
to start with the optional model runtime. Keep all services on loopback.

![Acoustic Atlas with simulated signals](docs/phase7/atlas.png)

## Phase 6 local service and SDK

Use a private local workspace and Python 3.12. Run the following in the
project root. The demo computes a SIMULATED scenario from packaged inputs.

```sh
uv sync --locked
uv run --locked sonaris init
uv run --locked sonaris demo --seed 41
uv run --locked python -c "from sonaris.sdk import Local; print(Local().demo(41).provenance)"
uv run --locked sonaris worker
```

Leave the worker running for queued API requests. Use a second terminal
in the same directory for the [loopback API](#bootstrap-and-demo).
For installed YAMNet weights, sync with the ml extra and run both commands
with the same extra. See the [platform guide](docs/PLATFORM.md) for
status, job IDs, security, backups, restore and API changes. The versioned
[OpenAPI schema](contracts/openapi.json) and [TypeScript definitions](contracts/api.d.ts)
are generated from the service.


## Phase 5 scenario comparison

Run a synthetic two-source example with a hypothetical barrier and one
source switched off. The CLI prints JSON with aligned baseline and scenario
levels, deltas, provenance, assumptions and the immutable input.

```sh
uv sync --locked
uv run --locked sonaris init
uv run --locked sonaris simulate --scenario fixtures/scenario.json --seed 41
uv run --locked python scripts/physics_smoke.py
```

See the [scenario guide](docs/SCENARIOS.md) for units, analytical checks,
limits and API calls. These SIMULATED values cannot establish intervention
effectiveness or compliance.

## Phase 4 research workflow

Compare random, coverage, uncertainty, cost-aware and diversity-aware
sampling on seeded synthetic neighbourhoods. Run the fast experiment
from the project root with Python 3.12 and uv. Use a new output directory
each time. No UI, external datasets or model weights are needed.

```sh
uv sync --locked
uv run --locked sonaris init
uv run --locked sonaris benchmark --config fixtures/benchmark-fast.json --seed 41 --output data/my-fast-run
```

See the [sampling guide](docs/SAMPLING.md) for the ten-layout comparison,
the sample command, access rules, evaluator isolation and reproducibility.
The [results](docs/IMPLEMENTATION_STATUS.md) and
[per-class summary](research/phase4/summary.json) are synthetic only.
The [manifest](research/phase4/manifest.json) lists hashes relative to
the full output directory. The checkpoint contains the summary and plot.

![Mean absolute error versus cost on the synthetic spatial holdout](research/phase4/curves.svg)

## Reconstruction and spatial data

Phase 3 reconstructs raw class-score fields from located observations.
See the [reconstruction guide](docs/RECONSTRUCTION.md) for UTC aggregation,
method choices, uncertainty, CLI and API usage. Run the offline synthetic
comparison without recording data or model weights.

```sh
uv sync --locked
uv run --locked python scripts/reconstruction_smoke.py
```

The [measured comparison](docs/phase3-measurements.json) covers one
synthetic spatial holdout. See [implementation status](docs/IMPLEMENTATION_STATUS.md)
for the scope and limitations of these results.

Phase 2 imports attributed WGS84 GeoJSON, builds a clipped metric grid,
links recordings and exports cell context and sparse graph data.
See the [spatial guide](docs/SPATIAL.md) for the input profile and API.
Run the offline synthetic neighbourhood demo from the project root.

```sh
uv sync --locked --extra geospatial
uv run --locked sonaris init
uv run --locked sonaris import-env --input fixtures/neighbourhood.geojson --name Synthetic --attribution SONARIS --cell-size-m 25
uv run --locked python scripts/spatial_smoke.py
```

Phase 1 adds WAV/FLAC analysis, optional CPU YAMNet inference and persisted
observations to the local library, CLI and FastAPI service. See the
[audio guide](docs/AUDIO.md) and [asset manifest](docs/ASSETS.md).
With the verified model and synthetic tone already installed, run
`uv run --locked --extra ml python scripts/audio_smoke.py data/tone.wav`.
Use a trusted single-user machine with uv 0.9.2 and CPython 3.12. No GPU,
account, Node installation or model is needed for the core checks. Initial package installation
requires network access or a populated uv cache.

## Bootstrap and demo

From this directory in PowerShell or a POSIX shell, run

```sh
uv sync --locked
uv run --locked sonaris init
uv run --locked sonaris doctor
uv run --locked python scripts/smoke.py
```

The smoke script starts Uvicorn on an ephemeral loopback port, checks both
endpoints over HTTP and stops it. To keep the API running, use

```sh
uv run --locked uvicorn backend.app:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

Open [health](http://127.0.0.1:8000/api/v1/healthz),
[readiness](http://127.0.0.1:8000/api/v1/readyz) or
[OpenAPI](http://127.0.0.1:8000/api/v1/openapi.json). Stop with Ctrl+C.
Health checks the process. Readiness checks the workspace, current migration,
WAL and free disk space. An unavailable workspace returns HTTP 503.
Doctor exits 1 until ready. Init migrates in place and is safe to repeat.

The default root is ./data relative to the current directory. Set
`$env:SONARIS_DATA_ROOT='C:\local\sonaris-data'` in PowerShell or
`export SONARIS_DATA_ROOT="$HOME/sonaris-data"` in sh before all commands
to relocate it. The example environment file is documentation only.
Use a private local disk, avoid network drives and linked directories, and
keep personal data out of Git. Keep the service on loopback.

## Verification

```sh
uv run --locked ruff check sonaris backend benchmark tests scripts fixtures
uv run --locked ruff format --check sonaris backend benchmark tests scripts fixtures
uv run --locked pytest -q --cov=sonaris --cov=backend --cov=benchmark --cov-branch --tb=short
uv run --locked mypy
uv run --locked python scripts/contract.py --check
npm --prefix contracts ci --ignore-scripts
npm --prefix contracts run check
uv build --no-build-isolation
```

Build uses Hatchling from the locked development environment. Optional extras
are excluded by default. See [ADR-001](docs/ADR-001.md) for runtime and CLI
contracts and [implementation status](docs/IMPLEMENTATION_STATUS.md) for
evidence and limitations. License selection remains with the owner.
