"""Every game in the library: consoles in a list at the left, the chosen one's games beside it."""
import pygame

from .. import gfx
from ..screen import Screen
from ..widgets import MARGIN, Grid, focus, zone
from .common import fmt_int, header, tile_surface

SIDE_W, ROW_H, TOP = 250, 46, 112       # the list of consoles
SETTLE = 0.25                           # stay on a console this long before its pictures are fetched


class LibraryGrid(Grid, Screen):
    quick_menu = True
    LEFT = MARGIN + SIDE_W + 34

    def __init__(self, app, cat_key="home", on_pick=None):
        super().__init__(app)
        self.cats = [c for c in app.library.categories(app.only_ra) if c[2]]
        keys = [c[0] for c in self.cats]
        self.cat_i = keys.index(cat_key) if cat_key in keys else 0
        self.names = [self._name(*c) for c in self.cats]
        self.sel = 0
        self.scroll = 0.0
        self.side = False               # in the list of consoles
        self.first = 0                  # the first console in sight
        self.rest = 0.0
        self.on_pick = on_pick

    @staticmethod
    def _name(key, label, games):
        """A console's whole name if there's room for it."""
        name = "All games" if key == "home" else label if key == "favs" else games[0].system.name
        return name if gfx.measure(name, 18, True)[0] < SIDE_W - 78 else label

    @property
    def games(self):
        return self.cats[self.cat_i][2] if self.cats else []

    def _show(self, i):
        self.cat_i, self.sel, self.scroll, self.rest = i, 0, 0.0, 0.0

    def on_action(self, a):
        games = self.games
        n = len(games)
        if a in ("b", "select"):
            self.app.pop()
        elif not n:
            return
        elif a in ("lb", "rb"):
            self._show((self.cat_i + (1 if a == "rb" else -1)) % len(self.cats))
        elif self.side:
            if a in ("up", "down"):
                self._show((self.cat_i + (1 if a == "down" else -1)) % len(self.cats))
            elif a in ("right", "a"):
                self.side = False
        elif a == "left" and self.sel % self.cols == 0:
            self.side = True
        elif a in ("left", "right", "up", "down"):
            self.sel = self.grid_move(a, n)
        elif a == "a":
            self.app.launch(games[self.sel])
        elif a == "x":
            # jump to next starting letter
            cur = games[self.sel].display_title[:1].upper()
            self.sel = next((i for i in range(self.sel + 1, n) if games[i].display_title[:1].upper() != cur), 0)
        elif a == "y":
            g = games[self.sel]
            self.app.pop()
            if self.on_pick:
                self.on_pick(self.cats[self.cat_i][0], g)

    def update(self, dt):
        self.rest += dt
        self.grid_glide(dt)

    def draw(self, s):
        header(self.app, s, "Game library")
        games = self.games
        if not games:
            gfx.blit_text(s, "No games here", (MARGIN, 160), 20, gfx.TEXT_DIM)
            return
        self._draw_consoles(s)
        fetch = self.rest > SETTLE
        self.draw_grid(s, len(games), TOP + 4,
                       lambda i, r, radius: s.blit(tile_surface(self.app, games[i], r.w, radius, fetch), r),
                       lambda i: games[i].display_title, every_name=False, active=not self.side)

    def _draw_consoles(self, s):
        n, fits = len(self.cats), (gfx.H - 60 - TOP) // ROW_H
        ahead = min(2, (fits - 1) // 2)         # the next ones stay in sight
        self.first = max(0, min(max(self.first, self.cat_i + ahead + 1 - fits), self.cat_i - ahead, n - fits))
        for i in range(self.first, min(n, self.first + fits)):
            r = pygame.Rect(MARGIN - 12, TOP + (i - self.first) * ROW_H, SIDE_W, ROW_H - 4)
            here = i == self.cat_i
            if here:
                gfx.card(s, r, self.side, 12)
                if self.side:
                    focus(r, 12)
            count = gfx.blit_text(s, fmt_int(len(self.cats[i][2])), (r.right - 16, r.centery), 15, gfx.TEXT_DIM,
                                  anchor="midright")
            gfx.blit_text(s, self.names[i], (r.x + 14, r.centery), 18, gfx.TEXT if here else gfx.TEXT_DIM, here,
                          anchor="midleft", max_w=count.x - r.x - 24)
            zone(r, lambda i=i: self._tap_console(i))
        if n > fits:                            # where you are in a long list
            h = fits * ROW_H - 4
            size = max(28, h * fits // n)
            gfx.rrect(s, (255, 255, 255, 90), (MARGIN - 24, TOP + (h - size) * self.first // (n - fits), 3, size), 1)

    def _tap_console(self, i):
        self.app.sounds.play("tab")
        self.side = True
        self._show(i)

    def hints(self):
        if self.side:
            return [("a", "Games"), ("b", "Back")]
        return [("a", "Play"), ("x", "Next letter"), ("y", "Show on Home"), ("lb", ""), ("rb", "Console"),
                ("b", "Back")]
