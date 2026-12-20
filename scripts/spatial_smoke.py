"""Exercise import and reload via separate local service instances."""

from pathlib import Path
from time import perf_counter

from audio_smoke import service

from sonaris.config import Settings
from sonaris.geospatial import Environment
from sonaris.graph import matrices
from sonaris.storage.spatial import load


def main() -> None:
    raw = Path("fixtures/neighbourhood.geojson").read_bytes()
    with service() as client:
        start = perf_counter()
        response = client.post(
            "environments",
            content=raw,
            headers={"Content-Type": "application/geo+json"},
            params={"name": "Synthetic", "attribution": "SONARIS"},
        )
        print("import", response.status_code, round(perf_counter() - start, 3), "s")
        env = Environment.model_validate(response.raise_for_status().json())
    with service() as client:
        route = f"environments/{env.id}"
        assert (
            Environment.model_validate(client.get(route).raise_for_status().json())
            == env
        )
        for kind, count in [("cells", env.cell_count), ("edges", env.graph.edge_count)]:
            pages = [
                client.get(f"{route}/{kind}", params={"offset": i, "limit": 500})
                .raise_for_status()
                .json()
                for i in range(0, count, 500)
            ]
            assert sum(map(len, pages)) == count
        assert (
            client.get(f"artifacts/{env.geometry_artifact_id}")
            .raise_for_status()
            .content
            == raw
        )
        result = client.get(f"artifacts/{env.export_artifact_id}").raise_for_status()
        assert len(result.json()["features"]) == env.cell_count == 1600
        print("export", result.status_code, len(result.content), "bytes")
    bundle = load(Settings.load(), env.id)
    w, laplacian = matrices(bundle.cells, bundle.edges)
    assert (w - w.T).nnz == 0 and w.nnz == 6240
    assert abs(laplacian.sum(axis=1)).max() < 1e-12
    print(env.id, env.projected_crs, env.graph.model_dump_json())
    print(
        sum(c.area_m2 for c in bundle.cells),
        "m2",
        w.nnz,
        "adjacency entries",
        laplacian.nnz,
        "L entries",
    )


if __name__ == "__main__":
    main()
