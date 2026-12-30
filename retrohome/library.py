"""Library + RetroAchievements state shared by the UI screens."""
import json
import time
from collections import Counter
from pathlib import Path

from . import progression
from .paths import cache_dir, config_dir
from .retroach import RAError, RetroAchievements, media_url
from .scanner import scan_library

RECENT = 12             # games on the home screen
NEW = 4                 # of those, at most this many that were added but never played


class Library:
    def __init__(self, config, tasks):
        self.config = config
        self.tasks = tasks
        self.by_system = {}
        self.all = []
        self.by_id = {}
        self._by_ra = (-1, {})    # (version, {RetroAchievements game id: Game})
        self.scanning = False
        self.scan_status = ""
        self.version = 0          # bumps when contents change
        self.added = {}           # game.id -> when it first turned up (0: it was there from the start)

    def scan(self, on_done=None):
        if self.scanning:
            return
        self.scanning = True
        rom_dir = Path(self.config["rom_dir"])

        def progress(i, n, folder):
            self.scan_status = f"Scanning {folder} ({i}/{n})"

        def work():
            return scan_library(rom_dir, self.config["hidden_systems"], progress)

        def done(lib):
            self.by_system = lib
            self.all = sorted((g for gs in lib.values() for g in gs), key=lambda g: g.title.lower())
            self.by_id = {g.id: g for g in self.all}
            self._note_new(rom_dir)
            self.scanning = False
            self.scan_status = ""
            self.version += 1
            if on_done:
                on_done()

        def fail(e):
            self.scanning = False
            self.scan_status = f"Scan failed: {e}"
        self.tasks.submit(work, callback=done, error=fail)

    def _note_new(self, rom_dir):
        """Remember when each game first turned up. The first look at a ROM folder makes nothing new. Games
        that are gone stay known: the SD card may just be out."""
        file, now = config_dir() / "added.json", int(time.time())
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            folders = data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            folders = {}
        known = folders.get(str(rom_dir))
        self.added = dict(known) if isinstance(known, dict) else {}
        fresh = [g.id for g in self.all if g.id not in self.added]
        if not fresh:
            return
        self.added.update(dict.fromkeys(fresh, now if self.added else 0))
        try:
            file.parent.mkdir(parents=True, exist_ok=True)
            part = file.with_suffix(".part")
            part.write_text(json.dumps({**folders, str(rom_dir): self.added}), encoding="utf-8")
            part.replace(file)
        except OSError:
            pass                    # then they're new again next time

    def recent(self, only_ra=False) -> list:
        """The home screen's games: what you played or added last. If that's only a few, others fill the row."""
        shown = self.visible(only_ra)
        played = [g for g in shown if self.config.last_played(g.id)]
        new = [g for g in shown if self.added.get(g.id) and not self.config.last_played(g.id)]
        new = sorted(new, key=lambda g: -self.added[g.id])[:NEW]
        first = sorted(played + new, key=lambda g: -(self.config.last_played(g.id) or self.added[g.id]))[:RECENT]
        ids = {g.id for g in first}
        return first + [g for g in shown if g.id not in ids][:RECENT - len(first)]

    @property
    def by_ra(self) -> dict:
        """{RetroAchievements game id: Game} for every matched game."""
        if self._by_ra[0] != self.version:
            self._by_ra = (self.version, {g.ra_game_id: g for g in reversed(self.all) if g.ra_game_id})
        return self._by_ra[1]

    def counts_by_console(self) -> dict:
        """{RetroAchievements console id: number of games here}."""
        return Counter(g.system.ra for g in self.all if g.system.ra)

    def visible(self, only_ra=False):
        """Games to show: only ones with a RetroAchievements set when only_ra is on."""
        return [g for g in self.all if g.ra_game_id] if only_ra else list(self.all)

    def categories(self, only_ra=False):
        """[(key, label, [games])]: all of them, favourites, and each console."""
        shown = self.visible(only_ra)
        cats = []
        if not shown:
            return cats
        cats.append(("home", "Home", sorted(shown, key=lambda g: g.display_title.lower())))
        favs = [g for g in shown if self.config.is_fav(g.id)]
        if favs:
            cats.append(("favs", "Favourites", favs))
        by_sys = {}
        for g in shown:
            by_sys.setdefault(g.system.folder, []).append(g)
        for folder in sorted(by_sys, key=lambda f: by_sys[f][0].system.name.lower()):
            games = by_sys[folder]
            cats.append((folder, games[0].system.label, games))
        return cats


class RAState:
    """Profile, tracker data and per-game progress, fetched in the background."""

    def __init__(self, config, tasks, library):
        self.config = config
        self.tasks = tasks
        self.library = library
        self.client = None
        self.profile = None
        self.recent = []
        self.completion = []
        self.progress = {}        # ra game id -> dict
        self._progress_ts = {}
        self._pending = set()
        self.error = ""
        self.loading = False
        self.matching = False
        self.match_status = ""
        self.last_refresh = 0
        self.version = 0
        self._info = {}
        self._times = {}          # ra game id -> {"beat", "complete", "master"} seconds
        self.prog = None          # progression.Progress
        self.awards = {}          # ra game id -> award key
        self.events = []          # celebrations waiting to be shown
        self.on_progress = None   # callback after profile/progression refresh
        self._match_path = cache_dir() / "ra" / "matches.json"
        self._matches = None      # game id -> {"size", "m"}: remembered between sessions
        self.reconfigure()

    @property
    def enabled(self):
        return self.client is not None

    def reconfigure(self):
        if self.config.ra_enabled:
            self.client = RetroAchievements(self.config["ra_user"], self.config["ra_key"])
        else:
            self.client = None
        self.profile, self.recent, self.completion = None, [], []
        self.completion_by_id = {}
        self.in_progress, self.completed = [], []       # from completion, latest activity first
        self.loading = False        # a request for the previous account is ignored when it returns
        self.progress.clear()
        self._progress_ts.clear()
        self.prog = None
        self.awards = {}
        self.events = []
        self.error = ""

    # ------------------------------------------------------------ tracker
    def progress_age(self, ra_id) -> float:
        """When a game's progress was last fetched (0: never)."""
        return self._progress_ts.get(ra_id, 0)

    def refresh(self, force=False):
        if not self.client or self.loading:
            return
        if not force and time.time() - self.last_refresh < 120:
            return
        self.loading = True
        client = self.client

        def work():
            prof = client.profile()
            try:
                prof = dict(prof, **client.rank())   # site rank for the profile overview
            except (RAError, OSError, ValueError, TypeError):
                pass
            try:
                recent = client.recent_achievements()
            except RAError:
                recent = []
            try:
                comp = client.completion_all()
            except RAError:
                comp = []
            return prof, recent, comp

        def done(res):
            if client is not self.client:   # account changed meanwhile: drop this result
                self.loading = False
                return
            self.profile, self.recent, self.completion = res
            self.completion_by_id = {int(c.get("GameID") or 0): c for c in self.completion}
            latest = sorted((c for c in self.completion if int(c.get("MaxPossible") or 0)),
                            key=lambda c: c.get("MostRecentAwardedDate") or "", reverse=True)
            self.in_progress = [c for c in latest if int(c.get("NumAwarded") or 0) < int(c["MaxPossible"])]
            self.completed = [c for c in latest if int(c.get("NumAwarded") or 0) >= int(c["MaxPossible"])]
            self.recent.sort(key=lambda a: a.get("Date", ""), reverse=True)
            self._update_progression()
            if self.on_progress:
                self.on_progress()
            self.error = ""
            self.loading = False
            self.last_refresh = time.time()
            self.version += 1

        def fail(e):
            self.loading = False
            if client is not self.client:
                return
            self.error = str(e)
            self.last_refresh = time.time()
            self.version += 1
        self.tasks.submit(work, callback=done, error=fail)

    def _update_progression(self):
        self.prog = progression.compute(self.profile, self.completion)
        awards, titles = {}, {}
        for gid, c in self.completion_by_id.items():
            a = progression.entry_award(c)
            if a:
                awards[gid], titles[gid] = a, c
        self.awards = awards
        # Celebrate anything new since the last snapshot we saved for this user.
        snap = self.config.get("ra_snapshot") or {}
        if snap.get("user") == self.client.user and snap.get("curve") == progression.CURVE_VERSION:
            old_awards = {int(k): v for k, v in (snap.get("awards") or {}).items()}
            for gid, a in awards.items():
                old = old_awards.get(gid, "")
                if progression.AWARD_INFO[a]["rank"] > progression.AWARD_INFO.get(old, {"rank": 0})["rank"] \
                        and a in (progression.AWARD_MYTHIC, progression.AWARD_PLATINUM):
                    c = titles[gid]
                    self.events.append(dict(kind="award", award=a, title=c.get("Title", ""),
                                            icon=media_url(c.get("ImageIcon", "")), size=c.get("MaxPossible", 0)))
            if self.prog.level > int(snap.get("level") or 0) > 0:
                self.events.append(dict(kind="level", old=int(snap["level"]), new=self.prog.level))
        self.config["ra_snapshot"] = {"user": self.client.user, "level": self.prog.level,
                                      "curve": progression.CURVE_VERSION,
                                      "awards": {str(k): v for k, v in awards.items()}}

    def award_for(self, game):
        return self.awards.get(game.ra_game_id, "") if game.ra_game_id else ""

    def game_progress(self, ra_id, force=False):
        """Return cached progress dict (or None) and fetch if stale."""
        if not self.client or not ra_id:
            return None
        ts = self._progress_ts.get(ra_id, 0)
        if (force or time.time() - ts > 600) and ra_id not in self._pending:
            self._pending.add(ra_id)
            client = self.client

            def done(data):
                self._pending.discard(ra_id)
                if client is self.client and isinstance(data, dict):    # else: account changed meanwhile
                    self.progress[ra_id] = data
                    self._progress_ts[ra_id] = time.time()
                    self._info.setdefault(ra_id, data)
                    self.version += 1

            def fail(e):
                self._pending.discard(ra_id)
                self._progress_ts[ra_id] = time.time() - 480  # retry in ~2 min
            self.tasks.submit(client.game_progress, ra_id, callback=done, error=fail)
        return self.progress.get(ra_id)

    # ------------------------------------------------------------ matching
    def _load_matches(self):
        if self._matches is None:
            try:
                with open(self._match_path, encoding="utf-8") as f:
                    self._matches = json.load(f)
            except (OSError, ValueError):
                self._matches = {}
        return self._matches

    def _save_matches(self):
        try:
            self._match_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._match_path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._matches or {}, f)
            tmp.replace(self._match_path)
        except OSError:
            pass

    def apply_cached_matches(self):
        """Instantly restore last session's matches (same file, same size)."""
        cache = self._load_matches()
        for g in self.library.all:
            e = cache.get(g.id)
            if e and not g.ra_game_id and e.get("size") == g.size:
                self._apply_match(g, e["m"], None, remember=False)

    def match_library(self, on_match=None):
        if not self.client or self.matching:
            return
        self.apply_cached_matches()
        self.matching = True
        client = self.client
        games = [g for g in self.library.all if g.system.ra and not g.ra_game_id]
        # recently played first so the home row lights up quickly
        games.sort(key=lambda g: -self.config.last_played(g.id))

        def work():
            for i, g in enumerate(games):
                if client is not self.client:
                    return
                self.match_status = f"Matching achievements {i + 1}/{len(games)}"
                try:
                    m = client.match(g)
                except Exception:       # never let one bad file stop matching
                    m = None
                if m:
                    self.tasks.call_soon(self._apply_match, g, m, on_match)
                if i % 200 == 199:
                    client.flush_hash_cache()
            client.flush_hash_cache()

        def done(_):
            self.matching = False
            self.match_status = ""
            self.version += 1
            self.library.version += 1
            self._save_matches()

        def fail(e):
            self.matching = False
            self.match_status = ""
            self._save_matches()
        self.tasks.submit(work, callback=done, error=fail)

    def _apply_match(self, game, m, on_match, remember=True):
        if remember:
            keep = {k: m.get(k) for k in ("ID", "Title", "ImageIcon", "Points", "NumAchievements")}
            self._load_matches()[game.id] = {"size": game.size, "m": keep}
        game.ra_game_id = int(m.get("ID") or 0)
        game.ra_title = m.get("Title", "")
        game.extra["ra_icon"] = media_url(m.get("ImageIcon", ""))
        game.extra["ra_points"] = m.get("Points", 0)
        game.extra["ra_count"] = m.get("NumAchievements", 0)
        self.library.version += 1
        if on_match:
            on_match(game)

    def game_times(self, ra_id):
        """How long the game usually takes ({} until known); fetched once per game."""
        if self.client and ra_id and ra_id not in self._times:
            self._times[ra_id] = {}
            self.tasks.submit(self.client.game_times, ra_id,
                              callback=lambda t: self._times.__setitem__(ra_id, t), error=lambda e: None)
        return self._times.get(ra_id) or {}

    def _game_info(self, game):
        """Worker-thread helper: cached API_GetGame for a matched game."""
        if not self.client or not game.ra_game_id:
            return None
        if game.ra_game_id not in self._info:
            prog = self.progress.get(game.ra_game_id)
            if prog and prog.get("ImageBoxArt"):
                self._info[game.ra_game_id] = prog
            else:
                try:
                    info = self.client.game_info(game.ra_game_id)
                except RAError:
                    return None
                self._info[game.ra_game_id] = info if isinstance(info, dict) else {}
        return self._info[game.ra_game_id]

    def boxart_for(self, game):
        info = self._game_info(game)
        return media_url(info.get("ImageBoxArt", "")) if info else None

    def images_for(self, game):
        info = self._game_info(game)
        if not info:
            return []
        return [media_url(info.get(k, "")) for k in ("ImageIngame", "ImageTitle") if info.get(k)]

    def year_of(self, game):
        """Worker-thread helper: the year a matched game came out, or None."""
        year = str((self._game_info(game) or {}).get("Released") or "")[:4]
        return int(year) if year.isdigit() else None

    def library_completion(self, game):
        """Completion entry from the tracker list for a game, if present."""
        return self.completion_by_id.get(game.ra_game_id)
