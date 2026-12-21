"""AEW.Results updater.

Usage:
  python -m scraper.run update   # fetch everything that changed, then rebuild the site data
  python -m scraper.run build    # rebuild the site data from what's already downloaded

Sources:
  aewresults.com  every AEW match (public WordPress API); full history on first run, then only changes
  Wikipedia       results + announced cards for PPVs near today (fills aewresults' ~1 week lag)
  AEW website     upcoming show dates/venues and roster portraits
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from . import aew, aew_archive, aewresults, tsh, wiki
from .build import build_all

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "sources"
STATE = ROOT / "data" / "state.json"
UA = "AEW.Results/1.0 (personal fan project; https://github.com/dethdonald/AEW.Results)"
WIKI_WINDOW_DAYS = int(os.environ.get("WIKI_WINDOW_DAYS", "21"))
AEWRESULTS = os.environ.get("AEWRESULTS", "1") == "1"


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def save(p: Path, obj, compact=False):
    p.parent.mkdir(parents=True, exist_ok=True)
    txt = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) if compact else json.dumps(obj, ensure_ascii=False, indent=1)
    p.write_text(txt + "\n", encoding="utf-8")


def commit(msg: str):
    if os.environ.get("COMMIT") != "1":
        return
    subprocess.run(["git", "add", "docs/data", "docs/img", "data"], cwd=ROOT, check=True)
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT).returncode == 0:
        subprocess.run(["git", "checkout", "--", "ARCHIVE.md"], cwd=ROOT)  # only its timestamp moved
        log("no changes to commit")
        return
    subprocess.run(["git", "add", "ARCHIVE.md"], cwd=ROOT)
    subprocess.run(["git", "commit", "-q", "-m", msg], cwd=ROOT, check=True)
    for _ in range(3):
        subprocess.run(["git", "pull", "-q", "--rebase", "-X", "theirs"], cwd=ROOT)
        if subprocess.run(["git", "push", "-q"], cwd=ROOT).returncode == 0:
            log("pushed:", msg)
            return
        time.sleep(5)
    raise SystemExit("push failed")


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en"})
    return s


def update_aewresults(s, state):
    c = aewresults.Client(s, delay=2.0, log=log)
    posts = {str(p["id"]): p for p in load(SRC / "aewresults_posts.json", [])}
    since = state.get("aewresults_synced") if posts else None
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    if since:  # small overlap so nothing slips between runs
        since = (datetime.fromisoformat(since) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S")
    new = [aewresults.compact(p) for p in aewresults.fetch_posts(c, since)]
    log(f"aewresults: {len(new)} new/changed posts")
    for p in new:
        posts[str(p["id"])] = p
    allp = sorted(posts.values(), key=lambda p: p["id"])
    terms = aewresults.fetch_terms(c, allp, load(SRC / "aewresults_terms.json", {}))
    if state.get("teams_synced", "") < started[:10] or not (SRC / "aewresults_teams.json").exists():
        save(SRC / "aewresults_teams.json", aewresults.fetch_team_slugs(c))
        state["teams_synced"] = started[:10]
    save(SRC / "aewresults_posts.json", allp, compact=True)
    save(SRC / "aewresults_terms.json", terms, compact=True)
    state["aewresults_synced"] = started


def update_wikipedia(s):
    rows = wiki.parse_ppv_list(wiki.wikitext(s, [wiki.LIST_PAGE]).get(wiki.LIST_PAGE, ""))
    today = datetime.now(timezone.utc).date()
    lo = (today - timedelta(days=WIKI_WINDOW_DAYS)).isoformat()
    near = [r for r in rows if r["date"] >= lo]
    rows = load(SRC / "wiki_ppv_rows_all.json", []) if not rows else rows
    save(SRC / "wiki_ppv_rows_all.json", rows)
    log(f"wikipedia: {len(rows)} PPVs listed, {len(near)} recent/upcoming")
    pages = wiki.wikitext(s, [r["page"] for r in near]) if near else {}
    save(SRC / "wiki_ppv_rows.json", near)
    all_rows = rows
    series = {re.sub(r"^AEW\s+", "", r["name"]): wiki.ppv_series(r["page"]) for r in all_rows}
    try:
        save(SRC / "logos_commons.json", wiki.commons_logos(s, {**wiki.SHOW_ARTICLES, **series}))
    except Exception as e:
        log("logo lookup failed:", e)
    try:
        names = sorted({wiki.series_name(r["name"]) for r in all_rows} | set(wiki.SERIES_EXTRA))
        logos = wiki.series_logos(s, names)
        save(SRC / "wiki_series_logos.json", logos)
        log(f"wikipedia: logos for {len(logos)} of {len(names)} PPV series")
        update_logo_files(s, logos)
    except Exception as e:
        log("series logo lookup failed:", e)
    titles = wiki.wikitext(s, wiki.TITLE_PAGES + wiki.ROH_TITLE_PAGES)
    save(SRC / "wiki_title_pages.json", titles, compact=True)
    log(f"wikipedia: {len(titles)} title histories")
    botb = wiki.wikitext(s, [wiki.BOTB_PAGE])
    if any(botb.values()):
        save(SRC / "wiki_botb.json", botb, compact=True)
    cc = wiki.wikitext(s, [wiki.CC_MAIN] + wiki.cc_pages(2023, today.year + 1))
    save(SRC / "wiki_cc_pages.json", cc, compact=True)
    log(f"wikipedia: {len(cc)} Continental Classic pages")

    # Resolve every linked person (and every AEW roster name) through Wikipedia redirects,
    # so renamed wrestlers end up as one person, and pick up free lead photos for portraits.
    targets = set()
    for text in list(pages.values()) + list(titles.values()):
        targets |= wiki.link_targets(text)
    for text in cc.values():
        targets |= wiki.cc_link_targets(text)
    for r in load(SRC / "aew_roster.json", []):
        n = r["name"]
        targets |= {n, f"{n} (wrestler)", f"{n} (professional wrestler)"}
    people = wiki.resolve_people(s, sorted(targets))
    save(SRC / "wiki_people.json", people, compact=True)
    log(f"wikipedia: resolved {len(people)} of {len(targets)} names")
    persons = sorted({p["t"] for p in people.values() if wiki.is_person(p)})
    status = wiki.people_status(s, persons)
    save(SRC / "wiki_status.json", status)
    log(f"wikipedia: {sum('died' in v for v in status.values())} deceased, {sum('retired' in v for v in status.values())} retired")
    save(SRC / "wiki_ppv_pages.json", pages, compact=True)


def update_aew_archive(s, listed: list[dict]):
    """Keep every AEW event page we can see (with its header graphic), so past shows keep their artwork.
    The site only has pages for recent and upcoming shows; numbering is sequential."""
    arch = load(SRC / "aew_event_archive.json", {})
    ids = [int(re.search(r"/events/(\d+)", e["url"]).group(1)) for e in listed if re.search(r"/events/(\d+)", e["url"])]
    top = max(ids + [int(k) for k in arch] + [0])
    from collections import Counter
    shared = {u for u, c in Counter(v["poster"] for v in arch.values() if v and v.get("poster")).items() if c >= 3}
    stale = {int(k) for k, v in arch.items() if v and v.get("poster") in shared}  # generic logo saved by mistake
    todo = [i for i in range(1, top + 1) if str(i) not in arch or i in ids or i in stale]  # new once, listed/stale refreshed
    for i in todo:
        r = s.get(f"{aew.AEW_BASE}/events/{i}", timeout=60)
        time.sleep(1.5)
        if r.status_code == 404:
            arch.setdefault(str(i), None)
            continue
        if r.ok:
            ev = aew.parse_aew_event_page(r.text, f"{aew.AEW_BASE}/events/{i}")
            if ev:
                arch[str(i)] = ev
    save(SRC / "aew_event_archive.json", dict(sorted(arch.items(), key=lambda kv: int(kv[0]))))
    log(f"aew archive: {sum(1 for v in arch.values() if v)} event pages")


def update_aew_music(s):
    """New uploads on the official AEW Music YouTube channel, from its public RSS feed."""
    from . import aewmusic
    r = s.get(aewmusic.FEED, timeout=60)
    if not r.ok:  # YouTube's feed is sometimes briefly unavailable; the next run catches up
        log(f"aew music: feed unavailable ({r.status_code}), skipping")
        return
    new = aewmusic.parse_feed(r.text)
    old = load(SRC / "aew_music_feed.json", [])
    ids = {x["id"] for x in new}
    save(SRC / "aew_music_feed.json", new + [x for x in old if x["id"] not in ids])
    log(f"aew music: {len(new)} in feed, {len(new) + len([x for x in old if x['id'] not in ids])} kept")


def update_themes(s):
    """AEW entrance themes for everyone on the roster or with a few AEW matches (weekly refresh)."""
    from . import themes as th
    wrestlers = load(ROOT / "docs" / "data" / "wrestlers.json", {})
    roster = load(ROOT / "docs" / "data" / "roster.json", {})
    people = {wid: w[0] for wid, w in wrestlers.items() if sum(w[1:4]) >= 3}
    for r in (roster.get("active", []) if isinstance(roster, dict) else []):
        if r.get("wid"):
            people.setdefault(r["wid"], r.get("name") or r["wid"])
    debut = {wid: int(w[4][:4]) for wid, w in wrestlers.items() if w[4]}
    cache = th.fetch(s, people, load(SRC / "fandom_themes.json", {}), debut=debut)
    save(SRC / "fandom_themes.json", cache)
    log(f"themes: {sum(1 for v in cache.values() if v.get('themes'))} wrestlers with AEW themes ({len(cache)} checked)")


def update_logo_files(s, series: dict):
    """Clean copies of every show logo (see scraper/logos.py), reusing earlier ones."""
    from . import logos as lg
    done = load(SRC / "logo_files.json", {})
    shows = load(SRC / "aew_show_pages.json", {})
    commons = load(SRC / "logos_commons.json", {})
    weekly = wiki.series_logos(s, ["Dynamite", "Collision", "Rampage", "Dark", "Dark: Elevation", "Battle of the Belts"])
    wanted = {}
    for key in ("Dynamite", "Collision", "Rampage", "Dark", "Elevation", "Battle of the Belts"):
        urls = [u for u in ((shows.get(key) or {}).get("logo"), commons.get(key), weekly.get("Dark: Elevation" if key == "Elevation" else key)) if u]
        prev = done.get(key) or {}
        if not prev.get("file"):  # nothing usable yet: look for a logo file as well
            urls += lg.wiki_logo_candidates(s, wiki.api, "Dark Elevation" if key == "Elevation" else key)
        if urls:
            wanted[key] = urls
    for key, url in series.items():
        if key in wanted:
            continue
        prev = done.get(key) or {}
        if prev.get("file"):
            wanted[key] = [prev["src"]] + ([url] if url != prev["src"] else [])
        else:
            wanted[key] = [url] + lg.wiki_logo_candidates(s, wiki.api, key)
    crops = load(ROOT / "data" / "logo_crops.json", {})
    for key in crops:
        wanted.pop(key, None)  # these come from a poster crop instead
    local = lg.process_local(ROOT / "data" / "logos", list(wanted) + list(crops), done)
    for key in local:
        wanted.pop(key, None)
        crops.pop(key, None)
    files = lg.process(s, wanted, done)
    files.update(lg.process_crops(s, crops, done))
    files.update(local)
    save(SRC / "logo_files.json", files)
    log(f"logos: {sum(1 for v in files.values() if v.get('file'))} clean, rejected {[k for k, v in files.items() if not v.get('file')]}")


def update_show_branding(s):
    """Each weekly show's logo + background from its page on AEW.com, and accent colours taken from
    that artwork (and from PPV posters), so pages can match the show's look."""
    from . import colors
    shows = load(SRC / "aew_show_pages.json", {})
    for show, path in aew.SHOW_PAGES.items():
        r = s.get(aew.AEW_BASE + path, timeout=60)
        time.sleep(1)
        if r.ok:
            got = aew.parse_aew_show_page(r.text, show)
            if got:
                shows[show] = got
    pal = load(SRC / "art_colors.json", {})
    urls = [v for sh in shows.values() for v in (sh.get("bg"), sh.get("logo")) if v]
    urls += [a["poster"] for a in load(SRC / "aew_event_archive.json", {}).values() if a and a.get("poster")]
    for u in urls:
        if u in pal:
            continue
        try:
            img = s.get(u, timeout=60)
            time.sleep(0.5)
            if img.ok:
                pal[u] = colors.accents(img.content)
        except Exception as e:
            log("colour sample failed:", u[:80], e)
    for show, sh in shows.items():
        sh["colors"] = (pal.get(sh.get("bg")) or []) + [c for c in pal.get(sh.get("logo"), []) if c not in (pal.get(sh.get("bg")) or [])]
    save(SRC / "aew_show_pages.json", shows)
    save(SRC / "art_colors.json", pal)
    log("show branding: " + ", ".join(f"{k} {v.get('colors')}" for k, v in shows.items()))


def update_aew(s):
    try:
        evs = aew.parse_aew_events(s.get(aew.AEW_BASE + "/events", timeout=60).text)
        if evs:
            save(SRC / "aew_events.json", evs)
        html = s.get(aew.AEW_BASE + "/roster", timeout=60).text
        roster = aew.parse_aew_roster(html)
        data = aew.parse_aew_roster_data(html)
        for r in roster:
            d = data.get(r["url"], {})
            r["cats"] = d.get("cats", [])
            r["img"] = d.get("img") or r["img"]
        if roster:
            save(SRC / "aew_roster.json", roster)
        log(f"aew: {len(evs)} events, {len(roster)} roster")
        update_aew_archive(s, evs)
        art = aew.parse_aew_show_art(s.get(aew.AEW_BASE + "/shows", timeout=60).text)
        if art:
            save(SRC / "aew_show_art.json", art)
        update_show_branding(s)
    except Exception as e:
        log("AEW site fetch failed:", e)


def update_aew_articles(s):
    """AEW's official results articles: the article list, then any results article we don't have yet."""
    index = aew_archive.list_articles(s, load(aew_archive.INDEX, {}), log=log)
    try:
        aew_archive.add_news_images(s, index, log=log)
    except Exception as e:
        log("news images failed:", e)
    save(aew_archive.INDEX, index, compact=True)
    n = aew_archive.fetch_missing(s, index, log=log)
    log(f"aew articles: {sum(aew_archive.is_results(a) for a in index.values())} results articles, {n} newly fetched")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "update"
    state = load(STATE, {})
    if cmd == "update":
        s = session()
        update_aew(s)
        failures = []
        jobs = [("wikipedia", lambda: update_wikipedia(s)), ("aew articles", lambda: update_aew_articles(s)),
                ("themes", lambda: update_themes(s)), ("aew music", lambda: update_aew_music(s))]
        try:
            tsh.update(s, log=log)  # the cross-check source: a problem there never fails the run
        except Exception as e:
            log(f"tsh failed: {e!r}")
        if AEWRESULTS:
            jobs.insert(0, ("aewresults", lambda: update_aewresults(s, state)))
        else:
            log("aewresults.com disabled (AEWRESULTS=0)")
        for name, fn in jobs:
            try:
                fn()
            except Exception as e:
                log(f"{name} failed: {e!r}")
                failures.append(name)
        save(STATE, state)
        build_all()
        commit("Update results" + (f" (failed: {', '.join(failures)})" if failures else ""))
        if failures:
            sys.exit(1)
    elif cmd == "build":
        build_all()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
