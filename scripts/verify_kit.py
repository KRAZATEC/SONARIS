"""Run from the extracted kit with its isolated interpreter (python -I)."""

import json
import os
import socket
import subprocess
import sys
import time
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from sonaris.sdk import Local


def main() -> None:
    entries = json.loads(Path("SHA256.json").read_bytes())
    for name, expected in entries.items():
        if sha256(Path(name).read_bytes()).hexdigest() != expected:
            raise ValueError("Kit hash mismatch")
    with TemporaryDirectory() as folder:
        os.environ["SONARIS_DATA_ROOT"] = folder
        sdk = Local()
        sdk.init()
        print(sdk.demo(41).provenance)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        proc = subprocess.Popen(
            [
                sys.executable,
                "-I",
                "-m",
                "backend.local",
                "--studio",
                "studio",
                "--port",
                str(port),
            ]
        )
        try:
            base = f"http://127.0.0.1:{port}"
            opener = build_opener(ProxyHandler({}))

            def fetch(path: str, post: bool = False) -> bytes:
                with opener.open(
                    Request(base + path, data=b"" if post else None), timeout=90
                ) as response:
                    return bytes(response.read())

            for _ in range(180):
                if proc.poll() is not None:
                    raise RuntimeError("Launcher exited")
                try:
                    if json.loads(fetch("/api/v1/readyz"))["services"][
                        "worker_available"
                    ]:
                        break
                except URLError:
                    pass
                time.sleep(0.5)
            else:
                raise TimeoutError("Worker not ready")
            assert b"/assets/" in fetch("/")
            demo = json.loads(fetch(f"/api/v1/studio/demo/{uuid4()}", True))
            assert len(demo["stations"]) == 24
            assert len(json.loads(fetch("/api/v1/world"))["receivers"]) == 432
            print("Studio, SDK, worker, demo and world OK")
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=30)


if __name__ == "__main__":
    main()
