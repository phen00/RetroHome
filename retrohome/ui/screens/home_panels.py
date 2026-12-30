"""What the home screen says about the selected game, the three cards, and the level bar.

Rule for this file: if it isn't needed to pick a game, it belongs on another screen."""
import pygame

from ...progression import tally
from ...retroach import media_url
from .. import gfx, icons
from ..widgets import FACE, button, focus, zone
from .common import draw_icon_slot, url_image

ROW_X = 60                      # left edge of everything
TITLE_Y = 132                   # middle of the game's title
CARDS = ["Continue hunting", "New on RetroAchievements", "Friends"]
CARD_H, CARD_GAP = 100, 16


def card_rect(i):
    """Measured from the bottom, so a taller screen gives the room to the game art."""
    w = (gfx.W - 2 * ROW_X - (len(CARDS) - 1) * CARD_GAP) / len(CARDS)
    return pygame.Rect(int(ROW_X + i * (w + CARD_GAP)), gfx.H - 158, int(w), CARD_H)


# ---------------------------------------------------------------- the selected game
def draw_game_info(app, s, g, focused):
    """Its name, what it is, and Play."""
    size, max_w = 54, gfx.W - 2 * ROW_X
    while size > 30 and gfx.measure(g.display_title, size, True)[0] > max_w:
        size -= 2
    gfx.blit_text(s, g.display_title, (ROW_X - 2, TITLE_Y), size, gfx.TEXT, True, max_w=max_w, anchor="midleft")
    prog = app.ra.progress.get(g.ra_game_id)
    year = str((prog or {}).get("Released") or "")[:4]
    gfx.blit_text(s, f"{g.system.name}, {year}" if year.isdigit() else g.system.name, (ROW_X, TITLE_Y + 36), 19,
                  gfx.TEXT_DIM)

    play = pygame.Rect(ROW_X, TITLE_Y + 82, 148, 48)
    col = gfx.INK if focused else gfx.TEXT
    gfx.rrect(s, gfx.TEXT if focused else (255, 255, 255, 48), play, 24)
    icons.draw(s, icons.play, (play.x + 42, play.centery), 17, col)
    gfx.blit_text(s, "Play", (play.x + 62, play.centery), 21, col, True, anchor="midleft")
    zone(play, lambda: app.launch(g))

    # the game's own buttons, next to Play: favourite, and achievements with how far along you are
    x, y = play.right + 28, play.centery
    x = _action(app, s, "x", icons.heart, x, y, gfx.TEXT if app.config.is_fav(g.id) else gfx.TEXT_FAINT)
    if g.ra_game_id:
        n = tally(prog) if prog else None
        x = _action(app, s, "y", icons.trophy, x, y, gfx.TEXT, f"{n.got}/{n.total}" if n else "")
        if n and n.award:
            gfx.award_emblem(s, (x, y), n.award, 28)


def _action(app, s, btn, icon, x, y, col, words=""):
    """[button] icon words -> x after it"""
    start = x
    x = button(app, s, btn, x, y) + 12
    icons.draw(s, icon, (x + 11, y), 22, col)
    x += 22
    if words:
        x = gfx.blit_text(s, words, (x + 10, y), 18, gfx.TEXT, True, anchor="midleft").right
    zone((start - 8, y - FACE, x - start + 16, FACE * 2), lambda: app.act(btn))
    return x + 30


# ---------------------------------------------------------------- cards
def draw_cards(app, s, selected, on_tap):
    """Each says one thing: what to finish, what's new, who's around."""
    for i, (title, content) in enumerate(zip(CARDS, (_hunting, _new_set, _friend), strict=True)):
        r = card_rect(i)
        gfx.rrect(s, gfx.TILE, r, 8)
        if i == selected:
            focus(r, 8)
        zone(r, lambda i=i: on_tap(i))
        pic, line, done = content(app)
        x = r.x + 16
        if pic is not None:
            person = i == 2
            draw_icon_slot(s, (x, r.y + 16, 68, 68), url_image(app, pic, 68, circle=person, radius=6),
                           34 if person else 6)
            x += 84
        w = r.right - 16 - x
        y = r.centery - (24 if done is None else 32)
        gfx.blit_text(s, title, (x, y), 15, gfx.TEXT_DIM, max_w=w)
        gfx.blit_text(s, line, (x, y + 21), 19, gfx.TEXT, True, max_w=w)
        if done is not None:
            gfx.progress_bar(s, (x, y + 56, w, 5), done)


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
    gfx.level_badge(s, (ROW_X + 12, y), prog.level, 26, number=False)
    x = gfx.blit_text(s, str(prog.level), (ROW_X + 34, y), 17, gfx.TEXT, True, anchor="midleft").right + 16
    gfx.progress_bar(s, (x, y - 2, min(card_rect(2).x - 24, limit) - x, 5), prog.frac)
