"""allelitewrestling.com: upcoming show dates and roster portraits."""
from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

from .common import clean

AEW_BASE = "https://www.allelitewrestling.com"


def _abs(u: str | None) -> str | None:
    if not u or u.startswith("data:"):  # lazy-load placeholder, not a real image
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


ROSTER_CATEGORIES = {4: "Men", 5: "Women", 16: "Broadcast Team", 17: "Referees", 18: "Coaches"}


def _devalue(raw: list, i):
    """Resolve one value from Nuxt's __NUXT_DATA__ (devalue) array."""
    if not isinstance(i, int) or i < 0 or i >= len(raw):
        return None
    v = raw[i]
    if isinstance(v, list):
        if v and isinstance(v[0], str) and v[0] in ("Reactive", "ShallowReactive", "Ref", "ShallowRef"):
            return _devalue(raw, v[1])
        return [_devalue(raw, x) for x in v]
    if isinstance(v, dict):
        return {k: _devalue(raw, x) for k, x in v.items()}
    return v


def _pick(image: dict | None, want: int = 400) -> str | None:
    if not isinstance(image, dict):
        return None
    best = None
    for part in (image.get("srcset") or "").split(","):
        bits = part.strip().split()
        if len(bits) == 2 and bits[1].endswith("w") and bits[1][:-1].isdigit():
            w = int(bits[1][:-1])
            if w >= want and (best is None or w < best[0]):
                best = (w, bits[0])
    return _abs(best[1] if best else image.get("src"))


def parse_aew_roster_data(html: str) -> dict[str, dict]:
    """Roster page URL -> {cats, img} from the page's Nuxt data (photos lower down the page are lazy-loaded,
    so the HTML only has placeholders for them)."""
    import json
    soup = BeautifulSoup(html, "lxml")
    tag = soup.find("script", id="__NUXT_DATA__")
    if not tag:
        return {}
    try:
        raw = json.loads(tag.string or "")
    except ValueError:
        return {}
    out = {}
    for v in raw:
        if isinstance(v, dict) and {"name", "to"} <= v.keys() and ("categoryIds" in v or "headshot" in v):
            to = _devalue(raw, v["to"])
            if isinstance(to, str) and to.startswith("/roster/"):
                cats = _devalue(raw, v["categoryIds"]) if "categoryIds" in v else []
                out[AEW_BASE + to] = {
                    "cats": [ROSTER_CATEGORIES.get(c, str(c)) for c in cats or [] if isinstance(c, int)],
                    "img": _pick(_devalue(raw, v["headshot"])) if "headshot" in v else None,
                }
    return out


def parse_aew_roster_categories(html: str) -> dict[str, list[str]]:
    """Roster page URL -> category names (Men, Women, Broadcast Team, ...) from the page's Nuxt data."""
    import json
    soup = BeautifulSoup(html, "lxml")
    tag = soup.find("script", id="__NUXT_DATA__")
    if not tag:
        return {}
    try:
        raw = json.loads(tag.string or "")
    except ValueError:
        return {}
    out = {}
    for v in raw:
        if isinstance(v, dict) and {"categoryIds", "name", "to"} <= v.keys():
            to = _devalue(raw, v["to"])
            cats = _devalue(raw, v["categoryIds"]) or []
            if isinstance(to, str) and to.startswith("/roster/"):
                out[AEW_BASE + to] = [ROSTER_CATEGORIES.get(c, str(c)) for c in cats if isinstance(c, int)]
    return out


def parse_aew_event_page(html: str, url: str) -> dict | None:
    """A single /events/N page: name, start time, venue, header graphic."""
    soup = BeautifulSoup(html, "lxml")
    h1 = soup.find("h1")
    t = soup.find("time")
    if not h1 or not t:
        return None
    og = soup.find("meta", property="og:image")
    img = (og.get("content") if og else None) or _small_src(soup.select_one("main img"), 1200)  # og:image is the event's own art
    when = t.get("datetime") or ""
    date_txt = clean(t.get_text())
    m = re.match(r"([A-Za-z]+) (\d{1,2}), (\d{4})", date_txt)
    months = "January February March April May June July August September October November December".split()
    d = f"{m.group(3)}-{months.index(m.group(1)) + 1:02d}-{int(m.group(2)):02d}" if m and m.group(1) in months else when[:10]
    venue = soup.select_one(".events-location__venue")

    def under(title: str) -> list[str]:
        h = next((h for h in soup.find_all(["h2", "h3"]) if clean(h.get_text()).lower() == title), None)
        ul = h and h.find_next("ul")
        out = []
        for li in ul.find_all("li", recursive=False) if ul else []:
            im = li.find("img")
            t_ = clean((im.get("alt") or "") if im and title == "matches" else li.get_text(" ")) or clean(li.get_text(" "))
            if t_ and t_ not in out:
                out.append(t_)
        return out
    extra = {k: v for k, v in (("appear", under("scheduled to appear")), ("matches", under("matches"))) if v}
    return {**extra, "name": clean(h1.get_text()), "date": d, "start_utc": when or None, "url": url,
            "poster": img, "venue": clean(venue.get_text()) if venue else None}


def parse_aew_show_art(html: str) -> dict[str, str]:
    """/shows page: show title -> card artwork URL (Dynamite, Collision, ...)."""
    import json
    soup = BeautifulSoup(html, "lxml")
    tag = soup.find("script", id="__NUXT_DATA__")
    if not tag:
        return {}
    try:
        raw = json.loads(tag.string or "")
    except ValueError:
        return {}
    out = {}
    for v in raw:
        if isinstance(v, dict) and {"title", "image", "buttonLabel"} <= v.keys():
            title, image = _devalue(raw, v["title"]), _devalue(raw, v["image"])
            if isinstance(title, str) and isinstance(image, dict) and image.get("src"):
                src = image["src"]
                srcset = image.get("srcset") or ""
                small = [p.split()[0] for p in srcset.split(",") if p.strip().endswith(("768w", "992w"))]
                out[title] = small[0] if small else src
    return out


SHOW_PAGES = {"Dynamite": "/aew-dynamite", "Collision": "/aew-collision", "Rampage": "/aew-rampage"}


def parse_aew_show_page(html: str, show: str) -> dict:
    """A show's page (/aew-dynamite ...): its logo and background artwork, from the Nuxt data."""
    import json
    soup = BeautifulSoup(html, "lxml")
    tag = soup.find("script", id="__NUXT_DATA__")
    if not tag:
        return {}
    try:
        raw = json.loads(tag.string or "")
    except ValueError:
        return {}
    out = {}
    for v in raw:
        if isinstance(v, dict) and {"alt", "src"} <= v.keys():
            alt = _devalue(raw, v["alt"]) or ""
            img = _devalue(raw, v["src"]) and {"src": _devalue(raw, v["src"]),
                                               "srcset": _devalue(raw, v["srcset"]) if "srcset" in v else None}
            if not isinstance(alt, str) or not img:
                continue
            if "logo" not in out and re.search(r"(?i)logo", alt) and show.lower() in alt.lower():
                out["logo"] = _pick(img, 600)
            elif "bg" not in out and re.search(r"(?i)show page background", alt):
                out["bg"] = _pick(img, 1200)
    return out
