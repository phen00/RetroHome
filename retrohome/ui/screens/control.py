"""The control bar: a line of round buttons along the bottom, with cards above it. The quick menu and
the in-game menu are both one of these."""
import pygame

from .. import gfx, icons
from ..screen import Screen
from ..widgets import focus, zone

SPACE, SIZE = 82, 58            # between the buttons; across one
CARD_W, CARD_H, GAP = 340, 150, 16


class ControlBar(Screen):
    """Give it `items` [(icon, name, what it does)] and `cards` [(draw(s, rect), what it does)]."""

    closes = ("b", "guide", "start")

    def __init__(self, app):
        super().__init__(app)
        self.items, self.cards = [], []
        self.sel = self.card = 0
        self.up = False                 # on the cards
        self.slide = 0.0 if app.config["animations"] else 1.0

    def close(self):
        self.app.pop()

    def choose(self, then):
        then()

    def on_action(self, a):
        if a in self.closes:
            self.close()
        elif a in ("up", "down"):
            self.up = a == "up" and bool(self.cards)
        elif a in ("left", "right"):
            step = 1 if a == "right" else -1
            if self.up:
                self.card = max(0, min(len(self.cards) - 1, self.card + step))
            else:
                self.sel = (self.sel + step) % len(self.items)
        elif a == "a":
            self.choose(self.cards[self.card][1] if self.up else self.items[self.sel][2])

    def update(self, dt):
        self.slide = min(1.0, self.slide + dt * 6)

    def draw_bar(self, s):
        out = 1 - (1 - self.slide) ** 3
        zone((0, 0, gfx.W, gfx.H), self.close)                      # tapping above it closes it
        shade = self.app.images.once(("bar_shade", gfx.W), lambda: gfx.vgradient((gfx.W, 420), (8, 9, 13, 0),
                                                                                (8, 9, 13, 255)))
        drop = round((1 - out) * 120)
        s.blit(shade, (0, gfx.H - 420 + drop))
        s.blit(shade, (0, gfx.H - 420 + drop))                      # twice: nothing shines through the icons
        cy = gfx.H - 104 + drop
        space = min(SPACE, (gfx.W - 80) / len(self.items))
        x = gfx.W / 2 - space * (len(self.items) - 1) / 2
        for i, (icon, name, _) in enumerate(self.items):
            on = i == self.sel and not self.up
            c = (round(x + i * space), cy)
            if on:
                gfx.disc(s, gfx.TEXT, c, SIZE / 2)
                focus((c[0] - SIZE / 2, c[1] - SIZE / 2, SIZE, SIZE), SIZE / 2)
                gfx.blit_text(s, name, (c[0], cy + 48), 17, gfx.TEXT, True, anchor="center")
            icons.draw(s, icon, c, 25, gfx.INK if on else gfx.TEXT)
            zone((c[0] - space / 2, cy - 40, space, 80), lambda i=i: self._tap(False, i))
        n = len(self.cards)
        left = gfx.W / 2 - (n * CARD_W + (n - 1) * GAP) / 2
        for i, (paint, _) in enumerate(self.cards):
            r = pygame.Rect(round(left + i * (CARD_W + GAP)), cy - 76 - CARD_H, CARD_W, CARD_H)
            on = self.up and i == self.card
            gfx.shadow(s, r, 16)
            gfx.card(s, r, on, 16)
            paint(s, r)
            if on:
                focus(r, 16)
            zone(r, lambda i=i: self._tap(True, i))

    def _tap(self, up, i):
        """Everything here is a button: one tap does it."""
        self.up = up
        if up:
            self.card = i
        else:
            self.sel = i
        self.app.act("a")


def person_card(s, r, picture, name, line, frac=None):
    """A picture, a name, and a line about them."""
    picture((r.x + 52, r.y + 52), 64)
    gfx.blit_text(s, name, (r.x + 98, r.y + 40), 19, gfx.TEXT, True, anchor="midleft", max_w=r.w - 114)
    for i, ln in enumerate(gfx.wrap(line, 15, r.w - (114 if frac is not None else 36), max_lines=2)):
        at = (r.x + 98, r.y + 64) if frac is not None else (r.x + 20, r.y + 104 + i * 21)
        gfx.blit_text(s, ln, at, 15, gfx.TEXT_DIM, anchor="midleft")
        if frac is not None:
            break
    if frac is not None:
        gfx.progress_bar(s, (r.x + 20, r.bottom - 32, r.w - 40, 5), frac, gfx.accent)
