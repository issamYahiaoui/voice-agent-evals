"""Text normalisation shared by every transcript comparison."""

from __future__ import annotations

import unicodedata


def normalise(text: str) -> str:
    """Lower case, no diacritics or tatweel, punctuation as spaces, single spaces."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    kept = "".join(
        " " if unicodedata.category(c).startswith("P") else c
        for c in decomposed
        if not unicodedata.combining(c) and c != "ـ"
    )
    return " ".join(kept.split())


def words(text: str) -> list[str]:
    return normalise(text).split()
