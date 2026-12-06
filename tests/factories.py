"""Builders for small in-memory restaurant tables (processed Parquet schema)."""

from __future__ import annotations

import pandas as pd

from zomato_reco.core.budget import band_for_cost
from zomato_reco.ingestion.cleaner import normalize_list
from zomato_reco.ingestion.pipeline import COLUMNS
from zomato_reco.models import Candidate, Restaurant


def make_row(name: str, **overrides: object) -> dict:
    """One processed row. Defaults: low-budget, 4.0-rated Cafe in Indiranagar.

    ``score`` defaults to the rating (3.0 if unrated) so expected ordering is easy to read;
    ``budget_band`` is derived from ``cost_for_two`` with the default thresholds.
    """
    row: dict = {
        "id": f"id-{name}",
        "name": name,
        "address": f"{name} Street",
        "location": "Indiranagar",
        "areas": None,
        "cuisines": ["Cafe"],
        "rest_types": [],
        "listing_types": ["Dine-out"],
        "rating": 4.0,
        "votes": 100,
        "cost_for_two": 250,
        "online_order": False,
        "book_table": False,
        "dishes_liked": [],
        "review_snippets": [],
        "score": None,
    }
    row.update(overrides)
    if row["areas"] is None:
        row["areas"] = [row["location"]]
    if row["score"] is None:
        row["score"] = row["rating"] if row["rating"] is not None else 3.0
    row["cuisines_norm"] = normalize_list(row["cuisines"])
    band = band_for_cost(row["cost_for_two"], 300, 600)
    row.setdefault("budget_band", band.value if band else None)
    return row


def make_frame(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(list(rows), columns=COLUMNS)


def many(prefix: str, count: int, **overrides: object) -> list[dict]:
    return [make_row(f"{prefix}{i}", **overrides) for i in range(1, count + 1)]


def make_candidate(ref: str, name: str | None = None, **overrides: object) -> Candidate:
    """A candidate with the :func:`make_row` defaults."""
    return Candidate(
        ref=ref, restaurant=Restaurant.model_validate(make_row(name or ref, **overrides))
    )


def make_candidates(count: int, **overrides: object) -> list[Candidate]:
    """``R1…Rn`` in score order (R1 highest)."""
    return [make_candidate(f"R{i}", score=5.0 - i / 10, **overrides) for i in range(1, count + 1)]
