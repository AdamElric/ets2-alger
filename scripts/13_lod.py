"""Versions simplifiées (LOD) des bâtiments pour l'affichage lointain.

  lod1 : volume extrudé dont les murs portent la texture « façade » du style (fenêtres, volets,
         balcons peints dans l'image, scripts/11_textures.py), répétée par travée et par étage ;
         toit-terrasse ou tuiles. ~10 à 20 triangles par bâtiment.
  lod2 : volume brut, emprise simplifiée à 2 m, une couleur par type. ~10 triangles.

Usage :
    python scripts/13_lod.py --buildings data/processed/buildings_game.json.gz \
        --out data/processed/lod [--tiles=-1_0,0_0] [--around X Z R]
Sorties : <out>/lod1/tile_*.glb, <out>/lod2/tile_*.glb
"""
import argparse
import gzip
import importlib.util
import json
import math
import pathlib
from collections import defaultdict

import numpy as np

spec = importlib.util.spec_from_file_location("fac", pathlib.Path(__file__).with_name("09_facades.py"))
fac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fac)

BAY = {"centre_colonial": 3.0, "casbah": 3.2, "immeuble": 3.2, "grand_ensemble": 3.0, "maison": 3.5,
       "villa": 3.5, "industriel": 8.0, "equipement": 3.6, "petit_bati": 3.0}
LOD2_COLOR = {"centre_colonial": "mur_blanc", "casbah": "mur_chaux", "immeuble": "mur_creme",
              "grand_ensemble": "mur_beige", "maison": "mur_creme", "villa": "mur_blanc",
              "industriel": "bardage", "equipement": "mur_creme", "petit_bati": "mur_beige"}
for st in BAY:  # matériaux de façade (couleur de repli = blanc cassé)
    fac.MATERIALS[f"facade_{st}"] = ([236, 232, 222], 0.9)


def lod1(B, b, poly):
    st = b["type"] if b["type"] in BAY else "immeuble"
    g, H, N = b["ground_y"], max(b["height_m"], 2.6), max(1, b["floors"])
    fh = H / N
    mat = f"facade_{st}"
    coords = list(poly.exterior.coords)
    for a, c in zip(coords[:-1], coords[1:]):
        F = fac.Facade(a, c, g)
        if F.L < 0.3:
            continue
        nb = max(1, round(F.L / BAY[st]))
        # sous-sol (3 m) en enduit uni, puis la façade texturée sur toute la hauteur
        F.quad(B, LOD2_COLOR[st], 0, F.L, -3, 0, 0)
        p = [F.p(0, 0), F.p(F.L, 0), F.p(F.L, H), F.p(0, H)]
        B.tri_mesh(mat, p, [[0, 1, 2], [0, 2, 3]], uv=[[0, 0], [nb, 0], [nb, N], [0, N]])
    if b["type"] == "villa" and poly.area < 600:
        fac.roof_flat(B, poly, g, H, parapet=0)
        fac.roof_hip(B, poly, g, H)
    else:
        fac.roof_flat(B, poly, g, H, parapet=0)
    _ = fh


def lod2(B, b, poly):
    st = b["type"] if b["type"] in BAY else "immeuble"
    p = poly.simplify(2.0)
    if p.is_empty or p.geom_type != "Polygon" or p.area < 4:
        p = poly.minimum_rotated_rectangle
    from shapely.geometry.polygon import orient
    p = orient(p, 1.0)
    g, H = b["ground_y"], max(b["height_m"], 2.6)
    coords = list(p.exterior.coords)
    for a, c in zip(coords[:-1], coords[1:]):
        F = fac.Facade(a, c, g)
        if F.L >= 0.3:
            F.quad(B, LOD2_COLOR[st], 0, F.L, -3, H, 0)
    fac.roof_flat(B, p, g, H, parapet=0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--buildings", default="data/processed/buildings_game.json.gz")
    ap.add_argument("--out", default="data/processed/lod")
    ap.add_argument("--tile", type=float, default=250.0)
    ap.add_argument("--tiles", default=None)
    ap.add_argument("--around", nargs=3, type=float, default=None, metavar=("X", "Z", "R"))
    ap.add_argument("--exclude", default="config/landmarks.json")
    a = ap.parse_args()
    opener = gzip.open if a.buildings.endswith(".gz") else open
    with opener(a.buildings, "rt", encoding="utf-8") as f:
        data = json.load(f)
    skip = set()
    if a.exclude and pathlib.Path(a.exclude).exists():
        skip = {i for l in json.load(open(a.exclude, encoding="utf-8"))["landmarks"]
                for i in l.get("replace_building_ids", [])}
    tiles = defaultdict(list)
    for b in data["buildings"]:
        if b["id"] in skip:
            continue
        x, z = np.mean(b["footprint_xz"], axis=0)
        if a.around:
            if math.dist((x, z), a.around[:2]) <= a.around[2]:
                tiles["ilot"].append(b)
            continue
        tiles[f"{int(np.floor(x / a.tile))}_{int(np.floor(z / a.tile))}"].append(b)
    keys = ["ilot"] if a.around else (a.tiles.split(",") if a.tiles else sorted(tiles))
    out = pathlib.Path(a.out)
    tri = {"lod1": 0, "lod2": 0}
    for lvl, fn in (("lod1", lod1), ("lod2", lod2)):
        (out / lvl).mkdir(parents=True, exist_ok=True)
        for k in keys:
            B = fac.Builder()
            for b in tiles.get(k, []):
                p = fac.footprint_plan(b)
                if p is not None:
                    fn(B, b, p)
            if B.v:
                B.scene().export(out / lvl / f"tile_{k}.glb")
                tri[lvl] += B.triangles()
    n = sum(len(tiles.get(k, [])) for k in keys)
    print(f"{n} bâtiments ; lod1 {tri['lod1']:,} triangles ; lod2 {tri['lod2']:,} triangles -> {out}")


if __name__ == "__main__":
    main()
