"""RetroHome's built-in web browser (separate process, Qt WebEngine).

Every download is saved into a staging folder and, when finished, unpacked and filed into
roms/<system> by installer.install(). Results are appended to a JSON report the main app
reads when the browser closes.

    python -m retrohome.browser --url URL --rom-dir DIR --folder psx --report out.json
"""
import argparse
import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from PyQt6.QtCore import QPoint, Qt, QTimer, QUrl
from PyQt6.QtGui import QAction, QCursor, QIcon, QKeySequence
from PyQt6.QtTest import QTest
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest, QWebEnginePage, QWebEngineProfile
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .installer import InstallError, install
from .padstyle import family_from_name, text_label
from .paths import cache_dir, resource, system_env
from .rakey import SETTINGS_URL, find_grid_key, find_key, find_user, key_from_clipboard
from .steamgrid import KEY_URL
from .systems import get_system

STYLE = """
QMainWindow, QWidget { background: #0a1020; color: #eef2fa; font-size: 15px; }
QToolBar { background: #121b36; border: none; padding: 6px; spacing: 6px; }
QToolButton { color: #eef2fa; padding: 6px 12px; border-radius: 8px; background: #1d2850; }
QToolButton:hover { background: #2b3a70; }
QLineEdit { background: #1d2850; border: 1px solid #2b3a70; border-radius: 8px; padding: 6px 10px; color: #eef2fa; }
QProgressBar { background: #1d2850; border: none; border-radius: 6px; height: 12px; text-align: center; }
QProgressBar::chunk { background: #40a0ff; border-radius: 6px; }
#bar { background: #121b36; }
#hint { color: #9aa6c0; font-size: 13px; }
#status { color: #f0be3c; }
"""


class Pad:
    """Gamepad polling via pygame, without a visible window. Does nothing if there's no pygame."""
    RAW_BUTTONS = {0: "a", 1: "b", 2: "x", 3: "y", 4: "lb", 5: "rb", 6: "select", 7: "start"}

    def __init__(self):
        self.ok = False
        self.prev = set()
        self.held = set()
        self.family = None
        os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"] = "1"
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        # PlayStation / Switch / Stadia pads are read directly (HIDAPI) for reliable input
        for pad in ("PS4", "PS5", "SWITCH", "STADIA", "XBOX"):
            os.environ.setdefault(f"SDL_JOYSTICK_HIDAPI_{pad}", "1")
        try:
            import pygame
            from pygame._sdl2 import controller

            from .ui.input import PAD_BUTTONS
            # A hidden 1x1 window lets SDL receive controller input on Windows (RawInput / WGI need a
            # window); fall back to the window-less driver if that isn't possible.
            try:
                pygame.display.init()
                pygame.display.set_mode((1, 1), pygame.HIDDEN | pygame.NOFRAME)
            except pygame.error:
                pygame.display.quit()
                os.environ["SDL_VIDEODRIVER"] = "dummy"
                pygame.display.init()
            pygame.joystick.init()
            controller.init()
        except Exception:       # whatever is wrong, the browser still works with mouse and keyboard
            return
        self.pg, self.ctrl, self.buttons = pygame, controller, PAD_BUTTONS
        self.pads, self.raw, self.known = [], [], None
        self.ok = True

    def _refresh(self):
        """Open whatever is plugged in now, if that has changed."""
        sticks = []
        for i in range(self.pg.joystick.get_count()):
            try:
                sticks.append((i, self.pg.joystick.Joystick(i)))
            except self.pg.error:
                pass
        ids = [j.get_instance_id() for _, j in sticks]
        if ids == self.known:
            return
        self.known, self.pads, self.raw = ids, [], []
        for i, stick in sticks:
            self.family = family_from_name(stick.get_name())
            try:
                if self.ctrl.is_controller(i):
                    self.pads.append(self.ctrl.Controller(i))
                    continue
            except self.pg.error:
                pass
            stick.init()        # not in SDL's controller database: read it as a plain joystick
            self.raw.append(stick)

    def _read_pad(self, c):
        P = self.pg
        axes = [c.get_axis(a) / 32767.0 for a in (P.CONTROLLER_AXIS_LEFTX, P.CONTROLLER_AXIS_LEFTY,
                                                  P.CONTROLLER_AXIS_RIGHTX, P.CONTROLLER_AXIS_RIGHTY)]
        return axes, {name for b, name in self.buttons.items() if c.get_button(b)}

    def _read_raw(self, j):
        axes = [j.get_axis(0), j.get_axis(1), 0.0, 0.0] if j.get_numaxes() >= 2 else [0.0] * 4
        held = {name for b, name in self.RAW_BUTTONS.items() if b < j.get_numbuttons() and j.get_button(b)}
        if j.get_numhats() and j.get_hat(0)[1]:
            held.add("up" if j.get_hat(0)[1] > 0 else "down")
        return axes, held

    def poll(self):
        """-> (lx, ly, rx, ry, pressed_now:set) with axes in -1..1."""
        if not self.ok:
            return 0, 0, 0, 0, set()
        self.pg.event.pump()
        self._refresh()
        axes, held = [0.0] * 4, set()
        for read, devices in ((self._read_pad, self.pads), (self._read_raw, self.raw)):
            for d in devices:
                try:
                    a, h = read(d)
                except self.pg.error:       # just unplugged
                    continue
                axes = [max(x, y, key=abs) for x, y in zip(axes, a, strict=True)]   # whichever stick moves most
                held |= h
        pressed = held - self.prev
        self.prev = self.held = held
        return (*axes, pressed)


class View(QWebEngineView):
    def createWindow(self, _type):   # links that open new windows load here instead
        return self


class Browser(QMainWindow):
    def __init__(self, a):
        super().__init__()
        self.args = a
        self.system = get_system(a.folder) if a.folder else None   # None: plain page, no ROM downloads
        self.report_path = Path(a.report)
        self.results = []
        self.downloads = {}
        self.active = 0                 # unpack jobs running
        self.warned_at = 0.0            # when closing was first tried during a download
        self.active_lock = threading.Lock()
        self.report_lock = threading.Lock()
        self.setWindowTitle(f"RetroHome Browser - {a.title}")
        self.setStyleSheet(STYLE)

        storage = cache_dir() / "browser"
        self.profile = QWebEngineProfile("RetroHome", self)
        self.profile.setPersistentStoragePath(str(storage / "profile"))
        self.profile.setCachePath(str(storage / "cache"))
        self.profile.setDownloadPath(str(Path(a.rom_dir) / ".rh-downloads"))
        self.profile.downloadRequested.connect(self.on_download)

        self.view = View(self)
        self.view.setPage(QWebEnginePage(self.profile, self.view))
        self.view.urlChanged.connect(lambda u: self.address.setText(u.toString()))
        self.view.loadProgress.connect(lambda p: self.load_bar.setValue(p))

        tb = QToolBar()
        tb.setMovable(False)
        self.addToolBar(tb)

        def act(label, fn, key=None):
            x = QAction(label, self)
            x.triggered.connect(fn)
            if key:
                x.setShortcut(QKeySequence(key))
            tb.addAction(x)
            return x
        act("◀ Back", self.view.back, "Alt+Left")
        act("Forward ▶", self.view.forward, "Alt+Right")
        act("⟳", self.view.reload, "F5")
        act("Game page" if a.folder else "Start page", lambda: self.go(a.home or a.url))
        if a.hashes:
            act("Supported files", lambda: self.go(a.hashes))
        self.address = QLineEdit()
        self.address.returnPressed.connect(lambda: self.go(self.address.text()))
        tb.addWidget(self.address)
        act("Close", self.close, "Ctrl+W")

        bar = QWidget()
        bar.setObjectName("bar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 6, 12, 6)
        self.where = QLabel(f"Downloads go to  roms/{a.folder}  ({self.system.name})" if self.system else
                            "Sign in to RetroAchievements here, then press Follow on a player's page")
        self.status = QLabel("")
        self.status.setObjectName("status")
        self.dl_bar = QProgressBar()
        self.dl_bar.setMaximumWidth(260)
        self.dl_bar.hide()
        self.hint = QLabel("")
        self.hint.setObjectName("hint")
        self.pad_family = a.pad_family or "xbox"
        self._set_hint()
        lay.addWidget(self.where)
        lay.addWidget(self.dl_bar)
        lay.addWidget(self.status, 1)
        lay.addWidget(self.hint)
        self.load_bar = QProgressBar()
        self.load_bar.setMaximumHeight(3)
        self.load_bar.setTextVisible(False)

        central = QWidget()
        v = QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.load_bar)
        v.addWidget(self.view, 1)
        v.addWidget(bar)
        self.setCentralWidget(central)

        self.grab_key = a.grab_ra_key
        self.found_key = False
        self.last_redirect = 0.0
        if self.grab_key:
            self.view.loadFinished.connect(lambda ok: self._look_for_key(tries=8))
            QApplication.clipboard().dataChanged.connect(self._clipboard_key)
            self.where.setText("Sign in to RetroAchievements - RetroHome picks up your Web API key automatically")

        self.signed_in = False              # came back from Steam's sign-in page
        if a.grab_grid_key:
            self.view.loadFinished.connect(lambda ok: self._look_for_grid_key())
            self.where.setText("Sign in with Steam - RetroHome picks up your SteamGridDB key automatically")

        self.pad = Pad()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)
        self.last_tick = time.time()
        self.go(a.url)

    def _set_hint(self):
        def t(action):
            return text_label(self.pad_family, action)
        self.hint.setText(f"Controller: left stick = pointer · {t('a')} click · right stick / D-pad scroll · "
                          f"{t('lb')}/{t('rb')} back/forward · {t('y')} address bar · "
                          f"{t('x')} supported files · {t('start')} close")

    # ------------------------------------------------------------ "sign in with password"
    _GRAB_JS = """(() => {
        const vals = Array.from(document.querySelectorAll('input, code, pre, [data-key]'))
            .map(e => e.value || e.textContent || '').filter(v => v && v.length < 80);
        return JSON.stringify({html: document.documentElement.outerHTML.slice(0, 2000000),
                               text: document.body ? document.body.innerText : '', values: vals,
                               path: location.pathname});
    })()"""

    def _look_for_key(self, tries=0):
        if self.found_key or "retroachievements.org" not in self.view.url().host():
            return

        def got(raw):
            if self.found_key:
                return
            try:
                d = json.loads(raw or "{}")
            except ValueError:
                d = {}
            key = find_key(d.get("html", ""), d.get("text", ""), d.get("values", []))
            if key:
                self._found(find_user(d.get("html", "")), key)
                return
            path = (d.get("path") or "").lower()
            signing_in = any(k in path for k in ("login", "register", "password", "reset", "verify"))
            if not path.startswith("/settings") and not signing_in and time.time() - self.last_redirect > 5:
                self.last_redirect = time.time()        # signed in now: go to the page with the key
                self.go(SETTINGS_URL)
            elif tries > 0:                             # the settings page may still be rendering
                QTimer.singleShot(1000, lambda: self._look_for_key(tries - 1))
            elif path.startswith("/settings"):
                self.status.setText("Press the copy button next to your Web API Key")
        self.view.page().runJavaScript(self._GRAB_JS, got)

    def _look_for_grid_key(self):
        """The same for SteamGridDB: you sign in there with Steam, and may have to press a button to make
        a key, so keep looking while its page is open."""
        url = self.view.url()
        if self.found_key:
            return
        if "steamcommunity.com" in url.host() or "steampowered.com" in url.host():
            self.signed_in = True
            return
        if "steamgriddb.com" not in url.host():
            return
        if not url.path().startswith("/profile/preferences"):
            if self.signed_in:
                self.signed_in = False
                self.go(KEY_URL)
            return

        def got(raw):
            try:
                d = json.loads(raw or "{}")
            except ValueError:
                d = {}
            key = find_grid_key(d.get("text", ""), d.get("values", []))
            if key and not self.found_key:
                self.found_key = True
                self._report({"status": "grid_key", "key": key, "files": [], "message": "Found your key"})
                self.status.setText("✓ Found your key - returning to RetroHome")
                QTimer.singleShot(1200, self.close)
            elif not key and not self.grid_waiting:
                self.status.setText("Create an API key on this page")
                self.grid_waiting = True
                QTimer.singleShot(1500, again)

        def again():
            self.grid_waiting = False
            self._look_for_grid_key()
        self.view.page().runJavaScript(self._GRAB_JS, got)

    grid_waiting = False

    def _clipboard_key(self):
        key = key_from_clipboard(QApplication.clipboard().text())
        if key and not self.found_key:
            self._found("", key)

    def _found(self, user, key):
        self.found_key = True
        self._report({"status": "ra_key", "user": user, "key": key, "files": [],
                      "message": "Found your Web API key - signing you in"})
        self.status.setText("✓ Found your Web API key - returning to RetroHome")
        QTimer.singleShot(1200, self.close)

    # ------------------------------------------------------------ navigation
    def go(self, text):
        text = text.strip()
        if not text:
            return
        if "://" not in text:
            text = ("https://" + text) if "." in text and " " not in text else \
                "https://duckduckgo.com/?q=" + QUrl.toPercentEncoding(text).data().decode()
        self.view.setUrl(QUrl(text))

    # ------------------------------------------------------------ downloads
    def on_download(self, item: QWebEngineDownloadRequest):
        if not self.system:
            item.cancel()
            self.status.setText("Downloads only work from a game's page in the RA Library")
            return
        folder = Path(self.args.rom_dir) / ".rh-downloads"
        folder.mkdir(parents=True, exist_ok=True)
        item.setDownloadDirectory(str(folder))
        item.accept()
        self.downloads[id(item)] = item
        self.dl_bar.show()
        self.dl_bar.setValue(0)
        self.status.setText(f"Downloading {item.downloadFileName()}…")

        def progress():
            total = item.totalBytes()
            if total > 0:
                self.dl_bar.setValue(int(100 * item.receivedBytes() / total))
                mb = item.receivedBytes() / 1e6
                self.status.setText(f"Downloading {item.downloadFileName()}  {mb:.0f} / {total / 1e6:.0f} MB")

        def finished():
            state = item.state()
            path = Path(item.downloadDirectory()) / item.downloadFileName()
            self.downloads.pop(id(item), None)
            if state == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
                self.status.setText(f"Unpacking {path.name}…")
                with self.active_lock:
                    self.active += 1
                threading.Thread(target=self._unpack, args=(path,), daemon=True).start()
            else:
                self.status.setText(f"Download stopped: {path.name}")
            if not self.downloads:
                self.dl_bar.hide()
        item.receivedBytesChanged.connect(progress)
        item.isFinishedChanged.connect(finished)

    def _unpack(self, path):
        try:
            res = install(path, Path(self.args.rom_dir), self.args.folder)
        except InstallError as e:
            res = {"status": "error", "message": str(e), "files": [], "download": str(path)}
        except Exception as e:
            res = {"status": "error", "message": f"{path.name}: {e}", "files": [], "download": str(path)}
        self._report(res)           # before counting it as done: closing waits for the count, not the report
        with self.active_lock:
            self.active -= 1

    def _report(self, res):
        """Tell RetroHome about one more thing that happened (it reads the file while we run)."""
        with self.report_lock:
            self.results.append({**res, "time": time.time()})
            tmp = self.report_path.with_suffix(".tmp")
            with contextlib.suppress(OSError):
                tmp.write_text(json.dumps(self.results), encoding="utf-8")
                tmp.replace(self.report_path)

    # ------------------------------------------------------------ gamepad + status
    def tick(self):
        now = time.time()
        dt = min(0.05, now - self.last_tick)
        self.last_tick = now
        if self.results and self.status.property("shown") != len(self.results):
            r = self.results[-1]
            self.status.setProperty("shown", len(self.results))
            self.status.setText(("✓ " if r["status"] == "ok" else "⚠ ") + r["message"])
        flag = self.report_path.with_suffix(".close")
        if flag.exists():      # RetroHome asked us to close (Start pressed there)
            try:
                flag.unlink()
            except OSError:
                pass
            self.close()
            return
        lx, ly, rx, ry, pressed = self.pad.poll()
        if not self.pad.ok:
            return
        if self.pad.family and self.pad.family != self.pad_family:
            self.pad_family = self.pad.family
            self._set_hint()

        def curve(v):
            return 0.0 if abs(v) < 0.15 else (abs(v) - 0.15) / 0.85 * (1 if v > 0 else -1)
        mx, my = curve(lx), curve(ly)
        if mx or my:
            speed = 1400 * dt * (1 + 1.5 * max(abs(mx), abs(my)))
            p = QCursor.pos()
            QCursor.setPos(p + QPoint(int(mx * abs(mx) * speed), int(my * abs(my) * speed)))
        held = self.pad.held
        sy = curve(ry) * 1600 * dt + (900 * dt if "down" in held else -900 * dt if "up" in held else 0)
        sx = curve(rx) * 1600 * dt
        if sx or sy:
            self.view.page().runJavaScript(f"window.scrollBy({int(sx)}, {int(sy)})")
        if "a" in pressed:
            target = self.view.focusProxy() or self.view
            QTest.mouseClick(target, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                             target.mapFromGlobal(QCursor.pos()))
        if "b" in pressed or "lb" in pressed:
            self.view.back()
        if "rb" in pressed:
            self.view.forward()
        if "x" in pressed and self.args.hashes:
            self.go(self.args.hashes)
        if "y" in pressed:
            self.address.setFocus()
            self.address.selectAll()
            self._steam_keyboard()
        if "start" in pressed or "guide" in pressed:
            self.close()

    @staticmethod
    def _steam_keyboard():
        """On the Steam Deck, bring up Steam's on-screen keyboard."""
        if os.environ.get("SteamDeck") != "1" and not os.environ.get("SteamGamepadUI"):
            return
        with contextlib.suppress(OSError):
            subprocess.Popen(["xdg-open", "steam://open/keyboard"], env=system_env(), stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def closeEvent(self, e):
        now = time.time()
        if self.downloads and (not self.warned_at or now - self.warned_at < 1.5):
            # the first press only warns (RetroHome sees the same press and asks us to close as well)
            self.warned_at = self.warned_at or now
            self.status.setText("Still downloading! Close again to cancel the download")
            self._busy("downloading")
            e.ignore()
            return
        if self.active:             # let a running unpack finish, so no half-copied game is left behind
            self.status.setText("Finishing unpacking before closing…")
            self._busy("unpacking")
        while self.active:
            QApplication.processEvents()
            time.sleep(0.05)
        super().closeEvent(e)
        page = self.view.page()         # the page has to go before the profile it uses
        self.view.setPage(None)
        page.deleteLater()

    def _busy(self, what):
        """Tell RetroHome why we aren't closing yet, so it doesn't end us."""
        with contextlib.suppress(OSError):
            self.report_path.with_suffix(".busy").write_text(what)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--home", default="")
    ap.add_argument("--hashes", default="")
    ap.add_argument("--rom-dir", required=True)
    ap.add_argument("--folder", default="")
    ap.add_argument("--report", required=True)
    ap.add_argument("--title", default="")
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--pad-family", default="xbox")
    ap.add_argument("--grab-ra-key", action="store_true")
    ap.add_argument("--grab-grid-key", action="store_true")
    a = ap.parse_args()
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu-sandbox")
    app = QApplication(sys.argv[:1])
    app.setApplicationName("RetroHome Browser")
    app.setWindowIcon(QIcon(str(resource("assets", "icon.png"))))
    w = Browser(a)
    if a.fullscreen:
        scr = app.primaryScreen()
        if scr is not None:
            w.setGeometry(scr.geometry())    # without a window manager showFullScreen alone keeps the small size
        w.showFullScreen()
    else:
        w.resize(1280, 800)
        w.show()

    def shown():
        w.raise_()                      # come to the front (KDE may otherwise open us behind RetroHome)
        w.activateWindow()
        try:                            # tell RetroHome the window is up
            Path(a.report).with_suffix(".ready").write_text("ready")
        except OSError:
            pass
    QTimer.singleShot(300, shown)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
