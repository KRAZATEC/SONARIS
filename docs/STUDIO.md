# 2D Acoustic Studio

The [README](../README.md) starts the studio on 127.0.0.1 port 5173.
Vite proxies /api to the loopback service on port 8000 and preserves
Host and Origin. Use one browser origin consistently. Set SONARIS_API
before starting Vite if the local API uses another loopback port.
Use a private local SONARIS_DATA_ROOT and one worker. See the
[local trust and retention policy](PLATFORM.md). No external tile server,
font service, telemetry or browser audio playback is required.

## Offline study

1. **Atlas** opens a preview. Changing the class or UTC hour updates
   station scores. Create demo persists the Meridian district, 432 cells
   at 50 m spacing, and 24 four-second synthetic recordings at 12 stations
   for 08 and 20 UTC on 2026-01-01. Repeating setup with the same browser
   session UUID reuses recordings. Separate sessions have separate
   environments so evidence counts do not mix.
2. Select a station or cell. Use Tab and Enter for markers, arrow keys
   on the focused map for adjacent grid cells, plus and minus to zoom,
   and Fit district to reset. Drag while zoomed. The default local SVG
   renderer works without WebGL. Layers enables grid outlines, marker
   visibility and an optional lazy MapLibre renderer. Its only source is
   local GeoJSON. Failure restores SVG. The basemap is a small-area view
   with approximate extent. All scientific distances use backend metric
   geometry.
3. **Spectral Lab** shows the recording at the selected station and hour.
   The envelope plots windowed peak absolute magnitude, without raw sample
   retention. Spectral magnitude uses logarithmic display compression,
   257 frequency bins from zero to 8 kHz, and the stored time hop. Event
   intervals use the recording's grouping thresholds. No crossing means
   an empty event list. Scores are uncalibrated.
4. **Reconstruction** fits a class and UTC hour. Choose Gaussian process
   for posterior standard deviation. Check support, evidence and the run
   manifest. Estimate and uncertainty are separate layers. Diagonal
   hatching means unsupported or unavailable, including methods with
   no uncertainty estimate. No value is imputed for display.
5. **Sampling** compares eligible cells using the selected policy and
   budget. Demo access and costs are synthetic assumptions. For imported
   environments, explicitly approve safe, accessible public cells. No
   private-access determination is inferred from the map. Ranking excludes
   existing observations. Export the JSON ranking for its run and inputs.
6. **Scenarios** requires an explicit choice of emitter cell. Set a
   hypothetical reference level and energy reduction. Compare baseline,
   intervention and change, inspect the selected receiver and export
   the assumptions. This example is one free-field point at 1.5 m with
   receivers at 1.5 m, limited to 1,600 cells. One uniformly reduced
   emitter produces a constant dB change. At full removal silence is
   explicit and change is undefined. No emissions derive from scores.
7. **Research** runs a separate seeded SONARIS-SYNTH comparison using
   the local worker. View mean errors, coverage and cost. Export results
   downloads JSON metrics and manifest. Parquet curves downloads checked
   trial records. See [benchmark methodology](SAMPLING.md).
8. **Settings** shows worker availability, YAMNet preflight, queue counts,
   SQLite revision and free space. Reset session asks for confirmation,
   deletes that demo's generated recordings and invalidates their
   dependent fields and rankings. It clears browser selections. User
   recordings, independent scenario and experiment results and imported
   geometries remain in the local workspace. Delete a personal recording
   from Spectral Lab before reset if desired. Backups are independent.

Meridian is fictional. The fixture generator in scripts/studio_fixture.py
uses seed 41. The synthetic codebook in sonaris/application/studio.py
encodes seven channels as different sine carriers. FFT magnitudes over
250 ms segments recover the simulated channels. The class names label
artificial activity patterns. These signals provide no evidence about
classification accuracy. The station layer uses a fading Gaussian halo
around each raw score, taking the maximum at overlaps. This visual cue
assigns no prediction to nearby cells. Only reconstruction computes a
field, and only explicit physical scenarios report dB(A).

## Authorized recordings

Follow the [asset and weight instructions](AUDIO.md). Use the same
extras in all terminals to avoid switching the worker environment.
For example, after verifying and installing weights, run

```sh
uv sync --locked --extra ml --extra geospatial
uv run --locked --extra ml --extra geospatial sonaris init
uv run --locked --extra ml --extra geospatial sonaris worker
```

In another terminal start the matching API.

```sh
uv run --locked --extra ml --extra geospatial uvicorn backend.app:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

Start Vite as in the README. In Settings import an attributed
[SONARIS GeoJSON](SPATIAL.md) file, select a cell and open Spectral Lab.
Uploads use the selected cell's approximate geographic center and the
specified UTC capture time. Confirm the site before submitting, especially
for clipped cells. The worker validates location and audio. Choose an
authorized WAV or FLAC. Analyze fixture sends the generated WAV through
the same real YAMNet path. Both operations require the model and worker.
Raw retention is opt-in. The hour of a selected analysis supplies the
reconstruction window. Synthetic inputs and other uploads are partitioned.
The station view shows the selected recording. The reconstruction can
include other compatible records in that hour.

The browser stores active IDs, controls, generated demo metadata and the
current ranking in localStorage. It re-fetches results by ID and resumes
job polling on reload. No raw audio or weights enter localStorage.
The studio is a current-session view. Switching environments replaces
this selection. Use the API for earlier records. Jobs poll with backoff
from 350 ms to 2 s. Cancel revokes publication. A running native call
may take time to stop. Do not publish this development server.

## Verification

```sh
uv run --locked python scripts/contract.py --check
npm --prefix contracts run check
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend run build
cd frontend
npx playwright install chromium
npm run e2e
```

Install the contracts tooling first with npm --prefix contracts ci.
Playwright starts an isolated temporary database, a real API and worker
on port 8127 and Vite on port 5177. Leave both ports free. The test
uses no personal workspace. The default run verifies the missing-model
state. To exercise real inference, set SONARIS_TEST_MODEL to an absolute
path to the verified YAMNet file and SONARIS_PYTHON to the absolute
Python executable with the ML, geometry and benchmark dependencies.
SONARIS_CHROME optionally selects an installed Chromium executable.
No model or browser binary is checked in. One test explicitly disables
WebGL and rejects external browser requests, another checks narrow-screen
navigation and a third enables local software WebGL for MapLibre and
imports the independent neighbourhood fixture.

[Desktop Atlas](phase7/atlas.png) · [Mobile Atlas](phase7/mobile.png) ·
[Spectral Lab](phase7/spectrum.png) · [Uncertainty](phase7/field.png)
