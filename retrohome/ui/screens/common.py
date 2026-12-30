"""Bits shared by several screens."""
import time

import pygame

from ...retroach import badge_url
from .. import gfx
from ..widgets import MARGIN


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


def tile_surface(app, game, size, radius=14, fetch=True):
    """Square game tile, art from edge to edge: SteamGridDB's if there is any, else the
    box. A box that is nearly square is cropped to one. The long ones would lose half their title that way:
    for those it's the game's square RetroAchievements icon, and without one the end of the box that has
    the title."""
    icon = game.extra.get("icon") or game.extra.get("ra_icon")

    def make(im):
        w, h = im.get_size()
        if h > w * 1.12:                                # tall: the title is nearly always at the top
            im = im.subsurface((0, 0, w, w))
        return gfx.round_corners(gfx.cover(im, size, size), radius)

    def fits(im):
        w, h = im.get_size()
        return gfx.layer((2 if 0.66 < w / h < 1.25 else 1, 1))
    art = app.artwork.get(game, fetch=fetch) if app.artwork else None
    made = app.artwork.tile(game, fetch) if app.artwork else None
    if made and (tile := app.images.derive(("tile", size, radius), made, make)):
        return tile
    shape = art and app.images.derive(("shape",), art, fits)
    tile = None
    if icon and (not art or (shape and shape.get_width() == 1)):
        tile = url_image(app, icon, size, radius=radius)
    if not tile and art:
        tile = app.images.derive(("tile", size, radius), art, make)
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


def header(app, s, title, sub="", right=True):
    """A screen's title, and the battery and clock across from it. Returns y below it."""
    edge = gfx.W - MARGIN
    if right:
        clock = gfx.blit_text(s, time.strftime("%H:%M"), (edge, 46), 23, gfx.TEXT, anchor="midright")
        edge = battery(app, s, clock.x - 26, 46) - 30
    gfx.blit_text(s, title, (MARGIN, 46), 34, gfx.TEXT, anchor="midleft", max_w=edge - MARGIN)
    if sub:
        gfx.blit_text(s, sub, (MARGIN, 84), 17, gfx.TEXT_DIM, anchor="midleft", max_w=gfx.W - 2 * MARGIN)
    return 116 if sub else 96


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
        big = size * gfx.K > im.get_width() * 1.3
        out = gfx.redraw(im, (size, size)) if big else gfx.scale_to(im, (size, size))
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
                                   lambda im: gfx.ambient(im, gfx.W, gfx.H, 0.6))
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
