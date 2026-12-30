"""Every screen, driven with a controller the way a player would."""
import json
import sys
import time

import pytest

SIZES = {"deck": (1280, 800), "1080p": (1920, 1080), "1440p": (2560, 1440), "ultrawide": (3440, 1440),
         "4:3": (1024, 768), "small": (800, 500)}


def top_games(d):
    return [g.title for g in d.app.top.games]


@pytest.mark.parametrize("size", SIZES.values(), ids=SIZES)
def test_whole_app_at_every_screen_size(make_app, roms, size):
    d = make_app(roms, size=size)
    assert d.screen == "Home" and len(top_games(d)) == 4      # the unknown homebrew has no set
    d.press("right", "right", "left", "y")
    assert d.screen == "Achievements"
    d.settle()
    d.press("down", "y", "y", "y", "b", "select")
    assert d.screen == "LibraryGrid"
    d.press("right", "down", "x", "rb", "lb", "b", "start")
    assert d.screen == "Settings"
    d.press(*["down"] * 24, "b", "down", "a")
    assert d.screen == "Tracker"
    d.press("rb", "down", "rb", "rb", "b", "right", "a")
    assert d.screen == "NewSetsScreen"
    d.press("down", "a", "b", "b", "right", "a")
    assert d.screen == "Profile"
    d.settle()
    for _ in range(4):
        d.press("rb", "down", "up")
    d.press("b", "up", "up", "right", "a", "a")
    assert d.screen == "ConsoleList"
    d.settle()
    d.press("right", "left", "a")
    assert d.screen == "GameList"
    d.settle()
    d.press("down", "right", "left", "y", "y", "y", "x", "b", "b", "b")
    assert d.screen == "Home"


def test_only_games_with_achievements_until_switched_on(make_app, roms):
    d = make_app(roms)
    assert "Unknown Homebrew Thing" not in top_games(d)
    d.app.config["show_all_games"] = True
    d.step()
    assert "Unknown Homebrew Thing" in top_games(d)


def test_favourites_and_tabs(make_app, roms):
    d = make_app(roms)
    d.press("x")
    assert [c[0] for c in d.app.top.cats][:3] == ["home", "ralib", "favs"]
    d.press("x")
    assert "favs" not in [c[0] for c in d.app.top.cats]


def test_empty_library_offers_the_ra_library(make_app, tmp_path):
    (tmp_path / "roms" / "snes").mkdir(parents=True)
    d = make_app(tmp_path / "roms")
    assert [c[0] for c in d.app.top.cats] == ["home", "ralib"]
    d.press("a")
    assert d.screen == "ConsoleList"


def test_search_every_console(make_app, roms):
    d = make_app(roms)
    d.press("rb", "a")
    d.settle(until=lambda: d.app.top.consoles)
    d.press("y")
    assert d.screen == "Keyboard"
    d.app.top.value = "fire emb"
    d.press("start")
    top = d.app.top
    assert d.screen == "SearchResults"
    d.settle(until=lambda: top.done == len(top.consoles))
    assert [(g["Title"], g["_console"]["Name"]) for g in top.results] == [
        ("Fire Emblem | Fire Emblem: Rekka no Ken", "Game Boy Advance"),
        ("Fire Emblem: Monshou no Nazo", "SNES/Super Famicom")]


def launch_with(d, monkeypatch, *code):
    monkeypatch.setattr(d.app.emus, "resolve", lambda game, path=None: ([sys.executable, "-c", *code], "Fake emulator"))


def test_play_then_session_report(make_app, roms, web, monkeypatch):
    d = make_app(roms)
    launch_with(d, monkeypatch, "import time; time.sleep(0.4)")
    home = d.app.top
    home.idx = top_games(d).index("Chrono Trigger")
    d.settle(until=lambda: d.app.ra.progress.get(319))
    d.press("a")
    assert d.screen == "Playing" and not d.app.input.enabled
    web.unlocked = 7                               # two achievements while playing
    d.settle(until=lambda: d.screen == "Report")
    report = d.app.top
    d.settle(until=lambda: report.ready, secs=10)
    assert len(report.gained) == 2 and report.xp_after >= report.xp_before
    assert d.app.config.profile["history"]["snes/Chrono Trigger (USA).sfc"]["count"] == 1
    d.press("a", "a")
    assert d.app.input.enabled


def test_emulator_that_dies_straight_away_is_explained(make_app, roms, monkeypatch):
    d = make_app(roms)
    launch_with(d, monkeypatch, "import sys; print('error: no core'); sys.exit(127)")
    d.press("a")
    d.settle(until=lambda: d.screen == "Dialog")
    assert "127" in d.app.top.body and "no core" in d.app.top.body


def test_multi_disc_picker(make_app, roms, monkeypatch):
    d = make_app(roms)
    seen = []
    monkeypatch.setattr(d.app.emus, "launch", lambda g, p=None: seen.append(p) or (_ for _ in ()).throw(
        __import__("retrohome.emulators", fromlist=["x"]).LaunchError("stop here")))
    d.app.top.idx = top_games(d).index("Final Fantasy VII")
    d.press("a")
    assert d.screen == "DiscPicker"
    d.press("a")
    assert seen[0].suffix == ".m3u" and seen[0].read_text().count("(Disc") == 2


def test_level_up_and_award_celebrations(make_app, roms):
    d = make_app(roms)
    d.app.ra.events += [dict(kind="level", old=19, new=20),
                        dict(kind="award", award="mythic", title="Tetris", icon="", size=20)]
    d.step()
    assert d.screen == "Celebrate"
    d.settle(until=lambda: d.app.top.t > 0.7)
    d.press("a")
    d.step()
    assert d.screen == "Celebrate" and d.app.top.ev["award"] == "mythic"


def test_friend_starts_playing(make_app, roms):
    d = make_app(roms)
    f = d.app.friends
    d.settle(until=lambda: f.loaded)
    assert [x["user"] for x in f.playing] == ["Mia"]
    f.started.append(f.list[0])
    d.step()
    assert any("Mia started playing Chrono Trigger" in t[0] for t in d.app.toasts)


def test_first_run(make_app, roms):
    d = make_app(signed_in=None)
    d.app.start()
    d.step()
    assert d.screen == "Welcome"
    d.press("a")                                    # the EmuDeck folder is found by itself
    assert d.screen == "UserSelect"
    d.press("a")
    d.app.top.value = "Sam"
    d.press("start", "a")
    d.settle(until=lambda: d.screen == "RASetup")
    d.press("b")
    assert d.app.config["name"] == "Sam" and d.app.config["rom_dir"] == str(roms)


def test_pin(make_app, roms):
    from retrohome.accounts import hash_pin
    d = make_app(roms, signed_in=False)
    d.app.config.profile["pin"] = hash_pin("1234")
    d.press("start", "a")
    assert d.screen == "UserSelect"
    for typed, screen in (("9999", "UserSelect"), ("1234", "Home")):
        d.press("a")
        d.app.top.value = typed
        d.press("start")
        assert d.screen == screen


def test_sign_in_to_retroachievements(make_app, roms, web):
    d = make_app(roms, signed_in=False)
    d.press("down", "a")
    assert d.screen == "RASetup"
    top = d.app.top
    top.user, top.key = "Sam", "k" * 32
    top._verify()
    d.settle(until=lambda: d.app.ra.prog)
    assert d.app.config["ra_user"] == "Sam" and d.screen == "Home"


def test_wrong_key_is_explained(make_app, roms, web):
    from retrohome.net import HttpError
    d = make_app(roms, signed_in=False)
    web.fail["API_GetUserProfile"] = HttpError(401)
    d.press("down", "a")
    top = d.app.top
    top.user, top.key = "Sam", "bad"
    top._verify()
    d.settle(until=lambda: not top.busy)
    assert "rejected" in top.status and not d.app.config["ra_user"]


def test_offline(make_app, roms, web):
    web.fail[""] = OSError("no network")
    d = make_app(roms)
    assert d.screen == "Home" and "reach" in d.app.ra.error
    d.press("down", "a", "b", "right", "a", "b")


def test_window_sizes(make_app, roms):
    d = make_app(roms)
    d.app.step_window_size(1)
    assert d.app.window_size() == (1440, 900)
    d.app.toggle_fullscreen()
    d.step()
    d.app.toggle_fullscreen()
    assert d.app.window_size() == (1440, 900)
    assert json.loads(d.app.config.path.read_text())["window_size"] == [1440, 900]


def test_update_prompt(make_app, roms, web):
    d = make_app(roms)
    web.release = {"tag_name": "v9.0.0", "body": "## x\n- One **big** thing\n" * 20, "assets": [
        {"name": n, "browser_download_url": "u", "size": 5} for n in ("RetroHome-Windows.zip", "RetroHome-Linux.tar.gz")]}
    from retrohome.ui.screens.update import check_for_updates
    check_for_updates(d.app)
    d.settle(until=lambda: d.screen == "UpdatePrompt")
    d.press("down", "right", "right", "a")
    assert d.app.config["skipped_update"] == "9.0.0"


def test_browser_tries_other_graphics_setups(make_app, roms, monkeypatch):
    """Steam Deck Gaming Mode: exit code -6 until a setup works, and that one is remembered."""
    from retrohome.ui.screens import ralib
    monkeypatch.setattr(ralib, "browser_available", lambda: True)
    host = sys.modules[ralib.open_browser.__module__]
    monkeypatch.setattr(host, "browser_available", lambda: True)
    d = make_app(roms)
    tried = []

    class Proc:
        def __init__(self, mode):
            self.mode, self.code = mode, None if mode == "software" else -6

        def poll(self):
            return self.code

        def kill(self):
            self.code = 0
        terminate = kill
    monkeypatch.setattr(host, "_launch_browser", lambda app, cmd, mode: tried.append(mode) or Proc(mode))
    ralib.open_browser(d.app, {"ID": 319, "Title": "Chrono Trigger"}, "snes", "SNES")
    scr = d.app.top
    d.settle(until=lambda: len(tried) == 3)
    assert tried == ["normal", "no-gpu", "software"]
    scr.ready_flag.write_text("ready")
    scr.started -= 10
    d.settle(until=lambda: host.saved_mode(d.app) == "software")
    scr.report.write_text(json.dumps([{"status": "ok", "files": ["a"], "message": "Added 1 file(s) to snes"}]))
    scr.proc.code = 0
    d.settle(until=lambda: d.screen == "Home")
    assert any("Added 1 file" in t[0] for t in d.app.toasts)


def test_every_action_on_every_screen_is_safe(make_app, roms):
    """Mash every button on the main screens: nothing may crash."""
    from retrohome.ui.screens import achievements, library_grid, newsets, profile, ralib, settings, tracker, users
    d = make_app(roms)
    d.app.quit = lambda: None
    home = d.app.stack[:]
    makers = [lambda: achievements.Achievements(d.app, ra_id=319), lambda: library_grid.LibraryGrid(d.app),
              lambda: newsets.NewSetsScreen(d.app), lambda: profile.Profile(d.app), lambda: ralib.ConsoleList(d.app),
              lambda: tracker.Tracker(d.app), lambda: users.UserSelect(d.app, switching=True),
              lambda: settings.Settings(d.app), lambda: users.ManageUser(d.app, d.app.config.active_id)]
    for make in makers:
        for a in ("up", "left", "right", "lb", "rb", "down", "x", "y", "select", "start", "b"):
            d.app.stack = [*home, make()]
            d.step()
            d.press("down", a)
    time.sleep(0.05)
    d.step()
