"""Box art, logos and backgrounds: local scraped media first, then the internet.

With a SteamGridDB key (steamgrid.py), its big backgrounds, logos and square tiles come right after the
player's own media, and what follows is for games it doesn't have.

Box art order:
  1. Already-scraped media (EmuDeck/ES-DE downloaded_media, or roms/<system>/media)
  2. libretro-thumbnails exact name match (No-Intro / Redump file names)
  3. libretro-thumbnails fuzzy match against that system's thumbnail index
  4. RetroAchievements box art (when the game is matched to RA)

Screenshots (rotated behind the selected game):
  local fanart if there is any, else screenshots: local ones, libretro's Named_Snaps and
  RetroAchievements' in-game image. Title screens only when there's nothing else: they have the
  game's name in them, and so does the home screen.

Logos (the game's name in its own lettering, on nothing):
  local marquees (what ES-DE and EmuDeck's scraper call them), else libretro's Named_Logos.
"""
import html
import json
import re
import threading
import time
import urllib.parse
from pathlib import Path

from . import net
from .paths import cache_dir

THUMBS = "https://thumbnails.libretro.com"
IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")
RETRY_AFTER = 3 * 86400
PLAYING = ("lr0", "ra0")        # which cached screenshots show the game being played (see _fetch_shots)
CACHE_VERSION = "2"     # bump to discard negative "not found" markers after matching fixes


def libretro_safe(name: str) -> str:
    return re.sub(r'[&*/:`<>?\\|"]', "_", name)


def _norm(s: str) -> str:
    s = s.lower()
    s = re.sub(r"^\d{4}\s*-\s+", "", s)
    s = re.sub(r"[\(\[][^\)\]]*[\)\]]", "", s)
    s = re.sub(r"^(.*?),\s*(the|a|an)\b", r"\2 \1", s)
    s = s.replace("&", "and")
    s = re.sub(r"\b(the|a|an)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", "", s)


def _regions(s: str) -> set:
    return {r.strip().lower() for grp in re.findall(r"\(([^)]*)\)", s) for r in grp.split(",")}


def _safe(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "_", name)[:150]


class Artwork:
    AT_ONCE = 3                     # SteamGridDB pictures fetched at the same time

    def __init__(self, emulation_dir: Path, rom_dir: Path, tasks, ra_boxart=None, ra_images=None, grid=None):
        self.emulation_dir = Path(emulation_dir)
        self.rom_dir = Path(rom_dir)
        self.tasks = tasks
        self.ra_boxart = ra_boxart     # callable(game) -> url or None (runs in worker)
        self.ra_images = ra_images     # callable(game) -> [urls] (runs in worker)
        self.dir = cache_dir() / "art"
        self.shot_dir = cache_dir() / "shots"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.shot_dir.mkdir(parents=True, exist_ok=True)
        self._migrate()
        self.state = {}                # game.id -> Path | None | "pending"
        self.shots = {}                # game.id -> [Path] | "pending"
        self.logo_dir = cache_dir() / "logos"
        self.logos = {}                # game.id -> Path | None | "pending"
        self.grid = grid               # SteamGridDB, or None without a key
        self.big = {}                  # (game.id, kind) -> Path | None | "pending"
        self._wanted, self._fetching = [], 0
        self.own = {}                  # (game.id, kind) -> the player's own fanart / logo
        self._indexes = {}
        self._index_locks = {}

    def _migrate(self):
        marker = self.dir / ".version"
        try:
            if marker.exists() and marker.read_text().strip() == CACHE_VERSION:
                return
            for neg in list(self.dir.rglob("*.none")) + list(self.shot_dir.rglob("*.none")):
                neg.unlink(missing_ok=True)
            marker.write_text(CACHE_VERSION)
        except OSError:
            pass

    # ------------------------------------------------------------ box art
    def get(self, game, fetch=True):
        """Return a local image path, or None (and start fetching in the background)."""
        st = self.state.get(game.id)
        if isinstance(st, Path):
            return st
        if st == "pending" or (st is None and game.id in self.state):
            return None
        local = self._local(game, self._local_cover_dirs(game))
        cp = self._cache_path(game)
        if not local and cp.exists():
            local = cp
        if local:
            self.state[game.id] = local
            return local
        if not fetch:
            return None
        self.state[game.id] = "pending"
        self.tasks.submit(self._fetch, game, callback=lambda p: self.state.__setitem__(game.id, p),
                          error=lambda e: self.state.pop(game.id, None))
        return None

    def refresh(self, game):
        cp = self._cache_path(game)
        no_shots = self.shot_dir / game.system.folder / (_safe(game.file_name) + ".none")
        for p in (cp, cp.with_suffix(".none"), no_shots):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
        self._logo_path(game).with_suffix(".none").unlink(missing_ok=True)
        if self.grid:
            self.grid.forget(game)
        for kind in ("hero", "logo", "tile"):
            if not isinstance(self.big.get((game.id, kind)), Path):
                self.big.pop((game.id, kind), None)
        self.state.pop(game.id, None)
        self.shots.pop(game.id, None)
        self.logos.pop(game.id, None)
        self.get(game)

    # ------------------------------------------------------------ SteamGridDB
    def use_grid(self, grid):
        """A key was added or removed."""
        self.grid = grid
        self.big.clear()
        self._wanted.clear()

    def _big(self, game, kind, fetch=True):
        """A picture from SteamGridDB: its path, None if there is none, "pending" while we find out."""
        at = (game.id, kind)
        if at in self.big or not self.grid:
            return self.big.get(at)
        path = self.grid.path(game, kind)
        if path.exists() or self.grid.nothing(game, kind) or self.grid.refused:
            self.big[at] = path if path.exists() else None
            return self.big[at]
        if not fetch:
            return None
        self.big[at] = "pending"
        self._wanted.append((game, kind))
        self._next_big()
        return "pending"

    def _next_big(self):
        """The newest wish first, and tiles last: the player is looking at the game they just moved to."""
        while self._wanted and self._fetching < self.AT_ONCE:
            i = max(range(len(self._wanted)), key=lambda i: (self._wanted[i][1] != "tile", i))
            (game, kind), grid = self._wanted.pop(i), self.grid
            self._fetching += 1

            def done(res, at=(game.id, kind), grid=grid):
                self._fetching -= 1
                if grid is self.grid:
                    self.big[at] = res if isinstance(res, Path) else None       # an error: try again next time
                self._next_big()
            self.tasks.submit(grid.fetch, game, kind, callback=done, error=done)

    def _mine(self, game, kind):
        """The player's own fanart (a list) or logo (a path), looked up once."""
        at = (game.id, kind)
        if at not in self.own:
            self.own[at] = self._local(game, self._local_dirs(game, "fanart"), many=True) if kind == "fanart" else \
                self._local(game, self._local_dirs(game, "marquees", "wheel"))
        return self.own[at]

    def backgrounds(self, game):
        """What to show behind the game, taking turns. Empty while there's nothing (yet)."""
        mine = self._mine(game, "fanart")
        if mine:
            return mine
        big = self._big(game, "hero")
        if big:
            return [big] if isinstance(big, Path) else []
        return self.screenshots(game)

    def tile(self, game, fetch=True):
        """Square art made for it, or None: then the box has to do."""
        big = self._big(game, "tile", fetch)
        return big if isinstance(big, Path) else None

    # ------------------------------------------------------------ logos
    def logo(self, game):
        """The game's logo as a local path, or None (and start looking for it in the background)."""
        found = self._mine(game, "logo") or self._big(game, "logo")
        if found:
            return found if isinstance(found, Path) else None
        if game.id in self.logos:
            st = self.logos[game.id]
            return st if isinstance(st, Path) else None
        dest, neg = self._logo_path(game), self._logo_path(game).with_suffix(".none")
        found = dest if dest.exists() else None
        looked = neg.exists() and time.time() - neg.stat().st_mtime < RETRY_AFTER
        self.logos[game.id] = found
        if not found and not looked:
            self.logos[game.id] = "pending"
            self.tasks.submit(self._fetch_logo, game, dest, neg,
                              callback=lambda p: self.logos.__setitem__(game.id, p),
                              error=lambda e: self.logos.__setitem__(game.id, None))
        return found

    def _logo_path(self, game) -> Path:
        return self.logo_dir / game.system.folder / (_safe(game.file_name) + ".png")

    def _fetch_logo(self, game, dest, neg):
        if self._libretro(game, "Named_Logos", dest):       # offline raises: then ask again next time
            return dest
        neg.parent.mkdir(parents=True, exist_ok=True)
        neg.touch()
        return None

    def _cache_path(self, game) -> Path:
        return self.dir / game.system.folder / (_safe(game.file_name) + ".png")

    def _local_cover_dirs(self, game):
        f = game.system.folder
        dm = self.emulation_dir / "tools" / "downloaded_media" / f
        return [dm / "covers", dm / "box2dfront",
                Path.home() / "ES-DE" / "downloaded_media" / f / "covers",
                self.rom_dir / f / "media" / "covers", self.rom_dir / f / "media" / "box2dfront",
                self.rom_dir / f / "media" / "images", self.rom_dir / f / "images"]

    def _local_dirs(self, game, *kinds):
        """Where scrapers put that kind of picture for this game's console."""
        f = game.system.folder
        return [base / kind for base in (self.emulation_dir / "tools" / "downloaded_media" / f,
                                         Path.home() / "ES-DE" / "downloaded_media" / f,
                                         self.rom_dir / f / "media") for kind in kinds]

    def _local(self, game, folders, many=False):
        names = [game.file_name, *game.alt_names]
        found = []
        for folder in folders:
            if not folder.is_dir():
                continue
            for n in names:
                for ext in IMG_EXT:
                    p = folder / (n + ext)
                    if p.exists():
                        if not many:
                            return p
                        found.append(p)
                        break
        return found if many else None

    def _fetch(self, game):
        dest = self._cache_path(game)
        neg = dest.with_suffix(".none")
        if neg.exists() and time.time() - neg.stat().st_mtime < RETRY_AFTER:
            return None
        try:
            if self._libretro(game, "Named_Boxarts", dest):
                return dest
            if self.ra_boxart and not game.extra.get("icon"):       # the RA Library shows its icon instead
                url = self.ra_boxart(game)
                if url and net.download_image(url, dest):
                    return dest
        except OSError:
            return None  # offline: don't write a negative marker, retry next launch
        dest.parent.mkdir(parents=True, exist_ok=True)
        neg.touch()
        return None

    def _libretro(self, game, kind, dest) -> bool:
        thumb_sys = game.system.thumb
        if not thumb_sys:
            return False
        names = [game.file_name, *game.alt_names]
        for n in names:                       # exact
            if net.download_image(self._thumb_url(thumb_sys, n, kind), dest):
                return True
        for n in names:                       # fuzzy
            best = self._fuzzy(thumb_sys, n, kind)
            if best and net.download_image(self._thumb_url(thumb_sys, best, kind), dest):
                return True
        return False

    # ------------------------------------------------------------ screenshots
    def screenshots(self, game):
        """Local paths of background screenshots available now (fetches the rest once)."""
        st = self.shots.get(game.id)
        if isinstance(st, list):
            return st
        if st == "pending":
            return []
        fanart = self._local(game, self._local_dirs(game, "fanart"), many=True)
        if fanart:
            self.shots[game.id] = fanart
            return fanart
        folder = self.shot_dir / game.system.folder
        # not glob(): names have [brackets] in them
        prefix = _safe(game.file_name) + "__"
        cached = sorted(p for p in folder.iterdir() if p.name.startswith(prefix)) if folder.is_dir() else []
        have = (self._local(game, self._local_dirs(game, "screenshots"), many=True)
                + [p for p in cached if p.stem[len(prefix):] in PLAYING]) or \
            self._local(game, self._local_dirs(game, "titlescreens"), many=True) + cached
        if have or (folder / (_safe(game.file_name) + ".none")).exists():
            self.shots[game.id] = have
            return have
        self.shots[game.id] = "pending"
        self.tasks.submit(self._fetch_shots, game, callback=lambda r: self.shots.__setitem__(game.id, r),
                          error=lambda e: self.shots.pop(game.id, None))
        return []

    def pictures(self, game):
        """Everything there is to look at, for the game's page: big art, screenshots, title screen, box."""
        if self.shots.get(game.id) == "pending" or not isinstance(self.shots.get(game.id), list):
            self.screenshots(game)
        folder, prefix = self.shot_dir / game.system.folder, _safe(game.file_name) + "__"
        cached = sorted(p for p in folder.iterdir() if p.name.startswith(prefix)) if folder.is_dir() else []
        cached.sort(key=lambda p: p.stem[len(prefix):] not in PLAYING)
        box, big = self.get(game), self._big(game, "hero")
        first = [big] if isinstance(big, Path) else []
        mine = self._local(game, self._local_dirs(game, "fanart", "screenshots", "titlescreens"), many=True)
        return [*first, *mine, *cached, *([box] if box else [])]

    def _fetch_shots(self, game):
        folder = self.shot_dir / game.system.folder
        base = _safe(game.file_name)
        out = []
        try:
            for i, kind in enumerate(("Named_Snaps", "Named_Titles")):
                dest = folder / f"{base}__lr{i}.png"
                if self._libretro(game, kind, dest):
                    out.append(dest)
            if self.ra_images:
                for i, url in enumerate(self.ra_images(game) or []):
                    dest = folder / f"{base}__ra{i}.png"
                    if url and net.download_image(url, dest):
                        out.append(dest)
        except OSError:
            return out
        if not out:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / (base + ".none")).touch()
        return [p for p in out if p.stem.rpartition("__")[2] in PLAYING] or out

    # ------------------------------------------------------------ libretro index
    @staticmethod
    def _thumb_url(thumb_sys, name, kind="Named_Boxarts"):
        return f"{THUMBS}/{urllib.parse.quote(thumb_sys)}/{kind}/{urllib.parse.quote(libretro_safe(name))}.png"

    def _index(self, thumb_sys, kind="Named_Boxarts"):
        key = (thumb_sys, kind)
        lock = self._index_locks.setdefault(key, threading.Lock())
        with lock:
            if key in self._indexes:
                return self._indexes[key]
            suffix = "" if kind == "Named_Boxarts" else "." + kind
            p = self.dir / "_index" / (libretro_safe(thumb_sys) + suffix + ".json")
            names = None
            if p.exists() and time.time() - p.stat().st_mtime < 30 * 86400:
                try:
                    names = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    names = None
            if names is None:
                try:
                    page = net.get(f"{THUMBS}/{urllib.parse.quote(thumb_sys)}/{kind}/", timeout=40)
                    text = page.decode("utf-8", "replace")
                    names = [html.unescape(urllib.parse.unquote(m))[:-4]
                             for m in re.findall(r'href="([^"]+\.png)"', text)]
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(json.dumps(names), encoding="utf-8")
                except OSError:
                    names = []
            idx = {}
            for n in names:
                idx.setdefault(_norm(n), []).append(n)
            self._indexes[key] = idx
            return idx

    def _fuzzy(self, thumb_sys, file_name, kind="Named_Boxarts"):
        idx = self._index(thumb_sys, kind)
        key = _norm(file_name)
        cands = idx.get(key)
        if not cands:
            base = _norm(re.split(r"\s[-:]\s", re.sub(r"[\(\[].*", "", re.sub(r"^\d{4}\s*-\s+", "", file_name)))[0])
            cands = idx.get(base) if base and len(base) > 3 else None
        if not cands:
            return None
        want = _regions(file_name) or {"usa"}
        pref = ["usa", "world", "europe", "japan"]

        def score(n):
            r = _regions(n)
            s = len(r & want) * 10
            for i, p in enumerate(pref):
                if p in r:
                    s += (len(pref) - i)
                    break
            return s - len(n) * 0.01
        return max(cands, key=score)
