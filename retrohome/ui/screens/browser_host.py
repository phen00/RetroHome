"""Everything around the built-in browser (retrohome/browser.py, which runs as its own process):
installing it, starting it with graphics settings that work here, and picking up what it did."""
import contextlib
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pygame

from ...padstyle import text_label
from ...paths import FROZEN, cache_dir, in_gaming_mode, system_env
from .. import gfx
from ..screen import Screen

BROWSER_PACKAGES = ["PyQt6", "PyQt6-WebEngine"]     # required (prebuilt wheels for every Python 3.10+)
OPTIONAL_PACKAGES = ["py7zr"]                          # nicer .7z support; skipped if it can't install
GAME_PAGE = "https://retroachievements.org/game/{id}"
HASH_PAGE = "https://retroachievements.org/game/{id}/hashes"
ROOT = Path(__file__).resolve().parents[3]           # the folder containing the retrohome package


def browser_available() -> bool:
    try:
        return importlib.util.find_spec("PyQt6.QtWebEngineWidgets") is not None
    except (ImportError, ValueError):
        return False


# ---------------------------------------------------------------- opening pages
def get_game(app, gid, title, folder, console_name):
    """Play a RetroAchievements game if it's in the library, else open its page to get it."""
    here = app.library.by_ra.get(int(gid or 0))
    if here:
        app.launch(here)
    elif not folder:
        app.dialog("No roms folder for this console",
                   f"RetroHome doesn't have an EmuDeck folder for {console_name}, so it wouldn't know where to put "
                   "the game.")
    else:
        open_browser(app, {"ID": gid, "Title": title}, folder, console_name)


def open_browser(app, game_entry, folder, console_name):
    """A game's page. What gets downloaded there is unpacked into roms/<folder>."""
    gid = int(game_entry.get("ID") or 0)
    page = GAME_PAGE.format(id=gid)
    if _ensure_browser(app, page, lambda: open_browser(app, game_entry, folder, console_name)):
        _start_browser(app, ["--url", page, "--home", page, "--hashes", HASH_PAGE.format(id=gid), "--folder", folder],
                       game_entry.get("Title", ""), folder,
                       note=f"Downloads are unpacked into roms/{folder} automatically.")


def open_page(app, url, title, extra=(), on_close=None, note="Press Follow on their page to add them as a friend."):
    """Any other web page (e.g. a RetroAchievements profile); no ROM downloads.
    on_close(results) gets the browser's report when it closes."""
    if _ensure_browser(app, url, lambda: open_page(app, url, title, extra, on_close, note)):
        _start_browser(app, ["--url", url, "--home", url, *extra], title, "", on_close, note)


def _ensure_browser(app, url, then) -> bool:
    """True if the browser is there; otherwise explains, or offers to install it and continue."""
    if browser_available():
        return True
    if FROZEN:
        app.dialog("Browser not included",
                   f"This copy of RetroHome was built without the web browser. Open {url} in your own browser, or "
                   "download the full release.")
    else:
        app.dialog("Install the RetroHome browser?",
                   "This needs a small built-in web browser (Qt WebEngine). It's a one-time download of roughly "
                   "150-200 MB. Install it now?",
                   [("Install", lambda: app.push(InstallBrowser(app, then))), ("Not now", None)])
    return False


# ---------------------------------------------------------------- graphics setups
NO_GPU = "--disable-gpu --disable-gpu-compositing --disable-gpu-sandbox --no-sandbox"

# Graphics setups for the browser, tried in this order until one opens a window. The first that
# works is remembered (config "browser_mode"). SteamOS Gaming Mode (gamescope) in particular can
# abort Qt with "Could not initialize GLX" (exit code -6).
BROWSER_MODES = [
    ("normal", {}),
    ("no-gpu", {"QTWEBENGINE_CHROMIUM_FLAGS": NO_GPU, "QTWEBENGINE_DISABLE_SANDBOX": "1",
                "QT_XCB_GL_INTEGRATION": "xcb_egl"}),
    # no OpenGL anywhere (Qt Quick's software renderer) - works even where GLX is broken
    ("software", {"QTWEBENGINE_CHROMIUM_FLAGS": NO_GPU, "QTWEBENGINE_DISABLE_SANDBOX": "1",
                  "QT_XCB_GL_INTEGRATION": "none", "QT_QUICK_BACKEND": "software"}),
    ("wayland", {"QTWEBENGINE_CHROMIUM_FLAGS": NO_GPU, "QTWEBENGINE_DISABLE_SANDBOX": "1",
                 "QT_QPA_PLATFORM": "wayland"}),
]
MODE_NAMES = {"normal": "Normal", "no-gpu": "No GPU acceleration", "software": "Software drawing",
              "wayland": "Wayland"}


def browser_modes():
    """Names of the setups worth trying on this system, in order."""
    return [m for m, _ in BROWSER_MODES if m != "wayland" or os.environ.get("WAYLAND_DISPLAY")]


def session_kind() -> str:
    """Steam Deck Gaming Mode (gamescope) and a normal desktop may need different setups."""
    return "gaming" if in_gaming_mode() else "desktop"


def saved_mode(app) -> str:
    m = app.config["browser_mode"]
    return m.get(session_kind(), "") if isinstance(m, dict) else ""


def save_mode(app, mode):
    m = app.config["browser_mode"]
    m = {k: v for k, v in (m.items() if isinstance(m, dict) else ()) if k != session_kind()}
    app.config["browser_mode"] = {**m, session_kind(): mode} if mode else m


# ---------------------------------------------------------------- starting it
def browser_log() -> Path:
    return cache_dir() / "browser.log"


def _clean_env():
    """Our environment minus what Steam adds to everything a game starts: its overlay (LD_PRELOAD,
    which hooks the very OpenGL calls the browser needs) and its runtime library paths."""
    env = system_env()
    kept = {"LD_PRELOAD": " ".join(p for p in env.get("LD_PRELOAD", "").replace(":", " ").split()
                                   if "gameoverlayrenderer" not in p),
            "LD_LIBRARY_PATH": ":".join(p for p in env.get("LD_LIBRARY_PATH", "").split(":")
                                        if not any(x in p for x in ("steam-runtime", "ubuntu12_", "steamrt")))}
    for k in (*kept, "QTWEBENGINE_CHROMIUM_FLAGS", "QTWEBENGINE_DISABLE_SANDBOX", "QT_XCB_GL_INTEGRATION",
              "LIBGL_ALWAYS_SOFTWARE", "QT_QPA_PLATFORM", "QT_QUICK_BACKEND"):
        env.pop(k, None)
    env.update({k: v for k, v in kept.items() if v.strip(":")})
    return env


def _browser_env(mode: str):
    env = _clean_env()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    env.update(dict(BROWSER_MODES).get(mode, {}))
    return env


def _launch_browser(app, cmd, mode):
    try:
        log = open(browser_log(), "w", encoding="utf-8", errors="replace")      # noqa: SIM115
    except OSError:
        log = subprocess.DEVNULL
    try:
        return subprocess.Popen(cmd, cwd=None if FROZEN else str(ROOT), env=_browser_env(mode),
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
    finally:
        if log is not subprocess.DEVNULL:
            log.close()      # the child has its own copy


def _start_browser(app, args, title, folder, on_close=None, note=""):
    report = cache_dir() / f"browser-report-{os.getpid()}-{int(time.time())}.json"
    program = [sys.executable, "--browser"] if FROZEN else [sys.executable, "-m", "retrohome.browser"]
    cmd = [*program, *args, "--rom-dir", str(app.config["rom_dir"]), "--report", str(report), "--title", title,
           "--pad-family", app.input.pad_family]
    if app.config["fullscreen"]:
        cmd.append("--fullscreen")
    saved = saved_mode(app)     # the setup that worked last time first, then the others
    modes = sorted(browser_modes(), key=lambda m: m != saved)
    try:
        app.push(BrowserOpen(app, cmd, modes, report, title, folder, on_close, note))
    except OSError as e:
        app.dialog("Couldn't open the browser", str(e))


def _last_log_line():
    try:
        lines = [ln.strip() for ln in browser_log().read_text(encoding="utf-8", errors="replace").splitlines()]
    except OSError:
        return ""
    noise = ("Detected locale", "Qt depends on", "If this causes", "for more information")
    useful = [ln for ln in lines if ln and not ln.startswith(noise)]
    fatal = [ln for ln in useful if any(k in ln for k in ("FATAL", "Fatal", "Check failed", "Could not"))]
    return (fatal or useful or [""])[-1][-220:]


class BrowserOpen(Screen):
    """What RetroHome shows while the browser runs. They talk through small files next to the report:
    .ready (its window is up), .close (please close), .busy (it can't close yet: it's downloading or
    unpacking), and the report itself (what it downloaded)."""
    background_input = True     # see Start/Home presses even while the browser window has focus

    def __init__(self, app, cmd, modes, report, title, folder, on_close=None, note=""):
        super().__init__(app)
        self.cmd, self.modes, self.mode_i = cmd, modes, 0
        self.report, self.title, self.folder = Path(report), title, folder
        self.on_close, self.note = on_close, note
        self.close_flag, self.ready_flag = self.report.with_suffix(".close"), self.report.with_suffix(".ready")
        self.busy_flag = self.report.with_suffix(".busy")
        self.unpacking = False          # closing, but a download is still being unpacked
        self.results = []
        self.ready = False              # the browser's window has appeared
        self.minimized = False
        self.closing_since = None       # when we asked it to close
        self.last_read = 0.0
        self.started = time.time()
        self.proc = _launch_browser(app, cmd, modes[0])

    @property
    def mode(self):
        return self.modes[self.mode_i]

    def on_action(self, a):
        # Start / Options / Menu / + or the Home (PS / Xbox) button closes the browser; so does B here
        # (RetroHome's own screen), so it can't get stuck if the browser window never shows up
        if a == "b" and self.ready and not pygame.key.get_focused():
            return          # B in the browser window is "back a page", not "close"
        if a in ("start", "guide", "b") and not self.closing_since:
            self.closing_since = time.time()
            with contextlib.suppress(OSError):
                self.close_flag.write_text("close")

    def _read_report(self):
        with contextlib.suppress(OSError, ValueError):      # not there yet, or half written
            self.results = json.loads(self.report.read_text(encoding="utf-8"))

    def update(self, dt):
        now = time.time()
        if now - self.last_read > 1:
            self.last_read = now
            self._read_report()
            if not self.ready and self.ready_flag.exists():
                self.ready = True
                if not self.closing_since:
                    self.minimized = self.app.minimize_window()   # get out of the browser's way
        code = self.proc.poll()
        if code is None:
            if self.ready and now - self.started > 5 and saved_mode(self.app) != self.mode:
                save_mode(self.app, self.mode)      # this setup works here: start with it next time
            if self.closing_since:
                self._check_busy()
            waited = now - self.closing_since if self.closing_since and not self.unpacking else 0
            if waited > 8:                          # it closes itself when asked; if it doesn't, end it
                self.proc.kill()
            elif waited > 4:
                self.proc.terminate()
        elif not (code and self._try_next_mode()):
            self._finished(code)

    def _check_busy(self):
        try:
            why = self.busy_flag.read_text()
            self.busy_flag.unlink()
        except OSError:
            return
        if why == "unpacking":
            self.unpacking = True
        else:                           # it warned about cancelling a download and stays open
            self.closing_since = None

    def _try_next_mode(self) -> bool:
        """Crashed before its window appeared (e.g. exit code -6): try the next graphics setup."""
        if self.ready or self.results or self.closing_since or self.mode_i + 1 >= len(self.modes):
            return False
        self.mode_i += 1
        try:
            self.proc = _launch_browser(self.app, self.cmd, self.mode)
        except OSError:
            return False
        self.started = time.time()
        self.app.toast(f"The browser crashed - trying again ({MODE_NAMES[self.mode]})")
        return True

    def _finished(self, code):
        self._read_report()
        for f in (self.ready_flag, self.close_flag, self.busy_flag, self.report):
            with contextlib.suppress(OSError):
                f.unlink(missing_ok=True)
        app = self.app
        if self.minimized:
            app.restore_window()
        pygame.event.clear()
        app.pop()
        if self.on_close:
            self.on_close(self.results)
        elif not self.folder:           # a profile page: pick up anyone just followed
            app.friends.refresh(force=True)
        added = sum(len(r.get("files", [])) for r in self.results if r.get("status") == "ok")
        errors = [r["message"] for r in self.results if r.get("status") == "error"]
        if added:
            app.toast(f"Added {added} file{'s' if added != 1 else ''} to {self.folder} - rescanning")
            app.rescan()
        if errors:
            app.dialog("Some downloads weren't added", " · ".join(errors[:4]))
        if code and not self.results and not self.closing_since:
            said = _last_log_line()
            app.dialog("The browser closed unexpectedly",
                       f"Exit code {code}" + (f" (tried {self.mode_i + 1} graphics setups)" if self.mode_i else "") +
                       (". Please send the log file to the developer." if FROZEN else
                        ". Reinstall it from Settings > Browser for the RA Library.") +
                       f" Log: {browser_log()}" + (f"  ·  Last message: {said}" if said else ""))

    def draw(self, s):
        cx, cy = gfx.W // 2, gfx.H // 2
        gfx.blit_text(s, "Browser open", (cx, cy - 80), 22, gfx.TEXT_DIM, anchor="center")
        gfx.blit_text(s, self.title, (cx, cy - 36), 36, gfx.TEXT, True, max_w=1100, anchor="center")
        gfx.blit_text(s, self.note, (cx, cy + 10), 18, gfx.TEXT_DIM, anchor="center", max_w=gfx.W - 120)
        for i, r in enumerate(self.results[-5:]):
            gfx.blit_text(s, r.get("message", ""), (cx, cy + 60 + i * 26), 17,
                          gfx.GREEN if r.get("status") == "ok" else gfx.GOLD, anchor="center", max_w=1000)
        start, b = (text_label(self.app.input.pad_family, x) for x in ("start", "b"))
        if self.closing_since:
            msg = "Finishing unpacking your download…" if self.unpacking else "Closing the browser…"
        elif self.ready:
            msg = f"Press {start} on your controller, or close the browser window, to come back."
        elif time.time() - self.started > 15:
            msg = f"The browser hasn't appeared. Press {b} to stop it and come back."
        else:
            msg = "Opening the browser…"
        gfx.blit_text(s, msg, (cx, gfx.H - 90), 16, gfx.TEXT_FAINT, anchor="center")

    def hints(self):
        return [] if self.closing_since else [("b", "Close browser")]


class InstallBrowser(Screen):
    """pip-installs the browser component into this Python environment."""

    def __init__(self, app, then):
        super().__init__(app)
        self.then = then
        self.lines = []
        self.done = False
        self.ok = False
        threading.Thread(target=self._work, daemon=True).start()

    def _pip(self, packages, required):
        # --only-binary: never try to compile anything (that needs Visual C++ on Windows)
        cmd = [sys.executable, "-m", "pip", "install", "--upgrade", "--only-binary", ":all:",
               "--disable-pip-version-check", *packages]
        kw = {"creationflags": 0x08000000} if sys.platform.startswith("win") else {}
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                 encoding="utf-8", errors="replace", **kw)
            for line in p.stdout:
                line = line.strip()
                if line:
                    self.lines.append(line[:140])
                    self.lines = self.lines[-12:]
            ok = p.wait() == 0
        except OSError as e:
            self.lines.append(str(e))
            ok = False
        if not ok and not required:
            self.lines.append(f"(optional {', '.join(packages)} skipped - .7z files will use 7-Zip/tar instead)")
        return ok

    def _work(self):
        self.ok = self._pip(BROWSER_PACKAGES, True)
        if self.ok:
            self._pip(OPTIONAL_PACKAGES, False)
        importlib.invalidate_caches()
        self.done = True

    def update(self, dt):
        if self.done and self.ok and browser_available():
            self.app.pop()
            self.app.toast("Browser installed")
            self.then()

    def on_action(self, a):
        if a in ("a", "b") and self.done:
            self.app.pop()

    def draw(self, s):
        gfx.blit_text(s, "Installing the browser…" if not self.done else
                      ("Installed" if self.ok else "Install failed"), (60, 60), 32, gfx.TEXT, True)
        gfx.blit_text(s, "Downloading Qt WebEngine with pip. This can take a few minutes.", (60, 108), 18, gfx.TEXT_DIM)
        y = 160
        for ln in self.lines:
            gfx.blit_text(s, ln, (60, y), 14, gfx.TEXT_FAINT, max_w=gfx.W - 120)
            y += 22
        if self.done and not self.ok:
            ver = f"{sys.version_info.major}.{sys.version_info.minor}"
            for i, ln in enumerate([
                    "Check your internet connection and try again from Settings.",
                    f"If it says no matching distribution: PyQt6-WebEngine may not support Python {ver} yet -",
                    "installing Python 3.13 from python.org and re-running RetroHome.bat will fix it."]):
                gfx.blit_text(s, ln, (60, y + 20 + i * 26), 16, gfx.GOLD, max_w=gfx.W - 120)

    def hints(self):
        return [("b", "Close")] if self.done else []
