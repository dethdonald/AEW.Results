"""Everyone's AEW entrance themes: one dated list per wrestler.

TheSmackDownHotel gives songs, artists and dates for every promotion a wrestler worked in; the songs used while they
were in AEW are kept (songs that were really for another promotion are listed in data/theme_fixes.json). AEW Music's
official uploads add the playable video, and any song the list doesn't have."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from .common import ascii_fold, slugify

ROOT = Path(__file__).resolve().parent.parent
LINE = re.compile(r"^Theme Song\s+(.*?)\s*-\s*(Single|Team)\s*\(\s*(.+?)\s*-\s*(\w+ \d+, \d{4}|Present)\s*\)$")


def _load(p: Path, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def song_key(s: str) -> str:
    s = re.sub(r"\((?:remastered|instrumental|intro cut|theme)\)", "", s or "", flags=re.I)
    s = re.sub(r"(?i)\b(?:the|theme)\b", "", ascii_fold(s).lower().replace("&", "and"))
    return re.sub(r"[^a-z0-9]+", "", s) or (s or "").strip()


def _day(s: str) -> str:
    return "9999" if s == "Present" else datetime.strptime(s, "%B %d, %Y").date().isoformat()


def parse(text: str) -> dict | None:
    m = LINE.match(re.sub(r"[\u2066-\u2069]", "", text))
    if not m:
        return None
    body, kind, a, b = m.groups()
    team = None
    w = re.search(r"\s*[-.]\s*with\s+(.+)$", body)
    if w:
        team, body = w.group(1).strip(), body[:w.start()]
    q = re.match(r'^["“](.+?)["”](?=\s*(?:\(|by\b|section|$))\s*(.*)$', body)
    song, rest = (q.group(1), q.group(2)) if q else (body.strip('"“” '), "")
    by = re.search(r"\bby\s+(?:by\s+)?(.+)$", rest)
    try:
        t = {"song": song.strip(), "artist": by.group(1).strip() if by else None, "from": _day(a), "to": _day(b)}
    except ValueError:
        return None
    if team and not team.endswith("Single"):
        t["team"] = team
    return t


def profiles(names: dict[str, str], overrides: dict[str, str]) -> dict[str, list[dict]]:
    data = _load(ROOT / "data" / "sources" / "tsh_themes.json", {})
    fixes = _load(ROOT / "data" / "theme_fixes.json", {})
    by = {}
    for wid, n in names.items():
        by.setdefault(slugify(n), wid)
        by.setdefault(wid, wid)
    for n, wid in overrides.items():
        by.setdefault(slugify(n), wid)
    out: dict[str, list[dict]] = {}
    for u, p in data.get("profiles", {}).items():
        slug = u.rsplit("/", 1)[1]
        cands = [x.strip() for x in p["title"].split("/")] + [x.strip() for x in p["known"].split(",")]
        wid = fixes.get("profile", {}).get(slug) or next(
            (by[slugify(c)] for c in cands if slugify(c) in by and by[slugify(c)] not in out), None)
        if wid:
            out[wid] = [t for t in map(parse, p["themes"]) if t]
    return out


def build(names: dict, overrides: dict, tl_days: dict, music: dict, active: set) -> dict[str, list[dict]]:
    """tl_days: wid -> sorted match dates; music: aewmusic.match()."""
    fixes = _load(ROOT / "data" / "theme_fixes.json", {})
    drop, rename, add = fixes.get("drop", {}), fixes.get("rename", {}), fixes.get("add", {})
    artist, ends = fixes.get("artist", {}), fixes.get("end", {})
    same = {song_key(a): song_key(b) for a, b in fixes.get("same", {}).items()}
    key = lambda s: same.get(song_key(s), song_key(s))  # noqa: E731
    prof = profiles(names, overrides)
    book: dict[str, list[dict]] = {}
    for wid in set(prof) | set(music) | set(add):
        days = tl_days.get(wid) or []
        last = days[-1] if days else None
        rows = []
        for t in prof.get(wid, []):
            if not days or any(t["song"].lower().startswith(x.split("@")[0].lower()) and
                               (("@" not in x) or t["from"].startswith(x.split("@")[1])) for x in drop.get(wid, [])):
                continue
            if not any(t["from"] <= d <= t["to"] for d in days):
                continue
            rows.append(dict(t))
        rows += [dict(t) for t in add.get(wid, [])]
        for t in rows:
            t["song"] = rename.get(t["song"], t["song"])
            t["artist"] = artist.get(t["song"], t.get("artist"))
            t["to"] = ends.get(wid, {}).get(t["song"], t.get("to"))
            t["from"] = fixes.get("start", {}).get(wid, {}).get(t["song"], t.get("from"))
            if t.get("team") and (wid in fixes.get("team", {}) or slugify(t["team"]) in (wid, slugify(names.get(wid, "")))):
                t["team"] = fixes.get("team", {}).get(wid, {}).get(t["team"], t["team"])
            if t.get("artist"):
                t["artist"] = t["artist"].split('"')[0].strip()
            if t.get("from") and days and t["from"] < days[0]:
                t["from"] = days[0]  # it may be older than their time in AEW
            if t.get("to") and last and (t["to"] == "9999" or t["to"] > last) and wid not in active:
                t["to"] = last
            if t.get("to") == "9999":
                t["to"], t["now"] = None, 1
        merged: list[dict] = []
        for t in sorted(rows, key=lambda t: (t.get("from") or "", t.get("to") or "9999"), reverse=True):
            twin = next((x for x in merged if key(x["song"]) == key(t["song"])), None)
            if twin:  # the same song at two times: one row, two periods
                twin.setdefault("also", []).append([t.get("from"), t.get("to")])
                twin["artist"] = twin.get("artist") or t.get("artist")
            else:
                merged.append(t)
        for v in music.get(wid, []):
            v = {k: x for k, x in v.items() if k != "rank"} | {"order": v["rank"]}
            hit = None if v["kind"] == "variant" else next((x for x in merged if key(x["song"]) == key(v["song"])), None)
            if hit:
                if not hit.get("yt"):
                    hit["yt"] = v["yt"]
                    for k in ("team", "team_key"):
                        if v.get(k) and hit.get("team"):
                            hit[k] = v[k]
                continue
            merged.append({**v, "artist": v.get("artist") or "AEW Music", "official": 1})
        singles = [t for t in merged if t.get("now") and not t.get("team")]
        teams = [t for t in merged if t.get("now") and t.get("team")]
        main = max(singles or teams, key=lambda t: t["from"] or "", default=None)
        if main:
            main["main"] = 1
        if merged:
            book[wid] = merged
    return book
