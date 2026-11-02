"""Read the game code and title stored inside GameCube / Wii disc images.

Every Nintendo optical disc starts with a header holding a 6-character game code ("RMGE01") and the
game's name ("Super Mario Galaxy"). Downloads are often named only by that code
("Super Mario Galaxy [RMGE01]/RMGE01.wbfs"), so RetroHome reads the name from the disc itself to
show the right title, find artwork and match the RetroAchievements set.

Formats: ISO/GCM (plain), WBFS (disc header after the WBFS header), RVZ/WIA (an uncompressed copy of
the disc header in the file header), CISO (data from 0x8000). GCZ is compressed: not read.
"""
import re
import struct
from pathlib import Path

WII_MAGIC = 0x5D1C9EA3      # at 0x18 of a Wii disc header
GC_MAGIC = 0xC2339F3D       # at 0x1C of a GameCube disc header
CODE_RE = re.compile(r"^[A-Z0-9]{6}$")


def _parse_header(h: bytes):
    """-> (code, name, 'wii'|'gc') from the first 0x60+ bytes of a disc, or None."""
    if len(h) < 0x60:
        return None
    wii = struct.unpack(">I", h[0x18:0x1C])[0] == WII_MAGIC
    gc = struct.unpack(">I", h[0x1C:0x20])[0] == GC_MAGIC
    if not (wii or gc):
        return None
    code = h[:6].decode("ascii", "replace")
    raw = h[0x20:0x60].split(b"\0", 1)[0]
    try:
        name = raw.decode("utf-8")
    except UnicodeDecodeError:
        name = raw.decode("shift_jis", "replace")      # Japanese discs
    name = re.sub(r"\s+", " ", name).strip()
    if not CODE_RE.match(code):
        code = ""
    return code, name, "wii" if wii else "gc"


def read_disc_info(path: Path):
    """-> (game_code, internal_name, kind) for a GameCube / Wii image, or None."""
    try:
        with open(path, "rb") as f:
            head = f.read(0x100)
            magic = head[:4]
            if magic == b"WBFS":
                sector = 1 << head[8]                      # hd_sec_sz_s
                f.seek(sector)
                return _parse_header(f.read(0x100))
            if magic in (b"RVZ\x01", b"WIA\x01"):
                return _parse_header(head[0x58:0x58 + 0x80])   # wia_disc_t.dhead after the 0x48 file head
            if magic == b"CISO":
                f.seek(0x8000)
                return _parse_header(f.read(0x100))
            return _parse_header(head)
    except OSError:
        return None
