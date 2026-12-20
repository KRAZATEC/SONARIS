import csv
from pathlib import Path
from typing import Self

import numpy as np
from pydantic import BaseModel, Field, model_validator
from sklearn.metrics import average_precision_score, f1_score

URBAN = (
    "air_conditioner",
    "car_horn",
    "children_playing",
    "dog_bark",
    "drilling",
    "engine_idling",
    "gun_shot",
    "jackhammer",
    "siren",
    "street_music",
)


class Label(BaseModel):
    clip: str = Field(min_length=1)
    source: str = Field(min_length=1)
    fold: int = Field(ge=1, le=10)
    tags: set[str] = Field(min_length=1)

    @model_validator(mode="after")
    def safe(self) -> Self:
        if (
            "/" in self.clip
            or "\\" in self.clip
            or ":" in self.clip
            or self.clip in {".", ".."}
        ):
            raise ValueError("Invalid clip name")
        return self


def check_groups(rows: list[Label]) -> None:
    groups: dict[str, int] = {}
    clips = set()
    for row in rows:
        if row.clip in clips or groups.setdefault(row.source, row.fold) != row.fold:
            raise ValueError("Duplicate clip or source spans folds")
        clips.add(row.clip)


def urban_sound(csv_path: Path) -> list[Label]:
    rows = []
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        for entry in csv.DictReader(stream):
            index = int(entry["classID"])
            if not 0 <= index < len(URBAN) or entry["class"] != URBAN[index]:
                raise ValueError("Invalid UrbanSound8K class")
            rows.append(
                Label(
                    clip=entry["slice_file_name"],
                    source=entry["fsID"],
                    fold=int(entry["fold"]),
                    tags={URBAN[index]},
                )
            )
    if not rows:
        raise ValueError("No labels")
    check_groups(rows)
    return rows


class Metric(BaseModel):
    support: int
    f1: float | None
    average_precision: float | None


class Report(BaseModel):
    per_class: dict[str, Metric]
    macro_f1: float
    mean_average_precision: float


def evaluate(
    rows: list[Label],
    scores: dict[str, dict[str, float]],
    test_fold: int,
    threshold: float = 0.5,
) -> Report:
    check_groups(rows)
    held = [r for r in rows if r.fold == test_fold]
    if (
        not held
        or len(held) == len(rows)
        or set(scores) != {r.clip for r in held}
        or not 0 <= threshold <= 1
    ):
        raise ValueError("Require train groups and exactly the held-out scores")
    classes = set(scores[held[0].clip])
    if any(set(s) != classes for s in scores.values()) or any(
        not r.tags <= classes for r in rows
    ):
        raise ValueError("Inconsistent classes")
    metrics = {}
    for name in sorted(classes):
        truth = [int(name in row.tags) for row in held]
        values = np.array([scores[row.clip][name] for row in held])
        if not np.all((values >= 0) & (values <= 1)):
            raise ValueError("Invalid scores")
        support = sum(truth)
        metrics[name] = Metric(
            support=support,
            f1=float(f1_score(truth, values >= threshold)) if support else None,
            average_precision=float(average_precision_score(truth, values))
            if support
            else None,
        )
    return Report(
        per_class=metrics,
        macro_f1=float(np.mean([m.f1 for m in metrics.values() if m.f1 is not None])),
        mean_average_precision=float(
            np.mean(
                [
                    m.average_precision
                    for m in metrics.values()
                    if m.average_precision is not None
                ]
            )
        ),
    )
