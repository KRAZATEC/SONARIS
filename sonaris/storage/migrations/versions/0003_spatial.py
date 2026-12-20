from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.execute("""CREATE TABLE environments(
        id TEXT PRIMARY KEY, name TEXT NOT NULL,
        geometry_artifact_id TEXT NOT NULL REFERENCES artifacts(id),
        export_artifact_id TEXT NOT NULL REFERENCES artifacts(id),
        geographic_crs TEXT NOT NULL CHECK(geographic_crs='EPSG:4326'),
        projected_crs TEXT NOT NULL, bounds TEXT NOT NULL, geometry_version TEXT NOT NULL,
        graph_id TEXT UNIQUE NOT NULL, metadata TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(id,graph_id))""")
    op.execute("""CREATE TABLE spatial_cells(
        environment_id TEXT NOT NULL REFERENCES environments(id),
        id TEXT NOT NULL, cell_key TEXT NOT NULL, grid_version TEXT NOT NULL,
        x_m REAL NOT NULL, y_m REAL NOT NULL, geometry TEXT NOT NULL, context TEXT NOT NULL,
        area_m2 REAL NOT NULL CHECK(area_m2>0), ordinal INTEGER NOT NULL,
        PRIMARY KEY(environment_id,id), UNIQUE(environment_id,cell_key),
        UNIQUE(environment_id,ordinal))""")
    op.execute("""CREATE TABLE spatial_edges(
        environment_id TEXT NOT NULL, graph_id TEXT NOT NULL,
        source_id TEXT NOT NULL, target_id TEXT NOT NULL CHECK(target_id>source_id),
        weight REAL NOT NULL CHECK(weight>0 AND weight<=1),
        PRIMARY KEY(graph_id,source_id,target_id),
        FOREIGN KEY(environment_id,graph_id) REFERENCES environments(id,graph_id),
        FOREIGN KEY(environment_id,source_id) REFERENCES spatial_cells(environment_id,id),
        FOREIGN KEY(environment_id,target_id) REFERENCES spatial_cells(environment_id,id))""")
    op.execute(
        "ALTER TABLE recordings ADD COLUMN longitude REAL CHECK(longitude>=-180 AND longitude<=180)"
    )
    op.execute(
        "ALTER TABLE recordings ADD COLUMN latitude REAL CHECK(latitude>=-90 AND latitude<=90)"
    )
    op.execute("CREATE INDEX recording_cells ON recordings(environment_id,location_id)")
