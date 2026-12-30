// Générateur de la carte ETS2 d'Alger.
// Lit data/processed/roads_game.json (produit par scripts/03_build_road_network.py)
// et écrit une carte .mbd utilisable dans l'éditeur de cartes d'ETS2.
//
// Usage :
//   dotnet run --project tools/AlgerMapGen -- <roads_game.json> <dossier map> [nom]
// Exemple (Windows) :
//   dotnet run --project tools/AlgerMapGen -- data/processed/roads_game.json
//       "%USERPROFILE%\Documents\Euro Truck Simulator 2\mod\user_map\map" alger
//
// Ensuite, dans l'éditeur : ouvrir la carte "alger", puis Map > Recompute map
// (TruckLib ne calcule pas les boîtes englobantes des objets).

using System.Numerics;
using System.Text.Json;
using TruckLib.ScsMap;

if (args.Length < 2)
{
    Console.Error.WriteLine("Usage : AlgerMapGen <roads_game.json> <dossier map> [nom]");
    return 1;
}
var jsonPath = args[0];
var mapDir = args[1];
var mapName = args.Length > 2 ? args[2] : "alger";

using var doc = JsonDocument.Parse(File.ReadAllText(jsonPath));
var meta = doc.RootElement.GetProperty("meta");
var scale = meta.GetProperty("scale").GetSingle();

var map = new Map();
// 1:1 : le pipeline Python applique déjà l'échelle choisie aux coordonnées.
// Ces deux valeurs règlent l'écoulement du temps en jeu (ETS2 d'origine : 19 et 3).
map.NormalScale = scale >= 0.99f ? 1 : 1 / scale;
map.CityScale = scale >= 0.99f ? 1 : 1 / scale;

int nRoads = 0, nItems = 0, nSkipped = 0;
foreach (var r in doc.RootElement.GetProperty("roads").EnumerateArray())
{
    var pts = r.GetProperty("points").EnumerateArray()
        .Select(p => new Vector3(p[0].GetSingle(), p[1].GetSingle(), p[2].GetSingle()))
        .ToList();
    if (pts.Count < 2) { nSkipped++; continue; }
    var look = r.GetProperty("road_look").GetString()!;

    var road = Road.Add(map, pts[0], pts[1], look);
    nItems++;
    for (int i = 2; i < pts.Count; i++)
    {
        road = road.Append(pts[i]);
        nItems++;
    }
    nRoads++;
}

map.Save(mapDir, mapName, true);
Console.WriteLine($"{nRoads} routes, {nItems} tronçons écrits dans {Path.Combine(mapDir, mapName)} " +
                  $"({nSkipped} ignorées). Pensez à Map > Recompute map dans l'éditeur.");
return 0;
