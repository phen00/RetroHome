"""The RA Library: every game with achievements, to browse like a shop.

  Store          shelves: what's new, the popular consoles, and the biggest sets on each console
  ConsoleList    every console
  GameList       everything on one console;  SearchResults, NewSetsScreen: other walls of games
  GamePage       one game: its art, pictures, achievements and details, and Play or Download

Download opens the game's page in the browser: you find the file yourself, RetroHome files it away.
"""
import re
import threading
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path

import pygame

from ...installer import folder_for_console
from ...progression import earned
from ...retroach import REAL_GAMES, RAError, media_url
from ...scanner import Game, article_first
from ...systems import System, get_system
from .. import gfx, icons
from ..backdrop import Backdrop
from ..screen import Screen
from ..widgets import MARGIN, Grid, focus, list_rows, move, scrim, tabs, zone
from .achievements import Achievements, about
from .browser_host import get_game
from .common import badge, draw_icon_slot, fmt_int, header, tile_surface, url_image
from .home_panels import LEFT, PLAY_H, big_words, draw_game, draw_name
from .keyboard import Keyboard

# RetroAchievements' console ids, best known first: PS2, Wii, GameCube, PlayStation, N64, SNES, PSP, GBA, DS, NES,
# Mega Drive, Dreamcast, Game Boy Color, Game Boy, Saturn, arcade
POPULAR = (21, 19, 16, 12, 2, 3, 41, 5, 18, 7, 1, 40, 6, 4, 39, 27)
FRONT = 6               # consoles on the shelf, before "All consoles"
SETTLE = 0.3            # stay on a tile this long before its pictures are fetched


# ---------------------------------------------------------------- games that aren't in the library
def store_game(app, gid, title, console_id, console="", icon="", count=0):
    """A RetroAchievements game as a Game: the copy in the library if there is one, else a stand-in that
    can find art and be opened, but not played."""
    gid = int(gid or 0)
    if gid in app.library.by_ra:
        return app.library.by_ra[gid]
    if gid not in app.store_games:
        folder = folder_for_console(int(console_id or 0), Path(app.config["rom_dir"])) or ""
        system = get_system(folder) if folder else System("ra", console, int(console_id or 0))
        if title.startswith("~") and not title.lower().startswith(REAL_GAMES):
            system = replace(system, thumb="")          # a hack: the original's box would be wrong
        names = [article_first(re.sub(r"~[^~]*~|\[[^\]]*\]", "", part).strip()) for part in title.split(" | ")]
        app.store_games[gid] = Game(f"ra/{gid}", system, Path(), names[0], names[0], alt_names=names[1:],
                                    ra_game_id=gid, ra_title=title,
                                    extra={"icon": media_url(icon), "count": int(count or 0), "folder": folder,
                                           "console": console or system.name})
    return app.store_games[gid]


def owned(game) -> bool:
    return "icon" not in game.extra


def play_or_download(app, game):
    get_game(app, game.ra_game_id, game.display_title, game.extra.get("folder", ""),
             game.extra.get("console", game.system.name))


def _from_list(app, g, console):
    """An entry of a console's game list."""
    return store_game(app, g.get("ID"), g.get("Title", ""), console.get("ID"), console.get("Name", ""),
                      g.get("ImageIcon", ""), g.get("NumAchievements"))


def _from_claim(app, it):
    return store_game(app, it["GameID"], it["Title"], it["ConsoleID"], it["ConsoleName"], it["ImageIcon"])


def draw_game_tile(app, s, g, r, radius=16, chip=False, fetch=True):
    s.blit(tile_surface(app, g, r.w, radius, fetch), r)
    if chip:
        w = gfx.measure(g.system.label, 12, True)[0] + 14
        gfx.rrect(s, (12, 13, 18, 225), (r.x + 8, r.bottom - 28, w, 20), 5)
        gfx.blit_text(s, g.system.label, (r.x + 8 + w / 2, r.bottom - 18), 12, gfx.TEXT, True, anchor="center")
    if owned(g):                    # ready to play
        gfx.disc(s, gfx.TEXT, (r.right - 19, r.bottom - 19), 12)
        icons.draw(s, icons.play, (r.right - 18, r.bottom - 19), 10, gfx.INK)


def is_extra(title) -> bool:
    """Hacks, homebrew and subsets, which come after the real games."""
    return title.startswith("~") or "[Subset" in title


# ---------------------------------------------------------------- the shop window
@dataclass
class Shelf:
    title: str
    games: list = None              # None: not loaded yet
    console: dict = None            # its console, for one that is loaded when it comes into view
    loading: bool = False

    @property
    def more(self):
        """What the tile at its end is called."""
        return "See all" if self.console else "All consoles" if self.title == "Consoles" else ""


class Store(Screen):
    quick_menu = True
    TILE, GAP, TOP, STEP = 146, 16, 416, 236        # shelves: tile size, where the chosen one is, distance

    def __init__(self, app, search=False):
        super().__init__(app)
        self.search_first = search      # go straight to typing a name
        self.consoles = None
        self.error = ""
        self.shelves = []
        self.row = 0
        self.at = {}                    # shelf title -> which tile
        self.cam = 0.0                  # which shelf is at TOP (between two while they slide)
        self.slide = {}                 # shelf title -> how far it's scrolled sideways
        self.back = Backdrop(app)
        self.rest, self.on = 0.0, None
        app.new_sets.refresh()
        if app.ra.client:
            app.tasks.submit(app.ra.client.consoles, callback=self._loaded,
                             error=lambda e: setattr(self, "error", str(e)))
        else:
            self.error = "Sign in to RetroAchievements in Settings first."

    def _loaded(self, res):
        here = self.app.library.counts_by_console()
        rom_dir = Path(self.app.config["rom_dir"])
        consoles = [{**c, "_local": here.get(int(c.get("ID") or 0), 0),
                     "_folder": folder_for_console(int(c.get("ID") or 0), rom_dir)} for c in res]
        self.consoles = sorted(consoles, key=lambda c: (c["_folder"] is None, c.get("Name", "").lower()))
        rank = {n: i for i, n in enumerate(POPULAR)}
        best = sorted((c for c in self.consoles if c["_folder"]),
                      key=lambda c: (rank.get(int(c.get("ID") or 0), len(rank)), -c["_local"]))
        self.shelves = [Shelf("New on RetroAchievements"), Shelf("Consoles", best[:FRONT]),
                        *(Shelf(c.get("Name", ""), console=c) for c in best)]
        if self.search_first and self.app.top is self:
            self.search_first = False
            self.open_search()

    def _fill(self, shelf):
        """Put games on a shelf that is about to be seen: the console's biggest sets."""
        if shelf.title == "New on RetroAchievements":
            shelf.games = [_from_claim(self.app, it) for it in self.app.new_sets.list]
        elif shelf.games is None and not shelf.loading:
            shelf.loading = True

            def done(res):
                real = [g for g in res if not is_extra(g.get("Title", ""))]
                real.sort(key=lambda g: -int(g.get("Points") or 0))
                shelf.games = [_from_list(self.app, g, shelf.console) for g in real[:24]]
            self.app.tasks.submit(self.app.ra.client.games_for_console, int(shelf.console["ID"]), callback=done,
                                  error=lambda e: setattr(shelf, "games", []))

    # ---- what's selected
    def _count(self, shelf):
        return len(shelf.games or []) + bool(shelf.more)

    def _sel(self, shelf):
        return max(0, min(self.at.get(shelf.title, 0), self._count(shelf) - 1))

    def _chosen(self):
        """The Game, the console dict, None ("see all") or "" (nothing there) under the highlight."""
        shelf = self.shelves[self.row]
        i, games = self._sel(shelf), shelf.games or []
        return games[i] if i < len(games) else None if shelf.more else ""

    def open_search(self, value=""):
        def done(q):
            if q:
                self.app.push(SearchResults(self.app, q, self.consoles))
        self.app.push(Keyboard(self.app, "Search every console", value, done, hint="e.g. fire emblem, zelda, sonic"))

    def on_action(self, a):
        if a == "b":
            self.app.pop()
        elif not self.shelves:
            return
        elif a == "y":
            self.open_search()
        elif a in ("up", "down", "lb", "rb"):
            step = 1 if a in ("down", "rb") else -1
            self.row = max(0, min(len(self.shelves) - 1, self.row + step))
        elif a in ("left", "right"):
            shelf = self.shelves[self.row]
            self.at[shelf.title] = max(0, min(self._count(shelf) - 1,
                                              self._sel(shelf) + (1 if a == "right" else -1)))
        elif a == "a":
            it, shelf = self._chosen(), self.shelves[self.row]
            if isinstance(it, Game):
                self.app.push(GamePage(self.app, it))
            elif it is None and not shelf.console:
                self.app.push(ConsoleList(self.app, self.consoles))
            elif isinstance(it, dict) or it is None:
                self.app.push(GameList(self.app, it or shelf.console))

    def update(self, dt):
        self.back.update(dt)
        f = min(1, dt * 14) if self.app.config["animations"] else 1
        self.cam += (self.row - self.cam) * f
        if not self.shelves:
            return
        for shelf in self.shelves[self.row:self.row + 3]:
            self._fill(shelf)
        for shelf in self.shelves[max(0, self.row - 1):self.row + 3]:
            room = gfx.W - 2 * LEFT - self.TILE - (self.TILE + self.GAP)      # keeps the next one in sight
            want = max(0, self._sel(shelf) * (self.TILE + self.GAP) - room)
            now = self.slide.get(shelf.title, 0.0)
            self.slide[shelf.title] = now + (want - now) * f
        it = self._chosen()
        key = it.id if isinstance(it, Game) else None
        self.rest = 0.0 if key != self.on else self.rest + dt
        self.on = key
        if self.rest > SETTLE and isinstance(it, Game):
            self.app.ra.game_progress(it.ra_game_id)

    # ---- drawing
    def draw(self, s):
        it = self._chosen() if self.shelves else ""
        game = it if isinstance(it, Game) else None
        settled = self.rest > SETTLE
        self.back.draw(s, game, settled)
        header(self.app, s, "RA Library")
        if not self.shelves:
            gfx.blit_text(s, self.error or "Loading…", (MARGIN, 140), 20, gfx.RED if self.error else gfx.TEXT_DIM,
                          max_w=gfx.W - 2 * MARGIN)
            return
        fade = max(0.0, 1 - 2 * abs(self.row - self.cam))
        if game and fade:
            logo = self.app.artwork.logo(game) if settled else None
            s.set_clip((0, 80, gfx.W, self.TOP - 100))
            draw_name(self.app, s, game, logo, fade, self.TOP - 82)
            info = self.app.ra.progress.get(game.ra_game_id)
            words = ", ".join(about(game.system.name, info, {}))
            gfx.blit_text(s, words, (LEFT, self.TOP - 56), 18, gfx.TEXT_DIM, anchor="midleft")
            s.set_clip(None)
        elif fade and self.shelves[self.row].title == "Consoles":
            n = it["_local"] if it else len(self.consoles)
            big_words(s, it["Name"] if it else "All consoles", self.TOP - 82)
            gfx.blit_text(s, (f"{n} in your library" if n else "") if it else f"{n} of them, by name",
                          (LEFT, self.TOP - 56), 18, gfx.TEXT_DIM, anchor="midleft")
        s.set_clip((0, self.TOP - 28, gfx.W, gfx.H - self.TOP + 28))
        for i in range(max(0, int(self.cam) - 1), min(len(self.shelves), int(self.cam) + 4)):
            self._draw_shelf(s, i, round(self.TOP + (i - self.cam) * self.STEP))
        s.set_clip(None)
        scrim(s)

    def _draw_shelf(self, s, i, y):
        shelf, here = self.shelves[i], i == self.row
        gfx.blit_text(s, shelf.title, (LEFT, y), 21, gfx.TEXT if here else gfx.TEXT_DIM, True, anchor="midleft")
        if not self._count(shelf) or shelf.games is None:
            gfx.blit_text(s, self.app.new_sets.error or "Loading…", (LEFT, y + 60), 17, gfx.TEXT_FAINT)
            return
        x0, sel = LEFT - self.slide.get(shelf.title, 0.0), self._sel(shelf)
        for n in range(self._count(shelf)):
            r = pygame.Rect(round(x0 + n * (self.TILE + self.GAP)), y + 26, self.TILE, self.TILE)
            if r.right < 0 or r.x > gfx.W:
                continue
            it = shelf.games[n] if n < len(shelf.games) else None
            on = here and n == sel
            if isinstance(it, Game):
                # fetch boxes for what's in view, once the shelves have stopped
                draw_game_tile(self.app, s, it, r, chip=shelf.console is None,
                               fetch=abs(self.row - self.cam) < 0.05 and self.rest > SETTLE)
                name = it.display_title
            else:
                name = self._draw_console(s, r, it) or shelf.more
            if on:
                focus(r, 16)
            gfx.blit_text(s, name, (r.centerx, r.bottom + 10), 15, gfx.TEXT if on else gfx.TEXT_DIM, on,
                          max_w=self.TILE, anchor="midtop")
            zone(r, lambda i=i, n=n: self._tap(i, n))

    def _draw_console(self, s, r, c):
        gfx.card(s, r, radius=16)
        if c is None:
            icons.draw(s, icons.library, r.center, 44, gfx.TEXT)
            return ""
        im = url_image(self.app, c.get("IconURL", ""), 72, radius=8)
        if im:
            s.blit(im, im.get_rect(center=r.center))
        return c.get("Name", "")

    def _tap(self, i, n):
        shelf = self.shelves[i]
        here = i == self.row and n == self._sel(shelf)
        self.row, self.at[shelf.title] = i, n
        if here:
            self.app.act("a")

    def hints(self):
        return [("a", "Open"), *([("y", "Search")] if self.consoles else []), ("b", "Back")]


class ConsoleList(Screen):
    """Every console, by name."""
    quick_menu = True

    def __init__(self, app, consoles):
        super().__init__(app)
        self.consoles = consoles
        self.sel = self.scroll = 0

    def on_action(self, a):
        if a == "b":
            self.app.pop()
        elif a in ("up", "down", "lb", "rb"):
            self.sel = move(self.sel, a, len(self.consoles), 8)
        elif a == "a" and self.consoles:
            self.app.push(GameList(self.app, self.consoles[self.sel]))

    def draw(self, s):
        header(self.app, s, "All consoles")
        for i, r in list_rows(self, s, len(self.consoles), 112, 62):
            c = self.consoles[i]
            draw_icon_slot(s, (r.x + 16, r.y + 8, 36, 36), url_image(self.app, c.get("IconURL", ""), 36, radius=4), 6)
            here = c["_local"]
            words = f"{here} in your library" if here else "" if c["_folder"] else "Can't be downloaded here"
            w = gfx.blit_text(s, words, (r.right - 20, r.centery), 15, gfx.TEXT_DIM, anchor="midright").w
            gfx.blit_text(s, c.get("Name", ""), (r.x + 70, r.centery), 19, gfx.TEXT if c["_folder"] else gfx.TEXT_DIM,
                          True, anchor="midleft", max_w=r.w - 110 - w)

    def hints(self):
        return [("a", "Open"), ("lb", ""), ("rb", "Page"), ("b", "Back")]


# ---------------------------------------------------------------- one game
class GamePage(Screen):
    """Buttons first; further down its pictures, its achievements, and the small print."""
    quick_menu = True
    PIC, ACH = (272, 188), (330, 132)
    HEAD = 38                           # a section's title

    def __init__(self, app, game):
        super().__init__(app)
        self.stand_in = game
        self.row = 0                    # 0: buttons, then the sections there are
        self.at = [0, 0, 0, 0]
        self.slide = [0.0] * 4
        self.cam = 0.0
        self.age = 0.0
        self.pics, self.look = [], 0.0          # its pictures, and when to look for more of them
        self.back = Backdrop(app)
        app.ra.game_progress(game.ra_game_id)
        self.sections = self._sections()

    @property
    def game(self):
        """The copy in the library, as soon as there is one."""
        return self.app.library.by_ra.get(self.stand_in.ra_game_id) or self.stand_in

    @property
    def info(self):
        return self.app.ra.progress.get(self.stand_in.ra_game_id) or {}

    @property
    def buttons(self):
        return ("a", "x", "y") if owned(self.game) else ("a", "y")

    def _achievements(self):
        """What you don't have yet comes first, the easiest at the front."""
        achs = list((self.info.get("Achievements") or {}).values())
        return sorted(achs, key=lambda a: (bool(earned(a)), -int(a.get("NumAwarded") or 0)))[:20]

    def _facts(self):
        i, times = self.info, self.app.ra.game_times(self.stand_in.ra_game_id)
        hours = {k: f"{round(v / 3600)} hours" if v >= 5400 else f"{round(v / 60)} minutes"
                 for k, v in times.items() if v}
        players = int(i.get("NumDistinctPlayers") or 0)
        out = [("Console", self.game.system.name), ("Released", str(i.get("Released") or "")[:4]),
               ("Genre", i.get("Genre")), ("Developer", i.get("Developer")), ("Publisher", i.get("Publisher")),
               ("Players", fmt_int(players) if players else ""),
               ("Time to beat", hours.get("beat_hc") or hours.get("beat")),
               ("Time for everything", hours.get("master") or hours.get("complete"))]
        return [(k, str(v)) for k, v in out if v]

    def _sections(self):
        """[(name, how many, item size, height)] below the buttons. Worked out once per frame: things keep
        arriving while the page is open."""
        pics, achs, facts = self.pics, self._achievements(), self._facts()
        out = []
        if pics:
            out.append(("Pictures", len(pics), self.PIC, self.PIC[1] + 44))
        if achs:
            out.append(("Achievements", len(achs) + 1, self.ACH, self.ACH[1] + 44))
        if facts:
            out.append(("About", 1, (0, 0), 70 * ((len(facts) + 3) // 4)))
        return out

    def _tops(self):
        """Where each section starts, before scrolling."""
        y, out = gfx.H - 148, []
        for _, _, _, h in self.sections:
            out.append(y)
            y += self.HEAD + h
        return out

    def on_action(self, a):
        sections = self.sections
        self.row = min(self.row, len(sections))
        n = len(self.buttons) if not self.row else sections[self.row - 1][1]
        name = sections[self.row - 1][0] if self.row else ""
        if a == "b":
            if self.row:
                self.row = 0
            else:
                self.app.pop()
        elif a in ("up", "down"):
            self.row = max(0, min(len(sections), self.row + (1 if a == "down" else -1)))
        elif a in ("left", "right"):
            self.at[self.row] = max(0, min(n - 1, self.at[self.row] + (1 if a == "right" else -1)))
        elif a in ("x", "y"):
            self._press(a)
        elif a == "a":
            if not self.row:
                self._press(self.buttons[min(self.at[0], n - 1)])
            elif name == "Pictures":
                self.app.push(PictureViewer(self.app, self.pics, self.at[self.row]))
            elif name == "Achievements":
                self._press("y")

    def _press(self, btn):
        g = self.game
        if btn == "a":
            play_or_download(self.app, g)
        elif btn == "y":
            self.app.push(Achievements(self.app, ra_id=g.ra_game_id, title=g.display_title, console=g.system.name,
                                       icon=g.extra.get("icon", "")))
        elif btn == "x" and owned(g):
            self.app.config.toggle_fav(g.id)
            self.app.toast(("Added to" if self.app.config.is_fav(g.id) else "Removed from") + " Favourites")
            self.app.library.version += 1

    def update(self, dt):
        self.back.update(dt)
        self.age += dt
        if self.age >= self.look and self.app.artwork:
            self.look = self.age + 0.5
            self.pics = self.app.artwork.pictures(self.game)
        self.sections = self._sections()
        f = min(1, dt * 12) if self.app.config["animations"] else 1
        tops = self._tops()
        self.row = min(self.row, len(tops))
        want = max(0, tops[self.row - 1] - 116) if self.row else 0
        self.cam += (want - self.cam) * f
        for i, (_, n, (w, _), _) in enumerate(self.sections, 1):
            room = gfx.W - 2 * LEFT - 2 * w - 16
            goal = max(0, min(self.at[i], n - 1) * (w + 16) - max(0, room))
            self.slide[i] += (goal - self.slide[i]) * f

    def draw(self, s):
        g = self.game
        self.back.draw(s, g)
        gone = min(1.0, self.cam / 300)
        if gone > 0.01:
            gfx.dim(s, (0, 0, 0, int(150 * gone)))          # the art steps back while you read
        y = gfx.H - 148 - 34 - PLAY_H - round(self.cam)
        if y > 60:
            words = ", ".join(about(g.system.name, self.info, self.app.ra.game_times(g.ra_game_id)))
            logo = self.app.artwork.logo(g) if self.app.artwork else None
            draw_game(self.app, s, g, logo, min(1.0, self.age * 3), self.at[0] if not self.row else None, self._press,
                      y, words, self.buttons, "Play" if owned(g) else "Download")
        s.set_clip((0, 104, gfx.W, gfx.H - 104))
        for i, ((name, n, size, _), top) in enumerate(zip(self.sections, self._tops(), strict=True), 1):
            top -= round(self.cam)
            if top > gfx.H or top < -400:
                continue
            gfx.blit_text(s, name, (LEFT, top + 12), 21, gfx.TEXT if i == self.row else gfx.TEXT_DIM, True,
                          anchor="midleft")
            if name == "About":
                self._draw_facts(s, top + self.HEAD, i)
            else:
                self._draw_row(s, i, name, n, size, top + self.HEAD)
        s.set_clip(None)
        scrim(s)
        header(self.app, s, g.display_title if gone > 0.6 else "")

    def _draw_row(self, s, i, name, n, size, y):
        items = self.pics if name == "Pictures" else self._achievements()
        for k in range(min(n, len(items) + (name != "Pictures"))):
            r = pygame.Rect(round(LEFT - self.slide[i] + k * (size[0] + 16)), y, *size)
            if r.right < 0 or r.x > gfx.W:
                continue
            on = i == self.row and k == min(self.at[i], n - 1)
            if name == "Pictures":
                gfx.card(s, r, radius=12)
                im = self.app.images.derive(("picture", size), items[k], lambda im: gfx.round_corners(
                    gfx.pixels(im, *size) if im.get_width() <= 640 else gfx.cover(im, *size), 12))
                if im:
                    s.blit(im, r)
            elif k < len(items):
                self._draw_achievement(s, r, items[k], on)
            else:
                gfx.card(s, r, on, 12)
                gfx.blit_text(s, "See all", r.center, 20, gfx.TEXT, True, anchor="center")
            if on:
                focus(r, 12)
            zone(r, lambda i=i, k=k: self._tap(i, k))

    def _tap(self, i, k):
        here = i == self.row and k == self.at[i]
        self.row, self.at[i] = i, k
        if here:
            self.app.act("a")

    def _draw_achievement(self, s, r, a, on):
        gfx.card(s, r, on, 12)
        got = bool(earned(a))
        draw_icon_slot(s, (r.x + 16, r.y + 16, 56, 56), badge(self.app, a.get("BadgeName", "00000"), 56, not got), 8)
        x, w = r.x + 86, r.w - 102
        gfx.blit_text(s, a.get("Title", ""), (x, r.y + 16), 17, gfx.TEXT, True, max_w=w)
        players = int(self.info.get("NumDistinctPlayers") or 0)
        share = f"{100 * int(a.get('NumAwarded') or 0) / players:.0f}% of players" if players else ""
        note = "Unlocked" if got else share
        gfx.blit_text(s, note, (x, r.y + 40), 14, gfx.TEXT_FAINT, max_w=w)
        for i, ln in enumerate(gfx.wrap(a.get("Description", ""), 14, r.w - 32, max_lines=2)):
            gfx.blit_text(s, ln, (r.x + 16, r.y + 82 + i * 19), 14, gfx.TEXT_DIM)

    def _draw_facts(self, s, y, i):
        w = (gfx.W - 2 * LEFT) / 4
        for k, (name, value) in enumerate(self._facts()):
            x, top = LEFT + (k % 4) * w, y + (k // 4) * 70
            gfx.blit_text(s, name, (x, top), 15, gfx.TEXT_FAINT)
            gfx.blit_text(s, value, (x, top + 22), 18, gfx.TEXT if i == self.row else gfx.TEXT_DIM, max_w=w - 24)

    def hints(self):
        what = {"Pictures": "View", "Achievements": "All achievements"}
        sections = self.sections
        name = sections[self.row - 1][0] if 0 < self.row <= len(sections) else ""
        ok = [("a", "Select" if not self.row else what[name])] if not self.row or name in what else []
        return [*ok, ("b", "Back")]


class PictureViewer(Screen):
    """One picture at a time, as big as fits."""

    def __init__(self, app, paths, i=0):
        super().__init__(app)
        self.paths, self.sel = paths, max(0, min(i, len(paths) - 1))

    def on_action(self, a):
        if a in ("a", "b"):
            self.app.pop()
        elif a in ("left", "right", "lb", "rb"):
            self.sel = (self.sel + (1 if a in ("right", "rb") else -1)) % len(self.paths)

    def draw(self, s):
        gfx.dim(s, (0, 0, 0, 255))
        w, h = gfx.W, gfx.H - 56

        def make(im):
            k = min(w / im.get_width(), h / im.get_height())
            size = im.get_width() * k, im.get_height() * k
            return gfx.pixels(im, *size) if im.get_width() <= 640 else gfx.scale_to(im, size)
        im = self.app.images.derive(("full", w, h), self.paths[self.sel], make)
        if im:
            s.blit(im, im.get_rect(center=(w // 2, h // 2)))
        zone((0, 0, gfx.W // 2, h), lambda: self.app.act("left"))
        zone((gfx.W // 2, 0, gfx.W // 2, h), lambda: self.app.act("right"))
        gfx.blit_text(s, f"{self.sel + 1} of {len(self.paths)}", (MARGIN, gfx.H - 26), 15, gfx.TEXT_DIM,
                      anchor="midleft")

    def hints(self):
        return [("lb", ""), ("rb", "Next"), ("b", "Back")]


# ---------------------------------------------------------------- walls of games
class Wall(Grid, Screen):
    quick_menu = True
    chip = True                 # say which console each game is for

    def __init__(self, app):
        super().__init__(app)
        self.sel, self.scroll = 0, 0.0
        self.rest = 0.0

    def games(self) -> list:
        return []

    def on_action(self, a):
        games = self.games()
        if a == "b":
            self.app.pop()
        elif not games:
            return
        elif a in ("left", "right", "up", "down"):
            self.sel, self.rest = self.grid_move(a, len(games)), 0.0
        elif a == "a":
            self.app.push(GamePage(self.app, games[self.sel]))
        elif a == "x":
            play_or_download(self.app, games[self.sel])

    def update(self, dt):
        self.rest += dt
        self.grid_glide(dt)

    def draw_wall(self, s, y0):
        games = self.games()
        self.draw_grid(s, len(games), y0, lambda i, r, radius: draw_game_tile(
            self.app, s, games[i], r, radius, self.chip, fetch=self.rest > SETTLE), lambda i: games[i].display_title)

    def hints(self):
        games = self.games()
        if not games:
            return [("b", "Back")]
        g = games[min(self.sel, len(games) - 1)]
        return [("a", "Open"), ("x", "Play" if owned(g) else "Download"), ("b", "Back")]


class NewSetsScreen(Wall):
    """Achievement sets added to RetroAchievements most recently."""

    def __init__(self, app):
        super().__init__(app)
        app.new_sets.refresh()

    def games(self):
        return [_from_claim(self.app, it) for it in self.app.new_sets.list]

    def draw(self, s):
        ns = self.app.new_sets
        y = header(self.app, s, "New on RetroAchievements")
        if ns.list:
            self.draw_wall(s, y + 14)
        else:
            gfx.blit_text(s, ns.error or ("Loading…" if ns.loading or not ns.loaded else "Nothing new right now"),
                          (MARGIN, 140), 20, gfx.TEXT_DIM)


FILTERS = ["All games", "Not in my library", "In my library"]


class GameList(Wall):
    """Everything with achievements on one console."""
    chip = False

    def __init__(self, app, console):
        super().__init__(app)
        self.console = console
        self.all = None
        self.error = ""
        self.filter = 0
        app.tasks.submit(app.ra.client.games_for_console, int(console.get("ID") or 0), callback=self._loaded,
                         error=self._failed)

    def _loaded(self, res):
        self.all = sorted(res, key=lambda g: (is_extra(g.get("Title", "")), search_key(g.get("Title", ""))))

    def _failed(self, e):
        self.error = str(e) if isinstance(e, RAError) else f"Error: {e}"

    def _show(self, i):
        self.filter, self.sel, self.scroll = i, 0, 0.0

    def _items(self):
        if not self.all or not self.filter:
            return self.all or []
        have = self.app.library.by_ra
        return [g for g in self.all if (int(g.get("ID") or 0) in have) == (self.filter == 2)]

    def games(self):
        return _Games(self.app, self._items(), self.console)

    def _jump_letter(self, items, step):
        """RB: first game of the next letter. LB: first game of the previous one."""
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
        items = self._items()
        if a == "y":
            self._show((self.filter + 1) % len(FILTERS))
        elif a in ("lb", "rb") and items:
            self.sel, self.rest = self._jump_letter(items, 1 if a == "rb" else -1), 0.0
        else:
            super().on_action(a)

    def draw(self, s):
        header(self.app, s, self.console.get("Name", ""))
        tabs(s, FILTERS, self.filter, 78, x=MARGIN, size=19, on_tap=self._show)
        if self._items():
            self.draw_wall(s, 140)
        else:
            gfx.blit_text(s, self.error or ("Loading…" if self.all is None else "No games here"), (MARGIN, 160), 20,
                          gfx.RED if self.error else gfx.TEXT_DIM, max_w=gfx.W - 2 * MARGIN)

    def hints(self):
        out = super().hints()
        return [*out[:-1], ("lb", ""), ("rb", "Letter"), ("y", "Filter"), out[-1]]


class _Games:
    """A console's list as Games, made only when they're looked at: some consoles have thousands."""

    def __init__(self, app, items, console):
        self.app, self.items, self.console = app, items, console

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        g = self.items[i]
        return _from_list(self.app, g, self.console or g["_console"])


# ---------------------------------------------------------------- search across consoles
def search_key(text: str) -> str:
    """Lower case, accents dropped (Pokémon -> pokemon), punctuation -> spaces."""
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return " " + re.sub(r"[^a-z0-9]+", " ", t).strip() + " "


def matches(query: str, title: str) -> bool:
    """Every word of the query appears in the title (word starts, so 'emb' finds Emblem)."""
    key = search_key(title)
    return all(" " + w in key for w in search_key(query).split())


class SearchResults(Wall):
    """Games with achievements on every console whose title matches.

    RetroAchievements has no search API, so each console's game list is fetched (cached for a week,
    shared with the library matcher) and filtered here; results appear as consoles finish."""

    def __init__(self, app, query, consoles):
        super().__init__(app)
        self.query = query
        self.consoles = [c for c in consoles or [] if int(c.get("ID") or 0)]    # ones you can play come first
        self.results = []
        self.done = 0
        self.failed = 0             # consoles whose list couldn't be loaded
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
        return is_extra(t), search_key(t).strip(), g["_console"].get("Name", "").lower()

    def games(self):
        return _Games(self.app, self.results, None)

    def on_action(self, a):
        if a == "y":
            self.app.pop()
            if isinstance(self.app.top, Store):
                self.app.top.open_search(self.query)
        else:
            super().on_action(a)

    def _status(self):
        n, total = len(self.results), len(self.consoles)
        if self.done < total:
            return f"Searching {self.done + 1} of {total} consoles"
        out = f"{n} game{'s' if n != 1 else ''}"
        if self.failed:
            out += f". {self.failed} console{'s' if self.failed != 1 else ''} couldn't be checked"
        return out

    def draw(self, s):
        y = header(self.app, s, f"“{self.query}”", self._status())
        if self.results:
            self.draw_wall(s, y + 10)
        elif self.done >= len(self.consoles):
            gfx.blit_text(s, "No games with achievements match that", (MARGIN, 150), 20, gfx.TEXT_DIM)

    def hints(self):
        out = super().hints()
        return [*out[:-1], ("y", "New search"), out[-1]]
