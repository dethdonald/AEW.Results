"""Decide whether the 15-minute live workflow should update now (standard library only, so it's quick).

Updates from 15 minutes before a show (or its pre-show) until an hour after its expected finish,
because shows overrun, plus one catch-up about three hours after the finish, when AEW posts its recap.
Prints run=true/false and writes it to $GITHUB_OUTPUT when that is set."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEDULE = Path(__file__).resolve().parent.parent / "docs" / "data" / "schedule.json"


def live_now(shows: list[dict], now: datetime) -> str | None:
    for sh in shows:
        start = datetime.fromisoformat(sh["start"])
        begin = start - timedelta(hours=sh.get("pre", 0), minutes=15)
        end = start + timedelta(hours=sh.get("hours", 3))
        if begin <= now <= end + timedelta(hours=1):
            return f"{sh['name']} (on air / just finished)"
        if end + timedelta(hours=3) <= now < end + timedelta(hours=3, minutes=15):
            return f"{sh['name']} (catch-up for AEW's recap)"
    return None


def main() -> None:
    try:
        shows = json.loads(SCHEDULE.read_text(encoding="utf-8")).get("shows", [])
    except (OSError, ValueError):
        shows = []
    force = os.environ.get("FORCE") == "true"
    why = "forced" if force else live_now(shows, datetime.now(timezone.utc))
    run = "true" if why else "false"
    print(f"run={run}" + (f" — {why}" if why else ""))
    if out := os.environ.get("GITHUB_OUTPUT"):
        with open(out, "a") as f:
            f.write(f"run={run}\n")


if __name__ == "__main__":
    sys.exit(main())
