import { srv } from "./i18n";
import { t, N_, date } from "./i18n";
// International football (stage E7): confederations, international club competitions, national-team tournaments,
// Nations Leagues, play-offs and the world ranking. Every view shows what is real data and what is simulated / estimated.
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { J, useApi } from "./api";
import { Card, ClubLink, Facts, Loading, PageHeader, Tabs, useWorld } from "./ui";

const STATUS_CLS: J = { VERIFIED: "ok", PARTIAL: "part", ESTIMATED: "todo", UNKNOWN: "todo", SYNTHETIC: "syn" };

/** Reliability status badge: the word is always shown, colour only supports it. */
export function Status({ s }: { s?: string }) {
  if (!s) return null;
  const key = String(s).split(/[:\s]/)[0].toUpperCase();
  return <span className={`pill ${STATUS_CLS[key] ?? "syn"}`} title={s}>{key}</span>;
}

const Team = ({ t: item }: { t: J }) => (item?.id ? <ClubLink id={item.id} name={item.name} /> : <span className="muted">{t("vacant")}</span>);

function Score({ m }: { m: J }) {
  if (!m.played) return <span className="muted">–</span>;
  return <b>{m.hg} – {m.ag}{m.et ? t(" aet") : ""}{m.pens ? ` (${m.pens[0]}–${m.pens[1]} p)` : ""}</b>;
}

function Matches({ rows }: { rows: J[] }) {
  if (!rows?.length) return <div className="muted small">{t("No matches yet.")}</div>;
  return (
    <table className="data"><thead><tr><th>{t("Date")}</th><th style={{ textAlign: "right" }}>{t("Home")}</th><th style={{ textAlign: "center" }}>{t("Score")}</th><th>{t("Away")}</th><th>{t("Leg")}</th><th>{t("Source")}</th></tr></thead>
      <tbody>{rows.map((m: J) => (
        <tr key={m.id}><td className="num">{srv(m.date)}</td><td style={{ textAlign: "right" }}><Team t={m.home} /></td>
          <td style={{ textAlign: "center" }}><Score m={m} /></td><td><Team t={m.away} /></td>
          <td className="muted small">{m.legs > 1 ? `${m.leg}/${m.legs}` : m.neutral ? t("neutral") : ""}</td><td className="muted small">{srv(m.source)}</td></tr>))}</tbody></table>
  );
}

function Table({ rows, marks = 0 }: { rows: J[]; marks?: number }) {
  return (
    <table className="data"><thead><tr><th>#</th><th>{t("Team")}</th><th className="num">{t("P|played")}</th><th className="num">{t("W|won")}</th><th className="num">{t("D|drawn")}</th><th className="num">{t("L|lost")}</th>
      <th className="num">{t("GF")}</th><th className="num">{t("GA")}</th><th className="num">{t("GD")}</th><th className="num">{t("Pts")}</th></tr></thead>
      <tbody>{rows.map((r: J) => (
        <tr key={r.club.id} className={r.pos <= marks ? "zone-promo" : ""}><td className="num">{r.pos}</td><td><Team t={r.club} /></td><td className="num">{r.p}</td>
          <td className="num">{r.w}</td><td className="num">{r.d}</td><td className="num">{r.l}</td><td className="num">{r.gf}</td><td className="num">{r.ga}</td>
          <td className="num">{r.gd}</td><td className="num"><b>{r.pts}</b></td></tr>))}</tbody></table>
  );
}

function SeasonSelect({ seasons, value, onChange }: { seasons: J[]; value: number; onChange: (s: number) => void }) {
  if (!seasons?.length) return null;
  return (
    <select aria-label={t("Edition")} value={value} onChange={(e) => onChange(Number(e.target.value))}>
      {seasons.map((s: J) => { const v = typeof s === "object" ? s.season : s; return <option key={v} value={v}>{typeof s === "object" ? s.label : s}</option>; })}
    </select>
  );
}

// -------------------------------------------------------------------------------------------------------------- hub
export function InternationalHub() {
  const { tick } = useWorld();
  const { data: h, error } = useApi("/api/international", undefined, [tick]);
  if (!h) return <Loading error={error} loading />;
  return (
    <div>
      <PageHeader title={t("International football")} crumbs={[{ label: t("International") }]} />
      <p className="muted small">{srv(h.note)}</p>
      <div className="grid2">
        {h.confederations.map((c: J) => (
          <Card key={c.code} title={srv(c.name)} right={c.code !== "FIFA" && c.modelled ? <Link to={`/international/coefficients/${c.code}`} className="small">{t("Coefficients")}</Link> : null}>
            {!c.modelled && <div className="muted small">{t("Club competitions of this confederation are not set up in this world.")}</div>}
            {c.club_competitions.length > 0 && <table className="data"><thead><tr><th>{t("Club competition")}</th><th>{t("Holder")}</th><th className="num">{t("Editions")}</th></tr></thead>
              <tbody>{c.club_competitions.map((k: J) => (
                <tr key={k.code}><td><Link to={`/international/club/${k.confed}/${k.code}`}>{k.name}</Link></td>
                  <td>{k.holder ? <><Team t={k.holder} /> <span className="muted small">{k.holder_season}</span></> : <span className="muted">—</span>}</td>
                  <td className="num">{k.editions}</td></tr>))}</tbody></table>}
            {c.national_team_competitions.length > 0 && <div className="small" style={{ marginTop: 8 }}>
              <span className="muted">{t("National teams:")}{" "}</span>
              {c.national_team_competitions.map((tt: J, i: number) => (
                <span key={i}>{i > 0 && " · "}<Link to={tt.nl ? `/international/nations-league/${tt.nl}` : `/international/nt/${tt.comp_id}`}>{tt.name}</Link></span>))}
            </div>}
          </Card>))}
      </div>
      <Card title={h.ranking.name} right={<Link to="/international/rankings" className="small">{t("Full ranking")}</Link>}>
        <div className="muted small"><Status s={h.ranking.status} /> {srv(h.ranking.status)}</div>
        <table className="data"><tbody>{h.ranking.top.map((r: J) => (
          <tr key={r.team.id}><td className="num">{r.pos}</td><td><Link to={`/national-team/${r.team.id}`}>{r.team.name}</Link></td><td className="num">{r.elo}</td></tr>))}</tbody></table>
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------------------------- international club competition
export function IntlClubCompPage() {
  const { confed, code } = useParams();
  const { tick } = useWorld();
  const [season, setSeason] = useState<number | undefined>();
  const [tab, setTab] = useState("Rounds");
  const { data: c, error } = useApi(`/api/international/club/${confed}/${code}`, { season }, [tick]);
  if (!c) return <Loading error={error} loading />;
  if (c.error) return <div className="notice error">{c.error}</div>;
  const reg = c.regulation;
  return (
    <div>
      <PageHeader title={srv(c.name)} crumbs={[{ label: t("International"), to: "/international" }, { label: confed ?? "" }, { label: srv(c.name) }]}
                  chips={<><span className="chip">{confed}</span><span className="pill">{srv(c.label)}</span></>}
                  actions={<SeasonSelect seasons={c.seasons} value={c.season} onChange={setSeason} />} />
      <Facts items={[[t("Edition"), c.label], [t("Participants"), c.participants.filter((p: J) => p.club).length],
        [t("Vacant berths"), c.participants.filter((p: J) => !p.club).length], [t("Dates"), reg.dates_status || "—"]]} />
      {c.note && <div className="muted pad">{srv(c.note)}</div>}
      <Tabs tabs={[N_("Rounds"), N_("Participants"), N_("Places"), N_("Coefficients"), N_("Winners"), N_("Regulation")]} active={tab} onChange={setTab} />
      {tab === "Rounds" && c.rounds.map((r: J) => (
        <Card key={r.id} title={`${r.id}${r.zone ? ` · zone ${r.zone}` : ""}${r.path ? ` · path ${r.path}` : ""}`}
              right={<span className="small muted">{srv(r.state)} · {r.dates.map((d: J) => d.from === d.to ? d.from : `${d.from}–${d.to}`).join(", ")}
                {r.dates_official ? "" : t(" (projected)")}</span>}>
          {r.table && <Table rows={r.table} />}
          {r.groups && <div className="grid2">{r.groups.map((g: J[], i: number) => <div key={i}><div className="small muted">{t("Group")}{" "}{String.fromCharCode(65 + i)}</div><Table rows={g} /></div>)}</div>}
          {r.ties && <table className="data"><tbody>{r.ties.map((tt: J, i: number) => (
            <tr key={i}><td><Team t={tt.a} /></td><td className="muted">v</td><td><Team t={tt.b} /></td>
              <td>{tt.winner ? <>→ <Team t={tt.winner} /> <span className="muted small">{tt.decided_by}</span></> : <span className="muted small">{t("to be played")}</span>}</td></tr>))}</tbody></table>}
          {r.byes?.length > 0 && <div className="small muted">{t("Byes:")}{" "}{r.byes.map((b: J) => b.name).join(", ")}</div>}
          {!r.table && !r.groups && r.matches.length > 0 && <Matches rows={r.matches} />}
          {r.state === "not drawn yet" && <div className="muted small">{t("Not drawn yet.")}</div>}
        </Card>))}
      {tab === "Participants" && (
        <table className="data"><thead><tr><th>{t("Club")}</th><th>{t("Association")}</th><th>{t("Enters")}</th><th>{t("Reached")}</th><th>{t("Qualification basis")}</th></tr></thead>
          <tbody>{c.participants.map((p: J, i: number) => (
            <tr key={i}><td><Team t={p.club} /></td><td>{srv(p.assoc_name || p.assoc)}</td><td className="mono small">{p.enters}</td><td className="mono small">{p.reached ?? "—"}</td>
              <td className="small">{srv(p.route)}: {srv(p.basis)}{p.reason ? <span className="muted"> — {srv(p.reason)}</span> : null}</td></tr>))}</tbody></table>)}
      {tab === "Places" && (
        <table className="data"><thead><tr><th>{t("Association")}</th><th className="num">{t("Places")}</th><th className="num">{t("Filled")}</th><th className="num">{t("Vacant")}</th></tr></thead>
          <tbody>{c.places.map((p: J) => (
            <tr key={p.assoc}><td>{srv(p.assoc_name || p.assoc)}</td><td className="num">{p.places}</td><td className="num">{p.filled}</td><td className="num">{p.vacant}</td></tr>))}</tbody></table>)}
      {tab === "Coefficients" && <Coefficients co={c.coefficients} />}
      {tab === "Winners" && (
        <table className="data"><thead><tr><th>{t("Edition")}</th><th>{t("Winner")}</th><th>{t("Runner-up")}</th><th>{t("Source")}</th></tr></thead>
          <tbody>{c.history.map((h: J, i: number) => (
            <tr key={i}><td>{srv(h.label)}</td><td><Team t={h.winner} /></td><td>{h.runner_up ? <Team t={h.runner_up} /> : "—"}</td>
              <td className="small">{h.source === "simulated" ? <span className="chip">{t("simulated")}</span> : <span className="chip">{t("real (data)")}</span>} <span className="muted">{srv(h.basis)}</span></td></tr>))}</tbody></table>)}
      {tab === "Regulation" && (
        <Card title={reg.name || t("Regulation")} right={<span className="small muted">{t("checked")}{" "}{reg.checked_on}</span>}>
          <table className="data"><tbody>{Object.entries(reg.status).filter(([k]) => !k.endsWith("_note")).map(([k, v]: J) => (
            <tr key={k}><td>{k.replace(/_/g, " ")}</td><td><Status s={v} /></td><td className="small muted">{reg.status[`${k}_note`] ?? ""}</td></tr>))}</tbody></table>
          <div className="small"><b>{t("Sources")}</b><ul>{reg.sources.map((s: string, i: number) => <li key={i} className="muted">{s}</li>)}</ul></div>
        </Card>)}
    </div>
  );
}

function Coefficients({ co }: { co: J }) {
  if (!co) return null;
  return (
    <div className="grid2">
      <Card title={t("Associations")}><div className="small muted">{co.associations_status}</div>
        {co.associations.length > 0 && <table className="data"><tbody>{co.associations.map((a: J) => (
          <tr key={a.assoc}><td className="num">{a.rank}</td><td>{srv(a.assoc_name || a.assoc)}</td><td className="num">{a.coefficient.toFixed(3)}</td></tr>))}</tbody></table>}</Card>
      <Card title={t("Clubs (seeding values)")}><div className="small muted"><Status s={co.status} /> {srv(co.note)}</div>
        {co.clubs.length === 0 ? <div className="muted small">{t("No club values for this view.")}</div> :
          <table className="data"><tbody>{co.clubs.map((r: J) => (
            <tr key={r.club.id}><td><Team t={r.club} /></td><td className="num">{r.value.toFixed(3)}</td></tr>))}</tbody></table>}</Card>
    </div>
  );
}

export function CoefficientsPage() {
  const { confed } = useParams();
  const { tick } = useWorld();
  const [season, setSeason] = useState<number | undefined>();
  const { data: c, error } = useApi(`/api/international/coefficients/${confed}`, { season }, [tick]);
  if (!c) return <Loading error={error} loading />;
  if (c.error) return <div className="notice error">{c.error}</div>;
  return (
    <div>
      <PageHeader title={`${confed} coefficients`} crumbs={[{ label: t("International"), to: "/international" }, { label: `${confed} coefficients` }]}
                  actions={<SeasonSelect seasons={c.seasons} value={c.season} onChange={setSeason} />} />
      <Coefficients co={c} />
    </div>
  );
}

// ------------------------------------------------------------------------------------------- national-team tournaments
export function NtCompPage() {
  const { comp } = useParams();
  const { tick } = useWorld();
  const [season, setSeason] = useState<number | undefined>();
  const [tab, setTab] = useState("Groups");
  const { data: item, error } = useApi(`/api/international/nt/${comp}`, { season }, [tick]);
  if (!item) return <Loading error={error} loading />;
  if (item.error) return <div className="notice error">{item.error}</div>;
  const head = <PageHeader title={item.name} crumbs={[{ label: t("International"), to: "/international" }, { label: item.name }]}
                           chips={<><span className="pill">{srv(item.season)}</span><Status s={item.status} /></>}
                           actions={<SeasonSelect seasons={item.seasons} value={item.season} onChange={setSeason} />} />;
  if (item.kind === "playoff") {
    return (
      <div>{head}
        <p className="small"><Status s={item.status} /> {srv(item.status)}</p>
        <Facts items={[[t("Entrants"), item.entrants.length], [t("Qualified"), item.qualified.map((q: J) => q.name).join(", ") || "—"]]} />
        <Card title={t("Paths")}>{item.paths.map((p: J[], i: number) => <div key={i} className="small">{t("Path")}{" "}{i + 1}: {p.map((x: J) => x.name).join(", ")}</div>)}</Card>
        {item.rounds.map((r: J, i: number) => <Card key={i} title={srv(r.name)}><Matches rows={r.matches} /></Card>)}
      </div>);
  }
  return (
    <div>{head}
      <Facts items={[[t("Dates"), `${item.start}${item.end ? ` – ${item.end}` : ""}`], [t("Hosts"), item.hosts.map((x: J) => x.name).join(", ") || "—"],
        [t("Field"), item.field], [t("Phase"), item.phase], [t("Winner"), item.winner ? <Team t={item.winner} /> : "—"]]} />
      <p className="small"><Status s={item.status} /> {srv(item.note)} {item.source && <span className="muted">{t("Source:")}{" "}{srv(item.source)}</span>}</p>
      <Tabs tabs={[N_("Groups"), N_("Matches"), N_("Entrants"), N_("Qualifiers")]} active={tab} onChange={setTab} />
      {tab === "Groups" && (item.groups.length === 0 ? <div className="muted pad">{t("The finals have not been drawn yet.")}</div> :
        <div className="grid2">{item.groups.map((g: J[], i: number) => <Card key={i} title={`Group ${String.fromCharCode(65 + i)}`}><Table rows={g} /></Card>)}</div>)}
      {tab === "Matches" && <Matches rows={item.matches} />}
      {tab === "Entrants" && (item.entrants.length === 0 ? <div className="muted pad">{t("No team has qualified yet.")}</div> :
        <table className="data"><thead><tr><th>{t("Team")}</th><th>{t("Qualified via")}</th></tr></thead>
          <tbody>{item.entrants.map((e: J, i: number) => <tr key={i}><td><Link to={`/national-team/${e.team.id}`}>{e.team.name}</Link></td><td className="small">{e.via}</td></tr>)}</tbody></table>)}
      {tab === "Qualifiers" && (item.qualifiers.length === 0 ? <div className="muted pad">{t("No qualifiers: entry by invitation, automatic places or a Nations League.")}</div> :
        <table className="data"><thead><tr><th>{t("Qualifiers")}</th><th>{t("Confederation")}</th><th className="num">{t("Slots")}</th><th>{t("Start")}</th><th>{t("Phase")}</th></tr></thead>
          <tbody>{item.qualifiers.map((q: J) => <tr key={q.comp_id}><td><Link to={`/competition/${q.comp_id}`}>{q.name}</Link></td><td>{srv(q.confed)}</td>
            <td className="num">{q.slots}</td><td>{q.starts}</td><td className="small">{q.phase}</td></tr>)}</tbody></table>)}
    </div>
  );
}

export function NationsLeaguePage() {
  const { key } = useParams();
  const { tick } = useWorld();
  const [season, setSeason] = useState<number | undefined>();
  const { data: n, error } = useApi(`/api/international/nations-league/${key}`, { season }, [tick]);
  const [league, setLeague] = useState("A");
  if (!n) return <Loading error={error} loading />;
  if (n.error) return <div className="notice error">{n.error}</div>;
  const L = n.leagues.find((x: J) => x.league === league) ?? n.leagues[0];
  return (
    <div>
      <PageHeader title={srv(n.name)} crumbs={[{ label: t("International"), to: "/international" }, { label: srv(n.name) }]}
                  chips={<><span className="pill">{srv(n.season)}–{String((n.season + 1) % 100).padStart(2, "0")}</span><Status s={n.status} /></>}
                  actions={<SeasonSelect seasons={n.seasons} value={n.season} onChange={setSeason} />} />
      <Facts items={[[t("Phase"), n.phase], [t("Winner"), n.winner ? <Team t={n.winner} /> : "—"], [t("Promoted"), n.promoted.length], [t("Relegated"), n.relegated.length]]} />
      <p className="small"><Status s={n.status} /> {srv(n.note)} <span className="muted">{t("Composition:")}{" "}{srv(n.composition)}. {srv(n.promotion_rule)}.</span></p>
      <Tabs tabs={n.leagues.map((x: J) => x.league)} active={L.league} onChange={setLeague} />
      <div className="grid2">{L.groups.map((g: J[], i: number) => <Card key={i} title={`League ${L.league} · group ${i + 1}`}><Table rows={g} /></Card>)}</div>
      {n.finals.length > 0 && <Card title={t("Finals")}>{n.finals.map((r: J, i: number) => <div key={i}><div className="small muted">{r.name}</div><Matches rows={r.matches} /></div>)}</Card>}
      {n.history.length > 0 && <Card title={t("Winners")}><table className="data"><tbody>{n.history.map((h: J) => (
        <tr key={h.season}><td>{srv(h.season)}</td><td><Team t={h.winner} /></td><td><Team t={h.runner_up} /></td><td className="small muted">{srv(h.source)}</td></tr>))}</tbody></table></Card>}
    </div>
  );
}

export function RankingsPage() {
  const { tick } = useWorld();
  const [confed, setConfed] = useState("");
  const [page, setPage] = useState(1);
  const { data: r, error } = useApi("/api/international/rankings", { confed, page, size: 50 }, [tick]);
  if (!r) return <Loading error={error} loading />;
  const pages = Math.max(1, Math.ceil(r.total / r.size));
  return (
    <div>
      <PageHeader title={srv(r.name)} crumbs={[{ label: t("International"), to: "/international" }, { label: t("Ranking") }]}
                  actions={<select aria-label={t("Confederation")} value={confed} onChange={(e) => { setConfed(e.target.value); setPage(1); }}>
                    <option value="">{t("All confederations")}</option>{["UEFA", "CONMEBOL", "CONCACAF", "AFC", "CAF", "OFC"].map((c) => <option key={c} value={c}>{c}</option>)}</select>} />
      <p className="small"><Status s={r.status} /> {srv(r.status)}{r.as_of ? ` · ${t("as of {date}", { date: date(r.as_of) })}` : ""}</p>
      <table className="data"><thead><tr><th className="num">#</th><th>{t("Team")}</th><th>{t("Confed.")}</th><th className="num">{t("Elo")}</th><th className="num">{t("Change")}</th></tr></thead>
        <tbody>{r.rows.map((x: J) => (
          <tr key={x.team.id}><td className="num">{x.pos}</td><td><Link to={`/national-team/${x.team.id}`}>{x.team.name}</Link></td><td>{srv(x.confed)}</td>
            <td className="num">{x.elo}</td><td className={`num ${x.change > 0 ? "win" : x.change < 0 ? "loss" : "muted"}`}>{x.change == null ? "—" : x.change > 0 ? `▲${x.change}` : x.change < 0 ? `▼${-x.change}` : "="}</td></tr>))}</tbody></table>
      <div className="toolbar"><button disabled={page <= 1} onClick={() => setPage(page - 1)}>{t("Previous")}</button><span className="muted small">{t("Page")}{" "}{page} / {pages}</span>
        <button disabled={page >= pages} onClick={() => setPage(page + 1)}>{t("Next")}</button></div>
    </div>
  );
}

/** Club page block: the club's international competitions with the basis of each entry. */
export function ClubInternational({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data } = useApi(`/api/clubs/${id}/international`, undefined, [tick]);
  if (!data || data.rows.length === 0) return null;
  return (
    <Card title={t("International competitions")}>
      <table className="data"><tbody>{data.rows.map((r: J, i: number) => (
        <tr key={i}><td><Link to={`/international/club/${r.confed}/${r.code}`}>{r.name}</Link> <span className="muted small">{srv(r.label)}</span></td>
          <td className="mono small">{r.reached ?? r.enters}</td><td>{r.winner ? <span className="chip">{t("winner")}</span> : ""}</td>
          <td className="small muted">{srv(r.basis)}</td></tr>))}</tbody></table>
    </Card>
  );
}

/** National-team page block: Nations League per edition, finals entered with their basis, ranking history. */
export function TeamInternational({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data: item } = useApi(`/api/national-teams/${id}/international`, undefined, [tick]);
  if (!item) return null;
  return (
    <div className="grid2">
      <Card title={t("Nations League")}>{item.nations_league.length === 0 ? <div className="muted small">{t("Not in a Nations League.")}</div> :
        <table className="data"><tbody>{item.nations_league.map((x: J, i: number) => (
          <tr key={i}><td><Link to={`/international/nations-league/${x.key}`}>{x.key}</Link> {srv(x.season)}</td><td>{t("League")}{" "}{x.league}</td>
            <td className="small">{x.promoted ? t("promoted") : x.relegated ? t("relegated") : ""}</td></tr>))}</tbody></table>}</Card>
      <Card title={t("Tournament entries")}>{item.finals.length === 0 ? <div className="muted small">{t("No finals tournament yet.")}</div> :
        <table className="data"><tbody>{item.finals.map((x: J, i: number) => (
          <tr key={i}><td><Link to={`/international/nt/${x.comp_id}`}>{x.name}</Link> {srv(x.season)}</td><td className="small muted">{x.via}</td></tr>))}</tbody></table>}</Card>
      <Card title={t("Ranking history")}>{item.ranking_history.length === 0 ? <div className="muted small">{t("No ranking snapshot yet.")}</div> :
        <table className="data"><tbody>{item.ranking_history.map((x: J) => <tr key={x.date}><td className="num">{srv(x.date)}</td><td className="num">#{x.rank}</td></tr>)}</tbody></table>}</Card>
    </div>
  );
}
