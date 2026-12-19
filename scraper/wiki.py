"""Wikipedia: results and announced cards for recent and upcoming AEW PPVs.

Uses the official MediaWiki API. Only PPVs near today are fetched: aewresults.com
covers the full history, but runs about a week behind.
"""
from __future__ import annotations

import re
from datetime import date

import mwparserfromhell as mwp

from .common import clean, join_names, norm_name, slugify

API = "https://en.wikipedia.org/w/api.php"
LIST_PAGE = "List of All Elite Wrestling pay-per-view events"
MONTHS = {m: i for i, m in enumerate(
    "January February March April May June July August September October November December".split(), 1)}


def api(session, **params):
    params.update(format="json", formatversion=2, maxlag=5)
    r = session.get(API, params=params, timeout=60)
    r.raise_for_status()
    return r.json()


def wikitext(session, titles: list[str]) -> dict[str, str]:
    out = {}
    for k in range(0, len(titles), 50):
        data = api(session, action="query", prop="revisions", rvprop="content", rvslots="main",
                   redirects=1, titles="|".join(titles[k:k + 50]))
        for p in data.get("query", {}).get("pages", []):
            if "revisions" in p:
                out[p["title"]] = p["revisions"][0]["slots"]["main"]["content"]
        for rd in data.get("query", {}).get("redirects", []):
            if rd["to"] in out:
                out[rd["from"]] = out[rd["to"]]
    return out


def parse_ppv_list(text: str) -> list[dict]:
    """Rows of the PPV list page (past and upcoming tables): page title, display name, date."""
    out, year, row_start = [], None, False
    for line in text.splitlines():
        y = re.match(r"^===\s*(\d{4})\s*===", line)
        if y:
            year = int(y.group(1))
            continue
        if line.startswith("|-"):
            row_start = True
            continue
        m = re.match(r'^[!|]\s*(?:scope="row"\s*\|)?\s*\[\[([^\]|]+)(?:\|([^\]]+))?\]\]', line)
        if row_start and m and year:
            out.append({"page": m.group(1).strip(), "name": clean(m.group(2) or m.group(1)), "year": year})
            row_start = False
            continue
        row_start = False
        if out and "date" not in out[-1] and line.startswith("|"):
            d = re.match(r"^\|\s*([A-Z][a-z]+)\s+(\d{1,2})", line)
            if d and d.group(1) in MONTHS:
                out[-1]["date"] = date(out[-1]["year"], MONTHS[d.group(1)], int(d.group(2))).isoformat()
    return [r for r in out if "date" in r]


# ---------------------------------------------------------------- results table

_LINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")


def _strip(s: str) -> str:
    s = re.sub(r"<ref[^>]*/>", "", s)
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"<br\s*/?>", " ", s)
    code = mwp.parse(s)
    for t in code.filter_templates(recursive=False):
        try:
            code.remove(t)
        except ValueError:
            pass
    return clean(str(code))


def _split_top(s: str, sep: str) -> list[str]:
    out, depth, start, i = [], 0, 0, 0
    while i < len(s):
        if s.startswith("[[", i):
            j = s.find("]]", i)
            i = j + 2 if j > 0 else i + 2
            continue
        c = s[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and s.startswith(sep, i):
            out.append(s[start:i])
            i += len(sep)
            start = i
            continue
        i += 1
    out.append(s[start:])
    return [clean(p) for p in out if clean(p)]


def _list_split(s: str) -> list[str]:
    """'A, B (with C), and D' -> ['A', 'B (with C)', 'D'] at top level."""
    parts = []
    for chunk in _split_top(s, ", "):
        parts.extend(_split_top(re.sub(r"^and\s+", "", chunk), " and "))
    return [re.sub(r"^and\s+", "", p) for p in parts]


def _drop_with(s: str) -> str:
    out, depth, i = [], 0, 0
    while i < len(s):
        if s.startswith("(with ", i) and depth == 0:
            d, j = 0, i
            while j < len(s):
                d += {"(": 1, ")": -1}.get(s[j], 0)
                if d == 0:
                    break
                j += 1
            i = j + 1
            continue
        out.append(s[i])
        i += 1
    return clean("".join(out))


def _person(target: str, shown: str, slug_of) -> tuple[str, str]:
    name = clean(re.sub(r"[\"“”][^\"“”]*[\"“”]", "", re.sub(r"\([^)]*\)", "", shown))) or shown
    return name, slug_of(target, name)


def _unit(fragment: str, slug_of, names: dict) -> tuple[str, list[str]]:
    """One person ('[[A]]') or one team ('Team ([[A]] and [[B]])')."""
    fragment = clean(fragment.replace("\'\'\'", "").replace("\'\'", ""))
    fragment = re.sub(r"\s+\d+\s*[–-]\s*\d+\b.*$", "", fragment)  # "2–1", "4–3 in sudden death"
    team = re.match(r"^(\[\[[^\]]+\]\]|[^\[(]+?)\s*\((.*)\)$", fragment)
    if team:
        inner = team.group(2)
        if "[[" in inner or "," in inner or " and " in inner:
            tm = _LINK.fullmatch(team.group(1).strip())
            tname = clean(tm.group(2) or tm.group(1)) if tm else clean(team.group(1))
            tname = re.sub(r"\s*\([^)]*\)$", "", tname)
            labels, ids = [], []
            for x in _list_split(inner):
                lab, i = _unit(x, slug_of, names)
                labels.append(lab)
                ids.extend(i)
            return f"{tname} ({join_names(labels)})", ids
        fragment = team.group(1).strip()  # annotation like "(Strong)" or "(3)"
    m = _LINK.fullmatch(fragment)
    if not m and "[[" in fragment:  # e.g. "All [[TBA]]": text, not a person
        return clean(_LINK.sub(lambda x: x.group(2) or x.group(1), fragment)), []
    target, shown = (m.group(1), m.group(2) or m.group(1)) if m else (fragment, fragment)
    if not shown or not re.search(r"[A-Za-z]", shown) or shown in ("???", "TBA", "TBD"):
        return clean(shown) or "TBA", []
    nm, sl = _person(target, shown, slug_of)
    names.setdefault(sl, nm)
    return "{%s}" % sl, [sl]


def _side(text: str, slug_of, names: dict) -> tuple[str, list[str]]:
    text = _drop_with(text)
    champ = "(c)" in text
    text = clean(text.replace("(c)", ""))
    labels, ids = [], []
    for part in _list_split(text):
        lab, i = _unit(part, slug_of, names)
        labels.append(lab)
        ids.extend(i)
    label = join_names(labels)
    return (label + " (c)" if champ else label), ids


def parse_results_table(text: str, slug_of, names: dict) -> list[dict]:
    """Matches from every {{Pro wrestling results table}} on a page. Each match has 'pre' if on the pre-show."""
    code = mwp.parse(text)
    out = []
    for tpl in code.filter_templates():
        if not str(tpl.name).strip().lower().startswith("pro wrestling results table"):
            continue
        params = {str(p.name).strip(): str(p.value) for p in tpl.params}
        n = 1
        while f"match{n}" in params:
            m = _match(_strip(params[f"match{n}"]), _strip(params.get(f"stip{n}", "")),
                       _strip(params.get(f"time{n}", "")), slug_of, names)
            if m:
                if "pre" in params.get(f"note{n}", "").lower() or "dark" in params.get(f"note{n}", "").lower():
                    m["pre"] = True
                out.append(m)
            n += 1
    return out


def _match(text: str, stip: str, time_: str, slug_of, names) -> dict | None:
    if not text:
        return None
    titles = [clean(t or g) for g, t in _LINK.findall(stip) if "Championship" in (t or g)]
    stip_plain = clean(_LINK.sub(lambda m: m.group(2) or m.group(1), stip).replace("''", ""))
    multi = bool(re.search(r"(?i)three-way|four-way|five-way|six-way|\bway\b|battle royal|gauntlet|elimination", stip_plain))
    method = None
    mm = re.search(r"\s+by\s+(.+)$", text)
    res, sides_raw = "U", None
    win = re.split(r"\s+defeated\s+", text, maxsplit=1)
    pin = re.match(r"^(.*?)\s+won by (?:last )?(?:pinning|eliminating|submitting|last eliminating)\s+(.*)$", text)
    if len(win) == 2:
        res = "W"
        losers = win[1]
        if mm and mm.start() > len(win[0]):
            method = clean(_LINK.sub(lambda m: m.group(2) or m.group(1), mm.group(1)))
            losers = re.sub(r"\s+by\s+.+$", "", losers)
        losers_sides = _list_split(losers) if multi else [losers]
        sides_raw = [win[0]] + losers_sides
    elif pin:
        res, method = "W", "Pinfall"
        sides_raw = [pin.group(1), pin.group(2)]
    else:
        draw = re.search(r"(?i)\s+(?:ended in|went to) (?:a |an )?(.+)$", text)
        if draw:
            res = "D"
            method = clean(_LINK.sub(lambda m: m.group(2) or m.group(1), draw.group(1))).capitalize()
            text = text[: draw.start()]
        sides_raw = _split_top(text, " vs. ")
    sides, ids = [], []
    for raw in sides_raw:
        lab, i = _side(raw, slug_of, names)
        sides.append(lab)
        ids.append(i)
    tc = res == "W" and titles and "(c)" not in sides[0] and any("(c)" in s for s in sides[1:])
    m = {"type": stip_plain.replace(" for the ", " · ").split(" · ")[0] if titles else stip_plain,
         "title": " & ".join(t.replace("Championship", "Title") for t in titles) or None,
         "res": res, "sides": sides, "ids": ids}
    if method:
        m["method"] = method[0].upper() + method[1:]
    if time_ and re.match(r"^\d{1,2}:\d{2}", time_):
        m["time"] = time_
    if tc:
        m["tc"] = True
    return m


def infobox(text: str) -> dict:
    code = mwp.parse(text)
    for tpl in code.filter_templates():
        if str(tpl.name).strip().lower().startswith("infobox"):
            get = lambda k: _strip(str(tpl.get(k).value)) if tpl.has(k) else None
            plain = lambda s: clean(_LINK.sub(lambda m: m.group(2) or m.group(1), s)) if s else None
            return {"venue": plain(get("venue")), "loc": plain(get("city"))}
    return {}


def build_ppv_events(rows: list[dict], pages: dict[str, str], slug_of) -> tuple[list[dict], dict]:
    events, names = [], {}
    for r in rows:
        text = pages.get(r["page"])
        if not text:
            continue
        info = infobox(text)
        matches = parse_results_table(text, slug_of, names)
        base = re.sub(r"^AEW\s+", "", r["name"])
        main_name = f"AEW {base} {r['date'][:4]}"
        common = {"date": r["date"], "venue": info.get("venue"), "loc": info.get("loc"),
                  "src": "wikipedia", "wiki": r["page"]}
        pre = [m for m in matches if m.pop("pre", False)]
        if pre:
            n = f"{main_name}: Zero Hour"
            events.append({"id": f"{r['date']}-{slugify(n)}", "name": n, "type": "Online Stream",
                           "cat": "Pre-show", "matches": pre, **common})
        main = [m for m in matches if m not in pre]
        events.append({"id": f"{r['date']}-{slugify(main_name)}", "name": main_name, "type": "Pay Per View",
                       "cat": "PPV", "matches": main, **common})
    return events, names


def make_slug_of(known: dict[str, str], overrides: dict[str, str]):
    """Map a Wikipedia link to an aewresults.com wrestler slug when the names agree."""
    by_norm = {norm_name(n): s for s, n in known.items()}
    by_norm.update({norm_name(k): v for k, v in overrides.items()})

    def slug_of(target: str, shown: str) -> str:
        for cand in (shown, target):
            s = by_norm.get(norm_name(cand))
            if s:
                return s
        return slugify(shown or target)
    return slug_of
