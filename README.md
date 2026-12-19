# AEW.Results

A phone-friendly site for AEW results: every Dynamite, Collision, Rampage and PPV, win/loss records,
head-to-head stats, announced cards for upcoming shows, and the AEW show schedule.

**Site:** https://dethdonald.github.io/AEW.Results/ (once GitHub Pages is on — see below)

> **Status:** Cagematch's firewall (Sucuri) blocks automated requests from GitHub's servers, so the
> Cagematch part is switched off (`CAGEMATCH: "0"` in the workflow) until another results source is chosen.
> The AEW schedule and roster still update.

## How it works

- `scraper/` (Python) collects the data:
  - **Cagematch** (`cagematch.net`): all AEW results and announced cards. Cagematch's robots.txt asks for
    527 seconds between requests, and the scraper sticks to that, even across runs.
  - **AEW** (`allelitewrestling.com`): upcoming show dates/times/venues and roster portraits.
    The portraits load straight from AEW's site, so no images are stored here.
- `.github/workflows/update.yml` runs every 6 hours (and on demand from the **Actions** tab). Each run:
  1. grabs AEW's schedule and roster,
  2. pulls the 100 most recent shows from Cagematch,
  3. pulls the announced cards for the next 4 shows,
  4. continues the full-history backfill until it's done (about 13 pages, ~2 hours, one time only).
  Results are committed to `docs/data/`.
- `docs/` is the website (plain HTML/CSS/JS, no build step), served by GitHub Pages.

## Setup

1. **Settings → Pages** → Source: *Deploy from a branch* → Branch `main`, folder `/docs` → Save.
2. **Actions** tab → *Update data* → *Run workflow* (or wait for the next scheduled run).
3. On your phone, open the site and use *Add to Home Screen* to get it like an app.

## Tweaks

- A roster photo not showing on a wrestler's page usually means AEW and Cagematch spell the name
  differently. Add it to `data/name_overrides.json`, mapping the AEW name to the Cagematch wrestler ID
  (the number in their Cagematch URL, `?id=2&nr=NUMBER`), e.g. `{"Kofi Kingston": 3687}`.
- `UPCOMING_CARDS` (default 4) in the workflow env controls how many upcoming cards are fetched per run.

## Local use

```sh
pip install -r requirements.txt pytest
python -m pytest            # parser tests
python -m scraper.run build # rebuild site data from what's already downloaded
cd docs && python -m http.server
```

Data: [Cagematch](https://www.cagematch.net), [AEW](https://www.allelitewrestling.com). Personal fan project,
not affiliated with AEW.
