# -*- coding: utf-8 -*-
"""Voice colour controls for the SAPI 4 voices: roughness, breathiness and inflection.

Written in plain Python (no numpy needed): the sound is processed in the same pieces in which
OpenSAPI4 delivers it, with the filter states carried over from piece to piece."""
import random
import re
from array import array


class ColourFilter(object):
    """Roughness (an irregular flutter of the loudness) and breathiness (air noise that follows the voice)."""

    def __init__(self, rough, breath):
        self.rough = max(0, min(100, rough)) / 100.0
        self.breath = max(0, min(100, breath)) / 100.0
        self._env = 0.0
        self._flutter = 0.0
        self._prev_noise = 0.0
        self._rnd = random.Random(7)

    @property
    def active(self):
        return self.rough > 0 or self.breath > 0

    def process(self, data, bits=16):
        """Bytes of 16-bit mono sound in, bytes out. Other sample sizes are returned unchanged."""
        if bits != 16 or not self.active or len(data) < 2:
            return data
        s = array("h")
        s.frombytes(data[:len(data) // 2 * 2])
        rough, breath = self.rough, self.breath
        env, flutter, prev = self._env, self._flutter, self._prev_noise
        rnd = self._rnd.random
        for i, v in enumerate(s):
            a = v if v >= 0 else -v
            env += (a - env) * 0.01                     # slow loudness follower
            out = float(v)
            if rough:
                flutter += ((rnd() - 0.5) * 2.0 - flutter) * 0.06      # slow random wobble, about 60-120 Hz
                out *= 1.0 - rough * 0.55 * (flutter if flutter > 0 else -flutter) * 2.0
            if breath:
                n = rnd() - 0.5
                hp = n - prev                                           # air noise: high-pass
                prev = n
                out = out * (1.0 - 0.25 * breath) + hp * env * breath * 1.6
            if out > 32767.0:
                out = 32767.0
            elif out < -32768.0:
                out = -32768.0
            s[i] = int(out)
        self._env, self._flutter, self._prev_noise = env, flutter, prev
        return s.tobytes()


_WORD = re.compile(r"\S+")


def inflect(sentence, base_pitch, amount, lo, hi):
    """Add SAPI 4 pitch tags so that the voice moves up and down more (amount 0..100; 0 changes nothing).

    The tags raise the pitch of the important (longer) words, let it fall slowly through the sentence and
    lift the end of a question."""
    # 50 is NVDA's normal value of the inflection slider: no tags at all (every word with a tag is read as a
    # separate piece by the engine). Only values above 50 add movement.
    amount = max(0, min(100, amount) - 50) / 50.0
    text = sentence
    if amount <= 0:
        return text, False
    text = text.replace("\\", " ")
    words = _WORD.findall(text)
    n = len(words)
    if n < 2:
        return text, False
    out = []
    for i, w in enumerate(words):
        c = 0.5 - float(i) / max(1, n - 1)                  # 0.5 ... -0.5: a slow fall
        if len(w.strip(".,;:!?\"'")) > 3:
            c += 0.45                                       # content words stand out
        if i == n - 1 and w.endswith("?"):
            c += 0.9                                        # the end of a question rises
        pitch = int(round(base_pitch * (1.0 + amount * 0.35 * c)))
        pitch = max(lo, min(hi, pitch))
        out.append("\\Pit=%d\\ %s" % (pitch, w))
    return " ".join(out), True
