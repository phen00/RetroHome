"""Per-game achievement list."""
from ...progression import earned, tally
from ...retroach import media_url
from .. import gfx
from ..screen import Screen
from ..widgets import list_rows, move, pills
from .common import badge, draw_icon_slot, fmt_int, tile_surface, url_image

FILTERS = ["All", "Locked", "Unlocked"]


class Achievements(Screen):
    def __init__(self, app, game=None, ra_id=0, title="", console="", icon=""):
        super().__init__(app)
        self.ra_id = game.ra_game_id if game else int(ra_id or 0)
        self.game = game or app.library.by_ra.get(self.ra_id)      # the copy in the library, if there is one
        self.title = self.game.display_title if self.game else title
        self.console = self.game.system.name if self.game else console
        self.icon = icon
        self.sel = 0
        self.scroll = 0
        self.filter = 0
        app.ra.game_progress(self.ra_id, force=True)

    @classmethod
    def for_ra_game(cls, app, entry):
        """From a RetroAchievements list entry (completion progress / recent unlock)."""
        return cls(app, ra_id=entry.get("GameID"), title=entry.get("Title") if "MaxPossible" in entry
                   else entry.get("GameTitle", ""), console=entry.get("ConsoleName", ""),
                   icon=media_url(entry.get("ImageIcon") or entry.get("GameIcon") or ""))

    @property
    def prog(self):
        return self.app.ra.progress.get(self.ra_id)

    def _items(self):
        achs = list(((self.prog or {}).get("Achievements") or {}).values())
        achs.sort(key=lambda a: int(a.get("DisplayOrder") or 0))
        if self.filter == 1:
            return [a for a in achs if not earned(a)]
        if self.filter == 2:
            return sorted((a for a in achs if earned(a)), key=earned, reverse=True)
        return sorted(achs, key=lambda a: not earned(a))

    def on_action(self, a):
        if a == "b":
            self.app.pop()
        elif a in ("up", "down", "lb", "rb"):
            n = len(self._items())
            if n:
                self.sel = move(self.sel, a, n, 6)
        elif a == "y":
            self.filter = (self.filter + 1) % len(FILTERS)
            self.sel = self.scroll = 0
        elif a == "x":
            self.app.ra.game_progress(self.ra_id, force=True)
            self.app.toast("Refreshing…")
        elif a == "a" and self.game:
            self.app.launch(self.game)

    def draw(self, s):
        prog = self.prog
        icon = url_image(self.app, media_url(prog.get("ImageIcon", "")) if prog else self.icon, 96, radius=12)
        if icon is None and self.game:
            icon = tile_surface(self.app, self.game, 96, 12)
        draw_icon_slot(s, (60, 40, 96, 96), icon, 12)
        tx = 180
        gfx.blit_text(s, self.title or (prog or {}).get("Title", ""), (tx, 42), 32, gfx.TEXT, True,
                      max_w=gfx.W - tx - 60)
        console = self.console or (prog or {}).get("ConsoleName", "")
        gfx.blit_text(s, console + ("" if self.game else "  ·  not in your library"), (tx, 86), 17, gfx.TEXT_DIM)
        if not prog:
            gfx.blit_text(s, "Loading achievements…", (60, 200), 22, gfx.TEXT_DIM)
            return
        n = tally(prog)
        gfx.blit_text(s, f"{n.got} / {n.total} unlocked  ·  {fmt_int(n.points)} / {fmt_int(n.points_total)} points",
                      (tx, 112), 17, gfx.GOLD, True)
        gfx.progress_bar(s, (tx, 140, 500, 8), n.frac, gfx.GOLD if n.complete else gfx.ACCENT_HI)
        pills(s, FILTERS, self.filter, 104, right=gfx.W - 60, size=16, h=34, gap=8)
        items = self._items()
        if not items:
            gfx.blit_text(s, "Nothing here.", (60, 200), 20, gfx.TEXT_FAINT)
            return
        players = int(prog.get("NumDistinctPlayers") or 0)
        for i, r in list_rows(self, s, len(items), 180, 88):
            a = items[i]
            got = earned(a)
            draw_icon_slot(s, (r.x + 8, r.y + 7, 64, 64),
                           badge(self.app, a.get("BadgeName", "00000"), 64, locked=not got), 8)
            gfx.blit_text(s, a.get("Title", ""), (r.x + 88, r.y + 12), 20, gfx.TEXT if got else gfx.TEXT_DIM, True,
                          max_w=r.w - 330)
            gfx.blit_text(s, a.get("Description", ""), (r.x + 88, r.y + 42), 16, gfx.TEXT_DIM, max_w=r.w - 330)
            gfx.blit_text(s, f"{a.get('Points', 0)} pts", (r.right - 20, r.y + 12), 18, gfx.GOLD, True,
                          anchor="topright")
            note, col = "", gfx.TEXT_FAINT
            if got:
                note, col = f"Unlocked {got[:10]}" + (" · Hardcore" if a.get("DateEarnedHardcore") else ""), gfx.GREEN
            elif players:
                note = f"{100 * int(a.get('NumAwarded') or 0) / players:.1f}% of players"
            gfx.blit_text(s, note, (r.right - 20, r.y + 44), 14, col, anchor="topright")

    def hints(self):
        return [*([("a", "Play")] if self.game else []), ("y", "Filter"), ("x", "Refresh"), ("b", "Back")]
