from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.execute("""CREATE TABLE models (
        id TEXT PRIMARY KEY, adapter TEXT NOT NULL, version TEXT NOT NULL,
        sha256 TEXT NOT NULL, taxonomy_hash TEXT NOT NULL, license TEXT NOT NULL,
        metadata TEXT NOT NULL)""")
    op.execute("""CREATE TABLE artifacts (
        id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, size INTEGER NOT NULL CHECK(size>0),
        media_type TEXT NOT NULL, relative_path TEXT UNIQUE NOT NULL, retention TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    op.execute("""CREATE TABLE recordings (
        id TEXT PRIMARY KEY, schema_version INTEGER NOT NULL DEFAULT 1,
        environment_id TEXT, location_id TEXT, observed_at_utc TEXT, device_tag TEXT,
        sha256 TEXT NOT NULL, duration_ms INTEGER NOT NULL CHECK(duration_ms>0),
        calibrated INTEGER NOT NULL DEFAULT 0, retention TEXT NOT NULL,
        artifact_id TEXT REFERENCES artifacts(id), model_id TEXT REFERENCES models(id),
        metadata TEXT NOT NULL, features TEXT NOT NULL, grouping_config TEXT NOT NULL,
        created_at TEXT NOT NULL)""")
    op.execute("""CREATE TABLE segments (
        id TEXT PRIMARY KEY, recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
        start_ms INTEGER NOT NULL CHECK(start_ms>=0), end_ms INTEGER NOT NULL CHECK(end_ms>start_ms),
        preprocessing TEXT NOT NULL, raw_scores TEXT NOT NULL,
        UNIQUE(recording_id,start_ms,end_ms))""")
    op.execute("""CREATE TABLE observations (
        segment_id TEXT NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
        class_id TEXT NOT NULL, score REAL NOT NULL CHECK(score BETWEEN 0 AND 1),
        model_id TEXT NOT NULL REFERENCES models(id), score_kind TEXT NOT NULL,
        provenance_kind TEXT NOT NULL, quality_flags TEXT NOT NULL,
        PRIMARY KEY(segment_id,class_id,model_id))""")
