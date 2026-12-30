"""The app itself: window, screen stack, users, playing games, and the main loop."""
import contextlib
import math
import os
import sys
import threading
import time
import traceback
from pathlib import Path

from ..paths import IS_WINDOWS, cache_dir, in_gaming_mode, resource, set_own_env

# Before pygame loads, and only for RetroHome itself (emulators don't get these)
set_own_env("SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS", "0")
set_own_env("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# Read controllers even while another window (the built-in browser) has focus. Screens only act on
# that background input when they opt in (BrowserOpen does, to close the browser with Start).
set_own_env("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")

import pygame  # noqa: E402

from .. import (  # noqa: E402
    APP_NAME,
    __version__,
    ingame,
    updater,
)
from ..accounts import AccountError, OnlineClient, merge_library, online_server  # noqa: E402
from ..artwork import Artwork  # noqa: E402
from ..config import Config  # noqa: E402
from ..controls import Controls  # noqa: E402
from ..emulators import Emulators, LaunchError, emulator_log, last_log_line  # noqa: E402
from ..emusetup import EmulatorSetup  # noqa: E402
from ..friends import Friends  # noqa: E402
from ..library import Library, RAState  # noqa: E402
from ..newsets import NewSets  # noqa: E402
from ..padstyle import combo_label  # noqa: E402
from ..steamgrid import SteamGridDB  # noqa: E402
from ..tasks import Tasks  # noqa: E402
from ..unlocks import Unlocks  # noqa: E402
from . import gfx, widgets  # noqa: E402
from .input import Input  # noqa: E402
from .screen import Dialog, Screen  # noqa: E402
from .screens.celebrate import Celebrate  # noqa: E402
from .screens.common import blurred_art  # noqa: E402
from .screens.discs import DiscPicker  # noqa: E402
from .screens.emulators import Installs, offer_install  # noqa: E402
from .screens.home import Home  # noqa: E402
from .screens.overlay import Overlay  # noqa: E402
from .screens.quick_menu import QuickMenu  # noqa: E402
from .screens.report import Report, snapshot  # noqa: E402
from .screens.setup import Welcome  # noqa: E402
from .screens.splash import Splash  # noqa: E402
from .screens.update import UpdatePrompt, check_for_updates  # noqa: E402
from .screens.users import OnlineSignIn, UserSelect  # noqa: E402
from .sound import Sounds  # noqa: E402

# Frames per second. Nothing on a menu needs 60 while nobody touches it, and it saves battery.
# While a game runs it's only the controller that is looked at (for combos); the picture stands still.
FPS, FPS_IDLE, FPS_BACKGROUND, FPS_PLAYING = 60, 30, 10, 25
IDLE_AFTER = 8.0            # seconds without a button press
FADE = 0.16                 # seconds one screen takes to give way to another
SYNCED = ("favourites", "history", "fav_events")        # what a RetroHome account keeps in sync


def window_handle() -> int:
    """The system's number for RetroHome's window, 0 without one. Not from pygame.display.get_wm_info(): on
    Linux that reads memory nobody filled in, and crashes when it happens to be zero (pygame-ce 2.5)."""
    from pygame._sdl2.video import Window
    try:
        return Window.from_display_module().handle or 0
    except (pygame.error, AttributeError):
        return 0


class Playing(Screen):
    """Shown behind the emulator while a game runs."""

    def __init__(self, app, game, proc, label, tag=""):
        super().__init__(app)
        self.game, self.proc, self.label = game, proc, label
        self.started = time.monotonic()     # stands still while the Deck sleeps, so sleep isn't play time
        self.emulator = ingame.Session(proc, label, app.emus, tag)
        self.combos = ingame.Combos(ingame.clean_combos(app.config["combos"]))
        self.unlocks = None                 # watches for achievements, when they have pop-ups
        self.next_look = 0.0
        self.paused_at = None               # when the in-game menu opened: that isn't play time either

    @property
    def seconds(self):
        return (self.paused_at or time.monotonic()) - self.started

    def check(self):
        """Has the emulator closed?"""
        app = self.app
        if self.proc.poll() is not None:
            app.game_finished(self.game, self.seconds, self.proc.returncode)
        elif app._hidden and app.t >= self.next_look:
            # With no window left at all, Game Mode would show the Steam library
            self.next_look = app.t + 0.25
            if self.emulator.window_gone():
                app.come_forward()

    def watch_unlocks(self):
        try:
            self.unlocks = Unlocks(self.app, self.game, self.emulator.emu)
        except OSError:
            traceback.print_exc()           # no pop-ups then; the game is what matters

    def on_combo(self, action):
        app = self.app
        print("Combo:", action, flush=True)
        if self.emulator.quitting:
            return
        if isinstance(app.top, Overlay):
            if action == "menu":
                app.top.resume()
        elif app.top is not self:
            return                          # reading achievements from the in-game menu
        elif action in ("menu", "quit"):
            self.open_menu(quitting=action == "quit")
        else:
            self.emulator.do(action)

    def open_menu(self, quitting=False):
        app, shot = self.app, ingame.picture()
        self.emulator.freeze()
        self.paused_at = time.monotonic()
        app.input.enabled = True
        app.input.reset()
        app.push(Overlay(app, self, shot, quitting))
        app.come_forward()

    def close_menu(self, then=""):
        """Back to the game, and then e.g. "save"."""
        app = self.app
        while app.top is not self:
            app.pop()
        app.input.enabled = False
        self.combos.reset()
        self.started += time.monotonic() - self.paused_at
        self.paused_at = None
        if then == "quit":              # stay in front while it closes, so there's always something to see
            app.show_until = app.t + 3
            self.emulator.do("quit")
            return
        app.step_back()
        self.emulator.thaw()
        self.emulator.refocus()
        if then:
            self.emulator.do(then, delay=0.6)       # by then its window has the focus again

    def draw(self, s):
        blurred_art(self.app, s, self.game)
        gfx.dim(s, (0, 0, 0, 150))
        cx, cy = gfx.W // 2, gfx.H // 2
        mins = int(self.seconds) // 60
        closing = self.emulator.quitting
        gfx.blit_text(s, "Closing" if closing else "Now playing", (cx, cy - 70), 22, gfx.TEXT_DIM, anchor="center")
        gfx.blit_text(s, self.game.display_title, (cx, cy - 20), 44, gfx.TEXT, max_w=1100, anchor="center")
        gfx.blit_text(s, f"{self.game.system.name}  ·  {self.label}  ·  {mins} min", (cx, cy + 30), 20, gfx.TEXT_DIM,
                      anchor="center")
        if closing:
            return
        combo = combo_label(self.app.input.pad_family, self.combos.combos.get("menu", ()))
        gfx.blit_text(s, f"Press {combo} for the menu" if combo else "Close the emulator to return here",
                      (cx, cy + 90), 18, gfx.TEXT_FAINT, anchor="center")

    def hints(self):
        return []


class App:
    WINDOW_SIZES = ((1280, 800), (1440, 900), (1600, 1000), (1920, 1200), (2240, 1400), (2560, 1600))

    def __init__(self):
        pygame.display.init()       # not pygame.init(): that would also open the sound card
        ingame.survive_x_errors()
        pygame.font.init()
        self.config = Config()
        pygame.display.set_caption(APP_NAME)
        with contextlib.suppress(pygame.error, OSError):
            pygame.display.set_icon(pygame.image.load(str(resource("assets", "icon.png"))))
        self.tasks = Tasks()
        self.images = gfx.Images(self.tasks)
        self.display = self.canvas = None
        self._open_display(bool(self.config["fullscreen"]))
        pygame.mouse.set_visible(False)
        self.clock = pygame.time.Clock()
        self.input = Input()
        self.input.chosen = self.config["button_names"]
        self.touch = widgets.Touch()
        self.sounds = Sounds(self.config["menu_sounds"])
        self.battery = None             # pygame's PowerState, on machines with a battery
        self._next_battery = 0.0

        self.room = gfx.DEFAULT_ROOM    # colour the room is heading for (the game on screen sets it)
        self.store_games = {}           # RetroAchievements id -> Game, for games that aren't in the library
        self.room_art = None            # path of the picture behind every screen (see room_background)
        self._room_now = [float(c) for c in self.room]
        gfx.set_room(self.room, self._accent())
        self._leaving = None            # [picture of the previous screen, seconds left]: it fades out

        self.stack = []
        self.toasts = []                # [text, seconds left]
        self.t = 0.0                    # seconds since start (drives animations)
        self.last_input = 0.0           # self.t of the latest button press
        self.running = True

        self.library = Library(self.config, self.tasks)
        self.ra = RAState(self.config, self.tasks, self.library)
        self.ra.on_progress = self.sync_online
        self.friends = Friends(self.ra, self.tasks)
        self.new_sets = NewSets(self.ra, self.tasks)
        self.emus = None                # set by open_library(), like the next three
        self.setup = None               # EmulatorSetup: installs and updates emulators
        self.installs = Installs(self)  # what is being downloaded now
        self.controls = None            # Controls: writes RetroHome's button layout into them
        self.artwork = None

        self.playing = None             # the Playing screen while a game runs
        self.session = None             # report.snapshot() from when it started
        self._next_quiet_frame = 0.0    # while playing, the picture is redrawn once a second
        self.show_until = 0.0           # Game Mode: draw the "Now playing" screen until then
        self._hidden = False            # the window is out of the emulator's way
        self._next_size_check = 0.0
        self._bad_frames = 0            # in a row that couldn't be drawn

        self.online = None              # OnlineClient of the signed-in RetroHome account, if any
        self.online_status = ""
        self._sync_lock = threading.Lock()

        self.pending_update = None      # release info when a newer version is on GitHub
        self.restart_exe = None         # Linux self-update: exec this after shutting down
        self._updates_on = False        # the start-up check has been done
        self._next_update_poll = 0.0

        if self.config.recovered:
            self.toast("Your settings file was damaged - went back to the last good copy", secs=8)

    # ------------------------------------------------------------ window
    def _open_display(self, fullscreen, size=None):
        """Open the window at its real pixel size; the UI is rendered natively into it."""
        if fullscreen:
            self.display = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            w, h = size or self.config["window_size"]
            mw, mh = self.max_window_size()
            sc = min(1.0, mw / w, mh / h)
            self.display = pygame.display.set_mode((max(640, int(w * sc)), max(400, int(h * sc))), pygame.RESIZABLE)
        self._layout()

    def _layout(self):
        """Fit the logical canvas to the window at native resolution.

        The layout is 800 logical px tall (1280 wide on a 16:10 Deck). Wider screens get a wider
        logical canvas (16:9 -> 1422, 21:9 -> 1867) and narrower ones a taller one, so the UI
        fills the screen instead of being letterboxed. Extreme shapes are clamped and centred.
        """
        self.display = pygame.display.get_surface() or self.display
        rw, rh = self.display.get_size()
        aspect = max(1.25, min(2.4, rw / max(1, rh)))
        lw, lh = (round(800 * aspect), 800) if aspect >= 1.6 else (1280, round(1280 / aspect))
        k = max(0.25, min(rw / lw, rh / lh))
        cw, ch = min(rw, round(lw * k)), min(rh, round(lh * k))
        if gfx.set_view(k, lw, lh):
            self.images.clear_scaled()
        self.canvas = gfx.Layer(self.display.subsurface(((rw - cw) // 2, (rh - ch) // 2, cw, ch)), k)
        self._memory = self.display._pixels_address, self.display.get_size()
        self._leaving = None
        self._offset = ((rw - cw) // 2, (rh - ch) // 2)     # canvas position in the window

    def _check_canvas(self):
        """SDL gives the window new memory whenever it's resized, or hidden and shown, and frees the old.
        The canvas is a view of that memory: drawing on an old one crashes RetroHome sooner or later. In
        Game Mode this happens while a game runs, so look before every use.

        pygame either puts the new memory into the surface we have, or hands out a new surface and leaves
        ours with memory that's gone, even if the new one is at the same address: both have to be looked at."""
        d = pygame.display.get_surface()
        if d is not self.display or self._memory != (d._pixels_address, d.get_size()):
            self._layout()

    def _watch_size(self):
        """In Game Mode the window has the size it is given. SDL thinks a full-screen window that comes back
        fills the screen, and would draw a menu that's partly out of sight."""
        if self.t < self._next_size_check or self._hidden or not in_gaming_mode():
            return
        self._next_size_check = self.t + 0.5
        self._check_canvas()
        x, win = ingame.keys(), window_handle()
        real = x.size(win) if win and hasattr(x, "announce_size") else None
        if real and min(real) > 100 and real != self.window_size():
            print("Window is", real, "and not", self.window_size(), flush=True)
            x.announce_size(win, real)

    def window_size(self):
        return tuple(self.display.get_size())

    def max_window_size(self):
        try:
            dw, dh = pygame.display.get_desktop_sizes()[0]
        except (pygame.error, IndexError):
            return 3840, 2160
        return dw - 40, dh - 80

    def step_window_size(self, delta):
        """Next/previous preset size (Ctrl + / Ctrl -, or Settings > Window size)."""
        if self.config["fullscreen"]:
            self.config["fullscreen"] = False
        cur = self.window_size()
        mw, mh = self.max_window_size()
        sizes = []
        for w, h in self.WINDOW_SIZES:          # presets that fit this screen, without duplicates
            sc = min(1.0, mw / w, mh / h)
            fitted = (int(w * sc), int(h * sc))
            if fitted not in sizes:
                sizes.append(fitted)
        idx = min(range(len(sizes)), key=lambda i: abs(sizes[i][0] - cur[0]))
        self._open_display(False, sizes[max(0, min(len(sizes) - 1, idx + delta))])
        w, h = self.window_size()
        self.config["window_size"] = [w, h]
        self.toast(f"Window {w}×{h}")

    def toggle_fullscreen(self):
        self.config["fullscreen"] = not self.config["fullscreen"]
        self._open_display(self.config["fullscreen"])

    def minimize_window(self) -> bool:
        """Minimise while another window (the browser) is in use - a fullscreen RetroHome would
        otherwise stay on top of it in desktop mode."""
        if in_gaming_mode():
            return False
        try:
            return bool(pygame.display.iconify())
        except pygame.error:
            return False

    def restore_window(self):
        try:
            from pygame._sdl2.video import Window
            win = Window.from_display_module()
            win.restore()
            win.focus()
        except Exception:       # whatever went wrong, end up with a window
            self._open_display(bool(self.config["fullscreen"]))

    def come_forward(self):
        """Put RetroHome's window in front of the emulator.

        In Gaming Mode the window that appeared last is the one on screen, so it goes away and comes
        back. Windows only lets a program take the front if a key was pressed in it: Alt does no harm."""
        try:
            from pygame._sdl2.video import Window
            win = Window.from_display_module()
            if in_gaming_mode() and not self._hidden:
                win.hide()
            win.show()
            if IS_WINDOWS:
                import ctypes
                hwnd = ctypes.c_void_p(window_handle())
                user32 = ctypes.windll.user32
                user32.keybd_event(0x12, 0, 0, 0)
                user32.keybd_event(0x12, 0, 2, 0)
                user32.ShowWindow(hwnd, 9 if user32.IsIconic(hwnd) else 5)
                user32.SetForegroundWindow(hwnd)
            win.focus()
        except Exception:           # the menu still works with the controller, even from behind
            traceback.print_exc()
        self._hidden = False
        self.show_until, self._next_quiet_frame = self.t + 3, 0.0
        self._next_size_check = 0.0

    def step_back(self):
        """Get out of the way, so the emulator's window is the one on screen again."""
        try:
            from pygame._sdl2.video import Window
            Window.from_display_module().hide()
            self._hidden = True
        except Exception:
            traceback.print_exc()

    # ------------------------------------------------------------ screens
    @property
    def top(self):
        return self.stack[-1] if self.stack else None

    def _changing(self):
        """The screen is about to change: remember what's there now, to fade it out."""
        if self.config["animations"] and self.stack:
            self._check_canvas()
            self._leaving = [self.canvas.real.copy(), FADE]
        widgets.FOCUS.forget()
        self.input.reset()

    def push(self, screen):
        self._changing()
        self.stack.append(screen)

    def pop(self):
        self._changing()
        if self.stack:
            self.stack.pop().closed = True
        if self.stack:
            self.stack[-1].on_resume()

    def show(self, screen):
        """Close everything and show just this screen."""
        self._changing()
        for scr in self.stack:
            scr.closed = True
        self.stack = [screen]

    def act(self, a):
        """A button press (or a tap on its prompt): the top screen decides, Start may open the quick menu."""
        top = self.top
        if not top:
            return
        self.last_input = self.t
        if not self.playing:
            self.sounds.for_action(a)
        if a in ("start", "guide") and top.quick_menu and not self.playing:
            self.push(QuickMenu(self))
        else:
            top.on_action(a)

    def home(self):
        """Close everything above the home screen."""
        while len(self.stack) > 1:
            self.pop()

    def toast(self, msg, secs=3.5):
        others = [t for t in self.toasts if t[0] != msg]        # no duplicates, at most three
        self.toasts = [*others, [msg, secs]][-3:]

    def dialog(self, title, body="", options=(("OK", None),), on_cancel=None):
        self.push(Dialog(self, title, body, options, on_cancel))

    def quit(self):
        self.running = False

    # ------------------------------------------------------------ library
    def open_library(self):
        """(Re)build services for the configured ROM folder and go home."""
        rom_dir = Path(self.config["rom_dir"])
        self.emus = Emulators(self.config.emulation_dir)
        self.setup = EmulatorSetup(self.emus, self.config.emulation_dir, rom_dir)
        self.controls = Controls(self.emus, self.setup.bios_dir)
        self.artwork = Artwork(self.config.emulation_dir, rom_dir, self.tasks, ra_boxart=self.ra.boxart_for,
                               ra_images=self.ra.images_for, grid=self._grid())
        self.ra.reconfigure()
        self.show(Home(self))

        def scanned():
            self.match_library()
            self.ra.refresh(force=True)
        self.library.scan(on_done=scanned)
        if not self._updates_on:
            self._updates_on = True
            if updater.should_auto_check(self.config):
                check_for_updates(self)

    def rescan(self):
        self.library.scan(on_done=self.match_library)

    def match_library(self):
        self.ra.match_library(on_match=self._matched)

    def _matched(self, game):
        """A game whose art wasn't found before may now have RetroAchievements box art."""
        art = self.artwork
        if art and game.id in art.state and art.state[game.id] is None:
            art.refresh(game)

    @property
    def only_ra(self):
        """Show only games that have a RetroAchievements set (when signed in)."""
        return self.ra.enabled and not self.config["show_all_games"]

    # ------------------------------------------------------------ users
    def activate_profile(self, pid):
        """Switch to a user and go to their home screen (or finish their setup)."""
        self.config.set_active(pid)
        self.ra.reconfigure()
        self.online, self.online_status = None, ""
        remote = self.config["remote"] or {}
        server = online_server()
        if remote.get("token") and server:
            try:
                self.online = OnlineClient(server, remote["token"])   # connects by itself in the background
                self.sync_online()
            except AccountError as e:
                self.online_status = str(e)
        if not self.has_rom_dir:
            self.show(Welcome(self))
            return
        self.open_library()
        if server and not remote.get("token") and not self.config["online_prompted"]:
            self.push(OnlineSignIn(self, prompt=True, attach=pid))     # asked once per user

    @property
    def has_rom_dir(self):
        return bool(self.config["rom_dir"]) and Path(self.config["rom_dir"]).is_dir()

    def sync_online(self):
        """Merge favourites and play history with the RetroHome account, and upload level and awards."""
        client = self.online
        if not client:
            return
        prof = self.config.profile
        stats = None
        if self.ra.prog:
            p = self.ra.prog
            stats = {"level": p.level, "xp": p.xp, "mythic": p.awards.get("mythic", 0),
                     "platinum": p.awards.get("platinum", 0), "ra_user": self.config["ra_user"]}

        def local():
            return {k: prof[k].copy() if prof.get(k) else type(self.config[k])() for k in SYNCED}
        before = local()

        def work():
            with self._sync_lock:       # one sync at a time
                merged = merge_library(before, client.get_library())
                client.put_library(merged)
                if stats:
                    client.push_stats(stats)
                return merged

        def done(merged):
            if self.online is not client:
                return
            prof.update(merge_library(local(), merged))   # never drop a change made while syncing
            self.config.save()
            self.library.version += 1
            self.online_status = "Synced"

        def fail(e):
            if self.online is not client:
                return
            self.online_status = str(e) if isinstance(e, AccountError) else f"Sync failed: {e}"
            if getattr(e, "signed_out", False):     # sessions last 90 days: say so instead of silently not syncing
                self.online = None
                prof["remote"] = {**(prof.get("remote") or {}), "token": ""}
                self.config.save()
                self.toast("Your RetroHome account signed out - sign in again in Settings to keep syncing", secs=8)
        self.tasks.submit(work, callback=done, error=fail)

    # ------------------------------------------------------------ playing
    def launch(self, game, disc_path=None):
        if self.playing:
            return
        if game.discs and disc_path is None:
            self.push(DiscPicker(self, game))
            return
        tag = f"{os.getpid()}-{time.time_ns()}"
        try:
            popups = bool(self.config["achievement_popups"] and self.ra.enabled and game.ra_game_id)
            extra = ingame.retroarch_extra(self.emus, self.setup.bios_dir, popups)
            proc, label, cmd = self.emus.launch(game, disc_path, extra, {ingame.GAME_TAG: tag})
        except LaunchError as e:
            if not offer_install(self, game, disc_path):
                self.dialog("Can't start game", str(e))
            return
        print("Launching:", " ".join(cmd), "| controllers:", self.input.names, flush=True)
        self.session = snapshot(self, game)
        self.playing = Playing(self, game, proc, label, tag)
        if popups:
            self.playing.watch_unlocks()
        self.input.enabled = False
        self.show_until, self._next_quiet_frame = self.t + 3, 0.0
        self.push(self.playing)
        self.sounds.close()             # leave the sound card to the emulator

    def game_finished(self, game, seconds, code):
        session, self.session = self.session, None
        emulator = self.playing.emulator
        emulator.thaw()
        if self.playing.unlocks:
            self.playing.unlocks.close()
        while self.playing in self.stack:       # with whatever of the in-game menu is still open
            self.pop()
        self.playing = None
        if self._hidden:
            self.come_forward()
        self.input.enabled = True
        self.input.reset()
        if self.config["menu_sounds"]:
            self.sounds.open()
        pygame.event.clear()
        self.config.record_play(game.id, seconds)
        self.library.version += 1
        crashed = seconds < 3 and code not in (0, None) and not emulator.quitting
        if crashed:
            said = last_log_line()
            self.dialog("The emulator closed straight away",
                        f"It exited with code {code}." + (f" It said: {said}" if said else "") +
                        f"  Check the emulator works on its own, or set its command in emulators.json "
                        f"(Settings shows where). Full output: {emulator_log()}")
        if self.ra.enabled:
            self.ra.refresh(force=True)
            if game.ra_game_id:
                self.ra.game_progress(game.ra_game_id, force=True)
                if session and not crashed:
                    self.push(Report(self, session, seconds))
        elif seconds >= 60:
            self.toast(f"Played {int(seconds // 60)} min")
        self.sync_online()

    # ------------------------------------------------------------ prompts and messages
    def hints_left(self, hints):
        return widgets.hints_left(self, hints)

    def draw_hints(self, s, hints):
        widgets.draw_hints(self, s, hints)

    def draw_toasts(self, s, dt):
        """Notifications: a pill at the bottom centre, newest lowest."""
        y = gfx.H - 128
        for t in reversed(self.toasts):
            t[1] -= dt
            alpha = max(0.0, min(1.0, t[1] / 0.4))
            words = gfx.text(t[0], 18, gfx.TEXT, max_w=min(820, gfx.W - 160))
            r = pygame.Rect(0, 0, words.get_width() + 92, 58)
            r.midtop = (gfx.W // 2, y)
            gfx.rrect(s, (*gfx.SHEET, int(250 * alpha)), r, 29)
            gfx.disc(s, (*gfx.accent, int(255 * alpha)), (r.x + 29, r.centery), 22)
            for k, bold in ((words, False), (gfx.text("R", 24, gfx.INK, True), True)):
                if alpha < 1:
                    k = k.copy()
                    k.set_alpha(int(255 * alpha))
                at = {"center": (r.x + 29, r.centery)} if bold else {"midleft": (r.x + 64, r.centery)}
                s.blit(k, k.get_rect(**at))
            y -= 66
        self.toasts = [t for t in self.toasts if t[1] > 0]

    # ------------------------------------------------------------ start and main loop
    def start(self, splash=False):
        """The first screen: setup, choosing a user, or straight home."""
        self._first_screen()
        if splash and self.config["animations"]:
            self.stack.append(Splash(self))

    def _first_screen(self):
        profiles = self.config.profiles
        if not self.has_rom_dir:
            self.push(Welcome(self))
            return
        if not profiles:
            self.push(UserSelect(self, first_run=True))
            return
        pid = self.config.active_id or next(iter(profiles))
        if len(profiles) == 1 and not profiles[pid].get("pin") and not self.config["ask_user_on_start"]:
            self.activate_profile(pid)
        else:
            self.push(UserSelect(self))

    def fps(self):
        """Full speed while someone is using RetroHome, less when they aren't."""
        if self.playing and self.top is self.playing:
            return FPS_PLAYING
        if not pygame.key.get_focused() and not self.playing:
            return FPS_BACKGROUND
        busy = self.input.cur_dir or self.t - self.last_input < IDLE_AFTER or (self.top and self.top.lively)
        return FPS if busy else FPS_IDLE

    def loop(self):
        while self.running:
            self.frame(min(0.1, self.clock.tick(self.fps()) / 1000.0))
        if self.playing:
            self.playing.emulator.thaw()        # never leave a game frozen behind
        self._guard(self.config.save)
        self.tasks.shutdown()
        pygame.quit()
        if self.restart_exe:
            updater.exec_restart(self.restart_exe, sys.argv[1:])

    def frame(self, dt):
        self.t += dt
        self.images.new_frame()
        self.tasks.pump()
        for e in pygame.event.get():
            self._guard(self.handle_event, e)
        self._guard(self._watch_size)
        self._watch_friends()
        self._watch_updates()
        self._show_news()
        if self.playing and self.playing.unlocks:
            self._guard(self.playing.unlocks.tick)
        if self.playing:
            self._guard(self.playing.check)
        if self.top:
            self._guard(self._update_top, dt)
        if self.playing and self.top is self.playing and not self._leaving:
            # Game Mode can keep a window waiting that nobody sees, and the button combos with it
            behind = self._hidden or (in_gaming_mode() and self.t > self.show_until)
            if behind or self.t < self._next_quiet_frame:
                return
            self._next_quiet_frame = self.t + 1
        try:
            self.render(dt)
            self._bad_frames = 0
        except pygame.error:            # the window changed under our hands: have another look at it
            self._bad_frames += 1
            if self._bad_frames > 50:
                raise
            traceback.print_exc()
            self._layout()

    @staticmethod
    def _guard(fn, *args):
        """One broken screen must not take RetroHome down: report it and carry on."""
        try:
            fn(*args)
        except Exception:
            traceback.print_exc()

    def _update_top(self, dt):
        top = self.top
        for a in self.input.update(dt):
            self.act(a)
        if self.top is top:
            top.update(dt)

    def handle_event(self, e):
        if e.type == pygame.QUIT:
            self.running = False
            return
        if e.type == pygame.WINDOWSIZECHANGED:
            # Never by opening the window again: in Game Mode the newest window is on top, also of a game
            self._check_canvas()
            if not self.config["fullscreen"]:
                self.config.data["window_size"] = list(self.window_size())
            return
        if e.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEMOTION, pygame.MOUSEBUTTONUP):
            self._touched(e)
            return
        if e.type == pygame.MOUSEWHEEL:
            for _ in range(min(5, abs(e.y))):
                self.act("up" if e.y > 0 else "down")
            return
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_F11:
                self.toggle_fullscreen()
                return
            zoom = {pygame.K_EQUALS: 1, pygame.K_PLUS: 1, pygame.K_KP_PLUS: 1,
                    pygame.K_MINUS: -1, pygame.K_KP_MINUS: -1}.get(e.key)
            if zoom and e.mod & pygame.KMOD_CTRL:
                self.step_window_size(zoom)
                return
        if self.playing:
            press = self.input.pressed(e)
            if press and press[1] and press[0] in ("ls", "rs", "guide"):
                print("Pressed:", press[0], flush=True)         # for when the menu won't open
            combo = press and self.playing.combos.change(*press)
            if combo:
                self.playing.on_combo(combo)
                return
        actions = self.input.process(e)
        top = self.top
        if actions:
            self.last_input = self.t
            if not top or not (pygame.key.get_focused() or top.background_input or self.playing):
                return          # another window is focused: ignore stray controller presses
        if top:
            top.on_event(e)
            for a in actions:
                if self.top is top:
                    self.act(a)

    def _touched(self, e):
        """Touchscreen (SDL reports it as a mouse) or a real mouse."""
        if (self.playing and self.top is self.playing) or (e.type != pygame.MOUSEMOTION and e.button != 1):
            return
        self.last_input = self.t
        pos = ((e.pos[0] - self._offset[0]) / gfx.K, (e.pos[1] - self._offset[1]) / gfx.K)
        if e.type == pygame.MOUSEBUTTONDOWN:
            self.touch.down(pos)
        elif e.type == pygame.MOUSEMOTION:
            for a in self.touch.move(pos):
                self.act(a)
        elif self.touch.up(pos):
            widgets.tap(pos)

    def _watch_updates(self):
        """While RetroHome stays open, look for a new version every few hours."""
        if not self._updates_on or self.playing or self.pending_update or self.t < self._next_update_poll:
            return
        self._next_update_poll = self.t + 60
        if updater.should_auto_check(self.config, at_launch=False):
            check_for_updates(self)

    def _watch_friends(self):
        """Every few minutes, see who started playing (people you follow on RetroAchievements)."""
        f = self.friends
        if self.playing or not self.ra.enabled or not self.stack:
            return
        if self.config["friend_alerts"]:
            f.refresh(every=180)
        while f.started:
            x = f.started.pop(0)
            self.toast(f"{x['user']} started playing {x['game']}" if x["game"] else f"{x['user']} is playing", secs=6)

    def _show_news(self):
        """Updates and celebrations wait until the player is back on the home screen."""
        if self.playing or not isinstance(self.top, Home):
            return
        if self.pending_update:
            info, self.pending_update = self.pending_update, None
            self.push(UpdatePrompt(self, info))
        elif self.ra.events:
            self.push(Celebrate(self, self.ra.events.pop(0)))

    def _accent(self):
        """The highlight colour chosen in Settings (None: match the game)."""
        return gfx.ACCENTS.get(self.config["accent"], gfx.ACCENTS["white"])[1]

    def _light_room(self, dt):
        """Ease the background towards the colour of whatever is on screen."""
        f = 1 - math.exp(-dt * 5) if self.config["animations"] else 1.0
        self._room_now = [a + (b - a) * f for a, b in zip(self._room_now, self.room, strict=True)]
        # in few steps, so backgrounds can be cached
        gfx.set_room([round(c / 6) * 6 for c in self._room_now], self._accent())

    def _grid(self):
        key = self.config["sgdb_key"]
        return SteamGridDB(key, cache_dir() / "steamgriddb", self.ra.year_of) if key else None

    def set_art_key(self, key):
        """Use this SteamGridDB key from now on ("": none)."""
        self.config["sgdb_key"] = key
        if self.artwork:
            self.artwork.use_grid(self._grid())

    def room_background(self):
        """What the other screens stand on: the last game's art, far out of focus and dark. Without any,
        charcoal with a hint of colour."""
        art = self.room_art and self.images.derive(("room", gfx.W, gfx.H), self.room_art, self._out_of_focus,
                                                    aside=True)
        if art:
            return art

        def make():
            top, low = ((*(int(b + c * f) for b, c in zip(gfx.BG, gfx.room, strict=True)), 255) for f in (0.05, 0.0))
            return gfx.opaque(gfx.vgradient((gfx.W, gfx.H), top, low))
        return self.images.once(("room", gfx.room, gfx.W, gfx.H), make)

    @staticmethod
    def _out_of_focus(im):
        return gfx.opaque(gfx.ambient(im, gfx.W, gfx.H, 0.17))

    def _watch_battery(self):
        if self.t >= self._next_battery:
            self._next_battery = self.t + 30
            state = pygame.system.get_power_state()
            self.battery = state if state and state.battery_percent is not None else None

    def render(self, dt):
        self._check_canvas()
        s = self.canvas
        first = next((i for i in range(len(self.stack) - 1, -1, -1) if self.stack[i].opaque), 0)
        self._light_room(dt)
        self._watch_battery()
        s.set_clip(None)
        if s.real.get_size() != self.display.get_size():
            self.display.fill((0, 0, 0))        # bars around a very wide or tall window
        s.blit(self.room_background(), (0, 0))
        for scr in self.stack[first:]:
            widgets.ZONES.clear()               # only the top screen can be tapped or has the focus
            widgets.FOCUS.begin()
            self._guard(scr.draw, s)
            s.set_clip(None)
        if self.top:
            widgets.FOCUS.finish(s, dt, self.config["animations"])
            self.draw_hints(s, self.top.hints())
        if self._leaving:
            picture, left = self._leaving
            left -= dt
            self._leaving = [picture, left] if left > 0 else None
            picture.set_alpha(int(255 * max(0.0, left / FADE)))
            s.real.blit(picture, (0, 0))
        self.draw_toasts(s, dt)
        pygame.display.flip()


def main():
    app = App()
    print(f"{APP_NAME} {__version__}, {pygame.display.get_driver()} {app.window_size()}"
          f"{', Game Mode' if in_gaming_mode() else ''}", flush=True)
    app.start(splash=True)
    with contextlib.suppress(KeyboardInterrupt):
        app.loop()
    sys.exit(0)
