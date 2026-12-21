# Implementation status

## Phase 9 · PASS locally · private release candidate · 2026-12-21

Code checkpoint `e08d63bc72bd885c4d2fda24d4a131489dcfb071` follows Phase 8 checkpoint 2f94059.
Prior Phases 0–8 recorded local passes. Reviewed against blueprint sections
14–17 and the earlier gate evidence. No owner exception assumed. No push,
publication, new license or external account. Windows x64, i5-1235U,
12 logical processors, 8,259,358,720 bytes physical RAM. Python 3.12.12,
uv 0.9.2, Node 22.20.0, Vite 7.3.8, Chromium 1248.

### Scope and acceptance

- Added a single-command launcher with worker shutdown, same-origin
  static UI and loopback API, minimal studio extra, optional Compose,
  private ZIP builder, installer smoke, CI checks and edge tests.
  [Instructions](../README.md), [release notes](RELEASE.md),
  [architecture, API, SDK and security review](CHECKLIST.md),
  [assets and templates](ASSETS.md), [versions](../research/release/dependencies.json).
- [Research report](../research/REPORT.md) links the CSV, JSON, figure,
  seeds, split hashes, independent-layout intervals and ablations.
  Ten layouts, 200 trajectories, 1,800 matched-cost rows, 280 inference
  trials. Root seed 9401, combined split SHA-256
  `c7866f880902b301a37506f0f685b04fdd9e82e6ac898ca7ba6de058795baf76`.
  No classifier accuracy or real-world effectiveness claim.
- One-square-kilometre replay imported the synthetic district, selected
  five sites, revealed only their synthetic scores, evaluated 320 fixed
  holdouts, fitted the updated field and exported a conditional scene.
  MAE .06620 to .05822, single-source delta −6.0206 dB. Meridian remains
  the separate interactive demo. YAMNet exercised on generated audio.
- Private kit SHA-256 `d149561035cb2e0afa59d83fcb676dbd65421e3de6cca58775fbc32cec9a507e`. Wheel SHA-256
  `712ba790724117bbe73986c5eebd64ba86748a6166362b2b55d6b85438ef28de`. The kit carries its own file inventory. Generated
  output lives under dist and stays outside version control.

### Executed checks

Successful final commands below exited 0. Windows process launch error 3
required approved host execution. Initial Docker engine check exited 1
while stopped. Initial dependency audits reported MapLibre and Vite
critical advisories and development tool findings. Upgraded lock entries,
made the GeoJSON type dependency explicit after TS2503, corrected an
untyped Python summary and reran. No failing check treated as a pass.

- Fresh .venv-release9 with UV_PROJECT_ENVIRONMENT and UV_OFFLINE=1.
  `uv lock --offline` for the new extra, `uv sync --locked`,
  `uv run --locked sonaris init`, doctor, demo --seed 41 in data/phase9.
  `uv run --locked sonaris backup --directory data/phase9-snapshot` and
  restore with the same directory into data/phase9-restored reported
  three files and doctor ready at 0007. Platform tests also restored
  retained audio, rejected a modified backup and checked confirmed deletion.
- `uv run --locked ruff check sonaris backend benchmark tests scripts fixtures`,
  Ruff format --check on the same paths, `uv run --locked mypy` (82 files),
  `uv run --locked pytest -q --cov=sonaris --cov=backend --cov=benchmark --cov-branch --tb=short`
  passed 133 tests in 219.20 s, zero skips, 90.08% combined and
  697/864 branches (80.67%). Initial 132 passes had 689/864 branches, below target.
  Added malformed mesh, level, extent, seed and adapter rejection tests.
- `uv run --locked python scripts/contract.py --check` checked 32 paths,
  `npm --prefix contracts ci --offline --ignore-scripts` and
  `npm --prefix contracts run check` passed. Frontend npm ci from lock
  (167 packages), run typecheck, lint and build passed in frontend.
  Vite build 28.08 s. Both runs of
  `npm --prefix frontend run e2e` passed all five tests without skips,
  2.3 min with .venv-release9 and 3.1 min with .venv-studio and the pinned
  local YAMNet. SONARIS_CHROME pointed to Chromium 1248. Exercised real
  API, offline fallback, reload, scenario and 3D audio controls.
- `npm --prefix frontend audit` and `npm --prefix contracts audit`
  reported zero findings after fixes. `uvx pip-audit --disable-pip --no-deps --require-hashes -r dist/local/requirements.txt`
  on the initial temporary staging tree reported no known findings on the application pins. See checklist for scope.
- `uv run --locked python scripts/smoke.py` health and readiness 200.
  Same invocation for spatial_smoke.py (3,120 edges), reconstruction_smoke.py
  (1,600 cells), physics_smoke.py (20 runs, p95 .183 s) and
  release_demo.py data/phase9-study. In .venv-studio with separate data/phase9-ml,
  `uv sync --locked --extra ml`, init and pinned model install per AUDIO.md,
  `uv run --locked --extra ml python scripts/audio_smoke.py data/tone.wav`
  returned upload 201, analysis 202 and reload 200 with two 521-score frames.
- `uv run --locked sonaris benchmark --config fixtures/benchmark.json --seed 9401 --output research/release/sampling`
  completed in 31.514 s. Same command with benchmark-fast.json, seed 41
  and data/phase9-fast produced 160 rows in 1.015 s.
  `uv run --locked python -m benchmark.validation research/release/sampling`
  verified shared observations and split hashes. Rechecked all 36 file
  hashes and matched the GP MAE to each corresponding coverage-policy trial. Local evaluator truth,
  duplicate JSON curves and Parquet regenerate with the benchmark.
- `uv run --locked python scripts/profile_release.py grid research/release/grid.json`
  p50/p95 3.20/16.02 s, peak 184,631,296 bytes. With the ML interpreter,
  `python scripts/profile_release.py audio research/release/audio.json data/yamnet.tflite`
  on 30 s synthetic stereo produced 62 frames, p50/p95 .376/.555 s,
  peak 413,655,040 bytes. Load 17.36 s. Host contention affected timing.
- `uv build --no-build-isolation`, `uv run --locked python scripts/package_local.py dist/sonaris-studio`,
  extracted ZIP, fresh uv venv, hash-checked install, wheel --no-deps,
  uv pip check and isolated `python -I scripts/verify_kit.py` per README.
  The first install with UV_OFFLINE=1 exited 1 due to missing cached
  hashed wheels. Retried with registry access, installed 33 dependencies
  plus the wheel, checked 34 packages and passed the loopback service,
  SDK, 24 observations and 432 receivers smoke without external assets.
- Docker Engine 29.7.2 and Compose 5.4.0. After starting Desktop,
  `docker compose config -q` and `docker compose up --build --wait --wait-timeout 180`
  built the final kit and reached healthy on 127.0.0.1:8099. HTTP 200
  for the Studio and 24 demo observations. After `docker compose restart -t 20`
  and `docker compose up --no-build --wait --wait-timeout 120`, the first
  recording reloaded all 16 frames from the volume. Stopped with
  `docker compose stop -t 20` and returned Desktop to its stopped state.
  Kept the named volume. Removed the obsolete pre-patch dist/local staging
  files after generating the final kit.

### Stop

The private kit is for local use. A new venv and container do not cover
all operating systems or a clean physical laptop. Hosted CI, real field
accuracy, full CIVICSCENE and physical listening remain unverified.
The owner must choose licensing and review redistribution rights before
any public release. See CHECKLIST.md for security boundaries and remaining
limits. No further phase or publication authorized.

## Phase 8 · PASS locally · 2026-12-21

Code checkpoint `b5dd9595b263277e3cb5bae3a88873b90fb70ffd`, following Phase 7 checkpoint bea3a44.
Windows x64, CPython 3.12.12, uv 0.9.2, Node 22.20.0, Three.js 0.180.0,
Playwright 1.66.1 with installed Chromium build 1248 and software WebGL 2.
OpenAPI SHA-256 `BDC6281FA0A4A07C7E1C6207E306BEAC310F76966F32BA379D9DF284CE9F9473`.
Frontend lock SHA-256 `A5846D118D3F7E15E7F8F7E2DA56B2BA7F1AE796D86392673330C3791EEACB9F`.

### Delivered and reviewed

[Acoustic World](WORLD.md) adds a lazy Three.js route, point-v1 listener
and receiver comparisons, procedural Web Audio, an offline Meridian scene,
completed-run retrieval and portable static scene import/export. The API
rebuilds geometry and simulated results locally. It never resolves asset
URIs. Scene code, tests, generated contracts, npm lock and guide changed.
No changes to existing storage, dependencies in uv.lock or model weights.

- Seed 41 produced 376 shapes, 432 receivers and a 294,031-byte compact
  exchange. Mesh SHA-256 `2758909deef4fa1ed4dbf006e2a0dfc9f5006b6297cddb7eff3e065b3121e732`.
  Source and listener mapped to (−150.0608, 1.5, 49.0174) and
  (−125.0504, 1.5, 25.0081) render metres. Baseline ear readout 44.20
  dB(A), 25% energy scenario 6.02 dB lower. This is illustrative simulation.
- Verified a saved run with matching environment, canonical GLB coordinates,
  exchange replay, malformed assets, rejected URI and type changes, missing
  runs and fallback navigation. Browser probes saw no initial AudioContext,
  signal peak above 0.0001 after Play, panner rolloff 0, heading change,
  clear to 900 Hz occlusion and zero active contexts after mute, reset and
  exit. Checked export and reimport, master, mobile and movement
  controls, the 2D workflow without WebGL and a browser without Web Audio.
- Inspected [desktop](phase8/world.png), [district](phase8/district.png)
  and [mobile](phase8/world-mobile.png) browser captures. Adjusted camera
  clipping and marker scaling for the distant overview.
- Optional CIVICSCENE subset verified against the local Block v1 schema
  and Aster node 0-North using a read-only Python check. With a test anchor
  of 3° E, 9° N the projected area was 4.79616 m² and height 2.9 m.
  No third-party scene included. Only grounded wall and obstacle boxes
  are supported. See the guide for version and scope.

### Verification

Final commands exited 0. Host execution followed Windows sandbox startup
error 3. Initial Ruff and mypy issues were corrected, including heterogeneous
test dictionaries. An intermediate browser run passed 4/5 and exited 1
because the occlusion text matched both the readout and the assumptions.
Changed the selector to exact text and reran.

- `uv sync --locked`, `uv run --locked ruff check sonaris backend benchmark tests scripts fixtures`,
  `uv run --locked ruff format --check sonaris backend benchmark tests scripts fixtures`
  and `uv run --locked mypy` passed, 75 files checked.
- `uv run --locked pytest tests/test_world.py -q --tb=short` passed 3/3.
  `uv run --locked pytest -q --cov=sonaris --cov=backend --cov=benchmark --cov-branch --tb=short`
  passed 130 tests in 109.28 s, zero skips. Combined coverage 90%,
  world.py 88% and civic.py 93%.
- `uv run --locked python scripts/contract.py` and
  `npm --prefix contracts run generate` regenerated contracts.
  `npm --prefix contracts ci --offline --ignore-scripts`,
  `uv run --locked python scripts/contract.py --check` (32 paths) and
  `npm --prefix contracts run check` passed.
- `npm --prefix frontend ci --offline --no-audit --no-fund` installed
  171 packages. `npm --prefix frontend run typecheck`,
  `npm --prefix frontend run lint` and `npm --prefix frontend run build`
  passed. Final Vite build took 13.69 s with a 142.35 kB gzip World chunk.
- `npm --prefix frontend run e2e` used SONARIS_CHROME pointing to local
  Chromium and SONARIS_PYTHON pointing to the project interpreter.
  With .venv and no weights 5/5 passed in 1.4 min. With .venv-studio
  and SONARIS_TEST_MODEL=data/yamnet.tflite 5/5 passed in 2.0 min with zero skips.
- With SONARIS_DATA_ROOT=data/phase8-check, `uv run --locked sonaris init`
  and `uv run --locked sonaris doctor` reported ready, revision 0007.
  `uv run --locked python scripts/smoke.py` returned 200 for health and
  readiness. The same command with spatial_smoke.py, reconstruction_smoke.py
  and physics_smoke.py yielded 3,120 edges, 159,895,552 peak process bytes
  and maximum analytical error 7.532e−13 dB respectively.
  `uv run --locked sonaris benchmark --config fixtures/benchmark-fast.json --seed 41 --output data/phase8-check/fast`
  produced 40 trajectories and 160 rows in 1.335 s.
  `uv build --no-build-isolation` built sdist and wheel. ZIP inspection
  confirmed the packaged fixture and both Python modules.

### Limits and stop

No open Phase 8 blocker. Verified software rendering and Web Audio signal
and lifecycle in Chromium. Physical listening, calibrated sound pressure
and other browser engines remain unverified. The exchange is a bounded
canonical GLB profile for supported point scenarios. Other runs retain
the 2D tools. Phase 9 requires the prior gates or explicit approved
exceptions and a separate request. Stopped at Phase 8.

## Phase 7 · PASS locally · 2026-12-21

Code checkpoint `442d954adb79a092eaea2a3caefeae1f19a63043`, following Phase 6
checkpoint d128c67. Windows x64, Intel Core i5-1235U, CPython 3.12.12,
uv 0.9.2, Node 22.20.0, React 19.2.4, TypeScript 5.8.3, Vite 7.3.1,
MapLibre GL 5.15.0 and Playwright 1.66.1 with local Chromium build 1248.
Frontend lock SHA-256 `DA602CE9380DCB305C015798F8AA2311C2149821790DD3D349D08836DDADEA23`.
OpenAPI SHA-256 `C7A25058C8039E7B944D9943BAE2779E18E3E1E383A0AF2E0E01D1C78817E1F5`.

### Delivered

Added the [2D studio](STUDIO.md), seven hash routes, local GeoJSON
import, selectable SVG and MapLibre layers, evidence and uncertainty
inspection, upload and model status, waveform envelope, spectrum and
event timeline, field configuration, sampling, point scenarios, research
exports and confirmed reset. The browser uses generated API definitions,
resumes jobs with backoff and persists the active selection locally.
Added demo endpoints, generated district and tone signals, API and
Playwright tests, screenshots and CI checks. SQLite remains at 0007.

Meridian uses seed 41, 432 cells, 12 virtual stations and 24 generated
signals across two UTC hours. Separate sessions have separate environments.
The synthetic tone codebook is explicitly SIMULATED. Its scores do not
measure model accuracy. Real YAMNet was exercised separately on an
authorized generated WAV. No personal audio or model weights were committed.

### Commands and acceptance evidence

Final checks below exited 0. Windows sandbox launch error 3 required
approved host execution. Initial type checks caught the generated Cell
namespace, nullable building coverage and a geometry type. Corrected them
and reran. A MapLibre import assertion initially failed because the
Windows-generated test literal had an invalid UTF-8 separator. The browser
already showed 100 cells. Corrected the encoding and verified both modes.

- `npm --prefix frontend ci --offline --no-audit --no-fund` installed
  162 locked packages. `npm --prefix frontend run typecheck`,
  `npm --prefix frontend run lint` and `npm --prefix frontend run build`
  passed. Production build took 11.72 s. Main JS was 109.47 kB gzip and
  the lazy MapLibre chunk was 274.63 kB gzip.
- `uv run --locked python scripts/contract.py` and
  `npm --prefix contracts run generate` refreshed the schema and client.
  `uv run --locked python scripts/contract.py --check` verified 30 paths.
  `npm --prefix contracts run check` verified drift and strict TS compilation.
- `npm --prefix frontend run e2e` started isolated temporary SQLite, API,
  worker and Vite servers. A clean install with .venv, no test weights
  and SONARIS_CHROME pointing at local Chromium passed 3/3 in 1.2 min.
  With `UV_PROJECT_ENVIRONMENT=.venv-studio` and
  `uv sync --locked --extra ml --offline`, set SONARIS_PYTHON to the
  environment interpreter and SONARIS_TEST_MODEL to the locally verified
  data/yamnet.tflite. The same command passed 3/3 in 1.4 min. Zero skips.
- Browser checks covered setup, time and class filters, keyboard movement,
  recording inspection, real inference, malformed WAV rejection, missing
  model controls, GP uncertainty, ranked samples, scenario baseline and
  delta, job cancellation, JSON download, reload and reset confirmation.
  The main workflow disabled WebGL and rejected external browser requests.
  A separate test rendered MapLibre with software WebGL and imported
  the independent neighbourhood fixture. Inspected actual running
  [desktop](phase7/atlas.png), [mobile](phase7/mobile.png),
  [spectral](phase7/spectrum.png) and [field](phase7/field.png) captures.
  Increased small-screen touch targets after inspecting the 390 × 844 view.
- `uv run --locked ruff check sonaris backend benchmark tests scripts fixtures`,
  `uv run --locked ruff format --check sonaris backend benchmark tests scripts fixtures`
  and `uv run --locked mypy` passed for 72 files.
- `uv run --locked pytest -q --cov=sonaris --cov=backend --cov=benchmark --cov-branch --tb=short`
  passed 127 tests in 74.97 s with zero skips, 90% combined coverage
  and 100% coverage of sonaris/application/studio.py.
- With SONARIS_DATA_ROOT=data/phase7-check, `uv run --locked sonaris init`
  and doctor reported ready. `uv run --locked python scripts/smoke.py`
  returned 200 for health and readiness. The same command ran
  scripts/spatial_smoke.py, scripts/reconstruction_smoke.py and
  scripts/physics_smoke.py. The grid had 3,120 edges, reconstruction peak
  process memory was 159,363,072 bytes and maximum analytical error was
  7.532e−13 dB.
- `uv run --locked sonaris benchmark --config fixtures/benchmark-fast.json --seed 41 --output data/phase7-check/fast`
  produced 40 trajectories and 160 rows in 1.014 s.
  `uv build --no-build-isolation` built sdist and wheel. A ZIP inventory
  check verified the packaged studio geometry.

### Limits and stop

Trusted local workstation only. Screenshots and browser runs used Chromium
on Windows. Other engines, hosted CI, screen-reader testing and Linux
remain unverified. The browser tracks one active environment and current
results. Reset preserves personal uploads and independent server results.
Map halos visualize station scores. Only fitted fields estimate unsampled
cells. npm warned about ESLint 9 support and esbuild install scripts.
TensorFlow emitted its existing interpreter deprecation warning.
Phase 7 gates passed locally. Phase 8 requires a separate user request.
No 3D scene or auralization work started.

## Phase 6 · PASS locally · 2026-12-21

Code checkpoint `6c12e1bd51a50ab214a0ba3129a9fdbc5c9dfed0`. Prerequisites
were present at Phase 5 checkpoint 5e2fe9d. Windows x64, Intel Core i5-1235U,
CPython 3.12.12, uv 0.9.2, Node 22.20.0, TypeScript 5.8.3.
uv.lock SHA-256 `089741A1D9C0DF50015CFB06A76C9D51EFF3B902D9A5F72F83D4D0550F56727E`.
OpenAPI SHA-256 `0B4E1F282ABCF4130772F5D8BE713F63FC5B9DB1BB3AEED59E0E1472C30787BF`.

### Delivered

Added the [local platform](PLATFORM.md), SQLite migration 0007, transactional
job claims and publication, lease recovery, cancellation, fingerprint and
retry checks, input snapshots, bounded spectra, filtered observations,
sampling and experiment endpoints, worker and model readiness, protected
downloads, confirmed deletion, backup and restore. Updated HTTP callers for
202 job tickets, added the Python SDK, CLI operations and demo, checked
OpenAPI and TypeScript outputs, tests, CI and phase guides. Existing CLI
engine tasks remain synchronous.

### Acceptance evidence

- Fresh setup and upgrade from 0006 preserved workspace identity. The
  initialized project database passed integrity_check and foreign_key_check.
- Local ASGI tests exercised geometry, generated audio, observations, spectra,
  reconstruction, sampling, scenarios, experiments and Parquet download.
  The full integration fixture uses a SIMULATED test adapter. A separate
  real YAMNet smoke used the installed model on a synthetic tone.
- The process-death test killed a child after the result insert and before
  commit. It verified zero visible results, advanced the lease to expiry
  and recovered one result on attempt two. Tests also covered a competing
  worker, heartbeat renewal, stale publication rejection, queued and
  running cancellation, staging cleanup, retry exhaustion, deadline, queue
  capacity, missing worker/model, same-key replay and conflicting requests.
- Checked malformed, oversized, linked and traversal inputs, Host/Origin,
  browser mutation headers, raw download denial, retention, dependent
  deletion, restored raw bytes and observations, and rejection of a damaged
  backup before destination promotion.
- Real-model smoke returned 201 upload, 202 job and 200 reload with 521
  raw scores per frame at 0–975 and 480–1000 ms. Final recording
  `74c67900-d3be-4f05-9ce1-d6851161a339` used discard retention.
  Three local synthetic analysis jobs succeeded across validation runs.
  No processing files remained.

### Commands and outcomes

Final commands exited 0. Host execution followed Windows sandbox launch
error 3. Initial lint and typing checks identified imports and missing
annotations while wiring the modules. The initial integration run had one
outdated schema assertion. It now follows the actual request schema reference.
The first crash test exposed SQLITE_IOERR_TRUNCATE on Windows immediately
after a killed writer. Transaction opening retries this specific error up
to twice before application code runs. The first real-model smoke called
one step without heartbeats and exceeded the lease during TensorFlow startup.
The normal worker recovered that job on attempt two. Updated the smoke to
run with the normal heartbeat and verified two further first-attempt jobs.

- `uv sync --locked`, `uv run --locked sonaris init`, `uv run --locked sonaris doctor`,
  `uv run --locked sonaris status` and `uv run --locked sonaris demo --seed 41`.
  Ready at 0007. The idle service reported zero running and queued jobs.
- `uv run --locked pytest -q --cov=sonaris --cov=backend --cov=benchmark --cov-branch --tb=short`
  passed 126 tests in 46.42 s with zero skips. Combined coverage was 90%,
  queue 93%, worker 80%, SDK 89%, platform routes 91% and backup 85%.
- `uv run --locked ruff check sonaris backend benchmark tests scripts fixtures`,
  `uv run --locked ruff format --check sonaris backend benchmark tests scripts fixtures`
  and `uv run --locked mypy` passed across 68 files.
- `uv run --locked python scripts/contract.py --check` verified 27 paths.
  `npm --prefix contracts ci --offline --ignore-scripts --no-audit --no-fund`,
  `npm --prefix contracts run generate` and `npm --prefix contracts run check`
  verified generated types and strict compilation with openapi-typescript 7.13.0.
- `uv run --locked python scripts/smoke.py` returned 200 for health and
  readiness. The same Python command ran scripts/spatial_smoke.py,
  scripts/reconstruction_smoke.py and scripts/physics_smoke.py. Spatial
  smoke found 3,120 edges, reconstruction peak memory was 159,035,392 bytes
  and maximum analytical error was 7.532e−13 dB.
- `.venv-ml/Scripts/sonaris.exe worker --once` recovered the expired job.
  `.venv-ml/Scripts/python.exe scripts/audio_smoke.py data/tone.wav`
  passed with installed YAMNet and a restarted loopback server.
- `uv run --locked sonaris benchmark --config fixtures/benchmark-fast.json --seed 41 --output data/phase6-fast`
  produced 40 synthetic trajectories and 160 rows in 1.562 s.
- `uv build --no-build-isolation` built sdist and wheel. In .venv-check6
  with `uv sync --locked --offline --no-dev --no-install-project` and
  `uv pip install --offline --python .venv-check6/Scripts/python.exe --no-deps dist/sonaris-0.1.0-py3-none-any.whl`,
  the installed CLI init, demo --seed 41, worker --once, backup --directory,
  restore --directory and doctor passed outside the project import root.
  The restored workspace was ready. The README SDK example returned SIMULATED
  and the packaged API produced 27 paths.

### Limits and stop

Single-user loopback only. No public deployment, authentication or secure
erasure guarantee. Raw processing files can persist through interruption
until recovery. Backups include retained files. Cancellation and the
30-minute deadline prevent publication but cannot preempt native calls.
Model availability is a worker startup preflight. TensorFlow emitted an
interpreter deprecation warning. No real-world accuracy claim. Linux and
hosted CI remain unverified. Phase 6 is complete locally. Phase 7 requires
a separate request and has not started.

## Phase 5 · PASS locally · 2026-12-21

Code checkpoint `7b32e3f12f5368f4c5513f12849577f3af09f44b`.
Windows x64, Intel Core i5-1235U, Python 3.12.12, uv 0.9.2. Unchanged
uv.lock SHA-256 `089741A1D9C0DF50015CFB06A76C9D51EFF3B902D9A5F72F83D4D0550F56727E`.
Phase 2 geometry and the Phase 4 research MVP were present at kickoff.

### Scope and checks

Added sonaris/physics and sonaris/simulation, checked SQLite snapshots and
results in migration 0006, scenario API and completed job responses,
simulate CLI, analytical fixture, smoke benchmark, regression tests, README
and [scenario guide](SCENARIOS.md). Version point-v1 uses explicit
metre coordinates, SPL reference, weighting, band and UTC schedules.
Scenarios preserve source IDs and baseline geometry, with immutable edits
to energy, schedules and screens. No recording or classifier input is used.

Final commands below exited 0. Windows sandbox launch error 3 required
approved host execution. Initial lint and type checks exited 1. Fixed
import ordering, dictionary style, a CLI run-name collision and an
untyped fixture return. Switched the API test to async HTTPX transport
after a deprecation warning.

- `uv sync --locked`, `uv run --locked sonaris init` and
  `uv run --locked sonaris doctor` passed with revision 0006 after 0005.
  `uv run --locked python scripts/smoke.py` returned 200 for health and readiness.
- `uv run --locked sonaris simulate --scenario fixtures/scenario.json --seed 41`
  produced SIMULATED output with input SHA-256
  `09ec93d2d6ece98384e7f0269a6f252282e5d909d1eb1210db9a6ed1307f8836`.
  At 1, 2 and 4 m the changes were −3.01030, −3.01030 and −8.01030 dB.
  The fourth receiver had no coordinates and returned unsupported with null delta.
- `uv run --locked python scripts/physics_smoke.py` checked nine values
  against closed-form constants. Maximum absolute error was 7.532e−13 dB.
  Across 20 warm CPU comparisons of 1,600 receivers, two sources and one
  intervention wall, final p50 was 43.05 ms and p95 was 78.97 ms with
  38,084,608 bytes peak process working set. An earlier run measured
  81.34 ms and 131.12 ms respectively. Timing excludes I/O.
- `uv run --locked pytest -q tests/test_simulation.py --tb=short` passed 19
  tests in 5.01 s. Covered distance doubling (−6.02060 dB), equal independent
  levels (+3.01030 dB), clamping, air loss, wall and building intersections,
  incompatible units and invalid ranges, factors and schedules, explicit
  silence, zero-change identity, monotonic energy reduction, bounds,
  deterministic replay, API restart and checksum rejection.
- `uv run --locked pytest -q --cov=sonaris --cov=backend --cov=benchmark --cov-branch --tb=short`
  passed 117 tests in 28.38 s with zero skips. Combined coverage was 91%,
  physics 100%, simulation 97%, scenario storage 94% and routes 93%.
- `uv run --locked ruff check sonaris backend benchmark tests scripts fixtures`,
  `uv run --locked ruff format --check sonaris backend benchmark tests scripts fixtures`
  and `uv run --locked mypy` passed across 58 files.
- `uv build --no-build-isolation` built the sdist and wheel. With
  UV_PROJECT_ENVIRONMENT=.venv-check5, ran
  `uv sync --locked --offline --no-dev --no-install-project -q` and
  `uv pip install --offline --python .venv-check5/Scripts/python.exe --no-deps dist/sonaris-0.1.0-py3-none-any.whl`.
  From outside the source import root, installed CLI init and simulate
  passed with a fresh database, matching fingerprint and demo deltas.

### Limits and stop

These are analytical and synthetic checks only. No regulatory accuracy,
causal effect or real material loss is established. The optional road
approximation is deferred. Geometry supports finite walls and axis-aligned
building boxes on flat ground. No reflections, diffraction, rerouting or
sensitivity sweep. Bounded runs complete synchronously. Hosted CI and
Linux were not exercised. Phase 5 gates passed. Phase 6 requires this
checkpoint and a separate user request. No Phase 6 work started.

## Phase 4 · PASS locally · 2026-12-20

Code checkpoint `958104e6cd7a9593c58f36f39f886e516f96a4ac` includes previously
uncommitted Phases 0–3. Tested uv.lock SHA-256
`089741A1D9C0DF50015CFB06A76C9D51EFF3B902D9A5F72F83D4D0550F56727E`.
Windows x64, Intel Core i5-1235U, CPython 3.12.12, uv 0.9.2, NumPy 2.5.5,
SciPy 1.18.1, scikit-learn 1.10.0, PyArrow 26.0.1, threadpoolctl 3.8.0.
One numerical thread. The benchmark runs without UI or model weights.

### Delivered and verified

Added SONARIS-SYNTH-v1, sequential GP experiments, five seeded policies,
candidate validation, sampling persistence and migration 0005, CLI commands,
fixtures, exports, CI checks and [research instructions](SAMPLING.md).
Policies share starting observations and spatial holdouts per layout.
Tests guard observation access until selection, perturb hidden targets,
check seed variation, reject invalid or ineligible choices and verify
null errors at zero prediction coverage. Truth isolation is logical within
the evaluator. Local filesystem access remains outside that boundary.

Commands below exited 0. Windows sandbox error 3 required approved host
commands. An approval credit interruption delayed the ledger update.

- `uv run --locked sonaris init` upgraded 0004 to 0005. Fresh initialization
  also passed. SQLite foreign key check found no violations.
- `uv run --locked sonaris sample --reconstruction 849b32bd-e221-4138-b61b-567133cf7136 --policy diversity --budget 5 --seed 41 --candidates fixtures/candidates.json`
  twice selected the same three distinct fixture cells costing 2, 1 and 2.
- `uv run --locked sonaris benchmark --config fixtures/benchmark-fast.json --seed 41 --output data/phase4-fast`
  repeated in data/phase4-ci, 2 layouts, 40 trajectories, 160 rows,
  8.134 and 7.118 seconds.
- `uv run --locked sonaris benchmark --config fixtures/benchmark.json --seed 41 --output data/phase4-full`
  repeated in data/phase4-verified, 10 independent 10×10 layouts, 2 classes,
  2 hours, 5 policies, 200 trajectories, 1,800 rows, 26.592 and 34.581 seconds.
  Verified experiment `c37ae5d7-e659-462e-99f6-c112b2ed4633` has split SHA-256
  `b19352bec0734bfbb4876779e30b0d54ec6aea534b68aea112b23750a9ccf607`.
- Python artifact audit verified 12 fast and 36 full checksums, JSON/Parquet
  equality, CSV counts, SVG parsing and 240 trajectories for shared starts,
  budget, uniqueness and holdout exclusion. Replays matched truth, splits,
  selections, curves and summaries byte for byte. Run IDs and timing vary.
  Plot scaling changed between runs. Same-version export tests include SVG.
- `uv run --locked pytest -q tests/test_sampling.py tests/test_inference.py -k "sampling or reveal" --tb=short`
  passed 13 tests with 19 deselected. Corrected test spy typing after an
  initial mypy failure. `uv run --locked mypy` passed on rerun.
- `uv run --locked pytest -q --cov=sonaris --cov=backend --cov=benchmark --cov-branch --tb=short`
  passed all 98 tests in 68.30 seconds with 90% combined coverage.
- `uv run --locked ruff check sonaris backend benchmark tests scripts fixtures`
  and `uv run --locked ruff format --check sonaris backend benchmark tests scripts fixtures` passed.
- `uv run --locked python scripts/smoke.py` returned 200 for health and readiness.
  `uv build --no-build-isolation` built sdist and wheel. Fresh offline
  `uv sync --locked --no-dev --extra geospatial --no-install-project --offline`
  and `uv pip install --offline --python .venv-check4/Scripts/python.exe --no-deps dist/sonaris-0.1.0-py3-none-any.whl`
  passed. Installed CLI init and fast benchmark passed outside the import
  root. The benchmark took 12.473 seconds and yielded identical curves.json.

### Synthetic-only results

See [summary](../research/phase4/summary.json), [plot](../research/phase4/curves.svg)
and [manifest](../research/phase4/manifest.json). Full local exports live in
data/phase4-verified. Mean starting MAE was 0.17971. All policies spent
8 additional units and predicted 100% of final test cells without abstaining.
Interval columns report empirical coverage and mean width for nominal 95% GP
intervals. Area averages MAE across budgets 0–7. Lower area is better.

| Policy | MAE | RMSE | Interval coverage | Width | Mean purchases | Area |
|---|---:|---:|---:|---:|---:|---:|
| Random | .16326 | .18509 | .94125 | .67639 | 5.05 | .17218 |
| Coverage | .14409 | .16404 | .94375 | .60357 | 4.85 | .15858 |
| Uncertainty | .13870 | .15771 | .94750 | .58496 | 4.70 | .15864 |
| Cost | .14480 | .16496 | .92125 | .57059 | 8.00 | .15458 |
| Diversity | .13749 | .15670 | .94875 | .59600 | 4.70 | .15691 |

Diversity had the lowest final MAE. Layout uncertainty intervals overlap.
Cost had the lowest area overall but worse traffic MAE than random
(.15841 vs .15585), and its overall MAE rose from .14002 at six units
to .14480 at eight. These runs establish neither general superiority nor
real calibration. No authorized independent grouped real dataset was
available. Real evaluation still needs verified model assets, site/time
groups and a separate holdout. Hosted CI and Linux remain unverified.
Stopped at Phase 4. Phase 5 requires a separate request.

## Phase 3 · PASS · 2026-12-20

All Phase 3 gates passed locally. No Git commit exists. Tested uv.lock
SHA-256 `1FF5FAF6B7AF4DFB6C345014AD5232FFE212D2BB3ECC3E54B7BC99E71828817C`.
Windows x64, Intel Core i5-1235U, CPython 3.12.12, uv 0.9.2, NumPy 2.5.5,
SciPy 1.18.1, scikit-learn 1.10.0, psutil 7.2.2. CPU only.

### Delivered

Added sonaris/inference contracts, estimators, spatial evaluation and
masked NPZ fields. Added sonaris/storage/reconstruction.py, revision 0004,
backend/app/reconstruction.py, CLI reconstruct, optional UTC recording
start, source snapshots and dependent run removal on recording deletion.
Updated graph imports, development dependencies, lock, CI, tests, example
configuration, two demo scripts, README, audio and [reconstruction guide](RECONSTRUCTION.md).
The target is a per-recording raw class-score proxy. Separate observed
evidence, estimates, uncertainty kinds and abstention reasons survive reload.

### Verification

All commands below exited 0 after fixes.

| Command | Evidence |
| --- | --- |
| `uv run --locked sonaris init` | Workspace upgraded from revision 0003 to 0004. Fresh and repeated init passed in tests |
| `uv run --locked pytest -q tests/test_inference.py -k exact_and_ties --tb=short` | 1 passed, 18 deselected |
| `uv run --locked pytest -q tests/test_inference.py --tb=short` | 19 passed, including weighted graph solutions, solver failure, empty components, GP cap, holdout isolation, bin boundaries and artifact cleanup |
| `uv run --locked pytest -q --cov=sonaris --cov=backend --cov-branch --tb=short` | 85 passed, 0 skipped, 76.68 s, 90% combined coverage |
| `uv run --locked ruff check sonaris backend tests scripts fixtures` and `uv run --locked ruff format --check sonaris backend tests scripts fixtures` | Both clean |
| `uv run --locked mypy` | Strict checks passed for 42 files |
| `uv run --locked python scripts/smoke.py` | Health and readiness 200 at revision 0004 |
| `uv run --locked python scripts/reconstruction_smoke.py` | 1,600-cell comparison, measurements below |
| `uv run --locked sonaris reconstruct --environment 59b0dc79-6e4a-5b08-a7eb-73d76facd849 --config fixtures/reconstruction.json --seed 31` | Run ec9abd2f-78c1-41d1-aefa-b5ed4d5cead0, one located recording, 122 supported and 1,478 abstaining cells |
| `uv run --locked python scripts/reconstruction_api.py` | HTTP 201, run 849b32bd-e221-4138-b61b-567133cf7136. Reloaded all 1,600 predictions and SD values after restart, verified 56,564-byte artifact and SHA-256 |
| `uv build --no-build-isolation` | Source archive and wheel built. Python zipfile inspection confirmed estimators, migration and route module. SQLite foreign_key_check returned no rows |

Initial mypy exit 1 for NPZ keyword typing was resolved by explicitly
disabling pickle on write. The first inference suite exited 1 with 18
passes and a single-neighbour IDW rounding failure. Returning the sole
score directly fixed the error without relaxing equality. The default
sandbox shell failed to start with Windows error 3. Commands ran in
the approved host shell.

### Measured synthetic spatial holdout

[Full measurement JSON](phase3-measurements.json) records seed 31, split
digest, timings, coverage and errors. Same 64 training cells, 320 held-out
eastern cells, fixed hyperparameters and no tuning for all five methods.
All methods supported all 320 test cells. Errors are in unitless score units.

| Method | MAE | RMSE |
| --- | ---: | ---: |
| Nearest neighbour | 0.196249 | 0.213653 |
| IDW | 0.203272 | 0.227161 |
| Context gradient boosting | 0.174009 | 0.199976 |
| Graph Laplacian | 0.184449 | 0.216363 |
| Gaussian process | 0.066200 | 0.088083 |

All methods together took 2.902 s, or 10.931 s including grid compilation
after imports. Peak process working set was 156,471,296 bytes, measured
with Windows peak_wset. Both targets (60 s, 2 GB) passed. The full suite
ran concurrently during this measurement. A separate earlier smoke run
took 1.276 s including grid compilation and peaked at 159,301,632 bytes.
Errors and split digest matched. The analytic three-cell graph solved
to [0.25, 0.50, 0.75] with relative residual below 1e-12.

Nominal 95% GP intervals covered 320/320 synthetic targets with mean
width 0.691759. This is wide coverage on one layout, insufficient to
claim calibration. No Brier or ECE was computed for raw scores.

### Limits and handoff

No open Phase 3 blockers. There is only one located local input, a generated
tone without capture time. The persisted demo explicitly uses ingestion
time, synthetic origin, a 300 m cutoff and the existing YAMNet score.
No independent field-data holdout was available. No claim of real-world
accuracy, physical level or source location. Hosted CI and Linux remain
unverified. GP fits reject more than 256 training cells per component.
Phase 4 requires a separate instruction and the verified reconstruction
contracts. No active sampling or Phase 4 implementation was started.

## Phase 2 · PASS · 2026-12-20

All six Phase 2 gates passed locally on Windows x64. No commit exists.
Tested uv.lock SHA-256
`DF2F4413D5B3F493C2816FC592DFAFC186838521A939A0F4D92939334AECBDC0`.
Python 3.12.12, uv 0.9.2, Shapely 2.2.0, PyProj 3.8.0, GeoPandas 1.2.1
in the geospatial extra, SciPy 1.18.1 and NumPy 2.5.5.

### Delivery

Added sonaris/geospatial, sonaris/graph, storage/spatial.py, revision 0003
and backend/app/spatial.py. Shared atomic artifact writes and transactions
now live in sonaris/storage. Updated CLI, audio integration, configuration,
dependencies, CI, fixtures, scripts, tests, README and [spatial guide](SPATIAL.md).
The new migration preserves unlocated recordings. Imports require source,
license and attribution. The original synthetic GeoJSON is included in fixtures.
No live map services or external data were used.

### Commands and evidence

The following final checks each exited 0. The default development group
includes projection dependencies. The real audio integration ran in .venv-ml.

| Command | Result |
| --- | --- |
| `uv sync --locked --extra geospatial`, `uv lock -q` | Geospatial installation and lock refresh succeeded |
| `uv run --locked python fixtures/neighbourhood.py` | Original synthetic input generated once, SHA-256 dfb2ab470d44eae2c15ce325925c7da6ae016974f9ee84aff6f6a00d0b2c6097 |
| `uv run --locked sonaris init` | Upgraded local revision 0002 to 0003. Tests also exercised new databases and repeat init |
| `uv run --locked sonaris import-env --input fixtures/neighbourhood.geojson --name Synthetic --attribution SONARIS --cell-size-m 25` | Stable environment 59b0dc79-6e4a-5b08-a7eb-73d76facd849, graph 104e93e3-a076-5346-979f-50e07427a558 |
| `uv run --locked python scripts/spatial_smoke.py` | Repeat POST 201 in 1.118 s, restarted service, read all pages, exported 1,005,599 bytes with HTTP 200 |
| `uv run --locked --extra ml --extra geospatial sonaris analyze --input data/tone.wav --synthetic-input --environment 59b0dc79-6e4a-5b08-a7eb-73d76facd849 --longitude 3.0001 --latitude 9.0467` | Real YAMNet classified synthetic audio. Cell ac6b5f93-7abe-5a0e-84be-541cd9f506a6 assigned, four prior recordings remained unlocated, SQLite foreign_key_check returned no rows |
| `uv run --locked pytest -q tests/test_spatial.py --tb=short` | 24 passed, including deterministic Hypothesis cases, boundary ties, holes, disconnected parts, invalid inputs, retention isolation and reload |
| `uv run --locked pytest -q --cov=sonaris --cov=backend --cov-branch --tb=short` | 66 passed in 16.52 s, no skips, 89% combined coverage |
| `uv run --locked ruff check sonaris backend tests scripts fixtures`, `uv run --locked ruff format --check sonaris backend tests scripts fixtures`, `uv run --locked mypy` | Clean lint, formatting and strict typing across 32 files |
| `uv run --locked python scripts/smoke.py` | Health and readiness returned 200, revision 0003 |
| `uv build --no-build-isolation` | Source archive and wheel built. Python zipfile inspection confirmed migration and spatial modules |

The synthetic square in EPSG:32631 yielded 999,999.9999998836 m²,
1,600 clipped 25 m cells and 3,120 unique positive undirected edges.
One component, no isolates, 6,240 symmetric adjacency entries and 7,840
Laplacian entries. Maximum absolute row sum below 1e-12. The 25 m spacing
and 112.5 m road-distance checks passed within 1e-6 m. A separate fixture
retained three isolated components. A final Python equality check of
spatial.load against compile_grid passed for the entire fixture including
all contexts and weights. Saved the verified export to data/phase2-grid.geojson.

Initial spatial run exited 1 with 21 passes and a repeatability failure.
Normalized numeric defaults to make implicit and explicit options identical.
Initial type checks exited 1 for missing stubs and projection signatures.
Installed types-shapely, used a typed XY array transformation and made
polygon serialization explicitly two-dimensional. Resolved the initial
lint finding and reran focused and full checks. The sandbox shell failed
to start with Windows error 3. Checks ran through the approved host shell.

### Limits and handoff

No open Phase 2 blockers. The importer is limited to the documented local
GeoJSON profile, one UTM band and hemisphere, and 10 km per axis.
OSM import is optional and remains unimplemented. No hosted CI or Linux
run was performed. The graph encodes neighbourhood similarity only.
Phase 3 would require this persisted grid and graph, appropriately supported
observations and a separate instruction. No reconstruction was started.

## Phase 1 · PASS · 2026-12-20

All Phase 1 acceptance checks passed locally on Windows x64. No Git commit
exists. Tested uv.lock SHA-256
`1B1B70BCEFCE93E3C12E68EA670EC3E8F9A814AB1D735124EA2CA1013B4D1525`.
Phase 0 versions still apply, with NumPy 2.5.5, SciPy 1.18.1,
SoundFile 0.14.0, scikit-learn 1.10.0, python-multipart 0.0.37
and optional TensorFlow 2.22.0 CPU.

### Delivered

Added sonaris/acoustic for bounded WAV/FLAC decode, digital features,
model contract, verified TFLite YAMNet, taxonomy v1, temporal grouping
and group-aware evaluation. Added sonaris/storage/audio.py and Alembic
0002 for transactional writes, lookup, opt-in raw artifacts and deletion.
Extended CLI, settings and backend with bounded synchronous upload and
analysis. Updated dependencies, lock, exclusions, CI, generator, tests,
README, [audio guide](AUDIO.md) and [asset manifest](ASSETS.md).
The local development workspace was upgraded from 0001 to 0002.

### Verification

Each grouped command below exited 0 unless explicitly marked.
Use the exact model installation command in the [audio guide](AUDIO.md).
ML checks used UV_PROJECT_ENVIRONMENT=.venv-ml and the locked ml extra.

| Command | Observed outcome |
| --- | --- |
| `uv sync --locked --extra ml`, `uv run --locked --extra ml sonaris init` | Ready at revision 0002 |
| `uv run --locked --extra ml sonaris model install` with pinned arguments | Published hash matched, model UUID recorded in manifest |
| `uv run --locked --extra ml python fixtures/generate.py data/tone.wav` | 22,050 samples, one channel, 1,000 ms |
| `uv run --locked --extra ml sonaris analyze --input data/tone.wav --synthetic-input` | Real inference, recording 94eaa084-1293-4002-ae01-b03c8b8d18bb, original RMS 0.158114 FS |
| `uv run --locked --extra ml python scripts/audio_smoke.py data/tone.wav` | Upload 201, analysis 200, fresh service reload 200 with exact equality, recording 92fb77c1-e906-4a27-b7e8-52abaf88c9ec |
| `.venv\\Scripts\\sonaris.exe analyze --input data/tone.wav` in an unprovisioned root | Expected exit 1, MODEL_UNAVAILABLE. API equivalent returned 503 |
| `uv run --locked pytest -q -k test_upload --tb=short` | 1 passed, 41 deselected |
| `uv run --locked pytest -q --cov=sonaris --cov=backend --cov-branch --tb=short` | 42 passed in 18.20 s, 0 skipped, 88% combined coverage |
| `uv run --locked ruff check sonaris backend tests scripts fixtures` and `uv run --locked ruff format --check sonaris backend tests scripts fixtures` | Both clean |
| `uv run --locked mypy` | Strict checks passed for 21 files |
| `uv run --locked python scripts/smoke.py` | Health and readiness 200 |
| `uv build --no-build-isolation` | Source archive and wheel built. Wheel inspection passed for taxonomy, revision 0002 and excluded media, weights and database |

Real YAMNet emitted 521 raw scores for each of [0,975) and [480,1000)
ms. Both retained seven independent family scores. The final demo marks
input_origin synthetic and retained no raw artifact. Earlier development
probes of the same generated file used unspecified input origin.

The separate test_evaluate synthetic benchmark used three held-out generated
signals and two positive examples per supported tag. FixtureModel decoded
440 Hz as music and 880 Hz as horns_alerts by construction. Each tag had
F1 1.0 and AP 1.0, macro-F1 1.0 and mAP 1.0 at threshold 0.5. Five unsupported
classes returned null. This checks metric plumbing only. No YAMNet accuracy,
temporal validation or real UrbanSound8K benchmark is claimed.

Initial live upload failed with HTTP 500 and mypy exit 1 because FormData
required explicit close. Replaced context-manager usage with finally cleanup.
Initial audio tests had 18 passes and one failure (exit 1) due to SQLite JSON
rounding. Reading REAL columns directly fixed the regression. Fixed lint
findings and reran all checks. Host shell used after sandbox startup error 3.

### Limits and handoff

No Phase 1 blockers. The pinned interpreter emitted a deprecation warning.
This model exposes no embeddings to cache. One pending upload per process,
120-second in-memory expiry, no durable queue. Real dataset rights and
accuracy remain unverified. Hosted CI and Linux were not run. No weights
or recordings are included in the wheel. Phase 2 requires a separate
instruction and the verified recording and observation contracts. Stopped
before spatial implementation.

## Phase 0 · PASS · 2026-12-20

All six foundation gates passed locally on Windows x64. Started from an empty
folder without Git history or AGENTS.md. Initialized main locally. No commit
hash yet. SHA-256 of uv.lock as tested is
`32EF8C7E95655590CC3C4230F783204E67EFD9B3226ADAFC0207BAB02A865020`.

Both v1.0 specifications were read from the supplied Downloads paths.
[ADR-001](ADR-001.md) records the runtime choices and frozen CLI signatures.
No incompatible changes.

### Delivery

- Python package and backend, configuration, UUID artifact paths, evidence
  enums, job schema, JSON errors, loopback health and readiness.
- Alembic workspace migration, SQLite WAL, init and doctor. Tests verify that
  a second init preserves the UUID and timestamp, a future revision fails
  readiness and an absent database stays absent during probes.
- Locked core/dev and optional extras, CI for Windows and Linux, smoke script,
  contract fixture, research, benchmark and frontend directories, README,
  AGENTS.md, environment example, Git exclusions and proposed license.

### Evidence

Windows x64, Git 2.51.0.windows.1, uv 0.9.2, CPython 3.12.12, SQLite 3.50.4,
SQLAlchemy 2.1.10, Alembic 1.20.1, Pydantic 2.14.4, FastAPI 0.168.3,
Uvicorn 0.58.0, pytest 9.2.0, Ruff 0.17.8, mypy 2.5.0.
Detected Node 22.20.0 and npm 11.21.3.

| Command | Exit | Observed result |
| --- | --- | --- |
| `uv lock` and `uv sync --locked` | 0 each | 74 packages resolved, fresh .venv installed 41 including SONARIS |
| `uv run --locked sonaris init` and `uv run --locked sonaris doctor` | 0 each | ready, revision 0001, repeated successfully |
| `uv run --locked ruff check sonaris backend tests scripts` | 0 | clean |
| `uv run --locked ruff format --check sonaris backend tests scripts` | 0 | 11 formatted files |
| `uv run --locked pytest -q -k invalid_root` | 0 | 9 passed, 14 deselected |
| `uv run --locked pytest -q --cov=sonaris --cov=backend --cov-branch --tb=short` | 0 | 23 passed in 5.66 s, no skips, 98% combined coverage, 23/24 branches covered |
| `uv run --locked mypy` | 0 | strict, 11 files clean |
| `uv run --locked python scripts/smoke.py` | 0 | live HTTP 200 for healthz and readyz, revision 0001 |
| `uv build --no-build-isolation` | 0 | 0.1.0 sdist and wheel |

First full run had lint and mypy exits 1 and pytest exit 1 (22 passed,
one failed). The OS rejected an embedded NUL before validation. Tested
invalid values directly, typed the mixed test cases, fixed lint findings
and switched to HTTPX ASGI transport to remove a test client deprecation.
The table records the subsequent successful runs. The sandbox shell failed
to launch with Windows error 3, so verification used the approved host shell.

Additional clean wheel check in PowerShell, each command exited 0.
The isolated interpreter loaded the packaged migrations and returned both
HTTP 200 responses outside the source directory.

```powershell
$env:UV_PROJECT_ENVIRONMENT='.venv-wheel'
uv sync --locked --no-dev --no-install-project
uv pip install --python .venv-wheel\Scripts\python.exe --no-deps dist\sonaris-0.1.0-py3-none-any.whl
$env:SONARIS_DATA_ROOT="$PWD\data\wheel"
Push-Location .venv-wheel
.\Scripts\sonaris.exe init
.\Scripts\python.exe -I ..\scripts\smoke.py
Pop-Location
```

Separate compatibility check in a fresh PowerShell session, both exits 0.
TensorFlow 2.22.0 returned 3 on CPU.

```powershell
$env:UV_PROJECT_ENVIRONMENT='.venv-ml'
uv sync --locked --no-dev --extra ml --no-install-project -q
.\.venv-ml\Scripts\python.exe -c "import tensorflow as tf; print(tf.__version__, tf.reduce_sum([1,2]).numpy())"
```

### Boundaries and handoff

No open Phase 0 blockers. Hosted CI and Linux execution remain unverified.
The geospatial extra was resolved only. No model weights, datasets, audio
processing, worker or UI were installed as features. Readiness covers only
this phase. Apache-2.0 awaits owner choice. No third-party distribution
rights are assumed.

Phase 1 requires explicit instruction after this checkpoint. Use authorized
audio or original fixtures and verify model weights, taxonomy, hash and
license before claiming real inference. Missing weights block that later
real-ML gate. Phase 1 has not started.
