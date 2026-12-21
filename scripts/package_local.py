"""Stage a private, hash-inventoried Studio kit from built artifacts only."""

import json
import shutil
import subprocess
import sys
import tomllib
from hashlib import sha256
from importlib.metadata import distributions
from pathlib import Path
from zipfile import ZipFile


def checksum(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def inventory() -> dict[str, object]:
    npm = {}
    for area in ("frontend", "contracts"):
        packages = json.loads(Path(area, "package-lock.json").read_bytes())["packages"]
        npm[area] = {
            k: {
                field: p.get(field)
                for field in ("version", "license", "dev", "integrity")
            }
            for k, p in packages.items()
            if k
        }
    python = {}
    for dist in distributions():
        meta = dist.metadata
        license_name = (
            meta.get("License-Expression") or meta.get("License") or "Review upstream"
        )
        python[meta["Name"]] = {
            "version": dist.version,
            "license_header": license_name.splitlines()[0][:150],
        }
    locked = tomllib.loads(Path("uv.lock").read_text(encoding="utf8"))
    return {
        "python_environment": python,
        "python_lock": {p["name"]: p["version"] for p in locked["package"]},
        "npm": npm,
        "hashes": {
            p: checksum(Path(p))
            for p in (
                "uv.lock",
                "frontend/package-lock.json",
                "contracts/package-lock.json",
                "contracts/openapi.json",
            )
        },
    }


def main(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=False)
    version = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf8"))[
        "project"
    ]["version"]
    wheel = Path(f"dist/sonaris-{version}-py3-none-any.whl")
    with ZipFile(wheel) as archive:
        if any(
            name.endswith((".sqlite3", ".wav", ".tflite", ".env", ".key"))
            for name in archive.namelist()
        ):
            raise ValueError("Unexpected asset")
        for member in (
            "backend/local.py",
            "sonaris/application/meridian.geojson",
            "sonaris/simulation/demo.json",
        ):
            archive.getinfo(member)
    shutil.copyfile(wheel, root / wheel.name)
    subprocess.run(
        [
            "uv",
            "export",
            "--locked",
            "--no-dev",
            "--extra",
            "studio",
            "--no-emit-project",
            "-o",
            str(root / "requirements.txt"),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    assets = Path("frontend/dist")
    (root / "studio/assets").mkdir(parents=True)
    shutil.copyfile(assets / "index.html", root / "studio/index.html")
    for path in (assets / "assets").iterdir():
        if path.suffix not in {".css", ".js"} or path.is_symlink():
            raise ValueError("Unexpected frontend asset")
        shutil.copyfile(path, root / "studio/assets" / path.name)
    for name in (
        "LICENSE",
        "docs/RELEASE.md",
        "docs/ASSETS.md",
        "docs/WORLD.md",
        "contracts/openapi.json",
    ):
        shutil.copy(name, root)
    report = inventory()
    (root / "dependencies.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf8"
    )
    with (root / "NOTICES.txt").open("w", encoding="utf8") as out:
        for directory in sorted(Path("frontend/node_modules").rglob("package.json")):
            meta = json.loads(directory.read_bytes())
            if not meta.get("name") or not meta.get("version"):
                continue
            for notice in sorted(directory.parent.iterdir()):
                if notice.is_file() and notice.stem.lower() in {
                    "license",
                    "licence",
                    "notice",
                    "copying",
                }:
                    print(meta["name"], meta["version"], notice.name, file=out)
                    print(notice.read_text(encoding="utf8", errors="replace"), file=out)
    hashes = {
        p.relative_to(root).as_posix(): checksum(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }
    (root / "SHA256.json").write_text(
        json.dumps(hashes, indent=2) + "\n", encoding="utf8"
    )
    output = shutil.make_archive(str(root), "zip", root)
    with ZipFile(output) as zipped:
        assert zipped.testzip() is None
        assert all(
            sha256(zipped.read(key)).hexdigest() == value
            for key, value in hashes.items()
        )
    print(len(hashes), checksum(Path(output)))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
