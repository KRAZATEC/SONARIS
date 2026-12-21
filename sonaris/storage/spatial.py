"""Persistence of immutable grids, graphs and optional recording locations."""

import json
from hashlib import sha256
from uuid import UUID

from sqlalchemy import Connection

from sonaris.config import Settings
from sonaris.geospatial import (
    MAX_OUTPUT,
    Assignment,
    Bundle,
    Cell,
    Context,
    Edge,
    Environment,
    Location,
    Options,
    SpatialError,
)
from sonaris.storage import engine_for, publish, transaction


def environment(settings: Settings, eid: UUID) -> Environment:
    with engine_for(settings).connect() as db:
        item = db.exec_driver_sql(
            "SELECT metadata FROM environments WHERE id=?", (str(eid),)
        ).scalar_one_or_none()
        if item is None:
            raise SpatialError("ENVIRONMENT_NOT_FOUND", 404)
        return Environment.model_validate_json(item)


def import_environment(
    settings: Settings, raw: bytes, options: Options, *, key: str | None = None
) -> Environment:
    try:
        from shapely.errors import GEOSException

        from sonaris.geospatial.grid import compile_grid, export
    except ImportError as exc:
        raise SpatialError("GEOSPATIAL_UNAVAILABLE", 503) from exc
    try:
        bundle = compile_grid(raw, options, settings.max_cells)
        geojson = export(bundle)
    except GEOSException as exc:
        raise SpatialError("INVALID_TOPOLOGY") from exc
    if len(geojson) > MAX_OUTPUT:
        raise SpatialError("EXPORT_LIMIT", 413)
    env = bundle.environment
    eid = str(env.id)
    files = []
    try:
        with transaction(settings) as db:
            run = db.exec_driver_sql
            from sonaris.application.queue import retry

            retry(
                db,
                key,
                "environment:"
                + sha256(raw + options.model_dump_json().encode()).hexdigest(),
                eid,
            )
            prior = run(
                "SELECT metadata FROM environments WHERE id=?", (eid,)
            ).scalar_one_or_none()
            if prior is not None:
                return Environment.model_validate_json(prior)
            for aid, data in [
                (env.geometry_artifact_id, raw),
                (env.export_artifact_id, geojson),
            ]:
                path = settings.artifact(str(aid))
                if path.exists():
                    raise SpatialError("ARTIFACT_CONFLICT", 409)
                publish(path, data)
                files.append(path)
                run(
                    """INSERT INTO artifacts(id,sha256,size,media_type,relative_path,retention)
                    VALUES (?,?,?,'application/geo+json',?,'environment')""",
                    (
                        str(aid),
                        sha256(data).hexdigest(),
                        len(data),
                        path.relative_to(settings.root).as_posix(),
                    ),
                )
            run(
                """INSERT INTO environments(id,name,geometry_artifact_id,export_artifact_id,geographic_crs,projected_crs,bounds,geometry_version,graph_id,metadata)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (
                    eid,
                    env.name,
                    str(env.geometry_artifact_id),
                    str(env.export_artifact_id),
                    env.geographic_crs,
                    env.projected_crs,
                    json.dumps(env.bounds_wgs84),
                    env.geometry_version,
                    str(env.graph.id),
                    env.model_dump_json(),
                ),
            )
            run(
                "INSERT INTO spatial_cells VALUES(?,?,?,?,?,?,?,?,?,?)",
                [
                    (
                        eid,
                        str(c.id),
                        c.key,
                        env.grid_version,
                        *c.centroid_m,
                        json.dumps(c.geometry),
                        c.context.model_dump_json(),
                        c.area_m2,
                        i,
                    )
                    for i, c in enumerate(bundle.cells)
                ],
            )
            if bundle.edges:
                run(
                    "INSERT INTO spatial_edges VALUES(?,?,?,?,?)",
                    [
                        (eid, str(env.graph.id), str(e.source), str(e.target), e.weight)
                        for e in bundle.edges
                    ],
                )
    except BaseException:
        for path in files:
            path.unlink(missing_ok=True)
        raise
    return env


def cells(settings: Settings, eid: UUID, offset: int, limit: int) -> list[Cell]:
    with engine_for(settings).connect() as db:
        rows = db.exec_driver_sql(
            """SELECT id,cell_key,x_m,y_m,geometry,context,area_m2
          FROM spatial_cells WHERE environment_id=? ORDER BY ordinal LIMIT ? OFFSET ?""",
            (str(eid), limit, offset),
        )
        result = []
        for cid, key, x, y, geometry, context, area in rows:
            r, c, _ = key.split(":")
            result.append(
                Cell(
                    id=UUID(cid),
                    key=key,
                    row=int(r),
                    column=int(c),
                    centroid_m=(x, y),
                    area_m2=area,
                    geometry=json.loads(geometry),
                    context=Context.model_validate_json(context),
                )
            )
        return result


def edges(settings: Settings, gid: UUID, offset: int, limit: int) -> list[Edge]:
    with engine_for(settings).connect() as db:
        return [
            Edge(source=UUID(a), target=UUID(b), weight=w)
            for a, b, w in db.exec_driver_sql(
                "SELECT source_id,target_id,weight FROM spatial_edges WHERE graph_id=? ORDER BY source_id,target_id LIMIT ? OFFSET ?",
                (str(gid), limit, offset),
            )
        ]


def load(settings: Settings, eid: UUID) -> Bundle:
    env = environment(settings, eid)
    return Bundle(
        environment=env,
        cells=cells(settings, eid, 0, env.cell_count),
        edges=edges(settings, env.graph.id, 0, env.graph.edge_count),
    )


def artifact(settings: Settings, aid: UUID) -> bytes:
    with engine_for(settings).connect() as db:
        row = db.exec_driver_sql(
            """SELECT size,sha256 FROM artifacts WHERE id=? AND retention='environment'
        AND media_type='application/geo+json'""",
            (str(aid),),
        ).first()
    if row is None:
        raise SpatialError("ARTIFACT_NOT_FOUND", 404)
    try:
        path = settings.artifact(str(aid))
        if (
            not 0 < row[0] <= MAX_OUTPUT
            or not path.is_file()
            or path.stat().st_size != row[0]
        ):
            raise SpatialError("ARTIFACT_DAMAGED", 409)
        with path.open("rb") as f:
            data = f.read(row[0] + 1)
        if sha256(data).hexdigest() != row[1]:
            raise SpatialError("ARTIFACT_DAMAGED", 409)
        return data
    except (ValueError, OSError) as exc:
        raise SpatialError("ARTIFACT_UNAVAILABLE", 409) from exc


def locate(settings: Settings, location: Location) -> Assignment:
    env = environment(settings, location.environment_id)
    result = Assignment(**location.model_dump())
    if location.longitude is None or location.latitude is None:
        return result
    try:
        from pyproj import Transformer
        from shapely.geometry import Point, shape

        from sonaris.geospatial.importer import reproject
    except ImportError as exc:
        raise SpatialError("GEOSPATIAL_UNAVAILABLE", 503) from exc
    lon, lat = location.longitude, location.latitude
    west, south, east, north = env.bounds_wgs84
    if not (west - 0.01 <= lon <= east + 0.01 and south - 0.01 <= lat <= north + 0.01):
        raise SpatialError("OUTSIDE_ENVIRONMENT")
    project = Transformer.from_crs("EPSG:4326", env.projected_crs, always_xy=True)
    point = Point(project.transform(lon, lat))
    radius = env.cell_size_m + 1e-5
    with engine_for(settings).connect() as db:
        candidates = db.exec_driver_sql(
            """SELECT id,geometry FROM spatial_cells WHERE environment_id=?
           AND x_m BETWEEN ? AND ? AND y_m BETWEEN ? AND ? ORDER BY ordinal""",
            (
                str(env.id),
                point.x - radius,
                point.x + radius,
                point.y - radius,
                point.y + radius,
            ),
        )
        for cid, geometry in candidates:
            polygon = reproject(shape(json.loads(geometry)), project)
            if polygon.distance(point) <= 1e-5:
                result.cell_id = UUID(cid)
                return result
    raise SpatialError("OUTSIDE_ENVIRONMENT")


def assign(db: Connection, rid: UUID, location: Assignment) -> None:
    if (
        db.exec_driver_sql(
            "UPDATE recordings SET environment_id=?,location_id=?,longitude=?,latitude=? WHERE id=?",
            (
                str(location.environment_id),
                str(location.cell_id) if location.cell_id else None,
                location.longitude,
                location.latitude,
                str(rid),
            ),
        ).rowcount
        != 1
    ):
        raise SpatialError("RECORDING_NOT_FOUND", 404)
