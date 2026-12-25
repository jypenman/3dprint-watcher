"""Process one model file: fit it to the printer, chamfer the bottom, write a print-ready copy."""
from __future__ import annotations

import hashlib
import os
import time
import traceback

import numpy as np
import trimesh

from . import geometry as G
from .chamfer import chamfer_bottom
from .config import Config
from .fit import (Bed, best_rotation, fits, needed_scale, pack, rotate_z, scale_keep_gaps,
                  side_options, min_spacing)
from .gaps import measure_gaps, has_real_gaps, small_round_holes
from .versions import group_key

FITTING = {"fits", "rotated", "repacked"}


def bed_of(cfg: Config) -> Bed:
    return Bed(cfg.bed_x, cfg.bed_y, cfg.bed_z, cfg.margin, cfg.z_margin)


def file_id(path: str) -> str:
    return hashlib.sha1(os.path.abspath(path).encode()).hexdigest()[:10]


def output_dir(path: str, cfg: Config) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(path)), cfg.output_subfolder)


def _gapinfo(g: dict) -> dict:
    return {k: round(float(g[k]), 3) for k in ("min", "p10", "median", "p90") if k in g} | {
        "area_mm2": round(float(g.get("area_mm2", 0.0)), 1)}


def assess(path: str, cfg: Config) -> dict:
    """Cheap check: does this file fit the printer without scaling? (used for version matching)"""
    bed = bed_of(cfg)
    mesh = G.drop_to_bed(G.load_mesh(path))
    if fits(mesh, bed):
        return {"fits_printer": True, "how": "fits"}
    ang, _ = best_rotation(mesh, bed.ux, bed.uy)
    if ang is not None and mesh.extents[2] <= bed.uz:
        return {"fits_printer": True, "how": "rotated"}
    groups = G.clusters(G.bodies(mesh))
    if len(groups) > 1 and pack(groups, bed, min_spacing(groups)) is not None:
        return {"fits_printer": True, "how": "repacked"}
    return {"fits_printer": False, "how": "too big"}


def _chamfer_one(mesh: trimesh.Trimesh, cfg: Config, z_bed: float):
    m = G.to_manifold(mesh)
    if m is None:
        return None, None
    out, res = chamfer_bottom(m.translate((0, 0, -z_bed)), cfg.chamfer_size, 0.1,
                              cfg.chamfer_min_feature, cfg.chamfer_min_hole, cfg.chamfer_mate_gap)
    return G.from_manifold(out.translate((0, 0, z_bed))), res


def _chamfer_mesh(mesh: trimesh.Trimesh, cfg: Config) -> tuple[trimesh.Trimesh, dict]:
    fixed, notes = G.repair(mesh)
    z_bed = float(fixed.bounds[0][2])
    out, res = _chamfer_one(fixed, cfg, z_bed)
    if out is not None:
        return out, {"applied": res.applied, "notes": notes + res.notes, "removed_mm3": round(res.removed_mm3, 1)}
    # Not one clean solid (often a multi-colour model whose pieces share faces): do each piece alone.
    pieces, applied, open_pieces, sub_notes = [], False, 0, set()
    for b in G.bodies(fixed):
        if b.bounds[0][2] > z_bed + 0.05:      # doesn't touch the bed
            pieces.append(b)
            continue
        bo, br = _chamfer_one(G.repair(b)[0], cfg, z_bed)
        if bo is None:
            pieces.append(b)
            open_pieces += 1
        else:
            pieces.append(bo)
            applied |= br.applied
            sub_notes.update(br.notes)
    if open_pieces:
        sub_notes.add(f"{open_pieces} piece(s) aren't closed solids, so they have no chamfer")
    if not applied and not pieces:
        return mesh, {"applied": False, "notes": notes + ["mesh isn't a closed solid, so no chamfer (copy written without it)"]}
    return trimesh.util.concatenate(pieces), {"applied": applied, "notes": notes + sorted(sub_notes)}


def process_file(path: str, cfg: Config, sibling_that_fits=None, render=True, sha: str | None = None) -> dict:
    """sibling_that_fits(path) -> other file of the same model that fits the printer, or None.
    sha is the file's content fingerprint (worked out here if not given)."""
    from .state import file_sha
    bed = bed_of(cfg)
    sha = sha or file_sha(path)
    rec = {"path": os.path.abspath(path), "name": os.path.basename(path), "sha": sha, "id": sha[:12],
           "group": group_key(path), "processed_at": time.strftime("%Y-%m-%d %H:%M"),
           "outputs": [], "notes": [], "needs_review": False}
    try:
        st = os.stat(path)
        rec["mtime"], rec["size"] = st.st_mtime, st.st_size
        src = G.drop_to_bed(G.load_mesh(path))
        rec["size_mm"] = [round(float(v), 1) for v in src.extents]
        groups = G.clusters(G.bodies(src))
        rec["parts"] = len(groups)
        stem = os.path.splitext(os.path.basename(path))[0]
        outs: list[tuple[str, trimesh.Trimesh]] = []

        if fits(src, bed):
            rec["status"] = "fits"
            outs = [(f"{stem}_ready.stl", src)]
        else:
            ang, _ = best_rotation(src, bed.ux, bed.uy)
            plates = None
            if ang is not None and src.extents[2] <= bed.uz:
                rec["status"] = "rotated"
                rec["notes"].append(f"turned {ang:g} degrees on the bed to fit")
                outs = [(f"{stem}_ready.stl", rotate_z(src, ang))]
            elif len(groups) > 1 and (plates := pack(groups, bed, min_spacing(groups))) is not None:
                rec["status"] = "repacked"
                rec["notes"].append(f"{len(groups)} separate parts laid out again at full size on "
                                    f"{len(plates)} plate(s), {min_spacing(groups):g} mm apart")
                outs = [(f"{stem}_ready.stl" if len(plates) == 1 else f"{stem}_ready_plate{i + 1}.stl", p)
                        for i, p in enumerate(plates)]
            else:
                rec["side_options"] = side_options(src, bed)
                other = sibling_that_fits(path) if sibling_that_fits else None
                if other:
                    rec["status"] = "skipped-version"
                    rec["fits_sibling"] = other
                    rec["notes"].append(f"too big, but another version fits: {os.path.basename(other)}")
                else:
                    s = needed_scale(groups, bed)
                    rec["scale"] = round(s, 3)
                    rec["needs_review"] = True
                    g = measure_gaps(src, cfg.gap_max)
                    rec["gaps_before"] = _gapinfo(g) if has_real_gaps(g) else None
                    rec["holes_mm"] = small_round_holes(src)
                    if rec["side_options"]:
                        rec["notes"].append("would fit full size lying " + " or ".join(rec["side_options"])
                                            + " (not done: orientation is your call)")
                    if s < cfg.min_scale:
                        rec["status"] = "redesign"
                        rec["notes"].append(f"would need shrinking to {s * 100:.0f}%, below the "
                                            f"{cfg.min_scale * 100:.0f}% limit, so no copy was made")
                    else:
                        rec["status"] = "scaled"
                        widths = g["widths"] if has_real_gaps(g) else None
                        scaled = []
                        offs = 0.0
                        for grp in groups:
                            sm, offs = scale_keep_gaps(grp, s, widths, cfg.gap_max_offset)
                            scaled.append(sm)
                        rec["gap_offset_mm"] = round(offs, 3)
                        if len(scaled) == 1:
                            ang2, _ = best_rotation(scaled[0], bed.ux, bed.uy)
                            placed = [rotate_z(scaled[0], ang2 or 0.0)]
                        else:
                            placed = pack(scaled, bed, min_spacing(groups)) or [
                                rotate_z(trimesh.util.concatenate(scaled), 0)]
                        pct = int(round(s * 100))
                        outs = [(f"{stem}_ready_scaled{pct}.stl" if len(placed) == 1
                                 else f"{stem}_ready_plate{i + 1}_scaled{pct}.stl", p)
                                for i, p in enumerate(placed)]
                        g2 = measure_gaps(trimesh.util.concatenate(placed), cfg.gap_max)
                        rec["gaps_after"] = _gapinfo(g2) if has_real_gaps(g2) else None
                        rec["notes"].append(f"shrunk to {pct}% to fit")
                        if rec["gaps_before"]:
                            rec["notes"].append(
                                f"clearances kept: smallest {rec['gaps_before'].get('p10', 0):.2f} mm before, "
                                f"{(rec['gaps_after'] or {}).get('p10', 0):.2f} mm after "
                                f"(plain shrinking would give {rec['gaps_before'].get('p10', 0) * s:.2f} mm)")
                        if rec["holes_mm"]:
                            rec["notes"].append("has round holes ("
                                                + ", ".join(f"{d:g}" for d in rec["holes_mm"][:6])
                                                + " mm) that shrink too, so screws, pins or magnets may not fit")

        # chamfer + write
        odir = output_dir(path, cfg)
        chamfer_info = []
        final_meshes = []
        if outs:
            os.makedirs(odir, exist_ok=True)
        for name, mesh in outs:
            cm, info = _chamfer_mesh(mesh, cfg)
            dest = os.path.join(odir, name)
            tmp = dest + ".part"
            cm.export(tmp, file_type="stl")
            os.replace(tmp, dest)
            rec["outputs"].append(dest)
            chamfer_info.append(info)
            final_meshes.append(cm)
        if chamfer_info:
            rec["chamfer"] = {"applied": any(c["applied"] for c in chamfer_info),
                              "notes": sorted({n for c in chamfer_info for n in c["notes"]})}
            rec["out_size_mm"] = [[round(float(v), 1) for v in m.extents] for m in final_meshes]

        if render:
            from .render import model_png
            img = os.path.join(cfg.review_dir, "img")
            os.makedirs(img, exist_ok=True)
            b = os.path.join(img, f"{rec['id']}_before.png")
            model_png(src, b, bed=(cfg.bed_x, cfg.bed_y), color=(0.85, 0.45, 0.25))
            rec["thumb_before"] = b
            rec["thumb_after"] = []
            for i, m in enumerate(final_meshes[:4]):
                a = os.path.join(img, f"{rec['id']}_after{i + 1}.png")
                model_png(m, a, bed=(cfg.bed_x, cfg.bed_y))
                rec["thumb_after"].append(a)
    except Exception as e:  # never let one bad file stop the watcher
        rec["status"] = "error"
        rec["needs_review"] = True
        rec["notes"].append(f"couldn't process: {e}")
        rec["traceback"] = traceback.format_exc()[-2000:]
    return rec
