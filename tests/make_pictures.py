"""Before / after pictures for the README and report."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np, trimesh
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from print_watcher import geometry as G
from print_watcher.render import chamfer_compare_png, before_after_png, draw_model
from print_watcher.fit import Bed, needed_scale

root, out = sys.argv[1], sys.argv[2]
P = lambda n: os.path.join(root, "Parts", n)
R = lambda n: os.path.join(root, "Parts", "Print-ready", n)
load = lambda p: G.drop_to_bed(G.load_mesh(p))

# 1. chamfer close-up
chamfer_compare_png(load(P("phone_stand.stl")), load(R("phone_stand_ready.stl")),
                    os.path.join(out, "1_chamfer_before_after.png"))

# 2. resize, with the clearance around the pin
before, after = load(P("hinge_box.stl")), load(R("hinge_box_ready_scaled82.stl"))
plain = before.copy(); s = 0.82; plain.apply_scale(needed_scale([before], Bed()))
fig = plt.figure(figsize=(13, 4.2), dpi=110)
ax = fig.add_subplot(1, 4, 1, projection="3d", computed_zorder=False); draw_model(ax, before, bed=(150, 150), color=(0.85, 0.45, 0.25), title="Before: 170 mm, too big (red = bed)")
ax = fig.add_subplot(1, 4, 2, projection="3d", computed_zorder=False); draw_model(ax, after, bed=(150, 150), title="After: shrunk to 82%, fits")
def gap_panel(ax, mesh, title):
    lo, hi = mesh.bounds
    # pin centre sits 40 mm in from the corner before scaling
    k = (hi[0] - lo[0]) / 170.0
    cx, cy = lo[0] + 40 * k, lo[1] + 40 * k
    sec = mesh.section(plane_origin=[0, cy, 0], plane_normal=[0, 1, 0])
    for e in sec.entities:
        pts = sec.vertices[e.points]; ax.plot(pts[:, 0] - cx, pts[:, 2], color="black", lw=1.5)
    ax.set_xlim(4.0, 7.6); ax.set_ylim(-0.3, 3.0); ax.set_aspect("equal"); ax.grid(alpha=.3)
    ax.set_title(title, fontsize=10); ax.set_xlabel("mm from pin centre")
g_plain = 0.4 * needed_scale([before], Bed())
ax = fig.add_subplot(1, 4, 3); gap_panel(ax, plain, f"Plain shrinking: pin gap {g_plain:.2f} mm")
ax = fig.add_subplot(1, 4, 4); gap_panel(ax, after, "3dprint-watcher: pin gap kept at 0.40 mm")
fig.tight_layout(); fig.savefig(os.path.join(out, "2_resize_before_after.png"), facecolor="white"); plt.close(fig)

# 3. turned and laid out again
before_after_png(load(P("long_rail.stl")), [load(R("long_rail_ready.stl"))], os.path.join(out, "3_rotated.png"),
                 titles=["Before: 175 mm rail, too long", "After: turned 42.5 degrees, fits"])
before_after_png(load(P("tray_set.stl")), [load(R("tray_set_ready.stl"))], os.path.join(out, "4_repacked.png"),
                 titles=["Before: 4 trays in a row, 258 mm", "After: same trays, full size, 2 x 2"])
print("pictures in", out)

# 5. mated rule: pin in its hole and tab in its slot
b, a = load(P("mated_pins.stl")), load(R("mated_pins_ready.stl"))
fig, axes = plt.subplots(2, 2, figsize=(10, 6.4), dpi=120)
def cut(ax, mesh, normal, origin, xlim, title, xi):
    sec = mesh.section(plane_origin=origin, plane_normal=normal)
    for e in sec.entities:
        pts = sec.vertices[e.points]
        ax.fill(pts[:, xi], pts[:, 2], color=(0.55, 0.72, 0.92)); ax.plot(pts[:, xi], pts[:, 2], color="black", lw=1.3)
    ax.fill_between([xlim[0] - 1, xlim[1] + 1], -0.3, 0, color=(0.8, 0.8, 0.8))
    ax.set_xlim(*xlim); ax.set_ylim(-0.3, 2.2); ax.set_aspect("equal"); ax.grid(alpha=.3); ax.set_title(title, fontsize=10)
lo = b.bounds[0]   # both are centred the same way (sample sits at origin corner before centring)
px, py = lo[0] + 10, lo[1] + 15     # pin centre
tx = lo[0] + 30                      # cut across the tab
cut(axes[0, 0], b, [0, 1, 0], [0, py, 0], (px - 1.6, px + 1.6), "Before: 1.0 mm pin (middle) in a 1.8 mm hole", 0)
cut(axes[0, 1], a, [0, 1, 0], [0, py, 0], (px - 1.6, px + 1.6), "After: pin and hole edges both chamfered", 0)
cut(axes[1, 0], b, [1, 0, 0], [tx, 0, 0], (py - 1.6, py + 1.6), "Before: 1.2 mm tab (middle) in a 2.0 mm slot", 1)
cut(axes[1, 1], a, [1, 0, 0], [tx, 0, 0], (py - 1.6, py + 1.6), "After: tab and slot chamfered, tab keeps a line on the bed", 1)
for ax in axes.flat: ax.set_xlabel("mm")
fig.tight_layout(); fig.savefig(os.path.join(out, "5_mated_chamfer.png"), facecolor="white"); plt.close(fig)
