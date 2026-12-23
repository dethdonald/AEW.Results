"""AEW's own results articles (allelitewrestling.com/news/...), via the site's public article API.

Every Dynamite, Collision, Rampage and PPV since October 2019 has an official "Results" article.
We keep a light copy of each article's text blocks (headings + paragraphs) so the parser can be
improved and re-run without downloading anything again.

robots.txt for allelitewrestling.com allows everything; we still go slowly (one request every ~1.5s).
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from bs4 import BeautifulSoup

from .common import clean

BASE = "https://www.allelitewrestling.com"
ROOT = Path(__file__).resolve().parent.parent
ARCH = ROOT / "data" / "sources" / "aew_articles"
INDEX = ROOT / "data" / "sources" / "aew_articles_index.json"
DELAY = 1.5

RESULTS_TITLE = re.compile(r"(?i)\bresults?\b")
NOT_RESULTS = re.compile(r"(?i)preview|how to watch|start time|predictions|card for|lineup|tickets|ratings|viewership")


def _get(session, url, **params):
    time.sleep(DELAY)
    r = session.get(url, params=params, timeout=60)
    r.raise_for_status()
    return r


def list_articles(session, known: dict, log=print) -> dict:
    """id -> {title, date, url}. Walks newest-first and stops once a whole page is already known."""
    out = dict(known)
    page = 1
    while True:
        j = _get(session, f"{BASE}/api/articles", page=page, per_page=25, **{"sort[0]": "-published_at"}).json()
        new = 0
        for a in j.get("data", []):
            k = str(a["id"])
            if k not in out:
                new += 1
            out[k] = {**out.get(k, {}), "title": clean(a["title"]), "date": (a.get("published_at") or "")[:10],
                      "url": a["permalink"], "at": a.get("published_at") or "",
                      "desc": clean(a.get("short_description") or a.get("meta_description") or "")}
        last = j.get("meta", {}).get("last_page", page)
        log(f"aew articles page {page}/{last}: {new} new")
        if page >= last or (known and new == 0):
            return out
        page += 1


def is_results(a: dict) -> bool:
    return bool(RESULTS_TITLE.search(a["title"])) and not NOT_RESULTS.search(a["title"])


def blocks_from_html(html: str) -> list[list[str]]:
    """Article body as [[tag, text], ...] in reading order."""
    soup = BeautifulSoup(html, "lxml")
    body = soup.select_one(".single-page__content-blocks") or soup.select_one("main")
    if body is None:
        return []
    for junk in body.select("script, style, figure, iframe, blockquote.twitter-tweet, .related-articles"):
        junk.decompose()
    out = []
    for el in body.find_all(["h1", "h2", "h3", "h4", "h5", "p", "li"]):
        if el.find_parent(["li"]) and el.name == "p":
            continue
        txt = clean(el.get_text(" "))
        if not txt:
            continue
        tag = el.name
        # an all-bold paragraph is used as a heading in older articles
        if tag == "p":
            strong = el.find(["strong", "b"])
            if strong and clean(strong.get_text(" ")) == txt:
                tag = "b"
        out.append([tag, txt])
    # stop at the related-articles rail
    for i, (tag, txt) in enumerate(out):
        if tag in ("h2", "h3") and txt.lower() in ("related articles", "related news", "more news"):
            return out[:i]
    return out


CARD_TITLE = re.compile(r"(?i)preview|breaking|announced|set for|match card|added to|lineup|card for|"
                        r"\b(?:to speak|hear from|face to face|appears?|returns?|clash|in action)\b.*\b(?:dynamite|collision)\b|"
                        r"\b(?:at|for|on|to) (?:aew )?(?:dynamite|collision)\b")


def is_card_news(a: dict, today: str | None = None) -> bool:
    """Recent articles that announce matches (previews, breaking news): kept for upcoming cards."""
    from datetime import date, timedelta
    recent = a["date"] >= (date.fromisoformat(today) if today else date.today()).__sub__(timedelta(days=45)).isoformat()
    return recent and bool(CARD_TITLE.search(a["title"])) and not is_results(a)


def fetch_missing(session, index: dict, log=print, limit: int | None = None) -> int:
    ARCH.mkdir(parents=True, exist_ok=True)
    todo = [k for k, a in sorted(index.items(), key=lambda kv: kv[1]["date"], reverse=True)
            if (is_results(a) or is_card_news(a)) and not (ARCH / f"{k}.json").exists()]
    if limit:
        todo = todo[:limit]
    for n, k in enumerate(todo, 1):
        a = index[k]
        try:
            html = _get(session, a["url"]).text
        except Exception as e:  # keep going; try again next run
            log(f"  skip {a['url']}: {e}")
            continue
        blocks = blocks_from_html(html)
        (ARCH / f"{k}.json").write_text(json.dumps({**a, "id": int(k), "blocks": blocks}, ensure_ascii=False,
                                                   separators=(",", ":")) + "\n", encoding="utf-8")
        if n % 25 == 0:
            log(f"  fetched {n}/{len(todo)}")
    return len(todo)


def add_news_images(session, index: dict, n: int = 15, log=print) -> int:
    """The newest articles' lead photos (for the home page's news strip): og:image, else the first figure."""
    newest = sorted(index.items(), key=lambda kv: (kv[1].get("at") or kv[1].get("date") or "", int(kv[0])), reverse=True)[:n]
    got = 0
    for k, a in newest:
        if a.get("img") is not None:
            continue
        try:
            html = _get(session, a["url"]).text
        except Exception as e:  # a missing photo shouldn't stop the update
            log("news image failed:", a["url"], e)
            continue
        soup = BeautifulSoup(html, "lxml")
        meta = soup.select_one('meta[property="og:image"], meta[name="twitter:image"]')
        img = meta.get("content") if meta else None
        if not img:
            fig = soup.select_one(".single-page figure img, main figure img")
            img = fig and (fig.get("src") or fig.get("data-src"))
        a["img"] = img or ""
        got += 1
    return got
