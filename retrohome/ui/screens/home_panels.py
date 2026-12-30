"""The selected game's page on the home screen: logo, Play, its numbers, the cards, and the level bar.

Rule for this file: if it isn't needed to pick a game, it belongs on another screen."""
import pygame

from ...progression import tally
from ...retroach import media_url
from .. import gfx, icons
from ..widgets import button, focus, zone
from .achievements import about
from .common import draw_icon_slot, fmt_hours, url_image

EDGE, LEFT = 60, 112            # the line along the top starts at EDGE, everything below it at LEFT
BUTTONS = ("a", "x", "y")       # Play, favourite, achievements
CARDS = ["Continue hunting", "New on RetroAchievements", "Friends"]
CARD_H, CARD_GAP, CARD = 92, 18, (19, 20, 26, 235)
PLAY_W, PLAY_H = 226, 54
LOGO = (430, 150)               # the most room a logo gets


def card_rect(i):
    """Measured from the bottom, so a taller screen gives the room to the game art."""
    w = (gfx.W - 2 * LEFT - (len(CARDS) - 1) * CARD_GAP) / len(CARDS)
    return pygame.Rect(int(LEFT + i * (w + CARD_GAP)), gfx.H - 60 - CARD_H, int(w), CARD_H)


# ---------------------------------------------------------------- the selected game
def draw_heading(s, g, x, y):
    """[SNES] The game's name"""
    label = g.system.label
    w = gfx.measure(label, 14, True)[0] + 18
    gfx.rrect(s, gfx.TEXT, (x, y - 12, w, 24), 4)
    gfx.blit_text(s, label, (x + w / 2, y), 14, gfx.INK, True, anchor="center")
    gfx.blit_text(s, g.display_title, (x + w + 12, y), 22, gfx.TEXT, max_w=gfx.W - EDGE - x - w - 12,
                  anchor="midleft")


def _trim_logo(im):
    """A logo without its empty edges, as big as fits. None if it isn't one: a picture without
    transparency, or lettering too dark to read over the art."""
    im = gfx._real(im)
    box = im.get_bounding_rect(min_alpha=40)
    if box.w < 8 or box.h < 8 or min(im.get_at(p).a for p in ((0, 0), (im.get_width() - 1, 0))) > 40:
        return gfx.layer((1, 1))
    im = im.subsurface(box)
    r, g, b, _ = pygame.transform.average_color(im, consider_alpha=True)
    if max(r, g, b) < 60:
        return gfx.layer((1, 1))
    return gfx.fit(im, *LOGO)


def draw_game(app, s, g, logo, fade, chosen, on_tap):
    """Logo (or the name in plain letters), when and where it's from, its buttons, and how far you are."""
    y = card_rect(0).y - 34 - PLAY_H
    prog = app.ra.progress.get(g.ra_game_id)
    kind = ", ".join(about("", prog, {}))
    gfx.blit_text(s, kind, (LEFT, y - 32), 19, gfx.TEXT_DIM, anchor="midleft")
    bottom = y - (58 if kind else 26)
    im = logo and app.images.derive(("logo",), logo, _trim_logo)
    if im and im.get_width() > 1:
        im.set_alpha(int(255 * fade))           # not None: that would draw its empty parts, too
        s.blit(im, (LEFT, bottom - im.get_height()))
    else:
        _big_words(s, g.display_title, bottom)

    x = LEFT
    for i, btn in enumerate(BUTTONS):
        if btn == "y" and not g.ra_game_id:
            continue
        on = chosen == i
        r = pygame.Rect(x, y, PLAY_W if btn == "a" else 92, PLAY_H)
        gfx.rrect(s, gfx.TEXT if on else (255, 255, 255, 46), r, PLAY_H / 2)
        col = gfx.INK if on else gfx.TEXT
        if btn == "a":
            gfx.blit_text(s, "Play", r.center, 22, col, True, anchor="center")
        else:
            if not on:
                button(app, s, btn, r.x + 17, r.centery)
            fav = btn == "x" and app.config.is_fav(g.id)
            icons.draw(s, icons.heart if btn == "x" else icons.trophy, (r.centerx if on else r.right - 27, r.centery),
                       22, gfx.RED if fav else col)
        if on:
            focus(r, PLAY_H / 2)
        zone(r, lambda btn=btn: on_tap(btn))
        x = r.right + 12
    _numbers(app, s, g, prog, y + PLAY_H / 2)


def _big_words(s, words, bottom):
    for i, ln in enumerate(reversed(gfx.wrap(words, 46, min(760, gfx.W - 2 * LEFT), True, max_lines=2))):
        gfx.blit_text(s, ln, (LEFT - 2, bottom + 6 - i * 52), 46, gfx.TEXT, True, anchor="bottomleft")


def draw_library(app, s, title, line):
    """The page of the last tile, which opens a library instead of a game."""
    y = card_rect(0).y - 34 - PLAY_H
    _big_words(s, title, y - 58)
    gfx.blit_text(s, line, (LEFT, y - 32), 19, gfx.TEXT_DIM, anchor="midleft")
    r = pygame.Rect(LEFT, y, PLAY_W, PLAY_H)
    gfx.rrect(s, (255, 255, 255, 46), r, PLAY_H / 2)
    gfx.blit_text(s, "Open", r.center, 22, gfx.TEXT, True, anchor="center")
    zone(r, lambda: app.act("a"))


def _numbers(app, s, g, prog, cy):
    """At the right: how long you've played it, and how many of its achievements you have."""
    right = gfx.W - LEFT
    played = app.config["history"].get(g.id, {}).get("playtime", 0)
    n = tally(prog) if prog else None
    for icon, words in ((icons.clock, fmt_hours(played) if played else ""),
                        (icons.trophy, f"{n.got}/{n.total}" if n else "")):
        if not words:
            continue
        w = gfx.measure(words, 17, True)[0] + 62
        r = pygame.Rect(right - w, cy - 20, w, 40)
        gfx.rrect(s, (12, 13, 18, 200), r, 10)
        award = n.award if n and icon is icons.trophy else None
        if award:
            gfx.award_emblem(s, (r.x + 25, cy), award, 22)
        else:
            icons.draw(s, icon, (r.x + 25, cy), 17, gfx.TEXT)
        gfx.blit_text(s, words, (r.right - 16, cy), 17, gfx.TEXT, True, anchor="midright")
        right = r.x - 12


# ---------------------------------------------------------------- cards
def draw_cards(app, s, selected, on_tap):
    """Each says one thing: what to finish, what's new, who's around."""
    for i, (title, content) in enumerate(zip(CARDS, (_hunting, _new_set, _friend), strict=True)):
        r = card_rect(i)
        gfx.rrect(s, CARD, r, 12)
        if i == selected:
            focus(r, 12)
        zone(r, lambda i=i: on_tap(i))
        pic, line, done = content(app)
        x = r.x + 16
        if pic is not None:
            person = i == 2
            draw_icon_slot(s, (x, r.y + 16, 60, 60), url_image(app, pic, 60, circle=person, radius=8),
                           30 if person else 8)
            x += 76
        w = r.right - 18 - x
        y = r.centery - (22 if done is None else 30)
        gfx.blit_text(s, title, (x, y), 15, gfx.TEXT_DIM, max_w=w)
        gfx.blit_text(s, line, (x, y + 20), 18, gfx.TEXT, True, max_w=w)
        if done is not None:
            gfx.progress_bar(s, (x, y + 52, w, 4), done)


def _hunting(app):
    """-> (picture or None, one line, progress or None): the game you were last working on."""
    ra = app.ra
    if not ra.enabled:
        return None, "Sign in to RetroAchievements", None
    if not ra.profile:
        return None, ra.error or "Loading…", None
    if not ra.in_progress:
        return None, "Start a game with achievements", None
    c = ra.in_progress[0]
    return media_url(c.get("ImageIcon", "")), c.get("Title", ""), int(c.get("NumAwarded") or 0) / int(c["MaxPossible"])


def _new_set(app):
    ns = app.new_sets
    if ns.list:
        return ns.list[0]["icon"], ns.list[0]["Title"], None
    return None, ns.error or ("Loading…" if app.ra.enabled else "See what's new once you sign in"), None


def _friend(app):
    """Whoever is playing now, else whoever played last."""
    fr = app.friends
    if not fr.list:
        return None, fr.error or ("Loading…" if app.ra.enabled and not fr.loaded else "Find people to follow"), None
    f = fr.list[0]
    if f["playing"]:
        return f["pic"], f"{f['user']} is playing {f['game']}" if f["game"] else f"{f['user']} is playing", None
    return f["pic"], f"{f['user']} played {f['game']}" if f["game"] else f["user"], None


# ---------------------------------------------------------------- level
def draw_xp_bar(app, s, limit):
    """Level + XP along the bottom. Always the same length: it ends where the Friends card begins."""
    prog = app.ra.prog
    if not prog:
        return
    y = gfx.H - 26
    gfx.level_badge(s, (LEFT + 12, y), prog.level, 26, number=False)
    x = gfx.blit_text(s, str(prog.level), (LEFT + 34, y), 17, gfx.TEXT, True, anchor="midleft").right + 16
    gfx.progress_bar(s, (x, y - 2, min(card_rect(2).x - 24, limit) - x, 5), prog.frac)
