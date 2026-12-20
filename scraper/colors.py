"""Pull an accent colour out of a show's artwork, so each show's pages match its branding."""
from __future__ import annotations

import colorsys
import io


def accents(image_bytes: bytes, n: int = 2) -> list[str]:
    """The most vivid colours that cover a decent part of the image, as hex strings."""
    from PIL import Image
    im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    im.thumbnail((96, 96))
    q = im.quantize(colors=10, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    counts = sorted(q.getcolors(), reverse=True)
    total = sum(c for c, _ in counts)
    scored = []
    for count, idx in counts:
        r, g, b = pal[idx * 3: idx * 3 + 3]
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if v < 0.35 or s < 0.25 or count / total < 0.01:
            continue
        scored.append((count / total * (s ** 2) * v, h, (r, g, b)))
    scored.sort(reverse=True)
    out, hues = [], []
    for _, h, (r, g, b) in scored:
        if any(min(abs(h - x), 1 - abs(h - x)) < 0.08 for x in hues):
            continue  # want two different hues, not two shades of one
        hues.append(h)
        # lift dark colours so they read on a black background
        hh, ll, ss = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        r2, g2, b2 = colorsys.hls_to_rgb(hh, max(ll, 0.55), min(1, ss * 1.1))
        out.append("#%02x%02x%02x" % (round(r2 * 255), round(g2 * 255), round(b2 * 255)))
        if len(out) == n:
            break
    return out
