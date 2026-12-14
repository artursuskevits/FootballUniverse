import { srv, country } from "./i18n";
import { money } from "./i18n";
import { CountryHistoryCards } from "./world";
import { t, N_ } from "./i18n";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { J, useApi } from "./api";
import { AssocLink, Card, ClubLink, Col, CompLink, Facts, fmt, Loading, PageHeader, PlayerLink, Rating, ServerTable, Tabs, useTable, useWorld } from "./ui";

export { money };

/** Horizontal bars: one row per period, up to two series on one scale; the value is always printed beside the bar. */
function Bars({ rows, series, format }: { rows: J[]; series: { key: string; label: string; token: string }[]; format: (n: number) => string }) {
  const max = Math.max(1, ...rows.flatMap((r) => series.map((s) => r[s.key] ?? 0)));
  return (
    <div>
      {series.length > 1 && <div className="toolbar small">{series.map((s) => <span className="chip" key={s.key}><i className="bar-key" style={{ background: `var(${s.token})` }} />{s.label}</span>)}</div>}
      <table className="data"><tbody>{rows.map((r) => (
        <tr key={r.label}><td className="bar-label">{srv(r.label)}</td><td>{series.map((s) => (
          <div className="bar-row" key={s.key} title={`${s.label}: ${format(r[s.key])}`}>
            <span className="bar-track"><i style={{ width: `${(100 * Math.max(0, r[s.key])) / max}%`, background: `var(${s.token})` }} /></span>
            <span className="bar-value">{format(r[s.key])}</span>
          </div>))}</td></tr>))}</tbody></table>
    </div>
  );
}

const Lines = ({ title, rows, total }: { title: string; rows: J[]; total: number }) => (
  <Card title={title} right={<b>{money(total)}</b>}>
    <table className="data"><tbody>{rows.map((l) => <tr key={l.name}><td>{srv(l.name)}</td><td style={{ textAlign: "right" }}>{money(l.amount)}</td></tr>)}</tbody></table>
  </Card>
);

export function ClubFinanceView({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data: f, error } = useApi(`/api/clubs/${id}/finance`, undefined, [tick]);
  const [season, setSeason] = useState<number | null>(null);
  if (!f) return <Loading error={error} loading />;
  if (!f.available) return <div className="notice">{srv(f.note)}</div>;
  const year = f.years.find((y: J) => y.season === season) ?? f.years[0];
  return (
    <div>
      <p className="muted small">{srv(f.note)}{" "}{f.own_club ? t("This is your club: its budgets and contracts are exact.") : t("Budgets are outside estimates.")}</p>
      <Facts items={[[t("Cash"), money(f.cash)], [t("Debt"), money(f.debt)], [t("Position"), srv(f.status)], [t("Expected yearly income (est.)"), money(f.expected_income)],
        ...(f.budgets ? [[t("Wage budget"), money(f.budgets.wage)], [t("Transfer budget"), money(f.budgets.transfer)], [t("Wage bill a year"), money(f.wage_bill)]] as [string, any][]
          : [[t("Wage budget (est.)"), money(f.wage_budget_estimate)], [t("Transfer budget (est.)"), money(f.transfer_budget_estimate)], [t("Wage bill a year (est.)"), money(f.wage_bill)]] as [string, any][])]} />
      <div className="grid2">
        <Card title={t("Expected income by source")}>
          <Bars rows={f.forecast.map((x: J) => ({ label: x.name, amount: x.amount }))} format={money} series={[{ key: "amount", label: t("Income"), token: "--accent" }]} />
        </Card>
        <Card title={t("Obligations")}>
          <Facts items={[[t("Transfer instalments to pay"), money(f.obligations.to_pay)], [t("Transfer instalments to receive"), money(f.obligations.to_receive)],
            [t("Unpaid bills"), money(f.obligations.overdue)], [t("Debt"), money(f.debt)]]} />
        </Card>
      </div>
      {!year ? <div className="notice">{t("No money has moved yet.")}</div> : <>
        <Card title={t("Income and expenses by financial year")}>
          <Bars rows={[...f.years].reverse()} format={money} series={[{ key: "income", label: t("Income"), token: "--accent" }, { key: "expenses", label: t("Expenses"), token: "--warn" }]} />
        </Card>
        <Card title={t("Profit and cash flow by financial year")}>
          <table className="data"><thead><tr><th>{t("Year")}</th><th>{t("Operating income")}</th><th>{t("Operating costs")}</th><th>{t("Operating profit")}</th>
            <th>{t("Transfers, net")}</th><th>{t("Building")}</th><th>{t("Owner, loans, dividends")}</th><th>{t("Change in cash")}</th></tr></thead>
            <tbody>{f.years.map((y: J) => <tr key={y.season}><td>{y.label}</td><td>{money(y.operating_income)}</td><td>{money(y.operating_expenses)}</td><td>{money(y.operating_result)}</td>
              <td>{money(y.net_transfers)}</td><td>{money(y.investment)}</td><td>{money(y.financing)}</td><td><b>{money(y.result)}</b></td></tr>)}</tbody></table>
        </Card>
        <div className="toolbar">{f.years.map((y: J) => <button key={y.season} className={y.season === year.season ? "on" : ""} onClick={() => setSeason(y.season)}>{y.label}</button>)}
          <span className="muted small">{t("Result")}{" "}{money(year.result)}</span></div>
        <div className="grid2"><Lines title={t("Income {year}", { year: year.label })} rows={year.income_lines} total={year.income} />
          <Lines title={t("Expenses {year}", { year: year.label })} rows={year.expense_lines} total={year.expenses} /></div>
      </>}
      {f.model === 2 && <Card title={t("Sponsorship contracts")}>
        {!f.sponsors.length ? <div className="muted">{t("No sponsorship contracts.")}</div> :
          <table className="data"><thead><tr><th>{t("Contract")}</th><th>{f.own_club ? t("A year") : t("A year (est.)")}</th><th>{t("Until")}</th></tr></thead>
            <tbody>{f.sponsors.map((s: J, i: number) => <tr key={i}><td>{srv(s.kind)}</td><td>{money(s.yearly)}</td><td>{srv(s.until)}</td></tr>)}</tbody></table>}
        <p className="muted small">{t("Sponsors are synthetic.")}</p>
      </Card>}
      <Card title={t("Where this data comes from")}>
        <Facts items={[[t("World"), srv(f.data.origin)], [t("Squads as of"), f.data.squads_as_of ?? t("unknown")],
          [t("Divisions"), f.data.division_season ? `${f.data.division_season}: ${srv(f.data.division_note)}` : srv(f.data.division_note)]]} />
        {f.reported ? <p className="small">{t("Published revenue {amount} ({period}), {source}. The simulated figures start from it.", { amount: money(f.reported.revenue), period: f.reported.period, source: f.reported.source })}</p>
          : <p className="muted small">{t("No published accounts on file for this club: its income is an estimate of the model.")}</p>}
      </Card>
      <div className="grid2">
        <Card title={t("Stadium and infrastructure")}>
          <Facts items={[...(f.stadium_name ? [[t("Stadium"), f.stadium_name]] as [string, any][] : []), [t("Stadium capacity"), fmt(f.stadium_capacity)], [t("Average attendance"), fmt(f.average_attendance)], [t("Ticket price"), money(f.ticket_price)],
            ...Object.entries(f.facilities).map(([k, v]) => [`${srv(k)} (1–20)`, v as number] as [string, any])]} />
          {f.projects.length === 0 ? <div className="muted">{t("No building projects.")}</div> :
            <table className="data"><thead><tr><th>{t("Project")}</th><th>{t("Started")}</th><th>{t("Due")}</th><th>{t("Cost")}</th><th>{t("State")}</th></tr></thead>
              <tbody>{f.projects.map((p: J, i: number) => <tr key={i}><td>{srv(p.kind)}</td><td>{srv(p.start)}</td><td>{srv(p.due)}</td><td>{money(p.cost)}</td><td>{p.done ? t("complete") : t("in progress")}</td></tr>)}</tbody></table>}
        </Card>
        <Card title={t("Ownership and strategy")}>
          <table className="data"><thead><tr><th>{t("Owner since")}</th><th>{t("Until")}</th><th>{t("Stated approach")}</th></tr></thead>
            <tbody>{f.owners.map((o: J, i: number) => <tr key={i}><td>{srv(o.since)}</td><td>{srv(o.until ?? t("present"))}</td><td>{srv(o.approach)}</td></tr>)}</tbody></table>
          <p className="muted small">{t("Owners are synthetic.")}</p>
        </Card>
      </div>
    </div>
  );
}

function TransferRows({ rows, person = true }: { rows: J[]; person?: boolean }) {
  if (!rows.length) return <div className="muted">{t("No transfers recorded.")}</div>;
  return (
    <table className="data"><thead><tr><th>{t("Date")}</th>{person && <th>{t("Player")}</th>}<th>{t("From")}</th><th>{t("To")}</th><th>{t("Type")}</th><th style={{ textAlign: "right" }}>{t("Fee (simulated)")}</th></tr></thead>
      <tbody>{rows.map((tt) => <tr key={tt.id}><td className="muted">{srv(tt.date)}</td>{person && <td><PlayerLink id={tt.person_id} name={tt.person} /></td>}
        <td><ClubLink id={tt.from_id} name={tt.from} /></td><td><ClubLink id={tt.to_id} name={tt.to} /></td><td>{srv(tt.kind)}</td><td style={{ textAlign: "right" }}>{money(tt.fee)}</td></tr>)}</tbody></table>
  );
}

export function ClubContractsView({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data, error } = useApi(`/api/clubs/${id}/contracts`, undefined, [tick]);
  if (!data) return <Loading error={error} loading />;
  return (
    <Card title={t("Contracts")} right={<span className="muted small">{srv(data.note)}</span>}>
      {!data.rows.length ? <div className="muted">{t("No contracts yet: they are drawn up when the simulation advances.")}</div> :
        <table className="data"><thead><tr><th>{t("Name")}</th><th>{t("Age")}</th><th>{t("Type")}</th><th>{t("Squad role")}</th><th>{t("Start")}</th><th>{t("Ends")}</th><th>{t("Wage a year (est.)")}</th><th>{t("Note")}</th></tr></thead>
          <tbody>{data.rows.map((c: J) => <tr key={`${c.person_id}-${c.start}`}><td><PlayerLink id={c.person_id} name={c.person} /></td><td>{c.age}</td><td>{srv(c.type)}</td><td>{srv(c.role)}</td>
            <td>{srv(c.start)}</td><td>{srv(c.end)}</td><td>{money(c.wage_estimate)}</td><td className="muted">{c.on_loan_at ? `on loan at ${c.on_loan_at}` : c.state === "current" ? "" : c.state}</td></tr>)}</tbody></table>}
    </Card>
  );
}

export function ClubTransfersView({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data, error } = useApi(`/api/clubs/${id}/transfers`, undefined, [tick]);
  if (!data) return <Loading error={error} loading />;
  return <Card title={t("Transfer history")}><TransferRows rows={data.rows} /></Card>;
}

export function PersonBusiness({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data } = useApi(`/api/persons/${id}/business`, undefined, [tick]);
  if (!data || (!data.contracts.length && !data.transfers.length)) return null;
  return (
    <>
      <Card title={t("Contracts")} right={<span className="muted small">{data.market_value ? t("Estimated market value {value}", { value: money(data.market_value) }) : ""}</span>}>
        {data.loan_from_id && <p className="small">{t("On loan from")}{" "}<ClubLink id={data.loan_from_id} name={data.loan_from} />.</p>}
        <table className="data"><thead><tr><th>{t("Club")}</th><th>{t("Type")}</th><th>{t("Start")}</th><th>{t("End")}</th><th>{t("Wage a year (est.)")}</th><th>{t("State")}</th></tr></thead>
          <tbody>{data.contracts.map((c: J, i: number) => <tr key={i}><td><ClubLink id={c.club_id} name={c.club} /></td><td>{srv(c.type)}</td><td>{srv(c.start)}</td><td>{srv(c.end)}</td>
            <td>{money(c.wage_estimate)}</td><td title={c.origin}>{srv(c.state)}</td></tr>)}</tbody></table>
      </Card>
      <Card title={t("Transfer history")}><TransferRows rows={data.transfers} person={false} /></Card>
    </>
  );
}

const lineCols: Col[] = [
  { key: "name", label: t("Name"), render: (r) => <PlayerLink id={r.id} name={r.name} /> },
  { key: "position", label: t("Pos") }, { key: "age", label: t("Age"), align: "right" },
  { key: "nation", label: t("Nationality"), render: (r) => <AssocLink id={r.nation_id} name={r.nation} /> },
  { key: "perceived", label: t("Rating"), align: "right", render: (r) => <Rating value={r.perceived} /> },
];

export function TransferCentre() {
  const [tab, setTab] = useState("Transfers");
  const [kind, setKind] = useState("");
  const [sort, setSort] = useState("date");
  const [position, setPosition] = useState("");
  const [months, setMonths] = useState(6);
  const tbl = useTable();
  const change = (f: () => void) => { f(); tbl.reset(); };
  return (
    <div>
      <PageHeader title={t("Transfer centre")} crumbs={[{ label: t("Transfer centre") }]} tile={false} />
      <Tabs tabs={[N_("Transfers"), N_("Free agents"), N_("Expiring contracts")]} active={tab} onChange={(x) => change(() => setTab(x))} />
      {tab === "Transfers" && <>
        <div className="toolbar filters">
          <select value={kind} onChange={(e) => change(() => setKind(e.target.value))} aria-label={t("Type")}><option value="">{t("All types")}</option>
            {["transfer", "loan", "free transfer", "pre-contract", "loan return", "swap"].map((k) => <option key={k}>{k}</option>)}</select>
          <select value={sort} onChange={(e) => change(() => setSort(e.target.value))} aria-label={t("Order")}><option value="date">{t("Latest first")}</option><option value="fee">{t("Highest fee first")}</option></select>
          <span className="muted small">{t("Completed moves only; talks in progress are private. Fees are simulated.")}</span>
        </div>
        <ServerTable url="/api/transfers" params={{ kind, sort }} page={tbl.page} onPage={tbl.setPage} empty={t("No transfers yet: advance the simulation into a transfer window.")}
          columns={[
            { key: "date", label: t("Date") }, { key: "person", label: t("Player"), render: (r) => <PlayerLink id={r.person_id} name={r.person} /> },
            { key: "from", label: t("From"), render: (r) => <ClubLink id={r.from_id} name={r.from} /> },
            { key: "to", label: t("To"), render: (r) => <ClubLink id={r.to_id} name={r.to} /> },
            { key: "kind", label: t("Type") }, { key: "fee", label: t("Fee"), align: "right", render: (r) => money(r.fee) },
          ]} />
      </>}
      {tab === "Free agents" && <>
        <div className="toolbar filters"><select value={position} onChange={(e) => change(() => setPosition(e.target.value))} aria-label={t("Position")}><option value="">{t("All positions")}</option>
          {["GK", "DEF", "MID", "FWD"].map((p) => <option key={p}>{p}</option>)}</select></div>
        <ServerTable url="/api/free-agents" params={{ position }} page={tbl.page} onPage={tbl.setPage} columns={[...lineCols, { key: "path", label: t("Career path"), render: (r: J) => t(r.path) }, { key: "since", label: t("Without a club since") }]} />
      </>}
      {tab === "Expiring contracts" && <>
        <div className="toolbar filters"><select value={months} onChange={(e) => change(() => setMonths(Number(e.target.value)))} aria-label={t("Window")}>
          {[3, 6, 12].map((m) => <option key={m} value={m}>{t("Ending within")}{" "}{m}{" "}{t("months")}</option>)}</select></div>
        <ServerTable url="/api/expiring-contracts" params={{ months }} page={tbl.page} onPage={tbl.setPage}
          columns={[...lineCols, { key: "club", label: t("Club"), render: (r) => <ClubLink id={r.club_id} name={r.club} /> }, { key: "ends", label: t("Contract ends") }]} />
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
      <PageHeader title={t("Football economies")} crumbs={[{ label: t("Economy") }]} tile={false} />
      <p className="muted small">{srv(data.note)}</p>
      {!data.rows.length ? <div className="notice">{t("Economies are set up when the simulation advances.")}</div> :
        <div className="tablewrap"><table className="data"><thead><tr><th>{t("Country")}</th><th>{t("Clubs' expected income")}</th><th>{t("Broadcasting")}</th><th>{t("Average wage")}</th><th>{t("Transfer spend, 12 months")}</th><th>{t("League reputation")}</th><th>{t("Income per head")}</th><th>{t("Domestic football market")}</th></tr></thead>
          <tbody>{data.rows.map((r: J) => <tr key={r.id}><td><Link to={`/economy/${r.id}`}>{country(r.name)}</Link></td><td>{money(r.club_income)}</td><td>{money(r.broadcasting)}</td><td>{money(r.average_wage)}</td>
            <td>{money(r.transfer_spend)}</td><td>{r.league_reputation}</td><td>{money(r.income_per_head)}</td><td>{money(r.football_market)}</td></tr>)}</tbody></table></div>}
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
      <PageHeader title={t("{name}: football economy", { name: country(c.name) })} crumbs={[{ label: t("Economy"), to: "/economy" }, { label: country(c.name) }]} chips={<AssocLink id={c.id} name={c.name} />} />
      <Facts items={[[t("Population (m)"), c.now.population.toFixed(1)], [t("Income per head"), money(c.now.gdp)], [t("Domestic football market"), money(c.now.market)],
        [t("League reputation"), c.now.league_rep.toFixed(1)], [t("Prize pool a season"), money(c.prize_pool)], [t("Clubs' expected income"), money(c.club_income)],
        [t("Average wage"), money(c.average_wage)], [t("Transfer spend, 12 months"), money(c.transfer_spend)]]} />
      <Card title={t("Domestic football market by year")}>
        {years.length < 2 ? <div className="muted">{t("The history grows by one entry each simulated year.")}</div> :
          <Bars rows={years} format={money} series={[{ key: "market", label: t("Market"), token: "--accent" }]} />}
      </Card>
      <CountryHistoryCards id={c.id} />
      <Card title={t("Leagues")}>
        <table className="data"><thead><tr><th>{t("League")}</th><th>{t("Tier")}</th><th>{t("Reputation")}</th><th>{t("Broadcasting")}</th><th>{t("Sponsorship")}</th><th>{t("Clubs' expected income")}</th><th>{t("Average attendance")}</th><th>{t("Television deal")}</th></tr></thead>
          <tbody>{c.leagues.map((l: J) => <tr key={l.id}><td><CompLink id={l.id} name={l.name} /></td><td>{l.tier}</td><td>{l.reputation}</td><td>{money(l.broadcasting)}</td>
            <td>{money(l.sponsorship)}</td><td>{money(l.club_income)}</td><td>{fmt(l.average_attendance)}</td><td>{l.tv_deal ? t("{amount} a year until {year}", { amount: money(l.tv_deal.yearly), year: l.tv_deal.until }) : "—"}</td></tr>)}</tbody></table>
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
      <PageHeader title={t("Youth and reserve football")} crumbs={[{ label: t("Youth") }]} tile={false} />
      <p className="muted small">{srv(data.note)}</p>
      {!data.rows.length ? <div className="notice">{t("Youth competitions are drawn up when the season starts.")}</div> :
        <table className="data"><thead><tr><th>{t("Country")}</th><th>{t("Competition")}</th></tr></thead>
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
      <div className="toolbar">{["", ...data.categories].map((c: string) => <button key={c} className={category === c ? "on" : ""} onClick={() => { setCategory(c); setPage(1); }}>{c ? srv(c) : t("all")}</button>)}</div>
      {!data.rows.length ? <div className="muted">{t("Nothing has happened yet.")}</div> :
        <table className="data"><tbody>{data.rows.map((n: J) => <tr key={n.id}><td className="muted bar-label">{srv(n.date)}</td><td>{srv(n.text)}</td>
          <td className="small">{n.person_id && <PlayerLink id={n.person_id} name={t("player")} />}{n.person_id && n.club_id && " · "}{n.club_id && <Link to={`/club/${n.club_id}`}>{t("club")}</Link>}
            {n.competition_id && <>{" · "}<Link to={`/competition/${n.competition_id}`}>{t("competition")}</Link></>}</td></tr>)}</tbody></table>}
      <div className="pager"><span className="muted">{fmt(data.total)}{" "}{t("items")}</span><span>
        <button disabled={page <= 1} onClick={() => setPage(page - 1)}>‹</button><span className="pageno">{t("Page")}{" "}{page} / {fmt(pages)}</span>
        <button disabled={page >= pages} onClick={() => setPage(page + 1)}>›</button></span></div>
    </div>
  );
}

export function NewsPage() {
  return (
    <div>
      <PageHeader title={t("News")} crumbs={[{ label: t("News") }]} tile={false} />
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
      <p className="muted small">{srv(data.note)}</p>
      <div className="grid2">
        <Card title={t("Current staff")}>
          <table className="data"><thead><tr><th>{t("Name")}</th><th>{t("Role")}</th><th>{t("Age")}</th><th>{t("Standing")}</th><th>{t("In post since")}</th></tr></thead>
            <tbody>{data.current.map((p: J) => <tr key={p.id}><td><PlayerLink id={p.id} name={p.name} /></td><td>{srv(p.role)}</td><td>{p.age}</td><td>{srv(p.standing)}</td><td>{srv(p.since ?? "–")}</td></tr>)}</tbody></table>
          {data.vacancies.length > 0 && <p className="small">{t("Open posts:")}{" "}{data.vacancies.join(", ")}.</p>}
        </Card>
        {list && <Card title={t("Registered squad list")}>
          <p className="small">{list.rule ? <>{t("Rule status")}{" "}<b>{srv(list.rule.status)}</b>: {list.rule.list ? `at most ${list.rule.list.max} on the list` : t("no list limit")}
            {list.rule.homegrown ? `, ${list.rule.homegrown.min} homegrown` : ""}{list.rule.foreigners ? `, ${list.rule.foreigners.max} foreign players` : ""}.</> : list.note}</p>
          <Facts items={[[t("On the list"), fmt(list.listed)], [t("Not registered"), fmt(list.unlisted)]]} />
        </Card>}
      </div>
      <Card title={t("Appointments and departures")}>
        {!data.history.length ? <div className="muted">{t("No history yet.")}</div> :
          <table className="data"><thead><tr><th>{t("Name")}</th><th>{t("Role")}</th><th>{t("From")}</th><th>{t("To")}</th><th>{t("How it ended")}</th></tr></thead>
            <tbody>{data.history.map((h: J, i: number) => <tr key={i}><td><PlayerLink id={h.person_id} name={h.name} /></td><td>{srv(h.role)}</td><td>{h.from}</td><td>{h.to ?? "–"}</td><td>{srv(h.ended)}</td></tr>)}</tbody></table>}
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
    <Card title={t("Career in management")} right={<span className="chip">{t("standing:")}{" "}{srv(data.standing)}{data.preferred_system ? ` · prefers ${data.preferred_system}` : ""}</span>}>
      <p className="muted small">{srv(data.note)}</p>
      <table className="data"><thead><tr><th>{t("Club")}</th><th>{t("Role")}</th><th>{t("From")}</th><th>{t("To")}</th><th>{t("How it ended")}</th></tr></thead>
        <tbody>{data.posts.map((p: J, i: number) => <tr key={i}><td><ClubLink id={p.club_id} name={p.club} /></td><td>{srv(p.role)}</td><td>{p.from}</td><td>{p.to ?? "–"}</td><td>{srv(p.ended)}</td></tr>)}</tbody></table>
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
      <p className="muted small">{srv(data.note)}</p>
      <div className="toolbar"><select value={role} onChange={(e) => setRole(e.target.value)}><option value="">{t("All roles")}</option><option value="Manager">{t("Manager")}</option><option value="Director of football">{t("Director of football")}</option>
        <option value="Assistant manager">{t("Assistant manager")}</option><option value="Scout">{t("Scout")}</option><option value="Youth coach">{t("Youth coach")}</option><option value="Head of medical">{t("Head of medical")}</option></select></div>
      <div className="grid2">
        <Card title={t("Vacancies")} right={<span className="muted small">{fmt(data.vacancy_total)}</span>}>
          {!data.vacancies.length ? <div className="muted">{t("No open posts.")}</div> :
            <table className="data"><tbody>{data.vacancies.slice(0, 40).map((v: J, i: number) => <tr key={i}><td><ClubLink id={v.club_id} name={v.club} /></td><td>{srv(v.role)}</td><td className="muted">{srv(v.standing)}</td></tr>)}</tbody></table>}
        </Card>
        <Card title={t("Looking for work")} right={<span className="muted small">{fmt(data.seeking_total)}</span>}>
          {!data.seeking.length ? <div className="muted">{t("Nobody.")}</div> :
            <table className="data"><tbody>{data.seeking.map((p: J) => <tr key={p.id}><td><PlayerLink id={p.id} name={p.name} /></td><td>{srv(p.role)}</td><td>{p.age}</td><td className="muted">{srv(p.standing)}</td></tr>)}</tbody></table>}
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
  if (data.status === "UNKNOWN") return <div className="notice">{srv(data.note)}</div>;
  return (
    <div>
      <p className="small">{t("Status")}{" "}<b>{srv(data.status)}</b>{t(". Source:")}{" "}{srv(data.source)}{t(". Checked:")}{" "}{srv(data.checked)}.</p>
      {data.rules.map((r: J, i: number) => (
        <Card key={i} title={`Division tier ${r.tiers.join(", ")} from ${r.from_season}`}>
          <Facts items={[[t("Squad list"), r.list ? `${r.list.max ?? "no limit"} players${r.list.exempt_under_age ? `, under ${r.list.exempt_under_age} exempt` : ""}` : "not known / no limit"],
            [t("Homegrown"), r.homegrown ? `${r.homegrown.min}${r.homegrown.club_trained_min ? ` (${r.homegrown.club_trained_min} club-trained)` : ""}` : "none"],
            [t("Foreign players"), r.foreigners ? `at most ${r.foreigners.max}` : "no limit"], [t("Work permit"), r.permit ? `${r.permit.status} stand-in` : "not modelled"]]} />
          {r.permit && <p className="muted small">{srv(r.permit.label)}</p>}
        </Card>))}
    </div>
  );
}
