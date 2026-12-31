"""Assemble le mod ETS2 « Alger » en un fichier .scs prêt à activer.

Le .scs est une archive zip : manifest.sii à la racine, puis map/, def/, model/, material/...
Ce script rassemble ce que produisent les autres étapes :
  --map       dossier de sortie d'AlgerMapGen (alger.mbd + alger/), après AlgerNatureGen si la
              nature est faite (elle modifie la même carte) ;
  --defs      dossier « mod » de scripts/24_mod_defs.py (def/country, def/city, def/company) ;
  --panneaux  dossier de scripts/25_panneaux.py (model.dz_alger.sii) ;
  --modeles   dossier(s) de modèles déjà convertis en .pmd/.pmg/.tobj/.dds par les SCS Conversion
              Tools (Windows), par exemple <projet>/base de la conversion : copiés tels quels.
Sans --modeles, le .scs contient la carte et les définitions mais pas les modèles 3D maison
(panneaux, bâtiments) : la carte se charge, les panneaux manquent (avertissements dans game.log).

Usage : python scripts/26_package.py --map <map> --defs <mod> --panneaux data/processed/panneaux \
          [--modeles <conv>/base] --out alger.scs
"""
import argparse
import pathlib
import shutil
import zipfile

ap = argparse.ArgumentParser()
ap.add_argument("--map", required=True)
ap.add_argument("--map-name", default="alger")
ap.add_argument("--defs", required=True)
ap.add_argument("--panneaux", default=None)
ap.add_argument("--modeles", nargs="*", default=[])
ap.add_argument("--def-world", nargs="*", default=[], help="autres définitions à mettre dans def/world/ (ex. model.alger_nature.sii)")
ap.add_argument("--version", default="0.1")
ap.add_argument("--version-jeu", default="1.62", help="version majeure du jeu visée, ex. 1.62 : le manifest déclare « 1.62.* » (seul joker admis par le jeu : « .* » final)")
ap.add_argument("--out", default="alger.scs")
ap.add_argument("--dossier", default=None, help="écrit aussi le mod décompressé ici (pour le dossier mod/ en test)")
args = ap.parse_args()

files = {}  # chemin dans l'archive -> fichier source ou texte


def add_tree(src, dest_prefix, skip=(".blend", ".blend1", ".pim", ".pit", ".pis", ".pix", ".pia", ".pip", ".log")):
    src = pathlib.Path(src)
    for p in src.rglob("*"):
        if p.is_file() and p.suffix.lower() not in skip:
            files[f"{dest_prefix}{p.relative_to(src).as_posix()}"] = p


m = pathlib.Path(args.map)
if (m / f"{args.map_name}.mbd").exists():  # carte « europe » : on garde le .mbd du jeu, secteurs seuls
    files[f"map/{args.map_name}.mbd"] = m / f"{args.map_name}.mbd"
add_tree(m / args.map_name, f"map/{args.map_name}/")
add_tree(pathlib.Path(args.defs) / "def", "def/")
if args.panneaux:
    files["def/world/model.dz_alger.sii"] = pathlib.Path(args.panneaux) / "model.dz_alger.sii"
    # icône du gestionnaire de mods : un panneau d'entrée d'Alger
    ico = pathlib.Path(args.panneaux) / "icon.jpg"
    if ico.exists():
        files["icon.jpg"] = ico
for f in args.def_world:
    files[f"def/world/{pathlib.Path(f).name}"] = pathlib.Path(f)
for d in args.modeles:
    add_tree(d, "")
manifest = f'''SiiNunit
{{
mod_package : .package_name
{{
	package_version: "{args.version}"
	display_name: "Alger 1:1 (Algérie)"
	author: "Projet ets2-alger"
	category[]: "map"
	icon: "icon.jpg"
	description_file: "description.txt"
	compatible_versions[]: "{args.version_jeu}.*"
}}
}}
'''
description = ("Carte de la wilaya d'Alger à l'échelle 1:1, générée à partir de données libres "
               "(OpenStreetMap via Overture Maps, Copernicus DEM, Google Open Buildings).\n"
               "Villes : Alger, Rouiba, Oued Smar, Zéralda. Panneaux bilingues arabe / français.\n"
               "Données © OpenStreetMap contributors (ODbL).\n")
n_modeles = sum(1 for k in files if k.endswith(".pmd"))
with zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("manifest.sii", manifest)
    z.writestr("description.txt", description)
    for arc, src in sorted(files.items()):
        z.write(src, arc)
if args.dossier:
    d = pathlib.Path(args.dossier)
    if d.exists():
        shutil.rmtree(d)
    with zipfile.ZipFile(args.out) as z:
        z.extractall(d)
size = pathlib.Path(args.out).stat().st_size / 1e6
print(f"{args.out} : {len(files) + 2} fichiers, {size:.1f} Mo ; {n_modeles} modèles .pmd"
      + ("" if n_modeles else " (aucun : convertir les modèles avec les SCS Conversion Tools puis passer --modeles)"))
