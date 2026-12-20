"""Blocked spatial evaluation. Targets are continuous, with no probability calibration."""

from collections.abc import Mapping, Sequence
from math import isfinite, sqrt
from statistics import fmean
from uuid import UUID

from sonaris.geospatial import Bundle

from . import Parameters, Prediction, Record, Sample
from .estimators import fit


class Metrics(Record):
    held_out: int
    evaluated: int
    abstained: int
    coverage: float
    mae: float | None
    rmse: float | None
    gp_95_coverage: float | None
    gp_mean_width: float | None


def evaluate(
    bundle: Bundle,
    training: Sequence[Sample],
    held_out: Mapping[UUID, float],
    params: Parameters,
    seed: int,
) -> Metrics:
    if (
        not held_out
        or not held_out.keys() <= {c.id for c in bundle.cells}
        or any(s.cell_id in held_out for s in training)
    ):
        raise ValueError("Expected disjoint, nonempty held-out cells")
    predictions = fit(bundle, training, params, seed).predict(sorted(held_out))
    return score_predictions(predictions, held_out)


def score_predictions(
    predictions: Sequence[Prediction], held_out: Mapping[UUID, float]
) -> Metrics:
    if (
        not held_out
        or len(predictions) != len(held_out)
        or {p.cell_id for p in predictions} != held_out.keys()
        or any(p.evidence_count for p in predictions)
    ):
        raise ValueError("Expected predictions for unobserved holdout cells")
    errors = []
    covered = []
    widths = []
    for prediction in predictions:
        value = held_out[prediction.cell_id]
        if not isfinite(value) or not 0 <= value <= 1:
            raise ValueError("Invalid held-out score")
        if prediction.estimate is None:
            continue
        errors.append(abs(prediction.estimate - value))
        if prediction.uncertainty is not None:
            radius = 1.96 * prediction.uncertainty
            lower = max(0.0, prediction.estimate - radius)
            upper = min(1.0, prediction.estimate + radius)
            covered.append(float(lower <= value <= upper))
            widths.append(upper - lower)
    return Metrics(
        held_out=len(predictions),
        evaluated=len(errors),
        abstained=len(predictions) - len(errors),
        coverage=len(errors) / len(predictions),
        mae=fmean(errors) if errors else None,
        rmse=sqrt(fmean(e**2 for e in errors)) if errors else None,
        gp_95_coverage=fmean(covered) if covered else None,
        gp_mean_width=fmean(widths) if widths else None,
    )
