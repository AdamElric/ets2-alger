// Déplace la carte générée (alger.mbd) dans une zone vide de la carte « europe » du jeu, pour qu'elle
// soit chargée en mode carrière. Par défaut -24000 92000 : secteurs x -13..1, z 21..29, au sud de la France,
// vides dans le jeu de base et les DLC France, Italie, Ibérie, Est (vérifié sur 1.62).
// Le paquet n'embarque que les secteurs : le europe.mbd du jeu est gardé.
using System.Numerics;
using TruckLib.ScsMap;
// args: <alger.mbd> <out dir> <dx m> <dz m>
var map = Map.Open(args[0], null);
var off = new Vector3(float.Parse(args[2]), 0, float.Parse(args[3]));
Console.WriteLine($"{map.Nodes.Count} nodes, {map.MapItems.Count} items, scale {map.NormalScale}/{map.CityScale}");
foreach (var n in map.Nodes.Values) n.Position += off;
map.StartPosition += off;
var old = map.Sectors.Keys.ToList();
foreach (var n in map.Nodes.Values) { var s = Map.GetSectorOfCoordinate(n.Position); if (!map.Sectors.ContainsKey(s)) map.AddSector(s); }

Console.WriteLine($"{map.Sectors.Count} sectors");
Directory.CreateDirectory(args[1]);
map.Save(args[1], "europe", true);
Console.WriteLine("ok");



