"""macOS notifications (and, if turned on, a Reminders item)."""
from __future__ import annotations

import shutil
import subprocess
import sys


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def notify(title: str, message: str, open_path: str | None = None) -> None:
    if sys.platform != "darwin":
        print(f"[notify] {title}: {message}")
        return
    tn = shutil.which("terminal-notifier")
    try:
        if tn:  # lets a click open the review page
            args = [tn, "-title", title, "-message", message, "-sound", "Glass", "-group", "3dprint-watcher"]
            if open_path:
                url = open_path if open_path.startswith("http") else "file://" + open_path.replace(" ", "%20")
                args += ["-open", url]
            subprocess.run(args, timeout=10, check=False)
        else:
            subprocess.run(["osascript", "-e",
                            f'display notification "{_esc(message)}" with title "{_esc(title)}" sound name "Glass"'],
                           timeout=10, check=False)
    except Exception as e:
        print(f"[notify failed] {e}")


def add_reminder(text: str, notes: str, list_name: str = "Reminders") -> None:
    if sys.platform != "darwin":
        print(f"[reminder] {text}")
        return
    script = (f'tell application "Reminders" to tell list "{_esc(list_name)}" to '
              f'make new reminder with properties {{name:"{_esc(text)}", body:"{_esc(notes)}", priority:1}}')
    try:
        subprocess.run(["osascript", "-e", script], timeout=15, check=False)
    except Exception as e:
        print(f"[reminder failed] {e}")
