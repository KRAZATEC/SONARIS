"""Playwright only. Never start against a personal workspace."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import uvicorn

from backend.app import create_app
from sonaris.acoustic.models import MODEL_ID, verified
from sonaris.application.worker import serve
from sonaris.config import Settings
from sonaris.storage import initialize, publish

if __name__ == "__main__":
    with TemporaryDirectory(prefix="sonaris-studio-") as root:
        os.environ["SONARIS_DATA_ROOT"] = root
        settings = Settings.load()
        initialize(settings)
        source = os.environ.get("SONARIS_TEST_MODEL")
        if source:
            publish(settings.artifact(str(MODEL_ID)), verified(Path(source)))
        Thread(target=serve, args=(settings,), daemon=True).start()
        uvicorn.run(create_app(), host="127.0.0.1", port=8127, access_log=False)
