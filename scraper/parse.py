"""Parsers for Cagematch and AEW pages.

Everything here is pure: HTML in, plain dicts out. No network access.
"""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup, NavigableString, Tag

# Cagematch "id" query parameter -> what the link points to
CM_KIND = {"2": "w", "28": "t", "29": "s", "5": "title", "1": "event", "8": "promo"}

ROW_TYPE = {
    "TRowTVShow": "TV-Show",
    "TRowPayPayView": "Pay Per View",  # sic, Cagematch's class name
    "TRowPayPerView": "Pay Per View",
    "TRowOnlineStream": "Online Stream",
    "TRowHouseShow": "House Show",
}

_WS = re.compile(r"\s+")
_TITLE_CHANGE = re.compile(r"\s*-\s*TITLE CHANGE\s*!*\s*$", re.I)
_DURATION = re.compile(r"\s*\((\d{1,2}:\d{2}(?::\d{2})?)\)\s*$")
_DRAW_SUFFIX = re.compile(
    r"\s*-\s*([^\x01\x02()-]*(?:Draw|No Contest|Double Count ?Out|Double DQ|Double Disqualification)[^\x01\x02()-]*)$",
    re.I,
)
_METHOD = re.compile(r"\s+by\s+([^\x01\x02()\[\]]+?)\s*$", re.I)
_MARK = re.compile(r"\x01(\d+)\x02")


def clean(s: str) -> str:
    return _WS.sub(" ", s.replace("\xa0", " ")).strip()


def norm_name(s: str) -> str:
    """Loose key for matching names across sites."""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def cm_date(s: str) -> str | None:
    m = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", s)
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def link_info(a: Tag) -> tuple[str, int | None]:
    q = parse_qs(urlparse(a.get("href", "")).query)
    kind = CM_KIND.get(q.get("id", [""])[0], "?")
    nr = q.get("nr", [""])[0]
    return kind, int(nr) if nr.isdigit() else None


def category(name: str, typ: str | None) -> str:
    n = name.lower()
    if any(k in n for k in ("zero hour", "buy in", "buy-in", "pre-show", "pre show")):
        return "Pre-show"
    if typ == "Pay Per View":
        return "PPV"
    for key, label in (
        ("aew dynamite", "Dynamite"),
        ("aew collision", "Collision"),
        ("aew rampage", "Rampage"),
        ("aew dark elevation", "Elevation"),
        ("aew dark", "Dark"),
        ("aew battle of the belts", "Battle of the Belts"),
    ):
        if n.startswith(key):
            return label
    if typ == "House Show":
        return "House Show"
    return "Special"


# ---------------------------------------------------------------- match text

def _tokenize(node: Tag) -> tuple[str, list[dict]]:
    """Flatten a MatchResults element into text with \x01N\x02 markers for links."""
    parts: list[str] = []
    toks: list[dict] = []
    for d in node.descendants:
        if isinstance(d, NavigableString):
            if d.find_parent("a") is None:
                parts.append(str(d))
        elif isinstance(d, Tag) and d.name == "a":
            kind, nr = link_info(d)
            toks.append({"k": kind, "id": nr, "name": clean(d.get_text())})
            parts.append(f"\x01{len(toks) - 1}\x02")
    return clean("".join(parts)), toks


def _split_top(s: str, sep: str) -> list[str]:
    """Split on sep only where it is outside (...) and [...]."""
    out, depth, start, i = [], 0, 0, 0
    while i < len(s):
        c = s[i]
        if c in "([":
            depth += 1
        elif c in ")]":
            depth = max(0, depth - 1)
        elif depth == 0 and s.startswith(sep, i):
            out.append(s[start:i])
            i += len(sep)
            start = i
            continue
        i += 1
    out.append(s[start:])
    return [p.strip() for p in out]


def _strip_managers(s: str) -> str:
    """Remove top-level '(w/ ...)' groups (managers / valets)."""
    out, i = [], 0
    while i < len(s):
        if s.startswith("(w/", i):
            depth, j = 0, i
            while j < len(s):
                if s[j] == "(":
                    depth += 1
                elif s[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            i = j + 1
            continue
        out.append(s[i])
        i += 1
    return clean("".join(out))


def _side(s: str, toks: list[dict], names: dict[int, str]) -> tuple[str, list[int]]:
    s = _strip_managers(s)
    s = re.sub(r"\s*\[c\]", " (c)", s)
    s = re.sub(r"\s*\[[^\]\x01]*\]", "", s)  # tournament points [7], [AEW], [2:1]...
    ids: list[int] = []

    def sub(m: re.Match) -> str:
        t = toks[int(m.group(1))]
        if t["k"] == "w" and t["id"]:
            names[t["id"]] = t["name"]
            if t["id"] not in ids:
                ids.append(t["id"])
            return "{%d}" % t["id"]
        return t["name"]

    s = s.replace("{", "(").replace("}", ")")  # braces are reserved for id markers
    return clean(_MARK.sub(sub, s)), ids


def parse_match(type_el: Tag | None, res_el: Tag, names: dict[int, str]) -> dict:
    mtype, title = "", None
    if type_el is not None:
        mtype = clean(type_el.get_text()).rstrip(":").strip()
        for a in type_el.find_all("a"):
            if link_info(a)[0] == "title":
                title = clean(a.get_text())

    s, toks = _tokenize(res_el)
    m: dict = {"type": mtype, "title": title}

    tc = bool(_TITLE_CHANGE.search(s))
    s = _TITLE_CHANGE.sub("", s)
    dur = _DURATION.search(s)
    if dur:
        s = s[: dur.start()]
    draw = _DRAW_SUFFIX.search(s)
    if draw:
        s = s[: draw.start()]

    res, method, sides_raw = "O", None, [s]
    for verb in (" defeats ", " defeat "):
        parts = _split_top(s, verb)
        if len(parts) == 2:
            winner, losers = parts
            mm = _METHOD.search(losers)
            if mm:
                method = mm.group(1).strip()
                losers = losers[: mm.start()]
            sides_raw = [winner] + _split_top(losers, " and ")
            res = "W"
            break
    else:
        parts = _split_top(s, " vs. ")
        if len(parts) >= 2:
            sides_raw = parts
            res = "D" if draw else "U"
            if draw:
                method = clean(draw.group(1))

    sides, ids = [], []
    for raw in sides_raw:
        lab, i = _side(raw, toks, names)
        sides.append(lab)
        ids.append(i)

    m.update(res=res, sides=sides, ids=ids)
    if method:
        m["method"] = method
    if dur:
        m["time"] = dur.group(1)
    if tc:
        m["tc"] = True
    return m


# ---------------------------------------------------------------- cagematch pages

def parse_results_page(html: str) -> tuple[list[dict], int | None]:
    """Promotion 'Results' page (?id=8&nr=2287&page=8). Returns (events, total)."""
    soup = BeautifulSoup(html, "lxml")
    total = None
    hdr = soup.select_one(".TableHeaderOff")
    if hdr:
        m = re.search(r"of total (\d+)", hdr.get_text())
        total = int(m.group(1)) if m else None

    events = []
    for row in soup.select("tr.TRow1, tr.TRow2"):
        qr = row.select_one(".QuickResults")
        head = row.select_one(".QuickResultsHeader")
        if not qr or not head:
            continue
        a = next((x for x in head.find_all("a") if link_info(x)[0] == "event"), None)
        if a is None:
            continue
        eid = link_info(a)[1]
        name = clean(a.get_text())
        date = cm_date(head.get_text())
        tail = clean("".join(x.get_text() if isinstance(x, Tag) else str(x) for x in a.next_siblings))
        typ, venue, loc = None, None, None
        tm = re.match(r"^-\s*(.*?)\s*@\s*(.*)$", tail)
        if tm:
            typ = tm.group(1) or None
            place = tm.group(2)
            if " in " in place:
                venue, loc = place.split(" in ", 1)
            else:
                loc = place
        else:
            typ = clean(tail.lstrip("-")) or None
        for cls in row.get("class", []):
            typ = typ or ROW_TYPE.get(cls)

        names: dict[int, str] = {}
        matches = []
        for li in qr.select("li"):
            res = li.select_one(".MatchResults")
            if res is None:
                continue
            matches.append(parse_match(li.select_one(".MatchType"), res, names))
        events.append(_event(eid, name, date, typ, venue, loc, matches, names))
    return events, total


def parse_events_list(html: str) -> tuple[list[dict], int | None]:
    """Promotion 'Events' page (?id=8&nr=2287&page=4): metadata only, includes future shows."""
    soup = BeautifulSoup(html, "lxml")
    total = None
    hdr = soup.select_one(".TableHeaderOff")
    if hdr:
        m = re.search(r"of total (\d+)", hdr.get_text())
        total = int(m.group(1)) if m else None
    out = []
    for row in soup.select("table.TBase tr.TRow1, table.TBase tr.TRow2"):
        cells = row.find_all("td", recursive=False)
        if len(cells) < 5:
            continue
        a = next((x for x in cells[3].find_all("a") if link_info(x)[0] == "event"), None)
        if a is None:
            continue
        typ = next((ROW_TYPE[c] for c in row.get("class", []) if c in ROW_TYPE), None)
        name = clean(a.get_text())
        out.append({
            "id": link_info(a)[1],
            "name": name,
            "date": cm_date(cells[1].get_text()),
            "type": typ,
            "loc": clean(cells[4].get_text()) or None,
            "card_only": "TRowCard" in row.get("class", []),
        })
    return out, total


def parse_event_page(html: str, eid: int) -> dict:
    """Single event page (?id=1&nr=X): info box + card / results."""
    soup = BeautifulSoup(html, "lxml")
    info = {}
    for r in soup.select(".InformationBoxRow"):
        t = r.select_one(".InformationBoxTitle")
        c = r.select_one(".InformationBoxContents")
        if t and c:
            info[clean(t.get_text()).rstrip(":")] = clean(c.get_text())
    names: dict[int, str] = {}
    matches = []
    for mdiv in soup.select(".Matches .Match"):
        res = mdiv.select_one(".MatchResults")
        if res is not None:
            matches.append(parse_match(mdiv.select_one(".MatchType"), res, names))
    return _event(
        eid,
        info.get("Name of the event", ""),
        cm_date(info.get("Date", "")),
        info.get("Type"),
        info.get("Arena"),
        info.get("Location"),
        matches,
        names,
    )


def _event(eid, name, date, typ, venue, loc, matches, names) -> dict:
    return {
        "id": eid,
        "name": name,
        "date": date,
        "type": typ,
        "cat": category(name, typ),
        "venue": venue,
        "loc": loc,
        "matches": matches,
        "names": {str(k): v for k, v in names.items()},
    }


# ---------------------------------------------------------------- AEW site

AEW_BASE = "https://www.allelitewrestling.com"


def _abs(u: str | None) -> str | None:
    if not u:
        return None
    return u if u.startswith("http") else AEW_BASE + u


def _small_src(img: Tag | None, want: int = 768) -> str | None:
    if img is None:
        return None
    best = None
    for part in (img.get("srcset") or "").split(","):
        bits = part.strip().split()
        if len(bits) == 2 and bits[1].endswith("w"):
            w = int(bits[1][:-1])
            if w >= want and (best is None or w < best[0]):
                best = (w, bits[0])
    return _abs(best[1] if best else img.get("src"))


def parse_aew_events(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    out, seen = [], set()
    for art in soup.select("article.events-featured, article.events-card"):
        link = art.select_one("a[class*='title-link']")
        t = art.select_one("time")
        if not link or not t:
            continue
        url = _abs(link.get("href"))
        if url in seen:
            continue
        seen.add(url)
        date_txt = clean(t.get_text())
        date = None
        dm = re.match(r"([A-Za-z]+) (\d{1,2}), (\d{4})", date_txt)
        if dm:
            months = "January February March April May June July August September October November December".split()
            if dm.group(1) in months:
                date = f"{dm.group(3)}-{months.index(dm.group(1)) + 1:02d}-{int(dm.group(2)):02d}"
        tm = art.select_one("[class*='__time']")
        venue = art.select_one(".events-location__venue")
        loc_a = art.select_one(".events-location__value")
        city = None
        if loc_a:
            c = BeautifulSoup(str(loc_a), "lxml")
            for x in c.select(".events-location__venue, .sr-only"):
                x.decompose()
            city = clean(c.get_text()) or None
        tickets = next((a.get("href") for a in art.select("a.events-links__link")), None)
        out.append({
            "name": clean(link.get_text()),
            "date": date,
            "start_utc": t.get("datetime"),
            "time": clean(tm.get_text()) if tm else None,
            "venue": clean(venue.get_text()) if venue else None,
            "city": city,
            "url": url,
            "poster": _small_src(art.find("img")),
            "tickets": tickets,
        })
    return out


def parse_aew_roster(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    out, seen = [], set()
    for a in soup.select("a.roster-card"):
        name_el = a.select_one(".roster-card__name")
        if not name_el:
            continue
        name = clean(name_el.get_text())
        if not name or name.upper() == "VACANT":
            continue
        url = _abs(a.get("href"))
        if url in seen:
            continue
        seen.add(url)
        sub = a.select_one(".roster-card__subtitle")
        out.append({
            "name": name,
            "sub": clean(sub.get_text()) if sub else None,
            "url": url,
            "img": _small_src(a.find("img"), 400),
        })
    return out
