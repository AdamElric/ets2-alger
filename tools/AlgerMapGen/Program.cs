// Générateur de la carte ETS2 d'Alger.
//
// Entrée : data/processed/network_game.json (scripts/15_junctions.py) : carrefours avec leurs
// branches et tronçons de route entre carrefours. (L'ancien roads_game.json du script 03 reste
// accepté : routes seules, sans carrefours.)
//
// À chaque carrefour simple (té, fourche, croix, étoile, rond-point), le générateur choisit dans
// les fichiers du jeu le prefab dont les branches collent le mieux aux angles réels, le pose,
// l'oriente, et raccorde les routes à ses nœuds. Les carrefours complexes (échangeurs, places à
// chaussées multiples) sont laissés ouverts pour être faits à la main, et listés.
//
// Usage :
//   dotnet run --project tools/AlgerMapGen -- <network_game.json> <dossier map> [nom]
//       [--game "C:\Program Files (x86)\Steam\steamapps\common\Euro Truck Simulator 2"]
//       [--prefabs prefab_candidates.json] [--report rapport_carrefours.csv]
//   --game     : lit les prefabs du jeu (def.scs, base.scs...) pour choisir ceux des carrefours ;
//                écrit aussi la liste retenue dans prefab_candidates.json (réutilisable).
//   --prefabs  : liste de prefabs déjà extraite (évite de relire le jeu).
//   Sans --game ni --prefabs : routes seules, carrefours laissés ouverts.
//   --make-test-prefabs <dossier> : écrit de faux prefabs (té, croix, rond-point) pour tester.
//   --catalog F  : (avec --game) écrit le catalogue des définitions du jeu (routes, panneaux,
//                  entreprises...) pour scripts/22_habillage.py.
//   --sens F      : sens de circulation et voies par tronçon (scripts/27_sens.py) ; les carrefours et
//                   les types de route sont alors choisis pour que les voies se raccordent.
//   --habillage F : habillage des routes résolu (types, looks, variantes, bords, glissières).
//
// Ensuite, dans l'éditeur : ouvrir la carte, puis Map > Recompute map
// (TruckLib ne calcule pas les boîtes englobantes des objets).

using System.Globalization;
using System.Numerics;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using TruckLib;
using TruckLib.HashFs;
using TruckLib.Models.Ppd;
using TruckLib.ScsMap;
using TruckLib.Sii;

CultureInfo.DefaultThreadCurrentCulture = CultureInfo.InvariantCulture;
Thread.CurrentThread.CurrentCulture = CultureInfo.InvariantCulture;

string? Opt(string name)
{
    int i = Array.IndexOf(args, name);
    return i >= 0 && i + 1 < args.Length ? args[i + 1] : null;
}

if (Opt("--make-test-prefabs") is string testDir)
{
    TestPrefabs.Write(testDir);
    return 0;
}
var pos = args.TakeWhile(a => !a.StartsWith("--")).ToList();
if (pos.Count < 2)
{
    Console.Error.WriteLine("Usage : AlgerMapGen <network_game.json> <dossier map> [nom] [--game DIR] [--prefabs F] [--report F]");
    return 1;
}
string jsonPath = pos[0], mapDir = pos[1], mapName = pos.Count > 2 ? pos[2] : "alger";

using var doc = JsonDocument.Parse(File.ReadAllText(jsonPath));
var root = doc.RootElement;
var scale = root.GetProperty("meta").GetProperty("scale").GetSingle();

var map = new Map();
// 1:1 : le pipeline Python applique déjà l'échelle aux coordonnées.
// Ces deux valeurs règlent l'écoulement du temps en jeu (ETS2 d'origine : 19 et 3).
map.NormalScale = scale >= 0.99f ? 1 : 1 / scale;
map.CityScale = scale >= 0.99f ? 1 : 1 / scale;

static Vector3 V(JsonElement p) => new Vector3(p[0].GetSingle(), p[1].GetSingle(), p[2].GetSingle()) + Decalage.D;

// --- Ancien format : routes seules -------------------------------------------------------
if (!root.TryGetProperty("junctions", out var junctionsEl))
{
    int n = 0;
    foreach (var r in root.GetProperty("roads").EnumerateArray())
    {
        var pts = r.GetProperty("points").EnumerateArray().Select(V).ToList();
        if (pts.Count < 2) continue;
        var road = Road.Add(map, pts[0], pts[1], r.GetProperty("road_look").GetString()!);
        for (int i = 2; i < pts.Count; i++) road = road.Append(pts[i]);
        n++;
    }
    KdopCalc.Compute(map);
    map.Save(mapDir, mapName, true);
    Console.WriteLine($"{n} routes écrites (ancien format, sans carrefours).");
    return 0;
}

// --- Catalogue du jeu et habillage -------------------------------------------------------------
if (Opt("--catalog") is string catOut)
{
    if (Opt("--game") is not string g0) { Console.Error.WriteLine("--catalog demande --game"); return 1; }
    GameCatalog.Dump(PrefabCatalog.OpenGame(g0), catOut);
}
Habillage? hab = Opt("--habillage") is string habPath ? Habillage.Load(habPath) : null;
if (hab is not null) Console.WriteLine($"Habillage : {hab.Classes.Count} classes de route.");
List<Road> lastCreated = new();
bool lastEnvers = false;
int nPonts = 0, nTunnels = 0;

// --- Prefabs disponibles ---------------------------------------------------------------------
List<PrefabInfo> catalog = new();
if (Opt("--prefabs") is string pf)
    catalog = PrefabCatalog.LoadList(pf);
else if (Opt("--game") is string gameDir)
{
    catalog = PrefabCatalog.FromGame(gameDir);
    PrefabCatalog.SaveList(catalog, Path.Combine(Path.GetDirectoryName(Path.GetFullPath(jsonPath))!, "prefab_candidates.json"));
}
Console.WriteLine($"{catalog.Count} prefabs de carrefour candidats.");

var placed = new Dictionary<string, (Prefab prefab, Dictionary<int, ushort> armToNode, Vector3 centre)>();
// sens (1 : from vers to, -1 : l'inverse, 0 : double) et voies par sens de chaque tronçon
var sensDe = new Dictionary<int, (int sens, int voies)>();
if (Opt("--sens") is string sensPath)
    using (var sd = JsonDocument.Parse(File.ReadAllText(sensPath)))
        foreach (var x in sd.RootElement.GetProperty("troncons").EnumerateObject())
            sensDe[int.Parse(x.Name)] = (x.Value[0].GetInt32(), x.Value[1].GetInt32());
// voies (entrant dans le carrefour, en sortant) voulues au bout « from » ou « to » d'un tronçon
(int entre, int sort) Voulu(int eid, bool from, string cls)
{
    if (!sensDe.TryGetValue(eid, out var sv)) { int l = cls is "motorway" or "trunk" ? 2 : 1; return (l, l); }
    if (sv.sens == 0) return (sv.voies, sv.voies);
    return (sv.sens == 1) == from ? (0, sv.voies) : (sv.voies, 0);
}
// voies réelles d'un nœud de prefab posé (l'origine décale les nœuds par rapport au .ppd)
var infoDe = new Dictionary<string, PrefabInfo>();
(int entre, int sort)? VoiesNoeud(string jid, int node) =>
    infoDe.TryGetValue(jid, out var inf) && placed.TryGetValue(jid, out var pl)
        ? inf.Voies[(node + pl.prefab.Origin) % inf.Voies.Length] : null;

// --- Carrefours : choix et pose des prefabs -------------------------------------------------
var openJunctions = new Dictionary<string, (Vector3 centre, float radius)>();
var report = new StringBuilder("id;type;branches;prefab;ecart_angle_max_deg;statut\n");
var stats = new Dictionary<string, int>();
void Count(string k) => stats[k] = stats.GetValueOrDefault(k) + 1;

foreach (var j in junctionsEl.EnumerateArray())
{
    string id = j.GetProperty("id").GetString()!, type = j.GetProperty("type").GetString()!;
    var centre = V(j.GetProperty("position"));
    float radius = j.GetProperty("radius_m").GetSingle();
    var arms = j.GetProperty("arms").EnumerateArray()
        .Select(a => (edge: a.GetProperty("edge").GetInt32(), end: a.GetProperty("end").GetString()!,
                      bearing: a.GetProperty("bearing").GetSingle(), cls: a.GetProperty("cls").GetString()!,
                      voulu: Voulu(a.GetProperty("edge").GetInt32(), a.GetProperty("end").GetString() == "from", a.GetProperty("cls").GetString()!)))
        .ToList();
    openJunctions[id] = (centre, radius);
    if (type is "manuel" or "passage" || catalog.Count == 0)
    {
        report.AppendLine($"{id};{type};{arms.Count};;;{(catalog.Count == 0 ? "sans prefabs" : "à faire à la main")}");
        Count(type is "manuel" or "passage" ? "manuel" : "ouvert");
        continue;
    }
    // Si aucun prefab ne colle, on simplifie : tolérance d'angle élargie, puis on retire une à une
    // les branches les moins importantes (elles s'arrêtent au bord du carrefour) jusqu'à 3.
    static int Rank(string c) => c switch { "motorway" => 5, "trunk" => 4, "primary" => 3, "secondary" => 2, _ => 1 };
    bool isRa = type == "rond_point";
    var best = Matcher.Best(catalog, arms.Select(a => (a.bearing, a.voulu)).ToList(), radius, isRa, 30)
               ?? Matcher.Best(catalog, arms.Select(a => (a.bearing, a.voulu)).ToList(), radius, isRa, 45);
    int dropped = 0;
    while (best is null && arms.Count > 3)
    {
        (int idx, (PrefabInfo, int, float, float) m)? pick = null;
        for (int i = 0; i < arms.Count; i++)
        {
            var sub = arms.Where((_, k) => k != i).Select(a => (a.bearing, a.voulu)).ToList();
            var m = Matcher.Best(catalog, sub, radius, isRa, 45) ?? (isRa ? Matcher.Best(catalog, sub, radius, false, 45) : null);
            if (m is { } mm && (pick is null || Rank(arms[i].cls) < Rank(arms[pick.Value.idx].cls) ||
                                (Rank(arms[i].cls) == Rank(arms[pick.Value.idx].cls) && mm.Item4 < pick.Value.m.Item4)))
                pick = (i, mm);
        }
        if (pick is { } pk) { arms.RemoveAt(pk.idx); best = pk.m; }
        else arms.RemoveAt(arms.Select((a, k) => (a, k)).OrderBy(x => Rank(x.a.cls)).First().k);
        dropped++;
    }
    if (best is null && isRa)
        best = Matcher.Best(catalog, arms.Select(a => (a.bearing, a.voulu)).ToList(), radius, false, 45);
    if (dropped > 0) Count("simplifie");
    if (best is null)
    {
        report.AppendLine($"{id};{type};{arms.Count};;;aucun prefab adapté");
        Count("sans_prefab_adapte");
        continue;
    }
    var (info, shift, theta, err) = best.Value;
    infoDe[id] = info;
    var prefab = Prefab.Add(map, centre, new Token(info.Token), info.Descriptor!, Matcher.Yaw(theta, info.Token, info.Descriptor!));
    // recentre : le centre des nœuds du prefab sur le centre du carrefour
    var c = prefab.Nodes.Aggregate(Vector3.Zero, (s, n) => s + n.Position) / prefab.Nodes.Count;
    prefab.Translate(centre - c);
    // branche -> nœud : celui que le choix du prefab a associé à la branche
    var armToNode = new Dictionary<int, ushort>();
    var ordre = Enumerable.Range(0, info.Bearings.Length).OrderBy(k => info.Bearings[k]).ToArray();
    foreach (var (a, i) in arms.OrderBy(a => a.bearing).Select((a, i) => (a, i)))
        armToNode[a.edge * 2 + (a.end == "from" ? 0 : 1)] = (ushort)ordre[(i + shift) % ordre.Length];
    placed[id] = (prefab, armToNode, centre);
    report.AppendLine($"{id};{type};{arms.Count};{info.Token} ({info.PpdPath});{err:F1};{(dropped > 0 ? $"posé, simplifié ({dropped} branche(s) coupée(s))" : "posé")}");
    Count("pose_" + type);
}

// --- Choix du nœud d'origine de chaque prefab -----------------------------------------------------
// Une route qui part de l'origine d'un prefab ne peut pas finir sur l'origine d'un autre. On choisit
// donc l'origine de chaque prefab (ChangeOrigin) pour éviter que les deux bouts d'un même tronçon
// tombent sur deux origines : de préférence une branche qui ne mène pas à un autre prefab.
{
    var ends = new Dictionary<int, (string from, string to)>();
    foreach (var e in root.GetProperty("edges").EnumerateArray())
        ends[e.GetProperty("id").GetInt32()] = (e.GetProperty("from").GetString()!, e.GetProperty("to").GetString()!);
    // pour chaque prefab : nœud -> (prefab voisin, nœud voisin) ou null
    var links = new Dictionary<string, Dictionary<ushort, (string j, ushort n)?>>();
    foreach (var (jid, pl) in placed)
    {
        var d = new Dictionary<ushort, (string, ushort)?>();
        for (ushort k = 0; k < pl.prefab.Nodes.Count; k++) d[k] = null;
        foreach (var (key, node) in pl.armToNode)
        {
            int eid = key / 2; bool isFrom = key % 2 == 0;
            var (f, t) = ends[eid];
            string other = isFrom ? t : f;
            int okey = eid * 2 + (isFrom ? 1 : 0);
            if (placed.TryGetValue(other, out var po) && po.armToNode.TryGetValue(okey, out var on)) d[node] = (other, on);
        }
        links[jid] = d;
    }
    bool SortSeulement(string jid, (Prefab prefab, Dictionary<int, ushort> armToNode, Vector3 centre) pl, ushort k)
    {
        if (VoiesNoeud(jid, k) is (0, _)) return true;
        foreach (var (key, node) in pl.armToNode)
            if (node == k && sensDe.TryGetValue(key / 2, out var sv) && sv.sens == (key % 2 == 0 ? 1 : -1)) return true;
        return false;
    }
    var origin = new Dictionary<string, ushort>();
    foreach (var jid in placed.Keys)
    {
        var d = links[jid];
        var pl = placed[jid];
        // jamais l'origine sur une voie qui ne fait que sortir : la route y arriverait à contresens
        ushort best = d.Keys.OrderBy(k => SortSeulement(jid, pl, k) ? 1 : 0).ThenBy(k => d[k] is null ? 0 : (origin.TryGetValue(d[k]!.Value.j, out var oo) && oo == d[k]!.Value.n ? 2 : 1)).First();
        origin[jid] = best;
    }
    foreach (var jid in placed.Keys.ToList())
    {
        var pl = placed[jid];
        ushort k = origin[jid];
        if (k == 0) continue;
        int n = pl.prefab.Nodes.Count;
        pl.prefab.ChangeOrigin(k);
        // ChangeOrigin fait tourner la liste des nœuds : l'ancien nœud i devient (i - k) mod n
        var remap = pl.armToNode.ToDictionary(x => x.Key, x => (ushort)((x.Value - k + n) % n));
        placed[jid] = (pl.prefab, remap, pl.centre);
    }
}

// --- Villes et sites (scripts/23_sites.py) ----------------------------------------------------
if (root.TryGetProperty("villes", out var villesEl))
    foreach (var v in villesEl.EnumerateArray())
    {
        var xz = v.GetProperty("position_xz");
        var c = new Vector3(xz[0].GetSingle(), 0, xz[1].GetSingle()) + Decalage.D;
        // altitude : celle du carrefour le plus proche
        var near = openJunctions.Values.OrderBy(o => Vector2.Distance(XZ(o.centre), XZ(c))).FirstOrDefault();
        c.Y = near.centre.Y;
        var ca = CityArea.Add(map, c, v.GetProperty("token").GetString()!, v.GetProperty("largeur_m").GetSingle(), v.GetProperty("hauteur_m").GetSingle());
        Console.WriteLine($"Ville {ca.Name} ({ca.Width:0} x {ca.Height:0} m)");
    }
int nSites = 0;
if (root.TryGetProperty("sites", out var sitesEl) && Opt("--entreprises") is string entPath)
{
    using var entDoc = JsonDocument.Parse(File.ReadAllText(entPath));
    var roles = entDoc.RootElement.GetProperty("roles");
    IFileSystem? gfs = Opt("--game") is string gd ? PrefabCatalog.OpenGame(gd) : null;
    var ppdCache = new Dictionary<string, PrefabDescriptor>();
    // voie d'accès de chaque site : le tronçon qui finit sur lui
    var accessEdge = new Dictionary<string, int>();
    var accessFrom = new Dictionary<string, string>();
    var edgeEnds = new Dictionary<int, (string from, string to)>();
    foreach (var e in root.GetProperty("edges").EnumerateArray())
    {
        accessEdge[e.GetProperty("to").GetString()!] = e.GetProperty("id").GetInt32();
        accessFrom[e.GetProperty("to").GetString()!] = e.GetProperty("from").GetString()!;
        edgeEnds[e.GetProperty("id").GetInt32()] = (e.GetProperty("from").GetString()!, e.GetProperty("to").GetString()!);
    }
    foreach (var st in sitesEl.EnumerateArray())
    {
        string sid = st.GetProperty("id").GetString()!, role = st.GetProperty("role").GetString()!, city = st.GetProperty("ville").GetString()!;
        if (!roles.TryGetProperty(role, out var R) || R.GetProperty("prefab").GetString() is not { Length: > 0 } tok)
        { report.AppendLine($"{sid};site {role};;;;pas de prefab trouvé dans le jeu"); continue; }
        string ppdPath = R.GetProperty("ppd").GetString()!;
        try
        {
            if (!ppdCache.TryGetValue(ppdPath, out var ppd))
                ppdCache[ppdPath] = ppd = File.Exists(ppdPath) ? PrefabDescriptor.Open(ppdPath)
                    : PrefabDescriptor.Load((gfs ?? throw new Exception("--game requis")).ReadAllBytes(ppdPath));
            var spos = V(st.GetProperty("position"));
            float cap = st.GetProperty("cap_vers_route").GetSingle();
            // sens « vers la sortie » du prefab : de ses éléments (entreprise, pompes) vers le nœud 0,
            // mesuré sur une pose d'essai, sans rotation puis tournée de 90°
            float Out(Quaternion q)
            {
                var m = new Map();
                var p = Prefab.Add(m, Vector3.Zero, tok, ppd, q);
                var sl = p.SlaveItems.OfType<SingleNodeItem>().Select(x => x.Node.Position).ToList();
                var inner = sl.Count > 0 ? sl.Aggregate(Vector3.Zero, (a, b) => a + b) / sl.Count
                          : p.Nodes.Count > 1 ? p.Nodes.Skip(1).Aggregate(Vector3.Zero, (a, b) => a + b.Position) / (p.Nodes.Count - 1)
                          : p.Nodes[0].Position - Vector3.UnitZ;
                return Matcher.Bearing(p.Nodes[0].Position - inner);
            }
            float b0 = Out(Quaternion.Identity), b90 = Out(Quaternion.CreateFromAxisAngle(Vector3.UnitY, MathF.PI / 2));
            float sign = Math.Abs(((b90 - b0 + 360) % 360) - 90) < 10 ? 1 : -1;
            float theta = cap - b0;
            var prefab = Prefab.Add(map, spos, tok, ppd, Quaternion.CreateFromAxisAngle(Vector3.UnitY, sign * theta * MathF.PI / 180));
            if (R.TryGetProperty("variant", out var rv) && rv.GetString() is { Length: > 0 } vv) prefab.Variant = vv;
            if (R.TryGetProperty("look", out var rl) && rl.GetString() is { Length: > 0 } ll) prefab.Look = ll;
            foreach (var co in prefab.SlaveItems.OfType<Company>())
            {
                if (R.TryGetProperty("company", out var rc) && rc.GetString() is { Length: > 0 } cn) co.CompanyName = cn;
                co.CityName = city;
            }
            if (accessEdge.TryGetValue(sid, out var ae))
            {
                placed[sid] = (prefab, new Dictionary<int, ushort> { [ae * 2 + 1] = 0 }, spos);
                // l'entrée du site est l'origine de son prefab : le carrefour d'en face ne doit pas
                // présenter son origine à la voie d'accès (deux origines ne se raccordent pas)
                if (placed.TryGetValue(accessFrom[sid], out var tj) && tj.armToNode.TryGetValue(ae * 2, out var tn) && tn == 0)
                {
                    int n = tj.prefab.Nodes.Count;
                    // nouvelle origine : un nœud dont la branche ne mène pas déjà à une origine
                    bool Libre(int node)
                    {
                        foreach (var (key, nd) in tj.armToNode)
                        {
                            if (nd != node) continue;
                            int eid = key / 2;
                            var other = key % 2 == 0 ? edgeEnds[eid].to : edgeEnds[eid].from;
                            int okey = eid * 2 + (key % 2 == 0 ? 1 : 0);
                            if (placed.TryGetValue(other, out var op) && op.armToNode.TryGetValue(okey, out var on) && on == 0) return false;
                        }
                        return true;
                    }
                    int k = Enumerable.Range(1, n - 1).FirstOrDefault(Libre, 1);
                    tj.prefab.ChangeOrigin((ushort)k);
                    placed[accessFrom[sid]] = (tj.prefab, tj.armToNode.ToDictionary(x => x.Key, x => (ushort)((x.Value - k + n) % n)), tj.centre);
                }
            }
            nSites++;
        }
        catch (Exception ex) { report.AppendLine($"{sid};site {role};;{tok};;pose impossible : {ex.Message}"); }
    }
}
Console.WriteLine($"{nSites} sites (entreprises, stations-service) posés.");

// --- Panneaux bilingues (scripts/25_panneaux.py) ----------------------------------------------
int nPanneaux = 0;
if (root.TryGetProperty("panneaux", out var panEl) && !args.Contains("--sans-panneaux"))
    foreach (var pn in panEl.EnumerateArray())
    {
        var m = Model.Add(map, V(pn.GetProperty("position")), pn.GetProperty("model").GetString()!, "default", "default");
        // face du panneau vers -Z (le nord) sans rotation ; une rotation de a autour de Y la tourne vers le cap -a
        float capFace = pn.GetProperty("cap").GetSingle();
        m.Node.Rotation = Quaternion.CreateFromAxisAngle(Vector3.UnitY, -capFace * MathF.PI / 180);
        nPanneaux++;
    }
Console.WriteLine($"{nPanneaux} panneaux posés.");

// --- Routes ------------------------------------------------------------------------------------
int nRoads = 0, nItems = 0, attachErrors = 0, skipped = 0;
int nAccord = 0, nDesaccord = 0, nOuverts = 0;
foreach (var e in root.GetProperty("edges").EnumerateArray())
{
    int eid = e.GetProperty("id").GetInt32();
    string cls = e.TryGetProperty("class", out var ce) ? ce.GetString()! : "";
    var look = new Token(hab?.TypeFor(cls) ?? e.GetProperty("road_look").GetString()!);
    var pts = e.GetProperty("points").EnumerateArray().Select(V).ToList();
    // ponts et trémies (scripts/21_ouvrages.py) : type d'ouvrage de chaque point
    var ouvrageAt = new Dictionary<Vector3, string>();
    if (e.TryGetProperty("ouvrages", out var ouvs))
        foreach (var o in ouvs.EnumerateArray())
            for (int k = o.GetProperty("i0").GetInt32(); k <= o.GetProperty("i1").GetInt32() && k < pts.Count; k++)
                ouvrageAt[pts[k]] = o.GetProperty("type").GetString()!;
    int? vitesse = e.TryGetProperty("vitesse_kmh", out var ve) ? ve.GetInt32() : null;
    string from = e.GetProperty("from").GetString()!, to = e.GetProperty("to").GetString()!;

    // nœud de prefab ou bord du carrefour ouvert à chaque bout
    (Prefab p, ushort node)? startP = null, endP = null;
    if (placed.TryGetValue(from, out var A) && A.armToNode.TryGetValue(eid * 2, out var na)) startP = (A.prefab, na);
    if (placed.TryGetValue(to, out var B) && B.armToNode.TryGetValue(eid * 2 + 1, out var nb)) endP = (B.prefab, nb);

    // Toujours partir d'un prefab quand il y en a un, et finir de préférence sur un nœud qui n'est
    // pas l'origine du prefab. Si TruckLib refuse le raccord d'arrivée (arrière d'une route sur
    // l'origine d'un prefab), on efface et on reconstruit le tronçon dans l'autre sens.
    // (TruckLib : une route qui part du nœud d'origine d'un prefab part « vers l'arrière » et ne peut
    // pas finir sur le nœud d'origine d'un autre prefab ; depuis un autre nœud, tout passe.)
    // voies à chaque bout, dans le sens from -> to : (dans le sens, à contresens)
    (int f, int b) Bout(string jid, (Prefab p, ushort node)? pn, bool depart)
    {
        var (en, so) = Voulu(eid, depart, cls);
        if (pn is { } q && VoiesNoeud(jid, q.node) is { } v) (en, so) = v;
        return depart ? (so, en) : (en, so);
    }
    var v0 = Bout(from, startP, true); var v1 = Bout(to, endP, false);
    bool Ouvre((int f, int b) x, (int f, int b) y) => (x.f == 0) == (y.f == 0) && (x.b == 0) == (y.b == 0);
    var (vEntre, vSort) = Voulu(eid, true, cls);
    if (startP is null) v0 = endP is null ? (vSort, vEntre) : v1;
    if (endP is null) v1 = v0;
    if (startP is null && endP is null) nOuverts++; else if (Ouvre(v0, v1)) nAccord++; else nDesaccord++;
    // une chaussée à sens unique se construit dans le sens du trafic
    bool versTo = v0.b == 0 || v1.b == 0, versFrom = v0.f == 0 || v1.f == 0;
    int sensRoute = versTo && versFrom ? (sensDe.TryGetValue(eid, out var sw) ? sw.sens : 0) : versTo ? 1 : versFrom ? -1 : 0;
    if (sensRoute == -1)
    {
        (startP, endP) = (endP, startP); (from, to) = (to, from); pts.Reverse();
        (v0, v1) = ((v1.b, v1.f), (v0.b, v0.f));
    }
    if (sensRoute == 0 && endP is { } e0 && (startP is null || (startP is { } s9 && s9.node == 0 && e0.node != 0)))
    {
        (startP, endP) = (endP, startP);
        (from, to) = (to, from);
        pts.Reverse();
        (v0, v1) = ((v1.b, v1.f), (v0.b, v0.f));
    }
    string? lastError = null;
    bool built = false;
    for (int attempt = 0; attempt < 2 && !built; attempt++)
    {
        if (attempt == 1)
        {
            if (startP is null || endP is null) break;
            (startP, endP) = (endP, startP);
            (from, to) = (to, from);
            pts.Reverse();
            (v0, v1) = ((v1.b, v1.f), (v0.b, v0.f));
        }
        var res = BuildEdge(startP, endP, from, to, pts, look);
        if (res.skipped) { skipped++; built = true; break; }
        if (res.ok)
        {
            built = true; nItems += res.items; nRoads++;
            // du départ à l'arrivée ; la moitié proche de chaque carrefour prend les voies de ce carrefour
            bool envers = lastCreated.Count > 0 && lastEnvers;
            for (int ir = 0; ir < lastCreated.Count; ir++)
            {
                var rd = lastCreated[ir];
                if (sensDe.Count > 0)
                {
                    var (f, b) = ir * 2 < lastCreated.Count ? v0 : v1;
                    rd.RoadType = new Token(Habillage.TypeVoies(envers ? b : f, envers ? f : b, cls));
                }
                // un tronçon est sur l'ouvrage si ses deux nœuds y sont
                ouvrageAt.TryGetValue(rd.Node.Position, out var o0);
                ouvrageAt.TryGetValue(rd.ForwardNode.Position, out var o1);
                var ouv = o0 is not null && o0 == o1 ? o0 : "";
                if (ouv == "pont") nPonts++; else if (ouv == "tunnel") nTunnels++;
                hab?.Apply(rd, cls, ouv, vitesse);
                if (sensDe.Count > 0) Habillage.Bords(rd);
            }
        }
        else lastError = res.error;
    }
    if (!built)
    {
        attachErrors++;
        report.AppendLine($"{to};;;;;raccord à refaire dans l'éditeur (tronçon {eid}) : {lastError}");
    }
}

(bool ok, bool skipped, int items, string? error) BuildEdge((Prefab p, ushort node)? startP, (Prefab p, ushort node)? endP,
                                                           string from, string to, List<Vector3> pts, Token look)
{
    float Keep(string jid, (Prefab p, ushort node)? pn)
    {
        if (pn is { } q) return Vector2.Distance(XZ(q.p.Nodes[q.node].Position), XZ(placed[jid].centre)) + 4f;
        return openJunctions.TryGetValue(jid, out var oj) ? oj.radius : 0f;
    }
    float r0 = Keep(from, startP), r1 = Keep(to, endP);
    var c0 = placed.TryGetValue(from, out var pa) ? pa.centre : openJunctions.TryGetValue(from, out var oa) ? oa.centre : pts[0];
    var c1 = placed.TryGetValue(to, out var pb) ? pb.centre : openJunctions.TryGetValue(to, out var ob) ? ob.centre : pts[^1];
    var mid = pts.Where(p => (r0 == 0 || Vector2.Distance(XZ(p), XZ(c0)) > r0) &&
                             (r1 == 0 || Vector2.Distance(XZ(p), XZ(c1)) > r1)).ToList();
    if (startP is { } s0) mid.Insert(0, s0.p.Nodes[s0.node].Position);
    if (endP is { } s1) mid.Add(s1.p.Nodes[s1.node].Position);
    if (mid.Count < 2 || (startP is null && endP is null && mid.Count < pts.Count && mid.Count < 3))
    {
        // tronçon court entre deux carrefours : on le garde entier (ou nœud à nœud)
        var a0 = startP is { } q0 ? q0.p.Nodes[q0.node].Position : pts[0];
        var a1 = endP is { } q1 ? q1.p.Nodes[q1.node].Position : pts[^1];
        mid = startP is null && endP is null ? pts : new List<Vector3> { a0, a1 };
        if (Vector3.Distance(mid[0], mid[^1]) < 2f) return (false, true, 0, null);
    }

    // Depuis un prefab, TruckLib oriente la route selon le sens du nœud : elle peut partir
    // « vers l'avant » (Append) ou « vers l'arrière » (Prepend).
    var created = new List<Road>();
    Road road;
    bool fwd = true;
    if (startP is { } sp)
    {
        try { road = sp.p.AppendRoad(sp.node, mid[1], look, 0f, 0f); }
        catch (Exception ex) { return (false, false, 0, ex.Message); }
        fwd = road.ForwardItem is null;
    }
    else road = Road.Add(map, mid[0], mid[1], look);
    created.Add(road);
    Road Extend(Road r, Vector3 p) => fwd ? r.Append(p) : r.Prepend(p);
    int last = endP is null ? mid.Count : mid.Count - 1;
    for (int i = 2; i < last; i++) { road = Extend(road, mid[i]); created.Add(road); }
    if (endP is { } ep)
    {
        if (mid.Count > 2) { road = Extend(road, mid[^1]); created.Add(road); }
        var endNode = fwd ? road.ForwardNode : road.Node;
        try { ep.p.Attach(ep.node, endNode); }
        catch (Exception ex)
        {
            foreach (var r in created) map.Delete(r);
            return (false, false, 0, ex.Message + $" [départ {startP?.node}/{startP?.p.Origin} fwd={fwd} arrivée {ep.node}/{ep.p.Origin}]");
        }
    }
    lastCreated = created;
    lastEnvers = !fwd;
    return (true, false, created.Count, null);
}

static Vector2 XZ(Vector3 v) => new(v.X, v.Z);

// L'éditeur 1.62 refuse les prefabs sans apparence ni variante (« Unknown look name '' ») :
// on prend celles du modèle .pmd, « default » s'il existe, sinon la première.
if (Opt("--game") is string gdir)
{
    PrefabCatalog.FillLooks(map, PrefabCatalog.OpenGame(gdir));
    PrefabCatalog.FillRoadLooks(map, PrefabCatalog.OpenGame(gdir));
}
KdopCalc.Compute(map);
map.Save(mapDir, mapName, true);
var reportPath = Opt("--report") ?? Path.Combine(mapDir, mapName + "_carrefours.csv");
File.WriteAllText(reportPath, report.ToString(), Encoding.UTF8);
Console.WriteLine($"{nRoads} routes ({nItems} tronçons), {placed.Count} prefabs posés, {attachErrors} raccords ratés, {skipped} tronçons trop courts ignorés.");
Console.WriteLine($"Sens : {nAccord} routes dont les deux bouts s'accordent, {nDesaccord} en désaccord, {nOuverts} sans carrefour.");
Console.WriteLine($"Ouvrages : {nPonts} tronçons de pont, {nTunnels} tronçons de trémie ou tunnel.");
Console.WriteLine("Carrefours : " + string.Join(", ", stats.OrderBy(k => k.Key).Select(k => $"{k.Key} {k.Value}")));
Console.WriteLine($"Rapport : {reportPath}. Pensez à Map > Recompute map dans l'éditeur.");
return 0;


// ===================================================================================================
record PrefabInfo(string Token, string PpdPath, float[] Bearings, float[] Dists, (int entre, int sort)[] Voies)
{
    public PrefabDescriptor? Descriptor { get; set; }
}

static class Matcher
{
    static float yawSign = 0;

    public static float Bearing(Vector3 v) => (float)((Math.Atan2(v.X, -v.Z) * 180 / Math.PI + 360) % 360);
    public static float AngDiff(float a, float b) { var d = Math.Abs((a - b) % 360); return d > 180 ? 360 - d : d; }

    public static List<Vector3> PlaceScratch(string token, PrefabDescriptor ppd, Quaternion q)
    {
        var m = new Map();
        var p = Prefab.Add(m, Vector3.Zero, new Token(token), ppd, q);
        return p.Nodes.Select(x => x.Position).ToList();
    }

    // Rotation autour de Y qui fait tourner les caps de +theta (sens horaire vu du dessus) ;
    // le sens est mesuré une fois sur un vrai prefab.
    public static Quaternion Yaw(float thetaDeg, string token, PrefabDescriptor ppd)
    {
        if (yawSign == 0)
        {
            var a = PlaceScratch(token, ppd, Quaternion.Identity);
            var r = PlaceScratch(token, ppd, Quaternion.CreateFromAxisAngle(Vector3.UnitY, MathF.PI / 2));
            float d = (Bearing(r[1] - r[0]) - Bearing(a[1] - a[0]) + 360) % 360;
            yawSign = Math.Abs(d - 90) < 5 ? 1 : -1;
        }
        return Quaternion.CreateFromAxisAngle(Vector3.UnitY, yawSign * thetaDeg * MathF.PI / 180);
    }

    // écart de voies ; un sens présent d'un côté et absent de l'autre coûte bien plus qu'une voie en trop
    static float EcartVoies((int entre, int sort) a, (int entre, int sort) b) =>
        8 * (Math.Abs(a.entre - b.entre) + Math.Abs(a.sort - b.sort))
        + ((a.entre == 0) != (b.entre == 0) ? 40 : 0) + ((a.sort == 0) != (b.sort == 0) ? 40 : 0);

    public static (PrefabInfo, int, float, float)? Best(List<PrefabInfo> cat, List<(float bearing, (int entre, int sort) voulu)> arms,
                                                         float radius, bool roundabout, float maxErr = 30)
    {
        int n = arms.Count;
        var sorted = arms.OrderBy(a => a.bearing).ToList();
        (PrefabInfo, int, float, float)? best = null;
        float bestCost = float.MaxValue;
        foreach (var p in cat)
        {
            if (p.Bearings.Length != n) continue;
            bool isRound = p.PpdPath.Contains("round", StringComparison.OrdinalIgnoreCase);
            if (isRound != roundabout) continue;
            var order = Enumerable.Range(0, n).OrderBy(k => p.Bearings[k]).ToArray();
            for (int m = 0; m < n; m++)
            {
                // décalage moyen (circulaire) entre caps réels et caps du prefab
                double sx = 0, sy = 0;
                for (int i = 0; i < n; i++)
                {
                    var d = (sorted[i].bearing - p.Bearings[order[(i + m) % n]]) * Math.PI / 180;
                    sx += Math.Cos(d); sy += Math.Sin(d);
                }
                float theta = (float)(Math.Atan2(sy, sx) * 180 / Math.PI);
                float err = 0, lanes = 0;
                for (int i = 0; i < n; i++)
                {
                    int k = order[(i + m) % n];
                    err = Math.Max(err, AngDiff(sorted[i].bearing, p.Bearings[k] + theta));
                    lanes += EcartVoies(p.Voies[k], sorted[i].voulu);
                }
                if (err > maxErr) continue;
                float size = Math.Abs(p.Dists.Average() - radius);
                float cost = err + lanes + 0.3f * size;
                if (cost < bestCost) { bestCost = cost; best = (p, m, theta, err); }
            }
        }
        return best;
    }
}

static class PrefabCatalog
{
    static readonly Regex Include = new(@"cross|round|fork|junction|/t_|tjunc|x_", RegexOptions.IgnoreCase);
    static readonly Regex Exclude = new(@"company|gas|fuel|park|toll|border|depot|ferry|train|rail|service|rest|garage|dealer|truck_|bus|recruit|weigh|quarry|port|airport|tunnel|bridge|_end|gate", RegexOptions.IgnoreCase);

    public static PrefabInfo? Describe(string token, string ppdPath, PrefabDescriptor ppd)
    {
        int n = ppd.Nodes.Count;
        if (n < 3 || n > 6 || ppd.SpawnPoints.Count > 0) return null;
        // TruckLib oriente un prefab d'après le nœud d'origine : on mesure les caps des nœuds sur un
        // prefab posé sans rotation, dans une carte brouillon (l'ordre des nœuds reste celui du .ppd).
        var w = Matcher.PlaceScratch(token, ppd, Quaternion.Identity);
        var c = w.Aggregate(Vector3.Zero, (s, x) => s + x) / n;
        var b = w.Select(x => Matcher.Bearing(x - c)).ToArray();
        var d = w.Select(x => Vector2.Distance(new(x.X, x.Z), new(c.X, c.Z))).ToArray();
        var lanes = ppd.Nodes.Select(x => (entre: x.InputLines.Count(l => l >= 0), sort: x.OutputLines.Count(l => l >= 0))).ToArray();
        if (lanes.Any(l => l is (0, 0))) return null;
        return new PrefabInfo(token, ppdPath, b, d, lanes) { Descriptor = ppd };
    }

    // apparences (looks) et variantes d'un modèle .pmd : jetons de 8 octets aux décalages lus dans l'en-tête
    // (u32 version, matériaux, looks, pièces, variantes, ... ; u32 décalage des looks en 0x24, des variantes en 0x28)
    public static void FillLooks(Map map, IFileSystem fs)
    {
        var models = new Dictionary<string, string>();
        foreach (var sii in new[] { "/def/world/prefab.sii" }.Concat(fs.GetFiles("/def/world").Where(f => Regex.IsMatch(f, @"prefab\..*\.sii$"))))
        {
            try
            {
                foreach (var u in SiiFile.Open(sii, fs, true).Units.Where(u => u.Class == "prefab_model"))
                    if (u.Attributes.TryGetValue("model_desc", out var md) && md is string mp)
                        models[u.Name.StartsWith("prefab.") ? u.Name[7..] : u.Name] = mp;
            }
            catch { }
        }
        var cache = new Dictionary<string, (Token look, Token variant)?>();
        int fixedN = 0, missing = 0;
        foreach (var p in map.MapItems.Values.OfType<Prefab>())
        {
            var key = p.Model.ToString();
            if (!cache.TryGetValue(key, out var lv))
            {
                lv = null;
                if (models.TryGetValue(key, out var mp) && fs.FileExists(mp))
                {
                    try
                    {
                        var b = fs.ReadAllBytes(mp);
                        int nLook = BitConverter.ToInt32(b, 8), nVar = BitConverter.ToInt32(b, 16);
                        int offLook = BitConverter.ToInt32(b, 0x24), offVar = BitConverter.ToInt32(b, 0x28);
                        var looks = Enumerable.Range(0, nLook).Select(i => new Token(BitConverter.ToUInt64(b, offLook + 8 * i))).ToList();
                        var vars = Enumerable.Range(0, nVar).Select(i => new Token(BitConverter.ToUInt64(b, offVar + 8 * i))).ToList();
                        if (looks.Count > 0 && vars.Count > 0)
                            lv = (looks.FirstOrDefault(t => t.ToString() == "default", looks[0]),
                                  vars.FirstOrDefault(t => t.ToString() == "default", vars[0]));
                    }
                    catch { }
                }
                cache[key] = lv;
            }
            if (lv is not { } v) { missing++; continue; }
            if (string.IsNullOrEmpty(p.Look.ToString())) p.Look = v.look;
            if (string.IsNullOrEmpty(p.Variant.ToString())) p.Variant = v.variant;
            fixedN++;
        }
        Console.WriteLine($"Apparences des prefabs : {fixedN} réglés, {missing} sans modèle lisible.");
    }

    // (looks, variantes) d'un modèle .pmd, lus dans l'en-tête comme pour les prefabs
    static (List<Token> looks, List<Token> vars)? PmdLooks(IFileSystem fs, string path)
    {
        if (!fs.FileExists(path)) return null;
        try
        {
            var b = fs.ReadAllBytes(path);
            int nLook = BitConverter.ToInt32(b, 8), nVar = BitConverter.ToInt32(b, 16);
            int offLook = BitConverter.ToInt32(b, 0x24), offVar = BitConverter.ToInt32(b, 0x28);
            return (Enumerable.Range(0, nLook).Select(i => new Token(BitConverter.ToUInt64(b, offLook + 8 * i))).ToList(),
                    Enumerable.Range(0, nVar).Select(i => new Token(BitConverter.ToUInt64(b, offVar + 8 * i))).ToList());
        }
        catch { return null; }
    }

    // Routes à gabarit (road_look template_right/left) : sans look ni variante, le jeu ne dessine
    // rien et la route n'a pas de collision. On prend le premier look du gabarit et une variante
    // à ligne discontinue si elle existe.
    public static void FillRoadLooks(Map map, IFileSystem fs)
    {
        var tpl = new Dictionary<string, (string? right, string? left)>();
        foreach (var sii in fs.GetFiles("/def/world").Where(f => Regex.IsMatch(f, @"road_look.*\.sii$")))
        {
            try
            {
                foreach (var u in SiiFile.Open(sii, fs, true).Units.Where(u => u.Class == "road_look"))
                {
                    u.Attributes.TryGetValue("template_right", out var tr);
                    u.Attributes.TryGetValue("template_left", out var tl);
                    var name = u.Name.StartsWith("road.") ? u.Name[5..] : u.Name;
                    tpl[name] = (tr as string, tl as string);
                }
            }
            catch (Exception ex) { Console.Error.WriteLine($"lecture {sii} : {ex.Message}"); }
        }
        string[] prefVar = { "broken_fr", "broken", "default", "city" };
        var cache = new Dictionary<string, (Token look, Token variant)?>();
        (Token, Token)? Pick(string? pmd)
        {
            if (pmd is null) return null;
            if (cache.TryGetValue(pmd, out var c)) return c;
            (Token, Token)? r = null;
            if (PmdLooks(fs, pmd) is { } lv && lv.looks.Count > 0 && lv.vars.Count > 0)
                r = (lv.looks[0], prefVar.Select(p => lv.vars.FirstOrDefault(t => t.ToString() == p)).FirstOrDefault(t => t.Value != 0, lv.vars[0]));
            return cache[pmd] = r;
        }
        int fixedN = 0, missing = 0;
        foreach (var road in map.MapItems.Values.OfType<Road>())
        {
            if (!tpl.TryGetValue(road.RoadType.ToString(), out var t) || t.right is null) { missing++; continue; }
            var right = Pick(t.right);
            var left = Pick(t.left ?? t.right);
            if (right is { } rv)
            {
                if (string.IsNullOrEmpty(road.Right.Look.ToString())) road.Right.Look = rv.Item1;
                if (string.IsNullOrEmpty(road.Right.Variant.ToString())) road.Right.Variant = rv.Item2;
            }
            if (left is { } lv2)
            {
                if (string.IsNullOrEmpty(road.Left.Look.ToString())) road.Left.Look = lv2.Item1;
                if (string.IsNullOrEmpty(road.Left.Variant.ToString())) road.Left.Variant = lv2.Item2;
            }
            if (right is null) missing++; else fixedN++;
        }
        Console.WriteLine($"Apparences des routes : {fixedN} réglées, {missing} sans gabarit lisible.");
    }
    static MultiFs? gameFs;
    public static MultiFs OpenGame(string gameDir) => gameFs ??= new MultiFs(Directory.GetFiles(gameDir, "*.scs")
            .Where(f => !Path.GetFileName(f).StartsWith("locale"))
            .Select(f => { try { return (IFileSystem)HashFsReader.Open(f); } catch { return null; } })
            .Where(r => r is not null).ToList()!);

    public static List<PrefabInfo> FromGame(string gameDir)
    {
        var fs = OpenGame(gameDir);
        var units = new List<Unit>();
        foreach (var sii in new[] { "/def/world/prefab.sii" }.Concat(fs.GetFiles("/def/world").Where(f => Regex.IsMatch(f, @"prefab\..*\.sii$"))))
        {
            try { units.AddRange(SiiFile.Open(sii, fs, true).Units); }
            catch (Exception ex) { Console.Error.WriteLine($"lecture {sii} : {ex.Message}"); }
        }
        var list = new List<PrefabInfo>();
        foreach (var u in units.Where(u => u.Class == "prefab_model"))
        {
            if (!u.Attributes.TryGetValue("prefab_desc", out var pdObj) || pdObj is not string ppdPath) continue;
            if (!Include.IsMatch(ppdPath) || Exclude.IsMatch(ppdPath)) continue;
            var token = u.Name.StartsWith("prefab.") ? u.Name[7..] : u.Name;
            try
            {
                var info = Describe(token, ppdPath, PrefabDescriptor.Load(fs.ReadAllBytes(ppdPath)));
                if (info is not null) list.Add(info);
            }
            catch { /* ppd illisible : ignoré */ }
        }
        return list;
    }

    public static void SaveList(List<PrefabInfo> list, string path)
    {
        // on garde les .ppd extraits à côté pour relancer sans le jeu
        var dir = Path.Combine(Path.GetDirectoryName(path)!, "prefab_ppd");
        Directory.CreateDirectory(dir);
        var rows = list.Select(p =>
        {
            var local = Path.Combine(dir, p.Token + ".ppd");
            p.Descriptor!.Save(local);
            return new { token = p.Token, ppd = p.PpdPath, local };
        });
        File.WriteAllText(path, JsonSerializer.Serialize(rows, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Liste des prefabs : {path}");
    }

    public static List<PrefabInfo> LoadList(string path)
    {
        var baseDir = Path.GetDirectoryName(Path.GetFullPath(path))!;
        using var d = JsonDocument.Parse(File.ReadAllText(path));
        var list = new List<PrefabInfo>();
        foreach (var r in d.RootElement.EnumerateArray())
        {
            var local = r.GetProperty("local").GetString()!;
            if (!Path.IsPathRooted(local)) local = Path.Combine(baseDir, local);
            var info = Describe(r.GetProperty("token").GetString()!, r.GetProperty("ppd").GetString()!, PrefabDescriptor.Open(local));
            if (info is not null) list.Add(info);
        }
        return list;
    }
}

// Plusieurs archives .scs vues comme un seul système de fichiers (la dernière ouverte gagne).
class MultiFs(List<IFileSystem> parts) : IFileSystem
{
    public char DirectorySeparator => '/';
    IFileSystem? Find(string p) => parts.LastOrDefault(f => { try { return f.FileExists(p); } catch { return false; } });
    public bool FileExists(string p) => Find(p) is not null;
    public bool DirectoryExists(string p) => parts.Any(f => { try { return f.DirectoryExists(p); } catch { return false; } });
    public IList<string> GetFiles(string p) => parts.SelectMany(f => { try { return f.GetFiles(p); } catch { return new List<string>(); } }).Distinct().ToList();
    public byte[] ReadAllBytes(string p) => (Find(p) ?? throw new FileNotFoundException(p)).ReadAllBytes(p);
    public string ReadAllText(string p) => (Find(p) ?? throw new FileNotFoundException(p)).ReadAllText(p);
    public string ReadAllText(string p, Encoding e) => (Find(p) ?? throw new FileNotFoundException(p)).ReadAllText(p, e);
    public Stream Open(string p) => (Find(p) ?? throw new FileNotFoundException(p)).Open(p);
    public string GetParent(string p) => p.Contains('/') ? p[..p.LastIndexOf('/')] : "";
}

// Faux prefabs pour tester le générateur sans les fichiers du jeu.
static class TestPrefabs
{
    static ControlNode N(float x, float z)
    {
        var dir = Vector3.Normalize(new Vector3(-x, 0, -z)); // vers l'intérieur
        return new ControlNode { Position = new Vector3(x, 0, z), Direction = dir, InputLines = new[] { 0, -1, -1, -1, -1, -1, -1, -1 }, OutputLines = new[] { 1, -1, -1, -1, -1, -1, -1, -1 } };
    }

    public static void Write(string dir)
    {
        Directory.CreateDirectory(dir);
        var defs = new (string token, string path, (float, float)[] nodes)[]
        {
            ("testte", "/prefab2/cross_temp/test_t_cross.ppd", new[] { (-10f, 0f), (10f, 0f), (0f, 10f) }),
            ("testx", "/prefab2/cross_temp/test_x_cross.ppd", new[] { (-10f, 0f), (10f, 0f), (0f, 10f), (0f, -10f) }),
            ("testy", "/prefab2/cross_temp/test_fork_cross.ppd", new[] { (0f, 12f), (-8.7f, -5f), (8.7f, -5f) }),
            ("testrp4", "/prefab2/roundabout/test_round4.ppd", new[] { (-18f, 0f), (18f, 0f), (0f, 18f), (0f, -18f) }),
            ("testrp3", "/prefab2/roundabout/test_round3.ppd", new[] { (0f, 18f), (-15.6f, -9f), (15.6f, -9f) }),
            ("testsortie", "/prefab2/fork_temp/test_hw_exit_fork.ppd", new[] { (0f, 30f), (-2f, -30f), (9f, -29f) }),
            ("testy120", "/prefab2/fork_temp/test_fork_wide.ppd", new[] { (0f, 15f), (-12f, -9f), (4f, -14f) }),
        };
        var rows = new List<object>();
        foreach (var (token, path, nodes) in defs)
        {
            var ppd = new PrefabDescriptor();
            foreach (var (x, z) in nodes) ppd.Nodes.Add(N(x, z));
            var local = Path.Combine(dir, token + ".ppd");
            ppd.Save(local);
            rows.Add(new { token, ppd = path, local = token + ".ppd" });
        }
        File.WriteAllText(Path.Combine(dir, "prefab_candidates.json"), JsonSerializer.Serialize(rows, new JsonSerializerOptions { WriteIndented = true }));
        // faux dépôt et fausse station : un nœud d'entrée, l'intérieur au nord (z négatif)
        var roles = new Dictionary<string, object>();
        foreach (var (token, type) in new[] { ("testdepot", SpawnPointType.CompanyPoint), ("testgas", SpawnPointType.GasStation) })
        {
            var ppd = new PrefabDescriptor();
            ppd.Nodes.Add(new ControlNode { Position = Vector3.Zero, Direction = new Vector3(0, 0, -1),
                InputLines = new[] { 0, -1, -1, -1, -1, -1, -1, -1 }, OutputLines = new[] { 1, -1, -1, -1, -1, -1, -1, -1 } });
            ppd.SpawnPoints.Add(new SpawnPoint { Type = type, Position = new Vector3(0, 0, -25) });
            var local = Path.GetFullPath(Path.Combine(dir, token + ".ppd"));
            ppd.Save(local);
            foreach (var role in type == SpawnPointType.GasStation ? new[] { "carburant" } : new[] { "port", "usine", "entrepot", "commerce" })
                roles[role] = new { prefab = token, ppd = local, company = "test_" + role };
        }
        File.WriteAllText(Path.Combine(dir, "entreprises_test.json"), JsonSerializer.Serialize(new { roles }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"{defs.Length} faux prefabs écrits dans {dir}");
    }
}

// Décalage global (m) pour placer Alger dans une zone vide de la carte « europe » du jeu :
// variable d'environnement ALGER_DECALAGE="dx,dz" (ex. "-24000,92000"), absente = aucun décalage.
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
