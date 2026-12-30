"""Unified input: gamepads (SDL GameController + raw joystick fallback) and keyboard.

Produces simple action strings: up down left right a b x y lb rb start select
(Xbox layout: A = confirm/bottom, B = back/right - matches Steam Deck.)
"""
import pygame

from ..padstyle import family_from_name
from ..paths import on_steam_deck

UP, DOWN, LEFT, RIGHT = "up", "down", "left", "right"
DIRS = (UP, DOWN, LEFT, RIGHT)

KEYMAP = {
    pygame.K_UP: UP, pygame.K_DOWN: DOWN, pygame.K_LEFT: LEFT, pygame.K_RIGHT: RIGHT,
    pygame.K_RETURN: "a", pygame.K_KP_ENTER: "a", pygame.K_ESCAPE: "b",
    pygame.K_PAGEUP: "lb", pygame.K_PAGEDOWN: "rb", pygame.K_F1: "start", pygame.K_TAB: "select",
}
LETTER_KEYMAP = {  # only active when not typing into a text field
    pygame.K_w: UP, pygame.K_s: DOWN, pygame.K_a: LEFT, pygame.K_d: RIGHT,
    pygame.K_SPACE: "a", pygame.K_BACKSPACE: "b", pygame.K_x: "x", pygame.K_y: "y",
    pygame.K_q: "lb", pygame.K_e: "rb", pygame.K_m: "start",
}
# Raw joystick fallback (Xbox / XInput / Steam virtual pad order)
JOY_BUTTONS = {0: "a", 1: "b", 2: "x", 3: "y", 4: "lb", 5: "rb", 6: "select", 7: "start"}

JOY_COMBO_BUTTONS = {**JOY_BUTTONS, 8: "guide", 9: "ls", 10: "rs"}

PAD_BUTTONS = {
    pygame.CONTROLLER_BUTTON_A: "a", pygame.CONTROLLER_BUTTON_B: "b",
    pygame.CONTROLLER_BUTTON_X: "x", pygame.CONTROLLER_BUTTON_Y: "y",
    pygame.CONTROLLER_BUTTON_LEFTSHOULDER: "lb", pygame.CONTROLLER_BUTTON_RIGHTSHOULDER: "rb",
    pygame.CONTROLLER_BUTTON_START: "start", pygame.CONTROLLER_BUTTON_BACK: "select",
    pygame.CONTROLLER_BUTTON_GUIDE: "guide",
    pygame.CONTROLLER_BUTTON_DPAD_UP: UP, pygame.CONTROLLER_BUTTON_DPAD_DOWN: DOWN,
    pygame.CONTROLLER_BUTTON_DPAD_LEFT: LEFT, pygame.CONTROLLER_BUTTON_DPAD_RIGHT: RIGHT,
}

# Every button there is, for combos while a game runs
ALL_BUTTONS = {**PAD_BUTTONS, pygame.CONTROLLER_BUTTON_LEFTSTICK: "ls", pygame.CONTROLLER_BUTTON_RIGHTSTICK: "rs"}
TRIGGERS = {pygame.CONTROLLER_AXIS_TRIGGERLEFT: "lt", pygame.CONTROLLER_AXIS_TRIGGERRIGHT: "rt"}

REPEAT_DELAY = 0.38
REPEAT_RATE = 0.075
FAST_AFTER = 1.6
FAST_RATE = 0.03
AXIS_ON = 0.55
AXIS_OFF = 0.35


class Input:
    def __init__(self):
        pygame.joystick.init()
        self.ctrl = None
        try:
            from pygame._sdl2 import controller as ctrl
            ctrl.init()
            self.ctrl = ctrl
        except Exception:
            pass                # no controller support: plain joysticks still work
        self.controllers = {}   # instance id -> Controller
        self.joysticks = {}     # instance id -> Joystick (only devices that aren't GameControllers)
        self.held = {}          # source -> direction
        self.hold_time = 0.0
        self.next_repeat = 0.0
        self.cur_dir = None
        self.text_mode = False
        self.last_device = "keyboard"
        self.on_deck = on_steam_deck()
        self.detected = "steam" if self.on_deck else "xbox"     # family of the pad used most recently
        self.chosen = ""                # family picked in Settings, if any
        self.families = {}              # joystick instance id -> family
        self.names = []                 # what the connected controllers call themselves
        self.enabled = True
        for i in range(pygame.joystick.get_count()):
            self._add_device(i)
        if self.on_deck or self.controllers or self.joysticks:
            self.last_device = "pad"        # show controller prompts from the start

    @property
    def pad_family(self):
        """Whose button names and symbols to show."""
        return self.chosen or self.detected

    # ------------------------------------------------------------ devices
    def _add_device(self, idx):
        """Open the device SDL lists at idx. Positions in that list shift whenever a pad is unplugged,
        so everything is remembered by the pad's own (instance) id."""
        try:
            stick = pygame.joystick.Joystick(idx)
            iid, name = stick.get_instance_id(), stick.get_name()
        except Exception:       # drivers fail in all sorts of ways; never let one pad stop RetroHome
            return
        is_pad = False
        if self.ctrl:
            try:
                is_pad = self.ctrl.is_controller(idx)
                name = (is_pad and self.ctrl.name_forindex(idx)) or name
            except Exception:
                pass
        self.families[iid] = self.detected = family_from_name(name, self.on_deck)
        if name and name not in self.names:
            self.names.append(name)
        if iid in self.controllers or iid in self.joysticks:
            return
        if is_pad:
            try:
                self.controllers[iid] = self.ctrl.Controller(idx)
                return
            except Exception:       # fall back to reading it as a plain joystick
                pass
        stick.init()
        self.joysticks[iid] = stick

    def _remove_device(self, iid):
        self.joysticks.pop(iid, None)
        self.families.pop(iid, None)
        pad = self.controllers.pop(iid, None)
        if pad:
            try:
                pad.quit()
            except Exception:
                pass
        self.reset()

    # ------------------------------------------------------------ events
    def process(self, event):
        """Return a list of actions for this event."""
        t = event.type
        out = []
        if t == pygame.JOYDEVICEADDED:
            self._add_device(event.device_index)
            return out
        if t == pygame.JOYDEVICEREMOVED:
            self._remove_device(getattr(event, "instance_id", -1))
            return out
        if not self.enabled:
            return out

        if t == pygame.KEYDOWN:
            self.last_device = "keyboard"
            a = KEYMAP.get(event.key)
            if a is None and not self.text_mode:
                a = LETTER_KEYMAP.get(event.key)
            if a:
                if a in DIRS:
                    self._press_dir("kb", a, out)
                else:
                    out.append(a)
        elif t == pygame.KEYUP:
            a = KEYMAP.get(event.key) or LETTER_KEYMAP.get(event.key)
            if a in DIRS and self.held.get("kb") == a:
                self._release("kb")

        # ---- SDL GameController (standardised layout) ----
        elif self.ctrl and t == pygame.CONTROLLERBUTTONDOWN:
            self.last_device = "pad"
            self.detected = self.families.get(getattr(event, "instance_id", None), self.detected)
            a = PAD_BUTTONS.get(event.button)
            if a in DIRS:
                self._press_dir(("cb", a), a, out)
            elif a:
                out.append(a)
        elif self.ctrl and t == pygame.CONTROLLERBUTTONUP:
            a = PAD_BUTTONS.get(event.button)
            if a in DIRS:
                self._release(("cb", a))
        elif self.ctrl and t == pygame.CONTROLLERAXISMOTION:
            v = event.value / 32767.0 if abs(event.value) > 1.5 else event.value
            if event.axis == pygame.CONTROLLER_AXIS_LEFTX:
                self._axis(("ca", getattr(event, "instance_id", 0), "x"), v, LEFT, RIGHT, out)
            elif event.axis == pygame.CONTROLLER_AXIS_LEFTY:
                self._axis(("ca", getattr(event, "instance_id", 0), "y"), v, UP, DOWN, out)

        # ---- raw joystick fallback (ignored for devices opened as controllers) ----
        elif t == pygame.JOYBUTTONDOWN and event.instance_id in self.joysticks:
            self.last_device = "pad"
            self.detected = self.families.get(event.instance_id, self.detected)
            a = JOY_BUTTONS.get(event.button)
            if a:
                out.append(a)
        elif t == pygame.JOYHATMOTION and event.instance_id in self.joysticks:
            x, y = event.value
            src = ("hat", event.instance_id)
            if x == 0 and y == 0:
                self._release(src)
            else:
                self._press_dir(src, LEFT if x < 0 else RIGHT if x > 0 else UP if y > 0 else DOWN, out)
        elif t == pygame.JOYAXISMOTION and event.instance_id in self.joysticks and event.axis in (0, 1):
            src = ("ja", event.instance_id, event.axis)
            if event.axis == 0:
                self._axis(src, event.value, LEFT, RIGHT, out)
            else:
                self._axis(src, event.value, UP, DOWN, out)
        return out

    def pressed(self, event):
        """(button, down) for any controller button or trigger, or None. For combos, which also use buttons
        that do nothing in RetroHome's own menus."""
        if event.type in (pygame.CONTROLLERBUTTONDOWN, pygame.CONTROLLERBUTTONUP):
            b = ALL_BUTTONS.get(event.button)
            return (b, event.type == pygame.CONTROLLERBUTTONDOWN) if b else None
        if event.type == pygame.CONTROLLERAXISMOTION and event.axis in TRIGGERS:
            v = event.value / 32767.0 if abs(event.value) > 1.5 else event.value
            return TRIGGERS[event.axis], v > 0.5
        if event.type in (pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP) and event.instance_id in self.joysticks:
            b = JOY_COMBO_BUTTONS.get(event.button)     # a pad SDL has no layout for
            return (b, event.type == pygame.JOYBUTTONDOWN) if b else None
        return None

    def _axis(self, src, v, neg, pos, out):
        cur = self.held.get(src)
        if v <= -AXIS_ON:
            if cur != neg:
                self.last_device = "pad"
                self._press_dir(src, neg, out)
        elif v >= AXIS_ON:
            if cur != pos:
                self.last_device = "pad"
                self._press_dir(src, pos, out)
        elif abs(v) < AXIS_OFF and cur:
            self._release(src)

    def _press_dir(self, src, d, out):
        self.held[src] = d
        self.cur_dir = d
        self.hold_time = 0.0
        self.next_repeat = REPEAT_DELAY
        out.append(d)

    def _release(self, src):
        self.held.pop(src, None)
        if not self.held:
            self.cur_dir = None
        else:
            self.cur_dir = list(self.held.values())[-1]

    def update(self, dt):
        """Key-repeat for held directions. Returns list of actions."""
        if not self.cur_dir or not self.enabled:
            return []
        self.hold_time += dt
        out = []
        while self.hold_time >= self.next_repeat:
            out.append(self.cur_dir)
            self.next_repeat += FAST_RATE if self.hold_time > FAST_AFTER else REPEAT_RATE
            if len(out) > 3:
                self.next_repeat = self.hold_time + REPEAT_RATE
                break
        return out

    def reset(self):
        self.held.clear()
        self.cur_dir = None
