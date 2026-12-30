"""The lower part of the home screen: the selected game, what's known about it, three cards, the XP bar."""
import pygame

from ...progression import AWARD_INFO, earned, tally
from ...retroach import media_url
from .. import gfx
from .common import ago, badge, draw_icon_slot, fmt_int, fmt_playtime, online_dot, url_image

ROW_X = 60
INFO_Y = 300
CARDS = ["Continue hunting", "New on RetroAchievements", "Friends"]
CARD_H, CARD_GAP = 172, 20
CARD_BG, CARD_EDGE = (12, 18, 38, 215), (255, 255, 255, 18)
PLAY_W, PLAY_H = 150, 46


def card_rect(i):
    """The three cards share the width; everything else on this half of the screen lines up with them."""
    w = (gfx.W - 2 * ROW_X - (len(CARDS) - 1) * CARD_GAP) / len(CARDS)
    return pygame.Rect(int(ROW_X + i * (w + CARD_GAP)), gfx.H - 212, int(w), CARD_H)


# ---------------------------------------------------------------- the selected game
def game_hints(app, g):
    h = [("x", "Unfavourite" if app.config.is_fav(g.id) else "Favourite")]
    if app.ra.enabled:
        h.append(("y", "Achievements"))
    return h


def _play_icon(big, size):
    gfx.draw.polygon(big, gfx.INK, [(1, 0), (1, size), (size - 1, size / 2)])


def _play_icon_light(big, size):
    gfx.draw.polygon(big, gfx.TEXT, [(1, 0), (1, size), (size - 1, size / 2)])


def draw_game_info(app, s, g, focused):
    """Title, play time, Play button and achievement progress, left of the About panel."""
    x, y = ROW_X, INFO_Y
    max_w = card_rect(2).x - 40 - x
    cfg = app.config
    gfx.blit_text(s, g.system.name.upper(), (x, y), 15, gfx.ACCENT_HI, True, max_w=max_w)
    size = 40
    while size > 26 and gfx.measure(g.display_title, size, True)[0] > max_w:
        size -= 2
    gfx.blit_text(s, g.display_title, (x, y + 24 + (40 - size) // 2), size, gfx.TEXT, True, max_w=max_w)
    last = cfg.last_played(g.id)
    meta = [f"Last played {ago(last)}" if last else "Not played yet", fmt_playtime(cfg.playtime(g.id)),
            f"{len(g.discs)} discs" if g.discs else "", g.tags]
    gfx.blit_text(s, "  ·  ".join(m for m in meta if m), (x, y + 74), 17, gfx.TEXT_DIM, max_w=max_w)

    play = pygame.Rect(x, y + 104, PLAY_W, PLAY_H)
    gfx.rrect(s, gfx.TEXT if focused else (255, 255, 255, 40), play, PLAY_H // 2)
    gfx.sprite(s, ("play", focused), (play.x + 40, play.centery), 18, _play_icon if focused else _play_icon_light)
    gfx.blit_text(s, "Play", (play.x + 60, play.centery), 20, gfx.INK if focused else gfx.TEXT, True, anchor="midleft")
    if focused:         # the game's own actions sit next to its Play button (keeps the bottom-right short)
        app.draw_hints(s, game_hints(app, g), left=play.right + 26, y=play.centery)
    _draw_progress(app, s, g, x, y + 162, max_w)


def _draw_progress(app, s, g, x, y, max_w):
    ra = app.ra
    prog = ra.progress.get(g.ra_game_id)
    note = ""
    if not ra.enabled:
        note = "Sign in to RetroAchievements in Settings to track achievements here."
    elif not g.system.ra:
        note = "RetroAchievements doesn't support this system."
    elif not g.ra_game_id:
        note = "Looking for achievements…" if ra.matching else "No achievement set found for this ROM."
    elif not prog:
        note = f"{g.extra.get('ra_count', 0)} achievements  ·  loading your progress…"
    if note:
        gfx.blit_text(s, note, (x, y), 17, gfx.TEXT_FAINT, max_w=max_w)
        return
    n = tally(prog)
    bar_w = min(440, max_w)
    col = gfx.GOLD if n.complete else gfx.TEXT
    pts = f"{fmt_int(n.points)} / {fmt_int(n.points_total)} pts"
    pts_w = gfx.measure(pts, 17)[0]
    gfx.blit_text(s, f"{n.got} / {n.total} achievements" + (f"  ({n.got_hc} hardcore)" if n.got_hc else ""), (x, y), 19,
                  col, True, max_w=bar_w - pts_w - 16)
    gfx.blit_text(s, pts, (x + bar_w, y + 1), 17, gfx.GOLD, anchor="topright")
    gfx.progress_bar(s, (x, y + 30, bar_w, 8), n.frac, gfx.GOLD if n.complete else gfx.ACCENT_HI)
    if n.award:
        info = AWARD_INFO[n.award]
        gfx.award_emblem(s, (x + bar_w + 34, y + 18), n.award, 30, app.t)
        gfx.blit_text(s, info["name"], (x + bar_w + 56, y + 7), 18, info["color"], True)
    # what's next, then what was earned most recently
    achs = list((prog.get("Achievements") or {}).values())
    locked = sorted((a for a in achs if not earned(a)), key=lambda a: int(a.get("DisplayOrder") or 0))
    done = sorted((a for a in achs if earned(a)), key=earned, reverse=True)
    if locked:
        gfx.blit_text(s, f"Next: {locked[0].get('Title', '')} - {locked[0].get('Description', '')}", (x, y + 46), 15,
                      gfx.TEXT_DIM, max_w=max_w)
    by = y + 70
    size = max(28, min(48, card_rect(0).y - 14 - by))
    fits = max_w // (size + 8)
    for i, a in enumerate((locked[:8] + done)[:min(8, fits)]):
        draw_icon_slot(s, (x + i * (size + 8), by, size, size),
                       badge(app, a.get("BadgeName", "00000"), size, locked=not earned(a)), 6)


# ---------------------------------------------------------------- about this game
def about_rows(info, times):
    """[(label, value)] from RetroAchievements' game data; only what it knows."""
    def hours(secs):
        h = secs / 3600
        return f"About {round(h)} hours" if h >= 1.5 else f"About {max(5, round(secs / 300) * 5)} min"
    year = str(info.get("Released") or "")[:4]
    maker = (info.get("Developer") or info.get("Publisher") or "").strip()
    beat = times.get("beat_hc") or times.get("beat")
    master = times.get("master") or times.get("complete")
    players = int(info.get("NumDistinctPlayers") or 0)
    rows = [("Genre", (info.get("Genre") or "").strip()), ("Developer", maker),
            ("Released", year if year.isdigit() else ""), ("Players", fmt_int(players) if players else ""),
            ("To beat", hours(beat) if beat else ""), ("To master", hours(master) if master else "")]
    return [(k, v) for k, v in rows if v]


def draw_about(app, s, g):
    info = app.ra.progress.get(g.ra_game_id)
    rows = about_rows(info, app.ra.game_times(g.ra_game_id)) if info else []
    if not rows:
        return
    col = card_rect(2)
    r = pygame.Rect(col.x, INFO_Y, col.w, 52 + len(rows) * 28)
    gfx.rrect(s, CARD_BG, r, 16)
    gfx.rrect(s, CARD_EDGE, r, 16, 1)
    gfx.blit_text(s, "About this game", (r.x + 18, r.y + 14), 15, gfx.TEXT_DIM, True)
    for i, (label, value) in enumerate(rows):
        y = r.y + 42 + i * 28
        gfx.blit_text(s, label, (r.x + 18, y), 15, gfx.TEXT_FAINT)
        gfx.blit_text(s, value, (r.x + 112, y), 15, gfx.TEXT, max_w=r.w - 130)


# ---------------------------------------------------------------- cards
def draw_cards(app, s, selected):
    ra = app.ra
    for i, title in enumerate(CARDS):
        r = card_rect(i)
        gfx.rrect(s, CARD_BG, r, 16)
        gfx.rrect(s, CARD_EDGE, r, 16, 1)
        if i == selected:
            gfx.glow_border(s, r, 16, app.t)
        gfx.blit_text(s, title, (r.x + 18, r.y + 14), 15, gfx.TEXT_DIM, True)
        inner = pygame.Rect(r.x + 18, r.y + 42, r.w - 36, r.h - 54)
        if ra.profile:
            (_card_hunting, _card_new, _card_friends)[i](app, s, inner)
        elif i == 0:
            if not ra.enabled:
                _note(s, inner, "Not signed in. Go down here and press A, or open Settings, to connect your "
                                "RetroAchievements account.")
            else:
                _note(s, inner, ra.error or "Loading…", error=bool(ra.error))


def _note(s, r, msg, error=False):
    for i, ln in enumerate(gfx.wrap(msg, 15, r.w, max_lines=5)):
        gfx.blit_text(s, ln, (r.x, r.y + i * 21), 15, gfx.RED if error else gfx.TEXT_FAINT)


def _card_hunting(app, s, r):
    """Games you've started but not finished."""
    if not app.ra.in_progress:
        _note(s, r, "Start a game with achievements!")
    for i, c in enumerate(app.ra.in_progress[:3]):
        y = r.y + i * 38
        draw_icon_slot(s, (r.x, y, 32, 32), url_image(app, media_url(c.get("ImageIcon", "")), 32, radius=5), 5)
        got, total = int(c.get("NumAwarded") or 0), int(c["MaxPossible"])
        gfx.blit_text(s, c.get("Title", ""), (r.x + 42, y - 1), 15, gfx.TEXT, True, max_w=r.w - 110)
        gfx.blit_text(s, f"{got}/{total}", (r.right, y), 14, gfx.TEXT_DIM, anchor="topright")
        gfx.progress_bar(s, (r.x + 42, y + 23, r.w - 42, 6), got / total)


def _card_new(app, s, r):
    """The newest achievement sets."""
    ns = app.new_sets
    if not ns.list:
        _note(s, r, ns.error or "Loading…", error=bool(ns.error))
    for i, it in enumerate(ns.list[:3]):
        y = r.y + i * 38
        draw_icon_slot(s, (r.x, y, 32, 32), url_image(app, it["icon"], 32, radius=5), 5)
        have = it["GameID"] in app.library.by_ra
        right = "In library" if have else ago(it["added"])
        rw = gfx.measure(right, 13)[0] + 10 if right else 0
        gfx.blit_text(s, it["Title"], (r.x + 42, y - 1), 15, gfx.TEXT, True, max_w=r.w - 42 - rw)
        gfx.blit_text(s, it["ConsoleName"], (r.x + 42, y + 18), 13, gfx.TEXT_DIM, max_w=r.w - 42)
        gfx.blit_text(s, right, (r.right, y + 1), 13, gfx.GREEN if have else gfx.TEXT_FAINT, anchor="topright")


def _card_friends(app, s, r):
    """Whoever is playing now, then who played last."""
    fr = app.friends
    if not fr.list:
        _note(s, r, fr.error or ("Loading…" if not fr.loaded else "Follow people on RetroAchievements to see what "
                                 "they're playing. Press A to add a friend."), error=bool(fr.error))
    for i, f in enumerate(fr.list[:3]):
        y = r.y + i * 38
        draw_icon_slot(s, (r.x, y, 32, 32), url_image(app, f["pic"], 32, circle=True), 16)
        if f["playing"]:
            online_dot(s, (r.x + 28, y + 28))
        gfx.blit_text(s, f["user"], (r.x + 42, y - 1), 15, gfx.TEXT, True, max_w=r.w - 42)
        if f["playing"]:
            line, col = f"Playing {f['game']}" if f["game"] else "Playing now", gfx.GREEN
        elif f["game"]:
            line, col = "  ·  ".join(x for x in (f["game"], ago(f["last"])) if x), gfx.TEXT_DIM
        else:
            line, col = "Hasn't played anything yet", gfx.TEXT_FAINT
        gfx.blit_text(s, line, (r.x + 42, y + 18), 13, col, max_w=r.w - 42)


# ---------------------------------------------------------------- level
def draw_xp_bar(app, s, limit):
    """Level + XP along the bottom. The bar ends where the Friends card begins, or at `limit`."""
    prog = app.ra.prog
    if not prog:
        return
    y = gfx.H - 21
    nums = f"{fmt_int(prog.into)} / {fmt_int(prog.need)} XP"
    end = min(card_rect(2).x - 24, limit - 14 - gfx.measure(nums, 14)[0])
    gfx.level_badge(s, (ROW_X + 12, y), prog.level, 24, number=False)
    x = gfx.blit_text(s, f"Lv {prog.level}", (ROW_X + 32, y), 16, gfx.TEXT, True, anchor="midleft").right + 14
    if end - x > 60:
        gfx.progress_bar(s, (x, y - 4, end - x, 8), prog.frac, gfx.tier_bar_color(prog.level))
        x = end + 14
    gfx.blit_text(s, nums, (x, y), 14, gfx.TEXT_DIM, anchor="midleft")
