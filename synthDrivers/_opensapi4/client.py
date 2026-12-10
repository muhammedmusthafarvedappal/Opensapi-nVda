# -*- coding: utf-8 -*-
"""One running `opensapi4 stream -raw` program: requests go in as JSON lines, sound comes out."""
import json
import os
import subprocess

from . import common


class StreamError(Exception):
    pass


class Stream(object):
    def __init__(self):
        exe = common.find_exe()
        if not exe:
            raise StreamError("the OpenSAPI4 program is missing from the add-on")
        si, flags = common.startup()
        self._exe = exe
        self._proc = subprocess.Popen([exe, "stream", "-raw"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, startupinfo=si, creationflags=flags,
                                      cwd=os.path.dirname(exe), bufsize=0, env=common.environment())
        self._next = 0

    def alive(self):
        return self._proc.poll() is None

    def close(self):
        try:
            self._proc.stdin.close()
        except Exception:
            pass
        try:
            self._proc.kill()
        except Exception:
            pass

    def _readline(self):
        line = bytearray()
        while True:
            c = self._proc.stdout.read(1)
            if not c:
                raise StreamError("the OpenSAPI4 program stopped")
            if c == b"\n":
                return bytes(line)
            line += c

    def _readexact(self, n):
        data = bytearray()
        while len(data) < n:
            chunk = self._proc.stdout.read(n - len(data))
            if not chunk:
                raise StreamError("the OpenSAPI4 program stopped")
            data += chunk
        return bytes(data)

    def speak(self, request):
        """Send a request and yield ('format', info), ('audio', bytes) until it is done."""
        self._next += 1
        rid = self._next
        request = dict(request, id=rid)
        self._proc.stdin.write((json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8"))
        self._proc.stdin.flush()
        while True:
            line = self._readline()
            if not line.strip():
                continue
            msg = json.loads(line.decode("utf-8", errors="replace"))
            kind = msg.get("type")
            if kind == "format":
                yield "format", msg
            elif kind == "audio":
                n = int(msg.get("bytes", 0))
                yield "audio", self._readexact(n) if n else b""
            elif kind == "done":
                return
            elif kind == "error":
                raise StreamError(msg.get("error", "the text could not be spoken"))
