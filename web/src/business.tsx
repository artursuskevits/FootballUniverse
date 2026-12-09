import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { J, useApi } from "./api";
import { AssocLink, Card, ClubLink, Col, CompLink, Facts, fmt, Loading, PageHeader, PlayerLink, Rating, ServerTable, Tabs, useTable, useWorld } from "./ui";

export const money = (n: number | null | undefined) => {
  if (n === null || n === undefined) return "–";
  const a = Math.abs(n), s = n < 0 ? "−" : "";
  return a >= 1e9 ? `${s}€${+(a / 1e9).toFixed(1)}bn` : a >= 1e6 ? `${s}€${+(a / 1e6).toFixed(1)}m` : a >= 1e3 ? `${s}€${Math.round(a / 1e3)}k` : `${s}€${a}`;
};

/** Horizontal bars: one row per period, up to two series on one scale; the value is always printed beside the bar. */
function Bars({ rows, series, format }: { rows: J[]; series: { key: string; label: string; token: string }[]; format: (n: number) => string }) {
  const max = Math.max(1, ...rows.flatMap((r) => series.map((s) => r[s.key] ?? 0)));
  return (
    <div>
      {series.length > 1 && <div className="toolbar small">{series.map((s) => <span className="chip" key={s.key}><i className="bar-key" style={{ background: `var(${s.token})` }} />{s.label}</span>)}</div>}
      <table className="data"><tbody>{rows.map((r) => (
        <tr key={r.label}><td className="bar-label">{r.label}</td><td>{series.map((s) => (
          <div className="bar-row" key={s.key} title={`${s.label}: ${format(r[s.key])}`}>
            <span className="bar-track"><i style={{ width: `${(100 * Math.max(0, r[s.key])) / max}%`, background: `var(${s.token})` }} /></span>
            <span className="bar-value">{format(r[s.key])}</span>
          </div>))}</td></tr>))}</tbody></table>
    </div>
  );
}

const Lines = ({ title, rows, total }: { title: string; rows: J[]; total: number }) => (
  <Card title={title} right={<b>{money(total)}</b>}>
    <table className="data"><tbody>{rows.map((l) => <tr key={l.name}><td>{l.name}</td><td style={{ textAlign: "right" }}>{money(l.amount)}</td></tr>)}</tbody></table>
  </Card>
);

export function ClubFinanceView({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data: f, error } = useApi(`/api/clubs/${id}/finance`, undefined, [tick]);
  const [season, setSeason] = useState<number | null>(null);
  if (!f) return <Loading error={error} loading />;
  if (!f.available) return <div className="notice">{f.note}</div>;
  const year = f.years.find((y: J) => y.season === season) ?? f.years[0];
  return (
    <div>
      <p className="muted small">{f.note} Budgets are outside estimates.</p>
      <Facts items={[["Cash", money(f.cash)], ["Debt", money(f.debt)], ["Position", f.status], ["Expected yearly income (est.)", money(f.expected_income)],
        ["Wage budget (est.)", money(f.wage_budget_estimate)], ["Transfer budget (est.)", money(f.transfer_budget_estimate)]]} />
      {!year ? <div className="notice">No money has moved yet.</div> : <>
        <Card title="Income and expenses by financial year">
          <Bars rows={[...f.years].reverse()} format={money} series={[{ key: "income", label: "Income", token: "--accent" }, { key: "expenses", label: "Expenses", token: "--warn" }]} />
        </Card>
        <div className="toolbar">{f.years.map((y: J) => <button key={y.season} className={y.season === year.season ? "on" : ""} onClick={() => setSeason(y.season)}>{y.label}</button>)}
          <span className="muted small">Result {money(year.result)}</span></div>
        <div className="grid2"><Lines title={`Income ${year.label}`} rows={year.income_lines} total={year.income} />
          <Lines title={`Expenses ${year.label}`} rows={year.expense_lines} total={year.expenses} /></div>
      </>}
      <div className="grid2">
        <Card title="Infrastructure">
          <Facts items={[["Stadium capacity", fmt(f.stadium_capacity)], ["Average attendance", fmt(f.average_attendance)], ["Ticket price", money(f.ticket_price)],
            ...Object.entries(f.facilities).map(([k, v]) => [`${k} (1–20)`, v as number] as [string, any])]} />
          {f.projects.length === 0 ? <div className="muted">No building projects.</div> :
            <table className="data"><thead><tr><th>Project</th><th>Started</th><th>Due</th><th>Cost</th><th>State</th></tr></thead>
              <tbody>{f.projects.map((p: J, i: number) => <tr key={i}><td>{p.kind}</td><td>{p.start}</td><td>{p.due}</td><td>{money(p.cost)}</td><td>{p.done ? "complete" : "in progress"}</td></tr>)}</tbody></table>}
        </Card>
        <Card title="Ownership and strategy">
          <table className="data"><thead><tr><th>Owner since</th><th>Until</th><th>Stated approach</th></tr></thead>
            <tbody>{f.owners.map((o: J, i: number) => <tr key={i}><td>{o.since}</td><td>{o.until ?? "present"}</td><td>{o.approach}</td></tr>)}</tbody></table>
          <p className="muted small">Owners are synthetic.</p>
        </Card>
      </div>
    </div>
  );
}

function TransferRows({ rows, person = true }: { rows: J[]; person?: boolean }) {
  if (!rows.length) return <div className="muted">No transfers recorded.</div>;
  return (
    <table className="data"><thead><tr><th>Date</th>{person && <th>Player</th>}<th>From</th><th>To</th><th>Type</th><th style={{ textAlign: "right" }}>Fee (simulated)</th></tr></thead>
      <tbody>{rows.map((t) => <tr key={t.id}><td className="muted">{t.date}</td>{person && <td><PlayerLink id={t.person_id} name={t.person} /></td>}
        <td><ClubLink id={t.from_id} name={t.from} /></td><td><ClubLink id={t.to_id} name={t.to} /></td><td>{t.kind}</td><td style={{ textAlign: "right" }}>{money(t.fee)}</td></tr>)}</tbody></table>
  );
}

export function ClubContractsView({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data, error } = useApi(`/api/clubs/${id}/contracts`, undefined, [tick]);
  if (!data) return <Loading error={error} loading />;
  return (
    <Card title="Contracts" right={<span className="muted small">{data.note}</span>}>
      {!data.rows.length ? <div className="muted">No contracts yet: they are drawn up when the simulation advances.</div> :
        <table className="data"><thead><tr><th>Name</th><th>Age</th><th>Type</th><th>Squad role</th><th>Start</th><th>Ends</th><th>Wage a year (est.)</th><th>Note</th></tr></thead>
          <tbody>{data.rows.map((c: J) => <tr key={`${c.person_id}-${c.start}`}><td><PlayerLink id={c.person_id} name={c.person} /></td><td>{c.age}</td><td>{c.type}</td><td>{c.role}</td>
            <td>{c.start}</td><td>{c.end}</td><td>{money(c.wage_estimate)}</td><td className="muted">{c.on_loan_at ? `on loan at ${c.on_loan_at}` : c.state === "current" ? "" : c.state}</td></tr>)}</tbody></table>}
    </Card>
  );
}

export function ClubTransfersView({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data, error } = useApi(`/api/clubs/${id}/transfers`, undefined, [tick]);
  if (!data) return <Loading error={error} loading />;
  return <Card title="Transfer history"><TransferRows rows={data.rows} /></Card>;
}

export function PersonBusiness({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data } = useApi(`/api/persons/${id}/business`, undefined, [tick]);
  if (!data || (!data.contracts.length && !data.transfers.length)) return null;
  return (
    <>
      <Card title="Contracts" right={<span className="muted small">{data.market_value ? `Estimated market value ${money(data.market_value)}` : ""}</span>}>
        {data.loan_from_id && <p className="small">On loan from <ClubLink id={data.loan_from_id} name={data.loan_from} />.</p>}
        <table className="data"><thead><tr><th>Club</th><th>Type</th><th>Start</th><th>End</th><th>Wage a year (est.)</th><th>State</th></tr></thead>
          <tbody>{data.contracts.map((c: J, i: number) => <tr key={i}><td><ClubLink id={c.club_id} name={c.club} /></td><td>{c.type}</td><td>{c.start}</td><td>{c.end}</td>
            <td>{money(c.wage_estimate)}</td><td title={c.origin}>{c.state}</td></tr>)}</tbody></table>
      </Card>
      <Card title="Transfer history"><TransferRows rows={data.transfers} person={false} /></Card>
    </>
  );
}

const lineCols: Col[] = [
  { key: "name", label: "Name", render: (r) => <PlayerLink id={r.id} name={r.name} /> },
  { key: "position", label: "Pos" }, { key: "age", label: "Age", align: "right" },
  { key: "nation", label: "Nationality", render: (r) => <AssocLink id={r.nation_id} name={r.nation} /> },
  { key: "perceived", label: "Rating", align: "right", render: (r) => <Rating value={r.perceived} /> },
];

export function TransferCentre() {
  const [tab, setTab] = useState("Transfers");
  const [kind, setKind] = useState("");
  const [sort, setSort] = useState("date");
  const [position, setPosition] = useState("");
  const [months, setMonths] = useState(6);
  const t = useTable();
  const change = (f: () => void) => { f(); t.reset(); };
  return (
    <div>
      <PageHeader title="Transfer centre" crumbs={[{ label: "Transfer centre" }]} tile={false} />
      <Tabs tabs={["Transfers", "Free agents", "Expiring contracts"]} active={tab} onChange={(x) => change(() => setTab(x))} />
      {tab === "Transfers" && <>
        <div className="toolbar filters">
          <select value={kind} onChange={(e) => change(() => setKind(e.target.value))} aria-label="Type"><option value="">All types</option>
            {["transfer", "loan", "free transfer", "pre-contract", "loan return", "swap"].map((k) => <option key={k}>{k}</option>)}</select>
          <select value={sort} onChange={(e) => change(() => setSort(e.target.value))} aria-label="Order"><option value="date">Latest first</option><option value="fee">Highest fee first</option></select>
          <span className="muted small">Completed moves only; talks in progress are private. Fees are simulated.</span>
        </div>
        <ServerTable url="/api/transfers" params={{ kind, sort }} page={t.page} onPage={t.setPage} empty="No transfers yet: advance the simulation into a transfer window."
          columns={[
            { key: "date", label: "Date" }, { key: "person", label: "Player", render: (r) => <PlayerLink id={r.person_id} name={r.person} /> },
            { key: "from", label: "From", render: (r) => <ClubLink id={r.from_id} name={r.from} /> },
            { key: "to", label: "To", render: (r) => <ClubLink id={r.to_id} name={r.to} /> },
            { key: "kind", label: "Type" }, { key: "fee", label: "Fee", align: "right", render: (r) => money(r.fee) },
          ]} />
      </>}
      {tab === "Free agents" && <>
        <div className="toolbar filters"><select value={position} onChange={(e) => change(() => setPosition(e.target.value))} aria-label="Position"><option value="">All positions</option>
          {["GK", "DEF", "MID", "FWD"].map((p) => <option key={p}>{p}</option>)}</select></div>
        <ServerTable url="/api/free-agents" params={{ position }} page={t.page} onPage={t.setPage} columns={[...lineCols, { key: "since", label: "Without a club since" }]} />
      </>}
      {tab === "Expiring contracts" && <>
        <div className="toolbar filters"><select value={months} onChange={(e) => change(() => setMonths(Number(e.target.value)))} aria-label="Window">
          {[3, 6, 12].map((m) => <option key={m} value={m}>Ending within {m} months</option>)}</select></div>
        <ServerTable url="/api/expiring-contracts" params={{ months }} page={t.page} onPage={t.setPage}
          columns={[...lineCols, { key: "club", label: "Club", render: (r) => <ClubLink id={r.club_id} name={r.club} /> }, { key: "ends", label: "Contract ends" }]} />
      </>}
    </div>
  );
}

export function EconomyPage() {
  const { tick } = useWorld();
  const { data, error } = useApi("/api/economy", undefined, [tick]);
  if (!data) return <Loading error={error} loading />;
  return (
    <div>
      <PageHeader title="Football economies" crumbs={[{ label: "Economy" }]} tile={false} />
      <p className="muted small">{data.note}</p>
      {!data.rows.length ? <div className="notice">Economies are set up when the simulation advances.</div> :
        <table className="data"><thead><tr><th>Country</th><th>Population (m)</th><th>Income per head</th><th>Football interest</th><th>League reputation</th><th>Domestic football market</th></tr></thead>
          <tbody>{data.rows.map((r: J) => <tr key={r.id}><td><Link to={`/economy/${r.id}`}>{r.name}</Link></td><td>{r.population_m}</td><td>{money(r.income_per_head)}</td>
            <td>{r.interest}</td><td>{r.league_reputation}</td><td>{money(r.football_market)}</td></tr>)}</tbody></table>}
    </div>
  );
}

export function CountryEconomyPage() {
  const { id } = useParams();
  const { tick } = useWorld();
  const { data: c, error } = useApi(`/api/economy/${id}`, undefined, [tick]);
  if (!c) return <Loading error={error} loading />;
  const years = c.years.map((y: J) => ({ ...y, label: String(y.year) }));
  return (
    <div>
      <PageHeader title={`${c.name}: football economy`} crumbs={[{ label: "Economy", to: "/economy" }, { label: c.name }]} chips={<AssocLink id={c.id} name={c.name} />} />
      <Facts items={[["Population (m)", c.now.population.toFixed(1)], ["Income per head", money(c.now.gdp)], ["Domestic football market", money(c.now.market)],
        ["League reputation", c.now.league_rep.toFixed(1)], ["Prize pool a season", money(c.prize_pool)]]} />
      <Card title="Domestic football market by year">
        {years.length < 2 ? <div className="muted">The history grows by one entry each simulated year.</div> :
          <Bars rows={years} format={money} series={[{ key: "market", label: "Market", token: "--accent" }]} />}
      </Card>
      <Card title="Leagues">
        <table className="data"><thead><tr><th>League</th><th>Tier</th><th>Reputation</th><th>Broadcasting</th><th>Sponsorship</th><th>Clubs' expected income</th><th>Average attendance</th></tr></thead>
          <tbody>{c.leagues.map((l: J) => <tr key={l.id}><td><CompLink id={l.id} name={l.name} /></td><td>{l.tier}</td><td>{l.reputation}</td><td>{money(l.broadcasting)}</td>
            <td>{money(l.sponsorship)}</td><td>{money(l.club_income)}</td><td>{fmt(l.average_attendance)}</td></tr>)}</tbody></table>
      </Card>
    </div>
  );
}

export function YouthPage() {
  const { tick } = useWorld();
  const { data, error } = useApi("/api/youth", undefined, [tick]);
  if (!data) return <Loading error={error} loading />;
  return (
    <div>
      <PageHeader title="Youth and reserve football" crumbs={[{ label: "Youth" }]} tile={false} />
      <p className="muted small">{data.note}</p>
      {!data.rows.length ? <div className="notice">Youth competitions are drawn up when the season starts.</div> :
        <table className="data"><thead><tr><th>Country</th><th>Competition</th></tr></thead>
          <tbody>{data.rows.map((r: J) => <tr key={r.id}><td>{r.country}</td><td><CompLink id={r.id} name={r.name} /></td></tr>)}</tbody></table>}
    </div>
  );
}

export function NewsList({ club = 0, size = 30 }: { club?: number; size?: number }) {
  const [category, setCategory] = useState("");
  const [page, setPage] = useState(1);
  const { tick } = useWorld();
  const { data, error } = useApi("/api/news", { club, size, page, category }, [tick]);
  if (!data) return <Loading error={error} loading />;
  const pages = Math.max(1, Math.ceil(data.total / size));
  return (
    <div>
      <div className="toolbar">{["", ...data.categories].map((c: string) => <button key={c} className={category === c ? "on" : ""} onClick={() => { setCategory(c); setPage(1); }}>{c || "all"}</button>)}</div>
      {!data.rows.length ? <div className="muted">Nothing has happened yet.</div> :
        <table className="data"><tbody>{data.rows.map((n: J) => <tr key={n.id}><td className="muted bar-label">{n.date}</td><td>{n.text}</td>
          <td className="small">{n.person_id && <PlayerLink id={n.person_id} name="player" />}{n.person_id && n.club_id && " · "}{n.club_id && <ClubLink id={n.club_id} name="club" />}
            {n.competition_id && <>{" · "}<CompLink id={n.competition_id} name="competition" /></>}</td></tr>)}</tbody></table>}
      <div className="pager"><span className="muted">{fmt(data.total)} items</span><span>
        <button disabled={page <= 1} onClick={() => setPage(page - 1)}>‹</button><span className="pageno">Page {page} / {fmt(pages)}</span>
        <button disabled={page >= pages} onClick={() => setPage(page + 1)}>›</button></span></div>
    </div>
  );
}

export function NewsPage() {
  return (
    <div>
      <PageHeader title="News" crumbs={[{ label: "News" }]} tile={false} />
      <NewsList />
    </div>
  );
}

/** Who runs the club: current staff, open posts, and every appointment and departure (public facts only). */
export function ClubManagementView({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data, error } = useApi(`/api/clubs/${id}/management`, undefined, [tick]);
  const { data: list } = useApi(`/api/clubs/${id}/squad-list`, undefined, [tick]);
  if (!data) return <Loading error={error} loading />;
  return (
    <>
      <p className="muted small">{data.note}</p>
      <div className="grid2">
        <Card title="Current staff">
          <table className="data"><thead><tr><th>Name</th><th>Role</th><th>Age</th><th>Standing</th><th>In post since</th></tr></thead>
            <tbody>{data.current.map((p: J) => <tr key={p.id}><td><PlayerLink id={p.id} name={p.name} /></td><td>{p.role}</td><td>{p.age}</td><td>{p.standing}</td><td>{p.since ?? "–"}</td></tr>)}</tbody></table>
          {data.vacancies.length > 0 && <p className="small">Open posts: {data.vacancies.join(", ")}.</p>}
        </Card>
        {list && <Card title="Registered squad list">
          <p className="small">{list.rule ? <>Rule status <b>{list.rule.status}</b>: {list.rule.list ? `at most ${list.rule.list.max} on the list` : "no list limit"}
            {list.rule.homegrown ? `, ${list.rule.homegrown.min} homegrown` : ""}{list.rule.foreigners ? `, ${list.rule.foreigners.max} foreign players` : ""}.</> : list.note}</p>
          <Facts items={[["On the list", fmt(list.listed)], ["Not registered", fmt(list.unlisted)]]} />
        </Card>}
      </div>
      <Card title="Appointments and departures">
        {!data.history.length ? <div className="muted">No history yet.</div> :
          <table className="data"><thead><tr><th>Name</th><th>Role</th><th>From</th><th>To</th><th>How it ended</th></tr></thead>
            <tbody>{data.history.map((h: J, i: number) => <tr key={i}><td><PlayerLink id={h.person_id} name={h.name} /></td><td>{h.role}</td><td>{h.from}</td><td>{h.to ?? "–"}</td><td>{h.ended}</td></tr>)}</tbody></table>}
      </Card>
    </>
  );
}

/** The posts held by a staff person, newest first. */
export function PersonCareer({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data } = useApi(`/api/persons/${id}/career`, undefined, [tick]);
  if (!data || !data.available || !data.posts.length) return null;
  return (
    <Card title="Career in management" right={<span className="chip">standing: {data.standing}{data.preferred_system ? ` · prefers ${data.preferred_system}` : ""}</span>}>
      <p className="muted small">{data.note}</p>
      <table className="data"><thead><tr><th>Club</th><th>Role</th><th>From</th><th>To</th><th>How it ended</th></tr></thead>
        <tbody>{data.posts.map((p: J, i: number) => <tr key={i}><td><ClubLink id={p.club_id} name={p.club} /></td><td>{p.role}</td><td>{p.from}</td><td>{p.to ?? "–"}</td><td>{p.ended}</td></tr>)}</tbody></table>
    </Card>
  );
}

/** Open posts and staff without a job. */
export function StaffMarket() {
  const { tick } = useWorld();
  const [role, setRole] = useState("");
  const { data, error } = useApi("/api/staff-market", { role, size: 40 }, [tick, role]);
  if (!data) return <Loading error={error} loading />;
  return (
    <div>
      <p className="muted small">{data.note}</p>
      <div className="toolbar"><select value={role} onChange={(e) => setRole(e.target.value)}><option value="">All roles</option><option>Manager</option><option>Director of football</option>
        <option>Assistant manager</option><option>Scout</option><option>Youth coach</option><option>Head of medical</option></select></div>
      <div className="grid2">
        <Card title="Vacancies" right={<span className="muted small">{fmt(data.vacancy_total)}</span>}>
          {!data.vacancies.length ? <div className="muted">No open posts.</div> :
            <table className="data"><tbody>{data.vacancies.slice(0, 40).map((v: J, i: number) => <tr key={i}><td><ClubLink id={v.club_id} name={v.club} /></td><td>{v.role}</td><td className="muted">{v.standing}</td></tr>)}</tbody></table>}
        </Card>
        <Card title="Looking for work" right={<span className="muted small">{fmt(data.seeking_total)}</span>}>
          {!data.seeking.length ? <div className="muted">Nobody.</div> :
            <table className="data"><tbody>{data.seeking.map((p: J) => <tr key={p.id}><td><PlayerLink id={p.id} name={p.name} /></td><td>{p.role}</td><td>{p.age}</td><td className="muted">{p.standing}</td></tr>)}</tbody></table>}
        </Card>
      </div>
    </div>
  );
}

/** The registration rules of an association, with their status; unknown rules are shown as unknown. */
export function RegistrationView({ aid }: { aid: number }) {
  const { tick } = useWorld();
  const { data, error } = useApi(`/api/associations/${aid}/registration`, undefined, [tick]);
  if (!data) return <Loading error={error} loading />;
  if (data.status === "UNKNOWN") return <div className="notice">{data.note}</div>;
  return (
    <div>
      <p className="small">Status <b>{data.status}</b>. Source: {data.source}. Checked: {data.checked}.</p>
      {data.rules.map((r: J, i: number) => (
        <Card key={i} title={`Division tier ${r.tiers.join(", ")} from ${r.from_season}`}>
          <Facts items={[["Squad list", r.list ? `${r.list.max ?? "no limit"} players${r.list.exempt_under_age ? `, under ${r.list.exempt_under_age} exempt` : ""}` : "not known / no limit"],
            ["Homegrown", r.homegrown ? `${r.homegrown.min}${r.homegrown.club_trained_min ? ` (${r.homegrown.club_trained_min} club-trained)` : ""}` : "none"],
            ["Foreign players", r.foreigners ? `at most ${r.foreigners.max}` : "no limit"], ["Work permit", r.permit ? `${r.permit.status} stand-in` : "not modelled"]]} />
          {r.permit && <p className="muted small">{r.permit.label}</p>}
        </Card>))}
    </div>
  );
}
