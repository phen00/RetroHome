"""Notices achievements the moment they're earned, and hands them to the pop-up (popup.py).

RetroArch writes each one to its log, so that is instant and works offline. For every emulator,
RetroAchievements is also asked every so often what came in; whichever is first counts.
"""
import json
import re
import subprocess
import sys

from . import net
from .emulators import emulator_log
from .paths import FROZEN, cache_dir, resource, system_env
from .retroach import badge_url

LOG_EVERY, ASK_EVERY = 0.4, 20.0        # seconds
AWARDED = re.compile(r"(?i)award(?:ing|ed) (?:cheevo|achievement) #?(\d+)")


def percent_of(prog, ach):
    """How many percent of the game's players have it, or None."""
    try:
        have, players = int(ach.get("NumAwarded") or 0), int(prog.get("NumDistinctPlayers") or 0)
    except (TypeError, ValueError):
        return None
    return min(100.0, 100.0 * have / players) if have and players else None


class PopUp:
    """The helper program. It's ready before the first achievement, and closes with the game."""

    def __init__(self):
        cmd = [sys.executable, "--popup"] if FROZEN else [sys.executable, "-m", "retrohome.popup"]
        # its own copy of RetroHome: the environment is ours to share, except what a game must not see
        env = system_env() if not FROZEN else None
        with open(cache_dir() / "popup.log", "w", encoding="utf-8") as log:
            self.proc = subprocess.Popen(cmd, cwd=None if FROZEN else str(resource()), env=env, text=True,
                                         encoding="utf-8", stdin=subprocess.PIPE, stdout=log,
                                         stderr=subprocess.STDOUT)

    def show(self, item):
        try:
            self.proc.stdin.write(json.dumps(item) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            pass                        # it couldn't open a window here: popup.log says why

    def close(self):
        """It finishes what it's showing first."""
        try:
            self.proc.stdin.close()
        except OSError:
            pass


class Unlocks:
    """Lives as long as one game is played. tick() is called from the main loop."""

    def __init__(self, app, game, emulator, popup=None):
        self.app, self.game, self.emulator = app, game, emulator
        self.client = app.ra.client
        self.popup = popup or PopUp()
        self.shown = set()              # achievement ids that had their pop-up
        self.known = None               # what RetroAchievements already listed when we started
        self.read = 0                   # how far into the log we are
        self.rest = ""
        self.next_log = self.next_ask = app.t
        self.asking = False
        app.ra.game_progress(game.ra_game_id)       # names, badges and percentages

    @property
    def achievements(self):
        return (self.app.ra.progress.get(self.game.ra_game_id) or {}).get("Achievements") or {}

    def tick(self):
        t = self.app.t
        if self.emulator == "retroarch" and t >= self.next_log:
            self.next_log = t + LOG_EVERY
            for found in AWARDED.findall(self._new_log()):
                if found in self.achievements:      # the log also has achievements from tests and other sets
                    self.show(self.achievements[found])
        if t >= self.next_ask and not self.asking and self.client:
            self.next_ask, self.asking = t + ASK_EVERY, True
            self.app.tasks.submit(self.client.recent_achievements, 5, callback=self._answer, error=self._no_answer)

    def _new_log(self):
        """Whole lines that were added since the last time."""
        try:
            with open(emulator_log(), "rb") as f:
                f.seek(self.read)
                data = f.read(1 << 20)
        except OSError:
            return ""
        self.read += len(data)
        text = self.rest + data.decode("utf-8", "replace")
        text, _, self.rest = text.rpartition("\n")
        return text

    def _no_answer(self, _):
        self.asking = False             # offline, or the site is busy: ask again later

    def _answer(self, rows):
        self.asking = False
        now = {(str(r.get("AchievementID")), str(r.get("HardcoreMode"))): r for r in rows
               if str(r.get("GameID")) == str(self.game.ra_game_id)}
        if self.known is not None:
            for key in now.keys() - self.known:
                self.show(self.achievements.get(key[0]) or now[key], key[0])
        self.known = (self.known or set()) | now.keys()

    def show(self, ach, ach_id=None):
        ach_id = str(ach_id or ach.get("ID"))
        if ach_id in self.shown:
            return
        self.shown.add(ach_id)
        prog = self.app.ra.progress.get(self.game.ra_game_id) or {}
        item = {"title": ach.get("Title") or "", "description": ach.get("Description") or "",
                "percent": percent_of(prog, ach), "badge": "", "sound": self.app.config["popup_sound"]}
        popup, name = self.popup, str(ach.get("BadgeName") or "")

        def send():
            if name:
                path = cache_dir() / "web" / f"badge-{name}.png"
                try:
                    if path.exists() or net.download_image(badge_url(name), path, timeout=4):
                        item["badge"] = str(path)
                except OSError:
                    pass                # offline: show it without its picture
            popup.show(item)
        self.app.tasks.submit(send)

    def close(self):
        self.popup.close()
