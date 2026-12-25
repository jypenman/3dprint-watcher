"""3dprint-watcher command line.

  3dprint-watcher run                 watch the folder (new files only; existing ones are noted)
  3dprint-watcher run --process-existing   also process files already in the folder
  3dprint-watcher scan [--dry-run]    process every file in the folder that hasn't been done yet
  3dprint-watcher process FILE ...    process specific files now
  3dprint-watcher review              open the review page
  3dprint-watcher status              short summary
  3dprint-watcher install-agent       start automatically at login (launchd)
  3dprint-watcher uninstall-agent
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

from .config import load_config, HOME
from .processor import assess
from .report import write_review
from .state import State
from .watcher import Watcher, scan_files

LABEL = "com.joshpenman.3dprint-watcher"
PLIST = os.path.expanduser(f"~/Library/LaunchAgents/{LABEL}.plist")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="3dprint-watcher", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="config file (default ~/.3dprint-watcher/config.toml)")
    ap.add_argument("--folder", help="folder to watch (overrides config)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run"); r.add_argument("--process-existing", action="store_true")
    r.add_argument("--once", action="store_true", help="one pass, then exit")
    s = sub.add_parser("scan"); s.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("process"); p.add_argument("files", nargs="+")
    sub.add_parser("review"); sub.add_parser("status")
    sub.add_parser("install-agent"); sub.add_parser("uninstall-agent")
    a = ap.parse_args(argv)

    cfg = load_config(a.config)
    if a.folder:
        cfg.watch_folder = os.path.expanduser(a.folder)
    if a.cmd in ("run", "scan") and not os.path.isdir(cfg.watch_folder):
        sys.exit(f"Folder not found: {cfg.watch_folder}\nSet watch_folder in ~/.3dprint-watcher/config.toml")
    w = Watcher(cfg)

    if a.cmd == "run":
        if a.once:
            w.tick(a.process_existing)
            if a.process_existing:  # settle check needs a second look
                import time; time.sleep(cfg.settle_seconds + 1); w.tick(True)
        else:
            w.run(a.process_existing)
    elif a.cmd == "scan":
        todo = [p for p, v in scan_files(cfg).items()
                if w.state.files.get(p, {}).get("mtime") != v[1]]
        if a.dry_run:
            for p in todo:
                try:
                    print(f"{assess(p, cfg)['how']:>10}  {p}")
                except Exception as e:
                    print(f"{'error':>10}  {p}  ({e})")
            return
        w.process(sorted(todo))
        w.state.data["baseline_done"] = True
        w.state.data["seen"].update({p: list(v) for p, v in scan_files(cfg).items()})
        page = write_review(w.state, cfg); w.state.save(); print(f"Review page: {page}")
    elif a.cmd == "process":
        recs = w.process([os.path.abspath(f) for f in a.files])
        page = write_review(w.state, cfg); w.state.save()
        w.announce(recs, page); print(f"Review page: {page}")
    elif a.cmd == "review":
        page = write_review(w.state, cfg)
        subprocess.run(["open", page]) if sys.platform == "darwin" else print(page)
    elif a.cmd == "status":
        from collections import Counter
        c = Counter(r.get("status") for r in w.state.files.values())
        print(f"Folder: {cfg.watch_folder}\nProcessed: {dict(c)}\n"
              f"Waiting for review: {sum(1 for r in w.state.files.values() if r.get('needs_review') and not r.get('resolved_by'))}")
    elif a.cmd == "install-agent":
        install_agent(a.config)
    elif a.cmd == "uninstall-agent":
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", PLIST], check=False)
        if os.path.exists(PLIST):
            os.remove(PLIST)
        print("Stopped and removed the login agent.")


def install_agent(config_path=None):
    exe = os.path.join(HOME, "3dprint-watcher")
    args = [exe] + (["--config", config_path] if config_path else []) + ["run"]
    prog = "".join(f"<string>{x}</string>" for x in args)
    log = os.path.join(HOME, "watcher.log")
    plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>{LABEL}</string>
<key>ProgramArguments</key><array>{prog}</array>
<key>RunAtLoad</key><true/><key>KeepAlive</key><true/>
<key>ProcessType</key><string>Background</string><key>Nice</key><integer>10</integer>
<key>StandardOutPath</key><string>{log}</string><key>StandardErrorPath</key><string>{log}</string>
</dict></plist>"""
    os.makedirs(os.path.dirname(PLIST), exist_ok=True)
    with open(PLIST, "w") as f:
        f.write(plist)
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", PLIST], check=False, capture_output=True)
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", PLIST], check=False)
    print(f"Login agent installed: {PLIST}\nLog: {log}")


if __name__ == "__main__":
    main()
