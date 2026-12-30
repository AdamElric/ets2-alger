"""Topologie du réseau routier : carrefours (avec leurs branches) et tronçons entre carrefours.

Remplace, pour le générateur de carte, les « chaînes par nom de rue » du script 03, qui
traversent les carrefours sans s'y arrêter. Ici on part des connecteurs d'Overture (les points
où les segments OSM se touchent vraiment), ce qui donne :

- des **carrefours** (degré >= 3), regroupés quand plusieurs nœuds proches forment un seul
  carrefour (chaussées séparées, îlots) ; les **ronds-points** sont reconnus comme petites
  boucles quasi circulaires ;
- pour chacun, ses **branches** : direction (degrés depuis le nord, sens horaire), classe ;
- des **tronçons** de route d'un carrefour (ou d'une extrémité) à l'autre, rééchantillonnés et
  avec l'altitude lissée, comme dans le script 03.

Le générateur C# (tools/AlgerMapGen) pose un prefab ETS2 à chaque carrefour simple et raccorde
les tronçons à ses nœuds. Les carrefours trop complexes sont marqués « manuel ».

Usage :
    python scripts/15_junctions.py --roads data/raw/overture_roads.gpkg \
        --dem data/raw/dem/alger_dem_glo30.tif --config config/road_network.json --out data/processed
Sorties : <out>/network_game.json, <out>/junctions_game.gpkg (pour QGIS), stats à l'écran.
"""
import argparse
import importlib.util
import json
import math
import pathlib
import re

import geopandas as gpd
import networkx as nx
import numpy as np
from shapely.geometry import LineString, Point, box
from shapely.ops import polygonize, substring, unary_union

UTM = "EPSG:32631"
HERE = pathlib.Path(__file__).parent
_spec = importlib.util.spec_from_file_location("rn", HERE / "03_build_road_network.py")
rn = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rn)

CLASS_RANK = {"motorway": 5, "trunk": 4, "primary": 3, "secondary": 2, "tertiary": 1}
# Rayon (m) réservé au prefab autour du centre du carrefour, selon la plus grosse route.
RADIUS = {"motorway": 30, "trunk": 24, "primary": 18, "secondary": 15, "tertiary": 12}
CLUSTER_M = 22          # nœuds de carrefour plus proches que ça = un seul carrefour
MAX_JUNCTION_M = 70     # au-delà : échangeur ou grande place, découpé en carrefours élémentaires
SPLIT_M = 12            # regroupement des nœuds dans un échangeur découpé
MAX_ARMS = 5            # au-delà, le carrefour est simplifié (6 pour un rond-point)
ROUNDABOUT_MAX_AREA = 25000
ROUNDABOUT_MIN_COMPACT = 0.72
CONN_RE = re.compile(r"connector_id'?:\s*'([^']+)'.*?'at'?:\s*([0-9.eE+-]+)", re.S)


def parse_connectors(s):
    if s is None or (isinstance(s, float) and math.isnan(s)):
        return []
    return [(cid, float(at)) for cid, at in CONN_RE.findall(str(s))]


def bearing(p, q):
    """Cap de p vers q en degrés depuis le nord, sens horaire (coordonnées UTM)."""
    return (math.degrees(math.atan2(q[0] - p[0], q[1] - p[1])) + 360) % 360


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--roads", default="data/raw/overture_roads.gpkg")
    ap.add_argument("--dem", default="data/raw/dem/alger_dem_glo30.tif")
    ap.add_argument("--config", default="config/road_network.json")
    ap.add_argument("--out", default="data/processed")
    ap.add_argument("--overrides", default="config/junction_overrides.json")
    a = ap.parse_args()
    cfg = rn.load_config(a.config)
    out = pathlib.Path(a.out)

    roads = gpd.read_file(a.roads, bbox=tuple(cfg["zone_bbox"]))
    roads = roads[roads["class"].isin(cfg["road_classes"].keys())]
    roads = roads[roads.geometry.geom_type == "LineString"]
    roads = roads[roads.geometry.centroid.within(rn.zone_geom(cfg))].to_crs(UTM)
    roads["name"] = roads["name"].fillna("")

    # 1. Graphe : un arc par morceau de segment entre deux connecteurs.
    G = nx.MultiGraph()
    for geom, cls, name, connectors in zip(roads.geometry, roads["class"], roads["name"], roads["connectors"]):
        conns = sorted(parse_connectors(connectors), key=lambda c: c[1])
        if len(conns) < 2:
            continue
        L = geom.length
        for (c0, t0), (c1, t1) in zip(conns, conns[1:]):
            if t1 - t0 <= 1e-9 or c0 == c1:
                continue
            piece = substring(geom, t0 * L, t1 * L)
            if piece.length < 0.5:
                continue
            for c, pt in ((c0, piece.coords[0]), (c1, piece.coords[-1])):
                G.add_node(c, xy=pt)
            G.add_edge(c0, c1, geom=piece, cls=cls, name=name)
    print(f"graphe : {G.number_of_nodes()} nœuds, {G.number_of_edges()} arcs")

    # 2. Ronds-points : petites boucles quasi circulaires.
    lines = [d["geom"] for _, _, d in G.edges(data=True)]
    node_pts = {n: Point(d["xy"]) for n, d in G.nodes(data=True)}
    ra_groups = []
    # anneaux nommés « rond-point » : polygonisés seuls, car des voies traversent parfois la place
    by_name = {}
    for _, _, d in G.edges(data=True):
        if re.search(r"rond|دوار", d["name"], re.I):
            by_name.setdefault(d["name"], []).append(d["geom"])
    faces = [p for geoms in by_name.values() for p in polygonize(unary_union(geoms))]
    for poly in faces + list(polygonize(unary_union(lines))):
        A, P = poly.area, poly.length
        if A < 150 or A > ROUNDABOUT_MAX_AREA or 4 * math.pi * A / P ** 2 < ROUNDABOUT_MIN_COMPACT:
            continue
        ring = poly.exterior.buffer(1.0)
        members = [n for n, p in node_pts.items() if ring.contains(p)]
        if sum(1 for n in members if G.degree(n) >= 3) >= 2:
            ra_groups.append((members, poly))

    # 2 bis. Corrections manuelles (vérifiées sur la vue satellite).
    overrides = []
    if pathlib.Path(a.overrides).exists():
        to_utm = gpd.GeoSeries.from_xy([o["lon"] for o in json.load(open(a.overrides, encoding="utf-8"))["corrections"]],
                                       [o["lat"] for o in json.load(open(a.overrides, encoding="utf-8"))["corrections"]],
                                       crs="EPSG:4326").to_crs(UTM)
        for o, p in zip(json.load(open(a.overrides, encoding="utf-8"))["corrections"], to_utm):
            overrides.append({**o, "pt": p})
    for o in overrides:
        if o["action"] == "pas_rond_point":
            ra_groups = [(m, poly) for m, poly in ra_groups if poly.centroid.distance(o["pt"]) > o["rayon_m"]]
        elif o["action"] == "rond_point":
            core = [n for n, p in node_pts.items() if G.degree(n) >= 3 and p.distance(o["pt"]) <= o["rayon_m"]]
            ext = {m for n in core for m in G.neighbors(n) if node_pts[m].distance(o["pt"]) <= o["rayon_m"]}
            members = list(set(core) | ext)
            if members:
                ra_groups = [(m, poly) for m, poly in ra_groups if poly.centroid.distance(o["pt"]) > o["rayon_m"]]
                ra_groups.append((members, o["pt"].buffer(o["rayon_m"])))

    # 3. Regroupement des nœuds de carrefour proches.
    J = [n for n in G.nodes if G.degree(n) >= 3]
    uf = {n: n for n in G.nodes}

    def find(x):
        while uf[x] != x:
            uf[x] = uf[uf[x]]
            x = uf[x]
        return x

    def union(x, y):
        uf[find(x)] = find(y)

    for members, _ in ra_groups:
        for m in members[1:]:
            union(m, members[0])
    jpts = gpd.GeoDataFrame({"n": J}, geometry=[node_pts[n] for n in J], crs=UTM)
    near = gpd.sjoin_nearest(jpts, jpts, max_distance=CLUSTER_M, exclusive=True, how="inner")
    for i, row in near.iterrows():
        union(row["n_left"], row["n_right"])
    ra_roots = {find(m[0]) for m, _ in ra_groups}

    groups = {}
    for n in J:
        groups.setdefault(find(n), set()).add(n)
    for members, _ in ra_groups:
        groups.setdefault(find(members[0]), set()).update(members)
    # Échangeurs et grandes places (groupe trop étendu, hors rond-point) : on les découpe en
    # carrefours élémentaires, un par bifurcation (nœuds à moins de SPLIT_M regroupés), pour que
    # chaque bretelle ait sa fourche ou son té au lieu d'un carrefour géant à faire à la main.
    final = []
    for root, members in groups.items():
        pts = np.array([G.nodes[m]["xy"] for m in members])
        ext = float(np.max(np.linalg.norm(pts - pts.mean(axis=0), axis=1))) * 2
        if root in ra_roots or ext <= MAX_JUNCTION_M:
            final.append((root, members, root in ra_roots))
            continue
        rest = [m for m in members if G.degree(m) >= 3]
        while rest:
            seed = rest.pop()
            sub = {seed}
            for m in list(rest):
                if math.dist(G.nodes[m]["xy"], G.nodes[seed]["xy"]) <= SPLIT_M:
                    sub.add(m)
                    rest.remove(m)
            final.append((seed, sub, False))
    node2j = {}
    junctions = []
    for k, (root, members, is_ra) in enumerate(final):
        pts = np.array([G.nodes[m]["xy"] for m in members])
        c = pts.mean(axis=0)
        ext = float(np.max(np.linalg.norm(pts - c, axis=1))) * 2
        jid = f"J{k}"
        for m in members:
            node2j[m] = jid
        junctions.append({"id": jid, "members": members, "c": c, "extent": ext,
                          "roundabout": is_ra})

    # 4. Tronçons : on suit les chaînes de nœuds de degré 2 (hors carrefours) d'un bout à l'autre.
    def endpoint_key(n):
        return node2j.get(n, n)

    seen = set()
    edges = []
    for u, v, k, d in G.edges(keys=True, data=True):
        if (u, v, k) in seen or (v, u, k) in seen:
            continue
        if node2j.get(u) is not None and node2j.get(u) == node2j.get(v):
            seen.add((u, v, k))
            continue  # arc intérieur à un carrefour (anneau de rond-point, îlot)
        # étend dans les deux directions tant qu'on traverse des nœuds de degré 2
        chain = [(u, v, k)]
        seen.add((u, v, k))
        for direction in (0, 1):
            cur = v if direction == 0 else u
            prev_edge = (u, v, k)
            while G.degree(cur) == 2 and cur not in node2j:
                nxt = [(a, b, kk) for a, b, kk in G.edges(cur, keys=True)
                       if (a, b, kk) not in seen and (b, a, kk) not in seen]
                if not nxt:
                    break
                e = nxt[0]
                seen.add(e)
                other = e[1] if e[0] == cur else e[0]
                if direction == 0:
                    chain.append(e)
                else:
                    chain.insert(0, e)
                cur = other
            if direction == 0:
                end_node = cur
            else:
                start_node = cur
        # assemble la géométrie dans l'ordre start_node -> end_node
        coords, at = [], start_node
        cls_len = {}
        names = {}
        for e in chain:
            ed = G.edges[e]
            g = list(ed["geom"].coords)
            if math.dist(g[0], G.nodes[at]["xy"]) > math.dist(g[-1], G.nodes[at]["xy"]):
                g = g[::-1]
            coords.extend(g if not coords else g[1:])
            at = e[1] if e[0] == at else e[0]
            cls_len[ed["cls"]] = cls_len.get(ed["cls"], 0) + ed["geom"].length
            names[ed["name"]] = names.get(ed["name"], 0) + ed["geom"].length
        line = LineString(coords)
        if line.length < 1:
            continue
        edges.append({"from": endpoint_key(start_node), "to": endpoint_key(end_node),
                      "from_node": start_node, "to_node": end_node,
                      "cls": max(cls_len, key=cls_len.get), "name": max(names, key=names.get),
                      "geom": line})

    # 5. Branches de chaque carrefour et type.
    jmap = {j["id"]: j for j in junctions}
    for j in junctions:
        j["arms"] = []
    for i, e in enumerate(edges):
        e["id"] = i
        for end in ("from", "to"):
            j = jmap.get(e[end])
            if j is None:
                continue
            g = e["geom"] if end == "from" else LineString(list(e["geom"].coords)[::-1])
            r = RADIUS[e["cls"]] + 5
            p = g.interpolate(min(r + j["extent"] / 2, g.length * 0.9))
            j["arms"].append({"edge": i, "end": end, "cls": e["cls"], "name": e["name"],
                              "bearing": round(bearing(j["c"], (p.x, p.y)), 1)})
    # Simplification des carrefours à trop de branches (accord d'Adam du 30/12) : on fusionne
    # d'abord les branches presque parallèles (chaussées séparées d'une même route : on garde la
    # plus importante), puis on retire les branches les moins importantes. Une branche retirée
    # s'arrête au bord du carrefour (cul-de-sac).
    n_simpl = 0
    for j in junctions:
        lim = MAX_ARMS + (1 if j["roundabout"] else 0)
        arms = j["arms"]
        if len(arms) <= lim:
            continue
        n_simpl += 1
        weight = lambda x: (CLASS_RANK[x["cls"]], edges[x["edge"]]["geom"].length)
        changed = True
        while len(arms) > lim and changed:
            changed = False
            best = None
            for x in arms:
                for y in arms:
                    if x is y:
                        continue
                    d = abs((x["bearing"] - y["bearing"] + 180) % 360 - 180)
                    if d < 30 and (best is None or d < best[0]):
                        best = (d, x, y)
            if best:
                _, x, y = best
                arms.remove(min(x, y, key=weight))
                changed = True
        arms.sort(key=weight, reverse=True)
        del arms[lim:]
    for j in junctions:
        j["arms"].sort(key=lambda x: x["bearing"])
        n = len(j["arms"])
        top = max((CLASS_RANK[x["cls"]] for x in j["arms"]), default=1)
        j["radius"] = max(RADIUS[c] for c, rk in CLASS_RANK.items() if rk == top) + j["extent"] / 2
        if j["roundabout"]:
            j["type"] = "rond_point"
        elif n <= 2:
            j["type"] = "passage"   # nœuds regroupés sans vraie bifurcation
        elif n == 3:
            gaps = sorted((j["arms"][(i + 1) % 3]["bearing"] - j["arms"][i]["bearing"]) % 360 for i in range(3))
            j["type"] = "te" if gaps[-1] >= 150 and gaps[0] >= 60 else "fourche"
        elif n == 4:
            j["type"] = "croix"
        else:
            j["type"] = "etoile_5"
        for o in overrides:
            if o["action"] == "manuel" and Point(j["c"]).distance(o["pt"]) <= o["rayon_m"]:
                j["type"] = "manuel"

    # 6. Coordonnées jeu + altitude.
    origin = gpd.GeoSeries([Point(cfg["origin_lonlat"])], crs="EPSG:4326").to_crs(UTM)[0]
    allb = np.array(unary_union([e["geom"] for e in edges]).bounds) + np.array([-500, -500, 500, 500])
    z_of = rn.dem_sampler(a.dem, allb, cfg["dem_smoothing_m"])
    oz = float(z_of([origin.x], [origin.y])[0])
    s = cfg["scale"]
    game = lambda x, y, z: [round((x - origin.x) * s, 2), round(float(z) - oz, 2), round(-(y - origin.y) * s, 2)]

    out_edges = []
    for e in edges:
        rc = cfg["road_classes"][e["cls"]]
        pts = rn.resample(e["geom"], cfg["min_segment_m"], rc["max_segment_m"], cfg["simplify_tolerance_m"])
        if len(pts) < 2:
            pts = np.array([e["geom"].coords[0], e["geom"].coords[-1]])
        zs = z_of(pts[:, 0], pts[:, 1])
        if len(zs) >= 5:
            zs = np.convolve(np.pad(zs, 2, mode="edge"), np.ones(5) / 5, mode="valid")
        out_edges.append({"id": e["id"], "class": e["cls"], "name": e["name"], "road_look": rc["road_look"],
                          "from": e["from"], "to": e["to"],
                          "points": [game(x, y, z) for (x, y), z in zip(pts, zs)]})
    out_j = []
    for j in junctions:
        if not j["arms"]:
            continue
        cz = float(z_of([j["c"][0]], [j["c"][1]])[0])
        out_j.append({"id": j["id"], "type": j["type"], "position": game(j["c"][0], j["c"][1], cz),
                      "radius_m": round(j["radius"], 1), "extent_m": round(j["extent"], 1),
                      "arms": j["arms"]})
    meta = {"crs": UTM, "origin_lonlat": cfg["origin_lonlat"], "scale": s,
            "axes": "X=est, Y=altitude relative à l'origine, Z=sud (mètres jeu)",
            "bearing": "degrés depuis le nord, sens horaire, du centre du carrefour vers la branche",
            "source": "Overture Maps / © OpenStreetMap contributors (ODbL); Copernicus DEM GLO-30"}
    with open(out / "network_game.json", "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "junctions": out_j, "edges": out_edges}, f, ensure_ascii=False)
    gpd.GeoDataFrame([{"id": j["id"], "type": j["type"], "n_arms": len(j["arms"]),
                       "classes": ",".join(sorted({x["cls"] for x in j["arms"]})),
                       "names": " / ".join(sorted({x["name"] for x in j["arms"] if x["name"]})),
                       "geometry": Point(j["c"])} for j in junctions if j["arms"]],
                     crs=UTM).to_file(out / "junctions_game.gpkg", driver="GPKG")

    types = {}
    for j in out_j:
        types[j["type"]] = types.get(j["type"], 0) + 1
    print(f"{len(out_edges)} tronçons, {sum(e['geom'].length for e in edges) / 1000:.1f} km ; "
          f"{len(out_j)} carrefours : {types} ; {n_simpl} simplifiés")


if __name__ == "__main__":
    main()
