"""Promos, appearances and other non-match segments AEW announces for coming shows, and the real TV start time.

Previews give each one its own heading: "We'll Hear From MJF!", "Kyle Fletcher and MJF Come Face to Face!",
"Adam Copeland Sits Down with Mick Foley to Discuss His Future", "The Kasper Brothers in Action!".
Event pages add a "Scheduled to Appear" list and a "Matches" list, which is often up before the preview."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .aew_parse import MULTI_MAN, VS, Names, _month_day, _tokens, card_line, title_date

ET = ZoneInfo("America/New_York")
TEAMS = json.loads((Path(__file__).resolve().parent.parent / "data" / "team_members.json").read_text(encoding="utf-8"))
_t = Path(__file__).resolve().parent.parent / "docs" / "data" / "teams.json"
TEAM_NAMES = {tuple(w for w in _tokens(t["name"]) if w != "the"): t["core"]
              for t in (json.loads(_t.read_text(encoding="utf-8")) if _t.exists() else {}).values() if len(t.get("core") or []) > 1}
KINDS = [
    ("Contract signing", r"contract signing|signs? (?:the|their) contract"),
    ("Face to face", r"face[- ]to[- ]face|face[- ]off|confront"),
    ("Interview", r"\bsits? down\b|sit-down|interview|one-on-one with"),
    ("Ceremony", r"ceremony|celebrat|\bhonou?rs?\b|tribute|coronation|\bparty\b"),
    ("Return", r"\breturns?\b(?! to action)"),
    ("In action", r"\bin action\b|return(?:s)? to action"),
    ("Promo", r"\bhear from\b|\bspeaks?\b|\baddress(?:es)?\b|\bresponds?\b|\bto say\b|sounds? off|\bpromo\b|open mic"),
    ("Announcement", r"announce|\breveals?\b|\bupdate\b"),
    ("Appearance", r"\bappear|\blive in\b|\bjoins?\b|\bguest\b|commentary"),
]
SKIP = re.compile(r"(?i)^(?:how to watch|date|start time|location|tv|streaming|tickets?\b|related|where|when|watch\b|"
                  r"already announced|also announced|announced\b|all[- ]time|catch\b)|match card|\btonight in\b|upcoming shows|"
                  r"on sale|aewtix|\brecord vs")
STOP = re.compile(r"(?i)^(?:how to watch|tickets?\b|related (?:articles|news)|date:)")
SHOW_IN_TITLE = re.compile(r"(?i)\b(?:at|for|on|to)\s+((?:AEW\s+)?(?:Dynamite|Collision)\b.*)$")
NOT_NEWS = re.compile(r"(?i)\bresults\b|scenario|by the numbers|\bepisode \d")


def kind_of(text: str) -> str | None:
    return next((k for k, rx in KINDS if re.search(rx, text, re.I)), None)


def link_people(text: str, names: Names) -> tuple[str, list[str]]:
    """The heading with known wrestlers as {id}, and their ids."""
    words = [(m.start(), m.end(), "".join(_tokens(re.sub(r"[’']s$", "", m.group(0)))), m.group(0))
             for m in re.finditer(r"[\w’'.]+", text)]
    out, ids, at, i = "", [], 0, 0
    while i < len(words):
        hit = None
        team = next(((n, TEAM_NAMES[k]) for n in range(min(5, len(words) - i), 0, -1)
                     if words[i][3][:1].isupper() and (k := tuple(w[2] for w in words[i:i + n] if w[2] != "the")) in TEAM_NAMES), None)
        if team:  # a team keeps its name as text; its members' faces show
            ids += [x for x in team[1] if x not in ids]
            i += team[0]
            continue
        for n in range(min(names.maxn, len(words) - i), 0, -1):
            part = words[i:i + n]
            if not part[0][3][:1].isupper():
                break
            sid = names.by_tokens.get(tuple(w[2] for w in part))
            if sid and (n > 1 or tuple(_tokens(names.name_of.get(sid, ""))) == (part[0][2],)):
                hit = (n, sid)
                break
        if hit and i + hit[0] < len(words) and words[i + hit[0]][2] == "family":  # "The Don Callis Family"
            i += hit[0] + 1
            continue
        if hit and len(TEAMS.get(hit[1], [])) > 1:  # a team: its name stays as text, its members' faces show
            ids += [x for x in TEAMS[hit[1]] if x not in ids]
            i += hit[0]
            continue
        if hit:
            n, sid = hit
            end = words[i + n - 1][1]
            poss = re.search(r"[’']s$", text[words[i][0]:end])
            out += text[at:words[i][0]] + "{%s}" % sid + (poss.group(0) if poss else "")
            tail = re.search(r"[.!]+$", text[words[i][0]:end])
            out += tail.group(0) if tail and not re.search(r"(?i)\bjr\.$", text[:end]) else ""
            at, i = end, i + n
            sid = TEAMS.get(sid, [sid])[0]
            if sid not in ids:
                ids.append(sid)
        else:
            i += 1
    lab = (out + text[at:]).strip()
    return lab, sorted(ids, key=lambda x: "{%s}" % x not in lab)  # people named in the line before their teams' members


def segment(text: str, names: Names, people: dict, loose: bool = True) -> dict | None:
    """A segment from one announced line, or None (a match, a heading about something else...)."""
    t = re.sub(r"\s+", " ", text).strip(" -–—•")
    if not t or len(t) > 170 or SKIP.search(t) or VS.search(t):
        return None
    kind = kind_of(t)
    if not kind and MULTI_MAN.search(t):
        return None  # a battle royale is a match
    lab, ids = link_people(t.rstrip("!. "), names)
    if not kind and not (loose and ids):
        return None
    return {"kind": kind or "Appearance", "text": lab, "ids": ids}


def tv_time(blocks: list, day: str | None) -> dict | None:
    """{"start_utc", "on"} from "Start Time: LIVE 8 p.m. ET/7 p.m. CT" or "live at 8 p.m. ET ... on TBS and HBO Max"."""
    if not day:
        return None
    lines = [t for _, t in blocks]
    line = next((t for t in lines if re.match(r"(?i)^start time", t)), None) or \
        next((t for t in lines[:6] if re.search(r"(?i)\bp\.?m\.? ET\b", t)), None)
    m = re.search(r"(?i)\b(\d{1,2})(?::(\d\d))?\s*([ap])\.?m\.?\s*ET\b", line or "")
    if not m:
        return None
    h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)
    start = datetime.fromisoformat(f"{day}T{h:02d}:{int(m.group(2) or 0):02d}").replace(tzinfo=ET)
    txt = " ".join([line] + [t for t in lines if re.match(r"(?i)^(tv|streaming):", t)])
    on = [n for n, rx in (("TBS", r"\bTBS\b"), ("TNT", r"\bTNT\b"), ("HBO Max", r"\bHBO Max\b|\bMax\b")) if re.search(rx, txt)]
    return {"start_utc": start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "on": on}


def announcements(art: dict, names: Names, people: dict) -> dict | None:
    """What one AEW article announces for one coming show: {name, date, published, full, segs, matches, tv, url}."""
    title, pub, blocks = art.get("title", ""), art.get("date") or "", art.get("blocks", [])
    if NOT_NEWS.search(title):
        return None
    full = re.match(r"(?i)^(AEW .+?)\s+Preview\b", title)
    if full:
        name, day = full.group(1), title_date(title, None)
        if not day:
            line = next((t for _, t in blocks if re.match(r"(?i)^date:", t)), "")
            day = _month_day(line, pub)
    else:
        m = SHOW_IN_TITLE.search(title)
        if not m:
            return None
        name = m.group(1).strip(" .!")
        name = name if name.lower().startswith("aew") else f"AEW {name}"
        key = "dynamite" if "dynamite" in name.lower() else "collision"
        day = next((d for _, t in blocks[:6] if key in t.lower() and (d := _month_day(t, pub))), None)
    if not day:
        return None
    segs, matches, seen = [], [], set()
    for tag, t in blocks:
        if not tag.startswith("h"):
            continue
        if STOP.search(t):
            break
        if VS.search(t):
            if not full and (c := card_line(t, names, people)):  # previews' matches are read by card_announcements
                matches.append(c)
            continue
        sg = segment(t, names, people)
        k = sg and (sg["kind"], tuple(sorted(sg["ids"])) or sg["text"].lower())
        if sg and k not in seen:
            seen.add(k)
            segs.append(sg | {"url": art.get("url")})
    return {"name": name, "date": day, "published": pub, "full": bool(full), "segs": segs, "matches": matches,
            "tv": tv_time(blocks, day), "art": art.get("id") or 0}


def for_show(day: str, found: list[dict], page: dict | None, names: Names, people: dict, card: list[dict]) -> dict:
    """Everything announced beyond the matches already on `card`. -> {segs, matches, also, tv}"""
    hits = sorted((x for x in found if x and x["date"] == day), key=lambda x: (x["published"], x["art"]), reverse=True)
    mkey = lambda m: frozenset(i for s in m["ids"] for i in s)  # noqa: E731
    have, extra = {mkey(m) for m in card if mkey(m)}, []

    def add(m):
        if mkey(m) and mkey(m) not in have:
            have.add(mkey(m))
            extra.append(m)
    segs, seen = [], set()
    for x in hits:
        for m in x["matches"]:
            add(m)
        for s in x["segs"]:
            k = (s["kind"], frozenset(s["ids"])) if s["ids"] else s["text"].lower()
            if k not in seen:
                seen.add(k)
                segs.append(s)
    also = []
    if page:
        for line in page.get("matches") or []:
            if VS.search(line):
                if m := card_line(line, names, people):
                    add(m)
            else:
                _, ids = link_people(line, names)
                if ids and not any(set(ids) <= set(s["ids"]) for s in segs):  # a lone name in the match list: a promo or appearance
                    segs.append({"kind": "Appearance", "text": " & ".join("{%s}" % i for i in ids) + " to appear", "ids": ids, "url": page.get("url")})
        used = {i for m in [*card, *extra] for s in m["ids"] for i in s} | {i for s in segs for i in s["ids"]}
        for n in page.get("appear") or []:
            _, ids = link_people(n, names)
            also += [i for i in ids if i not in used and i not in also]
    return {"segs": segs, "matches": extra, "also": also, "tv": next((x["tv"] for x in hits if x["tv"]), None)}
