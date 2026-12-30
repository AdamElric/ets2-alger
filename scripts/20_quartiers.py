"""Rattache chaque bâtiment à sa commune (Overture divisions, OSM) et au profil de façades de config/quartiers.json.

Ajoute les champs "commune" et "profil" à buildings_game.json ; 09_facades.py s'en sert pour
ajuster palette et détails quartier par quartier. Écrit aussi config/communes_alger.geojson.
"""
import argparse
import ast
import gzip
import json
import pathlib

import geopandas as gpd
import numpy as np
import shapely
from shapely.geometry import Point

ap = argparse.ArgumentParser()
ap.add_argument("--divisions", default="data/raw/overture_divisions.gpkg")
ap.add_argument("--buildings", default="data/processed/buildings_game.json.gz")
ap.add_argument("--config", default="config/quartiers.json")
ap.add_argument("--wilaya", default="config/wilaya_alger.geojson")
ap.add_argument("--communes-out", default="config/communes_alger.geojson")
args = ap.parse_args()

cfg = json.load(open(args.config, encoding="utf-8"))
g = gpd.read_file(args.divisions)
c = g[g.subtype == "locality"].copy()
w = gpd.read_file(args.wilaya).to_crs(4326).geometry.iloc[0]
utm = "EPSG:32631"
cu = c.to_crs(utm)
wu = gpd.GeoSeries([w], crs=4326).to_crs(utm).iloc[0]
c = c[(cu.geometry.intersection(wu).area / cu.geometry.area).values > 0.5].copy()


def nom_fr(r):
    nc = r["name_common"]
    if isinstance(nc, str):
        try:
            nc = ast.literal_eval(nc)
        except Exception:
            nc = None
    return (nc or {}).get("fr") or r["name"]


c["commune"] = [nom_fr(r) for _, r in c.iterrows()]
c["profil"] = [cfg["communes"].get(n) for n in c["commune"]]
manque = sorted(set(c.commune[c.profil.isna()]))
if manque:
    print("communes sans profil :", manque)
c[["commune", "profil", "geometry"]].to_file(args.communes_out, driver="GeoJSON")

p = pathlib.Path(args.buildings)
op = gzip.open if p.suffix == ".gz" else open
data = json.load(op(p, "rt", encoding="utf-8"))
meta = data["meta"]
o = gpd.GeoSeries([Point(meta["origin_lonlat"])], crs=4326).to_crs(utm).iloc[0]
s = meta.get("scale", 1.0)
# communes en coordonnées jeu (x = est, z = sud)
cg = c.to_crs(utm)
polys = [shapely.affinity.affine_transform(geom, [s, 0, 0, -s, -o.x * s, o.y * s]) for geom in cg.geometry]
tree = shapely.STRtree(polys)
B = data["buildings"]
pts = shapely.points(np.array([np.mean(b["footprint_xz"], axis=0) for b in B]))
idx_b, idx_c = tree.query(pts, predicate="within")
ci = np.full(len(B), -1)
ci[idx_b] = idx_c
reste = np.where(ci < 0)[0]
if len(reste):
    ci[reste] = [tree.query_nearest(pts[i])[0] for i in reste]
noms, profils = list(c.commune), list(c.profil)
for b, k in zip(B, ci):
    b["commune"], b["profil"] = noms[k], profils[k]
op(p, "wt", encoding="utf-8").write(json.dumps(data, ensure_ascii=False))
import collections
print(len(B), "bâtiments ;", len(reste), "hors commune rattachés à la plus proche")
print(collections.Counter(b["profil"] for b in B).most_common())
