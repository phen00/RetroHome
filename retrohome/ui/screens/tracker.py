"""Full achievement tracker: recent unlocks and games in progress."""
from ...retroach import media_url
from .. import gfx
from ..screen import Screen
from ..widgets import list_rows, move, tabs
from .achievements import Achievements
from .common import badge, draw_icon_slot, fmt_int, url_image

TABS = ["Recently unlocked", "In progress", "Completed"]


class Tracker(Screen):
    quick_menu = True

    def __init__(self, app, tab=0, on_pick=None):
        super().__init__(app)
        self.tab = tab
        self.sel = 0
        self.scroll = 0
        self.on_pick = on_pick      # on_pick(category, game): show it on the home screen

    def _items(self):
        ra = self.app.ra
        return [lambda: ra.recent, lambda: ra.in_progress, lambda: ra.completed][self.tab]()

    def _show_tab(self, i):
        self.tab, self.sel, self.scroll = i, 0, 0

    def _local(self, item):
        return self.app.library.by_ra.get(int(item.get("GameID") or 0))

    def on_action(self, a):
        items = self._items()
        if a == "b":
            self.app.pop()
        elif a in ("lb", "left", "rb", "right"):
            self._show_tab((self.tab + (1 if a in ("rb", "right") else -1)) % len(TABS))
        elif a == "y":
            self.app.ra.refresh(force=True)
            self.app.toast("Refreshing…")
        elif not items:
            return
        elif a in ("up", "down"):
            self.sel = move(self.sel, a, len(items))
        elif a == "a":
            self.app.push(Achievements.for_ra_game(self.app, items[self.sel]))
        elif a == "x":
            game = self._local(items[self.sel])
            if not game:
                self.app.toast("That game isn't in your library")
                return
            self.app.pop()
            if self.on_pick:
                self.on_pick("home", game)

    def draw(self, s):
        ra = self.app.ra
        gfx.blit_text(s, "Achievement Tracker", (60, 40), 34, gfx.TEXT, True)
        if ra.profile:
            p = ra.profile
            right = gfx.W - 60
            draw_icon_slot(s, (right - 48, 34, 48, 48),
                           url_image(self.app, media_url(p.get("UserPic", "")), 48, circle=True), 24)
            gfx.blit_text(s, p.get("User", ""), (right - 64, 36), 20, gfx.TEXT, True, anchor="topright")
            gfx.blit_text(s, f"{fmt_int(p.get('TotalPoints', 0))} pts", (right - 64, 62), 16, gfx.TEXT_DIM,
                          anchor="topright")
        tabs(s, TABS, self.tab, 98, x=60, on_tap=self._show_tab)
        items = self._items()
        if not items:
            gfx.blit_text(s, "Loading…" if ra.loading else ra.error or "Nothing here yet.", (60, 180), 20,
                          gfx.TEXT_FAINT)
            return
        for i, r in list_rows(self, s, len(items), 160, 80):
            (self._unlock_row if self.tab == 0 else self._game_row)(s, r, items[i])

    def _unlock_row(self, s, r, it):
        draw_icon_slot(s, (r.x + 7, r.y + 7, 56, 56), badge(self.app, it.get("BadgeName", "00000"), 56), 8)
        w = r.w - 80 - 340
        gfx.blit_text(s, it.get("Title", ""), (r.x + 80, r.y + 10), 19, gfx.TEXT, True, max_w=w)
        gfx.blit_text(s, it.get("Description", ""), (r.x + 80, r.y + 38), 15, gfx.TEXT_DIM, max_w=w)
        hc = " · HC" if str(it.get("HardcoreMode")).lower() in ("1", "true") else ""
        gfx.blit_text(s, f"{it.get('Points', 0)} pts{hc}", (r.right - 20, r.y + 10), 17, gfx.TEXT_DIM, True,
                      anchor="topright")
        gfx.blit_text(s, f"{it.get('GameTitle', '')}  ·  {str(it.get('Date', ''))[:10]}", (r.right - 20, r.y + 40), 14,
                      gfx.TEXT_DIM, anchor="topright", max_w=320)

    def _game_row(self, s, r, it):
        draw_icon_slot(s, (r.x + 7, r.y + 7, 56, 56),
                       url_image(self.app, media_url(it.get("ImageIcon", "")), 56, radius=8), 8)
        got, total = int(it.get("NumAwarded") or 0), int(it.get("MaxPossible") or 1)
        gfx.blit_text(s, it.get("Title", ""), (r.x + 80, r.y + 10), 19, gfx.TEXT, True, max_w=r.w - 330)
        gfx.blit_text(s, it.get("ConsoleName", ""), (r.x + 80, r.y + 38), 15, gfx.TEXT_DIM, max_w=r.w - 480)
        gfx.blit_text(s, f"{got} / {total}", (r.right - 20, r.y + 10), 17, gfx.TEXT, True, anchor="topright")
        gfx.progress_bar(s, (r.right - 220, r.y + 43, 200, 8), got / total)
        if self._local(it):
            gfx.blit_text(s, "In your library", (r.right - 240, r.y + 38), 14, gfx.accent, anchor="topright")

    def hints(self):
        items = self._items()
        h = [("a", "Achievements")] if items else []
        if items and self._local(items[min(self.sel, len(items) - 1)]):
            h.append(("x", "Show on Home"))
        return [*h, ("lb", ""), ("rb", "Tabs"), ("y", "Refresh"), ("b", "Back")]
