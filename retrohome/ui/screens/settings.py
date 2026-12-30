"""Settings: categories on the left, what's in them on the right."""
import os
from functools import partial
from pathlib import Path
from typing import NamedTuple

import pygame

from ... import __version__
from ...accounts import online_server
from ...controls import set_nintendo_letters
from ...emulators import STANDALONE, LaunchError
from ...padstyle import CHOICES
from ...paths import FROZEN, config_dir
from ...popup import SOUNDS, own_sound
from ...steamgrid import KINDS
from .. import gfx
from ..screen import Screen
from ..widgets import focus, list_window, move, row_box, switch, zone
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
from .common import header
from .emulators import ComboSettings, EmulatorList
from .menu import Menu
from .setup import ArtSetup, FolderBrowser, RASetup, Welcome
from .update import check_for_updates
from .users import ManageUser, OnlineSignIn, UserSelect

LEFT_W = 290            # the list of categories
ROW_H = 62


class Row(NamedTuple):
    label: str
    detail: str
    action: object
    value: object = None        # True / False draws a switch, text is shown at the right


class Settings(Screen):
    quick_menu = True

    def __init__(self, app, category=0):
        super().__init__(app)
        self.categories = [("Account", self._account_rows), ("Games", self._game_rows),
                           ("Screen and sound", self._screen_rows), ("Emulators and browser", self._emulator_rows),
                           ("System", self._system_rows)]
        self.cat = category
        self.inside = False     # the right-hand side has the focus
        self.sel = self.scroll = 0
        self._build()

    def on_resume(self):
        self._build()

    def _build(self):
        self.rows = self.categories[self.cat][1]()

    # ------------------------------------------------------------ what's in each category
    def _account_rows(self):
        app, cfg = self.app, self.app.config
        remote = cfg["remote"] or {}
        online = "Not signed in. Keeps your level, favourites and play time safe and in sync"
        if remote.get("token"):
            online = f"Signed in as {remote.get('email') or remote.get('username')}" + (
                f" ({app.online_status})" if app.online_status else "")
        rows = [Row("Switch user", f"You're {cfg['name']}",
                    partial(self._open, lambda a: UserSelect(a, switching=True))),
                Row("This user", "Rename, PIN, sign out or delete", self._this_user),
                Row("RetroAchievements account",
                    f"Signed in as {cfg['ra_user']}" if cfg.ra_enabled else "Not signed in",
                    partial(self._open, RASetup))]
        if online_server():
            rows.append(Row("RetroHome account", online, self._online))
        return [*rows, Row("Refresh achievements", "Download your profile and progress again", self._refresh_ra),
                Row("Achievement pop-ups", "RetroHome's own, over the game",
                    partial(self._toggle, "achievement_popups"), cfg["achievement_popups"]),
                Row("Pop-up sound", "Rare achievements get a bigger version of it. For your own, put achievement.ogg, "
                    f".wav or .mp3 in {config_dir()}", self._next_sound, SOUNDS.get(cfg["popup_sound"], "Pulse")),
                Row("Try the pop-up", "A made-up achievement, to see and hear it", self._try_popup),
                Row("Friend notifications", "When someone you follow starts playing",
                    partial(self._toggle, "friend_alerts"), cfg["friend_alerts"])]

    def _game_rows(self):
        cfg, lib = self.app.config, self.app.library
        return [Row("ROM folder", cfg["rom_dir"] or "Not set",
                    partial(self._open, lambda a: Welcome(a, from_settings=True))),
                Row("Rescan games", f"{len(lib.all)} games on {len(lib.by_system)} consoles", self._rescan),
                Row("Show games without achievements",
                    "Everything in your ROM folder, not only games with a RetroAchievements set" if self.app.ra.enabled
                    else "Applies once you sign in to RetroAchievements",
                    partial(self._toggle, "show_all_games"), cfg["show_all_games"]),
                Row("SteamGridDB artwork", "Large backgrounds, logos and tiles, free with a Steam account",
                    partial(self._open, ArtSetup), "On" if cfg["sgdb_key"] else "Off"),
                Row("Find missing pictures", "Look online again for artwork", self._retry_art)]

    def _screen_rows(self):
        cfg = self.app.config
        w, h = self.app.window_size()
        return [Row("Fullscreen", "F11 on a keyboard", self._fullscreen, bool(cfg["fullscreen"])),
                Row("Window size", "Bigger or smaller, when not in fullscreen", self._bigger,
                    "Fullscreen" if cfg["fullscreen"] else f"{w} × {h}"),
                Row("Highlight colour", "The outline, bars and switches", self._next_accent,
                    gfx.ACCENTS.get(cfg["accent"], gfx.ACCENTS["white"])[0]),
                Row("Button names", "What the prompts call your controller's buttons", self._next_names,
                    CHOICES.get(cfg["button_names"], "Automatic")),
                Row("Game backgrounds", "Artwork or screenshots behind the game you're on",
                    partial(self._toggle, "screenshot_backgrounds"), cfg["screenshot_backgrounds"]),
                Row("Menu sounds", "Quiet blips as you move around", self._toggle_sounds, cfg["menu_sounds"]),
                Row("Animations", "Gliding, fading and the start-up screen", partial(self._toggle, "animations"),
                    cfg["animations"])]

    def _emulator_rows(self):
        chosen = self.app.emus.overrides.get("emulators_dir") if self.app.emus else ""
        return [Row("Emulators", "Install, update and set up their buttons", partial(self._open, EmulatorList)),
                Row("In-game button combos", "Menu, save, load, fast-forward and quit",
                    partial(self._open, ComboSettings)),
                Row("Nintendo's A and B", "Which button is A in Nintendo games: the one on the right, like on their "
                    "controllers, or the one that says A", self._nintendo,
                    "As printed" if self.app.config["nintendo_letters"] else "Like Nintendo"),
                Row("Check emulators", "See which consoles are ready to play", self._emus),
                Row("Emulators folder", chosen or "Automatic: finds the ones EmuDeck installed", self._emus_dir),
                Row("Browser for the RA Library", self._browser_detail(), self._browser),
                Row("Browser graphics", self._browser_mode_detail(), self._next_browser_mode)]

    def _system_rows(self):
        cfg = self.app.config
        return [Row("Check for updates", f"You have RetroHome {__version__}", self._check_updates),
                Row("Look for updates by itself", "At start-up, and every few hours",
                    partial(self._toggle, "auto_update_check"), cfg["auto_update_check"]),
                Row("Ask who's playing", "At start-up, even with one user", partial(self._toggle, "ask_user_on_start"),
                    cfg["ask_user_on_start"]),
                Row("Quit RetroHome", "", self._quit)]

    # ------------------------------------------------------------ input
    def _show(self, i):
        self.cat, self.sel, self.scroll = i % len(self.categories), 0, 0
        self._build()

    def on_action(self, a):
        if a == "b" and not self.inside:
            self.app.pop()
        elif a in ("lb", "rb"):
            self._show(self.cat + (1 if a == "rb" else -1))
        elif not self.inside:
            if a in ("up", "down"):
                self._show(self.cat + (1 if a == "down" else -1))
            elif a in ("right", "a"):
                self.inside = True
        elif a in ("b", "left"):
            self.inside = False
        elif a in ("up", "down"):
            self.sel = move(self.sel, a, len(self.rows))
        elif a == "a":
            self.rows[self.sel].action()
        elif a == "x" and self.rows[self.sel].label == "Window size":
            self.app.step_window_size(-1)
            self._build()

    def hints(self):
        if not self.inside:
            return [("a", "Open"), ("b", "Back")]
        row = self.rows[min(self.sel, len(self.rows) - 1)]
        if row.label == "Window size":
            return [("a", "Bigger"), ("x", "Smaller"), ("b", "Back")]
        verb = "Switch" if isinstance(row.value, bool) else "Change" if row.value else "Select"
        return [("a", verb), ("b", "Back")]

    # ------------------------------------------------------------ drawing
    def draw(self, s):
        header(self.app, s, "Settings")
        y0 = 112
        for i, (name, _) in enumerate(self.categories):
            r = pygame.Rect(48, y0 + i * 58, LEFT_W, 50)
            here = i == self.cat
            if here and not self.inside:
                gfx.card(s, r, True)
                focus(r, 12)
            gfx.blit_text(s, name, (r.x + 18, r.centery), 19, gfx.TEXT if here else gfx.TEXT_DIM, True,
                          anchor="midleft")

            def tapped(i=i):
                self.inside = False
                self._show(i)
            zone(r, tapped)
        x = 48 + LEFT_W + 44
        w = min(gfx.W - 60 - x, 1000)
        for i in list_window(self, len(self.rows), (gfx.H - 60 - y0) // ROW_H):
            row = self.rows[i]
            r = pygame.Rect(x, y0 + (i - self.scroll) * ROW_H, w, ROW_H - 8)
            row_box(s, r, self.inside and i == self.sel)
            value_w = 0
            if isinstance(row.value, bool):
                switch(s, r.right - 20, r.centery, row.value)
                value_w = 72
            elif row.value:
                value_w = 20 + gfx.blit_text(s, row.value, (r.right - 20, r.centery), 17, gfx.TEXT, True,
                                             anchor="midright").w
            gfx.blit_text(s, row.label, (r.x + 20, r.centery), 19, gfx.TEXT, True, max_w=r.w - 60 - value_w,
                          anchor="midleft")

            def pressed(i=i):
                self.inside, self.sel = True, i
                self.app.act("a")
            zone(r, pressed)

        if self.inside:         # only the row you're on explains itself
            gfx.blit_text(s, self.rows[self.sel].detail, (x, gfx.H - 26), 16, gfx.TEXT_DIM, anchor="midleft",
                          max_w=self.app.hints_left(self.hints()) - x - 30)

    # ------------------------------------------------------------ what the rows do
    def _open(self, screen):
        self.app.push(screen(self.app))

    def _toggle(self, key):
        """Switch an on/off setting."""
        self.app.config[key] = not self.app.config[key]
        self._build()

    def _toggle_sounds(self):
        self._toggle("menu_sounds")
        if self.app.config["menu_sounds"]:
            self.app.sounds.open()
            self.app.sounds.play("ok")
        else:
            self.app.sounds.close()

    def _next_accent(self):
        keys, cur = list(gfx.ACCENTS), self.app.config["accent"]
        self.app.config["accent"] = keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else "white"
        self._build()

    def _next_names(self):
        keys = list(CHOICES)
        cur = self.app.config["button_names"]
        new = keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else ""
        self.app.config["button_names"] = self.app.input.chosen = new
        self._build()

    def _this_user(self):
        if self.app.config.active_id:
            self.app.push(ManageUser(self.app, self.app.config.active_id))

    def _online(self):
        if (self.app.config["remote"] or {}).get("token"):
            self.app.sync_online()
            self.app.toast("Syncing your RetroHome account…")
        else:
            self.app.push(OnlineSignIn(self.app, attach=self.app.config.active_id))

    def _refresh_ra(self):
        ra = self.app.ra
        if not ra.enabled:
            self._open(RASetup)
            return
        ra.refresh(force=True)
        for gid in list(ra.progress):
            ra.game_progress(gid, force=True)
        self.app.toast("Refreshing achievements…")

    def _bigger(self):
        self.app.step_window_size(1)
        self._build()

    def _check_updates(self):
        self.app.toast("Checking for updates…")
        check_for_updates(self.app, manual=True)

    def _rescan(self):
        self.app.toast("Looking for new games…")
        self.app.rescan()

    def _browser_detail(self):
        if FROZEN:
            return ("Built in. Open it to test it" if browser_available() else "Not included in this build")
        return ("Installed. Select to reinstall or update it" if browser_available()
                else "Not installed. Select to install it (about 150-200 MB)")

    def _browser_mode_detail(self):
        m = saved_mode(self.app)
        where = "Gaming Mode" if session_kind() == "gaming" else "this desktop"
        return (f"{MODE_NAMES.get(m, m)} on {where}" if m else
                "Automatic: tries other setups if the browser crashes, and remembers what works")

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

    def _retry_art(self):
        art = self.app.artwork
        if not art:
            return
        missing = [g for g in self.app.library.all
                   if art.state.get(g.id, "unknown") is None or art.shots.get(g.id) == []
                   or any(at in art.big and art.big[at] is None for at in ((g.id, k) for k in KINDS))]
        for g in missing:
            art.refresh(g)
        self.app.toast(f"Looking for pictures for {len(missing)} game{'s' if len(missing) != 1 else ''}"
                       if missing else "Every game you've looked at has its pictures")

    def _next_sound(self):
        keys, cur = [k for k in SOUNDS if k != "own" or own_sound()], self.app.config["popup_sound"]
        self.app.config["popup_sound"] = keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else keys[0]
        self._build()

    def _try_popup(self):
        from ...unlocks import PopUp
        try:
            popup = PopUp()
        except OSError as e:
            self.app.toast(f"It didn't start: {e}")
            return
        popup.show({"title": "Quick Thinking", "percent": 4.2, "sound": self.app.config["popup_sound"],
                    "description": "Try the pop-up before earning a real one"})
        popup.close()

    def _nintendo(self):
        self._toggle("nintendo_letters")
        try:
            set_nintendo_letters(self.app.emus, self.app.config["nintendo_letters"])
        except OSError as e:
            self.app.dialog("Couldn't change RetroArch's settings", str(e))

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
               ". If one you have isn't found, choose its folder in Settings > Emulators folder.")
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
