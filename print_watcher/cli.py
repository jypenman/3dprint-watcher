"""3dprint-watcher command line.

  3dprint-watcher run                 watch the folder (new files only; existing ones are noted)
  3dprint-watcher run --process-existing   also process files already in the folder
  3dprint-watcher scan [--dry-run]    process every file in the folder that hasn't been done yet
  3dprint-watcher scan --background   same, but let the running watcher work through them a few at a time
  3dprint-watcher process FILE ...    process specific files now
  3dprint-watcher review              open the review page (live at http://127.0.0.1:8765/ while running)
  3dprint-watcher serve               just the review page server
  3dprint-watcher probe [FILE ...]    try files in a capped worker, report memory and time (writes nothing beside them)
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
    s.add_argument("--background", action="store_true",
                   help="hand the existing files to the running watcher, which works through them a few at a time")
    p = sub.add_parser("process"); p.add_argument("files", nargs="+")
    p.add_argument("--force", action="store_true", help="process again even if already done")
    sub.add_parser("review"); sub.add_parser("status"); sub.add_parser("serve")
    pr = sub.add_parser("probe", help="try every unprocessed file in a capped worker and report memory and time; "
                                      "writes nothing beside your files")
    pr.add_argument("--max-mb", type=float, default=None)
    pr.add_argument("files", nargs="*")
    sub.add_parser("install-agent"); sub.add_parser("uninstall-agent")
    a = ap.parse_args(argv)

    cfg = load_config(a.config)
    if a.folder:
        cfg.watch_folder = os.path.expanduser(a.folder)
    if a.cmd in ("run", "scan") and not os.path.isdir(cfg.watch_folder):
        sys.exit(f"Folder not found: {cfg.watch_folder}\nSet watch_folder in ~/.3dprint-watcher/config.toml")
    from . import lock
    if a.cmd in ("run", "process", "probe") or (a.cmd == "scan" and not a.dry_run):
        # the login agent waits its turn; anything you start by hand stops with a message
        lock.acquire(wait=(a.cmd == "run" and not a.once), what=f"3dprint-watcher {a.cmd}")
    w = Watcher(cfg)

    if a.cmd == "run":
        if a.once:
            w.tick(a.process_existing)
            if a.process_existing:  # settle check needs a second look
                import time; time.sleep(cfg.settle_seconds + 1); w.tick(True)
        else:
            w.run(a.process_existing)
    elif a.cmd == "scan":
        from .state import file_sha
        files = scan_files(cfg)
        if a.dry_run:
            for p in sorted(files):
                try:
                    done = w.state.record_by_sha(file_sha(p))
                    print(f"{'done' if done else assess(p, cfg)['how']:>10}  {p}")
                except Exception as e:
                    print(f"{'error':>10}  {p}  ({e})")
            return
        if a.background:
            n = w.queue_existing()
            print(f"Queued {n} files not yet processed. The watcher (install-agent or run) works through "
                  f"{cfg.batch_limit} every {cfg.poll_seconds:g} s and notifies you when done.")
            return
        w.process(sorted(files))          # already-done contents are skipped by fingerprint
        w.state.set_meta("baseline_done", True)
        w.check_missing(files)
        page = write_review(w.state, cfg); print(f"Review page: {page}")
    elif a.cmd == "process":
        recs = w.process([os.path.abspath(f) for f in a.files], force=a.force)
        page = write_review(w.state, cfg)
        w.announce(recs, page); print(f"Review page: {page}")
    elif a.cmd == "review":
        page = write_review(w.state, cfg)
        target = page
        if cfg.review_server:
            import urllib.request
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{cfg.review_port}/api/data", timeout=2)
                target = f"http://127.0.0.1:{cfg.review_port}/"
            except Exception:
                print("The watcher isn't running, so this opens the file copy (choices stay in that browser).")
        subprocess.run(["open", target]) if sys.platform == "darwin" else print(target)
    elif a.cmd == "probe":
        import csv, tempfile
        from . import guard
        from .state import file_sha
        from .watcher import _probe_in_worker
        cap = a.max_mb or cfg.max_memory_mb
        paths = [os.path.abspath(f) for f in a.files] or sorted(
            p for p in scan_files(cfg) if not w.state.record_by_sha(file_sha(p)))
        out = os.path.join(os.path.dirname(w.state.path), "probe.csv")
        print(f"Probing {len(paths)} files, {cap:.0f} MB cap each. Results: {out}", flush=True)
        with open(out, "w", newline="") as f, tempfile.TemporaryDirectory() as tmp:
            wr = csv.writer(f)
            wr.writerow(["file", "file_mb", "result", "peak_mb", "seconds", "detail"])
            for p in paths:
                kind, res = guard.run_guarded(_probe_in_worker, p, cfg, tmp, max_mb=cap, max_seconds=cfg.max_seconds)
                detail = res["status"] if kind == "ok" else res.splitlines()[0]
                row = [p, round(os.path.getsize(p) / 1e6, 1), kind, round(guard.last_peak_mb), round(guard.last_seconds, 1), detail]
                wr.writerow(row); f.flush()
                print(f"{kind:>8} {row[3]:>6} MB {row[4]:>6} s  {os.path.basename(p)}  ({detail})", flush=True)
    elif a.cmd == "serve":
        from .server import start_server
        start_server(w.state, cfg, background=False)
    elif a.cmd == "status":
        from collections import Counter
        recs = w.state.records()
        c = Counter(r.get("status") for r in recs)
        print(f"Folder: {cfg.watch_folder}\nDatabase: {w.state.path}\nProcessed: {dict(c)}\n"
              f"Still queued: {len(w.state.pending())}\n"
              f"Waiting for review: {sum(1 for r in recs if r.get('needs_review') and not r.get('resolved_by'))}")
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
