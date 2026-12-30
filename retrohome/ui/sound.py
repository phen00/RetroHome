"""Menu sounds: short, quiet blips made from sine waves, so there are no sound files to ship.

The sound device is only open while the menus are on screen: it's released before a game starts, and
everything here is silent when sounds are off or there is no sound card."""
import array
import math

import pygame

RATE = 22050
VOLUME = 0.22

# name -> [(frequency, start, length)] in Hz and seconds
SOUNDS = {
    "move": [(1318, 0.0, 0.035)],
    "ok": [(988, 0.0, 0.06), (1319, 0.045, 0.09)],
    "back": [(988, 0.0, 0.05), (740, 0.04, 0.08)],
    "tab": [(1109, 0.0, 0.05)],
    "launch": [(523, 0.0, 0.5), (784, 0.09, 0.5), (1047, 0.18, 0.6), (1568, 0.27, 0.7)],
    "award": [(784, 0.0, 0.3), (988, 0.12, 0.3), (1175, 0.24, 0.3), (1568, 0.36, 0.9)],
}
FOR_ACTION = {"up": "move", "down": "move", "left": "move", "right": "move", "a": "ok", "b": "back", "lb": "tab",
              "rb": "tab", "x": "ok", "y": "ok", "start": "ok", "select": "ok"}


def _wave(notes):
    total = max(start + length for _, start, length in notes)
    out = array.array("h", bytes(2 * int(RATE * total)))
    for freq, start, length in notes:
        first, n = int(RATE * start), int(RATE * length)
        for i in range(min(n, len(out) - first)):
            fade = min(1.0, i / 60) * (1 - i / n) ** 2      # no click at the start, soft end
            v = math.sin(2 * math.pi * freq * i / RATE) + 0.25 * math.sin(4 * math.pi * freq * i / RATE)
            out[first + i] = max(-32767, min(32767, out[first + i] + int(9000 * v * fade)))
    return out


class Sounds:
    def __init__(self, enabled=True):
        self._loaded = {}
        self._on = False
        if enabled:
            self.open()

    def open(self):
        if self._on:
            return
        try:
            pygame.mixer.init(RATE, -16, 1, 512)
            self._loaded = {name: pygame.mixer.Sound(buffer=_wave(notes)) for name, notes in SOUNDS.items()}
            for s in self._loaded.values():
                s.set_volume(VOLUME)
            self._on = True
        except (pygame.error, NotImplementedError):     # no sound card: stay silent
            self.close()

    def close(self):
        self._loaded = {}
        self._on = False
        try:
            pygame.mixer.quit()
        except (pygame.error, NotImplementedError):
            pass

    def play(self, name):
        s = self._loaded.get(name)
        if s:
            s.play()

    def for_action(self, a):
        self.play(FOR_ACTION.get(a, ""))
