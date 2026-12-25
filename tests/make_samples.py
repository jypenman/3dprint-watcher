"""Make a folder of sample models that exercise every path of the watcher."""
import os, sys, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import manifold3d as mf, trimesh
from print_watcher.geometry import from_manifold

out = sys.argv[1]
parts = os.path.join(out, "Parts")
os.makedirs(parts, exist_ok=True)
C = mf.Manifold.cube
cyl = lambda h, r, n=64: mf.Manifold.cylinder(h, r, r, n)
def save(m, name, folder=parts):
    from_manifold(m).export(os.path.join(folder, name))

# 1. fits as is: box with a big hole, a 1.5 mm hole, and a thin fin
save(C((60, 40, 10)) - cyl(20, 5).translate((15, 20, -5)) - cyl(20, 0.75, 32).translate((45, 20, -5))
     + C((20, 1.2, 8)).translate((59, 20, 0)), "phone_stand.stl")
# 2. long rail: only fits turned diagonally
save(C((175, 15, 8)) - cyl(20, 1.7, 32).translate((10, 7.5, -5)) - cyl(20, 1.7, 32).translate((165, 7.5, -5)), "long_rail.stl")
# 3. four trays in a row: fit once laid out 2 x 2
trays = [C((60, 60, 8)) - C((54, 54, 8)).translate((3, 3, 2)) for _ in range(4)]
save(mf.Manifold.batch_boolean([t.translate((i * 66, 0, 0)) for i, t in enumerate(trays)], mf.OpType.Add), "tray_set.stl")
# 4. too big box with a print-in-place pin (0.4 mm clearance) and M3 holes: shrink with clearances kept
box = C((170, 170, 20)) - cyl(30, 6.4, 96).translate((40, 40, -5))
for x, y in ((10, 10), (160, 10), (10, 160), (160, 160)):
    box = box - cyl(30, 1.6, 32).translate((x, y, -5))
save(box + cyl(20, 6, 96).translate((40, 40, 0)), "hinge_box.stl")
# 5. far too big: redesign
save(C((260, 100, 5)), "garden_sign.stl")
# 6. versions: v1 too big, v2 fits -> v1 is not resized
save(C((180, 120, 5)), "lid_v1.stl")
save(C((130, 120, 5)), "lid_v2.stl")
# 6b. mated small parts (print-in-place): 1.0 mm pin in a 1.8 mm hole, 1.2 mm tab in a 2.0 mm slot,
#     plus an unmated 1.5 mm hole and an unmated 1.2 mm fin that should stay sharp
plate = (C((50, 30, 4)) - cyl(10, 0.9, 48).translate((10, 15, -2)) - C((20, 2.0, 10)).translate((20, 14, -2))
         - cyl(10, 0.75, 32).translate((44, 6, -2)) + C((15, 1.2, 4)).translate((49, 24, 0)))
pin = cyl(8, 0.5, 32).translate((10, 15, 0))
tab = C((18, 1.2, 6)).translate((21, 14.4, 0))
save(plate + pin + tab, "mated_pins.stl")
# 7. a 3MF file
from_manifold(C((40, 30, 12)) - cyl(20, 4).translate((20, 15, -5))).export(os.path.join(parts, "bracket.3mf"))
# 8. a real model from the parts library
src = "/mnt/project-files/3d-models/parts-library/any-PLA-PETG-ABS/hinge-pinned/G07_knuckle-hinge-leaves-outer-inner-bosl2-1/knuckle_hinge_outer.stl"
if os.path.exists(src):
    shutil.copy(src, os.path.join(parts, "knuckle_hinge_outer.stl"))
print("samples in", out)
