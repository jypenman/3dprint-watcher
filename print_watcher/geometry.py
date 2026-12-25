"""Loading, repairing and converting meshes (trimesh <-> manifold3d)."""
from __future__ import annotations

import numpy as np
import trimesh
import manifold3d as mf


def load_mesh(path: str) -> trimesh.Trimesh:
    """Load an STL / 3MF / OBJ / PLY file as one Trimesh (all objects merged, transforms applied)."""
    loaded = trimesh.load(path, force="scene", process=True)
    if isinstance(loaded, trimesh.Scene):
        geoms = loaded.dump(concatenate=False) if hasattr(loaded, "dump") else list(loaded.geometry.values())
        geoms = [g for g in geoms if isinstance(g, trimesh.Trimesh) and len(g.faces)]
        if not geoms:
            raise ValueError("file has no triangle meshes")
        mesh = trimesh.util.concatenate(geoms)
    else:
        mesh = loaded
    mesh.merge_vertices()
    return mesh


def repair(mesh: trimesh.Trimesh) -> tuple[trimesh.Trimesh, list[str]]:
    """Light repair so booleans work. Returns (mesh, notes)."""
    notes = []
    mesh = mesh.copy()
    mesh.update_faces(mesh.nondegenerate_faces())
    mesh.update_faces(mesh.unique_faces())
    mesh.remove_unreferenced_vertices()
    if not mesh.is_watertight:
        trimesh.repair.fill_holes(mesh)
        if mesh.is_watertight:
            notes.append("filled small holes in the mesh")
    trimesh.repair.fix_normals(mesh)
    return mesh, notes


def to_manifold(mesh: trimesh.Trimesh) -> mf.Manifold | None:
    """Convert to a manifold3d solid, or None if the mesh isn't a closed solid."""
    try:
        m = mf.Manifold(mf.Mesh(vert_properties=np.asarray(mesh.vertices, dtype=np.float32),
                                tri_verts=np.asarray(mesh.faces, dtype=np.uint32)))
    except Exception:
        return None
    if m.status() != mf.Error.NoError or m.is_empty():
        return None
    return m


def from_manifold(m: mf.Manifold) -> trimesh.Trimesh:
    out = m.to_mesh()
    return trimesh.Trimesh(vertices=np.asarray(out.vert_properties)[:, :3],
                           faces=np.asarray(out.tri_verts), process=True)


def drop_to_bed(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Move the mesh so its lowest point is at z=0 and it is centred on x/y = 0."""
    mesh = mesh.copy()
    lo, hi = mesh.bounds
    mesh.apply_translation([-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]])
    return mesh


def bodies(mesh: trimesh.Trimesh) -> list[trimesh.Trimesh]:
    """Separate shells (parts) in the file, largest first."""
    parts = mesh.split(only_watertight=False)
    if len(parts) == 0:
        parts = [mesh]
    return sorted(parts, key=lambda p: -abs(p.volume) if p.is_volume else -p.area)


def clusters(parts: list[trimesh.Trimesh], touch_mm: float = 1.0) -> list[trimesh.Trimesh]:
    """Group parts whose bounding boxes overlap or nearly touch (interlocked or print-in-place
    pieces) so they are always moved and scaled together. Returns one mesh per group."""
    n = len(parts)
    boxes = [p.bounds for p in parts]
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(n):
        for j in range(i + 1, n):
            a, b = boxes[i], boxes[j]
            if np.all(a[0] - touch_mm <= b[1]) and np.all(b[0] - touch_mm <= a[1]):
                parent[find(i)] = find(j)
    groups: dict[int, list[trimesh.Trimesh]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(parts[i])
    out = [trimesh.util.concatenate(g) if len(g) > 1 else g[0] for g in groups.values()]
    return sorted(out, key=lambda m: -np.prod(m.extents[:2]))
