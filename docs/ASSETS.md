# Model and data manifest

## Local release inventory

| Asset | Origin, version and use | Distribution status |
|---|---|---|
| neighbourhood.geojson | SONARIS generator in fixtures/neighbourhood.py, 1 km² synthetic benchmark | Project fixture, owner terms pending |
| Meridian geometry and generated tones | scripts/studio_fixture.py and sonaris/application/studio.py, seed 41, meridian-1 | Original simulation, geometry in wheel, tones generated on demand |
| Acoustic World loops | frontend/src/spatial.ts, SONARIS procedural filtered noise v1 | Synthesized locally, CC0-1.0 credit in World |
| SONARIS-SYNTH-v1 | benchmark/synth.py, seed 9401, per-layout hashes in research/release/sampling/manifest.json | Original synthetic research output only |
| CIVICSCENE | Block v1 adapter tested with local project, scope in WORLD.md | No external scene distributed |
| Third-party dependencies | Kit dependencies.json records versions, lock digests and available metadata. NOTICES.txt collects frontend license files | Check corresponding upstream licenses before distribution |

### Intake templates

Record each additional model before installing. Keep values unknown until
verified. The pinned loader accepts only the documented YAMNet version.

```json
{"model_id":null,"source":null,"revision":null,"sha256":null,"bytes":null,"taxonomy_sha256":null,"runtime":null,"license":null,"attribution":null,"verified_by":null,"verified_utc":null,"redistribute":false}
```

Keep dataset records private and avoid precise locations and personal IDs.
Use separate fields for dataset and individual clip rights.

```json
{"dataset_id":null,"version":null,"source":null,"manifest_sha256":null,"license":null,"clip_rights_checked":false,"consent_scope":null,"attribution":null,"split_protocol":null,"grouping":null,"retention_days":null,"verified_utc":null,"redistribute":false}
```

## YAMNet

[Google Audio Classifier](https://ai.google.dev/edge/mediapipe/solutions/audio/audio_classifier)
links to [LiteRT Community MediaPipe AudioClassifier YAMNet](https://huggingface.co/litert-community/MediaPipe-AudioClassifier-YAMNet/tree/fcd63e19bd0a7a0d3d8c9c070af1898f7dd29675).
The repository declares Apache-2.0. Preserve upstream terms and notices.
The model and embedded labels are local only and excluded from packages.

- Revision `fcd63e19bd0a7a0d3d8c9c070af1898f7dd29675`
- yamnet.tflite, 4,126,810 bytes
- Published LFS SHA-256 `4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf`
- Local verification matched. The installer checks the version, digest,
  taxonomy and embedded label count. Loading rechecks the bytes.
- Model ID `6841b54b-b9c0-5396-8919-5f9113d6ba66`
- SONARIS taxonomy v1 hashes sorted JSON with Python json.dumps defaults.
  See [mapping and method](AUDIO.md).

## Data

[UrbanSound8K](https://urbansounddataset.weebly.com/urbansound8k.html),
J. Salamon, C. Jacoby and J. P. Bello (2014),
[dataset record](https://zenodo.org/records/1203745).
Metadata adapter only. No dataset downloaded, trained on or distributed.
The record did not yield usable rights metadata during this check. Verify
the dataset terms and underlying recording licenses before actual use.

[Original generated fixture](../fixtures/generate.py), v1. Deterministic
440 Hz and 880 Hz tones, 1 second, mono PCM16, 22,050 Hz. No external
samples. The generated WAV on this workstation had SHA-256
`82b68c676af5c5e51c29d7824e79f25fb2520b5554e638e176728900429d2846`.
The tests generate separate float signals and mock CSV rows in memory or
temporary storage. Project license remains pending owner choice.
