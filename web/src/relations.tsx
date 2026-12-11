import { country, srv } from "./i18n";
import { t, N_ } from "./i18n";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, J, useApi } from "./api";
import { money } from "./business";
import { ConfirmButton } from "./dialogs";
import { Card, ClubLink, Facts, Loading, NoClub, PlayerLink, Tabs, useWorld } from "./ui";

function useAct(refresh: () => void) {
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [n, setN] = useState(0);
  const act = async (url: string, body: J = {}) => { setErr(""); setMsg(""); try { const r = await api(url, { body }); setMsg(r.message ?? "Done."); setN((x) => x + 1); refresh(); return r; } catch (e: J) { setErr(e.message); } };
  const note = <>{msg && <div className="notice">{srv(msg)}</div>}{err && <div className="notice error">{srv(err)}</div>}</>;
  return { act, note, n };
}

export function PeoplePage() {
  const [tab, setTab] = useState("Head coach");
  const { status } = useWorld();
  if (status?.career && !status.career.club) return <NoClub />;
  return (
    <div>
      <div className="page-head"><h1>{t("Coach, staff and owner")}</h1><div className="toolbar"><Link to="/director"><button>{t("Workspace")}</button></Link></div></div>
      <Tabs tabs={[N_("Head coach"), N_("Staff"), N_("Owner")]} active={tab} onChange={setTab} />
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
      {!c ? <div className="notice">{srv(d.data.note)}</div> : <div className="grid2">
        <Card title={c.name}><Facts items={[[t("Formation"), c.formation], [t("Wants from his career"), srv(c.goal)], [t("Trust in you"), srv(c.trust_in_you)]]} />
          <p className="muted small">{t("You advise, he decides. He remembers how you treat him: repeated disregard for his wishes costs trust.")}</p></Card>
        <Card title={t("What he asks for")}>{d.data.wishes.length ? <ul className="plain">{d.data.wishes.map((x: J) => <li key={x.position}>{t("{pos}: has {have}, would like {want}", { pos: t(x.position), have: x.have, want: x.wants })}</li>)}</ul> : <p className="muted">{t("He is content with the squad's depth.")}</p>}</Card>
      </div>}
      {c && <Card title={t("Advise him")}>
        <div className="toolbar">
          <select value={pid} onChange={(e) => setPid(e.target.value)} aria-label={t("Player")}><option value="">{t("One of your players…")}</option>
            {players.map((p) => <option key={p.id} value={p.id}>{p.name} ({srv(p.position)})</option>)}</select>
          <button disabled={!pid} onClick={() => act("/api/director/coach/advise", { kind: "play", player_id: Number(pid) })}>{t("Give him more games")}</button>
          <button disabled={!pid} onClick={() => act("/api/director/coach/advise", { kind: "rest", player_id: Number(pid) })}>{t("Rest him")}</button>
        </div>
        <div className="toolbar">
          <select value={form} onChange={(e) => setForm(e.target.value)} aria-label={t("Formation")}><option value="">{t("Suggest a formation…")}</option>{(d.data.formations ?? []).map((f: string, i: number) => <option key={i} value={i}>{f}</option>)}</select>
          <button disabled={form === ""} onClick={() => act("/api/director/coach/advise", { kind: "formation", player_id: Number(form) })}>{t("Suggest it")}</button>
          <button onClick={() => act("/api/director/coach/advise", { kind: "youth", player_id: 0 })}>{t("More games for the young")}</button>
        </div>
        <p className="muted small">{t("If he agrees, the advice tilts his selection for eight weeks: a nudge, not an order. He may drop it, and a clearly better player still plays. Active now:")}{" "}{d.data.active.players}{" "}{t("player(s)")}{d.data.active.formation ? t(", a formation") : ""}{d.data.active.youth ? t(", youth minutes") : ""}.</p>
        <p className="muted small">{t("To recommend a signing, open the player's page, and tell the coach there.")}</p>
        <table className="data"><thead><tr><th>{t("Date")}</th><th>{t("Advice")}</th><th>{t("Player")}</th><th>{t("Reply|noun")}</th></tr></thead><tbody>
          {(d.data.advice ?? []).map((a: J, i: number) => <tr key={i}><td className="muted">{srv(a.date)}</td><td>{srv(a.kind)}</td><td>{a.kind === "youth" ? "–" : a.name}</td><td>{a.accepted ? "✓ " : "✗ "}{srv(a.reply)} <span className="muted">{srv(a.effect)}</span></td></tr>)}</tbody></table>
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
      {d.data.vacancies.length > 0 && <div className="notice">{t("Vacant:")}{" "}{d.data.vacancies.join(", ")}{t(". Without a head coach the owner appoints a caretaker.")}</div>}
      <Card title={t("Your staff")}><table className="data"><thead><tr><th>{t("Name")}</th><th>{t("Role")}</th><th>{t("Skill")}</th><th>{t("Wage")}</th><th>{t("Contract")}</th><th /></tr></thead><tbody>
        {d.data.staff.map((s: J) => <tr key={s.id}><td>{s.you ? srv(`${s.name} (you)`) : <PlayerLink id={s.id} name={s.name} />}</td><td>{srv(s.role)}</td><td>{srv(s.skill)}</td><td>{money(s.wage)}</td><td>{srv(s.until ?? "–")}</td>
          <td>{!s.you && <ConfirmButton label={t("Dismiss")} question={`Dismiss ${s.name}? Compensation is paid at once.`} onYes={() => act("/api/director/staff/fire", { person_id: s.id })} />}</td></tr>)}</tbody></table></Card>
      <Card title={t("Hire")}>
        <div className="toolbar"><select value={role} onChange={(e) => setRole(e.target.value)} aria-label={t("Role")}>{Object.entries(d.data.roles).map(([k, v]) => <option key={k} value={k}>{String(v)}</option>)}</select></div>
        <table className="data"><thead><tr><th>{t("Name")}</th><th>{t("Age")}</th><th>{t("Skill")}</th><th>{t("Standing")}</th><th>{t("Asks")}</th><th /></tr></thead><tbody>
          {(cands.data ?? []).length === 0 && <tr><td colSpan={6} className="muted">{t("Nobody of that kind is looking for work.")}</td></tr>}
          {(cands.data ?? []).map((c: J) => <tr key={c.id}><td><PlayerLink id={c.id} name={c.name} /></td><td>{c.age}</td><td>{srv(c.skill)}</td><td>{srv(c.standing)}</td><td>{money(c.ask)}</td>
            <td><button className="primary" onClick={() => act("/api/director/staff/hire", { person_id: c.id, role: Number(role) })}>{t("Hire")}</button></td></tr>)}</tbody></table>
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
    <Card title={t("Your contract")}>{note}
      {!c.has ? <p className="muted">{srv(c.note)}</p> : <>
        <Facts items={[[t("Wage a year"), money(c.wage)], [t("Ends"), t("{date} (months left: {n})", { date: srv(c.ends), n: c.months_left })], [t("Paid if dismissed"), money(c.compensation_if_dismissed)]]} />
        <p className="muted small">{srv(c.rules)}</p>
        <div className="toolbar"><label className="inline">{t("Years")}<select value={years} onChange={(e) => setYears(e.target.value)}>{[1, 2, 3, 4, 5].map((y) => <option key={y}>{y}</option>)}</select></label>
          <label className="inline">{t("Wage (€)")}<input type="number" value={wage} onChange={(e) => setWage(e.target.value)} placeholder={String(c.wage)} /></label>
          <button className="primary" disabled={!wage} onClick={() => act("/api/director/contract/renew", { years: Number(years), wage: Number(wage) })}>{t("Ask for a new contract")}</button>
          <ConfirmButton label={t("Resign…")} question={t("Resign? No compensation is paid.")} onYes={() => act("/api/director/resign")} /></div>
        {c.log.map((l: J, i: number) => <div key={i} className="muted small">{srv(l.date)}: {srv(l.text)}</div>)}</>}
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
        <Card title={t("The owner")}><Facts items={[[t("Ambition"), srv(o.owner.ambition)], [t("Patience"), srv(o.owner.patience)], [t("Generosity"), srv(o.owner.generosity)], [t("Confidence in you"), srv(o.confidence)], [t("Results"), srv(o.expectation)]]} />
          {!o.owner.has_owner && <p className="muted small">{t("The club has no private owner: there is little money to ask for.")}</p>}</Card>
        <Card title={t("Budgets")}><Facts items={[[t("Transfer budget"), money(o.budgets.transfer)], [t("Wage budget"), money(o.budgets.wage)]]} /></Card>
      </div>
      <MyContract />
      <Card title={t("Ask for more")}>
        {o.can_ask ? <>
          <div className="grid3">
            <label>{t("Budget")}<select value={kind} onChange={(e) => setKind(e.target.value)}><option value="transfer_budget">{t("Transfer budget")}</option><option value="wage_budget">{t("Wage budget")}</option></select></label>
            <label>{t("Extra amount (€)")}<input type="number" min={0} value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
            <label>{t("Your case")}<input value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("optional")} /></label></div>
          <button className="primary" disabled={!amount} onClick={() => act("/api/director/owner/request", { kind, amount: Number(amount), reason })}>{t("Ask the owner")}</button>
          <span className="muted small">{" "}{t("The owner weighs the size of the request, the club's finances, his generosity and how much he trusts you.")}</span></>
          : <p className="muted">{t("You asked recently. Next request possible from")}{" "}{srv(o.next_ask)}.</p>}
        <table className="data"><thead><tr><th>{t("Date")}</th><th>{t("Request")}</th><th>{t("Answer")}</th></tr></thead><tbody>
          {o.requests.map((r: J, i: number) => <tr key={i}><td className="muted">{srv(r.date)}</td><td>{r.kind === "wage_budget" ? t("Wage budget") : t("Transfer budget")} +{money(r.asked)}</td><td>{srv(r.text)}</td></tr>)}</tbody></table>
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
      <div className="page-head"><h1>{t("Job market")}</h1><span className="chip">{j.employed ? t("employed") : t("without a club")}{" "}{t("· standing:")}{" "}{srv(j.reputation)}</span></div>
      {!j.employed && <div className="notice">{t("You have no club. The world carries on; time can still pass. Apply for a post, or wait for approaches.")}</div>}
      {note}
      {j.offers.length > 0 && <Card title={t("Offers")}>{j.offers.map((o: J) => <div className="toolbar" key={o.club_id}><ClubLink id={o.club_id} name={o.club} /> <span className="muted">{t("until")}{" "}{srv(o.until_date ?? o.until)}</span>
        <button className="primary" onClick={() => act("/api/director/jobs/accept", { club_id: o.club_id })}>{t("Accept")}</button><button onClick={() => act("/api/director/jobs/decline", { club_id: o.club_id })}>{t("Decline")}</button></div>)}</Card>}
      <div className="grid2">
        <Card title={t("Where a director is wanted")}>
          <input placeholder={t("Search clubs…")} value={q} onChange={(e) => setQ(e.target.value)} />
          <table className="data"><thead><tr><th>{t("Club")}</th><th>{t("League")}</th><th>{t("Why")}</th><th>{t("Your chance")}</th><th /></tr></thead><tbody>
            {j.openings.map((o: J) => <tr key={o.club_id}><td><ClubLink id={o.club_id} name={o.club} /></td><td className="muted small">{country(o.nation)}{o.competition ? ` · ${srv(o.competition)}` : ""}</td><td className="muted">{srv(o.why)}</td><td>{srv(o.chance)}</td>
              <td>{j.offers.some((x: J) => x.club_id === o.club_id) ? t("offer received") : o.applied ? t("applied") : <button onClick={() => act("/api/director/jobs/apply", { club_id: o.club_id })}>{t("Apply for the post")}</button>}</td></tr>)}</tbody></table>
        </Card>
        <div>
          <Card title={t("Your applications")}><table className="data"><tbody>{j.applications.length === 0 && <tr><td className="muted">{t("None.")}</td></tr>}
            {j.applications.map((a: J, i: number) => <tr key={i}><td>{a.club}</td><td className="muted">{srv(a.date)}</td><td>{srv(a.state)}</td></tr>)}</tbody></table></Card>
          <Card title={t("Career")}><table className="data"><tbody>{j.history.map((h: J, i: number) => <tr key={i}><td>{h.club}</td><td className="muted">{srv(h.from)} – {h.to === "now" ? t("now") : srv(h.to)}</td><td>{srv(h.reason)}</td></tr>)}</tbody></table></Card>
        </div>
      </div>
    </div>
  );
}
