from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.execute("""CREATE TABLE sampling_runs(
        id TEXT PRIMARY KEY,reconstruction_id TEXT NOT NULL REFERENCES reconstructions(id) ON DELETE CASCADE,
        candidate_hash TEXT NOT NULL,budget REAL NOT NULL CHECK(budget>0),policy TEXT NOT NULL,
        seed INTEGER NOT NULL,ranking TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    op.execute("""CREATE TABLE experiment_runs(
        id TEXT PRIMARY KEY,seed INTEGER NOT NULL,split_hash TEXT NOT NULL,manifest TEXT NOT NULL,
        metrics TEXT NOT NULL,runtime_s REAL NOT NULL CHECK(runtime_s>=0),created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
