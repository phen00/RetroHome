"""Settings menu."""
import os
from functools import partial
from pathlib import Path

from ... import __version__
from ...accounts import online_server
from ...emulators import STANDALONE, LaunchError
from ...paths import FROZEN
from .browser_host import (
    MODE_NAMES,
    InstallBrowser,
    browser_available,
    browser_modes,
    open_page,
    save_mode,
    saved_mode,
    session_kind,
)
from .menu import Menu
from .profile import Profile
from .setup import FolderBrowser, RASetup, Welcome
from .update import check_for_updates
from .users import ManageUser, OnlineSignIn, UserSelect


class Settings(Menu):
    def __init__(self, app):
        super().__init__(app, "Settings", "", on_back=lambda: app.pop())
        self._build()

    def on_resume(self):
        self._build()

    def _build(self):
        app = self.app
        cfg = app.config
        lib = app.library
        ra_detail = f"Signed in as {cfg['ra_user']}" if cfg.ra_enabled else "Not signed in"
        n_games = len(lib.all)
        remote = cfg["remote"] or {}
        online = (f"Signed in as {remote.get('email') or remote.get('username')}" +
                  (f" · {app.online_status}" if app.online_status else "")
                  if remote.get("token") else "Not signed in - A to create an account with your email")
        ww, wh = app.window_size()
        items = [
            ("Switch user", f"Signed in here as {cfg['name']}", self._switch),
            ("Account", "Rename, PIN, sign out, delete", self._account),
            *([("RetroHome account", online, self._online)] if online_server() else []),
            ("RetroAchievements account", ra_detail, self._ra),
            ("Profile & trophies", "Your level, play time, Platinum and Mythic awards", self._profile),
            ("ROM folder", cfg["rom_dir"] or "Not set", self._rom_dir),
            ("Rescan library", f"{n_games} games in {len(lib.by_system)} systems", self._rescan),
            ("Refresh achievements", "Re-download your profile and progress", self._refresh_ra),
            ("Retry missing pictures", "Look online again for box art and screenshots", self._retry_art),
            ("Window size", ("Fullscreen" if cfg["fullscreen"] else f"{ww} × {wh}") +
             "  ·  A: bigger, X: smaller  (or Ctrl + / Ctrl -, or drag the window edge)", self._bigger),
            ("Fullscreen", "On" if cfg["fullscreen"] else "Off  (F11 also toggles)", self._fullscreen),
            ("Show games without achievements",
             ("On - every game in your roms folder" if cfg["show_all_games"] else
              "Off - only games with a RetroAchievements set") +
             ("" if app.ra.enabled else " (applies once you sign in to RetroAchievements)"),
             partial(self._toggle, "show_all_games")),
            ("Friend notifications",
             "On - tells you when someone you follow starts playing" if cfg["friend_alerts"] else "Off",
             partial(self._toggle, "friend_alerts")),
            ("Screenshot backgrounds", "On" if cfg["screenshot_backgrounds"] else "Off",
             partial(self._toggle, "screenshot_backgrounds")),
            ("Ask who's playing at start-up", "On" if cfg["ask_user_on_start"] else "Off",
             partial(self._toggle, "ask_user_on_start")),
            ("Browser for the RA Library", self._browser_detail(), self._browser),
            ("Browser graphics", self._browser_mode_detail(), self._next_browser_mode),
            ("Emulator setup", "Check which consoles are ready to play", self._emus),
            ("Emulators folder", (app.emus.overrides.get("emulators_dir") if app.emus else "") or
             "Automatic (finds EmuDeck's emulators)", self._emus_dir),
            ("Check for updates", f"You have RetroHome {__version__}", self._check_updates),
            ("Automatic update checks", "On - checks GitHub at start-up" if cfg["auto_update_check"] else "Off",
             partial(self._toggle, "auto_update_check")),
            ("Quit RetroHome", "", self._quit),
        ]
        self.set_items(items)

    def on_action(self, a):
        if a == "x" and self.items and self.items[self.sel][0] == "Window size":
            self.app.step_window_size(-1)
            self._build()
            return
        super().on_action(a)

    def hints(self):
        h = super().hints()
        if self.items and self.items[self.sel][0] == "Window size":
            h = [("a", "Bigger"), ("x", "Smaller"), ("b", "Back")]
        return h

    def _browser_detail(self):
        if FROZEN:
            return ("Built in - A to test it" if browser_available() else "Not included in this build")
        return ("Installed - A to reinstall/update" if browser_available()
                else "Not installed - A to install (about 150-200 MB)")

    def _browser_mode_detail(self):
        m = saved_mode(self.app)
        where = "Gaming Mode" if session_kind() == "gaming" else "this desktop"
        return (f"{MODE_NAMES.get(m, m)} on {where} - A to change" if m else
                "Automatic - if the browser crashes, RetroHome tries other setups and remembers the one that works")

    def _next_browser_mode(self):
        modes = ["", *browser_modes()]
        cur = saved_mode(self.app)
        save_mode(self.app, modes[(modes.index(cur) + 1) % len(modes)] if cur in modes else "")
        self._build()

    def _browser(self):
        if FROZEN:
            if browser_available():
                open_page(self.app, "https://retroachievements.org", "Browser test")
            else:
                self.app.toast("This release was built without the browser")
            return
        self.app.push(InstallBrowser(self.app, lambda: None))

    def _switch(self):
        self.app.push(UserSelect(self.app, switching=True))

    def _account(self):
        if self.app.config.active_id:
            self.app.push(ManageUser(self.app, self.app.config.active_id))

    def _online(self):
        remote = self.app.config["remote"] or {}
        if remote.get("token"):
            self.app.sync_online()
            self.app.toast("Syncing with RetroHome Online…")
            return
        self.app.push(OnlineSignIn(self.app, attach=self.app.config.active_id))

    def _profile(self):
        self.app.push(Profile(self.app))

    def _bigger(self):
        self.app.step_window_size(1)
        self._build()

    def _toggle(self, key):
        """Switch an on/off setting."""
        self.app.config[key] = not self.app.config[key]
        self._build()

    def _check_updates(self):
        self.app.toast("Checking for updates…")
        check_for_updates(self.app, manual=True)

    def _rom_dir(self):
        self.app.push(Welcome(self.app, from_settings=True))

    def _rescan(self):
        self.app.pop()
        self.app.toast("Rescanning…")
        self.app.rescan()

    def _ra(self):
        self.app.push(RASetup(self.app))

    def _refresh_ra(self):
        if not self.app.ra.enabled:
            self._ra()
            return
        self.app.ra.refresh(force=True)
        for g in self.app.library.all:
            if g.ra_game_id and g.ra_game_id in self.app.ra.progress:
                self.app.ra.game_progress(g.ra_game_id, force=True)
        self.app.toast("Refreshing achievements…")

    def _retry_art(self):
        art = self.app.artwork
        if not art:
            return
        missing = [g for g in self.app.library.all
                   if art.state.get(g.id, "unknown") is None or art.shots.get(g.id) == []]
        for g in missing:
            art.refresh(g)
        self.app.toast(f"Looking for pictures for {len(missing)} game{'s' if len(missing) != 1 else ''}"
                       if missing else "Every game you've looked at has its pictures")

    def _emus(self):
        emus = self.app.emus
        if emus is None:
            return
        emus.reload()
        found, ready = [], []
        for emu_id, spec in STANDALONE.items():
            cmd = emus.find_standalone(emu_id)
            if cmd:
                found.append(spec["name"])
                where = cmd[1] if cmd[0] in ("bash", "flatpak") and len(cmd) > 1 else cmd[0]
                ready.append((f"✓ {spec['name']}", str(where), None))
        systems = {g.system.folder: g for g in self.app.library.all}
        missing = []
        for _, g in sorted(systems.items()):
            try:
                emus.resolve(g)
            except LaunchError as e:
                missing.append((f"✗ {g.system.name}", str(e), None))
        items = missing + ready + [("Searched", line, None) for line in emus.diagnostics()]
        sub = (f"Found {len(found)} emulators" + (f" · {len(missing)} of your consoles can't launch yet" if missing
                                                 else (" · all your consoles are ready" if systems else "")) +
               ". If EmuDeck's emulators aren't found, choose their folder in Settings > Emulators folder.")
        self.app.push(Menu(self.app, "Emulator setup", sub, items, on_back=self.app.pop))

    def _emus_dir(self):
        emus = self.app.emus
        if emus is None:
            return

        def picked(path):
            emus.set_emulators_dir(path)
            self._build()
            self._emus()

        def choose():
            home = Path(os.environ.get("USERPROFILE") or Path.home())
            start = next((p for p in (home / "emudeck" / "EmulationStation-DE" / "Emulators", home / "emudeck",
                                      Path.home() / "Applications", home) if p.is_dir()), home)
            self.app.push(FolderBrowser(self.app, picked, start=start, title="Select your emulators folder",
                                        check=None))

        def automatic():
            emus.set_emulators_dir("")
            self._build()
            self._emus()
        if emus.overrides.get("emulators_dir"):
            self.app.dialog("Emulators folder", f"Currently: {emus.overrides['emulators_dir']}",
                            [("Choose another", choose), ("Use automatic", automatic), ("Cancel", None)])
        else:
            choose()

    def _fullscreen(self):
        self.app.toggle_fullscreen()
        self._build()

    def _quit(self):
        self.app.dialog("Quit RetroHome?", "", [("Quit", self.app.quit), ("Cancel", None)])
