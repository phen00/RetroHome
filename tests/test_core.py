"""Settings, accounts, scanning, matching, levels: everything without a screen."""
import json
import struct

import pytest

from retrohome import accounts, progression, scanner
from retrohome.config import Config
from retrohome.friends import friend_from, ra_time
from retrohome.newsets import sets_from_claims
from retrohome.padstyle import family_from_name, label
from retrohome.rakey import find_key, find_user, key_from_clipboard
from retrohome.retroach import norm_title


# ---------------------------------------------------------------- settings
def test_settings_survive_a_restart():
    c = Config()
    pid = c.new_profile("Ana")
    c.set_active(pid)
    c["rom_dir"] = "/roms"
    c["ra_user"] = "ana"
    c.toggle_fav("snes/a.sfc")
    c.record_play("snes/a.sfc", 90)
    again = Config()
    assert (again["name"], again["rom_dir"], again["ra_user"]) == ("Ana", "/roms", "ana")
    assert again.is_fav("snes/a.sfc") and again["history"]["snes/a.sfc"]["playtime"] == 90


def test_settings_from_the_first_version_become_a_profile():
    path = Config().path
    path.write_text(json.dumps({"rom_dir": "/r", "ra_user": "old", "ra_key": "k", "favourites": ["x"]}))
    c = Config()
    assert c["ra_user"] == "old" and c.is_fav("x") and c.active_id


def test_settings_from_1_0_17_load_unchanged():
    """The exact layout 1.0.17 writes. Updating must never lose any of it."""
    old = {"rom_dir": "/r", "fullscreen": False, "window_size": [1600, 1000], "hidden_systems": ["cloud"],
           "emulation_dir": "", "ask_user_on_start": False, "active_profile": "u1", "screenshot_backgrounds": False,
           "show_all_games": True, "auto_update_check": True, "skipped_update": "1.0.9", "friend_alerts": False,
           "browser_mode": {"gaming": "software"}, "update_checked_at": 5.0,
           "profiles": {"u1": {"name": "Sam", "color": [1, 2, 3], "pin": "", "ra_user": "sam", "ra_key": "z" * 32,
                               "favourites": ["a", "b"], "history": {"a": {"last": 9.0, "count": 2, "playtime": 70}},
                               "ra_snapshot": {"user": "sam", "level": 12, "curve": 3, "awards": {"5": "mythic"}},
                               "remote": {"email": "s@x.io", "token": "t"}, "disc_choice": {"p": "all"},
                               "fav_events": {"a": [1.0, True]}, "online_prompted": True, "created": 1.0}}}
    path = Config().path
    path.write_text(json.dumps(old))
    c = Config()
    c.save()
    now = json.loads(path.read_text())
    assert {k: now[k] for k in old} == old


@pytest.mark.parametrize("damage", ["", "{ half a file", "[]"])
def test_damaged_settings_fall_back_to_the_last_good_copy(damage):
    c = Config()
    c.set_active(c.new_profile("Ana"))
    c.toggle_fav("snes/a.sfc")
    Config()                            # RetroHome starts normally once more...
    c.path.write_text(damage)           # ...then the battery dies while saving
    again = Config()
    assert again.recovered and again["name"] == "Ana" and again.is_fav("snes/a.sfc")
    again.save()
    assert Config()["name"] == "Ana"


def test_users_do_not_share_lists():
    c = Config()
    c["browser_mode"]["gaming"] = "software"
    c.set_active(c.new_profile("A"))
    c.toggle_fav("x")
    c.set_active(c.new_profile("B"))
    assert not c.is_fav("x")
    from retrohome import config
    assert config.GLOBAL_DEFAULTS["browser_mode"] == {}


# ---------------------------------------------------------------- network
def test_rate_limited_requests_are_retried(monkeypatch):
    from retrohome import net
    answers, waits = [net.HttpError(429, retry_after=7.0), net.HttpError(503), b"ok"], []

    def once(url, timeout):
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a
    monkeypatch.setattr(net, "_get_once", once)
    monkeypatch.setattr(net.time, "sleep", waits.append)
    assert net.get("https://x") == b"ok" and waits == [7.0, 2]
    answers[:] = [net.HttpError(404)]
    with pytest.raises(net.HttpError):
        net.get("https://x")
    assert len(waits) == 2


# ---------------------------------------------------------------- accounts
def test_pin():
    h = accounts.hash_pin("1234")
    assert accounts.check_pin("1234", h) and not accounts.check_pin("4321", h) and not accounts.check_pin("1", "junk")


def test_merge_keeps_the_newest_favourite_change_and_the_most_play_time():
    local = {"favourites": ["a", "b"], "history": {"a": {"last": 5, "count": 3, "playtime": 10}},
             "fav_events": {"b": [10, True], "c": [20, False]}}
    remote = {"favourites": ["a", "c"], "history": {"a": {"last": 9, "count": 1, "playtime": 50}, "z": {"last": 1}},
              "fav_events": {"b": [30, False], "c": [5, True]}}
    m = accounts.merge_library(local, remote)
    assert m["favourites"] == ["a"]
    assert m["history"]["a"] == {"last": 9, "count": 3, "playtime": 50} and "z" in m["history"]


@pytest.mark.parametrize(("typed", "result"), [("play.example.com", "https://play.example.com"),
                                               ("192.168.1.5:8787/", "http://192.168.1.5:8787")])
def test_server_address(typed, result):
    assert accounts.normalise_server(typed) == result


def test_passwords_never_go_over_plain_http():
    with pytest.raises(accounts.AccountError):
        accounts.normalise_server("http://example.com")


# ---------------------------------------------------------------- scanning
@pytest.mark.parametrize(("name", "title", "tags"), [
    ("Legend of Zelda, The - A Link to the Past (USA)", "The Legend of Zelda - A Link to the Past", "(USA)"),
    ("2239 - Metal Gear Solid - Peace Walker (Europe)", "Metal Gear Solid - Peace Walker", "(Europe)"),
    ("1943 - The Battle of Midway (USA)", "1943 - The Battle of Midway", "(USA)"),
    ("Sonic_Advance [!]", "Sonic Advance", "[!]")])
def test_clean_title(name, title, tags):
    assert scanner.clean_title(name) == (title, tags)


def test_scan(roms):
    (roms / "psx" / "Cue Game (USA).cue").write_text('FILE "Cue Game (USA).bin" BINARY\n')
    (roms / "psx" / "Cue Game (USA).bin").write_bytes(b"x")
    (roms / "ps3" / "Some Game.ps3" / "PS3_GAME").mkdir(parents=True)
    lib = scanner.scan_library(roms)
    assert [g.title for g in lib["snes"]] == ["Chrono Trigger", "The Legend of Zelda - A Link to the Past",
                                              "Unknown Homebrew Thing"]
    psx = {g.title: g for g in lib["psx"]}
    assert set(psx) == {"Final Fantasy VII", "Cue Game"} and len(psx["Final Fantasy VII"].discs) == 2
    assert lib["ps3"][0].is_dir and "wii" not in lib


def test_wii_game_named_only_by_its_code(roms):
    head = bytearray(0x100)
    head[:6] = b"RMGE01"
    head[0x18:0x1C] = struct.pack(">I", 0x5D1C9EA3)
    head[0x20:0x32] = b"SUPER MARIO GALAXY"
    folder = roms / "wii" / "Super Mario Galaxy [RMGE01]"
    folder.mkdir()
    (folder / "RMGE01.wbfs").write_bytes(b"WBFS" + bytes(4) + bytes([9]) + bytes(503) + bytes(head))
    game = scanner.scan_library(roms)["wii"][0]
    assert game.title == "Super Mario Galaxy" and game.extra["disc_code"] == "RMGE01"


def test_new_rom_folder_gets_every_console(tmp_path):
    root = scanner.ensure_rom_dir(tmp_path / "new" / "roms")
    assert (root / "snes").is_dir() and (root / "wii").is_dir() and (root / "systems.txt").exists()


# ---------------------------------------------------------------- RetroAchievements
def test_match_by_title_hash_and_loose_title(web, roms):
    import hashlib

    from retrohome.retroach import RetroAchievements
    client = RetroAchievements("me", "k")
    games = {g.title: g for gs in scanner.scan_library(roms).values() for g in gs}
    assert client.match(games["Chrono Trigger"])["ID"] == 319           # not the ~Hack~
    assert client.match(games["The Legend of Zelda - A Link to the Past"])["ID"] == 355
    assert client.match(games["Final Fantasy VII"])["ID"] == 11242
    assert client.match(games["Unknown Homebrew Thing"]) is None
    data = (roms / "snes" / "Unknown Homebrew Thing.sfc").read_bytes()
    client.game_list(3)["hash"][hashlib.md5(data).hexdigest()] = {"ID": 77}
    assert client.match(games["Unknown Homebrew Thing"])["ID"] == 77


def test_norm_title():
    assert norm_title("Pokémon & Friends, The (USA)") == norm_title("pokemon and friends")


def test_awards():
    f = progression.award_from_ra
    assert f("mastered") == "mythic" and f("beaten-hardcore") == f("beaten-softcore") == f("completed") == "platinum"
    assert f("", 5, 5, 5) == "mythic" and f("", 5, 1, 5) == "platinum" and f("", 4, 4, 5) == ""


def test_levels_never_go_down():
    last = 0
    for lv in range(1, 1500):
        xp = progression.xp_for_level(lv)
        assert xp >= last and progression.level_for_xp(xp) == lv
        last = xp


def test_level_curve_is_the_one_players_already_have():
    """Changing any of these numbers would change everybody's level."""
    p = progression.compute({"TotalPoints": 5000, "TotalSoftcorePoints": 120, "TotalTruePoints": 13000},
                            [{"HighestAwardKind": "mastered", "MaxPossible": 23}])
    assert (p.xp, p.level, p.awards) == (101360, 129, {"mythic": 1, "platinum": 0})


def test_crests_can_be_drawn_at_every_stage():
    seen = {progression.style_name(lv) for lv in range(1, 1200, 7)}
    assert len(seen) > 20 and progression.badge_change(99, 100) == "frame"


def test_new_sets_skip_revisions_and_repeats(web):
    claims = web.api("API_GetClaims.php", {})
    assert [s["GameID"] for s in sets_from_claims(claims + claims)] == [319, 820]


def test_friend_is_playing_only_if_recent():
    now = 1_800_000_000.0
    import time
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now - 60))
    assert ra_time(stamp) == now - 60 and ra_time("nonsense") == 0
    summary = {"User": "Mia", "RichPresenceMsgDate": stamp, "LastGame": {"Title": "Tetris"}}
    assert friend_from({}, summary, now)["playing"] and not friend_from({}, summary, now + 3600)["playing"]


def test_api_key_is_found_on_the_settings_page():
    key = "Ab1" * 10 + "zz"
    assert find_key(html=f'data-page="{{&quot;webApiKey&quot;:&quot;{key}&quot;}}"') == key
    assert find_key(text=f"Web API Key\n{key}\n") == key and find_key(values=["x", key]) == key
    assert find_key(html="nothing", text=key) == "" and key_from_clipboard(f" {key} ") == key
    assert find_user('{"auth":{"user":{"displayName":"Sam_1"}}}') == "Sam_1"


@pytest.mark.parametrize(("name", "family", "a", "start"), [
    ("DualSense Wireless Controller", "ps5", "cross", "Options"), ("Wireless Controller", "playstation", "cross", "Options"),
    ("Xbox 360 Controller", "xbox360", "A", "Start"), ("Google Stadia Controller", "stadia", "A", "Menu"),
    ("Nintendo Switch Pro Controller", "nintendo", "B", "+"), ("Steam Deck", "steam", "A", "Menu"),
    ("Something Else", "xbox", "A", "Start")])
def test_button_names(name, family, a, start):
    assert family_from_name(name) == family and label(family, "a") == a and label(family, "start") == start
