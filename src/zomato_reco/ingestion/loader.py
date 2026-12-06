"""Download zomato.csv from Hugging Face and read the needed columns.

Edge cases: PIPE-01 to PIPE-07, PIPE-10, DATA-34, DATA-45 (docs/edge-case.md).
"""

from __future__ import annotations

import os
import warnings
from collections.abc import Iterator
from pathlib import Path

import pandas as pd

from zomato_reco.config import Settings
from zomato_reco.logging_config import get_logger

log = get_logger(__name__)

CSV_FILENAME = "zomato.csv"

# Raw column names, as in the upstream CSV.
COL_NAME = "name"
COL_ADDRESS = "address"
COL_LOCATION = "location"
COL_RATE = "rate"
COL_VOTES = "votes"
COL_COST = "approx_cost(for two people)"
COL_CUISINES = "cuisines"
COL_REST_TYPE = "rest_type"
COL_DISH_LIKED = "dish_liked"
COL_ONLINE_ORDER = "online_order"
COL_BOOK_TABLE = "book_table"
COL_REVIEWS = "reviews_list"
COL_LISTING_TYPE = "listed_in(type)"
COL_AREA = "listed_in(city)"

# Columns the pipeline reads. menu_item, url and phone are left out to save memory (DATA-34).
REQUIRED_COLUMNS: tuple[str, ...] = (
    COL_NAME,
    COL_ADDRESS,
    COL_LOCATION,
    COL_RATE,
    COL_VOTES,
    COL_COST,
    COL_CUISINES,
    COL_REST_TYPE,
    COL_DISH_LIKED,
    COL_ONLINE_ORDER,
    COL_BOOK_TABLE,
    COL_REVIEWS,
    COL_LISTING_TYPE,
    COL_AREA,
)

DEFAULT_CHUNKSIZE = 5_000


class DataLoadError(RuntimeError):
    """The raw dataset could not be downloaded or read. The message says what to do."""


def download_raw_csv(settings: Settings) -> Path:
    """Return the local path of the raw CSV, downloading it only if it isn't cached.

    The cache lives in ``RAW_DATA_DIR`` and is keyed by the pinned ``HF_DATASET_REVISION``
    (PIPE-04), so re-runs never touch the network (PIPE-02).
    """
    # Windows without Developer Mode can't create symlinks; the cache still works without them.
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    from huggingface_hub import hf_hub_download

    kwargs = {
        "repo_id": settings.hf_dataset_repo,
        "filename": CSV_FILENAME,
        "repo_type": "dataset",
        "revision": settings.hf_dataset_revision,
        "cache_dir": settings.raw_data_dir,
    }
    try:
        path = Path(hf_hub_download(**kwargs, local_files_only=True))
        log.info("raw_csv_cached", extra={"path": path})
        return path
    except Exception:  # not cached yet (LocalEntryNotFoundError and friends)
        pass

    log.info(
        "raw_csv_downloading",
        extra={"repo": settings.hf_dataset_repo, "revision": settings.hf_dataset_revision},
    )
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)  # symlink warning on Windows
            path = Path(hf_hub_download(**kwargs))
    except Exception as exc:  # network down, HF outage, bad revision (PIPE-01)
        raise DataLoadError(
            f"Could not download dataset {settings.hf_dataset_repo!r} "
            f"(revision {settings.hf_dataset_revision}); check your network connection "
            f"and try again. Cause: {type(exc).__name__}: {exc}"
        ) from exc
    log.info("raw_csv_downloaded", extra={"path": path})
    return path


def check_columns(path: Path) -> None:
    """Fail with the list of missing columns if the CSV header doesn't match (PIPE-04)."""
    try:
        header = pd.read_csv(path, nrows=0, encoding="utf-8", encoding_errors="replace")
    except Exception as exc:
        raise _unreadable(path, exc) from exc
    missing = [c for c in REQUIRED_COLUMNS if c not in header.columns]
    if missing:
        raise DataLoadError(
            f"{path} is missing required column(s): {', '.join(missing)}. "
            "The upstream dataset may have changed; check HF_DATASET_REVISION."
        )


def iter_raw_chunks(path: Path, chunksize: int = DEFAULT_CHUNKSIZE) -> Iterator[pd.DataFrame]:
    """Yield the required columns as all-string DataFrames, ``chunksize`` rows at a time.

    Chunking lets the pipeline turn the bulky ``reviews_list`` column into short snippets and
    discard it before the next chunk is read (DATA-45, PIPE-10). Only empty cells become null;
    strings like ``"NA"`` are kept for the cleaner to judge. The encoding is always explicit,
    because the Windows default (cp1252) garbles this file (PIPE-06). Quoted fields with embedded
    newlines are handled by the C parser (PIPE-05).
    """
    check_columns(path)
    reader = pd.read_csv(
        path,
        usecols=list(REQUIRED_COLUMNS),
        dtype=str,
        encoding="utf-8",
        encoding_errors="replace",
        keep_default_na=False,
        na_values=[""],
        chunksize=chunksize,
    )
    try:
        with reader:
            yield from reader
    except (pd.errors.ParserError, UnicodeError, OSError) as exc:  # truncated download (PIPE-03)
        raise _unreadable(path, exc) from exc


def read_raw_csv(path: Path) -> pd.DataFrame:
    """Read the whole CSV at once (convenient for tests and small files)."""
    return pd.concat(list(iter_raw_chunks(path)), ignore_index=True)


def _unreadable(path: Path, exc: Exception) -> DataLoadError:
    return DataLoadError(
        f"Could not parse {path} ({type(exc).__name__}: {exc}). The download may be incomplete: "
        "delete the cached file (or the RAW_DATA_DIR folder) and run scripts/build_data.py again."
    )
