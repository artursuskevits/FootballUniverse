import { useEffect, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { api, J, useApi } from "./api";
import { Card, ClubLink, Loading, fmt, useWorld } from "./ui";

const STOP_LABELS: Record<string, string> = {
  offer: "Transfer offer for my player", negotiation: "Reply in a negotiation", offer_expiry: "Offer about to expire", coach: "Head coach request",
  owner: "Owner decision", injury: "Important injury", contract: "Contract expiring", job: "Job offer / dismissal", sack_threat: "Threat of dismissal",
  finance: "Financial problem", youth: "Youth intake", window: "Transfer window opens / closes", scouting: "Scouting report",
};

/** Start a career in the loaded world: character, experience, club (any club, or none), what stops time. */
export function CareerStart() {
  const { refresh } = useWorld();
  const nav = useNavigate();
  const opts = useApi<J>("/api/career/options", undefined, []);
  const [name, setName] = useState("");
  const [age, setAge] = useState(42);
  const [nation, setNation] = useState("ENG");
  const [exp, setExp] = useState("scout");
  const [club, setClub] = useState<J>(null);
  const [jobless, setJobless] = useState(false);
  const [q, setQ] = useState("");
  const [assoc, setAssoc] = useState(0);
  const [stops, setStops] = useState<Record<string, boolean>>({});
  const [autosave, setAutosave] = useState(true);
  const [err, setErr] = useState("");
  const assocs = useApi<J>("/api/associations", { size: 300 }, []);
  const clubs = useApi<J>("/api/clubs", { q, assoc, sort: "reputation", order: "desc", size: 12 }, [q, assoc]);
  useEffect(() => { if (opts.data) setStops(Object.fromEntries(opts.data.stops.map((s: string) => [s, true]))); }, [opts.data]);
  if (!opts.data) return <Loading error={opts.error} loading />;
  const start = async () => {
    setErr("");
    try {
      await api("/api/career/new", { body: { name, age, nation, experience: exp, club_id: jobless ? null : club?.id ?? null, settings: { stops, autosave } } });
      refresh(); nav(jobless ? "/inbox" : "/director");
    } catch (e: J) { setErr(e.message); }
  };
  const ok = name.trim().length >= 2 && (jobless || club);
  return (
    <div className="grid2">
      <Card title="Your character">
        <label>Name <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Full name" maxLength={40} /></label>
        <label>Age <input type="number" min={21} max={75} value={age} onChange={(e) => setAge(Number(e.target.value))} /></label>
        <label>Nationality
          <select value={nation} onChange={(e) => setNation(e.target.value)}>
            {opts.data.nations.map((n: J) => <option key={n.code} value={n.code}>{n.name}</option>)}
          </select>
        </label>
        <label>Background
          <select value={exp} onChange={(e) => setExp(e.target.value)}>
            {opts.data.experience.map((x: J) => <option key={x.key} value={x.key}>{x.label} — starts {x.reputation}</option>)}
          </select>
        </label>
        <p className="muted small">Your background sets your starting reputation. It never limits which club you may join; it changes how owners and
          other clubs see you, and it grows or falls with your decisions. The game date is {opts.data.date}.</p>
        <h4>Time stops automatically for</h4>
        <div className="checks">
          {Object.entries(STOP_LABELS).map(([k, l]) => (
            <label key={k} className="check"><input type="checkbox" checked={stops[k] ?? true} onChange={(e) => setStops({ ...stops, [k]: e.target.checked })} /> {l}</label>))}
          <label className="check"><input type="checkbox" checked={autosave} onChange={(e) => setAutosave(e.target.checked)} /> Autosave after long advances</label>
        </div>
      </Card>
      <Card title="Your first club">
        <label className="check"><input type="checkbox" checked={jobless} onChange={(e) => setJobless(e.target.checked)} /> Start unemployed and look for a job</label>
        {!jobless && <>
          <div className="toolbar">
            <input placeholder="Search clubs…" value={q} onChange={(e) => setQ(e.target.value)} />
            <select value={assoc} onChange={(e) => setAssoc(Number(e.target.value))}>
              <option value={0}>All countries</option>
              {(assocs.data?.rows ?? []).map((a: J) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select>
          </div>
          <table className="data"><thead><tr><th>Club</th><th>Competition</th><th style={{ textAlign: "right" }}>Rep.</th><th /></tr></thead>
            <tbody>
              {(clubs.data?.rows ?? []).map((c: J) => (
                <tr key={c.id} className={club?.id === c.id ? "zone-up" : ""}><td>{c.name}</td><td className="muted">{c.competition || c.assoc}</td>
                  <td style={{ textAlign: "right" }}>{c.reputation}</td>
                  <td style={{ textAlign: "right" }}><button onClick={() => setClub(c)}>{club?.id === c.id ? "Chosen" : "Choose"}</button></td></tr>))}
            </tbody></table>
          <div className="muted small">{fmt(clubs.data?.total)} clubs match. Every club in every country is open to you.</div>
        </>}
        {club && !jobless && <p>You will become sporting director of <b>{club.name}</b>.</p>}
        <button className="primary" disabled={!ok} onClick={start}>Start career</button>
        {err && <div className="notice error">{err}</div>}
      </Card>
    </div>
  );
}

const KIND_LABEL: Record<string, string> = {
  transfer_offer: "Transfer offer", negotiation: "Negotiation", offer_expiring: "Offer expiring", scouting: "Scouting", coach: "Head coach", owner: "Owner",
  finance: "Finance", contract: "Contract", youth: "Youth", injury: "Injury", registration: "Registration", window: "Window", job_offer: "Job offer",
  sack_threat: "Job at risk", dismissed: "Dismissal", crisis: "Crisis", news: "News",
};

export function linkTo(l: J): string | null {
  if (!l || !l.type) return null;
  const tab = l.tab ? `?tab=${encodeURIComponent(l.tab)}` : "";
  switch (l.type) {
    case "club": return `/club/${l.id}${tab}`;
    case "person": return `/person/${l.id}`;
    case "transfers": return "/director/transfers";
    case "negotiation": return `/director/negotiation/${l.id}`;
    case "jobs": return "/director/jobs";
    case "scouting": return "/director/scouting";
    case "staff": return "/director/staff";
    default: return null;
  }
}

export function Inbox() {
  const { tick, refresh } = useWorld();
  const [state, setState] = useState("todo");
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [n, setN] = useState(0);
  const d = useApi<J>("/api/inbox", { state, kind, q }, [state, kind, q, tick, n]);
  const act = async (ids: number[], body: J) => { await api("/api/inbox/mark", { body: { ids, ...body } }); setN((x) => x + 1); refresh(); };
  const msgs: J[] = d.data?.messages ?? [];
  return (
    <div>
      <h1>Inbox</h1>
      <div className="toolbar">
        {[["todo", "Needs a decision"], ["unread", "Unread"], ["inbox", "All"], ["archive", "Archive"]].map(([k, l]) => (
          <button key={k} className={state === k ? "on" : ""} onClick={() => setState(k)}>{l}{k === "todo" && d.data?.todo ? ` (${d.data.todo})` : ""}{k === "unread" && d.data?.unread ? ` (${d.data.unread})` : ""}</button>))}
        <select value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">All types</option>{Object.entries(KIND_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <input placeholder="Search messages…" value={q} onChange={(e) => setQ(e.target.value)} />
        {msgs.length > 0 && state !== "archive" && <button onClick={() => act(msgs.filter((m) => !m.action || m.done).map((m) => m.id), { archived: true })}>Archive informational</button>}
      </div>
      {d.error && <Loading error={d.error} />}
      {!d.error && msgs.length === 0 && <div className="muted pad">Nothing here{state === "todo" ? " — no decision is waiting for you" : ""}.</div>}
      <table className="data inbox">
        <tbody>
          {msgs.map((m) => {
            const to = linkTo(m.link);
            return (
              <tr key={m.id} className={m.read ? "" : "unread"}>
                <td className="muted nowrap">{m.date}</td>
                <td><span className={`chip ${m.pending ? "warn" : ""}`}>{KIND_LABEL[m.kind] ?? m.kind}</span></td>
                <td>{to ? <Link to={to} onClick={() => act([m.id], { read: true })}>{m.title}</Link> : <b>{m.title}</b>}
                  {m.body && <div className="muted small">{m.body}</div>}
                  {m.expired && <div className="muted small">Expired</div>}</td>
                <td style={{ textAlign: "right" }} className="nowrap">
                  {!m.read && <button onClick={() => act([m.id], { read: true })}>Mark read</button>}{" "}
                  {!m.archived ? <button onClick={() => act([m.id], { archived: true })}>Archive</button> : <button onClick={() => act([m.id], { archived: false })}>Restore</button>}
                </td>
              </tr>);
          })}
        </tbody>
      </table>
    </div>
  );
}

/** "Continue" menu of the time bar: advance to a match, window, season end, a date, or the next thing that needs me. */
export function ContinueMenu({ running, go, cancel, club }: { running: boolean; go: (mode: string, date?: string) => void; cancel: () => void; club: boolean }) {
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState("");
  if (running) return <button className="warn" onClick={cancel} aria-label="Stop advancing">Stop</button>;
  const item = (mode: string, label: string, need = true) => (
    <button key={mode} disabled={need && !club} onClick={() => { setOpen(false); go(mode); }}>{label}</button>);
  return (
    <div className="menu-wrap">
      <button className="primary" onClick={() => go("event")} disabled={!club} title="Advance until something needs your attention">Continue ▶</button>
      <button onClick={() => setOpen(!open)} aria-label="More ways to advance" aria-expanded={open}>▾</button>
      {open && (
        <div className="menu" role="menu">
          {item("match", "To next match")}{item("window", "To window opening / closing")}{item("season_end", "To end of season")}
          <div className="menu-date"><input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
            <button disabled={!date} onClick={() => { setOpen(false); go("date", date); }}>To date</button></div>
        </div>)}
    </div>
  );
}

export function DirectorHome() {
  const { status } = useWorld();
  const c = status?.career;
  if (!c?.active) return <CareerStart />;
  if (c.club) return <Navigate to={`/club/${c.club.id}`} replace />;
  return <Navigate to="/inbox" replace />;
}
