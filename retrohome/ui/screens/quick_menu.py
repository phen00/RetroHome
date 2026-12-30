"""The quick menu: Start or the Xbox / PS button slides it in from the left on any main screen."""
import time

import pygame

from .. import gfx
from ..screen import Screen
from ..widgets import row_box, tap_row, zone
from .common import battery
from .library_grid import LibraryGrid
from .profile import FRIENDS, Profile
from .ralib import ConsoleList
from .settings import Settings
from .users import UserSelect, avatar

WIDTH = 420


class QuickMenu(Screen):
    opaque = False

    def __init__(self, app):
        super().__init__(app)
        self.sel = 0
        self.slide = 0.0 if app.config["animations"] else 1.0
        playing = len(app.friends.playing)
        self.items = [("Home", "", app.home) if len(app.stack) > 1 else None,
                      ("Game library", "", lambda: self._go(LibraryGrid)),
                      ("RA Library", "", lambda: self._go(ConsoleList)) if app.ra.enabled else None,
                      ("Search", "", lambda: self._go(lambda a: ConsoleList(a, search=True)))
                      if app.ra.enabled else None,
                      ("Profile", "", lambda: self._go(Profile)),
                      ("Friends", f"{playing} playing" if playing else "", self._friends) if app.ra.enabled else None,
                      ("Settings", "", lambda: self._go(Settings)),
                      ("Rescan games", "", self._rescan),
                      ("Switch user", "", lambda: self._go(lambda a: UserSelect(a, switching=True))),
                      ("Quit RetroHome", "", self._quit)]
        self.items = [i for i in self.items if i]

    def _go(self, screen):
        """Main screens open on top of Home, so B always leads back there."""
        self.app.home()
        self.app.push(screen(self.app))

    def _friends(self):
        self._go(lambda a: Profile(a, tab=FRIENDS))
        self.app.friends.refresh(every=30)

    def _rescan(self):
        self.app.toast("Looking for new games…")
        self.app.rescan()

    def _quit(self):
        self.app.dialog("Quit RetroHome?", "", [("Quit", self.app.quit), ("Cancel", None)])

    def on_action(self, a):
        n = len(self.items)
        if a in ("b", "start", "guide", "right"):
            self.app.pop()
        elif a in ("up", "down"):
            self.sel = (self.sel + (1 if a == "down" else -1)) % n
        elif a == "a":
            then = self.items[self.sel][2]
            self.app.pop()
            then()

    def update(self, dt):
        self.slide = min(1.0, self.slide + dt * 7)

    def draw(self, s):
        out = 1 - (1 - self.slide) ** 3
        gfx.dim(s, (0, 0, 0, int(150 * out)))
        zone((0, 0, gfx.W, gfx.H), lambda: self.app.act("b"))       # tapping beside it closes it
        x = int(WIDTH * (out - 1))
        gfx.rrect(s, gfx.SHEET, (x, 0, WIDTH, gfx.H), 0)
        zone((x, 0, WIDTH, gfx.H), lambda: None)
        app, left, right = self.app, x + 32, x + WIDTH - 32

        gfx.blit_text(s, time.strftime("%H:%M"), (left, 28), 30, gfx.TEXT, True)
        battery(app, s, right, 48)
        avatar(app, s, app.config.profile, (left + 28, 120), 56)
        name = (app.ra.profile or {}).get("User") or app.config["name"]
        p = app.ra.prog
        gfx.blit_text(s, name, (left + 72, 94 if p else 108), 24, gfx.TEXT, True, max_w=WIDTH - 140)
        if p:
            gfx.blit_text(s, f"Level {p.level}", (left + 72, 126), 15, gfx.TEXT_DIM)
            gfx.progress_bar(s, (left, 166, WIDTH - 64, 5), p.frac, gfx.accent)
        y = 204
        for i, (label, note, _) in enumerate(self.items):
            r = pygame.Rect(x + 20, y, WIDTH - 40, 48)
            row_box(s, r, i == self.sel)
            zone(r, tap_row(self, i))
            gfx.blit_text(s, label, (r.x + 16, r.centery), 20, gfx.TEXT if i == self.sel else gfx.TEXT_DIM, True,
                          anchor="midleft")
            gfx.blit_text(s, note, (r.right - 16, r.centery), 15, gfx.TEXT_FAINT, anchor="midright")
            y += 56

    def hints(self):
        return [("a", "Open"), ("b", "Close")]
