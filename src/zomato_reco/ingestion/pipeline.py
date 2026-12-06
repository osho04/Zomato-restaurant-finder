"""Orchestrates load -> clean -> dedupe -> derive -> write Parquet, plus the data-quality report.

Architecture section 3. Edge cases: DUP-01 to DUP-06, PIPE-08 to PIPE-11, DATA-23, DATA-30,
DATA-31, DATA-35, DATA-45, CFG-05 (docs/edge-case.md).
"""

from __future__ import annotations

import os
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from zomato_reco.config import Settings
from zomato_reco.core.budget import band_for_cost
from zomato_reco.core.scoring import compute_scores, mean_rating
from zomato_reco.ingestion import cleaner, loader
from zomato_reco.logging_config import get_logger
from zomato_reco.models import SCHEMA_VERSION, Budget

log = get_logger(__name__)

# Parquet file-metadata key holding SCHEMA_VERSION; the repository checks it on load (CFG-05).
SCHEMA_VERSION_KEY = b"zomato_reco.schema_version"

_str_list = pa.list_(pa.string())

# Processed schema, architecture section 3.2. Column order here is the file's column order.
PARQUET_SCHEMA = pa.schema(
    [
        pa.field("id", pa.string(), nullable=False),
        pa.field("name", pa.string(), nullable=False),
        pa.field("address", pa.string(), nullable=False),
        pa.field("location", pa.string(), nullable=False),
        pa.field("areas", _str_list, nullable=False),
        pa.field("cuisines", _str_list, nullable=False),
        pa.field("cuisines_norm", _str_list, nullable=False),
        pa.field("rest_types", _str_list, nullable=False),
        pa.field("listing_types", _str_list, nullable=False),
        pa.field("rating", pa.float64()),
        pa.field("votes", pa.int64(), nullable=False),
        pa.field("cost_for_two", pa.int64()),
        pa.field("budget_band", pa.string()),
        pa.field("online_order", pa.bool_(), nullable=False),
        pa.field("book_table", pa.bool_(), nullable=False),
        pa.field("dishes_liked", _str_list, nullable=False),
        pa.field("review_snippets", _str_list, nullable=False),
        pa.field("score", pa.float64(), nullable=False),
    ]
)
COLUMNS: list[str] = PARQUET_SCHEMA.names
LIST_COLUMNS = [f.name for f in PARQUET_SCHEMA if pa.types.is_list(f.type)]

_DEDUP_KEY = ["name", "address_key"]

# Sanity ranges for the report (PIPE-11): outside them we warn, never fail.
EXPECTED_ROWS = (10_000, 15_000)
MAX_MISSING_RATE = {"rating": 0.35, "cost_for_two": 0.05, "cuisines": 0.02, "location": 0.0}


# --------------------------------------------------------------------------- report


@dataclass
class QualityReport:
    """Data-quality numbers printed (and saved) after every build (implementation plan 1c)."""

    stage_rows: dict[str, int] = field(default_factory=dict)
    invalid_values: dict[str, int] = field(default_factory=dict)
    missing_rates: dict[str, float] = field(default_factory=dict)
    rating_mean: float = 0.0
    rating_percentiles: dict[str, float] = field(default_factory=dict)
    cost_percentiles: dict[str, float] = field(default_factory=dict)
    budget_bands: dict[str, int] = field(default_factory=dict)
    unique_counts: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def format(self) -> str:
        lines = ["Data-quality report", "===================", "", "Row counts per step:"]
        lines += [f"  {k:<28}{v:>8,}" for k, v in self.stage_rows.items()]
        lines += ["", "Invalid raw values (set to null/empty, never guessed):"]
        lines += [f"  {k:<28}{v:>8,}" for k, v in self.invalid_values.items()]
        lines += ["", "Missing rate per column (null, or empty list):"]
        lines += [f"  {k:<28}{v:>8.1%}" for k, v in self.missing_rates.items()]
        lines += ["", f"Rating (rated only): mean {self.rating_mean:.3f}"]
        lines += [f"  {k:<28}{v:>8.2f}" for k, v in self.rating_percentiles.items()]
        lines += ["", "Cost for two (INR):"]
        lines += [f"  {k:<28}{v:>8,.0f}" for k, v in self.cost_percentiles.items()]
        lines += ["", "Rows per budget band:"]
        lines += [f"  {k:<28}{v:>8,}" for k, v in self.budget_bands.items()]
        lines += ["", "Unique values:"]
        lines += [f"  {k:<28}{v:>8,}" for k, v in self.unique_counts.items()]
        lines += ["", "Warnings:"]
        lines += [f"  ! {w}" for w in self.warnings] or ["  none"]
        return "\n".join(lines)


# --------------------------------------------------------------------------- stages


def clean_chunk(raw: pd.DataFrame, row_offset: int = 0) -> tuple[pd.DataFrame, Counter]:
    """Raw string columns -> typed, cleaned columns (one row per raw row).

    ``reviews_list`` is reduced to short snippets here, so the bulky raw text is dropped as soon
    as the chunk is processed (DATA-45). ``_row`` keeps the global file order for dedup ties.
    Returns the cleaned frame and counts of invalid raw values.
    """
    reviews = [cleaner.parse_reviews(v) for v in raw[loader.COL_REVIEWS]]
    df = pd.DataFrame(
        {
            "_row": range(row_offset, row_offset + len(raw)),
            "name": raw[loader.COL_NAME].map(cleaner.clean_text),
            "address": raw[loader.COL_ADDRESS].map(cleaner.clean_text),
            "address_key": raw[loader.COL_ADDRESS].map(cleaner.normalize_address),
            "location": raw[loader.COL_LOCATION].map(cleaner.clean_text),
            "area": raw[loader.COL_AREA].map(cleaner.clean_text),
            "listing_type": raw[loader.COL_LISTING_TYPE].map(cleaner.clean_text),
            "cuisines": raw[loader.COL_CUISINES].map(cleaner.split_list),
            "rest_types": raw[loader.COL_REST_TYPE].map(cleaner.split_list),
            "dishes_liked": raw[loader.COL_DISH_LIKED].map(cleaner.split_list),
            "rating": raw[loader.COL_RATE].map(cleaner.parse_rating).astype("float64"),
            "votes": raw[loader.COL_VOTES].map(cleaner.parse_votes).astype("int64"),
            "cost_for_two": raw[loader.COL_COST].map(cleaner.parse_cost).astype("Int64"),
            "online_order": raw[loader.COL_ONLINE_ORDER].map(cleaner.parse_bool).astype(bool),
            "book_table": raw[loader.COL_BOOK_TABLE].map(cleaner.parse_bool).astype(bool),
            "review_snippets": [snippets for snippets, _ in reviews],
        },
        index=raw.index,
    )

    raw_rate = raw[loader.COL_RATE].fillna("").str.replace(r"\s+", "", regex=True)
    rate_given = (raw_rate != "") & ~raw_rate.str.upper().isin(list(cleaner.UNRATED_TOKENS))
    invalid = Counter(
        {
            "rating": int((rate_given & df["rating"].isna()).sum()),
            "cost_for_two": int((raw[loader.COL_COST].notna() & df["cost_for_two"].isna()).sum()),
            "reviews_list (malformed)": sum(malformed for _, malformed in reviews),
        }
    )
    return df.reset_index(drop=True), invalid


def drop_invalid_rows(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Drop rows that can't be shown: no location (DATA-30) or no name (DATA-35)."""
    no_location = df["location"] == ""
    no_name = (df["name"] == "") & ~no_location
    kept = df[~(no_location | no_name)].reset_index(drop=True)
    return kept, {"null location": int(no_location.sum()), "empty name": int(no_name.sum())}


def _canonical_forms(values: Iterable[str]) -> dict[str, str]:
    """Map each normalized value to its most common spelling (tie: alphabetical first)."""
    counts = Counter(v for v in values if v)
    best: dict[str, tuple[int, str]] = {}
    for value, n in counts.items():
        key = cleaner.normalize_item(value)
        current = best.get(key)
        if current is None or (-n, value) < (-current[0], current[1]):
            best[key] = (n, value)
    return {key: value for key, (_, value) in best.items()}


def canonicalize(df: pd.DataFrame) -> pd.DataFrame:
    """One display spelling per location, area and cuisine across rows (DATA-23, DATA-31)."""
    df = df.copy()
    for col in ("location", "area"):
        forms = _canonical_forms(df[col])
        df[col] = df[col].map(lambda v, f=forms: f.get(cleaner.normalize_item(v), v))
    forms = _canonical_forms(c for items in df["cuisines"] for c in items)
    df["cuisines"] = df["cuisines"].map(
        lambda items: [forms[cleaner.normalize_item(c)] for c in items]
    )
    return df


def _sorted_unique(values: pd.Series) -> list[str]:
    return sorted({v for v in values if v})


def deduplicate(df: pd.DataFrame) -> pd.DataFrame:
    """One row per ``(name, normalized address)`` (DUP-01 to DUP-05).

    Scalar fields come from the row with the most votes; ties go to the earliest row in the file
    (DUP-03). ``listing_types`` and ``areas`` are the sorted unique union over all duplicates.
    """
    ordered = df.sort_values(
        [*_DEDUP_KEY, "votes", "_row"], ascending=[True, True, False, True], kind="mergesort"
    )
    merged = ordered.groupby(_DEDUP_KEY, sort=False).agg(
        listing_types=("listing_type", _sorted_unique), areas=("area", _sorted_unique)
    )
    best = ordered.drop_duplicates(_DEDUP_KEY, keep="first").drop(columns=["listing_type", "area"])
    return best.merge(merged, left_on=_DEDUP_KEY, right_index=True, how="left").reset_index(
        drop=True
    )


def derive_fields(df: pd.DataFrame, settings: Settings) -> pd.DataFrame:
    """Add ``id``, ``cuisines_norm``, ``budget_band`` and ``score``; order rows and columns."""
    df = df.copy()
    df["id"] = [cleaner.make_id(n, a) for n, a in zip(df["name"], df["address_key"], strict=True)]
    duplicated = df["id"][df["id"].duplicated(keep=False)]
    if not duplicated.empty:  # DUP-06: practically impossible, but never silently merge
        raise RuntimeError(f"ID collision for {sorted(set(duplicated))[:5]}; widen the hash.")
    df["cuisines_norm"] = df["cuisines"].map(cleaner.normalize_list)
    df["budget_band"] = [
        _band_value(c, settings.budget_low_max, settings.budget_medium_max)
        for c in df["cost_for_two"]
    ]
    df["score"] = compute_scores(df["rating"], df["votes"], settings.rating_vote_threshold)
    # Deterministic order, so two runs give identical files (PIPE-09).
    df = df.sort_values(["name", "id"], kind="mergesort").reset_index(drop=True)
    return df[COLUMNS]


def _band_value(cost: object, low_max: int, medium_max: int) -> str | None:
    band = band_for_cost(None if pd.isna(cost) else int(cost), low_max, medium_max)
    return band.value if band else None


# --------------------------------------------------------------------------- orchestration


def build_dataset(
    chunks: Iterable[pd.DataFrame], settings: Settings
) -> tuple[pd.DataFrame, QualityReport]:
    """Run every in-memory stage over raw CSV chunks. Returns the final frame and its report."""
    report = QualityReport()
    invalid: Counter = Counter()
    cleaned: list[pd.DataFrame] = []
    offset = 0
    for chunk in chunks:
        part, bad = clean_chunk(chunk, row_offset=offset)
        offset += len(chunk)
        cleaned.append(part)
        invalid.update(bad)
        log.debug("chunk_cleaned", extra={"rows_so_far": offset})
    df = pd.concat(cleaned, ignore_index=True) if cleaned else clean_chunk(_empty_raw())[0]
    report.stage_rows["raw"] = offset

    df, dropped = drop_invalid_rows(df)
    for reason, n in dropped.items():
        report.stage_rows[f"dropped: {reason}"] = n
    report.stage_rows["after cleaning"] = len(df)

    df = deduplicate(canonicalize(df))
    report.stage_rows["after dedup"] = len(df)

    df = derive_fields(df, settings)
    report.stage_rows["final"] = len(df)
    report.invalid_values = dict(invalid)
    _fill_stats(report, df, settings)
    log.info("dataset_built", extra={"rows": len(df), "warnings": len(report.warnings)})
    return df, report


def _empty_raw() -> pd.DataFrame:
    return pd.DataFrame({c: pd.Series(dtype=object) for c in loader.REQUIRED_COLUMNS})


def _fill_stats(report: QualityReport, df: pd.DataFrame, settings: Settings) -> None:
    n = len(df)
    for col in COLUMNS:
        if col in LIST_COLUMNS:
            missing = int((df[col].map(len) == 0).sum())
        elif col in ("name", "address", "location"):
            missing = int((df[col] == "").sum())
        else:
            missing = int(df[col].isna().sum())
        report.missing_rates[col] = missing / n if n else 0.0

    quantiles = {"p5": 0.05, "p25": 0.25, "p50": 0.5, "p75": 0.75, "p95": 0.95}
    rated = df["rating"].dropna()
    cost = df["cost_for_two"].dropna().astype("float64")
    report.rating_mean = mean_rating(df["rating"])
    if len(rated):
        report.rating_percentiles = {k: float(rated.quantile(q)) for k, q in quantiles.items()}
    if len(cost):
        report.cost_percentiles = {k: float(cost.quantile(q)) for k, q in quantiles.items()}
        report.cost_percentiles["max"] = float(cost.max())

    bands = df["budget_band"].value_counts(dropna=False)
    for band in Budget:
        lo, hi = settings.budget_low_max, settings.budget_medium_max
        label = {"low": f"≤{lo}", "medium": f"{lo + 1}–{hi}", "high": f">{hi}"}[band.value]
        report.budget_bands[f"{band.value} ({label})"] = int(bands.get(band.value, 0))
    report.budget_bands["unknown cost"] = int(df["budget_band"].isna().sum())

    report.unique_counts = {
        "locations": int(df["location"].nunique()),
        "areas": len({a for items in df["areas"] for a in items}),
        "cuisines": len({c for items in df["cuisines_norm"] for c in items}),
        "restaurant names": int(df["name"].nunique()),
    }

    lo, hi = EXPECTED_ROWS
    if not lo <= n <= hi:
        report.warnings.append(f"{n:,} restaurants after dedup; expected about {lo:,}–{hi:,}.")
    for col, limit in MAX_MISSING_RATE.items():
        rate = report.missing_rates.get(col, 0.0)
        if rate > limit:
            report.warnings.append(f"{col} missing in {rate:.1%} of rows (threshold {limit:.0%}).")
    known = [v for k, v in report.budget_bands.items() if k != "unknown cost"]
    if known and sum(known) and min(known) / sum(known) < 0.15:
        report.warnings.append("A budget band holds under 15% of restaurants; review thresholds.")


def write_parquet(df: pd.DataFrame, path: Path) -> None:
    """Write atomically: a temp file in the same folder, then rename (PIPE-08).

    ``SCHEMA_VERSION`` goes into the file metadata (CFG-05).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(df[COLUMNS], schema=PARQUET_SCHEMA, preserve_index=False)
    metadata = {**(table.schema.metadata or {}), SCHEMA_VERSION_KEY: str(SCHEMA_VERSION).encode()}
    table = table.replace_schema_metadata(metadata)
    tmp = path.with_name(path.name + ".tmp")
    try:
        pq.write_table(table, tmp, compression="zstd")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read_schema_version(path: Path) -> int | None:
    """``SCHEMA_VERSION`` stored in a Parquet file, or ``None`` if absent."""
    metadata = pq.read_schema(path).metadata or {}
    raw = metadata.get(SCHEMA_VERSION_KEY)
    return int(raw) if raw is not None else None


def run_pipeline(
    settings: Settings, csv_path: Path | None = None, output_path: Path | None = None
) -> QualityReport:
    """Full build: download (or use ``csv_path``), clean, write Parquet and the report file."""
    output_path = output_path or settings.data_path
    csv_path = csv_path or loader.download_raw_csv(settings)
    log.info("pipeline_start", extra={"csv": csv_path, "output": output_path})
    df, report = build_dataset(loader.iter_raw_chunks(csv_path), settings)
    write_parquet(df, output_path)
    report_path = output_path.with_name("data_quality_report.txt")
    report_path.write_text(report.format() + "\n", encoding="utf-8")
    log.info("pipeline_done", extra={"rows": len(df), "output": output_path})
    return report
