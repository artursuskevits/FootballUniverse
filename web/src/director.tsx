import { useEffect, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { api, J, useApi } from "./api";
import { money } from "./business";
import { TextButton } from "./dialogs";
import { JobsPage } from "./relations";
import { Card, ClubLink, Facts, Loading, PlayerLink, Rating, Tabs, fmt, useWorld } from "./ui";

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
export function ContinueMenu({ running, go, cancel, club, career = club }: { running: boolean; go: (mode: string, date?: string) => void; cancel: () => void; club: boolean; career?: boolean }) {
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState("");
  if (running) return <button className="warn" onClick={cancel} aria-label="Stop advancing">Stop</button>;
  const item = (mode: string, label: string, need = true) => (
    <button key={mode} disabled={need && !club} onClick={() => { setOpen(false); go(mode); }}>{label}</button>);
  return (
    <div className="menu-wrap">
      <button className="primary" onClick={() => go("event")} disabled={!career} title="Advance until something needs your attention">Continue ▶</button>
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


function Bar({ value, max, warn }: { value: number; max: number; warn?: boolean }) {
  const pct = Math.max(0, Math.min(100, (value / Math.max(max, 1)) * 100));
  return <div className="meter" title={`${fmt(value)} of ${fmt(max)}`}><div className={warn ? "warn" : ""} style={{ width: `${pct}%` }} /></div>;
}

export function DirectorHome() {
  const { status, tick } = useWorld();
  const c = status?.career;
  const d = useApi<J>(c?.active && c?.club ? "/api/director/workspace" : null, undefined, [tick, c?.club?.id]);
  if (!c?.active) return <CareerStart />;
  if (!c.club) return <JobsPage />;
  if (!d.data) return <Loading error={d.error} loading />;
  const x = d.data, f = x.finance;
  const wagePct = f.wage_budget ? Math.round((f.wage_bill / f.wage_budget) * 100) : 0;
  return (
    <div>
      <div className="page-head"><h1>{x.club.name} <span className="muted small">· sporting director {x.director.name} ({x.director.reputation})</span></h1>
        <div className="toolbar"><Link to="/director/squad"><button>Squad planner</button></Link> <Link to="/director/transfers"><button>Transfers</button></Link> <Link to="/director/people"><button>Coach, staff, owner</button></Link> <Link to="/director/jobs"><button>Jobs</button></Link>
          <Link to={`/club/${x.club.id}`}><button>Club page</button></Link></div></div>
      <div className="grid3">
        <Card title="Finances" right={<span className={`chip ${f.crisis ? "warn" : ""}`}>{f.crisis_label}</span>}>
          <Facts items={[["Balance", money(f.balance)], ["Transfer budget", money(f.transfer_budget)], ["Wage budget", money(f.wage_budget)],
            ["Wage bill", `${money(f.wage_bill)} (${wagePct}%)`], ["Room under the budget", money(f.wage_room)], ["Revenue forecast", money(f.revenue)]]} />
          <Bar value={f.wage_bill} max={f.wage_budget} warn={wagePct > 95} />
        </Card>
        <Card title="Squad">
          <Facts items={[["Players", `${x.squad.size} / ${x.squad.target}`], ["Average age", x.squad.average_age], ["Injured", x.squad.injured],
            ["Not registered", x.squad.unregistered], ["Transfer window", x.window]]} />
          <table className="data"><thead><tr><th>Needs</th><th style={{ textAlign: "right" }}>Urgency</th></tr></thead><tbody>
            {x.needs.length === 0 && <tr><td colSpan={2} className="muted">No position is short.</td></tr>}
            {x.needs.map((n: J) => <tr key={n.position}><td>{n.position}</td><td style={{ textAlign: "right" }}>{n.urgency}</td></tr>)}</tbody></table>
        </Card>
        <Card title="Management">
          <Facts items={[["Owner's view of you", x.owner.attitude], ["Head coach", x.manager ? <Link to={`/person/${x.manager.id}`}>{x.manager.name}</Link> : "vacant"],
            ["League position", x.league_position ? `#${x.league_position}` : "–"], ["In post since", x.director.since]]} />
        </Card>
      </div>
      <div className="grid2">
        <Card title={`Needs a decision (${x.todo})`}>
          {x.decisions.length === 0 ? <div className="muted">Nothing is waiting for you.</div> :
            <table className="data"><tbody>{x.decisions.map((m: J) => <tr key={m.id}><td className="muted nowrap">{m.date}</td>
              <td>{linkTo(m.link) ? <Link to={linkTo(m.link)!}>{m.title}</Link> : m.title}<div className="muted small">{m.body}</div></td></tr>)}</tbody></table>}
          <div className="toolbar"><Link to="/inbox">Open inbox</Link></div>
        </Card>
        <Card title="Contracts running out">
          {x.expiring.length === 0 ? <div className="muted">No contracts end in the next six months.</div> :
            <table className="data"><thead><tr><th>Player</th><th>Pos</th><th>Age</th><th>Rating</th><th style={{ textAlign: "right" }}>Months</th></tr></thead><tbody>
              {x.expiring.map((p: J) => <tr key={p.id}><td><PlayerLink id={p.id} name={p.name} /></td><td>{p.position}</td><td>{p.age}</td>
                <td><Rating value={p.perceived} /></td><td style={{ textAlign: "right" }}>{p.months}</td></tr>)}</tbody></table>}
        </Card>
        <Card title="Negotiations">
          {x.negotiations.length === 0 ? <div className="muted">No talks are open.</div> :
            <table className="data"><thead><tr><th>Player</th><th>Side</th><th>Stage</th><th>Fee</th><th>Next</th></tr></thead><tbody>
              {x.negotiations.map((n: J) => <tr key={n.id}><td><PlayerLink id={n.player_id} name={n.player} /></td><td>{n.side}</td><td>{n.stage}</td>
                <td>{money(n.fee)}</td><td className="muted">{n.next}</td></tr>)}</tbody></table>}
        </Card>
        <Card title="Results and fixtures">
          <table className="data"><tbody>
            {x.last.map((m: J) => <tr key={m.match_id}><td className="muted">{m.date}</td><td><ClubLink id={m.opponent_id} name={`${m.home ? "vs" : "at"} ${m.opponent}`} /></td>
              <td><Link to={`/match/${m.match_id}`}>{m.score}</Link></td><td><span className={`chip res-${m.result}`}>{m.result}</span></td></tr>)}
            {x.next.map((m: J, i: number) => <tr key={i}><td className="muted">{m.date}</td><td colSpan={3}><ClubLink id={m.opponent_id} name={`${m.home ? "vs" : "at"} ${m.opponent}`} /></td></tr>)}
            {!x.last.length && !x.next.length && <tr><td className="muted">No fixtures yet.</td></tr>}</tbody></table>
        </Card>
      </div>
    </div>
  );
}

const PLAN = ["", "keep", "sell", "loan out", "key player", "prospect"];

export function SquadPlanner() {
  const { tick, refresh } = useWorld();
  const [n, setN] = useState(0);
  const [tab, setTab] = useState("first");
  const [sort, setSort] = useState("pos");
  const [err, setErr] = useState("");
  const d = useApi<J>("/api/director/squad", undefined, [tick, n]);
  if (!d.data) return <Loading error={d.error} loading />;
  const g = d.data.groups;
  const act = async (url: string, body: J) => { try { setErr(""); await api(url, { body }); setN((x) => x + 1); refresh(); } catch (e: J) { setErr(e.message); } };
  const rows: J[] = [...g[tab]].sort((a, b) => sort === "age" ? a.age - b.age : sort === "rating" ? b.perceived - a.perceived : sort === "value" ? b.value - a.value
    : sort === "contract" ? a.contract_months - b.contract_months : 0);
  const tabs = [["first", "First team"], ["reserve", "Reserve"], ["youth", "Youth"], ["loaned_out", "Loaned out"], ["loaned_in", "Loaned in"], ["unregistered", "Not registered"]];
  return (
    <div>
      {err && <div className="notice error" role="alert">{err}</div>}
      <div className="page-head"><h1>Squad planner</h1>
        <div className="toolbar"><Link to="/director"><button>Workspace</button></Link> <Link to="/director/transfers"><button>Transfers</button></Link></div></div>
      <div className="grid4">
        {Object.entries(d.data.depth).map(([pos, v]: [string, J]) => (
          <Card key={pos} title={`${pos} — ${v.count} / ${v.want}`}>
            <div className="small">{v.best.map((p: J) => <div key={p.id}><Link to={`/person/${p.id}`}>{p.name}</Link> <span className="muted">{p.age} · {p.perceived}</span></div>)}</div>
            <div className="muted small">{v.ageing} ageing · {v.expiring} expiring</div>
          </Card>))}
      </div>
      <div className="toolbar">
        <div className="tabs" style={{ margin: 0 }}>{tabs.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l} ({g[k].length})</button>)}</div>
        <select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort"><option value="pos">By position</option><option value="rating">By rating</option>
          <option value="age">By age</option><option value="value">By value</option><option value="contract">By contract end</option></select>
      </div>
      <div className="wide-table">
      <table className="data"><thead><tr><th>Pos</th><th>Name</th><th>Age</th><th>Nation</th><th>Rating</th><th>Value</th><th>Wage</th><th>Contract</th><th>Apps</th><th>Form</th>
        <th>Status</th><th>Plan</th><th /></tr></thead>
        <tbody>
          {rows.map((p) => (
            <tr key={p.id} className={p.registered ? "" : "muted"}>
              <td>{p.position}</td><td><PlayerLink id={p.id} name={p.name} />{p.availability.injured_until && <span className="chip warn"> injured until {p.availability.injured_until}</span>}
                {p.note && <div className="muted small">{p.note}</div>}</td>
              <td>{p.age}</td><td>{p.nation}</td><td><Rating value={p.perceived} /></td><td>{money(p.value)}</td><td>{money(p.wage)}</td>
              <td>{p.contract_end ?? "–"} <span className="muted">({p.contract_months}m)</span></td>
              <td>{p.stats ? p.stats.apps : "–"}</td><td>{p.stats?.rating ?? "–"}</td>
              <td>{!p.registered && <span className="chip">not registered</span>}{p.listed && <span className="chip">for sale</span>}{p.loan_listed && <span className="chip">for loan</span>}
                {p.host && <span className="muted small"> at {p.host}</span>}</td>
              <td><select value={p.plan} onChange={(e) => act("/api/director/plan", { player_id: p.id, status: e.target.value })} aria-label="Plan">
                {PLAN.map((x) => <option key={x} value={x}>{x || "–"}</option>)}</select></td>
              <td className="nowrap">
                {tab === "first" && p.age < 22 && <button onClick={() => act("/api/director/move-team", { player_id: p.id, team: "youth" })}>To youth</button>}
                {tab === "youth" && <button onClick={() => act("/api/director/move-team", { player_id: p.id, team: "first" })}>To first team</button>}
                <TextButton label="Note" prompt="Note on this player" initial={p.note ?? ""} onDone={(t) => act("/api/director/note", { person_id: p.id, text: t })} />
                {(tab === "first" || tab === "reserve") && <Link to={`/director/sell/${p.id}`}><button>Sell / loan</button></Link>}
              </td>
            </tr>))}
        </tbody></table>
      </div>
    </div>
  );
}
