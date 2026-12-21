# Local release review · Phase 9

Scope is private workstation use. The pinned source version is 0.1.0.
[Release notes and demo](RELEASE.md) · [Test ledger](IMPLEMENTATION_STATUS.md)
· [Research report](../research/REPORT.md) · [Package inventory](../research/release/dependencies.json)

## Architecture, API and SDK

The wheel exposes the independent SDK and CLI, versioned API and worker.
The Studio extra adds Shapely and pyproj. Node is a build tool. A local
launcher initializes the Alembic database, acquires one worker lease,
starts a worker thread and serves the built React assets after the API
routes on one origin. The worker polls durable SQLite jobs, refreshes its
lease and fences results by attempt. SQLite WAL stores metadata, jobs
and results. Large artifacts use UUIDs under the dedicated workspace.
The standalone worker command remains available for development. Do not
start a second worker for the launcher. Restart the service if a worker
loses its lease. Shutdown waits for work in progress. Avoid force-closing.

With the app running, inspect [the API contract](../contracts/openapi.json)
or run

```sh
curl http://127.0.0.1:8000/api/v1/readyz
curl http://127.0.0.1:8000/api/v1/world -o world-response.json
```

For scene import use only the response's asset member. The typed local
equivalent for a separate offline SDK workspace is

```python
from pathlib import Path
from sonaris.config import Settings
from sonaris.sdk import Local

study = Local(Settings(root=Path("data/sdk-example")))
study.init()
comparison = study.demo(41)
print(comparison.provenance, comparison.input_fingerprint)
```

See [platform operations](PLATFORM.md) for job status, cancellation,
idempotency, SDK errors and backup. [Studio](STUDIO.md), [reconstruction](RECONSTRUCTION.md),
[sampling](SAMPLING.md), [simulation](SCENARIOS.md) and [scene exchange](WORLD.md)
describe what results mean. The source checkout includes the CI workflow.
Local checks do not establish a hosted CI result.

## Security, operations and privacy

| Check | Evidence or restriction |
|---|---|
| Local trust | The launcher defaults to IPv4 loopback. Host, Origin, fetch metadata and browser mutation headers are checked before static or API routing. Compose publishes only 127.0.0.1 and runs without Linux capabilities as UID 10001. Keep the container network isolated. No authentication or TLS. |
| Input and paths | Bounded uploads and decoder checks, canonical artifact UUIDs, linked path rejection, static traversal test, no remote GLB loader. Use an owner-controlled installation and dedicated data root. |
| Logging | Access logs off. Middleware records request ID, status and elapsed time. Job logs use IDs and duration. Validation/internal errors return generic messages. Keep console logs private, particularly third-party runtime warnings. No body, coordinates or filenames in application request events. |
| Retention | Raw audio defaults off. Upload bytes may reside temporarily in process memory and on disk during queued analysis. Failure, cancellation, lease recovery and deletion tests exercise cleanup. Explicit retention is opt-in. No speech transcription or identity processing. |
| Deletion and recovery | Platform tests check restored retained bytes, observations, modified snapshot rejection, deletion and lease recovery. A separate stopped CLI backup was restored into a fresh directory and diagnosed. Backups may contain audio. Deletion does not erase old snapshots, exports, SQLite slack pages or originals. Protect all copies. |
| Reproducibility | uv.lock, both npm locks, hash-checked application requirements and SHA256.json. Private kit smoke uses an isolated interpreter from the extracted directory. The kit is unsigned. Never use an untrusted manifest as proof of origin. |
| Dependencies | Registry audit identified issues including MapLibre and Vite. Updated to MapLibre 5.24.2, Vite 7.3.8, typescript-eslint 8.76.0 and esbuild 0.28.2. Audits cover npm lockfiles and application Python requirements at check time. Optional ML, base OS and bundled native code need separate continuing review. ESLint 9 and the TensorFlow Lite interpreter emitted maintenance warnings. |
| Assets | [Model and dataset inventory](ASSETS.md), [audio method](AUDIO.md) and kit NOTICES.txt. No model weights, personal study, licensed third-party scene, training corpus or recordings in the kit. The metadata inventory includes development tools and optional pins. License headers and collected notice files are an inventory, not legal clearance. |
| Support | Report security problems privately to the owner with a synthetic reproducer. No sensitive exports, secrets or personal paths. |

## Open items before broader use

- Owner must select the project license and approve redistribution after
  dependency, asset and notice review. No publication, signing or external
  deployment was performed. Do not expose the service over a network.
- Only the synthetic generator and generated signals were evaluated. No
  claims of novelty, classifier accuracy, real intervention effects,
  calibrated SPL or regulatory compliance. No labeled real-world holdout.
- CIVICSCENE support covers the verified subset only. Full scene conversion,
  line-source propagation, diffraction, calibrated listening and field
  validation remain outside this release.
- No physical clean-hardware test, other browser engine verification or
  cross-platform performance guarantee. The Python environments are fresh
  local installs. Compose uses a clean Linux image and a persistent volume.
  No enterprise migration, authenticated backup or secure disk erasure.
- Kernel and model uncertainty depend on assumptions. Analyze actual rights
  and grouped splits before adding external recordings. Keep the held-out
  seed set out of future tuning.
