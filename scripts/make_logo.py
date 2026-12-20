"""Draws the Elite Archive logo as clean SVG (no textures).

Run: python3 scripts/make_logo.py path/to/archivo-black.woff2
Writes docs/img/brand/: logo.svg (for dark backgrounds), logo-light.svg (for light backgrounds),
mark.svg (the EA monogram), icon.svg (app icon), wordmark.svg (header lockup).
The lettering is converted to outlines, so the files don't depend on any installed font.
"""
from __future__ import annotations

import sys
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

OUT = Path(__file__).resolve().parent.parent / "docs" / "img" / "brand"
GOLD = """<linearGradient id="gold" x1="0" y1="0" x2="0.35" y2="1">
  <stop offset="0" stop-color="#f8e08e"/><stop offset=".45" stop-color="#d9a93c"/><stop offset="1" stop-color="#a5741c"/>
</linearGradient>"""


class Type:
    def __init__(self, path: str):
        self.font = TTFont(path)
        self.glyphs = self.font.getGlyphSet()
        self.cmap = self.font.getBestCmap()
        self.upm = self.font["head"].unitsPerEm

    def width(self, text: str, size: float, track: float = 0) -> float:
        s = size / self.upm
        return sum(self.glyphs[self.cmap[ord(c)]].width * s for c in text) + track * (len(text) - 1)

    def path(self, text: str, cx: float, baseline: float, size: float, track: float = 0) -> str:
        """Outline path for text centred on cx, sitting on baseline."""
        s = size / self.upm
        x = cx - self.width(text, size, track) / 2
        pen = SVGPathPen(self.glyphs)
        for c in text:
            g = self.glyphs[self.cmap[ord(c)]]
            g.draw(TransformPen(pen, (s, 0, 0, -s, x, baseline)))
            x += g.width * s + track
        return pen.getCommands()


# ---- the monogram: a block E whose right edge follows the A's slanted left leg
def a_left(y: float) -> float:  # x of the A's outer left edge at height y
    return 395 + 120 * (440 - y) / 270


GAP = 22
E = [(200, 170), (a_left(170) - GAP, 170), (a_left(230) - GAP, 230), (280, 230), (280, 280),
     (a_left(280) - GAP - 52, 280), (a_left(335) - GAP - 52, 335), (280, 335), (280, 385),
     (a_left(385) - GAP, 385), (a_left(440) - GAP, 440), (200, 440)]
A_OUT = [(395, 440), (515, 170), (615, 170), (785, 440), (690, 440), (655.4, 385), (514.4, 385), (490, 440)]
A_HOLE = [(539, 330), (572.7, 254), (621, 330)]


def poly(pts) -> str:
    return "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + " Z"


def monogram(white: str) -> str:
    return (f'<path d="{poly(E)}" fill="url(#gold)"/>'
            f'<path d="{poly(A_OUT)} {poly(A_HOLE)}" fill="{white}" fill-rule="evenodd"/>')


def logo(t: Type, white: str) -> str:
    """Square-ish lockup: ELITE on the frame's top line, ARCHIVE on its bottom line."""
    top, bottom, left, right, stroke = 112, 500, 92, 908, 14
    tw = t.width("ELITE", 78, 4)
    bw = t.width("ARCHIVE", 72, 4)
    pad = 26
    frame = [
        (left, top - stroke / 2, 500 - tw / 2 - pad - left, stroke),      # top line, left of ELITE
        (500 + tw / 2 + pad, top - stroke / 2, right - (500 + tw / 2 + pad), stroke),
        (left, bottom - stroke / 2, 500 - bw / 2 - pad - left, stroke),  # bottom line, left of ARCHIVE
        (500 + bw / 2 + pad, bottom - stroke / 2, right - (500 + bw / 2 + pad), stroke),
        (left - stroke / 2, top - stroke / 2, stroke, bottom - top + stroke),  # sides
        (right - stroke / 2, top - stroke / 2, stroke, bottom - top + stroke),
    ]
    rects = "".join(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{white}"/>' for x, y, w, h in frame)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="70 50 860 500" role="img" aria-label="Elite Archive">'
            f'<defs>{GOLD}</defs>{rects}'
            f'<path d="{t.path("ELITE", 500, top + 28, 78, 4)}" fill="url(#gold)"/>'
            f'<path d="{t.path("ARCHIVE", 500, bottom + 26, 72, 4)}" fill="{white}"/>'
            f'<g transform="translate(8 0)">{monogram(white)}</g></svg>')


def mark(white: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="185 155 615 300" role="img" aria-label="Elite Archive">'
            f'<defs>{GOLD}</defs>{monogram(white)}</svg>')


def icon() -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" role="img" aria-label="Elite Archive">'
            f'<defs>{GOLD}</defs><rect width="512" height="512" rx="96" fill="#0b0b0d"/>'
            f'<g transform="translate(256 256) scale(.62) translate(-492.5 -305)">{monogram("#ffffff")}</g></svg>')


def wordmark(t: Type) -> str:
    """Header lockup: the monogram, then ELITE over ARCHIVE."""
    size, track = 118, 6
    w = max(t.width("ELITE", size, track), t.width("ARCHIVE", size, track))
    x0 = 830
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="185 160 {x0 - 185 + w + 10:.0f} 285" role="img" aria-label="Elite Archive">'
            f'<defs>{GOLD}</defs>{monogram("#ffffff")}'
            f'<path d="{t.path("ELITE", x0 + t.width("ELITE", size, track) / 2, 286, size, track)}" fill="url(#gold)"/>'
            f'<path d="{t.path("ARCHIVE", x0 + t.width("ARCHIVE", size, track) / 2, 440, size, track)}" fill="#ffffff"/>'
            f'</svg>')


if __name__ == "__main__":
    t = Type(sys.argv[1])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "logo.svg").write_text(logo(t, "#ffffff"))
    (OUT / "logo-light.svg").write_text(logo(t, "#111111"))
    (OUT / "mark.svg").write_text(mark("#ffffff"))
    (OUT / "icon.svg").write_text(icon())
    (OUT / "wordmark.svg").write_text(wordmark(t))
    print("wrote", sorted(p.name for p in OUT.iterdir()))
