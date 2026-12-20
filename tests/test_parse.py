import json
from pathlib import Path

from scraper import aewresults, wiki
from scraper.aew import parse_aew_events, parse_aew_roster, parse_aew_roster_categories, parse_aew_roster_data

FX = Path(__file__).parent / "fixtures"


def load(name):
    return (FX / name).read_text(encoding="utf-8")


def sample():
    d = json.loads(load("aewresults_sample.json"))
    events, names = aewresults.build_events(d["posts"], d["terms"], d["teams"])
    return {e["id"]: e for e in events}, names


def test_events_grouped_and_named():
    ev, _ = sample()
    assert set(ev) == {"2025-07-12-aew-all-in-2025-zero-hour", "2025-07-12-aew-all-in-2025",
                       "2026-12-09-aew-dynamite-375", "2025-08-20-aew-dynamite-307"}
    assert ev["2025-07-12-aew-all-in-2025"]["cat"] == "PPV"
    assert ev["2025-07-12-aew-all-in-2025-zero-hour"]["cat"] == "Pre-show"
    assert ev["2026-12-09-aew-dynamite-375"]["cat"] == "Dynamite"


def test_team_labels_and_ids():
    ev, names = sample()
    m = ev["2025-07-12-aew-all-in-2025-zero-hour"]["matches"][0]
    assert m["res"] == "W"
    assert m["sides"] == ["FTR ({dax-harwood} & {cash-wheeler})", "The Outrunners ({turbo-floyd} & {truth-magnum})"]
    assert m["ids"][0] == ["dax-harwood", "cash-wheeler"]
    assert "ftr" not in names


def test_winner_moved_first_and_order():
    ev, _ = sample()
    dyn = ev["2026-12-09-aew-dynamite-375"]["matches"]
    assert dyn[0]["sides"][0].startswith("{austin-gunn}")  # opening match, winners listed second in title
    assert dyn[-1]["sides"][0] == "{konosuke-takeshita}"
    assert "Continental Classic" in dyn[-1]["type"]


def test_multiway_titles_and_title_changes():
    ev, _ = sample()
    ppv = ev["2025-07-12-aew-all-in-2025"]["matches"]
    four = next(m for m in ppv if "Fatal 4 Way" in m["type"])
    assert len(four["sides"]) == 4 and four["title"] == "AEW TNT Title" and four["tc"]
    okada = next(m for m in ppv if m["sides"][0] == "{kazuchika-okada}")
    assert "AEW Unified Title" in okada["title"] and okada["tc"]
    page = next(m for m in ppv if m["sides"][0] == "{adam-page}")
    assert page["method"] == "Submission" and page["title"] == "AEW World Title"
    three_tag = next(m for m in ppv if "3 Way Tag" in m["type"])
    assert len(three_tag["sides"]) == 2 and not three_tag.get("tc")


def test_draw_and_excluded_show():
    ev, _ = sample()
    d = ev["2025-08-20-aew-dynamite-307"]["matches"][0]
    assert d["res"] == "D" and d["method"] == "Time Limit"
    assert d["sides"][0] == "Brodido ({brody-king} & {bandido})"
    assert not any("cmll" in k for k in ev)


def test_wikipedia_results_table():
    names = {}
    slug_of = wiki.make_slug_of({"adam-page": "Adam Page", "jon-moxley": "Jon Moxley"}, {"Hangman Page": "adam-page"})
    ms = wiki.parse_results_table(load("wiki_ppv.txt"), slug_of, names)
    assert ms[0]["pre"] and ms[0]["sides"][0] == "FTR ({cash-wheeler} & {dax-harwood})"
    assert ms[0]["mgr"] == ["{stokely-hathaway}", None] and ms[0]["mgr_ids"] == [["stokely-hathaway"], []]
    assert ms[0]["teams"] == [["FTR", ["cash-wheeler", "dax-harwood"]], ["The Outrunners", ["truth-magnum", "turbo-floyd"]]]
    assert ms[2]["mgr_ids"] == [[], [], ["matt-menard"], ["don-callis"]]
    assert ms[1]["sides"][1] == "{gabe-kidd} & Death Riders ({claudio-castagnoli} & {wheeler-yuta})"
    assert len(ms[2]["sides"]) == 4 and ms[2]["title"] == "AEW TNT Title"
    assert ms[3]["sides"] == ["{adam-page}", "{jon-moxley} (c)"] and ms[3]["tc"]
    assert ms[4]["res"] == "D"
    assert ms[5]["res"] == "U" and ms[5]["ids"] == [["orange-cassidy"], ["adam-page"]]


def test_wikipedia_odd_formats():
    names = {}
    slug_of = wiki.make_slug_of({"mjf": "MJF"}, {})
    text = """{{Pro wrestling results table
|match1 = [[Thekla]] (c) defeated Kris Statlander 2–1
|stip1 = Two out of three falls match for the [[AEW Women's World Championship]]
|match2 = Team Briscoe ([[Mark Briscoe]] and [[Orange Cassidy]]) defeated Team DCMJF (MJF, Kevin Knight, and Jake Doyle) by pinfall
|stip2 = Tag
|match3 = [[Kazuchika Okada]] (Continental) defeated [[Kenny Omega]] (International) by pinfall
|stip3 = Winner takes all
|match5 = [[Chris Jericho|Jericho]] defeated [["Big Boom!" A.J.]] and Davis and Doyle ([[Mark Davis]] and [[Jake Doyle]])
|stip5 = Three-way match
|match4 = ''Los Ingobernables de Japon'' ([[Tetsuya Naito]] and [[Hiromu Takahashi]]) vs. ??? 
|stip4 = Tag
}}"""
    ms = wiki.parse_results_table(text, slug_of, names)
    assert ms[0]["sides"] == ["{thekla} (c)", "{kris-statlander}"]
    assert ms[1]["sides"][1] == "Team DCMJF ({mjf}, {kevin-knight} & {jake-doyle})"
    assert ms[2]["sides"] == ["{kazuchika-okada}", "{kenny-omega}"]
    assert ms[3]["sides"] == ["Los Ingobernables de Japon ({tetsuya-naito} & {hiromu-takahashi})", "???"]
    assert ms[4]["sides"] == ["{chris-jericho}", "{big-boom-aj}", "Davis and Doyle ({mark-davis} & {jake-doyle})"]
    assert names["chris-jericho"] == "Chris Jericho" and names["big-boom-aj"] == "Big Boom A.J."


def test_wikipedia_list_rows():
    text = """===2026===
{| class="wikitable"
|-
! scope="row"|[[AEW Revolution (2026)|Revolution]]<ref>x</ref>
|March 15
|[[Los Angeles, California]]
|-
! scope="row" |[[AEW Dynasty (2026)|Dynasty]]
|April 12
|}
==Upcoming events==
===2026===
{| class="wikitable"
! scope="col" | Event
|-
|[[Worlds End (2026)|Worlds End]]<ref>x</ref>
|December 19
|[[Minneapolis, Minnesota]]
|}"""
    rows = wiki.parse_ppv_list(text)
    assert rows == [
        {"page": "AEW Revolution (2026)", "name": "Revolution", "year": 2026, "date": "2026-03-15"},
        {"page": "AEW Dynasty (2026)", "name": "Dynasty", "year": 2026, "date": "2026-04-12"},
        {"page": "Worlds End (2026)", "name": "Worlds End", "year": 2026, "date": "2026-12-19"},
    ]


def test_aew_events():
    evs = parse_aew_events(load("aew_events.html"))
    assert [e["date"] for e in evs] == ["2027-04-10", "2026-12-23"]
    assert evs[0]["venue"] == "SoFi Stadium" and evs[0]["city"] == "Los Angeles, CA"
    assert evs[0]["poster"].endswith("/b/rs:fit:768/a.jpg")


def test_aew_roster():
    r = parse_aew_roster(load("aew_roster.html"))
    assert len(r) == 1 and r[0]["name"] == "Darby Allin" and r[0]["img"] is None  # lazy placeholder ignored


def test_aew_roster_categories():
    cats = parse_aew_roster_categories(load("aew_roster.html"))
    assert cats == {"https://www.allelitewrestling.com/roster/116": ["Men"],
                    "https://www.allelitewrestling.com/roster/77": ["Broadcast Team"]}


def test_renamed_wrestlers_share_one_id():
    people = {
        "Matt Jackson (wrestler)": {"t": "Matthew Jackson (wrestler)", "d": "American professional wrestler"},
        "Matthew Jackson (wrestler)": {"t": "Matthew Jackson (wrestler)", "d": "American professional wrestler"},
        "Hangman Page": {"t": "Adam Page", "d": "American professional wrestler"},
        "Kofi": {"t": "Kofi", "d": "Disambiguation page", "dis": True},
    }
    slug_of = wiki.make_slug_of({}, {}, people)
    assert slug_of("Matt Jackson (wrestler)", "Matt Jackson") == slug_of("Matthew Jackson (wrestler)", "Matthew Jackson") == "matthew-jackson"
    assert slug_of("Hangman Page", "Hangman Page") == "adam-page"
    assert slug_of("Kofi", "Kofi") == "kofi"
    assert wiki.is_person(people["Hangman Page"]) and not wiki.is_person(people["Kofi"])


def test_aew_roster_photos_from_page_data():
    d = parse_aew_roster_data(load("aew_roster.html"))
    darby = d["https://www.allelitewrestling.com/roster/116"]
    assert darby["cats"] == ["Men"] and darby["img"] == "https://www.allelitewrestling.com/imgproxy/480.jpg"


def test_infobox_dates():
    assert wiki._infobox_date("{{death date and age|2020|12|26|1979|12|16}}") == "2020-12-26"
    assert wiki._infobox_date("[[Revolution (2024)|March 3, 2024]]") == "2024-03-03"
    assert wiki._infobox_date("May 16, 2000<ref>{{Cite web|url=x}}</ref>") == "2000-05-16"
    assert wiki._infobox_date("2019") == "2019"
    assert wiki._infobox_date("") is None


def test_aew_article_headings_and_prose():
    from scraper import aew_parse as ap
    names = ap.Names({"Jon Moxley": "jon-moxley", "Mike Bailey": "mike-bailey", "Mercedes Moné": "mercedes-mone",
                      "AZM": "azm", "Toni Storm": "toni-storm", "Deonna Purrazzo": "deonna-purrazzo",
                      "CM Punk": "cm-punk", "Adam Page": "adam-page", "Jake Doyle": "jake-doyle",
                      "Mark Davis": "mark-davis", "Don Callis": "don-callis"})
    art = {"title": "AEW Collision Results: December 5, 2026", "date": "2026-12-06", "url": "u", "blocks": [
        ["li", "Tag Match: Mark Davis & Jake Doyle of the Don Callis Family def. Jon Moxley & Mike Bailey"],
        ["h3", "Continental Classic Gold League Match: Death Riders’ AEW Continental Champion Jon Moxley (6) def. United Empire’s “Speedball” Mike Bailey (6)"],
        ["p", "Moxley won with a bulldog choke."],
        ["h3", "Tag Match: Mark Davis & Jake Doyle of the Don Callis Family def. Jon Moxley & Mike Bailey"],
        ["b", "“Timeless” Toni Storm (c.) vs. “The Virtuosa” Deonna Purrazzo!"],
        ["p", "Toni smashed Deonna with the running hip attack for a near fall!"],
        ["p", "When Deonna turned around, Toni drilled Deonna with a piledriver and pinned her."],
        ["b", "AEW World Championship Match!"],
        ["b", "“Hangman” Adam Page (c.) vs. CM Punk!"],
        ["p", "Page tried for the Buckshot lariat but CM Punk countered with the GTS and pinned Adam Page!"],
        ["h3", "Just announced for next week:"],
        ["b", "-Mercedes Moné vs. AZM!"],
    ]}
    ev = ap.parse_article(art, names, {})
    assert ev["date"] == "2026-12-05" and ev["cat"] == "Collision"
    ms = ev["matches"]
    assert len(ms) == 4  # summary-list duplicate removed, preview ignored
    assert ms[0]["ids"] == [["mark-davis", "jake-doyle"], ["jon-moxley", "mike-bailey"]]
    assert ms[1]["ids"] == [["jon-moxley"], ["mike-bailey"]] and "Continental Classic" in ms[1]["type"]
    assert ms[2]["ids"][0] == ["toni-storm"] and ms[2]["inferred"]
    assert ms[3]["ids"][0] == ["cm-punk"] and ms[3]["title"] == "AEW World Title" and ms[3].get("tc")


def test_recap_locations():
    from scraper.aew_parse import location_of
    assert location_of([["b", "Tonight’s episode of AEW DYNAMITE was broadcast live from the UW – Milwaukee Panther Arena in Milwaukee, WI!"]]) \
        == ("UW – Milwaukee Panther Arena", "Milwaukee, WI")
    assert location_of([["p", "Tonight’s episode was broadcast live from the 1stBank Center in Broomfield, CO!"]]) == ("1stBank Center", "Broomfield, CO")
    assert location_of([["p", "The LIVE 3-HOUR SPECIAL AEW Dynamite and Collision from Portland, Maine, on TBS was great!"]])[1] == "Portland, Maine"
    assert location_of([["p", "Nothing about places here."]]) == (None, None)


def test_moderation_sets_winner_and_promotes_card():
    from scraper import moderation as mod
    card = {"id": "2026-12-19-x", "name": "X", "cat": "PPV", "date": "2026-12-19", "matches": [
        {"type": "Singles", "res": "U", "sides": ["{a}", "{b} (c)"], "ids": [["a"], ["b"]], "mgr": [None, "{m}"], "mgr_ids": [[], ["m"]]},
        {"type": "Tag", "res": "U", "sides": ["{c} & {d}", "{e} & {f}"], "ids": [["d", "c"], ["e", "f"]]}]}
    events, upcoming = [], [card]
    ov = {"events": {"2026-12-19-x": {"m": {"a|b": {"w": "b", "res": "W", "method": "Pinfall"}},
                                      "add": [{"type": "Singles", "sides": ["{g}", "{h}"], "ids": [["g"], ["h"]]}]}}}
    assert mod.apply(ov, events, upcoming) == ["2026-12-19-x"]
    assert upcoming == [] and len(events) == 1
    m = events[0]["matches"][0]
    assert m["res"] == "W" and m["ids"] == [["b"], ["a"]] and m["mgr"] == ["{m}", None] and m["mod"]
    assert events[0]["matches"][1]["res"] == "U" and events[0]["matches"][2]["added"]


def test_moderation_matches_renamed_show_and_draw():
    from scraper import moderation as mod
    ev = {"id": "2026-12-23-aew-dynamite-holiday-bash", "name": "AEW Dynamite: Holiday Bash", "cat": "Dynamite", "date": "2026-12-23",
          "matches": [{"type": "S", "res": "W", "inferred": True, "sides": ["{a}", "{b}"], "ids": [["a"], ["b"]]}]}
    ov = {"events": {"2026-12-23-aew-dynamite": {"show": {"name": "AEW Dynamite", "date": "2026-12-23", "cat": "Dynamite"},
                                                 "m": {"a|b": {"res": "NC"}}}}}
    events = [ev]
    mod.apply(ov, events, [])
    assert len(events) == 1 and ev["matches"][0]["res"] == "D" and ev["matches"][0]["method"] == "No contest"
    assert "inferred" not in ev["matches"][0]


def test_continental_classic_grid():
    from scraper import wiki
    from scraper.common import slugify
    cc = wiki.parse_continental_classic((FX / "wiki_cc_2025.txt").read_text(encoding="utf-8"), lambda t, s: slugify(t))
    blue, gold = cc["leagues"]
    assert blue["name"] == "Blue League" and len(blue["rows"]) == 6 and len(gold["rows"]) == 6
    assert blue["rows"][0] == {"id": "konosuke-takeshita", "name": "Konosuke Takeshita", "pts": 13, "q": True, "rec": [4, 0, 1]}
    assert gold["rows"][1]["c"] and gold["rows"][5]["name"] == "Mike Bailey" and gold["rows"][3]["name"] == "Pac"
    assert blue["cols"][2] == "mascara-dorada-ii"
    cas = blue["grid"][1]
    assert [c["r"] if c else "-" for c in cas] == ["W", "-", "L", "W", "L", "D"]
    assert cc["winner"] == "kyle-fletcher" and len(cc["semis"]) == 1 and cc["final"]["method"] == "pinfall"


def test_live_gate_windows():
    from datetime import datetime, timezone
    from scraper.live_gate import live_now
    dyn = [{"name": "AEW Dynamite", "start": "2026-12-26T01:00+00:00", "hours": 2, "pre": 0}]   # Fri 8pm ET
    ppv = [{"name": "AEW Worlds End", "start": "2026-12-20T01:00+00:00", "hours": 4, "pre": 1}]
    at = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    assert live_now(dyn, at("2026-12-26T00:50")) and live_now(dyn, at("2026-12-26T03:55"))   # 15 min early; +55 min overrun
    assert not live_now(dyn, at("2026-12-26T04:10")) and not live_now(dyn, at("2026-12-25T22:00"))
    assert "catch-up" in live_now(dyn, at("2026-12-26T06:05"))
    assert live_now(ppv, at("2026-12-19T23:50"))  # Zero Hour


def test_series_logo_names():
    from scraper import wiki
    assert wiki.series_name("AEW Worlds End 2026: Zero Hour") == "Worlds End"
    assert wiki.series_name("AEW All In: London") == "All In"
    assert wiki.series_name("AEW x NJPW Forbidden Door") == "Forbidden Door"
    assert wiki._infobox_file('{{Infobox\n| image = <div style="x">[[File:All In logo.png|250px]]</div>\n}}') == "All_In_logo.png"
    assert wiki._infobox_file("{{Infobox\n| image = AEW Full Gear logo.png\n| caption = x\n}}") == "AEW_Full_Gear_logo.png"


def test_show_names_from_recap_titles():
    from scraper.aew_parse import show_of
    assert show_of("A Tribute to PAC: Show Recap, Match Results") == ("AEW A Tribute to PAC", "Special")
    assert show_of("AEW Redemption Results: July 26, 2026 – Kenny Omega Retains")[1] == "PPV"


def test_fandom_aew_themes():
    from scraper.themes import parse_themes
    t = ("*'''Entrance music'''\n"
         ':*"[[Retaliation (Theme Song)|Retaliation]]" by CFO$ (June 16, 2014 – 2019)\n'
         ':*"Unscripted Violence" by Violent Idols (AEW)\n'
         ':*"Death Rider" by Yonosuke Kitamura (NJPW)\n'
         ':*"Wild Things" by The Troggs (AEW; 2020 – present)\n\n==Championships==')
    th = parse_themes(t)
    assert [x["song"] for x in th] == ["Unscripted Violence", "Wild Things"]
    assert th[1]["artist"] == "The Troggs" and th[1]["from"] == "2020"


def test_fandom_themes_by_aew_years():
    from scraper.themes import parse_themes
    t = ("*'''Entrance music'''\n"
         '**"Light Up The Night" by PRS (2019)\n**"Swervin On \'Em" by DJDPT (2022)\n'
         '**"Better Than You" by These Wolves\n**"Old One" by X (WWE)\n\n==Championships==')
    other = []
    th = parse_themes(t, 2022, other)
    assert [x["song"] for x in th] == ["Swervin On 'Em"] and other == ["Better Than You"]


def test_announced_card_from_results_article():
    from scraper import aew_parse
    finder = aew_parse.Names({"Kyle Fletcher": "kyle-fletcher", "MJF": "mjf", "Darby Allin": "darby-allin", "Mike Bailey": "mike-bailey"}, [])
    art = {"title": "AEW Dynamite Results: December 16, 2026", "date": "2026-12-17", "blocks": [
        ["h3", "Kyle Fletcher def. MJF"], ["p", "Some match write-up that goes on for a while and is clearly not a card line at all."],
        ["b", "Catch AEW Dynamite: New Year's Smash LIVE Friday, January 1 on TBS!"], ["b", "Already Announced:"],
        ["b", "AEW World Championship: Kyle Fletcher (c) vs. MJF"], ["b", "TNT Championship: Darby Allin (c) vs. Mike Bailey"],
        ["b", "Casino Gauntlet: Winner Earns a Title Shot"], ["b", "Tickets on sale now!"]]}
    (c,) = aew_parse.card_announcements(art, finder, {})
    assert c["date"] == "2027-01-01" and len(c["matches"]) == 3
    assert c["matches"][0]["ids"] == [["kyle-fletcher"], ["mjf"]] and c["matches"][0]["res"] == "U"


def test_reign_follows_match_result():
    from scraper.build import check_reigns_against_results
    titles = {"AEW World Title": [{"label": "{kyle-fletcher}", "ids": ["kyle-fletcher"], "date": "2026-12-19", "vacant": False}]}
    events = [{"date": "2026-12-19", "matches": [{"type": "AEW World Championship Ladder Match", "title": "AEW World Title", "res": "W",
                                                  "sides": ["{mjf}", "{kyle-fletcher}"], "ids": [["mjf"], ["kyle-fletcher"]]}]}]
    assert check_reigns_against_results(titles, events, {})
    assert titles["AEW World Title"][0]["ids"] == ["mjf"]
