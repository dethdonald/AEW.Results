"""Promos and appearances on announced cards."""
from scraper import segments as sg
from scraper.aew_parse import Names

N = Names({"MJF": "maxwell-jacob-friedman", "Kyle Fletcher": "kyle-fletcher", "Adam Copeland": "edge", "Konosuke Takeshita": "konosuke-takeshita",
           "Wardlow": "wardlow", "Nick Wayne": "nick-wayne", "Sting": "sting"})
ART = {"id": 1, "title": "MJF to Speak, Casino Battle Royale Final Three Clash at AEW Dynamite: Holiday Bash", "date": "2026-12-22", "url": "u",
       "blocks": [["p", "Two announcements have been made for AEW Dynamite: Holiday Bash, Wednesday, December 23, live at 8 p.m. ET/7 p.m. CT on TBS and HBO Max!"],
                  ["h2", "We'll Hear From Four-Time AEW World Champion MJF"], ["p", "..."],
                  ["h2", "3-Way Match: Konosuke Takeshita vs. Wardlow vs. Nick Wayne"], ["h2", "Tickets & Upcoming Shows"], ["h3", "MJF appears"]]}


def test_kinds_and_people():
    s = sg.segment("“The Protostar” Kyle Fletcher and MJF Come Face to Face!", N, {})
    assert s["kind"] == "Face to face" and s["ids"] == ["kyle-fletcher", "maxwell-jacob-friedman"]
    assert sg.segment("Adam Copeland Sits Down with Mick Foley to Discuss His Future", N, {})["kind"] == "Interview"
    assert sg.segment("How to Watch AEW Dynamite", N, {}) is None
    assert sg.segment("MJF vs. Wardlow", N, {}) is None


def test_announcement_article():
    a = sg.announcements(ART, N, {})
    assert a["date"] == "2026-12-23" and [x["kind"] for x in a["segs"]] == ["Promo"]
    assert a["matches"][0]["ids"] == [["konosuke-takeshita"], ["wardlow"], ["nick-wayne"]]
    assert a["tv"] == {"start_utc": "2026-12-24T01:00:00Z", "on": ["TBS", "HBO Max"]}


def test_event_page_adds_only_what_is_new():
    page = {"matches": ["MJF", "Nick Wayne vs Konosuke Takeshita vs Wardlow"], "appear": ["MJF", "Wardlow", "Sting"], "url": "e"}
    x = sg.for_show("2026-12-23", [sg.announcements(ART, N, {})], page, N, {}, [])
    assert len(x["matches"]) == 1 and len(x["segs"]) == 1 and x["also"] == ["sting"]
    y = sg.for_show("2026-12-23", [], page, N, {}, [])
    assert y["segs"][0]["ids"] == ["maxwell-jacob-friedman"] and len(y["matches"]) == 1
