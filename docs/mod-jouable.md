# Mod jouable : villes, entreprises, stations-service, panneaux, paquet .scs

Tout se construit sur le PC Windows avec **`tools\construire_mod.ps1`** (voir l'en-tête du script
pour les prérequis) :

```powershell
.\tools\construire_mod.ps1 -Jeu "C:\Program Files (x86)\Steam\steamapps\common\Euro Truck Simulator 2" -Conversion "C:\scs\conversion_tools"
```

Le script lit les définitions du jeu installé, choisit l'habillage, écrit les définitions du mod,
génère la carte, convertit les modèles des panneaux et copie `alger.scs` dans le dossier `mod`.

## Pipeline (côté données, déjà fait dans le dépôt)

| Étape | Script | Résultat |
|---|---|---|
| Ponts, trémies, vitesses | `scripts/21_ouvrages.py` | 235 ponts, 80 trémies ou tunnels, vitesse sur 2 542 tronçons |
| Villes et sites | `scripts/23_sites.py` + `config/sites.json` | 4 villes, 7 dépôts, 11 stations-service, chacun relié par un té et une voie d'accès |
| Panneaux | `scripts/25_panneaux.py` | 28 modèles, 1 342 panneaux (88 entrées de commune, 1 254 flèches à 124 carrefours) |

## Villes et entreprises

- Villes : **Alger** (port), **Rouiba** (zone industrielle), **Oued Smar** (zone industrielle),
  **Zéralda**. Il en faut au moins deux avec des entreprises pour que le jeu propose des livraisons.
- Pays **Algérie** (`algeria`, code DZ) : recopié d'un pays du jeu (la France), seuls nom, code et
  identifiant changent. Les villes sont recopiées d'une ville française. Attention si le mod
  « Africa Map » est actif : il définit peut-être aussi l'Algérie.
- Entreprises : celles du jeu (avec leurs cargaisons), choisies par rôle (port, usine, entrepôt,
  commerce) d'après leurs prefabs ; on ajoute seulement nos villes à leur liste.
- Stations-service : OSM est très pauvre à Alger. On prend les auvents (`building=roof`) et les
  stations connues à moins de 45 m d'une grande route, espacés de 4 km : 11 stations.
- **Pas de péage** : le péage de l'autoroute Est-Ouest est gelé.

## Panneaux bilingues

D'après des photos de routes algériennes (Google Images, à l'œil) : arabe au-dessus, français en
dessous ; bleu à texte blanc sur autoroutes et voies express ; blanc à texte noir avec flèche sur les
routes ordinaires ; entrée de commune en bleu (« بلدية … »). Textes dessinés avec les polices Noto
(licence OFL), modèles exportés en PIX (`assets/pix`) et convertis sur le PC.

![Panneaux](img/panneaux_bilingues.png)

## Pas encore dans le paquet

- **Bâtiments** : les façades (480 047 bâtiments) sont en .glb ; il faut les exporter en PIX puis les
  convertir (24 Go en détail, 418 Mo en LOD). Prochaine étape, en commençant par les LOD.
- **Nature** : faite par AlgerNatureGen, que le script lance s'il est présent (après fusion de la PR).

## À vérifier en jeu (rien n'a pu être testé avec le vrai jeu ici)

- les jetons choisis (types de route, entreprises, prefabs de station) : voir `habillage_resolu.json`
  et `entreprises_resolues.json`, corrigeables à la main ;
- le sens des panneaux (rotation des modèles) ;
- les champs recopiés pour le pays et les villes.
