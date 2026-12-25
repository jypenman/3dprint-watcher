"""Only one 3dprint-watcher job at a time (watcher, scan, process or probe).

A lock file in ~/.3dprint-watcher is held while one runs; the operating system releases it the
moment that process ends, even if it crashes, so a stale lock can't block you. Inside a job,
models are always handled one after another, with at most one worker process at a time.
"""
from __future__ import annotations

import fcntl
import os
import sys

from .config import HOME

_held = None


def acquire(wait: bool = False, what: str = "") -> None:
    global _held
    os.makedirs(HOME, exist_ok=True)
    path = os.path.join(HOME, "running.lock")
    f = open(path, "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
    except BlockingIOError:
        f.seek(0)
        who = f.read().strip() or "another job"
        sys.exit(f"Another 3dprint-watcher job is already running ({who}). Only one runs at a time; "
                 f"wait for it to finish or stop it first.")
    f.seek(0); f.truncate()
    f.write(f"pid {os.getpid()}: {what}"); f.flush()
    _held = f
