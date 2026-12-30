"""RetroAchievements Library: every console and every game with achievements, and a search across all."""
import re
import threading
import unicodedata
from pathlib import Path

import pygame

from ...installer import folder_for_console
from ...padstyle import text_label
from ...retroach import RAError, media_url
from .. import gfx
from ..screen import Screen
from ..widgets import list_rows, move, row_box, tabs, tap_row, zone
from .achievements import Achievements
from .browser_host import get_game
from .common import draw_icon_slot, url_image
from .keyboard import Keyboard


def game_row(app, s, r, g, right_w):
    """One RetroAchievements game in a list; right_w is kept free for the caller."""
    draw_icon_slot(s, (r.x + 6, r.y + 6, 44, 44),
                   url_image(app, media_url(g.get("ImageIcon", "")), 44, radius=6), 6)
    w = r.w - 64 - right_w
    gfx.blit_text(s, g.get("Title", ""), (r.x + 64, r.y + 7), 18, gfx.TEXT, True, max_w=w)
    line = f"{g.get('NumAchievements', 0)} achievements"
    gfx.blit_text(s, line, (r.x + 64, r.y + 31), 14, gfx.TEXT_DIM, max_w=w)


def show_achievements(app, g, console):
    app.push(Achievements(app, ra_id=g.get("ID"), title=g.get("Title", ""), console=console.get("Name", ""),
                          icon=media_url(g.get("ImageIcon", ""))))


def play_or_get(app, g, folder, console):
    get_game(app, g.get("ID"), g.get("Title", ""), folder, console.get("Name", ""))


# ---------------------------------------------------------------- consoles
class ConsoleList(Screen):
    quick_menu = True
    CW, CH, GAP = 216, 150, 18

    def __init__(self, app, search=False):
        super().__init__(app)
        self.search_first = search      # go straight to typing a name
        self.consoles = None
        self.error = ""
        self.sel = 0
        self.scroll = 0.0
        if app.ra.client:
            app.tasks.submit(app.ra.client.consoles, callback=self._loaded,
                             error=lambda e: setattr(self, "error", str(e)))
        else:
            self.error = "Link your RetroAchievements account in Settings first."

    def _loaded(self, res):
        here = self.app.library.counts_by_console()
        rom_dir = Path(self.app.config["rom_dir"])
        consoles = []
        for c in res:
            cid = int(c.get("ID") or 0)
            consoles.append({**c, "_local": here.get(cid, 0), "_folder": folder_for_console(cid, rom_dir)})
        self.consoles = sorted(consoles, key=lambda c: (c["_folder"] is None, c.get("Name", "").lower()))
        if self.search_first and self.app.top is self:
            self.search_first = False
            self.open_search()

    @property
    def cols(self):
        return max(4, (gfx.W - 100 + self.GAP) // (self.CW + self.GAP))

    def on_action(self, a):
        if a == "b":
            self.app.pop()
        elif not self.consoles:
            return
        elif a == "a":
            self.app.push(GameList(self.app, self.consoles[self.sel]))
        elif a == "y":
            self.open_search()
        else:
            step = {"left": -1, "right": 1, "up": -self.cols, "down": self.cols, "lb": -self.cols * 3,
                    "rb": self.cols * 3}.get(a, 0)
            self.sel = max(0, min(len(self.consoles) - 1, self.sel + step))

    def open_search(self, value=""):
        def done(q):
            if q:
                self.app.push(SearchResults(self.app, q, self.consoles))
        self.app.push(Keyboard(self.app, "Search every console", value, done, hint="e.g. fire emblem, zelda, sonic"))

    def update(self, dt):
        target = max(0, self.sel // self.cols - 1) * (self.CH + self.GAP)
        self.scroll += (target - self.scroll) * min(1, dt * 14)

    def draw(self, s):
        gfx.blit_text(s, "RetroAchievements Library", (60, 34), 34, gfx.TEXT, True)
        gfx.blit_text(s, "Pick a console, or press "
                      f"{text_label(self.app.input.pad_family, 'y')} to search them all", (60, 80), 18, gfx.TEXT_DIM)
        if not self.consoles:
            gfx.blit_text(s, self.error or "Loading consoles…", (60, 140), 20,
                          gfx.RED if self.error else gfx.TEXT_FAINT, max_w=gfx.W - 120)
            return
        x0 = (gfx.W - (self.cols * self.CW + (self.cols - 1) * self.GAP)) // 2
        y0 = 126
        s.set_clip((0, y0 - 12, gfx.W, gfx.H - y0 - 40))
        for i, c in enumerate(self.consoles):
            row, col = divmod(i, self.cols)
            r = pygame.Rect(x0 + col * (self.CW + self.GAP), int(y0 + row * (self.CH + self.GAP) - self.scroll),
                            self.CW, self.CH)
            if r.y > gfx.H or r.bottom < y0 - 20:
                continue
            row_box(s, r, i == self.sel)
            zone(r, tap_row(self, i))
            draw_icon_slot(s, (r.centerx - 28, r.y + 16, 56, 56),
                           url_image(self.app, c.get("IconURL", ""), 56, radius=6), 8)
            there = c["_folder"] is not None
            gfx.blit_text(s, c.get("Name", ""), (r.centerx, r.y + 84), 17, gfx.TEXT if there else gfx.TEXT_FAINT, True,
                          max_w=self.CW - 16, anchor="midtop")
            sub = "No matching roms folder" if not there else \
                f"{c['_local']} in your library" if c["_local"] else f"roms/{c['_folder']}"
            gfx.blit_text(s, sub, (r.centerx, r.y + 110), 14, gfx.TEXT_DIM if there else gfx.TEXT_FAINT,
                          max_w=self.CW - 16, anchor="midtop")

    def hints(self):
        return [("a", "Open"), *([("y", "Search")] if self.consoles else []), ("lb", ""), ("rb", "Page"),
                ("b", "Back")]


# ---------------------------------------------------------------- search across consoles
def search_key(text: str) -> str:
    """Lower case, accents dropped (Pokémon -> pokemon), punctuation -> spaces."""
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return " " + re.sub(r"[^a-z0-9]+", " ", t).strip() + " "


def matches(query: str, title: str) -> bool:
    """Every word of the query appears in the title (word starts, so 'emb' finds Emblem)."""
    key = search_key(title)
    return all(" " + w in key for w in search_key(query).split())


class SearchResults(Screen):
    quick_menu = True
    """Games with achievements on every console whose title matches, with their console beside them.

    RetroAchievements has no search API, so each console's game list is fetched (cached for a week,
    shared with the library matcher) and filtered here; results appear as consoles finish."""

    def __init__(self, app, query, consoles):
        super().__init__(app)
        self.query = query
        self.consoles = [c for c in consoles or [] if int(c.get("ID") or 0)]    # ones you can play come first
        self.results = []
        self.done = 0
        self.failed = 0             # consoles whose list couldn't be loaded
        self.sel = 0
        self.scroll = 0
        threading.Thread(target=self._search, args=(app.ra.client,), daemon=True).start()

    def _search(self, client):
        for c in self.consoles:
            if self.closed:
                return
            try:
                games = client.games_for_console(int(c["ID"])) if client else []
            except Exception:       # offline, rate limited...: say so at the end, keep going
                games = None
            hits = [{**g, "_console": c} for g in games or []
                    if any(matches(self.query, part) for part in g.get("Title", "").split(" | "))]
            self.app.tasks.call_soon(self._console_done, hits, games is None)

    def _console_done(self, hits, failed):
        self.done += 1
        self.failed += failed
        if hits:
            keep = self.results[self.sel] if self.results else None
            self.results = sorted(self.results + hits, key=self._order)
            self.sel = self.results.index(keep) if keep else 0      # don't jump around as results arrive

    @staticmethod
    def _order(g):
        t = g.get("Title", "")
        odd = t.startswith("~") or "[Subset" in t       # hacks, homebrew and subsets after the real games
        return odd, search_key(t).strip(), g["_console"].get("Name", "").lower()

    def on_action(self, a):
        if a == "b":
            self.app.pop()
        elif a == "y":
            self.app.pop()
            if isinstance(self.app.top, ConsoleList):
                self.app.top.open_search(self.query)
        elif not self.results:
            return
        elif a in ("up", "down", "lb", "rb"):
            self.sel = move(self.sel, a, len(self.results))
        elif a in ("a", "x"):
            g = self.results[self.sel]
            c = g["_console"]
            if a == "x":
                show_achievements(self.app, g, c)
            else:
                play_or_get(self.app, g, c.get("_folder"), c)

    def _status(self):
        n, total = len(self.results), len(self.consoles)
        out = f"{n} game{'s' if n != 1 else ''} with achievements"
        if self.done < total:
            return f"{out}  ·  searching consoles {self.done}/{total}…"
        if n:
            on = len({g["_console"]["ID"] for g in self.results})
            out += f"  ·  on {on} console{'s' if on != 1 else ''}"
        if self.failed:
            out += f"  ·  {self.failed} console{'s' if self.failed != 1 else ''} couldn't be checked"
        return out

    def draw(self, s):
        gfx.blit_text(s, f"Search: {self.query}", (60, 30), 32, gfx.TEXT, True, max_w=gfx.W - 120)
        gfx.blit_text(s, self._status(), (60, 74), 16, gfx.TEXT_DIM)
        searching = self.done < len(self.consoles)
        if searching:
            gfx.progress_bar(s, (60, 102, 260, 5), self.done / len(self.consoles))
        if not self.results:
            msg = "Searching every console…" if searching else \
                f"No games with achievements match \"{self.query}\". Press " \
                f"{text_label(self.app.input.pad_family, 'y')} to search again."
            gfx.blit_text(s, msg, (60, 130), 20, gfx.TEXT_FAINT, max_w=gfx.W - 120)
            return
        have, cw = self.app.library.by_ra, 250
        for i, r in list_rows(self, s, len(self.results), 122, 64, gap=8):
            g = self.results[i]
            c = g["_console"]
            game_row(self.app, s, r, g, cw + 40)
            x = r.right - 16 - cw       # the console: the point of the search
            draw_icon_slot(s, (x, r.centery - 14, 28, 28), url_image(self.app, c.get("IconURL", ""), 28, radius=4), 4)
            gfx.blit_text(s, c.get("Name", ""), (x + 38, r.y + 9), 15, gfx.TEXT, True, max_w=cw - 40)
            tag, col = ("In your library", gfx.TEXT) if int(g.get("ID") or 0) in have else \
                (f"roms/{c['_folder']}" if c.get("_folder") else "No roms folder", gfx.TEXT_FAINT)
            gfx.blit_text(s, tag, (x + 38, r.y + 31), 14, col, max_w=cw - 40)

    def hints(self):
        h = []
        if self.results:
            here = int(self.results[min(self.sel, len(self.results) - 1)].get("ID") or 0) in self.app.library.by_ra
            h = [("a", "Play" if here else "Get game"), ("x", "Achievements")]
        return [*h, ("y", "New search"), ("b", "Back")]


# ---------------------------------------------------------------- games on a console
FILTERS = ["All games", "Not in my library", "In my library"]


class GameList(Screen):
    quick_menu = True
    def __init__(self, app, console):
        super().__init__(app)
        self.console = console
        self.folder = console.get("_folder")
        self.games = None
        self.error = ""
        self.sel = 0
        self.scroll = 0
        self.filter = 0
        app.tasks.submit(app.ra.client.games_for_console, int(console.get("ID") or 0), callback=self._loaded,
                         error=self._failed)

    def _loaded(self, res):
        # hacks and homebrew ("~Hack~ ...") after the real games
        self.games = sorted(res, key=lambda g: (g.get("Title", "").startswith("~"), g.get("Title", "").lower()))

    def _failed(self, e):
        self.error = str(e) if isinstance(e, RAError) else f"Error: {e}"

    def _show(self, i):
        self.filter, self.sel, self.scroll = i, 0, 0

    def _items(self):
        if not self.games or self.filter == 0:
            return self.games or []
        have = self.app.library.by_ra
        return [g for g in self.games if (int(g.get("ID") or 0) in have) == (self.filter == 2)]

    def _jump_letter(self, items, step):
        """Right: first game of the next letter. Left: first game of the previous one."""
        def letter(i):
            return items[i].get("Title", "")[:1].upper()
        i, cur = self.sel, letter(self.sel)
        while 0 <= i < len(items) and letter(i) == cur:
            i += step
        if step > 0:
            return i if i < len(items) else self.sel
        i = max(0, i)
        while i > 0 and letter(i - 1) == letter(i):
            i -= 1
        return i

    def on_action(self, a):
        if a == "b":
            self.app.pop()
            return
        if a == "y":
            self._show((self.filter + 1) % len(FILTERS))
            return
        items = self._items()
        if not items:
            return
        if a in ("up", "down", "lb", "rb"):
            self.sel = move(self.sel, a, len(items))
        elif a in ("left", "right"):
            self.sel = self._jump_letter(items, 1 if a == "right" else -1)
        elif a == "x":
            show_achievements(self.app, items[self.sel], self.console)
        elif a == "a":
            play_or_get(self.app, items[self.sel], self.folder, self.console)

    def draw(self, s):
        c = self.console
        draw_icon_slot(s, (60, 30, 56, 56), url_image(self.app, c.get("IconURL", ""), 56, radius=6), 8)
        gfx.blit_text(s, c.get("Name", ""), (132, 28), 32, gfx.TEXT, True, max_w=gfx.W - 640)
        items = self._items()
        n = f"{len(items)} game{'s' if len(items) != 1 else ''} with achievements" if self.games else ""
        gfx.blit_text(s, n, (132, 70), 16, gfx.TEXT_DIM)
        tabs(s, FILTERS, self.filter, 40, right=gfx.W - 60, size=16, on_tap=self._show)
        if not items:
            msg = self.error or ("Loading games…" if self.games is None else "No games here.")
            gfx.blit_text(s, msg, (60, 130), 20, gfx.RED if self.error else gfx.TEXT_FAINT, max_w=gfx.W - 120)
            return
        have, progress = self.app.library.by_ra, self.app.ra.completion_by_id
        for i, r in list_rows(self, s, len(items), 130, 64, gap=8):
            g = items[i]
            gid = int(g.get("ID") or 0)
            game_row(self.app, s, r, g, 360)
            p = progress.get(gid) or {}
            if int(p.get("MaxPossible") or 0):
                got, total = int(p.get("NumAwarded") or 0), int(p["MaxPossible"])
                gfx.blit_text(s, f"{got}/{total}", (r.right - 190, r.centery), 16, gfx.TEXT, True, anchor="midright")
            if gid in have:
                gfx.blit_text(s, "In your library", (r.right - 18, r.centery), 15, gfx.TEXT_DIM, anchor="midright")

    def hints(self):
        items = self._items()
        here = bool(items) and int(items[min(self.sel, len(items) - 1)].get("ID") or 0) in self.app.library.by_ra
        return [("a", "Play" if here else "Get game"), ("x", "Achievements"), ("y", "Filter"), ("lb", ""),
                ("rb", "Page"), ("b", "Back")]
