"""Candidate selection: hard filters, relaxation ladder, ranking. IDs refer to docs/edge-case.md."""

from __future__ import annotations

import pytest

from factories import make_frame, make_row, many
from zomato_reco.core.candidate_selector import (
    NO_MATCH_MESSAGE,
    CandidateSelector,
    InvalidPreferencesError,
)
from zomato_reco.data.repository import RestaurantRepository
from zomato_reco.models import UserPreferences


@pytest.fixture
def select(make_settings):
    """``select(rows, **prefs)`` with MIN_CANDIDATES=3 and MAX_CANDIDATES=10 unless overridden."""

    def _select(rows, *, minimum=3, maximum=10, **prefs):
        settings = make_settings(min_candidates=minimum, max_candidates=maximum, top_n=1)
        selector = CandidateSelector(RestaurantRepository(make_frame(*rows)), settings)
        prefs.setdefault("location", "Indiranagar")
        prefs.setdefault("budget", "low")
        return selector.select(UserPreferences(**prefs))

    return _select


def names(result) -> list[str]:
    return [c.restaurant.name for c in result.candidates]


# --------------------------------------------------------------------------- hard filters


def test_FILT_02_location_filter_is_case_insensitive(select) -> None:
    rows = [make_row("Here"), make_row("There", location="BTM")]
    result = select(rows, minimum=1, location="  indiranagar ")  # IN-03
    assert names(result) == ["Here"]
    assert result.relaxations == []
    assert names(select(rows, minimum=1, location="btm")) == ["There"]


def test_budget_filter(select) -> None:
    rows = [
        make_row("Cheap", cost_for_two=300),
        make_row("Mid", cost_for_two=301),
        make_row("Posh", cost_for_two=900),
        make_row("Unknown", cost_for_two=None),  # FILT-14
    ]
    assert names(select(rows, minimum=1, budget="low")) == ["Cheap"]
    assert names(select(rows, minimum=1, budget="medium")) == ["Mid"]
    assert names(select(rows, minimum=1, budget="high")) == ["Posh"]


def test_FILT_14_unknown_cost_never_appears_even_after_relaxing(select) -> None:
    result = select([make_row("Unknown", cost_for_two=None)])
    assert result.candidates == []


@pytest.mark.parametrize(
    ("cuisines", "expected"),
    [
        (["Italian"], {"Pasta", "Both"}),  # IN-21
        (["Italian", "Chinese"], {"Pasta", "Wok", "Both"}),  # IN-22: any, not all (Curry out)
        (["  italian "], {"Pasta", "Both"}),  # IN-24
        ([], {"Pasta", "Wok", "Both", "Plain", "Curry"}),  # IN-20
    ],
)
def test_cuisine_filter(select, cuisines, expected) -> None:
    rows = [
        make_row("Pasta", cuisines=["Italian"]),
        make_row("Wok", cuisines=["Chinese"]),
        make_row("Both", cuisines=["Chinese", "Italian"]),
        make_row("Plain", cuisines=[]),  # FILT-15
        make_row("Curry", cuisines=["Thai"]),
    ]
    result = select(rows, minimum=1, cuisines=cuisines)
    assert set(names(result)) == expected
    assert result.relaxations == []


def test_IN_25_cuisine_match_is_exact(select) -> None:
    rows = [make_row("Fusion", cuisines=["Indo-Chinese"]), make_row("Wok", cuisines=["Chinese"])]
    assert names(select(rows, minimum=1, cuisines=["Chinese"])) == ["Wok"]


def test_IN_26_every_cuisine_selected_means_no_filter(select) -> None:
    rows = [
        make_row("Pasta", cuisines=["Italian"]),
        make_row("Wok", cuisines=["Chinese"]),
        make_row("Plain", cuisines=[]),
    ]
    assert set(names(select(rows, minimum=1, cuisines=["Italian"]))) == {"Pasta"}
    everything = select(rows, minimum=1, cuisines=["italian", "Chinese"])
    assert set(names(everything)) == {"Pasta", "Plain", "Wok"}


def test_IN_31_min_rating_is_inclusive(select) -> None:
    rows = [make_row("Exact", rating=4.0), make_row("Below", rating=3.9)]
    assert names(select(rows, minimum=1, min_rating=4.0)) == ["Exact"]


def test_IN_35_min_rating_is_rounded(select) -> None:
    rows = [make_row("Exact", rating=4.0)]
    assert names(select(rows, minimum=1, min_rating=4.0000001)) == ["Exact"]
    assert select(rows, minimum=1, min_rating=3.9999).relaxations == []


@pytest.mark.parametrize("min_rating", [None, 0.0, 4.0])
def test_unrated_are_excluded_unless_opted_in(select, min_rating) -> None:  # IN-33, IN-36, IN-37
    rows = [make_row("Rated", rating=4.5), make_row("New", rating=None, votes=0)]
    assert names(select(rows, minimum=1, min_rating=min_rating)) == ["Rated"]
    opted_in = select(rows, minimum=1, min_rating=min_rating, include_unrated=True)
    assert names(opted_in) == ["Rated", "New"]
    assert opted_in.candidates[1].restaurant.is_unrated


def test_FILT_10_listing_types_are_kept(select) -> None:
    result = select([make_row("Multi", listing_types=["Buffet", "Delivery"])], minimum=1)
    assert result.candidates[0].restaurant.listing_types == ["Buffet", "Delivery"]


# --------------------------------------------------------------------------- ranking and cap


def test_FILT_01_cap_order_and_refs(select) -> None:
    rows = [make_row(f"R{i:02}", rating=3.0 + i / 10) for i in range(15)]
    result = select(rows, maximum=5)
    assert names(result) == ["R14", "R13", "R12", "R11", "R10"]
    assert [c.ref for c in result.candidates] == ["R1", "R2", "R3", "R4", "R5"]
    assert result.relaxations == []


def test_SCORE_06_ties_are_broken_deterministically(select) -> None:
    rows = [
        make_row("Beta", score=4.0, votes=10),
        make_row("Alpha", score=4.0, votes=10),
        make_row("Popular", score=4.0, votes=99),
        make_row("Twin", id="b", score=4.0, votes=5),
        make_row("Twin", id="a", score=4.0, votes=5),
    ]
    first = select(rows)
    assert names(first) == ["Popular", "Alpha", "Beta", "Twin", "Twin"]
    assert [c.restaurant.id for c in first.candidates][-2:] == ["a", "b"]
    assert names(select(list(reversed(rows)))) == names(first)


# --------------------------------------------------------------------------- relaxation


def test_FILT_03_exactly_min_candidates_does_not_relax(select) -> None:
    rows = many("Match", 3) + many("Mid", 3, cost_for_two=500)
    result = select(rows, min_rating=4.0, cuisines=["Cafe"])
    assert len(result.candidates) == 3
    assert result.relaxations == []


def test_FILT_20_rating_is_lowered_first_and_only_once(select) -> None:
    rows = [make_row("A", rating=4.1), make_row("B", rating=4.0), make_row("C", rating=3.5)]
    result = select(rows, minimum=2, min_rating=4.5)
    assert names(result) == ["A", "B"]  # C stays out: lowered once, to 4.0
    assert result.relaxations == ["No matches at 4.5+. Showing 4.0+."]


def test_rating_message_counts_partial_matches(select) -> None:  # FILT-04
    rows = [make_row("A", rating=4.6), make_row("B", rating=4.2), make_row("C", rating=4.0)]
    result = select(rows, min_rating=4.5)
    assert result.relaxations == ["Only 1 match at 4.5+. Showing 4.0+."]
    assert len(result.candidates) == 3


def test_FILT_20_rating_never_goes_below_zero(select) -> None:
    result = select([make_row("A", rating=0.1)], minimum=1, min_rating=0.3)
    assert result.relaxations == ["No matches at 0.3+. Showing 0.0+."]
    assert names(result) == ["A"]


def test_IN_32_five_star_minimum(select) -> None:
    rows = many("Great", 3, rating=4.5)
    result = select(rows, min_rating=5.0)
    assert result.relaxations == ["No matches at 5.0+. Showing 4.5+."]


@pytest.mark.parametrize(
    ("budget", "expected", "mentions"),
    [
        ("low", {"Low", "Mid"}, ["medium-budget"]),
        ("medium", {"Low", "Mid", "High"}, ["low-budget", "high-budget"]),
        ("high", {"Mid", "High"}, ["medium-budget"]),
    ],
)
def test_FILT_21_budget_widens_to_adjacent_bands(select, budget, expected, mentions) -> None:
    rows = [
        make_row("Low", cost_for_two=200),
        make_row("Mid", cost_for_two=500),
        make_row("High", cost_for_two=900),
    ]
    result = select(rows, budget=budget)
    assert set(names(result)) == expected
    message = result.relaxations[0]
    assert message.startswith("Also including ")
    assert all(word in message for word in mentions)


def test_FILT_23_cuisine_is_dropped_after_budget(select) -> None:
    rows = [make_row("Pasta", cuisines=["Italian"]), *many("Cafe", 3)]
    result = select(rows, cuisines=["Italian"])
    assert set(names(result)) == {"Pasta", "Cafe1", "Cafe2", "Cafe3"}
    assert len(result.relaxations) == 2
    assert "budget" in result.relaxations[0]
    assert result.relaxations[1] == "Only 1 Italian place matched, so also showing other cuisines."


def test_IN_23_unknown_cuisine(select) -> None:
    result = select(many("Cafe", 3), cuisines=["Peruvian"])
    assert len(result.candidates) == 3
    assert result.relaxations[-1] == "No Peruvian restaurants found, so showing other cuisines."


def test_cuisine_message_names_every_cuisine(select) -> None:
    rows = [*many("Cafe", 3), make_row("Far", location="BTM", cuisines=["Thai", "Italian"])]
    result = select(rows, cuisines=["italian", "thai"])
    assert "No Italian or Thai places matched, so showing other cuisines." in result.relaxations


def test_FILT_25_inapplicable_steps_are_silent(select) -> None:
    # No minimum rating and no cuisine: only budget and location can be relaxed.
    result = select([make_row("Only")])
    assert len(result.relaxations) == 2
    assert "budget" in result.relaxations[0]
    assert result.relaxations[1] == "Also including places near Indiranagar."


def test_FILT_26_stops_at_the_first_step_that_is_enough(select) -> None:
    rows = [make_row("A", rating=4.5), make_row("B", rating=4.1), make_row("C", rating=4.0)]
    rows += many("Mid", 5, cost_for_two=500)
    result = select(rows, min_rating=4.5, cuisines=["Cafe"])
    assert names(result) == ["A", "B", "C"]
    assert result.relaxations == ["Only 1 match at 4.5+. Showing 4.0+."]


def test_ladder_order_and_messages(select) -> None:
    rows = [
        make_row("Near", location="Domlur", areas=["Indiranagar"], cost_for_two=500, rating=4.1),
        make_row("Home", cuisines=["Thai"], rating=2.0),
    ]
    result = select(rows, min_rating=4.5, cuisines=["Italian"])
    assert [m.split(".")[0] for m in result.relaxations] == [
        "No matches at 4",  # rating
        "Also including medium-budget (₹301–600 for two) options",  # budget
        "No Italian restaurants found, so showing other cuisines",  # cuisine
        "Also including places near Indiranagar",  # location
    ]
    assert names(result) == ["Near"]


# --------------------------------------------------------------------------- location widening


def test_FILT_24_location_is_relaxed_only_to_overlapping_areas(select) -> None:
    rows = [
        make_row("Home", areas=["Indiranagar", "Old Airport Road"]),
        make_row("Neighbour", location="Domlur", areas=["Old Airport Road"]),
        make_row("Faraway", location="Whitefield", areas=["Whitefield"]),
    ]
    result = select(rows)
    assert set(names(result)) == {"Home", "Neighbour"}
    assert result.relaxations[-1] == "Also including places near Indiranagar."


def test_location_is_not_relaxed_when_cuisine_drop_is_enough(select) -> None:
    rows = [*many("Cafe", 3), make_row("Far", location="Domlur", areas=["Indiranagar"])]
    result = select(rows, cuisines=["Italian"])
    assert "Far" not in names(result)
    assert not any("places near" in m for m in result.relaxations)


def test_rare_listings_do_not_count_as_nearby(select) -> None:
    # Only 1 of 20 Indiranagar places is also listed in Whitefield: below the 10% share.
    rows = [make_row(f"Home{i}", cost_for_two=900) for i in range(19)]
    rows.append(make_row("Stray", areas=["Indiranagar", "Whitefield"], cost_for_two=900))
    rows.append(make_row("Faraway", location="Whitefield", areas=["Whitefield"]))
    result = select(rows)
    assert "Faraway" not in names(result)


def test_FILT_22_closest_matches_survive_the_cap(select) -> None:
    exact = make_row("Exact", rating=3.0)
    better = [
        make_row(f"Near{i}", location="Domlur", areas=["Indiranagar"], rating=4.9)
        for i in range(10)
    ]
    result = select([exact, *better], maximum=5)
    assert len(result.candidates) == 5  # FILT-29
    assert names(result)[-1] == "Exact"  # kept, and still ordered by score
    assert [c.ref for c in result.candidates] == ["R1", "R2", "R3", "R4", "R5"]


def test_FILT_27_nothing_matches(select) -> None:
    rows = [
        make_row("Far", location="Whitefield", cuisines=["Thai"]),
        make_row("New", rating=None),
    ]
    result = select(rows, min_rating=4.0, cuisines=["Cafe"])
    assert result.candidates == []
    assert result.relaxations[-1] == NO_MATCH_MESSAGE
    assert len(result.relaxations) == 5


def test_FILT_28_few_results_are_not_padded(select) -> None:
    rows = [make_row("Only"), make_row("Far", location="Whitefield")]
    result = select(rows)
    assert names(result) == ["Only"]
    assert NO_MATCH_MESSAGE not in result.relaxations


# --------------------------------------------------------------------------- input validation


def test_IN_02_unknown_location(select) -> None:
    rows = [*many("Home", 2), make_row("Far", location="Whitefield")]
    with pytest.raises(InvalidPreferencesError, match="only cover Bangalore") as info:
        select(rows, location="Delhi")
    assert info.value.suggestions == ["Indiranagar", "Whitefield"]  # most restaurants first


def test_IN_04_typo_gets_a_suggestion(select) -> None:
    with pytest.raises(InvalidPreferencesError, match="Did you mean Indiranagar\\?") as info:
        select([make_row("Home")], location="Indranagar")
    assert info.value.suggestions == ["Indiranagar"]


@pytest.mark.parametrize("city", ["Bangalore", " bengaluru "])
def test_IN_06_city_name(select, city) -> None:
    rows = [make_row("Home"), make_row("East", location="East Bangalore")]
    with pytest.raises(InvalidPreferencesError, match="Pick a neighbourhood") as info:
        select(rows, location=city)
    assert info.value.suggestions == ["East Bangalore", "Indiranagar"]


@pytest.mark.parametrize("bad", [6.0, -1.0, float("nan")])
def test_out_of_range_rating_is_rejected_even_if_unvalidated(make_settings, bad) -> None:
    selector = CandidateSelector(RestaurantRepository(make_frame(make_row("A"))), make_settings())
    prefs = UserPreferences(location="Indiranagar", budget="low").model_copy(
        update={"min_rating": bad}
    )
    with pytest.raises(InvalidPreferencesError, match="between 0 and 5"):
        selector.select(prefs)


def test_extra_preferences_do_not_filter(select) -> None:
    result = select(many("Cafe", 3), extra_preferences="rooftop in Whitefield")
    assert len(result.candidates) == 3
    assert result.relaxations == []
