"""Turn the raw event store into the small JSON files the website reads."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .parse import norm_name

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
SRC = ROOT / "data" / "sources"
ET = ZoneInfo("America/New_York")
MARK = re.compile(r"\{(\d+)\}")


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
    return MARK.sub(lambda m: names.get(m.group(1), "?"), label)


def match_line(m: dict, names: dict) -> str:
    sides = [plain(s, names) for s in m["sides"]]
    if m["res"] == "W":
        return f"{sides[0]} def. {' and '.join(sides[1:])}"
    return " vs. ".join(sides)


def build_all():
    events = []
    for p in sorted((DATA / "events").glob("*.json")):
        events.extend(_load(p, {}).values())
    events.sort(key=lambda e: (e["date"], e["id"]))
    now = datetime.now(timezone.utc).isoformat(timespec="minutes")
    today = datetime.now(ET).date().isoformat()

    # latest name for every wrestler id
    names: dict[str, str] = {}
    for e in events:
        names.update(e.get("names", {}))
    upcoming_src = _load(SRC / "cm_upcoming.json", {})
    for e in upcoming_src.values():
        for k, v in e.get("names", {}).items():
            names.setdefault(k, v)

    # ---- index of shows
    index = []
    for e in reversed(events):
        main = e["matches"][-1] if e["matches"] else None
        index.append({
            "id": e["id"], "n": e["name"], "d": e["date"], "c": e["cat"], "t": e.get("type"),
            "v": e.get("venue"), "l": e.get("loc"), "k": len(e["matches"]),
            "me": match_line(main, e.get("names", names)) if main else None,
        })
    years = sorted({e["date"][:4] for e in events}, reverse=True)

    # ---- wrestler records
    rec = defaultdict(lambda: {"all": [0, 0, 0], "ppv": [0, 0, 0], "year": defaultdict(lambda: [0, 0, 0]),
                               "m": [], "opp": defaultdict(lambda: [0, 0, 0]), "tm": Counter(),
                               "first": None, "last": None})
    for e in events:
        ppv = e["cat"] == "PPV"
        y = e["date"][:4]
        for i, m in enumerate(e["matches"]):
            if m["res"] not in ("W", "D"):
                continue
            sides = m["ids"]
            for si, side in enumerate(sides):
                if m["res"] == "W":
                    slot, code = (0, "W") if si == 0 else (1, "L")
                else:
                    slot, code = 2, "D"
                for wid in side:
                    r = rec[wid]
                    r["all"][slot] += 1
                    r["year"][y][slot] += 1
                    if ppv:
                        r["ppv"][slot] += 1
                    r["m"].append([e["id"], i, code])
                    r["first"] = r["first"] or e["date"]
                    r["last"] = e["date"]
                    for oi, other in enumerate(sides):
                        if oi == si:
                            r["tm"].update(x for x in other if x != wid)
                        else:
                            for o in other:
                                r["opp"][o][slot] += 1

    wrestlers = {}
    for wid, r in rec.items():
        key = str(wid)
        nm = names.get(key, "?")
        wrestlers[key] = [nm, *r["all"], r["first"], r["last"]]
        opp = sorted(r["opp"].items(), key=lambda kv: -sum(kv[1]))[:20]
        _save(DATA / "w" / f"{wid}.json", {
            "id": wid, "name": nm, "all": r["all"], "ppv": r["ppv"],
            "year": {k: v for k, v in sorted(r["year"].items(), reverse=True)},
            "m": list(reversed(r["m"])),
            "opp": [[o, *v] for o, v in opp],
            "partners": [[p, c] for p, c in r["tm"].most_common(10)],
        })
    # wrestlers only announced for upcoming shows still need a name for links
    for k, v in names.items():
        wrestlers.setdefault(k, [v, 0, 0, 0, None, None])

    # ---- upcoming schedule (AEW dates + Cagematch cards)
    stored = {str(e["id"]): e for e in events}
    aew = [a for a in _load(SRC / "aew_events.json", []) if a.get("date") and a["date"] >= today]
    shows = {}
    for a in aew:
        shows.setdefault(a["date"], {"date": a["date"], "aew": [], "cards": []})["aew"].append(a)
    for e in sorted(upcoming_src.values(), key=lambda e: e["date"] or ""):
        if not e.get("date") or e["date"] < today:
            continue
        s = shows.setdefault(e["date"], {"date": e["date"], "aew": [], "cards": []})
        if e["id"] and str(e["id"]) in stored and stored[str(e["id"])]["matches"]:
            s["cards"].append({"id": e["id"], "name": e["name"], "cat": e.get("cat"), "done": True})
        else:
            s["cards"].append({k: e.get(k) for k in ("id", "name", "cat", "type", "venue", "loc", "matches")})
    upcoming = sorted(shows.values(), key=lambda s: s["date"])

    # ---- roster portraits matched to Cagematch ids
    overrides = _load(ROOT / "data" / "name_overrides.json", {})
    by_norm: dict[str, str] = {}
    for key, w in sorted(wrestlers.items(), key=lambda kv: kv[1][5] or ""):  # most recent wins
        by_norm[norm_name(w[0])] = key
    roster = []
    for r in _load(SRC / "aew_roster.json", []):
        cm = overrides.get(r["name"]) or by_norm.get(norm_name(r["name"]))
        roster.append({**r, "cm": int(cm) if cm else None})

    _save(DATA / "index.json", {"updated": now, "years": years, "events": index})
    _save(DATA / "wrestlers.json", wrestlers)
    _save(DATA / "upcoming.json", {"updated": now, "shows": upcoming})
    _save(DATA / "roster.json", roster)
