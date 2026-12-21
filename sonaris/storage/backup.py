"""Offline snapshot of SQLite and only the artifact IDs it references."""

import json
import sqlite3
import time
from contextlib import closing
from hashlib import file_digest
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from uuid import UUID

from sonaris.acoustic.models import HASH, MODEL_ID
from sonaris.config import Settings, checked


def digest(path: Path) -> str:
    with checked(path).open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def inventory(path: Path) -> dict[str, str]:
    with closing(sqlite3.connect(checked(path).as_uri() + "?mode=ro", uri=True)) as db:
        if (
            db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
            or db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("Invalid database")
        if (
            db.execute(
                "SELECT 1 FROM jobs WHERE status IN ('queued','running')"
            ).fetchone()
            or db.execute(
                "SELECT 1 FROM worker WHERE expires>?", (time.time(),)
            ).fetchone()
        ):
            raise ValueError("Stop worker and drain queue")
        return {
            str(UUID(aid)): sha
            for aid, sha in db.execute("SELECT id,sha256 FROM artifacts")
        }


def transfer(src: Settings, dest: Settings, restoring: bool) -> int:
    if (
        dest.root.exists()
        or src.root in dest.root.parents
        or dest.root in src.root.parents
    ):
        raise ValueError("Use a new independent directory")
    dest.root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.root.parent) as temp:
        stage = Settings(root=Path(temp) / "snapshot")
        stage.root.mkdir()
        if restoring:
            manifest = json.loads(checked(src.root / "checksums.json").read_bytes())
            if digest(src.database) != manifest["sonaris.sqlite3"]:
                raise ValueError("Database checksum")
            copyfile(src.database, stage.database)
        else:
            with (
                closing(
                    sqlite3.connect(src.database.as_uri() + "?mode=ro", uri=True)
                ) as source,
                closing(sqlite3.connect(stage.database)) as target,
            ):
                source.backup(target)
                target.execute("DELETE FROM worker")
                target.commit()
        files = inventory(stage.database)
        if src.artifact(str(MODEL_ID)).exists():
            files[str(MODEL_ID)] = HASH
        checks = {"sonaris.sqlite3": digest(stage.database)}
        (stage.root / "artifacts").mkdir()
        for aid, sha in files.items():
            copyfile(src.artifact(aid), stage.artifact(aid))
            if digest(stage.artifact(aid)) != sha:
                raise ValueError("Artifact checksum")
            checks["artifacts/" + aid] = sha
        if restoring:
            if manifest != checks:
                raise ValueError("Inventory mismatch")
        else:
            (stage.root / "checksums.json").write_text(
                json.dumps(checks, sort_keys=True), encoding="utf8"
            )
        stage.root.rename(dest.root)
        return len(checks)


def backup(settings: Settings, directory: Path) -> int:
    inventory(settings.database)
    return transfer(settings, Settings(root=directory), False)


def restore(settings: Settings, directory: Path) -> int:
    return transfer(Settings(root=directory), settings, True)
