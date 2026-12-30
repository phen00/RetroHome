"""Download and update emulators, so nobody has to leave RetroHome (or have EmuDeck) to play.

Where everything comes from, always the makers' own downloads:
  Steam Deck / Linux   Flathub, installed for this user only (no password needed); DuckStation's AppImage
  Windows              each emulator's official Windows release, into Emulation/Emulators/<name>
  RetroArch's cores    RetroArch's own server

Folders are EmuDeck's (Emulation/roms, Emulation/bios). An emulator that's already there, from EmuDeck
or anywhere else, is used as it is: only what's missing gets installed.
"""
import json
import os
import re
import shutil
import subprocess
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import net
from .emulators import STANDALONE
from .installer import InstallError, extract
from .paths import IS_LINUX, IS_WINDOWS, cache_dir, config_dir, system_env

FLATHUB = "https://flathub.org/repo/flathub.flatpakrepo"
CORES = "https://buildbot.libretro.com/nightly/{os}/x86_64/latest/{core}_libretro.{ext}.zip"
RETROARCH_WINDOWS = "https://buildbot.libretro.com/stable/{v}/windows/x86_64/RetroArch.7z"
DOLPHIN_PAGE = "https://dolphin-emu.org/download/"


class SetupError(Exception):
    """Something the player should read."""


@dataclass(frozen=True)
class Source:
    plays: str                  # what it's for, in a few words
    repo: str = ""              # GitHub project with its official releases
    tag: str = ""               # release to use ("" = the latest)
    windows: str = ""           # which file of a release is the Windows one
    appimage: str = ""          # which file is the Linux one, when it isn't on Flathub


SOURCES = {
    "retroarch": Source("Most consoles up to the Dreamcast", "libretro/RetroArch"),
    "duckstation": Source("PlayStation", "stenzek/duckstation", "latest", r"duckstation-windows-x64-release\.zip$",
                          r"DuckStation-x64\.AppImage$"),
    "pcsx2": Source("PlayStation 2", "PCSX2/pcsx2", "", r"windows-x64-Qt\.7z$"),
    "ppsspp": Source("PSP", "hrydgard/ppsspp", "", r"(?i)windows.*x64.*\.zip$"),
    "dolphin": Source("GameCube and Wii"),
    "melonds": Source("Nintendo DS", "melonDS-emu/melonDS", "", r"windows-x86_64\.zip$"),
    "azahar": Source("Nintendo 3DS", "azahar-emu/azahar", "", r"windows-msvc.*\.zip$"),
    "cemu": Source("Wii U", "cemu-project/Cemu", "", r"windows-x64\.zip$"),
}

# console folder -> (files of which any one will do ("*" = any file of at least this many MB), how it's called)
BIOS = {
    "psx": (("scph5501.bin", "scph1001.bin", "scph7001.bin", "scph5500.bin", "scph5502.bin", "scph7502.bin",
             "ps-22a.bin", "psxonpsp660.bin", "ps1_rom.bin"), "a PlayStation BIOS, such as scph5501.bin"),
    "ps2": (("*4",), "a PlayStation 2 BIOS (a .bin file of 4 MB)"),
    "segacd": (("bios_cd_u.bin", "bios_cd_e.bin", "bios_cd_j.bin"), "bios_CD_U.bin (bios_CD_E.bin for European games)"),
    "saturn": (("sega_101.bin", "mpr-17933.bin"), "mpr-17933.bin (sega_101.bin for Japanese games)"),
    "fds": (("disksys.rom",), "disksys.rom"),
    "pcenginecd": (("syscard3.pce",), "syscard3.pce"),
    "3do": (("panafz10.bin", "panafz1.bin", "goldstar.bin"), "panafz10.bin"),
    "neogeo": (("neogeo.zip",), "neogeo.zip"),
    "colecovision": (("colecovision.rom",), "colecovision.rom"),
    "intellivision": (("exec.bin",), "exec.bin and grom.bin"),
    "atari5200": (("5200.rom",), "5200.rom"),
    "odyssey2": (("o2rom.bin",), "o2rom.bin"),
    "channelf": (("sl31253.bin",), "sl31253.bin and sl31254.bin"),
}
SAME_BIOS = {"megacd": "segacd", "megacdjp": "segacd", "saturnjp": "saturn", "tg-cd": "pcenginecd",
             "videopac": "odyssey2"}


def missing_bios(bios_dir: Path, folders) -> list:
    """[(console folder, what it needs)] for the consoles that can't start without a file from the real one."""
    try:
        have = {p.name.lower(): p.stat().st_size for p in Path(bios_dir).iterdir() if p.is_file()}
    except OSError:
        have = {}
    out = []
    for folder in folders:
        names, words = BIOS.get(SAME_BIOS.get(folder, folder), ((), ""))
        found = any((n in have) if not n.startswith("*") else
                    any(f.endswith(".bin") and size >= int(n[1:]) << 20 for f, size in have.items()) for n in names)
        if names and not found:
            out.append((folder, words))
    return out


class EmulatorSetup:
    """Installs and updates. Everything slow here belongs on a worker thread."""

    def __init__(self, emus, emulation_dir: Path, rom_dir: Path):
        self.emus = emus
        self.emulation_dir, self.rom_dir = Path(emulation_dir), Path(rom_dir)
        self.bios_dir = self.emulation_dir / "bios"
        self.path = config_dir() / "installed-emulators.json"
        try:
            self.mine = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.mine = {}
        self.mine.setdefault("emulators", {})       # id -> {"version", "path"}: what RetroHome installed
        self.mine.setdefault("cores", {})           # core -> date of the copy we have

    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.mine, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    # ------------------------------------------------------------ what's here, what's missing
    @staticmethod
    def can_install(emu_id) -> bool:
        src = SOURCES.get(emu_id)
        if not src:
            return False
        if IS_WINDOWS:
            return bool(src.windows) or emu_id in ("retroarch", "dolphin")
        return IS_LINUX and bool(src.appimage or shutil.which("flatpak"))

    def where(self, emu_id) -> str:
        """Who looks after an installed emulator: "retrohome", "flatpak", "other", or "" if it isn't there."""
        cmd = self.emus.find_standalone(emu_id)
        if not cmd:
            return ""
        path = self.mine["emulators"].get(emu_id, {}).get("path")
        if path and Path(cmd[0]) == Path(path):
            return "retrohome"
        if self._flatpak_here(emu_id):
            return "flatpak"
        return "other"

    @staticmethod
    def _flatpak_here(emu_id):
        from .emulators import _flatpak_installed
        return _flatpak_installed(STANDALONE[emu_id].get("flatpak"))

    def missing_for(self, system):
        """What to install so this console's games start: ["dolphin"], ["retroarch", "ra:snes9x"]...
        Empty when something can already play them, None when RetroHome can't help."""
        prefs = list(system.emus)
        override = (self.emus.overrides.get("systems") or {}).get(system.folder)
        if override:
            return []               # the player set this console up by hand
        if "native" in prefs:
            return []
        for p in prefs:
            if p.startswith("ra:"):
                if self.emus.find_standalone("retroarch") and self.emus.retroarch_core_path(p[3:]):
                    return []
            elif self.emus.find_standalone(p):
                return []
        for p in prefs:
            if p.startswith("ra:"):
                if self.emus.find_standalone("retroarch"):
                    return [p]
                if self.can_install("retroarch"):
                    return ["retroarch", p]
            elif self.can_install(p):
                return [p]
        return None

    def missing(self, systems) -> list:
        """Everything the given consoles still need, without duplicates."""
        out = []
        for system in systems:
            out += [x for x in self.missing_for(system) or [] if x not in out]
        return out

    # ------------------------------------------------------------ installing
    def install(self, what, progress=None, cancel=None):
        """what: an emulator id, or "ra:<core>". progress(done, total) in bytes; total 0 = no idea."""
        progress, cancel = progress or (lambda *a: None), cancel or (lambda: False)
        try:
            if what.startswith("ra:"):
                self._core(what[3:], progress, cancel)
            elif IS_WINDOWS:
                self._windows(what, progress, cancel)
            elif SOURCES[what].appimage:
                self._appimage(what, progress, cancel)
            else:
                self._flatpak(what, cancel)
        except (InstallError, zipfile.BadZipFile) as e:
            raise SetupError(str(e)) from None
        except net.Cancelled:
            raise
        except OSError as e:
            raise SetupError(f"Couldn't download it: {e}") from None
        finally:
            self.emus.reload()

    def name(self, what) -> str:
        if what.startswith("ra:"):
            return f"{what[3:].replace('_', ' ')} core"
        return STANDALONE[what]["name"].split(" /")[0]

    # ---- Flathub
    def _run(self, cmd, cancel=lambda: False, problem="It didn't work"):
        """Run a tool to the end, or until the player cancels."""
        kw = {"creationflags": 0x08000000} if IS_WINDOWS else {}
        with open(cache_dir() / "emulator-setup.log", "a+", encoding="utf-8", errors="replace") as log:
            log.write(f"\n$ {' '.join(cmd)}\n")
            log.flush()
            start = log.tell()
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                    env=system_env(), **kw)
            while proc.poll() is None:
                if cancel():
                    proc.terminate()
                    proc.wait(20)
                    raise net.Cancelled("Cancelled")
                time.sleep(0.1)
            log.seek(start)
            said = [ln.strip() for ln in log.read().splitlines() if ln.strip()]
        if proc.returncode:
            raise SetupError(f"{problem}: {said[-1] if said else f'error {proc.returncode}'}")
        return said

    def _flatpak(self, emu_id, cancel):
        app = STANDALONE[emu_id]["flatpak"]
        if not shutil.which("flatpak"):
            raise SetupError("This system has no Flatpak, which is where RetroHome gets emulators on Linux.")
        self._run(["flatpak", "remote-add", "--user", "--if-not-exists", "flathub", FLATHUB], cancel,
                  "Couldn't reach Flathub")
        self._run(["flatpak", "install", "--user", "--noninteractive", "-y", "flathub", app], cancel,
                  "Flathub couldn't install it")
        # let it see the games and BIOS files, wherever they are (an SD card, usually), and nothing more
        folders = {str(self.emulation_dir), str(self.rom_dir)}
        self._run(["flatpak", "override", "--user", *(f"--filesystem={f}" for f in sorted(folders)), app], cancel)
        self.mine["emulators"][emu_id] = {"version": "", "path": ""}
        self._save()

    # ---- GitHub and the emulators' own sites
    def _release(self, emu_id):
        """-> (version, download URL, file name, checksum) of the newest official build for this system."""
        src = SOURCES[emu_id]
        name = self.name(emu_id)
        if emu_id == "dolphin":
            page = net.get(DOLPHIN_PAGE).decode("utf-8", "replace")
            m = re.search(r"https://dl\.dolphin-emu\.org/releases/([\w.]+)/dolphin-\1-x64\.7z", page)
            if not m:
                raise SetupError("Couldn't find Dolphin's Windows download on dolphin-emu.org.")
            return m[1], m[0], "dolphin.7z", ""
        api = f"https://api.github.com/repos/{src.repo}/releases/"
        rel = net.get_json(api + (f"tags/{src.tag}" if src.tag else "latest"))
        version = rel.get("tag_name") or ""
        if emu_id == "retroarch":
            v = version.lstrip("v")
            return v, RETROARCH_WINDOWS.format(v=v), "RetroArch.7z", ""
        pattern = src.windows if IS_WINDOWS else src.appimage
        asset = next((a for a in rel.get("assets") or [] if re.search(pattern, a.get("name") or "")), None)
        if not asset:
            raise SetupError(f"{name}'s newest release has no download for this system yet.")
        if src.tag:                     # a rolling release: its date is what changes
            version = asset.get("updated_at") or rel.get("published_at") or ""
        return version, asset["browser_download_url"], asset["name"], asset.get("digest") or ""

    def _appimage(self, emu_id, progress, cancel):
        version, url, _, digest = self._release(emu_id)
        dest = Path.home() / "Applications" / f"{self.name(emu_id)}.AppImage"      # where EmuDeck keeps them too
        new = dest.with_name(dest.name + ".new")
        net.download(url, new, progress, cancel, digest)
        new.chmod(0o755)
        os.replace(new, dest)
        self.mine["emulators"][emu_id] = {"version": version, "path": str(dest)}
        self._save()

    def _windows(self, emu_id, progress, cancel):
        version, url, filename, digest = self._release(emu_id)
        work = cache_dir() / "emulator-setup"
        shutil.rmtree(work, ignore_errors=True)
        archive, out = work / filename, work / "files"
        try:
            net.download(url, archive, progress, cancel, digest)
            progress(0, 0)
            self._unpack(archive, out)
            pattern = [p.rpartition("/")[2].lower() for p in STANDALONE[emu_id]["win"]]
            exe = next((e for pat in pattern for e in sorted(out.rglob("*.exe"), key=lambda e: len(e.parts))
                        if re.fullmatch(re.escape(pat).replace(r"\*", ".*"), e.name.lower())), None)
            if not exe:
                raise SetupError(f"{self.name(emu_id)}'s download didn't contain the program.")
            dest = self.emulation_dir / "Emulators" / STANDALONE[emu_id]["win"][0].partition("/")[0].replace("*", "")
            dest.mkdir(parents=True, exist_ok=True)
            if not (dest / exe.name).exists() and emu_id in ("dolphin", "pcsx2", "duckstation"):
                for marker in ("portable.txt", "portable.ini")[:2 if emu_id == "pcsx2" else 1]:
                    (dest / marker).touch()         # keeps its settings beside it, apart from any other copy

            def settings(folder, names):        # the player's own stay as they are
                here = dest / Path(folder).relative_to(exe.parent)
                return [n for n in names if n.lower().endswith((".cfg", ".ini")) and (here / n).exists()]
            shutil.copytree(exe.parent, dest, dirs_exist_ok=True, ignore=settings)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        self.mine["emulators"][emu_id] = {"version": version, "path": str(dest / exe.name)}
        self._save()

    def _unpack(self, archive, out):
        """Windows' own tar opens every kind of .7z, including the ones py7zr can't."""
        tar = shutil.which("tar")
        if archive.suffix == ".7z" and tar:
            out.mkdir(parents=True, exist_ok=True)
            try:
                self._run([tar, "-xf", str(archive), "-C", str(out)])
                return
            except SetupError:
                shutil.rmtree(out, ignore_errors=True)
        try:
            extract(archive, out)
        except InstallError:
            raise
        except Exception as e:          # py7zr has its own family of errors
            raise SetupError(f"Couldn't unpack it: {e}") from None

    # ---- RetroArch's cores
    def cores_dir(self) -> Path:
        ra = self.emus.find_standalone("retroarch") or []
        if IS_WINDOWS:
            if not ra:
                raise SetupError("RetroArch has to be installed first.")
            return Path(ra[0]).parent / "cores"
        if self._flatpak_here("retroarch") or not ra:
            return Path.home() / ".var/app/org.libretro.RetroArch/config/retroarch/cores"
        return Path.home() / ".config/retroarch/cores"

    @staticmethod
    def _core_url(core):
        return CORES.format(os="windows" if IS_WINDOWS else "linux", ext="dll" if IS_WINDOWS else "so", core=core)

    def _core(self, core, progress, cancel):
        zipped = cache_dir() / f"{core}.zip"
        folder = self.cores_dir()
        try:
            headers = net.download(self._core_url(core), zipped, progress, cancel)
            name = f"{core}_libretro" + (".dll" if IS_WINDOWS else ".so")
            folder.mkdir(parents=True, exist_ok=True)
            new = folder / (name + ".new")
            with zipfile.ZipFile(zipped) as z, z.open(name) as src, open(new, "wb") as dst:
                shutil.copyfileobj(src, dst)
            os.replace(new, folder / name)
        except KeyError:
            raise SetupError(f"RetroArch's server sent something unexpected for {core}.") from None
        finally:
            zipped.unlink(missing_ok=True)
        self.mine["cores"][core] = headers.get("last-modified", "")
        self._save()

    # ------------------------------------------------------------ updates
    def updates(self) -> list:
        """What has a newer version. Emulators EmuDeck put there (outside Flathub) are EmuDeck's to update."""
        out = []
        flatpaks = {e for e in SOURCES if self.where(e) == "flatpak"}
        if flatpaks:
            newer = set(self._run(["flatpak", "remote-ls", "--updates", "--app", "--columns=application"],
                                  problem="Couldn't reach Flathub"))
            out += [e for e in sorted(flatpaks) if STANDALONE[e]["flatpak"] in newer]
        for emu_id, info in self.mine["emulators"].items():
            if info.get("path") and self.where(emu_id) == "retrohome" and self._newer(emu_id, info["version"]):
                out.append(emu_id)
        for core, date in self.mine["cores"].items():
            try:
                now = net.head(self._core_url(core)).get("last-modified", "")
            except OSError:
                continue
            if now and now != date and self.emus.retroarch_core_path(core):
                out.append("ra:" + core)
        return out

    def _newer(self, emu_id, version):
        try:
            return self._release(emu_id)[0] != version
        except (OSError, ValueError, SetupError):
            return False

    def update(self, what, progress=None, cancel=None):
        if not what.startswith("ra:") and self.where(what) == "flatpak":
            self._run(["flatpak", "update", "--noninteractive", "-y", STANDALONE[what]["flatpak"]],
                      cancel or (lambda: False), "Flathub couldn't update it")
        else:
            self.install(what, progress, cancel)
