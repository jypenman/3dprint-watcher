"""Find clearances: thin air gaps (up to ~1 mm) between surfaces that face each other.

Picture shining a tiny torch straight out from many points on the model's skin. If the beam hits
another face of the model within 1 mm, and that face looks back at it, the two faces form a
clearance (a hinge gap, a slot, the space around a print-in-place pin).
"""
from __future__ import annotations

import numpy as np
import trimesh


def measure_gaps(mesh: trimesh.Trimesh, max_gap: float = 1.0, samples: int = 6000,
                 seed: int = 1) -> dict:
    """Return {'count', 'area_mm2', 'min', 'p10', 'median', 'p90', 'widths'} for clearances <= max_gap."""
    if len(mesh.faces) == 0:
        return {"count": 0, "area_mm2": 0.0, "widths": np.array([])}
    rng = np.random.default_rng(seed)
    pts, fidx = trimesh.sample.sample_surface(mesh, samples, seed=rng)
    normals = mesh.face_normals[fidx]
    origins = pts + normals * 1e-3
    try:
        loc, ray_i, tri_i = mesh.ray.intersects_location(origins, normals, multiple_hits=False)
    except Exception:
        return {"count": 0, "area_mm2": 0.0, "widths": np.array([])}
    if len(ray_i) == 0:
        return {"count": 0, "area_mm2": 0.0, "widths": np.array([])}
    dist = np.linalg.norm(loc - origins[ray_i], axis=1)
    facing = np.einsum("ij,ij->i", normals[ray_i], mesh.face_normals[tri_i]) < -0.7
    ok = facing & (dist <= max_gap) & (dist > 0.02)
    widths = dist[ok]
    area_per_sample = mesh.area / samples
    out = {"count": int(ok.sum()), "area_mm2": float(ok.sum() * area_per_sample), "widths": widths}
    if len(widths):
        out.update(min=float(widths.min()), p10=float(np.percentile(widths, 10)),
                   median=float(np.median(widths)), p90=float(np.percentile(widths, 90)))
    return out


def has_real_gaps(g: dict, min_area: float = 10.0) -> bool:
    """Ignore stray hits; a real clearance covers some surface area."""
    return g.get("area_mm2", 0.0) >= min_area


def small_round_holes(mesh: trimesh.Trimesh, max_diam: float = 12.0) -> list[float]:
    """Diameters of small, roughly round holes seen in horizontal slices (likely screw / pin / magnet holes).
    These will shrink if the model is scaled, so hardware may stop fitting."""
    from shapely.geometry import Polygon
    found = []
    lo, hi = mesh.bounds
    for z in np.linspace(lo[2], hi[2], 7)[1:-1]:
        try:
            sec = mesh.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
            if sec is None:
                continue
            planar, _ = sec.to_2D()
            polys = list(planar.polygons_full)
            for poly in polys:
                for ring in poly.interiors:
                    hp = Polygon(ring)
                    # a hole with another part inside it is a clearance (pin in a hole), not a hardware hole
                    if any(o is not poly and hp.contains(o.representative_point()) for o in polys):
                        continue
                    d = 2 * np.sqrt(hp.area / np.pi)
                    roundness = 4 * np.pi * hp.area / max(hp.length ** 2, 1e-9)
                    if d <= max_diam and roundness > 0.85:
                        found.append(round(float(d), 1))
        except Exception:
            continue
    return sorted(set(found))
