"""RestaurantRepository: loading, schema checks, option lists. No network access."""

from __future__ import annotations

from pathlib import Path

import pyarrow.parquet as pq
import pytest

from factories import make_frame, make_row
from zomato_reco.data.repository import RepositoryError, RestaurantRepository
from zomato_reco.ingestion import pipeline
from zomato_reco.models import Budget

FIXTURE = Path(__file__).parent / "fixtures" / "sample_zomato.csv"


@pytest.fixture
def parquet(make_settings, tmp_path) -> Path:
    path = tmp_path / "restaurants.parquet"
    pipeline.run_pipeline(make_settings(), csv_path=FIXTURE, output_path=path)
    return path


def test_load_from_pipeline_output(parquet, make_settings) -> None:
    repo = RestaurantRepository.load(parquet, make_settings())
    assert len(repo) == 46
    assert repo.locations() == [
        "Banashankari",
        "BTM",
        "Indiranagar",
        "Jayanagar",
        "Koramangala 5th Block",
        "Whitefield",
    ]
    cuisines = repo.cuisines()
    assert "North Indian" in cuisines
    assert len(cuisines) == len({c.lower() for c in cuisines})
    assert cuisines == sorted(cuisines, key=str.casefold)

    rows = repo.query(location="banashankari", budgets=[Budget.HIGH])
    [jalsa] = repo.to_restaurants(rows)
    assert jalsa.name == "Jalsa" and jalsa.budget_band is Budget.HIGH
    assert jalsa.areas == ["Banashankari", "Basavanagudi"]


def test_unrated_and_unknown_values_become_none(parquet, make_settings) -> None:
    repo = RestaurantRepository.load(parquet, make_settings())
    rows = repo.query(location="Indiranagar", budgets=list(Budget), include_unrated=True)
    restaurants = {r.name: r for r in repo.to_restaurants(rows)}
    assert restaurants["New Place"].rating is None
    assert "Null Cost" not in restaurants


def test_thresholds_apply_without_rebuilding(parquet, make_settings) -> None:
    repo = RestaurantRepository.load(
        parquet, make_settings(budget_low_max=400, budget_medium_max=800)
    )
    rows = repo.query(location="Banashankari", budgets=[Budget.MEDIUM])
    [jalsa] = repo.to_restaurants(rows)  # cost 800: high by default, medium with 400/800
    assert jalsa.budget_band is Budget.MEDIUM


def test_vote_threshold_applies_without_rebuilding(parquet, make_settings) -> None:
    def score(threshold: int) -> float:
        repo = RestaurantRepository.load(parquet, make_settings(rating_vote_threshold=threshold))
        rows = repo.query(location="Banashankari", budgets=[Budget.HIGH])
        return repo.to_restaurants(rows)[0].score

    assert score(1) != score(5000)


def test_missing_file(tmp_path, make_settings) -> None:  # UI-01
    with pytest.raises(RepositoryError, match=r"not found.*build_data\.py"):
        RestaurantRepository.load(tmp_path / "nope.parquet", make_settings())


def test_CFG_06_corrupt_file(tmp_path, make_settings) -> None:
    path = tmp_path / "restaurants.parquet"
    path.write_bytes(b"definitely not parquet")
    with pytest.raises(RepositoryError, match=r"corrupt.*build_data\.py"):
        RestaurantRepository.load(path, make_settings())


@pytest.mark.parametrize("version", [b"0", None])
def test_CFG_05_outdated_schema(parquet, make_settings, version) -> None:
    table = pq.read_table(parquet)
    metadata = dict(table.schema.metadata)
    del metadata[pipeline.SCHEMA_VERSION_KEY]
    if version is not None:
        metadata[pipeline.SCHEMA_VERSION_KEY] = version
    pq.write_table(table.replace_schema_metadata(metadata), parquet)
    with pytest.raises(RepositoryError, match=r"outdated.*build_data\.py"):
        RestaurantRepository.load(parquet, make_settings())


def test_missing_column(parquet, make_settings) -> None:
    pq.write_table(pq.read_table(parquet).drop_columns(["areas"]), parquet)
    with pytest.raises(RepositoryError, match="areas"):
        RestaurantRepository.load(parquet, make_settings())


def test_nearby_areas_ignore_rare_listings() -> None:
    rows = [make_row(f"Home{i}", areas=["Indiranagar", "Ulsoor"]) for i in range(19)]
    rows.append(make_row("Stray", areas=["Whitefield"]))
    repo = RestaurantRepository(make_frame(*rows))
    assert repo.nearby_areas("indiranagar") == {"Indiranagar", "Ulsoor"}
    assert repo.nearby_areas("Unknown") == set()


def test_nearby_areas_always_include_the_most_common() -> None:
    rows = [make_row("A", areas=["X"]), make_row("B", areas=["Y"])]
    repo = RestaurantRepository(make_frame(*rows), nearby_min_share=0.9)
    assert repo.nearby_areas("Indiranagar") == {"X", "Y"}  # tied for most common


def test_popular_locations_and_resolution() -> None:
    rows = [make_row("A"), make_row("B", location="BTM"), make_row("C", location="BTM")]
    repo = RestaurantRepository(make_frame(*rows))
    assert repo.popular_locations(1) == ["BTM"]
    assert repo.resolve_location(" btm ") == "BTM"
    assert repo.resolve_location("Delhi") is None
    assert repo.resolve_cuisine("CAFE") == "Cafe"
