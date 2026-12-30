# Feuille de route

## Phase 0 : fondations (fait, 30/12/2026)
- [x] Dépôt, doc des sources et licences
- [x] Extraction OSM/Overture et relief Copernicus pour la wilaya
- [x] Réseau routier pilote en coordonnées jeu, aperçu
- [x] Générateur `.mbd` (routes) testé hors du jeu

## Phase 1 : premier test en jeu (centre d'Alger)
- [ ] Vérifier la version du jeu vs format 907 de TruckLib
- [ ] Ouvrir la carte dans l'éditeur, Recompute, corriger ce qui casse
- [ ] Choisir les looks de route par classe (autoroute 2x3, 2x2 urbaine, rue, etc.)
- [ ] Récupérer `lanes` et `oneway` depuis OSM brut pour le nombre de voies et les sens uniques
- [ ] Carrefours principaux : échangeurs de la rocade, place des Martyrs, Grande Poste, 1er Mai
- [ ] Un dépôt de départ (port d'Alger) et un trajet jouable

## Phase 2 : la ville
- [x] Emprises typées, hauteurs estimées, maquette blanche 3D ([batiments.md](batiments.md))
- [x] Catalogue de photos de rue libres par rue et par bâtiment (2 133 photos)
- [ ] Ajouter Mapillary (clé d'API gratuite) pour couvrir les rues sans photo
- [ ] Bâtiments : gabarits par quartier (Casbah, centre haussmannien, cités, villas) depuis les
      emprises OSM ; hauteurs depuis `num_floors`
- [x] Terrain et végétation depuis l'occupation du sol, arbres par espèce, côte et mer ([nature.md](nature.md))
- [ ] Nature : choisir les matériaux et végétations du jeu par classe dans l'éditeur, tester la charge des arbres (385 000 par défaut)
- [x] Façades procédurales par type pour toute la zone pilote ([facades.md](facades.md))
- [x] Repères modélisés : Grande Poste, Ketchaoua, Maqam Echahid, Notre-Dame d'Afrique, Djamaa el Djazaïr
- [x] Textures procédurales et LOD1/LOD2 ([export-ets2.md](export-ets2.md))
- [ ] Export test d'un pâté de maisons en PIX puis .pmd
- [ ] Signalisation bilingue arabe / français, plaques algériennes

## Phase 3 : extension
- [ ] Autoroute Est-Ouest, aéroport Houari Boumediene, Rouïba, Blida
- [x] Échelle : 1:1 (choix d'Adam)
- [ ] Raccord éventuel avec la carte du jeu ou *Africa Map*
- [ ] Publication (Steam Workshop / forums) avec crédits ODbL
