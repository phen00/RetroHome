"""The base class of every screen, and the small dialog any of them can open."""
import pygame

from . import gfx
from .widgets import button_row, panel


class Screen:
    opaque = True               # False: the screen underneath shows through
    background_input = False    # True: also gets controller presses while another window has focus
    quick_menu = False          # True: Start opens the quick menu here
    lively = False              # True: something on it moves all the time (never drop the frame rate)
    closed = False              # set when it leaves the stack: background work can stop

    def __init__(self, app):
        self.app = app

    def on_action(self, a):
        """A button press: up down left right a b x y lb rb start select guide."""

    def on_event(self, e):
        """A raw pygame event (only text entry needs these)."""

    def on_resume(self):
        """The screen above this one closed."""

    def update(self, dt):
        """Called every frame before drawing, for the top screen only."""

    def draw(self, s):
        """Draw onto the canvas."""

    def hints(self):
        """[(button, text)] prompts for the bottom-right corner."""
        return [("a", "Select"), ("b", "Back")]


class Dialog(Screen):
    opaque = False

    def __init__(self, app, title, body="", options=(("OK", None),), on_cancel=None):
        super().__init__(app)
        self.title = title
        self.body = body
        self.options = list(options)
        self.sel = 0
        self.on_cancel = on_cancel

    def on_action(self, a):
        if a in ("left", "up"):
            self.sel = (self.sel - 1) % len(self.options)
        elif a in ("right", "down"):
            self.sel = (self.sel + 1) % len(self.options)
        elif a in ("a", "b"):
            then = self.options[self.sel][1] if a == "a" else self.on_cancel
            self.app.pop()
            if then:
                then()

    def draw(self, s):
        gfx.dim(s, (0, 0, 0, 170))
        lines = gfx.wrap(self.body, 20, 620, max_lines=8) if self.body else []
        box = pygame.Rect(0, 0, 700, 180 + len(lines) * 28)
        box.center = (gfx.W // 2, gfx.H // 2)
        panel(s, box)
        gfx.blit_text(s, self.title, (box.x + 40, box.y + 30), 30, gfx.TEXT, True, max_w=620)
        for i, ln in enumerate(lines):
            gfx.blit_text(s, ln, (box.x + 40, box.y + 82 + i * 28), 20, gfx.TEXT_DIM)
        button_row(self, s, self.options, box.right - 40, box.bottom - 76)

    def hints(self):
        return [("a", "Select"), ("b", "Cancel")]
