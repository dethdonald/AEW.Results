"""Turn the downloaded sources into the small JSON files the website reads."""
from __future__ import annotations

import json
import re
import shutil
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import aewresults, wiki
from .common import norm_name

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
SRC = ROOT / "data" / "sources"
ET = ZoneInfo("America/New_York")
MARK = re.compile(r"\{([^}]+)\}")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def _save(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    txt = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"
    if not p.exists() or p.read_text(encoding="utf-8") != txt:
        p.write_text(txt, encoding="utf-8")


def plain(label: str, names: dict) -> str:
    return MARK.sub(lambda m: names.get(m.group(1), m.group(1)), label)


def match_line(m: dict, names: dict) -> str:
    sides = [plain(s, names) for s in m["sides"]]
    if m["res"] == "W":
        return f"{sides[0]} def. {' and '.join(sides[1:])}"
    return " vs. ".join(sides)


def collect_events(today: str):
    posts = _load(SRC / "aewresults_posts.json", [])
    terms = _load(SRC / "aewresults_terms.json", {})
    teams = _load(SRC / "aewresults_teams.json", [])
    events, names = aewresults.build_events(posts, terms, teams)

    overrides = _load(ROOT / "data" / "name_overrides.json", {})
    rows = _load(SRC / "wiki_ppv_rows.json", [])
    pages = _load(SRC / "wiki_ppv_pages.json", {})
    wevents, wnames = wiki.build_ppv_events(rows, pages, wiki.make_slug_of(names, overrides))
    for k, v in wnames.items():
        names.setdefault(k, v)

    have = {(e["date"], e["cat"]) for e in events}
    past, upcoming = [], []
    for e in wevents:
        done = e["matches"] and all(m["res"] in ("W", "D") for m in e["matches"])
        if e["date"] < today or (e["date"] == today and done):
            if (e["date"], e["cat"]) not in have and e["matches"]:
                past.append(e)  # aewresults hasn't caught up yet
        else:
            upcoming.append(e)
    return events + past, upcoming, names


def build_all():
    now = datetime.now(timezone.utc).isoformat(timespec="minutes")
    today = datetime.now(ET).date().isoformat()
    events, upcoming_cards, names = collect_events(today)
    events.sort(key=lambda e: (e["date"], e["id"]))

    # ---- per-year event files
    by_year = defaultdict(dict)
    for e in events:
        by_year[e["date"][:4]][e["id"]] = e
    if (DATA / "events").exists():
        for p in (DATA / "events").glob("*.json"):
            if p.stem not in by_year:
                p.unlink()
    for y, evs in by_year.items():
        _save(DATA / "events" / f"{y}.json", evs)

    # ---- index of shows
    index = [{"id": e["id"], "n": e["name"], "d": e["date"], "c": e["cat"], "t": e.get("type"),
              "v": e.get("venue"), "l": e.get("loc"), "k": len(e["matches"]),
              "me": match_line(e["matches"][-1], names) if e["matches"] else None}
             for e in reversed(events)]

    # ---- wrestler records
    rec = defaultdict(lambda: {"all": [0, 0, 0], "ppv": [0, 0, 0], "year": defaultdict(lambda: [0, 0, 0]),
                               "m": [], "opp": defaultdict(lambda: [0, 0, 0]), "tm": Counter(),
                               "first": None, "last": None})
    for e in events:
        ppv = e["cat"] == "PPV"
        y = e["date"][:4]
        for i, m in enumerate(e["matches"]):
            if m["res"] not in ("W", "D"):
                continue
            for si, side in enumerate(m["ids"]):
                slot, code = (2, "D") if m["res"] == "D" else ((0, "W") if si == 0 else (1, "L"))
                for wid in side:
                    r = rec[wid]
                    r["all"][slot] += 1
                    r["year"][y][slot] += 1
                    if ppv:
                        r["ppv"][slot] += 1
                    r["m"].append([e["id"], i, code])
                    r["first"] = r["first"] or e["date"]
                    r["last"] = e["date"]
                    for oi, other in enumerate(m["ids"]):
                        if oi == si:
                            r["tm"].update(x for x in other if x != wid)
                        else:
                            for o in other:
                                r["opp"][o][slot] += 1

    wdir = DATA / "w"
    if wdir.exists():
        shutil.rmtree(wdir)
    wrestlers = {}
    for wid, r in rec.items():
        nm = names.get(wid, wid)
        wrestlers[wid] = [nm, *r["all"], r["first"], r["last"]]
        opp = sorted(r["opp"].items(), key=lambda kv: -sum(kv[1]))[:20]
        _save(wdir / f"{wid}.json", {
            "id": wid, "name": nm, "all": r["all"], "ppv": r["ppv"],
            "year": dict(sorted(r["year"].items(), reverse=True)),
            "m": list(reversed(r["m"])),
            "opp": [[o, *v] for o, v in opp],
            "partners": [[p, c] for p, c in r["tm"].most_common(10)],
        })
    for k, v in names.items():
        wrestlers.setdefault(k, [v, 0, 0, 0, None, None])

    # ---- upcoming schedule (AEW dates + Wikipedia PPV cards)
    aew_events = [a for a in _load(SRC / "aew_events.json", []) if a.get("date") and a["date"] >= today]
    shows = {}
    for a in aew_events:
        shows.setdefault(a["date"], {"date": a["date"], "aew": [], "cards": []})["aew"].append(a)
    done_ids = {e["id"] for e in events}
    for e in upcoming_cards:
        if e["date"] < today:
            continue
        s = shows.setdefault(e["date"], {"date": e["date"], "aew": [], "cards": []})
        if e["id"] in done_ids:
            s["cards"].append({"id": e["id"], "name": e["name"], "cat": e["cat"], "done": True})
        else:
            s["cards"].append({k: e.get(k) for k in ("id", "name", "cat", "type", "venue", "loc", "matches", "wiki")})
    upcoming = sorted(shows.values(), key=lambda s: s["date"])

    # ---- roster portraits matched to wrestler ids
    overrides = _load(ROOT / "data" / "name_overrides.json", {})
    by_norm = {}
    for key, w in sorted(wrestlers.items(), key=lambda kv: kv[1][5] or ""):
        by_norm[norm_name(w[0])] = key
    roster = []
    for r in _load(SRC / "aew_roster.json", []):
        wid = overrides.get(r["name"]) or by_norm.get(norm_name(r["name"]))
        roster.append({**r, "wid": wid})

    _save(DATA / "index.json", {"updated": now, "years": sorted(by_year, reverse=True), "events": index})
    _save(DATA / "wrestlers.json", wrestlers)
    _save(DATA / "upcoming.json", {"updated": now, "shows": upcoming})
    _save(DATA / "roster.json", roster)
