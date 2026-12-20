# Local environments and spatial graphs

Use a local disk and run from the repository root. Python 3.12 development
installs include Shapely and PyProj for the test suite. For a runtime install
enable the geospatial extra. There is no network import, OSM client or remote
tile dependency. Only import data you are authorized to use.

## Reproduce the demo

```sh
uv sync --locked --extra geospatial
uv run --locked sonaris init
uv run --locked sonaris import-env --input fixtures/neighbourhood.geojson --name Synthetic --attribution SONARIS --cell-size-m 25
uv run --locked python scripts/spatial_smoke.py
```

Init upgrades the workspace in place. The CLI prints environment, source
artifact, export artifact and graph UUIDs. Repeating a byte-identical import
with the same options returns the existing environment. The smoke script
runs two successive loopback servers, checks both artifacts, reads the
complete paginated graph and verifies sparse matrix properties.

[Original GeoJSON](../fixtures/neighbourhood.geojson) and
[generator](../fixtures/neighbourhood.py) describe a synthetic 1,000 m
square in EPSG:32631 with eight roads, 96 building footprints, two land-use
zones and one central park. Coordinates are illustrative. There is no
survey, real address or external dataset behind the layout. The deterministic
generator uses no randomness and refuses to overwrite the fixture.
The project license remains pending. Use the checked-in bytes to reproduce
the exact import ID.

## Supported input profile

Provide a UTF-8 FeatureCollection. Declare crs as EPSG:4326 or OGC:CRS84
in a string or a named CRS object as in the fixture. Coordinates must be
two finite numbers ordered longitude, latitude. Supply nonempty source
and license strings at collection level, and name and attribution at import.
Declare synthetic true for generated data. The service preserves the
declarations without independently verifying ownership. This strict input
profile rejects extra feature properties and external geometry references.

| properties.kind | Geometry | Additional properties |
| --- | --- | --- |
| boundary | Polygon or MultiPolygon | Exactly one study boundary |
| road | LineString | None |
| building | Polygon or MultiPolygon | Optional positive height_m up to 1,000 m |
| vegetation | Polygon or MultiPolygon | None |
| land_use | Polygon or MultiPolygon | Required category string |

Polygons must have closed valid rings. Invalid input is rejected without
repair. All layers must fit within one six-degree UTM longitude band and
hemisphere, longitude [-180,180), latitude [-80,84], with projected span
at most 10 km per axis and boundary area at least 1 m². Geometry is
projected with explicit XY order before metric operations. Distances are
planar UTM grid metres. No geodesic or survey accuracy is claimed.
Tests allow 0.000001 m for known projected distances and 0.001 m² for
the full synthetic area.

Import caps are 2,000,000 bytes, 1,000 features and 30,000 vertices.
Each ring or line has at most 2,048 vertices, each polygon at most 64
rings, each MultiPolygon at most 128 polygons. The cell limit is 10,000
for both candidate tiles and output cells. Set SONARIS_MAX_CELLS to a
smaller positive integer if needed. Additional limits include 16 parts per
tile, 5 million candidate tiles times boundary vertices, 2 million indexed
overlay vertex visits, and a 16,000,000-byte export cap.

## Grid and context

The clipped-v1 origin is the lower-left projected bounding corner. Rows
increase north, columns east. Square sides default to 25 m, configurable
from 5 to 250 m with --cell-size-m. Clip to the boundary including holes.
Suppress residual extents up to 1e-7 m and fragments at most 1e-8 m².
Disconnected polygon parts in one tile get separate keys in bounds and WKB
order. Cell UUIDs derive from the projected boundary, CRS, grid version,
size and row/column/part key. Reproducibility assumes the same geometry
ordering and locked projection stack. The source SHA-256 and import options
identify the versioned environment.

Road distance is from the clipped centroid to the nearest supplied road.
STRtree indexes select nearby geometries. Building and vegetation fractions
use intersection union area divided by clipped area. Overlaps count once.
A missing layer yields null. Zero coverage means no matching footprint in
the supplied layer. Land use is the category with most union area, with
lexical ties. max_known_height_m includes only overlapping buildings with
declared heights. building_heights is flagged when none are known or some
are missing. The importer cannot establish whether a supplied layer is
complete.

## Graph contract

rook-context-v1 connects horizontal and vertical neighbours sharing more
than 1e-6 m of edge. No diagonal or gap links. Each pair is stored once
in increasing UUID order. For centroid separation d and scale sigma in
metres, weight = exp(-0.5 (d / sigma)² - penalty). Sigma defaults to 50 m
and accepts --sigma-m between 5 and 1,000 m, at least one tenth of the
cell side. Penalty sums absolute differences in building and vegetation
fractions and adds one for unequal land use. Omit a term if either value
is unknown. These weights represent contextual similarity only.

```python
from uuid import UUID
from sonaris.config import Settings
from sonaris.storage.spatial import load
from sonaris.graph import matrices

def read_graph(environment_id: str):
    bundle = load(Settings.load(), UUID(environment_id))
    adjacency, laplacian = matrices(bundle.cells, bundle.edges)
    return bundle, adjacency, laplacian
```

Both matrices use bundle.cells order. W is symmetric CSR, D contains
weighted degrees, and L = D - W. Connected components and isolated cells
are counted in the manifest. Isolated rows remain zero. No values are
predicted or propagated.

## Local API

Start `uv run --locked --extra geospatial uvicorn backend.app:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log`.
All routes are under /api/v1.

- POST /environments?name=Synthetic&attribution=SONARIS accepts the raw
  GeoJSON body as application/geo+json or application/json. Optional
  query fields are cell_size_m and sigma_m. One synchronous import per
  process. Returns 201 and the manifest.
- GET /environments/{id} returns the manifest. Append /cells or /edges
  for pages with offset and limit (default 100, maximum 500).
- GET /artifacts/{id} accepts only environment artifact UUIDs. The
  service checks file bounds, size and SHA-256 before returning the
  source or WGS84 cell FeatureCollection as an attachment. The output
  includes context and attribution and is a derived export, not an input
  boundary collection. Audio and model weights are inaccessible here.
- PUT /recordings/{id}/location accepts a JSON object with environment_id
  and optional paired longitude and latitude. Pass the same object under
  location in a recording analysis request. The CLI equivalents are
  --environment UUID --longitude LON --latitude LAT with both ml and
  geospatial extras enabled.

For location assignment use projected point containment with a 1e-5 m
edge tolerance. Shared edges and corners choose the first numeric row,
column and part. Outer boundaries count. Points outside or inside a hole
return 422 without mutating existing observations. Omitting both coordinates
keeps the environment association with a null cell. Previously unlocated
recordings remain usable. Keep coordinates, exports and the database private.
