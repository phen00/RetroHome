"""Icons, from Phosphor (phosphoricons.com, MIT licence): assets/fonts/Phosphor-Fill.ttf holds
just these, mostly filled, some (search, refresh, power, swap) from the bold set."""
from . import gfx

library, trophy, search, gear = "\ue464", "\ue67e", "\ue30c", "\ue270"
heart, play, clock, download = "\ue2a8", "\ue3d0", "\ue19a", "\ue20c"
person, friends, refresh, swap = "\ue4c2", "\ue4d6", "\ue094", "\ue756"
power, home, pad, check = "\ue3da", "\ue2c2", "\ue26e", "\ue184"
save, load, fast, pictures = "\ue248", "\ue1a0", "\ue6a6", "\ue836"


def draw(s, icon, center, size, color):
    gfx.icon(s, icon, center, size, color)
