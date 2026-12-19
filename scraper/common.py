"""Small helpers shared by every source."""
from __future__ import annotations

import re
import unicodedata

_WS = re.compile(r"\s+")


def clean(s: str) -> str:
    return _WS.sub(" ", (s or "").replace("\xa0", " ")).strip()


def ascii_fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def strip_nick(s: str) -> str:
    """'"Hangman" Adam Page' -> 'Adam Page'; keeps '"Big Boom!" A.J.' whole (nothing left otherwise)."""
    s = re.sub(r"\s*\([^)]*\)", "", s)
    t = clean(re.sub(r"[\"“”][^\"“”]*[\"“”]", "", s))
    if len(re.sub(r"[^A-Za-z0-9]", "", t)) < 4:
        t = clean(re.sub(r"[\"“”!]", "", s))
    return t


def norm_name(s: str) -> str:
    """Loose key for matching a person's name across sites.

    Drops quoted nicknames ("Hangman" Adam Page -> Adam Page), Wikipedia
    disambiguators (Ricochet (wrestler) -> Ricochet), accents and punctuation.
    """
    return re.sub(r"[^a-z0-9]", "", ascii_fold(strip_nick(s)).lower())


def slugify(s: str) -> str:
    s = ascii_fold(strip_nick(s)).lower().replace("'", "").replace(".", "")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


WEEKLY = ("Dynamite", "Collision", "Rampage", "Elevation", "Dark", "Battle of the Belts")


def category(name: str, typ: str | None = None) -> str:
    n = name.lower()
    if any(k in n for k in ("zero hour", "buy in", "buy-in", "pre-show", "pre show")):
        return "Pre-show"
    if typ == "Pay Per View":
        return "PPV"
    for w in WEEKLY:
        if n.startswith("aew " + w.lower()):
            return "Elevation" if w == "Elevation" else w
    if typ == "House Show":
        return "House Show"
    return "Special"


def join_names(parts: list[str]) -> str:
    if len(parts) <= 2:
        return " & ".join(parts)
    return ", ".join(parts[:-1]) + " & " + parts[-1]
