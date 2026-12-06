# -*- coding: utf-8 -*-
"""Paths and helpers of the OpenSAPI4 add-on.

OpenSAPI4 (github.com/phyce/OpenSAPI4) is an open source engine for the SAPI 4 voices. Its program for
64-bit Windows (opensapi4.exe) and the voice data are downloaded once; this add-on only talks to it."""
import json
import os
import subprocess

_NAME = "opensapi4.exe"


def data_dir():
    try:
        import globalVars
        base = globalVars.appArgs.configPath
    except Exception:
        base = os.path.expanduser("~")
    return os.path.join(base, "OpenSAPI4")


DATA = data_dir()
PROGRAM = os.path.join(DATA, "program")
VOICE_CACHE = os.path.join(DATA, "voices.json")


def find_exe():
    """Full path of opensapi4.exe inside the downloaded files, or None."""
    for root, _dirs, files in os.walk(PROGRAM):
        for f in files:
            if f.lower() == _NAME:
                return os.path.join(root, f)
    return None


def voices_dir():
    exe = find_exe()
    return os.path.join(os.path.dirname(exe), "voices") if exe else None


def installed():
    exe = find_exe()
    return bool(exe) and os.path.isdir(os.path.join(os.path.dirname(exe), "voices"))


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
                         startupinfo=si, creationflags=flags, timeout=60, cwd=os.path.dirname(exe))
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
