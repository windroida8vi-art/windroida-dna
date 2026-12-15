"""Glassmorphism renderer for windroida dns (pure Pillow, no Tk needed).

Builds a colourful blurred backdrop and frosted-glass panels, buttons and the
animated toggle switch as images that the Tk canvas simply displays.
"""
from PIL import Image, ImageDraw, ImageFilter, ImageChops

W, H = 440, 740
SS = 3                      # supersampling for smooth edges

BG_TOP, BG_BOT = (5, 10, 30), (10, 30, 82)
SKY, BLUE, INDIGO = (56, 189, 248), (37, 99, 235), (79, 70, 229)
CYAN, GREEN = (34, 211, 238), (52, 211, 153)
VIOLET, PINK = BLUE, (244, 114, 182)          # kept names used elsewhere
DON0, DON1 = (251, 113, 133), (251, 146, 60)  # donate button: warm gradient so it stands out on blue


def _gradient(size, c0, c1):
    g = Image.linear_gradient('L').resize(size)
    return Image.composite(Image.new('RGB', size, c1), Image.new('RGB', size, c0), g)


def _orb(layer, cx, cy, r, color, alpha):
    ImageDraw.Draw(layer).ellipse((cx - r, cy - r, cx + r, cy + r), fill=color + (alpha,))


_base_cache = {}


def backdrop(on=False):
    """Dark gradient + big blurred colour orbs. `on` adds a green glow behind the switch."""
    if on in _base_cache:
        return _base_cache[on].copy()
    img = _gradient((W, H), BG_TOP, BG_BOT).convert('RGBA')
    orbs = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    _orb(orbs, 40, 70, 170, SKY, 200)
    _orb(orbs, 430, 300, 150, BLUE, 190)
    _orb(orbs, 390, 640, 190, INDIGO, 170)
    _orb(orbs, 30, 560, 120, BLUE, 140)
    if on:
        _orb(orbs, 220, 330, 130, CYAN, 140)
    orbs = orbs.filter(ImageFilter.GaussianBlur(60))
    img.alpha_composite(orbs)
    _base_cache[on] = img
    return img.copy()


def _rr_mask(size, r):
    w, h = size
    m = Image.new('L', (w * SS, h * SS), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), r * SS, fill=255)
    return m.resize(size, Image.LANCZOS)


def _border(size, r, strength=1.0):
    """1.5 px light border, brighter at the top-left like light catching glass."""
    w, h = size
    m = Image.new('L', (w * SS, h * SS), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), r * SS, outline=255, width=int(1.6 * SS))
    m = m.resize(size, Image.LANCZOS)
    g = Image.linear_gradient('L').resize(size).rotate(45, expand=False)
    hi = ImageChops.multiply(m, Image.new('L', size, int(255 * strength)))
    lo = hi.point(lambda v: int(v * 0.30))
    return Image.composite(hi, lo, ImageChops.invert(g))


def glass(img, box, r=26, tint=(255, 255, 255), amount=0.10, blur=14, border=1.0):
    """Frost a rectangle of `img` (in place): blur what is behind, add a faint tint + sheen + rim."""
    x0, y0, x1, y1 = [int(v) for v in box]
    size = (x1 - x0, y1 - y0)
    region = img.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(blur))
    sheen = Image.linear_gradient('L').resize(size).transpose(Image.FLIP_TOP_BOTTOM)
    sheen = sheen.point(lambda v: int(v * 0.16))
    white = Image.new('RGBA', size, tint + (0,))
    white.putalpha(Image.eval(sheen, lambda v: v).point(lambda v: min(255, v + int(255 * amount))))
    region = region.convert('RGBA')
    region.alpha_composite(white)
    rim = Image.new('RGBA', size, (255, 255, 255, 0))
    rim.putalpha(_border(size, r, border))
    region.alpha_composite(rim)
    img.paste(region, (x0, y0), _rr_mask(size, r))


def pill(size, kind='glass', hover=False, tint=SKY, tint2=BLUE):
    """Button image: 'glass' (frosted) or 'accent' (gradient glass)."""
    w, h = size
    r = h // 2
    base = Image.new('RGBA', size, (0, 0, 0, 0))
    mask = _rr_mask(size, r)
    if kind == 'accent':
        g = _gradient(size, tint, tint2).convert('RGBA')
        sh = Image.linear_gradient('L').resize(size).transpose(Image.FLIP_TOP_BOTTOM).point(lambda v: int(v * 0.45))
        hl = Image.new('RGBA', size, (255, 255, 255, 0))
        hl.putalpha(sh)
        g.alpha_composite(hl)
        if hover:
            g = Image.blend(g, Image.new('RGBA', size, (255, 255, 255, 255)), 0.14)
        base.paste(g, (0, 0), mask)
    else:
        a = 46 if hover else 26
        fill = Image.new('RGBA', size, (255, 255, 255, a))
        base.paste(fill, (0, 0), mask)
    rim = Image.new('RGBA', size, (255, 255, 255, 0))
    rim.putalpha(_border(size, r, 1.0 if kind == 'glass' else 0.8))
    base.alpha_composite(rim)
    return base


def hover_overlay(size, r):
    o = Image.new('RGBA', size, (255, 255, 255, 30))
    out = Image.new('RGBA', size, (0, 0, 0, 0))
    out.paste(o, (0, 0), _rr_mask(size, r))
    return out


def chip(d=52, tint=None, glyph=None, hover=False):
    """Round glass chip with an optional white glyph image centred inside."""
    size = (d, d)
    base = pill(size, 'glass', hover)
    if tint:
        t = Image.new('RGBA', size, tint + (70 if hover else 52,))
        base.paste(t, (0, 0), _rr_mask(size, d // 2))
        rim = Image.new('RGBA', size, (255, 255, 255, 0))
        rim.putalpha(_border(size, d // 2))
        base.alpha_composite(rim)
    if glyph is not None:
        gs = int(d * 0.50)
        g = glyph.resize((gs, gs), Image.LANCZOS)
        base.alpha_composite(g, ((d - gs) // 2, (d - gs) // 2))
    return base


def glow(size, color, radius=22, alpha=170):
    w, h = size
    pad = radius * 2
    g = Image.new('RGBA', (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(g).rounded_rectangle((pad, pad, pad + w, pad + h), h // 2, fill=color + (alpha,))
    return g.filter(ImageFilter.GaussianBlur(radius))


SW_W, SW_H = 150, 76


def switch_frame(t):
    """Toggle switch, t=0 (off) .. 1 (on). Returned with a soft glow around it."""
    pad = 36
    out = Image.new('RGBA', (SW_W + pad * 2, SW_H + pad * 2), (0, 0, 0, 0))
    if t > 0.01:
        gl = glow((SW_W, SW_H), GREEN, 20, int(190 * t))
        out.alpha_composite(gl, ((out.width - gl.width) // 2, (out.height - gl.height) // 2))
    track = Image.new('RGBA', (SW_W, SW_H), (0, 0, 0, 0))
    mask = _rr_mask((SW_W, SW_H), SW_H // 2)
    off = Image.new('RGBA', (SW_W, SW_H), (255, 255, 255, 34))
    on = _gradient((SW_W, SW_H), GREEN, CYAN).convert('RGBA')
    fill = Image.blend(off, on, t)
    track.paste(fill, (0, 0), mask)
    rim = Image.new('RGBA', (SW_W, SW_H), (255, 255, 255, 0))
    rim.putalpha(_border((SW_W, SW_H), SW_H // 2))
    track.alpha_composite(rim)
    # knob
    kd = SW_H - 14
    kx = 7 + int((SW_W - kd - 14) * t)
    shadow = Image.new('RGBA', (kd + 40, kd + 40), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse((20, 24, 20 + kd, 24 + kd), fill=(0, 0, 0, 90))
    shadow = shadow.filter(ImageFilter.GaussianBlur(6))
    track.alpha_composite(shadow, (kx - 20, 7 - 20))
    km = Image.new('L', (kd * SS, kd * SS), 0)
    ImageDraw.Draw(km).ellipse((0, 0, kd * SS - 1, kd * SS - 1), fill=255)
    km = km.resize((kd, kd), Image.LANCZOS)
    kn = _gradient((kd, kd), (255, 255, 255), (200, 214, 255)).convert('RGBA')
    track.paste(kn, (kx, 7), km)
    out.alpha_composite(track, (pad, pad))
    return out


def donate_frame(t, size=(340, 56)):
    """Donate button with a breathing warm glow (t = 0..1)."""
    w, h = size
    pad = 30
    out = Image.new('RGBA', (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    gl = glow(size, DON1, 14, int(70 + 120 * t))
    out.alpha_composite(gl, ((out.width - gl.width) // 2, (out.height - gl.height) // 2))
    out.alpha_composite(pill(size, 'accent', False, DON0, DON1), (pad, pad))
    return out


_spin_cache = {}


def spinner_frame(i, n=36, d=96):
    """Rotating gradient arc with a soft glow, frame i of n."""
    import math
    key = (i % n, d)
    if key in _spin_cache:
        return _spin_cache[key]
    S = 4
    big = d * S
    arc = Image.new('RGBA', (big, big), (0, 0, 0, 0))
    ring = Image.new('L', (big, big), 0)
    pad = 12 * S
    wdt = 9 * S
    ang0 = 360.0 * (i % n) / n
    seg = 36
    for k in range(seg):
        a0 = ang0 + k * (270.0 / seg)
        alpha = int(70 + 185 * (k + 1) / seg)
        part = Image.new('L', (big, big), 0)
        ImageDraw.Draw(part).arc((pad, pad, big - pad, big - pad), a0, a0 + 270.0 / seg + 2, fill=alpha, width=wdt)
        ring = ImageChops.lighter(ring, part)
    grad = _gradient((big, big), SKY, (167, 139, 250)).convert('RGBA')
    arc.paste(grad, (0, 0), ring)
    ha = math.radians(ang0 + 270.0)
    r = big / 2 - pad - wdt / 2 + 1
    cx, cy = big / 2 + math.cos(ha) * r, big / 2 + math.sin(ha) * r
    ImageDraw.Draw(arc).ellipse((cx - wdt / 2, cy - wdt / 2, cx + wdt / 2, cy + wdt / 2), fill=(224, 242, 254, 255))
    arc = arc.resize((d, d), Image.LANCZOS)
    out = Image.new('RGBA', (d, d), (0, 0, 0, 0))
    out.alpha_composite(arc.filter(ImageFilter.GaussianBlur(7)))
    out.alpha_composite(arc)
    _spin_cache[key] = out
    return out


# ------------------------------------------------------------------ page layouts
TRAY = (30, 206, 410, 262)
SW_CARD = (30, 276, 410, 436)
SOC_CARD = (30, 636, 410, 716)


def home_bg(on, mode):
    img = backdrop(on)
    glass(img, TRAY, 28)                                   # mode selector tray
    x0 = 36 if mode == 'tunnel' else 223
    img.alpha_composite(pill((181, 40), 'accent'), (x0, 214))   # active half
    glass(img, SW_CARD, 32, amount=0.09)                   # switch card
    glass(img, SOC_CARD, 28)                               # social card
    return img


def settings_bg():
    img = backdrop(False)
    for box in ((30, 112, 410, 222), (30, 238, 410, 466), (30, 482, 410, 592), (30, 608, 410, 724)):
        glass(img, box, 28)
    return img


def greeting_bg():
    img = backdrop(False)
    glass(img, (26, 400, 414, 560), 32, amount=0.11)
    return img
