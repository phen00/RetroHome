"""The in-game menu: a button combo pauses the game and opens this over it."""
import pygame

from ...ingame import ACTIONS
from ...padstyle import combo_label
from ...progression import earned, tally
from .. import gfx, icons
from .achievements import Achievements
from .common import badge, blurred_art, draw_icon_slot, fmt_hours, tile_surface
from .control import ControlBar
from .menu import Menu


class Overlay(ControlBar):
    closes = ("b", "guide")             # not Start: it's part of the combo that opens this

    def __init__(self, app, playing, shot=None, quitting=False):
        super().__init__(app)
        self.playing, self.game = playing, playing.game
        emu = playing.emulator
        self.items = [(icons.play, "Resume", self.resume)]
        if emu.can("save"):
            self.items += [(icons.save, "Save state", lambda: playing.close_menu("save")),
                           (icons.load, "Load state", lambda: playing.close_menu("load"))]
        if emu.can("fast"):
            self.items.append((icons.fast, "Normal speed" if emu.fast else "Fast-forward",
                               lambda: playing.close_menu("fast")))
        has_set = app.ra.enabled and self.game.ra_game_id
        if has_set:
            self.items.append((icons.trophy, "Achievements", self._achievements))
        self.items += [(icons.pad, "Button combos", self._combos),
                       (icons.power, "Quit game", lambda: playing.close_menu("quit"))]
        self.sel = len(self.items) - 1 if quitting else 0
        self.cards = [(self._draw_game, self._achievements if has_set else self.resume)]
        # and what to go for next: the ones most players have and you don't
        achs = (self.prog.get("Achievements") or {}).values()
        locked = sorted((a for a in achs if not earned(a)), key=lambda a: -int(a.get("NumAwarded") or 0))
        self.cards += [(lambda s, r, a=a: self._draw_next(s, r, a), self._achievements)
                       for a in locked[:3 if gfx.W > 1500 else 2]]
        self.shot = None
        if shot:
            w, h, data = shot
            self.shot = pygame.image.frombuffer(data, (w, h), "BGRA").convert()

    @property
    def prog(self):
        return (self.app.ra.progress.get(self.game.ra_game_id) if self.game.ra_game_id else None) or {}

    def resume(self):
        self.playing.close_menu()

    close = resume

    def _achievements(self):
        self.app.push(Achievements(self.app, self.game))

    def _combos(self):
        combos, emu = self.playing.combos.combos, self.playing.emulator
        family = self.app.input.pad_family
        items = [(combo_label(family, combos.get(a, ())) or "None",
                  label if emu.can(a) else f"{label} (not in this emulator)", None) for a, label in ACTIONS.items()]
        self.app.push(Menu(self.app, "Button combos", "Change them in RetroHome's settings, under Emulators.", items,
                           on_back=self.app.pop))

    def _draw_game(self, s, r):
        s.blit(tile_surface(self.app, self.game, 72, 12), (r.x + 18, r.y + 18))
        x, w = r.x + 106, r.w - 122
        lines = gfx.wrap(self.game.display_title, 19, w, True, max_lines=2)
        for i, ln in enumerate(lines):
            gfx.blit_text(s, ln, (x, r.y + 20 + i * 24), 19, gfx.TEXT, True, max_w=w)
        gfx.blit_text(s, fmt_hours(self.playing.seconds), (x, r.y + 24 + len(lines) * 24), 15, gfx.TEXT_DIM)
        if self.prog:
            t = tally(self.prog)
            gfx.blit_text(s, f"{t.got}/{t.total}", (r.right - 18, r.bottom - 28), 15, gfx.TEXT, True, anchor="midright")
            gfx.progress_bar(s, (r.x + 18, r.bottom - 31, r.w - 100, 5), t.frac)

    def _draw_next(self, s, r, a):
        draw_icon_slot(s, (r.x + 18, r.y + 18, 52, 52), badge(self.app, a.get("BadgeName", "00000"), 52), 8)
        x, w = r.x + 84, r.w - 100
        gfx.blit_text(s, a.get("Title", ""), (x, r.y + 18), 17, gfx.TEXT, True, max_w=w)
        players = int(self.prog.get("NumDistinctPlayers") or 0)
        if players:
            gfx.blit_text(s, f"{100 * int(a.get('NumAwarded') or 0) / players:.0f}% of players have it",
                          (x, r.y + 43), 14, gfx.TEXT_FAINT, max_w=w)
        for i, ln in enumerate(gfx.wrap(a.get("Description", ""), 15, r.w - 36, max_lines=2)):
            gfx.blit_text(s, ln, (r.x + 18, r.y + 86 + i * 22), 15, gfx.TEXT_DIM)

    def draw(self, s):
        if self.shot:
            im = self.app.images.once(("ingame", id(self), gfx.W, gfx.H, gfx.K), lambda: gfx.cover(
                self.shot, gfx.W, gfx.H))
            s.blit(im, (0, 0))
        else:
            blurred_art(self.app, s, self.game)
        gfx.dim(s, (0, 0, 0, int(80 * self.slide)))
        self.draw_bar(s)

    def hints(self):
        return [("a", "Select"), ("b", "Resume")]
