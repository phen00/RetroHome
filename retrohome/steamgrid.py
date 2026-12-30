"""Artwork from SteamGridDB (steamgriddb.com): big backgrounds, logos and square tiles, made by its members.
It started with Steam games but has console games, too.

It needs a free key of the player's own. Everything here runs in worker threads. A game is only taken
to be the same one if its whole name matches: the wrong art is worse than none.
"""
import io
import json
import os
import re
import tempfile
import time
import unicodedata
import urllib.parse
from pathlib import Path

from . import net

API = "https://www.steamgriddb.com/api/v2"
KEY_URL = "https://www.steamgriddb.com/profile/preferences/api"
RETRY_AFTER = 14 * 86400            # look again for games that had nothing
SAFE = {"types": "static", "nsfw": "false", "humor": "false"}

# kind -> (endpoint, filters to try in order, biggest size to keep, file type)
KINDS = {
    "hero": ("heroes", [{"styles": "alternate"}], (3840, 1240), ".jpg"),
    "logo": ("logos", [{"styles": "official"}, {"styles": "white,custom"}], (1000, 600), ".png"),
    "tile": ("grids", [{"dimensions": "1024x1024,512x512", "styles": "alternate"},
                       {"dimensions": "1024x1024,512x512"}], (512, 512), ".jpg"),
}
# not X: Mega Man X isn't Mega Man 10
ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "xi": "11",
         "xii": "12", "xiii": "13", "xiv": "14", "xv": "15", "xvi": "16"}


class BadKey(Exception):
    """SteamGridDB doesn't accept the key."""


def name_key(name: str) -> str:
    """The same for every way of writing a game's name: 'Final Fantasy VII' and 'FINAL FANTASY 7 (1997)'."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[\(\[~][^\)\]~]*[\)\]~]", " ", s).replace("&", " and ").replace("'", "")
    words = [ROMAN.get(w, w) for w in re.findall(r"[a-z0-9]+", s) if w not in ("the", "a", "an")]
    if len(words) > 1 and words[-1] == "version":           # Pokemon Emerald Version
        words.pop()
    return "".join(words)


def names_of(game) -> list:
    """What the game may be called there: RetroAchievements' names first, then what its file is called."""
    out, seen = [], set()
    for n in (*game.ra_title.split(" | "), game.title, *game.alt_names):
        n = re.sub(r"\s+", " ", re.sub(r"~[^~]*~|\([^)]*\)|\[[^\]]*\]", " ", n)).strip()
        n = re.sub(r"^([^:]*?), (The|A|An)\b", r"\2 \1", n)
        key = name_key(n)
        if key and key not in seen:
            seen.add(key)
            out.append(n)
    return out


def best_match(name: str, found: list, year=None):
    """The search result that is this game, or None. `year` is called only if there are several: the one from
    about that year, or without one, the oldest (the console game rather than its remake)."""
    same = [g for g in found if isinstance(g, dict) and name_key(str(g.get("name", ""))) == name_key(name)]
    if len(same) < 2:
        return same[0] if same else None

    def released(g):
        at = g.get("release_date")
        return time.gmtime(max(0, int(at))).tm_year if at else 9999
    want = int((year() if year else 0) or 0)
    return min(same, key=lambda g: abs(released(g) - want) if want else released(g))


def best_picture(kind: str, items: list):
    """They come best-liked first. Art with English words (or none) goes before other languages, and
    backgrounds need enough detail for a big screen."""
    items = [i for i in items if isinstance(i, dict) and str(i.get("url", "")).startswith("https://")]

    def rank(i):
        foreign = str(i.get("language") or "en") not in ("en", "none")
        small = kind == "hero" and int(i.get("height") or 0) < 1000
        return foreign, small
    return min(items, key=rank) if items else None


class SteamGridDB:
    def __init__(self, key, folder: Path, year=None):
        self.key = key
        self.folder = Path(folder)
        self.year = year            # callable(game) -> year it came out, or None
        self.refused = False        # the key doesn't work (any more)
        self._ids = {}              # game.id -> its number there, 0 if it has none

    # ---- their API
    def _ask(self, path, **params):
        """The list they answer with; empty if they don't know the game."""
        if self.refused:
            raise BadKey("SteamGridDB doesn't accept the key")
        url = f"{API}/{path}" + ("?" + urllib.parse.urlencode(params, safe=",") if params else "")
        try:
            res = json.loads(net.get(url, headers={"Authorization": f"Bearer {self.key}"}))
        except net.HttpError as e:
            if e.code in (401, 403):
                self.refused = True
                raise BadKey("SteamGridDB doesn't accept the key") from None
            if e.code in (400, 404):
                return []
            raise
        except ValueError:
            raise OSError("SteamGridDB sent something unreadable") from None
        data = res.get("data") if isinstance(res, dict) else None
        return data if isinstance(data, list) else []

    def check(self):
        """Raises BadKey (or OSError when offline)."""
        self._ask("search/autocomplete/zelda")

    def find(self, game) -> int:
        if game.id not in self._ids:
            hit = None
            for name in names_of(game):
                found = self._ask("search/autocomplete/" + urllib.parse.quote(name.replace("/", " "), safe=""))
                hit = best_match(name, found, (lambda: self.year(game)) if self.year else None)
                if hit:
                    break
            self._ids[game.id] = int(hit["id"]) if hit else 0
        return self._ids[game.id]

    # ---- pictures on disk
    def path(self, game, kind) -> Path:
        name = re.sub(r'[<>:"/\\|?*]', "_", game.file_name)[:150]
        return self.folder / kind / game.system.folder / (name + KINDS[kind][3])

    def nothing(self, game, kind) -> bool:
        """We looked not long ago, and there was none."""
        try:
            return time.time() - self.path(game, kind).with_suffix(".none").stat().st_mtime < RETRY_AFTER
        except OSError:
            return False

    def forget(self, game):
        self._ids.pop(game.id, None)
        for kind in KINDS:
            self.path(game, kind).with_suffix(".none").unlink(missing_ok=True)

    def fetch(self, game, kind):
        """Get the picture. Returns its path, or None if there is none (which is remembered)."""
        endpoint, tries, size, _ = KINDS[kind]
        dest, number = self.path(game, kind), self.find(game)
        for filters in tries if number else ():
            pic = best_picture(kind, self._ask(f"{endpoint}/game/{number}", **SAFE, **filters))
            if pic and _keep(net.get(pic["url"], 60), dest, size):
                return dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.with_suffix(".none").touch()
        return None


def _keep(data: bytes, dest: Path, size) -> bool:
    """Save a picture no bigger than we'd ever show it: some are 20 MB as they come."""
    import pygame
    try:
        im = pygame.image.load(io.BytesIO(data))
        w, h = im.get_size()
        k = min(1, size[0] / w, size[1] / h)
        if im.get_bitsize() not in (24, 32):
            clear = pygame.Surface((w, h), pygame.SRCALPHA)
            clear.blit(im, (0, 0))
            im = clear
        if k < 1:
            im = pygame.transform.smoothscale(im, (max(2, round(w * k)), max(2, round(h * k))))
        if dest.suffix == ".jpg" and im.get_flags() & pygame.SRCALPHA:      # transparent parts would turn out odd
            flat = pygame.Surface(im.get_size(), 0, 24)
            flat.blit(im, (0, 0))
            im = flat
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=dest.parent, suffix=dest.suffix)
        os.close(fd)
        try:
            pygame.image.save(im, tmp)
            os.replace(tmp, dest)
        finally:
            Path(tmp).unlink(missing_ok=True)
        return True
    except (pygame.error, ValueError):
        return False
