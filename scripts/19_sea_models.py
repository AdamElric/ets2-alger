"""Surface de la mer : une dalle de 1 km par case (contour exact du trait de côte OSM),
plate au niveau de la mer, à placer en objets « model » avec le shader d'eau du jeu
(eut2.water, textures de vagues du jeu de base), voir tools/scs_export/export_nature_pix.py.

Entrée : data/processed/nature/cote.json (script 17)
Sortie : data/processed/nature/mer/<nom>.glb (origine = centre de la dalle au niveau de la mer)

    python scripts/19_sea_models.py
"""
import argparse
import json
import pathlib

import numpy as np
import trimesh
from shapely.geometry import Polygon


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cote", default="data/processed/nature/cote.json")
    ap.add_argument("--out", default="data/processed/nature/mer")
    ap.add_argument("--uv-m", type=float, default=32.0, help="mètres par répétition de texture")
    args = ap.parse_args()
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cote = json.load(open(args.cote, encoding="utf-8"))
    n_tri = 0
    for d in cote["dalles_mer"]:
        verts, faces = [], []
        for p in d["polygones"]:
            poly = Polygon(p["ext"], p["trous"]).buffer(0)
            for g in getattr(poly, "geoms", [poly]):
                if g.is_empty or g.area < 1:
                    continue
                v2, f = trimesh.creation.triangulate_polygon(g, engine="earcut")
                base = sum(len(v) for v in verts)
                # x est, z sud dans le plan ; glTF : Y vers le haut. Ordre des sommets pour une
                # normale vers le haut.
                verts.append(np.c_[v2[:, 0], np.zeros(len(v2)), v2[:, 1]])
                faces.append(f + base)
        if not verts:
            continue
        v = np.vstack(verts)
        f = np.vstack(faces)
        m = trimesh.Trimesh(v, f, process=False)
        if m.face_normals[:, 1].mean() < 0:
            m.invert()
        uv = np.c_[(v[:, 0] + d["centre"][0]) / args.uv_m, (v[:, 2] + d["centre"][2]) / args.uv_m]
        mat = trimesh.visual.material.PBRMaterial(name="mer", baseColorFactor=[48, 77, 102, 255],
                                                  metallicFactor=0.0, roughnessFactor=0.1)
        m.visual = trimesh.visual.TextureVisuals(uv=uv, material=mat)
        sc = trimesh.Scene()
        sc.add_geometry(m, node_name="mer", geom_name="mer")
        sc.export(out / f"{d['nom']}.glb")
        n_tri += len(f)
    print(f"{len(cote['dalles_mer'])} dalles de mer, {n_tri} triangles -> {out}")


if __name__ == "__main__":
    main()
