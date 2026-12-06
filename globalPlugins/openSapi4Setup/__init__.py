# -*- coding: utf-8 -*-
"""OpenSAPI4 setup: downloads the program for 64-bit Windows and the voice data (once)."""
import json
import os
import shutil
import subprocess
import threading
import time
import urllib.request
import zipfile

import globalPluginHandler
import gui
import ui
import wx
from logHandler import log

from synthDrivers._opensapi4 import common

API = os.environ.get("OPENSAPI4_API", "https://api.github.com/repos/phyce/OpenSAPI4/releases/latest")
_UA = {"User-Agent": "NVDA-OpenSAPI4-setup", "Accept": "application/vnd.github+json"}


# ----------------------------------------------------------------------- downloading and unpacking
def _fetch(url, dest, report, cancel=lambda: False):
    resp = urllib.request.urlopen(urllib.request.Request(url, headers=_UA), timeout=60)
    total = int(resp.headers.get("Content-Length") or 0)
    got = 0
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + ".part"
    with open(part, "wb") as f:
        while True:
            if cancel():
                raise RuntimeError("cancelled")
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            if total:
                report(min(1.0, got / float(total)))
    if total and got != total:
        raise RuntimeError("the download was cut short")
    os.replace(part, dest)


def _extract(archive, dest):
    """Unpack a zip into dest (refusing paths that would leave it)."""
    base = os.path.realpath(dest)
    os.makedirs(base, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        for member in z.infolist():
            target = os.path.realpath(os.path.join(base, member.filename))
            if not (target == base or target.startswith(base + os.sep)):
                raise RuntimeError("the archive has an unsafe path")
        z.extractall(base)
        if os.name != "nt":                                   # keep the programs runnable (not needed on Windows)
            for member in z.infolist():
                mode = member.external_attr >> 16
                if mode and not member.is_dir():
                    try:
                        os.chmod(os.path.join(base, member.filename), mode)
                    except OSError:
                        pass


def release_assets():
    """(main zip asset, voices zip asset or None) of the newest OpenSAPI4 release for 64-bit Windows."""
    with urllib.request.urlopen(urllib.request.Request(API, headers=_UA), timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    assets = data.get("assets", [])
    main = next((a for a in assets if a["name"].endswith("windows-x64.zip")), None)
    voices = next((a for a in assets if a["name"].startswith("opensapi4-voices") and a["name"].endswith(".zip")), None)
    if main is None:
        raise RuntimeError("the release has no 64-bit Windows archive")
    return main, voices


def finish_install():
    """Check what was unpacked: the program must run and the voices must be found."""
    exe = common.find_exe()
    if not exe:
        raise RuntimeError("opensapi4.exe was not found in the archive")
    if not os.path.isdir(os.path.join(os.path.dirname(exe), "voices")):
        raise RuntimeError("the voice data (the voices folder) is missing")
    si, flags = common.startup()
    out = subprocess.run([exe, "voices", "-json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         startupinfo=si, creationflags=flags, timeout=120, cwd=os.path.dirname(exe))
    if out.returncode != 0:
        raise RuntimeError("the program could not list the voices: " + out.stderr.decode("utf-8", "replace")[:200])
    voices = json.loads(out.stdout.decode("utf-8", errors="replace"))
    os.makedirs(common.DATA, exist_ok=True)
    with open(common.VOICE_CACHE, "w", encoding="utf-8") as f:
        json.dump(voices, f)
    return len(voices)


def install_from_files(paths, report):
    """Unpack the given zip files (the program, and the voices if they came separately)."""
    shutil.rmtree(common.PROGRAM, ignore_errors=True)
    for i, p in enumerate(paths):
        report(0.1 + 0.8 * i / max(1, len(paths)), "Unpacking")
        _extract(p, common.PROGRAM)
    exe = common.find_exe()
    if exe and not os.path.isdir(os.path.join(os.path.dirname(exe), "voices")):
        # a voices archive that holds only the contents of the voices folder
        for p in paths:
            with zipfile.ZipFile(p) as z:
                names = z.namelist()
            if any(n.startswith(("microsoft/", "truvoice/")) for n in names):
                _extract(p, os.path.join(os.path.dirname(exe), "voices"))
    report(0.95, "Checking")
    return finish_install()


def download_all(report, cancel=lambda: False):
    main, voices = release_assets()
    tmp = os.path.join(common.DATA, "download")
    shutil.rmtree(tmp, ignore_errors=True)
    files = []
    main_path = os.path.join(tmp, main["name"])
    _fetch(main["browser_download_url"], main_path, lambda f: report(0.8 * f, "Downloading the program"), cancel)
    files.append(main_path)
    # the voices come inside the main archive; only if they do not, the separate voices archive is needed
    with zipfile.ZipFile(main_path) as z:
        has_voices = any("/voices/" in n or n.startswith("voices/") for n in z.namelist())
    if not has_voices:
        if voices is None:
            raise RuntimeError("the release has no voice data")
        vpath = os.path.join(tmp, voices["name"])
        _fetch(voices["browser_download_url"], vpath, lambda f: report(0.8 + 0.1 * f, "Downloading the voices"), cancel)
        files.append(vpath)
    count = install_from_files(files, report)
    shutil.rmtree(tmp, ignore_errors=True)
    report(1.0, "Finished")
    return count


# ----------------------------------------------------------------------- dialogs
class ProgressDialog(wx.Dialog):
    def __init__(self, parent):
        super().__init__(parent, title="OpenSAPI4", style=wx.CAPTION)
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.status = wx.StaticText(self, label="Starting...")
        self.gauge = wx.Gauge(self, range=100, size=(360, 22))
        sizer.Add(self.status, 0, wx.ALL, 10)
        sizer.Add(self.gauge, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 10)
        self.SetSizerAndFit(sizer)
        self.CenterOnScreen()
        self.Bind(wx.EVT_CLOSE, lambda e: None)
        self._last = -10

    def update(self, fraction, text):
        pct = int(max(0.0, min(1.0, fraction)) * 100)
        self.gauge.SetValue(pct)
        self.status.SetLabel("%s: %d percent" % (text, pct))
        if pct - self._last >= 10 or pct == 100:
            self._last = pct
            ui.message("%s, %d percent" % (text, pct))


class SetupDialog(wx.Dialog):
    def __init__(self, parent):
        super().__init__(parent, title="OpenSAPI4")
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.info = wx.StaticText(self, label=self._status())
        sizer.Add(self.info, 0, wx.ALL, 12)
        self.download = wx.Button(self, label="&Download (program and voices from the internet)")
        self.fromFile = wx.Button(self, label="&Use a zip file I downloaded...")
        self.delete = wx.Button(self, label="D&elete the downloaded files")
        self.close = wx.Button(self, wx.ID_CANCEL, label="&Close")
        for b in (self.download, self.fromFile, self.delete, self.close):
            sizer.Add(b, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.SetSizerAndFit(sizer)
        self.CenterOnScreen()
        self.download.SetDefault()
        self.download.Bind(wx.EVT_BUTTON, self._onDownload)
        self.fromFile.Bind(wx.EVT_BUTTON, self._onFile)
        self.delete.Bind(wx.EVT_BUTTON, self._onDelete)
        self._buttons()

    @staticmethod
    def _status():
        if common.installed():
            try:
                n = len(common.list_voices())
            except Exception:
                n = 0
            return "OpenSAPI4 is downloaded (%d voices). Choose it in the NVDA speech settings." % n
        return "OpenSAPI4 has not been downloaded yet."

    def _buttons(self):
        self.info.SetLabel(self._status())
        self.delete.Show(common.installed())
        self.Layout()

    def _run(self, job):
        progress = ProgressDialog(self)
        result = []

        def report(fraction, text="Working"):
            wx.CallAfter(progress.update, fraction, text)

        def worker():
            try:
                result.append(job(report))
            except Exception as e:
                log.error("OpenSAPI4 setup failed", exc_info=True)
                result.append(e)
            finally:
                wx.CallAfter(progress.EndModal, wx.ID_OK)

        threading.Thread(target=worker, daemon=True, name="opensapi4-setup").start()
        progress.ShowModal()
        progress.Destroy()
        if result and not isinstance(result[0], Exception):
            gui.messageBox("Done: %d voices found. Choose OpenSAPI4 in the NVDA speech settings." % result[0],
                           "OpenSAPI4", wx.OK | wx.ICON_INFORMATION)
        else:
            gui.messageBox("It failed: %s\n\nYou can download the Windows 64-bit zip yourself from "
                           "github.com/phyce/OpenSAPI4/releases and use the button \"Use a zip file I downloaded\"."
                           % (result[0] if result else "unknown error"), "OpenSAPI4", wx.OK | wx.ICON_ERROR)
        self._buttons()

    def _onDownload(self, evt):
        self._run(lambda report: download_all(report))

    def _onFile(self, evt):
        dlg = wx.FileDialog(self, "Choose the OpenSAPI4 zip file (and the voices zip, if it is separate)",
                            wildcard="Zip files (*.zip)|*.zip", style=wx.FD_OPEN | wx.FD_MULTIPLE)
        if dlg.ShowModal() != wx.ID_OK:
            dlg.Destroy()
            return
        paths = dlg.GetPaths()
        dlg.Destroy()
        self._run(lambda report: install_from_files(paths, report))

    def _onDelete(self, evt):
        if gui.messageBox("Do you want to delete the downloaded OpenSAPI4 files?", "OpenSAPI4",
                          wx.YES_NO | wx.ICON_QUESTION) == wx.YES:
            shutil.rmtree(common.DATA, ignore_errors=True)
            self._buttons()


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    def __init__(self):
        super().__init__()
        self._open = False
        tools = gui.mainFrame.sysTrayIcon.toolsMenu
        self._item = tools.Append(wx.ID_ANY, "OpenSAPI4...")
        gui.mainFrame.sysTrayIcon.Bind(wx.EVT_MENU, self._onMenu, self._item)

    def terminate(self):
        try:
            gui.mainFrame.sysTrayIcon.toolsMenu.Remove(self._item)
        except Exception:
            pass
        super().terminate()

    def _onMenu(self, evt):
        if self._open:
            return
        self._open = True
        try:
            try:
                gui.mainFrame.prePopup()
            except Exception:
                pass
            dlg = SetupDialog(gui.mainFrame)
            dlg.ShowModal()
            dlg.Destroy()
            try:
                gui.mainFrame.postPopup()
            except Exception:
                pass
        finally:
            self._open = False
