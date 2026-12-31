using System.Numerics;
using System.Reflection;
using TruckLib.ScsMap;

// Boîtes englobantes (k-DOP) des objets. TruckLib les laisse factices (1..2 près de l'origine) : le jeu
// croit alors tout l'objet à l'origine, n'affiche rien et n'a pas de collision (« tout est noir, le
// camion tombe »), et l'éditeur essaie de tout dessiner d'un coup et plante. Axes relevés dans la carte
// du jeu : x, y, z, (x+z)/2, (x-z)/2. Les boîtes sont volontairement larges (simple tri pour l'affichage).
static class KdopCalc
{
    static readonly BindingFlags BF = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance;

    public static void Compute(Map map)
    {
        var kp = typeof(MapItem).GetProperty("Kdop", BF)!;
        int n = 0;
        foreach (var it in map.MapItems.Values)
        {
            var k = kp.GetValue(it);
            if (k is null) continue;
            var kt = k.GetType();
            var mins = (float[])kt.GetProperty("Minimums", BF)!.GetValue(k)!;
            var maxs = (float[])kt.GetProperty("Maximums", BF)!.GetValue(k)!;
            var (pts, padH, padDown, padUp) = Points(it);
            if (pts.Count == 0) continue;
            float[] lo = { float.MaxValue, float.MaxValue, float.MaxValue, float.MaxValue, float.MaxValue };
            float[] hi = { float.MinValue, float.MinValue, float.MinValue, float.MinValue, float.MinValue };
            foreach (var p in pts)
            {
                float[] v = { p.X, p.Y, p.Z, (p.X + p.Z) / 2, (p.X - p.Z) / 2 };
                for (int i = 0; i < 5; i++) { lo[i] = Math.Min(lo[i], v[i]); hi[i] = Math.Max(hi[i], v[i]); }
            }
            float[] pad = { padH, 0, padH, padH, padH };
            for (int i = 0; i < 5; i++) { mins[i] = lo[i] - pad[i]; maxs[i] = hi[i] + pad[i]; }
            mins[1] = lo[1] - padDown; maxs[1] = hi[1] + padUp;
            n++;
        }
        Console.WriteLine($"Boîtes englobantes calculées : {n} objets.");
    }

    static (List<Vector3>, float, float, float) Points(MapItem it)
    {
        switch (it)
        {
            case Road r: return (new() { r.Node.Position, r.ForwardNode.Position }, 60, 30, 40);
            case Prefab p: return (p.Nodes.Select(x => x.Position).ToList(), 80, 30, 40);
            case Model m:
                float s = Math.Max(1, Math.Max(m.Scale.X, m.Scale.Z));
                return (new() { m.Node.Position }, 15 * s, 5, 40 * Math.Max(1, m.Scale.Y));
            case BezierPatch b:
                var c = b.Node.Position; var l = new List<Vector3>();
                for (int i = 0; i < 4; i++) for (int j = 0; j < 4; j++)
                {
                    var q = b.ControlPoints[i, j];
                    // points de contrôle relatifs au nœud (TruckLib) ; s'ils semblent absolus, on les garde tels quels
                    l.Add(Vector2.Distance(new(q.X, q.Z), new(c.X, c.Z)) < Vector2.Distance(new(q.X, q.Z), Vector2.Zero) ? q : c + q);
                }
                return (l, 10, 10, 30);
            default:
                var nodes = it.GetType().GetProperty("Node", BF)?.GetValue(it) is INode nd ? new List<Vector3> { nd.Position } : new();
                if (it.GetType().GetProperty("Nodes", BF)?.GetValue(it) is System.Collections.IEnumerable ns)
                    foreach (var o in ns) if (o is INode x) nodes.Add(x.Position);
                return (nodes, 50, 20, 40);
        }
    }
}