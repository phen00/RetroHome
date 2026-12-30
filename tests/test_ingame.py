"""Combos, pausing a real process, telling emulators what to do, and the in-game menu."""
import os
import signal
import socket
import subprocess
import sys
import time

import pygame
import pytest

from retrohome import controls, ingame
from retrohome.emulators import Emulators

linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="looks at /proc")
SLEEPER = "import subprocess, sys, time\nsubprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\ntime.sleep(60)"


def wait(until, secs=8.0):
    end = time.time() + secs
    while time.time() < end:
        if until():
            return
        time.sleep(0.03)
    raise AssertionError("timed out")


def states(pids):
    return {open(f"/proc/{p}/stat").read().rpartition(")")[2].split()[0] for p in pids}


def game_process(tag="t1"):
    return subprocess.Popen([sys.executable, "-c", SLEEPER], env={**os.environ, ingame.GAME_TAG: tag})


def test_combos_fire_once_in_any_order_and_prefer_the_longer_one():
    c = ingame.Combos({**ingame.DEFAULT_COMBOS, "fast": ["select", "rb", "lb"]})
    assert c.change("rs", True) is None and c.change("ls", True) == "menu"
    assert c.change("ls", True) is None                     # still held
    assert c.change("ls", False) is None and c.change("rs", False) is None
    c.change("select", True)
    assert c.change("rb", True) == "save"
    assert c.change("lb", True) is None                     # not until the first is let go
    c.reset()
    c.change("lb", True), c.change("rb", True)
    assert c.change("select", True) == "fast"


def test_broken_combo_settings_fall_back():
    got = ingame.clean_combos({"menu": ["a"], "save": "x", "load": [], "quit": ["a", "b"], "fast": [1, 2]})
    assert got == {**ingame.DEFAULT_COMBOS, "load": [], "quit": ["a", "b"]}


@linux
def test_pause_reaches_everything_the_game_started_and_nothing_else(tmp_path):
    proc = game_process()
    bystander = subprocess.Popen(["sleep", "60"])
    s = ingame.Session(proc, "PCSX2", Emulators(tmp_path), "t1")
    try:
        wait(lambda: len(s.processes()) == 2)
        s.freeze()
        wait(lambda: states(s.frozen) == {"T"})
        assert len(s.frozen) == 2 and states([bystander.pid]) == {"S"} and os.getpid() not in s.frozen
        pids = s.frozen
        s.thaw()
        wait(lambda: states(pids) == {"S"})
        s.do("quit")
        assert proc.wait(10) == -signal.SIGTERM
    finally:
        bystander.kill()
        s.thaw()
        proc.kill()


@linux
def test_a_game_wakes_up_if_retrohome_dies_while_it_is_paused(tmp_path):
    proc = game_process("t2")
    code = ("import sys, time, types\nfrom pathlib import Path\nfrom retrohome import ingame\n"
            "from retrohome.emulators import Emulators\n"
            f"p = types.SimpleNamespace(pid={proc.pid}, poll=lambda: None)\n"
            f"s = ingame.Session(p, 'PCSX2', Emulators(Path({str(tmp_path)!r})), 't2')\n"
            "s.freeze()\nprint('frozen', flush=True)\ntime.sleep(60)")
    other = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    try:
        while "frozen" not in other.stdout.readline():
            pass
        wait(lambda: states([proc.pid]) == {"T"})
        other.kill()
        other.wait()
        wait(lambda: states([proc.pid]) == {"S"})
    finally:
        other.kill()
        os.kill(proc.pid, signal.SIGCONT)
        proc.kill()


def test_retroarch_gets_network_commands(tmp_path, monkeypatch):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as ra:
        ra.bind(("127.0.0.1", 0))
        ra.settimeout(5)
        monkeypatch.setattr(ingame, "RETROARCH_PORT", ra.getsockname()[1])
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            s = ingame.Session(proc, "RetroArch · snes9x", Emulators(tmp_path))
            assert all(s.can(a) for a in ingame.ACTIONS)
            s.do("save")
            assert ra.recv(100) == b"SAVE_STATE"
            s.do("fast")
            assert ra.recv(100) == b"FAST_FORWARD" and s.fast
        finally:
            proc.kill()


def retroarch(tmp_path, monkeypatch, text):
    folder = tmp_path / "ra"
    folder.mkdir()
    (folder / "retroarch.cfg").write_text(text)
    monkeypatch.setattr(ingame, "settings_dir", lambda *a: folder)
    arg, = ingame.retroarch_extra(None, tmp_path)
    return open(arg.partition("=")[2]).read()


def test_retroarch_own_combos_are_off_only_while_retrohome_runs_it(tmp_path, monkeypatch):
    extra = retroarch(tmp_path, monkeypatch, 'input_save_state_btn = "5"\ninput_load_state_btn = "nul"\n'
                                             'input_menu_toggle_gamepad_combo = "2"\nsystem_directory = "/my/bios"\n')
    assert 'input_save_state_btn = "nul"' in extra and 'input_menu_toggle_gamepad_combo = "0"' in extra
    assert 'config_save_on_exit = "false"' in extra         # so its own settings file keeps them
    assert "input_load_state_btn" not in extra and "system_directory" not in extra


def test_a_plain_retroarch_keeps_saving_its_settings(tmp_path, monkeypatch):
    extra = retroarch(tmp_path, monkeypatch, 'input_save_state_btn = "nul"\n')
    assert "config_save_on_exit" not in extra and f'system_directory = "{tmp_path}"' in extra


def test_keys_come_from_the_emulators_own_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(ingame, "settings_dir", lambda *a: tmp_path)
    ini = "[Hotkeys]\nSaveStateToSlot = Keyboard/Shift & Keyboard/F5\nLoadStateFromSlot = SDL-0/Back & SDL-0/LeftShoulder\n"
    (tmp_path / "PCSX2.ini").write_text(ini)
    monkeypatch.setattr(ingame, "keys", lambda: object())
    s = ingame.Session(None, "PCSX2", None)
    assert s.keys == {"save": "Shift+F5"}
    assert s.can("save") and not s.can("load") and not s.can("fast")    # it does those on the pad itself


# ---------------------------------------------------------------- in the app
def pad(d, button, down=True):
    d.app.handle_event(pygame.event.Event(pygame.CONTROLLERBUTTONDOWN if down else pygame.CONTROLLERBUTTONUP,
                                          button=button, instance_id=0))
    d.step()


def both_sticks(d):
    for down in (True, False):
        for b in (pygame.CONTROLLER_BUTTON_LEFTSTICK, pygame.CONTROLLER_BUTTON_RIGHTSTICK):
            pad(d, b, down)


@linux
def test_the_in_game_menu(make_app, roms, tmp_path):
    d = make_app(roms)
    app = d.app
    tool = roms.parent / "tools" / "launchers"
    tool.mkdir(parents=True)
    (tool / "pcsx2.sh").write_text(f"exec {sys.executable} -c 'import time; time.sleep(60)'\n")
    app.emus.reload()
    game = next(g for g in app.library.all if g.system.folder == "snes" and g.ra_game_id)
    app.emus.overrides["systems"] = {"snes": "pcsx2"}
    app.launch(game)
    d.step()
    assert d.screen == "Playing"
    playing = app.playing
    try:
        both_sticks(d)
        assert d.screen == "Overlay" and states(playing.emulator.frozen) == {"T"}
        d.settle(secs=1)
        assert [i[1] for i in app.top.items][:1] == ["Resume"]
        d.press("start")
        assert d.screen == "Overlay"                        # no quick menu while a game waits
        app.top.sel = next(i for i, x in enumerate(app.top.items) if x[1] == "Achievements")
        d.press("a")
        assert d.screen == "Achievements"
        d.press("a")                                        # "play" does nothing here
        assert app.playing is playing
        d.press("b")
        both_sticks(d)
        assert d.screen == "Playing" and not playing.emulator.frozen
        assert states([playing.proc.pid]) == {"S"}
        pad(d, pygame.CONTROLLER_BUTTON_BACK)
        pad(d, pygame.CONTROLLER_BUTTON_START)
        assert d.screen == "Overlay" and app.top.items[app.top.sel][1] == "Quit game"
        d.press("a")
        d.settle(until=lambda: app.playing is None, secs=12)
        assert not app._hidden and d.screen in ("Home", "Report")
        assert app.input.enabled
    finally:
        playing.emulator.thaw()
        playing.proc.kill()


@linux
def test_there_is_always_something_on_screen(make_app, roms, monkeypatch):
    """In Game Mode, no window at all means the Steam library shows. RetroHome hides while you play on after
    using the menu, so it has to be back before the emulator's program has ended."""
    from retrohome.ui import app as app_mod
    d = make_app(roms)
    app = d.app
    monkeypatch.setattr(app_mod, "in_gaming_mode", lambda: True)
    drawn = []

    def render(dt):
        drawn.append(app.t)
        app._leaving = None
    monkeypatch.setattr(app, "render", render)
    monkeypatch.setattr(ingame, "picture", lambda: None)
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    monkeypatch.setattr(app.emus, "launch", lambda *a, **k: (proc, "PCSX2", ["x"]))
    monkeypatch.setattr(ingame.Session, "freeze", lambda self: None)
    gone = []
    monkeypatch.setattr(ingame.Session, "window_gone", lambda self: bool(gone))
    monkeypatch.setattr(ingame.Session, "_quit", lambda self: None)
    try:
        app.launch(next(g for g in app.library.all if not g.discs))

        def frames(secs):
            for _ in range(round(secs * 20)):
                app.frame(0.05)
        frames(1)
        assert drawn
        frames(4)
        drawn.clear()
        frames(3)
        assert not drawn                                    # nobody sees it, and it could hold up the combos
        app.playing.on_combo("menu")
        frames(1)
        assert drawn and d.screen == "Overlay"
        app.top.resume()
        frames(2)
        assert app._hidden
        gone.append(1)                                      # its window closes, its script goes on
        drawn.clear()
        frames(1)
        assert not app._hidden and drawn and app.playing
        gone.clear()
        app.playing.on_combo("menu")
        app.playing.close_menu("quit")
        drawn.clear()
        frames(1)
        assert not app._hidden and drawn and app.playing.emulator.quitting
        app.playing.on_combo("menu")
        assert d.screen == "Playing"                        # too late for the menu
    finally:
        proc.kill()
        proc.wait()
    d.settle(until=lambda: app.playing is None)


XCHECK = """
import ctypes, os, subprocess, sys, time
from retrohome import ingame
ingame.survive_x_errors()
k = ingame._XKeys()
x, d = k.x, ctypes.c_void_p(k.display)
x.XMapWindow(d, ctypes.c_ulong(0x3fffff)); x.XSync(d, 0)
print("still here")
x.XCreateSimpleWindow.restype = ctypes.c_ulong
win = x.XCreateSimpleWindow(d, ctypes.c_ulong(k.root), 0, 0, 300, 200, 0, 0, 0)
shown = [k.visible(win)]
x.XMapWindow(d, ctypes.c_ulong(win)); x.XSync(d, 0)
shown.append(k.visible(win))
k.focus(win); assert k.window() == win
class P:
    pid = 1
s = ingame.Session(P, "", None)
s.window = win
shown.append(s.window_gone())
size = k.size(win)
x.XSelectInput(d, ctypes.c_ulong(win), ctypes.c_long(1 << 17)); x.XSync(d, 1)
k.announce_size(win, (640, 400))
told = []
while x.XPending(d):
    e = (ingame._Configured * 4)()
    x.XNextEvent(d, e)
    told.append((e[0].type, e[0].width, e[0].height))
print(size, told)
x.XDestroyWindow(d, ctypes.c_ulong(win)); x.XSync(d, 0)
shown += [k.visible(win), s.window_gone()]
print(shown)
"""


@pytest.mark.skipif(not (sys.platform.startswith("linux") and os.environ.get("DISPLAY")), reason="needs X")
def test_windows_that_come_and_go():
    out = subprocess.run([sys.executable, "-c", XCHECK], capture_output=True, text=True, timeout=30,
                         cwd=os.path.dirname(os.path.dirname(__file__)))
    if "no X display" in out.stderr or "cannot open shared object" in out.stderr:
        pytest.skip("no X here")
    assert "X error 3" in out.stdout and "still here" in out.stdout, out.stderr
    assert "[False, True, False, False, True]" in out.stdout
    assert "(300, 200) [(22, 640, 401), (22, 640, 400)]" in out.stdout, out.stdout


def test_the_window_is_not_as_big_as_sdl_thinks(make_app, roms, monkeypatch):
    from retrohome.ui import app as app_mod
    app = make_app(roms).app
    told, real = [], [(640, 400)]

    class Keys:
        def size(self, win):
            return real[0]

        def announce_size(self, win, size):
            told.append(size)
    monkeypatch.setattr(ingame, "keys", Keys)
    monkeypatch.setattr(app_mod, "window_handle", lambda: 5)

    def look():
        app._next_size_check = 0
        app._watch_size()
        return len(told)
    assert look() == 0                                      # only in Game Mode
    monkeypatch.setattr(app_mod, "in_gaming_mode", lambda: True)
    assert look() == 1 and told == [(640, 400)]
    real[0] = app.window_size()
    assert look() == 1
    real[0] = None                                          # the window is gone
    assert look() == 1


def test_combos_on_a_pad_without_a_layout(make_app, roms):
    app = make_app(roms).app
    app.input.joysticks[7] = object()
    press = [app.input.pressed(pygame.event.Event(pygame.JOYBUTTONDOWN, button=b, instance_id=i))
             for b, i in ((9, 7), (10, 7), (15, 7), (9, 8))]
    app.input.joysticks.pop(7)
    assert press == [("ls", True), ("rs", True), None, None]


@linux
def test_the_emulator_dying_closes_the_menu_too(make_app, roms):
    d = make_app(roms)
    tool = roms.parent / "tools" / "launchers"
    tool.mkdir(parents=True)
    (tool / "pcsx2.sh").write_text("exec sleep 60\n")
    d.app.emus.reload()
    d.app.emus.overrides["systems"] = {"snes": "pcsx2"}
    d.app.launch(next(g for g in d.app.library.all if g.system.folder == "snes"))
    d.step()
    both_sticks(d)
    assert d.screen == "Overlay"
    d.app.playing.proc.kill()
    d.settle(until=lambda: d.app.playing is None)
    assert "Overlay" not in [type(x).__name__ for x in d.app.stack]


def test_changing_a_combo(make_app, roms):
    from retrohome.ui.screens.emulators import ComboSettings
    d = make_app(roms)
    d.app.push(ComboSettings(d.app))
    d.press("down", "a")                                    # save state
    for down in (True, False):
        for b in (pygame.CONTROLLER_BUTTON_BACK, pygame.CONTROLLER_BUTTON_LEFTSHOULDER):
            pad(d, b, down)
    combos = ingame.clean_combos(d.app.config["combos"])
    assert combos["save"] == ["select", "lb"] and combos["load"] == []      # load had that one
    d.press("x")
    assert ingame.clean_combos(d.app.config["combos"])["save"] == []


# ---------------------------------------------------------------- the shared layout
def test_ini_edit_keeps_everything_else():
    old = "; mine\n[UI]\nTheme = dark\n\n[Pad1]\nType = None\nCross = SDL-0/B\nCross = Keyboard/K\n\n[Other]\nx = 1\n"
    new = controls.edit_ini(old, {"Pad1": {"Cross": "SDL-0/A", "Circle": "SDL-0/B"}, "New": {"y": "2"}})
    assert new == ("; mine\n[UI]\nTheme = dark\n\n[Pad1]\nType = None\nCross = SDL-0/A\nCircle = SDL-0/B\n\n"
                   "[Other]\nx = 1\n\n[New]\ny = 2\n")


@pytest.mark.parametrize("emu", controls.LAYOUTS)
def test_buttons_can_be_undone_exactly(emu, tmp_path, monkeypatch):
    folder = tmp_path / "settings"
    folder.mkdir()
    monkeypatch.setattr(controls, "settings_dir", lambda *a: folder)
    main = {"dolphin": "GCPadNew.ini", "pcsx2": "PCSX2.ini", "duckstation": "settings.ini"}[emu]
    (folder / main).write_bytes("[Pad1]\nCross = Keyboard/K\n[Caf\u00e9]\na = 1\n".encode())
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    c = controls.Controls(None, tmp_path)
    assert c.apply(emu, ["My Pad"]) and c.applied(emu)
    assert "SDL" in (folder / main).read_text(encoding="utf-8")
    c.apply(emu)                                            # twice must not make our own files the backup
    assert c.undo(emu) and not c.applied(emu)
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


def test_nintendo_letters_leave_the_players_own_remaps_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(controls, "settings_dir", lambda *a: tmp_path)
    own = tmp_path / "config/remaps/mGBA/mGBA.rmp"
    own.parent.mkdir(parents=True)
    own.write_text("mine")
    controls.set_nintendo_letters(None, True)
    assert 'btn_a = "0"' in (tmp_path / "config/remaps/Snes9x/Snes9x.rmp").read_text()
    controls.set_nintendo_letters(None, False)
    assert own.read_text() == "mine" and not (tmp_path / "config/remaps/Snes9x/Snes9x.rmp").exists()
