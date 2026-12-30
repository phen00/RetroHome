"""Bits shared by several screens."""
import time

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


def fmt_playtime(secs):
    if not secs:
        return ""
    m = int(secs // 60)
    if m < 60:
        return f"{m} min played"
    return f"{m // 60}h {m % 60:02d}m played"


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
    """Square game tile: art fitted over a blurred copy of itself, or a placeholder."""
    def make(im):
        base = gfx.blur(gfx.cover(im, size, size), 10)
        gfx.dim(base, (0, 0, 0, 90))
        fitted = gfx.fit(im, size - 12, size - 12)
        base.blit(fitted, fitted.get_rect(center=(size // 2, size // 2)))
        return gfx.round_corners(base, radius)
    art = app.artwork.get(game) if app.artwork else None
    tile = art and app.images.derive(("tile", size, radius), art, make)
    return tile or app.images.once(("placeholder", size, radius, game.id, game.display_title),
                                   lambda: gfx.round_corners(gfx.placeholder(game, (size, size)), radius))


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
                                   lambda im: gfx.blur(gfx.cover(im, gfx.W, gfx.H)))
    if bg:
        s.blit(bg, (0, 0))
