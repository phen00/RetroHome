"""The in-game menu: a button combo pauses the game and opens this over it."""
import pygame

from .. import gfx
from ..screen import Screen
from ..widgets import row_box, tap_row, zone
from .achievements import Achievements
from .common import battery, blurred_art, fmt_hours
from .menu import Menu

WIDTH = 420


class Overlay(Screen):
    def __init__(self, app, playing, shot=None, quitting=False):
        super().__init__(app)
        self.playing, self.game = playing, playing.game
        emu = playing.emulator
        self.items = [("Resume", self.resume)]
        if emu.can("save"):
            self.items += [("Save state", lambda: playing.close_menu("save")),
                           ("Load state", lambda: playing.close_menu("load"))]
        if emu.can("fast"):
            self.items.append(("Normal speed" if emu.fast else "Fast-forward", lambda: playing.close_menu("fast")))
        if app.ra.enabled and self.game.ra_game_id:
            self.items.append(("Achievements", self._achievements))
        self.items += [("Button combos", self._combos), ("Quit game", self._quit)]
        self.sel = len(self.items) - 1 if quitting else 0
        self.slide = 0.0 if app.config["animations"] else 1.0
        self.shot = None
        if shot:
            w, h, data = shot
            self.shot = pygame.image.frombuffer(data, (w, h), "BGRA").convert()

    def resume(self):
        self.playing.close_menu()

    def _achievements(self):
        self.app.push(Achievements(self.app, self.game))

    def _combos(self):
        from ...ingame import ACTIONS
        from ...padstyle import combo_label
        combos, emu = self.playing.combos.combos, self.playing.emulator
        family = self.app.input.pad_family
        items = [(combo_label(family, combos.get(a, ())) or "None",
                  label if emu.can(a) else f"{label} (not in this emulator)", None) for a, label in ACTIONS.items()]
        self.app.push(Menu(self.app, "Button combos", "Change them in RetroHome's settings, under Emulators.", items,
                           on_back=self.app.pop))

    def _quit(self):
        self.playing.close_menu("quit")

    def on_action(self, a):
        if a in ("b", "guide"):
            self.resume()
        elif a in ("up", "down"):
            self.sel = (self.sel + (1 if a == "down" else -1)) % len(self.items)
        elif a == "a":
            self.items[self.sel][1]()

    def update(self, dt):
        self.slide = min(1.0, self.slide + dt * 7)

    def draw(self, s):
        out = 1 - (1 - self.slide) ** 3
        if self.shot:
            im = self.app.images.once(("ingame", id(self), gfx.W, gfx.H, gfx.K), lambda: gfx.cover(
                self.shot, gfx.W, gfx.H))
            s.blit(im, (0, 0))
        else:
            blurred_art(self.app, s, self.game)
        gfx.dim(s, (0, 0, 0, int(140 * out)))
        zone((0, 0, gfx.W, gfx.H), self.resume)
        x = int(WIDTH * (out - 1))
        gfx.rrect(s, gfx.SHEET, (x, 0, WIDTH, gfx.H), 0)
        zone((x, 0, WIDTH, gfx.H), lambda: None)
        left, right = x + 32, x + WIDTH - 32
        battery(self.app, s, right, 48)
        y = 84
        for ln in gfx.wrap(self.game.display_title, 27, WIDTH - 64, True, max_lines=2):
            gfx.blit_text(s, ln, (left, y), 27, gfx.TEXT, True)
            y += 34
        gfx.blit_text(s, fmt_hours(self.playing.seconds), (left, y + 4), 16, gfx.TEXT_DIM)
        y += 50
        prog = self.app.ra.progress.get(self.game.ra_game_id) if self.game.ra_game_id else None
        if prog:
            from ...progression import tally
            t = tally(prog)
            gfx.progress_bar(s, (left, y, WIDTH - 64, 5), t.frac, gfx.accent)
            y += 26
        for i, (label, _) in enumerate(self.items):
            r = pygame.Rect(x + 20, y, WIDTH - 40, 52)
            row_box(s, r, i == self.sel)
            zone(r, tap_row(self, i))
            gfx.blit_text(s, label, (r.x + 16, r.centery), 21, gfx.TEXT if i == self.sel else gfx.TEXT_DIM, True,
                          anchor="midleft")
            if label == "Achievements" and prog:
                gfx.blit_text(s, f"{t.got} / {t.total}", (r.right - 16, r.centery), 16, gfx.TEXT_DIM, anchor="midright")
            y += 60

    def hints(self):
        return [("a", "Select"), ("b", "Resume")]
