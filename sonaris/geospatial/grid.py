import json
from hashlib import sha256
from math import ceil
from uuid import NAMESPACE_URL, uuid5

from pyproj import Transformer
from shapely import STRtree, get_num_coordinates
from shapely.geometry import Polygon, box, shape
from shapely.geometry.base import BaseGeometry
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from sonaris.graph import build

from . import Bundle, Cell, Context, Environment, Options, SpatialError
from .importer import Projected, parse, reproject


class Index:
    def __init__(self, region: Projected):
        self.layers = region.layers
        self.trees = {
            k: STRtree([g for g, _ in features]) for k, features in self.layers.items()
        }
        self.work = 0

    def context(self, cell: Polygon) -> Context:
        missing = []
        road = None
        if "road" in self.layers:
            center = cell.centroid
            nearest = self.trees["road"].nearest(center)
            road = center.distance(self.layers["road"][int(nearest)][0])
        else:
            missing.append("road_distance_m")
        fractions: dict[str, float | None] = {}
        heights = []
        partial = False
        uses: dict[str, list[BaseGeometry]] = {}
        for kind in ("building", "vegetation", "land_use"):
            if kind not in self.layers:
                if kind != "land_use":
                    fractions[kind] = None
                    missing.append(kind + "_fraction")
                continue
            pieces = []
            for i in sorted(self.trees[kind].query(cell)):
                geom, p = self.layers[kind][int(i)]
                self.work += int(get_num_coordinates(geom))
                if self.work > 2_000_000:
                    raise SpatialError("OVERLAY_LIMIT", 413)
                piece = geom.intersection(cell)
                if piece.area <= 1e-8:
                    continue
                pieces.append(piece)
                if kind == "building":
                    if p.height_m is None:
                        partial = True
                    else:
                        heights.append(p.height_m)
                if p.category:
                    uses.setdefault(p.category, []).append(piece)
            if kind != "land_use":
                fractions[kind] = (
                    min(1.0, unary_union(pieces).area / cell.area) if pieces else 0.0
                )
        land = (
            min(uses, key=lambda k: (-unary_union(uses[k]).area, k)) if uses else None
        )
        if not land:
            missing.append("land_use")
        if partial or not heights:
            missing.append("building_heights")
        return Context(
            road_distance_m=road,
            building_fraction=fractions["building"],
            vegetation_fraction=fractions["vegetation"],
            land_use=land,
            max_known_height_m=max(heights, default=None),
            missing=missing,
        )


def parts(g: BaseGeometry) -> list[Polygon]:
    if isinstance(g, Polygon):
        return [g] if g.area > 1e-8 else []
    return [p for member in getattr(g, "geoms", ()) for p in parts(member)]


def compile_grid(raw: bytes, options: Options, max_cells: int = 10000) -> Bundle:
    region = parse(raw)
    x, y, right, top = region.boundary.bounds
    size = options.cell_size_m
    if options.sigma_m < size / 10:
        raise SpatialError("SIGMA_TOO_SMALL")
    rows = ceil((top - y - 1e-7) / size)
    columns = ceil((right - x - 1e-7) / size)
    if rows * columns > max_cells:
        raise SpatialError("CELL_LIMIT", 413)
    if rows * columns * int(get_num_coordinates(region.boundary)) > 5_000_000:
        raise SpatialError("CLIPPING_LIMIT", 413)
    digest = sha256(raw).hexdigest()
    env_id = uuid5(NAMESPACE_URL, "sonaris:v1:" + digest + options.model_dump_json())
    grid_id = uuid5(
        NAMESPACE_URL, f"clipped-v1:{region.crs}:{region.boundary.wkb_hex}:{size}"
    )
    inverse = Transformer.from_crs(region.crs, "EPSG:4326", always_xy=True)
    index = Index(region)
    cells: list[Cell] = []
    shapes = []
    for row in range(rows):
        for column in range(columns):
            tile = box(
                x + column * size,
                y + row * size,
                x + (column + 1) * size,
                y + (row + 1) * size,
            )
            clipped = sorted(
                parts(region.boundary.intersection(tile)),
                key=lambda p: (p.bounds, p.wkb),
            )
            if len(clipped) > 16 or len(cells) + len(clipped) > max_cells:
                raise SpatialError("CELL_LIMIT", 413)
            for n, p in enumerate(clipped):
                key = f"{row}:{column}:{n}"
                geographic = orient(reproject(p, inverse), sign=1.0)
                if not geographic.is_valid:
                    raise SpatialError("INVALID_CELL")
                cells.append(
                    Cell(
                        id=uuid5(grid_id, key),
                        key=key,
                        row=row,
                        column=column,
                        centroid_m=(p.centroid.x, p.centroid.y),
                        area_m2=p.area,
                        geometry={
                            "type": "Polygon",
                            "coordinates": [
                                [(coord[0], coord[1]) for coord in ring.coords]
                                for ring in (geographic.exterior, *geographic.interiors)
                            ],
                        },
                        context=index.context(p),
                    )
                )
                shapes.append(p)
    if not cells:
        raise SpatialError("EMPTY_GRID")
    graph, edges = build(
        cells, shapes, uuid5(env_id, "rook-context-v1"), options.sigma_m
    )
    source = region.source
    boundary = next(f for f in source.features if f.properties.kind == "boundary")

    env = Environment(
        id=env_id,
        name=options.name,
        source=source.source,
        license=source.license,
        synthetic=source.synthetic,
        attribution=options.attribution,
        projected_crs=region.crs,
        bounds_wgs84=shape(boundary.geometry.model_dump()).bounds,
        geometry_version=digest,
        cell_size_m=size,
        cell_count=len(cells),
        graph=graph,
        geometry_artifact_id=uuid5(env_id, "input"),
        export_artifact_id=uuid5(env_id, "export"),
    )
    return Bundle(environment=env, cells=cells, edges=edges)


def export(bundle: Bundle) -> bytes:
    return json.dumps(
        {
            "type": "FeatureCollection",
            "environment": bundle.environment.model_dump(mode="json"),
            "features": [
                {
                    "type": "Feature",
                    "id": str(c.id),
                    "geometry": c.geometry,
                    "properties": c.model_dump(mode="json", exclude={"geometry"}),
                }
                for c in bundle.cells
            ],
        },
        allow_nan=False,
        separators=(",", ":"),
    ).encode()
