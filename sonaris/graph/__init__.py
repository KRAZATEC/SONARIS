"""Sparse undirected contextual adjacency. No acoustic propagation model."""

from collections.abc import Sequence
from math import dist, exp
from typing import TYPE_CHECKING
from uuid import UUID

import numpy as np
from scipy.sparse import csr_matrix, diags
from scipy.sparse.csgraph import connected_components

if TYPE_CHECKING:
    from shapely.geometry import Polygon

from sonaris.geospatial import Cell, Edge, GraphInfo


def matrices(
    cells: Sequence[Cell], edges: Sequence[Edge]
) -> tuple[csr_matrix, csr_matrix]:
    index = {c.id: i for i, c in enumerate(cells)}
    rows = []
    cols = []
    data = []
    seen = set()
    if len(index) != len(cells):
        raise ValueError("Duplicate cell")
    for e in edges:
        if e.source >= e.target or (e.source, e.target) in seen:
            raise ValueError("Expected unique canonical edges")
        seen.add((e.source, e.target))
        rows.append(index[e.source])
        cols.append(index[e.target])
        data.append(e.weight)
    upper = csr_matrix(
        (data, (rows, cols)), shape=(len(cells), len(cells)), dtype=float
    )
    w = (upper + upper.T).tocsr()
    degree = np.asarray(w.sum(axis=1)).ravel()
    return w, (diags(degree) - w).tocsr()


def weight(a: Cell, b: Cell, sigma: float) -> float:
    first, second = a.context, b.context
    penalty = 0.0
    for x, y in [
        (first.building_fraction, second.building_fraction),
        (first.vegetation_fraction, second.vegetation_fraction),
    ]:
        if x is not None and y is not None:
            penalty += abs(x - y)
    if first.land_use and second.land_use and first.land_use != second.land_use:
        penalty += 1
    return exp(-0.5 * (dist(a.centroid_m, b.centroid_m) / sigma) ** 2 - penalty)


def build(
    cells: list[Cell], polygons: list["Polygon"], graph_id: UUID, sigma: float
) -> tuple[GraphInfo, list[Edge]]:
    tiles: dict[tuple[int, int], list[int]] = {}
    edges = []
    for i, cell in enumerate(cells):
        r, c = cell.row, cell.column
        for tile in ((r - 1, c), (r, c - 1)):
            for j in tiles.get(tile, []):
                if polygons[i].intersection(polygons[j]).length <= 1e-6:
                    continue
                other = cells[j]
                source, target = sorted((cell.id, other.id))
                edges.append(
                    Edge(
                        source=source, target=target, weight=weight(cell, other, sigma)
                    )
                )
        tiles.setdefault((r, c), []).append(i)
    w, _ = matrices(cells, edges)
    info = GraphInfo(
        id=graph_id,
        sigma_m=sigma,
        edge_count=len(edges),
        components=int(connected_components(w, directed=False, return_labels=False)),
        isolated=int(np.count_nonzero(w.getnnz(axis=1) == 0)),
    )
    return info, sorted(edges, key=lambda e: (e.source, e.target))
