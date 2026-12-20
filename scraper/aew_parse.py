"""Turn AEW's official results articles into structured matches.

Two article styles:
  * mid-2025 onward: each match is a heading, "Tag Team Match: Athena & Billie Starkz def. Charity King & Danni Bee"
  * 2019 to mid-2025: a heading "Bryan Danielson vs. Matt Menard!", then play-by-play ending in the finish
    ("...and pinned Deeb!"). The winner is read from the finishing sentence. These are marked "inferred".
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from .common import ascii_fold, clean, join_names, slugify

MONTHS = {m: i for i, m in enumerate(
    "january february march april may june july august september october november december".split(), 1)}
WEEKLY = [("dynamite", "Dynamite"), ("collision", "Collision"), ("rampage", "Rampage"),
          ("battle of the belts", "Battle of the Belts")]
PPV_NAMES = ["Double or Nothing", "All Out", "Full Gear", "Revolution", "All In", "Forbidden Door", "WrestleDream",
             "Worlds End", "Dynasty", "Redemption", "Wrestle Dynasty", "Grand Slam", "Fight for the Fallen", "Fyter Fest", "Blood & Guts",
             "Winter Is Coming", "Holiday Bash", "New Year's Smash", "Beach Break", "Battle of the Belts"]
PPV_ONLY = {"Double or Nothing", "All Out", "Full Gear", "Revolution", "All In", "Forbidden Door", "WrestleDream",
            "Worlds End", "Dynasty", "Redemption", "Wrestle Dynasty"}

HEAD_TAGS = {"h2", "h3", "h4", "h5", "b"}
WIN_WORDS = re.compile(
    r"(?i)\b(pinned|pins|pinning|pin for|for the pin|scored the pin|gets? the pin|got the pin|three[- ]count|1-2-3|"
    r"for the win|for the victory|picks? up the (?:win|victory)|wins?\b|won\b|victorious|retain(?:s|ed)?\b|"
    r"submission|submits?|submitted|tap(?:ped|s)? out|made \w+ tap|forced \w+ to tap|count[- ]?out|disqualif|"
    r"is the winner|are the winners|eliminat\w+ \w+ (?:to win|for the win)|last (?:man|woman) standing)")
LOSER_SUBJECT = re.compile(r"(?i)\b(tapped out|taps out|tap out|submitted to|was pinned|got pinned|were pinned|"
                           r"was counted out|lost|could not answer|passed out)\b")
DRAW = re.compile(r"(?i)\b(time limit draw|ended in a draw|no contest|double count ?out|double disqualification)\b")
STOP = {"the", "and", "of", "aew", "roh", "champion", "champions", "world", "tnt", "tbs", "tag", "team", "trios",
        "international", "continental", "national", "unified", "women's", "womens", "mr", "jr"}


# ---------------------------------------------------------------- titles / show

def title_date(title: str, published: str) -> str | None:
    t = title.lower()
    pub = date.fromisoformat(published) if published else None

    def sane(d: date) -> str:
        # a typo'd title date ("Fright Night Dynamite Results: October 26" posted Oct 29): results go up
        # the night of the show or the morning after
        if pub and (pub - d).days >= 3 and (pub - d).days < 30:
            return (pub - timedelta(days=1)).isoformat()
        return d.isoformat()
    m = re.search(r"(january|february|march|april|may|june|july|august|september|october|november|december)\s+"
                  r"(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", t)
    if m:
        return sane(date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2))))
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4}))?", t)
    if m and pub:
        mon = next(v for k, v in MONTHS.items() if k.startswith(m.group(1)[:3]))
        y = int(m.group(3)) if m.group(3) else pub.year - (1 if mon == 12 and pub.month == 1 else 0)
        try:
            return sane(date(y, mon, int(m.group(2))))
        except ValueError:
            pass
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b", t)
    if m:
        y = int(m.group(3))
        y = y + 2000 if y < 100 else y
        return date(y, int(m.group(1)), int(m.group(2))).isoformat()
    if published:  # results articles go up the night of the show or the morning after
        d = date.fromisoformat(published)
        return (d - timedelta(days=1)).isoformat()
    return None


def show_of(title: str) -> tuple[str, str]:
    """-> (event name, category)"""
    t = re.sub(r"(?i)\s*(?:[-–—:,]\s*)?(?:full\s+)?results?\b.*$", "", title).strip(" :-–—")
    t = re.sub(r"(?i)\s*(?:[-–—:,]\s*)?(?:show\s+)?recap\b.*$", "", t).strip(" :-–—,")  # "Show Recap, Match Results"
    t = re.sub(r"(?i)^aew\s*:?\s+", "", t)
    low = t.lower()
    weekly = [label for key, label in WEEKLY if key in low]
    special = next((p for p in PPV_NAMES if p.lower() in low), None)
    if weekly:
        base = " & ".join(weekly)
        extra = re.sub(r"(?i)\b(dynamite|collision|rampage|battle of the belts|and|&)\b", "", t).strip(" :-–—&,")
        name = f"AEW {base}" + (f": {extra}" if extra and len(extra) > 2 else "")
        return name, weekly[0]
    cat = "PPV" if special in PPV_ONLY else "Special"
    return f"AEW {t}", cat


# ---------------------------------------------------------------- names

def _tokens(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", ascii_fold(s).lower().replace("’", "'").replace("'", ""))


class Names:
    """Finds known wrestlers inside decorated text like
    'Death Riders’ AEW Continental Champion Jon Moxley (6)'."""

    def is_team(self, text: str) -> bool:
        t = tuple(w for w in _tokens(text) if w != "the")
        return t in self.teams

    def __init__(self, known: dict[str, str], teams: list[str] = ()):
        # known: display name -> id; teams: team/faction names (never people)
        self.teams = {tuple(w for w in _tokens(t) if w != "the") for t in teams}
        self.by_tokens: dict[tuple, str] = {}
        self.name_of: dict[str, str] = {}
        for nm, sid in known.items():
            toks = tuple(_tokens(nm))
            short = tuple(t for t in toks if len(t) > 1 and t not in ("dr", "mr", "ms", "jr", "sr", "dmd"))
            for variant in {toks, short}:  # "Dr. Britt Baker, D.M.D." also as "Britt Baker"
                if variant and (len(variant) > 1 or len(variant[0]) > 2):
                    self.by_tokens.setdefault(variant, sid)
            self.name_of.setdefault(sid, nm)
        self.maxn = max((len(k) for k in self.by_tokens), default=1)

    def find(self, text: str) -> tuple[str | None, str]:
        toks = _tokens(text)
        for n in range(min(self.maxn, len(toks)), 0, -1):
            for i in range(len(toks) - n, -1, -1):  # rightmost first: decorations come before the name
                sid = self.by_tokens.get(tuple(toks[i:i + n]))
                if sid:
                    return sid, self.name_of.get(sid, text)
        return None, text


def _strip_decor(s: str) -> str:
    s = re.sub(r"[“\"][^”\"]*[”\"]", " ", s)                     # quoted nicknames
    s = re.sub(r"\((?:c|c\.|\d+|[\d.]+ pts?)\)", " ", s, flags=re.I)  # champion / tournament points
    s = re.sub(r"^.*?[’']s\s+(?=[A-Z])", "", s) if re.match(r"^[^,&]*?[’']s\s+[A-Z]", s) else s  # "Death Riders’ X"
    s = re.sub(r"^.*\bChampions?\b\s+(?=[A-Z])", "", s)            # "AEW TNT Champion X"
    s = re.sub(r"^(\S+\s+\S+.*?)\s+of\s+(?:the\s+)?[A-Z][^,&]*$", r"\1", s)  # "Jake Doyle of the Don Callis Family"
    s = re.sub(r"^(?:Face|Pillar|Heart|Voice|King|Queen) of (?:the )?[A-Z]\w+\s+", "", s)  # "Face of the Revolution Wardlow"
    return clean(s.strip(" !.:-–—"))


def _split_with(s: str) -> tuple[str, list[str]]:
    mgr = re.findall(r"\((?:w/|with)\s*([^)]*)\)", s, flags=re.I)
    s = re.sub(r"\((?:w/|with)\s*[^)]*\)", " ", s, flags=re.I)
    return clean(s), mgr


def _pieces(s: str, names: "Names | None" = None) -> list[str]:
    parts = [p for p in re.split(r"\s*(?:,|&|\band\b)\s*", s) if p.strip()]
    # "Dante & Darius Martin" -> Dante Martin, Darius Martin (only when that's a known person)
    out = []
    for i, p in enumerate(parts):
        w = p.split()
        if names and len(w) == 1 and i + 1 < len(parts) and len(parts[i + 1].split()) == 2:
            cand = f"{p} {parts[i + 1].split()[-1]}"
            if names.find(cand)[0]:  # even if a lone "Matt" is someone's name somewhere
                p = cand
        out.append(p)
    return out


def side(text: str, names: Names, people: dict) -> tuple[str, list[str], list[str]]:
    """-> (label with {id} markers, wrestler ids, manager ids)"""
    text, mgr_txt = _split_with(text)
    mgr_ids = []
    for mt in mgr_txt:
        for p in _pieces(_strip_decor(mt), names):
            sid, nm = names.find(p)
            if sid:
                mgr_ids.append(sid)
    champ = bool(re.search(r"\(c\.?\)", text, flags=re.I))
    labels, ids = [], []
    dash = re.match(r"^([^—–(]{2,60}?)\s*[—–]\s*(.+)$", re.sub(r"\((?:c|c\.|\d+)\)", "", text, flags=re.I).strip())
    if dash:  # "The Acclaimed—Anthony Bowens & Max Caster"
        text = f"{dash.group(1)} ({dash.group(2)})"
    # "Team Name (A & B)" or "Team Name (A, B & C)"
    team = re.match(r"^(.*?)\s*\(([^()]*)\)\s*$", re.sub(r"\((?:c|c\.|\d+)\)", "", text, flags=re.I).strip())
    if team and re.search(r"&|,|\band\b|—", team.group(2)):
        tname = _strip_decor(team.group(1))
        inner = team.group(2).replace("—", "&")
        members = []
        for p in _pieces(_strip_decor(inner), names):
            sid, nm = _ident(p, names, people)
            members.append("{%s}" % sid if sid else nm)
            if sid:
                ids.append(sid)
        label = f"{tname} ({join_names(members)})"
    else:
        for p in _pieces(_strip_decor(text), names):
            sid, nm = _ident(p, names, people)
            labels.append("{%s}" % sid if sid else nm)
            if sid:
                ids.append(sid)
        label = join_names(labels)
    return (label + " (c)" if champ else label), ids, mgr_ids


def _ident(piece: str, names: Names, people: dict) -> tuple[str | None, str]:
    piece = _strip_decor(piece)
    sid, nm = names.find(piece)
    if sid:
        return sid, nm
    words = piece.split()
    if names.is_team(piece) or re.search(r"(?i)\b(match|tournament|history|title|championship|qualifier|final|"
                                         r"quarterfinal|semifinal|round|eliminator|order|family|club|kingdom)\b|[—–]", piece) \
            or piece[:1].islower():
        return None, piece
    if re.search(r"[!()?;:]|^(?:jr|sr|dr|d\.m\.d)\b", piece, flags=re.I):
        return None, piece
    if 2 <= len(words) <= 4 and all(w[:1].isupper() or w[:1].isdigit() for w in words if w.lower() not in STOP):
        sid = slugify(piece)
        people[sid] = piece
        return sid, piece
    return None, piece


# ---------------------------------------------------------------- matches

LEADIN = re.compile(r"(?i)^(?:[-•*]\s*)?(?:match\s*#?\d+\s*[:.-]\s*|up next\s*[:,-]?\s*|next\s*[:,-]\s*|"
                    r"this was followed by\s+|then,?\s+|it was time for\s+|opening (?:the|tonight’s) show\s*[:,-]?\s*|"
                    r"in the main event,?\s*[:-]?\s*|main event\s*[:-]\s*|out next\s*[:,-]?\s*)")
PREVIEW = re.compile(r"(?i)just announced|next week|this (?:friday|saturday|wednesday|sunday)|coming up|don[’']t miss|"
                     r"be sure to|upcoming|announced for|set for|on the next|tune in|order the replay|watch the replay")


def _type_and_rest(h: str) -> tuple[str, str]:
    h = LEADIN.sub("", h.strip())
    m = re.match(r"^(.{3,120}?)\s*[—–]\s*(.*)$", h)
    if m and re.search(r"(?i)match|championship|title|tournament|eliminator|qualifier|final", m.group(1)) \
            and " vs" not in m.group(1).lower() and " def. " not in m.group(1):
        return clean(m.group(1)), m.group(2)
    m = re.match(r"^([^:]{3,120}?):\s+(.*)$", h)
    if m and " def. " not in m.group(1) and " vs" not in m.group(1).lower():
        return clean(m.group(1)), m.group(2)
    return "", h


def _multi(mtype: str) -> bool:
    return bool(re.search(r"(?i)\bway\b|triple threat|battle royal|gauntlet|scramble|rumble|casino|ladder match", mtype)) \
        and not re.search(r"(?i)tag", mtype)


def match_from_def(heading: str, names: Names, people: dict, pending_type: str = "") -> dict | None:
    mtype, rest = _type_and_rest(heading)
    mtype = mtype or pending_type
    if " def. " not in rest:
        return None
    win, lose = rest.split(" def. ", 1)
    lose = re.sub(r"\s+(?:to (?:retain|win|become|advance|earn)|by|via|in)\b.*$", "", lose, flags=re.I)
    lose_sides = re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", lose) if _multi(mtype) else [lose]
    return _build(mtype, [win] + lose_sides, "W", names, people)


def _build(mtype, raw_sides, res, names, people, method=None, inferred=False):
    sides, ids, mgr, mgr_ids = [], [], [], []
    for r in raw_sides:
        lab, i, mi = side(r, names, people)
        sides.append(lab)
        ids.append(i)
        mgr_ids.append(mi)
        mgr.append(join_names(["{%s}" % x for x in mi]) or None)
    title = None
    tm = re.search(r"(?i)((?:AEW|ROH|TNA|CMLL|NJPW|IWGP|NWA)[^:]*?(?:Championship|Title))", mtype)
    if tm:
        title = re.sub(r"(?i)championship", "Title", tm.group(1)).strip()
    m = {"type": mtype, "title": title, "res": res, "sides": sides, "ids": ids}
    if title and res == "W" and "(c)" not in sides[0] and any("(c)" in x for x in sides[1:]):
        m["tc"] = True
    if method:
        m["method"] = method
    if any(mgr_ids):
        m["mgr"], m["mgr_ids"] = mgr, mgr_ids
    if inferred:
        m["inferred"] = True
    return m


FINISH = re.compile(
    r"(?i)\b(pinned|pins (?:him|her|them|\w+)|scored the pin|for the pin|gets? the pin|got the pin|picks? up the pin|"
    r"to pin|three[- ]count|1-2-3|for the (?:win|victory|three)|picks? up the (?:win|victory)|"
    r"finished (?:the match|him|her|it|off)|advances?\b|advanced\b|and still\b|and new\b|is the new|are the new|"
    r"retains?\b|retained\b|wins? the match|won the match|winners?\b|victory\b|"
    r"tapped (?:him|her|them|\w+) out|forced \w+ to tap|made \w+ tap|submitted \w+|submission victory|"
    r"tapped out|taps out|tap out|submitted to|was pinned|got pinned|were pinned|counted out|disqualified|"
    r"declared the winners?|couldn[’']t answer|could not answer)")
LOSER_VERB = re.compile(r"(?i)^(tapped out|taps out|tap out|submitted to|was pinned|got pinned|were pinned|counted out|disqualified|couldn[’']t answer|could not answer)$")
NOT_FINISH = re.compile(r"(?i)near ?fall|two[- ]count|kick(?:ed|s)? out|pin attempt|nearly|almost|attempted|tried|"
                        r"went for|looked for|broke up|break up|but \w+ (?:kicked|got) |rope break|to break")


def _side_keys(side_names: list[list[str]]) -> list[set]:
    keys = []
    for names in side_names:
        toks = set()
        for nm in names:
            toks.update(w for w in _tokens(_strip_decor(nm)) if len(w) > 2 and w not in STOP)
        keys.append(toks)
    common = set.intersection(*keys) if keys else set()
    return [k - common for k in keys]


CLAUSE = re.compile(r"(?i)\s*(?:,|;|—|–|\bbut\b|\bhowever\b|\bthen\b|\band\b|\bwhen\b|\bafter\b|\bbefore\b|\buntil\b|\bas\b)\s*")
PRONOUN = re.compile(r"(?i)^(?:he|she|they|the champion|the challenger)\b")


def winner_from_prose(paragraphs: list[str], side_names: list[list[str]]) -> int | None:
    """Index of the winning side: every finishing sentence votes, the first one counts double."""
    votes = {}
    first = True
    for i in range(len(paragraphs)):
        w = _first_finish(paragraphs[i:i + 1], side_names, carry=paragraphs[:i])
        if w is not None:
            votes[w] = votes.get(w, 0) + (2 if first else 1)
            first = False
    if not votes:
        return None
    best = sorted(votes.items(), key=lambda kv: -kv[1])
    if len(best) > 1 and best[0][1] == best[1][1]:
        return None  # a tie means we can't tell
    return best[0][0]


def _first_finish(paragraphs: list[str], side_names: list[list[str]], carry=()) -> int | None:
    """Index of the winning side, from the first finishing sentence of the write-up.

    The winner is the subject of the clause that finishes the match:
      "Page tried the lariat but CM Punk countered with the GTS and pinned Page" -> Punk
      "When Deonna turned around, Toni drilled Deonna with a piledriver and pinned her" -> Toni
    For loser phrases ("...and Okada tapped out") the person named right before them lost."""
    keys = _side_keys(side_names)
    if not keys or not all(keys):
        return None

    def mentions(text):
        out = []
        for t in _tokens(text):
            hit = [i for i, k in enumerate(keys) if t in k]
            if len(hit) == 1:
                out.append(hit[0])
        return out

    prev_subject = None
    for para in paragraphs:
        if re.match(r"^[“\"]", para.strip()):  # commentary quote, not play-by-play
            continue
        for sent in re.split(r"(?<=[.!?…])\s+", para):
            for fm in FINISH.finditer(sent):
                before = sent[:fm.start()]
                if NOT_FINISH.search(before[-60:] + " " + fm.group(0)):
                    continue
                verb = fm.group(1).lower()
                if LOSER_VERB.match(verb):
                    mb = mentions(before)
                    if mb and len(keys) == 2:
                        return 1 - mb[-1]
                    continue
                clauses = [c for c in CLAUSE.split(before) if c and c.strip()]
                for c in reversed(clauses):
                    m = mentions(c)
                    if PRONOUN.match(c.strip()) and prev_subject is not None:
                        return prev_subject
                    if m:
                        return m[0]
                ma = mentions(sent[fm.end():])  # "And still TNT Champion... Darby Allin!"
                if ma and not clauses:
                    return ma[0]
                if prev_subject is not None and (not clauses or PRONOUN.match(clauses[-1].strip())):
                    return prev_subject
            m = mentions(sent)
            if m:
                prev_subject = m[0]
    return None


def parse_article(art: dict, names: Names, people: dict) -> dict | None:
    title = art.get("title", "")
    d = title_date(title, art.get("date"))
    if not d:
        return None
    name, cat = show_of(title)
    blocks = art.get("blocks", [])
    matches = []
    pending, pending_type, prose = None, "", []

    def close():
        nonlocal pending, prose
        if pending:
            mtype, raw_sides, head = pending
            draw = DRAW.search(head) or next((DRAW.search(p) for p in prose[-2:] if DRAW.search(p)), None)
            if draw:
                matches.append(_build(mtype, raw_sides, "D", names, people, method=draw.group(1).capitalize()))
            else:
                tmp = _build(mtype, raw_sides, "U", names, people)
                side_names = [[names.name_of.get(i, i) for i in ids] + [s] for ids, s in zip(tmp["ids"], raw_sides)]
                w = winner_from_prose(prose, side_names)
                if w is not None:
                    raw = raw_sides[w:w + 1] + raw_sides[:w] + raw_sides[w + 1:]
                    matches.append(_build(mtype, raw, "W", names, people, inferred=True))
                else:
                    tmp["res"] = "O"
                    tmp["inferred"] = True
                    matches.append(tmp)
        pending, prose = None, []

    preview = False
    for tag, txt in blocks:
        is_head = tag in HEAD_TAGS
        if is_head and PREVIEW.search(txt) and " def. " not in txt:
            close()
            preview = True
            continue
        if preview and is_head and not re.search(r"\s+vs\.?\s+|\bdef\.", txt):
            pass
        if preview and (re.match(r"^\s*[-•*]", txt) or (is_head and re.search(r"\s+vs\.?\s+", txt))):
            continue
        if is_head or " def. " in txt[:200]:
            if " def. " in txt and len(txt) < 260:
                close()
                m = match_from_def(txt, names, people, pending_type)
                if m:
                    matches.append(m)
                pending_type = ""
                continue
            vs = re.search(r"\s+vs\.?\s+", txt)
            if is_head and vs and len(txt) < 260 and not re.match(r"^\s*[-•*]", txt):
                close()
                mtype, rest = _type_and_rest(txt.rstrip("!"))
                rest = re.sub(r"\s*[-–—]\s*(?:time limit draw|no contest).*$", lambda x: x.group(0), rest, flags=re.I)
                raw_sides = [p for p in re.split(r"\s+vs\.?\s+", re.sub(r"[!]+$", "", rest)) if p.strip()]
                if len(raw_sides) >= 2:
                    pending = (mtype or pending_type, raw_sides, txt)
                pending_type = ""
                continue
            if is_head:
                close()
                if re.search(r"(?i)(match|championship|title|eliminator|final|qualifier|tournament)\W*$", txt) and len(txt) < 90:
                    pending_type = txt.rstrip("!:")
                else:
                    pending_type = ""
                continue
        elif pending:
            prose.append(txt)
    close()
    # the summary list at the top repeats the result headings: keep each match once
    seen, unique = set(), []
    for m in matches:
        key = (tuple(m["sides"]), m["res"])
        if key not in seen:
            seen.add(key)
            unique.append(m)
    matches = unique
    if not matches:
        return None
    venue, loc = location_of(blocks)
    return {"id": f"{d}-{slugify(name)}", "name": name, "date": d, "type": "TV-Show" if cat not in ("PPV", "Special") else (
        "Pay Per View" if cat == "PPV" else None), "cat": cat, "venue": venue, "loc": loc, "matches": matches,
        "src": "aew", "aew_url": art.get("url")}


# ---------------------------------------------------------------- where the show was

_VENUE = r"([A-Z0-9][\w.'’&–-]*(?:\s+(?:[A-Z0-9–-][\w.'’&–-]*|of|at|on|the|de|del|–|-)){0,8})"
_PLACE = r"([A-Z][\w.'’-]*(?:\s[A-Z][\w.'’-]*){0,3},\s*(?:[A-Z]{2}\b|[A-Z][a-z]+(?:\s[A-Z][a-z]+)?))"
LOC_PATTERNS = [
    re.compile(r"(?:from|at|inside|in)\s+(?:the\s+)?(?:historic\s+|legendary\s+|iconic\s+|sold[- ]out\s+|famed\s+)?" + _VENUE + r"\s+in\s+" + _PLACE),
]
CITY_ONLY = [
    re.compile(r"(?:live from|from|in)\s+" + _PLACE + r"(?=[\s!.,]| on )"),
    re.compile(r"Recap Tonight (?:for|from)\s+([A-Z][\w.'’-]*(?:\s[A-Z][\w.'’-]*){0,2})(?=\s*¦|$)"),
]
AT_VENUE = re.compile(r"\bat the\s+" + _VENUE)
NOT_VENUE = re.compile(r"(?i)^(aew|tbs|tnt|max|hbo|the network|double or nothing|all in|all out|full gear|revolution|"
                       r"forbidden door|worlds end|wrestledream|dynasty|grand slam|collision|dynamite|rampage)\b")


def location_of(blocks: list[list[str]]) -> tuple[str | None, str | None]:
    """(venue, city) from the opening lines of a recap, e.g. 'broadcast live from the 1stBank Center in Broomfield, CO!'"""
    text = " ¦ ".join(x for _, x in blocks[:10])  # keep block boundaries so a capture can't run into the next line
    for pat in LOC_PATTERNS:
        for m in pat.finditer(text):
            venue, place = clean(m.group(1)), clean(m.group(2))
            if not NOT_VENUE.search(venue) and len(venue) > 3:
                return venue, place
    city = None
    for pat in CITY_ONLY:
        m = pat.search(text)
        if m and not NOT_VENUE.search(m.group(1)):
            city = clean(m.group(1))
            break
    if city and re.search(r"\.\s|¦", city):
        city = None
    v = AT_VENUE.search(text)
    venue = clean(v.group(1)) if v and not NOT_VENUE.search(v.group(1)) else None
    if venue and not re.search(r"(?i)arena|center|centre|coliseum|garden|stadium|hall|ballroom|theat|pavilion|dome|"
                                r"field|auditorium|place|forum|amphitheat|fieldhouse|building|club|park|colosseum", venue):
        venue = None
    return venue, city



# ---------------------------------------------------------------- announced cards
_MON = "January|February|March|April|May|June|July|August|September|October|November|December"
CATCH = re.compile(r"(?i)\b(?:catch|watch|see|don't miss)\s+(AEW\s+[^!.|]+?)\s+(?:LIVE|live|this|next|tonight|tomorrow|on|from)\b")
CARD_HEAD = re.compile(r"(?i)^(?:already announced|also announced|announced|match card|the card|card)\b|match card")
VS = re.compile(r"\s+vs\.?\s+", re.I)
MULTI_MAN = re.compile(r"(?i)battle royal|gauntlet|rumble|scramble|casino")


def _month_day(text: str, pub: str) -> str | None:
    m = re.search(rf"\b({_MON})\s+(\d{{1,2}})(?:,\s*(\d{{4}}))?", text)
    if not m:
        return None
    y = int(m.group(3)) if m.group(3) else int(pub[:4])
    mo = MONTHS[m.group(1).lower()]
    if not m.group(3) and mo < int(pub[5:7]) - 6:
        y += 1  # "January 1" announced in December
    try:
        return date(y, mo, int(m.group(2))).isoformat()
    except ValueError:
        return None


def card_line(line: str, names: "Names", people: dict) -> dict | None:
    line = re.sub(r"\s*\((?:c|C)\)\s*", " (c) ", line).strip(" .")
    mtype, rest = _type_and_rest(line)
    if VS.search(rest):
        parts = VS.split(rest)
    elif MULTI_MAN.search(line):
        return {"type": line, "title": None, "res": "U", "sides": [], "ids": []}
    else:
        return None
    m = _build(mtype or "Match", parts, "U", names, people)
    for i, part in enumerate(parts):  # "Cassidy/Page Winner", "TBA": not a wrestler
        if re.search(r"(?i)\bwinner\b|\bTB[AD]\b|mystery|/|opponent", part):
            m["sides"][i] = part.strip()
            m["ids"][i] = []
    return m


def card_announcements(art: dict, names: "Names", people: dict) -> list[dict]:
    """Matches an AEW article officially announces: a preview's match card, or the "Already Announced"
    list closing a results article. -> [{name, date, published, matches}]"""
    pub = art.get("date") or ""
    title = art.get("title", "")
    out, cur, collecting = [], None, False
    pm = re.match(r"(?i)^(AEW .+?)\s+Preview\b", title)
    if pm:
        cur = {"name": re.sub(r"\s*:\s*$", "", pm.group(1)), "date": title_date(title, None) or None, "published": pub, "matches": []}
        out.append(cur)
    for tag, text in art.get("blocks", []):
        t = text.strip()
        c = CATCH.search(t)
        if c and len(t) < 260:
            cur = {"name": re.sub(r"\s+LIVE$", "", c.group(1).strip()), "date": _month_day(t, pub), "published": pub, "matches": []}
            out.append(cur)
            collecting = False
            continue
        if pm and cur and not cur["date"] and re.match(r"(?i)^date:", t):
            cur["date"] = _month_day(t, pub)
        if CARD_HEAD.search(t) and len(t) < 80:
            collecting = True
            continue
        if not collecting or cur is None:
            continue
        if re.match(r"(?i)^(tickets|how to watch|date:|start time|location)", t) or (tag.startswith("h") and not VS.search(t)):
            collecting = False
            continue
        if tag in ("b", "li", "p", "h3", "h4") and len(t) < 260:
            m = card_line(t, names, people)
            if m:
                cur["matches"].append(m)
            elif len(t) > 90:
                collecting = False
    for x in out:
        x["full"] = True
    out += _title_announcements(art, names, people)
    for x in out:  # a preview lists each match twice (card, then write-ups)
        seen, keep = set(), []
        for m in x["matches"]:
            k = tuple(sorted("+".join(sorted(i)) for i in m["ids"])) if any(m["ids"]) else (m["type"].lower()[:40], tuple(m["sides"]))
            if k not in seen:
                seen.add(k); keep.append(m)
        x["matches"] = keep
    return [x for x in out if x["matches"]]


SET_FOR = re.compile(r"(?i)^(.+?\bvs\.?\s.+?)\s+(?:is\s+|are\s+)?(?:set|official|announced|booked|confirmed|made official|signed)\s+(?:for|at)\s+(.+)$")
EARNS = re.compile(r"(?i)^(.+?)\s+(?:wins\b.*?\s+)?earns?\s+(?:an?\s+)?((?:AEW\s+|TNT\s+|TBS\s+)?[\w' ]*?(?:championship|title))\s+"
                   r"(?:match|shot|opportunity)\s+(?:at|on)\s+(.+)$")


def _surname_side(m: dict, names: "Names") -> dict:
    """Headlines use surnames ("Omega vs. Knight"): link a side when its surname belongs to one known wrestler."""
    if not hasattr(names, "_surnames"):
        count, sur = {}, {}
        for toks, sid in names.by_tokens.items():
            if len(toks) >= 2:
                count.setdefault(toks[-1], set()).add(sid)
        names._surnames = {k: next(iter(v)) for k, v in count.items() if len(v) == 1 and len(k) > 3}
    for i, side_txt in enumerate(m["sides"]):
        if m["ids"][i]:
            continue
        ids, labs = [], []
        for piece in re.split(r"\s*(?:&|,|\band\b)\s*", side_txt):
            toks = _tokens(piece)
            sid = names._surnames.get(toks[-1]) if len(toks) == 1 else None
            if sid:
                ids.append(sid); labs.append("{%s}" % sid)
            else:
                labs.append(piece)
        if ids:
            m["ids"][i], m["sides"][i] = ids, " & ".join(labs)
    return m


def _title_announcements(art: dict, names: "Names", people: dict) -> list[dict]:
    """Single matches announced in a headline: "Omega vs. Knight Set for AEW Redemption",
    "Takeshita Wins Casino Battle Royale, Earns AEW World Championship Match at New Year's Smash"."""
    pub = art.get("date") or ""
    title = re.sub(r"(?i)^breaking(?: news)?:\s*", "", art.get("title", "")).replace("’", "'")
    body = " ".join(t for _, t in art.get("blocks", [])[:12])
    out = []

    def target(show: str) -> dict:
        show = re.sub(r"(?i)\s+(?:on|this|next)\s+.*$", "", show).strip(" .!")
        key = re.sub(r"(?i)^AEW\s+", "", show)
        m = re.search(re.escape(key) + r"[^.]{0,60}?\b(" + _MON + r")\s+\d{1,2}", body.replace("’", "'"), re.I)
        return {"name": show if show.lower().startswith("aew") else f"AEW {show}",
                "date": _month_day(m.group(0), pub) if m else None, "published": pub, "matches": []}

    e = EARNS.match(title.replace(",", ""))
    if e:
        who, belt, show = e.group(1), e.group(2), e.group(3)
        t = target(show)
        m = card_line(f"{belt}: {who} vs. {belt.replace('Championship', 'Champion').replace('Title', 'Champion')} (TBA)", names, people)
        if m:
            m["ids"][1], m["sides"][1] = [], f"{belt.replace('Championship', 'Champion')} (TBA)"
            t["matches"].append(m)
            out.append(t)
    for seg in re.split(r"\s*[,–—;]\s*|\s+-\s+", title):
        sm = SET_FOR.match(seg.strip())
        if sm:
            t = target(sm.group(2))
            m = card_line(sm.group(1), names, people)
            if m:
                t["matches"].append(_surname_side(m, names))
                out.append(t)
    return out
