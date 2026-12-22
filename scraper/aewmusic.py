"""Official entrance themes from the AEW Music YouTube channel (youtube.com/@aewmusic).

data/aew_music_videos.tsv holds the channel's full upload list (newest first); new uploads come from the
channel's public RSS feed. Each video title is matched to the wrestlers and teams it names."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from .common import ascii_fold

ROOT = Path(__file__).resolve().parent.parent
CHANNEL = "UC_qQlrkXKSN3uiiExbMEJPw"
FEED = f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL}"

# names AEW Music uses that differ from the ring name we store
ALIASES = {"hangman adam page": "adam-page", "malakai black": "aleister-black", "tay conti": "tay-melo", "bastard pac": "pac",
           "speedball mike bailey": "mike-bailey", "timeless toni storm": "toni-storm", "dr britt baker dmd": "britt-baker",
           "britt baker": "britt-baker", "big money matt hardy": "matt-hardy", "broken matt hardy": "matt-hardy",
           "kamille brick house": "kamille", "the great muta": "great-muta", "mjf": "maxwell-jacob-friedman", "miro": "miro",
           "blackheart lio": "lio-rush", "shaq": "shaquille-oneal", "steven borden": "sting", "big bill": "big-bill",
           "brodie lee": "brodie-lee", "kasper brothers": ["jacob-kasper", "drew-kasper"], "davis doyle": ["mark-davis", "jake-something"],
           "joey and sonny": ["joey-janela", "sonny-kiss"], "tay jay": ["tay-melo", "anna-jay"], "renegade twins": ["robyn-renegade"],
           "matthew nicholas jackson": ("t", "young-bucks"), "super elite dark order": ("t", "dark-order"),
           "jurassic": ("t", "jurassic-express"), "gunn club": ("t", "gunns"), "new gunn club": ("t", "gunns")}
VARIANT = re.compile(r"(?i)symphony|8-bit|stringside|acoustic|eras ep|instrumental|remix|hayterrave|hayter rave|mashup|\blive!|"
                     r"halloween|remastered|throwback|trill mix|music video")
NOT_WRESTLER = re.compile(r"(?i)\b(dynamite|collision|wrestledream|worlds end|revolution|forbidden door|continental classic) theme\b")


def load_videos(feed_items: list[dict] | None = None) -> list[dict]:
    vids, seen = [], set()
    for it in feed_items or []:  # newest uploads from the RSS feed first
        if it["id"] not in seen:
            seen.add(it["id"]); vids.append({"id": it["id"], "title": it["title"], "published": it.get("published")})
    for line in (ROOT / "data" / "aew_music_videos.tsv").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        vid, title = line.split("\t", 1)
        if vid not in seen:
            seen.add(vid); vids.append({"id": vid, "title": title.strip()})
    for i, v in enumerate(vids):
        v["rank"] = i  # 0 = newest
    return vids


def parse_feed(xml_text: str) -> list[dict]:
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    out = []
    for e in ET.fromstring(xml_text).findall("a:entry", ns):
        vid = e.findtext("yt:videoId", namespaces=ns)
        title = (e.findtext("a:title", namespaces=ns) or "").replace("| AEW Music", "").strip()
        if vid and title:
            out.append({"id": vid, "title": title, "published": (e.findtext("a:published", namespaces=ns) or "")[:10]})
    return out


def _norm(s: str) -> str:
    s = ascii_fold(s).lower().replace("’", "'").replace("&", " ")
    s = re.sub(r"[^a-z0-9' ]+", " ", s).replace("'s ", " ")
    return re.sub(r"\s+", " ", s.replace("'", "")).strip()


def song_of(title: str) -> str | None:
    q = re.search(r'"([^"]+)"', title)
    if q:
        return q.group(1).strip()
    m = re.search(r"Track \d+-?\s*(.+?)\s*\(", title)  # AEW Symphony: ... Track 2 Prehistoric Adventure (Jurassic Symphony)
    if m:
        return m.group(1).strip(" -")
    m = re.match(r"^(?:\d+\.\s*)?([^\-:|]+?)\s*-\s+", title)  # "Kingdom - Cody Rhodes ..." / "Take Flight- Kenny Omega ..."
    if m and not re.search(r"(?i)\btheme\b", m.group(1)):
        return m.group(1).strip()
    m = re.match(r"^\d+\.\s*[^:]+:\s*([^|]+)\|", title)  # "5. Adam Cole: All About Tha (Boom!) | STRINGSIDE"
    if m:
        return m.group(1).strip()
    return None


def match(videos: list[dict], names: dict[str, str], teams: dict[str, dict]) -> dict[str, list[dict]]:
    """-> wrestler id -> [{song, yt, kind, team?, rank, published?}], newest first."""
    index: dict[str, tuple[str, str]] = {}  # normalised name -> ("w"|"t", id); teams first, so a team beats a same-named entry
    for key, t in teams.items():
        n = _norm(t.get("name", ""))
        if len(n) >= 3:
            index.setdefault(n, ("t", key))
            if n.startswith("the "):
                index.setdefault(n[4:], ("t", key))
    for wid, nm in names.items():
        n = _norm(nm)
        if len(n) >= 3 and n not in ("the", "aew", "pop", "epic", "music"):
            index.setdefault(n, ("w", wid))
    for a, target in ALIASES.items():
        if isinstance(target, tuple):
            if target[1] in teams:
                index[a] = target
        elif isinstance(target, list):
            index[a] = ("ws", tuple(w for w in target if w in names))
        elif target in names:
            index[a] = ("w", target)
    keys = sorted(index, key=len, reverse=True)
    out: dict[str, list[dict]] = {}
    fixed = json.loads((ROOT / "data" / "theme_videos.json").read_text(encoding="utf-8"))
    for v in videos:
        title = v["title"]
        if v["id"] in fixed:  # matched by hand
            x = fixed[v["id"]]
            item = {"song": x.get("song") or song_of(title) or "Entrance theme", "yt": v["id"], "rank": v["rank"], "title": title,
                    "kind": x.get("kind") or ("variant" if VARIANT.search(title) else "entrance")}
            if v.get("published"):
                item["published"] = v["published"]
            if x.get("note"):
                item["note"] = x["note"]
            if x.get("team"):
                item["team"] = x["team"]
                hit = index.get(_norm(x["team"]))
                if hit and hit[0] == "t":
                    item["team_key"] = hit[1]
            for wid in x["who"]:
                out.setdefault(wid, []).append(item)
            continue
        if NOT_WRESTLER.search(title):
            continue
        song = song_of(title)
        if song and _norm(song) in index:  # "Kenny Omega- Double Prelude & Battle Cry AEW Entrance Theme"
            after = re.search(r"-\s*(.+?)\s*(?:AEW\b|Entrance\b|$)", title)
            song = after.group(1).strip() if after and _norm(after.group(1)) not in index else None
            rest = title
        else:
            rest = title.replace(f'"{song}"', " ") if song and f'"{song}"' in title else title
        # credits aren't wrestlers: "Bad Apple" ft Righteous Reg & Rich Latta- Bryan Keith AEW Entrance Theme
        who = re.sub(r"(?i)(?:\bft\b\.?|\bfeat\b\.?|\bfeaturing\b|(?<=[\"\s])by)\s+[^|(\[]*?(?:-\s|(?=[|(\[]))", " | ", rest)
        text = f" {_norm(who if _norm(who).replace('aew', '').replace('entrance', '').replace('theme', '').strip() else rest)} "
        hits = []
        for k in keys:
            if f" {k} " in text:
                hits.append(index[k])
                text = text.replace(f" {k} ", " | ")
        if not hits:
            continue
        kind = "variant" if VARIANT.search(title) else "entrance"
        for typ, ident in hits:
            item = {"song": song or "Entrance theme", "yt": v["id"], "kind": kind, "rank": v["rank"], "title": title}
            ver = re.findall(r"(?i)\((V\d[^)]*)\)|\b(1st|2nd|3rd)\b|\b(\d\.0)\b|\b(Remastered|Instrumental|Acoustic|Symphony|8-Bit|"
                             r"Prelude|Version 2|Chopped N Screwed|LIVE)\b", title)
            ver = [next(x for x in g if x) for g in ver]
            if ver:
                item["ver"] = " · ".join(dict.fromkeys(v_.replace("1st", "1st version").replace("2nd", "2nd version") for v_ in ver))
            if v.get("published"):
                item["published"] = v["published"]
            if typ == "w":
                out.setdefault(ident, []).append(item)
            elif typ == "ws":
                for wid in ident:
                    out.setdefault(wid, []).append(item)
            else:
                t = teams[ident]
                for wid in t.get("core") or t.get("members") or []:
                    out.setdefault(wid, []).append({**item, "team": t["name"], "team_key": ident})
    for lst in out.values():
        lst.sort(key=lambda x: x["rank"])
    return out
