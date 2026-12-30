"""Game art over the whole screen: fades from one picture to the next, and is darkened where text goes."""
import pygame

from . import gfx

DARK = (8, 9, 13)


def _ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _shade():
    """Dark at the top and along the bottom and left; the middle and right of the picture stay open.
    Worked out for a small picture and stretched, so there are no edges where a fade begins."""
    w, h = 96, 60
    small = pygame.Surface((w, h), pygame.SRCALPHA)
    for y in range(h):
        for x in range(w):
            u, v = x / (w - 1), y / (h - 1)
            light = 0.9 * (1 - 0.86 * _ease(1 - v / 0.5)) * (1 - 0.97 * _ease((v - 0.42) / 0.62))
            light *= 1 - 0.8 * _ease(1 - u / 0.8)
            small.set_at((x, y), (*DARK, round(255 * (1 - light))))
    return gfx.scale_to(small, (gfx.W, gfx.H))


class Backdrop:
    SHOT_SECS = 7.0         # how long each screenshot stays

    def __init__(self, app):
        self.app = app
        self.now = self.before = None       # (path, picture)
        self.fade = 1.0
        self.view = None        # canvas size the pictures were made for
        self.colors = {}        # path -> the colour it lights the room in
        self.game, self.shot_t, self.shot_i = None, 0.0, 0

    def update(self, dt):
        self.fade = min(1.0, self.fade + dt * 2.0)
        self.shot_t += dt
        if self.shot_t > self.SHOT_SECS:
            self.shot_t = 0.0
            self.shot_i += 1

    def _picture(self, game, settled):
        """(path, is it a screenshot): screenshots taking turns, else blurred box art."""
        art = self.app.artwork
        if not game or not art:
            return None, False
        shots = art.backgrounds(game) if self.app.config["screenshot_backgrounds"] and settled else []
        if shots:
            return shots[self.shot_i % len(shots)], True
        return art.get(game, fetch=settled), False

    def _make(self, path, im, shot):
        self.colors[path] = gfx.vivid(im)
        out = gfx.layer((gfx.W, gfx.H), alpha=False)
        out.fill(gfx.BG)
        w, h = im.get_size()
        if shot and w >= 900 and w > h * 1.5:           # made for a wide screen
            out.blit(gfx.wide(im, gfx.W, gfx.H), (0, 0))
        else:
            # The colours of the picture, far out of focus: all there is of a box (its title would be in the
            # way), and what a small screenshot stands in. That one isn't blown up further than it must be.
            out.blit(gfx.ambient(im, gfx.W, gfx.H), (0, 0))
            if shot:
                k = max(gfx.H / h, gfx.W * 0.72 / w)
                big = gfx.fade_left(gfx.pixels(im, round(w * k), round(h * k)), 0.6)
                out.blit(big, (gfx.W - round(w * k), (gfx.H - round(h * k)) // 2))
        out.blit(self.app.images.once(("shade", gfx.W, gfx.H), _shade), (0, 0))
        return gfx.opaque(out)

    def draw(self, s, game, settled=True):
        """settled: the player stays on this game, so it's worth fetching pictures for."""
        view = (gfx.W, gfx.H, gfx.K)
        if view != self.view:           # window or screen shape changed
            self.view, self.now, self.before = view, None, None
        if (game and game.id) != self.game:
            self.game, self.shot_t, self.shot_i = game and game.id, 0.0, 0
        path, shot = self._picture(game, settled)
        current = self.now[0] if self.now else None
        if path and path != current:
            surf = self.app.images.derive(("hero", gfx.W, gfx.H), path, lambda im: self._make(path, im, shot),
                                          aside=True)
            if surf:            # else: not decoded yet, try again next frame
                self.before, self.now, self.fade = self.now, (path, surf), 0.0
        elif not path and current and settled:
            self.before, self.now, self.fade = self.now, None, 0.0
        self.app.room = self.colors.get(self.now[0], gfx.DEFAULT_ROOM) if self.now else gfx.DEFAULT_ROOM
        self.app.room_art = self.now[0] if self.now else self.app.room_art
        new = self.now[1] if self.now else None
        if self.before and self.fade < 1:
            self.before[1].set_alpha(None if new else int(255 * (1 - self.fade)))
            s.blit(self.before[1], (0, 0))
        if new:
            new.set_alpha(int(255 * self.fade) if self.fade < 1 else None)
            s.blit(new, (0, 0))
