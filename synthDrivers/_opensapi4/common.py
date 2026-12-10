# -*- coding: utf-8 -*-
"""Helpers of the OpenSAPI4 add-on.

OpenSAPI4 (https://github.com/phyce/OpenSAPI4, release v0.2.0 for Windows x64) is part of this add-on, in the
folder `engine`: the program opensapi4.exe and the voice data. Nothing has to be downloaded."""
import json
import os
import struct
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.environ.get("OPENSAPI4_ENGINE_DIR") or os.path.join(HERE, "engine")      # (the variable is for testing)


def data_dir():
    try:
        import globalVars
        base = globalVars.appArgs.configPath
    except Exception:
        base = os.path.expanduser("~")
    return os.path.join(base, "OpenSAPI4")


DATA = data_dir()
VOICE_CACHE = os.path.join(DATA, "voices.json")


def architecture():
    """x64 for 64-bit NVDA, x86 for the 32-bit NVDA of 2019 and later."""
    return "x64" if struct.calcsize("P") == 8 else "x86"


def find_exe():
    exe = os.path.join(ENGINE, architecture(), "opensapi4.exe")
    if not os.path.isfile(exe):
        exe = os.path.join(ENGINE, "opensapi4.exe")          # (an engine folder without the two program folders)
    return exe if os.path.isfile(exe) else None


def voices_folder():
    return os.path.join(ENGINE, "voices")


def environment():
    """The programs find the voice data (one copy, shared by the 32-bit and 64-bit program) through this."""
    env = dict(os.environ)
    env["OPENSAPI4_VOICES"] = voices_folder()
    return env


def installed():
    return bool(find_exe()) and os.path.isdir(voices_folder())


def startup():
    """(startupinfo, creationflags) that keep a console window from showing."""
    if os.name != "nt":
        return None, 0
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    return si, 0x08000000                      # CREATE_NO_WINDOW


def list_voices(refresh=False):
    """The voices as a list of dictionaries (name, engine, speaker, sampleRate, pitch, speed ...)."""
    if not refresh:
        try:
            with open(VOICE_CACHE, encoding="utf-8") as f:
                data = json.load(f)
            if data:
                return data
        except Exception:
            pass
    exe = find_exe()
    if not exe:
        return []
    si, flags = startup()
    out = subprocess.run([exe, "voices", "-json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         startupinfo=si, creationflags=flags, timeout=120, cwd=os.path.dirname(exe), env=environment())
    data = json.loads(out.stdout.decode("utf-8", errors="replace"))
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(VOICE_CACHE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except OSError:
        pass
    return data


def scale(value, rng):
    """0..100 (50 = the voice's default) -> a number in the voice's own range."""
    lo, mid, hi = rng["minimum"], rng["default"], rng["maximum"]
    value = max(0, min(100, int(value)))
    if value <= 50:
        return int(round(lo + (mid - lo) * value / 50.0))
    return int(round(mid + (hi - mid) * (value - 50) / 50.0))
