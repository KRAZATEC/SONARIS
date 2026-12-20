"""Aggregate repetitions within each independent layout before computing intervals."""

from collections import defaultdict
from math import sqrt
from statistics import fmean, stdev

from scipy.stats import t

from sonaris.sampling import Policy

from .experiment import Curve


def interval(values: list[float]) -> dict[str, float | int | None]:
    mean = fmean(values) if values else None
    delta = (
        float(t.ppf(0.975, len(values) - 1) * stdev(values) / sqrt(len(values)))
        if len(values) > 1
        else None
    )
    return {
        "n": len(values),
        "mean": mean,
        "lower": mean - delta if mean is not None and delta is not None else None,
        "upper": mean + delta if mean is not None and delta is not None else None,
    }


def summarize(
    rows: list[Curve], budget: int
) -> dict[str, dict[str, dict[str, float | int | None]]]:
    summary = {}
    for policy in Policy:
        selected = [r for r in rows if r.policy == policy]
        groups: dict[int, list[Curve]] = defaultdict(list)
        for r in selected:
            groups[r.layout_seed].append(r)
        stats: dict[str, list[float]] = {"normalized_mae_area": []}
        for group in groups.values():
            final = [r for r in group if r.budget == budget]
            for key in (
                "mae",
                "rmse",
                "coverage",
                "gp_95_coverage",
                "gp_mean_width",
                "spent",
                "acquired",
                "abstained",
                "exhausted",
            ):
                values = [getattr(r, key) for r in final if getattr(r, key) is not None]
                stats.setdefault(key, [])
                if values:
                    stats[key].append(fmean(values))
            errors = [r.mae for r in group if r.budget < budget and r.mae is not None]
            if len(errors) == len(final) * budget:
                stats["normalized_mae_area"].append(fmean(errors))
        summary[policy.value] = {key: interval(v) for key, v in stats.items()}
    return summary


def plot(rows: list[Curve], budget: int) -> str:
    colors = ["#384760", "#00866d", "#ba4b13", "#7256b1", "#006abb"]
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 480" width="920" height="480" font-family="sans-serif" fill="#23354d"><rect width="100%" height="100%" fill="white"/>',
        '<text x="64" y="38" font-size="22" font-weight="bold">Synthetic holdout · mean absolute error</text>',
        '<text x="64" y="64" font-size="14">Lower is better. Mean of supported class and time-bin trials at each cost limit.</text>',
    ]
    grouped: dict[tuple[Policy, int], list[float]] = defaultdict(list)
    for row in rows:
        if row.mae is not None:
            grouped[row.policy, row.budget].append(row.mae)
    means = [fmean(values) for values in grouped.values()] or [0.0]
    pad = max(0.005, (max(means) - min(means)) / 10)
    bottom = max(0.0, min(means) - pad)
    top = max(means) + pad
    for i in range(6):
        y = 390 - i * 58
        svg.append(
            f'<path d="M76 {y} H680" stroke="#dee4ee"/><text x="65" y="{y + 4}" text-anchor="end" font-size="13">{bottom + i * (top - bottom) / 5:.3f}</text>'
        )
    for b in range(budget + 1):
        svg.append(
            f'<text x="{76 + 604 * b / budget}" y="415" text-anchor="middle" font-size="12">{b}</text>'
        )
    for index, (policy, color) in enumerate(zip(Policy, colors, strict=True)):
        y = 130 + index * 40
        svg.append(
            f'<path d="M710 {y} h28" stroke="{color}" stroke-width="3"/><text x="747" y="{y + 5}" font-size="15">{policy.value}</text>'
        )
        last = None
        for b in range(budget + 1):
            values = grouped.get((policy, b), [])
            if not values:
                last = None
                continue
            x, level = (
                76 + 604 * b / budget,
                390 - 290 * (fmean(values) - bottom) / (top - bottom),
            )
            if last:
                svg.append(
                    f'<path d="M{last[0]} {last[1]} L{x} {level}" stroke="{color}" stroke-width="2.5"/>'
                )
            svg.append(f'<circle cx="{x}" cy="{level}" r="3" fill="{color}"/>')
            last = (x, level)
    svg.append(
        '<text x="380" y="452" text-anchor="middle">Additional cost budget (synthetic units)</text></svg>'
    )
    return "".join(svg)
