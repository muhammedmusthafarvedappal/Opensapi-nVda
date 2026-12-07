# -*- coding: utf-8 -*-
"""NVDA synthesizer: the SAPI 4 voices (Microsoft Sam, Mike, Mary ... and L&H TruVoice) through OpenSAPI4."""
import heapq
import queue
import re
import threading
import time
from collections import OrderedDict

import config
import nvwave
from autoSettingsUtils.driverSetting import NumericDriverSetting
from logHandler import log
from speech.commands import BreakCommand, CharacterModeCommand, IndexCommand, LangChangeCommand
from synthDriverHandler import SynthDriver, VoiceInfo, synthDoneSpeaking, synthIndexReached

from ._opensapi4 import common, effects
from ._opensapi4.client import Stream, StreamError


def _numeric(id_, label, default):
    try:
        return NumericDriverSetting(id_, label, availableInSettingsRing=True, defaultVal=default,
                                    minVal=0, maxVal=100, minStep=1, normalStep=5, largeStep=10)
    except TypeError:
        return NumericDriverSetting(id_, label, True, default)


class _Notifier(object):
    """Calls NVDA's index / done notifications on time, using our own clock."""

    def __init__(self):
        self._heap = []
        self._seq = 0
        self._cond = threading.Condition()
        self._alive = True
        threading.Thread(target=self._run, daemon=True, name="opensapi4-notify").start()

    def schedule(self, due, fn):
        with self._cond:
            self._seq += 1
            heapq.heappush(self._heap, (due, self._seq, fn))
            self._cond.notify()

    def clear(self):
        with self._cond:
            del self._heap[:]

    def stop(self):
        with self._cond:
            self._alive = False
            self._cond.notify()

    def _run(self):
        while True:
            with self._cond:
                while self._alive and not self._heap:
                    self._cond.wait()
                if not self._alive:
                    return
                due, _, fn = self._heap[0]
                delay = due - time.time()
                if delay > 0:
                    self._cond.wait(delay)
                    continue
                heapq.heappop(self._heap)
            try:
                fn()
            except Exception:
                log.error("OpenSAPI4: notification failed", exc_info=True)


class SynthDriver(SynthDriver):
    name = "opensapi4"
    description = "OpenSAPI4 (SAPI 4 voices)"
    supportedSettings = (
        SynthDriver.VoiceSetting(),
        SynthDriver.RateSetting(),
        SynthDriver.PitchSetting(),
        SynthDriver.VolumeSetting(),
        SynthDriver.InflectionSetting(),
        _numeric("roughness", "Roughness", 0),
        _numeric("breathiness", "Breathiness", 0),
    )
    supportedCommands = {IndexCommand, CharacterModeCommand, LangChangeCommand, BreakCommand}
    supportedNotifications = {synthIndexReached, synthDoneSpeaking}

    @classmethod
    def check(cls):
        return True

    def __init__(self):
        super().__init__()
        if not common.installed():
            msg = "The OpenSAPI4 program is missing from the add-on. Please install the add-on again."
            log.error(msg)
            raise RuntimeError(msg)
        self._voices = OrderedDict()
        for v in common.list_voices():
            label = v["name"]
            if v.get("engine") == "truvoice" and v.get("speaker"):
                label = "%s (TruVoice)" % v["speaker"]
            self._voices[v["name"]] = (label, v)
        if not self._voices:
            raise RuntimeError("OpenSAPI4 found no voices")
        self._voice = "Sam" if "Sam" in self._voices else next(iter(self._voices))
        self._rate = 50
        self._pitch = 50
        self._volume = 100
        self._inflection = 0
        self._roughness = 0
        self._breathiness = 0
        self._gen = 0
        self._playEnd = 0.0
        self._notifier = _Notifier()
        self._player = None
        self._playerFmt = None
        self._playerLock = threading.RLock()
        self._stream = None
        self._q = queue.Queue()
        self._alive = True
        self._thread = threading.Thread(target=self._worker, daemon=True, name="opensapi4")
        self._thread.start()
        threading.Thread(target=self._warm, daemon=True, name="opensapi4-warm").start()

    # ------------------------------------------------------------------ settings
    def _get_availableVoices(self):
        return OrderedDict((k, VoiceInfo(k, label, "en_US")) for k, (label, _) in self._voices.items())

    def _get_voice(self):
        return self._voice

    def _set_voice(self, v):
        if v in self._voices:
            self._voice = v

    def _get_language(self):
        return "en_US"

    def _get_rate(self):
        return self._rate

    def _set_rate(self, v):
        self._rate = int(v)

    def _get_pitch(self):
        return self._pitch

    def _set_pitch(self, v):
        self._pitch = int(v)

    def _get_inflection(self):
        return self._inflection

    def _set_inflection(self, v):
        self._inflection = int(v)

    def _get_roughness(self):
        return self._roughness

    def _set_roughness(self, v):
        self._roughness = int(v)

    def _get_breathiness(self):
        return self._breathiness

    def _set_breathiness(self, v):
        self._breathiness = int(v)

    def _get_volume(self):
        return self._volume

    def _set_volume(self, v):
        self._volume = int(v)

    # ------------------------------------------------------------------ speaking
    def speak(self, speechSequence):
        gen = self._gen
        P = {"voice": self._voice, "rate": self._rate, "pitch": self._pitch, "volume": self._volume,
             "infl": self._inflection, "rough": self._roughness, "breath": self._breathiness}
        buf = []
        marks = []

        def flush():
            text = "".join(buf).strip()
            del buf[:]
            if text:
                self._q.put((gen, "text", text, P))
            # the sound is queued after the whole text: NVDA may send the next part at once
            for index in marks:
                self._q.put((gen, "index", index, P))
            del marks[:]

        for item in speechSequence:
            if isinstance(item, str):
                # the parts of one announcement are spoken as one text ("Desktop" and "list" -> "Desktop list")
                if buf and buf[-1] and item and not buf[-1][-1].isspace() and not item[0].isspace() \
                        and buf[-1][-1].isalnum() and item[0].isalnum():
                    buf.append(" ")
                buf.append(item)
            elif isinstance(item, IndexCommand):
                marks.append(item.index)                    # does not cut the text
            elif isinstance(item, BreakCommand):
                flush()
                self._q.put((gen, "break", item.time, P))
        flush()
        self._q.put((gen, "done", None, P))

    def cancel(self):
        self._gen += 1
        self._notifier.clear()
        self._playEnd = 0.0
        try:
            while True:
                self._q.get_nowait()
        except queue.Empty:
            pass
        with self._playerLock:
            if self._player:
                try:
                    self._player.stop()
                except Exception:
                    pass

    def pause(self, switch):
        with self._playerLock:
            if self._player:
                try:
                    self._player.pause(switch)
                except Exception:
                    pass

    def terminate(self):
        self._alive = False
        self.cancel()
        self._q.put(None)
        self._notifier.stop()
        self._thread.join(3)
        if self._stream:
            self._stream.close()
        with self._playerLock:
            if self._player:
                try:
                    self._player.close()
                except Exception:
                    pass
                self._player = None

    # ------------------------------------------------------------------ audio
    def _ensurePlayer(self, rate, bits):
        with self._playerLock:
            if self._player is not None and self._playerFmt != (rate, bits):
                try:
                    self._player.stop()
                    self._player.close()
                except Exception:
                    pass
                self._player = None
            if self._player is None:
                self._playerFmt = (rate, bits)
                try:
                    dev = config.conf["audio"]["outputDevice"]
                except Exception:
                    dev = config.conf["speech"]["outputDevice"]
                kw = dict(channels=1, samplesPerSec=rate, bitsPerSample=bits, outputDevice=dev, wantDucking=False)
                try:
                    self._player = nvwave.WavePlayer(**kw)
                except TypeError:
                    kw.pop("wantDucking", None)
                    self._player = nvwave.WavePlayer(**kw)
            return self._player

    def _feed(self, rate, bits, data):
        if not data:
            return
        self._ensurePlayer(rate, bits).feed(data)
        self._playEnd = max(self._playEnd, time.time()) + len(data) / float(rate * (bits // 8))

    # ------------------------------------------------------------------ worker
    def _getStream(self):
        if self._stream is None or not self._stream.alive():
            if self._stream:
                self._stream.close()
            self._stream = Stream()
        return self._stream

    def _warm(self):
        try:
            self._getStream()
        except Exception:
            log.error("OpenSAPI4: could not start the program", exc_info=True)

    def _worker(self):
        while self._alive:
            item = self._q.get()
            if item is None:
                break
            gen, kind, arg, P = item
            if gen != self._gen:
                continue
            try:
                if kind == "text":
                    self._speakText(arg, P, gen)
                elif kind == "index":
                    # the sound is queued now: NVDA may send the next part at once (nothing waits for the sound)
                    self._notifier.schedule(time.time(), lambda i=arg: synthIndexReached.notify(synth=self, index=i))
                elif kind == "break":
                    if self._playerFmt:
                        rate, bits = self._playerFmt
                        self._feed(rate, bits, b"\0" * int(rate * (bits // 8) * arg / 1000.0))
                elif kind == "done":
                    self._notifier.schedule(max(time.time(), self._playEnd) + 0.02,
                                            lambda: synthDoneSpeaking.notify(synth=self))
            except Exception:
                log.error("OpenSAPI4 worker error", exc_info=True)

    @staticmethod
    def _sentences(text, limit=240):
        """Short requests: a cancelled text is only ever one sentence behind."""
        out = []
        for m in re.finditer(r"[^.!?\n;:]+[.!?\n;:]*", text):
            s = m.group(0).strip()
            while len(s) > limit:
                cut = max(s.rfind(",", 0, limit), s.rfind(" ", 0, limit))
                cut = cut if cut > 20 else limit
                out.append(s[:cut + 1].strip())
                s = s[cut + 1:].strip()
            if s:
                out.append(s)
        return out

    def _speakText(self, text, P, gen):
        label, info = self._voices.get(P["voice"], self._voices[self._voice])
        request = {"voice": P["voice"], "pitch": common.scale(P["pitch"], info["pitch"]),
                   "speed": common.scale(P["rate"], info["speed"]),
                   "volume": int(65535 * max(0, min(100, P["volume"])) / 100.0), "tagged": False}
        colour = effects.ColourFilter(P["rough"], P["breath"])
        for sentence in self._sentences(text):
            if gen != self._gen:
                return
            sentence, tagged = effects.inflect(sentence, request["pitch"], P["infl"],
                                               info["pitch"]["minimum"], info["pitch"]["maximum"])
            request["text"] = sentence
            request["tagged"] = tagged
            try:
                stream = self._getStream()
                rate, bits = info.get("sampleRate", 22050), 16
                for kind, payload in stream.speak(request):
                    if kind == "format":
                        rate, bits = int(payload.get("sampleRate", rate)), int(payload.get("bits", 16))
                    elif gen == self._gen:                        # a cancelled sentence is read and thrown away
                        self._feed(rate, bits, colour.process(payload, bits))
            except StreamError as e:
                log.error("OpenSAPI4: %s" % e)
                if self._stream:
                    self._stream.close()
                    self._stream = None
