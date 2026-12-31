// Ajoute la nature d'Alger à une carte ETS2 existante (celle d'AlgerMapGen) :
//   - arbres (objets « model » alg_pin0..., un par arbre, à sa hauteur et tourné au hasard) ;
//   - mer (dalles algmer_XXYY au niveau de la mer, shader d'eau du jeu) ;
//   - carreaux de terrain (BezierPatch 50 m) hors des rues et des bâtiments ;
//   - terrain des bords de route selon la classe de sol à 15 m ;
//   - fond de sol : carreaux qui bouchent les cases sans terrain près des routes (ville, bords) ;
//   - zones de la carte UI (mer, parcs, forêts).
// Les données viennent de scripts/17_nature.py (data/processed/nature/) et les paramètres de
// config/nature.json. Les routes ne sont pas recréées : seul leur terrain latéral est réglé,
// et seulement quand il vaut 0 (un réglage fait à la main dans l'éditeur est gardé).
//
// Usage :
//   dotnet run --project tools/AlgerNatureGen -- <carte.mbd> <data/processed/nature> <config/nature.json>
//       [--sans arbres|mer|dalles|bords|fond|carte ...] [--max-arbres N] [--distance-max N|tout]
//       [--sortie <dossier map> <nom>] [--reseau <network_game.json>]
// --reseau : pas de terrain au bord des ponts et des trémies décrits dans ce réseau.
// --distance-max : arbres de bois et de jardins privés gardés jusqu'à N m d'une route (défaut :
// generateur.distance_max_m de la config) ; ceux des rues, des parcs publics et d'OSM restent.
// Par défaut la carte est réécrite à sa place. Ensuite, dans l'éditeur : Map > Recompute map.

using System.IO.Compression;
using System.Numerics;
using System.Text.Json;
using TruckLib;
using TruckLib.ScsMap;

if (args.Length < 3)
{
    Console.Error.WriteLine("Usage : AlgerNatureGen <carte.mbd> <dossier nature> <config/nature.json> " +
                            "[--sans arbres|mer|dalles|bords|carte ...] [--max-arbres N] [--sortie <dossier> <nom>]");
    return 1;
}
var mbd = Path.GetFullPath(args[0]);
var natDir = args[1];
using var cfgDoc = JsonDocument.Parse(File.ReadAllText(args[2]));
var cfg = cfgDoc.RootElement;
var skip = new HashSet<string>();
int maxTrees = int.MaxValue;
float? maxDist = null;
string? reseau = null;
if (cfg.TryGetProperty("generateur", out var gen) && gen.TryGetProperty("distance_max_m", out var dm)
    && dm.ValueKind == JsonValueKind.Number) maxDist = dm.GetSingle();
string outDir = Path.GetDirectoryName(mbd)!, outName = Path.GetFileNameWithoutExtension(mbd);
for (int i = 3; i < args.Length; i++)
{
    if (args[i] == "--sans") { while (i + 1 < args.Length && !args[i + 1].StartsWith("--")) skip.Add(args[++i]); }
    else if (args[i] == "--max-arbres") maxTrees = int.Parse(args[++i]);
    else if (args[i] == "--distance-max") { var v = args[++i]; maxDist = v == "tout" ? null : float.Parse(v); }
    else if (args[i] == "--reseau") reseau = args[++i];
    else if (args[i] == "--sortie") { outDir = args[++i]; outName = args[++i]; }
}

JsonDocument ReadJson(string path)
{
    if (path.EndsWith(".gz"))
    {
        using var gz = new GZipStream(File.OpenRead(path), CompressionMode.Decompress);
        return JsonDocument.Parse(gz);
    }
    return JsonDocument.Parse(File.ReadAllText(path));
}

Token? TokenOrNull(JsonElement e, string prop)
{
    if (!e.TryGetProperty(prop, out var v) || v.ValueKind != JsonValueKind.String) return null;
    var s = v.GetString()!;
    if (!Token.IsValidToken(s)) { Console.Error.WriteLine($"jeton invalide ignoré : {s}"); return null; }
    return new Token(s);
}

Vector3 V(JsonElement p) => new Vector3(p[0].GetSingle(), p[1].GetSingle(), p[2].GetSingle()) + Decalage.D;

Console.WriteLine($"Ouverture de {mbd} ...");
var map = Map.Open(mbd);
Console.WriteLine($"{map.MapItems.Count} objets dans la carte");
var classes = cfg.GetProperty("classes");

// --- arbres
if (!skip.Contains("arbres"))
{
    var nominal = new Dictionary<string, float>();
    using (var idx = ReadJson(Path.Combine(natDir, "arbres", "modeles.json")))
        foreach (var m in idx.RootElement.EnumerateObject())
            if (m.Value.GetProperty("lod").GetInt32() == 0)
                nominal[m.Value.GetProperty("jeton").GetString()!] = m.Value.GetProperty("hauteur_nominale_m").GetSingle();
    var especes = cfg.GetProperty("especes");
    using var trees = ReadJson(Path.Combine(natDir, "arbres.json.gz"));
    int n = 0, nSkip = 0;
    foreach (var t in trees.RootElement.GetProperty("arbres").EnumerateArray())
    {
        if (n >= maxTrees) break;
        if (maxDist is float md && t.GetProperty("s").GetString() == "satellite"
            && t.GetProperty("c").GetString() is not ("parc" or "jardin_essai")
            && t.GetProperty("d").GetSingle() > md) { nSkip++; continue; }
        var e = t.GetProperty("e").GetString()!;
        var token = especes.GetProperty(e).GetProperty("modele").GetString() + t.GetProperty("v").GetInt32();
        var model = Model.Add(map, V(t.GetProperty("p")), token, "default", "default");
        float s = t.GetProperty("h").GetSingle() / nominal[token];
        model.Scale = new Vector3(s, s, s);
        model.Node.Rotation = Quaternion.CreateFromAxisAngle(Vector3.UnitY, t.GetProperty("r").GetSingle() * MathF.PI / 180f);
        n++;
    }
    Console.WriteLine($"{n} arbres ({nSkip} laissés de côté au-delà de {maxDist} m d'une route)");
}

using var cote = ReadJson(Path.Combine(natDir, "cote.json"));
// --- mer
if (!skip.Contains("mer"))
{
    int n = 0;
    foreach (var d in cote.RootElement.GetProperty("dalles_mer").EnumerateArray())
    {
        var m = Model.Add(map, V(d.GetProperty("centre")), d.GetProperty("nom").GetString()!, "default", "default");
        m.WaterReflection = false;
        n++;
    }
    Console.WriteLine($"{n} dalles de mer");
}

// --- carreaux de terrain
if (!skip.Contains("dalles"))
{
    using var dal = ReadJson(Path.Combine(natDir, "dalles_terrain.json.gz"));
    int n = 0;
    foreach (var d in dal.RootElement.GetProperty("dalles").EnumerateArray())
    {
        float size = d.GetProperty("taille").GetSingle();
        var bp = BezierPatch.Add(map, V(d.GetProperty("centre")), size, size);
        var dy = d.GetProperty("dy");
        for (int i = 0; i < 4; i++)
            for (int j = 0; j < 4; j++)
            {
                var c = bp.ControlPoints[i, j];
                bp.ControlPoints[i, j] = new Vector3(c.X, dy[i][j].GetSingle(), c.Z);
            }
        var cls = classes.GetProperty(d.GetProperty("classe").GetString()!);
        var mat = TokenOrNull(cls, "ets2_material");
        if (mat is Token mt && bp.QuadData?.BrushMaterials.Count > 0)
            bp.QuadData.BrushMaterials[0] = new Material(mt, 0);
        var veg = TokenOrNull(cls, "ets2_vegetation");
        if (veg is Token vt && bp.Vegetation.Length > 0)
        {
            bp.Vegetation[0].Name = vt;
            bp.Vegetation[0].Density = Math.Clamp(d.GetProperty("densite").GetSingle(), 0.1f, 1f);
        }
        n++;
    }
    Console.WriteLine($"{n} carreaux de terrain");
}

// --- grille des classes de sol
    var hdrDoc = ReadJson(Path.Combine(natDir, "sol_classes.json"));
    var hdr = hdrDoc.RootElement;
    int W = hdr.GetProperty("largeur").GetInt32(), H = hdr.GetProperty("hauteur").GetInt32();
    float res = hdr.GetProperty("resolution_m").GetSingle();
    float x0 = hdr.GetProperty("coin_nord_ouest_jeu_xz")[0].GetSingle(), z0 = hdr.GetProperty("coin_nord_ouest_jeu_xz")[1].GetSingle();
    x0 += Decalage.D.X; z0 += Decalage.D.Z;
    byte[] grid;
    using (var gz = new GZipStream(File.OpenRead(Path.Combine(natDir, "sol_classes.bin.gz")), CompressionMode.Decompress))
    using (var ms = new MemoryStream()) { gz.CopyTo(ms); grid = ms.ToArray(); }
    var codeName = new Dictionary<int, string>();
    foreach (var c in classes.EnumerateObject()) codeName[c.Value.GetProperty("code").GetInt32()] = c.Name;
    var br = cfg.GetProperty("bords_de_route");
    float dist = br.GetProperty("distance_echantillon_m").GetSingle();
    var widths = br.GetProperty("largeur_terrain_m");
    string ClassAt(Vector3 p)
    {
        int col = (int)((p.X - x0) / res), row = (int)((p.Z - z0) / res);
        if (col < 0 || row < 0 || col >= W || row >= H) return "urbain";
        return codeName[grid[row * W + col]];
    }
// --- bords de route
if (!skip.Contains("bords"))
{
    // points des ponts et trémies : leurs tronçons gardent un terrain nul
    var ouvrages = new HashSet<(int, int)>();
    (int, int) Cle(float x, float z) => ((int)MathF.Round(x), (int)MathF.Round(z));
    if (reseau is not null)
        using (var rd = ReadJson(reseau))
            foreach (var e in rd.RootElement.GetProperty("edges").EnumerateArray())
                if (e.TryGetProperty("ouvrages", out var ouvs))
                {
                    var pts = e.GetProperty("points");
                    foreach (var o in ouvs.EnumerateArray())
                        for (int k = o.GetProperty("i0").GetInt32(); k <= o.GetProperty("i1").GetInt32() && k < pts.GetArrayLength(); k++)
                        {
                            var p = V(pts[k]);
                            for (int i = -1; i <= 1; i++) for (int j = -1; j <= 1; j++) ouvrages.Add(Cle(p.X + i, p.Z + j));
                        }
                }
    bool SurOuvrage(Vector3 p) => ouvrages.Contains(Cle(p.X, p.Z));
    // distance latérale à la route voisine : le terrain s'arrête à mi-chemin pour ne pas la recouvrir
    var toutes = map.MapItems.Values.OfType<Road>().ToList();
    var voisines = new Dictionary<(int, int), List<Road>>();
    (int, int) Case(Vector3 p) => ((int)MathF.Floor(p.X / 50), (int)MathF.Floor(p.Z / 50));
    foreach (var r in toutes)
    {
        var c = Case((r.Node.Position + r.ForwardNode.Position) / 2);
        if (!voisines.TryGetValue(c, out var l)) voisines[c] = l = new();
        l.Add(r);
    }
    float EcartVoisine(Road road, Vector3 mid, Vector3 dir, Vector3 vers)
    {
        float best = float.MaxValue;
        var c = Case(mid);
        for (int i = -2; i <= 2; i++) for (int j = -2; j <= 2; j++)
            if (voisines.TryGetValue((c.Item1 + i, c.Item2 + j), out var l))
                foreach (var r in l)
                {
                    if (r == road) continue;
                    Vector3 a = r.Node.Position - mid, b = r.ForwardNode.Position - mid;
                    float la = Vector3.Dot(a, dir), lb = Vector3.Dot(b, dir), va = Vector3.Dot(a, vers), vb = Vector3.Dot(b, vers);
                    if (MathF.Min(la, lb) > road.Length / 2 || MathF.Max(la, lb) < -road.Length / 2) continue;
                    float t = MathF.Abs(lb - la) < 0.01f ? 0.5f : Math.Clamp(-la / (lb - la), 0f, 1f);
                    float v = va + (vb - va) * t;
                    if (v > 5) best = MathF.Min(best, v);
                }
        return best;
    }
    const float demiChaussee = 5f;
    int nOuvrages = 0;
    int n = 0, nSides = 0;
    foreach (var road in toutes)
    {
        var a = road.Node.Position; var b = road.ForwardNode.Position;
        var dir = new Vector3(b.X - a.X, 0, b.Z - a.Z);
        if (dir.LengthSquared() < 1e-6) continue;
        dir = Vector3.Normalize(dir);
        var left = new Vector3(dir.Z, 0, -dir.X);   // X est, Z sud : à gauche du sens de la route
        var mid = (a + b) / 2;
        if (SurOuvrage(a) && SurOuvrage(b)) { nOuvrages++; continue; }
        foreach (var (side, sign) in new[] { (road.Left, 1f), (road.Right, -1f) })
        {
            var name = ClassAt(mid + left * sign * dist);
            if (side.Terrain.Size > 0) continue;   // déjà réglé : on garde
            float w = widths.TryGetProperty(name, out var wv) ? wv.GetSingle() : 0;
            w = MathF.Min(w, EcartVoisine(road, mid, dir, left * sign) / 2 - demiChaussee);
            if (w < 1) continue;
            side.Terrain.Size = w;
            side.Terrain.CalculateQuadGrid(road.Resolution, road.Length);
            var cls = classes.GetProperty(name);
            if (TokenOrNull(cls, "ets2_material") is Token mt)
                for (int k = 0; k < side.Terrain.QuadData.BrushMaterials.Count; k++)
                    side.Terrain.QuadData.BrushMaterials[k] = new Material(mt, 0);
            if (TokenOrNull(cls, "ets2_vegetation") is Token vt && side.Vegetation.Length > 0)
            {
                side.Vegetation[0].Name = vt;
                side.Vegetation[0].Density = 1f;
                side.Vegetation[0].From = 2;
                side.Vegetation[0].To = w;
            }
            nSides++;
        }
        n++;
    }
    Console.WriteLine($"bords de route : {nSides} côtés réglés sur {n} tronçons, {nOuvrages} tronçons d'ouvrage laissés sans terrain");
}

// --- fond de sol : les carreaux de 17_nature.py évitent les rues et les bâtiments, ce qui laisse des
// trous (ciel ou eau visibles, camion qui tombe). On pose un carreau dans chaque case vide proche d'une
// route, sous le niveau des chaussées voisines. Les hauteurs viennent d'une fonction de la position
// seule : deux carreaux voisins ont les mêmes points de contrôle sur leur bord commun.
if (!skip.Contains("fond") && cfg.TryGetProperty("fond_de_sol", out var fd))
{
    float portee = fd.GetProperty("portee_m").GetSingle(), sous = fd.GetProperty("sous_la_route_m").GetSingle();
    const float S = 50f, RAYON = 45f;
    using var dal = ReadJson(Path.Combine(natDir, "dalles_terrain.json.gz"));
    var pris = new HashSet<(int, int)>();
    float ox = 0, oz = 0; bool origine = false;
    foreach (var d in dal.RootElement.GetProperty("dalles").EnumerateArray())
    {
        var c = V(d.GetProperty("centre"));
        if (!origine) { ox = c.X; oz = c.Z; origine = true; }
        pris.Add(((int)MathF.Round((c.X - ox) / S), (int)MathF.Round((c.Z - oz) / S)));
    }
    // points des chaussées tous les 8 m, rangés par case de 50 m
    var pts = new Dictionary<(int, int), List<Vector3>>();
    (int, int) CaseDe(float x, float z) => ((int)MathF.Round((x - ox) / S), (int)MathF.Round((z - oz) / S));
    foreach (var rd in map.MapItems.Values.OfType<Road>())
    {
        Vector3 a = rd.Node.Position, b = rd.ForwardNode.Position;
        int m = Math.Max(1, (int)(Vector3.Distance(a, b) / 8));
        for (int i = 0; i <= m; i++)
        {
            var q = Vector3.Lerp(a, b, (float)i / m);
            var k = CaseDe(q.X, q.Z);
            if (!pts.TryGetValue(k, out var l)) pts[k] = l = new();
            l.Add(q);
        }
    }
    int anneau = (int)MathF.Ceiling(portee / S);
    var hauteurs = new Dictionary<(int, int), float>();
    float Hauteur(int gx, int gz)   // points de contrôle : grille au tiers de carreau
    {
        if (hauteurs.TryGetValue((gx, gz), out var h)) return h;
        float x = ox - S / 2 + gx * S / 3, z = oz - S / 2 + gz * S / 3;
        var k = CaseDe(x, z);
        float bas = float.MaxValue, somme = 0, poids = 0;
        for (int i = -anneau - 1; i <= anneau + 1; i++) for (int j = -anneau - 1; j <= anneau + 1; j++)
            if (pts.TryGetValue((k.Item1 + i, k.Item2 + j), out var l))
                foreach (var q in l)
                {
                    float d2 = (q.X - x) * (q.X - x) + (q.Z - z) * (q.Z - z);
                    if (d2 < RAYON * RAYON) bas = MathF.Min(bas, q.Y);
                    float w = 1 / (d2 + 1); w *= w;
                    somme += w * q.Y; poids += w;
                }
        h = (bas < float.MaxValue ? bas : somme / poids) - sous;
        return hauteurs[(gx, gz)] = h;
    }
    var cases = new HashSet<(int, int)>();
    foreach (var k in pts.Keys)
        for (int i = -anneau; i <= anneau; i++) for (int j = -anneau; j <= anneau; j++)
            if (i * i + j * j <= anneau * anneau) cases.Add((k.Item1 + i, k.Item2 + j));
    int n = 0;
    foreach (var (ci, cj) in cases)
    {
        if (pris.Contains((ci, cj))) continue;
        var centre = new Vector3(ox + ci * S, 0, oz + cj * S);
        int eau = 0;
        for (int i = -1; i <= 1; i++) for (int j = -1; j <= 1; j++)
            if (ClassAt(centre + new Vector3(i * S / 3, 0, j * S / 3)) == "mer") eau++;
        if (eau > 4) continue;
        var hs = new float[4, 4]; float moy = 0;
        for (int i = 0; i < 4; i++) for (int j = 0; j < 4; j++) { hs[i, j] = Hauteur(ci * 3 + j, cj * 3 + i); moy += hs[i, j] / 16; }
        centre.Y = moy;
        var bp = BezierPatch.Add(map, centre, S, S);
        for (int i = 0; i < 4; i++) for (int j = 0; j < 4; j++)
        {
            var c = bp.ControlPoints[i, j];
            bp.ControlPoints[i, j] = new Vector3(c.X, hs[i, j] - moy, c.Z);
        }
        n++;
    }
    Console.WriteLine($"fond de sol : {n} carreaux ajoutés dans les cases vides");
}

// --- carte UI
if (!skip.Contains("carte"))
{
    var ui = cfg.GetProperty("carte_ui");
    float seaY = cote.RootElement.GetProperty("meta").GetProperty("niveau_mer_y").GetSingle();
    int n = 0;
    foreach (var z in cote.RootElement.GetProperty("zones_carte").EnumerateArray())
    {
        var type = z.GetProperty("type").GetString()!;
        var pts = z.GetProperty("contour").EnumerateArray()
            .Select(p => new Vector3(p[0].GetSingle(), seaY, p[1].GetSingle()) + Decalage.D).ToList();
        if (pts.Count < 3) continue;
        var area = MapArea.Add(map, pts, MapAreaType.Visual);
        area.Color = ui.TryGetProperty(type, out var c) ? c.GetUInt32() : 0;
        n++;
    }
    Console.WriteLine($"{n} zones de la carte UI");
}

KdopCalc.Compute(map);
map.Save(outDir, outName, true);
Console.WriteLine($"Carte écrite dans {Path.Combine(outDir, outName)}. Pensez à Map > Recompute map dans l'éditeur.");
return 0;

// même décalage que AlgerMapGen (ALGER_DECALAGE="dx,dz")
static class Decalage
{
    public static readonly Vector3 D = Lire();
    static Vector3 Lire()
    {
        var s = Environment.GetEnvironmentVariable("ALGER_DECALAGE");
        if (string.IsNullOrWhiteSpace(s)) return Vector3.Zero;
        var p = s.Split(',');
        return new Vector3(float.Parse(p[0], System.Globalization.CultureInfo.InvariantCulture), 0, float.Parse(p[1], System.Globalization.CultureInfo.InvariantCulture));
    }
}
