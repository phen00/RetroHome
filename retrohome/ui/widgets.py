"""Pieces shared by many screens: the gliding focus, touch areas, scrolling lists, tabs, button prompts."""
import math

import pygame

from ..padstyle import label
from . import gfx, icons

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


def focus(rect, radius=12):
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
    gfx.rrect(s, gfx.SHEET, box, 20)
    gfx.rrect(s, gfx.LINE, box, 20, 1)


def row_box(s, r, selected, radius=12):
    """One row of a list: a hairline under it, and glass behind the selected one."""
    r = pygame.Rect(r)
    if selected:
        gfx.card(s, r, True, radius)
        focus(r, radius)
    else:
        gfx.rrect(s, (255, 255, 255, 18), (r.x + radius, r.bottom + 4, r.w - 2 * radius, 1), 0)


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


def list_rows(scr, s, n, y0, row_h, gap=10, radius=12, margin=MARGIN, bottom=60, left=None):
    """Draw a scrolling list's highlight and yield (index, rect) for each visible one."""
    shown = list_window(scr, n, (gfx.H - bottom - y0) // row_h)
    for i in shown:
        x = margin if left is None else left
        r = pygame.Rect(x, y0 + (i - scr.scroll) * row_h, gfx.W - margin - x, row_h - gap)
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


def tabs(s, labels, active, y, x=None, right=None, size=20, h=38, gap=14, on_tap=None):
    """A row of tabs starting at x, or ending at right; the active one is bright and bold."""
    widths = [gfx.measure(t, size, True)[0] + 20 for t in labels]
    if x is None:
        x = right - sum(widths) - gap * (len(labels) - 1) + 10
    else:
        x -= 10
    for i, (t, w) in enumerate(zip(labels, widths, strict=True)):
        r = pygame.Rect(x, y, w, h)
        gfx.blit_text(s, t, r.center, size, gfx.TEXT if i == active else gfx.TEXT_DIM, i == active, anchor="center")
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
        pill(s, r, options[i][0], on)

        def tapped(i=i):
            scr.sel = i
            scr.app.act("a")
        zone(r, tapped)
        x -= 20


def pill(s, r, words, on, size=20):
    """A round-ended button: glass over whatever is behind it, solid when it's selected."""
    r = pygame.Rect(r)
    gfx.rrect(s, gfx.TEXT if on else (255, 255, 255, 46), r, r.h / 2)
    gfx.blit_text(s, words, r.center, size, gfx.INK if on else gfx.TEXT, True, max_w=r.w - 24, anchor="center")
    if on:
        focus(r, r.h / 2)


def round_button(app, s, center, size, icon, btn, on, color=None):
    """An icon on glass, with the controller button that does the same at its edge."""
    r = pygame.Rect(0, 0, size, size)
    r.center = center
    pill(s, r, "", on)
    icons.draw(s, icon, r.center, round(size * 0.42), color or (gfx.INK if on else gfx.TEXT))
    if not on:
        c = (r.right - 6, r.bottom - 7)
        gfx.disc(s, (24, 25, 31), c, 11)
        cap = KEYS.get(btn, btn) if app.input.last_device == "keyboard" else label(app.input.pad_family, btn)
        if cap in ("cross", "circle", "square", "triangle"):
            _face_button(s, c, cap)
        else:
            gfx.blit_text(s, cap, c, 12, gfx.TEXT_DIM, True, anchor="center")


def switch(s, right, cy, on):
    """An on/off switch."""
    r = pygame.Rect(right - 52, cy - 14, 52, 28)
    gfx.rrect(s, gfx.accent if on else (255, 255, 255, 44), r, 14)
    gfx.disc(s, gfx.INK if on else gfx.TEXT_DIM, (r.right - 14 if on else r.x + 14, cy), 10)


def scrim(s):
    """Dark along the bottom: what scrolls out of the screen there goes under the button prompts."""
    h = 110
    shade = _SCRIM.get(key := (gfx.W, gfx.H, gfx.K))
    if shade is None:
        _SCRIM.clear()
        shade = _SCRIM[key] = gfx.vgradient((gfx.W, h), (8, 9, 13, 0), (8, 9, 13, 250))
    s.blit(shade, (0, gfx.H - h))


_SCRIM = {}


# ---------------------------------------------------------------- tiles
class Grid:
    """Square tiles in rows, for screens with many games. The screen has sel and scroll, says how many
    there are with grid_size(), and draws one tile at a time."""
    TILE, GAP, NAME = 152, 20, 34       # the last one: room under a tile for its name
    LEFT = MARGIN                       # where the tiles begin

    @property
    def cols(self):
        return max(3, (gfx.W - self.LEFT - MARGIN + self.GAP) // (self.TILE + self.GAP))

    def grid_move(self, a, n):
        """New selection after a direction."""
        if a in ("left", "right"):
            return max(0, min(n - 1, self.sel + (1 if a == "right" else -1)))
        if a == "up":
            return self.sel - self.cols if self.sel >= self.cols else self.sel
        last_row = self.sel // self.cols == (n - 1) // self.cols
        return self.sel if last_row else min(n - 1, self.sel + self.cols)

    def grid_glide(self, dt):
        row_h = self.TILE + self.GAP + self.NAME
        target = max(0, self.sel // self.cols - 1) * row_h
        f = min(1, dt * 14) if self.app.config["animations"] else 1
        self.scroll += (target - self.scroll) * f

    def draw_grid(self, s, n, y0, tile, name, every_name=True, active=True):
        """tile(i, rect, radius) draws one; name(i) is written under it (only the selected one's unless
        every_name). active: the player is here, not somewhere else on the screen."""
        self.sel = max(0, min(self.sel, n - 1))
        step = (gfx.W - self.LEFT - MARGIN - self.TILE) / (self.cols - 1)       # from one margin to the other
        row_h = self.TILE + self.GAP + self.NAME
        s.set_clip((0, y0 - 14, gfx.W, gfx.H - y0 + 14))
        first = max(0, int(self.scroll // row_h)) * self.cols
        for i in range(first, n):
            row, col = divmod(i, self.cols)
            r = pygame.Rect(round(self.LEFT + col * step), int(y0 + row * row_h - self.scroll), self.TILE, self.TILE)
            if r.y > gfx.H:
                break
            tile(i, r, 16)
            on = active and i == self.sel
            if on:
                focus(r, 16)
            if on or every_name:
                gfx.blit_text(s, name(i), (r.centerx, r.bottom + 11), 15, gfx.TEXT if on else gfx.TEXT_DIM, on,
                              max_w=self.TILE + (40 if on else 0), anchor="midtop")
            zone(r, tap_row(self, i))
        s.set_clip(None)
        if y0 + ((n - 1) // self.cols + 1) * row_h - self.scroll > gfx.H - 60:
            scrim(s)


# ---------------------------------------------------------------- button prompts
KEYS = {"a": "Enter", "b": "Esc", "x": "X", "y": "Y", "lb": "Q", "rb": "E", "start": "M", "select": "Tab",
        "guide": "Esc"}
FACE = 24               # diameter of a round button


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
