"""Textures procédurales des façades d'Alger (PNG, tuilables), générées sans aucune image source.

Deux familles :
  - textures « matière » qui se répètent au mètre (enduit, chaux, brique, tuiles, béton,
    bardage, toit-terrasse, marbre, asphalte) : `tile_m` = taille d'un motif en mètres ;
  - textures « élément » plaquées une fois par quad (vitre avec reflets et croisillons,
    volet à lames, porte en bois, rideau métallique, store) ;
  - textures « façade » pour les LOD lointains : un module d'étage x une travée par style
    (fenêtre, volets, balcon peints dans l'image).

Usage : python scripts/11_textures.py --out data/processed/textures [--size 512]
Écrit aussi <out>/textures.json (matériau -> fichier, mode, taille du motif).
"""
import argparse
import json
import pathlib

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

RNG = np.random.default_rng(1954)


def fbm(n, octaves=5, base=4, seed=0):
    """Bruit fractal tuilable (somme d'octaves de bruit de valeur interpolé)."""
    rng = np.random.default_rng(seed)
    out = np.zeros((n, n))
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        k = base * 2 ** o
        g = rng.random((k, k))
        # rend tuilable : on interpole sur une grille périodique
        g2 = np.pad(g, ((0, 1), (0, 1)), mode="wrap")
        xs = np.linspace(0, k, n, endpoint=False)
        x0 = xs.astype(int); fx = xs - x0
        fx = fx * fx * (3 - 2 * fx)
        a = g2[x0][:, x0]; b = g2[x0][:, x0 + 1]; c = g2[x0 + 1][:, x0]; d = g2[x0 + 1][:, x0 + 1]
        fy = fx[:, None]; fxx = fx[None, :]
        layer = (a * (1 - fxx) + b * fxx) * (1 - fy) + (c * (1 - fxx) + d * fxx) * fy
        out += amp * layer
        tot += amp
        amp *= 0.5
    return out / tot


def colorize(noise, rgb, var=0.08, dark=None):
    rgb = np.array(rgb, float) / 255
    n = (noise - noise.mean()) / (noise.std() + 1e-9)
    img = rgb[None, None, :] * (1 + var * n[..., None])
    if dark is not None:
        img *= (1 - dark[..., None])
    return Image.fromarray((np.clip(img, 0, 1) * 255).astype("uint8"))


def plaster(n, rgb, seed, grime=0.12):
    base = fbm(n, 6, 4, seed)
    fine = fbm(n, 3, 64, seed + 1)
    # salissures verticales (coulures) plus marquées en bas de motif
    streak = np.repeat(fbm(n, 4, 8, seed + 2)[:1], n, axis=0)
    yy = np.linspace(0, 1, n)[:, None]
    dark = grime * 0.6 * np.clip(streak - 0.5, 0, 1) * (0.3 + yy)
    return colorize(base * 0.5 + fine * 0.5, rgb, 0.03, dark)


def brick(n, seed):
    img = Image.new("RGB", (n, n), (186, 176, 160))  # joints de mortier
    d = ImageDraw.Draw(img)
    rows, cols = 16, 4  # motif de 1 m : briques creuses algériennes ~25 x 6 cm
    bh, bw = n / rows, n / cols
    rng = np.random.default_rng(seed)
    for r in range(rows):
        off = (bw / 2) * (r % 2)
        for c in range(-1, cols + 1):
            x0 = c * bw + off + 2; y0 = r * bh + 2
            col = (np.array([172, 84, 54]) * rng.uniform(0.8, 1.1)).astype(int)
            d.rectangle([x0, y0, x0 + bw - 4, y0 + bh - 4], fill=tuple(col))
    noise = fbm(n, 4, 16, seed)
    a = np.asarray(img).astype(float) * (0.9 + 0.2 * noise[..., None])
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"))


def tiles_roof(n, seed):
    img = Image.new("RGB", (n, n), (120, 50, 34))
    d = ImageDraw.Draw(img)
    rows, cols = 8, 6
    rng = np.random.default_rng(seed)
    for r in range(rows):
        for c in range(cols + 1):
            x0 = c * n / cols - (n / cols / 2) * (r % 2)
            y0 = r * n / rows
            col = (np.array([176, 78, 50]) * rng.uniform(0.82, 1.08)).astype(int)
            d.rounded_rectangle([x0 + 2, y0, x0 + n / cols - 2, y0 + n / rows - 3], radius=n // 40,
                                fill=tuple(col))
            d.line([x0 + 2, y0 + n / rows - 4, x0 + n / cols - 2, y0 + n / rows - 4], fill=(90, 36, 24), width=3)
    return img.filter(ImageFilter.GaussianBlur(0.6))


def cladding(n, rgb, seed):
    noise = fbm(n, 4, 8, seed)
    x = np.arange(n)
    ribs = 0.5 + 0.5 * np.cos(2 * np.pi * x / (n / 16))
    shade = 0.82 + 0.18 * ribs[None, :]
    rgb = np.array(rgb, float) / 255
    img = rgb[None, None] * shade[..., None] * (0.95 + 0.1 * noise[..., None])
    return Image.fromarray((np.clip(img, 0, 1) * 255).astype("uint8"))


def concrete(n, rgb, seed):
    img = colorize(fbm(n, 6, 8, seed), rgb, 0.045)
    d = ImageDraw.Draw(img)
    for k in range(0, n, n // 2):  # joints de banches
        d.line([0, k, n, k], fill=tuple(int(c * 0.8) for c in rgb), width=2)
    return img


def roof_terrace(n, seed):
    base = colorize(fbm(n, 6, 4, seed), (196, 190, 178), 0.06)
    a = np.asarray(base).astype(float)
    stains = fbm(n, 4, 3, seed + 5)
    a *= (1 - 0.25 * np.clip(stains - 0.55, 0, 1)[..., None] * 3)
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"))


def glass(n, seed, mullions=True):
    yy = np.linspace(0, 1, n)[:, None]
    xx = np.linspace(0, 1, n)[None, :]
    sky = np.array([0.30, 0.40, 0.52]) * (1 - 0.5 * yy[..., None]) + np.array([0.10, 0.12, 0.14]) * yy[..., None]
    refl = 0.25 * np.clip(np.sin((xx + yy * 0.6) * 9) - 0.6, 0, 1)
    img = sky + refl[..., None]
    img = Image.fromarray((np.clip(img, 0, 1) * 255).astype("uint8"))
    d = ImageDraw.Draw(img)
    w = max(4, n // 28)
    d.rectangle([0, 0, n - 1, n - 1], outline=(236, 234, 228), width=w * 2)  # dormant
    if mullions:
        d.line([n / 2, 0, n / 2, n], fill=(236, 234, 228), width=w)
        for k in (1, 2):
            d.line([0, n * k / 3, n, n * k / 3], fill=(236, 234, 228), width=w // 2 + 1)
    return img


def shutter(n, rgb):
    img = Image.new("RGB", (n, n), tuple(int(c * 0.75) for c in rgb))
    d = ImageDraw.Draw(img)
    slats = 22
    for k in range(slats):
        y0 = k * n / slats
        d.rectangle([n * 0.06, y0 + 1, n * 0.94, y0 + n / slats * 0.7], fill=tuple(rgb))
        d.line([n * 0.06, y0 + n / slats * 0.7, n * 0.94, y0 + n / slats * 0.7],
               fill=tuple(int(c * 0.55) for c in rgb), width=2)
    noise = fbm(n, 4, 8, 7)
    a = np.asarray(img).astype(float) * (0.9 + 0.2 * noise[..., None])
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"))


def door_wood(n, rgb, seed):
    img = colorize(fbm(n, 5, 4, seed) * 0.5 + np.tile(np.linspace(0, 1, n), (n, 1)) % 0.2 * 2.5, rgb, 0.12)
    d = ImageDraw.Draw(img)
    for x0, y0, x1, y1 in [(0.1, 0.06, 0.45, 0.45), (0.55, 0.06, 0.9, 0.45), (0.1, 0.55, 0.45, 0.94),
                           (0.55, 0.55, 0.9, 0.94)]:
        d.rectangle([x0 * n, y0 * n, x1 * n, y1 * n], outline=tuple(int(c * 0.6) for c in rgb), width=n // 64)
    d.ellipse([0.47 * n, 0.5 * n, 0.53 * n, 0.56 * n], fill=(190, 160, 80))
    return img


def rolling_shutter(n, rgb):
    img = Image.new("RGB", (n, n), tuple(rgb))
    d = ImageDraw.Draw(img)
    for k in range(0, n, n // 40):
        d.line([0, k, n, k], fill=tuple(int(c * 0.7) for c in rgb), width=2)
    return img


def awning(n, rgb):
    img = Image.new("RGB", (n, n), (240, 236, 228))
    d = ImageDraw.Draw(img)
    for k in range(0, 8, 2):
        d.rectangle([k * n / 8, 0, (k + 1) * n / 8, n], fill=tuple(rgb))
    return img


def wrought_iron(n):
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = (30, 30, 32, 255)
    w = max(3, n // 64)
    d.rectangle([0, 0, n, w * 2], fill=c)
    d.rectangle([0, n - w * 2, n, n], fill=c)
    for k in range(0, 9):
        x = k * n / 8
        d.line([x, 0, x, n], fill=c, width=w)
        d.arc([x - n / 16, n * 0.35, x + n / 16, n * 0.65], 0, 360, fill=c, width=w)  # volutes
    return img


def facade_module(n, style):
    """Une travée x un étage peinte, pour les LOD lointains."""
    wall = {"centre_colonial": (242, 240, 232), "casbah": (250, 250, 246), "immeuble": (236, 226, 200),
            "grand_ensemble": (214, 200, 176), "maison": (236, 226, 200), "villa": (242, 240, 232),
            "industriel": (150, 158, 166), "equipement": (236, 226, 200), "petit_bati": (214, 200, 176)}[style]
    img = plaster(n, wall, 11 + len(style), grime=0.08) if style != "industriel" else cladding(n, wall, 3)
    d = ImageDraw.Draw(img)
    g = glass(n // 2, 1)
    spec = {"centre_colonial": (0.28, 0.12, 0.72, 0.85, "volet_bleu", True),
            "casbah": (0.4, 0.4, 0.6, 0.62, None, False),
            "immeuble": (0.27, 0.32, 0.73, 0.75, "volet_brun", False),
            "grand_ensemble": (0.25, 0.3, 0.75, 0.75, None, False),
            "maison": (0.3, 0.32, 0.7, 0.72, "volet_bleu", False),
            "villa": (0.3, 0.28, 0.7, 0.72, "volet_vert", False),
            "industriel": (0.1, 0.15, 0.9, 0.35, None, False),
            "equipement": (0.18, 0.25, 0.82, 0.8, None, False),
            "petit_bati": (0.35, 0.35, 0.65, 0.6, None, False)}[style]
    x0, y0, x1, y1, sh, bal = spec
    box = [int(x0 * n), int(y0 * n), int(x1 * n), int(y1 * n)]
    img.paste(g.resize((box[2] - box[0], box[3] - box[1])), box[:2])
    if sh:
        col = {"volet_bleu": (40, 92, 150), "volet_brun": (110, 74, 50), "volet_vert": (52, 110, 80)}[sh]
        s = shutter(64, col)
        wsh = int((x1 - x0) * n / 2)
        img.paste(s.resize((wsh, box[3] - box[1])), (box[0] - wsh, box[1]))
        img.paste(s.resize((wsh, box[3] - box[1])), (box[2], box[1]))
    if bal:
        d.rectangle([0, int(0.86 * n), n, int(0.9 * n)], fill=(228, 224, 214))
        iron = wrought_iron(n).resize((n, int(0.22 * n)))
        img.paste(iron, (0, int(0.64 * n)), iron)
    return img


MATTER = {  # matériau : (générateur, taille du motif en m)
    "mur_blanc": (lambda n: plaster(n, (242, 240, 232), 1), 3.0),
    "mur_creme": (lambda n: plaster(n, (236, 226, 200), 2), 3.0),
    "mur_ocre": (lambda n: plaster(n, (222, 196, 150), 3), 3.0),
    "mur_jaune": (lambda n: plaster(n, (238, 222, 170), 4), 3.0),
    "mur_beige": (lambda n: plaster(n, (214, 200, 176), 5), 3.0),
    "mur_rose": (lambda n: plaster(n, (232, 204, 190), 6), 3.0),
    "mur_chaux": (lambda n: plaster(n, (250, 250, 246), 7, grime=0.18), 2.5),
    "mur_gris": (lambda n: plaster(n, (176, 178, 176), 8), 3.0),
    "corniche": (lambda n: plaster(n, (228, 224, 214), 9, grime=0.05), 1.5),
    "beton_clair": (lambda n: concrete(n, (214, 210, 200), 10), 3.0),
    "beton": (lambda n: concrete(n, (150, 148, 142), 11), 3.0),
    "brique": (lambda n: brick(n, 12), 1.0),
    "tuile": (lambda n: tiles_roof(n, 13), 2.0),
    "bardage": (lambda n: cladding(n, (150, 158, 166), 14), 2.0),
    "metal_gris": (lambda n: cladding(n, (120, 124, 128), 15), 2.0),
    "toit_terrasse": (lambda n: roof_terrace(n, 16), 6.0),
    "marbre": (lambda n: colorize(fbm(n, 6, 3, 17), (236, 232, 224), 0.025), 2.0),
    "bandeau_bleu": (lambda n: plaster(n, (70, 120, 170), 18, grime=0.04), 3.0),
    "bandeau_rouge": (lambda n: plaster(n, (170, 80, 70), 19, grime=0.04), 3.0),
    "bandeau_jaune": (lambda n: plaster(n, (222, 178, 70), 29, grime=0.04), 3.0),
    "bandeau_bordeaux": (lambda n: plaster(n, (118, 46, 52), 30, grime=0.04), 3.0),
    "bandeau_vert": (lambda n: plaster(n, (64, 138, 136), 31, grime=0.04), 3.0),
    "zinc": (lambda n: cladding(n, (118, 126, 134), 32), 1.0),
    "mur_saumon": (lambda n: plaster(n, (226, 170, 140), 33), 3.0),
    "mur_sable": (lambda n: plaster(n, (216, 192, 150), 34), 3.0),
    "mur_turquoise": (lambda n: plaster(n, (70, 186, 190), 35, grime=0.06), 3.0),
    "mur_bleu_vif": (lambda n: plaster(n, (60, 110, 200), 36, grime=0.06), 3.0),
    "mur_jaune_vif": (lambda n: plaster(n, (240, 200, 60), 37, grime=0.06), 3.0),
    "mur_orange": (lambda n: plaster(n, (232, 140, 70), 38, grime=0.06), 3.0),
    "dome_blanc": (lambda n: plaster(n, (246, 244, 238), 20, grime=0.06), 4.0),
    "dome_vert": (lambda n: plaster(n, (60, 130, 100), 24, grime=0.04), 4.0),
    "metal_blanc": (lambda n: cladding(n, (226, 228, 230), 25), 1.0),
    "fer_beton": (lambda n: colorize(fbm(n, 4, 16, 26), (90, 60, 48), 0.15), 1.0),
    "bronze": (lambda n: colorize(fbm(n, 4, 8, 27), (150, 110, 60), 0.08), 1.0),
    "flamme": (lambda n: colorize(fbm(n, 4, 4, 28), (255, 150, 40), 0.1), 1.0),
}
ELEMENT = {  # matériau : générateur (plaqué 0..1 sur chaque quad)
    "vitre": lambda n: glass(n, 1),
    "vitre_boutique": lambda n: glass(n, 2, mullions=False),
    "volet_bleu": lambda n: shutter(n, (40, 92, 150)),
    "volet_vert": lambda n: shutter(n, (52, 110, 80)),
    "volet_brun": lambda n: shutter(n, (110, 74, 50)),
    "porte_bois": lambda n: door_wood(n, (110, 70, 42), 21),
    "porte_bleue": lambda n: door_wood(n, (34, 88, 150), 22),
    "porte_verte": lambda n: door_wood(n, (44, 108, 76), 23),
    "porte_garage": lambda n: rolling_shutter(n, (130, 136, 140)),
    "store": lambda n: awning(n, (180, 60, 50)),
    "store_vert": lambda n: awning(n, (50, 120, 80)),
    "fer_forge": lambda n: wrought_iron(n),
}
STYLES = ["centre_colonial", "casbah", "immeuble", "grand_ensemble", "maison", "villa", "industriel",
          "equipement", "petit_bati"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/processed/textures")
    ap.add_argument("--size", type=int, default=512)
    a = ap.parse_args()
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    index = {}
    for name, (gen, tile) in MATTER.items():
        gen(a.size).save(out / f"{name}.png")
        index[name] = {"file": f"{name}.png", "mode": "monde", "tile_m": tile}
    for name, gen in ELEMENT.items():
        gen(a.size).save(out / f"{name}.png")
        index[name] = {"file": f"{name}.png", "mode": "quad"}
    for st in STYLES:
        facade_module(a.size, st).save(out / f"facade_{st}.png")
        index[f"facade_{st}"] = {"file": f"facade_{st}.png", "mode": "facade"}
    json.dump(index, open(out / "textures.json", "w"), indent=1)
    # planche de contrôle
    names = list(index)
    cols = 8
    rows = (len(names) + cols - 1) // cols
    th = 160
    sheet = Image.new("RGB", (cols * th, rows * (th + 18)), (40, 40, 40))
    d = ImageDraw.Draw(sheet)
    for i, nm in enumerate(names):
        im = Image.open(out / index[nm]["file"]).convert("RGBA").resize((th - 8, th - 8))
        bg = Image.new("RGBA", im.size, (200, 200, 200, 255)); bg.alpha_composite(im)
        x, y = (i % cols) * th, (i // cols) * (th + 18)
        sheet.paste(bg.convert("RGB"), (x + 4, y + 4))
        d.text((x + 6, y + th - 2), nm, fill=(230, 230, 230))
    sheet.save(out / "_planche.png")
    print(f"{len(index)} textures -> {out}")


if __name__ == "__main__":
    main()
