#!/usr/bin/env python3
"""Astral Age Sprint — procedural 80s New Age space-magic pilot generator.

Everything in the video is drawn and synthesized by this program:
nebula skies (fractal value noise), chrome geometry, glowing sigils,
crystals, a hooded traveller character, and an original synth-pad score.
No stock, no borrowed art or music, no real people.

Renders 64 seconds of 1080x1920 at 24 fps (8 shots of 8 s), pipes raw
frames to ffmpeg (H.264), synthesizes the audio track with numpy and
muxes it as AAC into video.mp4 next to this file.

Usage: python3 make_video.py
Requires: numpy, Pillow, ffmpeg on PATH.
"""

import math
import os
import subprocess
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
FPS = 24
DUR = 64.0
SHOT = 8.0
HERE = os.path.dirname(os.path.abspath(__file__))
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"

rng = np.random.default_rng(19860814)


# ---------------------------------------------------------------- noise ---
def value_noise(w, h, cells, seed):
    """Smooth value noise in [0, 1] via bicubic-upscaled random grid."""
    r = np.random.default_rng(seed)
    grid = (r.random((cells + 1, cells + 1)) * 255).astype(np.uint8)
    img = Image.fromarray(grid).resize((w, h), Image.BICUBIC)
    return np.asarray(img, dtype=np.float32) / 255.0


def fbm(w, h, seed, octaves=5):
    total, amp, norm = np.zeros((h, w), np.float32), 1.0, 0.0
    for i in range(octaves):
        total += amp * value_noise(w, h, 3 * (2 ** i), seed + i * 101)
        norm += amp
        amp *= 0.55
    return total / norm


def lerp_color(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def vertical_gradient(w, h, stops):
    """stops: list of (pos0to1, (r,g,b)). Returns float32 array h x w x 3."""
    ys = np.linspace(0.0, 1.0, h, dtype=np.float32)
    out = np.zeros((h, 3), np.float32)
    for i in range(len(stops) - 1):
        p0, c0 = stops[i]
        p1, c1 = stops[i + 1]
        m = (ys >= p0) & (ys <= p1)
        t = np.clip((ys[m] - p0) / max(p1 - p0, 1e-6), 0, 1)[:, None]
        out[m] = np.array(c0, np.float32) * (1 - t) + np.array(c1, np.float32) * t
    out[ys < stops[0][0]] = stops[0][1]
    out[ys > stops[-1][0]] = stops[-1][1]
    return np.repeat(out[:, None, :], w, axis=1)


def nebula(seed, deep, clouds):
    """Nebula sky: deep-space gradient + coloured fbm clouds + dust + stars.

    clouds: list of (color, strength, power) layers screened over the base.
    Returns an RGB PIL Image at full canvas size.
    """
    base = vertical_gradient(W, H, [(0.0, deep[0]), (0.55, deep[1]), (1.0, deep[2])])
    img = base.copy()
    for j, (color, strength, power) in enumerate(clouds):
        n = fbm(W // 2, H // 2, seed + j * 777)
        n = np.asarray(Image.fromarray((n * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC),
                       dtype=np.float32) / 255.0
        mask = np.clip((n - 0.38) / 0.62, 0, 1) ** power
        col = np.array(color, np.float32)
        img = img + (col - img) * (mask[:, :, None] * strength)
    dust = fbm(W // 2, H // 2, seed + 4242)
    dust = np.asarray(Image.fromarray((dust * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC),
                      dtype=np.float32) / 255.0
    img *= (1.0 - 0.45 * np.clip((dust - 0.55) / 0.45, 0, 1)[:, :, None])
    out = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    draw_stars(out, seed + 99, count=900)
    return out


def draw_stars(img, seed, count=900, ymax=1.0):
    r = np.random.default_rng(seed)
    d = ImageDraw.Draw(img, "RGBA")
    for _ in range(count):
        x, y = r.random() * W, r.random() * H * ymax
        s = r.random()
        rad = 0.6 + 2.2 * s ** 3
        warm = r.random()
        col = (255, 244, 214) if warm < 0.3 else (214, 235, 255) if warm < 0.7 else (255, 255, 255)
        a = int(90 + 165 * s)
        d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=col + (a,))
        if s > 0.965:  # sparkle cross on the brightest
            L = rad * 7
            d.line([x - L, y, x + L, y], fill=col + (110,), width=2)
            d.line([x, y - L, x, y + L], fill=col + (110,), width=2)
    return img


# ---------------------------------------------------------------- sprites -
_glow_cache = {}


def glow(color, radius):
    key = (color, radius)
    if key not in _glow_cache:
        size = radius * 2
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
        dist = np.sqrt((xx - radius) ** 2 + (yy - radius) ** 2) / radius
        alpha = np.clip(1.0 - dist, 0, 1) ** 2.2
        arr = np.zeros((size, size, 4), np.uint8)
        arr[:, :, 0], arr[:, :, 1], arr[:, :, 2] = color
        arr[:, :, 3] = (alpha * 255).astype(np.uint8)
        _glow_cache[key] = Image.fromarray(arr)
    return _glow_cache[key]


def paste_glow(base, cx, cy, color, radius, strength=1.0):
    g = glow(color, radius)
    if strength < 1.0:
        g = g.copy()
        a = np.asarray(g)[:, :, 3].astype(np.float32) * strength
        arr = np.asarray(g).copy()
        arr[:, :, 3] = a.astype(np.uint8)
        g = Image.fromarray(arr)
    base.alpha_composite(g, (int(cx - radius), int(cy - radius)))


def sigil(size, color, seed=7, points=7):
    """Glowing magic circle: rings, star polygon, rune ticks. RGBA sprite."""
    S = size * 2  # supersample
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = S / 2
    r = np.random.default_rng(seed)
    for frac, width, alpha in [(0.485, 7, 255), (0.455, 3, 200), (0.335, 5, 255), (0.30, 2, 170)]:
        rr = S * frac
        d.ellipse([c - rr, c - rr, c + rr, c + rr], outline=color + (alpha,), width=width)
    # star polygon (skip-connect)
    skip = 3 if points == 7 else 2
    pts = [(c + S * 0.335 * math.cos(-math.pi / 2 + 2 * math.pi * i / points),
            c + S * 0.335 * math.sin(-math.pi / 2 + 2 * math.pi * i / points)) for i in range(points)]
    order = [(i * skip) % points for i in range(points)] + [0]
    d.line([pts[i] for i in order], fill=color + (235,), width=5, joint="curve")
    for x, y in pts:
        d.ellipse([x - 13, y - 13, x + 13, y + 13], outline=color + (255,), width=4)
        d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(255, 255, 255, 255))
    # rune ticks between the outer rings
    for i in range(48):
        ang = 2 * math.pi * i / 48
        r0, r1 = S * 0.462, S * (0.478 if i % 2 else 0.484)
        x0, y0 = c + r0 * math.cos(ang), c + r0 * math.sin(ang)
        x1, y1 = c + r1 * math.cos(ang), c + r1 * math.sin(ang)
        d.line([x0, y0, x1, y1], fill=color + (230,), width=4)
        if r.random() < 0.4:
            mx, my = c + S * 0.44 * math.cos(ang + 0.06), c + S * 0.44 * math.sin(ang + 0.06)
            d.ellipse([mx - 5, my - 5, mx + 5, my + 5], fill=color + (220,))
    # inner diamond
    dd = S * 0.09
    d.polygon([(c, c - dd), (c + dd * 0.62, c), (c, c + dd), (c - dd * 0.62, c)],
              outline=color + (255,), width=5)
    img = img.resize((size, size), Image.LANCZOS)
    halo = img.filter(ImageFilter.GaussianBlur(size * 0.012))
    halo.alpha_composite(img)
    return halo


def _cloak_points(cx, top, height, half_w, sway=0.0):
    """Bell-shaped cloak outline, wavy hem. Coordinates in sprite space."""
    pts = []
    n = 26
    for i in range(n + 1):  # left side down
        t = i / n
        x = cx - half_w * (0.34 + 0.66 * t ** 1.25) + sway * t * t
        y = top + height * t
        pts.append((x, y))
    for i in range(1, 13):  # hem wave
        t = i / 12
        x = cx - half_w + 2 * half_w * t + sway
        y = top + height + math.sin(t * math.pi * 5) * height * 0.012
        pts.append((x, y))
    for i in range(n, -1, -1):  # right side up
        t = i / n
        x = cx + half_w * (0.34 + 0.66 * t ** 1.25) + sway * t * t
        y = top + height * t
        pts.append((x, y))
    return pts


def traveller(height, pose="stand"):
    """The hooded traveller: original character sprite, RGBA, rim-lit.

    pose: 'stand' staff planted | 'raise' staff lifted | 'back' from behind.
    """
    SS = 2
    h = height * SS
    w = int(height * 0.78) * SS
    cx = w // 2
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    hood_r = h * 0.105
    hood_cy = h * 0.115
    shoulder_y = h * 0.205
    sway = h * 0.02 if pose == "back" else 0.0
    cloak = _cloak_points(cx, shoulder_y, h * 0.775, w * 0.40, sway)

    # rim light: offset silhouette copies in cyan / magenta
    for dx, col in [(-7, (64, 224, 255, 150)), (7, (255, 64, 200, 150))]:
        d.polygon([(x + dx, y) for x, y in cloak], fill=col)
        d.ellipse([cx - hood_r + dx, hood_cy - hood_r * 1.18,
                   cx + hood_r + dx, hood_cy + hood_r * 1.18], fill=col)
    # cloak body with vertical gradient (deep indigo to violet)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).polygon(cloak, fill=255)
    grad = vertical_gradient(w, h, [(0.0, (26, 22, 64)), (0.55, (18, 16, 52)), (1.0, (44, 18, 78))])
    body = Image.fromarray(np.clip(grad, 0, 255).astype(np.uint8)).convert("RGBA")
    body.putalpha(mask)
    img.alpha_composite(body)
    d = ImageDraw.Draw(img)
    # front opening: magenta-violet inner robe triangle
    if pose != "back":
        inner = [(cx - w * 0.10, shoulder_y + h * 0.10), (cx + w * 0.10, shoulder_y + h * 0.10),
                 (cx + w * 0.20 + sway, h * 0.975), (cx - w * 0.20 + sway, h * 0.975)]
        imask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(imask).polygon(inner, fill=255)
        igrad = vertical_gradient(w, h, [(0.0, (88, 24, 110)), (1.0, (150, 30, 130))])
        ibody = Image.fromarray(np.clip(igrad, 0, 255).astype(np.uint8)).convert("RGBA")
        ibody.putalpha(imask)
        img.alpha_composite(ibody)
        d = ImageDraw.Draw(img)
        # gold trim down the opening
        d.line([inner[0], inner[3]], fill=(255, 205, 92, 255), width=5)
        d.line([inner[1], inner[2]], fill=(255, 205, 92, 255), width=5)
        # robe fold shading: dark seams + centre highlight
        for fx in (-0.13, -0.05, 0.05, 0.13):
            d.line([(cx + w * fx * 0.55, shoulder_y + h * 0.16),
                    (cx + w * fx + sway, h * 0.965)], fill=(70, 14, 80, 150), width=6)
        d.line([(cx, shoulder_y + h * 0.14), (cx + sway, h * 0.97)],
                fill=(255, 170, 240, 110), width=8)
        # cloak outer fold lines
        for fx in (-0.30, -0.24, 0.24, 0.30):
            d.line([(cx + w * fx * 0.5, shoulder_y + h * 0.10),
                    (cx + w * fx + sway, h * 0.96)], fill=(10, 8, 36, 170), width=7)
        # sash + buckle
        sash_y = h * 0.52
        d.polygon([(cx - w * 0.215, sash_y), (cx + w * 0.215, sash_y),
                   (cx + w * 0.235, sash_y + h * 0.045), (cx - w * 0.235, sash_y + h * 0.045)],
                  fill=(196, 30, 110, 255))
        bx, by, bs = cx, sash_y + h * 0.022, h * 0.028
        d.polygon([(bx, by - bs), (bx + bs * 0.7, by), (bx, by + bs), (bx - bs * 0.7, by)],
                  fill=(255, 214, 96, 255), outline=(255, 255, 255, 255), width=3)
    else:
        # back seam + gold clasp chain + glowing cloak edge trim
        d.line([(cx, shoulder_y + h * 0.06), (cx + sway, h * 0.96)], fill=(150, 110, 230, 200), width=5)
        for sgn, col in [(-1, (64, 224, 255, 235)), (1, (255, 64, 200, 235))]:
            edge = [(cx + sgn * w * 0.40 * (0.34 + 0.66 * (i / 20) ** 1.25) + sway * (i / 20) ** 2,
                     shoulder_y + h * 0.775 * (i / 20)) for i in range(21)]
            d.line(edge, fill=col, width=6)
        for fx in (-0.22, -0.11, 0.11, 0.22):
            d.line([(cx + w * fx * 0.45, shoulder_y + h * 0.12),
                    (cx + w * fx + sway, h * 0.96)], fill=(12, 10, 42, 180), width=7)
        for i in range(9):
            t = i / 8
            x = cx - w * 0.16 + w * 0.32 * t
            y = shoulder_y + h * 0.05 + math.sin(t * math.pi) * h * 0.035
            d.ellipse([x - 8, y - 8, x + 8, y + 8], fill=(255, 205, 92, 255))
    # hood
    hood_box = [cx - hood_r, hood_cy - hood_r * 1.18, cx + hood_r, hood_cy + hood_r * 1.18]
    hmask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(hmask).ellipse(hood_box, fill=255)
    hgrad = vertical_gradient(w, h, [(0.0, (52, 40, 110)), (1.0, (20, 16, 54))])
    hbody = Image.fromarray(np.clip(hgrad, 0, 255).astype(np.uint8)).convert("RGBA")
    hbody.putalpha(hmask)
    img.alpha_composite(hbody)
    d = ImageDraw.Draw(img)
    # hood point (soft peak swept back)
    d.polygon([(cx - hood_r * 0.55, hood_cy - hood_r * 0.95),
               (cx + hood_r * 0.25, hood_cy - hood_r * 1.62),
               (cx + hood_r * 0.72, hood_cy - hood_r * 0.72)], fill=(44, 34, 98, 255))
    if pose != "back":
        # shadowed face + glowing eyes (tall oval, hood fold arcs above)
        fr = hood_r * 0.62
        d.ellipse([cx - fr, hood_cy - fr * 1.28, cx + fr, hood_cy + fr * 1.34], fill=(6, 6, 20, 255))
        for k, rr in enumerate([1.06, 0.92]):
            d.arc([cx - hood_r * rr, hood_cy - hood_r * 1.18 * rr,
                   cx + hood_r * rr, hood_cy + hood_r * 1.18 * rr],
                  start=195, end=345, fill=(140, 120, 235, 200) if k else (255, 205, 92, 255), width=5)
        for ex in (-0.34, 0.34):
            x, y = cx + hood_r * ex, hood_cy + hood_r * 0.02
            paste_glow(img, x, y, (110, 240, 255), int(hood_r * 0.30), 0.9)
            d.ellipse([x - hood_r * 0.075, y - hood_r * 0.05, x + hood_r * 0.075, y + hood_r * 0.05],
                      fill=(220, 252, 255, 255))
        # pendant
        px, py = cx, shoulder_y + h * 0.135
        paste_glow(img, px, py, (255, 120, 230), int(h * 0.045), 0.85)
        ps = h * 0.026
        d.polygon([(px, py - ps), (px + ps * 0.62, py), (px, py + ps), (px - ps * 0.62, py)],
                  fill=(255, 170, 240, 255), outline=(255, 255, 255, 255), width=3)
    # staff (right side from viewer) with crescent + orb
    if pose == "raise":
        sx, top_y, bot_y = cx + w * 0.30, h * 0.015, h * 0.66
        hand_y = h * 0.30
    elif pose == "back":
        sx, top_y, bot_y = cx + w * 0.335, h * 0.10, h * 0.99
        hand_y = h * 0.47
    else:
        sx, top_y, bot_y = cx + w * 0.335, h * 0.055, h * 0.99
        hand_y = h * 0.47
    # sleeve arm to the staff
    d.line([(cx + w * 0.17, shoulder_y + h * 0.07), (sx, hand_y)],
           fill=(24, 20, 62, 255), width=int(h * 0.052))
    d.line([(cx + w * 0.17, shoulder_y + h * 0.07), (sx, hand_y)],
           fill=(64, 224, 255, 90), width=4)
    d.line([(sx, top_y + h * 0.05), (sx, bot_y)], fill=(196, 170, 110, 255), width=int(h * 0.011))
    d.line([(sx, top_y + h * 0.05), (sx, bot_y)], fill=(255, 240, 200, 255), width=3)
    # crescent finial
    cr = h * 0.042
    d.pieslice([sx - cr, top_y, sx + cr, top_y + 2 * cr], start=115, end=425,
               fill=(255, 214, 96, 255))
    d.ellipse([sx - cr * 0.82 + cr * 0.38, top_y + cr * 0.10,
               sx + cr * 0.82 + cr * 0.38, top_y + cr * 1.74], fill=(0, 0, 0, 0))
    orb_y = top_y + cr * 1.02
    paste_glow(img, sx, orb_y, (110, 240, 255), int(h * 0.075), 0.95)
    orr = h * 0.021
    d.ellipse([sx - orr, orb_y - orr, sx + orr, orb_y + orr], fill=(225, 252, 255, 255))
    # hand
    d.ellipse([sx - h * 0.016, hand_y - h * 0.016, sx + h * 0.016, hand_y + h * 0.016],
              fill=(232, 196, 168, 255))
    return img.resize((w // SS, h // SS), Image.LANCZOS)


def chrome_polygon(base, pts, stops=None):
    """Polygon filled with an airbrushed chrome gradient + bright edges."""
    stops = stops or [(0.0, (16, 24, 70)), (0.30, (120, 200, 255)), (0.46, (255, 255, 255)),
                      (0.58, (255, 120, 220)), (0.78, (60, 30, 110)), (1.0, (10, 12, 44))]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x0, y0, x1, y1 = int(min(xs)), int(min(ys)), int(max(xs)) + 1, int(max(ys)) + 1
    w, h = max(x1 - x0, 2), max(y1 - y0, 2)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).polygon([(x - x0, y - y0) for x, y in pts], fill=255)
    grad = vertical_gradient(w, h, stops)
    shape = Image.fromarray(np.clip(grad, 0, 255).astype(np.uint8)).convert("RGBA")
    shape.putalpha(mask)
    base.alpha_composite(shape, (x0, y0))
    d = ImageDraw.Draw(base)
    d.line(pts + [pts[0]], fill=(235, 250, 255, 255), width=4, joint="curve")
    return base


def crystal(base, cx, base_y, height, width, color, lean=0.0):
    """Faceted glowing crystal shard."""
    tip = (cx + lean, base_y - height)
    left = (cx - width / 2, base_y - height * 0.30)
    right = (cx + width / 2, base_y - height * 0.30)
    bl, br = (cx - width * 0.34, base_y), (cx + width * 0.34, base_y)
    dark = tuple(int(c * 0.35) for c in color)
    mid = tuple(int(c * 0.75) for c in color)
    d = ImageDraw.Draw(base, "RGBA")
    d.polygon([tip, left, bl, (cx, base_y - height * 0.12)], fill=mid + (235,))
    d.polygon([tip, (cx, base_y - height * 0.12), br, right], fill=dark + (235,))
    d.polygon([tip, left, (cx, base_y - height * 0.55)], fill=color + (200,))
    d.line([tip, left], fill=(255, 255, 255, 230), width=3)
    d.line([tip, right], fill=(255, 255, 255, 160), width=3)
    d.line([tip, (cx, base_y - height * 0.12)], fill=(255, 255, 255, 200), width=3)
    paste_glow(base, cx, base_y - height * 0.45, color, int(width * 1.15), 0.35)


def gradient_text(text, font_path, size, stops, tracking=0):
    """Letterspaced text filled with a vertical gradient. RGBA sprite."""
    font = ImageFont.truetype(font_path, size)
    widths = []
    for ch in text:
        bbox = font.getbbox(ch)
        widths.append((bbox[2] - bbox[0]) + tracking)
    total_w = int(sum(widths) - tracking) + size // 2
    total_h = int(size * 1.45)
    mask = Image.new("L", (total_w, total_h), 0)
    md = ImageDraw.Draw(mask)
    x = size // 4
    for ch, adv in zip(text, widths):
        md.text((x, size * 0.16), ch, font=font, fill=255)
        x += adv
    grad = vertical_gradient(total_w, total_h, stops)
    img = Image.fromarray(np.clip(grad, 0, 255).astype(np.uint8)).convert("RGBA")
    img.putalpha(mask)
    return img


def paste_text(base, sprite, cx, cy, outline=(8, 8, 32), glow_color=None):
    x, y = int(cx - sprite.width / 2), int(cy - sprite.height / 2)
    if glow_color:
        halo = Image.new("RGBA", sprite.size, glow_color + (0,))
        halo.putalpha(sprite.split()[3].filter(ImageFilter.GaussianBlur(14)))
        base.alpha_composite(halo, (x, y))
        base.alpha_composite(halo, (x, y))
    shadow = Image.new("RGBA", sprite.size, outline + (0,))
    shadow.putalpha(sprite.split()[3])
    for dx, dy in [(-3, 0), (3, 0), (0, -3), (0, 3), (0, 5)]:
        base.alpha_composite(shadow, (x + dx, y + dy))
    base.alpha_composite(sprite, (x, y))


# ---------------------------------------------------------------- scenes --
CHROME_STOPS = [(0.0, (255, 255, 255)), (0.32, (150, 225, 255)), (0.50, (40, 90, 200)),
                (0.62, (255, 140, 225)), (0.85, (120, 40, 160)), (1.0, (255, 220, 250))]
GOLD_STOPS = [(0.0, (255, 252, 230)), (0.4, (255, 214, 96)), (0.62, (190, 120, 30)),
              (1.0, (255, 236, 170))]

BGS = {}


def background(idx):
    if idx in BGS:
        return BGS[idx]
    if idx == 0:
        img = nebula(11, [(10, 6, 38), (26, 10, 62), (8, 4, 30)],
                     [((190, 40, 170), 0.75, 1.6), ((30, 170, 220), 0.65, 1.9),
                      ((120, 60, 230), 0.6, 1.3)])
    elif idx == 1:
        img = nebula(22, [(8, 6, 34), (30, 12, 70), (16, 6, 44)],
                     [((150, 50, 230), 0.7, 1.5), ((255, 90, 180), 0.5, 2.0)])
    elif idx == 2:
        img = nebula(33, [(4, 18, 34), (8, 34, 58), (4, 12, 30)],
                     [((30, 210, 220), 0.65, 1.7), ((90, 80, 240), 0.6, 1.4)])
    elif idx == 3:
        img = nebula(44, [(6, 6, 40), (18, 10, 66), (6, 4, 34)],
                     [((70, 60, 240), 0.7, 1.5), ((230, 60, 200), 0.55, 1.9)])
    elif idx == 4:
        img = nebula(55, [(14, 8, 44), (66, 26, 80), (120, 44, 70)],
                     [((255, 130, 90), 0.6, 1.7), ((200, 70, 160), 0.6, 1.5)])
    elif idx == 5:
        img = nebula(66, [(6, 8, 36), (16, 16, 62), (8, 6, 34)],
                     [((60, 110, 240), 0.65, 1.6), ((40, 220, 200), 0.45, 2.0)])
    elif idx == 6:
        img = nebula(77, [(10, 6, 40), (34, 14, 76), (12, 6, 40)],
                     [((230, 80, 220), 0.65, 1.6), ((60, 200, 255), 0.6, 1.8)])
    else:
        img = nebula(88, [(10, 8, 42), (30, 14, 72), (10, 6, 36)],
                     [((200, 50, 190), 0.7, 1.5), ((40, 190, 230), 0.65, 1.8),
                      ((255, 170, 80), 0.35, 2.2)])
    BGS[idx] = img.convert("RGBA")
    return BGS[idx]


SPRITES = {}


def sprite(name, maker):
    if name not in SPRITES:
        SPRITES[name] = maker()
    return SPRITES[name]


def twinkles(frame, t, seed, count=46):
    r = np.random.default_rng(seed)
    d = ImageDraw.Draw(frame, "RGBA")
    for i in range(count):
        x, y = r.random() * W, r.random() * H * 0.92
        ph = r.random() * math.tau
        a = max(0.0, math.sin(t * 2.4 + ph)) ** 3
        if a < 0.05:
            continue
        L = 6 + 16 * a
        col = (255, 250, 230, int(200 * a))
        d.line([x - L, y, x + L, y], fill=col, width=2)
        d.line([x, y - L, x, y + L], fill=col, width=2)


def particles(frame, t, seed, count=70, color=(170, 240, 255), rise=60.0):
    r = np.random.default_rng(seed)
    d = ImageDraw.Draw(frame, "RGBA")
    for i in range(count):
        x0, y0, sp, ph = r.random(), r.random(), 0.4 + r.random(), r.random() * math.tau
        x = (x0 + 0.012 * math.sin(t * sp + ph)) * W
        y = ((y0 - t * rise / H * sp * 0.14) % 1.0) * H
        rad = 1.5 + 3.0 * r.random()
        a = int(90 + 130 * (0.5 + 0.5 * math.sin(t * 2 + ph)))
        d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=color + (a,))


def ground_mist(frame, y, color=(120, 90, 220)):
    paste_glow(frame, W * 0.5, y, color, 620, 0.30)
    paste_glow(frame, W * 0.18, y + 60, color, 420, 0.22)
    paste_glow(frame, W * 0.84, y + 40, color, 460, 0.22)


def shot0(t, gt):
    """Opening: traveller before a great sigil, title card."""
    f = background(0).copy()
    sig = sprite("sig_big", lambda: sigil(980, (120, 235, 255), seed=7))
    rot = sig.rotate(gt * 4.0, resample=Image.BICUBIC, center=(490, 490))
    pulse = 0.85 + 0.15 * math.sin(gt * 1.6)
    paste_glow(f, W / 2, 760, (200, 60, 220), 560, 0.45 * pulse)
    f.alpha_composite(rot, (int(W / 2 - 490), int(760 - 490)))
    trav = sprite("trav_stand", lambda: traveller(1180, "stand"))
    bob = math.sin(gt * 1.1) * 8
    paste_glow(f, W / 2, 1560, (90, 60, 220), 520, 0.4)
    f.alpha_composite(trav, (int(W / 2 - trav.width / 2), int(560 + bob)))
    ground_mist(f, 1780)
    title = sprite("title", lambda: gradient_text("ASTRAL AGE", FONT_BOLD, 116, CHROME_STOPS, tracking=4))
    paste_text(f, title, W / 2, 1620, glow_color=(120, 60, 255))
    sub = sprite("sub", lambda: gradient_text("ONE MINUTE OF STAR MAGIC", FONT_BOLD, 37, GOLD_STOPS, tracking=6))
    paste_text(f, sub, W / 2, 1762, glow_color=(255, 160, 60))
    twinkles(f, gt, 5)
    return f


def shot1(t, gt):
    """Chrome geometry garden over a synthwave grid."""
    f = background(1).copy()
    d = ImageDraw.Draw(f, "RGBA")
    horizon = 1180
    # grid floor
    for i in range(-10, 11):
        x_bot = W / 2 + i * 190
        d.line([(W / 2 + i * 26, horizon), (x_bot, H)], fill=(255, 70, 200, 150), width=3)
    for i in range(9):
        y = horizon + (i / 8) ** 2.1 * (H - horizon)
        d.line([(0, y), (W, y)], fill=(80, 220, 255, 130), width=3)
    paste_glow(f, W / 2, horizon, (255, 90, 200), 640, 0.35)
    # chrome torus (ring) top-left
    cx, cy, R, r2 = 300, 430, 215, 78
    ring = Image.new("RGBA", (560, 560), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    for k in range(60):
        a0 = math.tau * k / 60
        shade = 0.5 + 0.5 * math.sin(a0 * 2 + gt * 0.7)
        col = lerp_color((30, 60, 160), (240, 250, 255), shade)
        if 0.35 < (k / 60) < 0.6:
            col = lerp_color(col, (255, 120, 220), 0.55)
        rd.arc([280 - R, 280 - R, 280 + R, 280 + R], start=math.degrees(a0),
               end=math.degrees(a0) + 7, fill=col + (255,), width=r2)
    rd.ellipse([280 - R - r2 // 2, 280 - R - r2 // 2, 280 + R + r2 // 2, 280 + R + r2 // 2],
               outline=(240, 252, 255, 200), width=3)
    rd.ellipse([280 - R + r2 // 2, 280 - R + r2 // 2, 280 + R - r2 // 2, 280 + R - r2 // 2],
               outline=(200, 240, 255, 160), width=3)
    f.alpha_composite(ring, (int(cx - 280), int(cy - 280 + math.sin(gt * 0.9) * 14)))
    # chrome pyramid right
    px, py, ps = 790, 760, 300
    bob = math.sin(gt * 0.8 + 2) * 16
    chrome_polygon(f, [(px, py - ps + bob), (px - ps * 0.85, py + ps * 0.55 + bob),
                       (px, py + ps * 0.30 + bob)])
    chrome_polygon(f, [(px, py - ps + bob), (px, py + ps * 0.30 + bob),
                       (px + ps * 0.85, py + ps * 0.55 + bob)],
                   stops=[(0.0, (200, 230, 255)), (0.4, (90, 140, 230)), (0.7, (200, 80, 200)),
                          (1.0, (30, 20, 80))])
    # chrome sphere
    sx, sy, sr = 855, 295, 132
    sphere = Image.new("RGBA", (sr * 2, sr * 2), (0, 0, 0, 0))
    yy, xx = np.mgrid[0:sr * 2, 0:sr * 2].astype(np.float32)
    dist = np.sqrt((xx - sr) ** 2 + (yy - sr) ** 2) / sr
    band = 0.5 + 0.5 * np.sin((yy / (sr * 2)) * math.pi * 3.2 - 0.6)
    arr = np.zeros((sr * 2, sr * 2, 4), np.uint8)
    base_col = np.array([70, 130, 230], np.float32)
    hi_col = np.array([245, 252, 255], np.float32)
    pink = np.array([255, 130, 220], np.float32)
    colr = base_col[None, None, :] * (1 - band[:, :, None]) + hi_col[None, None, :] * band[:, :, None]
    colr = colr * 0.75 + pink[None, None, :] * 0.25 * (yy[:, :, None] / (sr * 2))
    shade = np.clip(1.15 - dist, 0, 1) ** 0.7
    arr[:, :, :3] = np.clip(colr * shade[:, :, None], 0, 255).astype(np.uint8)
    arr[:, :, 3] = np.where(dist <= 1.0, 255, 0).astype(np.uint8)
    sphere = Image.fromarray(arr)
    paste_glow(f, sx, sy, (120, 200, 255), 190, 0.5)
    f.alpha_composite(sphere, (sx - sr, int(sy - sr + math.sin(gt * 1.1 + 4) * 12)))
    # traveller walking the grid path
    trav = sprite("trav_walk", lambda: traveller(640, "stand"))
    tx = W / 2 - trav.width / 2 + math.sin(t * math.pi) * 30
    f.alpha_composite(trav, (int(tx), int(1130 + abs(math.sin(gt * 2.2)) * -10)))
    particles(f, gt, 21, 50, (255, 170, 240))
    twinkles(f, gt, 6)
    return f


def shot2(t, gt):
    """Crystal field."""
    f = background(2).copy()
    paste_glow(f, W / 2, 900, (40, 200, 230), 700, 0.32)
    back = [(90, 1500, 980, 200, (90, 90, 240), -40), (990, 1520, 1060, 220, (120, 70, 250), 50),
            (250, 1460, 700, 150, (60, 180, 240), -20), (840, 1440, 640, 140, (200, 80, 230), 30)]
    for cx, by, hh, ww, col, lean in back:
        crystal(f, cx, by, hh, ww, col, lean)
    trav = sprite("trav_stand", lambda: traveller(1180, "stand"))
    small = trav.resize((int(trav.width * 0.62), int(trav.height * 0.62)), Image.LANCZOS)
    paste_glow(f, W / 2 + 150, 1080, (110, 240, 255), 300, 0.55)
    f.alpha_composite(small, (int(W / 2 - small.width / 2), int(1010 + math.sin(gt * 1.2) * 6)))
    front = [(60, 1960, 760, 240, (70, 220, 255), -60), (1030, 1980, 840, 260, (230, 90, 255), 70),
             (330, 1990, 420, 150, (120, 240, 255), -25), (770, 2000, 380, 140, (255, 140, 240), 25)]
    for cx, by, hh, ww, col, lean in front:
        crystal(f, cx, by, hh, ww, col, lean)
    ground_mist(f, 1830, (60, 200, 230))
    particles(f, gt, 31, 90, (160, 245, 255))
    twinkles(f, gt, 7)
    return f


def shot3(t, gt):
    """The spell: staff raised, triple sigil rings, beam of light."""
    f = background(3).copy()
    cx, cy = W / 2, 620
    paste_glow(f, cx, cy, (150, 80, 255), 640, 0.5)
    for size, col, speed, seed in [(1020, (255, 110, 230), -5.0, 13), (760, (120, 235, 255), 7.0, 29),
                                   (500, (255, 220, 130), -10.0, 41)]:
        sig = sprite(f"sig_{size}", lambda s=size, c=col, sd=seed: sigil(s, c, seed=sd, points=5))
        rot = sig.rotate(gt * speed, resample=Image.BICUBIC, center=(size / 2, size / 2))
        f.alpha_composite(rot, (int(cx - size / 2), int(cy - size / 2)))
    # beam
    beam_w = 26 + 10 * math.sin(gt * 6)
    beam = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(beam)
    bd.polygon([(cx - beam_w, 0), (cx + beam_w, 0), (cx + beam_w * 0.35, cy), (cx - beam_w * 0.35, cy)],
               fill=(190, 245, 255, 90))
    bd.polygon([(cx - beam_w * 0.4, 0), (cx + beam_w * 0.4, 0), (cx + 6, cy), (cx - 6, cy)],
               fill=(255, 255, 255, 170))
    f.alpha_composite(beam.filter(ImageFilter.GaussianBlur(6)))
    paste_glow(f, cx, cy, (255, 255, 255), 240, 0.8)
    trav = sprite("trav_raise", lambda: traveller(1050, "raise"))
    f.alpha_composite(trav, (int(W / 2 - trav.width / 2 - 60), int(880 + math.sin(gt * 1.3) * 7)))
    ground_mist(f, 1900, (150, 80, 255))
    particles(f, gt, 43, 110, (255, 200, 250), rise=140)
    twinkles(f, gt, 8)
    return f


def shot4(t, gt):
    """Ringed planet rise over chrome mountains; traveller on the cliff."""
    f = background(4).copy()
    # planet
    pcx, pcy, pr = W // 2, 560, 330
    paste_glow(f, pcx, pcy, (255, 150, 120), 560, 0.5)
    planet = Image.new("RGBA", (pr * 2, pr * 2), (0, 0, 0, 0))
    yy, xx = np.mgrid[0:pr * 2, 0:pr * 2].astype(np.float32)
    dist = np.sqrt((xx - pr) ** 2 + (yy - pr) ** 2) / pr
    bands = 0.5 + 0.38 * np.sin(yy / pr * 5.2 + 1.2 * np.sin(xx / pr * 2.0))
    c1 = np.array([255, 228, 196], np.float32)
    c2 = np.array([242, 140, 214], np.float32)
    c3 = np.array([110, 80, 210], np.float32)
    colr = c1[None, None, :] * (1 - bands[:, :, None]) + c2[None, None, :] * bands[:, :, None]
    colr = colr * 0.78 + c3[None, None, :] * 0.22 * (yy[:, :, None] / (pr * 2))
    light = np.clip(1.35 - np.sqrt(((xx - pr * 0.62) / pr) ** 2 + ((yy - pr * 0.55) / pr) ** 2), 0.5, 1.2)
    arr = np.zeros((pr * 2, pr * 2, 4), np.uint8)
    arr[:, :, :3] = np.clip(colr * light[:, :, None], 0, 255).astype(np.uint8)
    arr[:, :, 3] = np.where(dist <= 1.0, 255, 0).astype(np.uint8)
    planet = Image.fromarray(arr)
    # ring behind, planet, ring front
    d = ImageDraw.Draw(f, "RGBA")
    ring_box = [pcx - pr * 1.85, pcy - pr * 0.42, pcx + pr * 1.85, pcy + pr * 0.42]
    for k, (off, col, wd) in enumerate([(0, (255, 226, 200, 215), 42), (52, (255, 180, 228, 185), 26),
                                        (92, (180, 226, 255, 165), 16)]):
        box = [ring_box[0] + off, ring_box[1] + off * 0.23, ring_box[2] - off, ring_box[3] - off * 0.23]
        d.arc(box, start=180, end=360, fill=col, width=wd)
    f.alpha_composite(planet, (pcx - pr, pcy - pr))
    d = ImageDraw.Draw(f, "RGBA")
    for off, col, wd in [(0, (255, 236, 210, 245), 42), (52, (255, 190, 232, 215), 26),
                         (92, (190, 232, 255, 195), 16)]:
        box = [ring_box[0] + off, ring_box[1] + off * 0.23, ring_box[2] - off, ring_box[3] - off * 0.23]
        d.arc(box, start=0, end=180, fill=col, width=wd)
    # moons
    for mx, my, mr, col in [(150, 260, 52, (220, 235, 255)), (930, 190, 36, (255, 220, 200))]:
        paste_glow(f, mx, my, col, mr * 3, 0.5)
        d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=col + (255,))
        d.ellipse([mx - mr * 0.4, my - mr * 0.5, mx + mr * 0.75, my + mr * 0.65],
                  fill=(120, 110, 170, 120))
    # chrome mountains
    ridge1 = [(0, 1330), (180, 1120), (360, 1290), (540, 1080), (720, 1270), (900, 1130),
              (1080, 1300), (1080, 1920), (0, 1920)]
    chrome_polygon(f, ridge1, stops=[(0.0, (255, 200, 170)), (0.25, (200, 120, 200)),
                                     (0.55, (70, 50, 140)), (1.0, (16, 12, 48))])
    ridge2 = [(0, 1560), (240, 1380), (470, 1520), (700, 1360), (1080, 1540), (1080, 1920), (0, 1920)]
    d = ImageDraw.Draw(f, "RGBA")
    d.polygon(ridge2, fill=(18, 14, 52, 255))
    d.line(ridge2[:5], fill=(255, 150, 200, 220), width=4)
    # traveller silhouette on the ridge
    trav = sprite("trav_back_big", lambda: traveller(720, "back"))
    paste_glow(f, W / 2, 1280, (255, 170, 150), 420, 0.4)
    f.alpha_composite(trav, (int(W / 2 - trav.width / 2), 900))
    paste_glow(f, W / 2, 1560, (255, 130, 160), 480, 0.28)
    twinkles(f, gt, 9)
    return f


def shot5(t, gt):
    """Constellation dragon over the traveller."""
    f = background(5).copy()
    d = ImageDraw.Draw(f, "RGBA")
    # dragon spine: sweeping S-curve
    pts = []
    for i in range(41):
        u = i / 40
        x = 80 + u * 880
        y = 720 - 360 * math.sin(u * math.pi * 0.92) + 55 * math.sin(u * math.pi * 3 + gt * 0.8)
        pts.append((x, y))
    # translucent body ribbon
    for k in range(len(pts) - 1):
        u = k / (len(pts) - 1)
        width = int(12 + 124 * math.sin(min(u * 1.15, 1) * math.pi) ** 0.8 * (1 - u * 0.45))
        col = lerp_color((70, 200, 255), (200, 110, 255), u)
        d.line([pts[k], pts[k + 1]], fill=col + (96,), width=width)
    # dorsal fin spikes along the spine
    for i in range(3, 38, 2):
        x, y = pts[i]
        u = i / 40
        fin = 34 + 60 * math.sin(min(u * 1.15, 1) * math.pi)
        d.polygon([(x - 16, y - 18), (x + 20, y - 14), (x + 2, y - 18 - fin)],
                  fill=(170, 225, 255, 150))
    d.line(pts, fill=(215, 250, 255, 230), width=5)
    # wing membranes with scalloped trailing edges
    for base_i, span, lift in [(13, 265, -255), (24, 215, -205)]:
        bx, by = pts[base_i]
        flap = math.sin(gt * 1.6 + base_i) * 26
        tip = (bx - span * 0.42, by + lift + flap)
        mid = (bx + span * 0.22, by + lift * 0.58 + flap)
        root2 = (bx + span * 0.58, by - 26)
        wing = [(bx, by), tip,
                ((tip[0] + mid[0]) / 2, (tip[1] + mid[1]) / 2 + 52), mid,
                ((mid[0] + root2[0]) / 2, (mid[1] + root2[1]) / 2 + 44), root2]
        d.polygon(wing, fill=(160, 125, 255, 82))
        d.line(wing + [wing[0]], fill=(210, 235, 255, 215), width=4, joint="curve")
        for fx, fy in [tip, mid]:
            d.line([(bx, by), (fx, fy)], fill=(210, 235, 255, 150), width=3)
    # constellation nodes
    r = np.random.default_rng(123)
    for i, (x, y) in enumerate(pts):
        if i % 2 == 0:
            rad = 4 + 7 * r.random()
            paste_glow(f, x, y, (170, 235, 255), int(rad * 6), 0.8)
            d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=(255, 255, 255, 255))
    # head at the right end: horned, glowing eye, jaw
    hx, hy = pts[-1]
    head = [(hx - 44, hy - 68), (hx + 92, hy - 44), (hx + 138, hy + 8), (hx + 58, hy + 58),
            (hx - 38, hy + 50)]
    d.polygon(head, fill=(100, 180, 255, 130))
    d.line(head + [head[0]], fill=(225, 248, 255, 255), width=5, joint="curve")
    d.line([(hx + 58, hy + 58), (hx + 128, hy + 30)], fill=(225, 248, 255, 220), width=4)
    for tx_ in (0.55, 0.72, 0.89):
        x_ = hx + 58 + (128 - 58) * tx_
        y_ = hy + 58 + (30 - 58) * tx_
        d.polygon([(x_ - 7, y_), (x_ + 7, y_), (x_, y_ + 20)], fill=(255, 255, 255, 235))
    d.line([(hx - 10, hy - 58), (hx - 84, hy - 156)], fill=(255, 220, 150, 255), width=9)
    d.line([(hx + 38, hy - 54), (hx - 8, hy - 168)], fill=(255, 220, 150, 255), width=9)
    paste_glow(f, hx + 62, hy - 8, (255, 210, 110), 84, 0.95)
    d.ellipse([hx + 50, hy - 20, hx + 74, hy + 4], fill=(255, 240, 200, 255))
    # whiskers + nostril spark
    for sgn in (-1, 1):
        wpts = [(hx + 120, hy + 18 + sgn * 8),
                (hx + 190, hy + 6 + sgn * 34 + math.sin(gt * 2 + sgn) * 8),
                (hx + 238, hy + 34 + sgn * 62)]
        d.line(wpts, fill=(255, 226, 170, 220), width=4)
    paste_glow(f, hx + 126, hy + 2, (255, 190, 120), 44, 0.9)
    # two clawed legs under the body
    for leg_i in (16, 27):
        lx, ly = pts[leg_i]
        knee = (lx + 26, ly + 96)
        foot = (lx + 66, ly + 150)
        d.line([(lx, ly + 30), knee, foot], fill=(190, 235, 255, 230), width=13)
        for c in range(3):
            d.line([foot, (foot[0] + 30, foot[1] + 12 + c * 13)], fill=(255, 240, 210, 255), width=5)
    # tail star
    tx, ty = pts[0]
    paste_glow(f, tx, ty, (200, 140, 255), 110, 0.9)
    # ground + traveller looking up
    d.polygon([(0, 1700), (300, 1600), (620, 1680), (1080, 1590), (1080, 1920), (0, 1920)],
              fill=(14, 12, 44, 255))
    d.line([(0, 1700), (300, 1600), (620, 1680), (1080, 1590)], fill=(110, 220, 255, 200), width=4)
    trav = sprite("trav_back", lambda: traveller(560, "back"))
    big = trav.resize((int(trav.width * 1.25), int(trav.height * 1.25)), Image.LANCZOS)
    f.alpha_composite(big, (int(W / 2 - big.width / 2), 1180))
    crystal(f, 130, 1900, 380, 130, (80, 220, 255), -30)
    crystal(f, 960, 1920, 460, 150, (220, 110, 255), 35)
    particles(f, gt, 53, 70, (180, 240, 255))
    twinkles(f, gt, 10)
    return f


def shot6(t, gt):
    """The star gate: portal vortex, traveller walking in (back view)."""
    f = background(6).copy()
    cx, cy = W // 2, 780
    paste_glow(f, cx, cy, (230, 90, 230), 700, 0.5)
    paste_glow(f, cx, cy, (120, 220, 255), 460, 0.55)
    d = ImageDraw.Draw(f, "RGBA")
    # swirling vortex arcs
    for ring_i in range(9):
        rr = 90 + ring_i * 52
        col = lerp_color((255, 255, 255), (200, 80, 255), ring_i / 8)
        start = math.degrees(gt * (1.6 - ring_i * 0.12) + ring_i * 0.9)
        d.arc([cx - rr, cy - rr * 1.18, cx + rr, cy + rr * 1.18], start=start, end=start + 250,
              fill=col + (215,), width=max(5, 26 - ring_i * 2))
    paste_glow(f, cx, cy, (255, 255, 255), 300, 0.9)
    # chrome gate ring with rune studs
    gr = 560
    for k in range(72):
        a0 = math.tau * k / 72
        shade = 0.5 + 0.5 * math.sin(a0 * 2 + gt * 0.6)
        col = lerp_color((40, 70, 170), (245, 252, 255), shade)
        if 0.3 < k / 72 < 0.55:
            col = lerp_color(col, (255, 130, 225), 0.5)
        d.arc([cx - gr, cy - gr * 1.18, cx + gr, cy + gr * 1.18],
              start=math.degrees(a0), end=math.degrees(a0) + 6, fill=col + (255,), width=44)
    for i in range(12):
        a = math.tau * i / 12 + gt * 0.15
        x, y = cx + gr * math.cos(a), cy + gr * 1.18 * math.sin(a)
        paste_glow(f, x, y, (255, 220, 140), 56, 0.9)
        d.ellipse([x - 13, y - 13, x + 13, y + 13], fill=(255, 236, 180, 255),
                  outline=(255, 255, 255, 255), width=3)
    # light path + traveller from behind
    d.polygon([(cx - 70, cy + 420), (cx + 70, cy + 420), (cx + 330, H), (cx - 330, H)],
              fill=(190, 230, 255, 70))
    trav = sprite("trav_back", lambda: traveller(560, "back"))
    big = trav.resize((int(trav.width * 1.5), int(trav.height * 1.5)), Image.LANCZOS)
    walk = math.sin(gt * 2.0) * 7
    f.alpha_composite(big, (int(cx - big.width / 2), int(1120 + walk)))
    ground_mist(f, 1900, (220, 110, 255))
    particles(f, gt, 61, 90, (255, 210, 250), rise=110)
    twinkles(f, gt, 12)
    return f


def shot7(t, gt):
    """Finale bookend: traveller returns, halo sigil, episode title."""
    f = background(7).copy()
    sig = sprite("sig_halo", lambda: sigil(860, (255, 214, 130), seed=19, points=8))
    rot = sig.rotate(-gt * 3.2, resample=Image.BICUBIC, center=(430, 430))
    paste_glow(f, W / 2, 640, (255, 170, 90), 540, 0.42)
    f.alpha_composite(rot, (int(W / 2 - 430), int(640 - 430)))
    trav = sprite("trav_stand", lambda: traveller(1180, "stand"))
    f.alpha_composite(trav, (int(W / 2 - trav.width / 2), int(520 + math.sin(gt * 1.1) * 8)))
    crystal(f, 90, 1980, 520, 170, (90, 225, 255), -40)
    crystal(f, 1000, 1980, 560, 180, (240, 110, 255), 45)
    ground_mist(f, 1820, (255, 170, 120))
    title = sprite("title", lambda: gradient_text("ASTRAL AGE", FONT_BOLD, 116, CHROME_STOPS, tracking=4))
    paste_text(f, title, W / 2, 1560, glow_color=(255, 150, 80))
    sub = sprite("sub2", lambda: gradient_text("EPISODE ONE · THE STAR GATE", FONT_BOLD, 40, GOLD_STOPS, tracking=6))
    paste_text(f, sub, W / 2, 1712, glow_color=(255, 160, 60))
    particles(f, gt, 71, 80, (255, 225, 180))
    twinkles(f, gt, 14)
    return f


SHOTS = [shot0, shot1, shot2, shot3, shot4, shot5, shot6, shot7]


def render_frame(gt):
    idx = min(int(gt // SHOT), 7)
    t = (gt - idx * SHOT) / SHOT
    frame = SHOTS[idx](t, gt)
    # gentle push-in per shot
    zoom = 1.0 + 0.055 * t
    cw, ch = int(W / zoom), int(H / zoom)
    x0, y0 = (W - cw) // 2, (H - ch) // 2
    frame = frame.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.LANCZOS)
    # crossfade at shot boundaries
    into = gt - idx * SHOT
    if idx > 0 and into < 0.45:
        prev = SHOTS[idx - 1](1.0, gt)
        prev = prev.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.LANCZOS)
        frame = Image.blend(prev, frame, into / 0.45)
    # fade from / to black at the very ends (stills are mid-shot, unaffected)
    fade = min(1.0, gt / 0.6, (DUR - gt) / 0.8)
    if fade < 1.0:
        frame = Image.blend(Image.new("RGBA", (W, H), (0, 0, 0, 255)), frame, max(fade, 0.0))
    return frame.convert("RGB")


# ----------------------------------------------------------------- audio --
def synth_audio(path):
    """Original synth-pad score: slow chords, bass root, soft arpeggio."""
    sr = 44100
    n = int(DUR * sr)
    tt = np.arange(n) / sr
    left = np.zeros(n)
    right = np.zeros(n)

    def freq(midi):
        return 440.0 * 2 ** ((midi - 69) / 12)

    # one chord per shot (MIDI): Am9 Fmaj7 Cmaj9 G6 Am9 Fmaj7 Dm9 E7sus
    chords = [[57, 64, 71, 76], [53, 60, 64, 69], [48, 55, 64, 71], [55, 62, 66, 69],
              [57, 64, 71, 76], [53, 60, 64, 69], [50, 57, 65, 72], [52, 59, 64, 69]]
    roots = [45, 41, 36, 43, 45, 41, 38, 40]
    for i, chord in enumerate(chords):
        start = int(i * SHOT * sr)
        seg_n = int((SHOT + 2.5) * sr)
        seg_t = np.arange(seg_n) / sr
        env = np.minimum(1.0, seg_t / 2.2) * np.exp(-np.maximum(0, seg_t - SHOT) / 1.1)
        for j, m in enumerate(chord):
            f0 = freq(m)
            for detune, pan in [(-4, 0.35), (0, 0.5), (4, 0.65)]:
                f = f0 * 2 ** (detune / 1200)
                lfo = 1.0 + 0.25 * np.sin(2 * math.pi * 0.07 * seg_t + j)
                wave_ = (np.sin(2 * math.pi * f * seg_t)
                         + 0.45 * np.sin(2 * math.pi * f * 2 * seg_t + 0.7)
                         + 0.18 * np.sin(2 * math.pi * f * 3 * seg_t + 1.9)) * lfo
                amp = 0.055 * env
                end = min(n, start + seg_n)
                left[start:end] += wave_[:end - start] * amp[:end - start] * (1 - pan)
                right[start:end] += wave_[:end - start] * amp[:end - start] * pan
        # bass root
        fb = freq(roots[i])
        bass = np.sin(2 * math.pi * fb * seg_t) * 0.16 * env
        end = min(n, start + seg_n)
        left[start:end] += bass[:end - start]
        right[start:end] += bass[:end - start]
    # gentle arpeggio plucks (A minor pentatonic colours)
    scale = [69, 72, 76, 79, 81, 84, 88]
    r = np.random.default_rng(2026)
    note_t = 1.0
    idx = 2
    while note_t < DUR - 2:
        idx = int(np.clip(idx + r.integers(-2, 3), 0, len(scale) - 1))
        f = freq(scale[idx])
        start = int(note_t * sr)
        seg_n = int(2.4 * sr)
        seg_t = np.arange(seg_n) / sr
        pluck = (np.sin(2 * math.pi * f * seg_t) + 0.35 * np.sin(2 * math.pi * f * 2 * seg_t)) \
            * np.exp(-seg_t * 2.6) * 0.10
        pan = 0.3 + 0.4 * r.random()
        for delay, gain in [(0, 1.0), (int(0.375 * sr), 0.4), (int(0.75 * sr), 0.18)]:
            s0 = start + delay
            end = min(n, s0 + seg_n)
            if end > s0:
                left[s0:end] += pluck[:end - s0] * gain * (1 - pan)
                right[s0:end] += pluck[:end - s0] * gain * pan
        note_t += 0.75 if r.random() < 0.7 else 1.5
    # master: soft clip, fades, normalize
    master = np.minimum(1.0, tt / 1.5) * np.minimum(1.0, (DUR - tt) / 2.5)
    left = np.tanh(left * 1.4) * master
    right = np.tanh(right * 1.4) * master
    peak = max(np.abs(left).max(), np.abs(right).max(), 1e-6)
    scale_f = 0.89 / peak
    pcm = np.stack([left * scale_f, right * scale_f], axis=1)
    pcm16 = (np.clip(pcm, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())


def main():
    wav_path = os.path.join(HERE, "_score.wav")
    out_path = os.path.join(HERE, "video.mp4")
    print("synthesizing score...")
    synth_audio(wav_path)
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", wav_path,
           "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out_path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    total = int(DUR * FPS)
    for i in range(total):
        frame = render_frame(i / FPS)
        proc.stdin.write(frame.tobytes())
        if i % 96 == 0:
            print(f"frame {i}/{total}")
    proc.stdin.close()
    proc.wait()
    os.remove(wav_path)
    print(out_path)


if __name__ == "__main__":
    main()
