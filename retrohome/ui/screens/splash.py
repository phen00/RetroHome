"""Start-up: an old TV switching on. A bright line opens up into the first screen."""
import math

import pygame

from .. import gfx
from ..screen import Screen


class Splash(Screen):
    opaque = False
    lively = True
    LINE, LOGO, OPEN = 0.25, 1.15, 1.55         # when each part ends

    def __init__(self, app):
        super().__init__(app)
        self.t = 0.0

    def update(self, dt):
        if self.t == 0.0:
            self.app.sounds.play("launch")
        self.t += dt
        if self.t > self.OPEN:
            self.app.stack.remove(self)

    def on_action(self, a):
        self.t = max(self.t, self.LOGO)         # any button skips to the opening

    def draw(self, s):
        t, cx, cy = self.t, gfx.W / 2, gfx.H / 2
        if t < self.LOGO:
            s.fill((3, 3, 5))
            f = min(1.0, t / self.LINE)
            w = gfx.W * 0.6 * (1 - (1 - f) ** 3)
            glow = max(0.0, 1 - max(0.0, t - self.LINE) / 0.5)
            if glow:
                gfx.rrect(s, (*gfx.accent, int(70 * glow)), (cx - w / 2 - 12, cy - 9, w + 24, 18), 9)
                gfx.rrect(s, (255, 255, 255, int(255 * glow)), (cx - w / 2, cy - 1.5, w, 3), 1)
            shown = min(1.0, max(0.0, t - self.LINE) / 0.35)
            if shown:
                name = gfx.text("RetroHome", 76, gfx.TEXT, True).copy()
                name.set_alpha(int(255 * shown))
                s.blit(name, name.get_rect(center=(cx, cy)))
            return
        # the black parts slide away from the middle
        f = min(1.0, (t - self.LOGO) / (self.OPEN - self.LOGO))
        gap = gfx.H / 2 * (1 - math.cos(f * math.pi)) / 2
        s.fill((3, 3, 5), pygame.Rect(0, 0, gfx.W, cy - gap))
        s.fill((3, 3, 5), pygame.Rect(0, cy + gap, gfx.W, gfx.H - cy - gap + 1))
        for y in (cy - gap, cy + gap):
            gfx.rrect(s, (*gfx.accent, int(200 * (1 - f))), (0, y - 1.5, gfx.W, 3), 0)

    def hints(self):
        return []
