"""Pieces shared by many screens: the gliding focus, touch areas, scrolling lists, tabs, button prompts."""
import math

import pygame

from ..padstyle import label, text_label
from . import gfx

MARGIN = 60             # left and right edge of most screens
HINT_SIZE = 15          # button-prompt text


# ---------------------------------------------------------------- focus
class Focus:
    """There is one highlight, and it glides to whatever is selected. Screens say where it belongs with
    focus(); App draws it over the top screen, once per frame."""

    def __init__(self):
        self.target = None          # (rect, radius) asked for this frame
        self.at = None              # [x, y, w, h] where it is now
        self.radius = 14.0

    def begin(self):
        self.target = None

    def forget(self):
        """The screen changed: appear in the new place instead of flying across."""
        self.at = None

    def finish(self, s, dt, glide=True):
        if self.target is None:
            self.at = None
            return
        rect, radius = self.target
        goal = [float(v) for v in rect]
        if self.at is None or not glide:
            self.at, self.radius = goal, radius
        else:
            f = 1 - math.exp(-dt * 26)
            self.at = [a + (g - a) * f if abs(g - a) > 0.6 else g for a, g in zip(self.at, goal, strict=True)]
            self.radius += (radius - self.radius) * f
        gfx.focus_ring(s, [round(v) for v in self.at], round(self.radius))


FOCUS = Focus()


def focus(rect, radius=6):
    FOCUS.target = (pygame.Rect(rect), radius)


# ---------------------------------------------------------------- touch
ZONES = []              # [(rect, fn)] of the frame being drawn; the last one drawn is on top


def zone(rect, fn):
    """Tapping (or clicking) inside rect calls fn."""
    ZONES.append((pygame.Rect(rect), fn))


def tap(pos):
    """Handle a tap. Returns True if something was there."""
    for rect, fn in reversed(ZONES):
        if rect.collidepoint(pos):
            fn()
            return True
    return False


class Touch:
    """Turns taps and drags on the touchscreen (or with a mouse) into taps on zones and into directions."""
    STEP_Y, STEP_X, SLOP = 64, 110, 14

    def __init__(self):
        self.start = None           # where the finger went down
        self.last = None
        self.dragged = False

    def down(self, pos):
        self.start = self.last = pos
        self.dragged = False

    def move(self, pos):
        """-> directions to press. Content follows the finger: dragging up moves down the list."""
        if self.start is None:
            return []
        dx, dy = pos[0] - self.last[0], pos[1] - self.last[1]
        if not self.dragged and math.hypot(pos[0] - self.start[0], pos[1] - self.start[1]) > self.SLOP:
            self.dragged = True
        if abs(dy) >= self.STEP_Y and abs(dy) > abs(dx):
            self.last = pos
            return ["up" if dy > 0 else "down"] * int(abs(dy) // self.STEP_Y)
        if abs(dx) >= self.STEP_X:
            self.last = pos
            return ["left" if dx > 0 else "right"] * int(abs(dx) // self.STEP_X)
        return []

    def up(self, pos):
        """-> True if it was a tap."""
        tapped = self.start is not None and not self.dragged
        self.start = None
        return tapped


# ---------------------------------------------------------------- boxes and lists
def panel(s, box):
    """The sheet dialogs sit on."""
    gfx.rrect(s, gfx.SHEET, box, 8)
    gfx.rrect(s, gfx.LINE, box, 8, 1)


def row_box(s, r, selected, radius=6):
    """Light up one row of a list if it's the selected one; the others need no box."""
    if selected:
        gfx.rrect(s, gfx.PANEL_HI, r, radius)
        focus(r, radius)


def list_window(scr, n, visible):
    """Which rows of an n-long list to draw. Keeps scr.sel valid and scr.scroll around it."""
    visible = max(1, visible)
    scr.sel = max(0, min(scr.sel, n - 1))
    if scr.sel < scr.scroll:
        scr.scroll = scr.sel
    elif scr.sel >= scr.scroll + visible:
        scr.scroll = scr.sel - visible + 1
    scr.scroll = max(0, min(scr.scroll, n - visible))
    return range(scr.scroll, min(n, scr.scroll + visible))


def tap_row(scr, i):
    """First tap selects a row, a tap on the selected one opens it."""
    def tapped():
        if scr.sel == i:
            scr.app.act("a")
        else:
            scr.sel = i
    return tapped


def list_rows(scr, s, n, y0, row_h, gap=8, radius=6, margin=MARGIN, bottom=60):
    """Draw a scrolling list's highlight and yield (index, rect) for each visible one."""
    shown = list_window(scr, n, (gfx.H - bottom - y0) // row_h)
    for i in shown:
        r = pygame.Rect(margin, y0 + (i - scr.scroll) * row_h, gfx.W - 2 * margin, row_h - gap)
        row_box(s, r, i == scr.sel, radius)
        zone(r, tap_row(scr, i))
        yield i, r
    if len(shown) < n:              # where you are in a long list
        x, h = gfx.W - margin + 22, gfx.H - bottom - y0 - gap
        size = max(28, int(h * len(shown) / n))
        top = y0 + (h - size) * scr.scroll / max(1, n - len(shown))
        gfx.rrect(s, (255, 255, 255, 20), (x, y0, 4, h), 2)
        gfx.rrect(s, (255, 255, 255, 110), (x, int(top), 4, size), 2)


def move(sel, a, n, page=10):
    """New selection after up / down / LB / RB in an n-long list."""
    step = {"up": -1, "down": 1, "lb": -page, "rb": page}[a]
    return max(0, min(n - 1, sel + step))


def tabs(s, labels, active, y, x=None, right=None, size=18, h=38, gap=12, on_tap=None):
    """A row of tabs starting at x, or ending at right; the active one is lit."""
    widths = [gfx.measure(t, size, True)[0] + 20 for t in labels]
    if x is None:
        x = right - sum(widths) - gap * (len(labels) - 1) + 10
    else:
        x -= 10
    for i, (t, w) in enumerate(zip(labels, widths, strict=True)):
        r = pygame.Rect(x, y, w, h)
        gfx.blit_text(s, t, r.center, size, gfx.TEXT if i == active else gfx.TEXT_FAINT, True, anchor="center")
        if i == active:
            gfx.rrect(s, gfx.accent, (r.x + 10, r.bottom - 3, r.w - 20, 3), 1)
        if on_tap:
            zone(r, lambda i=i: on_tap(i))
        x += w + gap


def button_row(scr, s, options, right, y, h=46):
    """Dialog buttons, right-aligned. options: [(label, callback)]"""
    x = right
    for i in reversed(range(len(options))):
        w = gfx.measure(options[i][0], 19, True)[0] + 48
        x -= w
        r = pygame.Rect(x, y, w, h)
        on = i == scr.sel
        gfx.rrect(s, gfx.PANEL_HI if on else gfx.PANEL, r, 4)
        gfx.blit_text(s, options[i][0], r.center, 19, gfx.TEXT, True, anchor="center")
        if on:
            focus(r, 4)

        def tapped(i=i):
            scr.sel = i
            scr.app.act("a")
        zone(r, tapped)
        x -= 20


def switch(s, right, cy, on):
    """An on/off switch."""
    r = pygame.Rect(right - 52, cy - 14, 52, 28)
    gfx.rrect(s, gfx.accent if on else (255, 255, 255, 44), r, 14)
    gfx.disc(s, gfx.INK if on else gfx.TEXT_DIM, (r.right - 14 if on else r.x + 14, cy), 10)


# ---------------------------------------------------------------- button prompts
KEYS = {"a": "Enter", "b": "Esc", "x": "X", "y": "Y", "lb": "Q", "rb": "E", "start": "M", "select": "Tab",
        "guide": "Esc"}
FACE = 24               # diameter of a round button


def button_name(app, btn):
    """What a button is called on the controller (or keyboard) in use, as plain text."""
    return KEYS.get(btn, btn) if app.input.last_device == "keyboard" else text_label(app.input.pad_family, btn)


def _prompts(app, hints):
    """[(button, text, name on the button, width of the button, width of the prompt)]"""
    kb = app.input.last_device == "keyboard"
    out = []
    for btn, words in hints:
        cap = KEYS.get(btn, btn) if kb else label(app.input.pad_family, btn)
        round_button = not kb and btn in ("a", "b", "x", "y")
        bw = FACE if round_button else gfx.measure(cap, 13, True)[0] + 16
        # a button without words shares the words of the next one ("L1 R1 Tabs")
        w = bw + 9 + gfx.measure(words, HINT_SIZE)[0] if words else bw - 14
        out.append((btn, words, cap, bw, w))
    return out


def hints_width(app, hints):
    prompts = _prompts(app, hints)
    return sum(p[4] for p in prompts) + 22 * max(0, len(prompts) - 1)


def hints_left(app, hints):
    """x where prompts drawn from the bottom-right corner begin."""
    return gfx.W - 36 - hints_width(app, hints)


def button(app, s, btn, x, y):
    """Just the button, starting at x. Returns where it ends."""
    if app.input.last_device == "keyboard":
        cap, face = KEYS.get(btn, btn), False
    else:
        cap, face = label(app.input.pad_family, btn), btn in ("a", "b", "x", "y")
    if face:
        _face_button(s, (x + FACE / 2, y), cap)
        return x + FACE
    r = pygame.Rect(x, y - 11, gfx.measure(cap, 13, True)[0] + 16, 22)
    gfx.rrect(s, (255, 255, 255, 150), r, 6, 2)
    gfx.blit_text(s, cap, r.center, 12, gfx.TEXT, True, anchor="center")
    return r.right


def draw_hints(app, s, hints, y=None):
    """Button prompts at the bottom right. They're buttons for the touchscreen, too."""
    x = hints_left(app, hints)
    y = gfx.H - 26 if y is None else y
    for btn, words, _, _, w in _prompts(app, hints):
        end = button(app, s, btn, x, y)
        gfx.blit_text(s, words, (end + 9, y), HINT_SIZE, gfx.TEXT_DIM, anchor="midleft")
        zone((x - 8, y - 22, w + 16, 44), lambda btn=btn: app.act(btn))
        x += w + 22


def _face_button(s, center, cap):
    """A round button: a thin ring with its letter, or PlayStation's symbol."""
    if cap not in ("cross", "circle", "square", "triangle"):
        gfx.disc(s, (255, 255, 255, 150), center, FACE / 2, 2)
        gfx.blit_text(s, cap, center, 13, gfx.TEXT, True, anchor="center")
        return

    def paint(big, size):
        c, col = size / 2, gfx.TEXT
        gfx.draw.circle(big, (150, 152, 158), (c, c), c - 0.5, 1.6)
        if cap == "cross":
            gfx.draw.line(big, col, (c - 4.5, c - 4.5), (c + 4.5, c + 4.5), 2)
            gfx.draw.line(big, col, (c - 4.5, c + 4.5), (c + 4.5, c - 4.5), 2)
        elif cap == "circle":
            gfx.draw.circle(big, col, (c, c), 5.5, 1.8)
        elif cap == "square":
            gfx.draw.rect(big, col, (c - 4.5, c - 4.5, 9, 9), 1.8)
        else:
            for a, b in (((0, -5.5), (5.5, 4)), ((5.5, 4), (-5.5, 4)), ((-5.5, 4), (0, -5.5))):
                gfx.draw.line(big, col, (c + a[0], c + a[1]), (c + b[0], c + b[1]), 1.8)
    gfx.sprite(s, ("pad", cap), center, FACE, paint)
