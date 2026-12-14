import { WorldTrendsPage } from "./world";
import { PersonPage } from "./player";
import { JobsPage as JobsRoute, PeoplePage } from "./relations";
import { NegotiationPage, SellPage, TransferHub } from "./transfers";
import { AcademyPage, LifePage, OutlookPage, OwnerPage, ScoutingCentre } from "./career";
import { CareerStart, ContinueButton, Inbox } from "./director";
import { DirectorHome } from "./office";
import { SquadPlanner } from "./squad";
import { CSSProperties, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BrowserRouter, Link, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { CountryEconomyPage, EconomyPage, NewsPage, TransferCentre, YouthPage } from "./business";
import { api, J } from "./api";
import { ComparePage } from "./compare";
import {
  AssociationPage, Associations, ClubPage, CompetitionPage, Home, NationalTeamPage, NationalTeamsPage, HistoryPage, PlayersPage, StaffPage,
} from "./pages";
import { Crumb, MetaCtx, PrefsCtx, Saved, World } from "./ui";
import { CoveragePage } from "./coverage";
import { MatchPage } from "./match";
import { CoefficientsPage, InternationalHub, IntlClubCompPage, NationsLeaguePage, NtCompPage, RankingsPage } from "./international";
import { clubStyle, Crest, Icon, Logo } from "./gfx";
import { date, fmt, N_, onLang, getLang, storedLang, t } from "./i18n";
import { LanguageChooser, MainMenu, OperationScreen, SettingsPage, SimPanel } from "./screens";

const ROUTE: J = { association: "association", competition: "competition", club: "club", player: "person", staff: "person" };
const GROUPS: Record<string, string> = {
  association: N_("Countries"), competition: N_("Competitions"), club: N_("Clubs"), player: N_("Players"), staff: N_("Staff"),
};

// ------------------------------------------------------------------------------------------------ sections of the game
type Section = { key: string; label: string; icon: string; group: "club" | "world" | ""; pages: [string, string][]; match: RegExp; career?: boolean };
const SECTIONS: Section[] = [
  { key: "office", label: N_("Office"), icon: "office", group: "club", career: true, match: /^\/(director(\/(people|jobs|owner|life))?$|career)/,
    pages: [["/director", N_("Overview")], ["/director/life", N_("Your career")], ["/director/owner", N_("Objectives")], ["/director/people", N_("Coach, staff, owner")], ["/director/jobs", N_("Job market")]] },
  { key: "inbox", label: N_("Inbox"), icon: "inbox", group: "club", career: true, match: /^\/inbox/, pages: [["/inbox", N_("Inbox")]] },
  { key: "squad", label: N_("Squad"), icon: "squad", group: "club", career: true, match: /^\/director\/(squad|outlook|academy)/,
    pages: [["/director/squad", N_("Squad planner")], ["/director/outlook", N_("Squad outlook")], ["/director/academy", N_("Academy")]] },
  { key: "market", label: N_("Transfers"), icon: "market", group: "club", match: /^\/(director\/(transfers|scouting|negotiation|sell)|transfers)/,
    pages: [["/director/transfers", N_("Transfer desk")], ["/director/scouting", N_("Scouting")], ["/transfers", N_("World market")]] },
  { key: "world", label: N_("World"), icon: "world", group: "world", match: /^\/($|world|associations|association|confederation|national|history|coverage)/,
    pages: [["/", N_("Overview")], ["/world", N_("World trends")], ["/associations", N_("Countries")], ["/national-teams", N_("National teams")], ["/history", N_("History")], ["/coverage", N_("About the data")]] },
  { key: "comps", label: N_("Cups"), icon: "trophy", group: "world", match: /^\/(international|competition|match)/,
    pages: [["/international", N_("International")], ["/international/rankings", N_("Rankings")]] },
  { key: "players", label: N_("Players"), icon: "squad", group: "world", match: /^\/(players|person|staff|compare|club)/,
    pages: [["/players", N_("Player search")], ["/compare", N_("Compare")], ["/staff", N_("Staff")]] },
  { key: "news", label: N_("News"), icon: "news", group: "world", match: /^\/(news|economy|youth)/,
    pages: [["/news", N_("News")], ["/economy", N_("Economy")], ["/youth", N_("Youth football")]] },
];

function load<T>(key: string, dflt: T): T {
  try { const v = localStorage.getItem(key); return v ? (JSON.parse(v) as T) : dflt; } catch { return dflt; }
}
function save(key: string, v: unknown) { try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* private mode */ } }

/** Ctrl+K command palette: server-side search + commands. */
function Palette({ onClose, status, advance, prefs }: { onClose: () => void; status: J; advance: (d: number) => void; prefs: J }) {
  const [q, setQ] = useState("");
  const [res, setRes] = useState<J>(null);
  const [failed, setFailed] = useState(false);
  const [idx, setIdx] = useState(0);
  const nav = useNavigate();
  const timer = useRef<number>();
  const commands = useMemo(() => [
    { label: t("Advance 1 day"), run: () => advance(1) }, { label: t("Advance 1 week"), run: () => advance(7) },
    { label: t("Advance 1 month"), run: () => advance(30) },
    { label: t("Compact tables on / off"), run: () => prefs.setDensity(prefs.density === "compact" ? "normal" : "compact") },
    { label: t("Light / dark theme"), run: () => prefs.setTheme(prefs.theme === "light" ? "dark" : "light") },
    ...SECTIONS.flatMap((s) => s.pages).map(([path, label]) => ({ label: `${t("Open")}: ${t(label)}`, run: () => nav(path) })),
    { label: `${t("Open")}: ${t("Settings")}`, run: () => nav("/settings") }, { label: `${t("Open")}: ${t("Main menu")}`, run: () => nav("/setup") },
  ], [advance, prefs, nav]);
  useEffect(() => {
    window.clearTimeout(timer.current);
    setFailed(false); setRes(null);
    if (q.trim().length < 2) return;
    let alive = true;
    timer.current = window.setTimeout(() => api("/api/search", { params: { q } }).then((r) => alive && setRes(r)).catch(() => alive && setFailed(true)), 160);
    return () => { alive = false; };
  }, [q]);
  const items: { group: string; label: string; sub?: string; crest?: string; run: () => void }[] = [];
  if (q.trim().length < 2) {
    prefs.recent.slice(0, 6).forEach((r: Saved) => items.push({ group: t("Recent"), label: r.title || r.path, run: () => nav(r.path) }));
    commands.forEach((c) => items.push({ group: t("Commands"), label: c.label, run: c.run }));
  } else {
    (res?.groups ?? []).forEach((g: J) => g.items.forEach((it: J) =>
      items.push({ group: `${t(GROUPS[g.type] ?? g.type)}${g.total ? ` · ${fmt(g.total)}` : ""}`, label: it.name, sub: it.extra, crest: g.type === "club" ? it.name : undefined,
        run: () => nav(`/${ROUTE[g.type]}/${it.id}`) })));
    commands.filter((c) => c.label.toLowerCase().includes(q.toLowerCase())).forEach((c) => items.push({ group: t("Commands"), label: c.label, run: c.run }));
  }
  useEffect(() => setIdx(0), [q, res]);
  const key = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") onClose();
    else if (e.key === "ArrowDown") { e.preventDefault(); setIdx((i) => Math.min(items.length - 1, i + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setIdx((i) => Math.max(0, i - 1)); }
    else if (e.key === "Enter" && items[idx]) { items[idx].run(); onClose(); }
  };
  const searching = q.trim().length >= 2 && !res && !failed;
  let last = "";
  return (
    <div className="overlay" onMouseDown={onClose}>
      <div className="palette" role="dialog" aria-label={t("Search")} onMouseDown={(e) => e.stopPropagation()}>
        <input autoFocus placeholder={t("Find a player, club, competition or country…")} value={q}
               onChange={(e) => setQ(e.target.value)} onKeyDown={key} aria-label={t("Search")} />
        <div className="list" role="listbox">
          {searching && <div className="pad muted"><span className="spinner" /> {t("Searching…")}</div>}
          {failed && <div className="pad muted">{t("The search failed. Type again to retry.")}</div>}
          {items.length === 0 && !searching && !failed && <div className="muted pad">{t("Nothing found.")}</div>}
          {items.map((it, i) => {
            const head = it.group !== last ? <div className="grp">{it.group}</div> : null;
            last = it.group;
            return (
              <div key={i}>
                {head}
                <div className={`row ${i === idx ? "active" : ""}`} role="option" aria-selected={i === idx} onMouseEnter={() => setIdx(i)}
                     onMouseDown={() => { it.run(); onClose(); }}>
                  {it.crest && <Crest name={it.crest} size={16} />}<span>{it.label}</span>{it.sub && <span className="sub">{it.sub}</span>}<span className="kbd">↵</span>
                </div>
              </div>
            );
          })}
        </div>
        <div className="foot"><span><span className="kbd">↑↓</span> {t("move")}</span><span><span className="kbd">↵</span> {t("open")}</span><span><span className="kbd">Esc</span> {t("close")}</span>
          <span style={{ marginLeft: "auto" }}>{date(status?.date)}</span></div>
      </div>
    </div>
  );
}

function SaveButton({ status, refresh, running }: { status: J; refresh: () => void; running: boolean }) {
  const [state, setState] = useState<"" | "saving" | "saved" | "failed">("");
  const [error, setError] = useState("");
  const save_ = async (e: React.MouseEvent) => {
    // one click saves under the current name; Shift-click asks for another name
    let name: string | null = status.name || "save1";
    if (e.shiftKey) { try { name = window.prompt(t("Save name (letters, digits, _ and -):"), name ?? ""); } catch { name = null; } }
    if (!name) return;
    setState("saving"); setError("");
    try { await api("/api/world/save", { body: { name } }); refresh(); setState("saved"); window.setTimeout(() => setState(""), 3000); }
    catch (err: J) { setState("failed"); setError(err.message); window.setTimeout(() => setState(""), 8000); }
  };
  const label = state === "saving" ? t("Saving…") : state === "saved" ? t("Saved") : state === "failed" ? t("Not saved") : t("Save");
  return (
    <button disabled={running || state === "saving"} onClick={save_} className={state === "failed" ? "danger" : ""}
            title={error || t("Save the game (Shift-click: under another name)")}>
      {state === "saving" ? <span className="spinner" /> : <Icon name={state === "saved" ? "check" : state === "failed" ? "alert" : "save"} />}
      <span className="btn-label">{label}</span>
    </button>
  );
}

function PlacesMenu({ bookmarks, recent }: { bookmarks: Saved[]; recent: Saved[] }) {
  const [open, setOpen] = useState(false);
  const loc = useLocation();
  useEffect(() => setOpen(false), [loc.pathname]);
  return (
    <div className="menu-wrap">
      <button className="ghost iconbtn" onClick={() => setOpen(!open)} aria-expanded={open} aria-label={t("Bookmarks and recent pages")} title={t("Bookmarks and recent pages")}><Icon name="star" /></button>
      {open && <div className="menu scroll" role="menu" onMouseLeave={() => setOpen(false)}>
        <div className="menu-h">{t("Bookmarks")}</div>
        {bookmarks.length === 0 && <div className="pad small faint">{t("Press ☆ on a page to keep it here.")}</div>}
        {bookmarks.map((b) => <Link key={b.path} to={b.path} className="entry"><span>★ {b.title}</span></Link>)}
        {recent.length > 0 && <div className="menu-h">{t("Recent")}</div>}
        {recent.slice(0, 8).map((b) => <Link key={b.path} to={b.path} className="entry"><span>{b.title}</span></Link>)}
      </div>}
    </div>
  );
}

function Shell() {
  const [status, setStatus] = useState<J>(null);
  const [offline, setOffline] = useState(false);
  const [tick, setTick] = useState(0);
  const [msg, setMsg] = useState("");
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [crumbs, setCrumbs] = useState<Crumb[]>([]);
  const [closedJob, setClosedJob] = useState(0);
  const nav = useNavigate();
  const loc = useLocation();

  // preferences (theme, density, bookmarks per world, recent pages) persisted in localStorage
  const [theme, setThemeS] = useState<string>(() => load("fu.theme", "dark"));
  const [density, setDensityS] = useState<string>(() => load("fu.density", "normal"));
  const wname = status?.loaded ? String(status.name) : "";
  const [bookmarks, setBookmarks] = useState<Saved[]>([]);
  const [recent, setRecent] = useState<Saved[]>([]);
  useEffect(() => { setBookmarks(load(`fu.bm.${wname}`, [])); setRecent(load(`fu.recent.${wname}`, [])); }, [wname]);
  useEffect(() => {
    document.documentElement.dataset.theme = theme; document.documentElement.dataset.density = density;
  }, [theme, density]);
  const setTheme = (v: string) => { setThemeS(v); save("fu.theme", v); };
  const setDensity = (d: string) => { setDensityS(d); save("fu.density", d); };
  const toggleBookmark = (s: Saved) => setBookmarks((b) => {
    const n = b.some((x) => x.path === s.path) ? b.filter((x) => x.path !== s.path) : [...b, s].slice(-30);
    save(`fu.bm.${wname}`, n); return n;
  });
  const setMeta = useCallback((title: string, c: Crumb[], path: string) => {
    setCrumbs(c);
    if (!title || !wname) return;
    setRecent((r) => { const n = [{ path, title }, ...r.filter((x) => x.path !== path)].slice(0, 12); save(`fu.recent.${wname}`, n); return n; });
  }, [wname]);

  const refresh = useCallback(() => { api("/api/status").then((s) => { setStatus(s); setOffline(false); }).catch(() => setOffline(true)); }, []);
  const advance = useCallback(async (days: number, mode = "days", to = "") => {
    setMsg(""); setClosedJob(0);
    try { await api("/api/time/advance", { body: { days, mode, date: to } }); refresh(); } catch (e: J) { setMsg(e.message); }
  }, [refresh]);

  const jobKey = status?.job ? `${status.job.state}:${status.job.started}` : "none";
  const opRunning = status?.op?.state === "running";
  const worldKey = status?.loaded ? `${status.name}:${status.seed}` : "";
  const prevKey = useRef("");
  useEffect(() => {
    const k = `${jobKey}|${worldKey}`;
    if (prevKey.current && prevKey.current !== k && status?.job?.state !== "running") setTick((x) => x + 1);
    prevKey.current = k;
  }, [jobKey, worldKey]);
  useEffect(() => { refresh(); }, [refresh]);
  const poll = status?.job?.state === "running" ? 400 : opRunning ? 700 : offline || !status ? 3000 : 0;
  useEffect(() => {
    if (!poll) return;
    const h = window.setInterval(refresh, poll);
    return () => window.clearInterval(h);
  }, [poll, refresh]);

  // global shortcuts: Ctrl/Cmd+K palette, [ and ] history, \ compact, g+key navigation
  useEffect(() => {
    let g = false;
    const on = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      const typing = el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT");
      if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === "k" || e.code === "KeyK")) { e.preventDefault(); setPaletteOpen((o) => !o); return; }
      if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
      if (g) { g = false; const m: J = { p: "/players", a: "/associations", s: "/staff", h: "/", o: "/director", i: "/inbox" }; if (m[e.key]) nav(m[e.key]); return; }
      if (e.key === "g") { g = true; window.setTimeout(() => { g = false; }, 800); }
      else if (e.key === "[") nav(-1); else if (e.key === "]") nav(1);
      else if (e.key === "\\") setDensity(density === "compact" ? "normal" : "compact");
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  });

  const loaded = !!status?.loaded;
  const career = status?.career;
  const club = career?.club;
  const job = status?.job;
  const running = job?.state === "running";
  const prefs = { theme, density, bookmarks, recent, setTheme, setDensity, toggleBookmark };
  const closeSim = useCallback(() => setClosedJob(job?.started ?? 0), [job?.started]);
  const section = SECTIONS.find((s) => s.match.test(loc.pathname));
  const menuScreen = !!status && (!loaded || loc.pathname === "/setup");

  const routes = (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/settings" element={<SettingsPage />} />
      <Route path="/career/new" element={<CareerStart />} />
      <Route path="/inbox" element={<Inbox />} />
      <Route path="/director" element={<DirectorHome />} />
      <Route path="/director/squad" element={<SquadPlanner />} />
      <Route path="/director/scouting" element={<ScoutingCentre />} />
      <Route path="/director/outlook" element={<OutlookPage />} />
      <Route path="/director/academy" element={<AcademyPage />} />
      <Route path="/director/owner" element={<OwnerPage />} />
      <Route path="/director/life" element={<LifePage />} />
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
      <Route path="/world" element={<WorldTrendsPage />} />
      <Route path="/news" element={<NewsPage />} />
      <Route path="*" element={<div className="notice error">{t("This page does not exist.")}</div>} />
    </Routes>
  );

  let group = "";
  return (
    <World.Provider value={{ status, tick, refresh }}>
      <PrefsCtx.Provider value={prefs}>
        <MetaCtx.Provider value={{ crumbs, set: setMeta }}>
          {!status ? (
            <div className="start lang-screen"><div><Logo size={72} /><h1>Football Universe</h1>
              <p className="muted"><span className="spinner" /> {offline ? t("The game server does not answer. Trying again…") : t("Connecting to the game…")}</p></div></div>
          ) : menuScreen ? <MainMenu /> : (
            <div className="app" style={(club ? clubStyle(club.name) : undefined) as CSSProperties}>
              <aside className="rail" aria-label={t("Sections")}>
                <Link to="/setup" className="home" title={t("Main menu")} aria-label={t("Main menu")}><Logo size={30} /></Link>
                {SECTIONS.filter((s) => !s.career || career?.active).filter((s) => s.key !== "market" || career?.active).map((s) => {
                  const head = s.group && s.group !== group ? <div className="rail-h">{s.group === "club" ? t("Club|section") : t("Football|section")}</div> : null;
                  group = s.group;
                  const count = s.key === "inbox" ? career?.todo || career?.unread : 0;
                  return <div key={s.key} style={{ display: "contents" }}>{head}
                    <Link to={s.pages[0][0]} className={`item ${section?.key === s.key ? "active" : ""}`} aria-current={section?.key === s.key ? "page" : undefined}>
                      <Icon name={s.icon} /><span>{t(s.label)}</span>{!!count && <span className={`badge ${career?.todo ? "hot" : ""}`}>{count}</span>}
                    </Link></div>;
                })}
                <Link to="/settings" className={`item bottom ${loc.pathname === "/settings" ? "active" : ""}`}><Icon name="menu" /><span>{t("Settings")}</span></Link>
              </aside>
              <div className="main">
                <header className="topbar">
                  <button className="ghost iconbtn" onClick={() => nav(-1)} aria-label={t("Back")} title={`${t("Back")} ([)`}><Icon name="back" /></button>
                  <button className="ghost iconbtn" onClick={() => nav(1)} aria-label={t("Forward")} title={`${t("Forward")} (])`}><Icon name="forward" /></button>
                  <div className="section-title">{section ? t(section.label) : t("Settings")}</div>
                  <div className="spacer" />
                  <button className="trigger" onClick={() => setPaletteOpen(true)} aria-label={t("Search")}><Icon name="search" /><span className="t">{t("Search…")}</span><span className="kbd">Ctrl K</span></button>
                  <PlacesMenu bookmarks={bookmarks} recent={recent} />
                  {club && <Link to={`/club/${club.id}`} className="btn ghost iconbtn" title={t("My club: {club}", { club: club.name })} aria-label={t("My club: {club}", { club: club.name })}><Crest name={club.name} size={22} /></Link>}
                  {career?.active && <Link to="/inbox" className="btn ghost iconbtn inbox-btn" aria-label={t("Inbox")} title={t("Inbox")}><Icon name="inbox" />
                    {!!(career.unread || career.todo) && <span className="badge hot">{career.todo || career.unread}</span>}</Link>}
                  <div className="datebox"><b>{date(status.date)}</b><small>{t("Game date")}</small></div>
                  <SaveButton status={status} refresh={refresh} running={running} />
                  <ContinueButton running={running} club={!!club} career={!!career?.active} advance={advance} />
                </header>
                <div className="subnav">
                  <nav aria-label={t("Pages of this section")}>
                    {(section?.pages.length ?? 0) > 1 && section!.pages.map(([path, label]) =>
                      <Link key={path} to={path} className={loc.pathname === path ? "active" : ""}>{t(label)}</Link>)}
                  </nav>
                  <div className="crumbs" aria-label={t("Breadcrumbs")}>
                    {crumbs.map((c, i) => <span key={i} style={{ display: "contents" }}>{i > 0 && <span className="sep">›</span>}{c.to ? <Link to={c.to}>{c.label}</Link> : <span>{c.label}</span>}</span>)}
                  </div>
                </div>
                <main className="content">
                  {offline && <div className="notice error">{t("The game server does not answer. Trying again…")}</div>}
                  {msg && <div className="notice warn" role="alert">{msg}</div>}
                  <div className="page" key={loc.pathname}>{routes}</div>
                  {["/coverage", "/"].includes(loc.pathname) && <footer className="data-credit">
                    {t("Data sources")}: <a href="https://www.transfermarkt.com" target="_blank" rel="noreferrer">Transfermarkt</a> (club, squad and player data, non-commercial use with permission),
                    Wikidata (CC0), Wikipedia (CC BY-SA), OpenFootball (CC0), Wyscout open event data by Pappalardo et al. (CC BY 4.0, season 2017/18, modified: aggregated per player), StatsBomb Open Data (local research use). {t("Ratings are estimates; invented data is labelled.")}
                  </footer>}
                </main>
              </div>
            </div>
          )}
          {status?.op && <OperationScreen op={status.op} />}
          {job && job.state !== "idle" && job.started !== closedJob && !menuScreen && <SimPanel job={job} onClose={closeSim} />}
          {paletteOpen && loaded && <Palette onClose={() => setPaletteOpen(false)} status={status} advance={advance} prefs={prefs} />}
        </MetaCtx.Provider>
      </PrefsCtx.Provider>
    </World.Provider>
  );
}

export default function App() {
  const [lang, setLangState] = useState(getLang());
  const [chosen, setChosen] = useState(() => storedLang() !== null);
  useEffect(() => { document.documentElement.lang = getLang(); return onLang(setLangState); }, []);
  if (!chosen) return <LanguageChooser onDone={() => setChosen(true)} />;
  // the key re-renders every screen in the new language; the game on the server is not touched
  return <BrowserRouter><Shell key={lang} /></BrowserRouter>;
}
