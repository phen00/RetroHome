"""Pieces shared by many screens: scrolling lists, tab pills, dialog boxes, button prompts."""
import pygame

from ..padstyle import FACE_COLORS, label
from . import gfx

MARGIN = 60             # left and right edge of most screens
HINT_SIZE = 15          # button-prompt text


def panel(s, box):
    """The box dialogs sit in."""
    gfx.rrect(s, (24, 32, 58), box, 18)
    gfx.rrect(s, (255, 255, 255, 30), box, 18, 1)


def row_box(s, r, selected, t, radius=14):
    """Background of one row in a list."""
    gfx.rrect(s, gfx.PANEL_HI if selected else gfx.PANEL, r, radius)
    if selected:
        gfx.glow_border(s, r, radius, t)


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


def list_rows(scr, s, n, y0, row_h, gap=10, radius=14, margin=MARGIN, bottom=60):
    """Draw the row boxes of a scrolling list and yield (index, rect) for each visible one."""
    for i in list_window(scr, n, (gfx.H - bottom - y0) // row_h):
        r = pygame.Rect(margin, y0 + (i - scr.scroll) * row_h, gfx.W - 2 * margin, row_h - gap)
        row_box(s, r, i == scr.sel, scr.app.t, radius)
        yield i, r


def move(sel, a, n, page=10):
    """New selection after up / down / LB / RB in an n-long list."""
    step = {"up": -1, "down": 1, "lb": -page, "rb": page}[a]
    return max(0, min(n - 1, sel + step))


def pills(s, labels, active, y, x=None, right=None, size=17, h=38, gap=10):
    """A row of tabs starting at x, or ending at right."""
    widths = [gfx.measure(t, size, True)[0] + 30 for t in labels]
    if x is None:
        x = right - sum(widths) - gap * (len(labels) - 1)
    for i, (t, w) in enumerate(zip(labels, widths, strict=True)):
        r = pygame.Rect(x, y, w, h)
        on = i == active
        gfx.rrect(s, gfx.TEXT if on else (255, 255, 255, 28), r, h // 2)
        gfx.blit_text(s, t, r.center, size, gfx.INK if on else gfx.TEXT, True, anchor="center")
        x += w + gap


def button_row(s, labels, active, right, y):
    """Dialog buttons, right-aligned."""
    pills(s, labels, active, y, right=right, size=19, h=44, gap=14)


# ---------------------------------------------------------------- button prompts
KEYS = {"a": "Enter", "b": "Esc", "x": "X", "y": "Y", "lb": "Q", "rb": "E", "start": "M", "select": "Tab",
        "guide": "Esc"}
FACE = 22               # diameter of a round button


def _prompts(app, hints):
    """[(button, text, name on the button, width of the button, width of the prompt)]"""
    kb = app.input.last_device == "keyboard"
    out = []
    for btn, words in hints:
        cap = KEYS.get(btn, btn) if kb else label(app.input.pad_family, btn)
        round_button = not kb and btn in ("a", "b", "x", "y")
        bw = FACE if round_button else gfx.measure(cap, 12, True)[0] + 14
        out.append((btn, words, cap, bw, bw + 10 + gfx.measure(words, HINT_SIZE)[0]))
    return out


def hints_width(app, hints):
    prompts = _prompts(app, hints)
    return sum(p[4] for p in prompts) + 22 * max(0, len(prompts) - 1)


def hints_left(app, hints):
    """x where prompts drawn from the bottom-right corner begin."""
    return gfx.W - 36 - hints_width(app, hints)


def draw_hints(app, s, hints, left=None, y=None):
    """Button prompts, right-aligned at the bottom right - or starting at `left` (centred on y)."""
    x = hints_left(app, hints) if left is None else left
    y = gfx.H - 22 if y is None else y
    kb = app.input.last_device == "keyboard"
    for btn, words, cap, bw, w in _prompts(app, hints):
        if not kb and btn in ("a", "b", "x", "y"):
            _face_button(s, (x + FACE / 2, y), btn, cap, app.input.pad_family)
        else:
            r = pygame.Rect(x, y - 10, bw, 20)
            gfx.rrect(s, (255, 255, 255, 40), r, 6)
            gfx.blit_text(s, cap, r.center, 12, gfx.TEXT, True, anchor="center")
        gfx.blit_text(s, words, (x + bw + 10, y), HINT_SIZE, gfx.TEXT_DIM, anchor="midleft")
        x += w + 22


def _face_button(s, center, btn, cap, family):
    if cap not in FACE_COLORS["shapes"]:
        gfx.disc(s, FACE_COLORS["nintendo" if family == "nintendo" else "letters"][btn], center, FACE / 2)
        gfx.blit_text(s, cap, center, 13, (12, 14, 24), True, anchor="center")
        return

    def paint(big, size):           # PlayStation: draw the symbol
        c, col = size / 2, FACE_COLORS["shapes"][cap]
        gfx.draw.circle(big, (34, 38, 52), (c, c), c)
        if cap == "cross":
            gfx.draw.line(big, col, (c - 5, c - 5), (c + 5, c + 5), 2.6)
            gfx.draw.line(big, col, (c - 5, c + 5), (c + 5, c - 5), 2.6)
        elif cap == "circle":
            gfx.draw.circle(big, col, (c, c), 6, 2)
        elif cap == "square":
            gfx.draw.rect(big, col, (c - 5, c - 5, 10, 10), 2)
        else:
            gfx.draw.polygon(big, col, [(c, c - 6.5), (c + 6.5, c + 4.5), (c - 6.5, c + 4.5)])
            gfx.draw.polygon(big, (34, 38, 52), [(c, c - 3), (c + 3.4, c + 2.7), (c - 3.4, c + 2.7)])
    gfx.sprite(s, ("pad", cap), center, FACE, paint)
