# Point-source scenarios · point-v1

Use [the example](../fixtures/scenario.json) with the README commands.
Every result carries SIMULATED provenance and includes its validated spec.
This is a conditional calculation. No microphone samples, classifier outputs
or reconstructed class fields enter the physical model.

## Reading the fixture

Two independent synthetic point sources each emit 70 dB SPL A-weighted
broadband at 1 m. Both are active at 08 UTC. The edit removes one and
places a 2 m wall at x = 3 m with an assumed 5 dB loss. All defined rays
are at z = 1 m. IDs and ordering stay fixed through the comparison.

| Range in m | Baseline in dB(A) | Scenario in dB(A) | Change in dB |
|---:|---:|---:|---:|
| 1 | 73.0103 | 70.0000 | −3.0103 |
| 2 | 66.9897 | 63.9794 | −3.0103 |
| 4 | 60.9691 | 52.9588 | −8.0103 |
| Unknown | unsupported | unsupported | null |

The smoke script compares these nine quantities against analytical
constants to within 1e-9 dB. It also times 20 warm comparisons on a 40×40
grid. The median and nearest-rank p95 exclude I/O. Peak process working
set is reported where psutil exposes it, with current RSS separately.

## Authoring a comparison

- Supply a versioned baseline UUID, attribution, origin and one local
  Cartesian frame. Use horizontal metres and heights above flat ground.
  For imported grids copy cell UUIDs and projected centroids into receivers
  and use the same projected frame for all geometry. Supply heights explicitly.
  A null receiver position means unsupported. No reprojection is performed.
- Define a common SPL reference of 20 µPa, weighting A, C or Z, and band.
  Each source must match all three. Use broadband or one supported band
  (125, 500, 1000 or 2000 Hz). Supply the already weighted level at
  a positive reference range at least as large as the clamp distance.
  No spectral conversion is applied.
- Select a UTC hour from 0 to 23. Active hours repeat daily. An empty list
  means off. To model construction, start with an inactive source and edit
  its schedule. Omitted edits preserve the baseline. Energy factors are
  fractions from 0 to 1. Zero removes the contribution. Positive factors
  add 10 log10(f) dB. No traffic is reassigned.
- Omit replacement_screens or use null to keep all screens. An array
  replaces the entire set, including an empty array to clear it. The two
  XY points define a vertical barrier segment or opposite corners of an
  axis-aligned rectangular building. Both extend from ground to height_m.
  A finite 3D ray touching or entering a screen incurs its loss once,
  including endpoint contact. Overlapping screen losses add. Use distinct
  objects only when this is intended.
- The seed is recorded for replay. The propagation solver uses no randomness.
  CLI --seed can supply a missing seed and must agree with any seed in JSON.
  The API requires the seed. Changing the input creates a new snapshot.
  The normalized spec SHA-256 includes the full baseline and model version.

## Calculation and limits

For each active source take the greater of Euclidean range and the positive
minimum_distance_m. Calling that r, the contribution before energy edits is

```text
L_ref − 20 log10(r / r_ref) − atmospheric_db_per_m × max(0, r − r_ref) − sum(screen losses)
```

The clamp keeps coincident positions finite. The air-loss coefficient
defaults to zero. Screening and air losses are hypothetical inputs.
Uncorrelated levels are summed as linear energies relative to the loudest
contribution before conversion back to dB. No active sources gives silence
with a null level. The delta is scenario minus baseline only when both
are signals. Sensitivity is null because no parameter sweep is performed.

Requests are capped at 2,000,000 bytes, 1,600 receivers, 64 point sources,
32 screens per side and 250,000 potential ray-screen tests across both
sides. There is no line-source approximation, reflection, diffraction,
weather model or measured material response. This model provides no
regulatory, causal or real-world accuracy guarantee.

## Local API

Initialize the workspace and start the README loopback server. Use JSON
requests under /api/v1. The OpenAPI document describes the typed payloads.

1. POST /scenarios with the fixture returns 201, scenario_id and
   input_fingerprint. Repeating the spec reuses its ID.
2. POST /scenarios/{scenario_id}/run waits for a bounded local calculation
   and returns 200 with job_id, scenario_id and the completed job.
   Concurrent runs in the same app receive 409. The job and comparison
   publish together. Replays retain the original job and result.
3. GET /scenarios/{scenario_id}/compare returns the checked comparison.
   Unknown IDs give 404 and an unrun scenario gives 409. Oversized input
   gives 413 and invalid specifications give 422.

SQLite migration 0006 stores immutable snapshots and checksummed results.
The scenario endpoint runs synchronously. No background queue is required.
