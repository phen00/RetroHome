"""While a game runs: notice button combos, pause the emulator, and tell it to save, load or quit.

The combos are RetroHome's own, so they're the same in every emulator. RetroHome keeps reading the
controller in the background, and passes an action on in whatever way the emulator understands:
RetroArch over its network commands, the others by pressing the key they have for it.

Pausing freezes the emulator's processes. That works on all of them, and needs nothing from them.
"""
import atexit
import contextlib
import ctypes
import os
import re
import signal
import socket
import subprocess
import threading
import time
from pathlib import Path

from .controls import read_ini, settings_dir
from .emulators import STANDALONE
from .paths import IS_LINUX, IS_WINDOWS, cache_dir, system_env

ACTIONS = {"menu": "Open this menu", "save": "Save state", "load": "Load state", "fast": "Fast-forward",
           "quit": "Quit game"}
# Save, load, fast-forward and quit are EmuDeck's combos, so nobody has to learn new ones
DEFAULT_COMBOS = {"menu": ["ls", "rs"], "save": ["select", "rb"], "load": ["select", "lb"],
                  "fast": ["select", "rt"], "quit": ["select", "start"]}
RETROARCH_PORT = 55355
RETROARCH = {"save": "SAVE_STATE", "load": "LOAD_STATE", "fast": "FAST_FORWARD", "quit": "QUIT"}
HOTKEYS = {     # emulator -> action -> its settings key ("" = can't be read, the default below applies)
    "pcsx2": ("PCSX2.ini", {"save": "SaveStateToSlot", "load": "LoadStateFromSlot", "fast": "ToggleTurbo"}),
    "duckstation": ("settings.ini", {"save": "SaveSelectedSaveState", "load": "LoadSelectedSaveState",
                                     "fast": "ToggleFastForward"}),
}
DEFAULT_KEYS = {
    "pcsx2": {"save": "F1", "load": "F3", "fast": "Tab"}, "duckstation": {"save": "F2", "load": "F1"},
    "dolphin": {"save": "Shift+F1", "load": "F1"}, "ppsspp": {"save": "F2", "load": "F4"},
    "melonds": {"save": "Shift+F1", "load": "F1"}, "azahar": {"save": "Ctrl+C", "load": "Ctrl+V"},
}
GAME_TAG = "RETROHOME_GAME"     # environment variable that marks everything a game started


def emulator_of(label: str) -> str:
    """The emulator id behind the label Emulators.launch() gives."""
    if label.startswith("RetroArch"):
        return "retroarch"
    return next((e for e, spec in STANDALONE.items() if spec["name"] == label), "")


# ---------------------------------------------------------------- button combos
class Combos:
    """Watches which buttons are held and says when a combo is complete."""

    def __init__(self, combos):
        self.combos = {a: frozenset(b) for a, b in combos.items() if len(b) > 1}
        self.held = set()
        self.fired = None           # the combo that went off; nothing else does until it's let go

    def change(self, button, down):
        """-> the action this press completes, or None."""
        if not down:
            self.held.discard(button)
            if self.fired and not self.fired <= self.held:
                self.fired = None
            return None
        if button in self.held:
            return None
        self.held.add(button)
        if self.fired:
            return None
        done = [(len(b), a) for a, b in self.combos.items() if button in b and b <= self.held]
        if not done:
            return None
        action = max(done)[1]
        self.fired = self.combos[action]
        return action

    def reset(self):
        self.held.clear()
        self.fired = None


# ---------------------------------------------------------------- RetroArch
def retroarch_extra(emus, bios_dir: Path, popups=False) -> list:
    """Arguments that let RetroHome talk to RetroArch, without editing the player's retroarch.cfg.
    popups: RetroHome shows earned achievements itself, so RetroArch says so in its log and not on screen."""
    folder = settings_dir("retroarch", emus)
    have = read_ini(folder / "retroarch.cfg").get("", {}) if folder else {}

    def value(key):
        return have.get(key, "").strip('"')
    extra = {"network_cmd_enable": "true", "network_cmd_port": str(RETROARCH_PORT), "quit_press_twice": "false"}
    system = value("system_directory")
    if system in ("", "default") and bios_dir.is_dir():
        extra["system_directory"] = str(bios_dir)
    own = [k for k in (f"input_{name}_{kind}" for name in ("save_state", "load_state", "toggle_fast_forward",
                                                         "hold_fast_forward", "exit_emulator", "menu_toggle")
                       for kind in ("btn", "axis")) if value(k) not in ("", "nul")]
    pads = [k for k in ("input_menu_toggle_gamepad_combo", "input_quit_gamepad_combo") if value(k) not in ("", "0")]
    if own or pads:
        # RetroArch has these on the controller already (EmuDeck does that): each press would count twice.
        # Off for this game only: it must not write that into its settings when it closes.
        extra.update(dict.fromkeys(own, "nul"), **dict.fromkeys(pads, "0"), config_save_on_exit="false")
    if popups and value("cheevos_username"):
        extra.update(cheevos_visibility_unlock="false", cheevos_unlock_sound_enable="false",
                     config_save_on_exit="false")
    path = cache_dir() / "retroarch-extra.cfg"
    path.write_text("".join(f'{k} = "{v}"\n' for k, v in extra.items()), encoding="utf-8")
    return [f"--appendconfig={path}", *(["--verbose"] if popups else [])]


def tell_retroarch(command: str):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.sendto(command.encode(), ("127.0.0.1", RETROARCH_PORT))


# ---------------------------------------------------------------- windows that come and go
class _XError(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("display", ctypes.c_void_p), ("resource", ctypes.c_ulong),
                ("serial", ctypes.c_ulong), ("code", ctypes.c_ubyte), ("request", ctypes.c_ubyte),
                ("minor", ctypes.c_ubyte)]


@ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(_XError))
def _note_x_error(_, error):
    e = error.contents
    print(f"X error {e.code} on request {e.request}.{e.minor}, window {e.resource:#x}", flush=True)
    return 0


def survive_x_errors():
    """Using a window that has just gone is an X error, and Xlib's own answer to one is to end the program.
    With emulators opening and closing windows that must not be the end of RetroHome. Covers SDL, too."""
    if IS_LINUX:
        with contextlib.suppress(OSError, AttributeError):
            set_handler = ctypes.CDLL("libX11.so.6").XSetErrorHandler
            set_handler.restype, set_handler.argtypes = ctypes.c_void_p, (ctypes.c_void_p,)
            set_handler(ctypes.cast(_note_x_error, ctypes.c_void_p))


# ---------------------------------------------------------------- pressing keys
class _Attributes(ctypes.Structure):
    """Xlib's XWindowAttributes, as far as we need it."""
    _fields_ = [*((n, ctypes.c_int) for n in ("x", "y", "width", "height", "border", "depth")),
                ("visual", ctypes.c_void_p), ("root", ctypes.c_ulong),
                *((n, ctypes.c_int) for n in ("c_class", "bit_gravity", "win_gravity", "backing_store")),
                ("planes", ctypes.c_ulong), ("pixel", ctypes.c_ulong), ("save_under", ctypes.c_int),
                ("colormap", ctypes.c_ulong), ("map_installed", ctypes.c_int), ("map_state", ctypes.c_int)]


class _Configured(ctypes.Structure):
    """Xlib's XConfigureEvent."""
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
                ("display", ctypes.c_void_p), ("event", ctypes.c_ulong), ("window", ctypes.c_ulong),
                *((n, ctypes.c_int) for n in ("x", "y", "width", "height", "border")),
                ("above", ctypes.c_ulong), ("override", ctypes.c_int)]


class _XKeys:
    """Key presses through X11's XTEST, which is what every emulator window sits on in Gaming Mode."""
    NAMES = {"Ctrl": "Control_L", "Shift": "Shift_L", "Alt": "Alt_L"}

    def __init__(self):
        self.x = ctypes.CDLL("libX11.so.6")
        self.xtst = ctypes.CDLL("libXtst.so.6")
        self.x.XOpenDisplay.restype = ctypes.c_void_p
        self.x.XStringToKeysym.restype = ctypes.c_ulong
        self.x.XKeysymToKeycode.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
        self.x.XKeysymToKeycode.restype = ctypes.c_ubyte
        self.x.XFlush.argtypes = (ctypes.c_void_p,)
        self.xtst.XTestFakeKeyEvent.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong)
        self.display = self.x.XOpenDisplay(None)
        if not self.display:
            raise OSError("no X display")
        self.x.XDefaultRootWindow.restype = ctypes.c_ulong
        self.root = self.x.XDefaultRootWindow(ctypes.c_void_p(self.display))

    def key(self, name, down):
        name = self.NAMES.get(name, name if len(name) > 1 else name.lower())
        code = self.x.XKeysymToKeycode(self.display, self.x.XStringToKeysym(name.encode()))
        if code:
            self.xtst.XTestFakeKeyEvent(self.display, code, int(down), 0)
            self.x.XFlush(self.display)


    @contextlib.contextmanager
    def careful(self):
        """A window can vanish while we use it; Xlib's own answer to that is to end the program."""
        handler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(lambda *a: 0)
        set_handler = self.x.XSetErrorHandler
        set_handler.restype, set_handler.argtypes = ctypes.c_void_p, (ctypes.c_void_p,)
        old = set_handler(ctypes.cast(handler, ctypes.c_void_p))
        try:
            yield self.x, ctypes.c_void_p(self.display)
        finally:
            self.x.XSync(ctypes.c_void_p(self.display), 0)
            set_handler(old)

    def window(self):
        """The window that has the focus, or 0. When a window closes, the desktop behind it can get the focus:
        that isn't one."""
        win, revert = ctypes.c_ulong(), ctypes.c_int()
        self.x.XGetInputFocus(ctypes.c_void_p(self.display), ctypes.byref(win), ctypes.byref(revert))
        return win.value if win.value > 1 and win.value != self.root else 0

    def _look_up(self, win):
        """What X knows about a window, or None if it's gone."""
        with self.careful() as (x, d):
            about = (_Attributes * 2)()                 # twice: there are a few more fields after ours
            return about[0] if x.XGetWindowAttributes(d, ctypes.c_ulong(win), about) else None

    def visible(self, win) -> bool:
        """Is this window still there and shown?"""
        about = self._look_up(win)
        return about is not None and about.map_state != 0

    def size(self, win):
        """(width, height), or None if it's gone."""
        about = self._look_up(win)
        return (about.width, about.height) if about is not None else None

    def announce_size(self, win, size):
        """Tell the program that owns the window how big it is, as if it had just been resized. It takes a
        change to be noticed, so there's a wrong size first."""
        w, h = size
        with self.careful() as (x, d):
            for tall in (h + 1, h):
                e = (_Configured * 4)()                 # an XEvent has room for all kinds
                e[0] = _Configured(22, 0, 1, d, win, win, 0, 0, w, tall, 0, 0, 0)       # 22 = ConfigureNotify
                x.XSendEvent(d, ctypes.c_ulong(win), 0, ctypes.c_long(1 << 17), ctypes.byref(e))

    def focus(self, win):
        with self.careful() as (x, d):
            x.XSetInputFocus(d, ctypes.c_ulong(win), 2, ctypes.c_ulong(0))


class _WinKeys:
    CODES = {"Ctrl": 0x11, "Shift": 0x10, "Alt": 0x12, "Tab": 0x09, "Space": 0x20, "Escape": 0x1B,
             **{f"F{i}": 0x6F + i for i in range(1, 13)}}

    def key(self, name, down):
        vk = self.CODES.get(name) or ord(name.upper()[0])
        user32 = ctypes.windll.user32
        user32.keybd_event(vk, user32.MapVirtualKeyW(vk, 0), 0 if down else 2, 0)

    @staticmethod
    def window():
        get = ctypes.WinDLL("user32").GetForegroundWindow
        get.restype = ctypes.c_void_p
        return get() or 0

    @staticmethod
    def focus(win):
        ctypes.WinDLL("user32").SetForegroundWindow(ctypes.c_void_p(win))


_keys = None


def keys():
    """Something that can press keys, or None on a system where RetroHome can't."""
    global _keys
    if _keys is None:
        try:
            _keys = _WinKeys() if IS_WINDOWS else _XKeys() if IS_LINUX else False
        except (OSError, AttributeError):
            _keys = False
    return _keys or None


def press(combo: str, hold=0.09):
    """Press e.g. "Shift+F1" long enough for an emulator that looks once per frame."""
    k, names = keys(), combo.split("+")
    if not k:
        return
    for n in names:
        k.key(n, True)
    time.sleep(hold)
    for n in reversed(names):
        k.key(n, False)


def parse_key(value: str) -> str:
    """"Keyboard/Shift & Keyboard/F1" (PCSX2, DuckStation) -> "Shift+F1"; "" if it isn't a key."""
    parts = [p.strip() for p in value.split("&")]
    if not value or not all(p.startswith("Keyboard/") for p in parts):
        return ""
    return "+".join({"Control": "Ctrl"}.get(p[9:], p[9:]) for p in parts)


# ---------------------------------------------------------------- the emulator's processes
WRAPPERS = {"bash", "sh", "flatpak", "bwrap", "xdg-dbus-proxy", "cat"}      # around the emulator, not it


def _linux_processes(root: int, tag: str) -> list:
    """The process and everything it started, also what has since detached from it (by its tag)."""
    parents, tagged = {}, set()
    mark = f"{GAME_TAG}={tag}".encode()
    for entry in os.scandir("/proc"):
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            stat = Path(entry.path, "stat").read_text(errors="replace")
            parents[pid] = int(stat.rpartition(")")[2].split()[1])
            if tag and mark in Path(entry.path, "environ").read_bytes().split(b"\0"):
                tagged.add(pid)
        except (OSError, ValueError, IndexError):
            continue
    found = {root} | tagged
    grew = True
    while grew:
        more = {pid for pid, up in parents.items() if up in found} - found
        found |= more
        grew = bool(more)
    return sorted(found - {os.getpid(), 0, 1})


def _windows_processes(root: int) -> list:
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("pid", wintypes.DWORD),
                    ("heap", ctypes.POINTER(ctypes.c_ulong)), ("module", wintypes.DWORD),
                    ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG),
                    ("flags", wintypes.DWORD), ("exe", ctypes.c_char * 260)]
    k32 = ctypes.WinDLL("kernel32")
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = wintypes.HANDLE(k32.CreateToolhelp32Snapshot(2, 0))
    parents, e = {}, Entry()
    e.dwSize = ctypes.sizeof(Entry)
    more = k32.Process32First(snap, ctypes.byref(e))
    while more:
        parents[e.pid] = e.parent
        more = k32.Process32Next(snap, ctypes.byref(e))
    k32.CloseHandle(snap)
    found, grew = {root}, True
    while grew:
        new = {pid for pid, up in parents.items() if up in found} - found
        found |= new
        grew = bool(new)
    return sorted(found - {os.getpid(), 0, 4})


class Session:
    """The emulator that is running now."""

    def __init__(self, proc, label, emus, tag=""):
        self.proc, self.emu, self.tag = proc, emulator_of(label), tag
        self.frozen = []            # processes that are stopped
        self.fast = False
        self.quitting = False       # the player closed it from here: a quick exit is no crash
        self.window = 0             # the emulator's window, to hand the focus back to
        self._guard = None
        self._lock = threading.Lock()
        self.keys = self._find_keys(emus)

    def _find_keys(self, emus) -> dict:
        found = dict(DEFAULT_KEYS.get(self.emu, {}))
        if self.emu in HOTKEYS:
            name, wanted = HOTKEYS[self.emu]
            folder = settings_dir(self.emu, emus)
            section = read_ini(folder / name).get("Hotkeys", {}) if folder else {}
            if section:
                found = {a: k for a, setting in wanted.items() if (k := parse_key(section.get(setting, "")))}
        return found

    def can(self, action) -> bool:
        if action in ("menu", "quit"):
            return True
        if self.emu == "retroarch":
            return action in RETROARCH
        return action in self.keys and keys() is not None

    # ---- pause
    def processes(self):
        return _windows_processes(self.proc.pid) if IS_WINDOWS else _linux_processes(self.proc.pid, self.tag)

    @staticmethod
    def _each(pids, stop):
        if IS_WINDOWS:
            k32, nt = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
            k32.OpenProcess.restype = ctypes.c_void_p
            for pid in pids:
                h = ctypes.c_void_p(k32.OpenProcess(0x0800, False, pid))
                if h:
                    (nt.NtSuspendProcess if stop else nt.NtResumeProcess)(h)
                    k32.CloseHandle(h)
            return
        for pid in pids:
            try:
                os.kill(pid, signal.SIGSTOP if stop else signal.SIGCONT)
            except (ProcessLookupError, PermissionError):
                pass

    def freeze(self):
        with self._lock:
            if self.frozen or self.proc.poll() is not None:
                return
            self.window = keys().window() if keys() else 0
            self.frozen = self.processes()
            self._each(self.frozen, True)
        atexit.register(self.thaw)
        if not IS_WINDOWS:      # if RetroHome is killed meanwhile, someone has to wake the game up
            pids = " ".join(map(str, self.frozen))
            self._guard = subprocess.Popen(
                ["sh", "-c", f"while kill -0 {os.getpid()} 2>/dev/null; do sleep 1; done; kill -CONT {pids}"],
                env=system_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True)

    def thaw(self):
        with self._lock:
            pids, self.frozen = self.frozen, []
            if pids:
                self._each(pids, False)
        atexit.unregister(self.thaw)
        if self._guard:
            self._guard.kill()
            self._guard.wait()
            self._guard = None

    def window_gone(self) -> bool:
        """The emulator's window has closed, though the program may still be busy (EmuDeck uploads saves then)."""
        k = keys()
        if not self.window or not isinstance(k, _XKeys) or k.visible(self.window):
            return False
        other = k.window()              # it may have made itself another one, e.g. to go full screen
        if other and k.visible(other):
            self.window = other
            return False
        return True

    def refocus(self):
        """Give the emulator's window the focus back, where nothing else does."""
        if self.window and keys():
            keys().focus(self.window)

    # ---- actions
    def do(self, action, delay=0.0):
        """Save, load, fast-forward or quit, once the emulator's window has the focus again."""
        def work():
            if delay:
                time.sleep(delay / 2)
                self.refocus()
                time.sleep(delay / 2)
            if self.proc.poll() is not None:
                return
            if action == "quit":
                self._quit()
            elif self.emu == "retroarch":
                tell_retroarch(RETROARCH[action])
            elif self.keys.get(action):
                press(self.keys[action])
        if self.can(action):
            self.quitting = self.quitting or action == "quit"
            if action == "fast":
                self.fast = not self.fast
            threading.Thread(target=work, daemon=True).start()

    def _quit(self, patience=6.0):
        """Ask nicely first, so the emulator can write its save files."""
        self.thaw()
        if self.emu == "retroarch":
            tell_retroarch(RETROARCH["quit"])
            if self._gone(3.0):
                return
        if IS_WINDOWS:
            self._close_windows()
        else:
            for pid in self.processes():
                try:
                    if Path(f"/proc/{pid}/comm").read_text().strip() not in WRAPPERS:
                        os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass
        if self._gone(patience):
            return
        for pid in self.processes():
            try:
                os.kill(pid, signal.SIGTERM if IS_WINDOWS else signal.SIGKILL)      # on Windows: ends it at once
            except OSError:
                pass

    def _gone(self, secs):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                return True
            time.sleep(0.1)
        return False

    def _close_windows(self):
        from ctypes import wintypes
        user32, mine = ctypes.WinDLL("user32"), set(self.processes())

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in mine and user32.IsWindowVisible(hwnd):
                user32.PostMessageW(hwnd, 0x0010, 0, 0)
            return True
        user32.EnumWindows(each, 0)


# ---------------------------------------------------------------- a picture of the game
def picture():
    """What's on the emulator's window as (width, height, BGRX bytes), or None if it can't be had."""
    try:
        got = _windows_picture() if IS_WINDOWS else _x_picture() if IS_LINUX else None
    except (OSError, AttributeError, ValueError):
        return None
    if got and len(set(got[2][::4099])) > 3:        # an all-black picture means it couldn't really look
        return got
    return None


class _XImage(ctypes.Structure):
    _fields_ = [("width", ctypes.c_int), ("height", ctypes.c_int), ("xoffset", ctypes.c_int),
                ("format", ctypes.c_int), ("data", ctypes.c_void_p), ("byte_order", ctypes.c_int),
                ("bitmap_unit", ctypes.c_int), ("bitmap_bit_order", ctypes.c_int), ("bitmap_pad", ctypes.c_int),
                ("depth", ctypes.c_int), ("bytes_per_line", ctypes.c_int), ("bits_per_pixel", ctypes.c_int)]


def _x_picture():
    k = keys()
    win = k.window() if isinstance(k, _XKeys) else 0
    if not win:
        return None
    with k.careful() as (x, d):
        root, dims = ctypes.c_ulong(), [ctypes.c_int(), ctypes.c_int(), *(ctypes.c_uint() for _ in range(4))]
        if not x.XGetGeometry(d, ctypes.c_ulong(win), ctypes.byref(root), *(ctypes.byref(v) for v in dims)):
            return None
        w, h = dims[2].value, dims[3].value
        x.XGetImage.restype = ctypes.POINTER(_XImage)
        x.XGetImage.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_uint,
                                ctypes.c_uint, ctypes.c_ulong, ctypes.c_int)
        img = x.XGetImage(d, win, 0, 0, w, h, 0xFFFFFFFF, 2)
        if not img:
            return None
        im = img.contents
        data = ctypes.string_at(im.data, im.bytes_per_line * h) if im.bits_per_pixel == 32 else b""
        stride = im.bytes_per_line
        x.XFree(ctypes.c_void_p(im.data))
        x.XFree(img)
        return (stride // 4, h, data) if data else None


def _windows_picture():
    user32, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    for fn in (user32.GetDC, gdi.CreateCompatibleDC, gdi.CreateCompatibleBitmap, gdi.SelectObject):
        fn.restype = ctypes.c_void_p
    w, h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    screen = ctypes.c_void_p(user32.GetDC(None))
    mem = ctypes.c_void_p(gdi.CreateCompatibleDC(screen))
    bmp = ctypes.c_void_p(gdi.CreateCompatibleBitmap(screen, w, h))
    old = ctypes.c_void_p(gdi.SelectObject(mem, bmp))
    try:
        gdi.BitBlt(mem, 0, 0, w, h, screen, 0, 0, 0x00CC0020)
        gdi.SelectObject(mem, old)
        header = (ctypes.c_uint32 * 10)(40, w, 2 ** 32 - h, 1 | 32 << 16)       # top row first, 32 bits
        data = ctypes.create_string_buffer(w * h * 4)
        lines = gdi.GetDIBits(mem, bmp, 0, h, data, header, 0)
        return (w, h, data.raw) if lines else None
    finally:
        gdi.DeleteObject(bmp)
        gdi.DeleteDC(mem)
        user32.ReleaseDC(None, screen)


def clean_combos(saved) -> dict:
    """Combos from the settings file, with the standard one wherever there's none or it makes no sense."""
    out = {}
    for action, default in DEFAULT_COMBOS.items():
        got = (saved or {}).get(action)
        ok = isinstance(got, list) and all(isinstance(b, str) and re.fullmatch(r"\w+", b) for b in got) \
            and len(got) != 1
        out[action] = got if ok else default
    return out
