"""The app itself: window, screen stack, users, playing games, and the main loop."""
import contextlib
import sys
import threading
import time
import traceback
from pathlib import Path

from ..paths import in_gaming_mode, resource, set_own_env

# Before pygame loads, and only for RetroHome itself (emulators don't get these)
set_own_env("SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS", "0")
set_own_env("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# Read controllers even while another window (the built-in browser) has focus. Screens only act on
# that background input when they opt in (BrowserOpen does, to close the browser with Start).
set_own_env("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")

import pygame  # noqa: E402

from .. import APP_NAME, updater  # noqa: E402
from ..accounts import AccountError, OnlineClient, merge_library, online_server  # noqa: E402
from ..artwork import Artwork  # noqa: E402
from ..config import Config  # noqa: E402
from ..emulators import Emulators, LaunchError, emulator_log, last_log_line  # noqa: E402
from ..friends import Friends  # noqa: E402
from ..library import Library, RAState  # noqa: E402
from ..newsets import NewSets  # noqa: E402
from ..tasks import Tasks  # noqa: E402
from . import gfx, widgets  # noqa: E402
from .input import Input  # noqa: E402
from .screen import Dialog, Screen  # noqa: E402
from .screens.celebrate import Celebrate  # noqa: E402
from .screens.common import blurred_art  # noqa: E402
from .screens.discs import DiscPicker  # noqa: E402
from .screens.home import Home  # noqa: E402
from .screens.report import Report, snapshot  # noqa: E402
from .screens.setup import Welcome  # noqa: E402
from .screens.update import UpdatePrompt, check_for_updates  # noqa: E402
from .screens.users import OnlineSignIn, UserSelect  # noqa: E402

# Frames per second. Nothing on a menu needs 60 while nobody touches it, and it saves battery.
FPS, FPS_IDLE, FPS_BACKGROUND, FPS_PLAYING = 60, 30, 10, 5
IDLE_AFTER = 8.0            # seconds without a button press
SYNCED = ("favourites", "history", "fav_events")        # what a RetroHome account keeps in sync


class Playing(Screen):
    """Shown behind the emulator while a game runs."""

    def __init__(self, app, game, proc, label):
        super().__init__(app)
        self.game, self.proc, self.label = game, proc, label
        self.started = time.time()

    def update(self, dt):
        if self.proc.poll() is not None:
            self.app.game_finished(self.game, time.time() - self.started, self.proc.returncode)

    def draw(self, s):
        blurred_art(self.app, s, self.game)
        gfx.dim(s, (0, 0, 0, 150))
        cx, cy = gfx.W // 2, gfx.H // 2
        mins = int(time.time() - self.started) // 60
        gfx.blit_text(s, "Now playing", (cx, cy - 70), 22, gfx.TEXT_DIM, anchor="center")
        gfx.blit_text(s, self.game.display_title, (cx, cy - 20), 40, gfx.TEXT, True, max_w=1100, anchor="center")
        gfx.blit_text(s, f"{self.game.system.name}  ·  {self.label}  ·  {mins} min", (cx, cy + 30), 20, gfx.TEXT_DIM,
                      anchor="center")
        gfx.blit_text(s, "Close the emulator to return here.", (cx, cy + 90), 18, gfx.TEXT_FAINT, anchor="center")

    def hints(self):
        return []


class App:
    WINDOW_SIZES = ((1280, 800), (1440, 900), (1600, 1000), (1920, 1200), (2240, 1400), (2560, 1600))

    def __init__(self):
        pygame.display.init()       # not pygame.init(): that would also open the sound card
        pygame.font.init()
        self.config = Config()
        pygame.display.set_caption(APP_NAME)
        with contextlib.suppress(pygame.error, OSError):
            pygame.display.set_icon(pygame.image.load(str(resource("assets", "icon.png"))))
        self.tasks = Tasks()
        self.images = gfx.Images(self.tasks)
        self.display = self.canvas = self.bg = None
        self._open_display(bool(self.config["fullscreen"]))
        pygame.mouse.set_visible(False)
        self.clock = pygame.time.Clock()
        self.input = Input()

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
        self.emus = None                # set by open_library()
        self.artwork = None

        self.playing = None             # the Playing screen while a game runs
        self.session = None             # report.snapshot() from when it started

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
        self.bg = gfx.opaque(gfx.vgradient((gfx.W, gfx.H), (*gfx.BG2, 255), (*gfx.BG, 255)))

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

    # ------------------------------------------------------------ screens
    @property
    def top(self):
        return self.stack[-1] if self.stack else None

    def push(self, screen):
        self.stack.append(screen)
        self.input.reset()

    def pop(self):
        if self.stack:
            self.stack.pop().closed = True
        self.input.reset()
        if self.stack:
            self.stack[-1].on_resume()

    def show(self, screen):
        """Close everything and show just this screen."""
        for scr in self.stack:
            scr.closed = True
        self.stack = [screen]
        self.input.reset()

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
        self.artwork = Artwork(self.config.emulation_dir, rom_dir, self.tasks, ra_boxart=self.ra.boxart_for,
                               ra_images=self.ra.images_for)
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
        try:
            proc, label, cmd = self.emus.launch(game, disc_path)
        except LaunchError as e:
            self.dialog("Can't start game", str(e))
            return
        print("Launching:", " ".join(cmd), flush=True)
        self.session = snapshot(self, game)
        self.playing = Playing(self, game, proc, label)
        self.input.enabled = False
        self.push(self.playing)

    def game_finished(self, game, seconds, code):
        session, self.session, self.playing = self.session, None, None
        self.pop()
        self.input.enabled = True
        self.input.reset()
        pygame.event.clear()
        self.config.record_play(game.id, seconds)
        self.library.version += 1
        crashed = seconds < 3 and code not in (0, None)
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

    def draw_hints(self, s, hints, left=None, y=None):
        widgets.draw_hints(self, s, hints, left, y)

    def draw_toasts(self, s, dt):
        y = 24
        for t in self.toasts:
            t[1] -= dt
            alpha = max(0.0, min(1.0, t[1] / 0.4))
            words = gfx.text(t[0], 18, gfx.TEXT, max_w=min(720, gfx.W - 88))
            r = pygame.Rect(0, 0, words.get_width() + 40, 46)
            r.topright = (gfx.W - 24, y)
            gfx.rrect(s, (30, 40, 70, int(235 * alpha)), r, 12)
            if alpha < 1:
                words = words.copy()
                words.set_alpha(int(255 * alpha))
            s.blit(words, words.get_rect(center=r.center))
            y += 56
        self.toasts = [t for t in self.toasts if t[1] > 0]

    # ------------------------------------------------------------ start and main loop
    def start(self):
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
        if self.playing:
            return FPS_PLAYING
        if not pygame.key.get_focused():
            return FPS_BACKGROUND
        busy = self.input.cur_dir or self.t - self.last_input < IDLE_AFTER or (self.top and self.top.lively)
        return FPS if busy else FPS_IDLE

    def loop(self):
        while self.running:
            self.frame(min(0.1, self.clock.tick(self.fps()) / 1000.0))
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
        self._watch_friends()
        self._watch_updates()
        self._show_news()
        if self.top:
            self._guard(self._update_top, dt)
        self.render(dt)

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
            top.on_action(a)
        top.update(dt)

    def handle_event(self, e):
        if e.type == pygame.QUIT:
            self.running = False
            return
        if e.type in (pygame.VIDEORESIZE, pygame.WINDOWSIZECHANGED):
            if not self.config["fullscreen"]:
                self._layout()
                self.config.data["window_size"] = list(self.window_size())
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
        actions = self.input.process(e)
        top = self.top
        if actions:
            self.last_input = self.t
            if not top or not (pygame.key.get_focused() or top.background_input):
                return          # another window is focused: ignore stray controller presses
        if top:
            top.on_event(e)
            for a in actions:
                if self.top is top:
                    top.on_action(a)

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

    def render(self, dt):
        s = self.canvas
        first = next((i for i in range(len(self.stack) - 1, -1, -1) if self.stack[i].opaque), 0)
        s.set_clip(None)
        if self.canvas.real.get_size() != self.display.get_size():
            self.display.fill(gfx.BG)       # bars around a very wide or tall window
        s.blit(self.bg, (0, 0))
        for scr in self.stack[first:]:
            self._guard(scr.draw, s)
            s.set_clip(None)
        if self.top:
            self.draw_hints(s, self.top.hints())
        self.draw_toasts(s, dt)
        pygame.display.flip()


def main():
    app = App()
    app.start()
    with contextlib.suppress(KeyboardInterrupt):
        app.loop()
    sys.exit(0)
