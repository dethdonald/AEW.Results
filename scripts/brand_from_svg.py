"""Builds the Elite Archive brand files from the master logo (docs/img/brand/source/Elite_Archive.svg).

The master's ELITE / ARCHIVE are live <text>; they're turned into outlines with the same font
(Archivo Black) at the master's exact letter positions, so the files look the same on every device.
Run: python3 scripts/brand_from_svg.py path/to/archivo-black.woff2
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from make_logo import GOLD, Type  # same folder

ROOT = Path(__file__).resolve().parent.parent
BRAND = ROOT / "docs" / "img" / "brand"
SRC = BRAND / "source" / "Elite_Archive.svg"


def outline_text(svg: str, t: Type) -> str:
    """<text x=.. y=.. font-size>F<tspan x="a b c">REST</tspan></text> -> <path d=..> with the letters where they were."""
    def conv(m):
        x0, y, size, first, xs, rest = float(m.group(1)), float(m.group(2)), float(m.group(3)), m.group(4), m.group(5), m.group(6)
        xs = [float(v.replace("px", "")) for v in xs.split()]
        d = ""
        for ch, x in zip(first + rest, [x0] + xs):
            d += t.path(ch, x + t.width(ch, size) / 2, y, size) + " "
        word = (first + rest)
        return f'<path class="{word.lower()}" d="{d.strip()}"/>'
    return re.sub(r'<text x="([\d.]+)px" y="([\d.]+)px" style="[^"]*?font-size:([\d.]+)px;">(\w)<tspan x="([^"]+)"[^>]*>(\w+)</tspan></text>', conv, svg)


def colour(svg: str, white: str, gold: str = "url(#gold)") -> str:
    """Pieces in master order: A, E, ELITE, ARCHIVE, bracket frame."""
    svg = svg.replace("<svg ", "<svg ", 1)
    svg = re.sub(r'(<g id="Artboard1")', f"<defs>{GOLD}</defs>\\1", svg, count=1)
    paths = list(re.finditer(r"<path ", svg))
    fills = [white, gold, gold, white, white]  # A, E, ELITE, ARCHIVE, frame
    out, last = [], 0
    for p, fill in zip(paths, fills):
        out.append(svg[last:p.start()])
        out.append(f'<path fill="{fill}" ')
        last = p.end()
    out.append(svg[last:])
    return "".join(out)


def clean(svg: str) -> str:
    svg = re.sub(r"<\?xml.*?\?>\s*|<!DOCTYPE.*?>\s*", "", svg, flags=re.S)
    svg = svg.replace('width="100%" height="100%" ', "")
    svg = re.sub(r'\s*<g transform="matrix\(66[^"]*"\>\s*</g>', "", svg)  # empty helper groups
    return svg.replace('<svg ', '<svg role="img" aria-label="Elite Archive" ', 1)


def pieces(svg: str) -> tuple[str, str]:
    """(E path element with its group, A path element with its group) from the coloured logo, for the mark."""
    a = re.search(r'<g transform="matrix\(1,0,0,1,283[^"]*">\s*<path[^>]*/>\s*</g>', svg).group(0)
    e = re.search(r'<g transform="matrix\(1,0,0,1,-88[^"]*">\s*<path[^>]*/>\s*</g>', svg).group(0)
    return e, a


def main(font: str) -> None:
    t = Type(font)
    master = clean(outline_text(SRC.read_text(encoding="utf-8"), t))
    dark = colour(master, "#ffffff")
    (BRAND / "logo.svg").write_text(dark)
    (BRAND / "logo-light.svg").write_text(colour(master, "#111111"))
    (BRAND / "logo-mono-white.svg").write_text(colour(master, "#ffffff", "#ffffff"))
    (BRAND / "logo-mono-black.svg").write_text(colour(master, "#111111", "#111111"))
    e, a = pieces(dark)
    # artboard offset in the master is (-1482.484, -2188.825); E+A sit in x 114..531, y 110..373 of the artboard
    art = 'transform="matrix(1,0,0,1,-1482.483995,-2188.825078)"'
    mono = f"<g {art}>{e}{a}</g>"
    (BRAND / "mark.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="104 100 437 283" role="img" aria-label="Elite Archive"><defs>{GOLD}</defs>{mono}</svg>')
    (BRAND / "icon.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" role="img" aria-label="Elite Archive"><defs>{GOLD}</defs>'
        f'<rect width="512" height="512" rx="96" fill="#0b0b0d"/><g transform="translate(256 262) scale(.82) translate(-322.5 -241.5)">{mono}</g></svg>')
    size, track, x0 = 118, 6, 570
    w = max(t.width("ELITE", size, track), t.width("ARCHIVE", size, track))
    (BRAND / "wordmark.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="104 100 {x0 - 104 + w * 1.1 + 10:.0f} 283" role="img" aria-label="Elite Archive"><defs>{GOLD}</defs>{mono}'
        f'<g transform="translate({x0} 0) scale(1.1 1) translate({-x0} 0)">'
        f'<path d="{t.path("ELITE", x0 + t.width("ELITE", size, track) / 2, 228, size, track)}" fill="url(#gold)"/>'
        f'<path d="{t.path("ARCHIVE", x0 + t.width("ARCHIVE", size, track) / 2, 372, size, track)}" fill="#ffffff"/></g></svg>')
    print("built", sorted(p.name for p in BRAND.glob("*.svg")))


if __name__ == "__main__":
    main(sys.argv[1])
