"""Emulators: what's installed, what your games still need, updates, and the shared button layout."""
import threading
from collections import deque

import pygame

from ... import net
from ...controls import AUTOMATIC, LAYOUTS, set_nintendo_letters
from ...emusetup import SOURCES, SetupError, missing_bios
from ...ingame import ACTIONS, clean_combos
from ...padstyle import combo_label
from .. import gfx
from ..screen import Screen
from ..widgets import list_rows, move
from .menu import Menu


class Installs:
    """Downloads one thing after another in the background, whatever screen is open."""

    def __init__(self, app):
        self.app = app
        self.waiting = deque()      # (what, is it an update)
        self.current = ""
        self.done = self.total = 0
        self.failed = {}            # what -> why
        self.updates = None         # what has a newer version; None = haven't looked
        self.checking = False
        self._cancel = threading.Event()
        self._then = []             # called with True / False once everything is in

    @property
    def busy(self):
        return bool(self.current or self.waiting)

    def add(self, things, update=False, then=None):
        for x in things:
            if x != self.current and all(x != w for w, _ in self.waiting):
                self.waiting.append((x, update))
        if then:
            self._then.append(then)
        self._next()

    def cancel(self):
        self.waiting.clear()
        self._cancel.set()

    def state(self, what):
        if what == self.current:
            if self.total:
                return f"{100 * self.done // self.total}%"
            return "Installing…"
        return "Waiting" if any(what == w for w, _ in self.waiting) else ""

    def _next(self):
        if self.current:
            return
        if not self.waiting:
            then, self._then = self._then, []
            for fn in then:
                fn(not self.failed)
            return
        self.current, update = self.waiting.popleft()
        self.done = self.total = 0
        self._cancel.clear()
        what, setup, app = self.current, self.app.setup, self.app
        self.failed.pop(what, None)

        def progress(done, total):
            self.done, self.total = done, total

        def work():
            (setup.update if update else setup.install)(what, progress, self._cancel.is_set)
            if not update and what in LAYOUTS and not app.controls.is_set_up(what):
                app.controls.apply(what, app.input.names)       # it has no buttons yet: give it ours
            if what == "retroarch" and app.config["nintendo_letters"]:
                set_nintendo_letters(app.emus, True)

        def ok(_):
            self.current = ""
            if self.updates and what in self.updates:
                self.updates.remove(what)
            if not self.waiting:
                app.toast(f"{setup.name(what)} is ready")
            self._next()

        def bad(e):
            self.current = ""
            if not isinstance(e, net.Cancelled):
                self.failed[what] = str(e)
                app.toast(f"{setup.name(what)} didn't install")
            else:
                self.failed[what] = "Cancelled"
            if what == "retroarch":                 # its cores are no use without it
                self.waiting = deque(w for w in self.waiting if not w[0].startswith("ra:"))
            self._next()
        app.tasks.submit(work, callback=ok, error=bad)

    def check_updates(self):
        if self.checking or self.busy:
            return
        self.checking = True

        def ok(found):
            self.checking, self.updates = False, found
            if not found:
                self.app.toast("Your emulators are up to date")

        def bad(e):
            self.checking = False
            self.app.toast(str(e) if isinstance(e, SetupError) else "Couldn't look for updates")
        self.app.tasks.submit(self.app.setup.updates, callback=ok, error=bad)


class EmulatorList(Screen):
    def __init__(self, app):
        super().__init__(app)
        self.sel = self.scroll = 0
        self._seen = None
        self._build()

    def on_resume(self):
        self._build()

    def _games(self):
        """{console: number of games} in the library."""
        count = {}
        for g in self.app.library.all:
            count[g.system.folder] = count.get(g.system.folder, 0) + 1
        return count

    def _build(self):
        app, setup, jobs = self.app, self.app.setup, self.app.installs
        games = self._games()
        systems = {g.system.folder: g.system for g in app.library.all}
        self.missing = setup.missing(systems.values())
        self.rows = []              # (label, detail, note, action)
        if self.missing:
            names = ", ".join(setup.name(x) for x in self.missing if not x.startswith("ra:")) or "RetroArch cores"
            self.rows.append(("Install what your games need", names, "", lambda: jobs.add(self.missing)))
        if jobs.updates:
            self.rows.append((f"Update {len(jobs.updates)}", ", ".join(setup.name(x) for x in jobs.updates), "",
                              lambda: jobs.add(list(jobs.updates), update=True)))
        else:
            self.rows.append(("Check for updates", "", "Checking…" if jobs.checking else "", jobs.check_updates))
        for emu_id, src in SOURCES.items():
            here = setup.where(emu_id)
            if not here and not setup.can_install(emu_id):
                continue
            n = sum(c for f, c in games.items() if self._plays(emu_id, systems[f]))
            note = jobs.state(emu_id) or ("Update available" if emu_id in (jobs.updates or ()) else
                                          "Installed" if here else "Not installed")
            detail = src.plays + (f". {n} game{'s' if n != 1 else ''}" if n else "")
            if emu_id in jobs.failed:
                detail = jobs.failed[emu_id]
            self.rows.append((setup.name(emu_id), detail, note,
                              lambda e=emu_id, h=here: self._open(e) if h else jobs.add([e])))
        for folder, words in missing_bios(setup.bios_dir, systems):
            self.rows.append((f"{systems[folder].name} needs a file", f"Put {words} in {setup.bios_dir}", "Missing",
                              lambda f=folder, w=words: self._bios(systems[f], w)))
        self._seen = self._now()

    @staticmethod
    def _plays(emu_id, system):
        return any(p == emu_id or (emu_id == "retroarch" and p.startswith("ra:")) for p in system.emus[:1])

    def _now(self):
        """Changes when the list has to be made again."""
        j = self.app.installs
        return j.current, len(j.waiting), len(j.failed), j.checking, tuple(j.updates or ()), j.state(j.current)

    def _bios(self, system, words):
        self.app.dialog(f"{system.name} needs a file",
                        f"Its games only start with {words}, copied from the console itself. RetroHome isn't allowed "
                        f"to download it. Put it in {self.app.setup.bios_dir}")

    def _open(self, emu_id):
        app, setup, jobs = self.app, self.app.setup, self.app.installs
        items, back = [], app.pop

        def then(fn):
            return lambda: (back(), fn())
        where = setup.where(emu_id)
        if emu_id in (jobs.updates or ()):
            items.append(("Update", "A newer version is out", then(lambda: jobs.add([emu_id], update=True))))
        if emu_id in LAYOUTS:
            if app.controls.applied(emu_id):
                items.append(("Set up the buttons again", "If they stopped working, or for a new controller",
                              then(lambda: self._buttons(emu_id))))
                items.append(("Undo RetroHome's buttons", "Puts its settings back as they were",
                              then(lambda: self._undo(emu_id))))
            else:
                items.append(("Use RetroHome's buttons", "The same layout and combos as your other emulators. "
                              "You can undo this", then(lambda: self._buttons(emu_id))))
        note = {"retrohome": "Installed by RetroHome", "flatpak": "Installed from Flathub"}.get(
            where, "Installed by EmuDeck or by hand. Update it there")
        if emu_id in AUTOMATIC:
            note += ". It sets up your controller by itself"
        items.append(("Back", "", back))
        app.push(Menu(app, setup.name(emu_id), note, items, on_back=back))

    def _buttons(self, emu_id):
        try:
            done = self.app.controls.apply(emu_id, self.app.input.names)
        except OSError as e:
            self.app.dialog("Couldn't change its settings", str(e))
            return
        self.app.toast("Buttons set up" if done else "Couldn't find its settings")

    def _undo(self, emu_id):
        try:
            self.app.controls.undo(emu_id)
        except OSError as e:
            self.app.dialog("Couldn't put them back", str(e))
            return
        self.app.toast("Its own buttons are back")

    def on_action(self, a):
        if a == "b":
            self.app.pop()
        elif a == "x" and self.app.installs.busy:
            self.app.installs.cancel()
        elif a in ("up", "down", "lb", "rb"):
            self.sel = move(self.sel, a, len(self.rows), 5)
        elif a == "a":
            self.rows[self.sel][3]()

    def update(self, dt):
        if self._now() != self._seen:
            self._build()
            self.sel = min(self.sel, len(self.rows) - 1)

    def draw(self, s):
        gfx.blit_text(s, "Emulators", (120, 40), 38, gfx.TEXT, True)
        for i, r in list_rows(self, s, len(self.rows), 116, 74, margin=120, bottom=70):
            label, detail, note, _ = self.rows[i]
            w = gfx.blit_text(s, note, (r.right - 24, r.centery), 17,
                              gfx.TEXT_FAINT if note == "Not installed" else gfx.TEXT_DIM, anchor="midright").w
            if detail:
                gfx.blit_text(s, label, (r.x + 24, r.y + 9), 21, gfx.TEXT, True, max_w=r.w - 80 - w)
                gfx.blit_text(s, detail, (r.x + 24, r.y + 37), 16, gfx.TEXT_DIM, max_w=r.w - 80 - w)
            else:
                gfx.blit_text(s, label, (r.x + 24, r.centery), 21, gfx.TEXT, True, anchor="midleft")

    def hints(self):
        return [("a", "Select"), *([("x", "Stop")] if self.app.installs.busy else []), ("b", "Back")]


class InstallAndPlay(Screen):
    """Getting an emulator because a game was started without it."""
    lively = True

    def __init__(self, app, things, game, disc_path):
        super().__init__(app)
        self.things, self.game, self.disc_path = things, game, disc_path
        self.over = False
        app.installs.failed.clear()
        app.installs.add(things, then=self._finished)

    def _finished(self, ok):
        self.over = True
        if self.app.top is not self:
            return
        if ok:
            self.app.pop()
            self.app.launch(self.game, self.disc_path)

    def on_action(self, a):
        if a == "b":
            if not self.over:
                self.app.installs.cancel()
            self.app.pop()

    def draw(self, s):
        jobs, cx, cy = self.app.installs, gfx.W // 2, gfx.H // 2
        failed = next((why for x, why in jobs.failed.items() if x in self.things), "") if self.over else ""
        if failed:
            gfx.blit_text(s, "It didn't install", (cx, cy - 70), 34, gfx.TEXT, True, anchor="center")
            for i, ln in enumerate(gfx.wrap(failed, 19, 800, max_lines=4)):
                gfx.blit_text(s, ln, (cx, cy - 14 + i * 28), 19, gfx.TEXT_DIM, anchor="center")
            return
        name = self.app.setup.name(jobs.current or self.things[-1])
        gfx.blit_text(s, f"Installing {name}", (cx, cy - 70), 34, gfx.TEXT, True, max_w=1000, anchor="center")
        gfx.blit_text(s, f"{self.game.display_title} starts when it's done", (cx, cy - 22), 19, gfx.TEXT_DIM,
                      max_w=1000, anchor="center")
        r = pygame.Rect(cx - 260, cy + 24, 520, 6)
        if jobs.total:
            gfx.progress_bar(s, r, jobs.done / jobs.total, gfx.accent)
        else:                       # no idea how long: a light that keeps moving
            gfx.progress_bar(s, r, 0, gfx.accent)
            t = (self.app.t * 0.6) % 1.0
            gfx.rrect(s, gfx.accent, (r.x + int(t * (r.w - 120)), r.y, 120, r.h), 3)

    def hints(self):
        return [("b", "Close" if self.over else "Cancel")]


def offer_install(app, game, disc_path=None) -> bool:
    """A game that can't start for want of an emulator: offer to get it. False if that won't help."""
    things = app.setup.missing_for(game.system) if app.setup else None
    if not things:
        return False
    first = next((x for x in things if not x.startswith("ra:")), things[0])
    app.dialog(f"Install {app.setup.name(first)}?",
               f"{game.system.name} games need it. The game starts when it's done.",
               [("Install and play", lambda: app.push(InstallAndPlay(app, things, game, disc_path))), ("Cancel", None)])
    return True


# ---------------------------------------------------------------- combos
class ComboSettings(Screen):
    """Change the in-game combos by pressing them."""
    WAIT = 6.0

    def __init__(self, app):
        super().__init__(app)
        self.sel = self.scroll = 0
        self.listening = None       # the action whose new combo we're waiting for
        self.held, self.best, self.left = [], [], 0.0

    @property
    def combos(self):
        return clean_combos(self.app.config["combos"])

    def _save(self, action, buttons):
        new = {**self.app.config["combos"], action: buttons}
        others = [a for a, b in self.combos.items() if a != action and buttons and set(b) == set(buttons)]
        for a in others:            # one combo can't do two things
            new[a] = []
        self.app.config["combos"] = new
        if others:
            self.app.toast(f"{ACTIONS[others[0]]} has no combo now")

    def on_event(self, e):
        press = self.app.input.pressed(e) if self.listening else None
        if not press:
            return
        button, down = press
        if down and button not in self.held:
            self.held.append(button)
            if len(self.held) > len(self.best):
                self.best = list(self.held)
        elif not down and button in self.held:
            self.held.remove(button)
            if not self.held and len(self.best) > 1:        # all let go: that was it
                self._save(self.listening, self.best[:4])
                self.listening = None
            elif not self.held:
                self.best = []

    def update(self, dt):
        if self.listening:
            self.left -= dt
            if self.left <= 0:
                self.listening = None

    def on_action(self, a):
        if self.listening:
            return
        names = list(ACTIONS)
        if a == "b":
            self.app.pop()
        elif a in ("up", "down"):
            self.sel = move(self.sel, a, len(names) + 1)
        elif a == "a" and self.sel == len(names):
            self.app.config["combos"] = {}
            self.app.toast("Back to the standard combos")
        elif a == "a":
            self.listening, self.left = names[self.sel], self.WAIT
            self.held, self.best = [], []
        elif a == "x" and self.sel < len(names) and names[self.sel] != "menu":
            self._save(names[self.sel], [])

    def draw(self, s):
        gfx.blit_text(s, "Button combos", (120, 40), 38, gfx.TEXT, True)
        gfx.blit_text(s, "Work the same in every game you start from RetroHome", (120, 90), 19, gfx.TEXT_DIM)
        rows = [*ACTIONS.items(), ("", "Use the standard combos")]
        family = self.app.input.pad_family
        for i, r in list_rows(self, s, len(rows), 146, 66, margin=120, bottom=70):
            action, label = rows[i]
            label = "In-game menu" if action == "menu" else label
            gfx.blit_text(s, label, (r.x + 24, r.centery), 21, gfx.TEXT, True, anchor="midleft")
            if not action:
                continue
            here = self.listening == action
            words = (combo_label(family, self.best) or "Hold the buttons, then let go") if here else \
                combo_label(family, self.combos[action]) or "None"
            gfx.blit_text(s, words, (r.right - 24, r.centery), 19, gfx.accent if here else gfx.TEXT_DIM,
                          anchor="midright")

    def hints(self):
        if self.listening:
            return []
        names = list(ACTIONS)
        off = [("x", "Turn off")] if self.sel < len(names) and names[self.sel] != "menu" else []
        return [("a", "Change" if self.sel < len(names) else "Select"), *off, ("b", "Back")]

