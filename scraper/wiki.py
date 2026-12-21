"""Wikipedia: results and announced cards for recent and upcoming AEW PPVs.

Uses the official MediaWiki API. Only PPVs near today are fetched: aewresults.com
covers the full history, but runs about a week behind.
"""
from __future__ import annotations

import re
from datetime import date

import mwparserfromhell as mwp

from .common import ascii_fold, clean, join_names, norm_name, slugify, strip_nick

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
    parts = [re.sub(r"^and\s+", "", p) for p in parts]
    merged = []  # "Davis and Doyle (...)" was split on its own " and ": glue it back
    for p in parts:
        if merged and re.match(r"^[^\[\]()]+\(.*\[\[", p) and "[[" not in merged[-1] and "(" not in merged[-1] \
                and len(merged[-1].split()) <= 2:
            merged[-1] = f"{merged[-1]} and {p}"
        else:
            merged.append(p)
    return merged


_CUR: dict = {"teams": []}  # teams seen while parsing the current match


def _split_with(s: str) -> tuple[str, list[str]]:
    """Remove top-level '(with ...)' groups; return the text and the managers' text."""
    out, withs, i = [], [], 0
    while i < len(s):
        if s.startswith("(with ", i):
            d, j = 0, i
            while j < len(s):
                d += {"(": 1, ")": -1}.get(s[j], 0)
                if d == 0:
                    break
                j += 1
            withs.append(s[i + 6:j])
            i = j + 1
            continue
        out.append(s[i])
        i += 1
    return clean("".join(out)), withs


def _person(target: str, shown: str, slug_of) -> tuple[str, str]:
    """Name and id for a linked wrestler. The article title is the canonical name
    ([[Chris Jericho|Jericho]] -> Chris Jericho)."""
    t, sh = strip_nick(target), strip_nick(shown)
    name = t if norm_name(sh) in norm_name(t) else sh
    return name, slug_of(target, shown)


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
            if ids:
                _CUR["teams"].append([tname, ids])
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


def _side(text: str, slug_of, names: dict) -> tuple[str, list[str], str | None, list[str]]:
    """-> (label, wrestler ids, managers label, manager ids)"""
    text, withs = _split_with(text)
    mlabels, mids = [], []
    n_teams = len(_CUR["teams"])
    for w in withs:
        for part in _list_split(w):
            lab, i = _unit(part, slug_of, names)
            mlabels.append(lab)
            mids.extend(i)
    del _CUR["teams"][n_teams:]  # a manager's group isn't a team the wrestlers belong to
    champ = "(c)" in text
    text = clean(text.replace("(c)", ""))
    tm = re.match(r"^([^()]*\[\[[^()]*?)\s*(\(.*\[\[.*\))$", text)
    if tm and "/" in tm.group(1):  # "Bullet Club Gold/[[Bang Bang Gang]] ([[..]], [[..]], and [[..]])"
        text = f"{_LINK.sub(lambda x: x.group(2) or x.group(1), tm.group(1))} {tm.group(2)}"
    if re.match(r"^[^\[\]()]+\(.*\[\[.*\)$", text):  # unlinked team name, e.g. "Davis and Doyle ([[..]] and [[..]])"
        labels_ids = [_unit(text, slug_of, names)]
    else:
        labels_ids = [_unit(part, slug_of, names) for part in _list_split(text)]
    label = join_names([l for l, _ in labels_ids])
    ids = [x for _, i in labels_ids for x in i]
    return (label + " (c)" if champ else label), ids, (join_names(mlabels) or None), mids


def parse_results_table(text: str, slug_of, names: dict) -> list[dict]:
    """Matches from every {{Pro wrestling results table}} on a page. Each match has 'pre' if on the pre-show."""
    for nick in ("Bronson", "Boulder"):  # their links go to the team's article
        text = text.replace(f"[[Iron Savages|{nick}]]", f"[[Bear {nick}]]")
    code = mwp.parse(text)
    out = []
    for tpl in code.filter_templates():
        if not re.match(r"(?:pro|professional) wrestling results table", str(tpl.name).strip().lower()):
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
    _CUR["teams"] = []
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
    sides, ids, mgr, mgr_ids = [], [], [], []
    for raw in sides_raw:
        lab, i, ml, mi = _side(raw, slug_of, names)
        sides.append(lab)
        ids.append(i)
        mgr.append(ml)
        mgr_ids.append(mi)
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
    if any(mgr_ids):
        m["mgr"] = mgr
        m["mgr_ids"] = mgr_ids
    if _CUR["teams"]:
        m["teams"] = _CUR["teams"]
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


BOTB_PAGE = "AEW Battle of the Belts"


def build_botb_events(text: str, slug_of) -> tuple[list[dict], dict]:
    """The 12 Battle of the Belts TV specials (2022-24): one article, a section and results table each."""
    events, names, seen = [], {}, set()
    heads = list(re.finditer(r"(?m)^(={2,5})\s*[^=\n]*?Battle of the Belts\s+([IVX]+)\b[^=\n]*?\1\s*$", text))
    for i, h in enumerate(heads):
        part = text[h.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        ms = parse_results_table(part, slug_of, names)
        info = infobox(part)
        raw = re.search(r"\|\s*date\s*=\s*(.+)", part)
        aired = re.search(r"(?i)aired[^\n|]*?([A-Z][a-z]+ \d{1,2}(?:, \d{4})?)", raw.group(1)) if raw else None
        d = _date_of(raw.group(1)) if raw else None
        if aired and d:
            d = _date_of(aired.group(1) if "," in aired.group(1) else f"{aired.group(1)}, {d[:4]}") or d
        d = {"III": "2022-08-06", "XII": "2024-10-19"}.get(h.group(2), d)  # taped earlier; these are the air dates
        if not ms or not d or h.group(2) in seen:
            continue
        seen.add(h.group(2))
        for m in ms:
            m.pop("pre", None)
        n = f"AEW Battle of the Belts {h.group(2)}"
        events.append({"id": f"{d}-{slugify(n)}", "name": n, "type": "TV-Show", "cat": "Battle of the Belts", "date": d,
                       "venue": info.get("venue"), "loc": info.get("loc"), "matches": ms, "src": "wikipedia", "wiki": BOTB_PAGE})
    return events, names


def make_slug_of(known: dict[str, str], overrides: dict[str, str], people: dict | None = None):
    """Map a Wikipedia link to one id per person.

    Links are first followed through Wikipedia's redirects, so old and alternate ring names
    ([[Matt Jackson]], [[Nicholas Jackson (wrestler)]]) land on the same article and the same id."""
    people = people or {}
    by_norm = {norm_name(n): s for s, n in known.items()}
    by_norm.update({norm_name(k): v for k, v in overrides.items()})

    def slug_of(target: str, shown: str) -> str:
        p = people.get(target) or people.get(target[:1].upper() + target[1:])
        canon = p["t"] if is_person(p) else None  # a redirect to a team page (e.g. The Young Bucks) isn't the person
        for cand in (canon, target, shown):
            if cand and by_norm.get(norm_name(cand)):
                return by_norm[norm_name(cand)]
        return slugify(canon or target or shown)
    return slug_of


# ---------------------------------------------------------------- title histories

TITLE_PAGES = [
    "List of AEW World Champions", "List of AEW Women's World Champions", "List of AEW TNT Champions",
    "List of AEW TBS Champions", "List of AEW International Champions", "List of AEW Continental Champions",
    "List of AEW National Champions", "List of AEW Unified Champions", "List of AEW World Tag Team Champions",
    "List of AEW Women's World Tag Team Champions", "List of AEW World Trios Champions",
]


def _date_of(s: str) -> str | None:
    m = re.search(r"([A-Z][a-z]+)\s+(\d{1,2}),\s*(\d{4})", s)
    if m and m.group(1) in MONTHS:
        return date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2))).isoformat()
    m = re.search(r"(\d{4})\|(\d{1,2})\|(\d{1,2})", s)  # {{dts|2020|5|23}}
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat() if m else None


def _champion_wikitext(raw: str) -> str:
    """Expand the name templates used in reign tables into plain links."""
    code = mwp.parse(re.sub(r"<br\s*/?>", " ", raw))
    for t in code.filter_templates(recursive=True):
        name = str(t.name).strip().lower()
        args = [str(p.value).strip() for p in t.params if not str(p.name).strip().isalpha() or str(p.name).strip().isdigit()]
        rep = None
        if name in ("sortname", "sort name"):
            first, last = (args + ["", ""])[:2]
            link = args[2] if len(args) > 2 and args[2] else f"{first} {last}".strip()
            rep = f"[[{link}|{(first + ' ' + last).strip()}]]" if "nolink" not in str(t) else f"{first} {last}".strip()
        elif name in ("sort", "small", "nowrap"):
            rep = args[-1] if args else ""
        try:
            code.replace(t, rep if rep is not None else "")
        except ValueError:
            pass
    return clean(str(code).replace("''", ""))


def parse_title_history(text: str, slug_of, names: dict) -> list[dict]:
    code = mwp.parse(text)
    reigns = []
    for tpl in code.filter_templates():
        if str(tpl.name).strip().lower() not in ("pwtitlereign", "professional wrestling title history middle"):
            continue
        get = lambda k: str(tpl.get(k).value) if tpl.has(k) else ""
        champ = _champion_wikitext(re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", get("champion"), flags=re.S))
        d = _date_of(get("date"))
        if not champ and re.match(r"(?i)\s*(vacated|vacant|deactivated)", get("type")):
            champ = get("type").strip().capitalize()  # "| type = vacated" rows name no champion
        if not champ or not d:
            continue
        _CUR["teams"] = []
        plain_champ = clean(_LINK.sub(lambda x: x.group(2) or x.group(1), champ)).strip("'[]{} ")
        vacant = bool(re.match(r"(?i)^(vacated|deactivated|vacant|tbd|tba|to be determined)\b", plain_champ))
        if vacant:
            label, ids = ("Vacant" if re.match(r"(?i)^(tbd|tba|to be)", plain_champ) else plain_champ.split()[0].capitalize()), []
        else:
            label, ids, _, _ = _side(champ, slug_of, names)
        ev = _strip(get("event"))
        reigns.append({
            "n": _strip(get("number")) or None, "label": label, "ids": ids, "vacant": vacant,
            # an interim champion holds it while the lineal champion is out; the lineal reign carries on
            "interim": bool(re.match(r"(?i)\s*interim", get("type")) or re.search(r"(?i)\(interim\)", plain_champ)),
            "reign": _strip(get("reign")) or None, "date": d,
            "event": clean(_LINK.sub(lambda m: m.group(2) or m.group(1), ev).replace("''", "")) or None,
            "notes": clean(_LINK.sub(lambda m: m.group(2) or m.group(1), _strip(get("notes"))).replace("''", ""))[:300] or None,
            # "days = {{age in days|July 12, 2025|December 27, 2025}}": a reign with a known end date
            "_end": (lambda ds: ds[1] if len(ds) > 1 else None)([_date_of(x) for x in re.findall(r"[A-Z][a-z]+ \d{1,2}, \d{4}", get("days"))]),
        })
    for k, a in enumerate(reigns):
        nxt = next((b for b in reigns[k + 1:] if a.get("interim") or not b.get("interim")), None)
        if nxt:
            a["end"] = nxt["date"]
    if reigns and reigns[-1].get("_end"):  # the last reign ended with no successor: title inactive
        reigns[-1]["end"] = reigns[-1]["_end"]
    for r in reigns:
        r.pop("_end", None)
    return reigns


ROH_TITLE_PAGES = [
    "List of ROH World Champions", "List of ROH Women's World Champions", "List of ROH World Tag Team Champions",
    "List of ROH World Six-Man Tag Team Champions", "List of ROH Pure Champions", "List of ROH World Television Champions",
    "List of ROH Women's Pure Champions",
]


def champion_label(page: str) -> str:
    """"List of ROH World Six-Man Tag Team Champions" -> "ROH World Six-Man Tag Team Champion"."""
    return re.sub(r"(?:Champions|Championship)$", "Champion", re.sub(r"^List of ", "", page)).strip()


def title_name(page: str) -> str:
    return re.sub(r"^List of (.*) Champions$", r"\1 Title", page)


# ---------------------------------------------------------------- logos (Wikidata, freely licensed only)

SHOW_ARTICLES = {"Dynamite": "AEW Dynamite", "Collision": "AEW Collision", "Rampage": "AEW Rampage",
                 "Dark": "AEW Dark", "Elevation": "AEW Dark: Elevation", "Battle of the Belts": "AEW Battle of the Belts"}


def commons_logos(session, titles: dict[str, str]) -> dict[str, str]:
    """key -> Wikimedia Commons logo URL, from each article's Wikidata 'logo image' (P154).
    Commons only holds freely licensed files, so these are safe to show."""
    out = {}
    keys = list(titles)
    for k in range(0, len(keys), 50):
        chunk = keys[k:k + 50]
        data = api(session, action="query", prop="pageprops", ppprop="wikibase_item", redirects=1,
                   titles="|".join(titles[c] for c in chunk))
        q = data.get("query", {})
        norm = {n["from"]: n["to"] for n in q.get("normalized", []) + q.get("redirects", [])}
        item = {p["title"]: p.get("pageprops", {}).get("wikibase_item") for p in q.get("pages", [])}
        for c in chunk:
            t = titles[c]
            t = norm.get(norm.get(t, t), norm.get(t, t))
            qid = item.get(t)
            if not qid:
                continue
            r = session.get("https://www.wikidata.org/w/api.php", timeout=60, params={
                "action": "wbgetclaims", "entity": qid, "property": "P154", "format": "json"})
            claims = r.json().get("claims", {}).get("P154", [])
            if claims:
                f = claims[0]["mainsnak"].get("datavalue", {}).get("value")
                if f:
                    out[c] = "https://commons.wikimedia.org/wiki/Special:FilePath/" + f.replace(" ", "_") + "?width=320"
    return out


def ppv_series(page: str) -> str:
    """'AEW Revolution (2026)' -> 'AEW Revolution'; 'All In (2025)' -> 'All In (AEW)'."""
    base = re.sub(r"\s*\(\d{4}\)$", "", page)
    return base if base.startswith("AEW ") else f"{base} (AEW)"


# ---------------------------------------------------------------- people: canonical names + free photos

PERSON_DESC = re.compile(r"(?i)wrestl|manager|valet|referee|commentator|announcer|presenter|personality|interviewer|executive|promoter|trainer")


def link_targets(text: str) -> set[str]:
    """Link targets inside results tables and title-reign champion fields (the people we care about)."""
    out = set()
    for tpl in mwp.parse(text).filter_templates():
        n = str(tpl.name).strip().lower()
        if n.startswith("pro wrestling results table"):
            out.update(g.strip() for g, _ in _LINK.findall(str(tpl)))
        elif n == "pwtitlereign" and tpl.has("champion"):
            champ = _champion_wikitext(str(tpl.get("champion").value))
            out.update(g.strip() for g, _ in _LINK.findall(champ))
    return {t for t in out if t and not t.lower().startswith(("file:", "image:", "category:"))}


def resolve_people(session, titles: list[str]) -> dict[str, dict]:
    """title -> {t: article title after redirects, d: short description, img: free lead photo, file}.
    pilicense=free means Wikipedia only returns freely licensed (Commons) images."""
    out = {}
    titles = sorted(set(titles))
    for k in range(0, len(titles), 50):
        chunk = titles[k:k + 50]
        data = api(session, action="query", redirects=1, titles="|".join(chunk),
                   prop="pageprops|pageimages", ppprop="wikibase-shortdesc|disambiguation",
                   piprop="thumbnail|name", pithumbsize=400, pilicense="free")
        q = data.get("query", {})
        hop = {n["from"]: n["to"] for n in q.get("normalized", [])}
        redir = {n["from"]: n["to"] for n in q.get("redirects", [])}
        frag = {n["from"] for n in q.get("redirects", []) if n.get("tofragment")}
        pages = {p["title"]: p for p in q.get("pages", [])}
        for t in chunk:
            final = hop.get(t, t)
            final = redir.get(final, final)
            p = pages.get(final)
            if not p or p.get("missing"):
                continue
            props = p.get("pageprops", {})
            out[t] = {"t": final, "d": props.get("wikibase-shortdesc"), "dis": "disambiguation" in props,
                      "frag": hop.get(t, t) in frag,
                      "img": p.get("thumbnail", {}).get("source"), "file": p.get("pageimage")}
    return out


TEAM_DESC = re.compile(r"(?i)tag team|stable|faction|\bteam\b|\bduo\b|\btrio\b|\bgroup\b")


def is_person(entry: dict | None) -> bool:
    d = (entry or {}).get("d") or ""
    # a redirect to a section ("Mother Wayne" -> "Buddy Wayne#Personal life") is about someone else
    return bool(entry) and not entry.get("dis") and not entry.get("frag") \
        and bool(PERSON_DESC.search(d)) and not TEAM_DESC.search(d)


# ---------------------------------------------------------------- retired / deceased (infobox fields)

def _infobox_date(value: str) -> str | None:
    """'{{death date and age|2020|12|26|...}}', 'May 16, 2000', '[[Revolution (2024)|March 3, 2024]]', '2019' -> ISO date or year."""
    value = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", value, flags=re.S)
    m = re.search(r"\{\{\s*death date[^|]*\|\s*(?:df=\w+\|\s*|mf=\w+\|\s*)?(\d{4})\|(\d{1,2})\|(\d{1,2})", value, re.I)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    plain = clean(_LINK.sub(lambda x: x.group(2) or x.group(1), value))
    d = _date_of(plain)
    if d:
        return d
    y = re.search(r"\b(19|20)\d{2}\b", plain)
    return y.group(0) if y else None


def people_status(session, titles: list[str]) -> dict[str, dict]:
    """Article title -> {'died': date} and/or {'retired': date or year}, from the infobox in each lead section."""
    out = {}
    titles = sorted(set(titles))
    for k in range(0, len(titles), 50):
        data = api(session, action="query", prop="revisions", rvprop="content", rvslots="main", rvsection=0,
                   titles="|".join(titles[k:k + 50]))
        for p in data.get("query", {}).get("pages", []):
            text = (p.get("revisions") or [{}])[0].get("slots", {}).get("main", {}).get("content", "")
            st = {}
            for field, key in (("death_date", "died"), ("retired", "retired")):
                m = re.search(r"^\s*\|\s*" + field + r"\s*=(.*)$", text, re.M)
                if m and clean(m.group(1)):
                    d = _infobox_date(m.group(1))
                    if d:
                        st[key] = d
            if st:
                out[p["title"]] = st
    return out


# ---------------------------------------------------------------- Continental Classic
# Each year's article has a "Participants" table (points per league, {{sho}} = qualified) and a
# "Tournament overview" grid (row wrestler vs column wrestler; the cell names the winner, or Draw).

CC_MAIN = "AEW Continental Classic"


def cc_pages(first: int, last: int) -> list[str]:
    return [f"{y} Continental Classic" for y in range(first, last + 1)]


def _depth0_split(s: str, sep: str) -> list[str]:
    out, depth, cur, i = [], 0, "", 0
    while i < len(s):
        two = s[i:i + 2]
        if two in ("[[", "{{"):
            depth += 1; cur += two; i += 2; continue
        if two in ("]]", "}}"):
            depth = max(0, depth - 1); cur += two; i += 2; continue
        if depth == 0 and s.startswith(sep, i):
            out.append(cur); cur = ""; i += len(sep); continue
        cur += s[i]; i += 1
    out.append(cur)
    return out


def _cells(line: str) -> list[tuple[str, str]]:
    """'! style=x | A !! B' -> [('!', 'A'), ('!', 'B')]: (kind, content without attributes)."""
    kind, body = line[0], line[1:]
    out = []
    for cell in _depth0_split(body, "!!" if kind == "!" else "||"):
        parts = _depth0_split(cell, "|")
        content = parts[-1] if len(parts) > 1 and re.search(r"(style|scope|colspan|rowspan|align|class)\s*=", parts[0]) else cell
        out.append((kind, content.strip()))
    return out


def _table(text: str, caption: str) -> list[list[tuple[str, str]]] | None:
    """Rows of the wikitable whose caption contains `caption`; each row is a list of (kind, content) cells."""
    for m in re.finditer(r"\{\|", text):
        end = text.find("\n|}", m.start())
        body = text[m.start():end if end > 0 else None]
        cap = re.search(r"^\|\+\s*(.*)$", body, re.M)
        if not cap or caption.lower() not in cap.group(1).lower():
            continue
        rows, cur = [], []
        for line in body.split("\n")[1:]:
            line = line.strip()
            if line.startswith("|-"):
                if cur:
                    rows.append(cur)
                cur = []
            elif line.startswith("|+") or not line:
                continue
            elif line[0] in "!|":
                cur.extend(_cells(line))
            elif cur:  # a cell continued on the next line
                k, c = cur[-1]
                cur[-1] = (k, c + " " + line)
        if cur:
            rows.append(cur)
        return rows
    return None


def _cc_person(content: str) -> tuple[str | None, str, bool, bool]:
    """(article title, shown name, incumbent champion?, replaced?) from a participants cell."""
    champ = bool(re.search(r"\{\{\s*small\s*\|\s*\(c\)\s*\}\}|\(c\)", content))
    replaced = bool(re.search(r"<s>|\{\{\s*(strike|s)\s*\|", content, re.I))
    content = re.sub(r"\{\{\s*[Ee]fn(-lg)?\b.*", "", content)  # footnotes run to the end of the cell
    content = re.sub(r"<ref.*", "", content)
    link = re.search(r"\[\[([^|\]]+)(?:\|([^\]]+))?\]\]", content)
    if link:
        return link.group(1).strip(), (link.group(2) or link.group(1)).strip(), champ, replaced
    sn = re.search(r"\{\{\s*sortname\s*\|([^|}]*)\|([^|}]*)(?:\|([^}]*))?\}\}", content, re.I)
    if sn:
        first, last = sn.group(1).strip(), sn.group(2).strip()
        extra = sn.group(3) or ""
        dab = re.search(r"dab\s*=\s*([^|}]+)", extra)
        shown = f"{first} {last}".strip()
        return (f"{shown} ({dab.group(1).strip()})" if dab else shown), shown, champ, replaced
    shown = _strip(content).replace("(c)", "").strip()
    return None, shown, champ, replaced


def _cc_points(content: str) -> tuple[int | None, bool]:
    q = bool(re.search(r"\{\{\s*sho\b", content, re.I))
    nums = re.findall(r"(?<![\w:.-])(\d{1,2})(?![\w:.%-])", re.sub(r"style\s*=[^|}]*", "", content))
    return (int(nums[-1]) if nums else None), q


def cc_link_targets(text: str) -> set[str]:
    rows = _table(text, "Participants") or []
    out = set()
    for row in rows:
        for kind, c in row:
            if kind == "!":
                t, _, _, _ = _cc_person(c)
                if t:
                    out.add(t)
    return out | link_targets(text)


def _cc_match_line(line: str, slug_of) -> dict | None:
    links = [(m.group(1).strip(), (m.group(2) or m.group(1)).strip()) for m in re.finditer(r"\[\[([^|\]]+)(?:\|([^\]]+))?\]\]", line)]
    people = [(t, s) for t, s in links if not re.search(r"(?i)pinfall|submission|disqualification|count-?out|knockout|stoppage|draw|time limit", t)]
    if len(people) < 2:
        return None
    a, b = people[0], people[1]
    if slug_of(*a) == slug_of(*b):  # a mislabelled link ([[Jay White|Konosuke Takeshita]]): trust the shown names
        a, b = (a[1], a[1]), (b[1], b[1])
    won = "defeated" in line
    draw = not won and bool(re.search(r"(?i)\bdraw\b|time limit", line))
    method = re.search(r"defeated .*? by (.+?)(?:\{\{|<ref|$)", re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", line))
    out = {"w": slug_of(*a) if won else None, "ids": [slug_of(*a), slug_of(*b)], "names": [a[1], b[1]], "draw": draw,
           "method": method.group(1).strip().rstrip(".") if method and won else None}
    if not won and not draw:
        out["pending"] = True  # announced, not wrestled yet
    return out


def _plain(c: str) -> str:
    return clean(mwp.parse(_strip(c)).strip_code())


def _link_id(c: str, slug_of) -> str | None:
    m = re.search(r"\[\[([^|\]]+)(?:\|([^\]]+))?\]\]", c)
    return slug_of(m.group(1).strip(), (m.group(2) or m.group(1)).strip()) if m else None


_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
_MDAY = re.compile(r"\b(" + "|".join(_MONTHS) + r") (\d{1,2})\b")
_STAGE = {"lemonchiffon": "G", "powderblue": "B", "silver": "SF", "orange": "F", "gold": "F"}


def cc_dated_matches(text: str, slug_of) -> list[dict]:
    """Every tournament match with the date it aired (taped shows use their "aired" date), from the
    "Tournament matches" table, so standings can be worked out as they stood after any show."""
    ym = re.search(r"\b(20\d\d)\b", text)
    cap = re.search(r"\|\+\s*Tournament matches", text)
    start = cap.start() if cap else -1
    if start < 0 or not ym:
        return []
    year = int(re.search(r"\{\{\s*Infobox[^}]*?(20\d\d)", text[:3000]).group(1)) if re.search(r"\{\{\s*Infobox[^}]*?(20\d\d)", text[:3000]) else None
    end = text.find("\n|}", start)
    lines = text[start:end].split("\n")

    def iso(m) -> str:
        mo = _MONTHS.index(m.group(1)) + 1
        y = base + (1 if mo < 7 else 0)  # the tournament runs Nov-Dec, finals sometimes in January
        return f"{y}-{mo:02d}-{int(m.group(2)):02d}"

    out, date, aired, stage, last = [], None, None, None, None
    base = year or int(ym.group(1))
    for i, line in enumerate(lines):
        line = line.strip()
        if not line.startswith("|") or line.startswith("|-") or line.startswith("|+"):
            continue
        is_match = "[[" in line and re.search(r"defeated|\bvs\.?|\bdraw\b", line, re.I)
        bg = re.search(r"background:\s*(lemonchiffon|powderblue|silver|orange|gold)\b", line)
        if bg and not is_match:
            stage = _STAGE[bg.group(1)]
            continue
        if is_match and stage:
            m = _cc_match_line(line, slug_of)
            if m:
                t = re.search(r"^\|\s*(\d{1,2}:\d{2})", lines[i + 1].strip()) if i + 1 < len(lines) else None
                m.update({"d": aired or date, "st": stage, "t": t.group(1) if t else None})
                m.pop("names", None)
                out.append(m)
                last = m
            stage = None
            continue
        md = _MDAY.search(line)
        if "aired" in line and md:
            aired = iso(md)
        elif md and not re.search(r"\[\[[^\]]*(Arena|Center|Centre|Stadium|Garden|Coliseum|Hall|Ballroom|Pavilion)", line):
            date, aired = iso(md), None
        elif re.search(r"Dynamite|Collision|Rampage|Worlds End|Dynasty|''", line):
            aired = None  # a new show cell without a broadcast delay
    return out


def parse_continental_classic(text: str, slug_of) -> dict | None:
    rows = _table(text, "Participants")
    if not rows:
        return None
    leagues, people = [], {}
    head = next((r for r in rows if any("league" in c.lower() for _, c in r)), None)
    if not head:
        return None
    for _, c in head:
        if "league" in c.lower():
            leagues.append({"name": _strip(c), "rows": []})
    for row in rows:
        if row is head:
            continue
        pairs, i = [], 0
        while i < len(row):
            if row[i][0] == "!" and i + 1 < len(row) and row[i + 1][0] == "|":
                pairs.append((row[i][1], row[i + 1][1])); i += 2
            else:
                i += 1
        for li, (who, pts) in enumerate(pairs[:len(leagues)]):
            title, shown, champ, replaced = _cc_person(who)
            if not shown or shown.lower().startswith("(c)"):
                continue
            wid = slug_of(title, shown) if title else slugify(shown)
            p, q = _cc_points(pts)
            r = {"id": wid, "name": shown, "pts": p, "q": q}
            if champ:
                r["c"] = True
            if replaced:
                r["out"] = True
            leagues[li]["rows"].append(r)
            people[wid] = r

    # the head-to-head grid
    grid = _table(text, "Tournament overview") or []
    cur = None
    by_league = {}
    for row in grid:
        heads = [c for k, c in row if k == "!"]
        if heads and "league" in heads[0].lower() and len(heads) > 2:
            name = _plain(heads[0])
            cur = {"cols": [_plain(h) for h in heads[1:]], "col_ids": [_link_id(h, slug_of) for h in heads[1:]], "rows": []}
            by_league[name] = cur
            continue
        if cur is None or not row or row[0][0] != "!":
            continue
        short = _plain(row[0][1])
        short_id = _link_id(row[0][1], slug_of)
        cells = []
        for k, c in row[1:]:
            t = re.search(r"\((\d{1,2}:\d{2})\)", c)
            who = _plain(re.split(r"<br\s*/?>", c)[0]) if not re.search(r"\{\{\s*n/?a", c, re.I) else "—"
            cells.append({"who": who, "t": t.group(1) if t else None})
        cur["rows"].append({"short": short, "id": short_id, "cells": cells})

    def match_short(short: str, pool: list[dict]) -> dict | None:
        s = ascii_fold(short).lower().strip()
        if not s:
            return None
        hits = [p for p in pool if s in ascii_fold(p["name"]).lower().split() or s == ascii_fold(p["name"]).lower()]
        hits = hits or [p for p in pool if s in ascii_fold(p["name"]).lower()]
        return hits[0] if len(hits) == 1 else (next((p for p in hits if ascii_fold(p["name"]).lower().endswith(s)), hits[0]) if hits else None)

    everyone = list(people.values())
    for lg in leagues:
        g = next((v for k, v in by_league.items() if k.split()[0].lower() == lg["name"].split()[0].lower()), None)
        if not g:
            continue
        pool = lg["rows"]
        by_id = {p["id"]: p for p in everyone}
        cols = [by_id.get(i) or match_short(c, pool) or match_short(c, everyone) for c, i in zip(g["cols"], g["col_ids"])]
        lg["cols"] = [p["id"] if p else None for p in cols]
        lg["short"] = g["cols"]
        lg["grid"] = []
        lg["order"] = []
        for r in g["rows"]:
            me = by_id.get(r["id"]) or match_short(r["short"], pool) or match_short(r["short"], everyone)
            line = []
            for ci, cell in enumerate(r["cells"][:len(cols)]):
                who, opp = cell["who"], cols[ci]
                if who == "—" or not opp or not me or opp is me:
                    line.append(None); continue
                if not who:
                    line.append({"r": None}); continue  # not wrestled yet
                if who.lower().startswith("draw") or who.lower() in ("time limit draw", "no contest"):
                    res = "D"
                else:
                    w = match_short(who, [me, opp])
                    res = "W" if w is me else "L" if w is opp else None
                line.append({"r": res, "t": cell["t"]})
            lg["order"].append(me["id"] if me else None)
            lg["grid"].append(line)
            if me:
                me["rec"] = [sum(1 for c in line if c and c["r"] == x) for x in ("W", "L", "D")]

    # semifinals and final from the match list
    stages = {"silver": "semi", "orange": "final", "gold": "final"}
    out_stages = {"semi": [], "final": []}
    lines = text.split("\n")
    for i, line in enumerate(lines):
        m = re.search(r"background:\s*(silver|orange|gold)\b", line)
        if not m or "|+" in line or "Legend" in line:
            continue
        nxt = next((l for l in lines[i + 1:i + 3] if "[[" in l and ("defeated" in l or " vs" in l or "draw" in l.lower())), None)
        if nxt and (mm := _cc_match_line(nxt, slug_of)):
            out_stages[stages[m.group(1)]].append(mm)
    out = {"leagues": leagues, "semis": out_stages["semi"], "final": out_stages["final"][0] if out_stages["final"] else None,
           "matches": cc_dated_matches(text, slug_of)}
    if out["final"] and out["final"]["w"]:
        out["winner"] = out["final"]["w"]
    return out


# ---------------------------------------------------------------- PPV series logos
# Each PPV series article ("AEW Full Gear") shows the series logo in its infobox. One logo per
# series, so a new year's show (even one not on Wikipedia yet) gets the series' existing logo.

SERIES_EXTRA = ["Grand Slam", "Holiday Bash", "Winter Is Coming", "Beach Break", "Bash at the Beach", "Battle of the Belts",
                "Fight for the Fallen", "Fyter Fest", "Forbidden Door", "Wrestle Dynasty", "Dynasty", "Revolution", "Worlds End",
                "WrestleDream", "All Out", "All In", "Double or Nothing", "Full Gear", "Redemption", "Blood & Guts", "Maximum Carnage"]


def series_name(event_name: str) -> str:
    s = re.sub(r"^AEW\s+", "", event_name)
    s = re.sub(r"^x\s+\S+\s+", "", s, flags=re.I)  # "AEW x NJPW Forbidden Door"
    s = re.sub(r"\s*:.*$", "", s)
    return re.sub(r"\s+\d{4}$", "", s).strip()


def _infobox_file(text: str) -> str | None:
    head = text.split("\n==", 1)[0]
    for param in ("image", "logo"):
        m = re.search(rf"\|\s*{param}\s*=\s*(.+)", head)
        if not m:
            continue
        v = m.group(1)
        f = re.search(r"(?:File|Image):([^|\]\n]+)", v)
        name = (f.group(1) if f else v.split("|")[0]).strip()
        if re.search(r"\.(png|jpe?g|svg|gif|webp)$", name, re.I):
            return name.replace(" ", "_")
    return None


def series_logos(session, series: list[str]) -> dict[str, str]:
    found = {}
    tries = [lambda s: f"AEW {s}", lambda s: f"{s} (professional wrestling)", lambda s: f"{s} (AEW)", lambda s: s]
    todo = list(dict.fromkeys(series))
    for make in tries:
        if not todo:
            break
        pages = wikitext(session, [make(s) for s in todo])
        left = []
        for s in todo:
            text = pages.get(make(s)) or ""
            f = _infobox_file(text) if ("Elite Wrestling" in text or "AEW" in text) else None
            if f:
                found[s] = f"https://en.wikipedia.org/wiki/Special:FilePath/{f}?width=320"
            else:
                left.append(s)
        todo = left
    return found
