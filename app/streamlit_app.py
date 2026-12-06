"""Streamlit UI (docs/architecture.md section 5.10): a thin layer over RecommendationService.

Usage: streamlit run app/streamlit_app.py

Results appear only after the form is submitted and stay until the next submit. The look comes
from .streamlit/config.toml (dark theme) and style.css. Cards are built as HTML, so every dataset,
user and AI value is HTML-escaped; dataset text placed in Markdown is Markdown-escaped.

Edge cases: UI-01 to UI-13, LLM-31, LLM-33, FREE-02, OPS-04 (docs/edge-case.md).
"""

from __future__ import annotations

import html
import re
from pathlib import Path

import streamlit as st
from pydantic import ValidationError

from zomato_reco.config import Settings
from zomato_reco.core.budget import display_range
from zomato_reco.core.candidate_selector import NO_MATCH_MESSAGE, InvalidPreferencesError
from zomato_reco.core.prompt_builder import MAX_EXTRA_PREFERENCES_CHARS
from zomato_reco.data.repository import RepositoryError
from zomato_reco.logging_config import configure_logging, get_logger
from zomato_reco.models import (
    Budget,
    Recommendation,
    RecommendationResult,
    Restaurant,
    UserPreferences,
)
from zomato_reco.services.recommender import (
    FAILURE_MESSAGE,
    RecommendationError,
    RecommendationService,
    create_service,
)

log = get_logger("app")

CACHE_TTL_S = 600
CACHE_MAX_ENTRIES = 100
APP_NAME = "Table Finder"
HEADER_NOTE = "Covers restaurants in Bangalore. Data from a static Zomato dataset snapshot."
SPINNER_TEXT = "Finding the best spots…"
SKELETON_CARDS = 3
WELCOME_TEXT = "Choose your preferences, then select <b>Get recommendations</b>."
FALLBACK_NOTICE = "AI explanations unavailable right now. Picks are ranked by rating."
NOT_AI_MARKER = "Not AI-explained: added from the rating ranking."
NO_RESULTS_HINT = (
    "No matches this time. Try another neighbourhood or budget, or remove the cuisine "
    "or rating filter."
)
BUILD_COMMAND = "python scripts/build_data.py"
STYLE_PATH = Path(__file__).with_name("style.css")
QUICK_PICKS = [
    "Family-friendly",
    "Quick service",
    "Outdoor seating",
    "Good for groups",
    "Great desserts",
]

_MARKDOWN_SPECIAL = re.compile(r"([\\`*_{}\[\]<>()#+\-.!|~$:])")


def icon(name: str) -> str:
    """A decorative icon. The shapes live in style.css (.i-<name>): st.html strips inline SVG."""
    return f'<span class="tf-icon i-{name}" aria-hidden="true"></span>'


# ---------------------------------------------------------------- service and cache


@st.cache_resource(show_spinner="Loading restaurant data…")
def load_service() -> tuple[RecommendationService, Settings]:
    """Built once per server process and shared by every session (UI-13)."""
    settings = Settings()
    configure_logging(settings.log_level)
    return create_service(settings), settings


@st.cache_data(ttl=CACHE_TTL_S, max_entries=CACHE_MAX_ENTRIES, show_spinner=False)
def cached_recommend(prefs_json: str, _service: RecommendationService) -> RecommendationResult:
    return _service.recommend(UserPreferences.model_validate_json(prefs_json))


def recommend(prefs: UserPreferences, service: RecommendationService) -> RecommendationResult:
    """One LLM call per preference set while the cache lasts (UI-02)."""
    key = prefs.model_dump_json()
    result = cached_recommend(key, service)
    if result.source == "fallback" and result.recommendations:
        # Don't keep a failure: the next submit should try the LLM again.
        cached_recommend.clear(key, service)
    return result


# ---------------------------------------------------------------- input


def preference_form(service: RecommendationService, settings: Settings) -> UserPreferences | None:
    """The sidebar form. Returns the preferences only on the run in which it was submitted."""
    repository = service.repository
    locations = repository.locations()
    popular = repository.popular_locations(1)
    # The label already says "for two", so the ranges leave it out.
    ranges = " · ".join(
        f"{budget.value.title()}: "
        + display_range(budget, settings.budget_low_max, settings.budget_medium_max).removesuffix(
            " for two"
        )
        for budget in Budget
    )

    with st.sidebar:
        st.html(
            f'<div class="brand"><span class="brand-name"><span class="logo">{icon("restaurant")}'
            f'</span>{APP_NAME}</span><span class="city">BLR</span></div>'
            '<div class="form-title"><h2>Your preferences</h2><p>Tell us what you fancy.</p></div>'
        )
        with st.form("preferences", border=False):
            location = st.selectbox(
                "Neighbourhood",
                locations,
                index=locations.index(popular[0]) if popular else 0,
                help="Start typing to search.",
            )
            budget = st.segmented_control(
                "Budget for two",
                list(Budget),
                default=Budget.MEDIUM,
                required=True,
                format_func=lambda b: b.value.title(),
                width="stretch",
            )
            st.html(f'<p class="hint num">{html.escape(ranges)}</p>')
            cuisines = st.multiselect("Cuisines", repository.cuisines(), placeholder="Any cuisine")
            min_rating = st.slider(
                "Minimum rating",
                0.0,
                5.0,
                0.0,
                step=0.1,
                format="%.1f",
                help="0.0 means any rating.",
            )
            picks = st.pills("Nice to have", QUICK_PICKS, selection_mode="multi")
            extra = st.text_input(
                "Anything else?",
                max_chars=MAX_EXTRA_PREFERENCES_CHARS,
                placeholder="e.g. quiet, good for a date",
            )
            include_unrated = st.toggle("Include new / unrated places")
            submitted = st.form_submit_button(
                "Get recommendations", type="primary", width="stretch"
            )

    if not submitted:
        return None
    return UserPreferences(
        location=location,
        budget=budget,
        cuisines=cuisines,
        min_rating=min_rating or None,
        include_unrated=include_unrated,
        extra_preferences=combine_wishes(extra, picks),
    )


def combine_wishes(typed: str, picks: list[str]) -> str:
    """One free-text preference. Typed text comes first, so a length cut spares it."""
    return ", ".join(part for part in [typed.strip(), *picks] if part)


# ---------------------------------------------------------------- output


def escape(text: str) -> str:
    """Make dataset or user text safe to place inside Streamlit Markdown."""
    return _MARKDOWN_SPECIAL.sub(r"\\\1", text)


def chips(labels: list[str]) -> str:
    items = "".join(f'<span class="chip">{html.escape(label)}</span>' for label in labels)
    return f'<div class="chips">{items}</div>'


def show_welcome(service: RecommendationService) -> None:
    repository = service.repository
    stats = [
        (len(repository), "restaurants"),
        (len(repository.locations()), "neighbourhoods"),
        (len(repository.cuisines()), "cuisines"),
    ]
    steps = [
        ("tune", "1. Set your filters", "Pick a neighbourhood, budget, cuisines and rating."),
        ("edit", "2. Add your wishes", "Say what matters: family-friendly, quiet, quick."),
        ("sparkle", "3. Get your shortlist", "Top picks, each with a reason it fits you."),
    ]
    tiles = "".join(
        f'<div class="tile"><strong>{count:,}</strong><span>{label}</span></div>'
        for count, label in stats
    )
    guide = "".join(
        f'<div class="tile step">{icon(name)}<h3>{title}</h3><p>{text}</p></div>'
        for name, title, text in steps
    )
    st.html(
        f'<div class="welcome"><div class="grid">{tiles}</div><div class="grid">{guide}</div>'
        f'<div class="cta">{icon("arrow_back")}<span>{WELCOME_TEXT}</span></div></div>'
    )


def loading_html() -> str:
    """Skeleton cards shown while the recommendation request runs (UI-05)."""
    card = (
        '<div class="card" aria-hidden="true">'
        '<div class="card-head"><div class="card-id" style="flex:1">'
        '<div class="sk dot"></div><div class="sk-lines">'
        '<div class="sk" style="width:45%;height:20px"></div><div class="sk" style="width:65%">'
        "</div></div></div>"
        '<div class="sk pill" style="width:64px;height:28px"></div></div>'
        '<div class="chips"><div class="sk pill" style="width:96px"></div>'
        '<div class="sk pill" style="width:80px"></div></div>'
        '<div class="why"><div class="sk" style="width:80px;height:12px"></div>'
        '<div class="sk"></div><div class="sk" style="width:83%"></div></div>'
        '<div class="card-foot"><div class="sk" style="width:96px"></div>'
        '<div class="sk pill" style="width:96px"></div></div>'
        "</div>"
    )
    return (
        '<div class="loading" role="status" aria-busy="true">'
        f'<div class="loading-head"><span class="spin"></span>{SPINNER_TEXT}</div>'
        f"{card * SKELETON_CARDS}</div>"
    )


def show_results(
    prefs: UserPreferences, result: RecommendationResult, service: RecommendationService
) -> None:
    heading = "Top picks in" if result.recommendations else "No picks found in"
    # The chips say which preferences these results answer (UI-03).
    st.html(
        f'<section class="results-head"><h2>{heading} {html.escape(prefs.location)}</h2>'
        f"{chips(describe(prefs))}</section>"
    )
    if len(prefs.extra_preferences) > MAX_EXTRA_PREFERENCES_CHARS:  # FREE-02
        st.caption(f"Only the first {MAX_EXTRA_PREFERENCES_CHARS} characters of your wishes count.")

    for message in result.relaxations:  # UI-10
        if message != NO_MATCH_MESSAGE:
            st.info(escape(message), icon=":material/info:")

    if not result.recommendations:  # UI-11; checked first: an empty result is also "fallback"
        popular = ", ".join(service.repository.popular_locations())
        st.html(
            f'<div class="empty" role="status">{icon("search")}<div>'
            f"<p>{html.escape(NO_RESULTS_HINT)}</p>"
            f'<p class="popular">Popular neighbourhoods: <span>{html.escape(popular)}</span></p>'
            "</div></div>"
        )
        return

    if result.source == "fallback":  # UI-09
        st.warning(FALLBACK_NOTICE, icon=":material/warning:")
    if result.summary:  # LLM-31
        st.html(
            f'<div class="summary"><span class="label">Summary</span>'
            f"<p>{html.escape(result.summary)}</p></div>"
        )

    for item in result.recommendations:
        # In a fallback result the notice covers every card, so only topped-up cards are marked.
        mark = result.source == "llm" and not item.ai_explained
        st.html(card_html(item, mark_not_ai=mark))


def rating_html(restaurant: Restaurant) -> str:
    if restaurant.is_unrated:  # UI-08
        return (
            '<div class="rating new"><span class="score">New</span>'
            "<small>no rating yet</small></div>"
        )
    tier = "high" if restaurant.rating >= 4.0 else "mid" if restaurant.rating >= 3.0 else "low"
    votes = "vote" if restaurant.votes == 1 else "votes"
    return (
        f'<div class="rating {tier}"><span class="score">{icon("star")}{restaurant.rating:.1f}'
        f"</span><small>{restaurant.votes:,} {votes}</small></div>"
    )


def card_html(item: Recommendation, *, mark_not_ai: bool) -> str:
    """One recommendation. Every text value is escaped, so none of it is read as HTML (LLM-33)."""
    r = item.restaurant
    top = item.rank == 1
    # Location and address tell chain branches apart (UI-06).
    place = r.location if not r.address else f"{r.location} · {r.address}"
    cost = (
        f'<span class="cost">₹{r.cost_for_two:,} for two</span>'
        if r.cost_for_two is not None
        else '<span class="cost missing">Cost not listed</span>'
    )
    tags = (f'<span class="tag">{icon("event")}Table booking</span>' if r.book_table else "") + (
        f'<span class="tag">{icon("bag")}Online order</span>' if r.online_order else ""
    )
    label = "Why it fits" if item.ai_explained else "At a glance"
    marker = f'<p class="note">{NOT_AI_MARKER}</p>' if mark_not_ai else ""
    badge = '<span class="badge-top">Top pick</span>' if top else ""
    return (
        f'<article class="card{" top" if top else ""}">'
        f'<div class="card-head"><div class="card-id"><div class="rank">{item.rank}</div>'
        f'<div class="title"><div class="name"><h3>{html.escape(r.name)}</h3>{badge}</div>'
        f'<p class="place">{icon("location")}<span>{html.escape(place)}</span></p></div></div>'
        f"{rating_html(r)}</div>"
        f"{chips(r.cuisines or ['Cuisine not listed'])}"
        f'<div class="why"><span class="label">{label}</span>'
        f"<p>{html.escape(item.explanation)}</p></div>"
        f"{marker}"
        f'<div class="card-foot">{cost}<div class="tags">{tags}</div></div>'
        "</article>"
    )


def describe(prefs: UserPreferences) -> list[str]:
    parts = [f"{prefs.budget.value.title()} budget", ", ".join(prefs.cuisines) or "Any cuisine"]
    if prefs.min_rating is not None:
        parts.append(f"Rated {prefs.min_rating:.1f}+")
    if prefs.include_unrated:
        parts.append("New places included")
    if prefs.extra_preferences:
        parts.append(f"“{prefs.extra_preferences}”")
    return parts


# ---------------------------------------------------------------- page


def run_app() -> None:
    try:
        service, settings = load_service()
    except RepositoryError as exc:  # UI-01, CFG-05, CFG-06
        st.error("The restaurant data isn't ready. Build it, then reload this page:")
        st.code(BUILD_COMMAND, language="bash")
        st.caption(escape(str(exc)))
        return
    except ValidationError as exc:  # CFG-02 to CFG-04
        # Only setting names and messages: the rejected values could include secrets.
        problems = [
            f"{'.'.join(map(str, e['loc'])) or 'settings'}: {e['msg']}" for e in exc.errors()
        ]
        st.error("Invalid configuration. Check your .env file and restart the app.")
        st.text("\n".join(problems))
        return

    prefs = preference_form(service, settings)
    if prefs is not None:
        # Drop the old results first, so a failed request can't leave them on screen (UI-03).
        st.session_state.pop("submission", None)
        loading = st.empty()
        loading.html(loading_html())  # UI-05
        try:
            st.session_state["submission"] = (prefs, recommend(prefs, service))
        except (InvalidPreferencesError, RecommendationError) as exc:
            loading.empty()
            st.error(escape(str(exc)))
            return
        loading.empty()

    if "submission" not in st.session_state:
        show_welcome(service)
        return
    show_results(*st.session_state["submission"], service)


def main() -> None:
    st.set_page_config(page_title=APP_NAME, page_icon="🍽️")
    st.html(STYLE_PATH)
    st.html(
        '<div class="hero"><h1>Find your next <span>favourite table</span></h1>'
        f"<p>{HEADER_NOTE}</p></div>"  # OPS-04
    )
    try:
        run_app()
    except Exception:  # never show a raw traceback; st.rerun/st.stop are not Exceptions
        log.exception("ui_unexpected_error")
        st.error(FAILURE_MESSAGE)


if __name__ == "__main__":
    main()
