"""Small line icons for the top bar, drawn with code. Each takes (layer, size) and a colour."""
import math

from . import gfx


def library(big, n, col):
    q, g = n * 0.36, n * 0.12
    for x in (n / 2 - q - g / 2, n / 2 + g / 2):
        for y in (n / 2 - q - g / 2, n / 2 + g / 2):
            gfx.draw.rect(big, col, (x, y, q, q), border_radius=n * 0.07)


def trophy(big, n, col):
    w = n * 0.08
    gfx.draw.circle(big, col, (n * 0.24, n * 0.3), n * 0.16, w)
    gfx.draw.circle(big, col, (n * 0.76, n * 0.3), n * 0.16, w)
    gfx.draw.rect(big, col, (n * 0.24, n * 0.1, n * 0.52, n * 0.3))
    gfx.draw.circle(big, col, (n * 0.5, n * 0.38), n * 0.26)
    gfx.draw.rect(big, col, (n * 0.45, n * 0.6, n * 0.1, n * 0.2))
    gfx.draw.rect(big, col, (n * 0.28, n * 0.8, n * 0.44, n * 0.1), border_radius=n * 0.04)


def search(big, n, col):
    gfx.draw.circle(big, col, (n * 0.42, n * 0.42), n * 0.32, n * 0.1)
    a, b, w = n * 0.63, n * 0.9, n * 0.055
    gfx.draw.polygon(big, col, [(a - w, a + w), (a + w, a - w), (b + w, b - w), (b - w, b + w)])


def gear(big, n, col):
    c = n / 2
    for i in range(8):
        t = math.radians(i * 45)
        x, y = math.cos(t), math.sin(t)
        # (how far out, how far to the side) of a tooth's corners
        tooth = ((0.26, 0.09), (0.47, 0.07), (0.47, -0.07), (0.26, -0.09))
        gfx.draw.polygon(big, col, [(c + n * (x * far - y * side), c + n * (y * far + x * side))
                                    for far, side in tooth])
    gfx.draw.circle(big, col, (c, c), n * 0.34, n * 0.18)


def heart(big, n, col):
    for x in (0.29, 0.71):
        gfx.draw.circle(big, col, (n * x, n * 0.33), n * 0.27)
    gfx.draw.polygon(big, col, [(n * x, n * y) for x, y in ((0.055, 0.46), (0.945, 0.46), (0.5, 0.95))])


def play(big, n, col):
    gfx.draw.polygon(big, col, [(n * 0.08, 0), (n * 0.08, n), (n * 0.96, n / 2)])


def clock(big, n, col):
    gfx.draw.circle(big, col, (n / 2, n / 2), n * 0.46)
    for hand in ((0.45, 0.2, 0.1, 0.37), (0.45, 0.47, 0.28, 0.1)):         # cut out of the face
        gfx.draw.rect(big, (0, 0, 0, 0), [n * v for v in hand])


def draw(s, icon, center, size, color):
    gfx.sprite(s, ("icon", icon.__name__, color), center, size, lambda big, n: icon(big, n, color))
