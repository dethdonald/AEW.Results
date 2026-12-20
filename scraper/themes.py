"""Entrance themes from the Pro Wrestling Wiki on Fandom (prowrestling.fandom.com, CC BY-SA),
keeping only the ones marked as used in AEW."""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone

import mwparserfromhell as mwp

API = "https://prowrestling.fandom.com/api.php"
PAGE = "https://prowrestling.fandom.com/wiki/"
AEW = re.compile(r"\b(AEW|All Elite Wrestling)\b")


def _plain(s: str) -> str:
    s = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    return re.sub(r"\s+", " ", mwp.parse(s).strip_code()).strip()


OTHER = re.compile(r"\b(WWE|WWF|WCW|ECW|NXT|TNA|Impact|ROH|Ring of Honor|NJPW|New Japan|AJPW|NOAH|DDT|CMLL|AAA|"
                   r"Stardom|MLW|GCW|PWG|CZW|Lucha Underground|indie|independent|JAPW|Dragon Gate|NWA)\b", re.I)


def parse_themes(text: str, debut_year: int | None = None, keep_untagged: list | None = None) -> list[dict]:
    """Bullets under '''Entrance music''' (or themes) used in AEW: tagged AEW, or untagged with a year
    inside the wrestler's AEW run. Untagged, undated songs go to keep_untagged (era unknown)."""
    m = re.search(r"'''\s*Entrance (?:music|themes?|songs?)\s*'''", text, re.I)
    if not m:
        return []
    out = []
    for line in text[m.end():].split("\n")[1:]:
        s = line.strip()
        if not s:
            if out:
                break
            continue
        if s.startswith("==") or re.match(r"^\*\s*'''", s):
            break
        if not re.match(r"^[:*]+", s):
            continue
        s = re.sub(r"^[:*]+\s*", "", s)
        tail = s.split('"', 2)[-1] if s.count('"') >= 2 else s
        tagged_aew = bool(AEW.search(tail))
        yrs = [int(y) for y in re.findall(r"\b(19\d\d|20[0-4]\d)\b", tail)]
        if not tagged_aew:
            if OTHER.search(tail):
                continue
            if not (yrs and debut_year and min(yrs) >= debut_year):
                if keep_untagged is not None and not yrs:
                    q0 = re.search(r'"(.+?)"', s)
                    if q0:
                        keep_untagged.append(_plain(q0.group(1)))
                continue
        q = re.search(r'"(.+?)"', s)
        song = _plain(q.group(1)) if q else None
        rest = s[q.end():] if q else s
        by = re.search(r"\bby\s+(.+?)(?=\s*\(|$)", rest)
        notes = re.findall(r"\(([^()]*(?:\([^()]*\)[^()]*)*)\)", rest)
        note = "; ".join(_plain(n) for n in notes if n.strip())
        if not song:
            continue
        item = {"song": song, "artist": _plain(by.group(1)) if by else None}
        note = re.sub(r"\bAEW\b\s*[:;,]?\s*", "", note).strip(" ;,:")
        if note:
            item["note"] = note
        years = re.findall(r"\b(20[12]\d)\b", note or "")
        if years:
            item["from"], item["to"] = years[0], (years[-1] if len(years) > 1 else None)
        out.append(item)
    return out


def fetch(session, people: dict[str, str], cache: dict, max_new: int = 600, debut: dict | None = None) -> dict:
    """people: id -> ring name. cache: id -> {"page", "themes", "at"}. Re-checks entries after a week."""
    debut = debut or {}
    now = datetime.now(timezone.utc)
    stale = [wid for wid in people if wid not in cache or cache[wid].get("v") != 2 or
             datetime.fromisoformat(cache[wid].get("at", "2000-01-01T00:00+00:00")) < now - timedelta(days=7)]
    todo = stale[:max_new]
    for attempt in ("{n}", "{n} (wrestler)"):
        names = {attempt.format(n=people[w]): w for w in todo}
        found = set()
        keys = list(names)
        for k in range(0, len(keys), 50):
            r = session.get(API, params={"action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main",
                                         "redirects": 1, "format": "json", "formatversion": 2,
                                         "titles": "|".join(keys[k:k + 50])}, timeout=60)
            time.sleep(1)
            if not r.ok:
                continue
            q = r.json().get("query", {})
            alias = {x["from"]: x["to"] for x in q.get("normalized", []) + q.get("redirects", [])}
            back = {}
            for t, w in names.items():
                t2 = alias.get(t, t)
                back[alias.get(t2, t2)] = w
            for p in q.get("pages", []):
                w = back.get(p["title"])
                if not w or "revisions" not in p:
                    continue
                text = p["revisions"][0]["slots"]["main"]["content"]
                if not AEW.search(text):
                    continue  # someone else with the same name
                found.add(w)
                other = []
                cache[w] = {"page": p["title"], "themes": parse_themes(text, debut.get(w), other), "untagged": other,
                            "at": now.isoformat(timespec="minutes"), "v": 2}
        todo = [w for w in todo if w not in found]
    for w in todo:  # no page: don't ask again for a week
        cache[w] = {"page": None, "themes": [], "at": now.isoformat(timespec="minutes")}
    return cache
