"""Keyboard and controller input."""
import types

import pygame
import pytest

from retrohome.ui import input as inp


class FakePads:
    """Stands in for pygame._sdl2.controller: a list of pads the way SDL reports them."""

    def __init__(self):
        self.names = []              # (instance id, name), in SDL's device order

    def plug(self, iid, name):
        self.names.append((iid, name))
        return types.SimpleNamespace(type=pygame.JOYDEVICEADDED, device_index=len(self.names) - 1)

    def unplug(self, iid):
        self.names = [x for x in self.names if x[0] != iid]
        return types.SimpleNamespace(type=pygame.JOYDEVICEREMOVED, instance_id=iid)

    def is_controller(self, idx):
        return True

    def name_forindex(self, idx):
        return self.names[idx][1]

    def init(self):
        pass


@pytest.fixture
def pads(monkeypatch):
    fake = FakePads()
    opened = []

    class Stick:
        def __init__(self, idx):
            self.iid, self.name = fake.names[idx]

        def get_instance_id(self):
            return self.iid

        def get_name(self):
            return self.name

        def init(self):
            pass

    class Controller:
        def __init__(self, idx):
            self.stick = Stick(idx)
            opened.append(self.stick.iid)

        def as_joystick(self):
            return self.stick

        def attached(self):
            return self.stick.iid in [i for i, _ in fake.names]

        def quit(self):
            pass
    fake.Controller, fake.opened = Controller, opened
    pygame.init()
    monkeypatch.setattr(pygame.joystick, "Joystick", Stick)
    monkeypatch.setattr(pygame.joystick, "get_count", lambda: len(fake.names))
    return fake


def new_input(fake):
    i = inp.Input()
    i.ctrl = fake
    return i


def key(k, down=True):
    return pygame.event.Event(pygame.KEYDOWN if down else pygame.KEYUP, key=k, mod=0)


def button(b, iid, down=True):
    return pygame.event.Event(pygame.CONTROLLERBUTTONDOWN if down else pygame.CONTROLLERBUTTONUP, button=b, instance_id=iid)


def test_keyboard_and_key_repeat(pads):
    i = new_input(pads)
    assert i.process(key(pygame.K_RIGHT)) == ["right"] and i.process(key(pygame.K_RETURN)) == ["a"]
    assert i.update(0.1) == [] and i.update(0.3) == ["right"]
    i.process(key(pygame.K_RIGHT, False))
    assert i.update(5) == []


def test_letters_do_not_act_while_typing(pads):
    i = new_input(pads)
    assert i.process(key(pygame.K_x)) == ["x"]
    i.text_mode = True
    assert i.process(key(pygame.K_x)) == [] and i.process(key(pygame.K_ESCAPE)) == ["b"]


def test_button_labels_follow_the_pad_in_use(pads):
    i = new_input(pads)
    i.process(pads.plug(1, "DualSense Wireless Controller"))
    i.process(pads.plug(2, "Xbox One Controller"))
    assert i.pad_family == "xbox"
    assert i.process(button(pygame.CONTROLLER_BUTTON_A, 1)) == ["a"] and i.pad_family == "ps5"


def test_stick(pads):
    i = new_input(pads)
    ev = lambda v: pygame.event.Event(pygame.CONTROLLERAXISMOTION, axis=pygame.CONTROLLER_AXIS_LEFTX, value=v, instance_id=1)
    assert i.process(ev(30000)) == ["right"] and i.process(ev(31000)) == [] and i.process(ev(0)) == []
    assert i.process(ev(-30000)) == ["left"]


def test_second_pad_still_works_after_the_first_is_unplugged_and_returns(pads):
    i = new_input(pads)
    i.process(pads.plug(1, "Xbox One Controller"))
    i.process(pads.plug(2, "Xbox One Controller"))
    i.process(pads.unplug(1))
    i.process(pads.plug(3, "Xbox One Controller"))      # SDL lists it second, where pad 2 used to be
    assert pads.opened == [1, 2, 3]


def test_unplugging_a_pad_stops_it_scrolling(pads):
    i = new_input(pads)
    i.process(pads.plug(1, "Xbox One Controller"))
    assert i.process(button(pygame.CONTROLLER_BUTTON_DPAD_DOWN, 1)) == ["down"]
    i.process(pads.unplug(1))
    assert i.update(3) == []


def test_steam_deck_controls_get_the_decks_button_names(pads, monkeypatch):
    """Steam presents the Deck's own controls as an Xbox 360 pad."""
    monkeypatch.setenv("SteamDeck", "1")
    i = new_input(pads)
    assert i.last_device == "pad" and i.pad_family == "steam"
    i.process(pads.plug(1, "Microsoft X-Box 360 pad 0"))
    assert i.pad_family == "steam"
    i.process(pads.plug(2, "DualSense Wireless Controller"))
    assert i.pad_family == "ps5"
    i.chosen = "nintendo"
    assert i.pad_family == "nintendo"
