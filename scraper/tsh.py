"""TheSmackDownHotel's yearly results pages: an independent, human-kept list of who won on
every Dynamite, Collision and Rampage. Used to check (and fill gaps in) what we read from
AEW.com's recaps.

robots.txt allows /events-results/. There's one page per show per year, so a full copy is
~16 requests: past years are fetched once, the current year at most once a day. If the site
refuses, we stop and use the copy we have.
"""
from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup

from .common import clean

BASE = "https://www.thesmackdownhotel.com/events-results/aew/"
ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "data" / "sources" / "tsh"
FIRST = {"dynamite": (2019, None), "collision": (2023, None), "rampage": (2021, 2024)}
DELAY = 6
HEAD = re.compile(r"(?i)AEW\s+(Dynamite|Collision|Rampage)\b.*?((?:January|February|March|April|May|June|July|August|"
                  r"September|October|November|December)\s+\d{1,2},\s*\d{4})\s*(?:[-–—:]\s*(.+))?$")


def parse_page(html: str) -> list[dict]:
    """[{date, name, matches: [[stipulation, result text], ...]}, ...]"""
    soup = BeautifulSoup(html, "lxml")
    shows = []
    for h in soup.find_all(["h2", "h3", "h4"]):
        m = HEAD.search(clean(h.get_text(" ")))
        if not m:
            continue
        rows = []
        for el in h.find_all_next(["h2", "h3", "h4", "li"]):
            if el.name != "li":
                break
            strong = el.find(["strong", "b"])
            whole = clean(el.get_text(" "))
            stip = clean(strong.get_text(" ")) if strong and whole.startswith(clean(strong.get_text(" "))) else ""
            text = clean(whole[len(stip):]) if stip else whole
            if text:
                rows.append([stip.rstrip(": "), text])
        d = datetime.strptime(re.sub(r"\s+", " ", m.group(2)), "%B %d, %Y").date().isoformat()
        shows.append({"date": d, "show": m.group(1).title(), "name": m.group(3) or "", "matches": rows})
    return shows


def update(session, log=print) -> int:
    STORE.mkdir(parents=True, exist_ok=True)
    this_year, now, n = date.today().year, datetime.now(timezone.utc), 0
    for show, (first, last) in FIRST.items():
        for y in range(first, (last or this_year) + 1):
            f = STORE / f"{show}-{y}.json"
            old = json.loads(f.read_text()) if f.exists() else None
            if old:
                age = (now - datetime.fromisoformat(old["fetched"])).total_seconds() / 3600
                # a finished year is final once it was fetched after that year ended
                if int(old["fetched"][:4]) > y or age < 20:
                    continue
            time.sleep(DELAY)
            url = f"{BASE}aew-{show}-{y}"
            r = session.get(url, timeout=60)
            if r.status_code in (403, 429, 503):
                log(f"tsh: refused ({r.status_code}); keeping the saved copy")
                return n
            if r.status_code != 200:
                log(f"tsh: {url} -> {r.status_code}")
                continue
            shows = parse_page(r.text)
            if not shows or (old and len(shows) < len(old["shows"]) * 0.8):
                log(f"tsh: {url}: only {len(shows)} shows read, not saved")
                continue
            f.write_text(json.dumps({"url": url, "fetched": now.isoformat(timespec="seconds"), "shows": shows},
                                    ensure_ascii=False, indent=0) + "\n")
            n += 1
            log(f"tsh: {show} {y}: {len(shows)} shows, {sum(len(s['matches']) for s in shows)} matches")
    return n
