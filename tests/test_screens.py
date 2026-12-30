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
    assert d.screen == "QuickMenu"
    d.press("up", "down", "b", "down", "down", "a")
    assert d.screen == "Tracker"
    d.press("rb", "down", "rb", "rb", "b", "right", "a")
    assert d.screen == "NewSetsScreen"
    d.press("down", "a", "b", "b", "right", "a")
    assert d.screen == "Profile"
    d.settle()
    for _ in range(4):
        d.press("rb", "down", "up")
    d.press("b", "up", "up", "up", "right", "right", "a")
    assert d.screen == "Store"
    d.settle()
    d.press("right", "left", "a")
    assert d.screen == "GamePage"
    d.settle()
    d.press("down", "right", "a")
    assert d.screen == "PictureViewer"
    d.press("right", "b", "down", "right", "down", "b", "b", "down", "a")       # on to the shelf of consoles
    assert d.screen == "GameList"
    d.settle()
    d.press("down", "right", "left", "y", "y", "y", "rb", "lb", "b", "b")
    assert d.screen == "Home"


def test_top_bar(make_app, roms):
    d = make_app(roms)
    home = d.app.top
    d.press("up", *["right"] * (len(home.cats) - 1))
    assert home.focus == "tabs"
    d.press("right", "a")                           # past the last console: your profile
    assert d.screen == "Profile"
    d.press("b")
    home.focus, home.bar_i = "tabs", 0
    d.press("up", "right", "right", "a")
    assert d.screen == "Settings"
    d.press("b", "left", "left", "left")
    assert home.focus == "tabs"                     # and back to the consoles
    d.press("down", "select")                       # from any tab, Get games too
    assert home.door == "ralib" and d.screen == "LibraryGrid"


def test_down_goes_into_the_games_page(make_app, roms, monkeypatch):
    d = make_app(roms)
    home, app = d.app.top, d.app
    played = []
    monkeypatch.setattr(app, "launch", lambda g, disc_path=None: played.append(g))
    game = home.cur_game()
    d.press("a")                                    # on the tile
    d.press("down", "a")                            # on Play
    assert home.focus == "game" and played == [game, game]
    d.press("right", "a")
    assert app.config.is_fav(game.id)
    d.press("right", "a")
    assert d.screen == "Achievements"
    d.press("b", "down")
    assert home.focus == "cards"
    d.press("up", "up")
    assert home.focus == "row"
    home.idx = len(home.games)                      # the library tile has no buttons
    d.press("down")
    assert home.focus == "cards"


def test_game_logo(make_app, roms, web, monkeypatch):
    """Its own logo when there is one, and only if it can be read over the art."""
    import pygame

    from retrohome.ui.screens import home_panels
    pygame.display.init()
    pygame.display.set_mode((64, 64))
    logo = pygame.Surface((200, 80), pygame.SRCALPHA)
    pygame.draw.rect(logo, (240, 200, 90), (50, 20, 100, 40))
    assert home_panels._trim_logo(logo).get_width() == pytest.approx(home_panels.LOGO[1] * 100 / 40, abs=2)
    pygame.draw.rect(logo, (5, 5, 5), (50, 20, 100, 40))
    assert home_panels._trim_logo(logo).get_width() <= 1            # black letters
    logo.fill((90, 90, 90))
    assert home_panels._trim_logo(logo).get_width() <= 1            # not see-through: a photo
    d = make_app(roms)
    game, art = d.app.top.cur_game(), d.app.artwork
    folder = roms.parent / "tools" / "downloaded_media" / game.system.folder / "marquees"
    folder.mkdir(parents=True)
    (folder / f"{game.file_name}.png").write_bytes(b"x")
    art.logos.clear()
    art.own.clear()
    assert art.logo(game).parent == folder


def test_backgrounds_show_the_game_not_its_title_screen(make_app, roms):
    d = make_app(roms)
    d.settle(secs=2)
    game, art = d.app.top.cur_game(), d.app.artwork
    d.settle(until=lambda: art.screenshots(game))
    assert all(p.stem.endswith(("__lr0", "__ra0")) for p in art.screenshots(game))


def test_search_from_the_top_bar(make_app, roms):
    d = make_app(roms)
    home = d.app.top
    home.focus, home.bar_i = "bar", 1
    d.press("a")
    d.settle(until=lambda: d.screen == "Keyboard")
    d.press("select", "b")
    assert d.screen == "Home"


def test_quick_menu(make_app, roms):
    d = make_app(roms)
    d.press("y", "guide")                           # over another screen, with the Xbox / PS button
    assert d.screen == "QuickMenu"
    menu = d.app.top
    labels = [name for _, name, _ in menu.items]
    menu.sel = labels.index("Settings")
    d.press("a")
    assert [type(x).__name__ for x in d.app.stack] == ["Home", "Settings"]
    d.press("start")
    d.app.top.sel = 0
    d.press("a")
    assert d.screen == "Home"
    d.press("start")
    d.app.top.sel = len(d.app.top.items) - 1
    d.press("a")
    assert d.screen == "Dialog" and "Quit" in d.app.top.title


def test_settings(make_app, roms):
    d = make_app(roms)
    from retrohome.ui import gfx
    from retrohome.ui.screens.settings import Settings
    d.app.push(Settings(d.app))
    top = d.app.top
    for i in range(len(top.categories)):            # every category can be drawn
        top._show(i)
        d.step()

    def choose(category, label):
        top._show([c[0] for c in top.categories].index(category))
        top.inside, top.sel = True, [r.label for r in top.rows].index(label)
        d.press("a")
    choose("Screen and sound", "Animations")
    assert d.app.config["animations"] is False
    choose("Screen and sound", "Highlight colour")
    d.step()
    assert d.app.config["accent"] == "green" and gfx.accent == gfx.ACCENTS["green"][1]
    choose("Screen and sound", "Button names")
    assert d.app.input.pad_family == d.app.config["button_names"] == "steam"
    choose("Screen and sound", "Window size")
    assert d.app.window_size() == (1440, 900)
    d.press("x")
    assert d.app.window_size() == (1280, 800)
    choose("System", "Look for updates by itself")
    assert d.app.config["auto_update_check"] is True
    choose("Emulators and browser", "Check emulators")
    assert d.screen == "Menu"
    d.press("b", "b", "b")
    assert d.screen == "Home"


# ---------------------------------------------------------------- touch
def finger(kind, pos, **kw):
    import pygame
    return pygame.event.Event(kind, pos=pos, **kw)


def tap(d, pos):
    import pygame
    d.app.handle_event(finger(pygame.MOUSEBUTTONDOWN, pos, button=1))
    d.app.handle_event(finger(pygame.MOUSEBUTTONUP, pos, button=1))
    d.step()


@pytest.mark.parametrize("size", [(1280, 800), (2560, 1440)], ids=["deck", "1440p"])
def test_touch(make_app, roms, monkeypatch, size):
    import pygame

    from retrohome.ui import gfx
    from retrohome.ui.screens.home_panels import card_rect
    d = make_app(roms, size=size)
    home = d.app.top
    played = []
    monkeypatch.setattr(d.app, "launch", lambda g, disc_path=None: played.append(g.title))

    def at(x, y):
        return round(x * gfx.K), round(y * gfx.K)
    d.step()
    d.settle()
    second = at(*dict(home._tiles())[1].center)
    tap(d, second)
    assert home.idx == 1 and not played             # first tap selects...
    tap(d, second)
    assert played == [home.cur_game().title]        # ...the next one plays
    tap(d, at(*card_rect(2).center))
    assert d.screen == "Profile"
    d.app.handle_event(finger(pygame.MOUSEBUTTONDOWN, at(400, 600), button=1))
    d.app.handle_event(finger(pygame.MOUSEMOTION, at(400, 500), rel=(0, -100), buttons=(1, 0, 0)))
    assert d.app.top.sel == 1                       # dragging scrolls the list...
    before = d.screen
    d.app.handle_event(finger(pygame.MOUSEBUTTONUP, at(400, 500), button=1))
    assert d.screen == before                       # ...and lifting the finger opens nothing
    tap(d, at(gfx.W - 60, gfx.H - 22))              # the "Back" prompt
    assert d.screen == "Home"


def test_touch_keyboard_and_dialog(make_app, roms):
    from retrohome.ui import gfx, widgets
    from retrohome.ui.screens.keyboard import Keyboard
    d = make_app(roms)
    d.app.push(Keyboard(d.app, "Name"))
    d.step()
    for ch in "ok":
        r = next(r for r, fn in widgets.ZONES if fn.__defaults__ and fn.__defaults__[0] == ch)
        tap(d, r.center)
    assert d.app.top.value == "ok"
    d.app.pop()
    chosen = []
    d.app.dialog("Sure?", "", [("Yes", lambda: chosen.append("yes")), ("No", lambda: chosen.append("no"))])
    d.step()
    tap(d, widgets.ZONES[0][0].center)
    assert chosen == ["no"] and gfx.K == 1


# ---------------------------------------------------------------- Steam Deck
def test_battery(make_app, roms, monkeypatch):
    import types

    import pygame
    d = make_app(roms)
    state = types.SimpleNamespace(battery_percent=9, plugged_in=False)
    monkeypatch.setattr(pygame.system, "get_power_state", lambda: state)
    d.app._next_battery = 0
    d.step()
    assert d.app.battery is state
    state.battery_percent = None                    # a desktop PC
    d.app._next_battery = 0
    d.step()
    assert d.app.battery is None


def test_sleeping_mid_game_is_not_play_time(make_app, roms, monkeypatch):
    d = make_app(roms)
    launch_with(d, monkeypatch, "import time; time.sleep(0.3)")
    d.app.top.idx = top_games(d).index("Chrono Trigger")
    d.press("a")
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 8 * 3600)        # the clock jumped: it slept for 8 hours
    d.settle(until=lambda: d.screen != "Playing")
    assert d.app.config["history"]["snes/Chrono Trigger (USA).sfc"]["playtime"] < 60


def test_the_window_changes_size(make_app, roms, monkeypatch):
    """Docked, undocked, or Game Mode while a game runs. The window gets other memory then, and drawing on the
    old one crashed RetroHome. Nor may it open a new window: in Game Mode that would cover the game."""
    import pygame

    from retrohome.ui import gfx
    d = make_app(roms)
    app = d.app
    app.config.data["fullscreen"] = True
    monkeypatch.setattr(app, "_open_display", lambda *a, **k: pytest.fail("opened a new window"))

    def on_the_window():
        window, view = pygame.display.get_surface(), app.canvas.real
        assert view.get_abs_parent() is window
        assert view.get_size() == window.get_size() and app._memory == (window._pixels_address, window.get_size())
    for size in ((1920, 1080), (1280, 800), (640, 400), (1280, 800)):
        pygame.display.set_mode(size)                   # behind RetroHome's back
        app.handle_event(pygame.event.Event(pygame.WINDOWSIZECHANGED, x=size[0], y=size[1]))
        d.step()
        on_the_window()
        assert ((1422, 800) if size[0] == 1920 else (1280, 800)) == (gfx.W, gfx.H)
    pygame.display.set_mode((1920, 1080))               # and with no word about it at all
    d.press("right")
    on_the_window()
    pygame.display.set_mode((1280, 800))
    d.app.push(app.top)                                 # the fade between screens looks at it, too
    d.app.pop()
    on_the_window()


def test_a_new_surface_at_the_same_address(make_app, roms, monkeypatch):
    """After hiding and showing the window, pygame can hand out a new surface whose memory happens to be where
    the old one was. The old surface is no good then, though nothing about it looks different."""
    import pygame
    app = make_app(roms).app
    old = app.display
    new = old.subsurface(old.get_rect())
    assert new._pixels_address == old._pixels_address and new.get_size() == old.get_size()
    monkeypatch.setattr(pygame.display, "get_surface", lambda: new)
    app._check_canvas()
    assert app.display is new and app.canvas.real.get_parent() is new


def test_a_frame_that_cannot_be_drawn(make_app, roms, monkeypatch):
    """The window can change between looking at it and drawing on it."""
    import pygame
    d = make_app(roms)
    flip, left = pygame.display.flip, [3]

    def bad_flip():
        if left[0]:
            left[0] -= 1
            raise pygame.error("Window surface is invalid")
        flip()
    monkeypatch.setattr(pygame.display, "flip", bad_flip)
    monkeypatch.setattr("traceback.print_exc", lambda: None)
    for _ in range(6):
        d.step()
    assert not left[0] and d.app._bad_frames == 0
    left[0] = 999
    with pytest.raises(pygame.error):                   # but not for ever
        for _ in range(60):
            d.step()


def test_sounds_stop_for_the_emulator(make_app, roms, monkeypatch):
    d = make_app(roms)
    launch_with(d, monkeypatch, "import time; time.sleep(0.2)")
    assert d.app.sounds._on
    d.press("a")
    if d.screen == "DiscPicker":
        d.press("a")
    assert not d.app.sounds._on
    d.settle(until=lambda: not d.app.playing)
    assert d.app.sounds._on


def test_start_up_screen(make_app, roms):
    d = make_app(signed_in=None)
    d.app.config.data["rom_dir"] = str(roms)
    d.app.start(splash=True)
    d.step()
    assert d.screen == "Splash"
    d.settle(until=lambda: d.screen == "UserSelect")


def test_backdrop_settles_at_every_scale(make_app, roms):
    """At some sizes (4K) the background used to restart its fade on every single frame."""
    for size in ((1280, 800), (1366, 768), (3840, 2160)):
        d = make_app(roms, size=size)
        home = d.app.top
        d.settle(until=lambda home=home: home.back.now and home.back.fade >= 1)


def test_only_games_with_achievements_until_switched_on(make_app, roms):
    d = make_app(roms)
    assert "Unknown Homebrew Thing" not in top_games(d)
    d.app.config["show_all_games"] = True
    d.step()
    assert "Unknown Homebrew Thing" in top_games(d)
    assert "The Legend of Zelda: A Link to the Past" in [g.display_title for g in d.app.top.games]


def test_favourites_and_tabs(make_app, roms):
    d = make_app(roms)
    d.press("x")
    assert [c[0] for c in d.app.top.cats] == ["home", "library", "ralib", "favs"]
    d.press("x")
    assert "favs" not in [c[0] for c in d.app.top.cats]


def test_empty_library_offers_the_ra_library(make_app, tmp_path):
    (tmp_path / "roms" / "snes").mkdir(parents=True)
    d = make_app(tmp_path / "roms")
    assert [c[0] for c in d.app.top.cats] == ["home", "ralib"]
    d.press("a")
    assert d.screen == "Store"


def test_search_every_console(make_app, roms):
    d = make_app(roms)
    d.press("rb", "rb", "a")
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


def test_home_shows_recent_games_first(make_app, roms, monkeypatch):
    """What you played or added last, newest first; only a few of them, with the library after that."""
    from retrohome import library
    for i in range(30):
        name = f"Game {i:02}"
        (roms / "snes" / f"{name}.sfc").write_bytes(name.encode() * (i + 5))
    d = make_app(roms, show_all_games=True)
    app, home, lib = d.app, d.app.top, d.app.library

    def row():
        d.step()
        return [g.title for g in home.cats[0][2]]
    assert len(row()) == library.RECENT and not any(lib.added.values())
    assert [c[0] for c in home.cats] == ["home", "library", "ralib"]        # consoles are in the library
    now = time.time()
    app.config.profile["history"] = {f"snes/Game {i:02}.sfc": {"last": now - 1000 + i, "count": 1, "playtime": 60}
                                     for i in (20, 25, 22)}
    lib.version += 1
    assert row()[:3] == ["Game 25", "Game 22", "Game 20"] and len(row()) == library.RECENT
    for n in ("Brand New", "Another New"):                                  # a download turns up at the front
        (roms / "gba" / f"{n}.gba").write_bytes(n.encode() * 9)
    app.rescan()
    d.settle(until=lambda: "Brand New" in row())
    assert set(row()[:2]) == {"Brand New", "Another New"} and row()[2] == "Game 25"
    d.settle()
    again = library.Library(app.config, app.tasks)                          # remembered next time
    again.scan()
    d.settle(until=lambda: again.all)
    assert again.added == lib.added and sum(1 for t in lib.added.values() if t) == 2
    # "Show on Home" from the library puts any game in the row
    far = next(g for g in lib.all if g.title == "Game 19")
    assert far.title not in row()
    home._picked_from_grid("snes", far)
    assert home.cur_game() is far and row()[0] == "Game 19"


def test_adding_many_games_leaves_the_played_ones(make_app, roms):
    d = make_app(roms, show_all_games=True)
    lib = d.app.library
    game = lib.all[0]
    d.app.config.profile["history"] = {game.id: {"last": time.time() - 9999, "count": 1, "playtime": 60}}
    for i in range(20):
        (roms / "snes" / f"Bulk {i:02}.sfc").write_bytes(b"x" * (i + 99))
    d.app.rescan()
    d.settle(until=lambda: len(lib.all) > 20)
    assert lib.recent().index(game) == 4


def test_library_button(make_app, roms):
    """Next to Home at the top. Inside, the consoles are a list at the left."""
    d = make_app(roms)
    home = d.app.top
    d.press("up", "right")
    assert home.door == "library" and not home.games
    d.press("a")
    assert d.screen == "LibraryGrid"
    lib = d.app.top
    assert lib.names[0] == "All games" and len(lib.games) == 4 and not lib.side
    d.press("right", "left", "left", "down")            # out of the first column, into the consoles
    assert lib.side and lib.cat_i == 1
    d.press(*["down"] * (len(lib.cats) - 1))
    assert lib.cat_i == 0                               # round and round
    d.press("up", "right")
    assert not lib.side and lib.cat_i == len(lib.cats) - 1 and lib.games
    d.press("rb")
    assert lib.cat_i == 0
    d.press("b", "down", "a")                           # the tile under it opens it, too
    assert d.screen == "LibraryGrid"


def test_library_with_every_console(make_app, roms):
    """The list scrolls, and the chosen console is always in sight."""
    from retrohome.systems import get_system
    d = make_app(roms)
    from retrohome.ui.screens.library_grid import LibraryGrid
    d.app.push(LibraryGrid(d.app))
    lib = d.app.top
    game = lib.games[0]
    folders = ["nes", "snes", "n64", "gc", "wii", "gb", "gbc", "gba", "nds", "psx", "ps2", "psp", "genesis", "saturn",
               "dreamcast", "mastersystem", "gamegear", "atari2600", "arcade"]
    lib.cats = [("home", "Home", [game]), *((f, get_system(f).label, [game]) for f in folders)]
    lib.names = [c[1] for c in lib.cats]
    from retrohome.ui import gfx
    from retrohome.ui.screens.library_grid import ROW_H, TOP
    fits = (gfx.H - 60 - TOP) // ROW_H
    assert fits < len(lib.cats)
    d.press("left")
    for a in ["down"] * 22 + ["up"] * 22:
        d.press(a)
        assert lib.first <= lib.cat_i < lib.first + fits and 0 <= lib.first <= len(lib.cats) - fits


def test_popular_consoles_first(make_app, roms, web, monkeypatch):
    from retrohome.ui.screens import store
    d = make_app(roms)
    monkeypatch.setattr(store, "FRONT", 3)
    d.app.push(store.Store(d.app))
    shop = d.app.top
    d.settle(until=lambda: shop.shelves)
    assert [c["Name"] for c in shop.shelves[1].games] == ["Wii", "GameCube", "PlayStation"]
    assert [x.title for x in shop.shelves[2:5]] == ["Wii", "GameCube", "PlayStation"]
    d.press("down", *["right"] * 5, "a")
    assert d.screen == "ConsoleList"
    names = [c["Name"] for c in d.app.top.consoles]
    assert len(names) == 6 and names[:-1] == sorted(names[:-1], key=str.lower) and names[-1] == "Mystery Console"
    d.press("down", "rb", "lb", "a")
    assert d.screen == "GameList" and d.app.top.console["Name"] == names[0]


def test_shop_window(make_app, roms):
    """Shelves: what's new, the consoles, and the biggest sets of each console."""
    d = make_app(roms)
    d.press("rb", "rb", "a")
    shop = d.app.top
    d.settle(until=lambda: shop.shelves and shop.shelves[0].games)
    assert [x.title for x in shop.shelves[:2]] == ["New on RetroAchievements", "Consoles"]
    assert [g.display_title for g in shop.shelves[0].games] == ["Chrono Trigger", "Fire Emblem"]
    snes = next(i for i, x in enumerate(shop.shelves) if x.title == "SNES/Super Famicom" and x.console)
    d.press(*["down"] * snes)
    d.settle(until=lambda: shop.shelves[snes].games)
    names = [g.display_title for g in shop.shelves[snes].games]
    assert "Fire Emblem: Monshou no Nazo" in names and not any("Flames" in n for n in names)    # no hacks
    d.press(*["right"] * (len(names) + 3), "a")     # the end of the shelf: see all
    assert d.screen == "GameList"
    assert d.app.top.console["ID"] == 3


def test_a_games_page_offers_play_or_download(make_app, roms, monkeypatch):
    from retrohome.ui.screens import store
    d = make_app(roms)
    app, got = d.app, []
    monkeypatch.setattr(store, "get_game", lambda app, gid, title, folder, console: got.append((gid, title, folder)))
    mine = next(g for g in app.library.all if g.ra_game_id == 319)
    assert store.store_game(app, 319, "Chrono Trigger", 3) is mine
    other = store.store_game(app, 820, "~Homebrew~ Fire Emblem", 5, "Game Boy Advance", "/Images/820.png", 60)
    assert not store.owned(other) and store.store_game(app, 820, "again", 5) is other
    for game, word, buttons in ((mine, "Play", 3), (other, "Download", 2)):
        app.push(store.GamePage(app, game))
        d.settle(until=lambda: len(app.top.sections) == 3)
        assert len(app.top.buttons) == buttons, word
        assert [x[0] for x in app.top.sections] == ["Pictures", "Achievements", "About"]
        d.press("a", "down", "down", "a")
        assert d.screen == "Achievements"
        d.press("b", "b")
        assert app.top.row == 0
        d.press("b")
    assert got == [(319, mine.display_title, ""), (820, "Fire Emblem", "gba")]
    app.library.by_ra[820] = mine                   # it has been downloaded meanwhile
    app.push(store.GamePage(app, other))
    d.step()
    assert app.top.game is mine and "x" in app.top.buttons


def test_quick_menu_cards(make_app, roms):
    d = make_app(roms)
    d.settle(until=lambda: d.app.friends.loaded)
    d.press("start", "up")
    menu = d.app.top
    assert menu.up and menu.cards
    d.press("left", "right", "left", "a")
    assert d.screen == "Profile"


def test_profile_overview(make_app, roms):
    """Down from the tabs to what you played, then to the trophies, and A opens a game."""
    from retrohome.ui.screens.profile import Profile
    d = make_app(roms)
    d.app.push(Profile(d.app))
    d.settle(secs=1)
    page = d.app.top
    d.press("down", "right", "left", "down", "right", "up", "up")
    assert d.app.top is page
    d.press("rb", "rb", "rb", "rb", "b")
    assert d.screen == "Home"


def test_type_and_icons_are_all_there(make_app, roms):
    """Every icon is in the bundled font, and symbols the main typeface lacks come from the other one."""
    from retrohome.ui import gfx, icons
    make_app(roms)
    names = [v for k, v in vars(icons).items() if isinstance(v, str) and len(v) == 1]
    font = gfx.font(20, family="icons")
    assert len(names) == 20 and None not in [m for n in names for m in font.metrics(n)]
    for ch in "→✓✗✕○△□↑é…×":
        assert None not in gfx._font_for(ch, 20, False).metrics(ch), ch


def test_thin_pictures_are_never_scaled_smoothly(make_app, roms, monkeypatch):
    """pygame's smoothscale reads past the end of a picture one pixel wide or high: on Windows that crashed."""
    import pygame

    from retrohome.ui import gfx
    make_app(roms)
    real = pygame.transform.smoothscale

    def checked(surf, size, *more):
        assert min(surf.get_size()) > 1
        return real(surf, size, *more)
    monkeypatch.setattr(pygame.transform, "smoothscale", checked)
    for size in ((1, 1), (300, 1), (1, 200), (256, 224)):
        im = pygame.Surface(size)
        im.fill((200, 80, 20))
        for out in (gfx.pixels(im, 200, 100), gfx.cover(im, 90, 90), gfx.ambient(im, 200, 120)):
            assert out.get_width() in (90, 200)
        gfx.fade_left(gfx.scale_to(im, (120, 80)), 0.6)
        gfx.vivid(im)


def test_tiles_are_filled_with_art(make_app, roms, tmp_path):
    """Nearly square boxes are cropped; long ones make way for the game's square icon."""
    import pygame

    from retrohome.ui.screens.common import tile_surface
    d = make_app(roms)
    game = d.app.library.all[0]
    icon = tmp_path / "icon.png"
    im = pygame.Surface((96, 96))
    im.fill((30, 30, 200))
    pygame.image.save(im, str(icon))
    d.app.images.url_path = lambda url: icon
    game.extra["ra_icon"] = "x"

    def look(at):
        c = tile_surface(d.app, game, 100).real.get_at(at)
        return "box" if c.r > 180 > c.b else "icon" if c.b > 180 > c.r else "neither"
    for size, what in (((300, 270), "box"), ((400, 280), "icon"), ((200, 280), "box")):
        path = tmp_path / f"{size[0]}.png"
        im = pygame.Surface(size)
        im.fill((200, 30, 30))
        pygame.image.save(im, str(path))
        d.app.artwork.get = lambda g, fetch=True, path=path: path
        d.settle(until=lambda what=what: look((50, 50)) == what)
        assert look((3, 50)) == look((50, 97)) == what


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
    monkeypatch.setattr(d.app.emus, "launch", lambda g, p=None, *a: seen.append(p) or (_ for _ in ()).throw(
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
    from retrohome.ui.screens.users import UserSelect
    d.app.push(UserSelect(d.app))
    for typed, screen in (("9999", "UserSelect"), ("1234", "Home")):
        d.press("a")
        d.app.top.value = typed
        d.press("start")
        assert d.screen == screen


def test_sign_in_to_retroachievements(make_app, roms, web):
    d = make_app(roms, signed_in=False)
    d.press("down", "down", "a")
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
    d.press("down", "down", "a")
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


class FakeBrowser:
    """A browser process that crashes unless started with the setup that works."""

    def __init__(self, mode, works):
        self.code = None if mode == works else -6
        self.stopped = False

    def poll(self):
        return self.code

    def terminate(self):
        self.stopped = True
        self.code = 0
    kill = terminate


@pytest.fixture
def browser(monkeypatch):
    from retrohome.ui.screens import browser_host as host
    host_tried = []
    monkeypatch.setattr(host, "browser_available", lambda: True)
    monkeypatch.setattr(host, "_launch_browser", lambda app, cmd, mode: host_tried.append(mode) or FakeBrowser(
        mode, host.works))
    host.works, host.tried = "software", host_tried
    return host


def test_browser_tries_other_graphics_setups(make_app, roms, browser):
    """Steam Deck Gaming Mode: exit code -6 until a setup works, and that one is remembered."""
    d = make_app(roms)
    browser.open_browser(d.app, {"ID": 1, "Title": "Some Game"}, "snes", "SNES")
    scr = d.app.top
    d.settle(until=lambda: len(browser.tried) == 3)
    assert browser.tried == ["normal", "no-gpu", "software"]
    scr.ready_flag.write_text("ready")
    scr.started -= 10
    d.settle(until=lambda: browser.saved_mode(d.app) == "software")
    scr.report.write_text(json.dumps([{"status": "ok", "files": ["a"], "message": "Added 1 file(s) to snes"}]))
    scr.proc.code = 0
    d.settle(until=lambda: d.screen == "Home")
    assert any("Added 1 file" in t[0] for t in d.app.toasts)
    browser.tried.clear()
    browser.open_browser(d.app, {"ID": 1, "Title": "Some Game"}, "snes", "SNES")
    assert browser.tried == ["software"]


def test_browser_that_never_works_is_explained(make_app, roms, browser):
    browser.works = None
    d = make_app(roms)
    browser.open_browser(d.app, {"ID": 1, "Title": "Some Game"}, "snes", "SNES")
    d.settle(until=lambda: d.screen == "Dialog")
    assert "-6" in d.app.top.body and "tried 3" in d.app.top.body


def test_browser_is_not_ended_while_it_unpacks(make_app, roms, browser):
    browser.works = "normal"
    d = make_app(roms)
    browser.open_browser(d.app, {"ID": 1, "Title": "Some Game"}, "snes", "SNES")
    scr = d.app.top
    d.press("start")
    assert scr.close_flag.exists()
    scr.busy_flag.write_text("unpacking")
    d.step()
    scr.closing_since -= 60
    d.step()
    assert not scr.proc.stopped
    scr.unpacking = False                   # nothing keeping it: now it is ended
    d.step()
    assert scr.proc.stopped


def test_closing_the_browser_during_a_download_asks_first(make_app, roms, browser):
    browser.works = "normal"
    d = make_app(roms)
    browser.open_browser(d.app, {"ID": 1, "Title": "Some Game"}, "snes", "SNES")
    scr = d.app.top
    d.press("start")
    scr.busy_flag.write_text("downloading")
    d.step()
    assert scr.closing_since is None and d.screen == "BrowserOpen"


def test_owned_games_play_instead_of_opening_the_browser(make_app, roms, browser, monkeypatch):
    d = make_app(roms)
    played = []
    monkeypatch.setattr(d.app, "launch", lambda g, disc_path=None: played.append(g.title))
    browser.get_game(d.app, 319, "Chrono Trigger", "snes", "SNES")
    assert played == ["Chrono Trigger"] and not browser.tried
    browser.get_game(d.app, 5, "Elsewhere", None, "Mystery Console")
    assert d.screen == "Dialog" and "Mystery Console" in d.app.top.body


def test_about_a_game(make_app, roms):
    from retrohome.ui.screens.achievements import about
    d = make_app(roms)
    d.app.top.idx = top_games(d).index("Chrono Trigger")
    d.press("y")
    d.settle(until=lambda: d.app.ra.game_times(319))
    assert about("Super Nintendo", d.app.ra.progress[319], d.app.ra.game_times(319)) == [
        "Super Nintendo", "Role-Playing Game", "1995", "about 18 hours to beat"]
    assert about("SNES", None, {"beat": 2000}) == ["SNES", "about 35 minutes to beat"]


def test_boxes_keep_their_shape(make_app, roms):
    """SNES boxes are wide, Wii ones tall; only shapes no real box has are cropped."""
    import pygame

    from retrohome.ui.screens.common import box_surface
    d = make_app(roms)
    g = d.app.top.games[0]
    for size, width in (((700, 490), 286), ((420, 600), 140), ((2000, 200), 320)):
        path = roms / f"{size}.png"
        pygame.image.save(pygame.Surface(size), path)
        d.app.artwork.state[g.id] = path
        d.app.images.new_frame()
        assert box_surface(d.app, g, 200).get_size() == (width, 200)


def test_scrolling_past_games_does_not_fetch_each_one(make_app, roms, web):
    d = make_app(roms)
    d.app.ra.progress.clear()
    d.app.ra._progress_ts.clear()
    web.calls.clear()
    d.press("right", "right", "left", "right")
    d.app.tasks.pool.submit(lambda: None).result()
    assert not [c for c in web.calls if "GetGameInfoAndUserProgress" in c]


def test_slower_when_nobody_is_there(make_app, roms, monkeypatch):
    import pygame
    d = make_app(roms)
    app = d.app
    monkeypatch.setattr(pygame.key, "get_focused", lambda: True)
    app.t = app.last_input = 100
    assert app.fps() == 60
    app.t += 60
    assert app.fps() == 30
    monkeypatch.setattr(pygame.key, "get_focused", lambda: False)
    assert app.fps() == 10


def test_a_broken_screen_does_not_stop_the_app(make_app, roms, monkeypatch):
    d = make_app(roms)
    top = d.app.top
    monkeypatch.setattr(top, "draw", lambda s: 1 / 0)
    d.step()
    assert make_app.tracebacks and "ZeroDivisionError" in make_app.tracebacks.pop()
    monkeypatch.undo()


def test_damaged_settings_are_mentioned(make_app, roms):
    d = make_app(roms)
    d.app.config.path.write_text("{ broken")
    from retrohome.ui.app import App
    again = App()
    assert "damaged" in again.toasts[0][0] and again.config["name"] == "Tester"
    again.tasks.shutdown()


def test_every_action_on_every_screen_is_safe(make_app, roms):
    """Mash every button on the main screens: nothing may crash."""
    from retrohome.ui.screens import achievements, library_grid, profile, settings, store, tracker, users
    d = make_app(roms)
    d.app.quit = lambda: None
    home = d.app.stack[:]
    makers = [lambda: achievements.Achievements(d.app, ra_id=319), lambda: library_grid.LibraryGrid(d.app),
              lambda: store.NewSetsScreen(d.app), lambda: profile.Profile(d.app), lambda: store.Store(d.app),
              lambda: store.ConsoleList(d.app, [{"ID": 3, "Name": "SNES", "_local": 1, "_folder": "snes"}]),
              lambda: store.GameList(d.app, {"ID": 3, "Name": "SNES"}),
              lambda: store.GamePage(d.app, d.app.library.all[0]),
              lambda: tracker.Tracker(d.app), lambda: users.UserSelect(d.app, switching=True),
              lambda: settings.Settings(d.app), lambda: users.ManageUser(d.app, d.app.config.active_id)]
    for make in makers:
        for a in ("up", "left", "right", "lb", "rb", "down", "x", "y", "select", "start", "b"):
            d.app.stack = [*home, make()]
            d.step()
            d.press("down", a)
    time.sleep(0.05)
    d.step()
