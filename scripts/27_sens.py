"""Déduit quelles routes sont à double sens, faute de `oneway` dans les données du réseau.

Une route à chaussées séparées est dessinée par deux lignes presque parallèles, chacune à sens
unique. Une route sans jumelle de même classe à moins de 20 m (35 m pour une voie express) sur l'essentiel de sa longueur est
donc prise pour une route à double sens. Les autoroutes restent toujours à sens unique.
Le sens de circulation des chaussées uniques, lui, n'est pas connu (à reprendre depuis OSM brut).

Sortie : data/processed/sens.json {"double_sens": [identifiants des tronçons]}, lu par
  AlgerMapGen ... --sens data/processed/sens.json
"""
import argparse
import collections
import json
import math

ap = argparse.ArgumentParser()
ap.add_argument("--network", default="data/processed/network_game.json")
ap.add_argument("--out", default="data/processed/sens.json")
ap.add_argument("--part", type=float, default=0.4, help="part jumelée à partir de laquelle la route est à sens unique")
args = ap.parse_args()

CASE, ECART_MIN = 40, 3
ECART_MAX = {"trunk": 35, "motorway": 35}   # ailleurs 20 m : en ville, deux rues voisines ne sont pas jumelles
edges = json.load(open(args.network, encoding="utf-8"))["edges"]
segs, grille = [], collections.defaultdict(list)
for e in edges:
    for a, b in zip(e["points"], e["points"][1:]):
        n = math.hypot(b[0] - a[0], b[2] - a[2])
        if n < 0.5:
            continue
        s = (e["id"], e["class"], (a[0] + b[0]) / 2, (a[2] + b[2]) / 2, (b[0] - a[0]) / n, (b[2] - a[2]) / n, n)
        segs.append(s)
        grille[(int(s[2] // CASE), int(s[3] // CASE))].append(s)


def jumeau(s):
    ci, cj = int(s[2] // CASE), int(s[3] // CASE)
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            for t in grille.get((ci + i, cj + j), ()):
                if t[0] == s[0] or t[1] != s[1] or abs(s[4] * t[4] + s[5] * t[5]) < 0.97:
                    continue
                dx, dz = t[2] - s[2], t[3] - s[3]
                if abs(dx * s[4] + dz * s[5]) < CASE and ECART_MIN < abs(dz * s[4] - dx * s[5]) < ECART_MAX.get(s[1], 20):
                    return True
    return False


total, jume = collections.Counter(), collections.Counter()
for s in segs:
    total[s[0]] += s[6]
    if jumeau(s):
        jume[s[0]] += s[6]
double = [e["id"] for e in edges if e["class"] != "motorway" and jume[e["id"]] < args.part * max(total[e["id"]], 1e-6)]
json.dump({"double_sens": double}, open(args.out, "w", encoding="utf-8"))
d = set(double)
for c in sorted({e["class"] for e in edges}):
    ids = [e["id"] for e in edges if e["class"] == c]
    print(f"{c} : {sum(i in d for i in ids)} à double sens, {sum(i not in d for i in ids)} à sens unique")
