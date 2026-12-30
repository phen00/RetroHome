"""Per-game achievement list."""
import pygame

from ...progression import earned, tally
from ...retroach import media_url
from .. import gfx
from ..screen import Screen
from ..widgets import MARGIN, list_rows, move, tabs
from .common import badge, blurred_art, day, draw_icon_slot, fmt_int, header, tile_surface, url_image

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

    def _art(self):
        """Whose art is behind the list."""
        return self.game or self.app.store_games.get(self.ra_id)

    def draw(self, s):
        prog = self.prog
        art = self._art()
        if art and self.app.artwork.get(art, fetch=False):
            blurred_art(self.app, s, art)
            gfx.dim(s, (0, 0, 0, 176))
        header(self.app, s, "Achievements")
        # ---- the game, at the left
        side = pygame.Rect(MARGIN, 118, 284 if gfx.W > 1150 else 232, gfx.H - 118 - 60)
        gfx.card(s, side, radius=16)
        size = 128
        if self.game:
            tile = tile_surface(self.app, self.game, size, 16)
        else:
            tile = url_image(self.app, media_url(prog.get("ImageIcon", "")) if prog else self.icon, size, radius=16)
        x, w = side.x + 24, side.w - 48
        draw_icon_slot(s, (x, side.y + 24, size, size), tile, 16)
        y = side.y + 24 + size + 22
        for ln in gfx.wrap(self.title or (prog or {}).get("Title", ""), 24, w, True, max_lines=3):
            gfx.blit_text(s, ln, (x, y), 24, gfx.TEXT, True, max_w=w)
            y += 30
        console = self.console or (prog or {}).get("ConsoleName", "")
        for line in about(console, prog, self.app.ra.game_times(self.ra_id)):
            gfx.blit_text(s, line[:1].upper() + line[1:], (x, y + 4), 15, gfx.TEXT_DIM, max_w=w)
            y += 22
        left = side.right + 28
        if not prog:
            gfx.blit_text(s, "Loading…", (left, 140), 20, gfx.TEXT_DIM)
            return
        n = tally(prog)
        y = max(y + 34, side.bottom - 128)
        if y + 100 <= side.bottom:
            gfx.blit_text(s, f"{round(100 * n.frac)}%", (x, y - 10), 44, gfx.TEXT)
            if n.award:
                gfx.award_emblem(s, (side.right - 44, y + 24), n.award, 40)
            gfx.progress_bar(s, (x, y + 54, w, 6), n.frac)
            gfx.blit_text(s, f"{n.got} of {n.total}", (x, y + 72), 15, gfx.TEXT_DIM)
            gfx.blit_text(s, f"{fmt_int(n.points)}/{fmt_int(n.points_total)} pts", (side.right - 24, y + 72), 15,
                          gfx.TEXT_DIM, anchor="topright")
        # ---- the list
        tabs(s, FILTERS, self.filter, 106, x=left, size=19, on_tap=self._show)
        items = self._items()
        if not items:
            gfx.blit_text(s, "Nothing here", (left, 170), 20, gfx.TEXT_DIM)
            return
        players = int(prog.get("NumDistinctPlayers") or 0)
        for i, r in list_rows(self, s, len(items), 156, 86, left=left):
            a = items[i]
            got = earned(a)
            draw_icon_slot(s, (r.x + 10, r.y + 10, 56, 56),
                           badge(self.app, a.get("BadgeName", "00000"), 56, locked=not got), 8)
            gfx.blit_text(s, a.get("Title", ""), (r.x + 82, r.y + 14), 18, gfx.TEXT if got else gfx.TEXT_DIM, True,
                          max_w=r.w - 230)
            gfx.blit_text(s, a.get("Description", ""), (r.x + 82, r.y + 42), 15, gfx.TEXT_DIM, max_w=r.w - 250)
            gfx.blit_text(s, f"{a.get('Points', 0)} pts", (r.right - 18, r.y + 14), 17, gfx.TEXT, True,
                          anchor="topright")
            share = f"{100 * int(a.get('NumAwarded') or 0) / players:.1f}% have it" if players else ""
            note = day(got) + (", hardcore" if a.get("DateEarnedHardcore") else "") if got else share
            gfx.blit_text(s, note, (r.right - 18, r.y + 43), 14, gfx.TEXT_FAINT, anchor="topright")

    def hints(self):
        play = [("a", "Play")] if self.game and not self.app.playing else []
        return [*play, ("y", "Filter"), ("x", "Refresh"), ("b", "Back")]
