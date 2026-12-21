"""Serve the compiled studio and API on one origin with a single leased worker."""

import argparse
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend.app import create_app
from sonaris.application import queue, worker
from sonaris.config import Settings, checked
from sonaris.storage import initialize


def application(directory: Path) -> FastAPI:
    root = checked(directory.absolute())
    if not checked(root / "index.html").is_file():
        raise ValueError("Build the Studio first (npm --prefix frontend run build)")
    app = create_app()
    app.mount("/", StaticFiles(directory=root, html=True))
    return app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--studio", type=Path, default=Path("frontend/dist"))
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--container", action="store_true", help="For isolated Compose network only"
    )
    args = parser.parse_args()
    app = application(args.studio)
    settings = Settings.load()
    initialize(settings)
    owner = uuid4()
    if not queue.register(settings, owner, worker.available(settings)):
        raise SystemExit("Worker already active. Use a separate workspace.")
    stop = Event()
    thread = Thread(
        target=worker.serve, args=(settings,), kwargs={"owner": owner, "stop": stop}
    )
    thread.start()
    try:
        uvicorn.run(
            app,
            host="0.0.0.0" if args.container else "127.0.0.1",
            port=args.port,
            access_log=False,
            proxy_headers=False,
        )
    finally:
        stop.set()
        thread.join()


if __name__ == "__main__":
    main()
