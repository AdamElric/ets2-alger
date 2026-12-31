"""Définitions du mod : pays Algérie, villes, entreprises des sites, et choix des prefabs.

Entrées : catalogue du jeu (AlgerMapGen --game ... --catalog game_catalog.json), network_game.json
(villes, pays et sites de scripts/23_sites.py).
Sorties :
  <mod>/def/country.dz_alger.sii, <mod>/def/city.dz_alger.sii (+ def/city/<ville>.sii),
  <mod>/def/company/<entreprise>/editor/<ville>.sii,
  entreprises_resolues.json (prefab, .ppd et entreprise de chaque rôle, pour AlgerMapGen --entreprises).

Les unités sont recopiées d'une ville et d'un pays du jeu (français de préférence) : mêmes champs,
dans la forme exacte du jeu installé ; seuls nom, pays, code et identifiant changent. Les
entreprises sont celles du jeu (avec leurs cargaisons) : on ajoute seulement nos villes à leur liste.
"""
import argparse
import json
import pathlib
import re

ap = argparse.ArgumentParser()
ap.add_argument("--catalog", default="game_catalog.json")
ap.add_argument("--network", default="data/processed/network_game.json")
ap.add_argument("--mod", default="mod")
ap.add_argument("--out", default="entreprises_resolues.json")
args = ap.parse_args()

cat = json.load(open(args.catalog, encoding="utf-8"))
net = json.load(open(args.network, encoding="utf-8"))
mod = pathlib.Path(args.mod)

ROLES = {
    "port": r"port|harbo|dock|contain|ferry_term|terminal",
    "usine": r"factory|plant|fabri|mill|cement|steel|chem|food_prod|brewery|metal",
    "entrepot": r"warehouse|logist|depot|storage|distrib|cargo",
    "commerce": r"supermarket|hypermarket|market|retail|shop|mall|store",
}
CARBURANT = r"gas_?station|fuel|petrol|benzin"


def last(name):
    return name.split(".")[-1]


prefab_ppd = {last(u["name"]): u["attrs"].get("prefab_desc") for u in cat if u["class"] == "prefab_model"}
# prefabs de chaque entreprise (fichiers editor)
co_prefabs = {}
co_unit = {}
for u in cat:
    if u.get("company") and u["class"].startswith("company_def"):
        p = u["attrs"].get("prefab")
        toks = p if isinstance(p, list) else [p] if p else []
        co_prefabs.setdefault(u["company"], []).extend(t.strip('"') for t in toks if t)
        co_unit.setdefault(u["company"], u)

roles = {}
pris = set()
for role, rx in ROLES.items():
    r = re.compile(rx, re.I)
    best = None
    for co, toks in co_prefabs.items():
        for t in toks:
            ppd = prefab_ppd.get(t) or ""
            score = (2 if r.search(ppd) else 0) + (1 if r.search(co) else 0) - (1 if co in pris else 0)
            if score > 0 and (best is None or score > best[0]):
                best = (score, co, t, ppd)
    if best:
        _, co, t, ppd = best
        pris.add(co)
        roles[role] = {"prefab": t, "ppd": ppd, "company": co}
# rôle sans entreprise trouvée : on se rabat sur un rôle voisin
for role, repli in (("commerce", ["entrepot", "usine"]), ("usine", ["entrepot"]), ("entrepot", ["usine"]), ("port", ["entrepot"])):
    if role not in roles:
        for r2 in repli:
            if r2 in roles:
                roles[role] = dict(roles[r2])
                break
rx = re.compile(CARBURANT, re.I)
gas = sorted([(t, p) for t, p in prefab_ppd.items() if p and rx.search(p) and "company" not in p], key=lambda x: len(x[1]))
if gas:
    roles["carburant"] = {"prefab": gas[0][0], "ppd": gas[0][1], "company": ""}
json.dump({"roles": roles}, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("rôles :", {k: (v["company"], v["prefab"]) for k, v in roles.items()},
      "| sans prefab :", [r for r in list(ROLES) + ["carburant"] if r not in roles])


def unit_text(cls, name, sii, override):
    lines = [f"{cls} : {name}", "{"]
    vals = dict(sii)
    vals.update(override)
    for k, v in vals.items():
        if v is None:
            continue
        if isinstance(v, list):
            for x in v:
                lines.append(f"\t{k}[]: {x}")
        else:
            lines.append(f"\t{k}: {v}")
    lines.append("}")
    return "\n".join(lines)


def q(s):
    return '"' + s.replace('"', '\\"') + '"'


def write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("SiiNunit\n{\n" + body + "\n}\n", encoding="utf-8")


def write_inc(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body + "\n", encoding="utf-8")


# pays : copie de la France (ou du premier pays trouvé)
pays = net["pays"]
countries = [u for u in cat if u["class"] == "country_data"]
if countries:
    ref = next((u for u in countries if last(u["name"]) == "france"), countries[0])
    ids = [int(u["attrs"].get("country_id", 0)) for u in countries if str(u["attrs"].get("country_id", "")).isdigit()]
    ov = {"name": q(pays["nom"]), "country_code": q(pays["code"]), "country_id": str(max(ids + [0]) + 1)}
    for k in list(ref["sii"]):
        if k in ("name_localized",):
            ov[k] = None
        if k == "iso_country_code":
            ov[k] = q(pays["code"].lower())
    write(mod / "def" / "country.dz_alger.sii", unit_text("country_data", f"country.data.{pays['token']}", ref["sii"], ov))
else:
    print("pas de country_data dans le catalogue : pays non écrit")

# villes : copie d'une ville française
cities = [u for u in cat if u["class"] == "city_data"]
inc = []
if cities:
    ref = next((u for u in cities if u["attrs"].get("country") == "france"), cities[0])
    for v in net["villes"]:
        ov = {"city_name": q(v["nom"]), "country": pays["token"], "city_name_localized": None,
              "short_city_name": None}  # pas de sort_name : refusé par le jeu 1.62
        if "population" in ref["sii"]:
            ov["population"] = str(v.get("population", 50000))
        # fichier inclus par @include : unités seules, sans en-tête SiiNunit (sinon le jeu refuse)
        write_inc(mod / "def" / "city" / f"{v['token']}.sii", unit_text("city_data", f"city.{v['token']}", ref["sii"], ov))
        inc.append(f'@include "city/{v["token"]}.sii"')
    (mod / "def").mkdir(parents=True, exist_ok=True)
    (mod / "def" / "city.dz_alger.sii").write_text("SiiNunit\n{\n" + "\n".join(inc) + "\n}\n", encoding="utf-8")
else:
    print("pas de city_data dans le catalogue : villes non écrites")

# entreprises : nos villes ajoutées aux entreprises choisies
n_co = 0
for s in net.get("sites", []):
    r = roles.get(s["role"])
    if not r or not r["company"]:
        continue
    co, city = r["company"], s["ville"]
    u = co_unit[co]
    ref_city = pathlib.PurePosixPath(u["file"]).stem
    name = u["name"].replace(ref_city, city) if ref_city in u["name"] else f".{co}.{city}"
    ov = {"city": city}
    p = mod / "def" / "company" / co / "editor" / f"{city}.sii"
    if not p.exists():
        write(p, unit_text(u["class"], name, u["sii"], ov))
        n_co += 1
print(f"définitions -> {mod}/def : pays, {len(inc)} villes, {n_co} fichiers d'entreprise")
