"""Game Library grid (all games in a category)."""
import pygame

from .. import gfx
from ..screen import Screen
from ..widgets import focus, tap_row, zone
from .common import box_in

SIZE = 168
GAP = 20


class LibraryGrid(Screen):
    quick_menu = True

    def __init__(self, app, cat_key="home", on_pick=None):
        super().__init__(app)
        self.cats = [c for c in app.library.categories(app.only_ra) if c[2]]
        keys = [c[0] for c in self.cats]
        self.cat_i = keys.index(cat_key) if cat_key in keys else 0
        self.sel = 0
        self.scroll = 0.0
        self.on_pick = on_pick

    @property
    def cols(self):
        return max(5, (gfx.W - 120 + GAP) // (SIZE + GAP))

    @property
    def games(self):
        return self.cats[self.cat_i][2] if self.cats else []

    def on_action(self, a):
        games = self.games
        n = len(games)
        if a in ("b", "select"):
            self.app.pop()
            return
        if a in ("lb", "rb") and self.cats:
            self.cat_i = (self.cat_i + (1 if a == "rb" else -1)) % len(self.cats)
            self.sel = 0
            self.scroll = 0
            return
        if not n:
            return
        if a == "left":
            self.sel = max(0, self.sel - 1)
        elif a == "right":
            self.sel = min(n - 1, self.sel + 1)
        elif a == "up":
            self.sel = max(0, self.sel - self.cols) if self.sel >= self.cols else self.sel
        elif a == "down":
            self.sel = min(n - 1, self.sel + self.cols)
        elif a == "a":
            self.app.launch(games[self.sel])
        elif a == "x":
            # jump to next starting letter
            cur = games[self.sel].display_title[:1].upper()
            for i in range(self.sel + 1, n):
                if games[i].display_title[:1].upper() != cur:
                    self.sel = i
                    break
            else:
                self.sel = 0
        elif a == "y":
            g = games[self.sel]
            self.app.pop()
            if self.on_pick:
                self.on_pick(self.cats[self.cat_i][0], g)

    def update(self, dt):
        row = self.sel // self.cols
        target = max(0, row - 1) * (SIZE + GAP + 34)
        self.scroll += (target - self.scroll) * min(1, dt * 14)

    def draw(self, s):
        cat = self.cats[self.cat_i][1] if self.cats else ""
        gfx.blit_text(s, "Game library" if cat in ("Home", "") else cat, (60, 28), 38, gfx.TEXT, True)
        games = self.games
        step = (gfx.W - 120 - SIZE) / (self.cols - 1)       # from one margin to the other
        y0 = 116
        clip = pygame.Rect(0, y0 - 14, gfx.W, gfx.H - y0 - 40)
        s.set_clip(clip)
        row_h = SIZE + GAP + 34
        first_row = max(0, int(self.scroll // row_h))
        for row in range(first_row, first_row + gfx.H // row_h + 2):
            for col in range(self.cols):
                i = row * self.cols + col
                if i >= len(games):
                    break
                g = games[i]
                x = round(60 + col * step)
                y = y0 + row * row_h - self.scroll
                if y > gfx.H:
                    break
                r = pygame.Rect(x, int(y), SIZE, SIZE)
                r = box_in(self.app, s, g, r)
                sel = i == self.sel
                if sel:
                    gfx.blit_text(s, g.display_title, (r.centerx, r.bottom + 12), 16, gfx.TEXT, True, max_w=SIZE + 60,
                                  anchor="midtop")
                    focus(r, 4)
                zone(r, tap_row(self, i))
        s.set_clip(None)
        if not games:
            gfx.blit_text(s, "No games here.", (gfx.W // 2, gfx.H // 2), 22, gfx.TEXT_FAINT, anchor="center")

    def hints(self):
        return [("a", "Play"), ("x", "Next letter"), ("y", "Show on Home"), ("lb", ""), ("rb", "Tabs"),
                ("b", "Back")]
