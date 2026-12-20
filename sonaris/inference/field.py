"""Columnar field artifacts with explicit validity masks and no object arrays."""

import io
from collections.abc import Sequence

import numpy as np

from . import Prediction

NUMBERS = {"estimate", "observed_score", "uncertainty", "nearest_m"}
COUNTS = {"support_count", "evidence_count"}


def pack(cells: Sequence[Prediction]) -> bytes:
    rows = [p.model_dump(mode="json") for p in cells]
    columns = {}
    for key in Prediction.model_fields:
        items = [row[key] for row in rows]
        if key in NUMBERS:
            columns[key + "_valid"] = np.asarray([v is not None for v in items])
            columns[key] = np.asarray(
                [v if v is not None else 0.0 for v in items], dtype=float
            )
        elif key in COUNTS or key == "supported":
            columns[key] = np.asarray(items)
        else:
            columns[key] = np.asarray([v or "" for v in items], dtype=str)
    stream = io.BytesIO()
    np.savez_compressed(stream, allow_pickle=False, **columns)
    return stream.getvalue()


def unpack(data: bytes, offset: int, limit: int) -> list[Prediction]:
    with np.load(io.BytesIO(data), allow_pickle=False) as archive:
        arrays = {
            k: archive[k][offset : offset + limit].tolist() for k in archive.files
        }
    results = []
    for i in range(len(arrays["cell_id"])):
        values = {}
        for key in Prediction.model_fields:
            value = arrays[key][i]
            if (key in NUMBERS and not arrays[key + "_valid"][i]) or value == "":
                value = None
            values[key] = value
        results.append(Prediction.model_validate(values))
    return results
