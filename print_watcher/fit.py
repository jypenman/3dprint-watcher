"""Fitting a model to the printer: rotate, re-arrange parts, or scale while keeping clearances.

Order of attempts, safest first:
  1. Fits as it is.
  2. Fits after turning it on the bed (about the vertical axis). Nothing about the part changes.
  3. File holds several separate parts: lay them out again, full size, on one or more plates.
     Parts that interlock or sit within 1 mm of each other stay together as one group.
  4. Still too big: shrink everything by the same factor, then widen the clearances back to their
     original size (the skin moves inward by a few hundredths of a mm). Only down to `min_scale`.
  5. Smaller than `min_scale` would be needed: no file, flagged for redesign.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import trimesh
from scipy.spatial import ConvexHull


@dataclass
class Bed:
    x: float = 150.0
    y: float = 150.0
    z: float = 150.0
    margin: float = 5.0      # mm kept clear on each side in x / y
    z_margin: float = 5.0    # mm kept clear at the top

    @property
    def ux(self):
        return self.x - 2 * self.margin

    @property
    def uy(self):
        return self.y - 2 * self.margin

    @property
    def uz(self):
        return self.z - self.z_margin


def _hull_xy(mesh: trimesh.Trimesh) -> np.ndarray:
    pts = np.asarray(mesh.vertices)[:, :2]
    if len(pts) < 3:
        return pts
    try:
        return pts[ConvexHull(pts).vertices]
    except Exception:
        return pts


def footprint_at(hull: np.ndarray, deg: float) -> tuple[float, float]:
    a = math.radians(deg)
    r = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    p = hull @ r.T
    ext = p.max(0) - p.min(0)
    return float(ext[0]), float(ext[1])


def best_rotation(mesh: trimesh.Trimesh, ux: float, uy: float) -> tuple[float | None, float]:
    """Smallest turn (degrees) about z that makes the footprint fit ux x uy, or None.
    Also returns the best possible fit ratio (needed scale) over all angles."""
    hull = _hull_xy(mesh)
    best_angle, best_need = None, math.inf
    fit_angle = None
    for deg in np.concatenate([[0, 90], np.arange(0.5, 180, 0.5)]):
        w, d = footprint_at(hull, deg)
        need = max(w / ux, d / uy)
        if need < best_need:
            best_need, best_angle = need, deg
        if need <= 1.0 and fit_angle is None:
            fit_angle = float(deg)
    return fit_angle, best_need if best_angle is not None else math.inf


def rotate_z(mesh: trimesh.Trimesh, deg: float) -> trimesh.Trimesh:
    m = mesh.copy()
    if deg:
        m.apply_transform(trimesh.transformations.rotation_matrix(math.radians(deg), [0, 0, 1]))
    lo, hi = m.bounds
    m.apply_translation([-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]])
    return m


def fits(mesh: trimesh.Trimesh, bed: Bed) -> bool:
    e = mesh.extents
    return e[0] <= bed.ux and e[1] <= bed.uy and e[2] <= bed.uz


def side_options(mesh: trimesh.Trimesh, bed: Bed) -> list[str]:
    """Report (never apply) whether laying the part on another side would let it fit full size.
    Orientation affects strength and overhangs, so that choice stays with Josh."""
    out = []
    e = mesh.extents
    if e[2] < 0.25 * max(e[0], e[1]):
        return out  # flat parts printed on edge come out weak and wobbly: don't suggest it
    rots = {"on its side (rolled 90 degrees about x)": ([1, 0, 0], 90),
            "on its side (rolled 90 degrees about y)": ([0, 1, 0], 90)}
    for label, (axis, deg) in rots.items():
        m = mesh.copy()
        m.apply_transform(trimesh.transformations.rotation_matrix(math.radians(deg), axis))
        if m.extents[2] > bed.uz:
            continue
        ang, need = best_rotation(m, bed.ux, bed.uy)
        if ang is not None:
            out.append(label)
    return out


def min_spacing(groups: list[trimesh.Trimesh], default: float = 5.0) -> float:
    """The gap the designer left between separate parts on the plate (bounding-box gap), 3 to 10 mm."""
    if len(groups) < 2:
        return default
    best = math.inf
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            a, b = groups[i].bounds, groups[j].bounds
            gap = np.maximum(a[0] - b[1], b[0] - a[1])[:2]
            best = min(best, float(max(gap.max(), 0)))
    if not math.isfinite(best) or best <= 0:
        return default
    return float(min(max(best, 3.0), 10.0))


def pack(groups: list[trimesh.Trimesh], bed: Bed, spacing: float) -> list[list[trimesh.Trimesh]] | None:
    """Shelf packing: biggest parts first, each tried at 0 / 90 degrees (or its best angle),
    rows filled left to right, new plate when full. Returns plates of placed meshes."""
    items = []
    for g in groups:
        ang, need = best_rotation(g, bed.ux, bed.uy)
        if ang is None or g.extents[2] > bed.uz:
            return None
        cands = [0.0, 90.0] if ang in (0.0, 90.0) else [ang]
        if footprint_at(_hull_xy(g), 0)[0] <= bed.ux and footprint_at(_hull_xy(g), 0)[1] <= bed.uy:
            cands = [0.0, 90.0]
        items.append((g, cands))
    items.sort(key=lambda it: -max(it[0].extents[0], it[0].extents[1]))

    plates: list[list[tuple[trimesh.Trimesh, float, float]]] = []
    shelves: list[list[dict]] = []   # per plate: shelves {y, h, x}
    for g, cands in items:
        placed = False
        for pi in range(len(plates) + 1):
            if pi == len(plates):
                plates.append([])
                shelves.append([])
            for deg in cands:
                m = rotate_z(g, deg)
                w, d = m.extents[0], m.extents[1]
                if w > bed.ux or d > bed.uy:
                    continue
                # try existing shelves
                for sh in shelves[pi]:
                    if d <= sh["h"] + 1e-6 and sh["x"] + w <= bed.ux + 1e-6:
                        x0, y0 = sh["x"], sh["y"]
                        sh["x"] += w + spacing
                        plates[pi].append((m, x0, y0))
                        placed = True
                        break
                if placed:
                    break
                ytop = (shelves[pi][-1]["y"] + shelves[pi][-1]["h"] + spacing) if shelves[pi] else 0.0
                if ytop + d <= bed.uy + 1e-6:
                    shelves[pi].append({"y": ytop, "h": d, "x": w + spacing})
                    plates[pi].append((m, 0.0, ytop))
                    placed = True
                    break
            if placed:
                break
            if not plates[-1]:
                plates.pop()
                shelves.pop()
                return None
    out = []
    for plate in plates:
        meshes = []
        for m, x0, y0 in plate:
            lo = m.bounds[0]
            mm = m.copy()
            mm.apply_translation([x0 - lo[0], y0 - lo[1], -lo[2]])
            meshes.append(mm)
        merged = trimesh.util.concatenate(meshes)
        lo, hi = merged.bounds
        merged.apply_translation([-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]])
        out.append(merged)
    return out


def needed_scale(groups: list[trimesh.Trimesh], bed: Bed) -> float:
    """Largest uniform scale (<= 1) at which every group fits on the bed (turning allowed)."""
    s = 1.0
    for g in groups:
        _, need_xy = best_rotation(g, bed.ux, bed.uy)
        need = max(need_xy, g.extents[2] / bed.uz)
        s = min(s, 1.0 / need)
    return s * 0.995


def offset_inward(mesh: trimesh.Trimesh, d: float) -> trimesh.Trimesh:
    """Move every face inward by about d mm (tiny erosion). Each vertex moves so that all faces
    around it shift by d (exact at box corners and on flat or curved walls)."""
    if d <= 0:
        return mesh.copy()
    m = mesh.copy()
    fn = m.face_normals
    fa = m.area_faces[:, None]
    nv = len(m.vertices)
    A = np.zeros((nv, 3, 3))
    b = np.zeros((nv, 3))
    for k in range(3):
        vi = m.faces[:, k]
        w = fa
        np.add.at(A, vi, w[:, :, None] * np.einsum("fi,fj->fij", fn, fn))
        np.add.at(b, vi, w * fn)
    A += np.eye(3)[None] * 1e-9 * (np.trace(A, axis1=1, axis2=2)[:, None, None] + 1e-12)
    try:
        delta = np.linalg.solve(A, b[:, :, None])[:, :, 0]
    except np.linalg.LinAlgError:
        delta = m.vertex_normals.copy()
    norm = np.linalg.norm(delta, axis=1, keepdims=True)
    delta = np.where(norm > 3.0, delta / np.maximum(norm, 1e-12) * 3.0, delta)  # cap at 3x
    m.vertices = m.vertices - d * delta
    return m


def scale_keep_gaps(mesh: trimesh.Trimesh, s: float, gap_widths: np.ndarray,
                    max_offset: float = 0.1) -> tuple[trimesh.Trimesh, float]:
    """Scale by s, then move the skin inward so clearances return to their original width.
    A gap g becomes g*s after scaling; moving both faces in by g(1-s)/2 restores g.
    Uses the 90th-percentile gap, capped at max_offset mm, so walls barely change."""
    m = mesh.copy()
    m.apply_scale(s)
    lo, hi = m.bounds
    m.apply_translation([-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]])
    if gap_widths is None or len(gap_widths) == 0:
        return m, 0.0
    g = float(np.percentile(gap_widths, 90))
    d = min(max_offset, g * (1 - s) / 2)
    m2 = offset_inward(m, d)
    lo = m2.bounds[0]
    m2.apply_translation([0, 0, -lo[2]])
    return m2, d
