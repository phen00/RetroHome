"""Bits shared by several screens."""
import time

import pygame

from ...retroach import badge_url
from .. import gfx


def ago(ts):
    if not ts:
        return ""
    d = time.time() - ts
    if d < 90:
        return "just now"
    if d < 3600:
        return f"{int(d // 60)} min ago"
    if d < 86400:
        h = int(d // 3600)
        return f"{h} hour{'s' if h != 1 else ''} ago"
    days = int(d // 86400)
    if days < 30:
        return f"{days} day{'s' if days != 1 else ''} ago"
    return time.strftime("%d %b %Y", time.localtime(ts))


def fmt_int(n):
    try:
        return f"{int(n):,}"
    except (TypeError, ValueError):
        return "0"


def fmt_hours(secs):
    """'4h 10m', '25m', '<1m'"""
    m = int(secs or 0) // 60
    if m >= 60:
        return f"{m // 60}h {m % 60:02d}m"
    return f"{m}m" if m else "<1m" if secs else "0m"


def tile_surface(app, game, size, radius=14):
    """Square game tile. A box that isn't square loses a sliver at its long ends and stands on a dark,
    blurred copy of itself, so the whole tile is art but nobody's title is cut off."""
    def make(im):
        base = gfx.blur(gfx.cover(im, size, size), 10)
        gfx.dim(base, (0, 0, 0, 110))
        w, h = im.get_size()
        k = size * min(1.1, max(w, h) / min(w, h)) / max(w, h)
        art = gfx.scale_to(im, (w * k, h * k))
        base.blit(art, art.get_rect(center=(size / 2, size / 2)))
        return gfx.round_corners(base, radius)
    art = app.artwork.get(game) if app.artwork else None
    tile = art and app.images.derive(("tile", size, radius), art, make)
    return tile or app.images.once(("placeholder", size, radius, game.id, game.display_title),
                                   lambda: gfx.round_corners(gfx.placeholder(game, (size, size)), radius))


def box_surface(app, game, height):
    """The game's box in its own shape, `height` tall: SNES boxes are wide, PS1 cases square, Wii ones tall."""
    def make(im):
        w, h = im.get_size()
        shape = max(0.62, min(1.6, w / h))          # crop only what no real box looks like
        return gfx.round_corners(gfx.cover(im, round(height * shape), height), 4)
    art = app.artwork.get(game) if app.artwork else None
    box = art and app.images.derive(("box", height), art, make)
    size = (round(height * 0.72), height)
    return box or app.images.once(("blank box", height, game.id, game.display_title),
                                  lambda: gfx.round_corners(gfx.placeholder(game, size), 4))


def box_in(app, s, game, cell):
    """Stand the game's box, in its own shape, on the bottom of a cell. Returns where it is."""
    cell = pygame.Rect(cell)
    box = box_surface(app, game, cell.h)
    w = box.get_width()
    if w > cell.w:
        box = box_surface(app, game, int(cell.h * cell.w / w))
    r = box.get_rect(midbottom=cell.midbottom)
    s.blit(box, r)
    return r


def day(stamp):
    """'2026-12-30 18:05:04' -> '30 Dec 2026'"""
    try:
        return time.strftime("%d %b %Y", time.strptime(str(stamp)[:10], "%Y-%m-%d")).lstrip("0")
    except ValueError:
        return ""


def url_image(app, url, size, circle=False, radius=8, grey=False):
    """Remote image (RA badge/avatar/icon) scaled to size, or None while loading."""
    p = app.images.url_path(url)
    if not p:
        return None

    def make(im):
        out = gfx.scale_to(im, (size, size))
        if grey:
            out = gfx.grayscale(out)
        return gfx.round_corners(out, size // 2 if circle else radius)
    return app.images.derive(("url", size, circle, radius, grey), p, make)


def badge(app, badge_name, size, locked=False):
    return url_image(app, badge_url(badge_name, locked), size, radius=max(4, size // 8))


def draw_icon_slot(s, rect, img, radius=8):
    """A picture, or an empty box while it loads."""
    if img:
        s.blit(img, rect)
    else:
        gfx.rrect(s, (255, 255, 255, 22), rect, radius)


def online_dot(s, center, r=5, behind=(12, 18, 38)):
    """The green 'playing now' dot on an avatar."""
    gfx.disc(s, behind, center, r + 2.5)
    gfx.disc(s, gfx.GREEN, center, r)


def blurred_art(app, s, game):
    """The game's box art, blurred, behind the whole screen."""
    art = app.artwork.get(game, fetch=False) if app.artwork else None
    bg = art and app.images.derive(("blurbg", gfx.W, gfx.H), art,
                                   lambda im: gfx.blur(gfx.cover(im, gfx.W, gfx.H), 60))
    if bg:
        s.blit(bg, (0, 0))


def battery(app, s, right, cy):
    """Battery level, right-aligned (nothing on machines without a battery). Returns its left edge."""
    b = app.battery
    if not b:
        return right
    pct = max(0, min(100, b.battery_percent))
    low = pct <= 15 and not b.plugged_in
    col = gfx.RED if low else gfx.GREEN if b.plugged_in else gfx.TEXT_DIM
    body = (right - 31, cy - 7, 28, 14)
    gfx.rrect(s, col, body, 4, 2)
    gfx.rrect(s, col, (right - 2, cy - 3, 2, 6), 0)
    gfx.rrect(s, col, (right - 28, cy - 4, max(2, round(22 * pct / 100)), 8), 2)
    return gfx.blit_text(s, f"{pct}%", (right - 38, cy), 15, gfx.RED if low else gfx.TEXT_DIM, True,
                         anchor="midright").x
