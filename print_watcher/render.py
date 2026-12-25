"""Pictures: a shaded view of a model on the bed outline, and a close-up cross-section of a
bottom corner that shows the chamfer."""
from __future__ import annotations

import numpy as np
import trimesh
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection


def _simplify(mesh: trimesh.Trimesh, max_faces: int = 12000) -> trimesh.Trimesh:
    if len(mesh.faces) <= max_faces:
        return mesh
    try:
        return mesh.simplify_quadric_decimation(face_count=max_faces)
    except Exception:
        idx = np.random.default_rng(0).choice(len(mesh.faces), max_faces, replace=False)
        return trimesh.Trimesh(mesh.vertices, mesh.faces[idx], process=False)


def _split_long(m: trimesh.Trimesh, parts: int = 30, max_faces: int = 60000) -> trimesh.Trimesh:
    """Cut long thin triangles into smaller ones so matplotlib draws them in the right order.
    Done one step at a time and stopped before the count passes max_faces, so a big model
    can never balloon in memory (each step makes up to 4x the triangles)."""
    if len(m.faces) * 4 > max_faces:
        return m
    edge = float(m.extents.max()) / parts
    v, f = m.vertices, m.faces
    try:
        for _ in range(4):
            lengths = np.linalg.norm(v[f[:, [1, 2, 0]]] - v[f], axis=2).max(axis=1)
            if lengths.max() <= edge or len(f) * 4 > max_faces:
                break
            v, f = trimesh.remesh.subdivide(v, f, face_index=np.nonzero(lengths > edge)[0])
        return trimesh.Trimesh(v, f, process=False)
    except Exception:
        return m


def draw_model(ax, mesh, bed=None, color=(0.25, 0.55, 0.85), title=None):
    m = _split_long(_simplify(mesh))
    tris = m.vertices[m.faces]
    light = np.array([0.3, -0.5, 0.8]); light /= np.linalg.norm(light)
    shade = 0.35 + 0.65 * np.clip(m.face_normals @ light, 0, 1)
    cols = np.clip(np.outer(shade, color), 0, 1)
    ax.add_collection3d(Poly3DCollection(tris, facecolors=cols, edgecolors=cols, linewidths=0.3))
    lo, hi = m.bounds
    if bed is not None:
        bx, by = bed
        xs = [-bx / 2, bx / 2, bx / 2, -bx / 2, -bx / 2]
        ys = [-by / 2, -by / 2, by / 2, by / 2, -by / 2]
        ax.plot(xs, ys, [0] * 5, color=(0.85, 0.2, 0.2), lw=1.5, zorder=10)
        lo = np.minimum(lo, [-bx / 2, -by / 2, 0]); hi = np.maximum(hi, [bx / 2, by / 2, 0])
    c = (lo + hi) / 2
    r = (hi - lo).max() / 2
    ax.set_xlim(c[0] - r, c[0] + r); ax.set_ylim(c[1] - r, c[1] + r); ax.set_zlim(0, 2 * r)
    ax.set_box_aspect((1, 1, 1))
    ax.view_init(elev=28, azim=-55)
    ax.set_axis_off()
    if title:
        ax.set_title(title, fontsize=10)


def model_png(mesh, path, bed=(150, 150), title=None, color=(0.25, 0.55, 0.85)):
    fig = plt.figure(figsize=(3.2, 3.2), dpi=110)
    ax = fig.add_subplot(111, projection="3d", computed_zorder=False)
    draw_model(ax, mesh, bed=bed, color=color, title=title)
    fig.tight_layout()
    fig.savefig(path, transparent=False, facecolor="white")
    plt.close(fig)


def corner_section(mesh, x=None, window=3.0):
    """Vertical slice through the model (plane y = const at its middle); returns 2D line segments."""
    lo, hi = mesh.bounds
    y = (lo[1] + hi[1]) / 2 if x is None else x
    sec = mesh.section(plane_origin=[0, y, 0], plane_normal=[0, 1, 0])
    if sec is None:
        return []
    segs = []
    for e in sec.entities:
        pts = sec.vertices[e.points]
        segs.append(pts[:, [0, 2]])
    return segs


def chamfer_compare_png(before, after, path, window=3.0):
    """Side-by-side close-up of the left bottom corner, cut through the middle of the part."""
    fig, axes = plt.subplots(1, 3, figsize=(9.5, 3.4), dpi=120,
                             gridspec_kw={"width_ratios": [1.3, 1, 1]})
    ax0 = fig.add_subplot(131, projection="3d", computed_zorder=False); axes[0].remove()
    draw_model(ax0, after, bed=None, title="Model (cut line in red)")
    lo, hi = after.bounds
    yc = (lo[1] + hi[1]) / 2
    ax0.plot([lo[0], hi[0]], [yc, yc], [0, 0], color="red", lw=1.2)
    for ax, mesh, label in ((axes[1], before, "Before"), (axes[2], after, "After: 0.5 mm chamfer")):
        lo_x = before.bounds[0][0]
        for s in corner_section(mesh):
            ax.plot(s[:, 0], s[:, 1], color="black", lw=1.6)
        ax.fill_between([lo_x - 1, lo_x + window], -0.3, 0, color=(0.8, 0.8, 0.8))
        ax.set_xlim(lo_x - 0.5, lo_x + window); ax.set_ylim(-0.3, window)
        ax.set_aspect("equal"); ax.set_title(label, fontsize=10)
        ax.set_xlabel("mm"); ax.grid(alpha=0.3)
        ax.text(lo_x + window - 0.1, -0.22, "bed", ha="right", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def before_after_png(before, after_list, path, bed=(150, 150), titles=None):
    n = 1 + len(after_list)
    fig = plt.figure(figsize=(3.3 * n, 3.5), dpi=110)
    ax = fig.add_subplot(1, n, 1, projection="3d", computed_zorder=False)
    draw_model(ax, before, bed=bed, color=(0.85, 0.45, 0.25), title=(titles or ["Before"])[0])
    for i, m in enumerate(after_list):
        ax = fig.add_subplot(1, n, i + 2, projection="3d", computed_zorder=False)
        t = titles[i + 1] if titles and len(titles) > i + 1 else f"After {i + 1}"
        draw_model(ax, m, bed=bed, title=t)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)
