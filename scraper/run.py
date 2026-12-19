"""AEW.Results scraper.

Usage:
  python -m scraper.run auto       # daily, then continue the history backfill if unfinished
  python -m scraper.run daily      # latest results, upcoming cards, AEW schedule + roster
  python -m scraper.run backfill   # walk Cagematch history (resumable, honours crawl delay)
  python -m scraper.run build      # rebuild derived JSON only (no network)

Cagematch's robots.txt asks for a 527 second crawl delay. We honour it, including
across separate runs (the time of the last request is kept in data/state.json).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from . import parse
from .build import build_all

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "state.json"
SRC = ROOT / "data" / "sources"
EVENTS = ROOT / "docs" / "data" / "events"

CM = "https://www.cagematch.net/"
AEW_PROMO = 2287
CM_ENABLED = os.environ.get("CAGEMATCH", "1") == "1"
CM_DELAY = float(os.environ.get("CM_DELAY", "527"))
UPCOMING_CARDS = int(os.environ.get("UPCOMING_CARDS", "4"))
TIME_BUDGET = float(os.environ.get("TIME_BUDGET_MIN", "320")) * 60
UA = "AEW.Results/1.0 (personal fan project; +https://github.com/dethdonald/AEW.Results)"
ET = ZoneInfo("America/New_York")

STARTED = time.time()


class Blocked(Exception):
    pass


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def load_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def save_json(p: Path, obj, compact=False):
    p.parent.mkdir(parents=True, exist_ok=True)
    txt = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) if compact else json.dumps(
        obj, ensure_ascii=False, indent=1)
    p.write_text(txt + "\n", encoding="utf-8")


class Fetcher:
    def __init__(self, state: dict):
        self.state = state
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "en"})

    def time_left(self) -> float:
        return TIME_BUDGET - (time.time() - STARTED)

    def cagematch(self, query: str) -> str:
        last = self.state.get("cm_last_request", 0)
        wait = last + CM_DELAY - time.time()
        if wait > 0:
            if wait > self.time_left():
                raise TimeoutError("out of time budget")
            log(f"crawl delay: waiting {wait:.0f}s")
            time.sleep(wait)
        url = CM + query
        log("GET", url)
        r = self.s.get(url, timeout=90, allow_redirects=False)
        self.state["cm_last_request"] = time.time()
        save_json(STATE, self.state)
        if r.status_code in (403, 429, 503):
            raise Blocked(f"Cagematch answered {r.status_code}")
        r.raise_for_status()
        r.encoding = r.encoding or "utf-8"
        if r.status_code in (301, 302, 307) or "Sucuri" in r.headers.get("Server", "") and "QuickResults" not in r.text \
                and "TBase" not in r.text and "Matches" not in r.text:
            # Cagematch's firewall wants a browser check. We don't try to get around it.
            raise Blocked(f"Cagematch firewall challenge (HTTP {r.status_code}); skipping Cagematch this run")
        return r.text

    def aew(self, path: str) -> str:
        url = parse.AEW_BASE + path
        log("GET", url)
        r = self.s.get(url, timeout=60)
        r.raise_for_status()
        time.sleep(3)
        return r.text


# ---------------------------------------------------------------- event store

def store_events(events: list[dict]) -> int:
    """Merge parsed events into docs/data/events/YYYY.json. Returns number changed."""
    by_year: dict[str, list[dict]] = {}
    for e in events:
        if e.get("date"):
            by_year.setdefault(e["date"][:4], []).append(e)
    changed = 0
    for year, evs in by_year.items():
        p = EVENTS / f"{year}.json"
        data = load_json(p, {})
        for e in evs:
            key = str(e["id"])
            old = data.get(key)
            if old and not e["matches"] and old.get("matches"):
                continue  # never replace a full card with an empty one
            if old != e:
                data[key] = e
                changed += 1
        save_json(p, dict(sorted(data.items(), key=lambda kv: kv[1]["date"])), compact=True)
    return changed


def commit(msg: str):
    if os.environ.get("COMMIT_PROGRESS") != "1":
        return
    subprocess.run(["git", "add", "docs/data", "data"], cwd=ROOT, check=True)
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT).returncode == 0:
        return
    subprocess.run(["git", "commit", "-q", "-m", msg], cwd=ROOT, check=True)
    for _ in range(3):
        subprocess.run(["git", "pull", "-q", "--rebase", "-X", "theirs"], cwd=ROOT)
        if subprocess.run(["git", "push", "-q"], cwd=ROOT).returncode == 0:
            log("pushed:", msg)
            return
        time.sleep(5)
    log("warning: push failed")


# ---------------------------------------------------------------- commands

def today_et() -> str:
    return datetime.now(ET).date().isoformat()


def cmd_daily(state: dict):
    f = Fetcher(state)

    # 1. AEW schedule + roster (cheap, no crawl delay requested)
    try:
        save_json(SRC / "aew_events.json", parse.parse_aew_events(f.aew("/events")))
        roster = parse.parse_aew_roster(f.aew("/roster"))
        if roster:
            save_json(SRC / "aew_roster.json", roster)
    except Exception as e:  # keep going with Cagematch even if AEW's site hiccups
        log("AEW fetch failed:", e)

    if not CM_ENABLED:
        log("Cagematch disabled (CAGEMATCH=0); AEW schedule and roster only")
        build_all()
        commit("Update AEW schedule and roster")
        return

    # 2. latest results (100 most recent shows)
    events, total = parse.parse_results_page(f.cagematch(f"?id=8&nr={AEW_PROMO}&page=8"))
    log(f"results: {len(events)} events, {store_events(events)} changed (total {total})")
    state["results_total"] = total
    build_all()
    commit("Update latest results")

    # 3. upcoming shows list + announced cards for the next few
    listed, _ = parse.parse_events_list(f.cagematch(f"?id=8&nr={AEW_PROMO}&page=4"))
    cutoff = (datetime.now(ET).date() - timedelta(days=1)).isoformat()
    have = {str(e["id"]) for y in EVENTS.glob("*.json") for e in load_json(y, {}).values() if e["matches"]}
    upcoming = sorted([e for e in listed if e["date"] and e["date"] >= cutoff and str(e["id"]) not in have],
                      key=lambda e: e["date"])
    cards = load_json(SRC / "cm_upcoming.json", {})
    cards = {k: v for k, v in cards.items() if v.get("date", "") >= cutoff}
    for e in upcoming:
        cards.setdefault(str(e["id"]), {**e, "cat": parse.category(e["name"], e["type"]), "matches": []})
        cards[str(e["id"])].update({k: e[k] for k in ("name", "date", "loc")})
    save_json(SRC / "cm_upcoming.json", cards)

    for e in upcoming[:UPCOMING_CARDS]:
        try:
            ev = parse.parse_event_page(f.cagematch(f"?id=1&nr={e['id']}"), e["id"])
        except TimeoutError:
            break
        ev["fetched"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
        if ev["matches"] and all(m["res"] in "WD" for m in ev["matches"]):
            store_events([ev])  # show already happened and has results
            cards.pop(str(e["id"]), None)
        else:
            cards[str(e["id"])] = ev
        save_json(SRC / "cm_upcoming.json", cards)
        build_all()
        commit(f"Update card: {ev['name']}")

    build_all()
    commit("Update upcoming shows")


def cmd_backfill(state: dict):
    if not CM_ENABLED:
        return
    if state.get("backfill_done"):
        log("backfill already complete")
        return
    f = Fetcher(state)
    offset = state.get("backfill_offset", 100)  # page 0 is covered by daily
    while True:
        try:
            html = f.cagematch(f"?id=8&nr={AEW_PROMO}&page=8&s={offset}")
        except TimeoutError:
            log("time budget used; will resume next run")
            break
        events, total = parse.parse_results_page(html)
        changed = store_events(events)
        log(f"offset {offset}: {len(events)} events ({changed} changed) of {total}")
        offset += 100
        state["backfill_offset"] = offset
        if not events or (total and offset >= total):
            state["backfill_done"] = True
        save_json(STATE, state)
        build_all()
        commit(f"Backfill history ({min(offset, total or offset)}/{total})")
        if state.get("backfill_done"):
            log("backfill complete")
            break


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "daily"
    state = load_json(STATE, {})
    try:
        if cmd == "auto":
            cmd_daily(state)
            cmd_backfill(state)
        elif cmd == "daily":
            cmd_daily(state)
        elif cmd == "backfill":
            cmd_backfill(state)
        elif cmd == "build":
            build_all()
        else:
            sys.exit(__doc__)
    except TimeoutError:
        log("time budget used up; stopping cleanly")
        build_all()
        commit("Partial update")
    except Blocked as e:
        log("stopping:", e)
        save_json(STATE, state)
        build_all()
        commit("Partial update")
        sys.exit(1)
    finally:
        save_json(STATE, state)


if __name__ == "__main__":
    main()
