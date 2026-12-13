import { Link, useParams } from "react-router-dom";
import { J, useApi } from "./api";
import { date, fmt, N_, srv, t } from "./i18n";
import { Crest, Flag, LineChart, Radar } from "./gfx";
import { AssocLink, Card, ClubLink, CompLink, Facts, Hero, Loading, Meter, PageHeader, PlayerLink, Pos, Rating, useWorld } from "./ui";
import { DirectorActions, ScoutReport } from "./transfers";
import { PersonBusiness, PersonCareer } from "./business";

const BLOCKS: Record<string, { label: string; token: string }> = {
  technical: { label: N_("Technical"), token: "--accent" },
  goalkeeping: { label: N_("Goalkeeping"), token: "--gold" },
  mental: { label: N_("Mental"), token: "--info" },
  physical: { label: N_("Physical"), token: "--warn" },
};
const blockLabel = (b: string) => t(BLOCKS[b]?.label ?? b);
export const attrName = (k: string) => t(`attr.${k.replace(/^gk_/, "")}`).replace(/^attr\./, "").replace(/_/g, " ");
const mean = (o: Record<string, number>) => {
  const v = Object.values(o);
  return v.reduce((s, x) => s + x, 0) / Math.max(1, v.length);
};
export const _loads = [N_("low|load"), N_("normal|load"), N_("high|load"), N_("light|load")];
const tone = (v: number) => (v >= 16 ? "" : v >= 12 ? "info" : v >= 8 ? "gold" : "warn") as "" | "info" | "gold" | "warn";

export function Availability({ a }: { a?: J }) {
  if (!a) return null;
  return <>
    {a.injured_until && <span className="chip err" title={t("Injured until {date}", { date: date(a.injured_until) })}>{t("injured")}</span>}
    {a.suspended && <span className="chip warn" title={srv(a.suspended.competition)}>{t("suspended")}</span>}
  </>;
}

function Attributes({ p }: { p: J }) {
  const blocks = Object.entries(p.attributes as Record<string, Record<string, number>>);
  return (
    <Card title={t("Attributes (public estimate, 1-20)")}>
      <div className="attr-cols">
        {blocks.map(([block, attrs]) => (
          <div key={block}>
            <div className="attr-h">{blockLabel(block)}</div>
            {Object.entries(attrs).map(([k, v]) => (
              <div className="attr" key={k}><span>{attrName(k)}</span><Meter value={v} max={20} tone={tone(v)} /><Rating value={v} /></div>
            ))}
          </div>
        ))}
      </div>
      <p className="muted small">{srv(p.note)} {t("Margin about ±{n}.", { n: p.uncertainty })} {t("Data:")} {srv(p.data_tier)}.</p>
      {p.observed && <p className="small">{t("Match record:")} {srv(p.observed.source)}, {t("season ending {year}, {minutes} minutes", { year: p.observed.season_ended, minutes: fmt(p.observed.minutes) })}
        {p.observed.performance_percentile != null && <>, {t("performance rank {n}/100 in the role", { n: p.observed.performance_percentile })}</>}. <span className="muted">{srv(p.observed.note)}</span></p>}
    </Card>
  );
}

function Shape({ p }: { p: J }) {
  const axes = Object.entries(p.attributes as Record<string, Record<string, number>>).map(([b, a]) => ({ label: blockLabel(b), value: mean(a) }));
  return (
    <Card title={t("Player profile")}>
      <Facts items={[[t("Role"), srv(p.role)], [t("Foot"), srv(p.foot) || "—"], [t("Height"), p.height_cm ? t("{n} cm", { n: p.height_cm }) : "—"],
        [t("Outlook"), `${p.outlook[0]}–${p.outlook[1]}`]]} />
      {p.styles.length > 0 && <p>{p.styles.map((s: string) => <span className="chip" key={s}>{srv(s)}</span>)}</p>}
      {axes.length >= 3 && <Radar axes={axes} />}
    </Card>
  );
}

function Development({ d }: { d: J }) {
  const h: J[] = d.history;
  const shown = h.length > 9 ? [h[0], ...h.slice(h.length - 8)] : h;
  const last = h[h.length - 1];
  const blocks = last ? Object.keys(BLOCKS).filter((b) => last.attributes[b]) : [];
  const c = d.career, tr = d.training;
  const labels = shown.map((x) => t("age {n}", { n: x.age }) + ` · ${String(x.date).slice(0, 4)}`);
  return (
    <Card title={t("Career and development")}>
      <Facts items={[[t("Seasons"), c.seasons], [t("Apps (starts)"), `${c.apps} (${c.starts})`], [t("Minutes"), fmt(c.minutes)], [t("Goals"), c.goals], [t("Assists"), c.assists],
        [t("Cards"), `${c.yellow}/${c.red}`], [t("Clean sheets"), c.clean_sheets], [t("Average rating"), c.rating?.toFixed(2) ?? "–"]]} />
      {shown.length < 2 ? <p className="muted small">{t("The attribute history grows with each season (one record a year).")}</p> :
        <div className="grid2">
          <div>
            <div className="attr-h">{t("Perceived rating")}</div>
            <LineChart labels={labels} min={1} max={20} series={[{ name: t("Perceived rating"), token: "--accent", values: shown.map((x) => x.rating), area: true }]} />
          </div>
          <div>
            <div className="attr-h">{t("Attribute groups (average)")}</div>
            <LineChart labels={labels} min={1} max={20} series={blocks.map((b) => ({ name: blockLabel(b), token: BLOCKS[b].token,
              values: shown.map((x) => (x.attributes[b] ? mean(x.attributes[b]) : null)) }))} />
          </div>
        </div>}
      {c.clubs.length > 0 && <p className="small">{t("Clubs:")} {c.clubs.map((x: J) => <span className="chip" key={x.id}><ClubLink id={x.id} name={x.name} /></span>)}</p>}
      {d.academy && <p className="small">{t("Academy:")} <ClubLink id={d.academy.club_id} name={d.academy.club} />, {t("joined {date}", { date: date(d.academy.joined) })}</p>}
      {tr && <p className="small">{srv(tr.squad)} · {t("training: {focus}, {load} load", { focus: srv(tr.focus), load: t(`${tr.intensity}|load`) })}
        {tr.learning && <> · {srv(tr.learning.stage)}: {srv(tr.learning.role)}</>}</p>}
    </Card>
  );
}

function SeasonStats({ p }: { p: J }) {
  const gk = p.position === "GK";
  return (
    <Card title={t("Season statistics (by club, competition and season)")} flush={p.season_history.length > 0}>
      {p.season_history.length === 0 ? <div className="muted">{t("No recorded appearances yet.")}</div> :
        <div className="wide-table"><table className="data"><thead><tr><th>{t("Season")}</th><th>{t("Club")}</th><th>{t("Competition")}</th>
          <th title={t("Appearances (started)")}>{t("Apps")}</th><th>{t("Min")}</th><th title={t("Goals")}>{t("G|goals")}</th><th title={t("Assists")}>{t("A|assists")}</th><th>{t("xG")}</th><th>{t("xA")}</th><th title={t("Shots (on target)")}>{t("Shots")}</th>
          <th title={t("Passes, accuracy")}>{t("Passes")}</th><th title={t("Key passes")}>{t("KP")}</th><th title={t("Dribbles completed / attempted")}>{t("Drb")}</th><th title={t("Tackles")}>{t("Tkl")}</th>
          <th title={t("Interceptions")}>{t("Int")}</th><th title={t("Duels won / contested")}>{t("Duels")}</th><th title={t("Yellow / red cards")}>{t("Cards")}</th>
          {gk && <><th>{t("Saves")}</th><th title={t("Goals conceded")}>{t("Conc")}</th></>}<th title={t("Clean sheets")}>{t("CS")}</th><th title={t("Average rating")}>{t("Avg")}</th></tr></thead>
          <tbody>{p.season_history.map((h: J, i: number) => (
            <tr key={i}><td>{h.label}</td><td><ClubLink id={h.club_id} name={h.club} /></td><td><CompLink id={h.comp_id} name={h.competition} /></td>
              <td>{h.apps} ({h.starts})</td><td>{fmt(h.minutes)}</td><td>{h.goals}</td><td>{h.assists}</td><td>{h.xg.toFixed(1)}</td><td>{h.xa.toFixed(1)}</td>
              <td>{h.shots} ({h.sot})</td><td>{fmt(h.passes)}{h.passes ? ` · ${Math.round(100 * h.passes_ok / h.passes)}%` : ""}</td><td>{h.key_passes}</td>
              <td>{h.dribbles_ok}/{h.dribbles}</td><td>{h.tackles}</td><td>{h.interceptions}</td><td>{h.duels_won}/{h.duels}</td><td>{h.yellow}/{h.red}</td>
              {gk && <><td>{h.saves}</td><td>{h.conceded}</td></>}<td>{h.clean_sheets}</td><td><b>{h.rating?.toFixed(2) ?? "–"}</b></td></tr>))}</tbody></table></div>}
    </Card>
  );
}

function RecentMatches({ rows }: { rows: J[] }) {
  return (
    <Card title={t("Recent matches")} flush>
      <table className="data"><thead><tr><th>{t("Date")}</th><th>{t("Match")}</th><th>{t("Min")}</th><th title={t("Goals")}>{t("G|goals")}</th><th title={t("Assists")}>{t("A|assists")}</th><th>{t("Rating")}</th></tr></thead>
        <tbody>{rows.map((m) => (<tr key={m.id}><td className="muted">{date(m.date)}</td>
          <td><Link to={`/match/${m.id}`}><span className="with-icon"><Crest name={m.home} size={16} />{m.home} <b>{m.hg} – {m.ag}</b> {m.away}<Crest name={m.away} size={16} /></span></Link></td>
          <td>{m.minutes}</td><td>{m.goals}</td><td>{m.assists}</td><td><span className="match-rating">{m.rating.toFixed(1)}</span></td></tr>))}</tbody></table>
    </Card>
  );
}

export function PersonPage() {
  const { id } = useParams();
  const { tick } = useWorld();
  const { data: p, error } = useApi(`/api/persons/${id}`, undefined, [tick]);
  if (!p) return <Loading error={error} loading />;
  const isPlayer = p.kind === "player";
  const crumbs = [{ label: t("Players"), to: "/players" }, ...(p.club_id ? [{ label: p.club, to: `/club/${p.club_id}` }] : []), { label: p.name }];
  const kicker = <>{isPlayer ? <Pos value={p.position} /> : <span>{srv(p.role)}</span>}<span>{isPlayer && p.profile ? srv(p.profile.role) : ""}</span><Availability a={p.availability} /></>;
  const meta = <>
    {p.club_id ? <ClubLink id={p.club_id} name={p.club} /> : <span>{t("no club")}</span>}
    <span className="with-icon"><AssocLink id={p.nation_id} name={p.nation} /></span>
    <span>{t("age {n}", { n: p.age })} · {t("born {date}", { date: date(p.born) })}</span>
    <span className="chip">{srv(p.origin)}</span>
  </>;
  const stats: [string, any][] = [
    ...(isPlayer ? [[t("Rating"), <Rating value={p.perceived} big />] as [string, any]] : []),
    ...(p.profile ? [[t("Outlook"), `${p.profile.outlook[0]}–${p.profile.outlook[1]}`] as [string, any]] : []),
    ...(p.development ? [[t("Average rating"), p.development.career.rating?.toFixed(2) ?? "–"] as [string, any]] : []),
  ];
  const actions = isPlayer ? <Link className="btn" to={`/compare?ids=${id}`}>{t("Compare")}</Link> : undefined;
  return (
    <div>
      {p.club
        ? <Hero club={p.club} title={p.name} kicker={kicker} meta={meta} crumbs={crumbs} stats={stats} actions={actions} badge={<Crest name={p.club} size={76} />} />
        : <PageHeader title={p.name} crumbs={crumbs} chips={<>{kicker}{meta}</>} actions={actions} flag={p.nation} />}
      {(p.free_since || p.retired_on) && <div className="notice">
        {p.retired_on ? t("Retired from playing on {date}.", { date: date(p.retired_on) }) : t("Without a club since {date}.", { date: date(p.free_since) })}</div>}
      <DirectorActions p={p} />
      {p.profile && <div className="grid2"><Shape p={p.profile} /><ScoutReport p={p} /></div>}
      {!p.profile && <ScoutReport p={p} />}
      {p.profile && <Attributes p={p.profile} />}
      {p.development && <Development d={p.development} />}
      {p.recent_matches?.length > 0 && <RecentMatches rows={p.recent_matches} />}
      {isPlayer && <SeasonStats p={p} />}
      {isPlayer && <PersonBusiness id={String(id)} />}
      {!isPlayer && <PersonCareer id={String(id)} />}
      {!isPlayer && p.season_history?.length > 0 && <SeasonStats p={p} />}
      <div className="grid2">
        <Card title={t("Citizenships")}>
          <ul className="plain">{p.citizenships?.map((c: J, i: number) => (<li key={i}><Flag name={c.nation} /> <AssocLink id={c.assoc_id} name={c.nation} flag={false} /> <span className="muted small">({srv(c.basis)})</span></li>))}</ul>
        </Card>
        <Card title={t("International record")}>
          {p.coach_of ? <p>{t("Head coach of")} <Link to={`/national-team/${p.coach_of.team_id}`}>{srv(p.coach_of.nation)}</Link></p> : null}
          {p.international?.teams.length ? (<><table className="data"><thead><tr><th>{t("Team")}</th><th>{t("Caps")}</th><th>{t("Goals")}</th><th>{t("Minutes")}</th></tr></thead>
            <tbody>{p.international.teams.map((x: J) => (<tr key={x.team_id}><td><Link to={`/national-team/${x.team_id}`}>{srv(x.nation)}</Link></td><td>{x.caps}</td><td>{x.goals}</td><td>{fmt(x.minutes)}</td></tr>))}</tbody></table>
            <div className="muted small">{srv(p.international.rule)}</div></>) : <div className="muted">{t("No international appearances.")}</div>}
        </Card>
      </div>
      <p className="muted small">{srv(p.perceived_note ?? "Public profile.")} {srv(p.origin_note)}</p>
    </div>
  );
}
