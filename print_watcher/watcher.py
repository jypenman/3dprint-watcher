"""The loop: look for new or changed model files, wait until they finish copying, process them."""
from __future__ import annotations

import os
import time

from .config import Config
from .notify import notify, add_reminder
from .processor import assess, process_file, FITTING
from .report import write_review
from .state import State, file_sha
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
    def _assess_cached(self, p: str, sha: str | None = None) -> dict | None:
        try:
            sha = sha or file_sha(p)
        except OSError:
            return None
        a = self.state.assess_get(sha)
        if a:
            return a
        try:
            a = assess(p, self.cfg)
        except Exception:
            a = {"fits_printer": False, "how": "unreadable"}
        self.state.assess_set(sha, a)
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
    def process(self, paths: list[str], force: bool = False) -> list[dict]:
        """Process files. A file whose contents were already processed (renamed, moved or copied)
        is only noted under its new name, never processed again, unless force is set."""
        todo = []
        for p in paths:
            p = os.path.abspath(p)
            try:
                st = os.stat(p)
                sha = file_sha(p)
            except OSError:
                continue
            known = self.state.record_by_sha(sha)
            if known and not force:
                old = known["path"]
                if old != p and os.path.exists(old):
                    known.setdefault("copies", [])
                    if p not in known["copies"]:
                        known["copies"].append(p)
                    self.state.put_record(known)
                    print(f"[same as {os.path.basename(old)}] {os.path.basename(p)}: identical contents, skipped")
                elif old != p:
                    self.state.move_record(sha, p)
                    print(f"[renamed] {os.path.basename(old)} -> {os.path.basename(p)}: already processed, skipped")
                else:
                    self.state.mark_missing(sha, False)
                self.state.set_seen(p, st.st_size, st.st_mtime, sha)
                continue
            todo.append((p, sha, st))
        for p, sha, _ in todo:      # assess the whole batch first so versions see each other
            self._assess_cached(p, sha)
        recs = []
        for p, sha, st in todo:
            # this path used to hold other contents: that older version is replaced
            for r in self.state.q("SELECT sha FROM files WHERE path=? AND sha<>?", (p, sha)):
                old = self.state.record_by_sha(r["sha"])
                old["missing"] = True
                old["replaced_by"] = sha
                self.state.put_record(old)
            rec = process_file(p, self.cfg, self.sibling_that_fits, render=self.render, sha=sha)
            self.state.put_record(rec)
            self.state.set_seen(p, st.st_size, st.st_mtime, sha)
            recs.append(rec)
            print(f"[{rec['status']}] {rec['name']}: {'; '.join(rec['notes']) or 'ok'}")
        self.resolve_versions()
        return recs

    def resolve_versions(self):
        """An oversized file stops needing review once another version of it fits."""
        for rec in self.state.records():
            p = rec["path"]
            if rec.get("status") in ("scaled", "redesign") and os.path.exists(p):
                other = self.sibling_that_fits(p)
                changed = False
                if other and rec.get("resolved_by") != other:
                    rec["resolved_by"], rec["needs_review"], changed = other, False, True
                elif not other and rec.get("resolved_by"):
                    rec.pop("resolved_by"); rec["needs_review"] = True; changed = True
                if changed:
                    self.state.put_record(rec)

    def check_missing(self, files: dict):
        """Mark processed files whose contents are no longer anywhere in the folder."""
        present = {s for (_, _, s) in self.state.seen().values() if s}
        for rec in self.state.records():
            if rec["path"] not in files and rec["sha"] not in present:
                self.state.mark_missing(rec["sha"], True)

    def tick(self, process_existing: bool = False) -> list[dict]:
        cfg, st = self.cfg, self.state
        now = time.time()
        files = scan_files(cfg)
        if not st.meta("baseline_done") and not process_existing:
            for p, (size, mtime) in files.items():
                st.set_seen(p, size, mtime, None)
            st.set_meta("baseline_done", True)
            print(f"Watching {cfg.watch_folder}: {len(files)} existing files noted, only new ones get processed.")
            return []
        st.set_meta("baseline_done", True)
        seen, pending = st.seen(), st.pending()
        ready = []
        for p, (size, mtime) in files.items():
            s = seen.get(p)
            if s and (s[0], s[1]) == (size, mtime):
                continue
            pend = pending.get(p)
            if not pend or (pend[0], pend[1]) != (size, mtime):
                st.set_pending(p, size, mtime, now)
                continue
            if now - pend[2] >= cfg.settle_seconds and now - mtime >= cfg.settle_seconds:
                ready.append(p)
        for p in seen:
            if p not in files:
                st.drop_seen(p)
        recs = []
        if ready:
            for p in ready:
                st.drop_pending(p)
            recs = self.process(sorted(ready))
        self.check_missing(files)
        if ready:
            page = write_review(st, cfg)
            self.announce(recs, page)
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
        url = f"http://127.0.0.1:{self.cfg.review_port}/" if self.cfg.review_server else page
        notify("3dprint-watcher", "; ".join(parts) or "processed", url if review else None)
        if self.cfg.reminders:
            for r in review:
                add_reminder(f"Review 3D print: {r['name']}", "; ".join(r["notes"]) + f"\n{url}",
                             self.cfg.reminders_list)

    def run(self, process_existing: bool = False):
        if self.cfg.review_server:
            from .server import start_server
            start_server(self.state, self.cfg)
        print(f"3dprint-watcher running. Folder: {self.cfg.watch_folder}. Ctrl-C to stop.")
        while True:
            try:
                self.tick(process_existing)
            except Exception as e:
                print(f"[watcher error] {e}")
            process_existing = False
            time.sleep(self.cfg.poll_seconds)
