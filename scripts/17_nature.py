"""Nature de la zone pilote : classes de sol, arbres par espèce, carreaux de terrain,
trait de côte et mer, en coordonnées jeu ETS2 (même repère que les routes, échelle 1:1).

Entrées :
  data/raw/nature/{worldcover,s2_ete,s2_printemps}.tif, grid.json   (script 16)
  data/raw/overture_{land,landuse,landcover,water}.gpkg              (script 01)
  data/raw/dem/alger_dem_glo30.tif                                    (script 02)
  data/processed/roads_game.json et .gpkg, buildings_game.json.gz     (lus, jamais modifiés)
  config/nature.json

Sorties dans data/processed/nature/ :
  sol_classes.tif         classes de sol à 10 m (UTM 31N), légende dans config/nature.json
  sol_classes.bin.gz      même grille en octets bruts pour le générateur C# (+ en-tête .json)
  arbres.json.gz          un arbre par entrée : position jeu, espèce, hauteur, rotation, source
  dalles_terrain.json.gz  carreaux de terrain 50 m (relief 4x4, classe, densité de végétation)
  cote.json               trait de côte, falaises, plages, dalles de mer, zones de la carte UI
  stats.json              chiffres clés

Usage :
    python scripts/17_nature.py [--preview docs/img]
"""
import argparse
import gzip
import json
import math
import pathlib

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.warp import Resampling, reproject
from scipy.ndimage import distance_transform_edt, gaussian_filter, map_coordinates
from shapely.geometry import LineString, MultiLineString, Polygon, box, mapping
from shapely.ops import unary_union

UTM = "EPSG:32631"
RNG = np.random.default_rng(1830)   # graine fixe : mêmes arbres à chaque exécution


# ----------------------------------------------------------------------------- grilles
class Grid:
    def __init__(self, g, res=None):
        self.res = res or g["res"]
        self.xmin, self.ymin, self.xmax, self.ymax = g["bounds"]
        self.w = int(round((self.xmax - self.xmin) / self.res))
        self.h = int(round((self.ymax - self.ymin) / self.res))
        self.transform = rasterio.transform.from_origin(self.xmin, self.ymax, self.res, self.res)

    def rc(self, x, y):
        return (self.ymax - np.asarray(y)) / self.res - 0.5, (np.asarray(x) - self.xmin) / self.res - 0.5

    def sample(self, arr, x, y, order=1):
        r, c = self.rc(x, y)
        return map_coordinates(arr, [r, c], order=order, mode="nearest")

    def idx(self, x, y):
        r, c = self.rc(x, y)
        r = np.clip(np.round(r).astype(int), 0, self.h - 1)
        c = np.clip(np.round(c).astype(int), 0, self.w - 1)
        return r, c

    def burn(self, geoms, value=1, dtype="uint8", all_touched=False):
        geoms = [g for g in geoms if g is not None and not g.is_empty]
        if not geoms:
            return np.zeros((self.h, self.w), dtype=dtype)
        return rasterize([(g, value) for g in geoms], out_shape=(self.h, self.w),
                         transform=self.transform, dtype=dtype, all_touched=all_touched)

    def centers(self):
        xs = self.xmin + (np.arange(self.w) + 0.5) * self.res
        ys = self.ymax - (np.arange(self.h) + 0.5) * self.res
        return np.meshgrid(xs, ys)


def read(path, band=1):
    with rasterio.open(path) as f:
        return f.read(band)


def load(path, bbox_ll, cond=None):
    g = gpd.read_file(path, bbox=tuple(bbox_ll))
    if cond is not None:
        g = g[cond(g)]
    return g.to_crs(UTM)


# ----------------------------------------------------------------------------- principal
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/nature.json")
    ap.add_argument("--roads-config", default="config/road_network.json")
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--processed", default="data/processed")
    ap.add_argument("--preview", default=None, help="dossier où écrire les images d'aperçu")
    args = ap.parse_args()
    cfg = json.load(open(args.config, encoding="utf-8"))
    rcfg = json.load(open(args.roads_config, encoding="utf-8"))
    raw, proc = pathlib.Path(args.raw), pathlib.Path(args.processed)
    out = proc / "nature"
    out.mkdir(parents=True, exist_ok=True)
    C = {k: v["code"] for k, v in cfg["classes"].items()}
    P = cfg["placement"]

    graw = json.load(open(raw / "nature/grid.json"))
    G = Grid(graw)
    roads_json = json.load(open(proc / "roads_game.json", encoding="utf-8"))
    meta = roads_json["meta"]
    ox, oy = meta["origin_utm"]
    oalt = meta["origin_altitude_m"]
    scale = meta["scale"]
    sea_y = round((cfg["sea_level_m"] - oalt), 2)

    def to_game(x, y, z):
        return [round((x - ox) * scale, 2), round(z - oalt, 2), round(-(y - oy) * scale, 2)]

    # Emprise lon/lat de la grille (pour lire les GeoPackages)
    bb = gpd.GeoSeries([box(G.xmin, G.ymin, G.xmax, G.ymax)], crs=UTM).to_crs("EPSG:4326").total_bounds
    # zone du mod : limite officielle de la wilaya si elle est donnée, sinon le rectangle
    if rcfg.get("zone_polygon"):
        zp = pathlib.Path(args.roads_config).parent / rcfg["zone_polygon"]
        zone_utm = unary_union(list(gpd.read_file(zp).to_crs(UTM).geometry))
    else:
        zone_utm = gpd.GeoSeries([box(*rcfg["zone_bbox"])], crs="EPSG:4326").to_crs(UTM)[0]

    # --- rasters satellite et relief
    wc = read(raw / "nature/worldcover.tif")
    ndvi_e = read(raw / "nature/s2_ete.tif", 6)
    ndvi_p = read(raw / "nature/s2_printemps.tif", 6)
    dem = np.zeros((G.h, G.w), dtype="float32")
    with rasterio.open(raw / "dem/alger_dem_glo30.tif") as src:
        reproject(rasterio.band(src, 1), dem, dst_transform=G.transform, dst_crs=UTM,
                  resampling=Resampling.bilinear)
    dem_s = gaussian_filter(dem, sigma=cfg["dem_smoothing_m"] / G.res)   # comme les routes
    gy, gx = np.gradient(gaussian_filter(dem, 1.5), G.res)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    gy, gx = np.gradient(dem_s, G.res)
    slope_s = np.degrees(np.arctan(np.hypot(gx, gy)))

    # --- OpenStreetMap (via Overture)
    land = load(raw / "overture_land.gpkg", bb)
    landuse = load(raw / "overture_landuse.gpkg", bb)
    landcover = load(raw / "overture_landcover.gpkg", bb)
    water = load(raw / "overture_water.gpkg", bb)
    polys = lambda g: g[g.geom_type.isin(["Polygon", "MultiPolygon"])]  # noqa: E731

    terre = polys(land[land["subtype"] == "land"])
    terre_geom = unary_union(list(terre.geometry))
    ocean = polys(water[water["subtype"].isin(["ocean"])])
    land_mask = G.burn(terre.geometry).astype(bool)
    land_mask &= ~G.burn(ocean.geometry).astype(bool)
    print(f"terre {land_mask.mean() * 100:.0f} % de la grille")
    dans_zone = G.burn([zone_utm]).astype(bool)   # arbres et terrain seulement dans la zone du mod

    # --- classes de base depuis WorldCover (10 m)
    cls = np.full((G.h, G.w), C["urbain"], dtype="uint8")
    cls[wc == 10] = C["foret"]
    cls[wc == 20] = C["maquis"]
    cls[wc == 30] = C["herbe_seche"]
    cls[wc == 40] = C["cultures"]
    cls[wc == 60] = C["sol_nu"]
    cls[wc == 80] = C["eau_douce"]
    cls[wc == 90] = C["jardin"]
    T = cfg["seuils_ndvi"]
    vert = ndvi_e > T["irrigue_ete"]
    cls[(cls == C["herbe_seche"]) & vert] = C["jardin"]
    cls[(cls == C["urbain"]) & vert & (wc != 10)] = C["jardin"]

    # --- précisions OSM (dans l'ordre : la dernière gagne)
    def lu(**kw):
        m = np.ones(len(landuse), dtype=bool)
        for k, v in kw.items():
            m &= landuse[k].isin(v).to_numpy()
        return polys(landuse[m]).geometry

    def ld(**kw):
        m = np.ones(len(land), dtype=bool)
        for k, v in kw.items():
            m &= land[k].isin(v).to_numpy()
        return polys(land[m]).geometry

    parcs = list(lu(subtype=["park"])) + list(lu(**{"class": ["garden", "village_green", "zoo"]})) \
        + list(lu(subtype=["cemetery"])) + list(lu(subtype=["managed"], **{"class": ["grass"]}))
    m_parc = G.burn(parcs).astype(bool)
    cls[m_parc & (cls != C["foret"])] = np.where(ndvi_e[m_parc & (cls != C["foret"])] > 0.3,
                                                 C["jardin"], C["herbe_seche"])
    m = G.burn(list(lu(subtype=["agriculture", "horticulture"],
                       **{"class": ["farmland", "orchard", "vineyard", "meadow", "plant_nursery"]}))).astype(bool)
    cls[m & (cls != C["foret"])] = C["cultures"]
    m = G.burn(list(lu(**{"class": ["construction", "brownfield", "greenfield"]}))).astype(bool)
    cls[m & ~vert] = C["sol_nu"]
    cls[G.burn(list(ld(**{"class": ["scrub", "heath", "shrub", "shrubbery"]}))).astype(bool)] = C["maquis"]
    cls[G.burn(list(ld(**{"class": ["grassland", "grass"]}))).astype(bool) & ~vert] = C["herbe_seche"]
    m_bois = G.burn(list(ld(subtype=["forest"]))).astype(bool)
    cls[m_bois & (ndvi_e > 0.3)] = C["foret"]
    cls[G.burn(list(ld(**{"class": ["bare_rock", "rock", "stone"]}))).astype(bool)] = C["roche"]
    falaises = land[(land["class"] == "cliff")].geometry
    cls[G.burn([g.buffer(8) for g in falaises]).astype(bool)] = C["roche"]
    cls[(slope > cfg["pente_roche_deg"]) & np.isin(cls, [C["herbe_seche"], C["sol_nu"], C["maquis"]])] = C["roche"]
    cls[G.burn(list(ld(subtype=["sand"]))).astype(bool)] = C["sable"]
    eau = polys(water[water["subtype"].isin(["water", "river", "pond", "reservoir", "lake", "canal"])
                      & ~water["class"].isin(["swimming_pool", "wastewater"])])
    cls[G.burn(eau.geometry).astype(bool)] = C["eau_douce"]
    cls[~land_mask] = C["mer"]
    cls[land_mask & (cls == C["mer"])] = C["urbain"]

    # --- distances utiles (mètres)
    sea_mask = ~land_mask
    d_mer = distance_transform_edt(~sea_mask) * G.res
    rivieres = water[water["subtype"].isin(["stream", "river", "canal"])].geometry
    d_oued = distance_transform_edt(~G.burn([g.buffer(5) for g in rivieres]).astype(bool)) * G.res
    roads_gpkg = gpd.read_file(proc / "roads_game.gpkg")
    hw = P["demi_largeur_route_m"]
    d_route = distance_transform_edt(~G.burn(list(roads_gpkg.geometry), all_touched=True).astype(bool)) * G.res
    X, Y = G.centers()
    d_origine = np.hypot(X - ox, Y - oy)

    # --- grille fine 2 m : bâtiments et chaussées, où rien ne pousse
    G2 = Grid(graw, res=2.0)
    bjson = json.load(gzip.open(proc / "buildings_game.json.gz"))
    bpolys = []
    for b in bjson["buildings"]:
        fp = b["footprint_xz"]
        if len(fp) >= 3:
            bpolys.append(Polygon([(x / scale + ox, oy - z / scale) for x, z in fp]))
    bloque = G2.burn(bpolys, all_touched=True)
    rbuf = [g.buffer(hw.get(c, 6)) for g, c in zip(roads_gpkg.geometry, roads_gpkg["class"])]
    bloque |= G2.burn(rbuf, all_touched=True)
    bloque = bloque.astype(bool)
    print(f"{len(bpolys)} bâtiments et {len(rbuf)} routes masqués (grille 2 m)")

    def libre(x, y):
        r, c = G2.idx(x, y)
        return ~bloque[r, c]

    # --- contextes d'espèces
    essai = lu(**{"class": ["garden"]})
    essai = [g for g, n in zip(essai, landuse.loc[essai.index, "name"].fillna(""))
             if "essai" in n.lower()]
    m_essai = G.burn(essai).astype(bool)
    melanges = cfg["melanges"]
    especes = cfg["especes"]

    def tirer(contexte, n):
        mix = melanges[contexte]
        keys = list(mix)
        p = np.array([mix[k] for k in keys], dtype=float)
        return list(RNG.choice(keys, size=n, p=p / p.sum()))

    trees = []   # (x, y, z_alt, espece, source, ndvi)

    # 1) arbres et rangées d'arbres cartographiés dans OSM
    pts = land[(land["class"] == "tree") & (land.geom_type == "Point")]
    for g in pts.geometry:
        trees.append([g.x, g.y, None, None, "osm_arbre"])
    rows = land[(land["class"] == "tree_row") & (land.geom_type == "LineString")].geometry
    for g in rows:
        L = g.length
        for d in np.arange(0, L + 0.01, P["espacement_rang_osm_m"]):
            p = g.interpolate(d)
            trees.append([p.x, p.y, None, None, "osm_rangee"])
    n_osm = len(trees)

    # 2) alignements le long des routes, là où Sentinel-2 voit des arbres
    n_before = len(trees)
    for r in roads_json["roads"]:
        cls_r = r["class"]
        pts_g = np.array(r["points"], dtype=float)
        xy = np.c_[pts_g[:, 0] / scale + ox, oy - pts_g[:, 2] / scale]
        seg = np.diff(xy, axis=0)
        L = np.hypot(seg[:, 0], seg[:, 1])
        cum = np.r_[0, np.cumsum(L)]
        if cum[-1] < P["espacement_rue_m"]:
            continue
        ds = np.arange(P["espacement_rue_m"] / 2, cum[-1], P["espacement_rue_m"])
        k = np.clip(np.searchsorted(cum, ds) - 1, 0, len(L) - 1)
        t = (ds - cum[k]) / np.maximum(L[k], 1e-6)
        px = xy[k, 0] + seg[k, 0] * t
        py = xy[k, 1] + seg[k, 1] * t
        pz = pts_g[k, 1] + (pts_g[k + 1, 1] - pts_g[k, 1]) * t + oalt   # altitude de la chaussée
        nx, ny = -seg[k, 1] / np.maximum(L[k], 1e-6), seg[k, 0] / np.maximum(L[k], 1e-6)
        off = hw.get(cls_r, 6) + 2.0
        for side in (1, -1):
            tx, ty = px + side * nx * off, py + side * ny * off
            nd = G.sample(ndvi_e, tx, ty)
            r_, c_ = G.idx(tx, ty)
            ok = (nd > T["arbre_rue_ete"]) & land_mask[r_, c_] & libre(tx, ty)
            for i in np.nonzero(ok)[0]:
                if cls_r in ("motorway", "trunk"):
                    c = "voie_rapide"
                elif d_mer[r_[i], c_[i]] < P["distance_front_de_mer_m"]:
                    c = "rue_front_de_mer"
                elif d_origine[r_[i], c_[i]] < P["rayon_centre_m"]:
                    c = "rue_centre"
                else:
                    c = "rue"
                trees.append([tx[i], ty[i], pz[i], c, "rue_ndvi"])
    n_rue = len(trees) - n_before

    # 3) bois, parcs et jardins visibles depuis les routes
    n_before = len(trees)
    arbre_px = (wc == 10) | ((cls == C["jardin"]) & (ndvi_e > 0.5)) | ((cls == C["foret"]) & (ndvi_e > 0.35))
    # partout dans les parcs et jardins publics (Jardin d'Essai...), ailleurs près des routes
    arbre_px &= land_mask & dans_zone & ((d_route < P["distance_visible_m"]) | m_parc | m_essai)
    for contexte_px, esp in (("foret", P["espacement_foret_m"]), ("autre", P["espacement_parc_m"])):
        sel = arbre_px & ((cls == C["foret"]) if contexte_px == "foret" else (cls != C["foret"]))
        # grille jitterée à l'espacement voulu
        xs = np.arange(G.xmin, G.xmax, esp)
        ys = np.arange(G.ymin, G.ymax, esp)
        XX, YY = np.meshgrid(xs, ys)
        XX = XX + RNG.uniform(0, esp, XX.shape)
        YY = YY + RNG.uniform(0, esp, YY.shape)
        XX, YY = XX.ravel(), YY.ravel()
        r_, c_ = G.idx(XX, YY)
        keep = sel[r_, c_]
        XX, YY, r_, c_ = XX[keep], YY[keep], r_[keep], c_[keep]
        p = np.clip((ndvi_e[r_, c_] - T["arbre_parc_ete"]) / 0.3, 0.15, 1.0)
        keep = (RNG.uniform(size=len(XX)) < p) & libre(XX, YY)
        for x, y, rr, cc in zip(XX[keep], YY[keep], r_[keep], c_[keep]):
            if m_essai[rr, cc]:
                ctx = "jardin_essai"
            elif cls[rr, cc] == C["foret"]:
                ctx = "foret_plaine" if ((slope_s[rr, cc] < 6 and dem_s[rr, cc] < 60) or d_oued[rr, cc] < 150) \
                    else "foret_colline"
            elif m_parc[rr, cc]:
                ctx = "parc"
            else:
                ctx = "jardin_prive"
            trees.append([x, y, None, ctx, "satellite"])
    n_sat = len(trees) - n_before

    # --- hors de la zone du mod : rien
    if trees:
        r_, c_ = G.idx(np.array([t[0] for t in trees]), np.array([t[1] for t in trees]))
        ok = dans_zone[r_, c_] & land_mask[r_, c_]
        trees = [t for t, k in zip(trees, ok) if k]

    # --- dédoublonnage (distance minimale) et espèces
    dmin = P["distance_min_entre_arbres_m"]
    cells = {}
    kept = []
    for t in trees:
        key = (int(t[0] // dmin), int(t[1] // dmin))
        clash = False
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in cells.get((key[0] + dx, key[1] + dy), ()):
                    if (kept[j][0] - t[0]) ** 2 + (kept[j][1] - t[1]) ** 2 < dmin * dmin:
                        clash = True
                        break
                if clash:
                    break
            if clash:
                break
        if not clash:
            cells.setdefault(key, []).append(len(kept))
            kept.append(t)
    trees = kept
    tx = np.array([t[0] for t in trees])
    ty = np.array([t[1] for t in trees])
    r_, c_ = G.idx(tx, ty)
    # contexte des arbres OSM : selon l'endroit
    for i, t in enumerate(trees):
        if t[3] is None:
            rr, cc = r_[i], c_[i]
            if m_essai[rr, cc]:
                t[3] = "jardin_essai"
            elif cls[rr, cc] == C["foret"]:
                t[3] = "foret_colline"
            elif m_parc[rr, cc]:
                t[3] = "parc"
            elif d_mer[rr, cc] < P["distance_front_de_mer_m"]:
                t[3] = "rue_front_de_mer"
            elif d_origine[rr, cc] < P["rayon_centre_m"]:
                t[3] = "rue_centre"
            else:
                t[3] = "rue"
    ctxs = np.array([t[3] for t in trees])
    esp_of = np.empty(len(trees), dtype=object)
    for ctx in sorted(set(ctxs)):
        idx = np.nonzero(ctxs == ctx)[0]
        esp_of[idx] = tirer(ctx, len(idx))
    nd = ndvi_e[r_, c_]
    dr = d_route[r_, c_]
    zalt = np.array([t[2] if t[2] is not None else np.nan for t in trees], dtype=float)
    zalt = np.where(np.isnan(zalt), G.sample(dem_s, tx, ty), zalt)

    out_trees = []
    counts = {}
    for i, t in enumerate(trees):
        e = esp_of[i]
        lo, hi = especes[e]["hauteur_m"]
        u = np.clip(0.55 * RNG.uniform() + 0.45 * np.clip((nd[i] - 0.25) / 0.45, 0, 1), 0, 1)
        h = lo + (hi - lo) * u
        nvar = especes[e]["variantes"]
        var = min(int(u * nvar), nvar - 1)
        out_trees.append({"p": to_game(tx[i], ty[i], zalt[i]), "e": e, "v": var, "h": round(float(h), 1),
                          "r": round(float(RNG.uniform(0, 360)), 0), "s": t[4], "c": t[3],
                          "d": int(dr[i])})
        counts[str(e)] = counts.get(str(e), 0) + 1
    with gzip.open(out / "arbres.json.gz", "wt", encoding="utf-8") as f:
        json.dump({"meta": {**meta, "doc": "p = [x, y, z] jeu ; e = espèce (config/nature.json) ; "
                            "v = variante ; h = hauteur (m) ; r = rotation (degrés) ; s = source ; c = contexte ; "
                            "d = distance à la route la plus proche (m, à 10 m près)"},
                   "arbres": out_trees}, f, ensure_ascii=False)
    print(f"arbres : {len(out_trees)} (OSM {n_osm}, rues {n_rue}, satellite {n_sat} avant dédoublonnage) {counts}")

    # --- carreaux de terrain (BezierPatch) hors ville
    D = cfg["dalles_terrain"]
    S = D["taille_m"]
    nat_codes = [C[k] for k in ("jardin", "herbe_seche", "maquis", "foret", "sol_nu", "roche", "sable", "cultures")]
    k10 = int(S / G.res)
    k2 = int(S / G2.res)
    marg = int(D["marge_route_m"] / G2.res)
    patches = []
    for i in range(0, G.h - k10 + 1, k10):
        for j in range(0, G.w - k10 + 1, k10):
            blk = cls[i:i + k10, j:j + k10]
            nat = np.isin(blk, nat_codes) & dans_zone[i:i + k10, j:j + k10]
            if nat.mean() < D["part_naturelle_min"]:
                continue
            i2, j2 = i * 5, j * 5
            if bloque[max(i2 - marg, 0):i2 + k2 + marg, max(j2 - marg, 0):j2 + k2 + marg].any():
                continue
            vals, cnt = np.unique(blk[nat], return_counts=True)
            maj = int(vals[np.argmax(cnt)])
            x0 = G.xmin + j * G.res
            y1 = G.ymax - i * G.res
            xs = x0 + np.linspace(0, S, 4)
            ys = y1 - np.linspace(0, S, 4)
            XX, YY = np.meshgrid(xs, ys)
            zz = G.sample(dem_s, XX.ravel(), YY.ravel()).reshape(4, 4)
            cx, cy = x0 + S / 2, y1 - S / 2
            centre = to_game(cx, cy, float(zz.mean()))
            patches.append({"centre": centre, "taille": S,
                            "dy": np.round(zz - zz.mean(), 2).tolist(),   # lignes nord -> sud, colonnes ouest -> est
                            "classe": [k for k, v in C.items() if v == maj][0],
                            "densite": round(float(np.clip(ndvi_e[i:i + k10, j:j + k10].mean(), 0, 1)), 2)})
    with gzip.open(out / "dalles_terrain.json.gz", "wt", encoding="utf-8") as f:
        json.dump({"meta": meta, "dalles": patches}, f, ensure_ascii=False)
    print(f"dalles de terrain : {len(patches)} de {S} m")

    # --- côte et mer
    zone_g = box(G.xmin, G.ymin, G.xmax, G.ymax)
    terre_z = terre_geom.intersection(zone_g)
    trait = terre_z.boundary.difference(zone_g.exterior.buffer(1))
    trait = trait.simplify(2.0)
    lignes = [trait] if isinstance(trait, LineString) else list(getattr(trait, "geoms", []))
    zone_cote = zone_utm.buffer(1000)
    lignes = [g for g in (l.intersection(zone_cote) for l in lignes) for g in getattr(g, "geoms", [g])
              if g.geom_type == "LineString" and g.length > 30]
    # falaises : falaises OSM + côte raide hors bâti (pente lissée du relief à moins de 80 m du rivage)
    cotes = []
    falaise_segments = []
    for g in lignes:
        pts = [g.interpolate(d) for d in np.arange(0, g.length, 10)] + [g.interpolate(g.length)]
        xs_ = np.array([p.x for p in pts])
        ys_ = np.array([p.y for p in pts])
        cotes.append([to_game(x, y, cfg["sea_level_m"]) for x, y in zip(xs_, ys_)])
        r1, c1 = G.idx(xs_, ys_)
        raide = np.zeros(len(pts), dtype=bool)
        for di in range(-6, 7, 2):
            for dj in range(-6, 7, 2):
                rr = np.clip(r1 + di, 0, G.h - 1)
                cc = np.clip(c1 + dj, 0, G.w - 1)
                raide |= (slope[rr, cc] > 30) & (wc[rr, cc] != 50) & land_mask[rr, cc]
        run = []
        for p, rflag, x, y in zip(pts, raide, xs_, ys_):
            if rflag:
                run.append((x, y))
            elif len(run) >= 4:
                falaise_segments.append(LineString(run))
                run = []
            else:
                run = []
        if len(run) >= 4:
            falaise_segments.append(LineString(run))
    for g in falaises:
        if g.geom_type == "LineString":
            falaise_segments.append(g)
    def line_game(g, z_of_ground=True):
        return [to_game(x, y, float(G.sample(dem, [x], [y])[0]) if z_of_ground else cfg["sea_level_m"])
                for x, y in g.coords]
    falaises_out = [line_game(g) for g in falaise_segments if g.length > 20]
    plages = polys(land[land["subtype"] == "sand"])
    plages_out = [[to_game(x, y, cfg["sea_level_m"] + 1) for x, y in g.exterior.coords]
                  for geom in plages.geometry for g in getattr(geom, "geoms", [geom])]

    mer = zone_g.difference(terre_geom)
    TM = cfg["mer"]["taille_dalle_m"]
    dalles_mer = []
    for x0 in np.arange(G.xmin, G.xmax, TM):
        for y0 in np.arange(G.ymin, G.ymax, TM):
            cell = box(x0, y0, min(x0 + TM, G.xmax), min(y0 + TM, G.ymax))
            part = mer.intersection(cell)
            if part.is_empty or part.area < 50:
                continue
            part = part.simplify(1.0)
            ps = [part] if part.geom_type == "Polygon" else [g for g in getattr(part, "geoms", []) if g.geom_type == "Polygon"]
            cx, cy = x0 + TM / 2, y0 + TM / 2
            dalles_mer.append({
                "nom": f"{cfg['mer']['modele_prefixe']}_{int((x0 - G.xmin) // TM):02d}{int((y0 - G.ymin) // TM):02d}",
                "centre": to_game(cx, cy, cfg["sea_level_m"]),
                "pleine": bool(part.area > cell.area * 0.999),
                # contours en mètres locaux (x est, z sud) autour du centre
                "polygones": [{"ext": [[round(x - cx, 2), round(-(y - cy), 2)] for x, y in p.exterior.coords],
                               "trous": [[[round(x - cx, 2), round(-(y - cy), 2)] for x, y in r.coords]
                                         for r in p.interiors]} for p in ps if p.area > 20]})
    # zones de la carte UI (simplifiées)
    ui = []
    for geom, kind in ((mer.simplify(15), "mer"), (unary_union([g.buffer(0) for g in parcs]).simplify(10), "parc"),
                       (unary_union(list(ld(subtype=["forest"]))).intersection(zone_g).simplify(10), "foret")):
        for p in getattr(geom, "geoms", [geom]):
            if p.geom_type == "Polygon" and p.area > 5000:
                ui.append({"type": kind, "contour": [to_game(x, y, oalt)[0::2] for x, y in p.exterior.coords[:-1]]})
    cote = {"meta": {**meta, "niveau_mer_y": sea_y,
                     "doc": "Points [x, y, z] jeu. dalles_mer : contours en mètres locaux [x, z] autour de 'centre'."},
            "trait_de_cote": cotes, "falaises": falaises_out, "plages": plages_out,
            "dalles_mer": dalles_mer, "zones_carte": ui}
    json.dump(cote, open(out / "cote.json", "w", encoding="utf-8"), ensure_ascii=False)
    print(f"côte : {sum(g.length for g in lignes) / 1000:.1f} km, {len(falaises_out)} falaises, "
          f"{len(plages_out)} plages, {len(dalles_mer)} dalles de mer, niveau de la mer y = {sea_y}")

    # --- rasters de classes
    meta_t = dict(driver="GTiff", width=G.w, height=G.h, count=1, dtype="uint8", crs=UTM,
                  transform=G.transform, compress="deflate")
    with rasterio.open(out / "sol_classes.tif", "w", **meta_t) as f:
        f.write(cls, 1)
    with gzip.open(out / "sol_classes.bin.gz", "wb") as f:
        f.write(cls.tobytes())
    hdr = {"largeur": G.w, "hauteur": G.h, "resolution_m": G.res,
           "coin_nord_ouest_jeu_xz": [round((G.xmin - ox) * scale, 2), round(-(G.ymax - oy) * scale, 2)],
           "ordre": "lignes du nord au sud, colonnes d'ouest en est, un octet par cellule",
           "classes": C}
    json.dump(hdr, open(out / "sol_classes.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    zone_m = dans_zone | ~land_mask   # terres de la zone + mer de la grille
    stats = {"surface_zone_km2": round(zone_m.sum() * G.res ** 2 / 1e6, 1),
             "terres_zone_km2": round(float((dans_zone & land_mask).sum() * G.res ** 2 / 1e6), 1),
             "classes_km2": {k: round(float(((cls == v) & zone_m).sum() * G.res ** 2 / 1e6), 2) for k, v in C.items()},
             "arbres": len(out_trees), "arbres_par_espece": counts,
             "arbres_par_source": {s: sum(1 for t in out_trees if t["s"] == s) for s in ("osm_arbre", "osm_rangee", "rue_ndvi", "satellite")},
             "arbres_hors_parcs_par_distance_route": {f"<= {k} m": sum(1 for t in out_trees if t["s"] == "satellite" and t["c"] not in ("parc", "jardin_essai") and t["d"] <= k) for k in (20, 40, 60, 90, 120)},
             "dalles_terrain": len(patches), "dalles_mer": len(dalles_mer),
             "trait_de_cote_km": round(sum(g.length for g in lignes) / 1000, 1),
             "falaises": len(falaises_out), "plages": len(plages_out), "niveau_mer_y_jeu": sea_y,
             "sentinel2": graw.get("sentinel2")}
    json.dump(stats, open(out / "stats.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    if args.preview:
        preview(pathlib.Path(args.preview), cfg, cls, G, out_trees, ox, oy, scale, lignes, falaise_segments,
                roads_gpkg, dalles=patches, zone=zone_utm)


def preview(dst, cfg, cls, G, trees, ox, oy, scale, lignes, falaises, roads, dalles, zone=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch
    dst.mkdir(parents=True, exist_ok=True)
    classes = cfg["classes"]
    cols = ["#000000"] * 256
    for k, v in classes.items():
        cols[v["code"]] = v["couleur"]
    cmap = ListedColormap(cols)
    ext = [G.xmin, G.xmax, G.ymin, G.ymax]
    fig, ax = plt.subplots(figsize=(18, 18 * (G.ymax - G.ymin) / (G.xmax - G.xmin) + 1))
    ax.imshow(cls, cmap=cmap, vmin=0, vmax=255, extent=ext, interpolation="nearest")
    for g in lignes:
        ax.plot(*g.xy, color="white", lw=0.8)
    for g in falaises:
        ax.plot(*g.xy, color="#ff3030", lw=2)
    roads.plot(ax=ax, color="#333333", lw=0.3)
    for z in getattr(zone, "geoms", [zone]) if zone is not None else []:
        ax.plot(*z.exterior.xy, color="black", lw=1.2, ls="--")
    ax.legend(handles=[Patch(color=v["couleur"], label=k.replace("_", " ")) for k, v in classes.items()]
              + [Patch(color="#ff3030", label="falaise")], loc="lower left", fontsize=11, framealpha=0.9)
    ax.set_title("Classes de sol (WorldCover 10 m + Sentinel-2 + OSM) ; tirets : limite de la wilaya", fontsize=14)
    ax.set_xlim(G.xmin, G.xmax)
    ax.set_ylim(G.ymin, G.ymax)
    ax.set_axis_off()
    fig.tight_layout()
    fig.savefig(dst / "nature_classes.png", dpi=80)
    plt.close(fig)

    couleurs = {"pin_alep": "#1f5f2a", "eucalyptus": "#7fa65a", "washingtonia": "#e07b00",
                "phoenix": "#c23b22", "ficus": "#2f7fd0"}
    fig, axs = plt.subplots(2, 1, figsize=(18, 21))
    full = ((G.xmin + G.xmax) / 2, (G.ymin + G.ymax) / 2, (G.xmax - G.xmin) / 2)
    for ax, (cx, cy, half) in zip(axs, (full, (ox + 1300, oy - 4000, 1100))):
        ax.imshow(cls, cmap=cmap, vmin=0, vmax=255, extent=ext, interpolation="nearest", alpha=0.45)
        roads.plot(ax=ax, color="#555555", lw=0.6)
        for e, c in couleurs.items():
            pts = np.array([[t["p"][0] / scale + ox, oy - t["p"][2] / scale] for t in trees if t["e"] == e])
            if len(pts):
                ax.scatter(pts[:, 0], pts[:, 1], s=0.05 if half > 2000 else 5, color=c,
                           label=f"{cfg['especes'][e]['nom']} ({len(pts)})")
        ax.set_xlim(cx - half, cx + half)
        ax.set_ylim(cy - half * 0.75, cy + half * 0.75) if half < 2000 else ax.set_ylim(G.ymin, G.ymax)
        ax.set_axis_off()
    axs[0].legend(loc="lower left", fontsize=11, markerscale=12, framealpha=0.9)
    axs[0].set_title(f"{len(trees)} arbres placés", fontsize=14)
    axs[1].set_title("Zoom : Jardin d'Essai du Hamma et Belouizdad", fontsize=14)
    fig.tight_layout()
    fig.savefig(dst / "nature_arbres.png", dpi=72)
    plt.close(fig)


if __name__ == "__main__":
    main()
