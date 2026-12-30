"""Per-game achievement list."""
from ...progression import earned, tally
from ...retroach import media_url
from .. import gfx
from ..screen import Screen
from ..widgets import list_rows, move, tabs
from .common import badge, day, draw_icon_slot, fmt_int, tile_surface, url_image

FILTERS = ["All", "Locked", "Unlocked"]


def about(console, info, times):
    """What kind of game it is, in a few words; only what RetroAchievements knows."""
    info = info or {}
    genre = (info.get("Genre") or "").split(",")[0].strip()
    year = str(info.get("Released") or "")[:4]
    beat = (times.get("beat_hc") or times.get("beat") or 0) / 3600
    length = "" if not beat else f"about {round(beat)} hours to beat" if beat >= 1.5 else \
        f"about {max(5, round(beat * 12) * 5)} minutes to beat"
    return [x for x in (console, genre, year if year.isdigit() else "", length) if x]


class Achievements(Screen):
    quick_menu = True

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

    def _show(self, i):
        self.filter, self.sel, self.scroll = i, 0, 0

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
            self._show((self.filter + 1) % len(FILTERS))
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
        words = ", ".join(about(console, prog, self.app.ra.game_times(self.ra_id)))
        gfx.blit_text(s, words, (tx, 86), 17, gfx.TEXT_DIM, max_w=gfx.W - tx - 60)
        if not prog:
            gfx.blit_text(s, "Loading achievements…", (60, 200), 22, gfx.TEXT_DIM)
            return
        n = tally(prog)
        gfx.blit_text(s, f"{n.got} of {n.total} unlocked, {fmt_int(n.points)} of {fmt_int(n.points_total)} points",
                      (tx, 112), 17, gfx.TEXT, True)
        gfx.progress_bar(s, (tx, 140, 500, 8), n.frac)
        tabs(s, FILTERS, self.filter, 104, right=gfx.W - 60, on_tap=self._show)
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
            gfx.blit_text(s, f"{a.get('Points', 0)} pts", (r.right - 20, r.y + 12), 18, gfx.TEXT_DIM, True,
                          anchor="topright")
            note = ""
            if got:
                note = day(got) + (", hardcore" if a.get("DateEarnedHardcore") else "")
            elif players:
                note = f"{100 * int(a.get('NumAwarded') or 0) / players:.1f}% of players"
            gfx.blit_text(s, note, (r.right - 20, r.y + 44), 15, gfx.TEXT_FAINT, anchor="topright")

    def hints(self):
        play = [("a", "Play")] if self.game and not self.app.playing else []
        return [*play, ("y", "Filter"), ("x", "Refresh"), ("b", "Back")]
