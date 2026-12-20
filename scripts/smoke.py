"""Probe the installed service over an ephemeral loopback socket."""

import json
import socket
import time
from threading import Thread
from urllib.request import ProxyHandler, build_opener

import uvicorn

from backend.app import create_app


def main() -> None:
    opener = build_opener(ProxyHandler({}))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(create_app(), log_level="warning"))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            for route, status in [("healthz", "ok"), ("readyz", "ready")]:
                url = f"http://127.0.0.1:{sock.getsockname()[1]}/api/v1/{route}"
                with opener.open(url, timeout=5) as response:
                    body = json.load(response)
                    print(route, response.status, body)
                    if response.status != 200 or body["status"] != status:
                        raise RuntimeError("Unexpected health response")
        finally:
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
