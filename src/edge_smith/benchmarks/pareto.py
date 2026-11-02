"""Pareto fronts: the configurations that no other configuration beats on every criterion."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, TypeVar

Point = TypeVar("Point", bound=Mapping[str, Any])


def _dominates(
    a: Mapping[str, Any], b: Mapping[str, Any], up: Sequence[str], down: Sequence[str]
) -> bool:
    """True when ``a`` is at least as good as ``b`` everywhere and strictly better once."""
    no_worse = all(a[k] >= b[k] for k in up) and all(a[k] <= b[k] for k in down)
    better = any(a[k] > b[k] for k in up) or any(a[k] < b[k] for k in down)
    return no_worse and better


def pareto_front(
    points: Sequence[Point],
    maximize: Sequence[str] = (),
    minimize: Sequence[str] = (),
) -> list[Point]:
    """Return the non-dominated points, sorted by the first criterion (best first).

    Points missing a value (None) for any criterion are ignored.
    """
    keys = (*maximize, *minimize)
    complete = [p for p in points if all(p.get(key) is not None for key in keys)]
    front = [
        p for p in complete if not any(_dominates(q, p, maximize, minimize) for q in complete)
    ]
    if maximize:
        return sorted(front, key=lambda p: p[maximize[0]], reverse=True)
    return sorted(front, key=lambda p: p[minimize[0]]) if minimize else front
