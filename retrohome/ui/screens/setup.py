"""First-run setup: ROM folder and RetroAchievements sign-in."""
import os
import string
from pathlib import Path

from ...padstyle import text_label
from ...paths import IS_WINDOWS, default_new_rom_dir, default_rom_dir_candidates
from ...rakey import SETTINGS_URL
from ...retroach import RAError, RetroAchievements
from ...scanner import ensure_rom_dir
from ...steamgrid import KEY_URL, BadKey, SteamGridDB
from ...systems import ALL_FOLDERS
from .. import gfx
from ..screen import Screen
from ..widgets import list_rows, move
from .browser_host import open_page
from .keyboard import Keyboard
from .menu import Menu


def _count_system_folders(p: Path) -> int:
    try:
        names = {e.name.lower() for e in os.scandir(p) if e.is_dir()}
    except OSError:
        return 0
    return len(names & set(ALL_FOLDERS))


def choose_rom_dir(app, path: Path, then):
    """Validate/create the folder, save it, then call then()."""
    path = Path(path)

    def save():
        app.config["rom_dir"] = str(path)
        then()

    def create():
        try:
            ensure_rom_dir(path)
        except OSError as e:
            app.dialog("Couldn't create folder", str(e))
            return
        app.toast(f"Created {path}")
        save()

    if not path.exists():
        app.dialog("Create ROM folder?",
                   f"{path} doesn't exist yet. Create it with a sub-folder for each system "
                   f"(nes, snes, psx, ...) like EmuDeck does?",
                   [("Create", create), ("Cancel", None)])
        return
    if _count_system_folders(path) == 0:
        app.dialog("No system folders found",
                   f"{path} has no system folders (nes, snes, gba, ...). Create them here, "
                   f"or use the folder as it is?",
                   [("Create folders", create), ("Use as is", save), ("Cancel", None)])
        return
    save()


class Welcome(Menu):
    def __init__(self, app, from_settings=False):
        self.from_settings = from_settings
        super().__init__(
            app,
            "Choose your ROM folder" if from_settings else "Welcome to RetroHome",
            "The folder with a sub-folder for each console. If you use EmuDeck, that's Emulation/roms and "
            "RetroHome uses its emulators too. If you don't, RetroHome gets the emulators for you.",
            on_back=(lambda: app.pop()) if from_settings else None,
            step="" if from_settings else "First-time setup",
        )
        items = []
        for c in default_rom_dir_candidates():
            n = _count_system_folders(c)
            items.append((f"Use {c}", f"Found {n} system folders" if n else "Folder exists",
                          lambda c=c: choose_rom_dir(app, c, self._next)))
        items.append(("Browse for a folder…", "Pick any folder with the controller",
                      lambda: app.push(FolderBrowser(app, self._picked))))
        new = default_new_rom_dir()
        if not new.exists():
            items.append(("Create a new ROM folder", str(new),
                          lambda: choose_rom_dir(app, new, self._next)))
        if not from_settings:
            items.append(("Quit", "", app.quit))
        self.set_items(items)

    def _picked(self, path):
        choose_rom_dir(self.app, path, self._next)

    def _next(self):
        if self.from_settings:
            self.app.open_library()
            self.app.toast("ROM folder changed")
            return
        app = self.app
        if app.config.active_id:
            app.activate_profile(app.config.active_id)
        else:
            app.stack.clear()
            app.start()


class FolderBrowser(Screen):
    def __init__(self, app, on_pick, start=None, title="Select ROM folder", check=_count_system_folders):
        super().__init__(app)
        self.on_pick = on_pick
        self.title = title
        self.check = check
        start = Path(start) if start else (Path(app.config["rom_dir"]) if app.config["rom_dir"] else Path.home())
        while not start.exists() and start != start.parent:
            start = start.parent
        self.path = start if start.exists() else None
        self.sel = 0
        self.scroll = 0
        self.entries = []
        self._load()

    def _roots(self):
        if IS_WINDOWS:
            out = []
            for drive in string.ascii_uppercase:
                p = Path(f"{drive}:/")
                try:
                    if p.exists():
                        out.append((f"{drive}:\\", p))
                except OSError:
                    pass
            out.append(("Home", Path.home()))
            return out
        out = [("Home", Path.home()), ("/ (root)", Path("/"))]
        for m in (Path("/run/media"), Path("/media"), Path("/mnt")):
            if m.is_dir():
                out.append((f"{m}  (SD cards & drives)", m))
        return out

    def _load(self):
        if self.path is None:
            self.entries = self._roots()
        else:
            self.entries = [("Up one level", None)]
            try:
                dirs = sorted((e.name for e in os.scandir(self.path) if e.is_dir() and not e.name.startswith(".")),
                              key=str.lower)
            except OSError:
                dirs = []
            self.entries += [(d, self.path / d) for d in dirs]
        self.found = self.check(self.path) if self.path and self.check else 0      # console folders in here
        self.sel = 0
        self.scroll = 0

    def _up(self):
        if self.path is None:
            return
        parent = self.path.parent
        self.path = None if parent == self.path else parent
        self._load()

    def on_action(self, a):
        n = len(self.entries)
        if a in ("up", "down") and n:
            self.sel = (self.sel + (1 if a == "down" else -1)) % n
        elif a in ("lb", "rb") and n:
            self.sel = move(self.sel, a, n, 8)
        elif a == "a" and n:
            p = self.entries[self.sel][1]
            if p is None:
                self._up()
            else:
                self.path = p
                self._load()
        elif a == "b":
            if self.path is None:
                self.app.pop()
            else:
                self._up()
        elif a == "x" and self.path is not None:
            p = self.path
            self.app.pop()
            self.on_pick(p)
        elif a == "y" and self.path is not None:
            def made(name):
                if not name:
                    return
                try:
                    (self.path / name).mkdir(exist_ok=True)
                    self.path = self.path / name
                    self._load()
                except OSError as e:
                    self.app.dialog("Couldn't create folder", str(e))
            self.app.push(Keyboard(self.app, "New folder name", "roms", made))
        elif a == "select":
            self.app.pop()

    def draw(self, s):
        gfx.blit_text(s, self.title, (120, 60), 36, gfx.TEXT)
        cur = str(self.path) if self.path else "This computer"
        gfx.blit_text(s, cur, (120, 112), 20, gfx.TEXT_DIM, max_w=gfx.W - 240)
        use = text_label(self.app.input.pad_family, "x") if self.app.input.last_device == "pad" else "X"
        if self.path and self.found:
            gfx.blit_text(s, f"✓ Looks like a ROM folder ({self.found} systems) - press {use} to use it",
                          (120, 142), 18, gfx.GREEN)
        elif self.path:
            gfx.blit_text(s, f"Open the folder, then press {use} to use it", (120, 142), 18, gfx.TEXT_DIM)
        for i, r in list_rows(self, s, len(self.entries), 184, 52, gap=8, margin=120, bottom=80):
            name, path = self.entries[i]
            icon = "↑" if path is None else "›"
            gfx.blit_text(s, icon, (r.x + 24, r.centery), 20, gfx.TEXT_DIM, anchor="center")
            gfx.blit_text(s, name, (r.x + 44, r.centery), 20, gfx.TEXT, max_w=r.w - 62, anchor="midleft")
        if not self.entries:
            gfx.blit_text(s, "(empty)", (120, 184), 20, gfx.TEXT_FAINT)

    def hints(self):
        h = [("a", "Open"), ("b", "Up")]
        if self.path is not None:
            h += [("x", "Use this folder"), ("y", "New folder")]
        return h


class RASetup(Menu):
    def __init__(self, app, first_run=False):
        self.first_run = first_run
        self.user = app.config["ra_user"] or ""
        self.key = app.config["ra_key"] or ""
        self.status = ""
        self.busy = False
        super().__init__(
            app, "RetroAchievements",
            "Sign in to follow your achievements here. To earn them, sign in inside RetroArch and your other "
            "emulators as well.",
            on_back=self._back, step="Link your account" if first_run else "")
        self._build()

    def _back(self):
        if self.first_run:
            self.app.open_library()
        else:
            self.app.pop()

    def _build(self):
        masked = (self.key[:4] + "•" * max(0, len(self.key) - 4)) if self.key else "Not set"
        items = [
            ("Sign in with password", "The easy way: sign in on their site and RetroHome does the rest",
             self._password_sign_in),
            ("Username", self.user or "Not set", lambda: self.app.push(
                Keyboard(self.app, "RetroAchievements username", self.user, self._set_user))),
            ("Web API key", masked, lambda: self.app.push(
                Keyboard(self.app, "Web API key", self.key, self._set_key, secret=True,
                         hint="retroachievements.org → Settings → Keys → Web API Key"))),
            ("Sign in", self.status or "Checks your details and saves them", self._verify),
        ]
        if self.app.config.ra_enabled:
            items.append(("Sign out", "Remove saved RetroAchievements details", self._sign_out))
        items.append(("Skip for now" if self.first_run else "Back", "", self._back))
        self.set_items(items)

    def _password_sign_in(self):
        def named(user):
            self._set_user(user)
            self._verify()

        def closed(results):
            found = next((r for r in reversed(results or []) if r.get("status") == "ra_key"), None)
            if not found:
                self.status = "No key found - sign in on the page, or type your key below"
                self._build()
                return
            self.key = found["key"]
            self.user = found.get("user") or self.user
            if self.user:
                self._verify()
            else:
                self._build()
                self.app.push(Keyboard(self.app, "RetroAchievements username", "", named))
        open_page(self.app, SETTINGS_URL, "Sign in to RetroAchievements", ["--grab-ra-key"], closed,
                  note="Sign in on the page. RetroHome picks up your Web API key and signs you in.")

    def _set_user(self, v):
        self.user = v
        self._build()

    def _set_key(self, v):
        self.key = v.replace(" ", "")
        self._build()

    def _verify(self):
        if self.busy:
            return
        if not self.user or not self.key:
            self.status = "Enter both your username and Web API key first"
            self._build()
            return
        self.busy = True
        self.status = "Checking…"
        self._build()
        client = RetroAchievements(self.user, self.key)

        def ok(profile):
            self.busy = False
            self.app.config["ra_user"] = profile.get("User") or self.user
            self.app.config["ra_key"] = self.key
            self.app.toast(f"Signed in as {profile.get('User', self.user)}")
            if self.first_run:
                self.app.open_library()
            else:
                self.app.pop()
                self.app.ra.reconfigure()
                self.app.ra.refresh(force=True)
                self.app.match_library()

        def bad(e):
            self.busy = False
            self.status = str(e) if isinstance(e, RAError) else f"Error: {e}"
            self._build()
        self.app.tasks.submit(client.verify, callback=ok, error=bad)

    def _sign_out(self):
        self.app.config["ra_user"] = ""
        self.app.config["ra_key"] = ""
        self.user = self.key = ""
        self.app.ra.reconfigure()
        for g in self.app.library.all:
            g.ra_game_id = 0
            g.ra_title = ""
        self.app.library.version += 1
        self.status = ""
        self._build()


class ArtSetup(Menu):
    """Big artwork from SteamGridDB, with a free key of the player's own."""

    def __init__(self, app):
        self.note, self.busy = "", False
        super().__init__(app, "SteamGridDB artwork",
                         "Large backgrounds, logos and tiles for your games, made by the people on steamgriddb.com. "
                         "It's free: sign in with Steam once.", on_back=app.pop)
        self._build()

    def _build(self):
        on = bool(self.app.config["sgdb_key"])
        refused = on and self.app.artwork and self.app.artwork.grid and self.app.artwork.grid.refused
        now = "Your key doesn't work any more. Sign in again" if refused else "On" if on else "Off"
        items = [("Sign in with Steam", self.note or f"{now}. RetroHome picks up your key by itself", self._sign_in),
                 ("Type the key", "steamgriddb.com, Preferences, API",
                  lambda: self.app.push(Keyboard(self.app, "SteamGridDB key", "", self._check)))]
        if on:
            items.append(("Turn off", "Use screenshots and boxes again", self._off))
        self.set_items([*items, ("Back", "", self.app.pop)])

    def _say(self, note, busy=False):
        self.note, self.busy = note, busy
        self._build()

    def _sign_in(self):
        def closed(results):
            found = next((r for r in reversed(results or []) if r.get("status") == "grid_key"), None)
            if found:
                self._check(found["key"])
            else:
                self._say("No key found. Sign in on the page and create a key there, or type it below")
        open_page(self.app, KEY_URL, "Sign in to SteamGridDB", ["--grab-grid-key"], closed,
                  note="Sign in with Steam on the page. RetroHome picks up your key.")

    def _check(self, key):
        key = key.replace(" ", "")
        if self.busy or not key:
            return
        self._say("Checking…", busy=True)

        def ok(_):
            self.app.set_art_key(key)
            self.app.toast("SteamGridDB artwork is on")
            self._say("")

        def failed(e):
            self._say("SteamGridDB doesn't know that key" if isinstance(e, BadKey) else f"Couldn't check the key: {e}")
        self.app.tasks.submit(SteamGridDB(key, Path()).check, callback=ok, error=failed)

    def _off(self):
        self.app.set_art_key("")
        self._say("")
