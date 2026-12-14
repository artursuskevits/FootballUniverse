/* The director's pages of v0.4: scouting centre, squad outlook, academy, owner and career life. */
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, J, useApi } from "./api";
import { linkTo } from "./director";
import { country, date, money, N_, srv, t } from "./i18n";
import { Card, ErrorNotice, Facts, Loading, Meter, NoClub, PlayerLink, Tabs, useWorld } from "./ui";

const POS = ["GK", "DEF", "MID", "FWD"];
const range = (a: number[]) => `${a[0]}–${a[1]}`;

/** An estimate as a bar from its low to its high end on the 1–20 scale. */
const COVER: Record<string, string> = { strong: N_("knows it well"), fair: N_("knows it somewhat"), weak: N_("barely knows it") };
export function RangeBar({ value }: { value: number[] }) {
  const left = ((value[0] - 1) / 19) * 100, width = Math.max(((value[1] - value[0]) / 19) * 100, 2);
  return <div className="rangebar" title={range(value)}><div><i style={{ left: `${left}%`, width: `${width}%` }} /></div><span>{range(value)}</span></div>;
}

/** What the club knows: estimated level against public value. Players high and to the left may be bargains. */
export function ValueScatter({ rows }: { rows: J[] }) {
  if (rows.length < 3) return null;
  const W = 640, H = 260, pad = 36;
  const xs = rows.map((r) => Math.log10(Math.max(r.value, 1000)));
  const x0 = Math.min(...xs), x1 = Math.max(...xs, x0 + 0.5);
  const x = (v: number) => pad + ((v - x0) / (x1 - x0)) * (W - pad - 10);
  const y = (v: number) => H - pad - ((v - 1) / 19) * (H - pad - 10);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="scatter" role="img" aria-label={t("Estimated level against public value")}>
      <line x1={pad} y1={H - pad} x2={W - 6} y2={H - pad} /><line x1={pad} y1={8} x2={pad} y2={H - pad} />
      {[5, 10, 15, 20].map((v) => <text key={v} x={pad - 6} y={y(v) + 4} textAnchor="end">{v}</text>)}
      <text x={W - 8} y={H - 10} textAnchor="end">{t("Public value")} →</text><text x={pad} y={H - 10}>{money(10 ** x0)}</text>
      {rows.map((r, i) => <Link key={r.id} to={`/person/${r.id}`}><circle cx={x(xs[i])} cy={y((r.range[0] + r.range[1]) / 2)} r={5}>
        <title>{`${r.name}: ${range(r.range)}, ${money(r.value)}`}</title></circle></Link>)}
    </svg>
  );
}

function useAction(reload: () => void) {
  const { refresh } = useWorld();
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const run = async (url: string, body: J) => {
    setErr(""); setMsg("");
    try { const x = await api(url, { body }); setMsg(x.message ?? ""); reload(); refresh(); } catch (e: J) { setErr(e.message); }
  };
  const note = <>{msg && <div className="notice">{srv(msg)}</div>}{err && <ErrorNotice error={err} onRetry={() => setErr("")} />}</>;
  return { run, note };
}

// ------------------------------------------------------------------------------------------------------------ scouting centre
const AFFORD: [string, string][] = [["affordable", N_("affordable")], ["affordable in instalments", N_("affordable in instalments")],
  ["beyond our means", N_("beyond our means")], ["unlikely to come", N_("unlikely to come")]];
const SORT_HEADS: [string, string][] = [["name", N_("Name")], ["age", N_("Age")], ["rating", N_("Level")], ["potential", N_("Potential")], ["views", N_("Looks")],
  ["value", N_("Public value")], ["wage", N_("Wage demand")], ["last", N_("Last")]];

/** Every player the scouts have watched: search, filters, sorting, pages and a side-by-side comparison. */
function Studied({ total, cash, tick }: { total: number; cash: J | null; tick: unknown }) {
  const [f, setF] = useState<J>({ q: "", pos: "", status: "", stale: "", sort: "last", order: "desc", page: 1 });
  const [picked, setPicked] = useState<J[]>([]);
  const d = useApi<J>("/api/director/scouting/studied", f, [tick, JSON.stringify(f)]);
  const set = (k: string) => (e: J) => setF({ ...f, [k]: e.target.value, page: 1 });
  const sortBy = (k: string) => setF({ ...f, sort: k, order: f.sort === k && f.order === "desc" ? "asc" : "desc", page: 1 });
  const toggle = (row: J) => setPicked(picked.some((p) => p.id === row.id) ? picked.filter((p) => p.id !== row.id) : [...picked, row].slice(-4));
  const rows: J[] = d.data?.rows ?? [];
  return <>
    <p className="muted small">{t("Players watched: {n}. No report is removed; one older than a year is marked as out of date.", { n: total })}</p>
    {cash && <Facts items={[[t("Transfer budget"), money(cash.budget)], [t("Room in the wage budget"), money(cash.wage_room)]]} />}
    <div className="toolbar">
      <input aria-label={t("Search by name")} placeholder={t("Search by name")} value={f.q} onChange={set("q")} />
      <select aria-label={t("Position")} value={f.pos} onChange={set("pos")}><option value="">{t("Any position")}</option>{POS.map((p) => <option key={p} value={p}>{t(p)}</option>)}</select>
      <select aria-label={t("Can we get him")} value={f.status} onChange={set("status")}><option value="">{t("Affordable or not")}</option>{AFFORD.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}</select>
      <select aria-label={t("Reports")} value={f.stale} onChange={set("stale")}><option value="">{t("All reports")}</option><option value="current">{t("Current reports")}</option><option value="stale">{t("Out of date")}</option></select>
    </div>
    {picked.length > 1 && <Card title={t("Comparison")}>
      <div className="wide-table"><table className="data"><thead><tr><th /><>{picked.map((p) => <th key={p.id}><PlayerLink id={p.id} name={p.name} /></th>)}</></tr></thead><tbody>
        {([[N_("Age"), (p: J) => p.age], [N_("Level"), (p: J) => <RangeBar value={p.range} />], [N_("Potential"), (p: J) => <RangeBar value={p.potential} />],
          [N_("Confidence"), (p: J) => srv(p.confidence)], [N_("Public value"), (p: J) => money(p.value)], [N_("Wage demand"), (p: J) => money(p.wage)],
          [N_("Can we get him"), (p: J) => srv(p.status)]] as [string, (p: J) => J][]).map(([label, show]) =>
          <tr key={label}><th>{t(label)}</th>{picked.map((p) => <td key={p.id}>{show(p)}</td>)}</tr>)}
      </tbody></table></div>
    </Card>}
    {!d.data ? <Loading error={d.error} loading /> : <>
      <ValueScatter rows={rows} />
      <div className="wide-table"><table className="data"><thead><tr><th>{t("Compare")}</th><th>{t("Pos.")}</th>
        {SORT_HEADS.map(([k, l]) => <th key={k} aria-sort={f.sort === k ? (f.order === "asc" ? "ascending" : "descending") : "none"}>
          <button className="th-sort" onClick={() => sortBy(k)}>{t(l)}{f.sort === k ? (f.order === "asc" ? " ↑" : " ↓") : ""}</button></th>)}
        <th>{t("Club")}</th><th>{t("Can we get him")}</th></tr></thead><tbody>
        {rows.length === 0 && <tr><td colSpan={12} className="empty">{total ? t("No player matches these filters.") : t("Nobody has been watched yet: give a scout a task.")}</td></tr>}
        {rows.map((s) => <tr key={s.id}><td><input type="checkbox" aria-label={t("Compare")} checked={picked.some((p) => p.id === s.id)} onChange={() => toggle(s)} /></td>
          <td>{t(s.position)}</td><td><PlayerLink id={s.id} name={s.name} /></td><td>{s.age}</td><td><RangeBar value={s.range} /></td><td><RangeBar value={s.potential} /></td>
          <td>{s.views}</td><td className="num">{money(s.value)}</td><td className="num">{money(s.wage)}</td>
          <td className="muted">{date(s.last)}{s.stale && <span className="chip">{t("out of date")}</span>}</td><td>{s.club ?? t("free agent")}</td>
          <td className={s.status === "beyond our means" ? "loss" : ""}>{srv(s.status)}</td></tr>)}
      </tbody></table></div>
      {d.data.pages > 1 && <div className="toolbar">
        <button disabled={d.data.page <= 1} onClick={() => setF({ ...f, page: d.data!.page - 1 })}>{t("Back")}</button>
        <span className="muted small">{t("Page {n} of {total}", { n: d.data.page, total: d.data.pages })}</span>
        <button disabled={d.data.page >= d.data.pages} onClick={() => setF({ ...f, page: d.data!.page + 1 })}>{t("Next")}</button>
      </div>}
    </>}
  </>;
}

const KINDS: [string, string][] = [["region", N_("Scout a country")], ["competition", N_("Scout a competition")], ["club", N_("Scout a club")],
  ["profile", N_("Search for a profile")], ["free", N_("Free agents")], ["expiring", N_("Expiring contracts")]];

export function ScoutingCentre() {
  const { status, tick } = useWorld();
  const [n, setN] = useState(0);
  const [tab, setTab] = useState("Assignments");
  const d = useApi<J>("/api/director/scouting", undefined, [tick, n]);
  const assocs = useApi<J>("/api/associations", { size: 200 }, []);
  const [f, setF] = useState<J>({ kind: "region", scout: 0, target: 0, weeks: "6", pos: "", age_min: "", age_max: "", rating_min: "", potential_min: "", value_max: "", wage_max: "", budget: "prefer" });
  const { run, note } = useAction(() => setN((x) => x + 1));
  if (status?.career && !status.career.club) return <NoClub />;
  if (!d.data) return <Loading error={d.error} loading />;
  const x = d.data;
  const scout = f.scout || x.scouts[0]?.id;
  const set = (k: string) => (e: J) => setF({ ...f, [k]: e.target.value });
  const number = (k: string, label: string) => <label>{label}<input type="number" min={0} value={f[k]} onChange={set(k)} /></label>;
  const send = () => {
    const filters: J = {};
    for (const k of ["pos", "age_min", "age_max", "rating_min", "potential_min", "value_max", "wage_max"]) if (f[k] !== "") filters[k] = k === "pos" ? f[k] : Number(f[k]);
    filters.budget = f.budget;
    run("/api/director/scouting/assign", { kind: f.kind, scout, target: Number(f.target), weeks: Number(f.weeks), filters });
  };
  return (
    <div>
      <div className="page-head"><h1>{t("Scouting centre")}</h1></div>
      <div className="muted small">{t("Scouts give estimates, not facts: each has his own blind spots, young players and distant leagues are harder, and every extra viewing narrows the range. Reports from different scouts can disagree.")}</div>
      {note}
      <Tabs tabs={[N_("Assignments"), N_("Studied players"), N_("Scouts"), N_("Network")]} active={tab} onChange={setTab} />
      {tab === "Assignments" && <>
        <Card title={t("New assignment")}>
          <div className="grid3">
            <label>{t("Scout")}<select value={scout} onChange={(e) => setF({ ...f, scout: Number(e.target.value) })}>{x.scouts.map((s: J) => <option key={s.id} value={s.id}>{srv(s.name)}</option>)}</select></label>
            <label>{t("Task")}<select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value, target: 0 })}>{KINDS.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}</select></label>
            {f.kind === "region" && <label>{t("Country")}<select value={f.target} onChange={set("target")}><option value={0}>{t("Choose…")}</option>
              {(assocs.data?.rows ?? []).map((a: J) => <option key={a.id} value={a.id}>{country(a.name)}</option>)}</select></label>}
            {(f.kind === "competition" || f.kind === "club") && <label>{f.kind === "club" ? t("Club number") : t("Competition number")}<input type="number" value={f.target || ""} onChange={set("target")} /></label>}
            <label>{t("Position")}<select value={f.pos} onChange={set("pos")}><option value="">{t("Any")}</option>{POS.map((p) => <option key={p} value={p}>{t(p)}</option>)}</select></label>
            {number("age_min", t("Min age"))}{number("age_max", t("Max age"))}{number("rating_min", t("Min public rating"))}
            {number("potential_min", t("Min estimated potential"))}{number("value_max", t("Max value (€)"))}{number("wage_max", t("Max wage a year (€)"))}
            {number("weeks", t("Weeks"))}
            <label>{t("Money")}<select value={f.budget} onChange={set("budget")}><option value="prefer">{t("Mostly players we can get")}</option>
              <option value="only">{t("Only players we can get")}</option><option value="any">{t("Ignore our budget")}</option></select></label>
          </div>
          <div className="toolbar"><button className="primary" onClick={send}>{t("Send")}</button>
            <label className="check"><input type="checkbox" checked={x.automation} onChange={(e) => run("/api/director/scouting/automation", { on: e.target.checked })} /> {t("Idle scouts look for cover in weak positions on their own")}</label></div>
        </Card>
        <div className="wide-table"><table className="data"><thead><tr><th>{t("Scout")}</th><th>{t("Task")}</th><th>{t("Target")}</th><th>{t("Progress")}</th><th>{t("Found")}</th><th /></tr></thead><tbody>
          {x.assignments.length === 0 && <tr><td colSpan={6} className="muted">{t("No assignments.")}</td></tr>}
          {x.assignments.map((a: J) => <tr key={a.id}><td>{srv(a.scout)}</td><td>{srv(a.kind)}{a.filters?.pos || a.pos ? ` · ${t(a.filters?.pos || a.pos)}` : ""}</td>
            <td>{a.player_id ? <PlayerLink id={a.player_id} name={a.target} /> : a.kind === "region" ? country(a.target) : srv(a.target) || "–"}</td>
            <td>{a.done ? t("finished") : a.weeks ? t("week {n} of {total}", { n: a.week, total: a.weeks }) : t("week {n}", { n: a.week })}</td><td>{a.found}</td>
            <td>{!a.done && <button onClick={() => run("/api/director/scouting/cancel", { id: a.id })}>{t("Call off")}</button>}</td></tr>)}
        </tbody></table></div>
      </>}
      {tab === "Studied players" && <Studied total={x.studied_total} cash={x.money} tick={`${tick}.${n}`} />}
      {tab === "Scouts" && <div className="wide-table"><table className="data"><thead><tr><th>{t("Name")}</th><th>{t("Skill")}</th><th>{t("Knows")}</th><th>{t("Speciality")}</th><th>{t("Judging potential")}</th><th>{t("Capacity a week")}</th><th>{t("Tasks")}</th></tr></thead><tbody>
        {x.scouts.map((s: J) => <tr key={s.id}><td>{srv(s.name)}</td><td>{srv(s.skill)}</td><td>{s.countries.map((c: string) => country(c)).join(", ")}</td>
          <td>{[s.position ? t(s.position) : "", s.ages ? srv(s.ages) : ""].filter(Boolean).join(" · ") || "–"}</td><td>{srv(s.potential_skill)}</td><td>{s.capacity}</td><td>{s.busy}</td></tr>)}
      </tbody></table><p className="muted small">{t("More scouts: hire them on the Staff page.")}</p></div>}
      {tab === "Network" && <Card title={t("Where the club has eyes")}>
        <p className="muted small">{t("Built from your players, your staff, past signings and watched players. Known football is judged more accurately.")}</p>
        <Facts items={x.network.map((a: J) => [country(a.country), t(COVER[a.strength] ?? a.strength)])} />
      </Card>}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------------------ squad outlook
const POLICIES: [string, string][] = [["balanced", N_("Balanced")], ["youth", N_("Youth development")], ["trade", N_("Buy young to sell")], ["win_now", N_("Win now")],
  ["moneyball", N_("Moneyball")], ["local", N_("Local players first")], ["recovery", N_("Financial recovery")], ["international", N_("International expansion")]];

export function OutlookPage() {
  const { status, tick } = useWorld();
  const [n, setN] = useState(0);
  const [season, setSeason] = useState(0);
  const d = useApi<J>("/api/director/plan/outlook", undefined, [tick, n]);
  const { run, note } = useAction(() => setN((x) => x + 1));
  if (status?.career && !status.career.club) return <NoClub />;
  if (!d.data) return <Loading error={d.error} loading />;
  const x = d.data;
  const chosen: J = x.policy;
  const toggle = (k: string) => {
    const next: J = k === "balanced" ? {} : { ...chosen };
    if (k !== "balanced") { delete next.balanced; if (next[k]) delete next[k]; else next[k] = 1; }
    run("/api/director/plan/policy", { policy: next });
  };
  return (
    <div>
      <div className="page-head"><h1>{t("Squad outlook")}</h1><div className="toolbar"><Link to="/director/squad"><button>{t("Squad planner")}</button></Link></div></div>
      {note}
      <Card title={t("Transfer policy")}>
        <div className="toolbar">{POLICIES.map(([k, l]) => <button key={k} className={chosen[k] ? "primary" : ""} aria-pressed={!!chosen[k]} onClick={() => toggle(k)}>{t(l)}</button>)}</div>
        <p className="muted small">{t("The policy steers whom your scouts look at first and appears in reports. It forbids nothing. Several can be mixed.")}</p>
      </Card>
      <div className="wide-table"><table className="data"><thead><tr><th>{t("Season")}</th><th>{t("Under contract")}</th>{POS.map((p) => <th key={p}>{t(p)}</th>)}<th>{t("Wages committed")}</th><th>{t("Wages freed")}</th><th>{t("Aged 31+")}</th><th>{t("Foreigners")}</th><th>{t("Homegrown")}</th></tr></thead><tbody>
        {x.seasons.map((s: J) => <tr key={s.season}><td>{s.season}</td><td>{s.players}</td>{POS.map((p) => <td key={p} className={s.depth[p] < x.want[p] ? "loss" : ""}>{s.depth[p]} / {x.want[p]}</td>)}
          <td className="num">{money(s.wages)}</td><td className="num">{money(s.freed_wages)}</td><td>{s.ageing}</td><td>{s.foreigners}</td><td>{s.homegrown}{s.homegrown_unknown ? ` (+${s.homegrown_unknown}?)` : ""}</td></tr>)}
      </tbody></table></div>
      {x.incoming.length > 0 && <Card title={t("Deals in talks")}><Facts items={x.incoming.map((p: J) => [t(p.position), <PlayerLink id={p.id} name={p.name} />])} /></Card>}
      <Tabs tabs={x.seasons.map((s: J) => s.season)} active={x.seasons[season].season} onChange={(v) => setSeason(x.seasons.findIndex((s: J) => s.season === v))} />
      <div className="wide-table"><table className="data"><thead><tr><th>{t("Pos.")}</th><th>{t("Name")}</th><th>{t("Age")}</th><th>{t("Estimated level")}</th><th>{t("Contract until")}</th><th>{t("Wage")}</th><th>{t("Notes")}</th></tr></thead><tbody>
        {x.players.map((p: J) => { const s = p.seasons[season]; return (
          <tr key={p.id} className={s.under_contract ? "" : "gone"}><td>{t(p.position)}</td><td><PlayerLink id={p.id} name={p.name} /></td><td>{s.age}</td>
            <td><RangeBar value={s.level} /></td><td>{s.under_contract ? (p.contract_end ? date(p.contract_end) : "–") : t("contract over")}</td><td className="num">{money(p.wage)}</td>
            <td>{p.tags.map((g: string) => <span key={g} className="chip">{srv(g)}</span>)}{p.fit && <span className="chip">{srv(p.fit)}</span>}</td></tr>); })}
      </tbody></table></div>
      <p className="muted small">{t("Projections assume no new signings or renewals. Future level is a range, not a promise.")}</p>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------------------ academy
export function AcademyPage() {
  const { status, tick } = useWorld();
  const [n, setN] = useState(0);
  const [tab, setTab] = useState("Youngsters");
  const d = useApi<J>("/api/director/academy", undefined, [tick, n]);
  const { run, note } = useAction(() => setN((x) => x + 1));
  if (status?.career && !status.career.club) return <NoClub />;
  if (!d.data) return <Loading error={d.error} loading />;
  const x = d.data, h = x.history;
  return (
    <div>
      <div className="page-head"><h1>{t("Academy")}</h1></div>
      {note}
      <Facts items={Object.entries(x.groups).map(([k, v]) => [srv(k), v as number])} />
      <Tabs tabs={[N_("Youngsters"), N_("Academy record")]} active={tab} onChange={setTab} />
      {tab === "Youngsters" && <div className="wide-table"><table className="data"><thead><tr><th>{t("Name")}</th><th>{t("Pos.")}</th><th>{t("Age")}</th><th>{t("Level")}</th><th>{t("Potential")}</th><th>{t("Minutes")}</th><th>{t("Contract until")}</th><th>{t("Staff view")}</th><th>{t("Development plan")}</th></tr></thead><tbody>
        {x.players.length === 0 && <tr><td colSpan={9} className="empty">{t("No young players at the club.")}</td></tr>}
        {x.players.map((p: J) => <tr key={p.id}><td><PlayerLink id={p.id} name={p.name} /> <span className="chip">{srv(p.group)}</span></td><td>{t(p.position)}</td><td>{p.age}</td>
          <td><RangeBar value={p.level} /></td><td><RangeBar value={p.potential} /></td><td className="num">{p.minutes}</td><td>{p.contract_end ? date(p.contract_end) : "–"}</td>
          <td>{srv(p.readiness)}<div className="muted small">{srv(p.advice)}</div></td>
          <td><select value={p.plan?.role ?? ""} aria-label={t("Development plan")} onChange={(e) => run("/api/director/academy/plan", { player_id: p.id, role: e.target.value, minutes: e.target.value === "first team" ? 1800 : e.target.value === "rotation" ? 900 : 450 })}>
            <option value="">–</option>{x.roles.map((r: string) => <option key={r} value={r}>{srv(r)}</option>)}</select>
            {p.plan && <div className="muted small">{t("Review on {date}", { date: date(p.plan.review) })}</div>}</td></tr>)}
      </tbody></table></div>}
      {tab === "Academy record" && <>
        <Facts items={[[t("Produced"), h.graduates], [t("Played for the first team"), h.first_team], [t("Sold"), h.sold], [t("Income from sales"), money(h.income)], [t("National team players"), h.internationals]]} />
        <div className="wide-table"><table className="data"><thead><tr><th>{t("Name")}</th><th>{t("Club")}</th><th>{t("Minutes for us")}</th><th>{t("Sold for")}</th></tr></thead><tbody>
          {h.players.length === 0 && <tr><td colSpan={4} className="empty">{t("No graduate has played or been sold yet.")}</td></tr>}
          {h.players.map((p: J) => <tr key={p.id}><td><PlayerLink id={p.id} name={p.name} /></td><td>{p.club ?? t("free agent")}</td><td className="num">{p.minutes}</td><td className="num">{p.sold_for ? money(p.sold_for) : "–"}</td></tr>)}
        </tbody></table></div>
      </>}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------------------ owner
const TOPIC: Record<string, string> = { "lower expectations": N_("Lower expectations"), "youth project": N_("Propose a youth project"),
  "long-term plan": N_("Ask for time to build"), "sell to fund": N_("Reinvest money from sales"), "coach change": N_("Ask to change the head coach") };

function goalValue(kind: string, v: number): string {
  if (kind === "cut wages" || kind === "squad value" || kind === "transfer balance") return money(v);
  if (kind === "youth minutes") return `${Math.round(v * 100)}%`;
  if (kind === "continental football") return v ? t("Yes") : t("No");
  return v ? String(v) : "–";
}

function Review({ r }: { r: J }) {
  return (
    <Card title={t("Season review: {club}, {date}", { club: r.club, date: date(r.date) })}>
      <Facts items={[[t("Place"), r.place ? `${r.place} / ${r.clubs}` : "–"], [t("Season before"), r.last_place || "–"], [t("Expected"), r.expected_place || "–"],
        [t("Youth minutes"), `${Math.round(r.youth_share * 100)}%`], [t("Transfer balance"), money(r.transfer_balance)], [t("Squad value"), money(r.squad_value)],
        [t("Owner"), srv(r.owner)], [t("Results are"), srv(r.coach_results_share)]]} />
      <div className="grid2">
        <div><h3>{t("Your work")}</h3>{Object.entries(r.areas).map(([k, v]) => <div className="area" key={k}><span>{srv(k)}</span><Meter value={v as number} max={100} /><b>{v as number}</b></div>)}</div>
        <div><h3>{t("Objectives")}</h3><ul>{r.goals.map((g: J) => <li key={g.kind}>{g.met ? "✓" : "✗"} {srv(g.kind)}: {goalValue(g.kind, g.now)} / {goalValue(g.kind, g.target)}</li>)}</ul>
          {r.best.length > 0 && <><h3>{t("Best players")}</h3><ul>{r.best.map((p: J) => <li key={p.id}><PlayerLink id={p.id} name={p.name} /> — {p.rating}</li>)}</ul></>}
          {r.signings.length > 0 && <><h3>{t("Signings")}</h3><ul>{r.signings.map((p: J) => <li key={p.id}><PlayerLink id={p.id} name={p.name} /> — {money(p.fee)}, {srv(p.verdict)}</li>)}</ul></>}</div>
      </div>
      {r.advice.length > 0 && <p>{t("Advice")}: {r.advice.map((a: string) => srv(a)).join("; ")}.</p>}
      <p className="muted">{t("Next")}: {r.tasks.map((a: string) => srv(a)).join("; ")}.</p>
    </Card>
  );
}

export function OwnerPage() {
  const { status, tick } = useWorld();
  const [n, setN] = useState(0);
  const d = useApi<J>("/api/director/goals", undefined, [tick, n]);
  const { run, note } = useAction(() => setN((x) => x + 1));
  if (status?.career && !status.career.club) return <NoClub />;
  if (!d.data) return <Loading error={d.error} loading />;
  const x = d.data;
  return (
    <div>
      <div className="page-head"><h1>{t("Owner and objectives")}</h1><div className="toolbar"><Link to="/director/people"><button>{t("Budgets")}</button></Link></div></div>
      {note}
      <div className="wide-table"><table className="data"><thead><tr><th>{t("Objective")}</th><th>{t("Target")}</th><th>{t("Now")}</th><th>{t("Weight")}</th><th>{t("Seasons left")}</th></tr></thead><tbody>
        {x.objectives.map((o: J) => <tr key={o.kind}><td>{o.met ? "✓ " : ""}{srv(o.kind)}</td><td>{goalValue(o.kind, o.target)}</td><td>{goalValue(o.kind, o.now)}</td><td>{srv(o.importance)}</td><td>{o.seasons_left}</td></tr>)}
      </tbody></table></div>
      <Card title={t("Raise a subject with the owner")}>
        <div className="toolbar">{x.topics.map((k: string) => <button key={k} onClick={() => run("/api/director/goals/discuss", { topic: k })}>{t(TOPIC[k] ?? k)}</button>)}</div>
        {x.talks.length > 0 && <ul>{x.talks.slice(0, 8).map((y: J, i: number) => <li key={i}>{date(y.date)} — {srv(y.topic)}: {srv(y.answer)}{y.effect ? `, ${srv(y.effect)}` : ""}</li>)}</ul>}
      </Card>
      {x.reviews.length === 0 ? <p className="muted">{t("The first season review comes when your club's season ends.")}</p> : x.reviews.map((r: J) => <Review key={`${r.club_id}-${r.season}`} r={r} />)}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------------------ tasks, news, career
const TASK: Record<string, string> = { "negotiations waiting for you": N_("Negotiations waiting for you"), "contracts ending within six months": N_("Contracts ending within six months"),
  "loaned players who hardly play": N_("Loaned players who hardly play"), "development plans to review": N_("Development plans to review"),
  "scouts without a task": N_("Scouts without a task"), "promises falling due": N_("Promises falling due"), "owner objectives not met yet": N_("Owner objectives not met yet") };

export function LifePage() {
  const { tick } = useWorld();
  const [n, setN] = useState(0);
  const [tab, setTab] = useState("To do");
  const d = useApi<J>("/api/director/life", undefined, [tick, n]);
  const { run, note } = useAction(() => setN((x) => x + 1));
  if (!d.data) return <Loading error={d.error} loading />;
  const x = d.data;
  return (
    <div>
      <div className="page-head"><h1>{t("Your career")}</h1></div>
      {note}
      <Tabs tabs={[N_("To do"), N_("Your news"), N_("Record")]} active={tab} onChange={setTab} />
      {tab === "To do" && <Card title={t("What needs you")}>
        {x.tasks.length === 0 ? <p className="muted">{t("Nothing is waiting for you.")}</p> :
          <ul className="tasks">{x.tasks.map((k: J) => <li key={k.kind}><Link to={k.link}>{t(TASK[k.kind] ?? k.kind)}</Link> <b>{k.count}</b>{k.urgent && <span className="chip warn">{t("urgent")}</span>}</li>)}</ul>}
      </Card>}
      {tab === "Your news" && <Card title={t("News about your people")} right={<select aria-label={t("Which news")} value={x.news.level} onChange={(e) => run("/api/director/news-level", { level: e.target.value })}>
        <option value="all">{t("All of it")}</option><option value="important">{t("Important only")}</option><option value="off">{t("Off")}</option></select>}>
        {x.news.rows.length === 0 ? <p className="muted">{t("No news yet.")}</p> : <ul>{x.news.rows.map((r: J, i: number) => {
          const to = r.player_id ? linkTo({ type: "person", id: r.player_id }) : linkTo({ type: "club", id: r.club_id });
          return <li key={i}>{date(r.date)} — {to ? <Link to={to}>{srv(r.text)}</Link> : srv(r.text)} <span className="chip">{srv(r.why)}</span></li>; })}</ul>}
      </Card>}
      {tab === "Record" && <><p>{t("Reputation")}: {srv(x.career.reputation)}</p>
        <div className="wide-table"><table className="data"><thead><tr><th>{t("Club")}</th><th>{t("From")}</th><th>{t("To")}</th><th>{t("Why you left")}</th><th>{t("Seasons")}</th><th>{t("In / out")}</th><th>{t("Spent")}</th><th>{t("Income")}</th><th>{t("Objectives met")}</th><th>{t("Best signing")}</th></tr></thead><tbody>
          {x.career.spells.map((s: J, i: number) => <tr key={i}><td><Link to={`/club/${s.club_id}`}>{s.club}</Link></td><td>{date(s.from)}</td><td>{s.to ? date(s.to) : t("now")}</td><td>{s.left ? srv(s.left) : "–"}</td><td>{s.seasons}</td>
            <td>{s.bought} / {s.sold}</td><td className="num">{money(s.spent)}</td><td className="num">{money(s.income)}</td><td>{s.goals ? `${s.goals_met} / ${s.goals}` : "–"}</td><td>{s.best_signing ? <PlayerLink id={s.best_signing.id} name={s.best_signing.name} /> : "–"}</td></tr>)}
        </tbody></table></div></>}
    </div>
  );
}
