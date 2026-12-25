"""The loop: look for new or changed model files, wait until they finish copying, process them."""
from __future__ import annotations

import os
import time

from .config import Config
from .notify import notify, add_reminder
from .processor import assess, process_file, FITTING
from .report import write_review
from .state import State
from .versions import group_key


def is_ours(name: str) -> bool:
    stem = os.path.splitext(name)[0].lower()
    return "_ready" in stem


_ASKED_DOWNLOAD: set[str] = set()


def _ask_icloud_download(folder: str, placeholder: str, cfg: Config) -> None:
    """'.lid.stl.icloud' means iCloud hasn't downloaded lid.stl yet: ask it to (macOS only)."""
    import subprocess
    import sys
    real = placeholder[1:-len(".icloud")]
    if os.path.splitext(real)[1].lower() not in cfg.extensions or sys.platform != "darwin":
        return
    target = os.path.join(folder, real)
    if target in _ASKED_DOWNLOAD:
        return
    _ASKED_DOWNLOAD.add(target)
    try:
        subprocess.run(["brctl", "download", target], timeout=20, check=False, capture_output=True)
    except Exception:
        pass


def scan_files(cfg: Config) -> dict[str, tuple[int, float]]:
    out = {}
    skip_dirs = {cfg.output_subfolder.lower(), cfg.review_folder.lower()}
    for root, dirs, files in os.walk(cfg.watch_folder):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in skip_dirs]
        for n in files:
            if n.startswith(".") and n.endswith(".icloud"):
                _ask_icloud_download(root, n, cfg)
                continue
            if n.startswith(".") or n.endswith(".icloud") or is_ours(n):
                continue  # ".x.stl.icloud" = not downloaded yet
            if os.path.splitext(n)[1].lower() not in cfg.extensions:
                continue
            p = os.path.join(root, n)
            try:
                st = os.stat(p)
            except OSError:
                continue
            out[p] = (st.st_size, st.st_mtime)
    return out


class Watcher:
    def __init__(self, cfg: Config, state: State | None = None, render: bool = True):
        self.cfg = cfg
        self.state = state or State()
        self.render = render

    # --- version matching -------------------------------------------------------------
    def _assess_cached(self, p: str) -> dict | None:
        try:
            st = os.stat(p)
        except OSError:
            return None
        a = self.state.data["assess"].get(p)
        if a and a.get("mtime") == st.st_mtime:
            return a
        try:
            a = assess(p, self.cfg) | {"mtime": st.st_mtime}
        except Exception:
            a = {"fits_printer": False, "how": "unreadable", "mtime": st.st_mtime}
        self.state.data["assess"][p] = a
        return a

    def sibling_that_fits(self, path: str) -> str | None:
        key = group_key(path)
        folder = os.path.dirname(os.path.abspath(path))
        try:
            names = os.listdir(folder)
        except OSError:
            return None
        for n in sorted(names):
            q = os.path.join(folder, n)
            if q == os.path.abspath(path) or n.startswith(".") or is_ours(n):
                continue
            if os.path.splitext(n)[1].lower() not in self.cfg.extensions or group_key(q) != key:
                continue
            a = self._assess_cached(q)
            if a and a.get("fits_printer"):
                return q
        return None

    # --- processing -------------------------------------------------------------------
    def process(self, paths: list[str]) -> list[dict]:
        for p in paths:            # assess the whole batch first so versions see each other
            self._assess_cached(p)
        recs = []
        for p in paths:
            rec = process_file(p, self.cfg, self.sibling_that_fits, render=self.render)
            self.state.files[os.path.abspath(p)] = rec
            st = os.stat(p)
            self.state.data["seen"][p] = [st.st_size, st.st_mtime]
            recs.append(rec)
            print(f"[{rec['status']}] {rec['name']}: {'; '.join(rec['notes']) or 'ok'}")
        self.resolve_versions()
        return recs

    def resolve_versions(self):
        """An oversized file stops needing review once another version of it fits."""
        for p, rec in self.state.files.items():
            if rec.get("status") in ("scaled", "redesign") and os.path.exists(p):
                other = self.sibling_that_fits(p)
                if other:
                    rec["resolved_by"] = other
                    rec["needs_review"] = False
                elif rec.get("resolved_by"):
                    rec.pop("resolved_by")
                    rec["needs_review"] = True

    def tick(self, process_existing: bool = False) -> list[dict]:
        cfg, data = self.cfg, self.state.data
        now = time.time()
        files = scan_files(cfg)
        if not data["baseline_done"] and not process_existing:
            data["seen"] = {p: list(v) for p, v in files.items()}
            data["baseline_done"] = True
            self.state.save()
            print(f"Watching {cfg.watch_folder}: {len(files)} existing files noted, only new ones get processed.")
            return []
        data["baseline_done"] = True
        ready = []
        for p, (size, mtime) in files.items():
            if data["seen"].get(p) == [size, mtime]:
                continue
            pend = data["pending"].get(p)
            if not pend or pend[0] != size or pend[1] != mtime:
                data["pending"][p] = [size, mtime, now]
                continue
            if now - pend[2] >= cfg.settle_seconds and now - mtime >= cfg.settle_seconds:
                ready.append(p)
        for p in list(data["seen"]):
            if p not in files:
                data["seen"].pop(p, None)
                if p in self.state.files:
                    self.state.files[p]["status_note"] = "original file removed"
                    self.state.files[p]["needs_review"] = False
        recs = []
        if ready:
            for p in ready:
                data["pending"].pop(p, None)
            recs = self.process(sorted(ready))
            page = write_review(self.state, cfg)
            self.announce(recs, page)
        self.state.save()
        return recs

    def announce(self, recs: list[dict], page: str):
        if not recs or not self.cfg.notify:
            return
        review = [r for r in recs if r.get("needs_review") and not r.get("resolved_by")]
        ok = [r for r in recs if r.get("status") in FITTING]
        parts = []
        if ok:
            parts.append(f"{len(ok)} ready to print")
        skipped = [r for r in recs if r.get("status") == "skipped-version"]
        if skipped:
            parts.append(f"{len(skipped)} too big but another version fits")
        if review:
            names = ", ".join(r["name"] for r in review[:3])
            parts.append(f"{len(review)} too big, please review: {names}")
        notify("3dprint-watcher", "; ".join(parts) or "processed", page if review else None)
        if self.cfg.reminders:
            for r in review:
                add_reminder(f"Review 3D print: {r['name']}", "; ".join(r["notes"]) + f"\n{page}",
                             self.cfg.reminders_list)

    def run(self, process_existing: bool = False):
        print(f"3dprint-watcher running. Folder: {self.cfg.watch_folder}. Ctrl-C to stop.")
        while True:
            try:
                self.tick(process_existing)
            except Exception as e:
                print(f"[watcher error] {e}")
            process_existing = False
            time.sleep(self.cfg.poll_seconds)
