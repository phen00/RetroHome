"""Shared test setup: real pygame-ce without a window, a private home folder, and no internet.

Nothing here may reach the real RetroAchievements site or the live RetroHome server: every request
goes through `FakeWeb`, and sockets to anything but this machine are refused outright.
"""
import json
import os
import socket
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

_HOME = Path(tempfile.mkdtemp(prefix="retrohome-tests-"))
os.environ.update({
    "HOME": str(_HOME), "USERPROFILE": str(_HOME),
    "XDG_CONFIG_HOME": str(_HOME / "config"), "XDG_CACHE_HOME": str(_HOME / "cache"),
    "APPDATA": str(_HOME / "config"), "LOCALAPPDATA": str(_HOME / "cache"),
    "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy",
    "RETROHOME_SERVER": "off",
})
for _var in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_var, None)          # a proxy on this machine would get around the block below
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

_connect = socket.socket.connect


def _local_only(self, address):
    if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
        raise OSError(f"tests must not use the internet (tried {address[0]})")
    return _connect(self, address)


socket.socket.connect = _local_only


def png(color=(90, 140, 220), size=(64, 64)) -> bytes:
    import io

    import pygame
    surf = pygame.Surface(size)
    surf.fill(color)
    out = io.BytesIO()
    pygame.image.save(surf, out, "x.png")
    return out.getvalue()


def ra_date(ago=0.0):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() - ago))


class FakeWeb:
    """Answers net.get(): RetroAchievements' API, images, and the thumbnail index."""

    def __init__(self):
        self.calls = []
        self.fail = {}              # part of a URL -> exception to raise
        self.unlocked = 5           # achievements the player has in Chrono Trigger
        self.release = None
        self._png = None

    def achievements(self, n=12, unlocked=None):
        unlocked = self.unlocked if unlocked is None else unlocked
        return {str(i): {"ID": i, "Title": f"Achievement {i}", "Description": f"Do the thing number {i}",
                         "Points": 10, "TrueRatio": 25, "BadgeName": f"{i:05}", "DisplayOrder": i,
                         "NumAwarded": 5000 // i, "NumAwardedHardcore": 2500 // i,
                         **({"DateEarned": ra_date(i * 60), "DateEarnedHardcore": ra_date(i * 60)}
                            if i <= unlocked else {})}
                for i in range(1, n + 1)}

    def api(self, endpoint, q):
        u = self.unlocked
        if endpoint == "API_GetUserProfile.php":
            return {"User": q["u"], "UserPic": f"/UserPic/{q['u']}.png", "TotalPoints": 5000,
                    "TotalSoftcorePoints": 120, "TotalTruePoints": 13000}
        if endpoint == "API_GetUserSummary.php":
            if q.get("g") == "0":
                return {"Rank": 4321, "TotalRanked": 90000}
            who = q["u"]
            return {"User": who, "UserPic": f"/UserPic/{who}.png", "TotalPoints": 900, "LastGameID": 319,
                    "LastGame": {"ID": 319, "Title": "Chrono Trigger", "ConsoleName": "SNES/Super Famicom",
                                 "ImageIcon": "/Images/1.png"},
                    "RichPresenceMsg": "In the year 1000 AD",
                    "RichPresenceMsgDate": ra_date(30 if who == "Mia" else 90000)}
        if endpoint == "API_GetUsersIFollow.php":
            return {"Total": 2, "Results": [{"User": "Mia", "Points": 900, "IsFollowingMe": True},
                                            {"User": "Leo", "Points": 70, "IsFollowingMe": False}]}
        if endpoint == "API_GetUserRecentAchievements.php":
            return [{"Date": ra_date(i * 60), "AchievementID": i, "Title": f"Achievement {i}",
                     "Description": "Do the thing", "BadgeName": f"{i:05}", "Points": 10, "GameID": 319,
                     "GameTitle": "Chrono Trigger", "ConsoleName": "SNES", "HardcoreMode": 1} for i in range(1, u + 1)]
        if endpoint == "API_GetUserCompletionProgress.php":
            rows = [(319, "Chrono Trigger", 12, u, u, ""), (1, "Sonic the Hedgehog", 23, 23, 23, "mastered"),
                    (504, "Tetris", 20, 9, 9, "beaten-hardcore")]
            return {"Total": 3, "Results": [
                {"GameID": g, "Title": t, "ConsoleName": "SNES/Super Famicom", "ImageIcon": f"/Images/{g}.png",
                 "MaxPossible": m, "NumAwarded": a, "NumAwardedHardcore": h, "HighestAwardKind": k,
                 "HighestAwardDate": ra_date(86400), "MostRecentAwardedDate": ra_date(3600 + g)}
                for g, t, m, a, h, k in rows]}
        if endpoint == "API_GetGameInfoAndUserProgress.php":
            total = 12
            return {"ID": int(q["g"]), "Title": "Chrono Trigger", "ConsoleName": "SNES/Super Famicom",
                    "ImageIcon": "/Images/1.png", "ImageBoxArt": "/Images/2.png", "ImageIngame": "/Images/3.png",
                    "ImageTitle": "/Images/4.png", "NumAchievements": total, "NumAwardedToUser": u,
                    "NumAwardedToUserHardcore": u, "Achievements": self.achievements(total),
                    "NumDistinctPlayers": 41250, "Developer": "Square", "Publisher": "Square",
                    "Genre": "Role-Playing Game", "Released": "1995-03-11 00:00:00", "ReleasedAtGranularity": "day",
                    "HighestAwardKind": None}
        if endpoint == "API_GetGameProgression.php":
            return {"ID": int(q["i"]), "MedianTimeToBeat": 66000, "MedianTimeToMaster": 111600,
                    "TimesUsedInBeatMedian": 812, "TimesUsedInMasteryMedian": 240}
        if endpoint == "API_GetGame.php":
            return {"ImageBoxArt": "/Images/2.png", "ImageIngame": "/Images/3.png", "ImageTitle": "/Images/4.png"}
        if endpoint == "API_GetConsoleIDs.php":
            return [{"ID": i, "Name": n, "IconURL": f"https://static.retroachievements.org/{i}.png",
                     "Active": True, "IsGameSystem": True}
                    for i, n in ((3, "SNES/Super Famicom"), (5, "Game Boy Advance"), (12, "PlayStation"),
                                 (16, "GameCube"), (19, "Wii"), (999, "Mystery Console"))]
        if endpoint == "API_GetGameList.php":
            games = {"3": [(319, "Chrono Trigger"), (355, "Legend of Zelda, The: A Link to the Past"),
                           (700, "~Hack~ Chrono Trigger: Flames of Eternity"), (701, "Fire Emblem: Monshou no Nazo")],
                     "5": [(515, "Metroid Fusion"), (820, "Fire Emblem | Fire Emblem: Rekka no Ken")],
                     "12": [(11242, "Final Fantasy VII")],
                     "19": [(9001, "Super Mario Galaxy")]}.get(q["i"], [])
            return [{"ID": g, "Title": t, "ConsoleID": int(q["i"]), "ImageIcon": f"/Images/{g}.png",
                     "NumAchievements": 40, "Points": 400, "Hashes": []} for g, t in games]
        if endpoint == "API_GetClaims.php":
            return [{"GameID": 319, "GameTitle": "Chrono Trigger", "ConsoleID": 3, "ConsoleName": "SNES",
                     "GameIcon": "/Images/319.png", "User": "dev", "SetType": 0, "ClaimType": 0,
                     "DoneTime": ra_date(7200)},
                    {"GameID": 820, "GameTitle": "Fire Emblem", "ConsoleID": 5, "ConsoleName": "GBA",
                     "GameIcon": "/Images/820.png", "User": "dev", "SetType": 0, "ClaimType": 0,
                     "DoneTime": ra_date(90000)},
                    {"GameID": 5, "GameTitle": "Revision", "SetType": 1, "ClaimType": 0, "DoneTime": ra_date(10)}]
        raise AssertionError(f"unexpected RetroAchievements call: {endpoint}")

    GRID_KEY = "ab" * 16
    GRID_GAMES = {"Chrono Trigger": [(1, "Chrono Trigger", 1995), (2, "Chrono Trigger (2018)", 2018),
                                     (3, "Chrono Trigger 2", 1995)],
                  "Metroid Fusion": [(4, "Metroid Fusion", 2002)],
                  "zelda": []}

    def steamgriddb(self, path, q):
        import calendar
        if path.startswith("search/autocomplete/"):
            found = self.GRID_GAMES.get(path[20:], [(99, "Something Else", 2020)])
            return [{"id": i, "name": n, "types": [], "verified": True,
                     "release_date": calendar.timegm((y, 6, 1, 0, 0, 0))} for i, n, y in found]
        kind, _, number = path.split("/")
        if number != "1":
            return []
        w, h = {"heroes": (1920, 620), "logos": (900, 300), "grids": (1024, 1024)}[kind]
        assert q["nsfw"] == "false" and q["types"] == "static"
        return [{"id": 1, "url": f"https://cdn2.steamgriddb.com/{kind}-{n}.png", "language": lang, "width": w,
                 "height": h * k, "score": 1} for n, lang, k in (("ja", "ja", 1), ("small", "en", 1), ("big", "en", 2))]

    def get(self, url, timeout=20, headers=None):
        from retrohome import net
        self.calls.append(url)
        for part, exc in self.fail.items():
            if part in url:
                raise exc
        p = urllib.parse.urlparse(url)
        if p.path.startswith("/API/"):
            return json.dumps(self.api(p.path[5:], dict(urllib.parse.parse_qsl(p.query)))).encode()
        if p.netloc == "www.steamgriddb.com":
            if (headers or {}).get("Authorization") != f"Bearer {self.GRID_KEY}":
                raise net.HttpError(401, "Unauthorized")
            path = urllib.parse.unquote(p.path.removeprefix("/api/v2/"))
            return json.dumps({"success": True, "data": self.steamgriddb(
                path, dict(urllib.parse.parse_qsl(p.query)))}).encode()
        assert not headers, "a key was sent to someone else"
        if p.netloc == "cdn2.steamgriddb.com":
            return png((40, 200, 90), (1920, 620) if "heroes" in p.path else (900, 300) if "logos" in p.path
                       else (1024, 1024))
        if "api.github.com" in url:
            return json.dumps(self.release or {}).encode()
        if p.netloc == "thumbnails.libretro.com" and p.path.endswith("/"):
            return b'<a href="Chrono%20Trigger%20%28USA%29.png">'
        if p.path.endswith(".png"):
            if "Final" in p.path:
                raise net.HttpError(404, "Not Found")
            if self._png is None:
                self._png = png()
            return self._png
        raise net.HttpError(404, "Not Found")


@pytest.fixture
def web(monkeypatch):
    from retrohome import net
    fake = FakeWeb()
    monkeypatch.setattr(net, "get", fake.get)
    return fake


@pytest.fixture(autouse=True)
def clean_home(monkeypatch, tmp_path):
    """Every test gets its own empty settings and cache folders."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    for var, name in (("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"), ("APPDATA", "config"),
                      ("LOCALAPPDATA", "cache")):
        monkeypatch.setenv(var, str(tmp_path / name))
    return tmp_path


@pytest.fixture(autouse=True)
def popups(monkeypatch):
    """What the achievement pop-up would have shown."""
    from retrohome import unlocks
    shown = []

    class Fake:
        def show(self, item):
            shown.append(item)

        def close(self):
            shown.append("closed")
    monkeypatch.setattr(unlocks, "PopUp", Fake)
    return shown


@pytest.fixture
def roms(tmp_path):
    """A small EmuDeck-style ROM folder."""
    root = tmp_path / "Emulation" / "roms"
    files = {
        "snes": ["Chrono Trigger (USA).sfc", "Legend of Zelda, The - A Link to the Past (USA).sfc",
                 "Unknown Homebrew Thing.sfc", "readme.txt"],
        "gba": ["Metroid Fusion (Europe).gba"],
        "psx": ["Final Fantasy VII (USA) (Disc 1).chd", "Final Fantasy VII (USA) (Disc 2).chd"],
        "wii": [], "ps3": [],
    }
    for system, names in files.items():
        (root / system).mkdir(parents=True)
        for i, n in enumerate(names):
            (root / system / n).write_bytes(n.encode() * (i + 2))
    return root


class Driver:
    """Runs the real app without its endless loop: press buttons, let time pass, look at the screen."""

    def __init__(self, app):
        self.app = app
        self.jobs = []
        submit = app.tasks.submit
        app.tasks.submit = lambda *a, **k: self.jobs.append(submit(*a, **k)) or self.jobs[-1]

    def step(self, dt=1 / 60):
        self.app.frame(dt)

    def settle(self, until=None, secs=6.0):
        """Run until background work is done (or `until()` is true)."""
        end = time.time() + secs
        quiet = 0
        while time.time() < end:
            self.step()
            if until is not None:
                if until():
                    return
            else:
                self.jobs = [j for j in self.jobs if not j.done()]
                busy = self.jobs or not self.app.tasks.done.empty()
                quiet = 0 if busy else quiet + 1
                if quiet > 6:
                    return
            time.sleep(0.004)
        if until is not None:
            raise AssertionError(f"timed out on {type(self.app.top).__name__}")

    def press(self, *actions):
        for a in actions:
            self.app.act(a)
            self.step()

    @property
    def screen(self):
        return type(self.app.top).__name__


@pytest.fixture
def make_app(web, monkeypatch):
    """make_app(rom_dir, signed_in=True, size=(1280, 800)) -> Driver"""
    import traceback as tb
    made = []

    def make(rom_dir=None, signed_in=True, size=(1280, 800), **settings):
        from retrohome.config import Config
        from retrohome.ui import app as app_mod
        monkeypatch.setattr(app_mod.App, "max_window_size", lambda self: (9999, 9999))
        cfg = Config()
        cfg.data.update(fullscreen=False, window_size=list(size), auto_update_check=False, **settings)
        if rom_dir:
            cfg.data["rom_dir"] = str(rom_dir)
        if signed_in is not None:
            pid = cfg.new_profile("Tester")
            cfg.data["active_profile"] = pid
            if signed_in:
                cfg.profiles[pid].update(ra_user="Tester", ra_key="k" * 32)
        cfg.save()
        d = Driver(app_mod.App())
        made.append(d)
        if signed_in is not None and rom_dir:
            d.app.activate_profile(d.app.config.active_id)
            d.settle()
        return d

    # a background job or callback that crashes prints a traceback: make that a test failure
    seen = []
    monkeypatch.setattr(tb, "print_exc", lambda *a, **k: seen.append(tb.format_exc()))
    make.tracebacks = seen
    yield make
    for d in made:
        for scr in d.app.stack:
            scr.closed = True                   # stops a search that is still running
        d.app.tasks.pool.shutdown(wait=True, cancel_futures=True)
    expected = ("RAError", "SetupError", "HttpError", "BadKey", "AccountError", "no network")
    unexpected = [t for t in seen if not any(e in t for e in expected)]
    assert not unexpected, "\n".join(unexpected)
