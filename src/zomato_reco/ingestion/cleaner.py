"""Pure parsing/cleaning functions for each raw column (architecture section 3.1, step 3).

Every function here takes one raw cell (usually ``str | None``; pandas may hand over ``NaN``)
and never raises on bad input: unparseable values become ``None`` / ``[]`` / ``False`` / ``0``
and the pipeline counts them in the data-quality report.

Edge cases: DATA-01 to DATA-46, DUP-05 (docs/edge-case.md).
"""

from __future__ import annotations

import ast
import hashlib
import math
import re
import unicodedata

import pandas as pd

MAX_SNIPPETS = 3
MAX_SNIPPET_CHARS = 200
ELLIPSIS = "…"

# Raw `rate` values that mean "no rating yet" rather than "bad data" (DATA-03, DATA-04).
UNRATED_TOKENS = frozenset({"NEW", "-"})

_WHITESPACE_RE = re.compile(r"\s+")
_LITERAL_BYTE_ESCAPE_RE = re.compile(r"\\x[0-9a-fA-F]{2}")
# Runs of Latin-1 supplement / C1 characters: where mojibake lives (DATA-36).
_HIGH_LATIN1_RUN_RE = re.compile(r"[\u0080-ÿ]+")
_MOJIBAKE_MARK_RE = re.compile(r"[\u0080-\u009fÂÃ]")
_RATED_PREFIX_RE = re.compile(r"^\s*RATED\b", re.IGNORECASE)
_ADDRESS_PUNCT_RE = re.compile(r"[^\w\s]")


# --------------------------------------------------------------------------- helpers


def _is_missing(raw: object) -> bool:
    if raw is None or raw is pd.NA:
        return True
    return isinstance(raw, float) and math.isnan(raw)


def _as_text(raw: object) -> str | None:
    """Raw cell -> stripped string, or ``None`` for null / blank."""
    if _is_missing(raw):
        return None
    text = str(raw).strip()
    return text or None


def _repair_run(run: str) -> str:
    """Repair one run of U+0080-U+00FF characters.

    The dataset contains text that was UTF-8 encoded and then decoded as Latin-1/cp1252, often
    several times over ("CafÃÂÃÂ…©" -> "Café"). Each round undoes one layer. Runs without a
    mojibake marker are legitimate text ("é", "¼") and are kept. Runs that can't be repaired are
    unrecoverable byte garbage and are dropped, except lone cp1252 punctuation ("\\x92" -> "’").
    """
    if not _MOJIBAKE_MARK_RE.search(run):
        return run
    text = run
    for _ in range(16):  # the worst real-world case seen is 8 layers
        repaired = None
        for codec in ("latin-1", "cp1252"):
            try:
                repaired = text.encode(codec).decode("utf-8")
                break
            except UnicodeError:
                continue
        if repaired is None or repaired == text:
            break
        text = repaired
        if not _MOJIBAKE_MARK_RE.search(text):
            return text
    try:  # stray cp1252 characters decoded as Latin-1, e.g. smart quotes
        fixed = run.encode("latin-1").decode("cp1252")
    except UnicodeError:
        return ""
    return "" if _MOJIBAKE_MARK_RE.search(fixed) else fixed


def clean_text(raw: object) -> str:
    """Normalize free text for storage, prompts and the UI (DATA-36).

    Repairs mojibake, strips literal ``\\xNN`` escapes and non-printable characters, and collapses
    all whitespace (including newlines) to single spaces. Null -> ``""``.
    """
    text = _as_text(raw)
    if text is None:
        return ""
    text = _LITERAL_BYTE_ESCAPE_RE.sub("", text)
    text = _HIGH_LATIN1_RUN_RE.sub(lambda m: _repair_run(m.group()), text)
    text = unicodedata.normalize("NFC", text)
    text = "".join(ch if ch.isspace() or unicodedata.category(ch)[0] != "C" else " " for ch in text)
    return _WHITESPACE_RE.sub(" ", text).strip()


# --------------------------------------------------------------------------- scalar columns


def parse_rating(raw: object) -> float | None:
    """``"4.1/5"``, ``"4.1 /5"``, ``"4.1"`` -> ``4.1``.

    ``NEW``, ``-``, null, garbage and out-of-range values -> ``None``. Out-of-range values
    are never clamped (DATA-07).
    """
    text = _as_text(raw)
    if text is None:
        return None
    text = _WHITESPACE_RE.sub("", text)
    if text.upper() in UNRATED_TOKENS:
        return None
    if text.endswith("/5"):
        text = text[:-2]
    try:
        value = float(text)
    except ValueError:
        return None
    if math.isnan(value) or not 0.0 <= value <= 5.0:
        return None
    return value


def parse_cost(raw: object) -> int | None:
    """``"1,200"`` -> ``1200``. Null, non-numeric, zero or negative -> ``None`` (DATA-10 to 13)."""
    text = _as_text(raw)
    if text is None:
        return None
    text = text.replace(",", "").replace(" ", "")
    try:
        value = float(text)
    except ValueError:
        return None
    if math.isnan(value) or math.isinf(value) or value <= 0 or value != int(value):
        return None
    return int(value)


def parse_votes(raw: object) -> int:
    """Vote count; null, non-numeric or negative -> ``0`` (DATA-33)."""
    text = _as_text(raw)
    if text is None:
        return 0
    try:
        value = float(text.replace(",", ""))
    except ValueError:
        return 0
    if math.isnan(value) or math.isinf(value) or value < 0:
        return 0
    return int(value)


def parse_bool(raw: object) -> bool:
    """Case-insensitive ``"yes"`` -> ``True``; anything else -> ``False`` (DATA-32)."""
    text = _as_text(raw)
    return text is not None and text.lower() == "yes"


# --------------------------------------------------------------------------- list columns


def normalize_item(item: str) -> str:
    """Matching form of a list item: lowercase, whitespace collapsed (DATA-23)."""
    return _WHITESPACE_RE.sub(" ", item).strip().lower()


def split_list(raw: object) -> list[str]:
    """``"North Indian, Chinese"`` -> ``["North Indian", "Chinese"]`` (display form).

    Trims items, drops empty ones (DATA-22) and removes case-insensitive duplicates, keeping the
    first occurrence and the original order (DATA-24). Null -> ``[]`` (DATA-21, DATA-25).
    """
    text = clean_text(raw)
    items: list[str] = []
    seen: set[str] = set()
    for part in text.split(","):
        item = part.strip()
        key = normalize_item(item)
        if key and key not in seen:
            seen.add(key)
            items.append(item)
    return items


def normalize_list(items: list[str]) -> list[str]:
    """Lowercase matching variants of :func:`split_list` output, e.g. ``["north indian"]``."""
    return [normalize_item(item) for item in items]


# --------------------------------------------------------------------------- reviews


def truncate_text(text: str, max_chars: int = MAX_SNIPPET_CHARS) -> str:
    """Cut at a word boundary and add ``…`` so the result is at most ``max_chars`` (DATA-43)."""
    if len(text) <= max_chars:
        return text
    cut = text[: max_chars - 1]
    space = cut.rfind(" ")
    if space >= max_chars // 2:  # don't throw away most of the text for one long word
        cut = cut[:space]
    return cut.rstrip(" ,;:.-") + ELLIPSIS


def parse_reviews(
    raw: object, max_snippets: int = MAX_SNIPPETS, max_chars: int = MAX_SNIPPET_CHARS
) -> tuple[list[str], bool]:
    """Like :func:`extract_review_snippets`, but also report whether ``raw`` was malformed.

    Returns ``(snippets, malformed)``. Null and ``"[]"`` are *not* malformed.
    """
    text = _as_text(raw)
    if text is None:
        return [], False
    try:
        parsed = ast.literal_eval(text)  # literals only; never eval (DATA-42)
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
        return [], True
    if not isinstance(parsed, list | tuple):
        return [], True

    snippets: list[str] = []
    for entry in parsed:
        if len(snippets) >= max_snippets:
            break
        if isinstance(entry, tuple | list) and len(entry) >= 2:
            body = entry[1]
        elif isinstance(entry, str):
            body = entry
        else:
            continue
        if not isinstance(body, str):
            continue
        body = clean_text(_RATED_PREFIX_RE.sub("", body, count=1))
        if body:  # rating-only entries don't count toward the limit (DATA-46)
            snippets.append(truncate_text(body, max_chars))
    return snippets, False


def extract_review_snippets(
    raw: object, max_snippets: int = MAX_SNIPPETS, max_chars: int = MAX_SNIPPET_CHARS
) -> list[str]:
    """Up to ``max_snippets`` cleaned review texts of at most ``max_chars`` each (DATA-40 to 46).

    ``raw`` is the dataset's ``reviews_list`` string, e.g.
    ``"[('Rated 4.0', 'RATED\\n  A beautiful place…'), …]"``. Malformed input -> ``[]``.
    """
    return parse_reviews(raw, max_snippets, max_chars)[0]


# --------------------------------------------------------------------------- identity


def normalize_address(raw: object) -> str:
    """Dedup-key form of an address (DUP-05).

    Lowercase, punctuation stripped, whitespace collapsed.
    """
    text = _ADDRESS_PUNCT_RE.sub(" ", clean_text(raw).lower())
    return _WHITESPACE_RE.sub(" ", text).strip()


def make_id(name: str, address_key: str) -> str:
    """Stable 12-hex-character ID from the dedup key (arch section 3.1, step 5)."""
    return hashlib.sha1(f"{name}\x1f{address_key}".encode()).hexdigest()[:12]
