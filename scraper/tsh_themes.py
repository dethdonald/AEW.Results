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

from .common import clean

SITE = "https://www.thesmackdownhotel.com"
CURRENT = f"{SITE}/roster/wrestlers-entrance-themes"
ALL_TIME = f"{SITE}/roster/?promotion=aew&date=all-time"
STORE = Path(__file__).resolve().parent.parent / "data" / "sources" / "tsh_themes.json"
DELAY = 4
UA = "EliteArchive/1.0 (personal fan project; github.com/dethdonald/AEW.Results)"


class Refused(Exception):
    pass


def get(s, url: str) -> str | None:
    time.sleep(DELAY)
    r = s.get(url, timeout=60)
    if r.status_code in (403, 429, 503):
        raise Refused(f"{r.status_code} {url}")
    return r.text if r.status_code == 200 else None


def profile_links(html: str) -> dict[str, str]:
    out = {}
    for a in BeautifulSoup(html, "lxml").select("main a[href*='/wrestlers/'], article a[href*='/wrestlers/']"):
        u = urljoin(SITE, a["href"]).split("#")[0].split("?")[0]
        n = clean(a.get_text(" ")) or clean((a.find("img") or {}).get("alt", "")) if a else ""
        if re.search(r"/wrestlers/[^/]+$", u) and n:
            out.setdefault(u, n)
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
    d = json.loads(STORE.read_text()) if STORE.exists() else {"current": [], "links": {}, "profiles": {}}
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
        html = get(s, ALL_TIME)
        if html:
            d["links"].update(profile_links(html))
        urls = dict.fromkeys([r[2] for r in d["current"] if r[2]] + list(d["links"]))
        live = {r[2] for r in d["current"]}
        print(f"tsh themes: {len(d['current'])} on the current list, {len(urls)} profiles")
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
        print("tsh themes: stopped:", e)
    save()
    print(f"tsh themes: {n} profiles read, {sum(1 for p in d['profiles'].values() if p['themes'])} of {len(d['profiles'])} have themes")


if __name__ == "__main__":
    main()
