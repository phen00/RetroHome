"""New achievement sets on RetroAchievements: see them, open their achievements, or get the game."""
from pathlib import Path

from ...installer import folder_for_console
from .. import gfx
from ..screen import Screen
from ..widgets import list_rows, move
from .achievements import Achievements
from .browser_host import get_game
from .common import ago, draw_icon_slot, url_image


class NewSetsScreen(Screen):
    quick_menu = True

    def __init__(self, app):
        super().__init__(app)
        self.sel = 0
        self.scroll = 0
        self._folders = {}      # console id -> roms folder, or None
        app.new_sets.refresh()

    @property
    def items(self):
        return self.app.new_sets.list

    def _folder(self, item):
        cid = item["ConsoleID"]
        if cid not in self._folders:
            self._folders[cid] = folder_for_console(cid, Path(self.app.config["rom_dir"]))
        return self._folders[cid]

    def on_action(self, a):
        items = self.items
        if a == "b":
            self.app.pop()
        elif a == "y":
            self.app.new_sets.refresh(force=True)
            self.app.toast("Refreshing…")
        elif not items:
            return
        elif a in ("up", "down", "lb", "rb"):
            self.sel = move(self.sel, a, len(items), 8)
        elif a == "a":
            self.app.push(Achievements.for_ra_game(self.app, items[self.sel]))
        elif a == "x":
            it = items[self.sel]
            get_game(self.app, it["GameID"], it["Title"], self._folder(it), it["ConsoleName"])

    def draw(self, s):
        ns = self.app.new_sets
        gfx.blit_text(s, "New on RetroAchievements", (60, 30), 34, gfx.TEXT, True)
        gfx.blit_text(s, "Achievement sets added to the site most recently", (60, 74), 16, gfx.TEXT_DIM)
        items = self.items
        if not items:
            msg = ns.error or ("Loading…" if ns.loading or not ns.loaded else "Nothing new right now.")
            gfx.blit_text(s, msg, (60, 130), 20, gfx.RED if ns.error else gfx.TEXT_FAINT)
            return
        have = self.app.library.by_ra
        for i, r in list_rows(self, s, len(items), 118, 80):
            it = items[i]
            draw_icon_slot(s, (r.x + 7, r.y + 7, 56, 56), url_image(self.app, it["icon"], 56, radius=8), 8)
            gfx.blit_text(s, it["Title"], (r.x + 80, r.y + 10), 20, gfx.TEXT, True, max_w=r.w - 420)
            sub = "  ·  ".join(b for b in (it["ConsoleName"], f"by {it['author']}" if it["author"] else "") if b)
            gfx.blit_text(s, sub, (r.x + 80, r.y + 38), 15, gfx.TEXT_DIM, max_w=r.w - 420)
            tag, col = ("In your library", gfx.accent) if it["GameID"] in have else \
                ("Not in your library" if self._folder(it) else "No roms folder", gfx.TEXT_FAINT)
            gfx.blit_text(s, tag, (r.right - 24, r.y + 14), 15, col, True, anchor="topright")
            if it["added"]:
                gfx.blit_text(s, f"Added {ago(it['added'])}", (r.right - 24, r.y + 40), 14, gfx.TEXT_FAINT,
                              anchor="topright")

    def hints(self):
        h = []
        if self.items:
            here = self.items[min(self.sel, len(self.items) - 1)]["GameID"] in self.app.library.by_ra
            h = [("a", "Achievements"), ("x", "Play" if here else "Get game")]
        return [*h, ("y", "Refresh"), ("b", "Back")]
