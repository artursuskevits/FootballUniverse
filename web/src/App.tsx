import { JobsPage as JobsRoute, PeoplePage } from "./relations";
import { ScoutingPage, NegotiationPage, SellPage, TransferHub } from "./transfers";
import { CareerStart, ContinueMenu, DirectorHome, Inbox, SquadPlanner } from "./director";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BrowserRouter, Link, NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { CountryEconomyPage, EconomyPage, NewsPage, TransferCentre, YouthPage } from "./business";
import { api, J } from "./api";
import { ComparePage } from "./compare";
import {
  AssociationPage, Associations, ClubPage, CompetitionPage, Home, NationalTeamPage, NationalTeamsPage, HistoryPage, PersonPage, PlayersPage, Setup, StaffPage,
} from "./pages";
import { Crumb, fmt, MetaCtx, PrefsCtx, Saved, World } from "./ui";
import { CoveragePage } from "./coverage";
import { MatchPage } from "./match";
import { CoefficientsPage, InternationalHub, IntlClubCompPage, NationsLeaguePage, NtCompPage, RankingsPage } from "./international";

const ROUTE: J = { association: "association", competition: "competition", club: "club", player: "person", staff: "person" };

function load<T>(key: string, dflt: T): T {
  try { const v = localStorage.getItem(key); return v ? (JSON.parse(v) as T) : dflt; } catch { return dflt; }
}
function save(key: string, v: unknown) { try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* private mode */ } }

/** Ctrl+K command palette: server-side search + commands. */
function Palette({ onClose, status, advance, prefs }: { onClose: () => void; status: J; advance: (d: number) => void; prefs: J }) {
  const [q, setQ] = useState("");
  const [res, setRes] = useState<J>(null);
  const [idx, setIdx] = useState(0);
  const nav = useNavigate();
  const timer = useRef<number>();
  const commands = useMemo(() => [
    { label: "Advance 1 day", run: () => advance(1) }, { label: "Advance 1 week", run: () => advance(7) },
    { label: "Advance 1 month", run: () => advance(30) },
    { label: "Toggle compact tables", run: () => prefs.setDensity(prefs.density === "compact" ? "normal" : "compact") },
    { label: "Toggle light/dark theme", run: () => prefs.setTheme(prefs.theme === "light" ? "dark" : "light") },
    { label: "Go to National teams", run: () => nav("/national-teams") }, { label: "Go to International", run: () => nav("/international") }, { label: "Go to Players", run: () => nav("/players") }, { label: "Compare players", run: () => nav("/compare") }, { label: "Go to Associations", run: () => nav("/associations") },
    { label: "Go to World", run: () => nav("/") }, { label: "Go to Data coverage", run: () => nav("/coverage") }, { label: "Go to Worlds & saves", run: () => nav("/setup") },
  ], [advance, prefs, nav]);
  useEffect(() => {
    window.clearTimeout(timer.current);
    if (q.trim().length < 2) { setRes(null); return; }
    timer.current = window.setTimeout(() => api("/api/search", { params: { q } }).then(setRes).catch(() => setRes(null)), 120);
  }, [q]);
  const items: { group: string; label: string; sub?: string; run: () => void }[] = [];
  if (q.trim().length < 2) {
    prefs.recent.forEach((r: Saved) => items.push({ group: "Recent", label: r.title || r.path, run: () => nav(r.path) }));
    commands.forEach((c) => items.push({ group: "Commands", label: c.label, run: c.run }));
  } else {
    (res?.groups ?? []).forEach((g: J) => g.items.forEach((it: J) =>
      items.push({ group: `${g.type}${g.total ? ` (${fmt(g.total)})` : ""}`, label: it.name, sub: it.extra, run: () => nav(`/${ROUTE[g.type]}/${it.id}`) })));
    commands.filter((c) => c.label.toLowerCase().includes(q.toLowerCase())).forEach((c) => items.push({ group: "Commands", label: c.label, run: c.run }));
  }
  useEffect(() => setIdx(0), [q, res]);
  const key = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") onClose();
    else if (e.key === "ArrowDown") { e.preventDefault(); setIdx((i) => Math.min(items.length - 1, i + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setIdx((i) => Math.max(0, i - 1)); }
    else if (e.key === "Enter" && items[idx]) { items[idx].run(); onClose(); }
  };
  let last = "";
  return (
    <div className="overlay" onMouseDown={onClose}>
      <div className="palette" role="dialog" aria-label="Search and commands" onMouseDown={(e) => e.stopPropagation()}>
        <input autoFocus placeholder="Search players, clubs, competitions, countries… or type a command" value={q}
               onChange={(e) => setQ(e.target.value)} onKeyDown={key} aria-label="Search" />
        <div className="list" role="listbox">
          {items.length === 0 && <div className="muted pad">{q.trim().length < 2 ? "Type at least 2 characters." : res ? "No matches" : "Searching…"}</div>}
          {items.map((it, i) => {
            const head = it.group !== last ? <div className="grp">{it.group}</div> : null;
            last = it.group;
            return (
              <div key={i}>
                {head}
                <div className={`row ${i === idx ? "active" : ""}`} role="option" aria-selected={i === idx} onMouseEnter={() => setIdx(i)}
                     onMouseDown={() => { it.run(); onClose(); }}>
                  <span>{it.label}</span>{it.sub && <span className="sub">{it.sub}</span>}<span className="kbd">↵</span>
                </div>
              </div>
            );
          })}
        </div>
        <div className="foot"><span><span className="kbd">↑↓</span> move</span><span><span className="kbd">↵</span> open</span><span><span className="kbd">Esc</span> close</span>
          <span style={{ marginLeft: "auto" }}>{status?.date}</span></div>
      </div>
    </div>
  );
}

function TimeControls({ status, refresh, advance, msg }: { status: J; refresh: () => void; advance: (d: number, mode?: string, date?: string) => void; msg: string }) {
  const job = status?.job;
  const running = job?.state === "running";
  const [saved, setSaved] = useState("");
  const save_ = async (e?: React.MouseEvent) => {
    // one click saves under the current name; Shift-click asks for another name
    let name: string | null = status.name || "save1";
    if (e?.shiftKey) { try { name = window.prompt("Save name (letters, digits, _ and -):", name ?? ""); } catch { name = null; } }
    if (!name) return;
    try { await api("/api/world/save", { body: { name } }); refresh(); setSaved(`Saved as ${name}`); setTimeout(() => setSaved(""), 3500); }
    catch (err: J) { setSaved(`Save failed: ${err.message}`); setTimeout(() => setSaved(""), 6000); }
  };
  const pct = job && job.total ? Math.round((job.done / job.total) * 100) : 0;
  return (
    <div className="timebar">
      <div className="date" title="Current game date">{status.date}</div>
      {[["1d", 1], ["1w", 7], ["1m", 30], ["3m", 91], ["1y", 365]].map(([l, d]) => (
        <button key={l as string} disabled={running} onClick={() => advance(d as number)} aria-label={`Advance ${l}`}>{l}</button>))}
      <ContinueMenu running={running} club={!!status?.career?.club} career={!!status?.career} go={(mode, date) => advance(1, mode, date)}
        cancel={() => { api("/api/time/cancel", { body: {} }).catch(() => {}); }} />
      {job && job.state !== "idle" && (
        <div className="progress" title={job.error || ""} aria-live="polite">
          <div className={`bar ${job.state}`} style={{ width: `${pct}%` }} />
          <span>{job.state === "running" ? `${job.done}/${job.total} d · ${job.date}` : job.state === "done" ? `${job.reason ? job.reason + " · " : ""}${job.total} d, ${fmt(job.matches)} matches, ${job.elapsed}s` : `FAILED: ${job.error}`}</span>
        </div>)}
      <button disabled={running} onClick={save_} title={saved || "Save (Shift-click: save under another name)"}>{saved ? (saved.startsWith("Saved") ? "Saved ✓" : "Save failed") : "Save"}</button>
      <span className="sr-only" role="status">{saved}</span>
      {msg && <span className="muted small">{msg}</span>}
    </div>
  );
}

function Shell() {
  const [status, setStatus] = useState<J>(null);
  const [tick, setTick] = useState(0);
  const [msg, setMsg] = useState("");
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [crumbs, setCrumbs] = useState<Crumb[]>([]);
  const nav = useNavigate();
  const loc = useLocation();

  // preferences (theme, density, bookmarks per world, recent pages) persisted in localStorage
  const [theme, setThemeS] = useState<string>(() => load("fu.theme", "dark"));
  const [density, setDensityS] = useState<string>(() => load("fu.density", "normal"));
  const [collapsed, setCollapsedS] = useState<boolean>(() => load("fu.collapsed", false));
  const wname = status?.loaded ? String(status.name) : "";
  const [bookmarks, setBookmarks] = useState<Saved[]>([]);
  const [recent, setRecent] = useState<Saved[]>([]);
  useEffect(() => { setBookmarks(load(`fu.bm.${wname}`, [])); setRecent(load(`fu.recent.${wname}`, [])); }, [wname]);
  useEffect(() => {
    document.documentElement.dataset.theme = theme; document.documentElement.dataset.density = density;
  }, [theme, density]);
  const setTheme = (t: string) => { setThemeS(t); save("fu.theme", t); };
  const setDensity = (d: string) => { setDensityS(d); save("fu.density", d); };
  const setCollapsed = (c: boolean) => { setCollapsedS(c); save("fu.collapsed", c); };
  const toggleBookmark = (s: Saved) => setBookmarks((b) => {
    const n = b.some((x) => x.path === s.path) ? b.filter((x) => x.path !== s.path) : [...b, s].slice(-30);
    save(`fu.bm.${wname}`, n); return n;
  });
  const setMeta = useCallback((title: string, c: Crumb[], path: string) => {
    setCrumbs(c);
    if (!title || !wname) return;
    setRecent((r) => { const n = [{ path, title }, ...r.filter((x) => x.path !== path)].slice(0, 12); save(`fu.recent.${wname}`, n); return n; });
  }, [wname]);

  const refresh = useCallback(() => { api("/api/status").then(setStatus).catch(() => {}); }, []);
  const advance = useCallback(async (days: number, mode = "days", date = "") => {
    setMsg("");
    try { await api("/api/time/advance", { body: { days, mode, date } }); refresh(); } catch (e: J) { setMsg(e.message); }
  }, [refresh]);

  const jobKey = status?.job ? `${status.job.state}:${status.job.started}` : "none";
  const worldKey = status?.loaded ? `${status.name}:${status.seed}` : "";
  const prevKey = useRef("");
  useEffect(() => {
    const k = `${jobKey}|${worldKey}`;
    if (prevKey.current && prevKey.current !== k && status?.job?.state !== "running") setTick((t) => t + 1);
    prevKey.current = k;
  }, [jobKey, worldKey]);
  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    if (status?.job?.state !== "running") return;
    const h = window.setInterval(refresh, 350);
    return () => window.clearInterval(h);
  }, [status?.job?.state, refresh]);

  // global shortcuts: Ctrl/Cmd+K palette, [ and ] history, \ compact, g+key navigation
  useEffect(() => {
    let g = false;
    const on = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      const typing = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT");
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPaletteOpen((o) => !o); return; }
      if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
      if (g) { g = false; const m: J = { p: "/players", a: "/associations", s: "/staff", h: "/" }; if (m[e.key]) nav(m[e.key]); return; }
      if (e.key === "g") { g = true; window.setTimeout(() => { g = false; }, 800); }
      else if (e.key === "[") nav(-1); else if (e.key === "]") nav(1);
      else if (e.key === "\\") setDensity(density === "compact" ? "normal" : "compact");
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  });

  const loaded = !!status?.loaded;
  const prefs = { theme, density, bookmarks, recent, collapsed, setTheme, setDensity, toggleBookmark, setCollapsed };
  return (
    <World.Provider value={{ status, tick, refresh }}>
      <PrefsCtx.Provider value={prefs}>
        <MetaCtx.Provider value={{ crumbs, set: setMeta }}>
          <div className={`app ${collapsed ? "collapsed" : ""}`}>
            <aside aria-label="Primary">
              <Link to="/" className="brand"><span className="mark">FU</span><span>Football Universe</span></Link>
              <nav>
                {status?.career?.active && <>
                  <NavLink to="/director"><span className="t">{status.career.club ? "Director" : "My career"}</span></NavLink>
                  <NavLink to="/inbox"><span className="t">Inbox{status.career.todo ? ` · ${status.career.todo}` : status.career.unread ? ` (${status.career.unread})` : ""}</span></NavLink>
                </>}
                <NavLink to="/" end><span className="t">World</span></NavLink>
                <NavLink to="/associations"><span className="t">Associations</span></NavLink>
                <NavLink to="/international"><span className="t">International</span></NavLink>
                <NavLink to="/national-teams"><span className="t">National teams</span></NavLink>
                <NavLink to="/history"><span className="t">History</span></NavLink>
                <NavLink to="/coverage"><span className="t">Data coverage</span></NavLink>
                <NavLink to="/transfers"><span className="t">Transfer centre</span></NavLink>
                <NavLink to="/economy"><span className="t">Economy</span></NavLink>
                <NavLink to="/youth"><span className="t">Youth football</span></NavLink>
                <NavLink to="/news"><span className="t">News</span></NavLink>
                <NavLink to="/players"><span className="t">Players</span></NavLink>
                <NavLink to="/compare"><span className="t">Compare</span></NavLink>
                <NavLink to="/staff"><span className="t">Staff</span></NavLink>
                <NavLink to="/setup"><span className="t">Worlds &amp; saves</span></NavLink>
              </nav>
              {bookmarks.length > 0 && <><div className="side-h">Bookmarks</div>
                <div className="side-list">{bookmarks.map((b) => <NavLink key={b.path} to={b.path} className="side-link" title={b.title}>★ {b.title}</NavLink>)}</div></>}
              {recent.length > 0 && <><div className="side-h">Recent</div>
                <div className="side-list">{recent.slice(0, 8).map((b) => <Link key={b.path} to={b.path} className="side-link" title={b.title}>{b.title}</Link>)}</div></>}
              <div className="aside-foot">
                <div style={{ display: "flex", gap: 4, marginBottom: 6 }}>
                  <button onClick={() => setTheme(theme === "light" ? "dark" : "light")} aria-label="Toggle theme" title="Toggle theme">{theme === "light" ? "☾" : "☀"}</button>
                  <button className={density === "compact" ? "on" : ""} onClick={() => setDensity(density === "compact" ? "normal" : "compact")} title="Compact tables (\)">Compact</button>
                </div>
                Browser v0.3 · all data from the live simulation
              </div>
            </aside>
            <div className="main">
              <header className="topbar">
                <div className="nav-btns">
                  <button onClick={() => nav(-1)} aria-label="Back" title="Back ([)">‹</button>
                  <button onClick={() => nav(1)} aria-label="Forward" title="Forward (])">›</button>
                </div>
                {loaded ? <>
                  <div className="crumbs" aria-label="Breadcrumb">
                    {crumbs.map((c, i) => <span key={i} style={{ display: "contents" }}>{i > 0 && <span className="sep">›</span>}{c.to ? <Link to={c.to}>{c.label}</Link> : <span>{c.label}</span>}</span>)}
                  </div>
                  <button className="trigger" onClick={() => setPaletteOpen(true)} aria-label="Open search"><span>Search or run a command…</span><span className="kbd">Ctrl K</span></button>
                  <TimeControls status={status} refresh={refresh} advance={advance} msg={msg} />
                </> : <div className="muted">No world loaded</div>}
              </header>
              <main className="content">
                {!status ? <div className="muted pad">Connecting to the server…</div> : !loaded ? <Setup /> : (
                  <Routes>
                    <Route path="/" element={<Home />} />
                    <Route path="/setup" element={<Setup />} />
                    <Route path="/career/new" element={<CareerStart />} />
                    <Route path="/inbox" element={<Inbox />} />
                    <Route path="/director" element={<DirectorHome />} />
                    <Route path="/director/squad" element={<SquadPlanner />} />
                    <Route path="/director/scouting" element={<ScoutingPage />} />
                    <Route path="/director/people" element={<PeoplePage />} />
                    <Route path="/director/jobs" element={<JobsRoute />} />
                    <Route path="/director/transfers" element={<TransferHub />} />
                    <Route path="/director/negotiation/:id" element={<NegotiationPage />} />
                    <Route path="/director/sell/:pid" element={<SellPage />} />
                    <Route path="/associations" element={<Associations />} />
                    <Route path="/confederation/:id" element={<Associations />} />
                    <Route path="/association/:id" element={<AssociationPage />} />
                    <Route path="/competition/:id" element={<CompetitionPage />} />
                    <Route path="/club/:id" element={<ClubPage />} />
                    <Route path="/match/:id" element={<MatchPage />} />
                    <Route path="/national-teams" element={<NationalTeamsPage />} />
                    <Route path="/international" element={<InternationalHub />} />
                    <Route path="/international/club/:confed/:code" element={<IntlClubCompPage />} />
                    <Route path="/international/coefficients/:confed" element={<CoefficientsPage />} />
                    <Route path="/international/nt/:comp" element={<NtCompPage />} />
                    <Route path="/international/nations-league/:key" element={<NationsLeaguePage />} />
                    <Route path="/international/rankings" element={<RankingsPage />} />
                    <Route path="/history" element={<HistoryPage />} />
                    <Route path="/coverage" element={<CoveragePage />} />
                    <Route path="/national-team/:id" element={<NationalTeamPage />} />
                    <Route path="/players" element={<PlayersPage />} />
                    <Route path="/staff" element={<StaffPage />} />
                    <Route path="/compare" element={<ComparePage />} />
                    <Route path="/person/:id" element={<PersonPage />} />
                    <Route path="/transfers" element={<TransferCentre />} />
                    <Route path="/economy" element={<EconomyPage />} />
                    <Route path="/economy/:id" element={<CountryEconomyPage />} />
                    <Route path="/youth" element={<YouthPage />} />
                    <Route path="/news" element={<NewsPage />} />
                    <Route path="*" element={<div className="notice error">Page not found.</div>} />
                  </Routes>
                )}
                <footer className="data-credit">
                  Data: <a href="https://www.transfermarkt.com" target="_blank" rel="noreferrer">Transfermarkt</a> (club, squad and player data, non-commercial use with permission),
                  Wikidata (CC0), Wikipedia (CC BY-SA), OpenFootball (CC0), Wyscout open event data by Pappalardo et al. (CC BY 4.0, season 2017/18, modified: aggregated per player), StatsBomb Open Data (local research use). Ratings are estimates; synthetic data is labelled.
                </footer>
              </main>
            </div>
          </div>
          {paletteOpen && <Palette onClose={() => setPaletteOpen(false)} status={status} advance={advance} prefs={prefs} />}
        </MetaCtx.Provider>
      </PrefsCtx.Provider>
    </World.Provider>
  );
}

export default function App() {
  return <BrowserRouter><Shell /></BrowserRouter>;
}
