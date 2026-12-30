"""Volumes simples (maquette blanche) des bâtiments, par dalles, en glTF binaire (.glb).

Chaque emprise OSM est extrudée à sa hauteur estimée, posée sur le relief lissé, dans le
repère jeu. Ces volumes servent de gabarit dans Blender : on y plaque ensuite les façades
reconstruites d'après les photos de rue, puis on exporte vers ETS2 avec SCS Blender Tools.

Repère glTF : X = est, Y = haut, Z = sud (identique au jeu).

Usage :
    python scripts/07_massing_models.py --buildings data/processed/buildings_game.json \
        --out data/processed/massing [--tile 250] [--only-tile 4_-3]
"""
import argparse
import gzip
import json
import pathlib
from collections import defaultdict

import numpy as np
import trimesh
from shapely.geometry import Polygon

# Couleur par type (aide visuelle dans Blender).
COLORS = {"casbah": [240, 236, 222], "centre_colonial": [232, 220, 196], "immeuble": [210, 210, 205],
          "grand_ensemble": [190, 196, 204], "villa": [236, 214, 190], "maison": [226, 210, 190],
          "industriel": [170, 176, 182], "equipement": [214, 196, 222], "petit_bati": [200, 200, 190]}


def extrude(b):
    poly = Polygon(b["footprint_xz"])
    if not poly.is_valid:
        poly = poly.buffer(0)
    if poly.is_empty or poly.geom_type != "Polygon" or poly.area < 4:
        return None
    # trimesh extrude le long de +Z dans le plan XY : on travaille en (x, -z) puis on pivote.
    flipped = Polygon([(x, -z) for x, z in poly.exterior.coords])
    m = trimesh.creation.extrude_polygon(flipped, height=b["height_m"])
    # (x, y_plan, h) -> (x, h, -y_plan) : Y devient la hauteur, Z le sud
    v = m.vertices.copy()
    m.vertices = np.column_stack([v[:, 0], v[:, 2] + b["ground_y"], -v[:, 1]])
    m.invert() if m.volume < 0 else None
    m.visual.face_colors = COLORS.get(b["type"], [200, 200, 200]) + [255]
    m.metadata["name"] = b["id"]
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--buildings", default="data/processed/buildings_game.json")
    ap.add_argument("--out", default="data/processed/massing")
    ap.add_argument("--tile", type=float, default=250.0)
    ap.add_argument("--only-tile", default=None, help="ex. 0_0 (dalle contenant l'origine)")
    args = ap.parse_args()
    opener = gzip.open if args.buildings.endswith(".gz") else open
    with opener(args.buildings, "rt", encoding="utf-8") as f:
        data = json.load(f)
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    tiles = defaultdict(list)
    for b in data["buildings"]:
        x, z = np.mean(b["footprint_xz"], axis=0)
        tiles[f"{int(np.floor(x / args.tile))}_{int(np.floor(z / args.tile))}"].append(b)
    keys = [args.only_tile] if args.only_tile else sorted(tiles)
    n = 0
    for k in keys:
        scene = trimesh.Scene()
        for b in tiles.get(k, []):
            m = extrude(b)
            if m is not None:
                scene.add_geometry(m, node_name=b["id"], geom_name=b["id"])
                n += 1
        if scene.geometry:
            scene.export(out / f"tile_{k}.glb")
    print(f"{n} volumes dans {len(keys)} dalle(s) de {args.tile:.0f} m -> {out}")


if __name__ == "__main__":
    main()
