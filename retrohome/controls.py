"""One button setup for every emulator.

RetroArch and PPSSPP recognise controllers by themselves. Dolphin, PCSX2 and DuckStation start without
any buttons assigned, so RetroHome writes the same layout into their settings: buttons sit where they
sat on the original controller. Everything it changes is copied first, and `undo` puts it back.

The button combos (menu, save, load...) don't live in the emulators at all: see ingame.py.
"""
import json
import os
import shutil
from pathlib import Path

from .emulators import STANDALONE, _flatpak_installed
from .paths import IS_WINDOWS, config_dir

WRITES = ("dolphin", "pcsx2", "duckstation")            # emulators whose controls RetroHome can set up
AUTOMATIC = ("retroarch", "ppsspp")                     # these need no help

# Names Steam and the systems give to the same controls, so a docked pad works as well as the Deck's own
PAD_NAMES = ("Steam Virtual Gamepad", "Steam Deck Controller", "Microsoft X-Box 360 pad 0", "Xbox 360 Controller",
             "Xbox One Controller", "Xbox Series X Controller", "PS4 Controller", "PS5 Controller",
             "DualSense Wireless Controller", "Nintendo Switch Pro Controller", "Google Stadia Controller")


# ---------------------------------------------------------------- .ini files
def edit_ini(text: str, changes: dict) -> str:
    """Set {section: {key: value}} and leave every other line exactly as it was."""
    left = {sec: dict(keys) for sec, keys in changes.items()}
    done = set()                    # (section, key) already written: a second line for it goes away
    out, section = [], None

    def finish():
        """Leaving a section: add the keys it didn't have yet, above its trailing blank lines."""
        new = left.pop(section, {})
        at = len(out)
        while at and not out[at - 1].strip():
            at -= 1
        out[at:at] = [f"{k} = {v}" for k, v in new.items()]
    for line in text.splitlines():
        bare = line.strip()
        if bare.startswith("[") and bare.endswith("]"):
            finish()
            section = bare[1:-1]
        elif "=" in bare and not bare.startswith((";", "#")):
            key = bare.split("=", 1)[0].strip()
            if key in left.get(section, {}):
                line = f"{key} = {left[section].pop(key)}"
                done.add((section, key))
            elif (section, key) in done:
                continue
        out.append(line)
    finish()
    for section, keys in left.items():
        if keys:
            out += [*([""] if out else []), f"[{section}]", *(f"{k} = {v}" for k, v in keys.items())]
    return "\n".join(out) + "\n"


def read_ini(path: Path) -> dict:
    """{section: {key: value}}; the last one wins when a key is there twice."""
    data, section = {}, ""
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return data
    for line in map(str.strip, text.splitlines()):
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
        elif "=" in line and not line.startswith((";", "#")):
            k, v = line.split("=", 1)
            data.setdefault(section, {})[k.strip()] = v.strip()
    return data


# ---------------------------------------------------------------- where each emulator keeps its settings
def settings_dir(emu_id: str, emus) -> Path | None:
    """The folder with an installed emulator's settings, whether or not it exists yet."""
    cmd = emus.find_standalone(emu_id)
    if not cmd:
        return None
    if IS_WINDOWS:
        beside = Path(cmd[0]).parent
        portable = any((beside / m).exists() for m in ("portable.txt", "portable.ini"))
        docs = Path(os.environ.get("USERPROFILE") or Path.home()) / "Documents"
        if emu_id == "retroarch":
            return beside
        if emu_id == "dolphin":
            if portable or (beside / "User").is_dir():
                return beside / "User" / "Config"
            old = docs / "Dolphin Emulator"
            return (old if old.is_dir() else Path(os.environ.get("APPDATA", docs)) / "Dolphin Emulator") / "Config"
        if emu_id == "pcsx2":
            return (beside if portable else docs / "PCSX2") / "inis"
        if emu_id == "duckstation":
            return beside if portable else docs / "DuckStation"
        return None
    flatpak = STANDALONE[emu_id].get("flatpak")
    boxed = _flatpak_installed(flatpak) and not cmd[0].endswith(".AppImage")
    config = Path.home() / ".var/app" / flatpak / "config" if boxed else \
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    if emu_id == "duckstation" and not boxed:
        return Path.home() / ".local/share/duckstation"
    return {"retroarch": config / "retroarch", "dolphin": config / "dolphin-emu", "pcsx2": config / "PCSX2/inis",
            "duckstation": config / "duckstation", "ppsspp": config / "ppsspp/PSP/SYSTEM"}.get(emu_id)


# ---------------------------------------------------------------- the layout, in each emulator's words
def _dolphin_input(names, pads):
    """An expression that is true for this button on any of the pads."""
    return " | ".join(f"`{d}:{n}`" for d in pads for n in names)


def _dolphin(folder: Path, bios: Path, pads) -> dict:
    devices = [f"SDL/0/{p}" for p in dict.fromkeys([*pads, *PAD_NAMES])]

    def b(name):
        return _dolphin_input([name], devices)

    def xi(name, xinput):           # on Windows, Xbox pads also answer to XInput, with its own names
        return b(name) + (f" | `XInput/0/Gamepad:{xinput}`" if IS_WINDOWS else "")
    south, east, west, north = (xi(f"Button {d}", f"Button {x}") for d, x in zip("SEWN", "ABXY", strict=True))
    lt, rt, ls, rs = (xi(n, n) for n in ("Trigger L", "Trigger R", "Shoulder L", "Shoulder R"))
    start, back, pad = xi("Start", "Start"), xi("Back", "Back"), {
        way: xi(f"Pad {c}", f"Pad {c}") for way, c in zip(("Up", "Down", "Left", "Right"), "NSWE", strict=True)}

    def stick(side):
        return {way: xi(f"{side} {axis}", f"{side} {axis}")
                for way, axis in (("Up", "Y+"), ("Down", "Y-"), ("Left", "X-"), ("Right", "X+"))}
    left, right, device = stick("Left"), stick("Right"), devices[0]
    gc = {"Device": device, "Buttons/A": south, "Buttons/B": west, "Buttons/X": east, "Buttons/Y": north,
          "Buttons/Z": rs, "Buttons/Start": start, "Triggers/L": lt, "Triggers/R": rt,
          "Triggers/L-Analog": lt, "Triggers/R-Analog": rt,
          **{f"Main Stick/{k}": v for k, v in left.items()}, **{f"C-Stick/{k}": v for k, v in right.items()},
          **{f"D-Pad/{k}": v for k, v in pad.items()}}
    wii = {"Device": device, "Source": "1", "Extension": "Nunchuk",
           "Buttons/A": south, "Buttons/B": rt, "Buttons/1": west, "Buttons/2": north, "Buttons/-": back,
           "Buttons/+": start, **{f"D-Pad/{k}": v for k, v in pad.items()},
           **{f"IR/{k}": v for k, v in right.items()}, "Shake/X": rs, "Shake/Y": rs, "Shake/Z": rs,
           "Nunchuk/Buttons/C": ls, "Nunchuk/Buttons/Z": lt,
           **{f"Nunchuk/Stick/{k}": v for k, v in left.items()}}
    return {folder / "GCPadNew.ini": {"GCPad1": gc}, folder / "WiimoteNew.ini": {"Wiimote1": wii},
            folder / "Dolphin.ini": {"Core": {"SIDevice0": "6"}, "Analytics": {"PermissionAsked": "True"}}}


def _dualshock(face) -> dict:
    """PCSX2 and DuckStation describe a PlayStation pad the same way, apart from the face buttons."""
    south, east, west, north = face
    names = {"Up": "DPadUp", "Down": "DPadDown", "Left": "DPadLeft", "Right": "DPadRight", "Cross": south,
             "Circle": east, "Square": west, "Triangle": north, "Select": "Back", "Start": "Start",
             "L1": "LeftShoulder", "R1": "RightShoulder", "L2": "+LeftTrigger", "R2": "+RightTrigger",
             "L3": "LeftStick", "R3": "RightStick", "LUp": "-LeftY", "LDown": "+LeftY", "LLeft": "-LeftX",
             "LRight": "+LeftX", "RUp": "-RightY", "RDown": "+RightY", "RLeft": "-RightX", "RRight": "+RightX"}
    return {k: f"SDL-0/{v}" for k, v in names.items()}


def _pcsx2(folder: Path, bios: Path, pads) -> dict:
    face = ("FaceSouth", "FaceEast", "FaceWest", "FaceNorth")
    changes = {"InputSources": {"SDL": "true"}, "Pad1": {"Type": "DualShock2", **_dualshock(face)},
               # keys, because RetroHome presses them when it sees a combo (ingame.py)
               "Hotkeys": {"SaveStateToSlot": "Keyboard/F1", "LoadStateFromSlot": "Keyboard/F3",
                           "ToggleTurbo": "Keyboard/Tab"}}
    if not (folder / "PCSX2.ini").exists():             # brand new: skip its set-up questions
        changes["UI"] = {"SettingsVersion": "1", "SetupWizardIncomplete": "false"}
        changes["Folders"] = {"Bios": str(bios)}
    return {folder / "PCSX2.ini": changes}


def _duckstation(folder: Path, bios: Path, pads) -> dict:
    changes = {"InputSources": {"SDL": "true"}, "Pad1": {"Type": "AnalogController", **_dualshock("ABXY")},
               "Hotkeys": {"SaveSelectedSaveState": "Keyboard/F2", "LoadSelectedSaveState": "Keyboard/F1",
                           "ToggleFastForward": "Keyboard/Tab"}}
    if not (folder / "settings.ini").exists():
        changes["Main"] = {"SettingsVersion": "3", "SetupWizardIncomplete": "false"}
        changes["BIOS"] = {"SearchDirectory": str(bios)}
    return {folder / "settings.ini": changes}


LAYOUTS = {"dolphin": _dolphin, "pcsx2": _pcsx2, "duckstation": _duckstation}


# ---------------------------------------------------------------- writing and undoing
class Controls:
    def __init__(self, emus, bios_dir: Path):
        self.emus, self.bios_dir = emus, Path(bios_dir)
        self.backups = config_dir() / "emulator-backups"

    def _note(self, emu_id) -> Path:
        return self.backups / emu_id / "before.json"

    def applied(self, emu_id) -> bool:
        return self._note(emu_id).exists()

    def is_set_up(self, emu_id) -> bool:
        """Someone (EmuDeck, the player) has already given this emulator settings."""
        folder = settings_dir(emu_id, self.emus)
        main = {"dolphin": "GCPadNew.ini", "pcsx2": "PCSX2.ini", "duckstation": "settings.ini"}.get(emu_id)
        return bool(folder and main and (folder / main).exists())

    def apply(self, emu_id, pads=()):
        """Write RetroHome's layout. The first time, the files as they were are kept for undo()."""
        folder = settings_dir(emu_id, self.emus)
        if emu_id not in LAYOUTS or not folder:
            return False
        files = LAYOUTS[emu_id](folder, self.bios_dir, pads)
        note = self._note(emu_id)
        if not note.exists():
            note.parent.mkdir(parents=True, exist_ok=True)
            before = {}
            for i, path in enumerate(files):
                copy = f"{i}-{path.name}" if path.exists() else ""
                if copy:
                    shutil.copy2(path, note.parent / copy)
                before[str(path)] = copy
            note.write_text(json.dumps(before, indent=2), encoding="utf-8")
        for path, changes in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            old = path.read_text(encoding="utf-8-sig", errors="surrogateescape") if path.exists() else ""
            new = path.with_name(path.name + ".rh-new")
            new.write_text(edit_ini(old, changes), encoding="utf-8", errors="surrogateescape")
            new.replace(path)
        return True

    def undo(self, emu_id):
        note = self._note(emu_id)
        try:
            before = json.loads(note.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        for path, copy in before.items():
            if copy:
                shutil.copy2(note.parent / copy, path)
            else:
                Path(path).unlink(missing_ok=True)
        shutil.rmtree(note.parent, ignore_errors=True)
        return True


# ---------------------------------------------------------------- Nintendo's A and B
# RetroArch core folder name -> it's a Nintendo console whose A is on the right and B at the bottom
NINTENDO_CORES = ("Mesen", "Nestopia", "FCEUmm", "Snes9x", "bsnes", "Gambatte", "SameBoy", "mGBA", "melonDS DS",
                  "melonDS")
SWAP = {"input_player1_btn_a": "0", "input_player1_btn_b": "8", "input_player1_btn_x": "1", "input_player1_btn_y": "9"}


def set_nintendo_letters(emus, by_letter: bool):
    """By default Nintendo's A is the right-hand button, as on their controllers. by_letter: A is
    whichever button says A. Uses RetroArch's per-core remaps; ones the player made are left alone."""
    folder = settings_dir("retroarch", emus)
    if not folder:
        return
    ours = "".join(f'{k} = "{v}"\n' for k, v in SWAP.items())
    for core in NINTENDO_CORES:
        path = folder / "config" / "remaps" / core / f"{core}.rmp"
        mine = path.exists() and path.read_text(encoding="utf-8", errors="replace") == ours
        if by_letter and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(ours, encoding="utf-8")
        elif mine and not by_letter:
            path.unlink()
