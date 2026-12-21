# SONARIS local release candidate · 0.1.0

Phase 9 adds a single-process local launcher with a leased worker, same-origin
compiled Studio, locked CPU installation, an optional container, a five-site
evaluation, independent-layout comparisons and private packaging. The package
keeps its existing version pending an owner release decision. No external
publication, license selection, hosted service or model download is part of this kit.

## Launch the extracted kit

Use a trusted local folder with Python 3.12 and uv 0.9.2. In PowerShell,
from the extracted directory, use a new virtual environment. Use a new
private workspace or back up an existing one first. Startup migrates in place.

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe --require-hashes -r requirements.txt
uv pip install --python .venv/Scripts/python.exe --no-deps ./sonaris-0.1.0-py3-none-any.whl
uv pip check --python .venv/Scripts/python.exe
$env:SONARIS_DATA_ROOT="$PWD/study"
.venv/Scripts/python.exe -m backend.local --studio studio
```

On POSIX replace .venv/Scripts/python.exe with .venv/bin/python and use
`export SONARIS_DATA_ROOT="$PWD/study"`. First install needs a package
index or previously cached wheels. After installation, only the last two
lines are needed offline. Open http://127.0.0.1:8000 and stop with Ctrl+C.
No Node, cloud, trained weights or GPU needed. Use only the Studio folder
for static assets. Never serve a workspace as static content. Only one
launcher per workspace. Keep this unauthenticated application on loopback.
Use the source README for optional ML setup and benchmark reproduction.

## Demonstration

1. Choose Create demo. Meridian has 12 sites across two UTC hours. Select
   a station, inspect generated audio in Spectral Lab and change class and
   time in Atlas. The demo codebook is simulated. With no model the real
   analysis action is disabled. With verified YAMNet use Analyze fixture
   separately to see real classifier output on a generated signal.
2. In Reconstruction run the GP, inspect uncertainty and distance to
   observations. In Sampling use diversity and five cost units, then rank.
   The UI ranks a batch. The separate one-square-kilometre study in the
   source README reveals five selected scores and evaluates a frozen strip.
3. In Scenarios set a source at a selected cell and run the default
   intervention. Compare baseline and delta. Halving energy gives about
   −3.01 dB for one active source. Open Acoustic World and compare both
   modes. Try Play, move, Mute, Reset and export the scene. The built-in
   Meridian example uses a different factor of 0.25. Import city.json from
   the source study for the square-kilometre version. Playback is simulated.
4. In Research run two layouts and export results. Reload to check state.
   Try an invalid scene JSON and use the fixture recovery action. Without
   WebGL use the Atlas and numeric scenario views. Session reset clears
   browser state. Delete recordings explicitly to remove persisted results.

## Operations and limits

Use `sonaris doctor` and `sonaris status` from the same virtual environment.
Check /api/v1/healthz and /api/v1/readyz. Stop after draining jobs before
`sonaris backup --directory SNAPSHOT`. Change SONARIS_DATA_ROOT to a fresh
sibling and use `sonaris restore --directory SNAPSHOT`, then doctor. Protect
backups as private data. Deletions are logical and do not remove prior exports
or backups. Only upload authorized material. Raw retention defaults off.
No remote authenticated mode. Report problems privately to the owner
with a synthetic reproduction, versions and request ID. Omit raw media,
locations and personal paths.

The kit includes OpenAPI, dependency metadata, collected frontend notices,
model and data provenance and SHA256.json. Verify hashes against a trusted
copy. No signing, automatic updates or production distribution rights are
implied. Real-world predictive quality, headphone calibration and performance
on other hardware remain unverified.
