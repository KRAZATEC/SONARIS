# Acoustic World

Start the [local Studio](../README.md) and open **Acoustic World**.
Meridian runs offline without a model or microphone. The seeded city uses
the packaged GeoJSON, 432 receivers and one hypothetical 75 dB(A) point
source at 1 m. The 08:00 UTC scenario keeps 25% of its energy. To use
your own environment, import it in Atlas and run a point scenario in
Scenario Lab. Open Acoustic World and choose the saved run or Meridian.

![Meridian listener and source](phase8/world.png)

Drag to orbit, scroll to zoom, or use the district and recenter controls.
Click the ground plane or focus the canvas area and use arrow keys for
5 m steps. The heading slider turns your ears independently of the camera.
The listener can cross footprints and the bounding rectangle includes
areas outside irregular boundaries. This is a listening probe with no
collision model. Toggle receiver dots and switch between baseline and
scenario. Each dot shows a backend prediction at one receiver. Its radius
is a display aid. Grey represents silence.

**Illustrative simulated auralization.** Play enables local synthesis.
Master starts at 25%. Mute, Reset, switching scenes, hiding the page and
leaving the route stop playback. No WebGL 2 means the numeric comparison,
movement, audio controls and links to Atlas and Scenario Lab remain.
Without Web Audio use the visual comparison. Browser spatialization and
headphones affect what you hear. No playback level is calibrated.

## Signal path

Original SONARIS procedural filtered noise v1, CC0-1.0, generated in
`frontend/src/spatial.ts`. Each emitter loops four seconds of seeded
low-pass noise and modulated hum. No samples, voice, model output or
recordings are loaded. All classes of point emitters share this palette.

For each active source use point-v1 spreading, reference range,
near-field clamp and air loss with the selected UTC schedule and energy
factor. The ear readout uses local ENU distance. The backend field uses
the original projected metric frame, so small projection differences
are expected. A ray crossing any building wall below its roof applies a
single illustrative 900 Hz low-pass. It leaves the model predictions
unchanged. No diffraction, reflections, transmission calibration or
uncertainty analysis. Per-source amplitude is capped at unity relative
to 55 dB and divided by source count. Silence gives zero gain. HRTF
panners have zero rolloff. Master applies a further 0.4 headroom factor.
Loud sources can saturate the relative gain cap.

## Portable static scene profile

Use Export scene to save the `asset` from GET `/api/v1/world` (optional
`scenario_id` UUID for a completed run). Import scene submits the local
JSON to POST `/api/v1/world/import` for validation and replay without
persisting the upload. Exports contain geometry and coordinates. Share
only with permission. See [OpenAPI](../contracts/openapi.json) for Asset,
Scenario, Shape and World. To produce a compatible exchange locally:

```python
from pathlib import Path
from sonaris.application.world import build, import_scene, Asset
from sonaris.simulation import Scenario, compare

raw = Path("district.geojson").read_bytes()
spec = Scenario.model_validate_json(Path("run.json").read_bytes())
scene = build(raw, compare(spec))
Path("scene.json").write_bytes(scene.asset.model_dump_json().encode())
replay = import_scene(Asset.model_validate_json(Path("scene.json").read_bytes()))
assert replay.asset == scene.asset
```

- `sonaris-city-1` embeds original Phase 2 GeoJSON text, its byte SHA-256
  (also baseline version), attribution, license, the scenario and a
  base64 GLB 2.0 with mesh SHA-256. Use the environment UUID as baseline
  ID for persisted runs. Baseline coordinates are metres in its UTM CRS.
- Origin is the projected boundary centroid converted to WGS84 longitude,
  latitude and zero ground height. Geodesic azimuth and distance give
  local east and north rounded to 0.1 mm. Up is metres above flat ground.
  Geometry bounds are ENU min/max. Multiply column vectors by the supplied
  row-major matrix to obtain (east, up, −north) for graphics and audio.
- Buildings are double-sided static roof and wall triangles, default
  height 12 m. GLB has one unindexed float32 POSITION primitive. Semantic
  rings retain roads, water, vegetation and boundaries. Road width and
  windows are illustrative. The backend rebuilds the mesh from polygons
  and requires exact agreement, including bounds, axes and binary bytes.
  Use the locked compiler versions. Arbitrary GLBs, external buffers,
  URI references, scripts and textures are outside this profile. Hashes
  check consistency and provide no assurance about authorship.
- Use compact UTF-8 JSON up to 1,950,000 bytes, GeoJSON up to 500,000
  bytes, 15,000 semantic points, 81,000 mesh vertices and 1,400,000
  base64 characters. Include buildings, 1–8 point sources, 1–1,600
  located receivers, no explicit screens, a JavaScript-safe seed and
  source levels −100 to 180 dB at reference distances up to 100 m.
  Keep points within the geometry footprint bounds and 15 km of origin.
  Unsupported runs remain available in 2D.

## Optional CIVICSCENE adapter

Verified against local CIVICSCENE commit
`d59201ae3ebca42fd17fc3daf42354ec4bc177ed`, `assets/block.schema.json`,
`scene.py`, `ingest.py` and a ground-floor wall in Aster. Use
`sonaris.application.civic.civic_geojson(blocks, longitude=..., latitude=...,
attribution=..., license_text=...)` on a list of trusted
`node.extras.civicscene` Block v1 records. Supply the WGS84 anchor of
local (0,0) and confirm +X east, +Y north and +Z up in metres. Save
returned bytes as GeoJSON for Atlas. The adapter uses box size and center
to generate building footprints with a padded square boundary. It accepts
grounded, axis-aligned floor-0 walls and obstacles only. It rejects custom
footprints, source paths, triangle payloads and elevated geometry. No
general scene graph conversion, external loader or bundled Aster assets.
