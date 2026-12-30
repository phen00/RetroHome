"""Makes the achievement sounds in assets/sounds (original, all synthesised here).

Only needed to change them:  python -m pip install numpy ; python tools/make_sounds.py   (and ffmpeg)
Each is built in layers, the way console sounds are: air rushing in, an impact you feel, a motif that
climbs, a wide chord it lands on, sparkle on top, and a room around all of it.
"""
import subprocess
import sys
from pathlib import Path

import numpy as np

RATE = 44100
OUT = Path(__file__).resolve().parent.parent / "assets" / "sounds"
rng = np.random.default_rng(7)
NOTES = {n: i for i, n in enumerate(("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"))}


def hz(note):
    return 440.0 * 2 ** ((NOTES[note[:-1]] + 12 * (int(note[-1]) + 1) - 69) / 12)


def secs(length):
    return np.arange(int(RATE * length)) / RATE


def shape(n, attack, decay, power=1.0):
    """Quick up, then a natural dying away over about `decay` seconds."""
    t = np.arange(n) / RATE
    end = np.minimum(1, (n - np.arange(n)) / (0.02 * RATE))
    return np.minimum(1, t / attack) * np.exp(-3.2 * (t / decay) ** power) * end


def band(x, low=None, high=None, soft=0.35):
    """Keep only the frequencies between low and high, with gentle edges."""
    f = np.maximum(np.fft.rfftfreq(len(x), 1 / RATE), 1)
    g = np.ones_like(f)
    if high:
        g *= 1 / (1 + (f / high) ** (2 / soft))
    if low:
        g *= 1 / (1 + (low / f) ** (2 / soft))
    return np.fft.irfft(np.fft.rfft(x) * g, len(x))


class Mix:
    def __init__(self, length):
        self.dry = np.zeros((int(RATE * length), 2))
        self.wet = np.zeros_like(self.dry)          # what goes into the room

    def add(self, x, at, gain=1.0, pan=0.0, room=0.3):
        """x: mono, or stereo as (n, 2). pan: -1 left .. 1 right."""
        if x.ndim == 1:
            a = (pan + 1) * np.pi / 4
            x = np.stack([x * np.cos(a), x * np.sin(a)], 1) * 1.414
        first = int(RATE * at)
        x = x[:len(self.dry) - first] * gain
        self.dry[first:first + len(x)] += x
        self.wet[first:first + len(x)] += x * room

    def master(self, size=1.5, loud=0.89):
        """Add the room, glue it together, and set the level."""
        t = secs(size * 1.6)
        n = len(self.dry) + len(t)
        out = self.dry.copy()
        for ch in range(2):
            tail = rng.standard_normal(len(t)) * np.exp(-6.2 * t / size) * np.minimum(1, t / 0.012)
            tail = band(tail, 260, 7200)
            tail /= np.sqrt(np.sum(tail ** 2))
            out[:, ch] += np.fft.irfft(np.fft.rfft(self.wet[:, ch], n) * np.fft.rfft(tail, n), n)[:len(out)]
        out = np.stack([band(out[:, c], 32) for c in range(2)], 1)
        out /= np.max(np.abs(out))
        out = np.tanh(1.9 * out) / np.tanh(1.9)             # fuller, without getting harsh
        n = int(0.35 * RATE)
        out[-n:] *= np.linspace(1, 0, n)[:, None] ** 2
        return out / np.max(np.abs(out)) * loud


# ---------------------------------------------------------------- instruments
def impact(low=52, length=0.55):
    """A deep soft hit: falls quickly in pitch, with a little knock at the front."""
    t = secs(length)
    phase = 2 * np.pi * np.cumsum(low + 150 * np.exp(-t * 38)) / RATE
    knock = band(rng.standard_normal(len(t)), 300, 2600) * np.exp(-t * 95) * 0.5
    return np.sin(phase) * shape(len(t), 0.002, length * 0.8) + knock


def whoosh(length):
    """Air rushing towards you, cut off by the hit."""
    t = secs(length)
    x = np.stack([band(rng.standard_normal(len(t)), 900, 7000) for _ in range(2)], 1)
    return x * ((t / length) ** 3)[:, None] / 3


def glass(freq, length, bright=1.0):
    """A clean, ringing key: two bells a hair apart, brightest at the strike."""
    out = np.zeros((int(RATE * length), 2))
    t = secs(length)
    for ch, off in enumerate((-1.0, 1.0)):
        f = freq * 2 ** (off * 3 / 1200)
        mod = np.sin(2 * np.pi * f * 3.5 * t) * 1.5 * bright * np.exp(-t * 11)
        body = np.sin(2 * np.pi * f * t + mod) + 0.35 * np.sin(2 * np.pi * f * 2 * t) * np.exp(-t * 4)
        ping = 0.18 * bright * np.sin(2 * np.pi * f * 5.02 * t) * np.exp(-t * 16)
        out[:, ch] = (body + ping) * shape(len(t), 0.002, length * 0.75)
    return out


def horn(freq, length, attack=0.012, open_=3800, decay=None):
    """A wide synth-brass note: a stack of slightly detuned saws that opens up and closes again."""
    t = secs(length)
    out = np.zeros((len(t), 2))
    voices = (-13, -8, -3, 3, 8, 13)
    for i, cents in enumerate(voices):
        f = freq * 2 ** (cents / 1200)
        wave = np.zeros_like(t)
        start = rng.uniform(0, 2 * np.pi)
        for k in range(1, min(28, int(16000 / f)) + 1):
            cut = open_ * (0.22 + 0.78 * np.minimum(1, t / (attack * 3)) * np.exp(-t * 2.1))
            wave += np.sin(2 * np.pi * f * k * t + start * k) / k / (1 + (f * k / cut) ** 4)
        pan = (i / (len(voices) - 1) * 2 - 1) * 0.8
        a = (pan + 1) * np.pi / 4
        out[:, 0] += wave * np.cos(a)
        out[:, 1] += wave * np.sin(a)
    return out / len(voices) * 1.6 * shape(len(t), attack, decay or length * 0.8)[:, None]


def sparkle(mix, notes, at, spread, gain, count=14):
    """Tiny bells scattered left and right, thinning out."""
    for i in range(count):
        n = notes[int(rng.integers(len(notes)))]
        when = at + spread * (i / count) ** 1.4 + rng.uniform(0, 0.02)
        mix.add(glass(hz(n), 0.5, 0.5), when, gain * (1 - i / count) ** 1.2, room=0.9)


# ---------------------------------------------------------------- the sounds
def crown(rare):
    """A tiny fanfare: two quick steps up, then the whole band lands on a wide major chord."""
    m = Mix(3.2 if rare else 2.7)
    m.add(whoosh(0.16), 0.0, 0.8)
    for at, note, g in ((0.10, "A3", 0.55), (0.10, "D4", 0.5), (0.225, "D4", 0.6), (0.225, "F#4", 0.6)):
        m.add(horn(hz(note), 0.2, 0.006, 5200, 0.16), at, g, room=0.35)
    hit = 0.36
    m.add(impact(49), hit, 1.25, room=0.12)
    for note, g in (("D3", 0.6), ("A3", 0.45), ("D4", 0.5), ("F#4", 0.5), ("A4", 0.55), ("D5", 0.62)):
        m.add(horn(hz(note), 1.7, 0.008, 5600, 1.25), hit, g * 0.62, room=0.5)
    for note, g, late in (("D5", 0.5, 0), ("F#5", 0.45, 0.012), ("A5", 0.5, 0.024), ("D6", 0.4, 0.036)):
        m.add(glass(hz(note), 1.8), hit + late, g * 0.5, room=0.7)
    if rare:
        for i, n in enumerate(("A5", "D6", "F#6", "A6")):
            m.add(glass(hz(n), 1.4, 1.2), hit + 0.2 + i * 0.075, 0.42, (-1) ** i * 0.5, 0.8)
    sparkle(m, ("D7", "A6", "F#6", "E7"), hit + (0.5 if rare else 0.1), 1.1, 0.13 if rare else 0.07)
    return m.master(1.7)


def ascend(rare):
    """A deep breath, a run of glass up the scale, and a bright open chord at the top."""
    m = Mix(3.3 if rare else 2.8)
    m.add(impact(44, 0.7), 0.0, 1.0, room=0.15)
    m.add(horn(hz("E3"), 2.0, 0.05, 1500, 1.4), 0.0, 0.45, room=0.5)
    m.add(horn(hz("B3"), 2.0, 0.05, 1700, 1.4), 0.0, 0.36, room=0.5)
    run = ("E4", "B4", "E5", "F#5", "G#5", "B5")
    at = 0.05
    for i, n in enumerate(run):
        m.add(glass(hz(n), 0.9, 0.9), at, 0.42 + 0.05 * i, (i / 5 * 2 - 1) * 0.55, 0.5)
        at += 0.062
    m.add(whoosh(0.3), at - 0.3, 0.7)
    m.add(impact(82, 0.4), at, 0.7, room=0.2)
    for note, g in (("E4", 0.42), ("B4", 0.42), ("G#4", 0.42), ("F#5", 0.3), ("E5", 0.45)):
        m.add(horn(hz(note), 1.7, 0.012, 4800, 1.2), at, g * 0.6, room=0.6)
    for note, g in (("E6", 0.62), ("B5", 0.4), ("G#5", 0.36), ("E5", 0.36)):
        m.add(glass(hz(note), 2.0, 1.1), at, g * 0.7, room=0.75)
    if rare:
        for i, n in enumerate(("B6", "G#6", "E7")):
            m.add(glass(hz(n), 1.4), at + 0.24 + i * 0.11, 0.34, (-1) ** i * 0.6, 0.9)
    sparkle(m, ("E7", "B6", "G#6", "F#7"), at + 0.12, 1.2, 0.15 if rare else 0.09, 18)
    return m.master(2.0)


def spark(rare):
    """Two notes you remember: a low punch, then a big leap up that rings and echoes away."""
    m = Mix(3.0 if rare else 2.5)
    m.add(impact(58), 0.0, 1.2, room=0.1)
    for note, g in (("G3", 0.7), ("D4", 0.55), ("G4", 0.5)):
        m.add(horn(hz(note), 0.32, 0.005, 6500, 0.24), 0.0, g * 0.8, room=0.35)
    m.add(glass(hz("G4"), 0.6, 1.3), 0.0, 0.5, room=0.4)
    hit = 0.19
    m.add(whoosh(0.13), hit - 0.13, 0.8)
    m.add(impact(73, 0.4), hit, 0.9, room=0.15)
    for note, g in (("C4", 0.5), ("G4", 0.5), ("E5", 0.6), ("G5", 0.5)):
        m.add(horn(hz(note), 1.3, 0.006, 7000, 0.85), hit, g * 0.62, room=0.5)
    bells = (("E6", 0.8), ("C6", 0.42), ("G5", 0.4))
    for k in range(4 if rare else 3):               # the echoes, side to side
        for note, g in bells:
            m.add(glass(hz(note), 1.5, 1.3 - 0.25 * k), hit + k * 0.17, g * 0.75 * 0.42 ** k,
                  0.0 if not k else (-1) ** k * 0.7, 0.6)
    if rare:
        for i, n in enumerate(("G6", "C7", "E7")):
            m.add(glass(hz(n), 1.3), hit + 0.34 + i * 0.085, 0.4, (i - 1) * 0.6, 0.9)
    sparkle(m, ("G6", "C7", "E7"), hit + 0.1, 0.9, 0.12 if rare else 0.06)
    return m.master(1.5)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for make in (crown, ascend, spark):
        for rare in (False, True):
            pcm = (make(rare) * 32767).astype("<i2").tobytes()
            path = OUT / f"{make.__name__}{'-rare' if rare else ''}.ogg"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(RATE), "-ac", "2", "-i",
                            "-", "-c:a", "libvorbis", "-q:a", "6", str(path)], input=pcm, check=True)
            print(path.name, path.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    sys.exit(main())
