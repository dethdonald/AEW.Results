# Elite Archive

![Elite Archive](docs/img/brand/logo-light.svg)

**📖 [See everything that's saved — champions, latest results, title histories and the change log → ARCHIVE.md](ARCHIVE.md)** (rebuilt automatically with every update)

Elite Archive is a phone-friendly site for AEW results: every Dynamite, Collision, Rampage and PPV, win/loss records,
head-to-head stats, announced cards for upcoming shows, and the AEW show schedule.

**Site:** https://dethdonald.github.io/AEW.Results/ (once GitHub Pages is on — see below)

## How it works

- `scraper/` (Python) collects the data:
  - **AEW** (`allelitewrestling.com`): results articles for the TV shows, upcoming dates and venues, news, roster portraits.
  - **Wikipedia**: PPV results, announced PPV cards, title histories, Battle of the Belts.
  - **[TheSmackDownHotel](https://www.thesmackdownhotel.com/events-results/aew/)**: second source every weekly show is checked
    against (`scraper/crosscheck.py`; hand-checked decisions in `data/crosscheck_fixes.json`).
- `.github/workflows/update.yml` runs every 6 hours (and on demand from the **Actions** tab), rebuilds
  the data and commits it to `docs/data/`.
- `docs/` is the website (plain HTML/CSS/JS, no build step), served by GitHub Pages.

Weekly TV cards aren't published anywhere structured, so **upcoming match-ups only show for PPVs**.

## Setup

1. **Settings → Pages** → Source: *Deploy from a branch* → Branch `main`, folder `/docs` → Save.
2. **Actions** tab → *Update data* → *Run workflow* (or wait for the next scheduled run).
3. On your phone, open the site and use *Add to Home Screen* to get it like an app.

## Tweaks

- A missing roster photo, or a Wikipedia name that doesn't link up with someone's record, usually means
  the sites spell the name differently. Add it to `data/name_overrides.json`, mapping that name to the
  wrestler's aewresults.com slug (the end of their URL, `aewresults.com/wrestler/SLUG/`),
  e.g. `{"Hangman Page": "adam-page", "Kofi Kingston": "kofi"}`.

## Local use

```sh
pip install -r requirements.txt pytest
python -m pytest            # parser tests
python -m scraper.run update # fetch new data and rebuild docs/data
cd docs && python -m http.server
```

Data: [TheSmackDownHotel](https://www.thesmackdownhotel.com), [Wikipedia](https://en.wikipedia.org), [AEW](https://www.allelitewrestling.com). Personal fan project,
not affiliated with AEW.

## Moderator mode

Tap **Moderator** at the bottom of any page and paste a fine-grained GitHub token that has only
**Contents: Read and write** on this repo. After that, every show page has **✎ Edit results** (and
tonight's show gets a button on Home): tap who won, how, add surprise matches. Each tap commits
`docs/data/overrides.json`; the site shows it within about a minute, and `rebuild.yml` folds it into
records, feuds and title histories. Moderator calls win over every scraped source.

## Brand

The master logo is `docs/img/brand/source/Elite_Archive.svg`. `scripts/brand_from_svg.py` turns its lettering into outlines (Archivo Black) and writes the versions in `docs/img/brand/`: `logo.svg` (dark backgrounds: gold E and ELITE, white A, ARCHIVE and frame), `logo-light.svg` (light backgrounds), `logo-mono-white.svg` / `logo-mono-black.svg` (one colour), `mark.svg` (EA monogram) and `icon.svg` plus PNG app icons. The site header uses the full `logo.svg`; there is deliberately no side-by-side wordmark.
