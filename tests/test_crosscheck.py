"""The second-source check on weekly shows."""
from scraper import crosscheck as cc


def _ev(**m):
    base = {"sides": ["{a-a}", "{b-b}"], "ids": [["a-a"], ["b-b"]], "res": "W"}
    return {"id": "2024-01-03-aew-dynamite", "date": "2024-01-03", "cat": "Dynamite", "name": "AEW Dynamite", "matches": [{**base, **m}]}


def test_repeats_are_dropped_once():
    e = _ev()
    e["matches"] = e["matches"] * 2
    log = []
    cc.drop_repeats([e], log)
    assert len(e["matches"]) == 1 and log[0][0] == "repeat"


def test_battle_of_the_belts_leaves_the_weekly_show():
    e = _ev()
    e["name"] = "AEW Rampage & Battle of the Belts"
    e["cat"] = "Rampage"
    sp = {"name": "AEW Battle of the Belts V", "date": "2024-01-03", "matches": [dict(e["matches"][0])]}
    add = cc.split_botb([e], [sp], {"a-a": "Al Able", "b-b": "Bo Best"}, [])
    assert add == [sp] and e["matches"] == [] and e["name"] == "AEW Rampage"
