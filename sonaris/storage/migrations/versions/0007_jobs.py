from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.execute("""CREATE TABLE jobs(
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, version TEXT NOT NULL, fingerprint TEXT NOT NULL,
        payload TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN
        ('queued','running','succeeded','failed','cancelled')),
        owner TEXT, expires REAL, heartbeat REAL, attempts INTEGER NOT NULL DEFAULT 0,
        result TEXT, error TEXT, created REAL NOT NULL, updated REAL NOT NULL)""")
    op.execute(
        "CREATE UNIQUE INDEX current_input ON jobs(fingerprint) WHERE status IN ('queued','running','succeeded')"
    )
    op.execute(
        "CREATE UNIQUE INDEX single_worker ON jobs(status) WHERE status='running'"
    )
    op.execute(
        "CREATE TABLE worker(id INTEGER PRIMARY KEY CHECK(id=1),owner TEXT,expires REAL,ml INTEGER)"
    )
    op.execute(
        "CREATE TABLE retries(key TEXT PRIMARY KEY,fingerprint TEXT NOT NULL,operation TEXT NOT NULL)"
    )
    op.execute("""CREATE TABLE experiment_files(
        id TEXT PRIMARY KEY, experiment_id TEXT UNIQUE REFERENCES experiment_runs(id),
        sha256 TEXT NOT NULL, content BLOB NOT NULL)""")
    op.execute("""CREATE TABLE spectra(
        recording_id TEXT PRIMARY KEY REFERENCES recordings(id) ON DELETE CASCADE,
        data TEXT NOT NULL)""")
