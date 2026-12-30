"""Générateur procédural des bâtiments d'Alger : façades, balcons, volets, arcades, toits.

Part des emprises (position et forme OSM, scripts/05) et applique un « style algérois » par
type de bâtiment, d'après les photos de rue du catalogue (docs/catalogue_photos.md) :

  centre_colonial  immeubles de rapport blancs XIXe-XXe : rez-de-chaussée haut à arcades ou
                   boutiques, portes-fenêtres, balcons filants à garde-corps en fer forgé,
                   volets bleus, corniches, toit-terrasse
  casbah           maisons cubiques blanchies à la chaux, petites ouvertures rares, portes
                   colorées, terrasses à parapet
  immeuble         immeubles 1960-2000 : fenêtres carrées, climatiseurs, paraboles, citernes
  grand_ensemble   barres et tours de cités : grille de fenêtres, loggias, bandeaux colorés
  maison           maisons de quartier : souvent inachevées (dernier étage en brique rouge,
                   fers à béton en attente sur le toit), citernes, paraboles
  villa            villas blanches à toit de tuiles
  industriel       hangars en bardage gris, portes sectionnelles
  equipement       équipements publics : façade claire, grandes baies régulières
  petit_bati       annexes, kiosques

Géométrie seule (pas de texture) : chaque partie a son matériau nommé (mur_blanc, vitre,
volet_bleu, fer_forge...), prêt à recevoir une texture dans Blender avant l'export SCS.

Usage :
    python scripts/09_facades.py --buildings data/processed/buildings_game.json.gz \
        --out data/processed/facades [--tile 250] [--tiles=0_5,-1_5] [--radius-m 600]
"""
import argparse
import gzip
import hashlib
import json
import math
import pathlib
import random
from collections import defaultdict

import numpy as np
import trimesh
from shapely.geometry import Point, Polygon
from shapely.geometry.polygon import orient
from shapely.strtree import STRtree
from trimesh.visual.material import PBRMaterial

# ------------------------------------------------------------------ matériaux
MATERIALS = {
    "mur_blanc": ([242, 240, 232], 0.9), "mur_creme": ([236, 226, 200], 0.9),
    "mur_ocre": ([222, 196, 150], 0.9), "mur_jaune": ([238, 222, 170], 0.9),
    "mur_beige": ([214, 200, 176], 0.9), "mur_rose": ([232, 204, 190], 0.9),
    "mur_chaux": ([250, 250, 246], 0.95), "mur_gris": ([176, 178, 176], 0.9),
    "brique": ([170, 86, 58], 0.95), "beton": ([150, 148, 142], 0.95),
    "bardage": ([150, 158, 166], 0.6), "toit_terrasse": ([200, 196, 188], 0.95),
    "tuile": ([168, 74, 48], 0.85), "vitre": ([38, 52, 66], 0.15),
    "vitre_boutique": ([28, 36, 44], 0.1), "volet_bleu": ([40, 92, 150], 0.7),
    "volet_vert": ([52, 110, 80], 0.7), "volet_brun": ([110, 74, 50], 0.7),
    "fer_forge": ([28, 28, 30], 0.5), "corniche": ([228, 224, 214], 0.9),
    "porte_bois": ([96, 60, 36], 0.7), "porte_bleue": ([30, 80, 140], 0.6),
    "porte_verte": ([40, 100, 70], 0.6), "store": ([180, 60, 50], 0.8),
    "store_vert": ([50, 120, 80], 0.8), "metal_blanc": ([226, 228, 230], 0.4),
    "metal_gris": ([120, 124, 128], 0.4), "fer_beton": ([90, 60, 48], 0.6),
    "bandeau_bleu": ([70, 120, 170], 0.85), "bandeau_rouge": ([170, 80, 70], 0.85),
    "porte_garage": ([110, 116, 120], 0.5), "marbre": ([236, 232, 224], 0.3),
    "dome_blanc": ([246, 244, 238], 0.6), "dome_vert": ([60, 130, 100], 0.5),
    "beton_clair": ([214, 210, 200], 0.9), "flamme": ([255, 150, 40], 0.5),
    "bronze": ([150, 110, 60], 0.4),
    "bandeau_jaune": ([222, 178, 70], 0.85), "bandeau_bordeaux": ([118, 46, 52], 0.85),
    "bandeau_vert": ([64, 138, 136], 0.85), "zinc": ([118, 126, 134], 0.5),
    "mur_saumon": ([226, 170, 140], 0.9), "mur_sable": ([216, 192, 150], 0.9),
    "mur_turquoise": ([70, 186, 190], 0.9), "mur_bleu_vif": ([60, 110, 200], 0.9),
    "mur_jaune_vif": ([240, 200, 60], 0.9), "mur_orange": ([232, 140, 70], 0.9),
}

# Profils de quartier (config/quartiers.json, champ "profil" posé par scripts/20_quartiers.py)
_QP = pathlib.Path(__file__).resolve().parent.parent / "config" / "quartiers.json"
PROFILS = json.load(open(_QP, encoding="utf-8"))["profils"] if _QP.exists() else {}


# Mode de texture par matériau (voir scripts/11_textures.py) : "quad" = image plaquée une fois
# par quad (vitre, volet, porte...) ; sinon texture répétée au mètre (taille de motif TILE_M).
QUAD_MATERIALS = {"vitre", "vitre_boutique", "volet_bleu", "volet_vert", "volet_brun", "porte_bois",
                  "porte_bleue", "porte_verte", "porte_garage", "store", "store_vert", "fer_forge"}
TILE_M = {"brique": 1.0, "tuile": 2.0, "bardage": 2.0, "metal_gris": 2.0, "toit_terrasse": 6.0,
          "corniche": 1.5, "mur_chaux": 2.5, "marbre": 2.0, "dome_blanc": 4.0}


def world_uv(v, tile):
    """UV au mètre, par face : u le long du mur (ou x sur une surface horizontale), v en hauteur."""
    tri = v.reshape(-1, 3, 3)
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    horiz = np.abs(n[:, 1]) > 0.7
    t = np.stack([-n[:, 2], np.zeros(len(n)), n[:, 0]], axis=1)  # tangente horizontale
    t /= np.linalg.norm(t, axis=1, keepdims=True) + 1e-12
    p = tri
    u = np.einsum("fkc,fc->fk", p, t)
    w = p[:, :, 1]
    u = np.where(horiz[:, None], p[:, :, 0], u)
    w = np.where(horiz[:, None], -p[:, :, 2], w)
    return np.stack([u, w], axis=2).reshape(-1, 2) / tile


class Builder:
    """Accumule des triangles (sommets non partagés, avec UV) par matériau -> scène glTF."""

    def __init__(self):
        self.v = defaultdict(list)
        self.uv = defaultdict(list)

    def tri_mesh(self, mat, verts, faces, uv=None):
        verts = np.asarray(verts, float)
        faces = np.asarray(faces, int)
        flat = verts[faces].reshape(-1, 3)
        if uv is None:
            uvs = world_uv(flat, TILE_M.get(mat, 3.0))
        else:
            uvs = np.asarray(uv, float)[faces].reshape(-1, 2)
        self.v[mat].append(flat)
        self.uv[mat].append(uvs)

    def quad(self, mat, p0, p1, p2, p3):
        uv = [[0, 0], [1, 0], [1, 1], [0, 1]] if mat in QUAD_MATERIALS else None
        self.tri_mesh(mat, [p0, p1, p2, p3], [[0, 1, 2], [0, 2, 3]], uv)

    def box_pts(self, mat, c):
        """c : 8 coins, ordre (s0 h0 d0, s1 h0 d0, s1 h1 d0, s0 h1 d0, puis d1)."""
        f = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
             [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]]
        self.tri_mesh(mat, c, f)

    def scene(self):
        sc = trimesh.Scene()
        for mat in self.v:
            v = np.vstack(self.v[mat])
            m = trimesh.Trimesh(v, np.arange(len(v)).reshape(-1, 3), process=False)
            rgb, rough = MATERIALS[mat]
            m.visual = trimesh.visual.TextureVisuals(uv=np.vstack(self.uv[mat]), material=PBRMaterial(
                name=mat, baseColorFactor=rgb + [255], roughnessFactor=rough, metallicFactor=0.0,
                doubleSided=True))
            sc.add_geometry(m, geom_name=mat, node_name=mat)
        return sc

    def triangles(self):
        return sum(sum(len(v) for v in vl) for vl in self.v.values()) // 3


# ------------------------------------------------------------------ repère façade
class Facade:
    """Repère d'un mur : s le long du mur, h vers le haut, d vers l'extérieur (mètres)."""

    def __init__(self, a, b, ground):
        a, b = np.asarray(a, float), np.asarray(b, float)
        self.a, self.L = a, float(np.linalg.norm(b - a))
        self.u = (b - a) / self.L
        self.nrm = np.array([self.u[1], -self.u[0]])  # extérieur pour un polygone CCW
        self.g = ground

    def p(self, s, h, d=0.0):
        q = self.a + self.u * s + self.nrm * d
        return [q[0], self.g + h, -q[1]]  # plan (x, nord) -> jeu (x, haut, sud)

    def quad(self, B, mat, s0, s1, h0, h1, d):
        B.quad(mat, self.p(s0, h0, d), self.p(s1, h0, d), self.p(s1, h1, d), self.p(s0, h1, d))

    def box(self, B, mat, s0, s1, h0, h1, d0, d1):
        B.box_pts(mat, [self.p(s0, h0, d0), self.p(s1, h0, d0), self.p(s1, h1, d0), self.p(s0, h1, d0),
                        self.p(s0, h0, d1), self.p(s1, h0, d1), self.p(s1, h1, d1), self.p(s0, h1, d1)])

    def azimuth(self):
        return (math.degrees(math.atan2(self.nrm[0], self.nrm[1])) + 360) % 360


def plan_to_game(x, y, h):
    return [x, h, -y]


# ------------------------------------------------------------------ éléments
def window(B, F, s, w, h0, hh, shutters, rng, recess=0.0):
    """Fenêtre : vitre légèrement en saillie (simule l'embrasure), appui, volets."""
    F.quad(B, "vitre", s - w / 2, s + w / 2, h0, h0 + hh, 0.02)
    F.box(B, "corniche", s - w / 2 - 0.08, s + w / 2 + 0.08, h0 - 0.12, h0, 0.0, 0.12)
    if shutters:
        state = rng.random()
        if state < 0.25:  # volets fermés
            F.quad(B, shutters, s - w / 2, s + w / 2, h0, h0 + hh, 0.04)
        elif state < 0.85:  # volets ouverts contre le mur
            F.quad(B, shutters, s - w, s - w / 2 - 0.02, h0, h0 + hh, 0.03)
            F.quad(B, shutters, s + w / 2 + 0.02, s + w, h0, h0 + hh, 0.03)


def balcony(B, F, s0, s1, h, depth=0.7, rail=1.0):
    F.box(B, "corniche", s0, s1, h - 0.15, h, 0.0, depth)
    F.quad(B, "fer_forge", s0, s1, h, h + rail, depth)          # garde-corps avant
    B.quad("fer_forge", F.p(s0, h, 0), F.p(s0, h, depth), F.p(s0, h + rail, depth), F.p(s0, h + rail, 0))
    B.quad("fer_forge", F.p(s1, h, depth), F.p(s1, h, 0), F.p(s1, h + rail, 0), F.p(s1, h + rail, depth))


def arcade(B, F, s, w, h):
    """Arcade de rez-de-chaussée : ouverture sombre et arc en plein cintre simplifié."""
    F.quad(B, "vitre_boutique", s - w / 2, s + w / 2, 0.0, h - w / 2, 0.03)
    n = 6
    for k in range(n):  # demi-cercle en éventail
        a0, a1 = math.pi * k / n, math.pi * (k + 1) / n
        c = (s, h - w / 2)
        p0 = F.p(c[0], c[1], 0.03)
        p1 = F.p(c[0] + math.cos(a0) * w / 2, c[1] + math.sin(a0) * w / 2, 0.03)
        p2 = F.p(c[0] + math.cos(a1) * w / 2, c[1] + math.sin(a1) * w / 2, 0.03)
        B.tri_mesh("vitre_boutique", [p0, p1, p2], [[0, 1, 2]])


def shopfront(B, F, s0, s1, h, rng):
    F.quad(B, "vitre_boutique", s0 + 0.2, s1 - 0.2, 0.0, h - 0.6, 0.03)
    F.box(B, "porte_garage" if rng.random() < 0.4 else "metal_gris", s0 + 0.2, s1 - 0.2,
          h - 0.6, h - 0.3, 0.0, 0.15)  # rideau métallique enroulé
    if rng.random() < 0.45:  # store
        mat = "store" if rng.random() < 0.6 else "store_vert"
        B.quad(mat, F.p(s0 + 0.2, h - 0.35, 0.0), F.p(s1 - 0.2, h - 0.35, 0.0),
               F.p(s1 - 0.2, h - 0.9, 1.2), F.p(s0 + 0.2, h - 0.9, 1.2))


def door(B, F, s, w, h, mat):
    F.quad(B, mat, s - w / 2, s + w / 2, 0.0, h, 0.03)
    F.box(B, "corniche", s - w / 2 - 0.15, s + w / 2 + 0.15, h, h + 0.2, 0.0, 0.1)


def ac_unit(B, F, s, h):
    F.box(B, "metal_blanc", s - 0.4, s + 0.4, h, h + 0.55, 0.0, 0.3)


def roof_flat(B, poly, ground, H, mat="toit_terrasse", parapet=0.8, wall="mur_blanc"):
    tri_v, tri_f = trimesh.creation.triangulate_polygon(poly, engine="earcut")
    B.tri_mesh(mat, [plan_to_game(x, y, ground + H) for x, y in tri_v], tri_f[:, ::-1])
    if parapet > 0:
        coords = list(poly.exterior.coords)
        for a, b in zip(coords[:-1], coords[1:]):
            if math.dist(a, b) < 0.3:
                continue
            F = Facade(a, b, ground)
            F.box(B, wall, 0.0, F.L, H, H + parapet, -0.25, 0.0)


def roof_hip(B, poly, ground, H, mat="tuile", pitch=0.45):
    """Toit à quatre pans sur le rectangle minimal de l'emprise."""
    r = poly.minimum_rotated_rectangle
    c = list(r.exterior.coords)[:4]
    e0, e1 = math.dist(c[0], c[1]), math.dist(c[1], c[2])
    if e0 < e1:
        c = c[1:] + c[:1]
        e0, e1 = e1, e0
    c = [np.array(p) for p in c]
    mid_a = (c[0] + c[3]) / 2
    mid_b = (c[1] + c[2]) / 2
    axis = (mid_b - mid_a) / max(np.linalg.norm(mid_b - mid_a), 1e-6)
    ridge_h = e1 / 2 * pitch
    r0 = mid_a + axis * (e1 / 2)
    r1 = mid_b - axis * (e1 / 2)
    if np.linalg.norm(mid_b - mid_a) <= e1:
        r0 = r1 = (mid_a + mid_b) / 2
    top = H + ridge_h
    P = lambda p, h: plan_to_game(p[0], p[1], ground + h)
    B.tri_mesh(mat, [P(c[0], H), P(c[1], H), P(r1, top), P(r0, top)], [[0, 1, 2], [0, 2, 3]])
    B.tri_mesh(mat, [P(c[2], H), P(c[3], H), P(r0, top), P(r1, top)], [[0, 1, 2], [0, 2, 3]])
    B.tri_mesh(mat, [P(c[1], H), P(c[2], H), P(r1, top)], [[0, 1, 2]])
    B.tri_mesh(mat, [P(c[3], H), P(c[0], H), P(r0, top)], [[0, 1, 2]])


def cylinder(B, mat, x, y, z0, r, h, seg=8):
    vs, fs = [], []
    for k in range(seg):
        a = 2 * math.pi * k / seg
        vs += [plan_to_game(x + r * math.cos(a), y + r * math.sin(a), z0),
               plan_to_game(x + r * math.cos(a), y + r * math.sin(a), z0 + h)]
    for k in range(seg):
        i, j = 2 * k, 2 * ((k + 1) % seg)
        fs += [[i, j, j + 1], [i, j + 1, i + 1]]
    top = len(vs)
    vs.append(plan_to_game(x, y, z0 + h))
    for k in range(seg):
        fs.append([2 * k + 1, 2 * ((k + 1) % seg) + 1, top])
    B.tri_mesh(mat, vs, fs)


def dish(B, x, y, z, az, r=0.45):
    """Antenne parabolique : disque incliné tourné vers le sud-sud-est (satellites)."""
    seg = 8
    c = np.array([x, y, z + 1.0])
    d = np.array([math.sin(math.radians(az)), math.cos(math.radians(az)), 0.6])
    d /= np.linalg.norm(d)
    u = np.cross(d, [0, 0, 1.0]); u /= np.linalg.norm(u)
    v = np.cross(d, u)
    pts = [c] + [c + r * (math.cos(2 * math.pi * k / seg) * u + math.sin(2 * math.pi * k / seg) * v)
                 for k in range(seg)]
    B.tri_mesh("metal_blanc", [plan_to_game(p[0], p[1], p[2]) for p in pts],
               [[0, 1 + k, 1 + (k + 1) % seg] for k in range(seg)])
    cylinder(B, "metal_gris", x, y, z, 0.04, 1.0, seg=4)


def rooftop_clutter(B, poly, ground, H, rng, dishes=0.6, tanks=0.5, rebar=0.0):
    if poly.area < 25:
        return
    minx, miny, maxx, maxy = poly.bounds
    inner = poly.buffer(-1.0)
    if inner.is_empty:
        return

    def rand_pt():
        for _ in range(12):
            p = Point(rng.uniform(minx, maxx), rng.uniform(miny, maxy))
            if inner.contains(p):
                return p
        return None

    for _ in range(1 + int(poly.area / 150)):
        if rng.random() < dishes and (p := rand_pt()):
            dish(B, p.x, p.y, ground + H, rng.uniform(150, 200))
        if rng.random() < tanks and (p := rand_pt()):
            if rng.random() < 0.5:
                cylinder(B, rng.choice(["metal_blanc", "metal_gris", "volet_bleu"]), p.x, p.y,
                         ground + H, 0.55, 1.4)
            else:
                F = Facade((p.x, p.y), (p.x + 1.2, p.y), ground)
                F.box(B, "metal_blanc", 0, 1.2, H, H + 1.0, -1.0, 0)
    if rebar > 0 and rng.random() < rebar:  # fers à béton en attente (étage à venir)
        coords = list(poly.exterior.coords)[:-1]
        for x, y in coords:
            q = Point(x, y)
            cx, cy = poly.centroid.x, poly.centroid.y
            k = 0.4 / max(math.dist((x, y), (cx, cy)), 0.4)
            px, py = x + (cx - x) * k, y + (cy - y) * k
            cylinder(B, "fer_beton", px, py, ground + H, 0.12, 1.2, seg=4)


# ------------------------------------------------------------------ styles
STYLES = {
    # Styles affinés d'après des photos de rues d'Alger regardées sur Google Images (30/12/2026),
    # à l'œil, rien copié : voir docs/facades.md, « Observations ».
    "centre_colonial": dict(walls=["mur_blanc"] * 9 + ["mur_creme"], bay=3.0, win=(1.2, 2.3),
                            shutters=["volet_bleu"] * 9 + ["volet_vert"], gf=4.6, balcony=0.9,
                            cornice=True, shops=0.75, arcade=0.35, parapet=0.9, dishes=0.5, tanks=0.3,
                            attic=0.5, shop_awning="store_vert"),
    "casbah": dict(walls=["mur_chaux"] * 6 + ["mur_creme", "mur_ocre"], bay=3.2, win=(0.6, 0.8),
                   shutters=None, gf=3.0, balcony=0.0, cornice=False, shops=0.1, arcade=0.0,
                   win_prob=0.3, parapet=0.6, dishes=0.3, tanks=0.2,
                   doors=["porte_bleue", "porte_verte", "porte_bois"], overhang=0.6, plinth=0.3),
    "immeuble": dict(walls=["mur_blanc"] * 6 + ["mur_creme", "mur_beige"], bay=3.2,
                     win=(1.3, 1.4), shutters=["volet_bleu"] * 4 + ["volet_brun", None], gf=3.6,
                     balcony=0.25, cornice=False, shops=0.5, arcade=0.0, parapet=0.9, ac=0.25,
                     dishes=0.9, tanks=0.6),
    "grand_ensemble": dict(walls=["mur_beige", "mur_creme", "mur_blanc", "mur_ocre"], bay=3.0,
                           win=(1.2, 1.3), shutters=[None], gf=3.0, balcony=0.0, loggia=0.35,
                           band=["bandeau_bleu", "bandeau_rouge", None], cornice=False, shops=0.15,
                           arcade=0.0, parapet=1.0, ac=0.2, dishes=1.0, tanks=0.4,
                           vbands=0.55, vband_colors=["bandeau_jaune", "bandeau_bordeaux", "bandeau_vert",
                                                      "bandeau_jaune", "mur_ocre"]),
    "maison": dict(walls=["mur_blanc", "mur_creme", "mur_jaune", "mur_rose", "mur_beige"], bay=3.5,
                   win=(1.1, 1.2), shutters=["volet_bleu", "volet_brun", "volet_vert", None], gf=3.2,
                   balcony=0.2, cornice=False, shops=0.15, arcade=0.0, parapet=0.9, ac=0.15,
                   unfinished=0.35, dishes=0.8, tanks=0.7, raw_brick=0.3,
                   doors=["porte_garage", "porte_bois", "metal_gris"]),
    "villa": dict(walls=["mur_blanc", "mur_creme"], bay=3.5, win=(1.2, 1.4), shutters=["volet_vert", "volet_bleu"],
                  gf=3.2, balcony=0.15, cornice=True, shops=0.0, arcade=0.0, roof="hip", parapet=0,
                  dishes=0.4, tanks=0.2, doors=["porte_bois"], modern=0.4, arcade_villa=0.3),
    "industriel": dict(walls=["bardage", "mur_gris", "beton"], bay=8.0, win=(3.0, 1.0), shutters=None,
                       gf=6.0, balcony=0.0, cornice=False, shops=0.0, arcade=0.0, win_prob=0.4,
                       win_h0=3.8, parapet=0.4, dishes=0.1, tanks=0.2, roof_mat="metal_gris",
                       doors=["porte_garage"], door_size=(4.0, 4.5)),
    "equipement": dict(walls=["mur_blanc", "mur_creme", "beton_clair"], bay=3.6, win=(2.0, 1.8),
                       shutters=None, gf=4.0, balcony=0.0, cornice=True, shops=0.0, arcade=0.0,
                       parapet=1.0, dishes=0.2, tanks=0.3, doors=["vitre_boutique"], door_size=(2.4, 2.8)),
    "petit_bati": dict(walls=["mur_blanc", "mur_beige", "mur_gris", "brique"], bay=3.0, win=(0.8, 0.8),
                       shutters=None, gf=2.8, balcony=0.0, cornice=False, shops=0.0, arcade=0.0,
                       win_prob=0.3, parapet=0.3, dishes=0.2, tanks=0.2),
}


def seed_of(bid):
    return int(hashlib.md5(bid.encode()).hexdigest()[:8], 16)


def build_one(B, b, poly, neighbours, tree, rng):
    st = dict(STYLES.get(b["type"], STYLES["immeuble"]))
    st.update(PROFILS.get(b.get("profil") or "", {}).get(b["type"], {}))
    if rng.random() < st.get("modern", 0):
        # villa contemporaine : cube blanc, grandes baies, toit-terrasse, pas de volets
        st.update(walls=["mur_blanc"], win=(2.6, 2.0), shutters=None, cornice=False, roof=None, parapet=1.0)
    elif rng.random() < st.get("arcade_villa", 0):
        st.update(arcade=0.8)  # villa néo-mauresque à arcades
    raw = rng.random() < st.get("raw_brick", 0)  # maison de banlieue en brique nue sur ossature béton
    if raw:
        st.update(walls=["brique"], shutters=[None], unfinished=0.6, shops=0.0, balcony=0.1)
    ground, N = b["ground_y"], max(1, b["floors"])
    H = max(b["height_m"], 2.6)
    gf = min(st["gf"], H)
    up = (H - gf) / (N - 1) if N > 1 else 0
    wall = rng.choice(st["walls"])
    shutters = rng.choice(st["shutters"]) if st["shutters"] else None
    unfinished = N >= 2 and rng.random() < st.get("unfinished", 0)
    vb_color = rng.choice(st["vband_colors"]) if rng.random() < st.get("vbands", 0) else None
    vb_phase = rng.randrange(3)
    street_az = b.get("facade_azimuth")
    base = ground - 3.0  # les murs descendent sous le sol (terrain en pente)

    coords = list(poly.exterior.coords)
    for a, c in zip(coords[:-1], coords[1:]):
        F = Facade(a, c, ground)
        if F.L < 0.3:
            continue
        # mur principal (deux bandes si le dernier étage est en brique)
        top_mat_h = H - up if unfinished else H
        F.quad(B, wall, 0, F.L, base - ground, top_mat_h, 0.0)
        if unfinished:
            F.quad(B, "brique", 0, F.L, top_mat_h, H, 0.0)
        if raw:
            # ossature béton visible : poteaux d'angle et dalles à chaque étage
            F.box(B, "beton", 0, 0.3, base - ground, H, 0.0, 0.04)
            F.box(B, "beton", F.L - 0.3, F.L, base - ground, H, 0.0, 0.04)
            for fl in range(1, N + 1):
                hh = min(gf + (fl - 1) * up, H)
                F.box(B, "beton", 0, F.L, hh - 0.25, hh, 0.0, 0.04)
        if st.get("plinth") and rng.random() < st["plinth"]:
            F.quad(B, rng.choice(["mur_ocre", "bandeau_rouge", "bandeau_bleu"]), 0, F.L, base - ground, 1.2, 0.01)
        # mur mitoyen : pas d'ouverture
        mid = F.a + F.u * (F.L / 2) + F.nrm * 0.8
        party = any(neighbours[j].contains(Point(mid)) for j in tree.query(Point(mid)))
        if party or F.L < 2.2:
            continue
        on_street = street_az is not None and abs(((F.azimuth() - street_az) + 180) % 360 - 180) < 50
        nb = max(1, int(F.L / st["bay"]))
        bay = F.L / nb
        if vb_color and F.L > 8 and N >= 4:
            # bandes verticales de couleur des cités récentes (AADL) : une travée sur trois
            for k in range(vb_phase, nb, 3):
                F.quad(B, vb_color, k * bay, (k + 1) * bay, gf, H, 0.012)
        ww, wh = st["win"]
        ww = min(ww, bay * 0.7)
        # rez-de-chaussée
        shop_row = on_street and rng.random() < st["shops"]
        arc_row = on_street and rng.random() < st["arcade"]
        door_k = rng.randrange(nb) if on_street else -1
        for k in range(nb):
            s = (k + 0.5) * bay
            if k == door_k and st.get("doors"):
                dw, dh = st.get("door_size", (1.1, 2.3))
                door(B, F, s, min(dw, bay * 0.8), min(dh, gf - 0.3), rng.choice(st["doors"]))
            elif arc_row:
                arcade(B, F, s, bay * 0.7, gf - 0.3)
            elif shop_row:
                shopfront(B, F, s - bay / 2, s + bay / 2, gf - 0.2, rng)
            elif raw and on_street and rng.random() < 0.6:
                door(B, F, s, min(2.8, bay * 0.85), min(2.7, gf - 0.3), "porte_garage")  # rideau de local
            elif rng.random() < st.get("win_prob", 0.8):
                window(B, F, s, ww, st.get("win_h0", 1.0), min(wh, gf - 1.4), shutters, rng)
        if st["cornice"] and N > 1:
            F.box(B, "corniche", 0, F.L, gf - 0.25, gf, 0.0, 0.3)
        # étages
        for fl in range(1, N):
            h0 = gf + (fl - 1) * up
            finished_floor = not (unfinished and fl == N - 1)
            filled_balcony = st["balcony"] > 0 and rng.random() < st["balcony"] and finished_floor
            loggia_floor = st.get("loggia", 0)
            for k in range(nb):
                s = (k + 0.5) * bay
                if not finished_floor:
                    if rng.random() < 0.5:
                        F.quad(B, "vitre", s - ww / 2, s + ww / 2, h0 + 0.9, h0 + 0.9 + wh, 0.02)
                    continue
                if rng.random() > st.get("win_prob", 0.92):
                    continue
                if loggia_floor and rng.random() < loggia_floor:
                    F.quad(B, "vitre", s - bay * 0.42, s + bay * 0.42, h0 + 0.1, h0 + up - 0.3, 0.02)
                    F.box(B, wall, s - bay * 0.45, s + bay * 0.45, h0, h0 + 1.05, 0.0, 0.25)
                    continue
                if b["type"] == "centre_colonial":
                    window(B, F, s, ww, h0 + 0.15, min(wh, up - 0.6), shutters, rng)
                else:
                    window(B, F, s, ww, h0 + 0.9, min(wh, up - 1.2), shutters, rng)
                if st.get("ac") and rng.random() < st["ac"]:
                    ac_unit(B, F, s + ww / 2 + 0.6, h0 + 0.4)
            if filled_balcony:
                if b["type"] == "centre_colonial" and (fl == 1 or rng.random() < 0.5):
                    balcony(B, F, 0.3, F.L - 0.3, h0 + 0.15, depth=0.8)  # balcon filant
                else:
                    for k in range(nb):
                        s = (k + 0.5) * bay
                        if rng.random() < 0.6:
                            balcony(B, F, s - ww / 2 - 0.3, s + ww / 2 + 0.3, h0 + 0.15, depth=0.6)
            if st["cornice"] and fl == N - 1:
                F.box(B, "corniche", 0, F.L, H - 0.35, H, 0.0, 0.45)
        if st.get("overhang") and on_street and N >= 2 and F.L > 3 and rng.random() < st["overhang"]:
            # encorbellement de la Casbah : étage en saillie sur rondins de bois
            h0 = H - up if N > 1 else gf
            s0, s1 = F.L * 0.15, F.L * 0.85
            F.box(B, wall, s0, s1, h0, H, 0.0, 0.7)
            for x in np.arange(s0 + 0.2, s1 - 0.1, 0.6):
                F.box(B, "porte_bois", x, x + 0.12, h0 - 0.45, h0, 0.0, 0.65)
            if rng.random() < 0.6:
                F.quad(B, "vitre", (s0 + s1) / 2 - 0.35, (s0 + s1) / 2 + 0.35, h0 + 0.9, h0 + 1.6, 0.72)
        band = rng.choice(st["band"]) if st.get("band") else None
        if band:
            F.box(B, band, 0, F.L, H - 0.6, H, 0.0, 0.05)
    # toit
    if st.get("roof") == "hip" and poly.area < 600:
        roof_flat(B, poly, ground, H, parapet=0)
        roof_hip(B, poly, ground, H)
    elif st.get("attic") and N >= 5 and rng.random() < st["attic"] and poly.buffer(-1.5).area > 30:
        # attique en retrait sous toit de zinc (immeubles haussmanniens du centre)
        inner = poly.buffer(-1.5, join_style=2)
        if inner.geom_type == "Polygon":
            roof_flat(B, poly, ground, H, parapet=0.9, wall=wall)
            roof_flat(B, inner, ground, H, parapet=2.8, wall="zinc")
            roof_flat(B, inner, ground, H + 2.8, mat="zinc", parapet=0)
        else:
            roof_flat(B, poly, ground, H, parapet=st["parapet"], wall=wall)
    else:
        roof_flat(B, poly, ground, H, mat=st.get("roof_mat", "toit_terrasse"),
                  parapet=st["parapet"], wall="brique" if unfinished else wall)
        rooftop_clutter(B, poly, ground, H + st["parapet"] * 0, rng, dishes=st["dishes"],
                        tanks=st["tanks"], rebar=1.0 if (unfinished or raw) else 0.0)


def footprint_plan(b):
    """Emprise du jeu (x, z) -> plan (x, nord), orientée dans le sens trigonométrique."""
    p = Polygon([(x, -z) for x, z in b["footprint_xz"]])
    if not p.is_valid:
        p = p.buffer(0)
    if p.geom_type != "Polygon" or p.area < 4:
        return None
    return orient(p.simplify(0.25), 1.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--buildings", default="data/processed/buildings_game.json.gz")
    ap.add_argument("--out", default="data/processed/facades")
    ap.add_argument("--tile", type=float, default=250.0)
    ap.add_argument("--tiles", default=None, help="dalles à générer, séparées par des virgules : --tiles=0_5,-1_5")
    ap.add_argument("--around", nargs=3, type=float, default=None, metavar=("X", "Z", "R"),
                    help="seulement les bâtiments à moins de R m du point (x, z) jeu, en un seul fichier")
    ap.add_argument("--exclude", default="config/landmarks.json",
                    help="bâtiments repères modélisés à part (leurs emprises sont sautées)")
    args = ap.parse_args()

    opener = gzip.open if args.buildings.endswith(".gz") else open
    with opener(args.buildings, "rt", encoding="utf-8") as f:
        data = json.load(f)
    skip = set()
    if args.exclude and pathlib.Path(args.exclude).exists():
        lm = json.load(open(args.exclude, encoding="utf-8"))
        skip = {i for l in lm["landmarks"] for i in l.get("replace_building_ids", [])}

    tiles = defaultdict(list)
    for b in data["buildings"]:
        if b["id"] in skip:
            continue
        x, z = np.mean(b["footprint_xz"], axis=0)
        if args.around:
            if math.dist((x, z), args.around[:2]) <= args.around[2]:
                tiles["ilot"].append(b)
            continue
        tiles[f"{int(np.floor(x / args.tile))}_{int(np.floor(z / args.tile))}"].append(b)
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    keys = ["ilot"] if args.around else (args.tiles.split(",") if args.tiles else sorted(tiles))
    total_b = total_t = 0
    for key in keys:
        bs = tiles.get(key, [])
        polys = [footprint_plan(b) for b in bs]
        keep = [(b, p) for b, p in zip(bs, polys) if p is not None]
        if not keep:
            continue
        geoms = [p for _, p in keep]
        tree = STRtree(geoms)
        B = Builder()
        for i, (b, p) in enumerate(keep):
            rng = random.Random(seed_of(b["id"]))
            # voisins : on exclut le bâtiment lui-même en testant hors de son emprise
            build_one(B, b, p, _NeighbourView(geoms, i), tree, rng)
        B.scene().export(out / f"tile_{key}.glb")
        total_b += len(keep)
        total_t += B.triangles()
    print(f"{total_b} bâtiments, {total_t:,} triangles, {len(keys)} dalle(s) -> {out}")


class _NeighbourView:
    """Accès aux emprises voisines en ignorant celle du bâtiment courant."""

    def __init__(self, geoms, self_idx):
        self.g, self.i = geoms, self_idx

    def __getitem__(self, j):
        return Polygon() if j == self.i else self.g[j]


if __name__ == "__main__":
    main()
