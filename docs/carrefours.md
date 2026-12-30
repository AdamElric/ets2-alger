# Carrefours et prefabs

Dans ETS2, une route ne peut pas se ramifier : chaque carrefour est un **prefab** (un objet
du jeu avec ses voies, ses feux et ses priorités) auquel les routes se raccordent par ses nœuds.

## 1. Topologie (`scripts/15_junctions.py`)

Le script part des **connecteurs** d'Overture (les points où les segments OSM se touchent
vraiment) et non plus des rues fusionnées par nom du script 03, qui traversaient les
carrefours sans s'y arrêter. Il produit `data/processed/network_game.json` :

- **carrefours** : nœuds de degré 3 ou plus, regroupés à moins de 22 m (chaussées séparées,
  îlots) ; les **ronds-points** sont reconnus comme petites boucles quasi circulaires ;
  pour chacun : position, rayon à réserver, branches (cap en degrés depuis le nord, classe) ;
- **tronçons** d'un carrefour à l'autre, rééchantillonnés et avec l'altitude lissée.

Zone pilote (classes tertiaire à autoroute) : 1 964 tronçons, 462 km, **1 014 carrefours** :

| Type | Nombre | Traitement |
|---|---|---|
| fourche (Y, 3 branches) | 370 | prefab automatique |
| croix (4 branches) | 137 | prefab automatique |
| té (3 branches) | 105 | prefab automatique |
| rond-point | 104 | prefab automatique (rond-point) |
| étoile (5 branches) | 38 | prefab automatique si un prefab colle |
| complexe | 260 | à la main : échangeurs d'autoroute, plus de 5 branches, plus de 70 m |

`junctions_game.gpkg` donne la même liste pour QGIS (type, branches, noms des rues).

## 2. Pose des prefabs (`tools/AlgerMapGen`)

Avec `--game`, le générateur lit les prefabs du jeu installé (`def.scs`, `base.scs`...),
garde ceux qui ressemblent à des carrefours (chemin contenant cross, round, fork...; sans
entreprise, station, parking, péage, etc.), et pour chaque carrefour :

1. compare les caps réels des branches à ceux de chaque prefab, pour toutes les rotations, et
   garde le meilleur (écart d'angle maximal de 30°, nombre de voies et taille pris en compte) ;
2. pose le prefab, le tourne, le recentre sur le carrefour ;
3. raccorde chaque tronçon au nœud du prefab qui pointe vers lui, en coupant la partie de la
   route qui entre dans le prefab.

Les carrefours complexes, ou sans prefab adapté, restent **ouverts** (les routes s'arrêtent à
leur bord) et sont listés dans `<carte>_carrefours.csv` pour être faits à la main.

```bash
dotnet run --project tools/AlgerMapGen -- data/processed/network_game.json \
    "%USERPROFILE%\Documents\Euro Truck Simulator 2\mod\user_map\map" alger \
    --game "C:\Program Files (x86)\Steam\steamapps\common\Euro Truck Simulator 2"
```

La première exécution écrit `prefab_candidates.json` et les `.ppd` utilisés dans
`data/processed/prefab_ppd/` ; ensuite `--prefabs data/processed/prefab_candidates.json` évite
de relire le jeu. Puis dans l'éditeur : **Map > Recompute map**.

## État au 30/12/2026

- Testé ici avec 5 **faux prefabs** (`--make-test-prefabs`), car les fichiers du jeu ne sont pas
  dans l'environnement de Claude : 153 prefabs posés, 471 nœuds sur 481 raccordés, carte relue
  sans erreur par TruckLib. Écart médian entre branche réelle et nœud du prefab : 12° avec ces
  5 modèles ; il baissera avec les dizaines de variantes d'angle du jeu.
- 10 raccords échouent : routes qui arriveraient par l'arrière sur le nœud d'origine de deux
  prefabs à la fois (limite de TruckLib). Ils sont signalés à l'écran.
- **Pas encore testé avec les vrais fichiers du jeu** : la lecture de `prefab.sii` et le filtre
  des noms de prefabs sont à valider sur le PC d'Adam.
- Les routes à chaussées séparées (deux lignes OSM parallèles) restent deux routes ; les fondre en
  une route ETS2 à terre-plein central est une étape à venir.
- Le look des routes est encore `ger1`, celui de l'exemple TruckLib.

![Test avec de faux prefabs](img/prefabs_test.png)

En orange les routes OSM, en noir les routes de la carte générée, en vert les nœuds de prefab
raccordés.
