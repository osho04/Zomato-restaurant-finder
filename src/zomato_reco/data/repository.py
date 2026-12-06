"""RestaurantRepository: loads restaurants.parquet once; exposes locations(), cuisines(), query().

Architecture section 5.1. Edge cases: FILT-02, FILT-14, FILT-15, FILT-24, CFG-05, CFG-06, UI-01.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from zomato_reco.config import Settings, get_settings
from zomato_reco.core.budget import band_for_cost
from zomato_reco.core.scoring import compute_scores
from zomato_reco.ingestion.cleaner import normalize_item
from zomato_reco.ingestion.pipeline import COLUMNS, LIST_COLUMNS, read_schema_version
from zomato_reco.logging_config import get_logger
from zomato_reco.models import SCHEMA_VERSION, Budget, Restaurant

log = get_logger(__name__)

# An area counts as "near" a location only if at least this share of the location's restaurants
# are listed under it. A plain union would include one-off listings and span most of the city.
NEARBY_AREA_MIN_SHARE = 0.10

BUILD_HINT = "Run `python scripts/build_data.py`"


class RepositoryError(RuntimeError):
    """The cleaned dataset is missing, unreadable or outdated. The message says what to do."""


class RestaurantRepository:
    """In-memory, read-only view of the cleaned restaurant table."""

    def __init__(
        self, frame: pd.DataFrame, nearby_min_share: float = NEARBY_AREA_MIN_SHARE
    ) -> None:
        missing = [c for c in COLUMNS if c not in frame.columns]
        if missing:
            raise RepositoryError(
                f"Restaurant data is missing column(s): {', '.join(missing)}. {BUILD_HINT} again."
            )
        frame = frame[COLUMNS].reset_index(drop=True)
        for col in LIST_COLUMNS:  # Parquet lists arrive as numpy arrays
            frame[col] = frame[col].map(list)
        self._frame = frame

        # Precomputed arrays keep every query vectorized (well under 50 ms on ~12k rows).
        self._location = np.array([normalize_item(v) for v in frame["location"]], dtype=object)
        self._band = frame["budget_band"].fillna("").to_numpy(dtype=object)
        self._rating = pd.to_numeric(frame["rating"]).to_numpy(dtype="float64", na_value=np.nan)
        self._cuisine_masks = self._masks(frame["cuisines_norm"])
        self._area_masks = self._masks(frame["areas"])

        self._locations = {
            normalize_item(v): v for v in sorted(set(frame["location"]), key=str.casefold)
        }
        self._cuisines: dict[str, str] = {}
        for norms, display in zip(frame["cuisines_norm"], frame["cuisines"], strict=True):
            for key, name in zip(norms, display, strict=True):
                self._cuisines.setdefault(key, name)
        self._nearby = self._nearby_map(nearby_min_share)

    # ------------------------------------------------------------------ loading

    @classmethod
    def load(
        cls, path: Path | None = None, settings: Settings | None = None
    ) -> RestaurantRepository:
        """Read the Parquet file, check its schema version (CFG-05) and apply current settings.

        ``budget_band`` and ``score`` are re-derived from the stored cost, rating and votes, so
        changing the thresholds in ``.env`` takes effect without rebuilding the data.
        """
        settings = settings or get_settings()
        path = path or settings.data_path
        if not path.is_file():
            raise RepositoryError(f"Restaurant data not found at {path}. {BUILD_HINT} first.")
        try:
            version = read_schema_version(path)
            frame = pq.read_table(path).to_pandas()
        except Exception as exc:  # truncated or not a Parquet file (CFG-06)
            raise RepositoryError(
                f"Could not read {path}; it may be corrupt ({type(exc).__name__}). "
                f"{BUILD_HINT} again."
            ) from exc
        if version != SCHEMA_VERSION:
            raise RepositoryError(
                f"Data at {path} is outdated (schema version {version}, expected "
                f"{SCHEMA_VERSION}). {BUILD_HINT} again."
            )
        if "cost_for_two" in frame and "rating" in frame and "votes" in frame:
            bands = (
                band_for_cost(
                    None if pd.isna(c) else c, settings.budget_low_max, settings.budget_medium_max
                )
                for c in frame["cost_for_two"]
            )
            frame["budget_band"] = [b.value if b else None for b in bands]
            frame["score"] = compute_scores(
                frame["rating"], frame["votes"], settings.rating_vote_threshold
            )
        repository = cls(frame)
        log.info("repository_loaded", extra={"rows": len(repository), "path": path})
        return repository

    # ------------------------------------------------------------------ lookups

    def __len__(self) -> int:
        return len(self._frame)

    def locations(self) -> list[str]:
        """Sorted unique neighbourhoods."""
        return list(self._locations.values())

    def popular_locations(self, limit: int = 5) -> list[str]:
        """The neighbourhoods with the most restaurants."""
        counts = Counter(self._location)
        ranked = sorted(counts, key=lambda key: (-counts[key], key))
        return [self._locations[key] for key in ranked[:limit]]

    def resolve_location(self, text: str) -> str | None:
        """Canonical spelling for a case/whitespace variant, or ``None`` if unknown (IN-03)."""
        return self._locations.get(normalize_item(text))

    def cuisines(self) -> list[str]:
        """Sorted unique cuisines, in display form."""
        return sorted(self._cuisines.values(), key=str.casefold)

    def resolve_cuisine(self, text: str) -> str | None:
        return self._cuisines.get(normalize_item(text))

    def nearby_areas(self, location: str) -> set[str]:
        """Areas that count as "near" ``location`` (relaxation step 4)."""
        return set(self._nearby.get(normalize_item(location), frozenset()))

    # ------------------------------------------------------------------ queries

    def query(
        self,
        *,
        location: str,
        budgets: Iterable[Budget],
        cuisines: Iterable[str] | None = None,
        min_rating: float | None = None,
        include_unrated: bool = False,
        include_nearby: bool = False,
    ) -> pd.DataFrame:
        """Rows matching every filter, in no particular order.

        ``cuisines`` matches any of the given names (OR); empty or ``None`` means any cuisine.
        Unrated rows are returned only with ``include_unrated``, whatever ``min_rating`` is
        (IN-36, IN-37). ``include_nearby`` adds restaurants listed under a nearby area.
        """
        mask = self._location == normalize_item(location)
        if include_nearby:
            mask = mask | self._any_of(self._area_masks, self.nearby_areas(location))
        mask &= np.isin(self._band, [b.value for b in budgets])  # unknown cost never matches
        wanted = [normalize_item(c) for c in cuisines or []]
        if wanted:
            mask &= self._any_of(self._cuisine_masks, wanted)

        unrated = np.isnan(self._rating)
        rated_ok = ~unrated
        if min_rating is not None:
            rated_ok &= np.nan_to_num(self._rating, nan=-1.0) >= min_rating
        mask &= rated_ok | (unrated & include_unrated)
        return self._frame[mask]

    def to_restaurants(self, rows: pd.DataFrame) -> list[Restaurant]:
        """Convert rows from :meth:`query` into domain models, keeping their order."""
        restaurants = []
        for record in rows.to_dict("records"):
            record.pop("cuisines_norm")
            for key in ("rating", "cost_for_two", "budget_band"):
                if pd.isna(record[key]):
                    record[key] = None
            restaurants.append(Restaurant.model_validate(record))
        return restaurants

    # ------------------------------------------------------------------ internals

    def _masks(self, column: pd.Series) -> dict[str, np.ndarray]:
        """``value -> boolean row mask`` for a list column."""
        masks: dict[str, np.ndarray] = {}
        for row, values in enumerate(column):
            for value in values:
                if value not in masks:
                    masks[value] = np.zeros(len(column), dtype=bool)
                masks[value][row] = True
        return masks

    def _any_of(self, masks: dict[str, np.ndarray], values: Iterable[str]) -> np.ndarray:
        result = np.zeros(len(self._frame), dtype=bool)
        for value in values:
            if value in masks:
                result |= masks[value]
        return result

    def _nearby_map(self, min_share: float) -> dict[str, frozenset[str]]:
        """``location -> areas``: those listed by at least ``min_share`` of its restaurants.

        The most common area is always included, so no location ends up with an empty set.
        """
        counts: dict[str, Counter] = {}
        for location, areas in zip(self._location, self._frame["areas"], strict=True):
            counts.setdefault(location, Counter()).update(areas)
        totals = Counter(self._location)
        nearby = {}
        for location, areas in counts.items():
            top = max(areas.values(), default=0)
            nearby[location] = frozenset(
                a for a, n in areas.items() if n == top or n / totals[location] >= min_share
            )
        return nearby


@lru_cache(maxsize=1)
def get_repository() -> RestaurantRepository:
    """Process-wide repository built from the default settings (loaded once)."""
    return RestaurantRepository.load()
