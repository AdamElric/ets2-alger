"""Modèles 3D des arbres d'Alger, faits par code (aucune image ni modèle tiers) :
pin d'Alep, eucalyptus, palmier Washingtonia, palmier des Canaries (Phoenix), ficus.

Chaque espèce a plusieurs variantes (silhouettes différentes) et deux niveaux de détail :
LOD0 (tronc 8 côtés, branches, touffes de feuillage en plans croisés) et LOD1 (tronc 5 côtés,
moitié moins de touffes). Le feuillage est fait de plans croisés à texture détourée
(transparence binaire, « alpha test »), comme les arbres du jeu ; chaque plan est doublé
pour être visible des deux côtés.

Origine du modèle : pied du tronc, Y vers le haut (repère glTF et ETS2), 1 unité = 1 m.
Hauteur nominale : variante v d'une espèce = bas de sa fourchette + (v + 0,5) / n x écart ;
le générateur de carte met chaque arbre à sa hauteur par un facteur d'échelle.

Usage :
    python scripts/18_tree_models.py [--out data/processed/nature/arbres] [--tex data/processed/nature/textures]
Sorties : <out>/<modele><n>_lod<k>.glb (jeton ETS2 = <modele><n>, ex. alg_pin0), <out>/modeles.json ; textures PNG dans <tex>
"""
import argparse
import json
import math
import pathlib

import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageFilter

TEX = 512


# ------------------------------------------------------------------------- textures
def _noise(rng, size, scales=(4, 16, 64), weights=(0.5, 0.3, 0.2)):
    acc = np.zeros((size, size))
    for s, w in zip(scales, weights):
        small = rng.uniform(size=(s, s))
        acc += w * np.array(Image.fromarray((small * 255).astype("uint8")).resize((size, size), Image.BICUBIC)) / 255
    return acc


def bark(rng, base, dark, stripes=0.0, patches=0.0, diamonds=False):
    n = _noise(rng, TEX)
    y = np.linspace(0, 1, TEX)[:, None]
    x = np.linspace(0, 1, TEX)[None, :]
    if stripes:  # fissures verticales (pin)
        n = n * 0.6 + 0.4 * (0.5 + 0.5 * np.sin(2 * np.pi * (x * 14 + 0.15 * _noise(rng, TEX, (8,), (1,)) * 6)))
    if patches:  # écorce qui pèle par plaques (eucalyptus)
        p = _noise(rng, TEX, (6, 20), (0.7, 0.3))
        n = np.where(p > 0.55, 0.95, n * 0.6)
    if diamonds:  # cicatrices des palmes (Phoenix)
        u, v = (x * 6) % 1, (y * 9 + np.floor(x * 6) * 0.5) % 1
        d = np.abs(u - 0.5) + np.abs(v - 0.5)
        n = n * 0.5 + 0.5 * (d < 0.42)
    base, dark = np.array(base, float), np.array(dark, float)
    rgb = dark[None, None] + (base - dark)[None, None] * n[..., None]
    return Image.fromarray(np.clip(rgb, 0, 255).astype("uint8"), "RGB").convert("RGBA")


def foliage(rng, kind):
    img = Image.new("RGBA", (TEX, TEX), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if kind == "aiguilles":       # pin d'Alep : touffes d'aiguilles fines vert-gris
        cols = [(62, 82, 52), (78, 98, 60), (52, 70, 46), (92, 110, 70)]
        for _ in range(140):
            cx, cy = rng.normal(TEX / 2, TEX / 5, 2)
            r = rng.uniform(20, 55)
            col = cols[rng.integers(len(cols))]
            for _ in range(45):
                a = rng.uniform(0, 2 * np.pi)
                rr = r * rng.uniform(0.5, 1)
                d.line([(cx, cy), (cx + rr * np.cos(a), cy + rr * np.sin(a))], fill=col + (255,), width=2)
    elif kind in ("eucalyptus", "ficus"):
        if kind == "eucalyptus":   # feuilles lancéolées pendantes, vert bleuté
            cols = [(110, 132, 105), (95, 120, 92), (128, 146, 112), (84, 104, 82)]
            n, L, W = 900, (26, 46), (5, 9)
        else:                      # ficus : petites feuilles vernissées, feuillage dense
            cols = [(38, 78, 36), (48, 92, 42), (30, 64, 30), (62, 108, 50)]
            n, L, W = 2600, (12, 20), (6, 10)
        for _ in range(n):
            cx, cy = rng.normal(TEX / 2, TEX / 4.2, 2)
            if (cx - TEX / 2) ** 2 + (cy - TEX / 2) ** 2 > (TEX * 0.47) ** 2:
                continue
            ang = rng.uniform(-0.5, 0.5) + (np.pi / 2 if kind == "eucalyptus" else rng.uniform(0, np.pi))
            l, w = rng.uniform(*L), rng.uniform(*W)
            pts = [(cx + l * np.cos(ang) * t - w * np.sin(ang) * s * math.sin(math.pi * t),
                    cy + l * np.sin(ang) * t + w * np.cos(ang) * s * math.sin(math.pi * t))
                   for s in (1, -1) for t in (np.linspace(0, 1, 7) if s == 1 else np.linspace(1, 0, 7))]
            col = np.array(cols[rng.integers(len(cols))]) * rng.uniform(0.85, 1.15)
            d.polygon(pts, fill=tuple(np.clip(col, 0, 255).astype(int)) + (255,))
    elif kind in ("palme_eventail", "palme_seche"):   # Washingtonia : feuille en éventail
        col = (88, 118, 56) if kind == "palme_eventail" else (132, 104, 70)
        cx, cy = TEX / 2, TEX * 0.95
        for k in range(46):
            a = np.pi * (0.06 + 0.88 * k / 45)
            r = TEX * rng.uniform(0.78, 0.9)
            a2 = a + 0.06
            tip = (cx + r * np.cos(a), cy - r * np.sin(a))
            tip2 = (cx + r * 0.97 * np.cos(a2), cy - r * 0.97 * np.sin(a2))
            c = np.array(col) * rng.uniform(0.85, 1.12)
            d.polygon([(cx, cy), tip, tip2], fill=tuple(np.clip(c, 0, 255).astype(int)) + (255,))
            if kind == "palme_seche" or rng.uniform() < 0.5:   # pointes effilochées
                d.line([tip, (tip[0] + rng.normal(0, 8), tip[1] + rng.uniform(8, 30))],
                       fill=tuple(np.clip(c * 0.9, 0, 255).astype(int)) + (255,), width=2)
    elif kind == "palme_pennee":     # Phoenix : rachis central et folioles des deux côtés
        col = (70, 108, 46)
        d.line([(TEX / 2, TEX), (TEX / 2, 0)], fill=(150, 140, 70, 255), width=6)
        for y in np.arange(TEX * 0.98, 6, -6):
            t = 1 - y / TEX
            L = TEX * 0.46 * math.sin(math.pi * min(1, 0.15 + t * 0.95)) + 8
            for s in (1, -1):
                c = np.array(col) * rng.uniform(0.85, 1.15)
                end = (TEX / 2 + s * L, y - L * 0.55)
                d.line([(TEX / 2, y), end], fill=tuple(np.clip(c, 0, 255).astype(int)) + (255,), width=6)
    img = img.filter(ImageFilter.SMOOTH)
    a = np.array(img)
    a[..., 3] = np.where(a[..., 3] > 110, 255, 0)  # transparence binaire (alpha test)
    return Image.fromarray(a, "RGBA")


TEXTURES = {
    "ecorce_pin": lambda r: bark(r, (128, 104, 84), (58, 44, 36), stripes=1),
    "ecorce_eucalyptus": lambda r: bark(r, (214, 206, 186), (126, 118, 102), patches=1),
    "ecorce_ficus": lambda r: bark(r, (150, 148, 140), (96, 94, 88)),
    "stipe_washingtonia": lambda r: bark(r, (150, 128, 100), (84, 70, 56), stripes=1),
    "stipe_phoenix": lambda r: bark(r, (148, 120, 82), (82, 64, 44), diamonds=True),
    "feuillage_pin": lambda r: foliage(r, "aiguilles"),
    "feuillage_eucalyptus": lambda r: foliage(r, "eucalyptus"),
    "feuillage_ficus": lambda r: foliage(r, "ficus"),
    "palme_washingtonia": lambda r: foliage(r, "palme_eventail"),
    "palme_seche": lambda r: foliage(r, "palme_seche"),
    "palme_phoenix": lambda r: foliage(r, "palme_pennee"),
}


# ------------------------------------------------------------------------- géométrie
class Builder:
    """Accumule des triangles par matériau."""

    def __init__(self):
        self.parts = {}

    def add(self, mat, v, f, uv):
        p = self.parts.setdefault(mat, [[], [], [], 0])
        p[0].append(np.asarray(v, float))
        p[1].append(np.asarray(f, int) + p[3])
        p[2].append(np.asarray(uv, float))
        p[3] += len(v)

    def tube(self, mat, path, radii, sides=8, uv_scale=1.5):
        path = np.asarray(path, float)
        verts, uvs, faces = [], [], []
        acc = 0.0
        for i, (c, r) in enumerate(zip(path, radii)):
            t = path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]
            t /= np.linalg.norm(t) + 1e-9
            a = np.array([1.0, 0, 0]) if abs(t[0]) < 0.9 else np.array([0, 0, 1.0])
            n1 = np.cross(t, a)
            n1 /= np.linalg.norm(n1)
            n2 = np.cross(t, n1)
            if i:
                acc += np.linalg.norm(path[i] - path[i - 1])
            for k in range(sides + 1):
                ang = 2 * np.pi * k / sides
                verts.append(c + r * (np.cos(ang) * n1 + np.sin(ang) * n2))
                uvs.append([k / sides * max(1, round(2 * np.pi * r / uv_scale * 2)) / 2, acc / uv_scale])
        for i in range(len(path) - 1):
            for k in range(sides):
                a0 = i * (sides + 1) + k
                b0 = a0 + sides + 1
                faces += [[a0, b0, a0 + 1], [a0 + 1, b0, b0 + 1]]
        self.add(mat, verts, faces, uvs)

    def card(self, mat, center, right, up, uv=(0, 0, 1, 1)):
        c, r, u = map(np.asarray, (center, right, up))
        v = [c - r - u, c + r - u, c + r + u, c - r + u]
        u0, v0, u1, v1 = uv
        t = [[u0, v1], [u1, v1], [u1, v0], [u0, v0]]
        # recto et verso (les shaders SCS n'affichent qu'une face)
        self.add(mat, v + v, [[0, 1, 2], [0, 2, 3], [6, 5, 4], [7, 6, 4]], t + t)

    def clump(self, mat, rng, center, radius, n=3, squash=1.0):
        """Touffe de feuillage : n plans croisés autour d'un axe un peu incliné."""
        base = rng.uniform(0, np.pi)
        for k in range(n):
            a = base + np.pi * k / n
            tilt = rng.normal(0, 0.25)
            right = radius * np.array([np.cos(a), 0, np.sin(a)])
            up = radius * squash * np.array([np.sin(tilt) * np.sin(a), np.cos(tilt), -np.sin(tilt) * np.cos(a)])
            self.card(mat, center, right, up)
        # un plan presque horizontal pour la vue de dessus
        a = rng.uniform(0, np.pi)
        self.card(mat, np.asarray(center) + [0, radius * 0.2 * squash, 0],
                  radius * np.array([np.cos(a), 0.0, np.sin(a)]),
                  radius * np.array([-np.sin(a), 0.15, np.cos(a)]))

    def frond(self, mat, start, direction, length, width, droop, segs=6, fan=False):
        """Palme : bande courbée (Phoenix) ou pétiole + éventail (Washingtonia)."""
        d = np.asarray(direction, float)
        d /= np.linalg.norm(d)
        side = np.cross(d, [0, 1, 0])
        side = side / (np.linalg.norm(side) + 1e-9)
        if fan:
            tip = np.asarray(start) + d * length * 0.45 + np.array([0, -droop * 0.3, 0])
            nrm = np.cross(side, d)
            up = d * 0.6 + nrm * 0.4 + np.array([0, 0.5, 0])
            up = up / np.linalg.norm(up) * width * 0.5
            self.tube("stipe_washingtonia", [start, tip], [0.05, 0.03], sides=4)  # pétiole
            self.card(mat, tip + up, side * width * 0.55, up)
            return
        verts, uvs, faces = [], [], []
        for i in range(segs + 1):
            t = i / segs
            p = np.asarray(start) + d * length * t + np.array([0, -droop * t * t, 0])
            w = width * (0.35 + 0.65 * math.sin(math.pi * min(1, 0.1 + t)))
            verts += [p - side * w / 2, p + side * w / 2]
            uvs += [[0, 1 - t], [1, 1 - t]]
        for i in range(segs):
            a = 2 * i
            faces += [[a, a + 1, a + 3], [a, a + 3, a + 2], [a + 3, a + 1, a], [a + 2, a + 3, a]]
        self.add(mat, verts, faces, uvs)

    def scene(self, tex_dir):
        sc = trimesh.Scene()
        for mat, (v, f, uv, _) in self.parts.items():
            img = Image.open(tex_dir / f"{mat}.png")
            alpha = mat.startswith(("feuillage", "palme"))
            m = trimesh.visual.material.PBRMaterial(
                name=mat, baseColorTexture=img, metallicFactor=0.0, roughnessFactor=0.9,
                alphaMode="MASK" if alpha else "OPAQUE", alphaCutoff=0.5 if alpha else None,
                doubleSided=False)
            mesh = trimesh.Trimesh(np.vstack(v), np.vstack(f), process=False,
                                   visual=trimesh.visual.TextureVisuals(uv=np.vstack(uv), material=m))
            sc.add_geometry(mesh, node_name=mat, geom_name=mat)
        return sc

    def stats(self):
        return sum(len(np.vstack(p[1])) for p in self.parts.values())


# ------------------------------------------------------------------------- espèces
def trunk_path(rng, h, lean=0.0, wobble=0.0, n=6):
    az = rng.uniform(0, 2 * np.pi)
    pts = []
    for i in range(n + 1):
        t = i / n
        off = lean * h * t ** 1.5 + wobble * h * math.sin(t * math.pi * 1.5 + az) * t
        pts.append([off * math.cos(az), h * t, off * math.sin(az)])
    return np.array(pts), az


def pin_alep(rng, H, lod):
    """Tronc souvent penché et tortueux, houppier irrégulier en parasol clair."""
    b = Builder()
    sides = 8 if lod == 0 else 5
    th = H * rng.uniform(0.55, 0.68)
    path, az = trunk_path(rng, th, lean=rng.uniform(0.05, 0.18), wobble=0.03)
    r0 = 0.012 * H + 0.12
    b.tube("ecorce_pin", path, np.linspace(r0 * 1.25, r0 * 0.5, len(path)), sides)
    top = path[-1]
    nb = 5 if lod == 0 else 3
    for k in range(nb):
        a = az + 2 * np.pi * k / nb + rng.normal(0, 0.3)
        L = H * rng.uniform(0.22, 0.34)
        start = path[rng.integers(len(path) - 3, len(path))]
        end = start + [L * math.cos(a), L * rng.uniform(0.2, 0.5), L * math.sin(a)]
        b.tube("ecorce_pin", [start, (start + end) / 2 + [0, 0.3, 0], end], [r0 * 0.45, r0 * 0.3, r0 * 0.15], 5)
        nc = 5 if lod == 0 else 2
        for _ in range(nc):
            c = end + rng.normal(0, H * 0.06, 3) * [1, 0.4, 1]
            b.clump("feuillage_pin", rng, c, H * rng.uniform(0.1, 0.16), n=3 if lod == 0 else 2, squash=0.6)
    for _ in range(4 if lod == 0 else 2):
        b.clump("feuillage_pin", rng, top + rng.normal(0, H * 0.05, 3) * [1, 0.3, 1] + [0, H * 0.06, 0],
                H * 0.17, n=3 if lod == 0 else 2, squash=0.55)
    return b


def eucalyptus(rng, H, lod):
    """Grand tronc clair qui fourche, houppier haut, léger et retombant."""
    b = Builder()
    sides = 8 if lod == 0 else 5
    th = H * rng.uniform(0.45, 0.55)
    path, az = trunk_path(rng, th, lean=rng.uniform(0.0, 0.06), wobble=0.02)
    r0 = 0.016 * H + 0.15
    b.tube("ecorce_eucalyptus", path, np.linspace(r0 * 1.3, r0 * 0.7, len(path)), sides)
    top = path[-1]
    nf = rng.integers(2, 4)
    for k in range(nf):
        a = az + 2 * np.pi * k / nf + rng.normal(0, 0.4)
        L = H * rng.uniform(0.35, 0.5)
        mid = top + [L * 0.25 * math.cos(a), L * 0.55, L * 0.25 * math.sin(a)]
        end = top + [L * 0.45 * math.cos(a), L, L * 0.45 * math.sin(a)]
        b.tube("ecorce_eucalyptus", [top, mid, end], [r0 * 0.65, r0 * 0.45, r0 * 0.2], sides - 2)
        for _ in range(6 if lod == 0 else 3):
            t = rng.uniform(0.35, 1.0)
            c = top + (end - top) * t + rng.normal(0, H * 0.06, 3) * [1, 0.5, 1]
            b.clump("feuillage_eucalyptus", rng, c, H * rng.uniform(0.09, 0.14), n=3 if lod == 0 else 2,
                    squash=1.3)
    return b


def washingtonia(rng, H, lod):
    """Stipe très haut et fin, petite couronne d'éventails, jupe de palmes sèches."""
    b = Builder()
    sides = 8 if lod == 0 else 5
    crown_h = 0.12 * H
    th = H - crown_h * 0.4
    path, _ = trunk_path(rng, th, lean=rng.uniform(0.0, 0.05), wobble=0.01, n=8)
    r = np.linspace(0.32, 0.18, len(path))
    r[0] *= 1.4
    b.tube("stipe_washingtonia", path, r, sides, uv_scale=2.0)
    top = path[-1]
    nfr = 22 if lod == 0 else 10
    for k in range(nfr):
        a = 2 * np.pi * k / nfr + rng.normal(0, 0.15)
        elev = rng.uniform(-0.55, 0.75)
        dvec = [math.cos(a), elev, math.sin(a)]
        b.frond("palme_washingtonia", top, dvec, 3.4, 2.6, 0.9, fan=True)
    # jupe : palmes sèches pendantes
    for k in range(10 if lod == 0 else 5):
        a = 2 * np.pi * k / 10 + rng.normal(0, 0.2)
        c = top + [0.35 * math.cos(a), -crown_h * 0.6, 0.35 * math.sin(a)]
        right = 0.8 * np.array([-math.sin(a), 0, math.cos(a)])
        up = np.array([0.25 * math.cos(a), -crown_h * 0.55, 0.25 * math.sin(a)])
        b.card("palme_seche", c, right, up, uv=(0, 1, 1, 0))
    return b


def phoenix(rng, H, lod):
    """Stipe épais à cicatrices en losanges, grosse couronne de palmes pennées arquées."""
    b = Builder()
    sides = 10 if lod == 0 else 6
    th = H * 0.62
    path, _ = trunk_path(rng, th, lean=rng.uniform(0.0, 0.04), wobble=0.0, n=5)
    r = np.full(len(path), 0.45 + 0.02 * H)
    r[0] *= 1.25
    r[-1] *= 1.15
    b.tube("stipe_phoenix", path, r, sides, uv_scale=1.6)
    top = path[-1] + [0, 0.3, 0]
    nfr = 36 if lod == 0 else 16
    L = H * 0.55
    for k in range(nfr):
        a = 2 * np.pi * k / nfr + rng.normal(0, 0.1)
        elev = rng.uniform(-0.1, 1.2) if k % 3 else rng.uniform(0.8, 1.8)
        b.frond("palme_phoenix", top, [math.cos(a), elev, math.sin(a)], L * rng.uniform(0.85, 1.1),
                1.8, L * rng.uniform(0.3, 0.55), segs=6 if lod == 0 else 4)
    return b


def ficus(rng, H, lod):
    """Tronc court et massif, grand houppier dense et arrondi (taillé en ville)."""
    b = Builder()
    sides = 8 if lod == 0 else 5
    th = H * rng.uniform(0.28, 0.36)
    path, az = trunk_path(rng, th, lean=0.02, wobble=0.02, n=4)
    r0 = 0.03 * H + 0.15
    b.tube("ecorce_ficus", path, np.linspace(r0 * 1.3, r0 * 0.8, len(path)), sides)
    top = path[-1]
    for k in range(4):
        a = az + 2 * np.pi * k / 4
        end = top + [H * 0.22 * math.cos(a), H * 0.25, H * 0.22 * math.sin(a)]
        b.tube("ecorce_ficus", [top, end], [r0 * 0.5, r0 * 0.2], 5)
    R = H * rng.uniform(0.36, 0.45)            # rayon du houppier
    cy = th + (H - th) * 0.5
    n = 26 if lod == 0 else 10
    for i in range(n):  # touffes réparties sur un ellipsoïde (points de Fibonacci)
        z = 1 - 2 * (i + 0.5) / n
        rr = math.sqrt(max(0, 1 - z * z))
        phi = i * 2.39996
        p = np.array([R * rr * math.cos(phi), (H - th) * 0.5 * z, R * rr * math.sin(phi)]) * 0.8
        b.clump("feuillage_ficus", rng, [p[0], cy + p[1], p[2]], H * (0.2 if lod == 0 else 0.28),
                n=3 if lod == 0 else 2, squash=0.8)
    return b


BUILDERS = {"pin_alep": pin_alep, "eucalyptus": eucalyptus, "washingtonia": washingtonia,
            "phoenix": phoenix, "ficus": ficus}
TEX_OF = {"pin_alep": ["ecorce_pin", "feuillage_pin"],
          "eucalyptus": ["ecorce_eucalyptus", "feuillage_eucalyptus"],
          "washingtonia": ["stipe_washingtonia", "palme_washingtonia", "palme_seche"],
          "phoenix": ["stipe_phoenix", "palme_phoenix"],
          "ficus": ["ecorce_ficus", "feuillage_ficus"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/nature.json")
    ap.add_argument("--out", default="data/processed/nature/arbres")
    ap.add_argument("--tex", default="data/processed/nature/textures")
    args = ap.parse_args()
    cfg = json.load(open(args.config, encoding="utf-8"))
    out, tex = pathlib.Path(args.out), pathlib.Path(args.tex)
    out.mkdir(parents=True, exist_ok=True)
    tex.mkdir(parents=True, exist_ok=True)
    for i, (name, fn) in enumerate(TEXTURES.items()):
        fn(np.random.default_rng(100 + i)).save(tex / f"{name}.png")
    index = {}
    for e, spec in cfg["especes"].items():
        lo, hi = spec["hauteur_m"]
        nv = spec["variantes"]
        for v in range(nv):
            H = lo + (v + 0.5) / nv * (hi - lo)
            for lod in (0, 1):
                rng = np.random.default_rng(1000 * (list(BUILDERS).index(e) + 1) + v)  # même silhouette aux 2 LOD
                b = BUILDERS[e](rng, H, lod)
                name = f"{spec['modele']}{v}_lod{lod}"
                b.scene(tex).export(out / f"{name}.glb")
                index[name] = {"jeton": f"{spec['modele']}{v}", "espece": e, "variante": v, "lod": lod, "hauteur_nominale_m": round(H, 2),
                               "triangles": b.stats(), "textures": TEX_OF[e]}
                print(f"{name}: {H:.1f} m, {b.stats()} triangles")
    json.dump(index, open(out / "modeles.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
