# Sparse reconstruction and sampling · Phase 9

**Synthetic evaluation only.** The question is how estimates vary with
selection policy or estimator at fixed cost. These runs establish neither
field accuracy nor novelty. All scores are unitless activity proxies in
[0,1]. There are no annotated recordings or calibrated probabilities here.
Macro-F1, mAP, event boundaries, Brier score and ECE would require different
labels or outputs. They are unevaluated.

## Protocol

The [run manifest](release/sampling/manifest.json) records SONARIS-SYNTH-v1,
root seed 9401, 10 derived layout seeds, grid and truth hashes, software,
hyperparameters and each split SHA-256. Each 10×10 layout has 25 m cells.
A contiguous outer strip of 20 cells is excluded from both the five initial
observations and the candidate pool. Layout geometry, access masks, prices,
initial sites and noisy measurements are shared across policies. Missing rate
0.12, noise SD 0.04 and sensor SD 0.02. Two synthetic channels (traffic and
nature) at 08 and 20 UTC give four related trials per layout. No fitting to
the test strip or parameter sweep for model selection. Only the evaluator
sees clean held-out activity. The stored traces contain selected observations.
See [generator](../benchmark/synth.py) and [experiment](../benchmark/experiment.py).

Each policy acquires one observation at a time and refits the 65 m GP.
The full-budget plan fixes the trajectory. Intermediate costs carry the last
affordable completed step forward. Area is the mean MAE at integer costs
0 through 7, equivalent to the normalized left-step integral through 8.
All policies spent 8 units. Cost is synthetic and permits different site counts.
Averages first combine the four trials in each layout, then weight the ten
independent layouts equally. Brackets give marginal 95% Student t intervals
on mean MAE (9 df). These are descriptive, with no multiple-testing correction.
All final trials supported all 20 test cells, zero abstentions.

| Policy | Sites added | MAE [95% interval] | RMSE | Area | GP 95% coverage |
|---|---:|---:|---:|---:|---:|
| Random | 5.075 | .1572 [.1391, .1753] | .1816 | .1737 | 92.0% |
| Coverage | 4.8 | .1566 [.1406, .1727] | .1804 | .1609 | 92.5% |
| Uncertainty | 5.0 | .1469 [.1249, .1689] | .1681 | .1542 | 93.9% |
| Cost | 7.5 | .1427 [.1273, .1581] | .1662 | .1582 | 91.4% |
| Diversity | 4.8 | .1491 [.1280, .1701] | .1698 | .1569 | 93.5% |

![Acquisition curves](release/sampling/curves.svg)

Cost-aware selection bought the most samples and had the lowest final
mean error. Uncertainty had the smallest area. The different site counts
and small number of layouts limit generalization. No superiority test was
performed. [All 1,800 rows](release/sampling/curves.csv) ·
[Per-class intervals](release/sampling/summary.json)

## Inference and ablations

Reused the final **coverage** observations to hold acquisition fixed across
seven treatments. [Validation](../benchmark/validation.py) regenerates the
split and checks observations before scoring. The distance-only graph retains
the same edges and Gaussian spatial weights but drops context penalties.
The GP sensitivity run doubles kernel length with noise fixed. The default
GP matches the coverage-policy row, a cross-check between implementations.

| Estimator | MAE [95% interval] | RMSE |
|---|---:|---:|
| Nearest | .1604 [.1304, .1905] | .1908 |
| IDW | .1318 [.1112, .1524] | .1514 |
| Context boosting | .1013 [.0793, .1233] | .1196 |
| Context graph | .1280 [.1058, .1501] | .1470 |
| Distance graph | .1288 [.1057, .1519] | .1485 |
| GP 65 m | .1566 [.1406, .1727] | .1804 |
| GP 130 m | .1842 [.1281, .2403] | .2103 |

Context features also inform the generator, which may favor boosting.
Dropping graph penalties changed mean MAE by only .0008. Clipped mean ±
1.96 posterior SD covered 92.5% at 65 m (mean width .6122), falling to
52.5% at 130 m (width .3008). This sensitivity argues against treating a
smooth map or a narrow interval as reliable field evidence.
[280 trials](release/sampling/inference.csv) · [Intervals](release/sampling/inference.json)

## Laptop measurements

Windows x64, i5-1235U, 12 logical processors, 8,259,358,720 bytes physical
RAM, CPython 3.12.12. Ten wall timings per task in separate processes,
linear empirical percentiles and Windows peak working set. Numeric pools
limited to one thread and TFLite uses one CPU interpreter thread. Host load
varied during Docker and build activity. Timings are observations on this
machine, with limited precision for tail latency.

- [Grid](release/grid.json) includes import, 1,600 cells, 64 samples, 320
  held-out cells and all five methods. Median 3.20 s, p95 16.02 s, max
  16.12 s and peak 184,631,296 bytes. All runs meet 60 s and 2 GB targets.
- [Audio](release/audio.json) uses 30 s stereo PCM16 at 44.1 kHz with 440
  and 880 Hz tones. Decode, resample, features and 62 real YAMNet frames
  took median .376 s and p95 .555 s after interpreter setup. Peak
  413,655,040 bytes. First model load alone took 17.36 s and dominated
  startup. This excludes HTTP, queueing and persistence. No recording or
  weights are embedded. The worker may recreate the interpreter per job.

The separate [1 km² illustration](release/study.json) added five sites to
64 synthetic observations. On a fixed 320-cell strip GP MAE changed from
.06620 to .05822. A single analytic surface cannot support a confidence
interval across layouts. The hypothetical quarter-energy intervention gave
−6.0206 dB independently of these scores.
