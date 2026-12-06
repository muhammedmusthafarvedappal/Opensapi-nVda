# -*- coding: utf-8 -*-
"""Runs when NVDA removes the add-on: delete everything that was downloaded."""
import os
import shutil


def onUninstall():
    try:
        import globalVars
        base = globalVars.appArgs.configPath
    except Exception:
        return
    shutil.rmtree(os.path.join(base, "OpenSAPI4"), ignore_errors=True)
