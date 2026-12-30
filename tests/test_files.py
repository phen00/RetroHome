"""Launching emulators, unpacking downloads, and updating RetroHome itself."""
import io
import json
import os
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

from retrohome import __version__, emulators, installer, paths, scanner, updater

linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux / Steam Deck behaviour")


# ---------------------------------------------------------------- emulators
def game(roms, system, i=0):
    return scanner.scan_library(roms)[system][i]


@linux_only
def test_emudeck_launcher_script_is_used(roms):
    launchers = roms.parent / "tools" / "launchers"
    launchers.mkdir(parents=True)
    (launchers / "duckstation.sh").write_text('echo "$@"')
    emus = emulators.Emulators(roms.parent)
    cmd, name = emus.resolve(game(roms, "psx"))
    assert name == "DuckStation" and cmd[:2] == ["bash", str(launchers / "duckstation.sh")]
    assert cmd[-1].endswith("(Disc 1).chd")


@linux_only
def test_retroarch_core(roms, tmp_path):
    launchers = roms.parent / "tools" / "launchers"
    launchers.mkdir(parents=True)
    (launchers / "retroarch.sh").write_text("")
    cores = tmp_path / ".var/app/org.libretro.RetroArch/config/retroarch/cores"
    cores.mkdir(parents=True)
    (cores / "snes9x_libretro.so").write_text("")
    cmd, name = emulators.Emulators(roms.parent).resolve(game(roms, "snes"))
    assert name == "RetroArch · snes9x" and "-L" in cmd and str(cores / "snes9x_libretro.so") in cmd


def test_missing_emulator_says_where_to_get_it(roms, monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(emulators.LaunchError, match="Install it in Settings"):
        emulators.Emulators(roms.parent).resolve(game(roms, "psx"))


def test_own_command_in_emulators_json(roms):
    emus = emulators.Emulators(roms.parent)
    emus.override_path.write_text(json.dumps({"systems": {"snes": ["myemu", "--x", "{romname}", "{rom}"]}}))
    emus.reload()
    cmd, name = emus.resolve(game(roms, "snes"))
    assert name == "custom" and cmd[:3] == ["myemu", "--x", "Chrono Trigger (USA)"]


def test_emulators_folder_choice_is_remembered(roms, tmp_path):
    emus = emulators.Emulators(roms.parent)
    emus.set_emulators_dir(tmp_path)
    assert emulators.Emulators(roms.parent).overrides["emulators_dir"] == str(tmp_path)
    emus.set_emulators_dir("")
    assert "emulators_dir" not in emulators.Emulators(roms.parent).overrides


def test_windows_emulators_are_found_through_emudecks_scripts(roms, tmp_path, monkeypatch):
    monkeypatch.setattr(emulators, "IS_WINDOWS", True)
    exe = tmp_path / "emudeck" / "EmulationStation-DE" / "Emulators" / "RetroArch" / "retroarch.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    emus = emulators.Emulators(roms.parent)
    assert emus.find_standalone("retroarch") == [str(exe)]                 # by searching
    launchers = roms.parent / "tools" / "launchers"
    launchers.mkdir(parents=True)
    other = tmp_path / "elsewhere" / "retroarch.exe"
    other.parent.mkdir()
    other.write_text("")
    (launchers / "retroarch.ps1").write_text(f'$emulatorFile = "{other}"')
    emus.reload()
    assert emus.find_standalone("retroarch") == [str(other)]               # EmuDeck's own answer wins


def test_unfinished_emudeck_download_is_explained(roms, tmp_path, monkeypatch):
    monkeypatch.setattr(emulators, "IS_WINDOWS", True)
    monkeypatch.setenv("PATH", "")
    (tmp_path / "emudeck" / "EmulationStation-DE" / "Emulators" / "RetroArch" / "cores").mkdir(parents=True)
    with pytest.raises(emulators.LaunchError, match="didn't finish"):
        emulators.Emulators(roms.parent).resolve(game(roms, "snes"))


def test_emulators_do_not_inherit_bundled_libraries(monkeypatch, tmp_path):
    """SteamOS: emulators exited with code 127 because they loaded RetroHome's own libraries."""
    monkeypatch.setattr(paths, "FROZEN", True)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "app"), raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", str(tmp_path / "app"))
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/usr/lib/x")
    monkeypatch.setenv("QT_PLUGIN_PATH", str(tmp_path / "app" / "qt"))
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "x")
    env = paths.system_env()
    assert env["LD_LIBRARY_PATH"] == "/usr/lib/x"
    assert not {"QT_PLUGIN_PATH", "_PYI_ARCHIVE_FILE", "LD_LIBRARY_PATH_ORIG"} & set(env)


# ---------------------------------------------------------------- downloads
def make_zip(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


def test_zip_goes_to_the_right_folder(roms, tmp_path):
    z = make_zip(tmp_path / "Super Game.zip", {"Super Game (USA)/Super Game (USA).sfc": "x", "Super Game (USA)/read.txt": "y"})
    res = installer.install(z, roms, "snes")
    assert res["status"] == "ok" and (roms / "snes" / "Super Game (USA).sfc").exists() and not z.exists()
    assert not (roms / ".rh-incoming").exists()


def test_disc_images_keep_their_tracks_together(roms, tmp_path):
    for n in (1, 2):
        name = f"Big RPG (USA) (Disc {n})"
        z = make_zip(tmp_path / f"{name}.zip", {f"{name}.cue": f'FILE "{name}.bin" BINARY', f"{name}.bin": "data"})
        installer.install(z, roms, "psx")
    assert sorted(p.name for p in (roms / "psx" / "Big RPG (USA)").iterdir()) == [
        "Big RPG (USA) (Disc 1).bin", "Big RPG (USA) (Disc 1).cue", "Big RPG (USA) (Disc 2).bin",
        "Big RPG (USA) (Disc 2).cue"]


def test_plain_file_tar_and_7z(roms, tmp_path):
    rom = tmp_path / "Plain.gba"
    rom.write_bytes(b"rom")
    installer.install(rom, roms, "gba")
    tar = tmp_path / "Tarred.tar.gz"
    with tarfile.open(tar, "w:gz") as t:
        info = tarfile.TarInfo("Tarred.gba")
        info.size = 3
        t.addfile(info, io.BytesIO(b"rom"))
    installer.install(tar, roms, "gba")
    assert {"Plain.gba", "Tarred.gba"} <= {p.name for p in (roms / "gba").iterdir()}
    py7zr = pytest.importorskip("py7zr")
    (tmp_path / "Seven.gba").write_bytes(b"rom")
    with py7zr.SevenZipFile(tmp_path / "Seven.7z", "w") as z:
        z.write(tmp_path / "Seven.gba", "Seven.gba")
    installer.install(tmp_path / "Seven.7z", roms, "gba")
    assert (roms / "gba" / "Seven.gba").exists()


def test_wrong_console_and_empty_archives_are_refused(roms, tmp_path):
    exe = tmp_path / "setup.exe"
    exe.write_bytes(b"x")
    with pytest.raises(installer.InstallError):
        installer.install(exe, roms, "snes")
    with pytest.raises(installer.InstallError):
        installer.install(make_zip(tmp_path / "a.zip", {"notes.txt": "x"}), roms, "snes")


def test_archive_cannot_write_outside_its_folder(roms, tmp_path):
    with pytest.raises(installer.InstallError):
        installer.install(make_zip(tmp_path / "evil.zip", {"../../evil.sfc": "x"}), roms, "snes")
    assert not list(tmp_path.rglob("evil.sfc"))


def test_archive_cannot_write_into_a_folder_with_a_similar_name(tmp_path):
    with pytest.raises(installer.InstallError):
        installer.extract(make_zip(tmp_path / "evil.zip", {"../out-of-here/evil.sfc": "x"}), tmp_path / "out")
    assert not list(tmp_path.rglob("evil.sfc"))


def test_failing_unpacker_gives_a_readable_message(monkeypatch):
    with pytest.raises(installer.InstallError, match="Couldn't unpack it: bad archive"):
        installer._run([sys.executable, "-c", "print('bad archive'); raise SystemExit(2)"])


# ---------------------------------------------------------------- updates
ASSETS = [{"name": "RetroHome-9.0.0-Windows-x64.zip", "browser_download_url": "w", "size": 1},
          {"name": "RetroHome-9.0.0-Linux-SteamDeck-x86_64.tar.gz", "browser_download_url": "l", "size": 1}]


def test_update_picks_the_file_for_this_system(web, monkeypatch):
    web.release = {"tag_name": "v9.0.0", "body": "- new", "assets": ASSETS}
    monkeypatch.setattr(updater, "IS_WINDOWS", True)
    assert updater.check()["url"] == "w"
    monkeypatch.setattr(updater, "IS_WINDOWS", False)
    info = updater.check()
    assert (info["url"], info["version"], info["notes"]) == ("l", "9.0.0", "- new")


def test_no_update_when_current_or_still_building(web):
    web.release = {"tag_name": f"v{__version__}", "assets": ASSETS}
    assert updater.check() is None
    web.release = {"tag_name": "v9.0.0", "assets": []}
    assert updater.check() is None
    assert updater.parse_version("v1.10.0") > updater.parse_version("1.9.9")


def test_damaged_update_download_is_refused(tmp_path):
    import hashlib
    good = make_zip(tmp_path / "RetroHome-Windows.zip", {"RetroHome/RetroHome": "p", "RetroHome/RetroHome.exe": "p"})
    info = {"name": good.name, "url": good.as_uri(), "size": good.stat().st_size, "digest": "sha256:" + "0" * 64}
    with pytest.raises(updater.UpdateError, match="damaged"):
        updater.download(info)
    info["digest"] = "sha256:" + hashlib.sha256(good.read_bytes()).hexdigest()
    assert (updater.download(info) / "RetroHome.exe").exists()


@linux_only
def test_update_in_place(tmp_path):
    new, target = tmp_path / "update" / "new" / "RetroHome", tmp_path / "install"
    (new / "_internal").mkdir(parents=True)
    (new / "RetroHome").write_text("new program")
    (new / "_internal" / "lib.so.1").write_text("new lib")
    os.symlink("lib.so.1", new / "_internal" / "lib.so")
    (target / "_internal").mkdir(parents=True)
    (target / "RetroHome").write_text("old program")
    (target / "mine.txt").write_text("kept")
    exe = updater.apply_in_place(new, target)
    assert exe.read_text() == "new program" and os.access(exe, os.X_OK)
    assert (target / "_internal" / "lib.so").read_text() == "new lib" and (target / "mine.txt").read_text() == "kept"
    assert not list(target.rglob("*.rh-new"))


@linux_only
def test_failed_update_changes_nothing(tmp_path, monkeypatch):
    new, target = tmp_path / "new", tmp_path / "install"
    new.mkdir()
    target.mkdir()
    (new / "RetroHome").write_text("new")
    (new / "z").write_text("new")
    (target / "RetroHome").write_text("old")
    real, count = updater.shutil.copy2, []

    def full_disk(a, b):
        count.append(a)
        if len(count) > 1:
            raise OSError("No space left on device")
        return real(a, b)
    monkeypatch.setattr(updater.shutil, "copy2", full_disk)
    with pytest.raises(updater.UpdateError):
        updater.apply_in_place(new, target)
    assert (target / "RetroHome").read_text() == "old" and not list(target.rglob("*.rh-new"))


def test_windows_update_script(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(updater, "IS_WINDOWS", True)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: started.append(a[0]))
    (paths.cache_dir() / "update").mkdir()
    script = Path(updater.apply(tmp_path / "new" / "RetroHome", tmp_path / "Program Files" / "RetroHome", pid=42))
    text = script.read_text(encoding="utf-8")
    assert "PID eq 42" in text and "robocopy" in text and "RetroHome.exe" in text and started
