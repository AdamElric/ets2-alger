"""Villes du jeu, dépôts d'entreprise et stations-service dans network_game.json.

Pour chaque site de config/sites.json, on cherche la zone (landuse OSM industriel, portuaire,
commercial) la plus proche de l'ancre, puis la route de desserte (primaire à tertiaire) la plus
proche de cette zone. On coupe la route à cet endroit, ce qui crée un carrefour en té (posé par
AlgerMapGen comme les autres), et on ajoute une courte voie d'accès qui finit sur le site : le
générateur y pose le prefab d'entreprise ou de station-service.

Stations-service : auvents (bâtiments OSM building=roof) et stations connues (lieux Overture)
à moins de 45 m d'une grande route, espacés d'au moins 4 km. (OSM est très pauvre en stations
à Alger : c'est la meilleure trace disponible.)

Ajoute à network_game.json : "villes" et "sites" ; modifie "junctions" et "edges".
"""
import argparse
import json
import math

import geopandas as gpd
import numpy as np
import shapely
from shapely.geometry import LineString, Point

ap = argparse.ArgumentParser()
ap.add_argument("--network", default="data/processed/network_game.json")
ap.add_argument("--raw", default="data/raw")
ap.add_argument("--config", default="config/sites.json")
ap.add_argument("--stub", type=float, default=35.0, help="longueur de la voie d'accès (m)")
args = ap.parse_args()

net = json.load(open(args.network, encoding="utf-8"))
cfg = json.load(open(args.config, encoding="utf-8"))
meta = net["meta"]
UTM = meta["crs"]
o = gpd.GeoSeries([Point(meta["origin_lonlat"])], crs=4326).to_crs(UTM).iloc[0]
S = meta.get("scale", 1.0)


def plan(geom_utm):  # UTM -> plan jeu (x = est, y = nord)
    return shapely.affinity.affine_transform(geom_utm, [S, 0, 0, S, -o.x * S, -o.y * S])


def ll_plan(lon, lat):
    p = gpd.GeoSeries([Point(lon, lat)], crs=4326).to_crs(UTM).iloc[0]
    return np.array([(p.x - o.x) * S, (p.y - o.y) * S])


def bearing(dx, dn):  # cap depuis le nord, sens horaire (dx = est, dn = nord)
    return round((math.degrees(math.atan2(dx, dn)) + 360) % 360, 1)


edges = net["edges"]
junctions = net["junctions"]
jby = {j["id"]: j for j in junctions}
if "sites" in net:
    raise SystemExit("sites déjà posés dans ce fichier : repartir du network_game.json de 21_ouvrages.py")


def edge_line(e):
    P = np.array(e["points"])
    return LineString(np.c_[P[:, 0], -P[:, 2]])


DESSERTE = {"primary", "secondary", "tertiary"}
lines = [edge_line(e) for e in edges]
tree = shapely.STRtree(lines)
used_pts = []  # points de coupe déjà utilisés (pas deux sites au même endroit)


def couper(target, classes, max_d=1e9, cote=None):
    """Coupe la route la plus proche de target (point plan) ; renvoie (id carrefour, point, normale)."""
    cand = tree.query(Point(target).buffer(min(max_d, 3000)))
    best = None
    for k in cand:
        e = edges[k]
        if e["class"] not in classes or e.get("ouvrages"):
            continue
        P = np.array(e["points"])
        xy = np.c_[P[:, 0], -P[:, 2]]
        cum = np.r_[0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
        if cum[-1] < 100:
            continue
        ok = (cum > 40) & (cum < cum[-1] - 40)
        if not ok.any():
            continue
        d = np.linalg.norm(xy - target, axis=1)
        d[~ok] = 1e18
        i = int(np.argmin(d))
        if d[i] > max_d or any(np.linalg.norm(xy[i] - u) < 150 for u in used_pts):
            continue
        if best is None or d[i] < best[0]:
            best = (d[i], k, i)
    if best is None:
        return None
    _, k, i = best
    k = int(k)
    e = edges[k]
    P = e["points"]
    xy_i = np.array([P[i][0], -P[i][2]])
    used_pts.append(xy_i)
    # nouvelle moitié aval
    k2 = len(edges)
    e2 = dict(e, id=k2, points=P[i:], **{"from": None})
    sid = f"S{k2}"
    e2["from"] = sid
    old_to = e["to"]
    e["points"] = P[:i + 1]
    e["to"] = sid
    edges.append(e2)
    lines.append(edge_line(e2))
    if old_to in jby:
        for a in jby[old_to]["arms"]:
            if a["edge"] == k and a["end"] == "to":
                a["edge"] = k2
    # direction de la route au point de coupe, et normale côté cible
    t = np.array([P[i + 1][0] - P[i - 1][0], -(P[i + 1][2] - P[i - 1][2])])
    t /= np.linalg.norm(t)
    n = np.array([t[1], -t[0]])
    if np.dot(n, target - xy_i) < 0:
        n = -n
    a_up = np.array([P[i - 1][0] - P[i][0], -(P[i - 1][2] - P[i][2])])
    a_dn = np.array([P[i + 1][0] - P[i][0], -(P[i + 1][2] - P[i][2])])
    j = {"id": sid, "type": "te", "position": P[i], "radius_m": 12.0, "extent_m": 0.0, "site": True,
         "arms": [{"edge": k, "end": "to", "cls": e["class"], "name": e["name"], "bearing": bearing(*a_up)},
                  {"edge": k2, "end": "from", "cls": e["class"], "name": e["name"], "bearing": bearing(*a_dn)}]}
    junctions.append(j)
    jby[sid] = j
    return sid, P[i], n


def acces(sid, p0, n, site_id, cls="tertiary"):
    """Voie d'accès du carrefour sid vers le site ; renvoie la position du site."""
    k = len(edges)
    pts = [p0] + [[round(p0[0] + n[0] * L, 2), p0[1], round(p0[2] - n[1] * L, 2)] for L in (15, args.stub)]
    edges.append({"id": k, "class": cls, "name": "", "road_look": edges[0]["road_look"], "from": sid, "to": site_id,
                  "points": pts, "ouvrages": [], "acces_site": True})
    lines.append(edge_line(edges[k]))
    jby[sid]["arms"].append({"edge": k, "end": "from", "cls": cls, "name": "", "bearing": bearing(n[0], n[1])})
    return pts[-1], bearing(-n[0], -n[1])


# zones (landuse)
lu = gpd.read_file(f"{args.raw}/overture_landuse.gpkg").to_crs(UTM)
lu["g"] = [plan(g) for g in lu.geometry]
villes = []
for v in cfg["villes"]:
    c = ll_plan(*v["centre"])
    villes.append(dict(v, position_xz=[round(c[0], 1), round(-c[1], 1)]))
sites = []
for s in cfg["sites"]:
    a = ll_plan(*s["ancre"])
    z = lu[lu["class"].isin(s["landuse"])]
    z = z[[g.distance(Point(a)) < s["rayon_m"] for g in z.g]]
    if len(z):
        g = z.g.iloc[int(np.argmax([x.area for x in z.g]))]
        target = np.array(g.representative_point().coords[0])
    else:
        target = a
    r = couper(target, DESSERTE, max_d=s["rayon_m"] * 2)
    if r is None:
        print("site sans route de desserte :", s["id"])
        continue
    sid, p0, n = r
    pos, cap = acces(sid, p0, n, s["id"])
    sites.append({"id": s["id"], "ville": s["ville"], "role": s["role"], "position": pos, "cap_vers_route": cap})

# stations-service
fc = cfg["carburant"]
b = gpd.read_file(f"{args.raw}/overture_buildings.gpkg", where="class='roof'").to_crs(UTM)
b = b[(b.area > fc["auvent_m2"][0]) & (b.area < fc["auvent_m2"][1])]
pl = gpd.read_file(f"{args.raw}/overture_places.gpkg")
pl = pl[pl.basic_category.isin(["gas_station"]) | pl.name.str.contains("naftal|station.service", case=False, na=False)]
pl = pl[pl.basic_category != "train_station"].to_crs(UTM)
cands = [np.array(plan(g.centroid).coords[0]) for g in b.geometry] + [np.array(plan(g).coords[0]) for g in pl.geometry]
grandes = set(fc["classes_route"])
pris = []
for c in cands:
    if len([s for s in sites if s["role"] == "carburant"]) >= fc["max"]:
        break
    if any(np.linalg.norm(c - q) < fc["espacement_m"] for q in pris):
        continue
    r = couper(c, grandes - {"motorway"} | {"primary"}, max_d=fc["distance_route_m"])
    if r is None:
        continue
    sid, p0, n = r
    fid = f"carburant_{len(pris) + 1}"
    pos, cap = acces(sid, p0, n, fid)
    vd = min(villes, key=lambda v: (v["position_xz"][0] - pos[0]) ** 2 + (v["position_xz"][1] - pos[2]) ** 2)
    sites.append({"id": fid, "ville": vd["token"], "role": "carburant", "position": pos, "cap_vers_route": cap})
    pris.append(c)

net["villes"] = villes
net["pays"] = cfg["pays"]
net["sites"] = sites
txt = json.dumps(net, ensure_ascii=False, default=lambda x: x.item() if hasattr(x, "item") else str(x))
open(args.network, "w", encoding="utf-8").write(txt)
from collections import Counter
print(f"{len(villes)} villes ; sites : {dict(Counter(s['role'] for s in sites))}")
