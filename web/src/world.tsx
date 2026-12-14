import { useState } from "react";
import { Link } from "react-router-dom";
import { J, useApi } from "./api";
import { LineChart } from "./gfx";
import { country, money, N_, srv, t } from "./i18n";
import { AssocLink, Card, ClubLink, Loading, PageHeader, useWorld } from "./ui";

const METRICS: [string, string][] = [["league_rep", N_("League standing")], ["market", N_("Domestic football market")], ["gdp", N_("Income per head")],
  ["interest", N_("Interest in football")], ["infrastructure", N_("Football infrastructure")], ["coaching", N_("Coaching")]];
const SPANS = [1, 5, 10, 20, 50];
const TOKENS = ["--accent", "--info", "--warn", "--gold", "--err", "--text-2"];
const DELTA = N_("Change|delta");
void DELTA;
const PURPOSE_NOTE = [N_("squad"), N_("academy"), N_("infrastructure"), N_("financial recovery"), N_("commercial growth"), N_("running"), N_("completed"), N_("stopped")];
void PURPOSE_NOTE;

const show = (metric: string) => (v: number) => (metric === "market" || metric === "gdp" ? money(v) : String(Math.round(v * 100) / 100));

function Trend({ years, rows, metric }: { years: number[]; rows: J[]; metric: string }) {
  if (years.length < 2) return <div className="muted">{t("The history grows by one entry each simulated year.")}</div>;
  const series = rows.slice(0, TOKENS.length).map((r, i) => ({ name: country(r.name), token: TOKENS[i], values: r.values as (number | null)[] }));
  const all = series.flatMap((s) => s.values).filter((v): v is number => v !== null);
  return <LineChart labels={years.map(String)} series={series} min={Math.min(...all)} max={Math.max(...all)} height={240} format={show(metric)} />;
}

function Movers({ title, rows, metric }: { title: string; rows: J[]; metric: string }) {
  return (
    <Card title={title} flush>
      {!rows.length ? <div className="muted pad">{t("Nothing has changed enough yet.")}</div> :
        <table className="data"><thead><tr><th>{t("Country")}</th><th className="num">{t("Now")}</th><th className="num">{t("Change|delta")}</th></tr></thead>
          <tbody>{rows.slice(0, 8).map((r: J) => <tr key={r.id}><td><AssocLink id={r.id} name={r.name} /></td><td className="num">{show(metric)(r.now)}</td>
            <td className="num">{r.change > 0 ? "+" : ""}{show(metric)(r.change)}</td></tr>)}</tbody></table>}
    </Card>
  );
}

function ClubRows({ title, rows, value, head }: { title: string; rows: J[]; value: (r: J) => string; head: string }) {
  return (
    <Card title={title} flush>
      {!rows.length ? <div className="muted pad">{t("Nothing to show yet.")}</div> :
        <table className="data"><thead><tr><th>{t("Club")}</th><th className="num">{head}</th></tr></thead>
          <tbody>{rows.map((r: J, i: number) => <tr key={`${r.id}:${i}`}><td><ClubLink id={r.id} name={r.name} /></td><td className="num">{value(r)}</td></tr>)}</tbody></table>}
    </Card>
  );
}

export function WorldTrendsPage() {
  const { tick } = useWorld();
  const [metric, setMetric] = useState("league_rep");
  const [span, setSpan] = useState(10);
  const { data, error } = useApi(`/api/world/dashboard?metric=${metric}&span=${span}`, undefined, [tick, metric, span]);
  if (!data) return <Loading error={error} loading />;
  const c = data.countries;
  return (
    <div>
      <PageHeader title={t("World trends")} crumbs={[{ label: t("World trends") }]} tile={false} />
      <p className="muted small">{srv(data.note)}</p>
      <div className="toolbar">
        <label>{t("Measure")} <select value={metric} onChange={(e) => setMetric(e.target.value)}>{METRICS.map(([k, l]) => <option key={k} value={k}>{t(l)}</option>)}</select></label>
        <label>{t("Years")} <select value={span} onChange={(e) => setSpan(Number(e.target.value))}>{SPANS.map((s) => <option key={s} value={s}>{s}</option>)}</select></label>
      </div>
      <Card title={t("Leading countries")}><Trend years={c.years} rows={c.leaders} metric={metric} /></Card>
      <Card title={t("Players by career path")}>
        {data.population.length < 2 ? <div className="muted">{t("The history grows by one entry each simulated year.")}</div> :
          <LineChart labels={data.population.map((p: J) => String(p.year))} min={0} max={Math.max(...data.population.map((p: J) => Math.max(p.professional, p.semi, p.amateur)), 1)}
            height={240} format={(v) => String(Math.round(v))} series={([["professional", N_("Professionals"), "--accent"], ["semi", N_("Semi-professionals"), "--info"], ["amateur", N_("Amateurs"), "--gold"], ["unattached_professional", N_("Professionals without a club"), "--err"]] as const)
              .map(([key, name, token]) => ({ name: t(name), token, values: data.population.map((p: J) => p[key] as number) }))} />}
      </Card>
      <div className="grid-main">
        <Movers title={t("Rising")} rows={c.rising} metric={metric} />
        <Movers title={t("Falling")} rows={c.falling} metric={metric} />
        <ClubRows title={t("Clubs on the rise")} rows={data.clubs_rising} head={t("Reputation")} value={(r) => `${r.now} (+${r.change})`} />
        <ClubRows title={t("Clubs in decline")} rows={data.clubs_falling} head={t("Reputation")} value={(r) => `${r.now} (${r.change})`} />
        <ClubRows title={t("Richest clubs")} rows={data.richest} head={t("Expected income")} value={(r) => money(r.revenue)} />
        <ClubRows title={t("Clubs in financial trouble ({n})", { n: data.crises.total })} rows={data.crises.rows} head={t("Reputation")} value={(r) => String(r.reputation)} />
        <ClubRows title={t("Owner investment programmes ({n})", { n: data.investments.total })} rows={data.investments.rows} head={t("Put in so far")} value={(r) => `${money(r.total)} · ${t(r.purpose)}`} />
        {([[t("Selling countries, 12 months"), data.exporters, "out", "earned"], [t("Buying countries, 12 months"), data.importers, "in", "spent"]] as const).map(([title, rows, n, fee]) =>
          <Card key={fee} title={title} flush>
            {!rows.length ? <div className="muted pad">{t("Nothing to show yet.")}</div> :
              <table className="data"><thead><tr><th>{t("Country")}</th><th className="num">{t("Players")}</th><th className="num">{t("Fees")}</th></tr></thead>
                <tbody>{rows.map((r: J) => <tr key={r.id}><td><AssocLink id={r.id} name={r.name} /></td><td className="num">{r[n]}</td><td className="num">{money(r[fee])}</td></tr>)}</tbody></table>}
          </Card>)}
      </div>
      <p className="small"><Link to="/economy">{t("Football economies")}</Link></p>
    </div>
  );
}

export function ClubHistoryView({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data, error } = useApi(`/api/world/club/${id}`, undefined, [tick, id]);
  if (!data) return <Loading error={error} loading />;
  const years = data.years;
  const labels = years.map((y: J) => String(y.year));
  const line = (key: string, name: string, token: string) => ({ name, token, values: years.map((y: J) => y[key] as number) });
  return (
    <div>
      <p className="muted small">{srv(data.note)}</p>
      <Card title={t("Standing over the years")}>
        {years.length < 2 ? <div className="muted">{t("The history grows by one entry each simulated year.")}</div> :
          <LineChart labels={labels} min={0} max={100} height={240} series={[line("reputation", t("Reputation"), "--accent"), line("brand", t("Name and following"), "--gold")]} />}
      </Card>
      {years.length >= 2 && <Card title={t("Expected income by year")}>
        <LineChart labels={labels} min={0} max={Math.max(...years.map((y: J) => y.revenue), 1)} format={money} series={[line("revenue", t("Expected income"), "--info")]} />
      </Card>}
      <Card title={t("Owner investment programmes")} flush>
        {!data.investments.length ? <div className="muted pad">{t("Nothing to show yet.")}</div> :
          <table className="data"><thead><tr><th>{t("Since")}</th><th>{t("Purpose")}</th><th className="num">{t("Years")}</th><th className="num">{t("Put in so far")}</th><th>{t("State")}</th></tr></thead>
            <tbody>{data.investments.map((r: J, i: number) => <tr key={i}><td>{r.since}</td><td>{t(r.purpose)}</td><td className="num">{r.years}</td><td className="num">{money(r.total)}</td><td>{t(r.state)}</td></tr>)}</tbody></table>}
      </Card>
    </div>
  );
}

export function CountryHistoryCards({ id }: { id: number }) {
  const { tick } = useWorld();
  const { data } = useApi(`/api/world/country/${id}`, undefined, [tick, id]);
  if (!data || data.years.length < 2) return null;
  const labels = data.years.map(String);
  return (
    <>
      {([["league_rep", N_("League standing")], ["interest", N_("Interest in football")], ["infrastructure", N_("Football infrastructure")], ["coaching", N_("Coaching")]] as const).map(([key, label]) => {
        const values = data.series[key] as (number | null)[];
        const seen = values.filter((v): v is number => v !== null);
        if (seen.length < 2) return null;
        return <Card key={key} title={t(label)}><LineChart labels={labels} min={Math.min(...seen) * 0.9} max={Math.max(...seen) * 1.1} format={show(key)} series={[{ name: t(label), token: "--accent", values }]} /></Card>;
      })}
    </>
  );
}
