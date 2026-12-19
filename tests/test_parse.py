from pathlib import Path

from scraper.parse import (parse_aew_events, parse_aew_roster, parse_event_page,
                           parse_results_page)

FX = Path(__file__).parent / "fixtures"


def load(name):
    return (FX / name).read_text(encoding="utf-8")


def test_results_page_events():
    events, total = parse_results_page(load("results_page.html"))
    assert total == 1230
    assert [e["id"] for e in events] == [440700, 466312]
    rev, col = events
    assert rev["date"] == "2026-03-15" and rev["type"] == "Pay Per View" and rev["cat"] == "PPV"
    assert rev["venue"] == "Crypto.com Arena" and rev["loc"] == "Los Angeles, California, USA"
    assert col["cat"] == "Collision" and col["venue"] == "OG&E Coliseum"


def test_title_change_multi_way():
    m = parse_results_page(load("results_page.html"))[0][0]["matches"][0]
    assert m["res"] == "W" and m["tc"] is True and m["time"] == "22:55"
    assert m["title"] == "AEW National Title"
    assert m["ids"][0] == [18237] and len(m["sides"]) == 4
    assert m["sides"][1] == "{3827} (c)"


def test_tag_dq_and_teams():
    ev = parse_results_page(load("results_page.html"))[0][0]
    m = ev["matches"][1]
    assert m["method"] == "DQ"
    assert m["sides"][0] == "Babes Of Wrath ({26957} & {17272}) (c)"
    assert m["ids"] == [[26957, 17272], [10084, 17027]]
    assert ev["names"]["26957"] == "Harley Cameron"


def test_draw_and_points():
    ev = parse_results_page(load("results_page.html"))[0]
    draw = ev[0]["matches"][2]
    assert draw["res"] == "D" and draw["method"] == "Time Limit Draw"
    two_of_three = ev[0]["matches"][3]
    assert two_of_three["sides"] == ["{22328} (c)", "{20328}"]
    cc = ev[1]["matches"][3]
    assert cc["sides"] == ["{23592}", "{12214}"]


def test_managers_and_unlinked_names():
    col = parse_results_page(load("results_page.html"))[0][1]
    six = col["matches"][0]
    assert six["sides"][0] == "Ned Fulmer & Spanish Announce Project ({8047} & {10297})"
    assert 20399 not in six["ids"][1]  # manager is not a participant
    dco = col["matches"][1]
    assert dco["res"] == "D" and dco["ids"] == [[3940], [4006]]
    ref = col["matches"][2]
    assert ref["method"] == "referee's decision" and ref["ids"][1] == [20610, 27789]


def test_event_page_card():
    ev = parse_event_page(load("event_page.html"), 464104)
    assert ev["name"] == "AEW Worlds End 2026" and ev["cat"] == "PPV" and ev["date"] == "2026-12-19"
    assert ev["venue"] == "Target Center"
    assert [m["res"] for m in ev["matches"]] == ["U", "U", "U"]
    assert ev["matches"][1]["sides"] == ["???", "???"]
    assert len(ev["matches"][2]["sides"]) == 3


def test_aew_events():
    evs = parse_aew_events(load("aew_events.html"))
    assert [e["date"] for e in evs] == ["2027-04-10", "2026-12-23"]
    assert evs[0]["venue"] == "SoFi Stadium" and evs[0]["city"] == "Los Angeles, CA"
    assert evs[0]["poster"].endswith("/b/rs:fit:768/a.jpg")
    assert evs[1]["url"] == "https://www.allelitewrestling.com/events/26"


def test_aew_roster():
    r = parse_aew_roster(load("aew_roster.html"))
    assert len(r) == 1 and r[0]["name"] == "Darby Allin"
    assert r[0]["img"].endswith("1200b.jpg") or r[0]["img"].endswith("480b.jpg")
