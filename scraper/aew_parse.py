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
    return re.findall(r"[a-z0-9]+", ascii_fold(re.sub(r"[—–…]", " ", s)).lower().replace("’", "'").replace("'", ""))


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
        # a lone first name ("Cody") inside a short full name ("Cody Chhun") is someone else
        core = re.split(r"\s+[-–—]\s+|\s+with\s+", re.sub(r"\([^()]*\)", " ", text))[0]
        short_name = len(_tokens(core)) <= 3 and bool(re.fullmatch(r"\s*(?:[A-Z][\w’'.-]*\s*){2,3}", core))
        for n in range(min(self.maxn, len(toks)), 0, -1):
            for i in range(len(toks) - n, -1, -1):  # rightmost first: decorations come before the name
                sid = self.by_tokens.get(tuple(toks[i:i + n]))
                if sid and n == 1 and short_name and i + 1 < len(toks) and toks[i + 1] in _tokens(core) \
                        and toks[i + 1] not in ("c", "jr", "sr", "ii", "iii"):
                    continue  # 'Cody' inside 'Cody Chhun' is someone else's first name
                if sid:
                    return sid, self.name_of.get(sid, text)
        return None, text


def _strip_decor(s: str) -> str:
    s = re.sub(r"\([^()]*\bon commentary\b[^()]*\)", " ", s, flags=re.I)  # "Zayda Steel (Willow Nightingale on Commentary)"
    s = re.sub(r"^((?:[^,&]*\s)?[^\s,&]+)\s+of\s+(?:the\s+)?[A-Z][^,&]*\bFamily\s*$", r"\1", s)  # "Hechicero of the Don Callis Family"
    s = re.sub(r"[“\"][^”\"]*[”\"]", " ", s)                     # quoted nicknames
    s = re.sub(r",?\s*D\.M\.D\.?", "", s)                    # Dr. Britt Baker, D.M.D.
    s = re.sub(r"\((?:c|c\.|\d+|[\d.]+ pts?)\)", " ", s, flags=re.I)  # champion / tournament points
    s = re.sub(r"^.*?[’']s\s+(?=[A-Z])", "", s) if re.match(r"^[^,&]*?[’']s\s+[A-Z]", s) else s  # "Death Riders’ X"
    s = re.sub(r"^[^,&]*?s[’']\s+(?=[A-Z])", "", s)  # "Triangle of Madness’ Thekla"
    s = re.sub(r"^.*\bChampions?\b\s+(?=[A-Z])", "", s)            # "AEW TNT Champion X"
    s = re.sub(r"^(?:Face|Pillar|Heart|Voice|King|Queen) of (?:the )?[A-Z]\w+\s+", "", s)  # "Face of the Revolution Wardlow"
    s = re.sub(r"^(\S+\s+\S+.*?)\s+of\s+(?:the\s+)?[A-Z][^,&]*$", r"\1", s)  # "Jake Doyle of the Don Callis Family"
    return clean(s.strip(" !.:-–—"))


def _split_with(s: str) -> tuple[str, list[str]]:
    mgr = re.findall(r"\((?:w/|with|accompanied by|led by)\s*([^)]*)\)", s, flags=re.I)
    s = re.sub(r"\((?:w/|with|accompanied by|led by)\s*[^)]*\)", " ", s, flags=re.I)
    return clean(s), mgr


def _pieces(s: str, names: "Names | None" = None) -> list[str]:
    parts = [p for p in re.split(r"\s*(?:,|&|\band\b)\s*", s) if p.strip()]
    # "Dante & Darius Martin" -> Dante Martin, Darius Martin (only when that's a known person)
    out = []
    for i, p in enumerate(parts):
        w = p.split()
        if names and len(w) == 1 and i + 1 < len(parts) and len(parts[i + 1].split()) == 2:
            cand = f"{p} {parts[i + 1].split()[-1]}"
            if names.find(cand)[0] and _tokens(names.find(cand)[1]) == _tokens(cand):  # an exact name, even if a lone "Matt" is someone's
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
    text = re.sub(r",?\s*D\.M\.D\.?", "", text)
    text = re.sub(r"\s*\(\s*\)", "", text)  # 'Penta El Zero Miedo ()' 
    if len(re.findall(r"\((?!c\.?\))", text)) >= 2:
        # several teams on one side: "The Brawling Birds (Alex Windsor and Jamie Hayter), Wrathlander (...) & ..."
        text = re.sub(r"(?:[A-Z][\w’'.]*\s+(?:of\s+|the\s+)?){0,4}?[A-Z][\w’'.]*\s*\(([^()]*(?:\band\b|&|,)[^()]*)\)", r"\1", text)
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
        pieces = _pieces(_strip_decor(text), names)
        if len(_pieces(text, names)) > len(pieces):
            pieces = [_strip_decor(p) for p in _pieces(text, names)]  # a title before the last name ate the list
        for p in pieces:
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
    heading = re.sub(r"\s+[–—]\s+[^–—]*\b(?:earns?|advances?|title shot)\b.*$", "", heading, flags=re.I)  # "... – Andrade earns title shot vs. X"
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
    r"tapped (?:him|her|them|\w+) out|forced (?:\w+ ){1,3}?to (?:tap|submit)|made (?:\w+ ){1,3}?tap|submitted \w+|submission victory|"
    r"tapped out|taps out|tap out|submitted to|was pinned|got pinned|were pinned|counted out|disqualified|"
    r"declared the winners?|couldn[’']t answer|could not answer|"
    r"(?:grabbed|grabs|stole|steals|scored|scoring|made|makes|make|earned|earns|secured|secures|picked up|took|takes|got) the (?:pin(?:fall)?|win|victory|three|fall)|"
    r"won (?:via|by)|wins? (?:via|by)|by (?:referee|ref) stoppage|(?:referee|ref) stopped the match|"
    r"pinning (?!attempts?|combinations?|predicament)\w+|picking up the (?:pin(?:fall)?|win|victory)|put (?:\w+ ){1,2}?to sleep|choked (?:\w+ ){1,2}?out|"
    r"was forced to tap|were forced to tap|was made to tap|passed out|lost consciousness|"
    r"disqualified|by disqualification|by dq\b|defeated|defeats)")
LOSER_VERB = re.compile(r"(?i)^(tapped out|taps out|tap out|submitted to|was pinned|got pinned|were pinned|counted out|was forced to tap|were forced to tap|was made to tap|passed out|lost consciousness|couldn[’']t answer|could not answer)$")
NOT_FINISH = re.compile(r"(?i)near ?fall|two[- ]count|kick(?:ed|s)? out|pin attempt|nearly|almost|attempted|tried|"
                        r"went for|looked for|broke up|break up|but \w+ (?:kicked|got) |rope break|to break")


def _side_keys(side_names: list[list[str]]) -> list[set]:
    keys = []
    for names in side_names:
        toks = set()
        for nm in names:
            toks.update(w for w in _tokens(_strip_decor(nm)) if len(w) > 2 and w not in STOP)
            # nicknames ("Hangman") and team initials ("BCC" for Blackpool Combat Club)
            for nick in re.findall(r"[“\"]([^”\"]{2,30})[”\"]", nm):
                toks.update(w for w in _tokens(nick) if len(w) > 3 and w not in STOP)
            for team in re.findall(r"((?:[A-Z][\w’']+\s+){1,3}[A-Z][\w’']+)\s*(?:\(|[—–])", nm):
                ini = "".join(w[0] for w in team.split() if w.lower() != "the").lower()
                if len(ini) >= 3:
                    toks.add(ini)
        keys.append(toks)
    common = set.intersection(*keys) if keys else set()
    return [k - common for k in keys]


CLAUSE = re.compile(r"(?i)\s*(?:,|;|—|–|\bbut\b|\bhowever\b|\bthen\b|\band\b|\bwhen\b|\bafter\b|\bbefore\b|\buntil\b|\bas\b|\bthat\b|\bwhile\b)\s*")
CHAMP_SUBJ = re.compile(r"(?i)^the (?:champ|champion|champions|titleholders?)\b")
PRONOUN = re.compile(r"(?i)^(?:he|she|they|the champion|the challenger)\b")


POST_MATCH = re.compile(r"(?i)^(?:after the (?:match|bell)|post[- ]match|backstage|later(?: tonight)?|earlier|"
                        r"meanwhile|elsewhere|up next|coming up|next week|[A-Z][a-z]+ (?:was|were) (?:backstage|shown|seen))")


def winner_from_prose(paragraphs: list[str], side_names: list[list[str]]) -> int | None:
    """Index of the winning side. A long match has false finishes on the way, so the last finishing
    sentence of the match counts (stopping where the write-up moves on to what happened afterwards)."""
    w = None
    for i in range(len(paragraphs)):
        if i > 0 and POST_MATCH.match(paragraphs[i].strip()):
            break
        x = _first_finish(paragraphs[i:i + 1], side_names, carry=paragraphs[:i])
        if x is not None:
            w = None if x == -1 else x
    return w


def _first_finish(paragraphs: list[str], side_names: list[list[str]], carry=()) -> int | None:
    """Index of the winning side, from the first finishing sentence of the write-up.

    The winner is the subject of the clause that finishes the match:
      "Page tried the lariat but CM Punk countered with the GTS and pinned Page" -> Punk
      "When Deonna turned around, Toni drilled Deonna with a piledriver and pinned her" -> Toni
    For loser phrases ("...and Okada tapped out") the person named right before them lost."""
    keys = _side_keys(side_names)
    if not keys or not all(keys):
        return None
    champ_side = next((k for k, sn in enumerate(side_names) if any(re.search(r"\(c\.?\)", x) for x in sn)), None)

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
                if verb == "disqualified" and len(keys) == 2:
                    ma = mentions(sent[fm.end():fm.end() + 60])
                    mb = mentions(before)
                    if ma and re.search(r"(?i)\b(?:ref|referee|official)\b", before):
                        return 1 - ma[0]  # "The ref disqualified Christian"
                    if mb and re.search(r"(?i)\b(?:was|were|got|been) $", before):
                        return 1 - mb[-1]  # "Christian was disqualified"
                    continue
                if LOSER_VERB.match(verb):
                    mb = mentions(before)
                    if mb and len(keys) == 2:
                        return 1 - mb[-1]
                    if mb:
                        return -1  # someone in a multi-way lost: we can't say who won
                    continue
                clauses = [c for c in CLAUSE.split(before) if c and c.strip()]
                clauses = [c.strip() for c in clauses]
                for ci in range(len(clauses) - 1, -1, -1):
                    c = clauses[ci]
                    if CHAMP_SUBJ.match(c) and champ_side is not None:
                        return champ_side
                    if PRONOUN.match(c):
                        for e_ in reversed(clauses[:ci]):  # "Hobbs stunned the crowd after he hit..."
                            if e_[:1].isupper():
                                me = mentions(" ".join(e_.split()[:5]))
                                if me:
                                    return me[0]
                        if prev_subject is not None:
                            return prev_subject
                    if c[:1].islower():
                        continue  # "...countered, blasted Page with the Blade Runner, and pinned Page": no subject here
                    m = mentions(" ".join(c.split()[:5]))  # the subject opens the clause; later names are objects
                    if m:
                        return m[0]
                    m = mentions(c)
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


def _join_split_heads(blocks):
    """'Powerhouse Hobbs (c.)' / 'vs.' / '“The Last Real Man” Silas Young!' as three bold lines -> one heading."""
    out = []
    i = 0
    while i < len(blocks):
        tag, txt = blocks[i]
        if out and re.fullmatch(r"\s*vs\.?\s*", txt) and i + 1 < len(blocks) \
                and len(out[-1][1]) < 160 and len(blocks[i + 1][1]) < 160:
            # also plain lines: 'Roderick Strong (with The Kingdom)' / 'vs.' / '“Hangman” Adam Page!'
            out[-1] = ["b", f"{out[-1][1].rstrip()} vs. {blocks[i + 1][1].strip()}"]
            i += 2
            continue
        if out and out[-1][0] in HEAD_TAGS and re.match(r"^\s*vs\.?\s+\S", txt) and len(txt) < 160 \
                and len(out[-1][1]) < 160:
            out[-1] = ["b", f"{out[-1][1].rstrip()} {txt.strip()}"]  # 'A vs. B' / 'vs. C' / 'vs. D'
            i += 1
            continue
        if tag not in HEAD_TAGS and len(txt) < 400 and PROSE_INTRO.match(txt) and not re.match(r"(?i)(?:it was|then|next was)\b", txt) \
                and _prose_vs(txt) != txt:
            tag = "b"  # 'This was followed by A versus B!'
        elif tag not in HEAD_TAGS and len(txt) < 170 and re.search(r"\s+vs\.?\s+", txt) \
                and "." not in re.sub(r"\bvs\.|\b(?:Jr|Mr|Dr|St|c)\.|\b[A-Z]\.|\.(?=\w)", "", txt) \
                and not re.search(r"(?i)\b(?:said|says|will|would|next|tonight|faces?|facing|takes? on|challenge)\b", txt):
            tag = "b"  # a match line written as a plain paragraph
        out.append([tag, txt])
        i += 1
    return out


INTRO = re.compile(r"(?i)^(?:.{0,160}?,\s*)?(?:with|as|this was followed by|it was|it(?:’|')s|this was|was|up next was|next up was|next was|"
                   r"up next(?:,| it was)?|kicking off(?: tonight(?:’|')s show)?(?:,| was)?|opening the show(?:,| was)?|"
                   r"in the main event(?:,| it was)?|tonight(?:’|')s main event(?: was)?|then)\s+(?:the\s+)?(?=\S)")


PROSE_INTRO = re.compile(
    r"(?i)^(?:this was followed by|kicking (?:off|things off)[^—:]{0,40}?[—:,]|"
    r"it was time for (?:the |a |an )?(?P<t1>[^—:]{0,70}?(?:main event|match|bout|contest))(?:\s+with\b|\s*[—:,])|"
    r"(?:up )?next (?:was|up was) (?:the |a |an )?(?P<t2>[^—:]{0,70}?(?:match|bout|contest))\s+with\b|"
    r"(?:the|our) (?:next|first|opening|last|final|main) (?:match|contest|bout|event)(?: of the (?:night|evening)| tonight)? (?:was|saw)"
    r"(?:(?: for)? (?:a|an|the) (?P<t3>[^—:,]{0,60}?(?:match|bout|Championship|Title))\s+with\b)?|"
    r"(?:the )?main event(?: of the (?:night|evening)| tonight)? was(?: (?:a|an|the) (?P<t4>[^—:,]{0,60}?(?:match|bout))\s+with\b)?|"
    r"in (?:a|an|the) [^,]{2,40},\s*it was|it was|next was|then)\s*")
PROSE_SEP = re.compile(r"(?i)\s+(?:defending (?:(?:their|her|his|the) [\w’' ]{0,30}?(?:titles?|championships?|belts?) )?against|"
                       r"facing|versus|against|taking on|vs\.?)\s+")


def _prose_vs(txt: str) -> str:
    """'The next match of the evening was Dr. Britt Baker, D.M.D. facing Priscilla Kelly!' -> 'A vs. B'
    (keeping a title: 'AEW TNT Championship match: A vs. B')."""
    sents = re.split(r"(?<=[!?.])(?<!vs\.)(?<!Jr\.)(?<!Mr\.)(?<!Dr\.)(?<!St\.)(?<!D\.M\.D\.)\s+(?=[“\"A-Z#])", txt.strip())
    for sent in sents:
        m = PROSE_INTRO.match(sent)
        if not m:
            continue
        mtype = next((g for g in (m.group("t1"), m.group("t2"), m.group("t3"), m.group("t4")) if g), "") or ""
        body = sent[m.end():]
        sp = PROSE_SEP.search(body)
        if not sp:
            continue
        a, b = body[:sp.start()], re.sub(r"[!.]+$", "", body[sp.end():])
        a = re.sub(r",\s*the [^,]*?(?:Champions?|Champs?)\s*,?", " ", a).strip(" ,")
        b = re.sub(r"^(?:the\s+)?(?:#\d+\s+ranked\s+)?(?:challengers?|team(?: of)?)\s*,?\s*", "", b).strip(" ,")
        if len(a) > 160 or len(b) > 160 or not _name_list(re.sub(r"(?i)^the\s+", "", a), 0.3) \
                or not _name_list(re.sub(r"(?i)^the\s+", "", b), 0.3):
            continue
        mtype = "" if re.search(r"(?i)main event|^match$", mtype) else mtype
        return f"{mtype}: {a} vs. {b}" if mtype else f"{a} vs. {b}"
    return txt


def _intro_head(txt: str) -> str:
    """'Kicking off tonight’s show, making their debut, it was #FTR—Dax & Cash vs. The Butcher & The Blade!'
    and 'It was time for a six-man tag team match! A & B vs. C & D!' -> just the match line."""
    parts = [p for p in re.split(r"(?<=[!?.])(?<!vs\.)(?<!Jr\.)(?<!Mr\.)(?<!Dr\.)(?<!St\.)\s+(?=[“\"A-Z#])", txt) if p.strip()]
    seg = next((p for p in parts if re.search(r"\s+vs\.?\s+", p)), txt)
    first_vs = re.search(r"\s+vs\.?\s+", seg).start()
    m = INTRO.match(seg[:first_vs])
    if m and m.end() < first_vs:
        seg = seg[m.end():]
    return seg.strip()


def _clean_side(t: str) -> str:
    """'Kicking things off tonight—“Mad King” Eddie Kingston' / 'Wardlow was up next' -> the names."""
    t = t.strip()
    m = re.match(r"^(.*?)(?:…|—|:)\s*(.+)$", t)
    if m and not _name_list(m.group(1), 0.3):
        t = m.group(2)
    t = re.sub(r"(?i)^(?:followed by|and then|then|and|our (?:opening|first|next) (?:contest|match|bout)(?: tonight)? (?:was|saw))\s+", "", t)
    t = re.sub(r"(?i),?\s+(?:was|were|is|are)\s+(?:up\s+)?(?:next|our|the|in)\b.*$|\s+ends in\b.*$|,\s+in a (?:rematch|re-match)\b.*$", "", t)
    t = re.sub(r"\((?:who|the|a|an|currently|#|#?\d+[- ]\d+)[^)]*\)", "", t)
    t = re.sub(r",?\s*(?:accompanied by|with) [^()]*(?=\))", "", t)  # 'SCU (Kazarian and Sky, accompanied by Daniels)'

    m = re.match(r"^(.*?\b(?:was|saw|it was|it(?:’|')ll be|will be|featured)\s+)(.+)$", t)
    if m and not _name_list(m.group(1), 0.3):
        t = m.group(2)  # 'The main event of the evening was Darby Allin'
    t = re.sub(r"^(?:(?:[#\d]\S*|[a-z][\w’'-]*)\s+){1,4}(?=[“\"A-Z])", "", t)  # 'former champ Thunder Rosa'
    t = re.sub(r"(?i)\s+in (?:a|an|the)\s+[^,()]*$|\s+followed this\.?$|[.!]+$", "", t)
    return t.strip(" ,")


def _name_list(t: str, tolerance: float = 0.0) -> bool:
    """Does this look like only names ("The Young Bucks (Matt & Nick Jackson)"), not a sentence?"""
    t = re.sub(r"\([^()]*\)|[“\"][^”\"]*[”\"]|[’']s\b", " ", t)
    words = re.findall(r"[^\s,&]+", t)
    small = {"and", "&", "the", "of", "de", "del", "el", "la", "da", "jr.", "jr", "dr.", "d.m.d.", "x", "team", "vs.", "vs"}
    lower = [w for w in words if not (w[:1].isupper() or w[:1].isdigit() or w.lower() in small or w[:1] in "#@!")]
    return bool(words) and len(lower) <= tolerance * len(words)


SEP = re.compile(r"\s+(?:vs\.?|versus|against|faced(?: off against)?|took on|(?:were |was )?(?:scheduled )?to (?:face|wrestle|take on)|challenging|battled)\s+(?:the team of\s+)?")


def _prose_matches(blocks, names: Names, people: dict) -> list[tuple[str, list[str], list[str]]]:
    """The first AEW recaps (late 2019) tell each match in a paragraph with no heading:
    'Brandon Cutler faced “the Chairman” Shawn Spears (accompanied by Tully Blanchard). Spears was...'
    -> [(match type, [side A, side B], the paragraphs about it)]"""
    found = []
    for tag, txt in blocks:
        if tag != "p":
            if found:
                found[-1][2].append(txt)
            continue
        first = re.split(r"(?<=[.!?])(?<!vs\.)(?<!Jr\.)(?<!Dr\.)(?<!D\.M\.D\.)\s+(?=[“\"A-Z])", txt, 1)
        sent, rest = first[0], (first[1] if len(first) > 1 else "")
        m = SEP.search(sent)
        if m and not re.match(r"^[“\"]", sent) and not PREVIEW.search(sent):
            left, right = sent[:m.start()], sent[m.end():]
            left = re.sub(r"\((?:with|accompanied by|w/)[^)]*\)", "", left)
            left = re.split(r"(?i):\s+|—|,\s*with\s+|,\s*as\s+(?:the\s+)?|\bwith\s+(?=[A-Z“\"])|\b(?:it was|was|were)\s+(?!out\b)", left)[-1]
            left = re.sub(r"(?i)^(?:the\s+)?(?:inner circle|elite)['’]s\s+", "", left).strip(" ,")
            left = re.sub(r"[“\"][^”\"]*[”\"],?", "", left)
            left = re.sub(r",\s*(?:two|both|the|who)\b.*$|\s+were out next.*$|,?\s+making\b.*$", "", left).strip(" ,")
            right = re.split(r"(?i),?\s+(?:in (?:a|an|our|the)\b|was up next|were up next|followed|making|for (?:the|a)\b|who\b|"
                             r"the current|as\b|to (?:open|kick|start)\b|with (?=[A-Z])|accompanied)|(?<!Dr)(?<!Jr)(?<!Mr)(?<!D\.M\.D)\.\s|[.!]$", right)[0]
            right = re.sub(r",\s*$", "", right)
            a = side(left, names, people)
            b = side(right, names, people)
            if (a[1] or b[1]) and _name_list(left) and _name_list(right) and not set(a[1]) & set(b[1]) \
                    and len(left) < 160 and len(right) < 160:
                mtype = ""
                tm = re.search(r"(?i)((?:AEW|ROH)[^,.]*?(?:Championship|Title)(?: Tournament)?(?: [\w-]+ (?:Round|Final|Finals|Semi-Final))?)", sent)
                if tm and not re.search(r"(?i)tournament", tm.group(1)):
                    mtype = tm.group(1) + " Match"
                found.append([mtype, [left, right], [rest] if rest else []])
                continue
        if found:
            found[-1][2].append(txt)
    return found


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
        nonlocal pending, prose, preview
        if pending:
            mtype, raw_sides, head, was_preview = pending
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
                    preview = False  # it was wrestled tonight: we're back in the results
                elif was_preview:
                    pass  # announced for a later show
                elif prose:  # a heading with nothing after it was a headline, not a match
                    tmp["res"] = "O"
                    tmp["inferred"] = True
                    matches.append(tmp)
        pending, prose = None, []

    preview = False
    # newer write-ups head each match "Match: A def. B"; their other "A vs. B" headings are story headlines
    def_heads = sum(1 for t_, x_ in blocks if t_ in ("h2", "h3", "h4") and " def. " in x_) >= 2
    for tag, txt in _join_split_heads(blocks):
        if def_heads and tag in ("h2", "h3", "h4") and " def. " not in txt:
            close()
            continue
        is_head = tag in HEAD_TAGS
        if is_head and " def. " not in txt and not re.search(r"\s+vs\.?\s+", txt):
            txt = _prose_vs(txt)
        if is_head and re.search(r"\s+vs\.?\s+", txt) and " def. " not in txt:
            txt = _intro_head(txt)
        if is_head and PREVIEW.search(txt) and " def. " not in txt:
            close()
            preview = True  # "Next week: ..." — matches named from here on must prove they happened
            continue
        if preview and re.match(r"^\s*[-•*]", txt):
            continue
        if is_head or " def. " in txt[:200]:
            if " def. " in txt and (len(txt) < 260 or (tag in ("h2", "h3", "h4") and len(txt) < 700)):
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
                raw_sides = [_clean_side(x) for x in raw_sides]
                if not all(_name_list(x, 0.3) for x in raw_sides):
                    raw_sides = []  # a sentence that happens to contain "vs.", not a match line
                if len(raw_sides) >= 2:
                    pending = (mtype or pending_type, raw_sides, txt, preview)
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
    if len(matches) < 3 and d < "2020-07-01":
        have = [set(x for side_ in m_["ids"] for x in side_) for m_ in matches]
        for mtype, raw_sides, prose_ in _prose_matches(blocks, names, people):
            tmp = _build(mtype, raw_sides, "U", names, people)
            if any(set(x for side_ in tmp["ids"] for x in side_) <= h for h in have):
                continue
            draw = next((DRAW.search(p_) for p_ in prose_[:3] if DRAW.search(p_)), None)
            if draw:
                matches.append(_build(mtype, raw_sides, "D", names, people, method=draw.group(1).capitalize()))
                continue
            side_names = [[names.name_of.get(i, i) for i in ids] + [s_] for ids, s_ in zip(tmp["ids"], raw_sides)]
            w = winner_from_prose(prose_[:4], side_names)
            if w is not None:
                matches.append(_build(mtype, raw_sides[w:w + 1] + raw_sides[:w] + raw_sides[w + 1:], "W", names, people, inferred=True))
            else:
                tmp["res"], tmp["inferred"] = "O", True
                matches.append(tmp)
    # the summary list at the top repeats the result headings: keep each match once
    seen, unique = set(), []
    for m in matches:
        key = (tuple(m["sides"]), m["res"])
        if key not in seen:
            seen.add(key)
            unique.append(m)
    def sig(m_):
        return frozenset(frozenset(x) for x in m_["ids"] if x)
    decided = {sig(m_) for m_ in unique if m_["res"] in ("W", "D") and sig(m_)}
    # a write-up that lists the card before recapping it: keep the recap's result, not the bare listing
    matches = [m_ for m_ in unique if m_["res"] in ("W", "D") or sig(m_) not in decided]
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
