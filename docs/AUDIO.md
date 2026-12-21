# Phase 1 audio guide

## Run a synthetic input through real YAMNet

Use Python 3.12 and uv from the repository root. Keep the ML environment
separate if desired by setting `$env:UV_PROJECT_ENVIRONMENT='.venv-ml'` in
PowerShell or `export UV_PROJECT_ENVIRONMENT=.venv-ml` in sh. Use the same
shell throughout. On this workstation the model and tone already exist.
For a fresh installation, place the [pinned model](https://huggingface.co/litert-community/MediaPipe-AudioClassifier-YAMNet/resolve/fcd63e19bd0a7a0d3d8c9c070af1898f7dd29675/yamnet.tflite)
at data/yamnet.tflite after init. No automatic downloads occur at inference.
Generate the fixture only once. The generator refuses to overwrite files.

```sh
uv sync --locked --extra ml
uv run --locked --extra ml sonaris init
uv run --locked --extra ml sonaris model install --source data/yamnet.tflite --version fcd63e19bd0a7a0d3d8c9c070af1898f7dd29675 --sha256 4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf --taxonomy sonaris/acoustic/taxonomy.json
uv run --locked --extra ml python fixtures/generate.py data/tone.wav
uv run --locked --extra ml sonaris analyze --input data/tone.wav --synthetic-input
uv run --locked --extra ml python scripts/audio_smoke.py data/tone.wav
```

The final command uploads, classifies, restarts the loopback service and
compares stored observations exactly. Use it only with generated input.
For authorized field audio, omit --synthetic-input. Use --retain-raw only
to explicitly save a copy. Originals supplied to the CLI remain untouched.
The CLI accepts --model UUID and defaults to the pinned model. See the
[spatial guide](SPATIAL.md) for optional environment and location flags.
Missing or corrupt weights and absent TensorFlow
produce MODEL_UNAVAILABLE. Check the hash and run the install command in the
same workspace with the ml extra. The core test suite uses only its own
FixtureModel. No runtime fallback is provided.

## HTTP workflow

Start a single process with
`uv run --locked --extra ml uvicorn backend.app:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log`.
All paths below are relative to /api/v1.

1. POST /recordings with one multipart file field named `file`. A 201 response
   returns recording_id, validated metadata and a 120-second expiry. Only one
   pending upload per process is allowed. A busy workspace returns 409.
2. POST /recordings/{recording_id}/analyze with an optional JSON body.
   Example for generated input
   `{"synthetic_input":true,"retain_raw":false,"grouping":{"onset":0.5,"offset":0.3,"minimum_ms":100}}`.
   The optional model_id selects the installed UUID. On 202 poll
   GET /jobs/{job_id} before retrieving observations. A 503 indicates
   worker, capacity or model unavailability. Rejected requests leave
   the pending upload available until its expiry.
3. GET /recordings/{recording_id}/observations returns the stored model,
   frames, features and events. The full bounded result includes all 521
   original scores for each YAMNet frame. Missing IDs return 404.
4. DELETE /recordings/{recording_id}?confirm=true discards a pending upload or removes
   the recording, derived rows, dependent reconstructions and explicitly
   retained file (204). Shared
   model metadata remains. This is logical deletion, without secure erasure
   of SQLite pages or backups.

Pending uploads stay in memory until submitted. Queued audio uses a private
temporary file during processing. See [retention and jobs](PLATFORM.md). The multipart envelope has 16 KiB overhead
allowance. The file limit is 50,000,000 bytes and duration limit 120 s.
Set SONARIS_MAX_BYTES and SONARIS_MAX_SECONDS to lower positive integers.
Excess returns 413. Malformed audio returns 422. Only local trusted users
should access this service. Keep logs and JSON outputs private.

For [time-binned reconstruction](RECONSTRUCTION.md), supply an offset-aware
recording start via --observed-at or the observed_at analysis body field.
Missing capture times remain unknown.

## Signals and scores

- WAV (PCM or floating point) and FLAC, one or two channels, 8–96 kHz.
  Decode up to 65,536 frames per block with a 100 MB decoded float32 limit.
  Store the original SHA-256, sample rate, channels and duration rounded up
  in milliseconds. Flag peak magnitude ≥0.999 as possible clipping. Reject
  nonfinite values and extreme float magnitudes above 16 full-scale units.
- RMS uses original decoded channels in digital full-scale units. Downmix by
  arithmetic mean, polyphase resample to 16 kHz and clip only the inference
  copy to [-1,1]. Silent mono includes channel cancellation. These features
  have no physical SPL calibration.
- Clip summaries use a Hann STFT with 400 samples, 160-sample hop, zero-padded
  tail and 512-point FFT. Average 257 magnitudes scaled by window sum.
  Compute centroid in Hz from mean magnitude and entropy in bits from its
  normalized square. Both are null on silence. Average natural-log power
  across frames for 40 triangular mel bands (0–8 kHz, floor 1e-12). MFCCs
  are the first 13 orthonormal DCT-II coefficients including C0.
- YAMNet uses 975 ms windows every 480 ms, zero padding the last window and
  reporting only actual support as half-open integer millisecond ranges.
  [Taxonomy v1](../sonaris/acoustic/taxonomy.json) lists zero-based indices
  into the verified embedded yamnet_label_list.txt. Every index occurs once.
  other_unknown contains all indices outside the six named families, including
  silence and recording context. No indices are dropped. Each family takes
  its maximum raw score independently. Scores have no probability calibration.
  An event starts at or above onset and continues at or above offset until a
  gap or lower score. Filter by minimum duration. CLI flags are --onset,
  --offset and --minimum-ms. These are frame-based groupings without validated
  onset accuracy. This model has no embedding output.
- OBSERVED_CLASSIFICATION denotes real inference on submitted bytes.
  input_origin identifies declared synthetic input separately. SIMULATED
  identifies fixture predictions. No identity, transcription or localization.

## Evaluation

Use `urban_sound(Path("UrbanSound8K.csv"))` from sonaris.acoustic.evaluation
on authorized local metadata. It preserves official fold numbers and fsID
groups. For each of the ten folds, pass the rows and only that fold's
clip-to-class score dictionaries to `evaluate(rows, scores, test_fold)`.
Use the original ten-class vocabulary for UrbanSound8K. The seven families
are not interchangeable with those labels. Train or tune on separate groups.
Duplicate clips, source leakage, missing tags and nonfinite scores are errors.
Threshold defaults to 0.5. Report per-class support, F1 and average precision.
Unsupported classes return null and are excluded from macro means. Average all
ten held-out runs for an official comparison. No real dataset is bundled.
Run `uv run --locked pytest -q -s tests/test_audio.py -k test_evaluate` for
the deterministic test-only tone benchmark.
