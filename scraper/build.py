"""Turn the downloaded sources into the small JSON files the website reads."""
from __future__ import annotations

import json
import re
import shutil
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import aew_archive, aew_parse, aewmusic, aewresults, crosscheck, moderation, segments, theme_book, wiki
from .common import category, norm_name, slugify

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
    people = _load(SRC / "wiki_people.json", {})
    wevents, wnames = wiki.build_ppv_events(rows, pages, wiki.make_slug_of(names, overrides, people))
    for k, v in wnames.items():
        names.setdefault(k, v)

    slug_of = wiki.make_slug_of(names, overrides, people)
    titles = {}
    pages = _load(SRC / "wiki_title_pages.json", {})
    for page in wiki.TITLE_PAGES:  # pages also holds redirect targets; use each title once
        text = pages.get(page)
        reigns = wiki.parse_title_history(text, slug_of, names) if text else []
        name = wiki.title_name(page)
        if reigns and not any(r == reigns for r in titles.values()):
            titles[name] = reigns
    # ROH champions: labelled when they're on AEW shows, but no ROH title pages here
    ROH_CURRENT.clear()
    for page in wiki.ROH_TITLE_PAGES:
        text = pages.get(page)
        reigns = wiki.parse_title_history(text, slug_of, names) if text else []
        cur = reigns[-1] if reigns else None
        if cur and not cur.get("vacant") and not cur.get("end") and cur.get("ids"):
            ROH_CURRENT[wiki.champion_label(page)] = cur["ids"]

    # ---- AEW's own results articles (every TV show since Oct 2019)
    known = {n: k for k, n in names.items()}
    for r in _load(SRC / "aew_roster.json", []):
        n = r["name"]
        hit = next((c for c in (f"{n} (wrestler)", f"{n} (professional wrestler)", n) if wiki.is_person(people.get(c))), None)
        known.setdefault(n, overrides.get(n) or (slug_of(hit, n) if hit else None) or known.get(n) or slugify(n))
    for k, v in overrides.items():
        known.setdefault(k, v)
    team_names = [m_t[0] for e in wevents for m in e["matches"] for m_t in m.get("teams", [])]
    finder = aew_parse.Names(known, team_names)
    aew_people: dict[str, str] = {}
    wiki_dates = {(e["date"], e["cat"]) for e in wevents if e["matches"]}
    aew_events = []
    wiki_series = {(e["date"], wiki.series_name(e["name"]).lower()) for e in wevents if e["matches"]}
    # recaps that don't say which weekly show they were ("A Tribute to PAC: Show Recap"): the same
    # night's preview article usually does ("AEW Dynamite Preview: A Tribute to PAC")
    previews = {}
    for a_ in _load(SRC / "aew_articles_index.json", {}).values():
        if re.search(r"(?i)\bpreview\b", a_["title"]):
            nm, c_ = aew_parse.show_of(re.sub(r"(?i)\s*preview\b.*?(?=:|$)", "", a_["title"]))
            if c_ not in ("Special", "PPV"):
                previews.setdefault(a_["date"], []).append((a_["title"].lower(), nm, c_))
    ANNOUNCED.update(found=[], names=finder, people=aew_people)
    announced = []  # matches AEW has officially announced for coming shows
    soon = (date.fromisoformat(today) - timedelta(days=45)).isoformat()
    for path in sorted((SRC / "aew_articles").glob("*.json")):
        art = json.loads(path.read_text(encoding="utf-8"))
        if art.get("date", "") >= soon:
            if sg := segments.announcements(art, finder, aew_people):
                ANNOUNCED["found"].append(sg)
            for c in aew_parse.card_announcements(art, finder, aew_people):
                if (c["date"] or today) >= today:
                    announced.append({**c, "art": art.get("id")})
        if not aew_archive.is_results(art):
            continue  # previews and news: only their announced cards are used
        ev = aew_parse.parse_article(art, finder, aew_people)
        if not ev or ev["date"] > today:
            continue
        near = {(date.fromisoformat(ev["date"]) + timedelta(days=k)).isoformat() for k in (-1, 0, 1)}
        if ev["cat"] == "PPV" and any(d in near and c == "PPV" for d, c in wiki_dates):
            continue  # Wikipedia's PPV tables are more detailed (AEW's article can be dated a day off)
        if (ev["date"], wiki.series_name(ev["name"]).lower()) in wiki_series:
            continue  # the same show is already in from Wikipedia
        if ev["cat"] == "Special":
            key = re.sub(r"^aew\s+", "", ev["name"].lower())
            hit = next((p_ for d_ in (ev["date"], (date.fromisoformat(ev["date"]) - timedelta(days=1)).isoformat())
                        for p_ in previews.get(d_, []) if key and key in p_[0]), None)
            if hit:
                ev["cat"] = hit[2]
                ev["name"] = f"AEW {hit[2]}: {ev['name'][4:] if ev['name'].startswith('AEW ') else ev['name']}"
                ev["id"] = f"{ev['date']}-{slugify(ev['name'])}"
        aew_events.append(ev)
    # shows no source covers, entered by hand from a cited source (data/manual_events.json)
    for ev in _load(ROOT / "data" / "manual_events.json", []):
        ev = {k: v for k, v in ev.items() if not k.startswith("_")}
        if not any(x["date"] == ev["date"] and x["cat"] == ev["cat"] for x in aew_events):
            aew_events.append({**ev, "src": "manual"})
    CHECK_LOG.clear()
    botb = "".join(_load(SRC / "wiki_botb.json", {}).values())
    if botb:
        specials, bnames = wiki.build_botb_events(botb, slug_of)
        for k, v in bnames.items():
            names.setdefault(k, v)
        expand_team_ids(specials)
        expand_team_ids(aew_events)
        aew_events += crosscheck.split_botb(aew_events, specials, names, CHECK_LOG)
    drop_title_people(aew_events)
    # ---- check every weekly show against the second source
    theirs = crosscheck.load(finder, aew_people, aew_parse._ident)
    if theirs:
        expand_team_ids(aew_events)
        expand_team_ids([{"matches": ms} for ms in theirs.values()])
        drop_preview_leftovers(aew_events)
        seen = Counter(i for e in aew_events for m in e["matches"] for s in m["ids"] for i in s)
        known_ids = {i for i in seen if i not in aew_people or seen[i] >= 4}
        aew_events += crosscheck.apply(aew_events, theirs, {**aew_people, **names}, known_ids, CHECK_LOG)
        expand_team_ids(aew_events)
        crosscheck.drop_repeats(aew_events, CHECK_LOG)
    for k, v in aew_people.items():
        names.setdefault(k, v)
    seen_ids = {e["id"] for e in events}
    for ev in aew_events:
        if ev["id"] not in seen_ids:
            seen_ids.add(ev["id"])
            events.append(ev)

    have = {(e["date"], e["cat"]) for e in events}
    past, upcoming = [], []
    for e in wevents:
        done = e["matches"] and all(m["res"] in ("W", "D") for m in e["matches"])
        if e["date"] < today or (e["date"] == today and done):
            if (e["date"], e["cat"]) not in have and e["matches"]:
                past.append(e)  # aewresults hasn't caught up yet
        else:
            upcoming.append(e)
    return events + past, upcoming, names, titles, announced


def expand_team_ids(events: list[dict]):
    """A team written without its members ("The Young Bucks") becomes the wrestlers, so their records,
    title reigns and timelines see the match."""
    tm = _load(ROOT / "data" / "team_members.json", {})
    for e in events:
        for m in e["matches"]:
            for k, side in enumerate(m["ids"]):
                if not any(i in tm for i in side):
                    continue
                new = []
                for i in side:
                    for x in tm.get(i, [i]):
                        if x not in new:
                            new.append(x)
                m["ids"][k] = new
                lab = m["sides"][k]
                for i in side:
                    if i in tm:
                        inner = " & ".join("{%s}" % x for x in tm[i])
                        lab = lab.replace("{%s}" % i, inner)
                m["sides"][k] = lab


BARE = {  # names printed on a card without a link -> wrestler
    "trent": "trent-beretta", "trent?": "trent-beretta", "jericho": "chris-jericho", "cope": "edge", "kaun": "bishop-kaun",
    "el hijo del vikingo": "el-hijo-del-vikingo", "q. t. marshall": "q-t-marshall", "mjf": "maxwell-jacob-friedman",
    "ross": "ross-von-erich", "brother zay": "isiah-kassidy", "charlette": "charlotte-renegade", "tatevik": "tatevik-hunanyan",
    "andrade el ídolo": "andrade-el-idolo", "kyle o'reilly": "kyle-oreilly", "jake doyle": "jake-something",
}
SINGLE_NAMES = {n.lower(): (slugify(n), n) for n in (
    "Gravity", "VertVixen", "AZM", "BEEF", "Rugido", "Metalik", "Hazuki", "Templario", "Shanna", "B3CCA", "Sonico", "Ivelisse",
    "Esfinge", "Zeuxis", "LSG", "GPA", "Vipress", "Rina", "Mazzerati", "Frescomatic", "KM", "Koguma", "Cheeseburger", "Karisma",
    "Pirata de la Muerte", "Gurv", "Parviz", "Goldy")}


def link_bare_names(events: list[dict]) -> None:
    """Names a card printed without a link still belong to somebody: link them, so the match counts for them."""
    full = {}
    for e in events:
        for m in e["matches"]:
            for ids in m["ids"]:
                for i in ids:
                    full.setdefault(i.replace("-", " "), i)
    for e in events:
        for m in e["matches"]:
            taken = {i for ids in m["ids"] for i in ids} | {i for g in m.get("mgr_ids") or [] for i in (g if isinstance(g, list) else [g])}
            for n, ids in enumerate(m["ids"]):
                s = m["sides"][n]
                s = re.sub(r"(\{brian-pillman\})\s*(?:,|&)\s*Jr\b\.?\)?", r"\1", s)
                s = re.sub(r"\bTBS\s*(?:&|,)\s*", "", s)
                if "Von Erichs" in s and "q-t-marshall" in ids:  # Marshall Von Erich
                    s, ids[ids.index("q-t-marshall")] = s.replace("{q-t-marshall}", "{marshall-von-erich}"), "marshall-von-erich"
                if "matt" in ids:  # "The Hardys (Matt & Jeff)", "The Young Bucks (Matt & Nick Jackson)"
                    who = "matthew-jackson" if "nicholas-jackson" in ids else "matt-hardy"
                    s = s.replace("{matt}", "{%s}" % who)
                    ids[ids.index("matt")] = who
                if "Hardys" in s and "jeff-hardy" not in ids and re.search(r"\bJeff\b", s):
                    s = re.sub(r"\bJeff\b", "{jeff-hardy}", s, count=1)
                    ids.append("jeff-hardy")
                for piece in re.split(r"(?:\([cC]\)|\{[^}]*\}|[(),&]|\band\b|\bvs\b)", s):
                    t = piece.strip()
                    key = t.lower().replace("’", "'")
                    i = BARE.get(key) or (SINGLE_NAMES.get(key) or [None])[0]
                    if not i and " " in t:
                        i = full.get(slugify(t).replace("-", " "))
                    if not i or i in taken or i in ("the-young-bucks",):
                        continue
                    s = re.sub(r"(?<![\w{])" + re.escape(t) + r"(?![\w}])", "{" + i + "}", s, count=1)
                    ids.append(i)
                    taken.add(i)
                if len(set(ids)) < len(ids):  # "Matt & Nick Jackson, Nick & Matt Jackson"
                    for i in {x for x in ids if ids.count(x) > 1}:
                        a, b = s.split("{" + i + "}", 1) if "{" + i + "}" in s else (s, "")
                        s = a + "{" + i + "}" + re.sub(r"\s*(?:,|&)?\s*\{%s\}" % re.escape(i), "", b) if b or s != a else s
                    ids[:] = list(dict.fromkeys(ids))
                m["sides"][n] = s + ")" * max(0, s.count("(") - s.count(")"))


def drop_title_people(events: list[dict]) -> None:
    """"TBS Champion & Mercedes Moné" is one wrestler: a title read as a partner is taken out."""
    for e in events:
        for m in e["matches"]:
            for n, ids in enumerate(m["ids"]):
                for x in [i for i in ids if re.search(r"-champion(?:ship)?$", i)]:
                    if len(ids) > 1:
                        ids.remove(x)
                        m["sides"][n] = re.sub(r"\{%s\}\s*(?:&|,)\s*" % re.escape(x), "", m["sides"][n])


def drop_preview_leftovers(events: list[dict]):
    """A results article that ends with a plug for the next show ("Next week on Dynamite: ...") leaves
    matches with no winner. If the same pairing is on a show within the next 8 days, it was a preview."""
    def sig(m):
        return frozenset(frozenset(s) for s in m["ids"] if s)
    by_date = sorted(events, key=lambda e: e["date"])
    for i, e in enumerate(by_date):
        loose = [m for m in e["matches"] if m["res"] not in ("W", "D") and sum(map(len, m["ids"])) >= 2]
        if not loose:
            continue
        end = (date.fromisoformat(e["date"]) + timedelta(days=8)).isoformat()
        later = {sig(m) for f in by_date[i + 1:] if f["date"] <= end for m in f["matches"] if m["res"] in ("W", "D")}
        keep = [m for m in e["matches"] if not (m in loose and sig(m) in later)]
        if len(keep) != len(e["matches"]):
            print("dropped preview matches:", e["id"], len(e["matches"]) - len(keep))
            e["matches"] = keep


TITLE_KEYS = [  # (title name in titles.json, must contain, must not contain)
    ("AEW Women's World Tag Team Title", ["women", "tag"], []),
    ("AEW World Tag Team Title", ["tag team"], ["women"]),
    ("AEW World Trios Title", ["trios"], []),
    ("AEW Women's World Title", ["women", "world"], ["tag"]),
    ("AEW TNT Title", ["tnt"], []),
    ("AEW TBS Title", ["tbs"], []),
    ("AEW International Title", ["international"], []),
    ("AEW Continental Title", ["continental"], []),
    ("AEW National Title", ["national"], []),
    ("AEW Unified Title", ["unified"], []),
    ("AEW World Title", ["world"], ["women", "tag", "trios"]),
]
NOT_AEW_TITLE = re.compile(r"(?i)\b(roh|njpw|iwgp|cmll|nwa|tna|ftw|aaa|wwe|eliminator|contender|contendership|"
                           r"number one|#1|qualif|league match|block match)\b")


def _title_name(text: str) -> str | None:
    text = text.lower().replace("’", "'").replace("all-atlantic", "international")
    if not re.search(r"championship|title", text) or NOT_AEW_TITLE.search(text):
        return None
    for name, need, avoid in TITLE_KEYS:
        if all(n in text for n in need) and not any(a in text for a in avoid):
            return name
    return None


def titles_of_match(m: dict) -> list[str]:
    """Every AEW title on the line in a match (a unification match can have several)."""
    whole = f"{m.get('title') or ''} {m.get('type') or ''}".lower().replace("’", "'")
    if not re.search(r"championship|title", whole):
        return []
    if re.search(r"(?i)for an? [\w' ]*(?:championship|title) (?:match|shot|opportunity)|title shot|"
                 r"(?:championship|title) (?:match|shot|opportunity) (?:at|on)\b|eliminator|contender|qualif", whole):
        return []  # a battle royal or tournament for a future title shot
    out = []
    if m.get("title"):
        for piece in re.split(r"\s+&\s+|\s+and\s+(?=aew\b)", m["title"]):
            n = _title_name(piece)
            if n and n not in out:
                out.append(n)
        if out:
            return out
    n = _title_name(whole)
    return [n] if n else []


def title_of_match(m: dict) -> str | None:
    t = titles_of_match(m)
    return t[0] if t else None


def check_reigns_against_results(titles: dict, events: list[dict], names: dict) -> list[str]:
    """A reign that starts at a title match whose recorded winner is someone else (Wikipedia's champions
    list updated early or wrongly, or a moderator call): the match result wins."""
    fixed = []
    won = defaultdict(list)  # (title, date) -> winning sides
    for e in events:
        for m in e["matches"]:
            for name in titles_of_match(m):
                if m["res"] == "W" and not m.get("inferred") and m["ids"] and m["ids"][0]:
                    won[(name, e["date"])].append((m["ids"][0], m["sides"][0]))
    for name, reigns in titles.items():
        for r in reigns:
            if r.get("vacant") or not r.get("ids"):
                continue
            hits = won.get((name, r["date"]))
            same_night = [x for x in reigns if x["date"] == r["date"] and x.get("ids")]
            if len(same_night) > 1:
                continue  # two changes that night (a cash-in): each winner has their own reign
            if hits and not any(set(r["ids"]) & set(ids) for ids, _ in hits):
                ids, label = hits[-1]
                fixed.append(f"{name} {r['date']}: {r['label']} -> {label}")
                r["ids"], r["label"] = list(ids), re.sub(r"\s*\(c\)", "", label)
                r["checked"] = "result"
    return fixed


def fix_inferred_title_results(titles: dict, events: list[dict]) -> list[str]:
    """A winner read from a recap's prose ("...and pinned Deeb!") can be wrong. In a title match where the
    title didn't change hands, the champion won (or kept it on a DQ/count-out): put them first."""
    fixed = []
    for e in events:
        ed = date.fromisoformat(e["date"])
        for m in e["matches"]:
            if m["res"] != "W" or not m.get("inferred") or m.get("mod"):
                continue
            for name in titles_of_match(m):
                reigns = titles.get(name) or []
                if any(abs((date.fromisoformat(r["date"]) - ed).days) <= 1 for r in reigns):
                    break  # the title changed hands around then: leave it
                held = [r for r in reigns if r["date"] <= e["date"]]
                cur = held[-1] if held else None
                if not cur or cur.get("vacant") or not cur.get("ids"):
                    break
                champ = next((k for k, s_ in enumerate(m["ids"]) if set(cur["ids"]) & set(s_)), None)
                if champ in (None, 0):
                    break
                order = [champ] + [k for k in range(len(m["sides"])) if k != champ]
                for f in ("sides", "ids", "mgr", "mgr_ids", "teams"):
                    if isinstance(m.get(f), list) and len(m[f]) == len(order):
                        m[f] = [m[f][k] for k in order]
                m["checked"] = "title"
                fixed.append(f"{e['id']}: {name} -> {m['sides'][0]}")
                break
    return fixed


ROH_CURRENT: dict[str, list[str]] = {}
ANNOUNCED: dict = {}  # promos and appearances for coming shows, with the name finder that read them
CHECK_LOG: list[list] = []  # what the second source confirmed, corrected, filled in or added


def _fits(r: dict, side: set) -> bool:
    """Is this match side the reign's champion(s)? Teams may be listed with a manager or a name the
    results couldn't link ("Adam Page & Brodido ({bandido} & {brody-king})")."""
    ids = set(r["ids"])
    if ids == side or (len(ids) > 1 and ids <= side):
        return True
    return len(ids) > 1 and len(ids & side) >= len(ids) - 1 and len(ids & side) >= 2 and side <= ids


def _fill_title_changes(out: dict, events: list[dict]):
    """Every reign should begin with a title match. When the results don't tag that match as a title
    match, find it (the new champion beating the old one that night); failing that, list the change
    from Wikipedia's reign table so the history isn't missing it."""
    by_date = defaultdict(list)
    for e in events:
        by_date[e["date"]].append(e)
    for name, t in out.items():
        reigns, ms = t["reigns"], t["matches"]
        for k, r in enumerate(reigns):
            if r.get("vacant") or not r.get("ids"):
                continue
            rd = date.fromisoformat(r["date"])
            near = [(rd + timedelta(days=x)).isoformat() for x in (0, -1, 1)]
            if any(m["res"] in ("new", "won") and m["date"] in near and _fits(r, set(m["winner"]))
                   for m in ms):
                continue
            prev = None if r.get("interim") else next((x for x in reversed(reigns[:k]) if not x.get("interim")), None)
            prev_ids = set(prev["ids"]) if prev and not prev.get("vacant") else set()
            if prev_ids == set(r["ids"]):
                continue  # an interim champion becoming the undisputed one: the same holder
            found = None
            for d in near:
                for e in by_date.get(d, []):
                    for i, m in enumerate(e["matches"]):
                        sides = [set(x) for x in m["ids"]]
                        win = next((j for j, s_ in enumerate(sides) if s_ and _fits(r, s_)), None)
                        if win is None or (m["res"] == "W" and win != 0 and not m.get("inferred")):
                            continue
                        if prev_ids and not any(prev_ids & s_ for j, s_ in enumerate(sides) if j != win):
                            continue
                        if not prev_ids and not re.search(r"(?i)title|championship|final", f"{m.get('title') or ''} {m.get('type') or ''}"):
                            continue
                        found = (e, i, m, win)
                        break
                    if found:
                        break
                if found:
                    break
            if found:
                e, i, m, win = found
                ms[:] = [x for x in ms if not (x["e"] == e["id"] and x["i"] == i)]
                champ_side = next((j for j, s_ in enumerate(m["ids"]) if prev_ids & set(s_)), None)
                ms.append({"date": e["date"], "e": e["id"], "i": i, "event": e["name"],
                           "champ": m["ids"][champ_side] if champ_side is not None else [],
                           "chall": [x for j, x in enumerate(m["ids"]) if j != champ_side and x],
                           "winner": m["ids"][win], "res": "new" if prev_ids else "won", "sides": m["sides"]})
            else:
                shows = [e for e in by_date.get(r["date"], []) if e["cat"] != "Pre-show"] or by_date.get(r["date"], [])
                ev = shows[0] if shows else None
                ms.append({"date": r["date"], "e": ev["id"] if ev else None, "i": None,
                           "event": ev["name"] if ev else f"AEW {r.get('event') or ''}".strip(),
                           "champ": sorted(prev_ids), "chall": [], "winner": list(r["ids"]),
                           "res": "new" if prev_ids else "won",
                           "sides": [r["label"]], "wiki": True})


def build_title_timelines(titles: dict, events: list[dict]) -> dict:
    """Per championship: every reign (Wikipedia) and every title match (results): who held it going in,
    who challenged, and whether it changed hands."""
    out = {}
    for name, reigns in titles.items():
        out[name] = {"name": name, "reigns": [], "matches": []}
        for r in reigns:
            out[name]["reigns"].append({k: r.get(k) for k in ("n", "label", "ids", "date", "end", "event", "vacant", "interim")})
    for e in events:
        ed = date.fromisoformat(e["date"])
        for i, m in enumerate(e["matches"]):
          for name in titles_of_match(m):
            if name not in out or not any(m["ids"]):
                continue
            reigns = out[name]["reigns"]
            sides = [set(s) for s in m["ids"]]
            # a reign that began at this match (dates can be a day apart between sources)
            fits = _fits
            cands = [k for k, r in enumerate(reigns) if not r.get("vacant") and r.get("ids")
                     and abs((date.fromisoformat(r["date"]) - ed).days) <= 1 and any(fits(r, s_) for s_ in sides)]
            if m["res"] == "W" and len(cands) > 1:  # two changes that night (a cash-in): the one this winner began
                cands = [k for k in cands if fits(reigns[k], sides[0])] or cands
            started = reigns[cands[0]] if cands else None
            # the champion going in: the reign before the one that began here, else the one in force
            if started:
                # the champion going in: the last lineal reign before it (an interim holder isn't the champion)
                holder = None if started.get("interim") else next(
                    (r for r in reversed(reigns[:cands[0]]) if not r.get("interim")), None)
            else:
                before = [r for r in reigns if r["date"] <= e["date"]]
                holder = before[-1] if before else None
            hold_ids = set(holder["ids"]) if holder and not holder.get("vacant") else set()
            champ_side = next((k for k, side in enumerate(sides) if hold_ids & side), None)
            if champ_side is None and not started:
                # the champion isn't in it: an eliminator, a qualifier or a tournament match for a vacant title
                continue
            winner = m["ids"][0] if m["res"] == "W" else []
            if started:
                win_side = next(k for k, s in enumerate(sides) if _fits(started, s))
                winner = m["ids"][win_side]
                outcome = "new" if hold_ids else "won"
                if started.get("interim"):
                    outcome = "won"  # an interim title: nobody lost the real one
            elif m["res"] == "W" and not m.get("inferred") and champ_side != 0:
                outcome = "new"  # a clear result the title lists haven't caught up with yet
            elif m["res"] == "D":
                outcome = "draw"
            else:
                outcome = "retained"  # the title didn't change hands (a win, a DQ/count-out or a no contest)
                winner = m["ids"][champ_side] if m["res"] != "W" or m.get("inferred") else winner
            out[name]["matches"].append({
                "date": e["date"], "e": e["id"], "i": i, "event": e["name"],
                "champ": m["ids"][champ_side] if champ_side is not None else [],
                "chall": [side for k, side in enumerate(m["ids"]) if k != champ_side],
                "chl": [re.sub(r"<!--.*?-->|\s*\((?:NJPW|ROH|CMLL|AAA|TNA|WWE|Stardom)\)", "", lab).strip()
                        for k, lab in enumerate(m["sides"]) if k != champ_side],
                "winner": winner, "res": outcome,
                "sides": m["sides"],
            })
    _fill_title_changes(out, events)
    for t in out.values():
        t["matches"].sort(key=lambda x: (x["date"], x["e"] or "", x["i"] if x["i"] is not None else 99))
        cur = t["reigns"][-1] if t["reigns"] else None
        t["current"] = cur if cur and not cur.get("end") and not cur.get("vacant") else None
        t["first"] = t["reigns"][0]["date"] if t["reigns"] else None
    return out


def rivalry_tables(meet: dict, upcoming_pairs: dict, today: str):
    """From head-to-head meetings: greatest rivals (by volume; singles count double) and active feuds
    (repeat meetings recently, or a rematch already booked). Pairs that come from the same matches
    (e.g. a 3-on-3 series) are merged into one group feud."""
    from datetime import date as _d, timedelta
    t = _d.fromisoformat(today)
    recent = (t - timedelta(days=150)).isoformat()
    year = (t - timedelta(days=365)).isoformat()
    rivals, groups = defaultdict(list), {}
    for (a, b), ms in meet.items():
        ms = sorted(ms, reverse=True)
        n = len(ms)
        singles = sum(1 for x in ms if x[2])
        rec_ = [sum(1 for x in ms if x[1] == c) for c in "WLD"]
        last = ms[0][0]
        rivals[a].append({"id": b, "n": n, "singles": singles, "rec": rec_, "last": last, "score": n + singles})
        rec_ms = [x for x in ms if x[0] >= recent]
        n_year = sum(1 for x in ms if x[0] >= year)
        nxt = upcoming_pairs.get((a, b))
        if not ((len(rec_ms) >= 2) or (rec_ms and n_year >= 2) or (nxt and n >= 1)):
            continue
        si, sj = ms[0][5], ms[0][6]
        if si > sj:
            continue  # handled from the other side
        sig = (tuple((x[3], x[4]) for x in (rec_ms or ms[:1])), si, sj, (nxt or {}).get("id"))
        g = groups.setdefault(sig, {"A": [], "B": [], "n": n, "recent": len(rec_ms), "rec": rec_, "last": last,
                                    "next": nxt, "singles": singles,
                                    "m": [[x[3], x[4], x[1]] for x in ms[:6]]})
        if a not in g["A"]:
            g["A"].append(a)
        if b not in g["B"]:
            g["B"].append(b)
    feuds = []
    for g in groups.values():
        size = max(len(g["A"]), len(g["B"]))
        g["heat"] = round(g["recent"] * 3 + g["singles"] / size + (4 if g["next"] else 0) + min(g["n"], 6) * 0.5, 1)
        feuds.append(g)
    # drop a pair feud when the same people are already a bigger group feud over the same matches
    feuds.sort(key=lambda f: (-len(f["A"]) - len(f["B"]), -f["heat"]))
    kept, seen = [], set()
    for f in feuds:
        pairs = {(x, y) for x in f["A"] for y in f["B"]}
        sig = tuple(tuple(m[:2]) for m in f["m"][: f["recent"] or 1])
        if all((p_, sig) in seen for p_ in pairs):
            continue
        seen.update((p_, sig) for p_ in pairs)
        kept.append(f)
    kept.sort(key=lambda f: (-f["heat"], f["last"]))
    for a in rivals:
        rivals[a].sort(key=lambda r: (-r["score"], r["last"]))
    return rivals, kept


def team_key(name: str) -> str:
    return slugify(re.sub(r"(?i)^the\s+", "", name))


def attach_posters(events: list[dict]):
    """Header graphic for each show from AEW's event pages (they only exist for recent/upcoming shows)."""
    arch = [a for a in _load(SRC / "aew_event_archive.json", {}).values() if a and a.get("poster")]
    shared = {u for u, c in Counter(a["poster"] for a in arch).items() if c >= 3}  # generic AEW graphic, not show art
    arch = [a for a in arch if a["poster"] not in shared]
    by_date = defaultdict(list)
    for a in arch + _load(SRC / "aew_events.json", []):
        if a.get("poster") and a.get("date"):
            by_date[a["date"]].append(a)
    for e in events:
        cands = by_date.get(e["date"], [])
        if not cands:
            continue
        words = set(re.findall(r"[a-z]+", e["name"].lower())) - {"aew", "zero", "hour", "the"}
        best = max(cands, key=lambda a: len(words & set(re.findall(r"[a-z]+", a["name"].lower()))))
        e["poster"] = best["poster"]
        e["aew_url"] = best.get("url")


def attach_logos(events: list[dict]):
    """Show logo: AEW's own show art for Dynamite/Collision, otherwise a free logo from Wikimedia Commons."""
    art = _load(SRC / "aew_show_art.json", {})
    commons = _load(SRC / "logos_commons.json", {})
    shows = _load(SRC / "aew_show_pages.json", {})
    pal = _load(SRC / "art_colors.json", {})
    series = _load(SRC / "wiki_series_logos.json", {})
    cleaned = _load(SRC / "logo_files.json", {})
    for e in events:
        sh = shows.get(e["cat"]) or next((shows[k] for k in shows if k in e.get("name", "")), None)
        if sh:  # weekly show: its own logo, banner and colours
            if sh.get("logo"):
                e["logo"] = sh["logo"]
            if sh.get("bg"):
                e["banner"] = sh["bg"]
            if sh.get("colors"):
                e["accent"] = sh["colors"][0]
        if e.get("poster") and pal.get(e["poster"]) and not (sh and sh.get("colors")):
            e["accent"] = pal[e["poster"]][0]  # PPVs and specials take their colours from their poster
        if not e.get("logo"):
            key = e["cat"] if e["cat"] in wiki.SHOW_ARTICLES else re.sub(r"^AEW\s+|\s+\d{4}(:.*)?$", "", e["name"])
            logo = art.get(f"AEW {key}") if key in ("Dynamite", "Collision") else None
            logo = logo or commons.get(key)
            if not logo and e["cat"] not in shows:  # PPVs and specials: the series' logo, any year
                sname = wiki.series_name(e["name"]).lower()
                hit = max((k for k in series if sname == k.lower() or sname.startswith(k.lower() + " ")), key=len, default=None)
                logo = series.get(hit) if hit else None
            if logo:
                e["logo"] = logo
        if cleaned:  # use the cleaned-up copy (transparent, trimmed, one size); never a poster
            ckey = e["cat"] if e["cat"] in cleaned and e["cat"] in WEEKLY_LOGO_KEYS else None
            if not ckey:
                sname = wiki.series_name(e["name"]).lower()
                ckey = max((k for k in cleaned if k not in WEEKLY_LOGO_KEYS and (sname == k.lower() or sname.startswith(k.lower() + " "))),
                           key=len, default=None)
            f = (cleaned.get(ckey) or {}).get("file") if ckey else None
            if f and not (ROOT / "docs" / f).exists():
                f = None
            if f:
                e["logo"] = f
            else:
                e.pop("logo", None)


WEEKLY_LOGO_KEYS = ("Dynamite", "Collision", "Rampage", "Dark", "Elevation", "Battle of the Belts")


SHOW_HOURS = {"Dynamite": 2, "Collision": 2, "Rampage": 1, "Elevation": 1, "Dark": 1, "Battle of the Belts": 1}


def show_schedule(aew_events: list[dict], cards: list[dict], previous: dict) -> dict:
    """Air times for the live-update workflow: AEW's own schedule (so moved shows are followed),
    Wikipedia's PPV cards as a fallback, and anything from the last two days kept so the
    after-show check still happens once a show drops off AEW's listings."""
    now = datetime.now(timezone.utc)
    shows = {}
    for p in previous.get("shows", []):
        if datetime.fromisoformat(p["start"]) > now - timedelta(days=2):
            shows[p["key"]] = p
    for c in cards:  # no air time on Wikipedia: assume 8pm Eastern, AEW's usual
        if c.get("date") and c["date"] >= (now - timedelta(days=1)).date().isoformat():
            start = datetime.fromisoformat(c["date"] + "T20:00").replace(tzinfo=ET).astimezone(timezone.utc)
            shows.setdefault(f"{c['date']}|{c['cat']}", {"key": f"{c['date']}|{c['cat']}", "name": c["name"],
                                                         "start": start.isoformat(timespec="minutes"), "guessed": True})
    for a in aew_events:
        if not a.get("start_utc") or not a.get("date"):
            continue
        start = datetime.fromisoformat(a["start_utc"].replace("Z", "+00:00")).astimezone(timezone.utc)
        cat = category(a["name"])
        key = f"{a['date']}|{'PPV' if cat in ('Special', 'PPV') else cat}"
        shows[key] = {"key": key, "name": a["name"], "start": start.isoformat(timespec="minutes")}
    for sh in shows.values():
        cat = category(sh["name"])
        n = sh["name"].lower()
        if "/" in n and "dynamite" in n and "collision" in n or "3-hour" in n or "three-hour" in n:
            hours, pre = 3, 0
        elif cat in SHOW_HOURS:
            hours, pre = SHOW_HOURS[cat], 0
        else:  # a PPV: about four hours, with an hour of Zero Hour before it
            hours, pre = 4, 1
        sh["hours"], sh["pre"] = hours, pre
    return {"shows": sorted(shows.values(), key=lambda x: x["start"])}


def build_all():
    now = datetime.now(timezone.utc).isoformat(timespec="minutes")
    today = datetime.now(ET).date().isoformat()
    events, upcoming_cards, names, titles, announced = collect_events(today)
    expand_team_ids(events)
    link_bare_names(events)
    for slug, nm in [*SINGLE_NAMES.values(), ("marshall-von-erich", "Marshall Von Erich"), ("ross-von-erich", "Ross Von Erich"),
                     ("el-hijo-del-vikingo", "El Hijo del Vikingo"), ("charlotte-renegade", "Charlotte Renegade")]:
        names.setdefault(slug, nm)
    names.update({"big-bill": "Big Bill", "powerhouse-hobbs": "Powerhouse Hobbs"})  # the names they used in AEW, not their article titles
    crosscheck.drop_repeats(events, CHECK_LOG)
    drop_preview_leftovers(events)
    moderation.apply(_load(ROOT / "docs" / "data" / "overrides.json", {}), events, upcoming_cards)
    for line in check_reigns_against_results(titles, events, names):
        print("title reign corrected from match result:", line)
    for line in fix_inferred_title_results(titles, events):
        print("auto-read winner corrected by title history:", line)
    events.sort(key=lambda e: (e["date"], e["id"]))
    attach_posters(events)
    attach_posters(upcoming_cards)
    attach_logos(events)
    attach_logos(upcoming_cards)

    # ---- Continental Classic: points and head-to-head grid per year (Wikipedia)
    cc_pages = _load(SRC / "wiki_cc_pages.json", {})
    if cc_pages:
        overrides_n = _load(ROOT / "data" / "name_overrides.json", {})
        people_n = _load(SRC / "wiki_people.json", {})
        slug_cc = wiki.make_slug_of(names, overrides_n, people_n)
        years = []
        for page, text in sorted(cc_pages.items()):
            ym = re.match(r"(\d{4}) Continental Classic", page)
            if not ym:
                continue
            try:
                t = wiki.parse_continental_classic(text, slug_cc)
            except Exception as err:  # one odd page shouldn't stop the build
                print("continental classic parse failed:", page, err)
                t = None
            if t and any(lg["rows"] for lg in t["leagues"]):
                years.append({"year": int(ym.group(1)), "page": page, **t})
        allt = {}
        for y in years:
            finish = {}
            for sm in y["semis"]:
                for i in sm["ids"]:
                    finish[i] = "Semifinal"
            if y.get("final"):
                for i in y["final"]["ids"]:
                    finish[i] = "Final"
            if y.get("winner"):
                finish[y["winner"]] = "Winner"
            for lg in y["leagues"]:
                for r in lg["rows"]:
                    a = allt.setdefault(r["id"], {"id": r["id"], "name": r["name"], "years": {}, "total": 0, "rec": [0, 0, 0], "wins": 0, "best": None})
                    a["years"][y["year"]] = r["pts"]
                    a["total"] += r["pts"] or 0
                    a["rec"] = [x + z for x, z in zip(a["rec"], r.get("rec") or [0, 0, 0])]
                    f = finish.get(r["id"]) or ("League" if not r.get("q") else "Qualified")
                    r["finish"] = f
                    rank = ["League", "Qualified", "Semifinal", "Final", "Winner"]
                    if a["best"] is None or rank.index(f) > rank.index(a["best"]):
                        a["best"] = f
                    a["wins"] += f == "Winner"
        logo_file = wiki._infobox_file(cc_pages.get(wiki.CC_MAIN, ""))
        _save(DATA / "cc.json", {"logo": f"https://en.wikipedia.org/wiki/Special:FilePath/{logo_file}?width=400" if logo_file else None,
                                 "years": sorted(years, key=lambda y: -y["year"]),
                                 "all": sorted(allt.values(), key=lambda a: (-a["total"], a["name"]))})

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
              "me": match_line(e["matches"][-1], names) if e["matches"] else None, "p": e.get("poster"), "lg": e.get("logo"), "ac": e.get("accent")}
             for e in reversed(events)]

    # ---- wrestler records
    rec = defaultdict(lambda: {"all": [0, 0, 0], "ppv": [0, 0, 0], "year": defaultdict(lambda: [0, 0, 0]),
                               "m": [], "opp": defaultdict(lambda: [0, 0, 0]), "tm": Counter(),
                               "first": None, "last": None, "teams": {}, "mgr_by": Counter(), "tl": []})
    meet = defaultdict(list)       # (a, b) wrestler pair -> [(date, code for a, singles, event id, idx)]
    together = defaultdict(list)   # (a, b) with a < b, same side -> [(date, code, event id, idx)]
    managed = defaultdict(list)    # (manager, wrestler) -> [date]
    tmeet = defaultdict(list)      # (team a, team b) -> same
    tms = defaultdict(lambda: {"names": Counter(), "members": Counter(), "sizes": Counter(), "rec": [0, 0, 0],
                               "m": [], "first": None, "last": None})
    mgr = defaultdict(lambda: {"n": 0, "rec": [0, 0, 0], "clients": Counter(), "m": [], "first": None, "last": None})
    tl_extra = defaultdict(list)  # timeline-only matches (auto-read or no result), kept out of records
    for e in events:
        ppv = e["cat"] == "PPV"
        y = e["date"][:4]
        for i, m in enumerate(e["matches"]):
            if m["res"] not in ("W", "D") or m.get("inferred"):
                # not counted in records, but still on each wrestler's timeline: auto-read results as w/l, no result as ?
                mg = (m.get("mgr_ids") or [])
                for si, side in enumerate(m.get("ids") or []):
                    code = ("w" if si == 0 else "l") if m["res"] == "W" else "?"
                    for wid in side:
                        tl_extra[wid].append([e["date"], e["id"], i, code, 1 if ppv else 0, title_of_match(m),
                                               [o for oi, other in enumerate(m["ids"]) if oi != si for o in other][:6],
                                               [x for x in side if x != wid][:5], (mg[si] if si < len(mg) else []) or []])
                continue  # results read from AEW's older play-by-play aren't counted until verified
            for tname, members in m.get("teams", []):
                si = next((k for k, side in enumerate(m["ids"]) if set(members) & set(side)), None)
                if si is not None:
                    tk = team_key(tname)
                    t = tms[tk]
                    slot, code = (2, "D") if m["res"] == "D" else ((0, "W") if si == 0 else (1, "L"))
                    t["names"][tname] += 1
                    t["members"].update(members)
                    t["sizes"][len(members)] += 1
                    t["rec"][slot] += 1
                    t["m"].append([e["id"], i, code])
                    t["first"] = t["first"] or e["date"]
                    t["last"] = e["date"]
                for wid in members:
                    t = rec[wid]["teams"].setdefault(tname, [0, e["date"], e["date"], []])
                    t[0] += 1
                    t[2] = e["date"]
                    t[3] = sorted(set(t[3]) | set(members) - {wid})
            for si, managers in enumerate(m.get("mgr_ids", [])):
                slot, code = (2, "D") if m["res"] == "D" else ((0, "W") if si == 0 else (1, "L"))
                for mid in managers:
                    g = mgr[mid]
                    g["n"] += 1
                    g["rec"][slot] += 1
                    g["clients"].update(m["ids"][si])
                    g["m"].append([e["id"], i, code])
                    g["first"] = g["first"] or e["date"]
                    g["last"] = e["date"]
                    for wid in m["ids"][si]:
                        rec[wid]["mgr_by"][mid] += 1
            singles = len(m["ids"]) == 2 and all(len(x) == 1 for x in m["ids"])
            for si, side in enumerate(m["ids"]):
                code = "D" if m["res"] == "D" else ("W" if si == 0 else "L")
                for x_ in side:
                    for y_ in side:
                        if x_ < y_:
                            together[(x_, y_)].append((e["date"], code, e["id"], i))
                for mid in (m.get("mgr_ids") or [[]] * len(m["ids"]))[si] if si < len(m.get("mgr_ids") or []) else []:
                    for x_ in side:
                        if mid != x_:
                            managed[(mid, x_)].append(e["date"])
            for si, side in enumerate(m["ids"]):
                for sj, other in enumerate(m["ids"]):
                    if si == sj:
                        continue
                    code = "D" if m["res"] == "D" else ("W" if si == 0 else "L" if sj == 0 else "-")
                    for a_ in side:
                        for b_ in other:
                            meet[(a_, b_)].append((e["date"], code, singles, e["id"], i, si, sj))
            side_teams = {}
            for tname, members in m.get("teams", []):
                k_ = next((k for k, side in enumerate(m["ids"]) if set(members) & set(side)), None)
                if k_ is not None:
                    side_teams.setdefault(k_, team_key(tname))
            for si, ta in side_teams.items():
                for sj, tb in side_teams.items():
                    if si != sj and ta != tb:
                        code = "D" if m["res"] == "D" else ("W" if si == 0 else "L" if sj == 0 else "-")
                        tmeet[(ta, tb)].append((e["date"], code, True, e["id"], i, si, sj))
            for si, side in enumerate(m["ids"]):
                slot, code = (2, "D") if m["res"] == "D" else ((0, "W") if si == 0 else (1, "L"))
                for wid in side:
                    r = rec[wid]
                    r["all"][slot] += 1
                    r["year"][y][slot] += 1
                    if ppv:
                        r["ppv"][slot] += 1
                    r["m"].append([e["id"], i, code])
                    mg = (m.get("mgr_ids") or [])
                    r["tl"].append([e["date"], e["id"], i, code, 1 if ppv else 0, title_of_match(m),
                                    [o for oi, other in enumerate(m["ids"]) if oi != si for o in other][:6],
                                    [x for x in side if x != wid][:5], (mg[si] if si < len(mg) else []) or []])
                    r["first"] = r["first"] or e["date"]
                    r["last"] = e["date"]
                    for oi, other in enumerate(m["ids"]):
                        if oi == si:
                            r["tm"].update(x for x in other if x != wid)
                        else:
                            for o in other:
                                r["opp"][o][slot] += 1

    reigns = defaultdict(list)
    for title, rs in titles.items():
        for r in rs:
            for wid in r["ids"]:
                reigns[wid].append({"title": title, "n": r["n"], "date": r["date"], "end": r.get("end"),
                                    "event": r["event"], "with": r["label"] if len(r["ids"]) > 1 else None})

    themes = _load(SRC / "fandom_themes.json", {})
    wdir = DATA / "w"
    if wdir.exists():
        shutil.rmtree(wdir)
    wrestlers = {}
    for wid in set(rec) | set(mgr):
        r, g = rec[wid], mgr.get(wid)
        nm = names.get(wid, wid)
        first = min(x for x in (r["first"], g and g["first"]) if x) if (r["first"] or g) else None
        last = max(x for x in (r["last"], g and g["last"]) if x) if (r["last"] or g) else None
        wrestlers[wid] = [nm, *r["all"], first, last]
        opp = sorted(r["opp"].items(), key=lambda kv: -sum(kv[1]))[:20]
        detail = {
            "id": wid, "name": nm, "all": r["all"], "ppv": r["ppv"],
            "year": dict(sorted(r["year"].items(), reverse=True)),
            "m": list(reversed(r["m"])),
            "opp": [[o, *v] for o, v in opp],
            "partners": [[p, c] for p, c in r["tm"].most_common(10)],
            "teams": sorted(([k, *v, team_key(k)] for k, v in r["teams"].items()), key=lambda t: t[2], reverse=True),
            "managers": [[p, c] for p, c in r["mgr_by"].most_common(8)],
            "reigns": sorted(reigns.get(wid, []), key=lambda x: x["date"], reverse=True),
            # match-by-match for the timeline: [date, event, match #, W/L/D, PPV?, title, opponents, partners, managers]
            "tl": sorted(r["tl"] + tl_extra.get(wid, []), key=lambda t: (t[0], t[1], t[2])),
        }
        if g:
            detail["managed"] = {"n": g["n"], "rec": g["rec"], "clients": [[c, k] for c, k in g["clients"].most_common(15)],
                                 "m": list(reversed(g["m"]))}
        _save(wdir / f"{wid}.json", detail)
    for wid, rs in reigns.items():  # champions with no PPV matches still get a page
        if wid not in wrestlers:
            wrestlers[wid] = [names.get(wid, wid), 0, 0, 0, None, None]
            _save(wdir / f"{wid}.json", {"id": wid, "name": names.get(wid, wid), "all": [0, 0, 0], "ppv": [0, 0, 0],
                                        "year": {}, "m": [], "opp": [], "partners": [], "teams": [], "managers": [],
                                        "reigns": sorted(rs, key=lambda x: x["date"], reverse=True)})
    for k, v in names.items():
        wrestlers.setdefault(k, [v, 0, 0, 0, None, None])
    _save(DATA / "shows.json", {k: {x: v.get(x) for x in ("logo", "bg", "colors")}
                                for k, v in _load(SRC / "aew_show_pages.json", {}).items()})
    _save(DATA / "titles.json", titles)
    title_tl = build_title_timelines(titles, events)
    _save(DATA / "title_timelines.json", title_tl)

    # ---- upcoming schedule (AEW dates + Wikipedia PPV cards)
    arch_by_url = {a["url"]: a for a in _load(SRC / "aew_event_archive.json", {}).values() if a}
    aew_events = [a for a in _load(SRC / "aew_events.json", []) if a.get("date") and a["date"] >= today]
    listed = _load(SRC / "aew_events.json", [])
    for a in [*listed, *aew_events]:  # event pages give the arena's start; previews give the TV start
        tv = next((x["tv"] for x in reversed(ANNOUNCED["found"]) if x["date"] == a.get("date") and x["tv"]), None)
        if tv and category(a["name"]) in SHOW_HOURS:
            t = datetime.fromisoformat(tv["start_utc"].replace("Z", "+00:00")).astimezone(ET)
            a["start_utc"], a["time"] = tv["start_utc"], re.sub(":00", "", t.strftime("%-I:%M%p").lower()) + " ET"
            a["on"] = tv["on"]
    _save(DATA / "schedule.json", show_schedule(listed, upcoming_cards, _load(DATA / "schedule.json", {})))
    for a in aew_events:  # list cards lower on AEW's page only have lazy-load placeholders
        if not a.get("poster") or "data:image" in a["poster"]:
            a["poster"] = (arch_by_url.get(a["url"]) or {}).get("poster")
    def announced_for(d: str, name: str) -> list | None:
        """The newest official card AEW has published for this show."""
        key = wiki.series_name(name).lower()
        weekly = key in ("dynamite", "collision", "rampage", "dynamite & collision", "dynamite/collision")
        since = (date.fromisoformat(d) - timedelta(days=7 if weekly else 60)).isoformat()
        nm = re.sub(r"^aew\s+", "", name.lower())
        hits = [x for x in announced if x["published"] <= d and
                (x["date"] == d or (not x["date"] and x["published"] >= since and key and
                                    (key in x["name"].lower() or re.sub(r"^aew\s+", "", x["name"].lower()) in nm)))]
        if not hits:
            return None
        order = lambda x: (x["published"], x.get("art") or 0)
        full = [x for x in hits if x.get("full")]
        base = max(full, key=lambda x: (*order(x), len(x["matches"]))) if full else None
        card = list(base["matches"]) if base else []
        def mkey(m):
            return tuple(sorted("+".join(sorted(i)) for i in m["ids"] if i)) or (m["type"].lower(),)
        have = {mkey(m) for m in card}
        for x in sorted(hits, key=order):  # single announcements since the last full card
            if x.get("full") or (base and order(x) < order(base)):
                continue
            for m in x["matches"]:
                if mkey(m) not in have:
                    have.add(mkey(m)); card.append(m)
        return card or None
    def now_champion(card: list[dict]) -> None:
        """"AEW World Champion (TBA)" was right when announced; show whoever holds the title now."""
        for m in card:
            holder = next((r for r in reversed(titles.get(m.get("title") or "", [])) if not r.get("end")), None)
            for i, side_ in enumerate(m["sides"]):
                if holder and holder.get("ids") and not m["ids"][i] and side_.endswith("(TBA)") and \
                        not any(set(holder["ids"]) & set(x) for x in m["ids"]):
                    m["sides"][i], m["ids"][i] = holder["label"] + " (c)", list(holder["ids"])

    def extras(day: str, card: list[dict], page: dict | None) -> dict:
        x = segments.for_show(day, ANNOUNCED["found"], page, ANNOUNCED["names"], ANNOUNCED["people"], card)
        for i in {i for g in x["segs"] for i in g["ids"]} | set(x["also"]):
            names.setdefault(i, ANNOUNCED["names"].name_of.get(i, i))
        return x
    shows = {}
    for a in aew_events:
        card = announced_for(a["date"], a["name"]) or []
        now_champion(card)  # first, so the same match on AEW's event page isn't added again
        x = extras(a["date"], card, arch_by_url.get(a["url"]))
        card += x["matches"]
        a.update({k: v for k, v in (("card", card), ("segs", x["segs"]), ("also", x["also"])) if v})
        shows.setdefault(a["date"], {"date": a["date"], "aew": [], "cards": []})["aew"].append(a)
    for e in upcoming_cards:  # a PPV Wikipedia hasn't filled in yet: AEW's own card
        if e["date"] >= today and not e.get("matches"):
            card = announced_for(e["date"], e["name"])
            if card:
                e["matches"] = card
    done_ids = {e["id"] for e in events}
    for e in upcoming_cards:
        if e["date"] < today:
            continue
        s = shows.setdefault(e["date"], {"date": e["date"], "aew": [], "cards": []})
        if e["id"] in done_ids:
            s["cards"].append({"id": e["id"], "name": e["name"], "cat": e["cat"], "done": True})
        else:
            x = extras(e["date"], e.get("matches") or [], next((arch_by_url.get(a["url"]) for a in aew_events if a["date"] == e["date"]), None))
            s["cards"].append({k: e.get(k) for k in ("id", "name", "cat", "type", "venue", "loc", "matches", "wiki", "logo", "poster")}
                              | {k: x[k] for k in ("segs", "also") if x[k]})
    upcoming = sorted(shows.values(), key=lambda s: s["date"])

    # ---- roster: active (AEW's current roster page) and inactive (everyone else with AEW matches)
    overrides = _load(ROOT / "data" / "name_overrides.json", {})
    by_norm = {}
    for key, w in sorted(wrestlers.items(), key=lambda kv: kv[1][5] or ""):
        by_norm[norm_name(w[0])] = key
    managers = {k for k, g in mgr.items() if g["n"] >= 2 and g["n"] >= sum(rec[k]["all"])}
    people = _load(SRC / "wiki_people.json", {})
    slug_of = wiki.make_slug_of({}, overrides, people)
    active = []
    for r in _load(SRC / "aew_roster.json", []):
        n = r["name"]
        hit = next((c for c in (f"{n} (wrestler)", f"{n} (professional wrestler)", n) if wiki.is_person(people.get(c))), None)
        wid = overrides.get(n) or (slug_of(hit, n) if hit and slug_of(hit, n) in wrestlers else None) \
            or by_norm.get(norm_name(n)) or (slug_of(hit, n) if hit else None)
        cats = r.get("cats") or []
        role = next((c for c in cats if c in ("Men", "Women")), None) or (cats[0] if cats else None)
        if wid in managers and role in (None, "Men", "Women") and not sum(rec[wid]["all"]):
            role = "Managers"
        if (r.get("img") or "").find("data:image") >= 0:
            r = {**r, "img": None}
        active.append({**r, "wid": wid, "role": role or "Wrestlers"})
    active_ids = {a["wid"] for a in active if a["wid"]}
    for a in active:  # show people under their current AEW ring name
        if a["wid"]:
            if a["wid"] in wrestlers:
                wrestlers[a["wid"]][0] = a["name"]
            else:
                wrestlers[a["wid"]] = [a["name"], 0, 0, 0, None, None]

    # ---- portraits: AEW's official headshot if on the roster, else a free photo from Wikipedia/Commons
    portraits = {}
    commons = {}
    for p in people.values():
        if p.get("img") and wiki.is_person(p):
            commons.setdefault(slugify(p["t"]), [p["img"], "c", p.get("file")])
    for a in active:
        if a["wid"] and a.get("img"):
            portraits[a["wid"]] = [a["img"], "a", None]
    for wid in wrestlers:
        if wid not in portraits and wid in commons:
            portraits[wid] = commons[wid]
    # gender for people not on AEW's roster: spread Men/Women from the roster through who they wrestled
    gender = {a["wid"]: a["role"] for a in active if a["wid"] and a["role"] in ("Men", "Women")}
    for _ in range(4):
        for wid, r in rec.items():
            if wid in gender:
                continue
            votes = Counter()
            for o, v in r["opp"].items():
                if o in gender:
                    votes[gender[o]] += sum(v)
            for o, c in r["tm"].items():
                if o in gender:
                    votes[gender[o]] += c
            if votes:
                gender[wid] = votes.most_common(1)[0][0]
    former = sorted(([wid, *w, "Managers" if wid in managers else "Wrestlers", gender.get(wid)] for wid, w in wrestlers.items()
                     if wid not in active_ids and (sum(w[1:4]) > 0 or wid in managers)),
                    key=lambda x: x[6] or "", reverse=True)
    roster = {"active": active, "former": former}

    _save(DATA / "index.json", {"updated": now, "years": sorted(by_year, reverse=True), "events": index})
    for k in _load(ROOT / "data" / "team_members.json", {}):  # teams and misspellings, now under the real ids
        if k in wrestlers and not sum(wrestlers[k][1:4]):
            del wrestlers[k]
    _save(DATA / "wrestlers.json", wrestlers)
    _save(DATA / "upcoming.json", {"updated": now, "shows": upcoming})
    # ---- tag teams, trios and factions (from "Team (members)" in results)
    roster_cards = {team_key(a["name"]): a for a in active if not a["wid"]}
    cutoff = f"{int(today[:4]) - 1}{today[4:]}"
    teams_out = {}
    for tk, t in tms.items():
        if re.match(r"(?i)^team\s", t["names"].most_common(1)[0][0]):  # one-off "Team X" sides
            continue
        size = t["sizes"].most_common(1)[0][0]
        kind = "Tag team" if size == 2 else "Trio" if size == 3 else "Faction"
        if len(t["members"]) >= size + 2:  # rotating line-ups = a stable
            kind = "Faction"
        nm = t["names"].most_common(1)[0][0]
        wp = next((people[c] for c in (nm, f"The {nm}", f"{nm} (professional wrestling)") if c in people), None)
        desc = (wp or {}).get("d") or ""
        if re.search(r"(?i)stable|faction", desc):
            kind = "Faction"
        elif re.search(r"(?i)tag team", desc) and size == 2:
            kind = "Tag team"
        core = [w for w, _ in t["members"].most_common(max(size, 2))]
        if kind == "Faction":
            core = [w for w, c in t["members"].most_common(8) if c >= 2] or core
        card = roster_cards.get(tk)
        is_active = bool(card) or (t["last"] >= cutoff and sum(w in active_ids for w in core) * 2 >= len(core))
        teams_out[tk] = {"name": t["names"].most_common(1)[0][0], "type": kind, "active": is_active,
                         "members": [w for w, _ in t["members"].most_common()], "core": core,
                         "rec": t["rec"], "first": t["first"], "last": t["last"], "m": list(reversed(t["m"])),
                         "img": card.get("img") if card else None, "url": card.get("url") if card else None}
    # ---- rivalries & feuds, from who keeps facing whom (and rematches already on upcoming cards)
    up_pairs, up_team_pairs = {}, {}
    for e in sorted(upcoming_cards, key=lambda e: e["date"]):
        for m in e.get("matches", []):
            for si, side in enumerate(m["ids"]):
                for sj, other in enumerate(m["ids"]):
                    if si != sj:
                        for a_ in side:
                            for b_ in other:
                                up_pairs.setdefault((a_, b_), {"event": e["name"], "date": e["date"], "id": e["id"]})
            st = {}
            for tname, members in m.get("teams", []):
                k_ = next((k for k, side in enumerate(m["ids"]) if set(members) & set(side)), None)
                if k_ is not None:
                    st.setdefault(k_, team_key(tname))
            for si, ta in st.items():
                for sj, tb in st.items():
                    if si != sj:
                        up_team_pairs.setdefault((ta, tb), {"event": e["name"], "date": e["date"], "id": e["id"]})
    w_rivals, w_feuds = rivalry_tables(meet, up_pairs, today)
    t_rivals, t_feuds = rivalry_tables({k: v for k, v in tmeet.items() if k[0] in teams_out and k[1] in teams_out},
                                       up_team_pairs, today)
    # ---- allies: people who keep teaming up, and managers with their wrestlers
    from datetime import date as _d, timedelta as _td
    _t = _d.fromisoformat(today)
    recent_cut, year_cut = (_t - _td(days=150)).isoformat(), (_t - _td(days=365)).isoformat()
    allies_now, allies_all = [], []
    for (a_, b_), ms in together.items():
        n = len(ms)
        rec_n = sum(1 for x in ms if x[0] >= recent_cut)
        yr_n = sum(1 for x in ms if x[0] >= year_cut)
        last = max(x[0] for x in ms)
        wl = [sum(1 for x in ms if x[1] == c) for c in "WLD"]
        item = {"a": a_, "b": b_, "n": n, "recent": rec_n, "rec": wl, "last": last, "kind": "partners"}
        if rec_n >= 2 or (rec_n >= 1 and yr_n >= 3):
            allies_now.append(item)
        if n >= 4:
            allies_all.append(item)
    for (mid, wid_), ds in managed.items():
        n = len(ds)
        rec_n = sum(1 for d in ds if d >= recent_cut)
        item = {"a": mid, "b": wid_, "n": n, "recent": rec_n, "rec": None, "last": max(ds), "kind": "manager"}
        if rec_n >= 2:
            allies_now.append(item)
        if n >= 4:
            allies_all.append(item)
    allies_now.sort(key=lambda x: (-x["recent"], -x["n"]))
    allies_all.sort(key=lambda x: -x["n"])
    all_time = sorted(({"a": a_, "b": r["id"], "n": r["n"], "singles": r["singles"], "rec": r["rec"], "last": r["last"]}
                       for a_, rs in w_rivals.items() for r in rs if a_ < r["id"] and r["n"] >= 3),
                      key=lambda x: -(x["n"] + x["singles"]))[:90]
    _save(DATA / "feuds.json", {"wrestlers": w_feuds[:40], "teams": t_feuds[:20], "rivalries": all_time,
                                "allies": allies_now[:120], "allies_all": allies_all[:120]})
    for k, t in teams_out.items():
        t["rivals"] = t_rivals.get(k, [])[:6]
    # official entrance themes from the AEW Music YouTube channel
    music_names = {wid: wrestlers.get(wid, [names.get(wid, wid)])[0] for wid in rec}
    for a_ in active:
        if a_.get("wid"):
            music_names.setdefault(a_["wid"], a_["name"])
    music = aewmusic.match(aewmusic.load_videos(_load(SRC / "aew_music_feed.json", [])), music_names, teams_out)
    tl_days = {wid: sorted({t[0] for t in rec[wid]["tl"] + tl_extra.get(wid, [])}) for wid in rec}
    music = theme_book.build(music_names, _load(ROOT / "data" / "name_overrides.json", {}), tl_days, music,
                             {a_["wid"] for a_ in active if a_.get("wid")})
    for wid, th in themes.items():  # the fan wiki only fills in people nobody else covers
        if wid not in music and th.get("themes"):
            music[wid] = [{"song": t["song"], "artist": t.get("artist"), "wiki": th["page"]} for t in th["themes"]]
    # current champions: every AEW title, plus ROH titles for anyone on AEW TV/PPV lately or on the roster
    champs = defaultdict(list)
    for t in title_tl.values():
        if t.get("current"):
            for wid in t["current"]["ids"]:
                champs[wid].append(re.sub(r"Title$", "Champion", t["name"]))
    lately = (date.fromisoformat(today) - timedelta(days=120)).isoformat()
    on_tv = {a["wid"] for a in active if a.get("wid")} | {wid for wid, r in rec.items() if (r.get("last") or "") >= lately}
    for label, ids in ROH_CURRENT.items():
        for wid in ids:
            if wid in on_tv:
                champs[wid].append(label)
    for a in active:
        if a.get("wid") and champs.get(a["wid"]):
            a["champ"] = champs[a["wid"]]
    for wid in list(rec):
        pth = wdir / f"{wid}.json"
        if pth.exists():
            d = json.loads(pth.read_text(encoding="utf-8"))
            d["rivals"] = w_rivals.get(wid, [])[:6]
            d["feuds"] = [f for f in w_feuds if wid in f["A"] or wid in f["B"]][:4]
            if champs.get(wid):
                d["champ"] = champs[wid]
            if music.get(wid):
                d["music"] = [{k: v for k, v in x.items() if v is not None} for x in music[wid]]
            _save(pth, d)
    _save(DATA / "teams.json", teams_out)
    for a in active:  # roster cards that are teams (e.g. Young Bucks) link to the team page
        if not a["wid"] and team_key(a["name"]) in teams_out:
            a["team"] = team_key(a["name"])
    _save(DATA / "roster.json", roster)
    _save(DATA / "portraits.json", portraits)

    # ---- R.I.P. / retired, from Wikipedia infoboxes
    status_src = _load(SRC / "wiki_status.json", {})
    status = {}
    for p in people.values():
        st = status_src.get(p["t"]) if wiki.is_person(p) else None
        if st:
            status.setdefault(slugify(p["t"]), st)
    for k in list(status):
        died, last = status[k].get("died"), (wrestlers.get(k) or [None] * 6)[5]
        if died and last and last > died:  # appeared after this "death": the Wikipedia match is someone else
            del status[k]
    _save(DATA / "status.json", {k: v for k, v in status.items() if k in wrestlers})

    # ---- latest AEW.com news for the home page strip
    art = _load(SRC / "aew_articles_index.json", {})
    newest = sorted(art.items(), key=lambda kv: (kv[1].get("at") or kv[1].get("date") or "", int(kv[0])), reverse=True)[:15]
    _save(DATA / "news.json", [{"t": a["title"], "d": a.get("date"), "u": a["url"], "img": a.get("img") or "",
                                "s": a.get("desc") or ""} for _, a in newest])

    if CHECK_LOG:
        (SRC / "crosscheck_log.json").write_text(
            "[\n" + ",\n".join(json.dumps(x, ensure_ascii=False) for x in CHECK_LOG if x[0] != "confirmed") + "\n]\n")
        _save(DATA / "checked.json", dict(Counter(x[0] for x in CHECK_LOG)))

    # ---- the readable guide to all of it (ARCHIVE.md)
    try:
        from . import report
        report.write_report()
    except Exception as exc:  # the guide must never break a data update
        print("ARCHIVE.md not rebuilt:", exc)
