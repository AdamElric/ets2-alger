// Habillage des routes et catalogue des fichiers du jeu.
//
// --catalog F (avec --game) : écrit la liste des unités des définitions du jeu utiles au mod
//   (types et looks de route, variantes, bords, glissières, modèles, panneaux, entreprises, villes,
//   pays, prefabs d'entreprise et de station-service) dans un JSON. scripts/22_habillage.py y choisit
//   les jetons selon config/habillage.json et écrit habillage_resolu.json.
// --habillage F : applique habillage_resolu.json aux routes (type, look, variante, bords,
//   glissières, ponts et trémies).

using System.Numerics;
using System.Text.Json;
using System.Text.RegularExpressions;
using TruckLib;
using TruckLib.ScsMap;
using TruckLib.Sii;

static class GameCatalog
{
    static readonly Regex DefFiles = new(
        @"^/def/(world/(road|road_look|railing|model|sign|traffic_rule|semaphore|prefab|curve|building|sidewalk|terrain_profile)[^/]*\.sii|(company|city|country)[^/]*\.sii|(company|city|country)/[^/]+\.sii)$",
        RegexOptions.IgnoreCase);

    static IEnumerable<string> Walk(IFileSystem fs, string dir, int depth)
    {
        IList<string> files;
        try { files = fs.GetFiles(dir); } catch { yield break; }
        foreach (var f in files) yield return f;
        if (depth <= 0) yield break;
        foreach (var sub in new[] { "world", "company", "city", "country" })
        {
            var d = dir.TrimEnd('/') + "/" + sub;
            if (dir == "/def" && fs.DirectoryExists(d))
                foreach (var f in Walk(fs, d, 0)) yield return f;
        }
    }

    static string SiiValue(object? v) => v switch
    {
        null => "null",
        string s => "\"" + s.Replace("\"", "\\\"") + "\"",
        Token t => t.ToString(),
        bool b => b ? "true" : "false",
        float f => f.ToString("R", System.Globalization.CultureInfo.InvariantCulture),
        double d => d.ToString("R", System.Globalization.CultureInfo.InvariantCulture),
        Vector2 v2 => FormattableString.Invariant($"({v2.X}, {v2.Y})"),
        Vector3 v3 => FormattableString.Invariant($"({v3.X}, {v3.Y}, {v3.Z})"),
        Vector4 v4 => FormattableString.Invariant($"({v4.X}, {v4.Y}, {v4.Z}, {v4.W})"),
        Quaternion q => FormattableString.Invariant($"({q.W}; {q.X}, {q.Y}, {q.Z})"),
        IFormattable fm => fm.ToString(null, System.Globalization.CultureInfo.InvariantCulture),
        _ => v.ToString() ?? "",
    };

    static object Sii(object? v) => v is System.Collections.IList l && v is not string
        ? l.Cast<object>().Select(SiiValue).ToList() : SiiValue(v);

    public static void Dump(IFileSystem fs, string outPath)
    {
        var rows = new List<Dictionary<string, object?>>();
        var files = Walk(fs, "/def", 1).Where(f => DefFiles.IsMatch(f)).Distinct().ToList();
        foreach (var f in files)
        {
            List<Unit> units;
            try { units = SiiFile.Open(f, fs, true).Units.ToList(); }
            catch (Exception ex) { Console.Error.WriteLine($"lecture {f} : {ex.Message}"); continue; }
            foreach (var u in units)
            {
                var attrs = new Dictionary<string, object?>();
                var sii = new Dictionary<string, object?>();
                foreach (var (k, v) in u.Attributes)
                {
                    attrs[k] = v switch
                    {
                        string s => s,
                        Token t => t.ToString(),
                        System.Collections.IList l => l.Count > 40 ? $"[{l.Count} valeurs]" : l.Cast<object>().Select(x => x?.ToString()).ToList(),
                        null => null,
                        _ => v.ToString(),
                    };
                    // forme SII de la valeur, pour recopier une unité du jeu (ville, pays, entreprise)
                    sii[k] = Sii(v);
                }
                rows.Add(new() { ["file"] = f, ["class"] = u.Class, ["name"] = u.Name, ["attrs"] = attrs, ["sii"] = sii });
            }
        }
        // entreprises : un fichier editor/<ville>.sii par entreprise suffit pour connaître ses prefabs
        var coNames = rows.Where(r => (string)r["class"]! == "company_permanent")
                          .Select(r => ((string)r["name"]!).Split('.').Last()).Distinct().ToList();
        foreach (var co in coNames)
        {
            IList<string> ed;
            try { ed = fs.GetFiles($"/def/company/{co}/editor"); } catch { continue; }
            foreach (var f in ed.Where(x => x.EndsWith(".sii")).Take(1))
            {
                try
                {
                    foreach (var u in SiiFile.Open(f, fs, true).Units)
                        rows.Add(new() { ["file"] = f, ["class"] = u.Class, ["name"] = u.Name, ["company"] = co,
                            ["attrs"] = u.Attributes.ToDictionary(x => x.Key, x => (object?)(x.Value?.ToString())),
                            ["sii"] = u.Attributes.ToDictionary(x => x.Key, x => (object?)Sii(x.Value)) });
                }
                catch (Exception ex) { Console.Error.WriteLine($"lecture {f} : {ex.Message}"); }
            }
        }
        File.WriteAllText(outPath, JsonSerializer.Serialize(rows, new JsonSerializerOptions { WriteIndented = false }));
        Console.WriteLine($"Catalogue du jeu : {rows.Count} unités de {files.Count} fichiers -> {outPath}");
    }
}

// Réglages d'habillage résolus (scripts/22_habillage.py).
class Habillage
{
    public record Classe(string? RoadType, string? Look, string? Variant, string? LeftEdge, string? RightEdge,
                         string? Railing, bool Dual, string? TrafficRule);
    public Dictionary<string, Classe> Classes = new();
    public string? RailingPont, RailingTunnel;
    public Dictionary<int, string> RegleVitesse = new();   // km/h -> traffic_rule

    static string? S(JsonElement e, string k) =>
        e.TryGetProperty(k, out var v) && v.ValueKind == JsonValueKind.String && v.GetString() is { Length: > 0 } s ? s : null;

    public static Habillage Load(string path)
    {
        using var d = JsonDocument.Parse(File.ReadAllText(path));
        var h = new Habillage();
        foreach (var c in d.RootElement.GetProperty("classes").EnumerateObject())
        {
            var e = c.Value;
            h.Classes[c.Name] = new Classe(S(e, "road_type"), S(e, "look"), S(e, "variant"), S(e, "left_edge"),
                S(e, "right_edge"), S(e, "railing"), e.TryGetProperty("dual", out var du) && du.GetBoolean(), S(e, "traffic_rule"));
        }
        if (d.RootElement.TryGetProperty("pont", out var p)) h.RailingPont = S(p, "railing");
        if (d.RootElement.TryGetProperty("tunnel", out var t)) h.RailingTunnel = S(t, "railing");
        if (d.RootElement.TryGetProperty("vitesses", out var vs))
            foreach (var v in vs.EnumerateObject())
                if (v.Value.GetString() is { Length: > 0 } rule) h.RegleVitesse[int.Parse(v.Name)] = rule;
        return h;
    }

    public string? TypeFor(string cls) => Classes.TryGetValue(cls, out var c) ? c.RoadType : null;

    // Gabarit français selon les voies : f dans le sens de la route, b à contresens. Une chaussée à sens
    // unique n'a que des voies « de droite » : sa route doit aller dans le sens du trafic.
    public static string TypeVoies(int f, int b, string cls)
    {
        bool rapide = cls is "motorway" or "trunk";
        if (b == 0 || f == 0)
            return Math.Max(f, b) switch { <= 1 => "template32", 2 => rapide ? "template14" : "fr1", 3 => "template16", 4 => "template20", _ => "ger28" };
        return (f, b) switch
        {
            (1, 1) => "template22",
            (2, 1) => "template24",
            (1, 2) => "template25",
            (>= 3, >= 3) => "template17",
            _ => cls == "motorway" ? "template15" : "template28",
        };
    }

    // bords prévus par le jeu pour ces gabarits
    public static void Bords(Road r)
    {
        var bord = r.RoadType.ToString() is "template14" or "template15" or "template16" or "template17" ? "fr_sh_45" : "fr_sh_15";
        foreach (var s in new[] { r.Left, r.Right }) { s.LeftEdge = "fr_sh_15"; s.RightEdge = bord; }
    }

    static void Rail(RoadSide side, string token)
    {
        side.Railings.Models[0] = new Railing { Model = token };
    }

    // ouvrage : "", "pont" ou "tunnel"
    public void Apply(Road r, string cls, string ouvrage, int? vitesse)
    {
        if (!Classes.TryGetValue(cls, out var c)) return;
        var sides = c.Dual ? new[] { r.Right, r.Left } : new[] { r.Right };
        foreach (var s in sides)
        {
            if (c.Look is not null) s.Look = c.Look;
            if (c.Variant is not null) s.Variant = c.Variant;
            if (c.LeftEdge is not null) s.LeftEdge = c.LeftEdge;
            if (c.RightEdge is not null) s.RightEdge = c.RightEdge;
            string? rule = c.TrafficRule;
            if (vitesse is int v && RegleVitesse.Count > 0)
            {
                var k = RegleVitesse.Keys.OrderBy(x => Math.Abs(x - v)).First();
                if (Math.Abs(k - v) <= 10) rule = RegleVitesse[k];
            }
            if (rule is not null) s.TrafficRule = rule;
        }
        foreach (var s in new[] { r.Left, r.Right })
        {
            string? rail = ouvrage switch { "pont" => RailingPont ?? c.Railing, "tunnel" => RailingTunnel, _ => c.Railing };
            if (rail is not null) Rail(s, rail);
            if (ouvrage != "")
            {
                // pas de talus sous un pont ni dans une trémie : la route passe au-dessus/au-dessous du sol
                s.Terrain.Size = 0;
            }
        }
    }
}
