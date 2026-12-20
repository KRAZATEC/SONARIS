"""Run the stored synthetic-input example and check all results after restart."""

import json
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from audio_smoke import service

from sonaris.inference import Manifest, Page
from sonaris.inference.field import unpack


def main() -> None:
    request = {
        "environment_id": "59b0dc79-6e4a-5b08-a7eb-73d76facd849",
        "config": json.loads(Path("fixtures/reconstruction.json").read_bytes()),
        "seed": 31,
    }
    with service() as client:
        response = client.post("reconstructions", json=request)
        print("POST", response.status_code)
        manifest = Manifest.model_validate(response.raise_for_status().json())
        assert manifest.recordings > 0
        route = f"reconstructions/{manifest.run_id}"
    with service() as client:
        data = client.get(route + "/artifact").raise_for_status().content
        assert sha256(data).hexdigest() == manifest.artifact_sha256
        rows = unpack(data, 0, manifest.cell_count)
        assert len(rows) == manifest.cell_count
        for start in range(0, len(rows), 500):
            params = {"offset": start, "limit": 500}
            page = Page.model_validate(
                client.get(route, params=params).raise_for_status().json()
            )
            assert page.manifest == manifest and page.cells == rows[start : start + 500]
            layer = (
                client.get(route + "/uncertainty", params=params)
                .raise_for_status()
                .json()
            )
            assert [(UUID(c["cell_id"]), c["uncertainty"]) for c in layer["cells"]] == [
                (p.cell_id, p.uncertainty) for p in page.cells
            ]
        print(
            "verified",
            manifest.run_id,
            len(rows),
            "cells,",
            manifest.supported,
            "supported,",
            len(data),
            "bytes",
        )


if __name__ == "__main__":
    main()
