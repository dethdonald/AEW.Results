"""Writes ARCHIVE.md: a plain-English guide to everything Elite Archive has saved, rebuilt with the data."""
import json
import re
import subprocess
from collections import Counter, defaultdict
from datetime import date, datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
SITE = "https://dethdonald.github.io/AEW.Results/"
BOT = "aew-results-bot"


def _load(p, default):
    try:
        return json.loads(Path(p).read_text())
    except (OSError, ValueError):
        return default


def _events():
    out = []
    for f in sorted((DATA / "events").glob("*.json")):
        d = _load(f, [])
        out += d if isinstance(d, list) else d.get("events", list(d.values()))
    return sorted(out, key=lambda e: e["date"])


def _et(iso: str | None = None) -> str:
    t = datetime.fromisoformat(iso) if iso else datetime.now(timezone.utc)
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    # Eastern time without a tz database: EDT from the 2nd Sunday of March to the 1st Sunday of November
    y = t.year
    mar = date(y, 3, 8 + (6 - date(y, 3, 8).weekday()) % 7)
    nov = date(y, 11, 1 + (6 - date(y, 11, 1).weekday()) % 7)
    dst = mar <= t.date() < nov
    local = t + timedelta(hours=-4 if dst else -5)
    return local.strftime("%b %-d, %Y %-I:%M %p ") + ("EDT" if dst else "EST")


def _d(s: str | None) -> str:
    if not s:
        return "—"
    try:
        return date.fromisoformat(s[:10]).strftime("%b %-d, %Y")
    except ValueError:
        return s


def _plain(label: str, names: dict) -> str:
    return re.sub(r"\{([^}]+)\}", lambda m: names.get(m.group(1), [m.group(1)])[0], label or "").replace("|", "/")


def _days(a: str, b: str | None) -> int:
    return ((date.fromisoformat(b) if b else date.today()) - date.fromisoformat(a)).days


def _git_log(n: int = 40):
    try:
        out = subprocess.run(["git", "log", f"--max-count={n * 6}", "--format=%aI|%an|%s"], cwd=ROOT,
                             capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return [], []
    rows = [line.split("|", 2) for line in out.splitlines() if line.count("|") >= 2]
    human = [r for r in rows if r[1] != BOT][:n]
    bot = [r for r in rows if r[1] == BOT]
    return human, bot


def _match_line(m: dict, names: dict) -> str:
    s = [_plain(x, names) for x in m["sides"]]
    if m["res"] == "W":
        line = f"{s[0]} def. {', '.join(s[1:])}"
        if m.get("method"):
            line += f" ({m['method']})"
        if m.get("inferred"):
            line += " *(auto-read)*"
    elif m["res"] == "D":
        line = " vs. ".join(s) + f" — draw{' (' + m['method'] + ')' if m.get('method') else ''}"
    else:
        line = " vs. ".join(s) + " — *result not recorded*"
    t = m.get("type") or ""
    if re.search(r"(?i)championship|title", t):
        line = f"**{t}:** " + line
    return line


def write_report():
    names = _load(DATA / "wrestlers.json", {})
    events = _events()
    titles = _load(DATA / "titles.json", {})
    upcoming = _load(DATA / "upcoming.json", {}).get("shows", [])
    cc = _load(DATA / "cc.json", {})
    overrides = _load(DATA / "overrides.json", {})
    manual = _load(ROOT / "data" / "manual_events.json", [])
    idx = _load(DATA / "index.json", {})
    today = date.today().isoformat()
    L = []
    add = L.append

    add("# Elite Archive — what's saved")
    add("")
    add(f"*This page rebuilds itself every time the data updates. Last rebuilt **{_et()}**"
        + (f" · results data from **{_et(idx['updated'])}**" if idx.get("updated") else "") + ".*")
    add("")
    add(f"**Open the app:** {SITE}")
    add("")
    add("**On this page:** [At a glance](#at-a-glance) · [Current champions](#current-champions) · "
        "[Coming up](#coming-up) · [Latest results](#latest-results) · [Most wins](#most-wins) · "
        "[Title histories](#title-histories) · [Continental Classic](#continental-classic) · "
        "[Gaps](#gaps-in-the-records) · [Where it comes from](#where-the-data-comes-from) · "
        "[Files](#where-things-are-in-this-repo) · [Change log](#change-log)")
    add("")

    # ---- at a glance
    ms = [m for e in events for m in e["matches"]]
    res = Counter(m["res"] for m in ms)
    cats = Counter(e["cat"] for e in events)
    add("## At a glance")
    add("")
    add("| | |")
    add("|---|---|")
    add(f"| Shows saved | **{len(events):,}** ({_d(events[0]['date'])} – {_d(events[-1]['date'])}) |")
    for c in ("PPV", "Dynamite", "Collision", "Rampage", "Special", "Pre-show"):
        if cats.get(c):
            add(f"| · {c} | {cats[c]:,} |")
    other = sum(v for k, v in cats.items() if k not in ("PPV", "Dynamite", "Collision", "Rampage", "Special", "Pre-show"))
    if other:
        add(f"| · Other | {other:,} |")
    add(f"| Matches saved | **{len(ms):,}** |")
    add(f"| · with a winner | {res['W']:,} ({sum(1 for m in ms if m['res'] == 'W' and m.get('inferred')):,} of them auto-read from recaps) |")
    add(f"| · draws / no contests | {res['D']:,} |")
    add(f"| · result not recorded | {len(ms) - res['W'] - res['D']:,} |")
    add(f"| Wrestlers with a record | {len(names):,} |")
    add(f"| Title histories | {len(titles)} titles, {sum(len(v) for v in titles.values()):,} reigns |")
    add(f"| Shows entered by hand | {len(manual)} (`data/manual_events.json`) |")
    add(f"| Results set in moderator mode | {sum(len(v) for v in overrides.values()) if isinstance(overrides, dict) else len(overrides)} |")
    add("")

    # ---- champions
    add("## Current champions")
    add("")
    add("| Title | Champion | Since | Days | Won at |")
    add("|---|---|---|---|---|")
    for t, reigns in titles.items():
        if not reigns:
            continue
        r = reigns[-1]
        who = "*Vacant*" if r.get("vacant") else _plain(r["label"], names)
        add(f"| {t} | **{who}** | {_d(r['date'])} | {_days(r['date'], None):,} | {r.get('event') or '—'} |")
    add("")

    # ---- coming up
    add("## Coming up")
    add("")
    shown = 0
    for day in upcoming:
        for s in day.get("aew", []):
            if shown >= 6:
                break
            where = ", ".join(x for x in (s.get("venue"), s.get("city")) if x)
            add(f"- **{_d(s['date'])}** — {s['name']}" + (f" · {where}" if where else "") + (f" · {s['time']}" if s.get("time") else ""))
            card = s.get("card") or []
            for c in card[:8]:
                txt = c if isinstance(c, str) else " vs. ".join(_plain(x, names) for x in c.get("sides", [])) or c.get("text", "")
                if txt:
                    add(f"  - {_plain(txt, names)}")
            for g in s.get("segs") or []:
                add(f"  - *{g['kind']}:* {_plain(g['text'], names)}")
            if s.get("also"):
                add("  - *Also advertised:* " + ", ".join(names.get(i, i) if isinstance(names.get(i, i), str) else names[i][0] for i in s["also"]))
            shown += 1
    if not shown:
        add("*Nothing announced yet.*")
    add("")

    # ---- latest results
    add("## Latest results")
    add("")
    recent = [e for e in events if e["cat"] != "Pre-show" and e["date"] <= today][-6:]
    for e in reversed(recent):
        add(f"<details><summary><b>{_d(e['date'])} — {e['name']}</b>"
            + (f" · {e.get('venue')}" if e.get("venue") else "") + f" ({len(e['matches'])} matches)</summary>")
        add("")
        for m in e["matches"]:
            add(f"- {_match_line(m, names)}")
        add("")
        add("</details>")
        add("")

    # ---- most wins
    add("## Most wins")
    add("")
    add("Counts only results that are known (auto-read ones included).")
    add("")
    yr = str(date.today().year)
    year_w = Counter()
    for e in events:
        if e["date"].startswith(yr):
            for m in e["matches"]:
                if m["res"] == "W" and m["ids"]:
                    year_w.update(m["ids"][0])
    top_all = sorted(names.items(), key=lambda kv: -kv[1][1])[:10]
    top_yr = year_w.most_common(10)
    add(f"| # | All-time | W–L–D | {yr} | Wins |")
    add("|---|---|---|---|---|")
    for i in range(10):
        a = top_all[i] if i < len(top_all) else None
        b = top_yr[i] if i < len(top_yr) else None
        add(f"| {i + 1} | {a[1][0] if a else ''} | {f'{a[1][1]}–{a[1][2]}–{a[1][3]}' if a else ''} | "
            f"{names.get(b[0], [b[0]])[0] if b else ''} | {b[1] if b else ''} |")
    add("")

    # ---- title histories
    add("## Title histories")
    add("")
    add("Every reign, oldest first. Tap a title to open it.")
    add("")
    for t, reigns in titles.items():
        add(f"<details><summary><b>{t}</b> — {len(reigns)} reigns</summary>")
        add("")
        add("| # | Champion | Won | Lost | Days | Event |")
        add("|---|---|---|---|---|---|")
        for r in reigns:
            who = "*Vacant*" if r.get("vacant") else _plain(r["label"], names) + (" *(interim)*" if r.get("interim") else "")
            add(f"| {r.get('n') or ''} | {who} | {_d(r['date'])} | {_d(r.get('end')) if r.get('end') else '**current**'} | "
                f"{_days(r['date'], r.get('end')):,} | {(r.get('event') or '—').replace('|', '/')} |")
        add("")
        add("</details>")
        add("")

    # ---- CC
    if cc.get("years"):
        add("## Continental Classic")
        add("")
        add("| Year | Winner |")
        add("|---|---|")
        for y in cc["years"]:
            add(f"| {y['year']} | {names.get(y.get('winner'), [y.get('winner') or 'in progress'])[0]} |")
        add("")

    # ---- gaps
    add("## Gaps in the records")
    add("")
    add("Matches where the recap never clearly says who won. These can be set in moderator mode in the app.")
    add("")
    gaps = defaultdict(int)
    shows_by_year = defaultdict(int)
    for e in events:
        shows_by_year[e["date"][:4]] += 1
        gaps[e["date"][:4]] += sum(1 for m in e["matches"] if m["res"] not in ("W", "D"))
    add("| Year | Shows | Results not recorded |")
    add("|---|---|---|")
    for y in sorted(shows_by_year):
        add(f"| {y} | {shows_by_year[y]} | {gaps[y]} |")
    add("")

    # ---- sources
    add("## Where the data comes from")
    add("")
    add("- **Results** — AEW.com's results articles for TV shows; Wikipedia's results tables for PPVs "
        "(more detailed). Winners in recaps that don't say \"def.\" are read from the write-up and marked *auto-read* "
        "until a second source confirms them.")
    add("- **Second source** — every Dynamite, Collision and Rampage is checked against TheSmackDownHotel's yearly results "
        "pages. A winner AEW.com states outright is never changed; auto-read winners are confirmed or corrected, and missing "
        "matches and shows are added. Battle of the Belts comes from Wikipedia. Hand-checked decisions are in "
        "`data/crosscheck_fixes.json`; every change made is in `data/sources/crosscheck_log.json`.")
    add("- **Title histories** — Wikipedia's championship pages; a clear match result overrides them if they disagree.")
    add("- **Roster, show logos, upcoming shows** — AEW.com. **Theme songs** — songs, artists and dates from TheSmackDownHotel's wrestler profiles (twice a month), playable videos from the AEW Music YouTube channel; hand-checked decisions in `data/theme_fixes.json` and `data/theme_videos.json`.")
    add("- **Updates** — automatically every 6 hours, every 15 minutes while a show is on, and whenever a moderator "
        "saves a result.")
    add("")

    # ---- files
    add("## Where things are in this repo")
    add("")
    add("| Where | What |")
    add("|---|---|")
    add("| `docs/` | The website itself (GitHub Pages) |")
    add("| `docs/data/events/<year>.json` | Every show and match for that year |")
    add("| `docs/data/titles.json`, `title_timelines.json` | Title reigns and title matches |")
    add("| `docs/data/w/<wrestler>.json` | Each wrestler's matches, timeline and theme songs |")
    add("| `docs/data/overrides.json` | Results you set in moderator mode |")
    add("| `data/manual_events.json` | Shows entered by hand (with their source) |")
    add("| `data/logos/<show>.png` | Show logos you supplied (these win over downloaded ones) |")
    add("| `data/name_overrides.json`, `data/team_members.json` | Name fixes and team line-ups |")
    add("| `data/sources/` | Raw copies of the AEW.com, Wikipedia and TheSmackDownHotel pages the data is built from |")
    add("| `scraper/` | The code that downloads and builds everything |")
    add("| `.github/workflows/` | The automatic update schedules |")
    add("")

    # ---- change log (a shallow checkout has no history: keep the last full log instead)
    shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT,
                             capture_output=True, text=True).stdout.strip() == "true"
    old = (ROOT / "ARCHIVE.md").read_text() if (ROOT / "ARCHIVE.md").exists() else ""
    if shallow and "## Change log" in old:
        L.append(old[old.index("## Change log"):].rstrip("\n"))
        (ROOT / "ARCHIVE.md").write_text("\n".join(L) + "\n")
        return ROOT / "ARCHIVE.md"
    human, bot = _git_log()
    add("## Change log")
    add("")
    if bot:
        week = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
        add(f"Automatic data updates: **{sum(1 for r in bot if r[0] >= week)}** in the last 7 days "
            f"(latest {_et(bot[0][0])}).")
        add("")
    if human:
        add("| Date | Change |")
        add("|---|---|")
        for when, _, msg in human:
            add(f"| {_d(when)} | {msg.replace('|', '/')} |")
    else:
        add("*History isn't available in this copy of the repo.*")
    add("")

    (ROOT / "ARCHIVE.md").write_text("\n".join(L) + "\n")
    return ROOT / "ARCHIVE.md"


if __name__ == "__main__":
    print(write_report())
