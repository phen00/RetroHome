"""The quick menu: Start or the Xbox / PS button brings it up from the bottom on any main screen."""
from .. import gfx, icons
from .common import draw_icon_slot, url_image
from .control import ControlBar, person_card
from .library_grid import LibraryGrid
from .profile import FRIENDS, Profile
from .settings import Settings
from .store import Store
from .users import UserSelect, avatar


class QuickMenu(ControlBar):
    opaque = False

    def __init__(self, app):
        super().__init__(app)
        ra = app.ra.enabled
        items = [(icons.home, "Home", app.home) if len(app.stack) > 1 else None,
                 (icons.library, "Game library", lambda: self._go(LibraryGrid)),
                 (icons.trophy, "RA Library", lambda: self._go(Store)) if ra else None,
                 (icons.search, "Search", lambda: self._go(lambda a: Store(a, search=True))) if ra else None,
                 (icons.person, "Profile", lambda: self._go(Profile)),
                 (icons.friends, "Friends", self._friends) if ra else None,
                 (icons.refresh, "Rescan games", self._rescan),
                 (icons.swap, "Switch user", lambda: self._go(lambda a: UserSelect(a, switching=True))),
                 (icons.gear, "Settings", lambda: self._go(Settings)),
                 (icons.power, "Quit RetroHome", self._quit)]
        self.items = [i for i in items if i]
        self.cards = [(self._draw_me, lambda: self._go(Profile)),
                      *((lambda s, r, f=f: self._draw_friend(s, r, f), self._friends) for f in app.friends.playing[:2])]

    def _go(self, screen):
        """Main screens open on top of Home, so B always leads back there."""
        self.app.home()
        self.app.push(screen(self.app))

    def _friends(self):
        self._go(lambda a: Profile(a, tab=FRIENDS))
        self.app.friends.refresh(every=30)

    def _rescan(self):
        self.app.toast("Looking for new games…")
        self.app.rescan()

    def _quit(self):
        self.app.dialog("Quit RetroHome?", "", [("Quit", self.app.quit), ("Cancel", None)])

    def choose(self, then):
        self.app.pop()
        then()

    def _draw_me(self, s, r):
        app = self.app
        p = app.ra.prog
        name = (app.ra.profile or {}).get("User") or app.config["name"]
        person_card(s, r, lambda c, d: avatar(app, s, app.config.profile, c, d), name,
                    f"Level {p.level}" if p else "Your profile", p.frac if p else 0.0)

    def _draw_friend(self, s, r, f):
        def picture(c, d):
            draw_icon_slot(s, (c[0] - d / 2, c[1] - d / 2, d, d), url_image(self.app, f["pic"], d, circle=True), d // 2)
        person_card(s, r, picture, f["user"], f"Playing {f['game']}" if f["game"] else "Playing now")

    def draw(self, s):
        gfx.dim(s, (0, 0, 0, int(130 * self.slide)))
        self.draw_bar(s)

    def hints(self):
        return [("a", "Open"), ("b", "Close")]
