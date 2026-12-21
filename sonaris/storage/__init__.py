import os
import shutil
import sqlite3
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal
from uuid import UUID

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from pydantic import BaseModel
from sqlalchemy import URL, Connection, Engine, create_engine
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.pool import NullPool

from sonaris.config import Settings, checked


@contextmanager
def transaction(settings: Settings) -> Iterator[Connection]:
    # A killed Windows writer can leave the WAL mapping briefly locked.
    opened = False
    for attempt in range(3):
        try:
            with engine_for(settings).begin() as db:
                db.exec_driver_sql("PRAGMA foreign_keys=ON")
                db.exec_driver_sql("BEGIN IMMEDIATE")
                opened = True
                yield db
                return
        except OperationalError as exc:
            if (
                opened
                or attempt == 2
                or getattr(exc.orig, "sqlite_errorcode", None)
                != sqlite3.SQLITE_IOERR_TRUNCATE
            ):
                raise
            time.sleep(0.2)


def publish(path: Path, content: bytes) -> None:
    checked(path).parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=f".stage-{path.name}-", delete=False
    ) as f:
        temp = Path(f.name)
        try:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(temp, checked(path))
        finally:
            f.close()
            temp.unlink(missing_ok=True)


class Diagnostics(BaseModel):
    schema_version: Literal[1] = 1
    status: Literal["ready", "uninitialized", "unavailable"]
    revision: str | None = None
    free_bytes: int | None = None


def migrations() -> Config:
    config = Config()
    config.set_main_option(
        "script_location",
        str(Path(__file__).with_name("migrations")).replace("%", "%%"),
    )
    return config


def engine_for(settings: Settings, *, create: bool = False) -> Engine:
    mode = "rwc" if create else "rw"
    url = URL.create(
        "sqlite",
        database=settings.database.as_uri(),
        query={"uri": "true", "mode": mode},
    )
    return create_engine(
        url, poolclass=NullPool, hide_parameters=True, connect_args={"timeout": 5}
    )


def initialize(settings: Settings) -> None:
    settings.root.mkdir(parents=True, exist_ok=True)
    with engine_for(settings, create=True).connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        if conn.exec_driver_sql("PRAGMA journal_mode=WAL").scalar() != "wal":
            raise RuntimeError("WAL unavailable")
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        config = migrations()
        config.attributes["connection"] = conn
        command.upgrade(config, "head")
        conn.commit()


def diagnose(settings: Settings) -> Diagnostics:
    try:
        if not settings.database.exists():
            return Diagnostics(status="uninitialized")
        free = shutil.disk_usage(settings.root).free
        with engine_for(settings).connect() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            revision = conn.exec_driver_sql(
                "SELECT version_num FROM alembic_version"
            ).scalar_one()
            UUID(conn.exec_driver_sql("SELECT id FROM workspace").scalar_one())
            ready = (
                free > 0
                and revision
                == ScriptDirectory.from_config(migrations()).get_current_head()
                and conn.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
            )
            return Diagnostics(
                status="ready" if ready else "unavailable",
                revision=revision,
                free_bytes=free,
            )
    except (OSError, ValueError, SQLAlchemyError, TypeError, AttributeError):
        return Diagnostics(status="unavailable")
