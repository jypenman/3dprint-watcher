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

tmp = tempfile.mkdtemp(prefix="pw-test-")
root = os.path.join(tmp, "3D Prints Share")
subprocess.run([sys.executable, os.path.join(HERE, "make_samples.py"), root], check=True, capture_output=True)
cfg = Config(watch_folder=root, notify=False, settle_seconds=0)
w = Watcher(cfg, State(os.path.join(tmp, "state.json")))
w.process(sorted(scan_files(cfg)))
write_review(w.state, cfg)
by = {r["name"]: r for r in w.state.files.values()}
expect = {"phone_stand.stl": "fits", "long_rail.stl": "rotated", "tray_set.stl": "repacked",
          "hinge_box.stl": "scaled", "garden_sign.stl": "redesign", "lid_v1.stl": "skipped-version",
          "lid_v2.stl": "fits", "bracket.3mf": "fits", "mated_pins.stl": "fits"}
fails = 0
def check(ok, msg):
    global fails
    print(("PASS " if ok else "FAIL ") + msg)
    fails += 0 if ok else 1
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
print(f"\n{'All passed' if not fails else str(fails) + ' failed'} ({tmp})")
sys.exit(1 if fails else 0)
