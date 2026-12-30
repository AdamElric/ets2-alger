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

Zone pilote (classes tertiaire à autoroute) : 1 946 tronçons, 460 km, **1 003 carrefours** :

| Type | Nombre | Traitement |
|---|---|---|
| fourche (Y, 3 branches) | 367 | prefab automatique |
| croix (4 branches) | 135 | prefab automatique |
| té (3 branches) | 105 | prefab automatique |
| rond-point | 119 | prefab automatique (rond-point) |
| étoile (5 branches) | 35 | prefab automatique si un prefab colle |
| complexe | 242 | à la main : échangeurs d'autoroute, plus de 5 branches, plus de 70 m |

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

## Vérification visuelle (Google Maps, 30/12/2026)

Consultation à l'œil seulement, comme convenu avec Adam : rien n'est copié ni extrait.

- **Street View n'existe quasiment pas à Alger** : pas de passage de la voiture Google, seulement
  des photos 360° de particuliers (souvent en intérieur). La vérification se fait surtout sur la
  vue satellite.
- **Grande Poste** (photo 360° d'un particulier, 2020) : bâtiment blanc à trois arcs outrepassés
  et coupoles d'angle, conforme au modèle de `10_landmarks.py`. Devant, une place piétonne avec
  fontaine et escaliers du métro : ce n'est pas un carrefour routier, à garder piéton.
- **Immeubles autour** : blancs, 6 à 7 niveaux plus un attique en retrait, angles arrondis,
  balcon filant en fer forgé au 2e étage, rez-de-chaussée haut avec vitrines. Cohérent avec le
  style « centre colonial » du générateur de façades ; les angles arrondis sont à ajouter.
- **Place Audin et place du 1er Mai** : carrefours à 6 branches ou plus, marqués « à faire à la
  main ». Le rond-point de la place du Pérou n'était pas reconnu (voies au travers de la place) :
  corrigé par la détection par nom.

## Corrections d'après la vue satellite (`config/junction_overrides.json`)

Vérification à l'œil sur la vue satellite de Google Maps, sans rien copier. Les corrections sont
dans un fichier que le script 15 relit à chaque passage (rayon autour d'un point) :

| Lieu | Vu sur le satellite | Correction |
|---|---|---|
| Place du 1er Mai | grand rond-point à jardin central, trémie et bretelle au-dessus | 4 carrefours fusionnés en un rond-point |
| Place Addis-Abeba | rond-point d'environ 40 m au-dessus du tunnel de l'avenue de l'Indépendance | fusionné en un rond-point |
| Square Port-Saïd | rues qui font le tour du square, pas un rond-point | rond-point retiré |
| Rampe Tafourah, front de mer | N1/N11 à chaussées séparées, bretelles d'entrée et de sortie | à faire à la main |
| Rond-point Frantz-Fanon / Taleb | vrai rond-point d'environ 35 m | déjà juste |
| Place de Mauritanie (Amirouche / El Moutanabi) | grand carrefour avec trémie | gardé en rond-point, à revoir en jeu |

Pour ajouter une correction : une ligne de plus dans ce fichier (nom, lat, lon, rayon_m,
action `rond_point`, `pas_rond_point` ou `manuel`), puis relancer le script 15.

## Échangeurs et carrefours complexes automatisés (30/12/2026)

À la demande d'Adam (« simplifier les échangeurs saugrenus en échangeurs simples »), il n'y a
plus de catégorie « à faire à la main » :

1. **Échangeurs découpés** (script 15) : un groupe de nœuds de plus de 70 m (échangeur, grande
   place) est découpé en carrefours élémentaires, un par bifurcation (nœuds à moins de 12 m
   regroupés). Chaque bretelle a ainsi sa fourche ou son té. Les autoroutes ne sont plus exclues.
2. **Simplification** (script 15) : au-delà de 5 branches (6 pour un rond-point), on fusionne les
   branches presque parallèles (chaussées séparées d'une même route, on garde la plus importante),
   puis on retire les moins importantes ; 361 carrefours simplifiés sur la wilaya. Une branche
   retirée s'arrête au bord du carrefour.
3. **Repli dans le générateur** : si aucun prefab du jeu ne colle à 30°, on accepte 45°, puis on
   retire une à une les branches les moins importantes jusqu'à trouver un prefab (minimum 3).
4. **Nœud d'origine** : TruckLib refuse une route qui va de l'origine d'un prefab à l'origine
   d'un autre. Le générateur choisit l'origine de chaque prefab (`ChangeOrigin`) pour l'éviter.

Test sur toute la wilaya avec 7 faux prefabs (té, croix, Y, deux fourches de sortie, deux
ronds-points) : **3 477 carrefours posés sur 3 560**, 11 293 nœuds de prefab raccordés sur
11 315 (99,8 %), 3 raccords à refaire, listés dans le rapport `<carte>_carrefours.csv`. Avec les
vrais prefabs du jeu (beaucoup plus de variantes), le reste devrait encore baisser.

![Échangeurs du front de mer après découpage](img/echangeurs_test.png)
