"""Entrance theme list."""
from scraper import theme_book as tb


def test_parse_song_artist_team_dates():
    t = tb.parse('Theme Song "Dark Side of T.R." by Mikey Rukus - with Dax Harwood - Team ( September 15, 2021 - Present )')
    assert t == {"song": "Dark Side of T.R.", "artist": "Mikey Rukus", "from": "2021-09-15", "to": "9999", "team": "Dax Harwood"}


def test_song_key_ignores_small_differences():
    assert tb.song_key("The Natural") == tb.song_key("Natural")
    assert tb.song_key("Blood & Glory") == tb.song_key("Blood And Glory")
