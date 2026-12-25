"""Self-test: makes sample models in a temp folder, processes them, checks the results."""
import os, sys, subprocess, tempfile, warnings
warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import trimesh
from print_watcher.config import Config
from print_watcher.state import State
from print_watcher.watcher import Watcher, scan_files
from print_watcher.report import write_review

fails = 0


def check(ok, msg):
    global fails
    print(("PASS " if ok else "FAIL ") + msg)
    fails += 0 if ok else 1


def main():
    tmp = tempfile.mkdtemp(prefix="pw-test-")
    root = os.path.join(tmp, "3D Prints Share")
    subprocess.run([sys.executable, os.path.join(HERE, "make_samples.py"), root], check=True, capture_output=True)
    cfg = Config(watch_folder=root, notify=False, settle_seconds=0)
    w = Watcher(cfg, State(os.path.join(tmp, "state.db")))
    w.process(sorted(scan_files(cfg)))
    write_review(w.state, cfg)
    by = {r["name"]: r for r in w.state.records()}
    expect = {"phone_stand.stl": "fits", "long_rail.stl": "rotated", "tray_set.stl": "repacked",
              "hinge_box.stl": "scaled", "garden_sign.stl": "redesign", "lid_v1.stl": "skipped-version",
              "lid_v2.stl": "fits", "bracket.3mf": "fits", "mated_pins.stl": "fits"}
    for n, s in expect.items():
        check(by[n]["status"] == s, f"{n}: {by[n]['status']} (expected {s})")
    for r in by.values():
        for o in r.get("outputs", []):
            m = trimesh.load(o)
            check(m.extents[0] <= 140.01 and m.extents[1] <= 140.01, f"{os.path.basename(o)} fits the bed {m.extents.round(1)}")
            area = lambda z: sum(p.area for p in m.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1]).to_2D()[0].polygons_full)
            check(area(0.02) < area(0.6), f"{os.path.basename(o)} has a bottom chamfer")
    # mated rule: small mated features are chamfered, unmated ones stay sharp
    from shapely.geometry import Point
    mp = trimesh.load(by["mated_pins.stl"]["outputs"][0]); lo = mp.bounds[0]
    src = trimesh.load(by["mated_pins.stl"]["path"]); slo = src.bounds[0]
    def sec(m, z):
        return trimesh.path.polygons.paths_to_polygons if False else m.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1]).to_2D(to_2D=np.eye(4))[0].polygons_full
    import numpy as np
    def region_area(m, z, x, y, r):
        from shapely.ops import unary_union
        u = unary_union(sec(m, z)); return u.intersection(Point(x, y).buffer(r)).area
    off = lo - slo  # output is re-centred; map original coordinates
    for (x, y, r, what) in [(10, 15, 0.5, "1.0 mm mated pin"), (44, 6, 1.3, "1.5 mm unmated hole"), (56, 24.6, 0.6, "1.2 mm unmated fin")]:
        X, Y = x + off[0], y + off[1]
        a0, a6 = region_area(mp, 0.02, X, Y, r), region_area(mp, 0.6, X, Y, r)
        if "unmated" in what:
            check(abs(a0 - a6) < 0.02 * max(a6, 0.01) + 0.01, f"{what} keeps a sharp edge ({a0:.2f} vs {a6:.2f} mm2)")
        else:
            check(0.05 < a0 < a6, f"{what} chamfered but still on the bed ({a0:.2f} vs {a6:.2f} mm2)")
    tab0 = region_area(mp, 0.02, 30 + off[0], 15 + off[1], 0.6); tab6 = region_area(mp, 0.6, 30 + off[0], 15 + off[1], 0.6)
    check(0.05 < tab0 < tab6, f"1.2 mm mated tab chamfered but still on the bed ({tab0:.2f} vs {tab6:.2f} mm2)")
    hb = by["hinge_box.stl"]
    check(abs(hb["gaps_after"]["p10"] - hb["gaps_before"]["p10"]) < 0.03, f"hinge_box clearance kept {hb['gaps_before']['p10']} -> {hb['gaps_after']['p10']}")
    check(os.path.exists(os.path.join(cfg.review_dir, "review.html")), "review page written")

    # --- fingerprints: renames, moves, copies and edits ---------------------------------------
    import shutil, time as _t
    parts = os.path.join(root, "Parts")
    lid = by["lid_v2.stl"]; w.state.set_user_meta(lid["sha"], category="Kitchen", group_name="Lids")
    os.rename(os.path.join(parts, "lid_v2.stl"), os.path.join(parts, "lid_final.stl"))
    os.makedirs(os.path.join(root, "Moved"), exist_ok=True)
    shutil.move(os.path.join(parts, "bracket.3mf"), os.path.join(root, "Moved", "bracket.3mf"))
    shutil.copy(os.path.join(parts, "phone_stand.stl"), os.path.join(parts, "phone_stand copy.stl"))
    before = len(w.state.records())
    recs = w.process(sorted(scan_files(cfg)))
    check(recs == [], f"renamed, moved and copied files were not processed again ({len(recs)} processed)")
    check(len(w.state.records()) == before, "no duplicate records after rename / move / copy")
    r = w.state.record_by_sha(lid["sha"])
    check(r["name"] == "lid_final.stl" and "lid_v2.stl" in " ".join(r.get("renamed_from", [])), "rename is recorded")
    check(w.state.user_meta()[lid["sha"]]["category"] == "Kitchen", "category follows the file through a rename")
    # edit a file in place: new contents -> processed again, old version marked replaced
    p = os.path.join(parts, "garden_sign.stl")
    m = trimesh.load(p); m.apply_scale(0.5); m.export(p)
    recs = w.process([p])
    check(len(recs) == 1 and recs[0]["status"] != "redesign", f"edited file processed again ({recs[0]['status'] if recs else 'none'})")
    check(not any(x["name"] == "garden_sign.stl" and x["status"] == "redesign" for x in w.state.records()), "old version of edited file hidden")
    # a fresh State on the same database remembers everything
    from print_watcher.state import State as S2
    check(len(S2(os.path.join(tmp, "state.db")).records()) == len(w.state.records()), "database survives a restart")

    # --- memory and time guard ------------------------------------------------------------
    from print_watcher.guard import run_guarded, _selftest_hog
    kind, msg = run_guarded(_selftest_hog, 400, 30, max_mb=200, max_seconds=60)
    check(kind == "memory", f"a job using too much memory is stopped ({kind}: {msg})")
    kind, msg = run_guarded(_selftest_hog, 10, 30, max_mb=2000, max_seconds=3)
    check(kind == "timeout", f"a job taking too long is stopped ({kind})")
    kind, res = run_guarded(_selftest_hog, 10, 0, max_mb=2000, max_seconds=60)
    check(kind == "ok", "a normal job finishes")
    from print_watcher.render import _split_long
    big = trimesh.creation.box((100, 100, 2)).subdivide().subdivide().subdivide().subdivide().subdivide()
    out = _split_long(big)
    check(len(out.faces) <= 60000, f"picture step can't balloon a big model ({len(big.faces)} -> {len(out.faces)} faces)")

    # --- background queue: existing files worked through a few per pass -------------------
    cfg2 = Config(watch_folder=root, notify=False, settle_seconds=0, batch_limit=2)
    w2 = Watcher(cfg2, State(os.path.join(tmp, "state2.db")))
    subprocess.run([sys.executable, os.path.join(HERE, "make_samples.py"), root], check=True, capture_output=True)
    n = w2.queue_existing()
    passes, total = 0, 0
    while w2.state.pending() and passes < 20:
        total += len(w2.tick()); passes += 1
    from print_watcher.state import file_sha
    uniq = len({file_sha(p) for p in scan_files(cfg2)})
    check(n > 0 and not w2.state.pending() and len(w2.state.records()) == uniq and passes >= uniq // 2,
          f"queued {n} existing files ({uniq} different), all done in {passes} passes of 2")
    check(w2.state.meta("bulk") is None, "one summary at the end of the queue")

    # --- only one job at a time --------------------------------------------------------------
    env = dict(os.environ, HOME=tmp)
    cmd = [sys.executable, "-m", "print_watcher", "--folder", root, "probe", os.path.join(root, "Parts", "hinge_box.stl")]
    first = subprocess.Popen(cmd, env=env, cwd=os.path.dirname(HERE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    import time as _tm; _tm.sleep(1.0)
    second = subprocess.run(cmd, env=env, cwd=os.path.dirname(HERE), capture_output=True, text=True)
    first.wait(120)
    check(second.returncode != 0 and "already running" in (second.stdout + second.stderr),
          "a second job is refused while one runs")
    third = subprocess.run(cmd, env=env, cwd=os.path.dirname(HERE), capture_output=True, text=True)
    check(third.returncode == 0, "the lock is released when the first job ends")

    # --- live review page server -----------------------------------------------------------
    import json, urllib.request, urllib.error
    cfg.review_port = 18765
    from print_watcher.server import start_server
    srv = start_server(w.state, cfg)
    page = urllib.request.urlopen("http://127.0.0.1:18765/").read().decode()
    check("3dprint-watcher review" in page and lid["sha"] in page, "live page serves")
    req = urllib.request.Request("http://127.0.0.1:18765/api/meta", data=json.dumps({"sha": lid["sha"], "decision": "ok", "note": "hi"}).encode(),
                                 headers={"Content-Type": "application/json", "X-PW": "1"}, method="POST")
    urllib.request.urlopen(req).read()
    check(w.state.user_meta()[lid["sha"]]["note"] == "hi", "live page saves choices to the database")
    bad = urllib.request.Request("http://127.0.0.1:18765/api/meta", data=json.dumps({"sha": lid["sha"], "note": "x"}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(bad); ok = False
    except urllib.error.HTTPError as e:
        ok = e.code == 403
    check(ok, "save without the page's header is refused")
    srv.shutdown()
    print(f"\n{'All passed' if not fails else str(fails) + ' failed'} ({tmp})")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":   # worker processes re-import this file, so the test runs only here
    main()
