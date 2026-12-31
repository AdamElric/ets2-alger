"""Sens de circulation et nombre de voies de chaque tronçon, repris d'OpenStreetMap.

Le réseau (scripts 03 et 15) a perdu `oneway` et `lanes`, et la fusion des lignes a mélangé les sens
de dessin. On télécharge les mêmes routes par l'API Overpass (ODbL, © contributeurs OpenStreetMap)
et on recale chaque tronçon sur la ligne OSM la plus proche et parallèle.

Sortie : sens.json {"troncons": {id: [sens, voies]}}, lu par AlgerMapGen --sens :
  sens  : 1 = du carrefour « from » vers « to », -1 = l'inverse, 0 = double sens
  voies : voies par sens de circulation (1 à 3)
"""
import argparse
import collections
import json
import math
import pathlib
import urllib.parse
import urllib.request

from pyproj import Transformer

ap = argparse.ArgumentParser()
ap.add_argument("--network", default="data/processed/network_game.json")
ap.add_argument("--osm", default="data/raw/osm_routes.json", help="réponse Overpass, téléchargée si absente")
ap.add_argument("--bbox", default="36.575,2.79,36.82,3.39", help="sud,ouest,nord,est")
ap.add_argument("--out", default="data/processed/sens.json")
args = ap.parse_args()

osm = pathlib.Path(args.osm)
if not osm.exists():
    q = (f'[out:json][timeout:90];way["highway"~"^(motorway|trunk|primary|secondary|tertiary)(_link)?$"]'
         f'({args.bbox});out tags geom;')
    req = urllib.request.Request("https://overpass-api.de/api/interpreter",
                                 data=urllib.parse.urlencode({"data": q}).encode(),
                                 headers={"User-Agent": "ets2-map-tool/1.0"})
    osm.parent.mkdir(parents=True, exist_ok=True)
    osm.write_bytes(urllib.request.urlopen(req, timeout=120).read())
ways = json.loads(osm.read_text(encoding="utf-8"))["elements"]
net = json.load(open(args.network, encoding="utf-8"))
edges, meta = net["edges"], net["meta"]

tr = Transformer.from_crs("EPSG:4326", meta["crs"], always_xy=True)
ox, oy = tr.transform(*meta["origin_lonlat"])
CASE, ECART, PAS = 40, 14, 10

VOIES_DEFAUT = {"motorway": 2, "trunk": 2, "primary": 2, "secondary": 2, "tertiary": 1}   # à sens unique


def lire(tags):
    cls = tags["highway"].replace("_link", "")
    o = tags.get("oneway")
    sens = {"yes": 1, "1": 1, "true": 1, "-1": -1, "reverse": -1}.get(o, 0)
    if o is None and (tags.get("junction") in ("roundabout", "circular") or tags["highway"].startswith("motorway")):
        sens = 1
    try:
        n = int(tags.get("lanes", "").split(";")[0])
    except ValueError:
        n = 0
    if sens:
        voies = n or (1 if tags["highway"].endswith("_link") else VOIES_DEFAUT[cls])
    else:
        voies = max(1, n // 2) if n else 1
    return cls, sens, min(max(voies, 1), 3)


grille = collections.defaultdict(list)
for w in ways:
    cls, sens, voies = lire(w["tags"])
    xs, ys = tr.transform([p["lon"] for p in w["geometry"]], [p["lat"] for p in w["geometry"]])
    P = [((x - ox) * meta["scale"], -(y - oy) * meta["scale"]) for x, y in zip(xs, ys)]
    for a, b in zip(P, P[1:]):
        n = math.hypot(b[0] - a[0], b[1] - a[1])
        if n < 0.1:
            continue
        s = (a, b, (b[0] - a[0]) / n, (b[1] - a[1]) / n, n, cls, sens, voies)
        for k in {(int((a[0] + (b[0] - a[0]) * t / 8) // CASE), int((a[1] + (b[1] - a[1]) * t / 8) // CASE))
                  for t in range(9)} if n < 320 else {(int((a[0] + s[2] * t) // CASE), int((a[1] + s[3] * t) // CASE))
                                                      for t in range(0, int(n) + 1, 20)}:
            grille[k].append(s)


def recale(x, z, dx, dz, cls):
    meilleur, cout = None, 1e9
    ci, cj = int(x // CASE), int(z // CASE)
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            for s in grille.get((ci + i, cj + j), ()):
                cs = dx * s[2] + dz * s[3]
                if abs(cs) < 0.85:
                    continue
                t = min(max((x - s[0][0]) * s[2] + (z - s[0][1]) * s[3], 0), s[4])
                d = math.hypot(x - s[0][0] - s[2] * t, z - s[0][1] - s[3] * t)
                c = d + (0 if s[5] == cls else 6)
                if d < ECART and c < cout:
                    meilleur, cout = (s, 1 if cs > 0 else -1), c
    return meilleur


sites = {x["id"] for x in net.get("sites", [])}   # voies d'accès ajoutées par 23_sites.py : à double sens
res, bilan = {}, collections.Counter()
for e in edges:
    if e["from"] in sites or e["to"] in sites:
        res[e["id"]] = [0, 1]
        continue
    vote, voies = collections.Counter(), collections.Counter()
    for a, b in zip(e["points"], e["points"][1:]):
        n = math.hypot(b[0] - a[0], b[2] - a[2])
        if n < 0.5:
            continue
        dx, dz = (b[0] - a[0]) / n, (b[2] - a[2]) / n
        m = max(1, int(n // PAS))
        for i in range(m):
            r = recale(a[0] + dx * n * (i + .5) / m, a[2] + dz * n * (i + .5) / m, dx, dz, e["class"])
            if r:
                vote[r[0][6] * r[1]] += n / m
                voies[(r[0][6] != 0, r[0][7])] += n / m
    if not vote:
        s, v = (0, 1) if e["class"] != "motorway" else (1, 2)
        bilan[(e["class"], "sans correspondance OSM")] += 1
    else:
        s = vote.most_common(1)[0][0]
        v = max(((k[1], l) for k, l in voies.items() if k[0] == (s != 0)), key=lambda x: x[1])[0]
        bilan[(e["class"], "double sens" if s == 0 else "sens unique")] += 1
    res[e["id"]] = [s, v]
pathlib.Path(args.out).write_text(json.dumps({"source": "© OpenStreetMap contributors (ODbL)", "troncons": res}), encoding="utf-8")
for k, n in sorted(bilan.items()):
    print(f"{k[0]:10s} {k[1]:24s} {n}")
print("dessinés à l'envers du trafic :", sum(r[0] == -1 for r in res.values()), "; voies :", dict(collections.Counter(r[1] for r in res.values())))
