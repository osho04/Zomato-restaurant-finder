"""Budget band <-> cost range mapping (architecture section 5.2).

Bands (approximate cost for two, INR; thresholds come from settings):

    low     cost <= low_max
    medium  low_max < cost <= medium_max
    high    cost > medium_max

Upper bounds are inclusive (DATA-15): with the defaults, 300 is ``low`` and 600 is ``medium``.

:func:`band_for_cost` derives ``budget_band``; :func:`display_range` and :func:`adjacent_bands`
serve the UI, the prompt and the relaxation ladder. Edge cases: DATA-12, DATA-15, FILT-21.
"""

from __future__ import annotations

import math

from zomato_reco.models import Budget


def band_for_cost(cost: float | None, low_max: int, medium_max: int) -> Budget | None:
    """Map a cost for two to its budget band. Unknown or non-positive cost -> ``None`` (DATA-12)."""
    if cost is None or (isinstance(cost, float) and math.isnan(cost)) or cost <= 0:
        return None
    if cost <= low_max:
        return Budget.LOW
    if cost <= medium_max:
        return Budget.MEDIUM
    return Budget.HIGH


def cost_range(budget: Budget, low_max: int, medium_max: int) -> tuple[int, int | None]:
    """Inclusive ``(min, max)`` cost for a band; ``max`` is ``None`` for the high band."""
    if budget is Budget.LOW:
        return 1, low_max
    if budget is Budget.MEDIUM:
        return low_max + 1, medium_max
    return medium_max + 1, None


def display_range(budget: Budget, low_max: int, medium_max: int) -> str:
    """Human-readable cost range, e.g. ``"₹301–600 for two"``."""
    low, high = cost_range(budget, low_max, medium_max)
    if budget is Budget.LOW:
        return f"up to ₹{high:,} for two"
    if high is None:
        return f"over ₹{medium_max:,} for two"
    return f"₹{low:,}–{high:,} for two"


def adjacent_bands(budget: Budget) -> tuple[Budget, ...]:
    """Bands next to ``budget``, cheapest first (FILT-21)."""
    order = list(Budget)  # declared low -> medium -> high
    index = order.index(budget)
    return tuple(b for i, b in enumerate(order) if abs(i - index) == 1)
