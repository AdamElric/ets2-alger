"""Panneaux bilingues arabe / français : dessins, modèles 3D et emplacements.

Règles vues sur des photos de routes algériennes (Google Images, à l'œil, rien copié) :
arabe au-dessus, français en dessous ; autoroutes et voies express en panneaux bleus à texte
blanc ; routes ordinaires en panneaux blancs à texte noir avec flèche ; entrée de commune en
panneau bleu.

Sorties :
  <out>/textures/*.png + textures.json   (format de scripts/11_textures.py, pour export_pix.py)
  <out>/glb/<jeton>.glb                  (un modèle par panneau : tableau sur deux poteaux)
  <out>/model.dz_alger.sii               (model_def de chaque panneau, à mettre dans def/world/)
  network_game.json : "panneaux" [{"model", "position", "cap"}], posés par AlgerMapGen.
"""
import argparse
import json
import math
import pathlib

import networkx as nx
import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageFont
from trimesh.visual.material import PBRMaterial

ap = argparse.ArgumentParser()
ap.add_argument("--network", default="data/processed/network_game.json")
ap.add_argument("--out", default="data/processed/panneaux")
ap.add_argument("--fonts", default="assets/fonts")
ap.add_argument("--espacement", type=float, default=1500, help="distance mini entre carrefours fléchés (m)")
args = ap.parse_args()

net = json.load(open(args.network, encoding="utf-8"))
out = pathlib.Path(args.out)
(out / "textures").mkdir(parents=True, exist_ok=True)
(out / "glb").mkdir(parents=True, exist_ok=True)
AR = ImageFont.truetype(f"{args.fonts}/NotoNaskhArabic.ttf", 230)
FR = ImageFont.truetype(f"{args.fonts}/NotoSans.ttf", 170)
try:
    AR.set_variation_by_name("Bold")
    FR.set_variation_by_name("Bold")
except Exception:
    pass
BLEU, BLANC, NOIR, VERT = (20, 70, 160), (250, 250, 250), (20, 20, 20), (0, 120, 70)
villes = {v["token"]: v for v in net["villes"]}


def court(tok):
    return {"alger": "algr", "rouiba": "ruib", "oued_smar": "osmr", "zeralda": "zrld"}.get(tok, tok[:4])


def dessin(path, ar, fr, fond, texte, fleche=None, w=2048, h=1024):
    im = Image.new("RGB", (w, h), fond)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([18, 18, w - 18, h - 18], radius=40, outline=texte, width=16)
    x0, x1 = 60, w - 60
    if fleche:
        # flèche dans un carré à gauche (gauche, tout droit) ou à droite
        side = 420
        cx = 60 + side / 2 if fleche in ("l", "s") else w - 60 - side / 2
        cy = h / 2
        if fleche == "s":
            pts = [(cx, cy - 190), (cx + 120, cy - 40), (cx + 40, cy - 40), (cx + 40, cy + 190), (cx - 40, cy + 190), (cx - 40, cy - 40), (cx - 120, cy - 40)]
        else:
            s = -1 if fleche == "l" else 1
            pts = [(cx + s * 190, cy), (cx + s * 40, cy - 120), (cx + s * 40, cy - 40), (cx - s * 190, cy - 40),
                   (cx - s * 190, cy + 40), (cx + s * 40, cy + 40), (cx + s * 40, cy + 120)]
        d.polygon(pts, fill=texte)
        if fleche in ("l", "s"):
            x0 = 60 + side
        else:
            x1 = w - 60 - side
    cx = (x0 + x1) / 2
    d.text((cx, h * 0.32), ar, font=AR, fill=texte, anchor="mm", direction="rtl", language="ar")
    d.text((cx, h * 0.72), fr, font=FR, fill=texte, anchor="mm")
    im.save(path)


def modele(tok, mat, largeur, hauteur, bas):
    """Tableau (face vers -Z, c'est-à-dire le nord à rotation nulle) sur deux poteaux."""
    meshes = []
    v = np.array([[-largeur / 2, bas, -0.02], [largeur / 2, bas, -0.02], [largeur / 2, bas + hauteur, -0.02], [-largeur / 2, bas + hauteur, -0.02]])
    face = trimesh.Trimesh(v, [[0, 2, 1], [0, 3, 2]], process=False)
    face.visual = trimesh.visual.TextureVisuals(uv=np.array([[1, 0], [0, 0], [0, 1], [1, 1]]),
                                                material=PBRMaterial(name=mat, baseColorFactor=[255, 255, 255, 255]))
    meshes.append(face)
    dos = trimesh.creation.box([largeur, hauteur, 0.03])
    dos.apply_translation([0, bas + hauteur / 2, 0.0])
    poteaux = [trimesh.creation.cylinder(radius=0.05, height=bas + hauteur, sections=8) for _ in range(2)]
    for k, p in enumerate(poteaux):
        p.apply_transform(trimesh.transformations.rotation_matrix(-math.pi / 2, [1, 0, 0]))
        p.apply_translation([(-1 if k == 0 else 1) * largeur * 0.35, (bas + hauteur) / 2, 0.06])
    metal = trimesh.util.concatenate([dos] + poteaux)
    uvm = np.zeros((len(metal.vertices), 2))
    metal.visual = trimesh.visual.TextureVisuals(uv=uvm, material=PBRMaterial(name="metal_gris", baseColorFactor=[120, 124, 128, 255]))
    meshes.append(metal)
    sc = trimesh.Scene()
    for i, m in enumerate(meshes):
        sc.add_geometry(m, node_name=f"{tok}_{i}")
    sc.export(out / "glb" / f"{tok}.glb")


tex_index = {"metal_gris": {"file": "metal_gris.png", "mode": "quad"}}
Image.new("RGB", (64, 64), (120, 124, 128)).save(out / "textures" / "metal_gris.png")
modeles = {}


def panneau(tok, ar, fr, fond, texte, fleche, largeur, hauteur, bas):
    if tok in modeles:
        return
    mat = f"pan_{tok}"
    dessin(out / "textures" / f"{mat}.png", ar, fr, fond, texte, fleche)
    tex_index[mat] = {"file": f"{mat}.png", "mode": "quad"}
    modele(tok, mat, largeur, hauteur, bas)
    modeles[tok] = {"ar": ar, "fr": fr}


for t, v in villes.items():
    panneau(f"dze_{court(t)}", "بلدية " + v["nom_ar"], v["nom"], BLEU, BLANC, None, 2.4, 1.2, 1.6)
    for coul, (fond, texte) in (("b", (BLEU, BLANC)), ("w", (BLANC, NOIR))):
        for a in "lrs":
            panneau(f"dzd_{court(t)}_{coul}{a}", v["nom_ar"], v["nom"], fond, texte, a, 2.6, 1.3, 1.8)
json.dump(tex_index, open(out / "textures" / "textures.json", "w"), indent=1)

# --- emplacements --------------------------------------------------------------------------
edges = net["edges"]
J = {j["id"]: j for j in net["junctions"]}


def plan(p):
    return np.array([p[0], -p[2]])


def cap(v):
    return (math.degrees(math.atan2(v[0], v[1])) + 360) % 360


poses = []


def poser(model, p_plan, y, cap_face):
    poses.append({"model": model, "position": [round(p_plan[0], 2), round(y, 2), round(-p_plan[1], 2)], "cap": round(cap_face, 1)})


# entrées de ville : là où une route principale entre dans le rectangle de la ville
GRANDES = {"motorway", "trunk", "primary", "secondary"}
for t, v in villes.items():
    cx, cz = v["position_xz"]
    hw, hh = v["largeur_m"] / 2, v["hauteur_m"] / 2

    def dedans(p):
        return abs(p[0] - cx) < hw and abs(-p[1] - cz) < hh

    for e in edges:
        if e["class"] not in GRANDES - {"motorway"}:
            continue
        P = e["points"]
        for sens in (1, -1):
            Q = P if sens == 1 else P[::-1]
            for a, b in zip(Q[:-1], Q[1:]):
                pa, pb = plan(a), plan(b)
                if not dedans(pa) and dedans(pb):
                    d = (pb - pa) / (np.linalg.norm(pb - pa) + 1e-9)
                    droite = np.array([d[1], -d[0]])
                    poser(f"dze_{court(t)}", pb + droite * 5.5, b[1], cap(-d))
                    break

# flèches vers les villes aux grands carrefours
G = nx.Graph()
for e in edges:
    P = np.array(e["points"])
    L = float(np.sum(np.linalg.norm(np.diff(P[:, [0, 2]], axis=0), axis=1)))
    w = L / {"motorway": 2.0, "trunk": 1.7, "primary": 1.3}.get(e["class"], 1.0)  # préfère les grands axes
    G.add_edge(e["from"], e["to"], weight=w, eid=e["id"])
jpos = {j["id"]: plan(j["position"]) for j in net["junctions"]}
cible = {}
for t, v in villes.items():
    c = np.array([v["position_xz"][0], -v["position_xz"][1]])
    cible[t] = min((k for k in jpos if k in G), key=lambda k: np.linalg.norm(jpos[k] - c))
dist = {t: nx.single_source_dijkstra(G, c, weight="weight") for t, c in cible.items()}
choisis = []
for j in net["junctions"]:
    if j["type"] in ("passage", "manuel") or j.get("site") or j["id"] not in G:
        continue
    if not any(a["cls"] in ("trunk", "primary") for a in j["arms"]):
        continue
    p = jpos[j["id"]]
    if any(np.linalg.norm(p - q) < args.espacement for q in choisis):
        continue
    dans = [t for t, v in villes.items() if abs(p[0] - v["position_xz"][0]) < v["largeur_m"] / 2 and abs(-p[1] - v["position_xz"][1]) < v["hauteur_m"] / 2]
    choisis.append(p)
    for arr in j["arms"]:  # branche d'arrivée
        e = edges[arr["edge"]]
        if e["class"] not in ("motorway", "trunk", "primary", "secondary"):
            continue
        entree = (arr["bearing"] + 180) % 360  # sens de marche en arrivant
        coul = "b" if e["class"] in ("motorway", "trunk") else "w"
        k = 0
        for t in villes:
            if t in dans:
                continue
            d_, paths = dist[t]
            if j["id"] not in paths or d_[j["id"]] > 60000 or len(paths[j["id"]]) < 2:
                continue
            nxt = paths[j["id"]][-2]  # chemin de la ville vers j : avant-dernier = voisin vers la ville
            eid = G[j["id"]][nxt]["eid"]
            sortie = next((a for a in j["arms"] if a["edge"] == eid), None)
            if sortie is None or sortie is arr:
                continue
            tour = (sortie["bearing"] - entree + 540) % 360 - 180
            fl = "s" if abs(tour) < 35 else ("r" if tour > 0 else "l")
            # sur la branche d'arrivée, 30 m avant le carrefour, à droite
            b = math.radians(arr["bearing"])
            u = np.array([math.sin(b), math.cos(b)])  # du carrefour vers l'arrivée
            d = -u
            droite = np.array([d[1], -d[0]])
            pos = p + u * (30 + 12 * k) + droite * (7 if coul == "b" else 5)
            poser(f"dzd_{court(t)}_{coul}{fl}", pos, j["position"][1], cap(u))
            k += 1

net["panneaux"] = poses
open(args.network, "w", encoding="utf-8").write(json.dumps(net, ensure_ascii=False))
# définitions des modèles (chemins des .pmd une fois convertis)
lines = ["SiiNunit", "{"]
for tok in modeles:
    lines += [f"model_def : model.{tok}", "{", f'\tmodel_desc: "/model/dz_alger/panneaux/{tok}.pmd"', "}"]
lines.append("}")
(out / "model.dz_alger.sii").write_text("\n".join(lines) + "\n", encoding="utf-8")
from collections import Counter
print(f"{len(modeles)} modèles de panneau ; {len(poses)} panneaux posés :",
      dict(Counter(p['model'][:3] for p in poses)), f"; {len(choisis)} carrefours fléchés")
