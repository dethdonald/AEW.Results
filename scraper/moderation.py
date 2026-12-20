"""Moderator edits made on the site (docs/data/overrides.json).

The site's moderator mode commits this file through GitHub's API. Every build applies it on top of
the scraped data, so a moderator's call wins over any source, now and after later scrapes.

{"events": {"<event id>": {
    "show": {"name", "date", "cat", "venue", "loc"},     # lets a moderator start a show that isn't in the data yet
    "m":   {"<match key>": {"w": "<side key>"|null, "res": "W"|"D"|"NC", "method": "Pinfall"}},
    "add": [{"k": "<match key>", "type", "title", "sides": [...], "ids": [[...]]}],
    "at":  "<iso time>"}}}

A match key is built from who is in it, not from its wording or position, so it still lines up
when a source rewrites the card: side key = sorted ids joined with "+", match key = sorted side keys joined with "|".
"""
from __future__ import annotations

import copy


def side_key(ids: list[str], i: int) -> str:
    return "+".join(sorted(ids)) if ids else f"#{i}"


def match_key(m: dict) -> str:
    return "|".join(sorted(side_key(s, i) for i, s in enumerate(m.get("ids") or [[] for _ in m["sides"]])))


def apply_result(m: dict, r: dict) -> None:
    res = r.get("res")
    if res not in ("W", "D", "NC"):
        return
    ids = m.get("ids") or [[] for _ in m["sides"]]
    if res == "W":
        win = next((i for i, s in enumerate(ids) if side_key(s, i) == r.get("w")), None)
        if win is None:
            return
        order = [win] + [i for i in range(len(m["sides"])) if i != win]  # the site shows the winner first
        for f in ("sides", "ids", "mgr", "mgr_ids"):
            if isinstance(m.get(f), list) and len(m[f]) == len(order):
                m[f] = [m[f][i] for i in order]
        m["res"] = "W"
        m["method"] = r.get("method") or (m.get("method") if m.get("res") == "W" else None)
    else:
        m["res"] = "D"
        m["method"] = r.get("method") or ("No contest" if res == "NC" else "Draw")
    m.pop("inferred", None)
    m["mod"] = True


def apply(overrides: dict, events: list[dict], upcoming: list[dict]) -> list[str]:
    """Apply moderator edits in place. Shows that now have results move from `upcoming` to `events`.
    Returns the ids of moderated shows."""
    by_id = {e["id"]: e for e in events}
    card_by_id = {e["id"]: e for e in upcoming}
    done = []
    for eid, ov in (overrides.get("events") or {}).items():
        show = ov.get("show") or {}
        e = by_id.get(eid)
        if e is None and show:  # a source may have named the show differently; same date and series is the same show
            e = next((x for x in events if x["date"] == show.get("date") and x["cat"] == show.get("cat")), None)
        card = None
        if e is None:
            card = card_by_id.get(eid) or (next((x for x in upcoming if x["date"] == show.get("date") and x["cat"] == show.get("cat")), None) if show else None)
            if card is not None:
                e = copy.deepcopy(card)
            elif show.get("name") and show.get("date"):
                e = {"id": eid, "name": show["name"], "type": show.get("type"), "cat": show.get("cat") or "Special",
                     "matches": [], "date": show["date"], "venue": show.get("venue"), "loc": show.get("loc"), "src": "moderator"}
            else:
                continue
        keys = {match_key(m): m for m in e["matches"]}
        for a in ov.get("add") or []:
            k = a.get("k") or match_key(a)
            if k not in keys and a.get("sides"):
                m = {"type": a.get("type") or "Match", "title": a.get("title"), "res": "U",
                     "sides": list(a["sides"]), "ids": [list(s) for s in a.get("ids") or [[] for _ in a["sides"]]], "added": True}
                e["matches"].append(m)
                keys[k] = m
        for k, r in (ov.get("m") or {}).items():
            if k in keys:
                apply_result(keys[k], r)
        if not any(m["res"] in ("W", "D") for m in e["matches"]):
            continue  # nothing decided yet: leave it as an upcoming card
        e["mod"] = True
        if e.get("id") not in by_id:
            events.append(e)
            by_id[e["id"]] = e
            if card is not None:
                upcoming.remove(card)
        done.append(e["id"])
    return done
