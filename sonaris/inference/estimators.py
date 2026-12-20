"""Transductive fit on a fixed grid. Only training labels enter this module."""

import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

import numpy as np
from numpy.typing import NDArray
from scipy.linalg import cho_solve, cholesky, solve_triangular
from scipy.sparse import csr_matrix, diags
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import MatrixRankWarning, spsolve
from scipy.spatial.distance import cdist
from sklearn.ensemble import GradientBoostingRegressor

from sonaris.contracts import ProvenanceKind, UncertaintyKind
from sonaris.geospatial import Bundle, Cell
from sonaris.graph import matrices

from . import Diagnostics, InferenceError, Method, Parameters, Prediction, Sample

type Vector = NDArray[np.float64]


@dataclass(frozen=True)
class Fitted:
    cells: tuple[Prediction, ...]
    diagnostics: Diagnostics

    def predict(self, ids: Sequence[UUID] | None = None) -> list[Prediction]:
        if ids is None:
            return list(self.cells)
        lookup = {p.cell_id: p for p in self.cells}
        return [lookup[i] for i in ids]


def solve_graph(
    laplacian: csr_matrix, counts: Vector, targets: Vector, strength: float
) -> tuple[Vector, float]:
    """Solve one evidenced component, without a ridge or dense inverse."""
    system = diags(counts) + strength * laplacian
    rhs = counts * targets
    with warnings.catch_warnings():
        warnings.simplefilter("error", MatrixRankWarning)
        try:
            solution = np.asarray(spsolve(system.tocsr(), rhs), dtype=float)
        except (MatrixRankWarning, RuntimeError) as exc:
            raise InferenceError("GRAPH_SOLVER_FAILED") from exc
    residual = float(
        np.linalg.norm(system @ solution - rhs) / max(1.0, np.linalg.norm(rhs))
    )
    if (
        not np.isfinite(residual)
        or residual > 1e-8
        or np.any(solution < -1e-7)
        or np.any(solution > 1 + 1e-7)
    ):
        raise InferenceError("GRAPH_RESIDUAL_FAILED")
    return solution, residual


def gp(
    train: Vector, y: Vector, weights: Vector, queries: Vector, params: Parameters
) -> tuple[Vector, Vector]:
    if len(train) > params.gp_cap:
        raise InferenceError("GP_CAP_EXCEEDED")

    def kernel(a: Vector, b: Vector) -> Vector:
        return np.asarray(
            0.25**2 * np.exp(-cdist(a, b, "sqeuclidean") / (2 * params.length_m**2)),
            dtype=float,
        )

    gram = kernel(train, train) + np.diag(params.noise_sd**2 / weights + 1e-10)
    factor = cholesky(gram, lower=True)
    alpha = cho_solve((factor, True), y - 0.5)
    mean = np.empty(len(queries))
    sd = np.empty(len(queries))
    for start in range(0, len(queries), 256):
        batch = slice(start, start + 256)
        cross = kernel(train, queries[batch])
        mean[batch] = 0.5 + cross.T @ alpha
        projected = solve_triangular(factor, cross, lower=True)
        sd[batch] = np.sqrt(np.maximum(0.0, 0.25**2 - np.sum(projected**2, axis=0)))
    return mean, sd


def contextual(
    cells: list[Cell], train: list[int], y: Vector, weights: Vector, seed: int
) -> Vector:
    # Vocabulary is learned from training cells only. Bound the one-hot expansion.
    categories = sorted(
        {
            cells[i].context.land_use
            for i in train
            if cells[i].context.land_use is not None
        },
        key=str,
    )[:32]
    rows = []
    for cell in cells:
        c = cell.context
        values = [
            c.road_distance_m,
            c.building_fraction,
            c.vegetation_fraction,
            c.max_known_height_m,
        ]
        rows.append(
            [
                *cell.centroid_m,
                *[v if v is not None else 0.0 for v in values],
                *[float(v is None) for v in values],
                float("building_heights" in c.missing),
                float(c.land_use is None),
                float(c.land_use not in categories),
                *[float(c.land_use == k) for k in categories],
            ]
        )
    x = np.asarray(rows, dtype=float)
    if len(train) == 1 or np.ptp(y) == 0:
        return np.full(len(cells), y[0])
    regressor = GradientBoostingRegressor(
        n_estimators=50, max_depth=2, learning_rate=0.05, random_state=seed
    )
    regressor.fit(x[train], y, sample_weight=weights)
    return np.asarray(regressor.predict(x), dtype=float)


def fit(
    bundle: Bundle, training: Sequence[Sample], params: Parameters, seed: int
) -> Fitted:
    if not 0 <= seed < 2**32 or not bundle.cells or len(bundle.cells) > 10000:
        raise InferenceError("INVALID_GRID_OR_SEED")
    labels = {s.cell_id: s for s in training}
    if (
        len(labels) != len(training)
        or not labels.keys() <= {c.id for c in bundle.cells}
        or len({s.provenance for s in training}) > 1
    ):
        raise InferenceError("INCOMPATIBLE_EVIDENCE")
    w, laplacian = matrices(bundle.cells, bundle.edges)
    components, groups = connected_components(w, directed=False)
    by_group: dict[int, list[int]] = {}
    for i, group in enumerate(groups):
        by_group.setdefault(int(group), []).append(i)
    field = {}
    residuals = []
    clipped = empty = 0
    for indices in by_group.values():
        cells = [bundle.cells[i] for i in indices]
        train = sorted(
            (i for i, c in enumerate(cells) if c.id in labels),
            key=lambda i: cells[i].id,
        )
        if not train:
            empty += 1
            for cell in cells:
                field[cell.id] = Prediction(
                    cell_id=cell.id,
                    estimate=None,
                    supported=False,
                    reason="NO_COMPONENT_EVIDENCE",
                    provenance_kind=ProvenanceKind.INSUFFICIENT_EVIDENCE,
                    support_count=0,
                    nearest_m=None,
                )
            continue
        xy = np.asarray([cell.centroid_m for cell in cells], dtype=float)
        samples = [labels[cells[i].id] for i in train]
        y = np.asarray([s.score for s in samples], dtype=float)
        counts = np.asarray([s.count for s in samples], dtype=float)
        coords = xy[train]
        method = params.method
        sd = None
        estimates = np.empty(len(cells))
        if method == Method.GRAPH:
            mass = np.zeros(len(cells))
            targets = np.zeros(len(cells))
            mass[train] = counts
            targets[train] = y
            estimates, residual = solve_graph(
                laplacian[indices, :][:, indices], mass, targets, params.regularization
            )
            residuals.append(residual)
        elif method == Method.CONTEXT:
            estimates = contextual(cells, train, y, counts, seed)
        elif method == Method.GP:
            estimates, sd = gp(coords, y, counts, xy, params)
        for i, cell in enumerate(cells):
            distances = np.linalg.norm(coords - xy[i], axis=1)
            nearest = float(distances.min())
            sample = labels.get(cell.id)
            if params.max_distance_m is not None and nearest > params.max_distance_m:
                field[cell.id] = Prediction(
                    cell_id=cell.id,
                    estimate=None,
                    provenance_kind=ProvenanceKind.INSUFFICIENT_EVIDENCE,
                    supported=False,
                    reason="DISTANCE_LIMIT",
                    support_count=0,
                    nearest_m=nearest,
                )
                continue
            support = len(train)
            if method in (Method.NEAREST, Method.IDW):
                if nearest == 0:
                    # Preserve an exact cell match, even for collocated centroids.
                    estimates[i] = sample.score if sample else y[distances.argmin()]
                    support = 1
                elif (
                    method == Method.NEAREST or params.neighbors == 1 or len(train) == 1
                ):
                    estimates[i] = y[distances.argmin()]
                    support = 1
                else:
                    chosen = np.argsort(distances, kind="stable")[: params.neighbors]
                    weights = (
                        counts[chosen] * (nearest / distances[chosen]) ** params.power
                    )
                    estimates[i] = np.average(y[chosen], weights=weights)
                    support = len(chosen)
            value = float(estimates[i])
            if not np.isfinite(value):
                raise InferenceError("NONFINITE_ESTIMATE")
            clipped += int(value < 0 or value > 1)
            exact = sample is not None and method in (Method.NEAREST, Method.IDW)
            field[cell.id] = Prediction(
                cell_id=cell.id,
                estimate=max(0.0, min(1.0, value)),
                provenance_kind=sample.provenance
                if exact and sample
                else ProvenanceKind.INFERRED,
                observed_score=sample.score if sample else None,
                observed_provenance=sample.provenance if sample else None,
                evidence_count=sample.count if sample else 0,
                support_count=support,
                nearest_m=nearest,
                supported=True,
                uncertainty_kind=UncertaintyKind.GP_POSTERIOR_SD
                if sd is not None
                else UncertaintyKind.NONE,
                uncertainty=float(sd[i]) if sd is not None else None,
            )
    diag = Diagnostics(
        components=int(components),
        unsupported_components=empty,
        solved_components=len(residuals),
        max_relative_residual=max(residuals, default=None),
        clipped=clipped,
    )
    return Fitted(tuple(field[c.id] for c in bundle.cells), diag)
