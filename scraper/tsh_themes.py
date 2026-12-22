"""Entrance themes from TheSmackDownHotel's wrestler profiles: every song with its artist and the dates it was used.

robots.txt allows /roster/ (except day-dated pages) and /wrestlers/. This runs in its own workflow (themes.yml),
slowly, and keeps what it has: a profile is read once, then again after 30 days if the wrestler is on the current list.
If the site refuses, we stop.   python -m scraper.tsh_themes"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from .common import clean, slugify

SITE = "https://www.thesmackdownhotel.com"
CURRENT = f"{SITE}/roster/wrestlers-entrance-themes"
SITEMAP = f"{SITE}/sitemap-4seo.xml"  # allowed by robots.txt; used to find former wrestlers' profiles
STORE = Path(__file__).resolve().parent.parent / "data" / "sources" / "tsh_themes.json"
DELAY = 4
# profiles filed under a name we don't use
EXTRA = ["pac-neville", "fenix", "big-cass", "taynara-conti", "sin-cara-mistico-caristico", "luke-gallows",
         "mike-kanellis-michael-bennett", "satnam-singh"]
UA = "EliteArchive/1.0 (personal fan project; github.com/dethdonald/AEW.Results)"


class Refused(Exception):
    pass


def get(s, url: str) -> str | None:
    time.sleep(DELAY)
    r = s.get(url, timeout=60)
    if r.status_code in (403, 429, 503):
        raise Refused(f"{r.status_code} {url}")
    return r.text if r.status_code == 200 else None


def sitemap_profiles(s) -> list[str]:
    out, todo, seen = [], [SITEMAP], set()
    while todo and len(seen) < 12:
        u = todo.pop(0)
        if u in seen:
            continue
        seen.add(u)
        for loc in re.findall(r"<loc>\s*(?:<!\[CDATA\[)?\s*(.*?)\s*(?:\]\]>)?\s*</loc>", get(s, u) or ""):
            if re.search(r"/wrestlers/[a-z0-9-]+$", loc):
                out.append(loc)
            elif ".xml" in loc and "sitemap" in loc:
                todo.append(loc)
    return sorted(set(out))


def ours(urls: list[str]) -> list[str]:
    """Profiles of people who wrestled three or more AEW matches (their slug may add an old ring name)."""
    w = json.loads((STORE.parents[2] / "docs" / "data" / "wrestlers.json").read_text())
    ids = set()
    for wid, v in w.items():
        if sum(v[1:4]) >= 3 or wid in ("taz", "don-callis"):
            ids |= {wid, slugify(v[0])}
    out = []
    for u in urls:
        slug = u.rsplit("/", 1)[1]
        parts = slug.split("-")
        cuts = {"-".join(parts[:k]) for k in range(2, len(parts))} | {"-".join(parts[k:]) for k in range(1, len(parts) - 1)}
        if slug in ids or cuts & ids:
            out.append(u)
    return out


def current_table(html: str) -> list[list[str]]:
    """The AEW rows of the current themes list: [wrestler, theme text, profile url]."""
    soup = BeautifulSoup(html, "lxml")
    h = next((h for h in soup.find_all(["h2", "h3"]) if re.search(r"AEW Wrestlers Theme", h.get_text())), None)
    tab = h.find_next("table") if h else None
    rows = []
    for tr in tab.find_all("tr") if tab else []:
        td = tr.find_all("td")
        if len(td) >= 2:
            a = td[0].find("a")
            rows.append([clean(td[0].get_text(" ")), clean(td[1].get_text(" ")), urljoin(SITE, a["href"]) if a else None])
    return rows


def _section(soup, title: str) -> list[str]:
    h = next((h for h in soup.find_all(["h2", "h3", "h4"]) if clean(h.get_text(" ")).lower() == title.lower()), None)
    out = []
    for el in h.find_all_next(["h2", "h3", "h4", "li", "tr"]) if h else []:
        if el.name in ("h2", "h3", "h4"):
            break
        if el.find(["h2", "h3", "h4"]) or el.find(["li"]):
            continue
        t = clean(el.get_text(" "))
        if t:
            out.append(t)
    return out


def parse_profile(html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    h1 = soup.find("h1")
    known = re.search(r"Known as:\s*(.+?)(?:\n|$)", soup.get_text("\n").replace("Known as:\n", "Known as: "))
    return {"title": clean(h1.get_text(" ")) if h1 else "", "known": clean(known.group(1)) if known else "",
            "names": _section(soup, "Ring Names & Gimmicks"),
            "promotions": [x for x in _section(soup, "Promotions History") if re.search(r"All Elite|Ring of Honor|\bROH\b", x)],
            "themes": _section(soup, "Theme Songs")}


def main():
    d = json.loads(STORE.read_text()) if STORE.exists() else {"current": [], "profiles": {}}
    now = datetime.now(timezone.utc)
    s = requests.Session()
    s.headers["User-Agent"] = UA

    def save():
        STORE.write_text(json.dumps(d, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    n = 0
    try:
        html = get(s, CURRENT)
        if html and (rows := current_table(html)):
            d["current"] = rows
        if not d.get("sitemap"):
            d["sitemap"] = sitemap_profiles(s)
            save()
        urls = dict.fromkeys([r[2] for r in d["current"] if r[2]] + ours(d["sitemap"])
                             + [f"{SITE}/wrestlers/{x}" for x in EXTRA])
        # people the sitemap leaves out: try their own address once
        have = " ".join(urls)
        w = json.loads((STORE.parents[2] / "docs" / "data" / "wrestlers.json").read_text())
        tried = d.setdefault("tried", [])
        guess = []
        for wid, v in w.items():
            if sum(v[1:4]) >= 5:
                for slug in dict.fromkeys((wid, slugify(v[0]))):
                    if f"/{slug}" not in have and slug not in tried:
                        guess.append(slug)
        for slug in guess + ["mariah-may-blake-monroe", "blake-monroe-mariah-may", "the-bunny-allie", "allie", "cody-rhodes-stardust", "stardust-cody-rhodes"]:
            if slug not in tried:
                tried.append(slug)
                urls[f"{SITE}/wrestlers/{slug}"] = None
        live = {r[2] for r in d["current"]}
        print(f"tsh themes: sitemap {len(d['sitemap'])}; {len(d['current'])} on the current list, {len(urls)} profiles")
        for u in urls:
            p = d["profiles"].get(u)
            if p and (u not in live or datetime.fromisoformat(p["at"]) > now - timedelta(days=30)):
                continue
            html = get(s, u)
            if not html:
                continue
            d["profiles"][u] = {**parse_profile(html), "at": now.isoformat(timespec="minutes")}
            n += 1
            if n % 25 == 0:
                save()
    except (Refused, requests.RequestException) as e:
        print("tsh themes: stopped:", e, flush=True)
    save()
    print(f"tsh themes: {n} profiles read, {sum(1 for p in d['profiles'].values() if p['themes'])} of {len(d['profiles'])} have themes")


if __name__ == "__main__":
    main()
