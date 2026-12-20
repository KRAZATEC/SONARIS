from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("""CREATE TABLE reconstructions(
        id TEXT PRIMARY KEY,environment_id TEXT NOT NULL REFERENCES environments(id),
        graph_id TEXT NOT NULL REFERENCES environments(graph_id),grid_version TEXT NOT NULL,
        algorithm TEXT NOT NULL,class_id TEXT NOT NULL,start_utc TEXT NOT NULL,end_utc TEXT NOT NULL,
        seed INTEGER NOT NULL,manifest TEXT NOT NULL,artifact_id TEXT UNIQUE NOT NULL REFERENCES artifacts(id))""")
    op.execute("""CREATE TABLE reconstruction_sources(
        run_id TEXT NOT NULL REFERENCES reconstructions(id) ON DELETE CASCADE,
        recording_id TEXT NOT NULL REFERENCES recordings(id),
        source TEXT NOT NULL,PRIMARY KEY(run_id,recording_id))""")
    op.execute("CREATE INDEX runs_by_recording ON reconstruction_sources(recording_id)")
