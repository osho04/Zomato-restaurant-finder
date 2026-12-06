"""Pipeline and loader tests on tests/fixtures/sample_zomato.csv. No network access."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import pytest

from zomato_reco.ingestion import loader, pipeline
from zomato_reco.models import SCHEMA_VERSION, Restaurant

FIXTURE = Path(__file__).parent / "fixtures" / "sample_zomato.csv"

# 52 raw rows - 1 null location - 1 blank name = 50; dedup merges Jalsa (3 -> 1),
# Tie Cafe (2 -> 1) and Address Variant (2 -> 1) = 46.
EXPECTED_STAGES = {
    "raw": 52,
    "dropped: null location": 1,
    "dropped: empty name": 1,
    "after cleaning": 50,
    "after dedup": 46,
    "final": 46,
}


@pytest.fixture
def settings(make_settings):
    return make_settings()


@pytest.fixture
def built(settings):
    return pipeline.build_dataset(loader.iter_raw_chunks(FIXTURE), settings)


def _row(df: pd.DataFrame, name: str) -> pd.Series:
    match = df[df["name"] == name]
    assert len(match) == 1, f"expected exactly one {name!r}, got {len(match)}"
    return match.iloc[0]


# --------------------------------------------------------------------------- loader


def test_loader_reads_only_needed_columns() -> None:  # DATA-34
    raw = loader.read_raw_csv(FIXTURE)
    assert set(raw.columns) == set(loader.REQUIRED_COLUMNS)
    assert {"phone", "url", "menu_item"}.isdisjoint(raw.columns)
    assert len(raw) == 52  # embedded newlines don't split rows (PIPE-05)


def test_loader_keeps_na_like_strings() -> None:
    raw = loader.read_raw_csv(FIXTURE)
    assert "N/A" in set(raw[loader.COL_RATE].dropna())


def test_loader_reports_missing_columns(tmp_path) -> None:  # PIPE-04
    bad = tmp_path / "bad.csv"
    pd.read_csv(FIXTURE, dtype=str).drop(columns=["rate", "votes"]).to_csv(bad, index=False)
    with pytest.raises(loader.DataLoadError, match="rate, votes"):
        list(loader.iter_raw_chunks(bad))


def test_loader_unparseable_file(tmp_path) -> None:  # PIPE-03
    bad = tmp_path / "zomato.csv"
    bad.write_bytes(b"")
    with pytest.raises(loader.DataLoadError, match="delete the cached file"):
        list(loader.iter_raw_chunks(bad))


def test_download_uses_cache_first(make_settings, monkeypatch, tmp_path) -> None:  # PIPE-02
    calls: list[bool] = []

    def fake_download(**kwargs):
        calls.append(kwargs.get("local_files_only", False))
        return str(tmp_path / "zomato.csv")

    monkeypatch.setattr("huggingface_hub.hf_hub_download", fake_download)
    path = loader.download_raw_csv(make_settings(raw_data_dir=tmp_path))
    assert path == tmp_path / "zomato.csv"
    assert calls == [True]


def test_download_failure_is_clear(make_settings, monkeypatch, tmp_path) -> None:  # PIPE-01
    def fake_download(**kwargs):
        raise ConnectionError("offline")

    monkeypatch.setattr("huggingface_hub.hf_hub_download", fake_download)
    with pytest.raises(loader.DataLoadError, match="check your network"):
        loader.download_raw_csv(make_settings(raw_data_dir=tmp_path))


# --------------------------------------------------------------------------- build


def test_stage_counts(built) -> None:
    _, report = built
    assert report.stage_rows == EXPECTED_STAGES
    assert report.invalid_values == {
        "rating": 2,  # "6.2/5", "N/A"
        "cost_for_two": 2,  # "0", "abc"
        "reviews_list (malformed)": 2,
    }


def test_chunk_size_does_not_change_result(settings, built) -> None:
    small, _ = pipeline.build_dataset(loader.iter_raw_chunks(FIXTURE, chunksize=5), settings)
    pd.testing.assert_frame_equal(small, built[0])


def test_columns_and_rows_validate_as_restaurant(built) -> None:
    df, _ = built
    assert list(df.columns) == pipeline.COLUMNS
    assert df["id"].is_unique  # DUP-06
    for record in df.drop(columns=["cuisines_norm"]).to_dict("records"):
        for key in ("rating", "cost_for_two", "budget_band"):
            record[key] = None if pd.isna(record[key]) else record[key]
        Restaurant.model_validate(record)


def test_dedup_on_fixture(built) -> None:
    df, _ = built
    jalsa = _row(df, "Jalsa")
    assert jalsa["votes"] == 775 and jalsa["rating"] == 4.1
    assert jalsa["listing_types"] == ["Buffet", "Delivery", "Dine-out"]
    assert jalsa["areas"] == ["Banashankari", "Basavanagudi"]
    assert _row(df, "Tie Cafe")["rating"] == 3.5  # tie -> first row
    assert _row(df, "Address Variant")["listing_types"] == ["Delivery", "Dine-out"]
    assert len(df[df["name"] == "Domino's Pizza"]) == 2  # chain branches


def test_cleaning_on_fixture(built) -> None:
    df, _ = built
    assert _row(df, "Space Slash")["rating"] == 3.9
    assert _row(df, "No Suffix")["rating"] == 4.1
    for name in ("New Place", "Dash Place", "Null Rating", "Out Of Range", "Not Available"):
        assert pd.isna(_row(df, name)["rating"]), name
    assert _row(df, "Pricey")["cost_for_two"] == 1200
    for name in ("Null Cost", "Zero Cost", "Text Cost"):
        row = _row(df, name)
        assert pd.isna(row["cost_for_two"]) and pd.isna(row["budget_band"]), name
    assert _row(df, "Low Edge")["budget_band"] == "low"
    assert _row(df, "Medium Edge")["budget_band"] == "medium"
    assert _row(df, "High Just Over")["budget_band"] == "high"
    assert _row(df, "No Cuisine")["cuisines"] == []
    assert _row(df, "Messy Cuisine")["cuisines"] == ["Pizza", "Cafe"]
    assert _row(df, "Dup Cuisine")["cuisines"] == ["Cafe"]
    lower_yes = _row(df, "Lower Yes")
    assert lower_yes["online_order"] and not lower_yes["book_table"]
    assert _row(df, "Bad Votes")["votes"] == 0
    assert "Café Mojibake" in set(df["name"])
    assert _row(df, "Smart Quote")["address"] == "28 McDonald’s Road"


def test_locations_and_cuisines_are_canonical(built) -> None:
    df, _ = built
    assert set(df["location"]) == {
        "Banashankari",
        "BTM",
        "Indiranagar",
        "Jayanagar",
        "Koramangala 5th Block",
        "Whitefield",
    }
    assert "No Location" not in set(df["name"])
    assert {"fast food"} & {c for items in df["cuisines"] for c in items} == set()
    assert all(
        items == [c.lower() for c in display]
        for items, display in zip(df["cuisines_norm"], df["cuisines"], strict=True)
    )


def test_reviews_on_fixture(built) -> None:
    df, _ = built
    many = _row(df, "Many Reviews")["review_snippets"]
    assert len(many) == 3 and many[0] == "First real review."
    assert all(len(s) <= 200 for s in df["review_snippets"].explode().dropna())
    assert _row(df, "Emoji Review")["review_snippets"] == ["Loved it 😍 great biryani"]
    assert _row(df, "Multiline")["review_snippets"] == ["Line one. Line two."]
    for name in ("Empty Reviews", "Null Reviews", "Malformed Reviews", "Not A List"):
        assert _row(df, name)["review_snippets"] == [], name


def test_scores(built) -> None:
    df, report = built
    unrated = _row(df, "New Place")
    assert unrated["score"] == pytest.approx(0.9 * report.rating_mean)
    assert _row(df, "Filler 2")["score"] > _row(df, "Filler 5")["score"]


def test_report_formats(built) -> None:
    _, report = built
    text = report.format()
    assert "after dedup" in text and "46" in text
    assert "low (≤300)" in text
    # A 46-row fixture is far below the expected real size: warn, don't fail (PIPE-11).
    assert any("restaurants after dedup" in w for w in report.warnings)


# --------------------------------------------------------------------------- write


def test_write_parquet_schema_and_metadata(built, tmp_path) -> None:  # CFG-05
    df, _ = built
    out = tmp_path / "processed" / "restaurants.parquet"
    pipeline.write_parquet(df, out)
    assert pq.read_schema(out).names == pipeline.COLUMNS
    assert pipeline.read_schema_version(out) == SCHEMA_VERSION
    assert not out.with_name(out.name + ".tmp").exists()
    back = pd.read_parquet(out)
    assert len(back) == len(df)
    assert list(back.loc[back["name"] == "Jalsa", "areas"].iloc[0]) == [
        "Banashankari",
        "Basavanagudi",
    ]


def test_run_pipeline_is_idempotent(settings, tmp_path) -> None:  # PIPE-09
    out = tmp_path / "restaurants.parquet"
    pipeline.run_pipeline(settings, csv_path=FIXTURE, output_path=out)
    first = out.read_bytes()
    pipeline.run_pipeline(settings, csv_path=FIXTURE, output_path=out)
    assert out.read_bytes() == first
    assert (
        (tmp_path / "data_quality_report.txt")
        .read_text(encoding="utf-8")
        .startswith("Data-quality report")
    )


def test_failed_write_keeps_old_file(built, tmp_path, monkeypatch) -> None:  # PIPE-08
    df, _ = built
    out = tmp_path / "restaurants.parquet"
    out.write_bytes(b"old")

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(pipeline.pq, "write_table", boom)
    with pytest.raises(OSError, match="disk full"):
        pipeline.write_parquet(df, out)
    assert out.read_bytes() == b"old"
    assert not out.with_name(out.name + ".tmp").exists()


def test_build_data_script_help() -> None:
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / "build_data.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0 and "--csv" in result.stdout
