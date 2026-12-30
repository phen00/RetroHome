"""Achievement pop-ups: noticing them, drawing them, and the real little window."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pygame
import pytest

from retrohome import popup, unlocks
from retrohome.emulators import emulator_log

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Running:
    pid, returncode = os.getpid(), None

    def poll(self):
        return self.returncode


def playing(d, monkeypatch, label="RetroArch · snes9x"):
    """Start Chrono Trigger in an emulator that isn't really there."""
    proc = Running()
    monkeypatch.setattr(d.app.emus, "launch", lambda *a, **k: (proc, label, ["emu"]))
    emulator_log().write_text("")
    d.app.launch(next(g for g in d.app.library.all if g.ra_game_id == 319))
    d.settle(until=lambda: d.app.ra.progress.get(319) and d.app.playing.unlocks.known is not None)
    return proc


def later(d, secs):
    d.app.t += secs
    d.step()


def test_retroarchs_log_shows_them_at_once(make_app, roms, popups, monkeypatch):
    d = make_app(roms)
    proc = playing(d, monkeypatch)
    with emulator_log().open("a") as f:
        f.write("[INFO] [RCHEEVOS]: Awarding achievement 7: Achievement 7 (Do")
        f.flush()
        later(d, 1)
        assert not popups                                   # half a line so far
        f.write(" the thing)\n[INFO] [RCHEEVOS]: Awarding achievement 99999: Not from this game\n")
    later(d, 1)
    d.settle(until=lambda: popups)
    assert popups[0]["title"] == "Achievement 7" and popups[0]["description"] == "Do the thing number 7"
    assert popups[0]["percent"] == pytest.approx(100 * (5000 // 7) / 41250)
    assert Path(popups[0]["badge"]).read_bytes()[:4] == b"\x89PNG"
    later(d, 1)
    proc.returncode = 0
    d.settle(until=lambda: d.app.playing is None)
    assert len(popups) == 2 and popups[1] == "closed"


def test_other_emulators_are_noticed_through_the_site_and_only_new_ones(make_app, roms, popups, web, monkeypatch):
    d = make_app(roms)
    playing(d, monkeypatch, "PCSX2")
    web.unlocked = 6
    later(d, unlocks.ASK_EVERY + 1)
    d.settle(until=lambda: popups)
    assert [p["title"] for p in popups] == ["Achievement 6"]
    later(d, unlocks.ASK_EVERY + 1)
    d.settle()
    assert len(popups) == 1


def test_no_popups_when_switched_off(make_app, roms, popups, monkeypatch):
    d = make_app(roms, achievement_popups=False)
    monkeypatch.setattr(d.app.emus, "launch", lambda *a, **k: (Running(), "PCSX2", ["emu"]))
    d.app.launch(next(g for g in d.app.library.all if g.ra_game_id == 319))
    assert d.app.playing.unlocks is None


def test_retroarch_keeps_quiet_only_when_we_speak(tmp_path, monkeypatch):
    from retrohome import ingame
    (tmp_path / "retroarch.cfg").write_text('cheevos_username = "Tester"\n')
    monkeypatch.setattr(ingame, "settings_dir", lambda *a: tmp_path)
    arg, verbose = ingame.retroarch_extra(None, tmp_path, popups=True)
    text = Path(arg.partition("=")[2]).read_text()
    assert verbose == "--verbose" and 'cheevos_visibility_unlock = "false"' in text
    assert 'config_save_on_exit = "false"' in text
    arg, = ingame.retroarch_extra(None, tmp_path)
    assert "cheevos" not in Path(arg.partition("=")[2]).read_text()


@pytest.mark.parametrize("percent, words", [(None, ""), (3.456, "Rare. 3.5% of players have this"),
                                            (71.6, "72% of players have this")])
def test_every_moment_can_be_drawn(percent, words):
    pygame.display.init()
    pygame.font.init()
    pygame.display.set_mode((64, 64))
    assert popup.percent_text(percent) == words
    item = {"title": "A" * 200, "description": "word " * 80, "percent": percent}
    empty = [not popup.draw(item, None, i * popup.LENGTH / 60).real.get_bounding_rect().w for i in range(61)]
    assert empty[0] and empty[-1] and not any(empty[2:-2])


def test_every_sound_is_there():
    for name in (n for n in popup.SOUNDS if n not in ("", "own")):
        for rare in ("", "-rare"):
            assert (Path(ROOT) / "assets" / "sounds" / f"{name}{rare}.ogg").read_bytes()[:4] == b"OggS"


def test_your_own_sound():
    from retrohome.paths import config_dir
    assert popup.own_sound() is None
    (config_dir() / "achievement.mp3").write_bytes(b"x")
    assert popup.own_sound(rare=True).name == "achievement.mp3"
    (config_dir() / "achievement-rare.wav").write_bytes(b"x")
    assert popup.own_sound(rare=True).name == "achievement-rare.wav" and popup.own_sound().suffix == ".mp3"


@pytest.mark.skipif(not (sys.platform == "win32" or os.environ.get("DISPLAY")), reason="needs a screen")
def test_the_real_window(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "SDL_VIDEODRIVER"}
    p = subprocess.Popen([sys.executable, "-m", "retrohome.popup"], cwd=ROOT, env=env, stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    start = time.time()
    out, err = p.communicate(json.dumps({"title": "Hello", "description": "World", "percent": 5}) + "\nnonsense\n",
                             timeout=60)
    assert p.returncode == 0 and "ready" in out and "Traceback" not in err, err
    assert time.time() - start > popup.LENGTH
