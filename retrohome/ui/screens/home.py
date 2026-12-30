"""Console-style home screen: tabs, the row of games, and what's drawn behind them. The panels below
the row (game info, about, cards, XP bar) are in home_panels.py."""
import time

import pygame

from ...retroach import media_url
from .. import gfx
from ..screen import Screen
from .achievements import Achievements
from .common import draw_icon_slot, fmt_int, tile_surface, url_image
from .home_panels import CARDS, ROW_X, draw_about, draw_cards, draw_game_info, draw_xp_bar
from .library_grid import LibraryGrid
from .newsets import NewSetsScreen
from .profile import FRIENDS, Profile
from .ralib import ConsoleList
from .settings import Settings
from .setup import RASetup
from .tracker import Tracker
from .users import avatar

TILE, BIG, GAP = 126, 184, 18
ROW_Y = 92
SHOT_SECS = 7.0         # how long each background screenshot stays
SETTLE = 0.35           # rest on a game this long before anything is fetched for it


class Home(Screen):
    def __init__(self, app):
        super().__init__(app)
        self.cats = []
        self.cat_i = 0
        self.sel = {}           # cat key -> index
        self.focus = "row"      # chips | profile | row | tracker
        self.track_i = 0
        self.cam = 0.0
        self.chip_cam = 0.0
        self.lib_version = -1
        self.hero = None        # (path, surface): the picture behind everything
        self.hero_prev = None
        self.hero_fade = 1.0
        self.last_ra_poll = time.time()
        self.shot_t, self.shot_i = 0.0, 0       # screenshot slideshow of the selected game
        self.on_game = None     # id of the selected game...
        self.rest = 0.0         # ...and how long it has been selected

    # ------------------------------------------------------------ data
    def _sync(self):
        lib = self.app.library
        key = (lib.version, self.app.ra.enabled, self.app.only_ra)
        if key == self.lib_version:
            return
        cur_key = self.cats[self.cat_i][0] if self.cats else "home"
        cur_game = self.cur_game()
        self.cats = lib.categories(self.app.only_ra)
        if self.app.ra.enabled:
            # the RA Library tab is always there, even with an empty library, so you can get games
            if not self.cats:
                self.cats = [("home", "Home", [])]
            self.cats.insert(1, ("ralib", "RA Library", []))
        self.lib_version = key
        keys = [c[0] for c in self.cats]
        self.cat_i = keys.index(cur_key) if cur_key in keys else 0
        if cur_game:
            games = self.cats[self.cat_i][2]
            for i, g in enumerate(games):
                if g.id == cur_game.id:
                    self.sel[cur_key] = i
                    break

    @property
    def games(self):
        return self.cats[self.cat_i][2] if self.cats else []

    @property
    def idx(self):
        key = self.cats[self.cat_i][0] if self.cats else "home"
        return min(self.sel.get(key, 0), len(self.games))   # == len -> "Library" tile

    @idx.setter
    def idx(self, v):
        key = self.cats[self.cat_i][0] if self.cats else "home"
        self.sel[key] = v

    def cur_game(self):
        g = self.games
        i = self.idx
        return g[i] if g and i < len(g) else None

    # ------------------------------------------------------------ input
    def on_action(self, a):
        if not self.cats:
            if a == "start":
                self._settings()
            elif a == "y":
                self.app.rescan()
            return
        n = len(self.games) + 1  # + Library tile
        if a in ("lb", "rb"):
            self.cat_i = (self.cat_i + (1 if a == "rb" else -1)) % len(self.cats)
            self.cam = max(0, self.idx - 2) * (TILE + GAP)
            return
        if a == "start":
            self._settings()
            return
        if a == "select":
            self._open_grid()
            return
        if self.focus == "chips":
            if a == "left":
                self.cat_i = (self.cat_i - 1) % len(self.cats)
            elif a == "right":
                if self.cat_i == len(self.cats) - 1:
                    self.focus = "profile"          # past the last tab: your profile
                else:
                    self.cat_i += 1
            elif a in ("down", "a"):
                self.focus = "row"
        elif self.focus == "profile":
            if a == "left":
                self.focus = "chips"
            elif a == "down":
                self.focus = "row"
            elif a == "a":
                self.app.push(Profile(self.app))
        elif self.focus == "row":
            if a == "left":
                self.idx = max(0, self.idx - 1)
            elif a == "right":
                self.idx = min(n - 1, self.idx + 1)
            elif a == "up":
                self.focus = "chips"
            elif a == "down":
                self.focus = "tracker"
            elif a == "a":
                g = self.cur_game()
                if g:
                    self.app.launch(g)
                    return
                if not self.games and self._ralib_index() is not None:
                    self.cat_i = self._ralib_index()        # nothing here yet: go and get some games
                self._open_grid()
            elif a == "y":
                g = self.cur_game()
                if g:
                    self._open_achievements(g)
                elif not self.app.library.all:
                    self.app.rescan()
                    self.app.toast("Rescanning…")
            elif a == "x":
                g = self.cur_game()
                if g:
                    self.app.config.toggle_fav(g.id)
                    self.app.toast(("Added to" if self.app.config.is_fav(g.id) else "Removed from") + " Favourites")
                    self.app.library.version += 1
        elif self.focus == "tracker":
            if a == "left":
                self.track_i = max(0, self.track_i - 1)
            elif a == "right":
                self.track_i = min(len(CARDS) - 1, self.track_i + 1)
            elif a == "up":
                self.focus = "row"
            elif a == "a":
                self._open_tracker()
            elif a == "y":
                self.app.ra.refresh(force=True)
                self.app.toast("Refreshing achievements…")

    def _settings(self):
        self.app.push(Settings(self.app))

    def _ralib_index(self):
        keys = [c[0] for c in self.cats]
        return keys.index("ralib") if "ralib" in keys else None

    @property
    def on_ralib(self):
        return bool(self.cats) and self.cats[self.cat_i][0] == "ralib"

    def _open_grid(self):
        if self.on_ralib:
            self.app.push(ConsoleList(self.app))
            return
        self.app.push(LibraryGrid(self.app, self.cats[self.cat_i][0] if self.cats else "home",
                                  on_pick=self._picked_from_grid))

    def _picked_from_grid(self, cat, game):
        keys = [c[0] for c in self.cats]
        self.cat_i = keys.index(cat) if isinstance(cat, str) and cat in keys else 0
        for i, g in enumerate(self.games):
            if g.id == game.id:
                self.idx = i
                break
        self.focus = "row"

    def _open_achievements(self, game):
        if not self.app.ra.enabled:
            self.app.push(RASetup(self.app))
            return
        if not game.ra_game_id:
            msg = ("Still matching your library with RetroAchievements…" if self.app.ra.matching
                   else "RetroAchievements has no achievement set that matches this ROM. "
                        "Sets usually need specific ROM versions (No-Intro / Redump).")
            self.app.dialog(game.display_title, msg)
            return
        self.app.push(Achievements(self.app, game))

    def _open_tracker(self):
        if not self.app.ra.enabled:
            self.app.push(RASetup(self.app))
            return
        if self.track_i == 0:
            self.app.push(Tracker(self.app, tab=1, on_pick=self._picked_from_grid))
        elif self.track_i == 1:
            self.app.push(NewSetsScreen(self.app))
        else:
            self.app.push(Profile(self.app, tab=FRIENDS))
            self.app.friends.refresh(every=30)

    def on_resume(self):
        self._sync()

    def update(self, dt):
        self._sync()
        target = max(0, self.idx - 2) * (TILE + GAP)
        self.cam += (target - self.cam) * min(1, dt * 14)
        self.hero_fade = min(1.0, self.hero_fade + dt * 2.0)
        g = self.cur_game()
        if (g and g.id) != self.on_game:
            self.on_game, self.rest, self.shot_t, self.shot_i = g and g.id, 0.0, 0.0, 0
        self.rest += dt
        self.shot_t += dt
        if self.shot_t > SHOT_SECS:
            self.shot_t = 0.0
            self.shot_i += 1
        ra = self.app.ra
        if ra.enabled:
            if g and self.settled:
                ra.game_progress(g.ra_game_id)      # fetches it if needed
                ra.game_times(g.ra_game_id)
            if time.time() - self.last_ra_poll > 300:
                self.last_ra_poll = time.time()
                ra.refresh()
            self.app.friends.refresh(every=180)
            self.app.new_sets.refresh()

    @property
    def settled(self):
        """The player has stopped on this game, rather than scrolling past it."""
        return self.rest > SETTLE

    # ------------------------------------------------------------ drawing
    def draw(self, s):
        self._draw_hero(s)
        self._draw_chips(s)
        self._draw_topright(s)
        if not self.cats or (not self.games and not self.on_ralib):
            self._draw_empty(s)
            return
        self._draw_row(s)
        g = self.cur_game()
        if g:
            draw_game_info(self.app, s, g, self.focus == "row")
            draw_about(self.app, s, g)
        draw_cards(self.app, s, self.track_i if self.focus == "tracker" else None)
        status = self.app.library.scan_status or self.app.ra.match_status
        if status:
            gfx.blit_text(s, status, (ROW_X, gfx.H - 20), 15, gfx.TEXT_FAINT, anchor="midleft",
                          max_w=max(100, self.app.hints_left(self.hints()) - 40 - ROW_X))
        else:
            # the same length whatever is selected: leave room for the widest prompts shown here
            draw_xp_bar(self.app, s, min(self.app.hints_left(h) for h in (self.hints(), *self.PROMPTS.values())) - 30)

    def _hero_picture(self, g):
        """(path, blur) of the background: rotating screenshots, else blurred box art."""
        art = self.app.artwork
        if not g or not art:
            return None, 0
        shots = art.screenshots(g) if self.app.config["screenshot_backgrounds"] and self.settled else []
        if shots:
            return shots[self.shot_i % len(shots)], 3
        return art.get(g), 16

    def _shade(self):
        """Darkens the background towards the bottom and the left, where the text is."""
        def make():
            shade = gfx.vgradient((gfx.W, gfx.H), (4, 8, 20, 130), (4, 8, 20, 245))
            shade.blit(gfx.hgradient((gfx.W, gfx.H), (4, 8, 20, 170), (4, 8, 20, 10)), (0, 0))
            return shade
        return self.app.images.once(("home_shade", gfx.W, gfx.H), make)

    def _backdrop(self, im, blur):
        """A picture blurred and darkened, ready to be drawn as it is."""
        out = gfx.layer((gfx.W, gfx.H), alpha=False)
        out.fill(gfx.BG)
        out.blit(gfx.blur(gfx.cover(im, gfx.W, gfx.H), blur), (0, 0))
        out.blit(self._shade(), (0, 0))
        return gfx.opaque(out)

    def _draw_hero(self, s):
        if self.hero and self.hero[1].real.get_size() != s.real.get_size():
            self.hero = self.hero_prev = None     # window/screen shape changed
        path, blur = self._hero_picture(self.cur_game())
        current = self.hero[0] if self.hero else None
        if path and path != current:
            surf = self.app.images.derive(("hero", gfx.W, gfx.H, blur), path, lambda im: self._backdrop(im, blur))
            if surf:            # else: not decoded yet, try again next frame
                self.hero_prev, self.hero, self.hero_fade = self.hero, (path, surf), 0.0
        elif not path and current and self.settled:
            self.hero_prev, self.hero, self.hero_fade = self.hero, None, 0.0
        old = self.hero_prev[1] if self.hero_prev and self.hero_fade < 1 else None
        new = self.hero[1] if self.hero else None
        if new is None or (old is None and self.hero_fade < 1):
            s.blit(self._shade(), (0, 0))
        if old:
            s.blit(old, (0, 0))
        if new:
            new.set_alpha(int(255 * self.hero_fade) if self.hero_fade < 1 else None)
            s.blit(new, (0, 0))

    def _draw_chips(self, s):
        cats = self.cats or [("home", "Home", [])]
        widths = [gfx.measure(label, 18, True)[0] + 32 for _, label, _ in cats]
        left, limit = 60, self._topright_layout()[0].x - 30
        sel = min(self.cat_i, len(cats) - 1)
        end = left + sum(widths[:sel + 1]) + 10 * sel       # right edge of the chosen tab
        self.chip_cam += (max(0, end - limit) - self.chip_cam) * 0.25
        s.set_clip((40, 0, limit - 30, 80))
        x = left - self.chip_cam
        for i, (_, label, _) in enumerate(cats):
            r = pygame.Rect(x, 28, widths[i], 38)
            x += widths[i] + 10
            if r.right < 0 or r.x > gfx.W:
                continue
            col = gfx.TEXT_DIM
            if i == sel:
                on = self.focus == "chips"
                gfx.rrect(s, gfx.TEXT if on else (255, 255, 255, 60), r, 19)
                col = gfx.INK if on else gfx.TEXT
            gfx.blit_text(s, label, r.center, 18, col, True, anchor="center")
        s.set_clip(None)

    def _topright_layout(self):
        """Right-hand block: [avatar name · pts] [clock]. Returns (profile rect, clock x, name)."""
        ra = self.app.ra
        name = (ra.profile or {}).get("User") or self.app.config["name"] or ""
        text_w = gfx.measure(name, 17, True)[0]
        if ra.profile:
            text_w = max(text_w, gfx.measure(f"{fmt_int(ra.profile.get('TotalPoints', 0))} pts", 14, True)[0])
        w = 8 + 36 + 10 + text_w + 16
        right = gfx.W - 40 - gfx.measure("00:00", 22, True)[0] - 22
        return pygame.Rect(right - w, 24, w, 46), gfx.W - 40, name

    def _draw_topright(self, s):
        rect, clock_x, name = self._topright_layout()
        gfx.blit_text(s, time.strftime("%H:%M"), (clock_x, 47), 22, gfx.TEXT, True, anchor="midright")
        focused = self.focus == "profile"
        gfx.rrect(s, (255, 255, 255, 46) if focused else (255, 255, 255, 14), rect, 23)
        if focused:
            gfx.glow_border(s, rect, 23, self.app.t)
        p = self.app.ra.profile
        x = rect.x + 8
        if p:
            draw_icon_slot(s, (x, rect.y + 5, 36, 36),
                           url_image(self.app, media_url(p.get("UserPic", "")), 36, circle=True), 18)
            gfx.blit_text(s, name, (x + 46, rect.y + 4), 17, gfx.TEXT, True)
            gfx.blit_text(s, f"{fmt_int(p.get('TotalPoints', 0))} pts", (x + 46, rect.y + 25), 14, gfx.GOLD, True)
        else:
            avatar(self.app, s, self.app.config.profile, (x + 18, rect.centery), 36)
            gfx.blit_text(s, name, (x + 46, rect.centery), 17, gfx.TEXT, True, anchor="midleft")

    def _draw_empty(self, s):
        lib = self.app.library
        if lib.scanning:
            gfx.blit_text(s, lib.scan_status or "Scanning your games…", (gfx.W // 2, gfx.H // 2), 26, gfx.TEXT,
                          anchor="center")
            return
        if lib.all and self.app.only_ra:
            ra = self.app.ra
            cy = gfx.H // 2
            if ra.matching or not ra.last_refresh:
                gfx.blit_text(s, "Finding your games that have achievements…", (gfx.W // 2, cy - 20), 28,
                              gfx.TEXT, True, anchor="center")
                gfx.blit_text(s, ra.match_status, (gfx.W // 2, cy + 20), 18, gfx.TEXT_DIM, anchor="center")
            else:
                gfx.blit_text(s, f"None of your {len(lib.all)} games matched a RetroAchievements set",
                              (gfx.W // 2, cy - 40), 28, gfx.TEXT, True, anchor="center", max_w=gfx.W - 120)
                gfx.blit_text(s, "Sets need specific ROM versions - check a game's Supported files in the RA Library "
                                 "(RB), or turn on Settings > Show games without achievements.",
                              (gfx.W // 2, cy + 6), 18, gfx.TEXT_DIM, anchor="center", max_w=gfx.W - 120)
            return
        if self._ralib_index() is not None:
            cx, cy = gfx.W // 2, gfx.H // 2 - 40
            gfx.blit_text(s, "No games yet", (cx, cy - 90), 36, gfx.TEXT, True, anchor="center")
            y = cy - 40
            for ln in gfx.wrap("Browse every game that has achievements and download one - it's unpacked "
                               "into the right folder automatically.", 20, 760, max_lines=3):
                gfx.blit_text(s, ln, (cx, y), 20, gfx.TEXT_DIM, anchor="center")
                y += 28
            btn = pygame.Rect(0, 0, 300, 54)
            btn.center = (cx, y + 44)
            gfx.rrect(s, gfx.TEXT, btn, 27)
            gfx.glow_border(s, btn, 27, self.app.t)
            gfx.blit_text(s, "Open RA Library", btn.center, 21, gfx.INK, True, anchor="center")
            folder = self.app.config["rom_dir"]
            y = btn.bottom + 34
            for ln in gfx.wrap(f"Already have games? Copy them into the console folders in {folder}, "
                               "then press Y to rescan.", 15, 760, max_lines=3):
                gfx.blit_text(s, ln, (cx, y), 15, gfx.TEXT_FAINT, anchor="center")
                y += 21
            return
        gfx.blit_text(s, "No games found yet", (gfx.W // 2, gfx.H // 2 - 50), 34, gfx.TEXT, True, anchor="center")
        gfx.blit_text(s, f"Put your ROMs in the system folders inside {self.app.config['rom_dir']}",
                      (gfx.W // 2, gfx.H // 2), 20, gfx.TEXT_DIM, anchor="center", max_w=1100)
        gfx.blit_text(s, "e.g. roms/snes, roms/gba, roms/psx - then press Y to rescan.",
                      (gfx.W // 2, gfx.H // 2 + 32), 20, gfx.TEXT_DIM, anchor="center")

    PROMPTS = {"tracker": [("a", "Open"), ("y", "Refresh"), ("start", "Settings")],
               "chips": [("a", "Choose"), ("select", "Library"), ("start", "Settings")],
               "profile": [("a", "Open profile"), ("start", "Settings")],
               "row": [("select", "Library"), ("start", "Settings")]}    # a game's own prompts are next to Play

    def hints(self):
        if not self.cats:
            return [("y", "Rescan"), ("start", "Settings")]
        if self.focus != "row" or self.cur_game():
            return self.PROMPTS[self.focus]
        if not self.games and not self.on_ralib and self._ralib_index() is not None:
            return [("a", "Open RA Library"), ("y", "Rescan"), ("rb", "Next"), ("start", "Settings")]
        return [("a", "Browse RetroAchievements" if self.on_ralib else "Open Library"), ("lb", "Prev"),
                ("rb", "Next"), ("start", "Settings")]

    def _draw_row(self, s):
        games = self.games
        sel = self.idx
        first = max(0, int(self.cam // (TILE + GAP)) - 1)
        last = min(len(games), first + gfx.W // (TILE + GAP) + 2)
        for i in range(first, last + 1):
            x = ROW_X + i * (TILE + GAP) + (BIG - TILE if i > sel else 0) - self.cam
            if x > gfx.W:
                break
            size = BIG if i == sel else TILE
            if x + size < 0:
                continue
            r = pygame.Rect(int(x), ROW_Y, size, size)
            if i == len(games) and self.on_ralib:
                self._draw_ralib_card(s, r, i == sel)
            elif i == len(games):
                gfx.rrect(s, (255, 255, 255, 34), r, 14)
                cx, cy = r.center
                q = size // 6
                for ox in (-q - 4, 4):
                    for oy in (-q - 4, 4):
                        gfx.rrect(s, gfx.TEXT, (cx + ox, cy + oy, q, q), 4)
                if i == sel:
                    gfx.blit_text(s, "Game Library", (r.x, r.bottom + 14), 22, gfx.TEXT, True)
                    gfx.blit_text(s, f"{len(games)} games in {self.cats[self.cat_i][1]}", (r.x, r.bottom + 44),
                                  17, gfx.TEXT_DIM)
            else:
                g = games[i]
                if i == sel:
                    gfx.rrect(s, (0, 0, 0, 110), (r.x - 10, r.y + 4, size + 20, size + 20), 22)
                s.blit(tile_surface(self.app, g, size), r)
                if self.app.config.is_fav(g.id):
                    gfx.disc(s, gfx.GOLD, (r.right - 14, r.y + 14), 6)
                award = self.app.ra.award_for(g)
                if award:
                    gfx.award_emblem(s, (r.x + 18, r.bottom - 18), award, 26 if i != sel else 32, self.app.t)
            if i == sel and self.focus == "row":
                gfx.glow_border(s, r, 14, self.app.t)

    def _draw_ralib_card(self, s, r, sel):
        gfx.rrect(s, gfx.ACCENT, r, 14)
        cx, cy = r.center
        gfx.award_emblem(s, (cx, cy - 8), "platinum", r.w // 2, self.app.t)
        gfx.blit_text(s, "RA", (cx, r.bottom - 22), r.w // 7, gfx.TEXT, True, anchor="center")
        if sel:
            gfx.blit_text(s, "RetroAchievements Library", (r.x, r.bottom + 14), 26, gfx.TEXT, True)
            gfx.blit_text(s, "Every console and every game with achievements. Pick one to open it in the "
                             "built-in browser; downloads are unpacked into the right roms folder.",
                          (r.x, r.bottom + 50), 17, gfx.TEXT_DIM, max_w=gfx.W - 2 * r.x)
            gfx.blit_text(s, "Only download games you're allowed to - e.g. your own dumps, homebrew or freeware.",
                          (r.x, r.bottom + 76), 15, gfx.TEXT_FAINT, max_w=gfx.W - 2 * r.x)
