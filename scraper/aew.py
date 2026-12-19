"""allelitewrestling.com: upcoming show dates and roster portraits."""
from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

from .common import clean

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
