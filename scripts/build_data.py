"""Build data/processed/restaurants.parquet from the raw Hugging Face dataset.

Usage:
    python scripts/build_data.py                 # download (first run only) and build
    python scripts/build_data.py --csv path.csv  # build from a local raw CSV instead
    python scripts/build_data.py --output out.parquet

Prints the data-quality report and saves it next to the Parquet file as
data_quality_report.txt. Exit code 0 on success, 1 on a download or data error.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from zomato_reco.config import Settings
from zomato_reco.ingestion.loader import DataLoadError
from zomato_reco.ingestion.pipeline import run_pipeline
from zomato_reco.logging_config import configure_logging


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", type=Path, help="local raw zomato.csv (skips the download)")
    parser.add_argument("--output", type=Path, help="output Parquet path (default: DATA_PATH)")
    args = parser.parse_args(argv)

    settings = Settings()
    configure_logging(settings.log_level)
    started = time.perf_counter()
    try:
        report = run_pipeline(settings, csv_path=args.csv, output_path=args.output)
    except DataLoadError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    # The report contains ₹/≤ symbols; don't let a cp1252 Windows console crash on them.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    print(report.format())
    output = args.output or settings.data_path
    print(f"\nWrote {output} in {time.perf_counter() - started:.1f} s.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
