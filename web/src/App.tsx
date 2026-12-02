import { useCallback, useEffect, useRef, useState } from "react";
import { BrowserRouter, Link, NavLink, Route, Routes, useNavigate } from "react-router-dom";
import { api, J } from "./api";
import {
  AssociationPage, Associations, ClubPage, CompetitionPage, Home, PersonPage, PlayersPage, Setup, StaffPage,
} from "./pages";
import { fmt, World } from "./ui";

function SearchBox() {
  const [q, setQ] = useState("");
  const [res, setRes] = useState<J>(null);
  const [open, setOpen] = useState(false);
  const nav = useNavigate();
  const timer = useRef<number>();
  useEffect(() => {
    window.clearTimeout(timer.current);
    if (q.trim().length < 2) { setRes(null); return; }
    timer.current = window.setTimeout(() => api("/api/search", { params: { q } }).then(setRes).catch(() => setRes(null)), 200);
  }, [q]);
  const route: J = { association: "association", competition: "competition", club: "club", player: "person", staff: "person" };
  return (
    <div className="search">
      <input placeholder="Search players, clubs, competitions, countries…" value={q} onFocus={() => setOpen(true)}
             onChange={(e) => { setQ(e.target.value); setOpen(true); }} onBlur={() => setTimeout(() => setOpen(false), 150)} />
      {open && res && (
        <div className="dropdown">
          {res.groups.length === 0 && <div className="muted pad">No matches</div>}
          {res.groups.map((g: J) => (
            <div key={g.type}>
              <div className="grp">{g.type}{g.total ? ` (${fmt(g.total)})` : ""}</div>
              {g.items.map((it: J) => (
                <div key={it.id} className="item" onMouseDown={() => { nav(`/${route[g.type]}/${it.id}`); setQ(""); setOpen(false); }}>
                  {it.name} {it.extra && <span className="muted">{it.extra}</span>}
                </div>
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function TimeControls({ status, refresh }: { status: J; refresh: () => void }) {
  const [msg, setMsg] = useState("");
  const job = status?.job;
  const running = job?.state === "running";
  const go = async (days: number) => {
    setMsg("");
    try { await api("/api/time/advance", { body: { days } }); refresh(); } catch (e: J) { setMsg(e.message); }
  };
  const save = async () => {
    const name = window.prompt("Save name (letters, digits, _ and -):", status.name || "save1");
    if (!name) return;
    try { const r = await api("/api/world/save", { body: { name } }); setMsg(`Saved (${r.seconds}s)`); refresh(); } catch (e: J) { setMsg(e.message); }
  };
  const pct = job && job.total ? Math.round((job.done / job.total) * 100) : 0;
  return (
    <div className="timebar">
      <div className="date">{status.date}</div>
      {[["1 day", 1], ["1 week", 7], ["1 month", 30], ["3 months", 91], ["1 year", 365]].map(([l, d]) => (
        <button key={l as string} disabled={running} onClick={() => go(d as number)}>{l}</button>))}
      {job && job.state !== "idle" && (
        <div className="progress" title={job.error || ""}>
          <div className={`bar ${job.state}`} style={{ width: `${pct}%` }} />
          <span>{job.state === "running" ? `${job.done}/${job.total} days · ${job.date}` : job.state === "done" ? `Done: ${job.total} days, ${fmt(job.matches)} matches, ${job.elapsed}s` : `FAILED: ${job.error}`}</span>
        </div>)}
      <button disabled={running} onClick={save}>Save</button>
      <Link to="/setup"><button disabled={running}>Worlds</button></Link>
      {msg && <span className="muted small">{msg}</span>}
    </div>
  );
}

function Shell() {
  const [status, setStatus] = useState<J>(null);
  const [tick, setTick] = useState(0);
  const refresh = useCallback(() => {
    api("/api/status").then(setStatus).catch(() => {});
  }, []);
  // reload every data view whenever a time-advance job finishes (or the loaded world changes)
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
  const loaded = !!status?.loaded;
  return (
    <World.Provider value={{ status, tick, refresh }}>
      <div className="app">
        <aside>
          <Link to="/" className="brand">Football<br />Universe</Link>
          <nav>
            <NavLink to="/" end>World</NavLink>
            <NavLink to="/associations">Associations</NavLink>
            <NavLink to="/players">Players</NavLink>
            <NavLink to="/staff">Staff</NavLink>
            <NavLink to="/setup">Worlds &amp; saves</NavLink>
          </nav>
          <div className="aside-foot muted small">Browser v0 · Phase 1C/1D<br />All data from the live simulation</div>
        </aside>
        <div className="main">
          <header className="topbar">{loaded ? <><SearchBox /><TimeControls status={status} refresh={refresh} /></> : <div className="muted">No world loaded</div>}</header>
          <main className="content">
            {!status ? <div className="muted pad">Connecting to the server…</div> : !loaded ? <Setup /> : (
              <Routes>
                <Route path="/" element={<Home />} />
                <Route path="/setup" element={<Setup />} />
                <Route path="/associations" element={<Associations />} />
                <Route path="/confederation/:id" element={<Associations />} />
                <Route path="/association/:id" element={<AssociationPage />} />
                <Route path="/competition/:id" element={<CompetitionPage />} />
                <Route path="/club/:id" element={<ClubPage />} />
                <Route path="/players" element={<PlayersPage />} />
                <Route path="/staff" element={<StaffPage />} />
                <Route path="/person/:id" element={<PersonPage />} />
                <Route path="*" element={<div className="notice error">Page not found.</div>} />
              </Routes>
            )}
          </main>
        </div>
      </div>
    </World.Provider>
  );
}

export default function App() {
  return <BrowserRouter><Shell /></BrowserRouter>;
}
