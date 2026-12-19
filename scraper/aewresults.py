"""aewresults.com: every AEW match, via the site's public WordPress REST API.

Each match is a WordPress post. Who won, who lost, the show, episode number,
finish and title outcome are stored as taxonomy terms on the post.
"""
from __future__ import annotations

import re
import time

from .common import clean, join_names, norm_name, slugify

API = "https://aewresults.com/wp-json/wp/v2/"
TAXES = ["winner", "loser", "wrestlers", "draw", "show", "episode", "event", "belt",
         "method", "stipulation", "interaction", "tournament"]
TEAM_TYPES = ["tagteam", "trio", "factions"]

# Shows on aewresults.com that are not AEW's own (or weren't aired).
EXCLUDED_SHOWS = {
    "cmll", "njpw", "noah", "stardom", "tjpw", "roh", "rev pro", "ott", "limitless wrestling",
    "northeast wrestling", "btw", "maple leaf pro", "wrestle kingdom", "supercard of honor",
    "jericho cruise", "aew games", "unaired dark", "hog", "eve", "global wars",
    "fighting spirit unleashed", "rebellion", "wrestle dynasty", "njpw collision", "shockwave",
}
WEEKLY = {"dynamite": "Dynamite", "collision": "Collision", "rampage": "Rampage",
          "elevation": "Elevation", "dark": "Dark", "battle of the belts": "Battle of the Belts"}
GENERIC = {"ppv", "zero hour", "aew"}
ORDER = {"opening": 0, "mid": 1, "main": 2}

TITLES = {
    "world": "AEW World Title", "womens": "AEW Women's World Title", "tnt": "AEW TNT Title",
    "tbs": "AEW TBS Title", "tag": "AEW World Tag Team Title", "trios": "AEW World Trios Title",
    "international": "AEW International Title", "continental": "AEW Continental Title",
    "national": "AEW National Title", "unified": "AEW Unified Title",
    "womens tag": "AEW Women's World Tag Team Title", "all atlantic": "AEW All-Atlantic Title",
    "ftw": "FTW Title", "roh world": "ROH World Title", "roh tag": "ROH World Tag Team Title",
    "roh tv": "ROH World Television Title", "roh womens": "ROH Women's World Title",
    "roh pure": "ROH Pure Title", "roh trios": "ROH World Six-Man Tag Team Title",
}


# ---------------------------------------------------------------- fetching

class Client:
    def __init__(self, session, delay: float = 2.0, log=print):
        self.s, self.delay, self.log = session, delay, log
        self.last = 0.0

    def get(self, path: str, **params):
        wait = self.last + self.delay - time.time()
        if wait > 0:
            time.sleep(wait)
        r = self.s.get(API + path, params=params, timeout=60)
        self.last = time.time()
        if r.status_code == 400 and "rest_post_invalid_page_number" in r.text:
            return [], r
        if r.status_code in (403, 429, 503) or "json" not in r.headers.get("Content-Type", ""):
            raise RuntimeError(f"aewresults.com answered {r.status_code} ({r.headers.get('Content-Type')})")
        r.raise_for_status()
        return r.json(), r


def fetch_posts(c: Client, modified_after: str | None) -> list[dict]:
    """All posts (or only those changed since modified_after)."""
    fields = "id,date,modified,title," + ",".join(TAXES)
    out, page = [], 1
    while True:
        params = {"per_page": 100, "page": page, "_fields": fields,
                  "orderby": "modified" if modified_after else "id", "order": "asc"}
        if modified_after:
            params["modified_after"] = modified_after
        data, r = c.get("posts", **params)
        out.extend(data)
        pages = int(r.headers.get("X-WP-TotalPages", "1") or 1)
        c.log(f"aewresults posts page {page}/{pages}")
        if page >= pages or not data:
            return out
        page += 1


def fetch_terms(c: Client, posts: list[dict], cache: dict) -> dict:
    for tax in TAXES:
        known = cache.setdefault(tax, {})
        missing = sorted({i for p in posts for i in p.get(tax, []) if str(i) not in known})
        for k in range(0, len(missing), 100):
            chunk = missing[k:k + 100]
            data, _ = c.get(tax, include=",".join(map(str, chunk)), per_page=100, _fields="id,name,slug")
            for t in data:
                known[str(t["id"])] = [clean(t["name"]), t["slug"]]
        if missing:
            c.log(f"aewresults terms {tax}: +{len(missing)}")
    return cache


def fetch_team_slugs(c: Client) -> list[str]:
    slugs = set()
    for ty in TEAM_TYPES:
        page = 1
        while True:
            data, r = c.get(ty, per_page=100, page=page, _fields="slug")
            slugs.update(d["slug"] for d in data)
            if page >= int(r.headers.get("X-WP-TotalPages", "1") or 1) or not data:
                break
            page += 1
    return sorted(slugs)


def compact(p: dict) -> dict:
    o = {"id": p["id"], "date": p["date"], "title": clean(p["title"]["rendered"] if isinstance(p["title"], dict) else p["title"])}
    for t in TAXES:
        if p.get(t):
            o[t] = p[t]
    return o


# ---------------------------------------------------------------- converting

def _html_unescape(s: str) -> str:
    import html
    return html.unescape(s)


def _title_names(side: str) -> list[str]:
    return [clean(x) for x in side.split(",") if clean(x)]


def _belt(name: str) -> tuple[str, bool]:
    m = re.match(r"(?i)\s*(win|won|retain|retained|vacant)\s+(.*)", name)
    if not m:
        return name, False
    key = clean(m.group(2)).lower()
    return TITLES.get(key, m.group(2).strip().title() + " Title"), m.group(1).lower().startswith("w")


def post_to_match(p: dict, terms: dict, teams: set[str], names: dict[str, str]) -> dict:
    def tn(tax):
        return [terms.get(tax, {}).get(str(i)) for i in p.get(tax, []) if str(i) in terms.get(tax, {})]

    winners = {t[1] for t in tn("winner")}
    losers = {t[1] for t in tn("loser")}
    drawn = {t[1] for t in tn("draw")}
    by_name = {}
    for tax in ("wrestlers", "winner", "loser", "draw"):
        for nm, sl in tn(tax):
            by_name.setdefault(norm_name(nm), sl)
            if sl not in teams:
                names.setdefault(sl, nm)

    title = _html_unescape(p["title"])
    raw_sides = [s for s in re.split(r"\s+vs\.?\s+", title) if s.strip()]
    sides = [[(n, by_name.get(norm_name(n))) for n in _title_names(s)] for s in raw_sides]

    if len(sides) < 2:  # e.g. "Face of the Revolution Ladder Match"
        sides = [[(names.get(s, s), s) for s in sorted(winners)],
                 [(names.get(s, s), s) for s in sorted(losers | drawn) if s not in winners]]

    inter = " ".join(t[0] for t in tn("interaction"))
    if re.search(r"(?i)\bway\b|battle royal|gauntlet|rumble", inter) and not re.search(r"(?i)tag|trios", inter):
        exploded = []
        for s in sides:
            exploded.extend([[x] for x in s] if not any(sl in winners for _, sl in s) else [s])
        sides = exploded

    res = "O"
    if winners:
        res = "W"
        wi = next((i for i, s in enumerate(sides) if any(sl in winners for _, sl in s)), 0)
        sides.insert(0, sides.pop(wi))
    elif drawn:
        res = "D"

    labels, ids = [], []
    for s in sides:
        people = [(n, sl) for n, sl in s if not (sl and sl in teams)]
        team = [n for n, sl in s if sl and sl in teams]
        bits = ["{%s}" % sl if sl else n for n, sl in people]
        if team and bits:
            label = f"{' & '.join(team)} ({join_names(bits)})"
        else:
            label = join_names(team + bits)
        labels.append(label)
        ids.append([sl for _, sl in people if sl])

    belts = [_belt(t[0]) for t in tn("belt")]
    stips = [t[0] for t in tn("stipulation")]
    tours = sorted((t[0] for t in tn("tournament")), key=len, reverse=True)
    mtype = " · ".join(x for x in [
        clean(inter).title() if inter else "",
        ", ".join(s.title() for s in stips),
        tours[0].title() if tours and not tours[0].isdigit() else "",
    ] if x)
    m = {"type": mtype, "title": " & ".join(b[0] for b in belts) or None, "res": res,
         "sides": labels, "ids": ids}
    method = ", ".join(t[0] for t in tn("method"))
    if method:
        m["method"] = method
    if any(b[1] for b in belts) and res == "W":
        m["tc"] = True
    return m


def event_meta(p: dict, terms: dict) -> dict | None:
    shows = [terms.get("show", {}).get(str(i), ["?", "?"])[0] for i in p.get("show", [])]
    low = [s.lower() for s in shows]
    if not shows or any(s in EXCLUDED_SHOWS for s in low):
        return None
    date = p["date"][:10]
    year = date[:4]
    ep = next((terms["episode"][str(i)][0] for i in p.get("episode", []) if str(i) in terms.get("episode", {})), None)
    weekly = next((WEEKLY[s] for s in low if s in WEEKLY), None)
    special = [s for s, l in zip(shows, low) if l not in WEEKLY and l not in GENERIC]
    if "zero hour" in low:
        base = special[0] if special else (weekly or "AEW")
        name, cat, typ = f"AEW {base} {year}: Zero Hour", "Pre-show", "Online Stream"
    elif "ppv" in low:
        base = special[0] if special else "PPV"
        name, cat, typ = f"AEW {base} {year}", "PPV", "Pay Per View"
    elif weekly:
        name = f"AEW {weekly}" + (f" #{ep}" if ep else "") + (f": {special[0]}" if special else "")
        cat, typ = weekly, "TV-Show"
    elif "house rules" in low:
        name, cat, typ = f"AEW House Rules", "House Show", "House Show"
    else:
        name, cat, typ = f"AEW {special[0] if special else 'Special'}", "Special", None
    return {"id": f"{date}-{slugify(name)}", "name": name, "date": date, "type": typ, "cat": cat}


def build_events(posts: list[dict], terms: dict, teams: list[str]) -> tuple[list[dict], dict]:
    team_set = set(teams)
    names: dict[str, str] = {}
    events: dict[str, dict] = {}
    order: dict[str, list] = {}
    for p in sorted(posts, key=lambda p: (p["date"], p["id"])):
        meta = event_meta(p, terms)
        if not meta:
            continue
        ev = events.setdefault(meta["id"], {**meta, "venue": None, "loc": None, "matches": [], "src": "aewresults"})
        pos = min((ORDER.get(terms["event"][str(i)][0].lower(), 1) for i in p.get("event", [])
                   if str(i) in terms.get("event", {})), default=1)
        order.setdefault(meta["id"], []).append((pos, p["id"], post_to_match(p, terms, team_set, names)))
    for eid, ms in order.items():
        events[eid]["matches"] = [m for _, _, m in sorted(ms, key=lambda x: (x[0], x[1]))]
    return list(events.values()), names
