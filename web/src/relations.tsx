import { useState } from "react";
import { Link } from "react-router-dom";
import { api, J, useApi } from "./api";
import { money } from "./business";
import { ConfirmButton } from "./dialogs";
import { Card, ClubLink, Facts, Loading, PlayerLink, Tabs, useWorld } from "./ui";

function useAct(refresh: () => void) {
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [n, setN] = useState(0);
  const act = async (url: string, body: J = {}) => { setErr(""); setMsg(""); try { const r = await api(url, { body }); setMsg(r.message ?? "Done."); setN((x) => x + 1); refresh(); return r; } catch (e: J) { setErr(e.message); } };
  const note = <>{msg && <div className="notice">{msg}</div>}{err && <div className="notice error">{err}</div>}</>;
  return { act, note, n };
}

export function PeoplePage() {
  const [tab, setTab] = useState("Head coach");
  return (
    <div>
      <div className="page-head"><h1>Coach, staff and owner</h1><div className="toolbar"><Link to="/director"><button>Workspace</button></Link></div></div>
      <Tabs tabs={["Head coach", "Staff", "Owner"]} active={tab} onChange={setTab} />
      {tab === "Head coach" && <Coach />}{tab === "Staff" && <StaffTab />}{tab === "Owner" && <Owner />}
    </div>
  );
}

function Coach() {
  const { refresh, tick } = useWorld();
  const { act, note, n } = useAct(refresh);
  const d = useApi<J>("/api/director/coach", undefined, [n, tick]);
  const sq = useApi<J>("/api/director/squad", undefined, [tick]);
  const [pid, setPid] = useState("");
  const [form, setForm] = useState("");
  if (!d.data) return <Loading error={d.error} loading />;
  const c = d.data.coach;
  const players: J[] = sq.data ? Object.values(sq.data.groups ?? {}).flat() as J[] : [];
  return (
    <div>
      {note}
      {!c ? <div className="notice">{d.data.note}</div> : <div className="grid2">
        <Card title={c.name}><Facts items={[["Formation", c.formation], ["Wants from his career", c.goal], ["Trust in you", c.trust_in_you]]} />
          <p className="muted small">You advise, he decides. He remembers how you treat him: repeated disregard for his wishes costs trust.</p></Card>
        <Card title="What he asks for">{d.data.wishes.length ? <ul className="plain">{d.data.wishes.map((x: J) => <li key={x.position}>A {x.position}: has {x.have}, would like {x.wants}</li>)}</ul> : <p className="muted">He is content with the squad's depth.</p>}</Card>
      </div>}
      {c && <Card title="Advise him">
        <div className="toolbar">
          <select value={pid} onChange={(e) => setPid(e.target.value)} aria-label="Player"><option value="">One of your players…</option>
            {players.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.position})</option>)}</select>
          <button disabled={!pid} onClick={() => act("/api/director/coach/advise", { kind: "play", player_id: Number(pid) })}>Give him more games</button>
          <button disabled={!pid} onClick={() => act("/api/director/coach/advise", { kind: "rest", player_id: Number(pid) })}>Rest him</button>
        </div>
        <div className="toolbar">
          <select value={form} onChange={(e) => setForm(e.target.value)} aria-label="Formation"><option value="">Suggest a formation…</option>{(d.data.formations ?? []).map((f: string, i: number) => <option key={i} value={i}>{f}</option>)}</select>
          <button disabled={form === ""} onClick={() => act("/api/director/coach/advise", { kind: "formation", player_id: Number(form) })}>Suggest it</button>
          <button onClick={() => act("/api/director/coach/advise", { kind: "youth", player_id: 0 })}>More games for the young</button>
        </div>
        <p className="muted small">If he agrees, the advice tilts his selection for eight weeks: a nudge, not an order. He may drop it, and a clearly better player still plays. Active now: {d.data.active.players} player(s){d.data.active.formation ? ", a formation" : ""}{d.data.active.youth ? ", youth minutes" : ""}.</p>
        <p className="muted small">To recommend a signing, open the player's page, and tell the coach there.</p>
        <table className="data"><thead><tr><th>Date</th><th>Advice</th><th>Player</th><th>Answer</th></tr></thead><tbody>
          {(d.data.advice ?? []).map((a: J, i: number) => <tr key={i}><td className="muted">{a.date}</td><td>{a.kind}</td><td>{a.name}</td><td>{a.accepted ? "✓ " : "✗ "}{a.reply} <span className="muted">{a.effect}</span></td></tr>)}</tbody></table>
      </Card>}
    </div>
  );
}

function StaffTab() {
  const { refresh, tick } = useWorld();
  const { act, note, n } = useAct(refresh);
  const d = useApi<J>("/api/director/staff", undefined, [n, tick]);
  const [role, setRole] = useState("2");
  const cands = useApi<J>("/api/director/staff/candidates", { role }, [role, n]);
  if (!d.data) return <Loading error={d.error} loading />;
  return (
    <div>{note}
      {d.data.vacancies.length > 0 && <div className="notice">Vacant: {d.data.vacancies.join(", ")}. Without a head coach the owner appoints a caretaker.</div>}
      <Card title="Your staff"><table className="data"><thead><tr><th>Name</th><th>Role</th><th>Skill</th><th>Wage</th><th>Contract</th><th /></tr></thead><tbody>
        {d.data.staff.map((s: J) => <tr key={s.id}><td>{s.you ? s.name + " (you)" : <PlayerLink id={s.id} name={s.name} />}</td><td>{s.role}</td><td>{s.skill}</td><td>{money(s.wage)}</td><td>{s.until ?? "–"}</td>
          <td>{!s.you && <ConfirmButton label="Dismiss" question={`Dismiss ${s.name}? Compensation is paid at once.`} onYes={() => act("/api/director/staff/fire", { person_id: s.id })} />}</td></tr>)}</tbody></table></Card>
      <Card title="Hire">
        <div className="toolbar"><select value={role} onChange={(e) => setRole(e.target.value)} aria-label="Role">{Object.entries(d.data.roles).map(([k, v]) => <option key={k} value={k}>{String(v)}</option>)}</select></div>
        <table className="data"><thead><tr><th>Name</th><th>Age</th><th>Skill</th><th>Standing</th><th>Asks</th><th /></tr></thead><tbody>
          {(cands.data ?? []).length === 0 && <tr><td colSpan={6} className="muted">Nobody of that kind is looking for work.</td></tr>}
          {(cands.data ?? []).map((c: J) => <tr key={c.id}><td><PlayerLink id={c.id} name={c.name} /></td><td>{c.age}</td><td>{c.skill}</td><td>{c.standing}</td><td>{money(c.ask)}</td>
            <td><button className="primary" onClick={() => act("/api/director/staff/hire", { person_id: c.id, role: Number(role) })}>Hire</button></td></tr>)}</tbody></table>
        <Loading error={cands.error} />
      </Card>
    </div>
  );
}

function MyContract() {
  const { refresh, tick } = useWorld();
  const { act, note, n } = useAct(refresh);
  const d = useApi<J>("/api/director/contract", undefined, [n, tick]);
  const [years, setYears] = useState("3");
  const [wage, setWage] = useState("");
  if (!d.data) return <Loading error={d.error} loading />;
  const c = d.data;
  return (
    <Card title="Your contract">{note}
      {!c.has ? <p className="muted">{c.note}</p> : <>
        <Facts items={[["Wage a year", money(c.wage)], ["Ends", `${c.ends} (${c.months_left} months)`], ["Paid if dismissed", money(c.compensation_if_dismissed)]]} />
        <p className="muted small">{c.rules}</p>
        <div className="toolbar"><label className="inline">Years<select value={years} onChange={(e) => setYears(e.target.value)}>{[1, 2, 3, 4, 5].map((y) => <option key={y}>{y}</option>)}</select></label>
          <label className="inline">Wage (€)<input type="number" value={wage} onChange={(e) => setWage(e.target.value)} placeholder={String(c.wage)} /></label>
          <button className="primary" disabled={!wage} onClick={() => act("/api/director/contract/renew", { years: Number(years), wage: Number(wage) })}>Ask for a new contract</button>
          <ConfirmButton label="Resign…" question="Resign? No compensation is paid." onYes={() => act("/api/director/resign")} /></div>
        {c.log.map((l: J, i: number) => <div key={i} className="muted small">{l.date}: {l.text}</div>)}</>}
    </Card>
  );
}

function Owner() {
  const { refresh, tick } = useWorld();
  const { act, note, n } = useAct(refresh);
  const d = useApi<J>("/api/director/owner", undefined, [n, tick]);
  const [kind, setKind] = useState("transfer_budget");
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  if (!d.data) return <Loading error={d.error} loading />;
  const o = d.data;
  return (
    <div>{note}
      <div className="grid2">
        <Card title="The owner"><Facts items={[["Ambition", o.owner.ambition], ["Patience", o.owner.patience], ["Generosity", o.owner.generosity], ["Confidence in you", o.confidence], ["Results", o.expectation]]} />
          {!o.owner.has_owner && <p className="muted small">The club has no private owner: there is little money to ask for.</p>}</Card>
        <Card title="Budgets"><Facts items={[["Transfer budget", money(o.budgets.transfer)], ["Wage budget", money(o.budgets.wage)]]} /></Card>
      </div>
      <MyContract />
      <Card title="Ask for more">
        {o.can_ask ? <>
          <div className="grid3">
            <label>Budget<select value={kind} onChange={(e) => setKind(e.target.value)}><option value="transfer_budget">Transfer budget</option><option value="wage_budget">Wage budget</option></select></label>
            <label>Extra amount (€)<input type="number" min={0} value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
            <label>Your case<input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="optional" /></label></div>
          <button className="primary" disabled={!amount} onClick={() => act("/api/director/owner/request", { kind, amount: Number(amount), reason })}>Ask the owner</button>
          <span className="muted small"> The owner weighs the size of the request, the club's finances, his generosity and how much he trusts you.</span></>
          : <p className="muted">You asked recently. Next request possible from {o.next_ask}.</p>}
        <table className="data"><thead><tr><th>Date</th><th>Request</th><th>Answer</th></tr></thead><tbody>
          {o.requests.map((r: J, i: number) => <tr key={i}><td className="muted">{r.date}</td><td>{r.kind.replace("_", " ")} +{money(r.asked)}</td><td>{r.text}</td></tr>)}</tbody></table>
      </Card>
    </div>
  );
}

export function JobsPage() {
  const { refresh, tick } = useWorld();
  const { act, note, n } = useAct(refresh);
  const [q, setQ] = useState("");
  const d = useApi<J>("/api/director/jobs", { q }, [n, q, tick]);
  if (!d.data) return <Loading error={d.error} loading />;
  const j = d.data;
  return (
    <div>
      <div className="page-head"><h1>Job market</h1><span className="chip">{j.employed ? "employed" : "without a club"} · standing: {j.reputation}</span></div>
      {!j.employed && <div className="notice">You have no club. The world carries on; time can still pass. Apply for a post, or wait for approaches.</div>}
      {note}
      {j.offers.length > 0 && <Card title="Offers">{j.offers.map((o: J) => <div className="toolbar" key={o.club_id}><ClubLink id={o.club_id} name={o.club} /> <span className="muted">until {o.until_date ?? o.until}</span>
        <button className="primary" onClick={() => act("/api/director/jobs/accept", { club_id: o.club_id })}>Accept</button><button onClick={() => act("/api/director/jobs/decline", { club_id: o.club_id })}>Decline</button></div>)}</Card>}
      <div className="grid2">
        <Card title="Where a director is wanted">
          <input placeholder="Search clubs…" value={q} onChange={(e) => setQ(e.target.value)} />
          <table className="data"><thead><tr><th>Club</th><th>Why</th><th>Your chance</th><th /></tr></thead><tbody>
            {j.openings.map((o: J) => <tr key={o.club_id}><td><ClubLink id={o.club_id} name={o.club} /></td><td className="muted">{o.why}</td><td>{o.chance}</td>
              <td>{o.applied ? "applied" : <button onClick={() => act("/api/director/jobs/apply", { club_id: o.club_id })}>Apply</button>}</td></tr>)}</tbody></table>
        </Card>
        <div>
          <Card title="Your applications"><table className="data"><tbody>{j.applications.length === 0 && <tr><td className="muted">None.</td></tr>}
            {j.applications.map((a: J, i: number) => <tr key={i}><td>{a.club}</td><td className="muted">{a.date}</td><td>{a.state}</td></tr>)}</tbody></table></Card>
          <Card title="Career"><table className="data"><tbody>{j.history.map((h: J, i: number) => <tr key={i}><td>{h.club}</td><td className="muted">{h.from} – {h.to}</td><td>{h.reason}</td></tr>)}</tbody></table></Card>
        </div>
      </div>
    </div>
  );
}
