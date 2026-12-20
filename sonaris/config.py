import os
from pathlib import Path, PureWindowsPath
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


def checked(path: Path) -> Path:
    for part in (path, *path.parents):
        if part.is_symlink() or part.is_junction():
            raise ValueError("Linked paths are unsupported")
    return path


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    root: Path
    max_cells: int = Field(default=10000, ge=1, le=10000)
    max_bytes: int = Field(default=50_000_000, ge=1, le=50_000_000)
    max_seconds: int = Field(default=120, ge=1, le=120)

    @field_validator("root", mode="before")
    @classmethod
    def local_directory(cls, raw: object) -> Path:
        if not isinstance(raw, (str, Path)) or not str(raw).strip():
            raise ValueError("Expected a nonempty path")
        name = str(raw)
        path = Path(name)
        win = PureWindowsPath(name)
        if (
            "\0" in name
            or ".." in win.parts
            or name.startswith(("\\", "//"))
            or (win.drive and not path.is_absolute())
            or any(
                ":" in part
                or part.endswith((" ", "."))
                or PureWindowsPath(part).is_reserved()
                for part in win.parts
                if part != win.anchor
            )
        ):
            raise ValueError("Unsafe data directory")
        root = checked(path.absolute())
        if root == root.parent or (root.exists() and not root.is_dir()):
            raise ValueError("Expected a dedicated directory")
        return root

    @classmethod
    def load(cls) -> "Settings":
        return cls.model_validate(
            {
                "root": os.getenv("SONARIS_DATA_ROOT", "data"),
                "max_cells": os.getenv("SONARIS_MAX_CELLS", "10000"),
                "max_bytes": os.getenv("SONARIS_MAX_BYTES", "50000000"),
                "max_seconds": os.getenv("SONARIS_MAX_SECONDS", "120"),
            }
        )

    @property
    def database(self) -> Path:
        db = checked(self.root / "sonaris.sqlite3")
        for suffix in ("-wal", "-shm", "-journal"):
            checked(db.with_name(db.name + suffix))
        return db

    def artifact(self, artifact_id: str) -> Path:
        if str(UUID(artifact_id)) != artifact_id:
            raise ValueError("Expected canonical UUID")
        return checked(self.root / "artifacts" / artifact_id)
