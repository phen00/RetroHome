"""Your profile: XP and level, tracked play time, achievements per game, trophies and friends."""
from urllib.parse import quote

import pygame

from ...friends import ra_time
from ...progression import AWARD_INFO, AWARD_MYTHIC, entry_award, tally
from ...retroach import media_url
from .. import gfx
from ..screen import Screen
from ..widgets import MARGIN, focus, list_rows, move, tabs, zone
from .achievements import Achievements
from .browser_host import open_page
from .common import ago, day, draw_icon_slot, fmt_hours, fmt_int, header, online_dot, tile_surface, url_image
from .keyboard import Keyboard
from .users import avatar

TABS = ["Overview", "Played games", "Trophy case", "Friends"]
FRIENDS = 3
RECENT = 12
TABS_Y, LIST_Y = 240, 292       # tabs, and what's under them
TILE, SHELF = 112, 72           # the overview's tiles: games, and trophies


class Profile(Screen):
    quick_menu = True

    def __init__(self, app, tab=0):
        super().__init__(app)
        self.tab = tab
        self.sel = 0
        self.scroll = 0
        self.shelf, self.trophy = False, 0      # overview: on the trophies instead of the games, and on which
        self._cache = {}        # name -> (state it was worked out from, rows)

    # ------------------------------------------------------------ data
    def _cached(self, name, make):
        """These lists only change when a refresh, scan or play session does: don't redo them every frame."""
        ra, lib = self.app.ra, self.app.library
        state = (ra.version, lib.version, self.app.config.active_id)
        if self._cache.get(name, (None,))[0] != state:
            self._cache[name] = (state, make())
        return self._cache[name][1]

    def _recent(self):
        return self._cached("recent", lambda: sorted(self._history(), key=lambda r: -(r[2].get("last") or 0))[:RECENT])

    def _history(self):
        """Games timed in RetroHome: [(game or None, game_id, history entry, None)]."""
        lib = self.app.library.by_id
        return self._cached("history", lambda: [(lib.get(gid), gid, e, None)
                                                for gid, e in (self.app.config["history"] or {}).items()
                                                if e.get("count") or e.get("playtime")])

    def _played(self):
        """Every game you've played: your whole RetroAchievements history plus anything timed in
        RetroHome, newest activity first. [(game or None, game_id, history entry, RA entry or None)]"""
        return self._cached("played", self._find_played)

    def _find_played(self):
        hist, by_ra = self.app.config["history"] or {}, self.app.library.by_ra
        rows = {}
        for c in self.app.ra.completion:
            rid = int(c.get("GameID") or 0)
            game = by_ra.get(rid)
            gid = game.id if game else f"ra/{rid}"
            e = dict(hist.get(gid) or {})
            e["last"] = max(e.get("last") or 0, ra_time(c.get("MostRecentAwardedDate")))
            rows[gid] = (game, gid, e, c)
        for row in self._history():
            rows.setdefault(row[1], row)
        return sorted(rows.values(), key=lambda r: -(r[2].get("last") or 0))

    def _achievements_of(self, game, c):
        """(got, total, award) for a game in your library and/or its RetroAchievements list entry, or None."""
        ra = self.app.ra
        if game and game.ra_game_id:
            prog = ra.progress.get(game.ra_game_id)
            if prog:
                n = tally(prog)
                return n.got, n.total, n.award
            c = c or ra.library_completion(game)
            if not c:
                return 0, int(game.extra.get("ra_count") or 0), ""
        return (int(c.get("NumAwarded") or 0), int(c.get("MaxPossible") or 0), entry_award(c)) if c else None

    def _trophies(self):
        """[(award, date, RA entry)]: Mythic first, then Platinum, newest first within each."""
        def find():
            out = [(entry_award(c), c.get("HighestAwardDate") or c.get("MostRecentAwardedDate") or "", c)
                   for c in self.app.ra.completion]
            out = sorted((t for t in out if t[0]), key=lambda t: t[1], reverse=True)
            return sorted(out, key=lambda t: -AWARD_INFO[t[0]]["rank"])
        return self._cached("trophies", find)

    def _rows(self):
        return self._recent() if self.tab == 0 else self._played() if self.tab == 1 else []

    def _list_len(self):
        if self.tab == FRIENDS:
            return len(self.app.friends.list) + 1     # first row: "Add a friend"
        return len(self._rows()) if self.tab in (0, 1) else len(self._trophies())

    def update(self, dt):
        if self.tab == FRIENDS:
            self.app.friends.refresh(every=60)      # keep "playing now" fresh while you look

    # ------------------------------------------------------------ friends
    def _add_friend(self):
        if not self.app.ra.enabled:
            self.app.toast("Sign in to RetroAchievements first (Settings)")
            return

        def entered(name):
            if name:
                open_page(self.app, f"https://retroachievements.org/user/{quote(name)}", f"Add {name}")
        self.app.push(Keyboard(self.app, "Friend's RetroAchievements username", "", entered,
                               hint="Their page opens - press Follow there (sign in to RA the first time)"))

    def _friend_action(self, a):
        if self.sel == 0:
            if a == "a":
                self._add_friend()
            return
        fl = self.app.friends.list
        if self.sel - 1 >= len(fl):
            return
        f = fl[self.sel - 1]
        if not f["game_id"]:
            return
        if a == "a":
            self.app.push(Achievements.for_ra_game(self.app, {"GameID": f["game_id"], "GameTitle": f["game"],
                                                              "ConsoleName": f["console"], "ImageIcon": ""}))
        elif a == "x":
            game = self.app.library.by_ra.get(f["game_id"])
            if game:
                self.app.launch(game)
            else:
                self.app.toast(f"{f['game']} isn't in your library")

    def _show_tab(self, i):
        self.tab, self.sel, self.scroll, self.shelf = i, 0, 0, False
        if i == FRIENDS:
            self.app.friends.refresh(every=30)

    # ------------------------------------------------------------ input
    def on_action(self, a):
        if a == "b":
            self.app.pop()
        elif self.tab == 0 and a in ("up", "down", "left", "right"):
            step = 1 if a in ("down", "right") else -1
            if a in ("up", "down"):
                self.shelf = a == "down" and bool(self._trophies())
            elif self.shelf:
                self.trophy = max(0, min(min(len(self._trophies()), self._fits(SHELF)) - 1, self.trophy + step))
            else:
                self.sel = max(0, min(min(len(self._recent()), self._fits(TILE)) - 1, self.sel + step))
        elif self.shelf and a in ("a", "x"):
            if a == "a":
                self.app.push(Achievements.for_ra_game(self.app, self._trophies()[self.trophy][2]))
        elif a in ("lb", "rb", "left", "right"):
            self._show_tab((self.tab + (1 if a in ("rb", "right") else -1)) % len(TABS))
        elif a in ("up", "down"):
            self.sel = move(self.sel, a, max(1, self._list_len()))
        elif a == "y":
            self.app.ra.refresh(force=True)
            if self.tab == FRIENDS:
                self.app.friends.refresh(force=True)
            self.app.toast("Refreshing…")
        elif self.tab == FRIENDS and a in ("a", "x"):
            self._friend_action(a)
        elif a in ("a", "x") and self.tab in (0, 1):
            rows = self._rows()
            if not rows:
                return
            game, _, _, c = rows[min(self.sel, len(rows) - 1)]
            if game is None:
                if a == "a" and c:
                    self.app.push(Achievements.for_ra_game(self.app, c))
                else:
                    self.app.toast("That game isn't in your library")
            elif a == "x":
                self.app.launch(game)
            elif game.ra_game_id and self.app.ra.enabled:
                self.app.push(Achievements(self.app, game))
            else:
                self.app.toast("No RetroAchievements set for this game")
        elif a == "a" and self.tab == 2:
            items = self._trophies()
            if items:
                self.app.push(Achievements.for_ra_game(self.app, items[min(self.sel, len(items) - 1)][2]))

    # ------------------------------------------------------------ drawing
    def draw(self, s):
        ra = self.app.ra
        self._banner(s)
        header(self.app, s, "")
        c = (MARGIN + 60, 154)
        gfx.disc(s, (12, 13, 18), c, 64)
        avatar(self.app, s, self.app.config.profile, c, 120)
        if ra.profile:
            online_dot(s, (c[0] + 44, c[1] + 44), 9, behind=(12, 13, 18))
        x = MARGIN + 148
        gfx.blit_text(s, (ra.profile or {}).get("User") or self.app.config["name"], (x, 128), 40, gfx.TEXT,
                      max_w=gfx.W - x - MARGIN, anchor="midleft")
        p = ra.prog
        if p:
            gfx.level_badge(s, (x + 18, 180), p.level, 40, number=False)
            end = gfx.blit_text(s, f"Level {p.level}", (x + 46, 180), 20, gfx.TEXT, anchor="midleft").right + 20
            gfx.progress_bar(s, (end, 177, 300, 6), p.frac, gfx.accent)
            gfx.blit_text(s, f"{fmt_int(p.need - p.into)} XP to go", (end + 318, 180), 15, gfx.TEXT_DIM,
                          anchor="midleft")
        else:
            words = ra.error or "Loading your level…" if ra.enabled else \
                "Sign in to RetroAchievements in Settings to start levelling up"
            gfx.blit_text(s, words, (x, 178), 18, gfx.TEXT_DIM, anchor="midleft", max_w=gfx.W - x - MARGIN)
        tabs(s, TABS, self.tab, TABS_Y, x=MARGIN, size=21, on_tap=self._show_tab)
        [self._overview, self._played_tab, self._trophy_case, self._friends_tab][self.tab](s)

    def _banner(self, s):
        """The last game you played, along the top."""
        game = next((r[0] for r in self._recent() if r[0]), None)
        art = self.app.artwork
        shots = art.backgrounds(game) if game and art else []
        path = shots[0] if shots else game and art and art.get(game)

        def make(im):
            top = gfx.pixels(im, gfx.W, 250) if shots else gfx.ambient(im, gfx.W, 250)
            top.real.blit(gfx.vgradient((gfx.W, 250), (255, 255, 255, 120), (255, 255, 255, 0)).real, (0, 0),
                          special_flags=pygame.BLEND_RGBA_MULT)
            return top
        im = path and self.app.images.derive(("banner", gfx.W), path, make, aside=True)
        if im:
            s.blit(im, (0, 0))

    # ------------------------------------------------------------ overview
    def _overview(self, s):
        ra = self.app.ra
        y = LIST_Y
        if ra.profile:
            played = sum(e.get("playtime", 0) for _, _, e, _ in self._history())
            unlocked = sum(int(c.get("NumAwarded") or 0) for c in ra.completion)
            self._numbers(s, y, ra.profile, unlocked, played)
            y += 104
        # ---- games you played last, then the ones you finished
        rows = self._recent()
        gfx.blit_text(s, "Recently played", (MARGIN, y + 10), 20, gfx.TEXT, True, anchor="midleft")
        if not rows:
            gfx.blit_text(s, "Games you start from RetroHome show up here", (MARGIN, y + 48), 17, gfx.TEXT_DIM)
        for i, (game, gid, _, _) in enumerate(rows[:self._fits(TILE)]):
            r = pygame.Rect(MARGIN + i * (TILE + 16), y + 32, TILE, TILE)
            on = not self.shelf and i == self.sel
            if game:
                s.blit(tile_surface(self.app, game, TILE, 14), r)
            else:
                gfx.card(s, r, radius=14)
            if on:
                focus(r, 14)
                gfx.blit_text(s, game.display_title if game else gid.split("/", 1)[-1], (r.x, r.bottom + 12), 16,
                              gfx.TEXT, max_w=gfx.W - MARGIN - r.x)
            zone(r, lambda i=i: self._tap_tile(0, i))
        y += 32 + TILE + 50
        items = self._trophies()
        mythic = sum(1 for t in items if t[0] == AWARD_MYTHIC)
        head = gfx.blit_text(s, "Trophy case", (MARGIN, y + 10), 20, gfx.TEXT, True, anchor="midleft")
        count = ", ".join(f"{n} {name}" for n, name in ((mythic, "Mythic"), (len(items) - mythic, "Platinum")) if n)
        gfx.blit_text(s, count or "Beat a game to earn your first Platinum", (head.right + 16, y + 11), 16,
                      gfx.TEXT_DIM, anchor="midleft")
        for i, (award, _, c) in enumerate(items[:self._fits(SHELF)]):
            r = pygame.Rect(MARGIN + i * (SHELF + 16), y + 32, SHELF, SHELF)
            draw_icon_slot(s, r, url_image(self.app, media_url(c.get("ImageIcon", "")), SHELF, radius=12), 12)
            gfx.award_emblem(s, (r.right - 6, r.y + 6), award, 26)
            if self.shelf and i == self.trophy:
                focus(r, 12)
                gfx.blit_text(s, c.get("Title", ""), (r.x, r.bottom + 10), 16, gfx.TEXT, max_w=gfx.W - MARGIN - r.x)
            zone(r, lambda i=i: self._tap_tile(1, i))

    @staticmethod
    def _fits(size):
        return max(1, (gfx.W - 2 * MARGIN + 16) // (size + 16))

    def _tap_tile(self, shelf, i):
        here = self.shelf == bool(shelf) and i == (self.trophy if shelf else self.sel)
        self.shelf = bool(shelf)
        if shelf:
            self.trophy = i
        else:
            self.sel = i
        if here:
            self.app.act("a")

    def _numbers(self, s, y, prof, unlocked, played):
        """Points, RetroPoints, achievements, site rank and time played, a card each."""
        rank = prof.get("Rank")
        numbers = [(fmt_int(prof.get("TotalPoints") or 0), "Points"),
                   (fmt_int(prof.get("TotalTruePoints") or 0), "RetroPoints"), (fmt_int(unlocked), "Achievements"),
                   (f"#{fmt_int(rank)}" if rank else "-", "Site rank"), (fmt_hours(played), "Played")]
        if int(prof.get("TotalSoftcorePoints") or 0) > int(prof.get("TotalPoints") or 0):   # mostly plays softcore
            numbers[0] = (fmt_int(prof["TotalSoftcorePoints"]), "Softcore points")
        w = (gfx.W - 2 * MARGIN - 4 * 14) / 5
        for i, (val, label) in enumerate(numbers):
            r = pygame.Rect(round(MARGIN + i * (w + 14)), y, round(w), 80)
            gfx.card(s, r, radius=14)
            gfx.blit_text(s, val, (r.x + 20, r.y + 12), 26, gfx.TEXT, True, max_w=r.w - 30)
            gfx.blit_text(s, label, (r.x + 20, r.y + 48), 15, gfx.TEXT_DIM, max_w=r.w - 30)

    # ------------------------------------------------------------ rows
    def _game_row(self, s, r, game, gid, e, c=None):
        ts = r.h - 12
        if game:
            s.blit(tile_surface(self.app, game, ts, 8), (r.x + 6, r.y + 6))
            title, system = game.display_title, game.system.label
        elif c:     # a RetroAchievements game that isn't in your library
            icon = url_image(self.app, media_url(c.get("ImageIcon", "")), ts, radius=8)
            draw_icon_slot(s, (r.x + 6, r.y + 6, ts, ts), icon, 8)
            title, system = c.get("Title", ""), c.get("ConsoleName", "")
        else:
            draw_icon_slot(s, (r.x + 6, r.y + 6, ts, ts), None, 8)
            title, system = gid.split("/", 1)[-1], gid.split("/", 1)[0]
        info = self._achievements_of(game, c)
        right, mid = r.right - 20, r.centery
        secs = e.get("playtime", 0)
        gfx.blit_text(s, fmt_hours(secs) if secs else "", (right, mid), 18, gfx.TEXT, True, anchor="midright")
        right -= 110
        if info and info[1]:
            got, tot, award = info
            if award:
                gfx.award_emblem(s, (right - 14, mid), award, 26)
            gfx.blit_text(s, f"{got}/{tot}", (right - 44, mid), 18, gfx.TEXT if got else gfx.TEXT_FAINT, True,
                          anchor="midright")
        tx = r.x + ts + 22
        text_w = right - 130 - tx
        gfx.blit_text(s, title, (tx, mid - 21), 18, gfx.TEXT, True, max_w=text_w)
        when = ago(e["last"]) if e.get("last") else ""
        gfx.blit_text(s, ", ".join(x for x in (system, when) if x), (tx, mid + 2), 15, gfx.TEXT_DIM, max_w=text_w)

    def _played_tab(self, s):
        rows = self._played()
        if not rows:
            gfx.blit_text(s, "Play something! Time is recorded from launch until the emulator closes.",
                          (MARGIN, LIST_Y + 10), 18, gfx.TEXT_FAINT)
            return
        for i, r in list_rows(self, s, len(rows), LIST_Y, 74):
            game, gid, e, c = rows[i]
            self._game_row(s, r, game, gid, e, c=c)

    def _trophy_case(self, s):
        items = self._trophies()
        if not items:
            gfx.blit_text(s, "Beat a game to earn your first Platinum.", (MARGIN, LIST_Y + 10), 20, gfx.TEXT_FAINT)
            return
        for i, r in list_rows(self, s, len(items), LIST_Y, 82):
            award, date, c = items[i]
            icon = url_image(self.app, media_url(c.get("ImageIcon", "")), 56, radius=8)
            draw_icon_slot(s, (r.x + 7, r.y + 7, 56, 56), icon, 8)
            gfx.blit_text(s, c.get("Title", ""), (r.x + 80, r.y + 10), 20, gfx.TEXT, True, max_w=r.w - 420)
            gfx.blit_text(s, c.get("ConsoleName") or "", (r.x + 80, r.y + 38), 15, gfx.TEXT_DIM)
            info = AWARD_INFO[award]
            gfx.award_emblem(s, (r.right - 200, r.centery), award, 36)
            gfx.blit_text(s, info["name"], (r.right - 176, r.y + 14), 19, gfx.TEXT, True)
            gfx.blit_text(s, day(date), (r.right - 176, r.y + 40), 14, gfx.TEXT_FAINT)

    def _friends_tab(self, s):
        fr = self.app.friends
        if not self.app.ra.enabled:
            gfx.blit_text(s, "Sign in to RetroAchievements in Settings to see your friends.", (MARGIN, LIST_Y + 10), 20,
                          gfx.TEXT_FAINT)
            return
        if not fr.loaded:
            gfx.blit_text(s, fr.error or "Loading…", (MARGIN, LIST_Y + 110), 18,
                          gfx.RED if fr.error else gfx.TEXT_FAINT)
        for i, r in list_rows(self, s, len(fr.list) + 1, LIST_Y, 86):
            if i == 0:
                gfx.rrect(s, (255, 255, 255, 24), (r.x + 9, r.y + 9, 56, 56), 28)
                gfx.blit_text(s, "+", (r.x + 37, r.y + 35), 34, gfx.TEXT, True, anchor="center")
                gfx.blit_text(s, "Add a friend", (r.x + 84, r.y + 12), 20, gfx.TEXT, True)
                gfx.blit_text(s, "Anyone you follow on RetroAchievements",
                              (r.x + 84, r.y + 40), 15, gfx.TEXT_DIM, max_w=r.w - 110)
                continue
            self._friend_row(s, r, fr.list[i - 1])
        if fr.loaded and not fr.list:
            gfx.blit_text(s, "You're not following anyone yet.", (MARGIN, LIST_Y + 110), 18, gfx.TEXT_FAINT)

    def _friend_row(self, s, r, f):
        av = url_image(self.app, f["pic"], 56, circle=True)
        draw_icon_slot(s, (r.x + 9, r.y + 9, 56, 56), av, 28)
        if f["playing"]:
            online_dot(s, (r.x + 58, r.y + 58), 7)
        tx = r.x + 84
        icon_w = 64 if f["game"] else 0
        gfx.blit_text(s, f["user"], (tx, r.y + 14), 20, gfx.TEXT, True, max_w=360)
        line_w = r.right - tx - icon_w - 40
        if f["playing"]:        # what they're doing right now, if the game says
            what = f["presence"] if f["presence"] and f["presence"] != f["game"] else ""
            line = f"Playing {f['game']}" + (f": {what}" if what else "") if f["game"] else "Playing now"
        elif f["game"]:
            line = f"{f['game']}, {ago(f['last'])}" if f["last"] else f["game"]
        else:
            line = "Hasn't played anything yet"
        gfx.blit_text(s, line, (tx, r.y + 42), 16, gfx.TEXT if f["playing"] else gfx.TEXT_DIM, max_w=line_w)
        if f["game"]:
            icon = url_image(self.app, f["icon"], 56, radius=8)
            draw_icon_slot(s, (r.right - 9 - 56, r.y + 9, 56, 56), icon, 8)

    def hints(self):
        h = []
        if self.tab == FRIENDS:
            fl = self.app.friends.list
            if self.sel == 0:
                h = [("a", "Add friend")]
            elif self.sel - 1 < len(fl) and fl[self.sel - 1]["game_id"]:
                h = [("a", "Their game"), ("x", "Play it")]
        elif self.tab in (0, 1) and self._rows():
            rows = self._rows()
            game = rows[min(self.sel, len(rows) - 1)][0]
            h = [("a", "Achievements")] + ([("x", "Play")] if game and not self.shelf else [])
        elif self.tab == 2:
            h = [("a", "Achievements")]
        return [*h, ("lb", ""), ("rb", "Tabs"), ("y", "Refresh"), ("b", "Back")]

