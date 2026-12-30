"""Bâtiments repères d'Alger, modélisés à la main en code (dimensions publiques + emprises OSM).

  grande_poste        Grande Poste (1910, néo-mauresque) : corps blanc, trois grands arcs
                      outrepassés en façade, créneaux, coupoles (positions des coupoles OSM)
  ketchaoua           mosquée Ketchaoua : corps blanc, deux tours carrées en façade, escalier
  maqam_echahid       Maqam Echahid (1982) : trois palmes de béton de 92 m sur une esplanade,
                      flamme éternelle au centre
  notre_dame_afrique  basilique Notre-Dame d'Afrique (1872) : nef ocre, coupole sur tambour,
                      tour de façade
  jamaa_el_djazair    Djamaa el Djazaïr (2019) : salle de prière ~145 m de côté, coupole de 50 m
                      de diamètre culminant à 70 m, minaret de 265 m

Niveau de détail : silhouette et éléments marquants, reconnaissables de loin et en roulant ;
pas une copie architecturale. Chaque repère est un .glb dans le repère du jeu.

Usage :
    python scripts/10_landmarks.py --config config/landmarks.json \
        --dem data/raw/dem/alger_dem_glo30.tif --roads data/processed/roads_game.json \
        --out data/processed/landmarks
"""
import argparse
import importlib.util
import json
import math
import pathlib

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.warp import Resampling, reproject
from scipy.ndimage import gaussian_filter, map_coordinates
from shapely.geometry import Point, Polygon, box
from shapely.geometry.polygon import orient

spec = importlib.util.spec_from_file_location("fac", pathlib.Path(__file__).with_name("09_facades.py"))
fac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fac)
Builder, Facade, plan_to_game, cylinder = fac.Builder, fac.Facade, fac.plan_to_game, fac.cylinder


class Frame:
    def __init__(self, origin_utm, z_of, origin_alt):
        self.o = np.array(origin_utm)
        self.z_of = z_of
        self.alt0 = origin_alt
        self.t = Transformer.from_crs("EPSG:4326", "EPSG:32631", always_xy=True)

    def plan(self, x_utm, y_utm):
        return np.array([x_utm, y_utm]) - self.o

    def ground(self, x_utm, y_utm):
        return float(self.z_of([x_utm], [y_utm])[0]) - self.alt0

    def poly(self, coords_utm):
        return orient(Polygon([tuple(self.plan(*c)) for c in coords_utm]), 1.0)


def dem_sampler(path, cx, cy, half=4000, res=10.0, sigma=40):
    xmin, ymax = cx - half, cy + half
    n = int(2 * half / res)
    dst = np.zeros((n, n), "float32")
    with rasterio.open(path) as src:
        reproject(rasterio.band(src, 1), dst, dst_transform=rasterio.transform.from_origin(xmin, ymax, res, res),
                  dst_crs="EPSG:32631", resampling=Resampling.bilinear)
    dst = gaussian_filter(dst, sigma / res)
    return lambda x, y: map_coordinates(dst, [(ymax - np.asarray(y)) / res, (np.asarray(x) - xmin) / res],
                                        order=1, mode="nearest")


# ------------------------------------------------------------------ primitives
def dome(B, mat, cx, cy, z0, r, h=None, seg=16, rings=6, onion=0.0):
    """Coupole (demi-sphère, ou bulbe si onion > 0) de rayon r posée à l'altitude z0."""
    h = h or r
    vs, fs = [], []
    for i in range(rings + 1):
        t = i / rings
        phi = t * math.pi / 2
        rr = r * math.cos(phi) * (1 + onion * math.sin(phi * 2))
        z = z0 + h * math.sin(phi)
        for k in range(seg):
            a = 2 * math.pi * k / seg
            vs.append(plan_to_game(cx + rr * math.cos(a), cy + rr * math.sin(a), z))
    for i in range(rings):
        for k in range(seg):
            a, b = i * seg + k, i * seg + (k + 1) % seg
            fs += [[a, b, b + seg], [a, b + seg, a + seg]]
    B.tri_mesh(mat, vs, fs)


def prism(B, mat, poly, z0, z1):
    """Extrusion simple d'un polygone (plan) entre z0 et z1 (altitudes jeu absolues)."""
    coords = list(poly.exterior.coords)
    for a, b in zip(coords[:-1], coords[1:]):
        F = Facade(a, b, 0.0)
        if F.L > 0.05:
            F.quad(B, mat, 0, F.L, z0, z1, 0.0)
    import trimesh
    v, f = trimesh.creation.triangulate_polygon(poly, engine="earcut")
    B.tri_mesh(mat, [plan_to_game(x, y, z1) for x, y in v], f[:, ::-1])


def horseshoe_arch(B, F, s, w, h0, h, mat="vitre_boutique", depth=0.05, seg=10):
    """Arc outrepassé (en fer à cheval) : ouverture rectangulaire + arc de 240°."""
    r = w / 2 * 1.08
    spring = h0 + h - r * 1.4
    F.quad(B, mat, s - w / 2, s + w / 2, h0, spring, depth)
    c = (s, spring + r * 0.5)
    pts = [F.p(c[0], c[1], depth)]
    for k in range(seg + 1):
        a = math.radians(-30 + 240 * k / seg)
        pts.append(F.p(c[0] + r * math.cos(a), c[1] + r * math.sin(a), depth))
    B.tri_mesh(mat, pts, [[0, k, k + 1] for k in range(1, seg + 1)])
    F.quad(B, mat, s - w / 2, s + w / 2, spring, c[1], depth)


def crenels(B, F, H, mat, w=0.8, gap=0.8, hh=0.9):
    s = 0.2
    while s + w < F.L:
        F.box(B, mat, s, s + w, H, H + hh, -0.3, 0.0)
        s += w + gap


def open_edge(poly, others, probe=25.0):
    """Indice du côté le plus dégagé (le moins de bâti devant) : la façade principale."""
    coords = list(poly.exterior.coords)
    best, best_score = 0, -1
    for i, (a, b) in enumerate(zip(coords[:-1], coords[1:])):
        F = Facade(a, b, 0)
        if F.L < 5:
            continue
        score = 0
        for t in (0.25, 0.5, 0.75):
            for d in (5, 12, probe):
                p = Point(F.a + F.u * F.L * t + F.nrm * d)
                score += 0 if any(o.contains(p) for o in others) else 1
        score += F.L / 50
        if score > best_score:
            best, best_score = i, score
    return best


# ------------------------------------------------------------------ repères
def grande_poste(B, fr, lm, others):
    poly = fr.poly(lm["footprint_utm"])
    g = fr.ground(*lm["center_utm"])
    H = lm.get("height_m", 20)
    coords = list(poly.exterior.coords)
    main = open_edge(poly, others)
    for i, (a, b) in enumerate(zip(coords[:-1], coords[1:])):
        F = Facade(a, b, g)
        if F.L < 0.3:
            continue
        F.quad(B, "mur_blanc", 0, F.L, -3, H, 0.0)
        crenels(B, F, H, "mur_blanc")
        F.box(B, "corniche", 0, F.L, H - 1.2, H - 0.8, 0.0, 0.5)
        if i == main and F.L > 20:
            # trois grands arcs au centre de la façade, sur un perron
            mid = F.L / 2
            F.box(B, "marbre", mid - 16, mid + 16, -0.5, 1.2, 0.0, 6.0)
            for k in (-1, 0, 1):
                horseshoe_arch(B, F, mid + k * 9.5, 7.0, 1.2, 13.5)
            F.box(B, "mur_blanc", mid - 16, mid + 16, 1.2, H + 2.5, 0.0, 1.0)  # avant-corps
            for k in (-1, 0, 1):
                horseshoe_arch(B, F, mid + k * 9.5, 7.0, 1.2, 13.5, depth=1.05)
            for k in range(-3, 4):  # rangée de fenêtres géminées
                if abs(k) > 1:
                    horseshoe_arch(B, F, mid + k * 4.2, 1.6, 9.0, 4.0, mat="vitre", depth=0.03)
        elif F.L > 6:
            n = int(F.L / 4.5)
            for k in range(n):
                s = (k + 0.5) * F.L / n
                horseshoe_arch(B, F, s, 1.6, 2.0, 3.6, mat="vitre", depth=0.03)
                horseshoe_arch(B, F, s, 1.6, 9.0, 4.0, mat="vitre", depth=0.03)
    fac.roof_flat(B, poly, g, H, parapet=0)
    for d in lm.get("domes_utm", []):
        x, y = fr.plan(d[0], d[1])
        r = d[2]
        cylinder(B, "mur_blanc", x, y, g + H, r * 1.02, r * 0.6, seg=16)
        dome(B, "dome_blanc", x, y, g + H + r * 0.6, r, h=r * 1.1, onion=0.15)
        cylinder(B, "bronze", x, y, g + H + r * 0.6 + r * 1.1, 0.15, 2.0, seg=6)


def ketchaoua(B, fr, lm, others):
    poly = fr.poly(lm["footprint_utm"])
    g = fr.ground(*lm["center_utm"])
    H = lm.get("height_m", 18)
    coords = list(poly.exterior.coords)
    main = open_edge(poly, others)
    for i, (a, b) in enumerate(zip(coords[:-1], coords[1:])):
        F = Facade(a, b, g)
        if F.L < 0.3:
            continue
        F.quad(B, "mur_blanc", 0, F.L, -3, H, 0.0)
        crenels(B, F, H, "mur_blanc", w=0.6, gap=0.6, hh=0.7)
        n = max(1, int(F.L / 5))
        for k in range(n):
            horseshoe_arch(B, F, (k + 0.5) * F.L / n, 1.4, 6.0, 4.0, mat="vitre", depth=0.03)
        if i == main and F.L > 15:
            mid = F.L / 2
            F.box(B, "marbre", mid - 12, mid + 12, -1.0, 1.5, 0.0, 9.0)  # grand escalier
            F.box(B, "marbre", mid - 9, mid + 9, 1.5, 2.5, 0.0, 5.0)
            for k in (-1, 0, 1):
                horseshoe_arch(B, F, mid + k * 4.5, 3.0, 2.5, 8.5)
            for side in (-1, 1):  # deux tours carrées
                s = mid + side * 11
                F.box(B, "mur_blanc", s - 3.2, s + 3.2, -2, 32, 0.0, 6.4)
                for hh in (14, 22):
                    for face_s in (s,):
                        horseshoe_arch(B, F, face_s, 1.4, hh, 3.0, mat="vitre", depth=6.45)
                F.box(B, "corniche", s - 3.6, s + 3.6, 32, 33, -0.4, 6.8)
                c = F.a + F.u * s + F.nrm * 3.2
                dome(B, "dome_blanc", c[0], c[1], g + 33, 2.8, h=3.2, onion=0.2, seg=12)
    fac.roof_flat(B, poly, g, H, parapet=0)
    c = poly.centroid
    cylinder(B, "mur_blanc", c.x, c.y, g + H, 9, 4, seg=20)
    dome(B, "dome_blanc", c.x, c.y, g + H + 4, 9, h=8)


def maqam_echahid(B, fr, lm, others):
    cx, cy = fr.plan(*lm["center_utm"])
    g = fr.ground(*lm["center_utm"])
    if lm.get("platform_utm"):
        prism(B, "marbre", fr.poly(lm["platform_utm"]), g - 3, g + 1.5)
    top = lm.get("height_m", 92)
    rot = math.radians(lm.get("rotation_deg", 0))
    nh, nw = 24, 6
    for leaf in range(3):
        a0 = rot + leaf * 2 * math.pi / 3
        rad = np.array([math.cos(a0), math.sin(a0)])
        tan = np.array([-rad[1], rad[0]])
        outer, inner = [], []
        for i in range(nh + 1):
            t = i / nh
            h = g + 1.5 + t * (top - 1.5)
            r = 6.0 + 2.0 * math.sin(math.pi * t) + 9.0 * t ** 2.5  # palme qui s'évase en haut
            w = 14.0 * (1 - t) ** 0.7 + 3.0 * t
            thick = 2.6 * (1 - t) + 0.9
            for j in range(nw + 1):
                u = (j / nw - 0.5) * 2
                bend = 1.8 * u * u  # section concave, ouverte vers l'extérieur
                p_out = np.array([cx, cy]) + rad * (r + bend) + tan * (u * w / 2)
                p_in = np.array([cx, cy]) + rad * (r + bend - thick) + tan * (u * w / 2)
                outer.append(plan_to_game(p_out[0], p_out[1], h))
                inner.append(plan_to_game(p_in[0], p_in[1], h))
        vs = outer + inner
        off = len(outer)
        fs = []
        for i in range(nh):
            for j in range(nw):
                a, b = i * (nw + 1) + j, i * (nw + 1) + j + 1
                c, d = a + nw + 1, b + nw + 1
                fs += [[a, b, d], [a, d, c], [off + a, off + d, off + b], [off + a, off + c, off + d]]
            for j in (0, nw):  # tranches
                a, c = i * (nw + 1) + j, (i + 1) * (nw + 1) + j
                fs += [[a, c, off + c], [a, off + c, off + a]]
        B.tri_mesh("beton_clair", vs, fs)
    # anneau-belvédère à mi-hauteur reliant les palmes
    cylinder(B, "beton_clair", cx, cy, g + 30, 8.5, 2.5, seg=24)
    # flamme éternelle
    cylinder(B, "bronze", cx, cy, g + 1.5, 1.2, 1.0, seg=12)
    dome(B, "flamme", cx, cy, g + 2.5, 0.8, h=1.8, seg=8, rings=3)


def notre_dame_afrique(B, fr, lm, others):
    poly = fr.poly(lm["footprint_utm"])
    g = fr.ground(*lm["center_utm"])
    H = lm.get("height_m", 16)
    coords = list(poly.exterior.coords)
    main = open_edge(poly, others)
    for i, (a, b) in enumerate(zip(coords[:-1], coords[1:])):
        F = Facade(a, b, g)
        if F.L < 0.3:
            continue
        F.quad(B, "mur_ocre", -0, F.L, -3, H, 0.0)
        F.box(B, "mur_creme", 0, F.L, 4.0, 4.6, 0.0, 0.3)
        F.box(B, "corniche", 0, F.L, H - 0.6, H, 0.0, 0.5)
        n = max(1, int(F.L / 4))
        for k in range(n):
            horseshoe_arch(B, F, (k + 0.5) * F.L / n, 1.3, 7.0, 4.5, mat="vitre", depth=0.03)
        if i == main and F.L > 8:
            mid = F.L / 2
            F.box(B, "mur_ocre", mid - 5, mid + 5, -2, 30, 0.0, 6)  # tour de façade
            horseshoe_arch(B, F, mid, 3.5, 0.5, 7.0, mat="porte_bois", depth=6.05)
            horseshoe_arch(B, F, mid, 2.0, 18, 5.0, mat="vitre", depth=6.05)
            c = F.a + F.u * mid + F.nrm * 3
            cylinder(B, "mur_ocre", c[0], c[1], g + 30, 4.2, 3, seg=16)
            dome(B, "metal_gris", c[0], c[1], g + 33, 4.2, h=5, onion=0.2, seg=16)
    fac.roof_flat(B, poly, g, H, parapet=0)
    c = poly.centroid
    r = min(9.0, math.sqrt(poly.area / math.pi) * 0.45)
    cylinder(B, "mur_ocre", c.x, c.y, g + H, r + 0.8, 9, seg=24)  # tambour
    for k in range(12):
        a = 2 * math.pi * k / 12
        F = Facade((c.x + (r + 0.81) * math.cos(a - 0.12), c.y + (r + 0.81) * math.sin(a - 0.12)),
                   (c.x + (r + 0.81) * math.cos(a + 0.12), c.y + (r + 0.81) * math.sin(a + 0.12)), g)
        F.quad(B, "vitre", 0, F.L, H + 3, H + 7, -0.02) if F.L > 0.5 else None
    dome(B, "metal_gris", c.x, c.y, g + H + 9, r, h=r * 1.05, seg=24)
    cylinder(B, "bronze", c.x, c.y, g + H + 9 + r * 1.05, 0.3, 4, seg=6)


def jamaa_el_djazair(B, fr, lm, others):
    hx, hy = fr.plan(*lm["prayer_hall_center_utm"])
    g = fr.ground(*lm["prayer_hall_center_utm"])
    side, H = lm.get("prayer_hall_side_m", 145), lm.get("prayer_hall_height_m", 30)
    rot = math.radians(lm.get("rotation_deg", 0))
    sq = [(hx + side / 2 * (math.cos(rot) * sx - math.sin(rot) * sy),
           hy + side / 2 * (math.sin(rot) * sx + math.cos(rot) * sy))
          for sx, sy in [(-1, -1), (1, -1), (1, 1), (-1, 1)]]
    hall = orient(Polygon(sq), 1.0)
    coords = list(hall.exterior.coords)
    for a, b in zip(coords[:-1], coords[1:]):
        F = Facade(a, b, g)
        F.quad(B, "mur_blanc", 0, F.L, -3, H, 0.0)
        F.box(B, "mur_blanc", 0, F.L, -1, 1.5, 0.0, 8)  # parvis
        for k in range(24):  # portique d'arcs
            s = (k + 0.5) * F.L / 24
            F.quad(B, "vitre_boutique", s - 2.2, s + 2.2, 1.5, 14, 0.04)
        F.box(B, "corniche", 0, F.L, H - 1.5, H, 0.0, 1.2)
        for k in range(48):  # moucharabieh suggéré : bandes verticales sombres
            s = (k + 0.5) * F.L / 48
            F.quad(B, "vitre", s - 0.4, s + 0.4, 16, H - 3, 0.03)
    fac.roof_flat(B, hall, g, H, parapet=0)
    cylinder(B, "mur_blanc", hx, hy, g + H, 26, 12, seg=40)  # tambour octogonal simplifié
    dome(B, "dome_blanc", hx, hy, g + H + 12, 25, h=70 - H - 12 - 4, seg=40, rings=10)
    cylinder(B, "bronze", hx, hy, g + 66, 1.2, 6, seg=8)
    # minaret : fût carré, ~25 m de côté, 265 m
    mx, my = fr.plan(*lm["minaret_center_utm"])
    mg = fr.ground(*lm["minaret_center_utm"])
    ms = lm.get("minaret_side_m", 25)
    mh = lm.get("minaret_height_m", 265)
    msq = orient(Polygon([(mx + ms / 2 * (math.cos(rot) * sx - math.sin(rot) * sy),
                           my + ms / 2 * (math.sin(rot) * sx + math.cos(rot) * sy))
                          for sx, sy in [(-1, -1), (1, -1), (1, 1), (-1, 1)]]), 1.0)
    mc = list(msq.exterior.coords)
    for a, b in zip(mc[:-1], mc[1:]):
        F = Facade(a, b, mg)
        F.quad(B, "mur_blanc", 0, F.L, -3, mh - 25, 0.0)
        for lvl in range(5, int(mh - 30), 12):  # trame de façade
            F.box(B, "corniche", 0, F.L, lvl, lvl + 0.6, 0.0, 0.3)
            F.quad(B, "vitre", F.L * 0.3, F.L * 0.7, lvl + 2, lvl + 10, 0.02)
        F.box(B, "mur_blanc", -1.5, F.L + 1.5, mh - 30, mh - 25, 0.0, 1.5)  # galerie haute
        F.quad(B, "vitre", 0.5, F.L - 0.5, mh - 24.5, mh - 12, -0.5)
    inner = msq.buffer(-3)
    prism(B, "mur_blanc", inner, mg + mh - 25, mg + mh - 8)
    ix, iy = inner.centroid.x, inner.centroid.y
    dome(B, "dome_blanc", ix, iy, mg + mh - 8, 6.5, h=6, seg=16)
    cylinder(B, "bronze", ix, iy, mg + mh - 2, 0.4, 4, seg=6)


BUILDERS = {"grande_poste": grande_poste, "ketchaoua": ketchaoua, "maqam_echahid": maqam_echahid,
            "notre_dame_afrique": notre_dame_afrique, "jamaa_el_djazair": jamaa_el_djazair}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/landmarks.json")
    ap.add_argument("--dem", default="data/raw/dem/alger_dem_glo30.tif")
    ap.add_argument("--roads", default="data/processed/roads_game.json")
    ap.add_argument("--buildings", default="data/raw/overture_buildings.gpkg",
                    help="emprises OSM brutes (pour repérer la façade principale)")
    ap.add_argument("--out", default="data/processed/landmarks")
    args = ap.parse_args()
    cfg = json.load(open(args.config, encoding="utf-8"))
    meta = json.load(open(args.roads, encoding="utf-8"))["meta"]
    ox, oy = meta["origin_utm"]
    z_of = dem_sampler(args.dem, ox, oy, half=12000)
    fr = Frame((ox, oy), z_of, meta["origin_altitude_m"])
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    import geopandas as gpd
    for lm in cfg["landmarks"]:
        cx, cy = lm["center_utm"]
        try:
            nb = gpd.read_file(args.buildings, bbox=gpd.GeoSeries([box(cx - 200, cy - 200, cx + 200, cy + 200)],
                                                                      crs="EPSG:32631").to_crs(4326).total_bounds)
            nb = nb[~nb["id"].isin(lm.get("replace_building_ids", []))].to_crs(32631)
            others = [orient(Polygon([tuple(fr.plan(*c)) for c in g.exterior.coords]), 1.0)
                      for g in nb.geometry if g.geom_type == "Polygon"]
        except Exception:
            others = []
        B = Builder()
        BUILDERS[lm["kind"]](B, fr, lm, others)
        B.scene().export(out / f"{lm['kind']}.glb")
        x, y = fr.plan(cx, cy)
        print(f"{lm['kind']:20s} {B.triangles():7,d} triangles, position jeu x={x:.0f} z={-y:.0f}")


if __name__ == "__main__":
    main()
