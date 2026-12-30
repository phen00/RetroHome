"""Achievement pop-ups over the running game.

This runs as its own small program (RetroHome --popup) for as long as a game does. It gets one line of
JSON per achievement on its standard input: {"title", "description", "percent", "badge"}. A window that
floats above everything, never takes the focus and ignores every click shows them one by one, with a chime.

The badge pops up in a circle, the circle stretches into a bar with the name and how many players have it,
that gives way to the description, and it all folds up again.
"""
import array
import contextlib
import ctypes
import json
import math
import os
import queue
import sys
import threading
import time

from .paths import IS_WINDOWS, in_gaming_mode, set_own_env

SIZE = (760, 132)               # the canvas, in RetroHome's logical pixels
HEIGHT, WIDTH = 84, 640         # the bar when it's fully open
RARE = 10.0                     # percent of players
POP, STRETCH, READ, TURN = 0.32, 0.38, 3.0, 0.3
LENGTH = 2 * (POP + STRETCH + READ) + TURN


# ---------------------------------------------------------------- the picture
def _ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def _bounce(t):
    """0 to 1, going a little too far on the way."""
    t = max(0.0, min(1.0, t))
    return 1 + 2.2 * (t - 1) ** 3 + 1.2 * (t - 1) ** 2


def percent_text(percent):
    if percent is None:
        return ""
    n = f"{percent:.1f}" if percent < 10 else f"{percent:.0f}"
    return ("Rare. " if percent < RARE else "") + f"{n}% of players have this"


def draw(item, badge, t):
    """The pop-up t seconds after it appeared."""
    import pygame

    from .ui import gfx
    s = gfx.layer(SIZE)
    left = LENGTH - t
    size = _bounce(t / POP) if left > POP else _ease(left / POP)
    open_ = min(_ease((t - POP) / STRETCH), _ease((left - POP) / STRETCH))
    rare = item.get("percent") is not None and item["percent"] < RARE
    h = HEIGHT * size
    w = h + (WIDTH - HEIGHT) * open_
    cx, cy = SIZE[0] / 2, SIZE[1] / 2
    bar = pygame.Rect(round(cx - w / 2), round(cy - h / 2), round(w), round(h))
    if h < 4:
        return s
    gfx.rrect(s, gfx.SHEET, bar, h / 2)
    gfx.rrect(s, gfx.GOLD if rare else (255, 255, 255, 60), bar, h / 2, 2 if rare else 1)

    words = max(0.0, min(1.0, (open_ - 0.7) / 0.3))
    if words:
        s.set_clip((bar.x + HEIGHT, bar.y, bar.w - HEIGHT - 24, bar.h))
        x, room = bar.x + HEIGHT + 8, WIDTH - HEIGHT - 48
        turn = _ease((t - POP - STRETCH - READ) / TURN)         # 0: the name, 1: the description

        def line(text, y, size, color, bold, fade):
            if text and fade > 0:
                im = gfx.text(text, size, color, bold, max_w=room).copy()
                im.set_alpha(int(255 * fade * words))
                s.blit(im, (x, round(y - im.get_height() / 2)))
        up = -26 * turn
        note = percent_text(item.get("percent"))
        line(item.get("title"), cy + up - (13 if note else 0), 22, gfx.TEXT, True, 1 - turn)
        line(note, cy + up + 15, 16, gfx.GOLD if rare else gfx.TEXT_DIM, False, 1 - turn)
        about = gfx.wrap(item.get("description") or item.get("title") or "", 18, room, max_lines=2)
        for i, ln in enumerate(about):
            line(ln, cy + 26 * (1 - turn) + (i - (len(about) - 1) / 2) * 24, 18, gfx.TEXT, False, turn)
        s.set_clip(None)

    at, d = (bar.x + h / 2, cy), (HEIGHT - 20) * size
    if badge:
        im = pygame.transform.smoothscale(badge, (max(1, round(d * gfx.K)),) * 2)
        s.blit(gfx.Layer(im, gfx.K), (at[0] - d / 2, at[1] - d / 2))
    else:
        gfx.disc(s, gfx.PANEL_HI, at, d / 2)
    return s


def load_badge(path):
    """The badge as a big round picture, or None."""
    import pygame

    from .ui import gfx
    try:
        im = pygame.image.load(path).convert_alpha()
    except (pygame.error, OSError, TypeError):
        return None
    big = pygame.transform.smoothscale(im, (256, 256))
    mask = gfx.Layer(pygame.Surface((256, 256), pygame.SRCALPHA), 1)
    gfx.disc(mask, (255, 255, 255, 255), (128, 128), 128)
    big.blit(mask.real, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return big


# ---------------------------------------------------------------- the sound
RATE = 44100
# (frequency, start, length, loudness): a soft knock, then three bells climbing into an open chord
CHIME = [(185.0, 0.0, 0.16, 0.8), (554.4, 0.05, 0.9, 0.5), (740.0, 0.13, 1.1, 0.5), (1108.7, 0.22, 1.5, 0.6)]
RARE_CHIME = [*CHIME, (1480.0, 0.32, 1.7, 0.45), (2217.5, 0.42, 1.6, 0.25)]
BELL = ((1.0, 1.0, 1.0), (2.0, 0.35, 0.7), (3.01, 0.16, 0.45), (5.4, 0.06, 0.2))      # overtone, loudness, length


def chime(notes):
    out = [0.0] * int(RATE * max(start + length for _, start, length, _ in notes))
    for freq, start, length, loud in notes:
        for over, amp, lasts in BELL:
            n, first, step = int(RATE * length * lasts), int(RATE * start), 2 * math.pi * freq * over / RATE
            for i in range(min(n, len(out) - first)):
                out[first + i] += loud * amp * min(1.0, i / 90) * (1 - i / n) ** 3 * math.sin(step * i)
    top = max(map(abs, out))
    return array.array("h", (int(15000 * v / top) for v in out))


class Player:
    """Holds the sound card only while a chime plays."""

    def __init__(self):
        self.waves = {}
        threading.Thread(target=self._prepare, daemon=True).start()

    def _prepare(self):
        self.waves = {False: chime(CHIME), True: chime(RARE_CHIME)}

    def play(self, rare):
        import pygame
        if not self.waves:
            return
        try:
            pygame.mixer.init(RATE, -16, 1, 1024)
            pygame.mixer.Sound(buffer=self.waves[rare]).play()
        except (pygame.error, NotImplementedError):
            pass

    @staticmethod
    def stop():
        import pygame
        with contextlib.suppress(pygame.error, NotImplementedError):
            pygame.mixer.quit()


# ---------------------------------------------------------------- the window: Linux
class _Attributes(ctypes.Structure):
    _fields_ = [("background_pixmap", ctypes.c_ulong), ("background_pixel", ctypes.c_ulong),
                ("border_pixmap", ctypes.c_ulong), ("border_pixel", ctypes.c_ulong), ("bit_gravity", ctypes.c_int),
                ("win_gravity", ctypes.c_int), ("backing_store", ctypes.c_int), ("backing_planes", ctypes.c_ulong),
                ("backing_pixel", ctypes.c_ulong), ("save_under", ctypes.c_int), ("event_mask", ctypes.c_long),
                ("do_not_propagate_mask", ctypes.c_long), ("override_redirect", ctypes.c_int),
                ("colormap", ctypes.c_ulong), ("cursor", ctypes.c_ulong)]


class _Visual(ctypes.Structure):
    _fields_ = [("visual", ctypes.c_void_p), ("visualid", ctypes.c_ulong), ("screen", ctypes.c_int),
                ("depth", ctypes.c_int), ("c_class", ctypes.c_int), ("red", ctypes.c_ulong), ("green", ctypes.c_ulong),
                ("blue", ctypes.c_ulong), ("colormap_size", ctypes.c_int), ("bits_per_rgb", ctypes.c_int)]


class XWindow:
    """In Gaming Mode, the compositor shows one window marked as an "external overlay" over the game. It
    has to be on Steam's own display (:0, games get another one) and as big as the screen."""

    def __init__(self):
        self.x = x = ctypes.CDLL("libX11.so.6")
        for fn in (x.XOpenDisplay, x.XCreateGC, x.XCreateImage):
            fn.restype = ctypes.c_void_p
        for fn in (x.XRootWindow, x.XCreateColormap, x.XCreateWindow, x.XInternAtom):
            fn.restype = ctypes.c_ulong
        gaming = in_gaming_mode()
        name = b":0" if gaming else None
        display = x.XOpenDisplay(name) or x.XOpenDisplay(None)
        if not display:
            raise OSError("no X display")
        self.d = d = ctypes.c_void_p(display)
        screen = x.XDefaultScreen(d)
        self.screen = x.XDisplayWidth(d, screen), x.XDisplayHeight(d, screen)
        self.visual = _Visual()
        if not x.XMatchVisualInfo(d, screen, 32, 4, ctypes.byref(self.visual)):
            raise OSError("no transparent windows here")
        root = ctypes.c_ulong(x.XRootWindow(d, screen))
        self.size, self.at = self._place(gaming)
        a = _Attributes(override_redirect=1)
        a.colormap = x.XCreateColormap(d, root, ctypes.c_void_p(self.visual.visual), 0)
        w, h, px, py = (*self.screen, 0, 0) if gaming else (*self.size, *self.at)
        self.offset = self.at if gaming else (0, 0)
        # border pixel | background pixel | override redirect | colormap
        self.win = ctypes.c_ulong(x.XCreateWindow(d, root, px, py, w, h, 0, 32, 1, ctypes.c_void_p(self.visual.visual),
                                                  ctypes.c_ulong(1 << 3 | 1 << 1 | 1 << 9 | 1 << 13), ctypes.byref(a)))
        x.XStoreName(d, self.win, b"RetroHome achievement")
        if gaming:
            one = ctypes.c_ulong(1)
            x.XChangeProperty(d, self.win, ctypes.c_ulong(x.XInternAtom(d, b"GAMESCOPE_EXTERNAL_OVERLAY", 0)),
                              ctypes.c_ulong(6), 32, 0, ctypes.byref(one), 1)       # 6 = CARDINAL
        with contextlib.suppress(OSError, AttributeError):      # clicks go through to the game
            shape = ctypes.CDLL("libXext.so.6").XShapeCombineRectangles
            shape(d, self.win, 2, 0, 0, None, 0, 0, 0)
        self.gc = ctypes.c_void_p(x.XCreateGC(d, self.win, ctypes.c_ulong(0), None))

    def _place(self, gaming):
        from .ui import gfx
        k = self.screen[1] / 800
        gfx.set_view(k, round(self.screen[0] / k), 800)
        size = math.ceil(SIZE[0] * k), math.ceil(SIZE[1] * k)
        return size, ((self.screen[0] - size[0]) // 2, self.screen[1] - size[1] - round(28 * k))

    def show(self):
        self.x.XMapRaised(self.d, self.win)
        self.x.XSync(self.d, 0)

    def hide(self):
        self.x.XUnmapWindow(self.d, self.win)
        self.x.XSync(self.d, 0)

    def paint(self, surf):
        import pygame
        w, h = surf.get_size()
        data = ctypes.create_string_buffer(pygame.image.tobytes(surf.premul_alpha(), "BGRA"))
        img = self.x.XCreateImage(self.d, ctypes.c_void_p(self.visual.visual), 32, 2, 0, data, w, h, 32, 0)
        self.x.XPutImage(self.d, self.win, self.gc, ctypes.c_void_p(img), 0, 0, *self.offset, w, h)
        self.x.XSync(self.d, 0)
        self.x.XFree(ctypes.c_void_p(img))


# ---------------------------------------------------------------- the window: Windows
class WinWindow:
    def __init__(self):
        from .ui import gfx
        self.user, self.gdi = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32")
        with contextlib.suppress(OSError, AttributeError):
            ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
        for fn in (self.user.CreateWindowExW, self.user.GetDC, self.gdi.CreateCompatibleDC, self.gdi.CreateDIBSection,
                   self.gdi.SelectObject):
            fn.restype = ctypes.c_void_p
        sw, sh = self.user.GetSystemMetrics(0), self.user.GetSystemMetrics(1)
        k = sh / 800
        gfx.set_view(k, round(sw / k), 800)
        self.size = math.ceil(SIZE[0] * k), math.ceil(SIZE[1] * k)
        self.at = (sw - self.size[0]) // 2, sh - self.size[1] - round(28 * k)
        # see-through, always on top, never active, ignores the mouse, not in the taskbar
        style = 0x00080000 | 0x8 | 0x08000000 | 0x20 | 0x80
        hwnd = self.user.CreateWindowExW(style, "Static", "RetroHome achievement", 0x80000000, *self.at, *self.size,
                                         None, None, None, None)
        if not hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        self.hwnd = ctypes.c_void_p(hwnd)

    def show(self):
        self.user.ShowWindow(self.hwnd, 4)
        self.user.SetWindowPos(self.hwnd, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x1 | 0x2 | 0x10)

    def hide(self):
        self.user.ShowWindow(self.hwnd, 0)

    def paint(self, surf):
        import pygame
        w, h = surf.get_size()
        data = pygame.image.tobytes(surf.premul_alpha(), "BGRA")
        header, bits = (ctypes.c_uint32 * 10)(40, w, 2 ** 32 - h, 1 | 32 << 16), ctypes.c_void_p()
        screen = ctypes.c_void_p(self.user.GetDC(None))
        mem = ctypes.c_void_p(self.gdi.CreateCompatibleDC(screen))
        bmp = ctypes.c_void_p(self.gdi.CreateDIBSection(screen, header, 0, ctypes.byref(bits), None, 0))
        old = ctypes.c_void_p(self.gdi.SelectObject(mem, bmp))
        try:
            ctypes.memmove(bits, data, len(data))
            zero, size = (ctypes.c_long * 2)(0, 0), (ctypes.c_long * 2)(w, h)
            blend = (ctypes.c_ubyte * 4)(0, 0, 255, 1)          # use the picture's own transparency
            if not self.user.UpdateLayeredWindow(self.hwnd, screen, None, size, mem, zero, 0, blend, 2):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            self.gdi.SelectObject(mem, old)
            self.gdi.DeleteObject(bmp)
            self.gdi.DeleteDC(mem)
            self.user.ReleaseDC(None, screen)
        msg = (ctypes.c_ubyte * 64)()           # stay responsive, or Windows calls it "not responding"
        while self.user.PeekMessageW(msg, None, 0, 0, 1):
            self.user.DispatchMessageW(msg)


# ---------------------------------------------------------------- the program
def show(window, item, player=None):
    badge = load_badge(item.get("badge"))
    percent = item.get("percent")
    if player:
        player.play(percent is not None and percent < RARE)
    start = time.monotonic()
    window.paint(draw(item, badge, 0.0).real)
    window.show()
    while (t := time.monotonic() - start) < LENGTH:
        window.paint(draw(item, badge, t).real)
        time.sleep(max(0.0, 1 / 60 - (time.monotonic() - start - t)))
    window.hide()
    if player:
        player.stop()


def main():
    set_own_env("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    os.environ["SDL_VIDEODRIVER"] = "dummy"         # pygame only draws; the window is ours
    import pygame
    pygame.display.init()
    pygame.font.init()
    pygame.display.set_mode((1, 1))
    window, player = WinWindow() if IS_WINDOWS else XWindow(), Player()
    lines = queue.Queue()

    def read():
        for line in sys.stdin:
            lines.put(line)
        lines.put(None)             # RetroHome is gone, or the game is over
    threading.Thread(target=read, daemon=True).start()
    print("ready", flush=True)
    while (line := lines.get()) is not None:
        with contextlib.suppress(ValueError):
            show(window, json.loads(line), player)
    pygame.quit()


if __name__ == "__main__":
    main()
