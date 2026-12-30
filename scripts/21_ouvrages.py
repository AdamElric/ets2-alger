"""Ponts, trémies/tunnels et limitations de vitesse sur les tronçons de network_game.json.

Lit les drapeaux Overture (road_flags is_bridge / is_tunnel, avec leurs plages « between ») et les
speed_limits, les projette en coordonnées jeu, et marque les points de chaque tronçon qui tombent
sur un ouvrage. Sur un pont ou dans un tunnel, l'altitude de la route n'est plus celle du MNT
(fond de vallée, dessus de colline) : elle est interpolée en ligne droite entre les deux culées.

Ajoute à chaque tronçon : "ouvrages": [{"type": "pont"|"tunnel", "i0": .., "i1": ..}],
"vitesse_kmh" (médiane des limites trouvées, sinon absent), et "pentes_corrigees".
"""
import argparse
import ast
import json
import re

import geopandas as gpd
import numpy as np
import shapely
from shapely.geometry import LineString, Point
from shapely.ops import substring

ap = argparse.ArgumentParser()
ap.add_argument("--roads", default="data/raw/overture_roads.gpkg")
ap.add_argument("--network", default="data/processed/network_game.json")
ap.add_argument("--tol", type=float, default=4.0, help="distance max (m) point de tronçon - ouvrage")
args = ap.parse_args()

net = json.load(open(args.network, encoding="utf-8"))
meta = net["meta"]
utm = meta["crs"]
o = gpd.GeoSeries([Point(meta["origin_lonlat"])], crs=4326).to_crs(utm).iloc[0]
s = meta.get("scale", 1.0)

r = gpd.read_file(args.roads)
r = r[r.subtype == "road"].to_crs(utm)
# seulement les classes du réseau du jeu : une passerelle piétonne au-dessus d'une route n'est pas un pont de la route
r = r[r["class"].isin(["motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential"])]


def parse(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return []
    if isinstance(v, str):
        v = re.sub(r"array\((\[.*?\])(?:, dtype=object)?\)", r"\1", v.replace("\n", " "))
        try:
            return ast.literal_eval(v)
        except Exception:
            return []
    return v


ouv_geoms, ouv_kind = [], []
vit_geoms, vit_val = [], []
for g, flags, sl in zip(r.geometry, r.road_flags, r.speed_limits):
    for f in parse(flags):
        for k, kind in (("is_bridge", "pont"), ("is_tunnel", "tunnel"), ("is_covered", "tunnel")):
            if k in (f.get("values") or []):
                b = f.get("between")
                part = substring(g, b[0], b[1], normalized=True) if b else g
                if part.length > 1:
                    ouv_geoms.append(part)
                    ouv_kind.append(kind)
    for f in parse(sl):
        mx = (f or {}).get("max_speed") or {}
        if mx.get("value") and not f.get("when"):
            v = mx["value"] * (1.609 if mx.get("unit") == "mph" else 1)
            b = f.get("between")
            vit_geoms.append(substring(g, b[0], b[1], normalized=True) if b else g)
            vit_val.append(v)


def to_game(geoms):
    return [shapely.affinity.affine_transform(x, [s, 0, 0, s, -o.x * s, -o.y * s]) for x in geoms]


to_game_cache = to_game(ouv_geoms)
ouv_t = shapely.STRtree(to_game_cache) if ouv_geoms else None
vit_t = shapely.STRtree(to_game(vit_geoms)) if vit_geoms else None
n_pont = n_tun = n_vit = 0
for e in net["edges"]:
    P = np.array(e["points"], dtype=float)  # x, y, z
    pts = shapely.points(P[:, 0], -P[:, 2])  # plan : x = est, y = nord
    e["ouvrages"] = []
    if ouv_t is not None:
        i_pt, i_ouv = ouv_t.query(pts, predicate="dwithin", distance=args.tol)
        kind = np.array([""] * len(P), dtype=object)
        gl = to_game_cache
        for ip, io in zip(i_pt, i_ouv):
            # même direction que l'ouvrage (sinon c'est une route qui passe dessous ou dessus)
            k0, k1 = max(ip - 1, 0), min(ip + 1, len(P) - 1)
            de = np.array([P[k1, 0] - P[k0, 0], -(P[k1, 2] - P[k0, 2])])
            g = gl[io]
            t = g.project(pts[ip])
            a, b = g.interpolate(max(t - 2, 0)), g.interpolate(min(t + 2, g.length))
            do = np.array([b.x - a.x, b.y - a.y])
            c = abs(de @ do) / (np.linalg.norm(de) * np.linalg.norm(do) + 1e-9)
            if c > 0.87:
                kind[ip] = ouv_kind[io] if kind[ip] != "pont" else kind[ip]
        i = 0
        while i < len(P):
            if kind[i]:
                j = i
                while j + 1 < len(P) and kind[j + 1] == kind[i]:
                    j += 1
                if j > i:
                    a, b = max(i - 1, 0), min(j + 1, len(P) - 1)  # culées : points voisins hors ouvrage
                    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P[a:b + 1, [0, 2]], axis=0), axis=1))]
                    if d[-1] > 0:
                        P[a:b + 1, 1] = P[a, 1] + (P[b, 1] - P[a, 1]) * d / d[-1]
                    e["ouvrages"].append({"type": kind[i], "i0": int(i), "i1": int(j)})
                    n_pont += kind[i] == "pont"
                    n_tun += kind[i] == "tunnel"
                i = j + 1
            else:
                i += 1
        e["points"] = [[round(x, 2) for x in p] for p in P.tolist()]
    if vit_t is not None:
        mid = LineString(P[:, [0, 2]] * [1, -1]).interpolate(0.5, normalized=True)
        hits = vit_t.query(mid, predicate="dwithin", distance=args.tol)
        if len(hits):
            e["vitesse_kmh"] = int(np.median([vit_val[k] for k in hits]))
            n_vit += 1
json.dump(net, open(args.network, "w", encoding="utf-8"), ensure_ascii=False)
print(f"{len(ouv_geoms)} ouvrages Overture ; {n_pont} ponts et {n_tun} tunnels/trémies posés sur les tronçons ;"
      f" vitesse connue sur {n_vit}/{len(net['edges'])} tronçons")
