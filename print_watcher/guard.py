"""Run heavy work in a separate process with a memory and time limit.

Like giving each model its own workbench with a timer: if one model is so detailed that it would
eat your Mac's memory or take forever, that bench is cleared and the model goes on the review list,
while everything else keeps going.
"""
from __future__ import annotations

import multiprocessing as mp
import subprocess
import sys
import time
import traceback


_libproc = None


def _mac_footprint_mb(pid: int) -> float | None:
    """The 'Memory' figure Activity Monitor shows (phys_footprint), which also counts compressed
    and swapped memory, read straight from the kernel (proc_pid_rusage)."""
    global _libproc
    import ctypes
    try:
        if _libproc is None:
            _libproc = ctypes.CDLL("/usr/lib/libproc.dylib")
        buf = ctypes.create_string_buffer(512)
        if _libproc.proc_pid_rusage(ctypes.c_int(pid), ctypes.c_int(2), buf) != 0:   # RUSAGE_INFO_V2
            return None
        # rusage_info_v2: 16-byte uuid, then uint64s; ri_phys_footprint is the 8th (offset 72)
        return int.from_bytes(buf.raw[72:80], "little") / (1024 * 1024)
    except Exception:
        return None


def _rss_mb(pid: int) -> float:
    if sys.platform == "darwin":
        v = _mac_footprint_mb(pid)
        if v is not None:
            return v
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024.0
    except Exception:
        pass
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout
        return int(out.strip() or 0) / 1024.0
    except Exception:
        return 0.0


def _child(conn, func, args, kwargs, max_mb=None):
    # Ask the kernel for a hard cap too. Linux enforces RLIMIT_AS (allocations past it fail);
    # macOS ignores memory limits, so there the parent's fast watchdog below is what stops it.
    if max_mb:
        try:
            import resource
            lim = int(max_mb * 1.5 * 1024 * 1024)
            for r in ("RLIMIT_AS", "RLIMIT_DATA"):
                if hasattr(resource, r):
                    resource.setrlimit(getattr(resource, r), (lim, lim))
        except Exception:
            pass
    try:
        conn.send(("ok", func(*args, **kwargs)))
    except Exception as e:
        conn.send(("error", f"{e}\n{traceback.format_exc()[-1500:]}"))
    finally:
        conn.close()


last_peak_mb = 0.0
last_seconds = 0.0


def run_guarded(func, *args, max_mb: float = 3000, max_seconds: float = 600, **kwargs):
    """Returns ("ok", result) or ("error" | "memory" | "timeout", message).
    The peak memory and time of the last job are left in last_peak_mb / last_seconds."""
    global last_peak_mb, last_seconds
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe(duplex=False)
    p = ctx.Process(target=_child, args=(child, func, args, kwargs, max_mb), daemon=True)
    p.start()
    child.close()
    t0, peak = time.time(), 0.0
    try:
        while True:
            if parent.poll(0.1):      # check ten times a second
                try:
                    res = parent.recv()
                except EOFError:   # died mid-job: almost always the kernel refusing it more memory
                    res = ("memory", f"stopped by its {max_mb:.0f} MB memory limit (or crashed; peak seen {peak:.0f} MB)")
                p.join(10)
                if res[0] == "error" and "MemoryError" in res[1]:
                    return ("memory", f"needed more than {max_mb:.0f} MB of memory (the system refused more)")
                return res
            if not p.is_alive():
                p.join()
                return ("memory", f"stopped by its {max_mb:.0f} MB memory limit (or crashed, exit code {p.exitcode})")
            rss = _rss_mb(p.pid)
            peak = max(peak, rss)
            if rss > max_mb:
                p.kill(); p.join()
                return ("memory", f"needed more than {max_mb:.0f} MB of memory (stopped at {rss:.0f} MB)")
            if p.exitcode is not None and p.exitcode < 0:
                break
            if time.time() - t0 > max_seconds:
                p.kill(); p.join()
                return ("timeout", f"took longer than {max_seconds:.0f} s")
    finally:
        last_peak_mb, last_seconds = peak, time.time() - t0
        if p.is_alive():
            p.kill()


def _selftest_hog(mb: int, seconds: float = 30):
    """Used only by the self-test: grabs memory, then waits."""
    block = bytearray(int(mb) * 1024 * 1024)
    for i in range(0, len(block), 4096):
        block[i] = 1
    time.sleep(seconds)
    return len(block)
