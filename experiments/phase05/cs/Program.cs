// Same reference workload as kernel_numpy.py / kernel_pyobj.py, compiled (.NET 9), structure-of-arrays.
// Input: raw world dumped by dump_world.py (identical generated world). Not included: transfers (same as pyobj).
using System.Diagnostics;
using System.Text.Json;

static class P
{
    const int NA = 43;
    static readonly int[] Quota = { 1, 4, 4, 2 };
    static readonly float[] ScW = { 0.01f, 0.08f, 0.25f, 0.66f };
    static readonly int[] PosPattern = { 0,1,1,2,2,3,1,2,0,1,2,3,1,2,3,0,1,2,1,3,2,1,2,0 };
    static float[,] Wt = new float[4, NA];
    static bool[] Phys = new bool[NA];

    static int N, C, Weeks, Year;
    static byte[] att, age, posg, pa, prone;
    static float[] ca, wage, fatigue, clubRep;
    static int[] club, schedOff, schedH, schedA, clubTarget;
    static ushort[] contractEnd, minutes;
    static byte[] inj, apps, goals;
    static double[] clubFin;
    static int[] pts;
    static long matches, goalsTotal;
    static bool parallel;

    static T[] Load<T>(string dir, string name) where T : struct
    {
        var bytes = File.ReadAllBytes(Path.Combine(dir, name));
        var arr = new T[bytes.Length / System.Runtime.InteropServices.Marshal.SizeOf<T>()];
        Buffer.BlockCopy(bytes, 0, arr, 0, bytes.Length);
        return arr;
    }

    static void InitWeights()
    {
        void S(int g, (int, float)[] d) { float s = d.Sum(x => x.Item2); foreach (var (k, v) in d) Wt[g, k] = v / s; }
        S(0, new[] { (36, 3f), (37, 2f), (38, 1f), (39, 3f), (40, 1f), (41, 4f), (42, 2f), (24, 1f), (17, 1f), (18, 1f) });
        S(1, new[] { (9, 3f), (12, 3f), (6, 2f), (24, 3f), (15, 2f), (18, 2f), (16, 1f), (35, 2f), (31, 1f), (33, 1.5f), (10, 1f), (19, 1f), (25, 1f) });
        S(2, new[] { (10, 3f), (19, 2f), (26, 2f), (25, 1.5f), (27, 2f), (34, 2f), (13, 2f), (4, 1.5f), (2, 1f), (17, 1f), (12, 1f), (15, 1f) });
        S(3, new[] { (3, 4f), (23, 3f), (2, 2f), (33, 2f), (28, 2f), (17, 2f), (4, 1.5f), (13, 1.5f), (15, 1f), (7, 1f), (6, 1f), (21, 1f) });
        for (int i = 28; i < 36; i++) Phys[i] = true;
    }

    static float CalcCa(int i)
    {
        int g = posg[i]; float s = 0; int o = i * NA;
        for (int k = 0; k < NA; k++) s += att[o + k] * Wt[g, k];
        return s * 5f;
    }

    static int Poisson(Random r, double lam)
    {
        double L = Math.Exp(-lam), p = 1; int k = 0;
        do { k++; p *= r.NextDouble(); } while (p > L);
        return k - 1;
    }

    static int[][] squads;
    static void BuildSquads()
    {
        var lists = new List<int>[C];
        for (int c = 0; c < C; c++) lists[c] = new List<int>(32);
        for (int i = 0; i < N; i++) if (club[i] >= 0) lists[club[i]].Add(i);
        squads = lists.Select(l => l.ToArray()).ToArray();
    }

    static void Lineup(int c, Span<int> selIdx, out int nsel, Span<float> selScore, Span<float> gm)
    {
        var sq = squads[c]; nsel = 0; gm.Clear();
        Span<int> cnt = stackalloc int[4];
        // pick per group top-quota by score (simple partial selection)
        for (int g = 0; g < 4; g++)
        {
            for (int q = 0; q < Quota[g]; q++)
            {
                int best = -1; float bs = -1;
                foreach (var i in sq)
                {
                    if (posg[i] != g || inj[i] > 0) continue;
                    bool taken = false;
                    for (int t = 0; t < nsel; t++) if (selIdx[t] == i) { taken = true; break; }
                    if (taken) continue;
                    float s = ca[i] * (1f - fatigue[i] / 200f);
                    if (s > bs) { bs = s; best = i; }
                }
                if (best < 0) break;
                selIdx[nsel] = best; selScore[nsel] = bs; nsel++; gm[g] += bs / Quota[g];
            }
        }
    }

    static void Play(int h, int a, Random rng)
    {
        Span<int> sh = stackalloc int[11], sa = stackalloc int[11];
        Span<float> ssh = stackalloc float[11], ssa = stackalloc float[11], gh = stackalloc float[4], ga = stackalloc float[4];
        Lineup(h, sh, out int nh, ssh, gh); Lineup(a, sa, out int na, ssa, ga);
        double atth = 0.35 * gh[2] + 0.65 * gh[3], atta = 0.35 * ga[2] + 0.65 * ga[3];
        double defh = 0.25 * gh[0] + 0.75 * gh[1], defa = 0.25 * ga[0] + 0.75 * ga[1];
        double lh = Math.Clamp(1.45 * Math.Exp(0.035 * (atth - defa)), 0.05, 6.0);
        double la = Math.Clamp(1.15 * Math.Exp(0.035 * (atta - defh)), 0.05, 6.0);
        int gH = Poisson(rng, lh), gA = Poisson(rng, la);
        for (int side = 0; side < 2; side++)
        {
            var sel = side == 0 ? sh : sa; var sc = side == 0 ? ssh : ssa; int n = side == 0 ? nh : na; int gl = Math.Min(side == 0 ? gH : gA, 8);
            Span<float> w = stackalloc float[11]; float tot = 0;
            for (int k = 0; k < n; k++) { w[k] = ScW[posg[sel[k]]] * Math.Max(sc[k], 1f); tot += w[k]; }
            for (int gi = 0; gi < gl && tot > 0; gi++)
            {
                double u = rng.NextDouble() * tot, acc = 0;
                for (int k = 0; k < n; k++) { acc += w[k]; if (acc >= u) { goals[sel[k]]++; break; } }
            }
            for (int k = 0; k < n; k++)
            {
                int i = sel[k]; minutes[i] += 90; apps[i]++; fatigue[i] = Math.Min(100f, fatigue[i] + 22f);
                if (rng.NextDouble() < 0.004 * (prone[i] / 10.0) * (1.0 + fatigue[i] / 100.0)) inj[i] = (byte)rng.Next(1, 9);
            }
        }
        pts[h] += gH > gA ? 3 : (gH == gA ? 1 : 0); pts[a] += gA > gH ? 3 : (gH == gA ? 1 : 0);
        Interlocked.Increment(ref matches); Interlocked.Add(ref goalsTotal, gH + gA);
    }

    static void Main(string[] args)
    {
        string dir = args[0]; int seasons = args.Length > 1 ? int.Parse(args[1]) : 1; parallel = args.Length > 2 && args[2] == "par";
        InitWeights();
        var meta = JsonDocument.Parse(File.ReadAllText(Path.Combine(dir, "meta.json"))).RootElement;
        N = meta.GetProperty("players").GetInt32(); C = meta.GetProperty("clubs").GetInt32(); Weeks = meta.GetProperty("weeks").GetInt32(); Year = meta.GetProperty("year").GetInt32();
        long m0 = GC.GetTotalMemory(true);
        att = Load<byte>(dir, "att.bin"); age = Load<byte>(dir, "age.bin"); posg = Load<byte>(dir, "posg.bin"); pa = Load<byte>(dir, "pa.bin");
        ca = Load<float>(dir, "ca.bin"); club = Load<int>(dir, "club.bin"); contractEnd = Load<ushort>(dir, "contract_end.bin");
        wage = Load<float>(dir, "wage.bin"); prone = Load<byte>(dir, "prone.bin"); clubRep = Load<float>(dir, "club_rep.bin");
        clubFin = Load<double>(dir, "club_fin.bin"); clubTarget = Load<int>(dir, "club_target.bin");
        schedOff = Load<int>(dir, "sched_off.bin"); schedH = Load<int>(dir, "sched_h.bin"); schedA = Load<int>(dir, "sched_a.bin");
        fatigue = new float[N]; inj = new byte[N]; minutes = new ushort[N]; apps = new byte[N]; goals = new byte[N]; pts = new int[C];
        BuildSquads();
        double memMb = (GC.GetTotalMemory(true) - m0) / 1048576.0;
        var results = new List<object>();
        for (int s = 0; s < seasons; s++)
        {
            matches = 0; goalsTotal = 0; var sw = Stopwatch.StartNew(); var wk = new List<double>();
            double tRec = 0, tMatch = 0;
            for (int w = 0; w < Weeks; w++)
            {
                var tw = Stopwatch.StartNew();
                var t0 = Stopwatch.StartNew();
                for (int i = 0; i < N; i++) { if (fatigue[i] > 0) fatigue[i] = Math.Max(0f, fatigue[i] - 9f); if (inj[i] > 0) inj[i]--; }
                tRec += t0.Elapsed.TotalSeconds; t0.Restart();
                int a0 = schedOff[w], a1 = schedOff[w + 1], year = Year, wk0 = w;
                if (parallel) Parallel.For(a0, a1, m => Play(schedH[m], schedA[m], new Random(unchecked(s * 1000003 + wk0 * 7919 + m))));
                else { var rng = new Random(s * 1000003 + w); for (int m = a0; m < a1; m++) Play(schedH[m], schedA[m], rng); }
                tMatch += t0.Elapsed.TotalSeconds;
                wk.Add(tw.Elapsed.TotalSeconds);
            }
            double tWeeks = sw.Elapsed.TotalSeconds; sw.Restart();
            // rollover: archive rows (in memory copy), development, contracts, retirement, refill, youth
            var rng2 = new Random(999 + s);
            var arch = new (int, int, byte, byte, ushort, byte, float)[N];
            for (int i = 0; i < N; i++) arch[i] = (i, club[i], age[i], apps[i], minutes[i], goals[i], ca[i]);
            double tArch = sw.Elapsed.TotalSeconds; sw.Restart();
            Action<int> dev = i =>
            {
                var r = new Random(unchecked(i * 31 + s * 977));
                double a = age[i], gap = Math.Clamp((pa[i] - ca[i]) / 100.0, 0, 1), pt = Math.Min(1.0, minutes[i] / (Weeks * 90.0));
                double rate = a <= 21 ? 0.30 : (a <= 27 ? 0.06 : -0.10 - 0.03 * Math.Max(a - 30, 0));
                double bs = rate * (0.4 + gap) * (0.5 + pt); int o = i * NA;
                for (int k = 0; k < NA; k++)
                {
                    double u1 = 1.0 - r.NextDouble(), u2 = r.NextDouble();
                    double d = bs + 0.35 * Math.Sqrt(-2.0 * Math.Log(u1)) * Math.Cos(2 * Math.PI * u2);
                    if (d < 0 && a > 30 && Phys[k]) d *= 1.5;
                    d += r.NextDouble();
                    int v = att[o + k] + (int)Math.Floor(d); att[o + k] = (byte)Math.Clamp(v, 1, 20);
                }
                age[i]++; ca[i] = CalcCa(i);
            };
            if (parallel) Parallel.For(0, N, dev); else for (int i = 0; i < N; i++) dev(i);
            double tDev = sw.Elapsed.TotalSeconds; sw.Restart();
            Year++;
            int retired = 0;
            for (int i = 0; i < N; i++)
            {
                if (contractEnd[i] <= Year - 1 && club[i] >= 0 && rng2.NextDouble() > 0.55 + 0.3 * ca[i] / 100.0) club[i] = -1;
                bool ret = rng2.NextDouble() < Math.Clamp((age[i] - 32.0) * 0.18, 0, 1) || age[i] >= 40;
                if (ret) { club[i] = -2; retired++; }
                minutes[i] = 0; apps[i] = 0; goals[i] = 0; fatigue[i] = 0; inj[i] = 0;
            }
            // refill: best free agents to richest deficit clubs (reuse slots of retired players for youth)
            var cnt = new int[C]; foreach (var c in club) if (c >= 0) cnt[c]++;
            var slots = new List<int>(); for (int c = 0; c < C; c++) for (int k = cnt[c]; k < clubTarget[c]; k++) slots.Add(c);
            { var sa = slots.ToArray(); var keys = sa.Select(x => -clubRep[x] + rng2.NextDouble() * 3.0).ToArray(); Array.Sort(keys, sa); slots = sa.ToList(); }
            var fa = Enumerable.Range(0, N).Where(i => club[i] == -1).OrderByDescending(i => ca[i]).ToList();
            int nfa = Math.Min(fa.Count, slots.Count);
            for (int k = 0; k < nfa; k++) { club[fa[k]] = slots[k]; contractEnd[fa[k]] = (ushort)(Year + rng2.Next(1, 4)); }
            var dead = Enumerable.Range(0, N).Where(i => club[i] < 0).ToList();
            int newYouth = 0;
            for (int k = nfa; k < slots.Count && k - nfa < dead.Count; k++)
            {
                int i = dead[k - nfa], c = slots[k]; int g = PosPattern[rng2.Next(PosPattern.Length)];
                double ab = Math.Clamp(8 + 0.45 * clubRep[c] + 6.0 * (rng2.NextDouble() - 0.5) * 2, 3, 80);
                posg[i] = (byte)g; age[i] = (byte)rng2.Next(16, 19); club[i] = c;
                for (int q = 0; q < NA; q++) att[i * NA + q] = (byte)Math.Clamp((int)Math.Round(2 + ab / 100 * 14 * 0.7 + 1.3 * (rng2.NextDouble() - 0.5) * 2), 1, 20);
                ca[i] = CalcCa(i); pa[i] = (byte)Math.Min(100, ab + 10); contractEnd[i] = (ushort)(Year + rng2.Next(2, 5)); newYouth++;
            }
            for (int i = 0; i < N; i++) if (club[i] < 0) club[i] = 0; // keep array dense (benchmark only)
            BuildSquads(); Array.Clear(pts);
            double tRoll = sw.Elapsed.TotalSeconds;
            wk.Sort();
            results.Add(new { season = s, t_weeks_s = tWeeks, t_rollover_s = tArch + tDev + tRoll, t_total_s = tWeeks + tArch + tDev + tRoll, week_p50_s = wk[wk.Count / 2],
                phase_s = new { recover = tRec, matches = tMatch, archive = tArch, development = tDev, contracts_youth = tRoll },
                matches, goals_per_match = (double)goalsTotal / Math.Max(1, matches), parallel, retired });
        }
        Console.WriteLine(JsonSerializer.Serialize(new { candidate = parallel ? "csharp_soa_parallel" : "csharp_soa", players = N, clubs = C, match_weeks = Weeks,
            mem_world_mb = memMb, rss_mb = System.Diagnostics.Process.GetCurrentProcess().WorkingSet64 / 1048576.0,
            peak_mb = System.Diagnostics.Process.GetCurrentProcess().PeakWorkingSet64 / 1048576.0, seasons = results }));
    }
}
