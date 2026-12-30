"""Installing and updating emulators, with a pretend internet and a pretend flatpak."""
import hashlib
import io
import json
import os
import sys
import zipfile
from pathlib import Path

import pytest

from retrohome import emusetup, net
from retrohome.emulators import Emulators
from retrohome.systems import get_system

linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux installs")


def zipped(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


class Net:
    """net.get / head / download out of a dictionary."""

    def __init__(self, monkeypatch):
        self.files, self.dates, self.fetched = {}, {}, []
        monkeypatch.setattr(net, "get", lambda url, timeout=20: self.files[url])
        monkeypatch.setattr(net, "head", lambda url, timeout=20: {"last-modified": self.dates.get(url, "")})
        monkeypatch.setattr(net, "download", self.download)

    def download(self, url, dest, progress=None, cancel=None, digest=""):
        self.fetched.append(url)
        data = self.files.get(url)
        if data is None:
            raise net.HttpError(404, "Not Found")
        if digest and digest != "sha256:" + hashlib.sha256(data).hexdigest():
            raise OSError("the download was damaged")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return {"last-modified": self.dates.get(url, "")}

    def release(self, repo, tag, name, data, end="latest"):
        url = f"https://github.com/{repo}/releases/download/{tag}/{name}"
        self.files[url] = data
        self.files[f"https://api.github.com/repos/{repo}/releases/{end}"] = json.dumps(
            {"tag_name": tag, "assets": [{"name": "source.txt", "browser_download_url": "no"},
                                         {"name": name, "browser_download_url": url, "updated_at": tag,
                                          "digest": "sha256:" + hashlib.sha256(data).hexdigest()}]}).encode()
        return url


@pytest.fixture
def world(monkeypatch, tmp_path):
    emulation = tmp_path / "Emulation"
    (emulation / "roms").mkdir(parents=True, exist_ok=True)
    fake = Net(monkeypatch)

    def make():
        return emusetup.EmulatorSetup(Emulators(emulation), emulation, emulation / "roms")
    fake.make = make
    return fake


@pytest.fixture
def flatpak(monkeypatch, tmp_path):
    """A flatpak that writes down what it was asked and "installs" by making the app's folder."""
    tool = tmp_path / "bin" / "flatpak"
    tool.parent.mkdir()
    log = tmp_path / "flatpak.log"
    tool.write_text(f"""#!/bin/sh
echo "$@" >> {log}
case "$1" in
  install) for app; do :; done
     [ "$app" = "net.pcsx2.PCSX2" ] && {{ echo "error: No space left on device"; exit 1; }}
     mkdir -p "$HOME/.local/share/flatpak/app/$app";;
  remote-ls) echo org.DolphinEmu.dolphin-emu;;
esac
""")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tool.parent}{os.pathsep}{os.environ['PATH']}")
    return log


CORE = "https://buildbot.libretro.com/nightly/linux/x86_64/latest/snes9x_libretro.so.zip"


@linux
def test_a_deck_without_emudeck_gets_what_its_games_need(world, flatpak):
    s = world.make()
    need = s.missing([get_system("snes"), get_system("gc"), get_system("wii"), get_system("daphne")])
    assert need == ["retroarch", "ra:snes9x", "dolphin"]
    world.files[CORE], world.dates[CORE] = zipped({"snes9x_libretro.so": b"core"}), "Mon"
    for x in need:
        s.install(x)
    assert s.missing([get_system("snes"), get_system("gc")]) == []
    said = flatpak.read_text()
    assert "install --user --noninteractive -y flathub org.libretro.RetroArch" in said
    assert f"--filesystem={s.emulation_dir}" in said and "filesystem=host" not in said
    assert s.updates() == ["dolphin"]
    world.dates[CORE] = "Tue"
    assert s.updates() == ["dolphin", "ra:snes9x"]
    s.update("dolphin")
    assert "update --noninteractive -y org.DolphinEmu.dolphin-emu" in flatpak.read_text()


@linux
def test_flathubs_own_words_when_it_fails(world, flatpak):
    with pytest.raises(emusetup.SetupError, match="No space left on device"):
        world.make().install("pcsx2")


@linux
def test_emudecks_emulators_are_left_to_emudeck(world, flatpak):
    s = world.make()
    launchers = s.emulation_dir / "tools" / "launchers"
    launchers.mkdir(parents=True)
    (launchers / "pcsx2-qt.sh").write_text("")
    s.emus.reload()
    assert s.missing([get_system("ps2")]) == [] and s.where("pcsx2") == "other" and s.updates() == []


@linux
def test_duckstation_appimage_installs_and_updates(world, flatpak):
    repo = "stenzek/duckstation"
    world.release(repo, "one", "DuckStation-x64.AppImage", b"first", "tags/latest")
    s = world.make()
    s.install("duckstation")
    app = Path.home() / "Applications" / "DuckStation.AppImage"
    assert app.read_bytes() == b"first" and os.access(app, os.X_OK) and s.where("duckstation") == "retrohome"
    assert world.make().updates() == []
    world.release(repo, "two", "DuckStation-x64.AppImage", b"second", "tags/latest")
    assert world.make().updates() == ["duckstation"]


def test_a_failed_download_leaves_the_old_copy(world, monkeypatch):
    monkeypatch.setattr(emusetup, "IS_WINDOWS", False)
    url = world.release("stenzek/duckstation", "one", "DuckStation-x64.AppImage", b"first", "tags/latest")
    s = world.make()
    s.install("duckstation")
    world.files[url] = b"half"
    with pytest.raises(emusetup.SetupError, match="damaged"):
        s.install("duckstation")
    assert (Path.home() / "Applications" / "DuckStation.AppImage").read_bytes() == b"first"


def test_windows_install_then_update_keeps_settings(world, monkeypatch):
    monkeypatch.setattr(emusetup, "IS_WINDOWS", True)
    monkeypatch.setattr("retrohome.emulators.IS_WINDOWS", True)
    files = {"PPSSPPWindows64.exe": b"v1", "assets/x.txt": b"1", "ppsspp.ini": b"default"}
    world.release("hrydgard/ppsspp", "v1", "PPSSPP-Windows-x64.zip", zipped(files))
    s = world.make()
    s.install("ppsspp")
    home = s.emulation_dir / "Emulators" / "PPSSPP"
    assert s.where("ppsspp") == "retrohome" and (home / "assets/x.txt").exists()
    (home / "ppsspp.ini").write_text("mine")
    (home / "save.dat").write_text("save")
    files["PPSSPPWindows64.exe"] = b"v2"
    world.release("hrydgard/ppsspp", "v2", "PPSSPP-Windows-x64.zip", zipped(files))
    assert s.updates() == ["ppsspp"]
    s.update("ppsspp")
    assert (home / "PPSSPPWindows64.exe").read_bytes() == b"v2"
    assert (home / "ppsspp.ini").read_text() == "mine" and (home / "save.dat").exists() and s.updates() == []


def test_dolphins_download_is_read_off_its_page(world, monkeypatch):
    monkeypatch.setattr(emusetup, "IS_WINDOWS", True)
    world.files[emusetup.DOLPHIN_PAGE] = (b'<a href="https://dl.dolphin-emu.org/releases/2612/dolphin-2612-ARM64.7z">'
                                          b'<a href="https://dl.dolphin-emu.org/releases/2612/dolphin-2612-x64.7z">')
    assert world.make()._release("dolphin")[:2] == (
        "2612", "https://dl.dolphin-emu.org/releases/2612/dolphin-2612-x64.7z")


def test_missing_bios(tmp_path):
    names = ["psx", "ps2", "megacd", "snes"]
    assert [f for f, _ in emusetup.missing_bios(tmp_path, names)] == ["psx", "ps2", "megacd"]
    (tmp_path / "SCPH5501.BIN").write_bytes(b"x")
    (tmp_path / "bios_CD_E.bin").write_bytes(b"x")
    (tmp_path / "ps2-0230a.bin").write_bytes(bytes(4 << 20))
    assert emusetup.missing_bios(tmp_path, names) == []


@linux
def test_starting_a_game_offers_to_install_its_emulator(make_app, roms, world, flatpak, monkeypatch):
    from conftest import FakeWeb
    monkeypatch.setattr(net, "get", FakeWeb().get)
    world.files[CORE] = zipped({"snes9x_libretro.so": b"core"})
    d = make_app(roms)
    game = next(g for g in d.app.library.all if g.system.folder == "snes")
    d.app.launch(game)
    d.step()
    assert d.screen == "Dialog" and "RetroArch" in d.app.top.title
    played = []
    monkeypatch.setattr(d.app, "launch", lambda g, disc_path=None: played.append(g))
    d.press("a")
    d.settle(until=lambda: played, secs=15)
    assert played == [game] and d.screen == "Home"


@linux
def test_the_emulator_list(make_app, roms, world, flatpak, monkeypatch):
    from conftest import FakeWeb

    from retrohome.ui.screens.emulators import EmulatorList
    monkeypatch.setattr(net, "get", FakeWeb().get)
    d = make_app(roms)
    d.app.push(EmulatorList(d.app))
    d.step()
    rows = [r[0] for r in d.app.top.rows]
    assert rows[0] == "Install what your games need" and "PlayStation needs a file" in rows
    d.app.top.sel = rows.index("PCSX2")
    d.press("a")
    d.settle(until=lambda: "pcsx2" in d.app.installs.failed)
    d.step()
    assert "No space left" in next(r[1] for r in d.app.top.rows if r[0] == "PCSX2")
