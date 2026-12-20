# Phase 3 · Spatial reconstruction

## Reproduce the checks

Use uv and Python 3.12 from the repository root. The first comparison
is self-contained and uses the local synthetic neighbourhood. It needs
neither weights nor a database.

```sh
uv sync --locked
uv run --locked python scripts/reconstruction_smoke.py
```

The following example uses the Phase 2 environment and the previously
classified, located synthetic tone in this workspace. Init upgrades SQLite
to revision 0004 in place. The last command starts and stops two loopback
server instances and checks all field and uncertainty pages against the NPZ.

```sh
uv run --locked sonaris init
uv run --locked sonaris reconstruct --environment 59b0dc79-6e4a-5b08-a7eb-73d76facd849 --config fixtures/reconstruction.json --seed 31
uv run --locked python scripts/reconstruction_api.py
```

For another workspace, [import an environment](SPATIAL.md) and
[analyze authorized audio](AUDIO.md) with --environment, --longitude,
--latitude and --observed-at (ISO 8601 with offset). Set both --extra ml
and --extra geospatial for located analysis. Copy the
[example configuration](../fixtures/reconstruction.json), change its model,
origin and UTC bin, and use your own environment UUID. The dated example
and restart check require the specific local inputs above. Reconstruction
only reads stored scores. It never loads a classifier or contacts a service.

## Target and sampling unit

score-field-v1 estimates the mean raw classifier score in [0,1] for one
class, model UUID, input origin, environment and half-open UTC time bin.
Scores carry RAW_SCORE throughout. There is no conversion to probabilities,
sound pressure, energy, source position or human judgement.

- The default clock is observed_at_utc. Set the recording's observed_at
  in the analysis API body or --observed-at on the CLI. Naive times are
  rejected. A recording belongs to the bin containing its start, including
  all its frames even if it crosses the end. Missing capture times are
  excluded. The example explicitly uses created_at to group synthetic
  imports by ingestion time. This is a different clock.
- Select either synthetic or unspecified input origin. The latter makes
  no claim about authenticity. A single stored model and preprocessing
  version is required. Unlocated recordings are excluded. A bin with
  no matching observations produces explicit abstentions. An unknown
  class or model raises an error. Narrow the bin above 10,000 recordings.
- Average overlapping frame scores within a recording, then take an
  equal-weight mean over recordings in each cell. The unit is a recording
  ID. Re-importing the same audio creates another unit. Avoid duplication
  and dependence between recordings when interpreting uncertainty.
- observed_score, observed_provenance and evidence_count preserve the
  local measurement aggregate and recording count. estimate is the
  model output. Smoothing can change a value at a measured cell, so its
  estimate is labeled INFERRED. Exact nearest and IDW observations retain
  the source provenance. support_count counts contributing training cells.
  nearest_m is distance to the nearest training centroid in the component.
  Unsupported entries carry a reason, null estimate and null uncertainty.

## Fixed-grid fit and prediction

`sonaris.inference.estimators.fit(bundle, training, params, seed)` accepts
a Phase 2 bundle, a sequence of unique cell-level Sample objects with score,
count and consistent provenance, Parameters and an unsigned 32-bit seed.
The returned fitted object exposes diagnostics and predict(ids=None).
It computes the fixed grid once. Requested IDs preserve caller order.
Holdout targets never enter fit. Each connected component is independent.
Unobserved components always abstain. Optional max_distance_m masks queries
whose nearest support is farther away. It does not truncate the training set.

| method | Fixed choices and configurable defaults |
| --- | --- |
| nearest | Closest training centroid in metres. Ties use ascending UUID. |
| idw | Up to neighbors=8 cells ordered by distance then UUID. Weights are recording count times inverse distance to power=2. Exact matches bypass division. A single neighbour returns its score directly. |
| context | Squared-error gradient boosting, 50 depth-2 trees, learning rate 0.05, recording weights and explicit seed. Constant targets use their constant. Inputs include projected XY, road distance, building and vegetation fractions, maximum known height, missing indicators, partial heights and up to 32 training land-use categories with unknown indicator. |
| graph | Solve (D + regularization × L) z = D y with regularization=1, recording counts on D, zero mass elsewhere and Phase 2 sparse L. No ridge. Sparse direct solve per evidenced component. Reject rank failure, nonfinite output, bounds violations beyond 1e-7 or residual norm divided by max(1, RHS norm) above 1e-8. |
| gp | Constant mean 0.5, RBF kernel with amplitude SD 0.25 and length_m=150. Observation noise variance is noise_sd²/count with noise_sd=0.05 plus 1e-10 diagonal jitter. Cholesky solve, 256-query batches. gp_cap defaults to 256 training cells per component and cannot exceed 256. Above the cap, narrow the bin or use graph. |

Finite predictions are clipped to [0,1] and clips counted. Only GP reports
uncertainty, the latent posterior standard deviation in raw-score units
before bounds adjustment. No measurement noise is added to this SD.
The model assumes spatial smoothness, independent noise and fixed
hyperparameters. Clipping does not calibrate it. Other methods use NONE
and null, including on observed cells.

## Blocked check

The deterministic check uses one synthetic 40 × 40 layout and seed 31.
The evaluator alone supplies synthetic values from a fixed sinusoidal
function of projected coordinates and vegetation. It selects 64 training
cells in the first 32 columns (column modulo 4 equals 1, row modulo 5
equals 2). All 320 eastern cells in columns 32–39 are held out together.
Remaining cells supply geometry and context only. All five methods share
that split and preset parameters. There is no tuning on held-out labels.

MAE and RMSE use supported held-out cells. Coverage and abstentions use
all holdout cells. GP interval coverage checks the held-out synthetic
values against the bounded estimate ± 1.96 posterior SD intersected with
[0,1]. Report mean width alongside coverage. A single synthetic block
cannot establish calibration or generalization. Probability calibration
scores are inapplicable. See [measured results](IMPLEMENTATION_STATUS.md).

## Storage and HTTP

SQLite stores the run manifest, source snapshot and recording dependencies.
The manifest includes the requested bin and settings, model, taxonomy,
geometry, grid and graph versions, input digest, diagnostics and artifact
SHA-256. Source records are ordered by recording UUID. Reconstruct after
moving a recording to update a field. Historical snapshots keep the original
cell. Deleting an input recording removes dependent runs and field files.
Keep these files private.

The NPZ has one column per Prediction field in grid order. Nullable
numeric columns have a companion _valid mask. Ignore stored values where
the mask is false. Optional missing strings use the empty string. Use
`sonaris.inference.field.unpack(data, offset, limit)` for validated rows.
The reader verifies the digest before decoding, with pickle disabled.

Use the [local API launch command](../README.md). Under /api/v1, POST
/reconstructions with environment_id, config (the same object as the
CLI file) and seed. One synchronous fit per service process returns 201
and the manifest. A concurrent request returns 409. GET the following
paths using the returned run_id. Pages accept offset and limit (1–500).

- /reconstructions/{run_id} returns the manifest and cell page.
- /reconstructions/{run_id}/uncertainty returns the uncertainty layer.
- /reconstructions/{run_id}/sources returns the recording snapshot page.
- /reconstructions/{run_id}/artifact returns the verified NPZ attachment.
