from scraper import aew_parse as ap


def test_prose_intro_lines():
    assert ap._prose_vs("The next match of the evening was Dr. Britt Baker, D.M.D. facing “Hell’s Favorite Harlot” Priscilla Kelly!") \
        == "Dr. Britt Baker, D.M.D. vs. “Hell’s Favorite Harlot” Priscilla Kelly"
    out = ap._prose_vs("It was time for the AEW TNT Championship match with “The American Nightmare” Cody "
                       "(with Arn Anderson) defending against the Inner Circle’s Jake Hager!")
    assert out.startswith("AEW TNT Championship match: ") and " vs. " in out
    assert ap._prose_vs("Tony Schiavone was on the deck to interview Kenny Omega.").startswith("Tony")


def test_intro_heading_and_split_lines():
    assert ap._intro_head("Kicking off tonight’s show, making their debut, it was #FTR—Dax Harwood and Cash Wheeler "
                          "vs. The Butcher & The Blade!").startswith("#FTR")
    joined = ap._join_split_heads([["b", "Powerhouse Hobbs (c.)"], ["b", "vs."], ["b", "Silas Young!"]])
    assert joined == [["b", "Powerhouse Hobbs (c.) vs. Silas Young!"]]
    joined = ap._join_split_heads([["p", "Roderick Strong (with The Kingdom)"], ["p", "vs."], ["p", "“Hangman” Adam Page!"]])
    assert joined[0][0] == "b" and " vs. " in joined[0][1]


def test_winner_reading():
    sides = [["Jay White", "Jay White"], ["Adam Page", "“Hangman” Adam Page"]]
    para = "Page went for the Buckshot Lariat, but Jay White countered, blasted Page with the Blade Runner, and pinned Page!"
    assert ap.winner_from_prose([para], [sides[1], sides[0]]) == 1
    sides = [["MJF", "MJF"], ["Adam Page", "“Hangman” Adam Page"]]
    assert ap.winner_from_prose(["Hangman finished off MJF with the Buckshot Lariat, scoring the victory!"], sides) == 1
    sides = [["Christian Cage", "Christian Cage"], ["Hook", "HOOK"]]
    assert ap.winner_from_prose(["The ref disqualified Christian."], sides) == 1


def test_clean_side():
    assert ap._clean_side("Kicking things off tonight—“Mad King” Eddie Kingston") == "“Mad King” Eddie Kingston"
    assert ap._clean_side("“Mr. Mayhem” Wardlow was next") == "“Mr. Mayhem” Wardlow"
    assert ap._clean_side("former champ Thunder Rosa") == "Thunder Rosa"
