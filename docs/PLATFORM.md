# Local application platform · API v1 · schema 0007

## Start and inspect

Use the [README launch commands](../README.md) with one API process and
one worker using the same SONARIS_DATA_ROOT. Run init before either.
Store this private workspace on a local disk. Start with an empty root
for a separate demo. Run `uv run --locked sonaris status` for current
worker and model availability and queue counts. A worker refreshes model
availability at startup. Restart it after installing weights.

The base install can run point scenarios. Install the geospatial extra
for environment and benchmark workloads and the ml extra for YAMNet.
Use identical extras on uv commands to preserve the same environment.
For example, after [verifying local weights](AUDIO.md), use

```sh
uv sync --locked --extra geospatial --extra ml
uv run --locked --extra geospatial --extra ml sonaris worker
```

In a separate terminal with the same workspace, run

```sh
uv run --locked --extra geospatial --extra ml uvicorn backend.app:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

These extras do not include trained weights. See [asset provenance](ASSETS.md).
Use only authorized inputs. Report security issues privately to the workspace
owner with a synthetic reproducer and version numbers. Exclude recordings,
personal coordinates and database files. Public distribution requires owner
license selection and separate third-party rights review.

## HTTP workflow

All paths use /api/v1. See [OpenAPI](../contracts/openapi.json) and
[generated types](../contracts/api.d.ts). GET /healthz checks the process.
GET /readyz checks SQLite, schema, WAL and disk space. Its services object
reports worker availability, model preflight and queue counts. A stopped
worker leaves synchronous data access available. New jobs need a live
worker. Model preflight checks installed weights and runtime presence.
An interpreter initialization failure can still fail an analysis job.

Use a distinct Idempotency-Key per mutation, 1–128 letters, digits or
characters from `._:-`. Reuse it for retries with the same inputs.
The workspace stores key bindings, so never use secrets as keys. Changed
inputs return 409. Submitted jobs also deduplicate active and successful
fingerprints without a key. Failed or cancelled work can be resubmitted
with a new key. Use fresh upload IDs for new audio analysis. Error bodies
carry code, message and request_id. Common responses include 404 for a
missing resource, 409 for conflicting state, 413 for a byte limit, 422
for invalid requests and 503 for unavailable services or full capacity.

| Operation | Follow-up |
|---|---|
| POST /environments with local GeoJSON and attributed query parameters | GET /environments/{id} and its /cells or /edges pages |
| POST /recordings with one multipart file named file | Use the returned recording_id within 120 seconds |
| POST /recordings/{id}/analyze with [options](AUDIO.md) | After success GET /recordings/{id}/observations and /spectrogram |
| GET /observations | Filter by environment_id, cell_id, class_id and UTC start inclusive, end exclusive. Pass next_cursor as cursor. Use limit 1–500 |
| POST /reconstructions with [request](RECONSTRUCTION.md) | GET /reconstructions/{result_id} with offset and limit |
| POST /sampling/recommend | Provide reconstruction_id, plan and pool from [sampling](SAMPLING.md). Returns a ranked batch |
| POST /scenarios with [scenario fixture](../fixtures/scenario.json) | POST /scenarios/{scenario_id}/run then GET /scenarios/{scenario_id}/compare |
| POST /experiments with seed and config from [fast fixture](../fixtures/benchmark-fast.json) | GET /experiments/{result_id}/results then GET /artifacts/{parquet_id} |
| DELETE /recordings/{id}?confirm=true | Cancels pending processing or removes stored recording dependencies |

Analysis, reconstruction, scenario run and experiment submission return
HTTP 202 with job_id. Poll GET /jobs/{job_id} starting around 250 ms,
backing off to 2 s. The state progresses from queued to running to
succeeded, failed or cancelled. Use result_id only on success. It points
to the recording, reconstruction, scenario or experiment respectively.
For terminal failures inspect error_code. POST /jobs/{job_id}/cancel
revokes pending publication. A completed result stays complete. The CLI
equivalents are `sonaris job --id UUID` and `sonaris cancel --id UUID`.
Progress values represent queue milestones. A cancelled operation may
finish its current numerical call before it releases the worker.

## Python SDK

The typed local SDK accesses the same workspace with no HTTP dependency.
This example runs without the worker.

```python
from sonaris.sdk import Local

client = Local()
client.init()
comparison = client.demo(41)
print(comparison.provenance, comparison.cells[0].delta_db)
```

Use client.submit_scenario(comparison.spec, key="demo-41") with a worker.
Read client.job(ticket.job_id) and client.compare(job.result_id) after
success. Other methods include environment, analyze, observations,
reconstruct, page, recommend, experiment, results, cancel and delete.
The SDK accepts Pydantic requests and UUIDs. Check ValidationError for bad
inputs and domain exceptions AudioError, SpatialError and InferenceError
for code and status. Direct engine CLI commands remain synchronous.

## Recovery and privacy

- SQLite BEGIN IMMEDIATE serializes queue claims. Capacity is eight active
  jobs and one running slot. The worker renews a 15-second lease every
  five seconds. After a crash wait for lease expiry and restart the worker.
  A stale job can be reclaimed for up to three attempts. The worker marks
  jobs older than 30 minutes failed at registration or heartbeat. This is
  a cooperative deadline and cannot interrupt a blocked native call.
- The publication transaction checks owner, attempt, lease and state.
  A stale attempt rolls back. The job and output rows commit together.
  Files use atomic replacement before references are committed. The
  worker cleans managed staging files and unpublished attempts. A
  benchmark checks cancellation between policy trials and keeps the
  checked Parquet payload with the SQLite result. Use the CLI benchmark
  for a full research directory including evaluator truth.
- Pending audio is memory-only before submission. Accepted jobs use a
  temporary local processing file for crash recovery. A stopped worker
  can leave this file until recovery, cancellation or confirmed deletion.
  Raw retention after analysis requires retain_raw=true. Explicit retention
  stores a private UUID file. The generic download route permits only
  checked geometry, reconstruction and experiment outputs. It never
  serves raw audio or model files.
- Derived features, spectra, observations and metadata persist until
  deletion. The spectrum has at most 512 Hann windows, 257 bins and a
  declared hop and sample rate. Magnitudes are relative, without SPL
  calibration. Historical recordings created before migration 0007 can
  lack a spectrum. The endpoint returns 404 in that case.
- Deletion invalidates dependent reconstructions, field artifacts, sampling
  rankings and associated result jobs. Shared model and environment
  metadata remain. Independent scenarios and synthetic experiments remain.
  This is logical deletion. Prior exports, backups and residual disk pages
  require separate handling.
- Trust only local users and processes. The service has no authentication,
  TLS or public deployment protections. Host must be localhost or 127.0.0.1.
  Browser mutations require same-origin requests and X-Sonaris-Request
  set to 1. No cross-origin access is enabled. Keep access logging off.
  Application log events use IDs, status and durations without body data.
  Do not point the workspace at shared, linked or untrusted directories.
  JSON requests are capped at 2 MB. Audio limits are in the audio guide.
  Uploaded names never determine filesystem paths. No remote asset fetching.

## Offline backup and restore

Drain the queue and stop the worker and API. For example, from PowerShell
with the default workspace, choose two new sibling directories under a
private local folder. Paths must be independent of the source tree.

```powershell
uv run --locked sonaris backup --directory D:\Private\SonarisSnapshot
$env:SONARIS_DATA_ROOT = 'D:\Private\SonarisRestored'
uv run --locked sonaris restore --directory D:\Private\SonarisSnapshot
uv run --locked sonaris doctor
```

Use a drive that exists and preserve the original root. Backup uses the
SQLite backup API, verifies integrity and foreign keys, copies referenced
UUID files and installed verified weights, and records SHA-256 checksums.
This includes explicitly retained audio. Protect snapshots like the live
workspace. Restore checks the inventory and hashes before promoting a new
directory. Checksums detect corruption and do not authenticate the creator.
Use only trusted snapshots. CLI exports and unsubmitted uploads are excluded.
No automatic reset, overwrite or destructive migration is provided.

## Contract maintenance

Regenerate after a route or schema change with
`uv run --locked python scripts/contract.py`, followed by
`npm --prefix contracts run generate` after installing the locked
contract tools. Run the README verification commands to detect drift.
Node is only needed for development contract checks.
