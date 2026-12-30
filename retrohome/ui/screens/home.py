"""The home screen. Game art fills it; your games stand in a row like boxes on a shelf, each in the shape
its box really had; everything else keeps out of the way. What's written over the
art, the cards and the XP bar are in home_panels.py."""
import time

import pygame

from ...retroach import media_url
from .. import gfx, icons
from ..screen import Screen
from ..widgets import focus, zone
from .achievements import Achievements
from .common import battery, box_surface, draw_icon_slot, url_image
from .home_panels import CARDS, ROW_X, TITLE_Y, card_rect, draw_cards, draw_game_info, draw_xp_bar
from .library_grid import LibraryGrid
from .newsets import NewSetsScreen
from .profile import FRIENDS, Profile
from .ralib import ConsoleList
from .settings import Settings
from .setup import RASetup
from .tracker import Tracker
from .users import avatar

TALL, SHORT, GAP = 244, 206, 20      # height of the selected box and the others; space between them
SHOT_SECS = 7.0         # how long each background screenshot stays
SETTLE = 0.35           # rest on a game this long before anything is fetched for it


class Home(Screen):
    quick_menu = True

    def __init__(self, app):
        super().__init__(app)
        self.cats = []
        self.cat_i = 0
        self.sel = {}           # cat key -> index
        self.focus = "row"      # from the top down: bar | tabs | row | cards
        self.bar_i = 0
        self.track_i = 0
        self.pos = 0.0          # which box is in front (between two while the shelf slides)
        self.tab_cam = 0.0      # how far the tabs are scrolled
        self.view = None        # canvas size the backdrop was made for
        self.lib_version = -1
        self.hero = None        # (path, surface): the picture behind everything
        self.hero_prev = None
        self.hero_fade = 1.0
        self.colors = {}        # picture -> the colour it lights the room in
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
            if a == "y":
                self.app.rescan()
            return
        n = len(self.games) + 1  # + Library tile
        if a in ("lb", "rb"):
            self.cat_i = (self.cat_i + (1 if a == "rb" else -1)) % len(self.cats)
            self._snap()
            return
        if a == "select":
            self._open_grid()
            return
        if self.focus == "tabs":
            if a == "left":
                self.cat_i = (self.cat_i - 1) % len(self.cats)
                self._snap()
            elif a == "right" and self.cat_i < len(self.cats) - 1:
                self.cat_i += 1
                self._snap()
            elif a in ("right", "up"):              # past the last tab, or up: the bar, on your profile
                self.focus, self.bar_i = "bar", 0
            elif a in ("down", "a"):
                self.focus = "row"
        elif self.focus == "bar":
            if a in ("left", "right"):
                self.bar_i = max(0, min(len(self.shortcuts) - 1, self.bar_i + (1 if a == "right" else -1)))
            elif a in ("down", "b"):
                self.focus = "tabs"
            elif a == "a":
                self.shortcuts[self.bar_i][2]()
        elif self.focus == "row":
            if a == "left":
                self.idx = max(0, self.idx - 1)
            elif a == "right":
                self.idx = min(n - 1, self.idx + 1)
            elif a == "up":
                self.focus = "tabs"
            elif a == "down":
                self.focus = "cards"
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
        elif self.focus == "cards":
            if a in ("left", "right"):
                self.track_i = max(0, min(len(CARDS) - 1, self.track_i + (1 if a == "right" else -1)))
            elif a == "up":
                self.focus = "row"
            elif a == "a":
                self._open_tracker()
            elif a == "y":
                self.app.ra.refresh(force=True)
                self.app.toast("Refreshing achievements…")

    @property
    def shortcuts(self):
        """The bar: [(name, icon or None, what it does)]. Your profile comes first."""
        app = self.app
        out = [("Profile", None, lambda: app.push(Profile(app))),
               ("Game library", icons.library, self._open_every_game)]
        if app.ra.enabled:
            out += [("RetroAchievements library", icons.trophy, lambda: app.push(ConsoleList(app))),
                    ("Search for games", icons.search, lambda: app.push(ConsoleList(app, search=True)))]
        return [*out, ("Settings", icons.gear, lambda: app.push(Settings(app)))]

    def _open_every_game(self):
        self.app.push(LibraryGrid(self.app, on_pick=self._picked_from_grid))

    def _snap(self):
        """Another tab: show its row in place instead of sliding there."""
        self.pos = float(self.idx)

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
        f = min(1, dt * 16) if self.app.config["animations"] else 1
        self.pos += (self.idx - self.pos) * f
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
        self._draw_tabs(s)
        self._draw_bar(s)
        if not self.cats or (not self.games and not self.on_ralib):
            self._draw_empty(s)
            return
        self._draw_row(s)
        g = self.cur_game()
        if g:
            draw_game_info(self.app, s, g, self.focus == "row")
        draw_cards(self.app, s, self.track_i if self.focus == "cards" else None, self._tap_card)
        status = self.app.library.scan_status or self.app.ra.match_status
        if status:
            gfx.blit_text(s, status, (ROW_X, gfx.H - 20), 15, gfx.TEXT_FAINT, anchor="midleft",
                          max_w=max(100, self.app.hints_left(self.hints()) - 40 - ROW_X))
        else:
            # the same length whatever is selected: leave room for the widest prompts shown here
            draw_xp_bar(self.app, s, min(self.app.hints_left(h) for h in self.PROMPTS.values()) - 30)

    def _tap_card(self, i):
        self.focus, self.track_i = "cards", i
        self.app.act("a")

    def _hero_picture(self, g):
        """(path, is it a screenshot) of the background: rotating screenshots, else blurred box art."""
        art = self.app.artwork
        if not g or not art:
            return None, False
        shots = art.screenshots(g) if self.app.config["screenshot_backgrounds"] and self.settled else []
        if shots:
            return shots[self.shot_i % len(shots)], True
        return art.get(g), False

    def _shade(self):
        """Darkens the picture where text goes: the left, the bottom, and a little everywhere."""
        def make():
            shade = gfx.vgradient((gfx.W, gfx.H), (11, 11, 13, 0), (11, 11, 13, 245))
            shade.blit(gfx.hgradient((gfx.W, gfx.H), (11, 11, 13, 215), (11, 11, 13, 0)), (0, 0))
            return shade
        return self.app.images.once(("home_shade", gfx.W, gfx.H), make)

    def _backdrop(self, path, im, shot):
        """A picture made ready to sit behind everything, and the colour it gives the room."""
        self.colors[path] = gfx.vivid(im)
        out = gfx.layer((gfx.W, gfx.H), alpha=False)
        out.fill(gfx.BG)
        out.blit(gfx.pixels(im, gfx.W, gfx.H) if shot else gfx.blur(gfx.cover(im, gfx.W, gfx.H), 16), (0, 0))
        out.blit(self._shade(), (0, 0))
        return gfx.opaque(out)

    def _draw_hero(self, s):
        view = (gfx.W, gfx.H, gfx.K)
        if view != self.view:           # window or screen shape changed
            self.view, self.hero, self.hero_prev = view, None, None
        path, shot = self._hero_picture(self.cur_game())
        current = self.hero[0] if self.hero else None
        if path and path != current:
            surf = self.app.images.derive(("hero", gfx.W, gfx.H), path, lambda im: self._backdrop(path, im, shot))
            if surf:            # else: not decoded yet, try again next frame
                self.hero_prev, self.hero, self.hero_fade = self.hero, (path, surf), 0.0
        elif not path and current and self.settled:
            self.hero_prev, self.hero, self.hero_fade = self.hero, None, 0.0
        self.app.room = self.colors.get(self.hero[0], gfx.DEFAULT_ROOM) if self.hero else gfx.DEFAULT_ROOM
        new = self.hero[1] if self.hero else None
        if self.hero_prev and self.hero_fade < 1:
            self.hero_prev[1].set_alpha(None if new else int(255 * (1 - self.hero_fade)))
            s.blit(self.hero_prev[1], (0, 0))
        if new:
            new.set_alpha(int(255 * self.hero_fade) if self.hero_fade < 1 else None)
            s.blit(new, (0, 0))

    def _draw_bar(self, s):
        """Your profile and shortcuts at the left, battery and clock at the right."""
        clock = gfx.blit_text(s, time.strftime("%H:%M"), (gfx.W - ROW_X, 45), 22, gfx.TEXT, True, anchor="midright")
        battery(self.app, s, clock.x - 22, 45)
        p, x = self.app.ra.profile, ROW_X
        if p:
            draw_icon_slot(s, (x, 22, 46, 46),
                           url_image(self.app, media_url(p.get("UserPic", "")), 46, circle=True), 23)
        else:
            avatar(self.app, s, self.app.config.profile, (x + 23, 45), 46)
        rects = [pygame.Rect(x, 22, 46, 46)]
        x += 74
        for _, icon, _ in self.shortcuts[1:]:
            r = pygame.Rect(x, 22, 46, 46)
            icons.draw(s, icon, r.center, 22, gfx.TEXT)
            rects.append(r)
            x += 60
        for i, (r, (_, _, then)) in enumerate(zip(rects, self.shortcuts, strict=True)):
            zone(r, then)
            if self.focus == "bar" and i == self.bar_i:
                focus(r, 23)
                gfx.blit_text(s, self.shortcuts[i][0], (x + 6, 45), 17, gfx.TEXT, True, anchor="midleft")     # its name

    def _draw_tabs(self, s):
        """Home, the RA Library, favourites and every console, just above the row."""
        cats = self.cats or [("home", "Home", [])]
        widths = [gfx.measure(label, 19, True)[0] + 28 for _, label, _ in cats]
        left, limit, y = ROW_X - 14, gfx.W - 40, self.shelf_y - TALL - 60
        sel = min(self.cat_i, len(cats) - 1)
        end = left + sum(widths[:sel + 1])                  # right edge of the chosen tab
        self.tab_cam += (max(0, end - limit) - self.tab_cam) * 0.25
        x = left - self.tab_cam
        for i, (_, label, _) in enumerate(cats):
            r = pygame.Rect(x, y, widths[i], 38)
            x += widths[i]
            if r.right < 0 or r.x > gfx.W:
                continue
            gfx.blit_text(s, label, (r.centerx, r.centery - 2), 19, gfx.TEXT if i == sel else gfx.TEXT_DIM, True,
                          anchor="center")
            if i == sel and self.focus == "tabs":
                focus(r, 6)
            zone(r, lambda i=i: self._tap_tab(i))

    def _tap_tab(self, i):
        self.app.sounds.play("tab")
        self.cat_i, self.focus = i, "row"
        self._snap()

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
            gfx.rrect(s, gfx.TEXT, btn, 10)
            focus(btn, 10)
            zone(btn, lambda: self.app.act("a"))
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

    PROMPTS = {"cards": [("a", "Open"), ("y", "Refresh"), ("start", "Quick menu")],
               "tabs": [("a", "Choose"), ("select", "Library"), ("start", "Quick menu")],
               "bar": [("a", "Open"), ("start", "Quick menu")],
               "row": [("select", "Library"), ("start", "Quick menu")]}    # a game's own prompts are next to Play

    def hints(self):
        if not self.cats:
            return [("y", "Rescan"), ("start", "Quick menu")]
        if self.focus != "row" or self.cur_game():
            return self.PROMPTS[self.focus]
        if not self.games and not self.on_ralib and self._ralib_index() is not None:
            return [("a", "Open RA Library"), ("y", "Rescan"), ("start", "Quick menu")]
        return [("a", "Open"), ("start", "Quick menu")]     # the RA Library or the grid of every game

    @property
    def shelf_y(self):
        """Where the boxes stand."""
        return card_rect(0).y - 26

    def _box(self, i, h):
        """Box number i at a height (the one after the last game opens the library)."""
        if i < len(self.games):
            return box_surface(self.app, self.games[i], h)
        return None

    def _draw_row(self, s):
        """The selected game's box stands in front at the left, a little larger; the shelf slides past."""
        n, base = len(self.games), self.shelf_y
        lo = int(self.pos)
        frac = self.pos - lo

        def height(i):
            return round(SHORT + (TALL - SHORT) * max(0.0, 1 - abs(i - self.pos)))

        def width(i):
            box = self._box(i, SHORT)
            return round((box.get_width() if box else SHORT * 0.72) * height(i) / SHORT)
        # start with the box that's leaving on the left, so the one in front lands exactly on the margin
        x = ROW_X - frac * (width(lo) + GAP)
        i = lo
        if lo > 0:
            i, x = lo - 1, x - width(lo - 1) - GAP
        while i <= n and x < gfx.W:
            w, h = width(i), height(i)
            r = pygame.Rect(round(x), base - h, w, h)
            x += w + GAP
            zone(r, lambda i=i: self._tap_tile(i))
            if i == self.idx and self.focus == "row":
                focus(r, 4)
            if i == n:
                gfx.rrect(s, (255, 255, 255, 30), r, 4)
                icons.draw(s, icons.trophy if self.on_ralib else icons.library, r.center, 48, gfx.TEXT)
            else:
                box = self._box(i, h if h in (TALL, SHORT) else TALL)
                s.blit(box if h in (TALL, SHORT) else gfx.scale_to(box, (w, h)), r)
            i += 1
        if self.idx == n:
            self._library_words(s)

    def _tap_tile(self, i):
        here = self.focus == "row" and i == self.idx
        self.focus, self.idx = "row", i
        if here:
            self.app.act("a")

    def _library_words(self, s):
        title, line = "Game library", f"All {len(self.games)} games side by side"
        if self.on_ralib:
            title, line = "RetroAchievements library", "Find any game with achievements, on any console"
        gfx.blit_text(s, title, (ROW_X - 2, TITLE_Y), 54, gfx.TEXT, True, anchor="midleft")
        gfx.blit_text(s, line, (ROW_X, TITLE_Y + 36), 19, gfx.TEXT_DIM)
