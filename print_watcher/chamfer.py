"""0.5 mm x 45 degree chamfer on every edge that touches the bed (outer edges and big holes).

How it works (picture a cake whose bottom 0.5 mm gets trimmed back at an angle):
  1. Take the model's outline at the bed (z = 0) and at the top of the chamfer (z = 0.5).
  2. For thin layers 0.1 mm apart, shrink that outline inward by (0.5 - height).
  3. The ring between the outline and the shrunken outline is cut away, layer by layer.
A 0.1 mm stair-step is finer than the printer's 0.2 mm layers, so it prints as a smooth 45 degrees.
Features narrower than `min_feature` mm (thin walls, small pegs) and holes smaller than
`min_hole` mm keep their sharp bottom edge, because a chamfer would eat too much of them.
EXCEPT when they are mated (Josh's rule, Dec 25): a small pin, thin wall or small hole that sits
within `mate_gap` mm of another part at the bed (a pin in its hole, a tab in its slot) always gets
a chamfer, so the two can't fuse at the first layer. On a very thin mated feature the chamfer is
made smaller so at least a 0.4 mm line is left on the bed.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import manifold3d as mf
import shapely
from shapely.geometry import Polygon, MultiPolygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union


@dataclass
class ChamferResult:
    applied: bool
    notes: list[str] = field(default_factory=list)
    removed_mm3: float = 0.0
    skipped_thin_areas: int = 0
    skipped_small_holes: int = 0
    mated_small: int = 0


def cs_to_shapely(cs: mf.CrossSection):
    polys = []
    for comp in cs.decompose():
        contours = [np.asarray(c) for c in comp.to_polygons() if len(c) >= 3]
        if not contours:
            continue
        areas = [abs(Polygon(c).area) for c in contours]
        k = int(np.argmax(areas))
        outer = contours[k]
        holes = [c for i, c in enumerate(contours) if i != k]
        p = Polygon(outer, holes).buffer(0)
        if not p.is_empty:
            polys.append(p)
    return unary_union(polys) if polys else Polygon()


def shapely_to_cs(geom) -> mf.CrossSection:
    if geom.is_empty:
        return mf.CrossSection()
    geoms = geom.geoms if isinstance(geom, MultiPolygon) else [geom]
    contours = []
    for g in geoms:
        if not isinstance(g, Polygon) or g.is_empty:
            continue
        g = orient(g, 1.0)  # outer counter-clockwise, holes clockwise
        contours.append(np.asarray(g.exterior.coords)[:-1])
        contours.extend(np.asarray(r.coords)[:-1] for r in g.interiors)
    return mf.CrossSection(contours) if contours else mf.CrossSection()


def _polys(geom):
    if geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    return [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]


def _inscribed_r(poly) -> float:
    try:
        line = shapely.maximum_inscribed_circle(poly, 0.02)
        return float(line.length)
    except Exception:
        lo, hi = 0.0, 50.0
        for _ in range(20):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if not poly.buffer(-mid).is_empty else (lo, mid)
        return lo


def chamfer_bottom(m: mf.Manifold, size: float = 0.5, step: float = 0.1,
                   min_feature: float = 3.0, min_hole: float = 2.0,
                   mate_gap: float = 1.0) -> tuple[mf.Manifold, ChamferResult]:
    """Return (chamfered solid, result). The solid's lowest point must already be at z = 0."""
    res = ChamferResult(applied=False)
    z0 = m.bounding_box()[2]
    bed = cs_to_shapely(m.slice(z0 + 0.01))
    if bed.area < 4.0:
        res.notes.append("no flat bottom touching the bed, so no chamfer")
        return m, res
    top = cs_to_shapely(m.slice(z0 + size))
    outline = unary_union([bed, top]).buffer(0)
    # only the islands that actually sit on the bed
    islands = [p for p in _polys(outline) if p.intersects(bed)]

    n_steps = max(1, int(round(size / step)))
    h = size / n_steps
    rings = [[] for _ in range(n_steps)]
    r = min_feature / 2.0
    for k, isl in enumerate(islands):
        others = unary_union([o for j, o in enumerate(islands) if j != k]) if len(islands) > 1 else Polygon()
        near = lambda g: (not others.is_empty) and g.distance(others) <= mate_gap
        # holes too small to chamfer get filled (left sharp), unless another part sits in them
        keep_holes, small = [], 0
        for ring in isl.interiors:
            hp = Polygon(ring)
            if 2 * math.sqrt(hp.area / math.pi) < min_hole:
                if not others.is_empty and hp.intersects(others):
                    keep_holes.append(ring)
                    res.mated_small += 1
                else:
                    small += 1
            else:
                keep_holes.append(ring)
        res.skipped_small_holes += small
        filled = Polygon(isl.exterior, keep_holes)
        # areas narrower than min_feature (thin walls, small pegs)
        opened = filled.buffer(-r, join_style="mitre").buffer(r, join_style="mitre")
        thin_pieces = [g for g in _polys(filled.difference(opened)) if g.area > 0.05]
        mated_thin = [t for t in thin_pieces if near(t)]
        loose_thin = unary_union([t for t in thin_pieces if not near(t)])
        res.skipped_thin_areas += len(thin_pieces) - len(mated_thin)
        res.mated_small += len(mated_thin)
        caps = [max(0.0, _inscribed_r(t) - 0.2) for t in mated_thin]   # keep a 0.4 mm line on the bed
        mated_union = unary_union(mated_thin) if mated_thin else Polygon()
        for i in range(n_steps):
            inset = size - (i + 0.5) * h
            core = filled.buffer(-inset, join_style="mitre", mitre_limit=4.0)
            band = isl.difference(core)
            if not loose_thin.is_empty:
                band = band.difference(loose_thin.buffer(inset + 0.05, join_style="mitre"))
            if not mated_union.is_empty:
                band = band.difference(mated_union.buffer(0.02))
                for t, cap in zip(mated_thin, caps):
                    ins = min(inset, cap)
                    if ins > 0.01:
                        band = band.union(t.intersection(isl.difference(
                            filled.buffer(-ins, join_style="mitre", mitre_limit=4.0))))
            band = band.buffer(0)
            if not band.is_empty and band.area > 1e-4:
                rings[i].append(band)

    cutters = []
    for i, bands in enumerate(rings):
        if not bands:
            continue
        geom = unary_union(bands)
        cs = shapely_to_cs(geom)
        if cs.is_empty():
            continue
        zlo = z0 + i * h - (0.05 if i == 0 else 0.0)
        height = h + (0.05 if i == 0 else 0.0) + 1e-4
        cutters.append(mf.Manifold.extrude(cs, height).translate((0, 0, zlo)))
    if not cutters:
        res.notes.append("every bed edge is on a thin feature or small hole, so no chamfer")
        return m, res
    cutter = mf.Manifold.batch_boolean(cutters, mf.OpType.Add)
    out = m - cutter
    res.removed_mm3 = m.volume() - out.volume()
    res.applied = res.removed_mm3 > 0
    if res.skipped_thin_areas:
        res.notes.append(f"left {res.skipped_thin_areas} unmated thin area(s) under {min_feature:g} mm wide unchamfered")
    if res.mated_small:
        res.notes.append(f"chamfered {res.mated_small} small mated feature(s) (pin, hole or tab next to its partner)")
    if res.skipped_small_holes:
        res.notes.append(f"left {res.skipped_small_holes} unmated hole(s) under {min_hole:g} mm unchamfered")
    return out, res
