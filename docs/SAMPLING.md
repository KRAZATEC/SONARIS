# Active sampling and SONARIS-BENCH

## Local research workflow

Run these commands from the project root in PowerShell or a POSIX shell
with Python 3.12 and uv. The development environment includes projection
and Parquet dependencies. A runtime-only installation needs the geospatial
extra for synthetic generation. Running the comparison requires no model
weights, internet service, UI, recording or GPU.

```sh
uv sync --locked
uv run --locked sonaris init
uv run --locked sonaris benchmark --config fixtures/benchmark-fast.json --seed 41 --output data/my-fast-run
uv run --locked sonaris benchmark --config fixtures/benchmark.json --seed 41 --output data/my-ten-layout-run
```

Use a fresh output directory for each invocation. Existing directories
are refused. A complete directory has a manifest and a corresponding
SQLite experiment_runs row. A failed job can leave a partial directory.
Run with a new path after correcting the error. The configured output is
local and may contain sensitive research material. Keep it under data/.

## Requesting a batch for a saved reconstruction

The following example uses the stored Phase 3 run in this workspace and
an explicit synthetic allowlist for its Phase 2 fixture.

```sh
uv run --locked sonaris sample --reconstruction 849b32bd-e221-4138-b61b-567133cf7136 --policy diversity --budget 5 --seed 41 --candidates fixtures/candidates.json
```

For a new workspace, substitute a run UUID returned by
[reconstruct](RECONSTRUCTION.md) and a candidate file keyed to that grid.
Each entry requires a cell UUID, cost in [0.000001, 1000000] and boolean
accessible, private and unsafe declarations. The held_out array is required.
See [example](../fixtures/candidates.json). There is no default access
permission. Without a file or eligible points the result explicitly reports
NO_ELIGIBLE_CANDIDATES. Invalid IDs, duplicates, invalid costs and conflicting
observed and held-out IDs fail validation. Always verify legal access and
safety separately. The synthetic list gives no permission to collect data.

The sample command ranks up to 100 locations from the saved field with
a fixed posterior. It updates the remaining budget and diversity/coverage
distances after each choice. Recommendations do not create observations.
After collecting authorized data, reconstruct before a new batch. Each
ranking stores the candidate hash, policy version, plan, cell UUIDs, scores
and costs in SQLite. Deleting the input reconstruction via recording
deletion cascades to its rankings.

## Acquisition v1

All distances are projected cell-centroid metres. Only explicitly accessible,
safe, non-private, unsampled, in-grid cells outside the holdout and within
remaining cost are eligible. Tie order is the descending SHA-256-derived
64-bit priority of seed and UUID, then UUID. Decimal sums enforce budgets.

| Policy | Quantity maximized |
| --- | --- |
| random | Fixed seeded random priority, without replacement |
| coverage | Minimum distance to any measured or already selected cell |
| uncertainty | Latent GP posterior variance |
| cost | Posterior variance divided by cost |
| diversity | Posterior variance times 1 − exp(−d² / (2r²)), for nearest measured or selected distance d |

The last three require supported GP uncertainty. Missing SD is never
substituted with distance or zero confidence. Coverage starts with seeded
ties if no measurements exist. The batch diversity radius r is 100 m.
The benchmark uses configurable diversity_m, default 75 m.

## Synthetic data and isolation

SONARIS-SYNTH-v1 derives independent layout seeds from the root seed
and index. Each original district uses 25 m cells, four roads, a park,
variable buildings and two land uses. Study origins and features vary
within EPSG:32631. Configurable side is 8–20 cells, layouts 1–20,
initial count 1–30 and additional cost budget 1–30. The full configuration
uses ten 10 × 10 grids and five initial observations. These are generated
test cases with no real location claim or third-party assets.

The two bounded synthetic activity targets are engines_traffic near roads
and nature_animals near the park. Each varies by position, seeded phase and
UTC hour (08 or 20). The [generator](../benchmark/synth.py) specifies the
functions. The signals have no SPL units. A fixed Gaussian sensor offset
per site (sensor_sd) and independent Gaussian observation noise (noise_sd)
are added and clipped to [0,1]. Equal site offsets are shared across profiles.
The initial site set and available noisy measurements are identical for
all policies in a trial. No real data is downloaded.

An eastern or western strip is locked before selecting starting points
and is shared across classes and times. Exclude cells within 3 m of a road,
those with building fraction above 0.15, and a seeded missing fraction from
acquisition. These rules define synthetic access only. Remaining eligible
sites draw costs from [1, 1, 2, 3]. Holdout cells are evaluated on noiseless
truth, regardless of access flags. A missing_rate setting removes available
sites before selection. It does not vary in response to the chosen policy.

The evaluator owns full truth and noisy measurements. Only its isolated
evaluator/ files contain complete labels. The acquisition loop gets the
public layout, candidates, initial samples and a guarded observation function.
The policy sees only public cell context, fitted predictions, eligibility
and plan. Each new measurement is fetched after a valid selection. The
Phase 3 GP is refitted after each observation, with 65 m default length
scale and noise SD set to the combined configured SD (floor 0.0001).
The fixed hyperparameters are shared across policies. Held-out scores are
computed only after the whole trajectory has been chosen. This is a logical
separation for local research code, not an OS sandbox for untrusted plugins.

## Outputs and interpretation

- manifest.json records versions, seeds, input settings, per-layout hashes,
  machine details, timing and file SHA-256 values. Run UUID and elapsed
  time are expected to vary. The seed, layout and split hashes identify
  a repeatable experiment.
- layout files record geometry, initial sites, available costs and test IDs.
  selections.json records observations actually revealed along each path.
- curves.json, curves.csv and curves.parquet contain the same rows by layout,
  class, UTC hour, policy and integer cost limit. curves.svg plots the mean
  supported MAE at each cost limit. The initial observations cost zero in
  the comparison. Each curve follows a single plan with a fixed final cap.
  At intermediate limits the last completed measurement is carried forward.
  An unaffordable next measurement cannot improve an earlier point.
- summary.json reports final values and normalized area under the MAE curve
  per policy overall and per class. The area is the mean of the left-end
  errors at integer budgets 0 through B−1. Layouts missing any such error
  are excluded from this area statistic. Mean per-trial values are averaged
  within layouts first. Approximate two-sided 95% Student t intervals use
  independent layout means and are null with fewer than two contributing
  layouts. They are descriptive and may extend beyond a metric's range.
- Report prediction coverage, abstentions, GP interval coverage and width
  alongside MAE and RMSE. Unsupported cells are excluded from errors and
  interval metrics. Entirely unsupported trials have null errors. If no
  affordable eligible candidate remains the trajectory stops and carries
  its current field forward with exhausted true. A nominal GP interval is
  the clipped estimate ± 1.96 latent SD, intersected with [0,1].

These experiments evaluate one simulator and one reconstruction family.
They do not establish novelty, real-world performance, calibrated confidence,
source positions or physical sound levels. Real evaluation needs authorized
independent recording, site and time groups with a separate final holdout.
