"""Exercise real inference on a local WAV and reload through a fresh app."""

import socket
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from uuid import uuid4

import httpx
import uvicorn

from backend.app import create_app
from sonaris.acoustic.models import HASH
from sonaris.application import queue, worker
from sonaris.config import Settings
from sonaris.storage.audio import Result


@contextmanager
def service() -> Iterator[httpx.Client]:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(create_app(), log_level="warning"))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.05)
            with httpx.Client(
                base_url=f"http://127.0.0.1:{sock.getsockname()[1]}/api/v1/",
                timeout=240,
                trust_env=False,
            ) as client:
                yield client
        finally:
            server.should_exit = True
            thread.join(5)


def main(path: Path) -> None:
    with service() as client:
        response = client.post(
            "recordings", files={"file": ("tone.wav", path.read_bytes())}
        )
        print("upload", response.status_code)
        rid = response.raise_for_status().json()["recording_id"]
        route = f"recordings/{rid}"
        settings = Settings.load()
        owner = uuid4()
        assert worker.available(settings) and queue.register(settings, owner, True)
        response = client.post(route + "/analyze", json={"synthetic_input": True})
        print("analysis", response.status_code)
        jid = response.raise_for_status().json()["job_id"]
        worker.serve(settings, once=True, owner=owner)
        assert (
            client.get("jobs/" + jid).raise_for_status().json()["status"] == "succeeded"
        )
        result = Result.model_validate(
            client.get(route + "/observations").raise_for_status().json()
        )
        print(
            rid,
            result.model.sha256,
            [(f.start_ms, f.end_ms, len(f.raw)) for f in result.frames],
        )
        assert result.model.sha256 == HASH and result.artifact_id is None
        assert result.metadata.input_origin == "synthetic"
        assert result.frames and all(len(f.raw) == 521 for f in result.frames)
    with service() as client:
        response = client.get(route + "/observations")
        print("reload", response.status_code)
        assert Result.model_validate(response.raise_for_status().json()) == result
        print("revision", client.get("readyz").raise_for_status().json()["revision"])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
