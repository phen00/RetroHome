"""Drawing helpers: theme, fonts, cached text, images and shapes.

Resolution independence: every screen lays out in logical pixels (800 tall, see App._layout), but
all drawing goes through `Layer` objects that hold a real surface at K times that size (K = the
display's pixel density). Text, shapes and images are rasterised at the real resolution, so the UI
is sharp on a 1440p/4K monitor and identical on a Steam Deck (K=1).

pygame draws hard-edged shapes. `rrect`, `disc` and `sprite` draw them larger, scale them down for
smooth edges, and keep the result, so a panel costs one blit per frame.
"""
import colorsys
import hashlib
import math
from collections import OrderedDict
from pathlib import Path

import pygame

from .. import net
from ..paths import cache_dir, resource
from ..progression import AWARD_INFO

W, H = 1280, 800
K = 1.0          # real pixels per logical pixel (set by the app from the window size)

# ---- theme -------------------------------------------------------------
# The interface itself has no colour: white on near-black. Whatever colour there is comes from the games.
BG = (11, 11, 13)
TEXT = (245, 245, 246)
TEXT_DIM = (182, 184, 190)
TEXT_FAINT = (134, 137, 145)
INK = (14, 14, 15)            # text on a light button
LINE = (255, 255, 255, 26)
TILE = (255, 255, 255, 24)    # cards: light glass over the game art
PANEL = (255, 255, 255, 13)   # rows and boxes on a plain background
PANEL_HI = (255, 255, 255, 30)
SHEET = (22, 22, 25)          # dialogs and the quick menu
GOLD = (240, 190, 60)
GREEN = (96, 200, 100)
RED = (240, 96, 88)

# Settings > Highlight colour. "" takes the colour of the game being looked at.
ACCENTS = {"white": ("White", (245, 245, 246)), "green": ("Green", (74, 194, 96)),
           "blue": ("Blue", (64, 150, 240)), "purple": ("Purple", (164, 108, 236)),
           "red": ("Red", (236, 84, 84)), "orange": ("Orange", (240, 142, 48)), "teal": ("Teal", (36, 184, 176)),
           "": ("Match the game", None)}
DEFAULT_ROOM = (60, 64, 72)

room = DEFAULT_ROOM           # colour of the game on screen, eased by App: a hint of it is in the background
accent = ACCENTS["white"][1]  # focus, progress, switches


def set_room(color, fixed_accent):
    """Tint the background, and the highlight too unless it has a colour of its own."""
    global room, accent
    room = tuple(round(c) for c in color)
    if fixed_accent:
        accent = fixed_accent
    else:
        h, s, _ = colorsys.rgb_to_hsv(*(c / 255 for c in room))
        accent = tuple(round(c * 255) for c in colorsys.hsv_to_rgb(h, min(0.6, s), 0.95))


def vivid(surf):
    """A picture's strongest colour (an average would be mud)."""
    tiny = _smooth(_real(surf).convert_alpha(), (8, 8))
    best, score = DEFAULT_ROOM, 0.12
    for x in range(8):
        for y in range(8):
            c = tiny.get_at((x, y))
            _, sat, val = colorsys.rgb_to_hsv(c.r / 255, c.g / 255, c.b / 255)
            if sat * val > score:
                best, score = (c.r, c.g, c.b), sat * val
    top = max(best)
    return tuple(c * 190 / top for c in best)


SMOOTH = 4                    # shapes are drawn this many times larger, then scaled down
MB = 1 << 20


class SurfaceCache:
    """Remembers rendered surfaces, dropping the least recently used beyond a memory budget."""

    def __init__(self, budget):
        self.budget = budget
        self.used = 0
        self._items = OrderedDict()     # key -> (surface, bytes)

    def get(self, key):
        hit = self._items.get(key)
        if hit is None:
            return None
        self._items.move_to_end(key)
        return hit[0]

    def put(self, key, surf):
        self.discard(key)
        w, h = _real(surf).get_size()
        size = w * h * 4
        self._items[key] = (surf, size)
        self.used += size
        while self.used > self.budget and len(self._items) > 1:
            _, (_, freed) = self._items.popitem(last=False)
            self.used -= freed
        return surf

    def discard(self, key):
        old = self._items.pop(key, None)
        if old:
            self.used -= old[1]

    def clear(self):
        self._items.clear()
        self.used = 0

    def __len__(self):
        return len(self._items)


# ---- scaled surfaces ---------------------------------------------------
def _sp(p, k):
    return round(p[0] * k), round(p[1] * k)


def _srect(r, k):
    r = pygame.Rect(r)
    x0, y0 = round(r.x * k), round(r.y * k)
    x1, y1 = round((r.x + r.w) * k), round((r.y + r.h) * k)
    return pygame.Rect(x0, y0, max(0, x1 - x0), max(0, y1 - y0))


class Layer:
    """A surface addressed in logical pixels but stored at real resolution."""
    __slots__ = ("k", "real")

    def __init__(self, real, k=None):
        self.real = real
        self.k = K if k is None else k

    # size in logical pixels
    def get_size(self):
        w, h = self.real.get_size()
        return round(w / self.k), round(h / self.k)

    def get_width(self):
        return self.get_size()[0]

    def get_height(self):
        return self.get_size()[1]

    def get_rect(self, **kw):
        r = pygame.Rect((0, 0), self.get_size())
        for key, v in kw.items():
            setattr(r, key, v)
        return r

    def blit(self, src, dest, area=None, special_flags=0):
        surf = src
        if isinstance(src, Layer):
            surf = src.real
            if abs(src.k - self.k) > 1e-6:   # stale layer from an old scale: resize it
                surf = pygame.transform.smoothscale(surf, _sp(src.get_size(), self.k))
        elif self.k != 1:                    # raw surface: treat as logical size
            w, h = src.get_size()
            surf = pygame.transform.smoothscale(src, (max(1, int(w * self.k)), max(1, int(h * self.k))))
        return self.real.blit(surf, _sp(dest, self.k), special_flags=special_flags)

    def fill(self, color, rect=None):
        self.real.fill(color, _srect(rect, self.k) if rect is not None else None)

    def set_clip(self, rect):
        self.real.set_clip(None if rect is None else _srect(rect, self.k))

    def set_alpha(self, a):
        self.real.set_alpha(a)

    def copy(self):
        return Layer(self.real.copy(), self.k)


def layer(size, alpha=True):
    w, h = size
    real = pygame.Surface((max(1, math.ceil(w * K)), max(1, math.ceil(h * K))), pygame.SRCALPHA if alpha else 0)
    return Layer(real, K)


def _real(surf):
    return surf.real if isinstance(surf, Layer) else surf


def _target(dst):
    return (dst.real, dst.k) if isinstance(dst, Layer) else (dst, 1.0)


def _w(width, k):
    return max(1, round(width * k)) if width else 0


class _Draw:
    """pygame.draw with logical coordinates (works on Layers and plain surfaces). Hard edges: use
    rrect / disc / sprite for anything with curves or slopes that goes straight on screen."""

    @staticmethod
    def rect(dst, color, rect, width=0, border_radius=0):
        t, k = _target(dst)
        return pygame.draw.rect(t, color, _srect(rect, k), _w(width, k), border_radius=round(border_radius * k))

    @staticmethod
    def circle(dst, color, center, radius, width=0):
        t, k = _target(dst)
        return pygame.draw.circle(t, color, _sp(center, k), max(1, round(radius * k)), _w(width, k))

    @staticmethod
    def polygon(dst, color, points, width=0):
        t, k = _target(dst)
        return pygame.draw.polygon(t, color, [(p[0] * k, p[1] * k) for p in points], _w(width, k))

    @staticmethod
    def line(dst, color, a, b, width=1):
        t, k = _target(dst)
        return pygame.draw.line(t, color, _sp(a, k), _sp(b, k), _w(width, k))

    @staticmethod
    def ellipse(dst, color, rect, width=0):
        t, k = _target(dst)
        return pygame.draw.ellipse(t, color, _srect(rect, k), _w(width, k))


draw = _Draw()


# ---- fonts -------------------------------------------------------------
# Inter ships with RetroHome (assets/fonts), so text looks the same everywhere and symbols such as
# arrows and ticks are always there: SteamOS's own font showed them as empty boxes.
_fonts = {}
_text_cache = OrderedDict()


# Open Sans ships with RetroHome (assets/fonts), so text looks the same everywhere. Big words are set in its
# light weight, small ones in the regular, and the few that matter most in the semibold. Inter fills in for
# the symbols Open Sans doesn't have.
_SYMBOLS = frozenset("→✓✗✕○△□↑")
LIGHT_FROM = 22


def font(size, bold=False, family="OpenSans"):
    """Real-resolution font for a logical size."""
    f = _fonts.get((size, bold, family))
    if f is None:
        px = max(6, round(size * K))
        weight = "SemiBold" if bold else "Light" if size >= LIGHT_FROM and family == "OpenSans" else "Regular"
        name = "Phosphor-Fill" if family == "icons" else f"{family}-{weight}"
        try:
            f = pygame.font.Font(str(resource("assets", "fonts", f"{name}.ttf")), px)
        except (OSError, pygame.error):          # font files missing: pygame's own font still works
            f = pygame.font.Font(None, int(px * 1.3))
            f.set_bold(bold)
        _fonts[size, bold, family] = f
    return f


def _font_for(s, size, bold):
    return font(size, bold, "OpenSans" if _SYMBOLS.isdisjoint(s) else "Inter")


def icon(dst, glyph, center, size, color):
    """One of icons.py's icons; size is how big it looks, not its em square."""
    key = ("icon", glyph, size, color)
    surf = _text_cache.get(key)
    if surf is None:
        surf = Layer(font(round(size * 1.24), family="icons").render(glyph, True, color), K)
        _text_cache[key] = surf
    dst.blit(surf, surf.get_rect(center=center))


def measure(s, size=20, bold=False):
    """(width, height) of text in logical pixels."""
    w, h = _font_for(s, size, bold).size(s)
    return math.ceil(w / K), math.ceil(h / K)


def _ellipsize(s, size, bold, max_w):
    """The longest start of s that fits in max_w with an ellipsis after it."""
    lo, hi = 0, len(s)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if measure(s[:mid].rstrip() + "…", size, bold)[0] <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return s[:lo].rstrip() + "…"


def text(s, size=20, color=TEXT, bold=False, max_w=None):
    """Rendered text Layer (cached). Truncates with an ellipsis to max_w (logical px)."""
    key = (s, size, color, bold, max_w)
    surf = _text_cache.get(key)
    if surf is not None:
        _text_cache.move_to_end(key)
        return surf
    shown = _ellipsize(s, size, bold, max_w) if max_w and measure(s, size, bold)[0] > max_w else s
    surf = Layer(_font_for(shown, size, bold).render(shown, True, color), K)
    _text_cache[key] = surf
    if len(_text_cache) > 2000:
        _text_cache.popitem(last=False)
    return surf


def blit_text(dst, s, pos, size=20, color=TEXT, bold=False, max_w=None, anchor="topleft"):
    surf = text(s, size, color, bold, max_w)
    r = surf.get_rect(**{anchor: pos})
    dst.blit(surf, r)
    return r


def wrap(s, size, max_w, bold=False, max_lines=3):
    """Split text into at most max_lines lines of max_w; the last one gets an ellipsis if cut short."""
    lines, cur = [], ""
    for word in s.split():
        longer = f"{cur} {word}".strip()
        if cur and measure(longer, size, bold)[0] > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = longer
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = _ellipsize(lines[-1] + " ", size, bold, max_w)
    return lines


def set_view(k, w=None, h=None):
    """Set real-pixel density and logical canvas size; drops everything rendered for the old one."""
    global K, W, H
    w = W if w is None else int(w)
    h = H if h is None else int(h)
    if abs(k - K) < 1e-6 and (w, h) == (W, H):
        return False
    K, W, H = k, w, h
    _fonts.clear()
    _text_cache.clear()
    _shapes.clear()
    return True


# ---- shapes ------------------------------------------------------------
_shapes = SurfaceCache(48 * MB)


def _corner(r, color, width):
    """A smooth full circle of radius r (real px); its quarters become a box's corners."""
    big = r * SMOOTH
    s = pygame.Surface((big * 2, big * 2), pygame.SRCALPHA)
    s.fill((*color[:3], 0))         # same colour, transparent: no dark fringe when scaled down
    pygame.draw.circle(s, color, (big, big), big)
    if width and width < r:
        pygame.draw.circle(s, (*color[:3], 0), (big, big), big - width * SMOOTH)
    return pygame.transform.smoothscale(s, (r * 2, r * 2))


def _round_box(w, h, radius, color, width=0):
    """A smooth rounded box as a real-pixel surface (cached)."""
    color = (*color[:3], color[3] if len(color) == 4 else 255)
    r = max(0, min(radius, w // 2, h // 2))
    key = ("box", w, h, r, color, width)
    s = _shapes.get(key)
    if s is not None:
        return s
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(s, color, s.get_rect(), width)
    if r:
        c = _corner(r, color, width)
        for x, y, qx, qy in ((0, 0, 0, 0), (w - r, 0, r, 0), (0, h - r, 0, r), (w - r, h - r, r, r)):
            s.fill((0, 0, 0, 0), (x, y, r, r))
            s.blit(c, (x, y), (qx, qy, r, r), special_flags=pygame.BLEND_RGBA_ADD)
    return _shapes.put(key, s)


def rrect(dst, color, rect, radius=12, width=0):
    """A smooth rounded rectangle; with width, just its outline."""
    t, k = _target(dst)
    r = _srect(rect, k)
    if r.w > 0 and r.h > 0:
        t.blit(_round_box(r.w, r.h, round(radius * k), color, _w(width, k)), r)


def disc(dst, color, center, radius, width=0):
    """A smooth circle; with width, a ring."""
    d = radius * 2
    t, k = _target(dst)
    side = max(2, round(d * k))
    x, y = (center[0] - radius) * k, (center[1] - radius) * k
    t.blit(_round_box(side, side, side // 2, color, _w(width, k)), (round(x), round(y)))


def sprite(dst, key, center, size, paint):
    """Any small drawing with smooth edges: paint(layer, size) draws it once, larger; it's cached under
    `key`. Colours in it must be opaque."""
    k = _target(dst)[1]
    side = max(2, round(size * k))
    full = ("sprite", key, side)
    s = _shapes.get(full)
    if s is None:
        big = Layer(pygame.Surface((side * SMOOTH, side * SMOOTH), pygame.SRCALPHA), side * SMOOTH / size)
        paint(big, size)
        # averaging opaque shapes with empty (0,0,0,0) pixels gives premultiplied colours
        s = _shapes.put(full, pygame.transform.smoothscale(big.real, (side, side)))
    dst.blit(Layer(s, k), (center[0] - size / 2, center[1] - size / 2), special_flags=pygame.BLEND_PREMULTIPLIED)


def dim(dst, color):
    """Darken everything drawn so far: color's alpha is how much of it covers the picture."""
    a = color[3] / 255
    keep = int(255 * (1 - a))
    real = _target(dst)[0]
    real.fill((keep, keep, keep), special_flags=pygame.BLEND_RGB_MULT)
    if any(color[:3]):
        real.fill(tuple(int(c * a) for c in color[:3]), special_flags=pygame.BLEND_RGB_ADD)


def shadow(dst, rect, radius=16, strength=150, spread=26):
    """A soft shadow under something that floats a little."""
    t, k = _target(dst)
    r, sp = _srect(rect, k), round(spread * k)
    key = ("shadow", r.w, r.h, radius, strength, sp)
    s = _shapes.get(key)
    if s is None:
        w, h = r.w + 2 * sp, r.h + 2 * sp
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        s.blit(_round_box(r.w, r.h, round(radius * k), (0, 0, 0, strength)), (sp, sp))
        f = max(2, sp // 3)
        for _ in range(2):
            s = pygame.transform.smoothscale(pygame.transform.smoothscale(s, (max(2, w // f), max(2, h // f))), (w, h))
        _shapes.put(key, s)
    t.blit(s, (r.x - sp, r.y - sp + round(8 * k)))


def card(dst, rect, hot=False, radius=16):
    """Smoked glass: a little lighter at the top, with a hairline of light around it."""
    t, k = _target(dst)
    r = _srect(rect, k)
    if r.w <= 0 or r.h <= 0:
        return
    key = ("card", r.w, r.h, radius, hot)
    s = _shapes.get(key)
    if s is None:
        top, low = ((74, 77, 90, 225), (52, 55, 66, 225)) if hot else ((40, 42, 52, 214), (25, 26, 33, 222))
        s = _real(vgradient((r.w / K, r.h / K), top, low)).copy()
        s = pygame.transform.scale(s, r.size)
        px = round(radius * k)
        s.blit(_round_box(*r.size, px, (255, 255, 255)), (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        s.blit(_round_box(*r.size, px, (255, 255, 255, 46 if hot else 20), max(1, round(k))), (0, 0))
        _shapes.put(key, s)
    t.blit(s, r)


def focus_ring(dst, rect, radius=6):
    """What the player is on: a fine line of light standing a little off the edge, with a faint glow."""
    r = pygame.Rect(rect)
    rrect(dst, (*accent[:3], 26), r.inflate(16, 16), radius + 8, 4)
    rrect(dst, accent, r.inflate(10, 10), radius + 5, 2)


def progress_bar(dst, rect, frac, fg=None, bg=(255, 255, 255, 40), radius=None):
    """fg defaults to the highlight colour."""
    rect = pygame.Rect(rect)
    radius = rect.h // 2 if radius is None else radius
    rrect(dst, bg, rect, radius)
    frac = max(0.0, min(1.0, frac))
    if frac > 0:
        rrect(dst, fg or accent, (rect.x, rect.y, max(rect.h, int(rect.w * frac)), rect.h), radius)


def _grad(size, a, b, vertical):
    """Two-colour gradient, exactly a at one end and b at the other."""
    w, h = max(1, math.ceil(size[0] * K)), max(1, math.ceil(size[1] * K))
    n = h if vertical else w
    a, b = (*a, 255)[:4], (*b, 255)[:4]
    line = pygame.Surface((1, n) if vertical else (n, 1), pygame.SRCALPHA)
    for i in range(n):
        t = i / max(1, n - 1)
        line.set_at((0, i) if vertical else (i, 0), [round(p + (q - p) * t) for p, q in zip(a, b, strict=True)])
    return Layer(pygame.transform.scale(line, (w, h)), K)


def vgradient(size, top, bottom):
    return _grad(size, top, bottom, True)


def hgradient(size, left, right):
    return _grad(size, left, right, False)


# ---- pictures ----------------------------------------------------------
def round_corners(surf, radius):
    k = surf.k if isinstance(surf, Layer) else K
    out = _real(surf).convert_alpha()
    w, h = out.get_size()
    out.blit(_round_box(w, h, round(radius * k), (255, 255, 255)), (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return Layer(out, k)


def _smooth(real, size):
    """smoothscale() reads past the end of a picture one pixel wide or high, which can crash."""
    thin = min(real.get_size()) < 2
    return (pygame.transform.scale if thin else pygame.transform.smoothscale)(real, size)


def scale_to(surf, size):
    """Any image (raw or Layer) scaled to a logical size."""
    return Layer(_smooth(_real(surf), (max(1, round(size[0] * K)), max(1, round(size[1] * K)))), K)


def grayscale(surf):
    return Layer(pygame.transform.grayscale(_real(surf)), surf.k if isinstance(surf, Layer) else K)


def fit(surf, box_w, box_h):
    w, h = surf.get_size()
    s = min(box_w / w, box_h / h)
    return scale_to(surf, (max(1, w * s), max(1, h * s)))


def cover(surf, box_w, box_h):
    w, h = surf.get_size()
    s = max(box_w / w, box_h / h)
    scaled = scale_to(surf, (max(1, w * s), max(1, h * s)))
    out = layer((box_w, box_h))
    out.blit(scaled, scaled.get_rect(center=(box_w / 2, box_h / 2)).topleft)
    return out


def wide(surf, box_w, box_h):
    """cover() for a picture much wider than the screen. Such art has its subject in the middle; this puts
    that a little to the right, because words go at the left."""
    real = _real(surf)
    w, h = real.get_size()
    show = round(h * box_w / box_h)                 # how much of its width fits
    if show >= w:
        return cover(surf, box_w, box_h)
    return scale_to(real.subsurface((round((w - show) * 0.4), 0, show, h)), (box_w, box_h))


def ambient(surf, w, h, light=1.0):
    """A picture so far out of focus that only its light is left, w x h."""
    small = Layer(cover(surf, 80 / K, 80 * h / w / K).real, 1)
    small = pygame.transform.gaussian_blur(small.real.convert(), 13, True)
    if light < 1:
        grey = pygame.transform.grayscale(small)            # dark and colourful looks muddy
        grey.set_alpha(130)
        small.blit(grey, (0, 0))
        small.fill((round(255 * light),) * 3, special_flags=pygame.BLEND_RGB_MULT)
        small.fill(tuple(round(c * (1 - light)) for c in BG[:3]), special_flags=pygame.BLEND_RGB_ADD)
    return scale_to(small, (w, h))


def redraw(surf, size):
    """Scale up a picture from an old console without its pixels turning into big blocks or into fog:
    doubling it with the EPX rules (scale2x) rounds off every staircase, and the rest is smooth."""
    real = _real(surf)
    w = real.get_width()
    tw, th = max(1, round(size[0] * K)), max(1, round(size[1] * K))
    if w <= 400:
        real = real.convert_alpha() if real.get_flags() & pygame.SRCALPHA else real.convert()
        while real.get_width() * 1.3 < tw and real.get_width() < 1600:
            real = pygame.transform.scale2x(real)
    return Layer(_smooth(real, (tw, th)), K)


def fade_left(surf, solid):
    """The same picture, coming up out of nothing from its left edge; `solid` (0-1) is where it's all there."""
    out = _real(surf).convert_alpha()
    n = 64
    mask = pygame.Surface((n, 4), pygame.SRCALPHA)
    for x in range(n):
        t = min(1.0, x / (n - 1) / solid)
        mask.fill((255, 255, 255, round(255 * t * t * (3 - 2 * t))), (x, 0, 1, 4))
    out.blit(pygame.transform.smoothscale(mask, out.get_size()), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return Layer(out, surf.k if isinstance(surf, Layer) else K)


def pixels(surf, box_w, box_h):
    """cover(), for screenshots: see redraw()."""
    w, h = _real(surf).get_size()
    if w > 640:
        return cover(surf, box_w, box_h)
    k = max(box_w / w, box_h / h)
    big = redraw(surf, (w * k, h * k))
    out = layer((box_w, box_h))
    out.blit(big, big.get_rect(center=(box_w / 2, box_h / 2)).topleft)
    return out


def opaque(surf):
    """Drop the alpha channel: full-screen pictures are several times faster to draw without it."""
    return Layer(surf.real.convert(), surf.k)


def _decode(path, tall):
    try:
        im = pygame.image.load(path)
        w, h = im.get_size()
        if h > tall and im.get_bitsize() in (24, 32):
            im = _smooth(im, (max(2, round(w * tall / h)), tall))
        return im
    except pygame.error as e:
        raise OSError(str(e)) from None         # the file is damaged


class Images:
    """Loads image files (and remote URLs via a disk cache) into surfaces."""

    def __init__(self, tasks):
        self.tasks = tasks
        self.raw = SurfaceCache(96 * MB)        # path -> decoded picture
        self.derived = SurfaceCache(256 * MB)   # (key, path) -> scaled / blurred / rounded version
        self.bad = set()                        # files that aren't pictures
        self.decoding = set()                   # being loaded in the background
        self.url_state = {}                     # url -> Path (here) | "pending" | False (there is none)
        self.url_dir = cache_dir() / "web"
        self.url_dir.mkdir(parents=True, exist_ok=True)
        self.loads_this_frame = 0

    def clear_scaled(self):
        """Forget everything rendered for a previous display scale."""
        self.derived.clear()

    def new_frame(self):
        self.loads_this_frame = 0

    def load(self, path):
        key = str(path or "")
        if not key or key in self.bad:
            return None
        s = self.raw.get(key)
        if s is not None:
            return s
        if self.loads_this_frame >= 4:   # spread decoding over frames
            return None
        self.loads_this_frame += 1
        try:
            return self.raw.put(key, pygame.image.load(key).convert_alpha())
        except (pygame.error, OSError, ValueError):
            self.bad.add(key)
            return None

    def load_aside(self, path):
        """load() for big pictures: decoded in the background, and no taller than the screen, so nothing stutters."""
        tall = round(H * K)
        key = f"{path}@{tall}"
        if key in self.bad or key in self.decoding or self.raw.get(key) is not None:
            return self.raw.get(key)
        self.decoding.add(key)

        def ready(surf):
            self.decoding.discard(key)
            self.raw.put(key, surf.convert_alpha() if surf.get_flags() & pygame.SRCALPHA else surf.convert())

        def failed(_):
            self.decoding.discard(key)
            self.bad.add(key)
        self.tasks.submit(_decode, str(path), tall, callback=ready, error=failed)
        return None

    def derive(self, key, path, make, aside=False):
        """Cached transformed version of an image: make(surface) -> Layer. None until it's loaded."""
        k = (key, str(path))
        s = self.derived.get(k)
        if s is None:
            base = self.load_aside(path) if aside else self.load(path)
            if base is None:
                return None
            s = self.derived.put(k, make(base))
        return s

    def once(self, key, make):
        """Something generated (not from a file), kept with the rest: make() -> Layer."""
        s = self.derived.get(key)
        return self.derived.put(key, make()) if s is None else s

    def url_path(self, url):
        """Local path for a remote image, downloading in the background."""
        if not url:
            return None
        st = self.url_state.get(url)
        if st is not None:
            return st if isinstance(st, Path) else None
        p = self.url_dir / (hashlib.md5(url.encode()).hexdigest() + Path(url.split("?")[0]).suffix[:5])
        if p.exists():
            self.url_state[url] = p
            return p
        self.url_state[url] = "pending"
        self.tasks.submit(net.download_image, url, p,
                          callback=lambda ok: self.url_state.__setitem__(url, p if ok else False),
                          error=lambda _: self.url_state.pop(url, None))     # allow a retry later
        return None


def placeholder(game, size):
    """Generated tile when no box art exists."""
    w, h = size
    c = game.system.color
    s = vgradient((w, h), (*(min(255, int(v * 1.25) + 20) for v in c), 255), (*(int(v * 0.45) for v in c), 255))
    fs = max(14, w // 9)
    lines = wrap(game.display_title, fs, w - 20, bold=True, max_lines=4)
    y = h // 2 - len(lines) * (fs + 4) // 2
    for ln in lines:
        blit_text(s, ln, (w // 2, y), fs, TEXT, True, max_w=w - 12, anchor="midtop")
        y += fs + 4
    blit_text(s, game.system.label, (w // 2, h - 10), max(11, w // 14), (255, 255, 255), max_w=w - 12,
              anchor="midbottom")
    return s


# ---- level badges & award emblems -------------------------------------------
def level_badge(dst, center, level, size=48, number=True):
    """Level crest: insignia every 5 levels, colour every 20, frame every 100 (see badges.py)."""
    from .badges import draw_badge
    draw_badge(dst, center, level, size, number)


def award_emblem(dst, center, award, size=28):
    """Small emblem for a game award: gold for Mythic, silver for Platinum."""
    info = AWARD_INFO.get(award)
    if not info:
        return

    def paint(big, side):
        mid = r = side / 2
        star = []
        for i in range(10):
            a, rr = math.radians(-90 + i * 36), r if i % 2 == 0 else r * 0.62
            star.append((mid + rr * math.cos(a), mid + rr * math.sin(a)))
        draw.circle(big, info["color2"], (mid, mid), r * 0.96)
        draw.polygon(big, info["color"], star)
        draw.circle(big, (255, 255, 255), (mid, mid), r * 0.22)
    sprite(dst, ("award", award), center, max(4, size), paint)
