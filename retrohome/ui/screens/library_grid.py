"""Every game in the library, a console at a time."""
from .. import gfx
from ..screen import Screen
from ..widgets import MARGIN, Grid, tabs
from .common import header, tile_surface


class LibraryGrid(Grid, Screen):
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
    def games(self):
        return self.cats[self.cat_i][2] if self.cats else []

    def _show(self, i):
        self.cat_i, self.sel, self.scroll = i % len(self.cats), 0, 0.0

    def on_action(self, a):
        games = self.games
        n = len(games)
        if a in ("b", "select"):
            self.app.pop()
        elif a in ("lb", "rb") and self.cats:
            self._show(self.cat_i + (1 if a == "rb" else -1))
        elif not n:
            return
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
        self.grid_glide(dt)

    def draw(self, s):
        header(self.app, s, "Game library")
        names = ["All" if key == "home" else label for key, label, _ in self.cats]
        # the line of consoles moves along when the chosen one wouldn't fit
        widths = [gfx.measure(t, 19, True)[0] + 34 for t in names]
        first = 0
        while sum(widths[first:self.cat_i + 2]) > gfx.W - 2 * MARGIN and first < self.cat_i:
            first += 1
        last = first
        while last < len(names) and sum(widths[first:last + 1]) <= gfx.W - 2 * MARGIN + 34:
            last += 1
        tabs(s, names[first:last], self.cat_i - first, 78, x=MARGIN, size=19, on_tap=lambda i: self._show(first + i))
        games = self.games
        if games:
            self.draw_grid(s, len(games), 140,
                           lambda i, r, radius: s.blit(tile_surface(self.app, games[i], r.w, radius), r),
                           lambda i: games[i].display_title, every_name=False)
        else:
            gfx.blit_text(s, "No games here", (MARGIN, 160), 20, gfx.TEXT_DIM)

    def hints(self):
        return [("a", "Play"), ("x", "Next letter"), ("y", "Show on Home"), ("lb", ""), ("rb", "Console"),
                ("b", "Back")]
