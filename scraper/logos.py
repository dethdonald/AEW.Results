"""Show logos, cleaned up so they all look alike on the site: real logos only (posters and photos
are rejected), solid backgrounds made transparent, trimmed to the artwork, dark logos lightened for
the dark theme, and saved at one size to docs/img/logos/<key>.png."""
from __future__ import annotations

import io
import re
from collections import deque
from pathlib import Path

from PIL import Image, ImageOps

from .common import slugify

OUT = Path(__file__).resolve().parent.parent / "docs" / "img" / "logos"
VERSION = 4
HEIGHT = 120          # stored height; the site shows them in a fixed box
MAX_W = 360


def _corners(im: Image.Image) -> list[tuple]:
    w, h = im.size
    pts = [(x, y) for x in (0, 1, w - 2, w - 1) for y in (0, 1, h - 2, h - 1)]
    return [im.getpixel(p) for p in pts]


def _close(a, b, tol=40) -> bool:
    return sum(abs(int(x) - int(y)) for x, y in zip(a[:3], b[:3])) <= tol


def _clear_background(im: Image.Image) -> Image.Image | None:
    """Make an opaque logo's solid background transparent, flooding in from the edges only so
    the same colour inside the artwork survives. None if the edges aren't one colour (a poster)."""
    rgba = im.convert("RGBA")
    corners = _corners(rgba)
    if all(c[3] < 20 for c in corners):
        return rgba  # already transparent
    bg = corners[0]
    if not all(_close(c, bg) for c in corners):
        return None
    w, h = rgba.size
    px = rgba.load()
    seen = bytearray(w * h)
    q = deque([(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)])
    while q:
        x, y = q.popleft()
        i = y * w + x
        if seen[i]:
            continue
        seen[i] = 1
        p = px[x, y]
        if not _close(p, bg, 60):
            continue
        px[x, y] = (p[0], p[1], p[2], 0)
        if x > 0: q.append((x - 1, y))
        if x < w - 1: q.append((x + 1, y))
        if y > 0: q.append((x, y - 1))
        if y < h - 1: q.append((x, y + 1))
    return rgba


def _photographic(im: Image.Image) -> bool:
    """Posters and photos: lots of distinct colours across most of the frame."""
    small = im.convert("RGB").resize((64, 64), Image.NEAREST)  # no blending, so flat artwork stays flat
    return len(set(small.getdata())) > 1800


def _dark_key(rgba: Image.Image) -> Image.Image | None:
    """A wide logo printed on a near-black background (e.g. a JPEG): turn darkness into transparency.
    Posters are portrait or mostly bright, so they don't pass."""
    w, h = rgba.size
    if w < 1.3 * h:
        return None
    lum = rgba.convert("L")
    if max(lum.getpixel(p) for p in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]) > 70:
        return None
    alpha = lum.point(lambda v: 0 if v < 55 else min(255, (v - 55) * 4))
    if sum(1 for a in alpha.getdata() if a == 0) < 0.45 * w * h:
        return None
    out = rgba.copy()
    out.putalpha(alpha)
    return out


def clean_logo(data: bytes) -> Image.Image | None:
    im = Image.open(io.BytesIO(data))
    im.load()
    rgba0 = im.convert("RGBA")
    alpha0 = list(rgba0.getchannel("A").getdata())
    see_through = sum(1 for a in alpha0 if a < 25) / max(1, len(alpha0))
    if see_through < 0.05 and _photographic(im):
        keyed = _dark_key(rgba0)
        if keyed is None:
            return None  # an opaque picture: a poster or photo
        rgba0, see_through = keyed, 0.5
    rgba = rgba0 if see_through >= 0.05 else _clear_background(im)
    if rgba is None:
        return None
    alpha = rgba.getchannel("A")
    box = alpha.point(lambda a: 255 if a > 24 else 0).getbbox()
    if not box:
        return None
    rgba = rgba.crop(box)
    w, h = rgba.size
    visible = sum(1 for a in rgba.getchannel("A").getdata() if a > 24)
    if see_through < 0.05 and visible > 0.96 * w * h and _photographic(rgba):
        return None  # a full-bleed picture, not a logo
    # dark artwork disappears on the dark theme: lighten it
    lum = [l for l, a in zip(rgba.convert("L").getdata(), rgba.getchannel("A").getdata()) if a > 24]
    if lum and sum(lum) / len(lum) < 70:
        r, g, b, a = rgba.split()
        light = ImageOps.invert(Image.merge("RGB", (r, g, b)))
        rgba = Image.merge("RGBA", (*light.split(), a))
    scale = min(HEIGHT / h, MAX_W / w)
    return rgba.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)


def process(session, wanted: dict[str, list[str]], done: dict) -> dict:
    """wanted: key -> candidate URLs (best first). done: previous results {key: {"src", "file"}}.
    Returns the updated map; a key whose candidates are all posters maps to file None."""
    OUT.mkdir(parents=True, exist_ok=True)
    out = {}
    for key, urls in wanted.items():
        prev = done.get(key)
        fresh_rejection = prev and prev.get("file") is None and prev.get("tried") == urls
        kept_file = prev and prev.get("file") and prev.get("src") in urls and (OUT.parent.parent / prev["file"]).exists()
        if prev and prev.get("v") == VERSION and (fresh_rejection or kept_file):
            out[key] = prev
            continue
        result = {"src": urls[0] if urls else None, "file": None, "v": VERSION, "tried": urls}
        for url in urls:
            try:
                r = session.get(url, timeout=30)
                if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image"):
                    continue
                logo = clean_logo(r.content)
            except Exception as e:  # one bad file shouldn't stop the update
                print("logo failed:", url, e)
                continue
            if logo is None:
                print("not a logo (poster/photo):", url)
                continue
            name = slugify(key) or "logo"
            logo.save(OUT / f"{name}.png", optimize=False)
            result = {"src": url, "file": f"img/logos/{name}.png", "v": VERSION}
            break
        out[key] = result
    return out


def wiki_logo_candidates(session, api, series: str) -> list[str]:
    """Logo-looking files on Wikipedia/Commons for a series, for when its infobox shows a poster."""
    urls = []
    for host in ("https://en.wikipedia.org/w/api.php", "https://commons.wikimedia.org/w/api.php"):
        hits = []
        for q in (f'AEW "{series}" logo', f'"{series}" logo'):
            try:
                r = session.get(host, params={"action": "query", "list": "search", "srnamespace": 6, "srlimit": 10,
                                              "srsearch": q, "format": "json"}, timeout=30).json()
                hits += r.get("query", {}).get("search", [])
            except Exception:
                continue
        for hit in hits:
            t = hit["title"].split(":", 1)[-1]
            words = [w for w in re.findall(r"\w+", series.lower()) if len(w) > 2]
            if "logo" in t.lower() and t.lower().endswith((".png", ".svg")) and all(w in t.lower() for w in words):
                base = "https://en.wikipedia.org" if "en.wikipedia" in host else "https://commons.wikimedia.org"
                u = f"{base}/wiki/Special:FilePath/{t.replace(' ', '_')}?width=400"
                if u not in urls:
                    urls.append(u)
    return urls


def crop_logo(data: bytes, box: list[float]) -> Image.Image:
    """Cut a logo out of a poster. Transparent if the cut-out has a plain background, otherwise
    kept as a badge with rounded corners."""
    im = Image.open(io.BytesIO(data)).convert("RGBA")
    w, h = im.size
    im = im.crop((round(box[0] * w), round(box[1] * h), round(box[2] * w), round(box[3] * h)))
    cleared = _clear_background(im)
    if cleared is not None and cleared is not im:
        bbox = cleared.getchannel("A").point(lambda a: 255 if a > 24 else 0).getbbox()
        im = cleared.crop(bbox) if bbox else im
    else:
        from PIL import ImageDraw
        mask = Image.new("L", im.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius=max(4, min(im.size) // 10), fill=255)
        im.putalpha(mask)
    scale = min(HEIGHT / im.height, MAX_W / im.width)
    return im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)


def process_crops(session, crops: dict, done: dict) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    out = {}
    for key, c in crops.items():
        if key.startswith("_"):
            continue
        src = f"{c['url']}#crop={','.join(map(str, c['box']))}"
        prev = done.get(key) or {}
        if prev.get("src") == src and prev.get("file") and (OUT.parent.parent / prev["file"]).exists():
            out[key] = prev
            continue
        try:
            r = session.get(c["url"], timeout=30)
            r.raise_for_status()
            logo = crop_logo(r.content, c["box"])
        except Exception as e:
            print("crop failed:", key, e)
            out[key] = {"src": src, "file": None, "v": VERSION}
            continue
        name = slugify(key)
        logo.save(OUT / f"{name}.png", optimize=False)
        out[key] = {"src": src, "file": f"img/logos/{name}.png", "v": VERSION, "cropped": True}
    return out


def process_local(folder, keys: list[str], done: dict) -> dict:
    """Logo files supplied by hand in data/logos/<show>.png win over anything downloaded or cropped."""
    import hashlib
    OUT.mkdir(parents=True, exist_ok=True)
    out = {}
    by_slug = {slugify(k): k for k in keys}
    for f in sorted(folder.glob("*.png")):
        key = by_slug.get(f.stem)
        if not key:
            continue
        data = f.read_bytes()
        src = f"local:data/logos/{f.name}#{hashlib.sha1(data).hexdigest()[:10]}"
        prev = done.get(key) or {}
        if prev.get("src") == src and prev.get("file") and (OUT.parent.parent / prev["file"]).exists():
            out[key] = prev
            continue
        logo = clean_logo(data)
        if logo is None:
            print("hand-supplied logo unusable:", f)
            continue
        logo.save(OUT / f"{f.stem}.png", optimize=False)
        out[key] = {"src": src, "file": f"img/logos/{f.stem}.png", "v": VERSION, "supplied": True}
    return out
