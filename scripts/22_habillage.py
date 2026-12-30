"""Choisit les jetons d'habillage des routes dans le catalogue du jeu.

Entrée : le catalogue écrit sur le PC du joueur par
  AlgerMapGen <network_game.json> <dossier map> --game "<dossier ETS2>" --catalog game_catalog.json
et les préférences de config/habillage.json. Sortie : habillage_resolu.json, lu par
  AlgerMapGen ... --habillage habillage_resolu.json
avec, pour chaque choix, les 5 meilleurs candidats trouvés (pour corriger à la main si besoin).

Familles de jetons (classe) : road = type de route (road_look.template.sii, road_look.sii),
road_look, variant, edge, railing, traffic_rule ; reconnues d'après le fichier et la classe SII.
"""
import argparse
import json
import re

ap = argparse.ArgumentParser()
ap.add_argument("--catalog", default="game_catalog.json")
ap.add_argument("--config", default="config/habillage.json")
ap.add_argument("--out", default="habillage_resolu.json")
args = ap.parse_args()

cat = json.load(open(args.catalog, encoding="utf-8"))
cfg = json.load(open(args.config, encoding="utf-8"))


def famille(u):
    f, c = u["file"].lower(), u["class"].lower()
    if "traffic_rule" in f or "traffic_rule" in c:
        return "traffic_rule"
    if "railing" in f or "railing" in c:
        return "railing"
    if "edge" in c:
        return "edge"
    if "variant" in c:
        return "variant"
    if c.startswith("road_look") and "template" not in c and "road_look.template" not in f:
        # unité road_look : type de route ancien (legacy) ; on la compte aussi comme type de route
        return "road"
    if "road_look" in f or c.startswith("road_template") or "template" in c:
        return "road"
    if c.startswith("road") and "look" in c:
        return "road_look"
    return None


def jeton(u):
    n = u["name"]
    return n.split(".", 1)[1] if "." in n else n


par_famille = {}
for u in cat:
    fam = famille(u)
    if fam:
        par_famille.setdefault(fam, []).append(u)
# looks : dans le jeu, les looks de route sont souvent des unités road_look_*, sinon on prend les types
par_famille.setdefault("road_look", par_famille.get("road", []))
print({k: len(v) for k, v in par_famille.items()})


def choisir(spec):
    units = par_famille.get(spec["classe"], [])
    textes = [(jeton(u), str(u["attrs"].get("name", "")).lower()) for u in units]
    if spec.get("exclure"):
        ex = re.compile(spec["exclure"], re.I)
        textes = [(t, n) for t, n in textes if not (ex.search(t) or ex.search(n))]
    for motif in spec["motifs"]:
        rx = re.compile(motif, re.I)
        trouves = list(dict.fromkeys(t for t, n in textes if rx.search(t) or rx.search(n)))
        if trouves:
            trouves.sort(key=len)
            return trouves[0], trouves[:5], motif
    return spec.get("defaut"), [], None


out = {"classes": {}, "_candidats": {}}
for cls, prefs in cfg["classes"].items():
    o = {"dual": prefs.get("dual", False)}
    for k, spec in prefs.items():
        if isinstance(spec, dict) and "motifs" in spec:
            tok, cands, motif = choisir(spec)
            o[k] = tok
            out["_candidats"][f"{cls}.{k}"] = {"choisi": tok, "motif": motif, "autres": cands}
    out["classes"][cls] = o
for k in ("pont", "tunnel"):
    tok, cands, motif = choisir(cfg[k]["railing"])
    out[k] = {"railing": tok}
    out["_candidats"][f"{k}.railing"] = {"choisi": tok, "motif": motif, "autres": cands}
vs = cfg["vitesses"]
rules = [jeton(u) for u in par_famille.get("traffic_rule", [])]
out["vitesses"] = {}
for v in vs["valeurs"]:
    rx = re.compile(vs["motifs_par_vitesse"].format(v=v))
    m = sorted([r for r in rules if rx.search(r)], key=len)
    if m:
        out["vitesses"][str(v)] = m[0]
json.dump(out, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
manque = [k for k, v in out["_candidats"].items() if not v["motif"]]
print(f"habillage -> {args.out} ; sans correspondance : {', '.join(manque) or 'aucun'}")
