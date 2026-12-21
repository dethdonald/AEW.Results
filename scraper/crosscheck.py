"""Checks every Dynamite, Collision and Rampage against a second source (TheSmackDownHotel).

For each show:
  - a winner both sources agree on is confirmed (it then counts in records)
  - a match whose winner AEW's recap never made clear gets one
  - a winner we only auto-read from the recap's prose is replaced when the second source disagrees
  - a match missing from AEW's recap is added
A winner AEW.com states outright ("A def. B") is never changed here: disagreements are only listed.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date, timedelta
from difflib import SequenceMatcher
from pathlib import Path

from .common import ascii_fold, clean, join_names

KINDS = ("Dynamite", "Collision", "Rampage")
ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "data" / "sources" / "tsh"
FIXES = ROOT / "data" / "crosscheck_fixes.json"
VERB = re.compile(r"(?i)\s+defea(?:ts?|st)\s+")
NOWIN = re.compile(r"(?i)\s+(?:ends?|ended)\s+in\s+(?:a\s+)?(.+)$")
VIA = re.compile(r"(?i)\bvia\s+(.+?)(?=\s+to\s+(?:retain|win)|\s*[;\[(]|\.\s|$)")
TAIL = re.compile(r"(?i)\s+(?:to\s+(?:retains?|win|unify|become|earn|advance|qualify)\b|via\b|by\s+(?:DQ|disqual|count|forfeit|ref)).*$")
SENT = re.compile(r"(?<!Jr)(?<!Sr)(?<!Dr)(?<!Mr)(?<!St)\.\s+[A-Z].*$")


def split0(text: str, seps: str) -> list[str]:
    """Split on a separator pattern, ignoring anything inside brackets."""
    out, depth, cur, i = [], 0, "", 0
    rx = re.compile(seps)
    while i < len(text):
        ch = text[i]
        depth += (ch == "(") - (ch == ")" and depth > 0)
        m = rx.match(text, i) if depth == 0 else None
        if m:
            out.append(cur)
            cur, i = "", m.end()
            continue
        cur += ch
        i += 1
    return [clean(x) for x in out + [cur] if clean(x)]


def read_side(text: str, names, people: dict, ident) -> tuple[str, list[str]]:
    """'Trent & The Gunns (Austin & Colten Gunn) (c)' -> (label with {id}s, ids)"""
    champ = bool(re.search(r"(?i)\(c\)", text))
    text = clean(re.sub(r"(?i)\(c\)|\[[^\]]*\]|\(\s*(?:w/|with)[^)]*\)", " ", text))

    def walk(t):
        items = split0(t, r"\s*(?:,|&)\s*")
        last = items[-1].split() if items else []
        labs, ids = [], []
        for it in items:
            m = re.match(r"^(.*?)\s*\((.*?)\)*$", it) if "(" in it else None
            if m:
                inner = it[it.index("(") + 1:]
                inner = inner[:-1] if inner.endswith(")") else inner
                il, ii = walk(inner)
                ids += ii
                labs.append(f"{m.group(1)} ({join_names(il)})" if m.group(1) else join_names(il))
                continue
            it = it.strip("() ")
            if len(it.split()) == 1 and len(last) == 2 and it != items[-1]:  # "Austin & Colten Gunn"
                full = f"{it} {last[1]}"
                sid, nm = names.find(full)
                if sid and len(ascii_fold(nm).split()) >= 2 and ascii_fold(nm).split()[-1].lower() == ascii_fold(last[1]).lower():
                    it = full
            sid, nm = ident(it, names, people)
            labs.append("{%s}" % sid if sid else nm)
            if sid:
                ids.append(sid)
        return labs, ids
    labs, ids = walk(text)
    return join_names(labs) + (" (c)" if champ else ""), list(dict.fromkeys(ids))


def read_row(stip: str, text: str, names, people: dict, ident) -> dict | None:
    m, multi = VERB.search(text), False
    if m:
        res, left, right = "W", text[:m.start()], text[m.end():]
        via = VIA.search(right)
        method = clean(via.group(1)) if via else None
        right = TAIL.sub("", SENT.sub("", right.split(";")[0]))
        sides = [left] + losers(right)
        multi = len(split0(left, r"\s+and\s+")) > 1  # "A and B defeat C": both went through
    else:
        n = NOWIN.search(text)
        if not n:
            return None
        res, method = "D", re.sub(r"(?i)^draw via\s+|\s*[;(].*$", "", n.group(1))
        sides = split0(text[:n.start()], r"\s+vs\.?\s+")
        if len(sides) < 2:
            return None
        method = clean(method)
        method = method[:1].upper() + method[1:]
    lab, ids = zip(*(read_side(s, names, people, ident) for s in sides))
    return {"type": stip, "res": res, "sides": list(lab), "ids": list(ids), "method": method, "multi": multi,
            "newchamp": bool(re.search(r"(?i)to win the .*?titles?", text)), "raw": text}


def losers(t: str) -> list[str]:
    """'A, B and C' is three opponents; 'A, B & C' is one team."""
    parts = split0(t, r"\s+and\s+")
    if len(parts) < 2:
        return [clean(t)]
    return [x for p in parts[:-1] for x in ([p] if "&" in re.sub(r"\([^()]*(?:\([^()]*\)[^()]*)*\)", "", p) else split0(p, r"\s*,\s*"))] + [parts[-1]]


def load(names, people, ident) -> dict:
    """(date, show) -> matches"""
    out = {}
    for f in sorted(STORE.glob("*.json")):
        for s in json.loads(f.read_text(encoding="utf-8"))["shows"]:
            rows = [r for r in (read_row(a, b, names, people, ident) for a, b in s["matches"]) if r]
            if rows:
                out.setdefault((s["date"], s["show"]), []).extend(rows)
    return out


def _toks(m: dict, names: dict) -> list[set]:
    out = []
    for lab, ids in zip(m["sides"], m["ids"]):
        t = set(ids)
        plain = re.sub(r"\{[^}]*\}|\(c\)", " ", lab)
        t |= {w for w in re.findall(r"[a-z0-9]+", ascii_fold(plain).lower()) if len(w) > 2 and w not in ("the", "and")}
        out.append(t)
    return out


def score(a: dict, b: dict, names: dict) -> float:
    """How alike two matches' line-ups are, 0-1, whichever side won."""
    ia, ib = {i for s in a["ids"] for i in s}, {i for s in b["ids"] for i in s}
    if ia & ib:
        base = len(ia & ib) / max(1, min(len(ia), len(ib)))
        cover = len(ia & ib) / max(1, len(ia | ib))
        return 0.5 * base + 0.5 * cover
    ta, tb = set().union(*_toks(a, names)), set().union(*_toks(b, names))
    return 0.6 * len(ta & tb) / max(1, len(ta | tb))


def _words(m: dict, names: dict) -> list[str]:
    out = []
    for lab in m["sides"]:
        t = re.sub(r"\{([^}]*)\}", lambda x: names.get(x.group(1), x.group(1)), re.sub(r"\(c\)", " ", lab))
        out += [w for w in re.findall(r"[a-z0-9]+", ascii_fold(t.replace("'", "").replace("’", "")).lower())
                if len(w) > 2 and w not in ("the", "and", "team")]
    return list(dict.fromkeys(out))


def fuzzy(a: dict, b: dict, names: dict) -> float:
    """Likeness of the names as written, forgiving typos ('Lancer Archer', 'Bryce Donovon')."""
    wa, wb = _words(a, names), _words(b, names)
    if not wa or not wb:
        return 0
    like = lambda x, ys: max(SequenceMatcher(None, x, y).ratio() for y in ys)
    sa = sum(like(x, wb) >= 0.8 for x in wa) / len(wa)
    sb = sum(like(x, wa) >= 0.8 for x in wb) / len(wb)
    return (sa + sb) / 2


def pair(ours: list[dict], theirs: list[dict], names: dict) -> list[tuple[int, int, float]]:
    ui, uj, out = set(), set(), []
    for fn, floor in ((score, 0.45), (fuzzy, 0.5), (score, 0.3)):
        cand = sorted(((fn(o, t, names), i, j) for i, o in enumerate(ours) if i not in ui
                       for j, t in enumerate(theirs) if j not in uj), reverse=True)
        for sc, i, j in cand:
            if sc < floor:
                break
            if i in ui or j in uj:
                continue
            ui.add(i); uj.add(j); out.append((i, j, sc))
    return out


def same_winner(o: dict, t: dict) -> int | None:
    """Index of our side that the second source says won (None: can't tell)."""
    w = set(t["ids"][0])
    best = [(len(w & set(s)), k) for k, s in enumerate(o["ids"])]
    best.sort(key=lambda x: -x[0])
    if best and best[0][0] and (len(best) == 1 or best[0][0] > best[1][0]):
        return best[0][1]
    lose = set().union(*map(set, t["ids"][1:])) if len(t["ids"]) > 1 else set()
    if len(o["ids"]) == 2:
        l = [len(lose & set(s)) for s in o["ids"]]
        if l[0] != l[1]:
            return 1 - (0 if l[0] > l[1] else 1)
    return None


def assign(events: list[dict], theirs: dict, names: dict) -> tuple[dict, list]:
    """Which of the second source's shows each event of ours covers -> ({event index: [keys]}, unmatched keys).
    Same show and date first; then the same show a few days off with the same matches (taped shows, wrong
    dates); then a combined night, which is one event here and two there."""
    got, left = defaultdict(list), []
    exact = {(e["date"], e["cat"]): i for i, e in enumerate(events) if e["cat"] in KINDS}
    for key in theirs:
        if key in exact:
            got[exact[key]].append(key)
        else:
            left.append(key)
    rest = []
    for key in left:
        d, kind = date.fromisoformat(key[0]), key[1]
        best = (0, None)
        for i, e in enumerate(events):
            gap = abs((date.fromisoformat(e["date"]) - d).days)
            if gap > 4 or (e["cat"] != kind and gap > 1) or e["cat"] not in KINDS + ("Special",):
                continue
            if e["cat"] == kind and got.get(i):
                continue  # that one already has its own listing
            n = len([1 for *_, sc in pair(e["matches"], theirs[key], names) if sc >= 0.6])
            sc = n / len(theirs[key]) - gap * 0.02
            if n and sc > best[0]:
                best = (sc, i)
        if best[0] >= 0.3 or (best[0] >= 0.15 and events[best[1]]["cat"] == kind):  # our recap was thin
            got[best[1]].append(key)
        else:
            rest.append(key)
    return dict(got), rest


SHOT = re.compile(r"(?i)contender|eliminator|qualif|\b(?:wins?|winners?|earns?|gets?|shot|spot)\b|tournament")


def _title(stip: str) -> str | None:
    if SHOT.search(stip):
        return None
    m = re.search(r"((?:AEW|ROH|TNA|CMLL|NJPW|IWGP|NWA|AAA)[^:\"]*?Championship|FTW Championship|Continental Crown Championship)", stip)
    return m.group(1).replace("Championship", "Title") if m else None


def _new(t: dict) -> dict:
    typ = t["type"] or ("Singles match" if all(len(i) <= 1 for i in t["ids"]) and len(t["ids"]) == 2 else "")
    m = {"type": typ, "title": _title(t["type"]), "res": t["res"], "sides": t["sides"], "ids": t["ids"], "src2": 1}
    if t["method"]:
        m["method"] = t["method"]
    if t["newchamp"] and m["title"]:
        m["tc"] = True
    return m


def _junk(m: dict, known: set) -> int:
    """How much of a line-up we failed to recognise."""
    n = sum(i not in known for s in m["ids"] for i in s) + sum(not s for s in m["ids"])
    return n + len(re.findall(r"[“”\"?]", " ".join(m["sides"])))


PLACEHOLDER = re.compile(r"(?i)\b(?:card|member|joker|mystery|opponent|masked|former|debut|challenge)\b")


def _other_opponent(o: dict, t: dict, names: dict) -> bool:
    """A singles match where the two sources agree on one wrestler and name two different others."""
    if len(o["sides"]) != 2 or len(t["sides"]) != 2 or any(len(s) != 1 for s in o["ids"] + t["ids"]):
        return False
    a, b = {s[0] for s in o["ids"]}, {s[0] for s in t["ids"]}
    if len(a & b) != 1:
        return False
    x, y = (names.get(next(iter(d)), next(iter(d))).lower() for d in (a - b, b - a))
    if PLACEHOLDER.search(x):
        return False
    return max(SequenceMatcher(None, p, q).ratio() for p in x.split() for q in y.split()) < 0.7


def _put_first(m: dict, k: int):
    order = [k] + [x for x in range(len(m["sides"])) if x != k]
    for f in ("sides", "ids", "mgr", "mgr_ids", "teams"):
        if isinstance(m.get(f), list) and len(m[f]) == len(order):
            m[f] = [m[f][x] for x in order]


def apply(events: list[dict], theirs: dict, names: dict, known: set, log: list) -> list[dict]:
    """Checks and completes the weekly shows in place; returns shows we didn't have at all.
    `known`: wrestlers with a page of their own (not a name read once from a recap)."""
    fixes = json.loads(FIXES.read_text(encoding="utf-8")) if FIXES.exists() else {}
    drops = fixes.get("drop", {})
    for e in events:
        for bit in drops.get(e["id"], []):
            keep = [m for m in e["matches"] if bit not in " vs ".join(m["sides"])]
            for m in e["matches"]:
                if m not in keep:
                    log.append(["dropped", e["id"], " vs ".join(m["sides"])])
            e["matches"] = keep
        e["date"] = fixes.get("date", {}).get(e["id"], e["date"])  # recap was dated the day after the show
    got, missing = assign(events, theirs, names)
    for i, keys in got.items():
        e = events[i]
        T = [t for k in sorted(keys, key=lambda k: KINDS.index(k[1])) for t in theirs[k]]
        P = pair(e["matches"], T, names)
        where = {j: e["matches"][i_] for i_, j, _ in P}
        for i_, j, sc in P:
            o, t = e["matches"][i_], T[j]
            was = o["res"], bool(o.get("inferred")), " vs ".join(o["sides"])
            if t["multi"]:
                log.append(["unclear", e["id"], was[2], t["raw"]])
                continue
            stated = o["res"] in ("W", "D") and not o.get("inferred")
            if any(w in (o["ids"][0] or []) for w in fixes.get("winner", {}).get(e["id"], [])):
                # checked by hand: AEW's recap (and other reports) say our winner is right and the second source isn't
                log.append(["second source wrong", e["id"], was[2], t["raw"]])
                o.pop("inferred", None)
                o["res"], o["ok2"] = "W", 1
                continue
            k0 = same_winner(o, t) if t["res"] == "W" else 0
            other = _other_opponent(o, t, names)
            if other and any(k in was[2] for k in fixes.get("keep", {}).get(e["id"], [])):  # checked by hand: AEW's own recap describes this opponent
                log.append(["opponent differs", e["id"], was[2], t["raw"]])
            elif {x for s_ in o["ids"] for x in s_} != {x for s_ in t["ids"] for x in s_} or len(o["ids"]) != len(t["ids"]):
                tj, oj = _junk(t, known), _junk(o, known)
                nt, no = len({x for s_ in t["ids"] for x in s_}), len({x for s_ in o["ids"] for x in s_})
                lost = {x for s_ in o["ids"] for x in s_} - {x for s_ in t["ids"] for x in s_}
                if any(names.get(x, x).split()[-1].lower() in t["raw"].lower() for x in lost if x in known):
                    pass  # it names them too, in a way that couldn't be read: ours is the fuller line-up
                elif tj < oj or (tj == oj and (not stated or nt > no or len(o["ids"]) != len(t["ids"]))):
                    k = same_winner(o, t)
                    if not (stated and t["res"] == "W" and k not in (0, None)):
                        o["sides"], o["ids"] = list(t["sides"]), [list(x) for x in t["ids"]]
                        for f in ("mgr", "mgr_ids", "teams"):
                            o.pop(f, None)
                        log.append(["line-up", e["id"], was[2], " vs ".join(o["sides"])])
                        if not stated:
                            o["res"] = t["res"]
            if t["res"] == "D":
                if o["res"] != "D" and stated:
                    log.append(["CONFLICT", e["id"], was[2], t["raw"]])
                    continue
                if not stated:
                    o["res"], o["method"] = "D", t["method"]
                    log.append(["draw", e["id"], " vs ".join(o["sides"]), t["raw"]])
            else:
                k = same_winner(o, t)
                if k is None:
                    log.append(["unclear", e["id"], was[2], t["raw"]])
                    continue
                if stated and (o["res"] == "D" or k != 0):
                    log.append(["CONFLICT", e["id"], was[2], t["raw"]])
                    continue
                if not stated:
                    kind = "confirmed" if was[0] == "W" and k == 0 and k0 in (0, None) else "corrected" if was[0] == "W" else "filled"
                    _put_first(o, k)
                    o["res"] = "W"
                    if t["method"] and not o.get("method"):
                        o["method"] = t["method"]
                    log.append([kind, e["id"], " vs ".join(o["sides"]), t["raw"], was[2]])
            o.pop("inferred", None)
            o["ok2"] = 1
            if not o.get("title") and _title(t["type"]) and not SHOT.search(o.get("type") or ""):
                o["title"], o["type"] = _title(t["type"]), t["type"]
            if o.get("title") and t["newchamp"]:
                o["tc"] = True
        # headlines, promos and plugs that were read as matches: no result, and nobody else lists them
        paired = {id(m) for m in where.values()}
        for m in [m for m in e["matches"] if id(m) not in paired]:
            if m["res"] not in ("W", "D"):
                e["matches"].remove(m)
                log.append(["dropped", e["id"], " vs ".join(m["sides"])])
            elif m.get("inferred"):
                log.append(["unconfirmed", e["id"], " vs ".join(m["sides"])])
        # matches the recap left out, put after the one they followed
        prev = None
        for j, t in enumerate(T):
            if j in where:
                prev = where[j]
                continue
            m = _new(t)
            at = next((k + 1 for k, x in enumerate(e["matches"]) if x is prev), 0)
            e["matches"].insert(at, m)
            prev = m
            log.append(["added", e["id"], t["raw"]])
    for e in events:
        for m in e["matches"]:  # not in the second source, confirmed by hand elsewhere
            for c in fixes.get("confirm", {}).get(e["id"], []):
                k = next((n for n, ids in enumerate(m["ids"]) if c["winner"] in ids), None)
                if k is not None and (m.get("inferred") or m["res"] not in ("W", "D")):
                    if c.get("side"):
                        m["sides"][k], m["ids"][k] = c["side"], list(c["ids"])
                    _put_first(m, k)
                    m.pop("inferred", None)
                    m["res"], m["ok2"] = "W", 1
                    log.append(["confirmed by hand", e["id"], " vs ".join(m["sides"]), c["by"]])
    out = []
    for d, kind in missing:
        out.append({"id": f"{d}-aew-{kind.lower()}", "name": f"AEW {kind}", "date": d, "type": "TV-Show", "cat": kind,
                    "venue": None, "loc": None, "matches": [_new(t) for t in theirs[(d, kind)]], "src": "tsh"})
        log.append(["new show", out[-1]["id"], f"{len(out[-1]['matches'])} matches"])
    return out


def drop_repeats(events: list[dict], log: list) -> None:
    """The same match listed twice on one weekly show (once per spelling, or twice in the second source)."""
    for e in events:
        seen, out = set(), []
        for m in e["matches"]:
            key = tuple(frozenset(s) for s in m["ids"]) if all(m["ids"]) else None
            if key and key in seen:
                log.append(["repeat", e["id"], " vs ".join(m["sides"])])
                continue
            seen.add(key)
            out.append(m)
        e["matches"] = out


def split_botb(events: list[dict], specials: list[dict], names: dict, log: list) -> list[dict]:
    """Battle of the Belts ran straight after Rampage or Collision and AEW often posted one recap for
    both: the special gets its own page and its matches leave the weekly show's."""
    add = []
    for sp in specials:
        d = date.fromisoformat(sp["date"])
        near = [e for e in events if abs((date.fromisoformat(e["date"]) - d).days) <= 1]
        own = next((e for e in near if e["cat"] == "Battle of the Belts"), None)
        for e in near:
            if e is own or not re.search(r"(?i)battle of the belts|botb", e["name"]):
                continue
            gone = {i for i, _, sc in pair(e["matches"], sp["matches"], names) if sc >= 0.5}
            e["matches"] = [m for i, m in enumerate(e["matches"]) if i not in gone]
            e["name"] = re.sub(r"(?i)\s*(?:&|:)\s*(?:battle of the belts|botb)\b.*$", "", e["name"])
            sp.setdefault("aew_url", e.get("aew_url"))
            log.append(["split", e["id"], f"{len(gone)} matches to {sp['name']}"])
        if own:
            own.update({k: sp[k] for k in ("name", "matches", "src", "wiki")})
            for k in ("venue", "loc"):
                own[k] = own.get(k) or sp.get(k)
        else:
            add.append(sp)
    return add
