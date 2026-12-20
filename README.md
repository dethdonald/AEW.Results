# Elite Archive

![Elite Archive](docs/img/brand/logo-light.svg)

**📖 [See everything that's saved — champions, latest results, title histories and the change log → ARCHIVE.md](ARCHIVE.md)** (rebuilt automatically with every update)

Elite Archive is a phone-friendly site for AEW results: every Dynamite, Collision, Rampage and PPV, win/loss records,
head-to-head stats, announced cards for upcoming shows, and the AEW show schedule.

**Site:** https://dethdonald.github.io/AEW.Results/ (once GitHub Pages is on — see below)

## How it works

- `scraper/` (Python) collects the data:
  - **[aewresults.com](https://aewresults.com)**: every AEW match since 2019 (winners, losers, finish,
    title changes) through the site's public WordPress API. The first run downloads the full history;
    after that only new or edited matches are fetched. It usually runs about a week behind.
  - **Wikipedia**: results and announced cards for PPVs near today, so PPV results show up the same night
    and upcoming PPV match-ups are listed. Once aewresults.com covers a PPV, its version is used.
  - **AEW** (`allelitewrestling.com`): upcoming show dates, times and venues, plus roster portraits.
    The portraits load straight from AEW's site, so no images are stored here.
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

Data: [aewresults.com](https://aewresults.com), [Wikipedia](https://en.wikipedia.org), [AEW](https://www.allelitewrestling.com). Personal fan project,
not affiliated with AEW.

## Moderator mode

Tap **Moderator** at the bottom of any page and paste a fine-grained GitHub token that has only
**Contents: Read and write** on this repo. After that, every show page has **✎ Edit results** (and
tonight's show gets a button on Home): tap who won, how, add surprise matches. Each tap commits
`docs/data/overrides.json`; the site shows it within about a minute, and `rebuild.yml` folds it into
records, feuds and title histories. Moderator calls win over every scraped source.

## Brand

The master logo is `docs/img/brand/source/Elite_Archive.svg`. `scripts/brand_from_svg.py` turns its lettering into outlines (Archivo Black) and writes the versions in `docs/img/brand/`: `logo.svg` (dark backgrounds: gold E and ELITE, white A, ARCHIVE and frame), `logo-light.svg` (light backgrounds), `logo-mono-white.svg` / `logo-mono-black.svg` (one colour), `mark.svg` (EA monogram) and `icon.svg` plus PNG app icons. The site header uses the full `logo.svg`; there is deliberately no side-by-side wordmark.
