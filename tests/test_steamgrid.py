"""Artwork from SteamGridDB."""
import pygame
import pytest

from retrohome import net
from retrohome.scanner import Game
from retrohome.steamgrid import BadKey, SteamGridDB, best_match, best_picture, name_key, names_of
from retrohome.systems import get_system

KEY = "ab" * 16


def game(title, ra_title="", alt=(), file_name=""):
    return Game(f"snes/{title}", get_system("snes"), None, file_name or title, title, alt_names=list(alt),
                ra_title=ra_title)


def found(*games):
    return [{"id": i, "name": n, **({"release_date": y} if y else {})} for i, n, y in games]


def test_the_same_game_written_differently():
    for a, b in (("Final Fantasy VII", "FINAL FANTASY 7 (1997)"), ("Pokémon Emerald Version", "Pokemon Emerald"),
                 ("The Legend of Zelda: A Link to the Past", "Legend of Zelda - Link to the Past"),
                 ("Ratchet & Clank", "Ratchet and Clank"), ("Yoshi's Island", "Yoshis Island")):
        assert name_key(a) == name_key(b), a
    for a, b in (("Mega Man X", "Mega Man 10"), ("Mega Man", "Mega Man 2"), ("Metroid", "Metroid Fusion"),
                 ("Sonic Advance", "Sonic Advance 2")):
        assert name_key(a) != name_key(b), a


def test_names_to_look_for():
    g = game("Fire Emblem - Rekka no Ken", "Fire Emblem | Fire Emblem: Rekka no Ken")
    assert names_of(g) == ["Fire Emblem", "Fire Emblem: Rekka no Ken"]
    assert names_of(game("Legend of Zelda, The - A Link to the Past",
                         "Legend of Zelda, The: A Link to the Past")) == ["The Legend of Zelda: A Link to the Past"]
    assert names_of(game("X", "~Hack~ Super Mario 74 [Subset - Bonus]"))[0] == "Super Mario 74"


def test_only_the_whole_name_counts():
    assert best_match("Metroid", found((1, "Metroid Prime", 0), (2, "Metroid Dread", 0))) is None
    assert best_match("Metroid", [])is None
    year = 365 * 86400 + 21600
    same = found((1, "Prey", 47 * year), (2, "Prey", 36 * year), (3, "Prey 2", 36 * year))
    assert best_match("Prey", same, lambda: 2006)["id"] == 2
    assert best_match("Prey", same, lambda: 2017)["id"] == 1
    assert best_match("Prey", same)["id"] == 2                          # the older one


def test_which_picture():
    a, b, c = ({"url": f"https://x/{n}", "language": lang, "height": h}
               for n, lang, h in (("a", "ja", 1240), ("b", "en", 620), ("c", None, 1240)))
    assert best_picture("hero", [a, b, c]) is c and best_picture("logo", [a, b, c]) is b
    assert best_picture("logo", [a]) is a and best_picture("logo", [{"url": "file:///etc/passwd"}]) is None


def test_fetching(web, tmp_path):
    grid = SteamGridDB(KEY, tmp_path, lambda g: 1995)
    g = game("Chrono Trigger", file_name="Chrono Trigger (USA)")
    for kind, size in (("hero", (1920, 620)), ("logo", (900, 300)), ("tile", (512, 512))):
        path = grid.fetch(g, kind)
        assert path == grid.path(g, kind) and pygame.image.load(str(path)).get_size() == size
        assert [p.name for p in path.parent.iterdir()] == [path.name]           # nothing half finished
    assert sum("autocomplete" in u for u in web.calls) == 1
    assert "heroes-big.png" in " ".join(web.calls) and not any(KEY in u for u in web.calls)
    other = game("Nobody Knows This")
    assert grid.fetch(other, "hero") is None and grid.nothing(other, "hero")
    grid.forget(other)
    assert not grid.nothing(other, "hero")


def test_the_key_is_refused(web, tmp_path):
    grid = SteamGridDB("wrong", tmp_path)
    with pytest.raises(BadKey):
        grid.check()
    asked = len(web.calls)
    with pytest.raises(BadKey):
        grid.fetch(game("Chrono Trigger"), "hero")
    assert grid.refused and len(web.calls) == asked         # it doesn't keep asking


def test_the_key_stays_with_steamgriddb(monkeypatch):
    seen = []

    class Answer:
        read = staticmethod(lambda: b"{}")
        __enter__ = lambda self: self
        __exit__ = lambda *a: None
    monkeypatch.setattr(net.urllib.request, "urlopen", lambda req, **k: seen.append(req) or Answer())
    net.get("https://www.steamgriddb.com/api/v2/x", headers={"Authorization": "Bearer k"})
    assert "Authorization" in seen[0].unredirected_hdrs and "Authorization" not in seen[0].headers


def test_in_the_app(make_app, roms, web):
    """With a key the big art takes over; without one, or for games it doesn't have, everything is as before."""
    d = make_app(roms)
    app, art = d.app, d.app.artwork
    chrono = next(g for g in app.library.all if g.ra_game_id == 319)
    fusion = next(g for g in app.library.all if g.title.startswith("Metroid"))
    assert art.grid is None and art.tile(chrono) is None and not any("steamgriddb" in u for u in web.calls)
    app.set_art_key(KEY)
    home = app.top
    home.idx = home.games.index(chrono)
    d.settle(until=lambda: home.back.now and "hero" in str(home.back.now[0]))
    d.settle(until=lambda: art.logo(chrono) and art.tile(chrono))
    assert art.backgrounds(chrono) == [art.grid.path(chrono, "hero")]
    assert art.pictures(chrono)[0] == art.grid.path(chrono, "hero")
    d.settle(until=lambda: art.backgrounds(fusion))             # known there, but without a background
    assert "steamgriddb" not in str(art.backgrounds(fusion)[0])
    app.set_art_key("")
    d.settle(until=lambda: art.backgrounds(chrono) and "steamgriddb" not in str(art.backgrounds(chrono)[0]))


def test_offline_falls_back(make_app, roms, web):
    d = make_app(roms, sgdb_key=KEY)
    web.fail["steamgriddb.com"] = net.HttpError(503, "no network")
    art, chrono = d.app.artwork, next(g for g in d.app.library.all if g.ra_game_id == 319)
    art.use_grid(d.app._grid())
    for p in art.grid.folder.rglob("*.*"):
        p.unlink()
    d.settle(until=lambda: art.backgrounds(chrono))
    assert "shots" in str(art.backgrounds(chrono)[0]) and not art.grid.nothing(chrono, "hero")


def test_setting_it_up(make_app, roms, web, monkeypatch):
    from retrohome.ui.screens import setup
    d = make_app(roms)
    pages = []
    monkeypatch.setattr(setup, "open_page", lambda app, url, title, extra, on_close, note="": pages.append(on_close))
    d.app.push(setup.ArtSetup(d.app))
    top = d.app.top
    d.press("a")
    pages[0]([])
    assert "No key" in top.items[0][1]
    pages[0]([{"status": "grid_key", "key": "cd" * 16}])
    d.settle(until=lambda: not top.busy)
    assert "doesn't know" in top.items[0][1] and not d.app.config["sgdb_key"]
    pages[0]([{"status": "grid_key", "key": KEY}])
    d.settle(until=lambda: not top.busy)
    assert d.app.config["sgdb_key"] == KEY and d.app.artwork.grid
    assert [i[0] for i in top.items] == ["Sign in with Steam", "Type the key", "Turn off", "Back"]
    d.press("down", "down", "a")
    assert not d.app.config["sgdb_key"] and d.app.artwork.grid is None


def test_finding_the_key_on_their_page():
    from retrohome.rakey import find_grid_key
    assert find_grid_key("", ["search", f" {KEY} "]) == KEY
    assert find_grid_key(f"Preferences\nAPI Key\n{KEY}\nRegenerate") == KEY
    assert find_grid_key(f"{KEY} API key: none") == "" and find_grid_key("", [KEY[:-1]]) == ""


def test_wide_art_keeps_its_middle(make_app, roms):
    """The subject of a wide picture is in the middle. It goes right of the screen's middle, clear of the words."""
    from retrohome.ui import gfx
    make_app(roms)
    im = pygame.Surface((3840, 1240))
    pygame.draw.rect(im, (250, 250, 250), (1700, 300, 440, 600))
    for w, h in ((1280, 800), (1422, 800), (1067, 800), (1911, 800)):
        out = gfx.wide(im, w, h).real
        lit = [x for x in range(out.get_width()) if out.get_at((x, out.get_height() // 2))[0] > 120]
        middle = (lit[0] + lit[-1]) / 2 / out.get_width()
        assert 0.5 < middle < 0.65 and (lit[-1] - lit[0]) / gfx.K == pytest.approx(440 * 800 / 1240, abs=4), (w, h)


def test_a_big_logo_is_not_taken_for_a_dark_one(make_app, roms):
    from retrohome.ui.screens.home_panels import _trim_logo
    make_app(roms)
    logo = pygame.Surface((1000, 500), pygame.SRCALPHA)
    pygame.draw.rect(logo, (250, 245, 235), (20, 20, 960, 460))
    assert _trim_logo(logo).get_width() > 100
