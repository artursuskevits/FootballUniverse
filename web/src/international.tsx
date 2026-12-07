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

const Team = ({ t }: { t: J }) => (t?.id ? <ClubLink id={t.id} name={t.name} /> : <span className="muted">vacant</span>);

function Score({ m }: { m: J }) {
  if (!m.played) return <span className="muted">–</span>;
  return <b>{m.hg} – {m.ag}{m.et ? " aet" : ""}{m.pens ? ` (${m.pens[0]}–${m.pens[1]} p)` : ""}</b>;
}

function Matches({ rows }: { rows: J[] }) {
  if (!rows?.length) return <div className="muted small">No matches yet.</div>;
  return (
    <table className="data"><thead><tr><th>Date</th><th style={{ textAlign: "right" }}>Home</th><th style={{ textAlign: "center" }}>Score</th><th>Away</th><th>Leg</th><th>Source</th></tr></thead>
      <tbody>{rows.map((m: J) => (
        <tr key={m.id}><td className="num">{m.date}</td><td style={{ textAlign: "right" }}><Team t={m.home} /></td>
          <td style={{ textAlign: "center" }}><Score m={m} /></td><td><Team t={m.away} /></td>
          <td className="muted small">{m.legs > 1 ? `${m.leg}/${m.legs}` : m.neutral ? "neutral" : ""}</td><td className="muted small">{m.source}</td></tr>))}</tbody></table>
  );
}

function Table({ rows, marks = 0 }: { rows: J[]; marks?: number }) {
  return (
    <table className="data"><thead><tr><th>#</th><th>Team</th><th className="num">P</th><th className="num">W</th><th className="num">D</th><th className="num">L</th>
      <th className="num">GF</th><th className="num">GA</th><th className="num">GD</th><th className="num">Pts</th></tr></thead>
      <tbody>{rows.map((r: J) => (
        <tr key={r.club.id} className={r.pos <= marks ? "zone-promo" : ""}><td className="num">{r.pos}</td><td><Team t={r.club} /></td><td className="num">{r.p}</td>
          <td className="num">{r.w}</td><td className="num">{r.d}</td><td className="num">{r.l}</td><td className="num">{r.gf}</td><td className="num">{r.ga}</td>
          <td className="num">{r.gd}</td><td className="num"><b>{r.pts}</b></td></tr>))}</tbody></table>
  );
}

function SeasonSelect({ seasons, value, onChange }: { seasons: J[]; value: number; onChange: (s: number) => void }) {
  if (!seasons?.length) return null;
  return (
    <select aria-label="Edition" value={value} onChange={(e) => onChange(Number(e.target.value))}>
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
      <PageHeader title="International football" crumbs={[{ label: "International" }]} />
      <p className="muted small">{h.note}</p>
      <div className="grid2">
        {h.confederations.map((c: J) => (
          <Card key={c.code} title={c.name} right={c.code !== "FIFA" && c.modelled ? <Link to={`/international/coefficients/${c.code}`} className="small">Coefficients</Link> : null}>
            {!c.modelled && <div className="muted small">Club competitions of this confederation are not set up in this world.</div>}
            {c.club_competitions.length > 0 && <table className="data"><thead><tr><th>Club competition</th><th>Holder</th><th className="num">Editions</th></tr></thead>
              <tbody>{c.club_competitions.map((k: J) => (
                <tr key={k.code}><td><Link to={`/international/club/${k.confed}/${k.code}`}>{k.name}</Link></td>
                  <td>{k.holder ? <><Team t={k.holder} /> <span className="muted small">{k.holder_season}</span></> : <span className="muted">—</span>}</td>
                  <td className="num">{k.editions}</td></tr>))}</tbody></table>}
            {c.national_team_competitions.length > 0 && <div className="small" style={{ marginTop: 8 }}>
              <span className="muted">National teams: </span>
              {c.national_team_competitions.map((t: J, i: number) => (
                <span key={i}>{i > 0 && " · "}<Link to={t.nl ? `/international/nations-league/${t.nl}` : `/international/nt/${t.comp_id}`}>{t.name}</Link></span>))}
            </div>}
          </Card>))}
      </div>
      <Card title={h.ranking.name} right={<Link to="/international/rankings" className="small">Full ranking</Link>}>
        <div className="muted small"><Status s={h.ranking.status} /> {h.ranking.status}</div>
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
      <PageHeader title={c.name} crumbs={[{ label: "International", to: "/international" }, { label: confed ?? "" }, { label: c.name }]}
                  chips={<><span className="chip">{confed}</span><span className="pill">{c.label}</span></>}
                  actions={<SeasonSelect seasons={c.seasons} value={c.season} onChange={setSeason} />} />
      <Facts items={[["Edition", c.label], ["Participants", c.participants.filter((p: J) => p.club).length],
        ["Vacant berths", c.participants.filter((p: J) => !p.club).length], ["Dates", reg.dates_status || "—"]]} />
      {c.note && <div className="muted pad">{c.note}</div>}
      <Tabs tabs={["Rounds", "Participants", "Places", "Coefficients", "Winners", "Regulation"]} active={tab} onChange={setTab} />
      {tab === "Rounds" && c.rounds.map((r: J) => (
        <Card key={r.id} title={`${r.id}${r.zone ? ` · zone ${r.zone}` : ""}${r.path ? ` · path ${r.path}` : ""}`}
              right={<span className="small muted">{r.state} · {r.dates.map((d: J) => d.from === d.to ? d.from : `${d.from}–${d.to}`).join(", ")}
                {r.dates_official ? "" : " (projected)"}</span>}>
          {r.table && <Table rows={r.table} />}
          {r.groups && <div className="grid2">{r.groups.map((g: J[], i: number) => <div key={i}><div className="small muted">Group {String.fromCharCode(65 + i)}</div><Table rows={g} /></div>)}</div>}
          {r.ties && <table className="data"><tbody>{r.ties.map((t: J, i: number) => (
            <tr key={i}><td><Team t={t.a} /></td><td className="muted">v</td><td><Team t={t.b} /></td>
              <td>{t.winner ? <>→ <Team t={t.winner} /> <span className="muted small">{t.decided_by}</span></> : <span className="muted small">to be played</span>}</td></tr>))}</tbody></table>}
          {r.byes?.length > 0 && <div className="small muted">Byes: {r.byes.map((b: J) => b.name).join(", ")}</div>}
          {!r.table && !r.groups && r.matches.length > 0 && <Matches rows={r.matches} />}
          {r.state === "not drawn yet" && <div className="muted small">Not drawn yet.</div>}
        </Card>))}
      {tab === "Participants" && (
        <table className="data"><thead><tr><th>Club</th><th>Association</th><th>Enters</th><th>Reached</th><th>Qualification basis</th></tr></thead>
          <tbody>{c.participants.map((p: J, i: number) => (
            <tr key={i}><td><Team t={p.club} /></td><td>{p.assoc_name || p.assoc}</td><td className="mono small">{p.enters}</td><td className="mono small">{p.reached ?? "—"}</td>
              <td className="small">{p.route}: {p.basis}{p.reason ? <span className="muted"> — {p.reason}</span> : null}</td></tr>))}</tbody></table>)}
      {tab === "Places" && (
        <table className="data"><thead><tr><th>Association</th><th className="num">Places</th><th className="num">Filled</th><th className="num">Vacant</th></tr></thead>
          <tbody>{c.places.map((p: J) => (
            <tr key={p.assoc}><td>{p.assoc_name || p.assoc}</td><td className="num">{p.places}</td><td className="num">{p.filled}</td><td className="num">{p.vacant}</td></tr>))}</tbody></table>)}
      {tab === "Coefficients" && <Coefficients co={c.coefficients} />}
      {tab === "Winners" && (
        <table className="data"><thead><tr><th>Edition</th><th>Winner</th><th>Runner-up</th><th>Source</th></tr></thead>
          <tbody>{c.history.map((h: J, i: number) => (
            <tr key={i}><td>{h.label}</td><td><Team t={h.winner} /></td><td>{h.runner_up ? <Team t={h.runner_up} /> : "—"}</td>
              <td className="small">{h.source === "simulated" ? <span className="chip">simulated</span> : <span className="chip">real (data)</span>} <span className="muted">{h.basis}</span></td></tr>))}</tbody></table>)}
      {tab === "Regulation" && (
        <Card title={reg.name || "Regulation"} right={<span className="small muted">checked {reg.checked_on}</span>}>
          <table className="data"><tbody>{Object.entries(reg.status).filter(([k]) => !k.endsWith("_note")).map(([k, v]: J) => (
            <tr key={k}><td>{k.replace(/_/g, " ")}</td><td><Status s={v} /></td><td className="small muted">{reg.status[`${k}_note`] ?? ""}</td></tr>))}</tbody></table>
          <div className="small"><b>Sources</b><ul>{reg.sources.map((s: string, i: number) => <li key={i} className="muted">{s}</li>)}</ul></div>
        </Card>)}
    </div>
  );
}

function Coefficients({ co }: { co: J }) {
  if (!co) return null;
  return (
    <div className="grid2">
      <Card title="Associations"><div className="small muted">{co.associations_status}</div>
        {co.associations.length > 0 && <table className="data"><tbody>{co.associations.map((a: J) => (
          <tr key={a.assoc}><td className="num">{a.rank}</td><td>{a.assoc_name || a.assoc}</td><td className="num">{a.coefficient.toFixed(3)}</td></tr>))}</tbody></table>}</Card>
      <Card title="Clubs (seeding values)"><div className="small muted"><Status s={co.status} /> {co.note}</div>
        {co.clubs.length === 0 ? <div className="muted small">No club values for this view.</div> :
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
      <PageHeader title={`${confed} coefficients`} crumbs={[{ label: "International", to: "/international" }, { label: `${confed} coefficients` }]}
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
  const { data: t, error } = useApi(`/api/international/nt/${comp}`, { season }, [tick]);
  if (!t) return <Loading error={error} loading />;
  if (t.error) return <div className="notice error">{t.error}</div>;
  const head = <PageHeader title={t.name} crumbs={[{ label: "International", to: "/international" }, { label: t.name }]}
                           chips={<><span className="pill">{t.season}</span><Status s={t.status} /></>}
                           actions={<SeasonSelect seasons={t.seasons} value={t.season} onChange={setSeason} />} />;
  if (t.kind === "playoff") {
    return (
      <div>{head}
        <p className="small"><Status s={t.status} /> {t.status}</p>
        <Facts items={[["Entrants", t.entrants.length], ["Qualified", t.qualified.map((q: J) => q.name).join(", ") || "—"]]} />
        <Card title="Paths">{t.paths.map((p: J[], i: number) => <div key={i} className="small">Path {i + 1}: {p.map((x: J) => x.name).join(", ")}</div>)}</Card>
        {t.rounds.map((r: J, i: number) => <Card key={i} title={r.name}><Matches rows={r.matches} /></Card>)}
      </div>);
  }
  return (
    <div>{head}
      <Facts items={[["Dates", `${t.start}${t.end ? ` – ${t.end}` : ""}`], ["Hosts", t.hosts.map((x: J) => x.name).join(", ") || "—"],
        ["Field", t.field], ["Phase", t.phase], ["Winner", t.winner ? <Team t={t.winner} /> : "—"]]} />
      <p className="small"><Status s={t.status} /> {t.note} {t.source && <span className="muted">Source: {t.source}</span>}</p>
      <Tabs tabs={["Groups", "Matches", "Entrants", "Qualifiers"]} active={tab} onChange={setTab} />
      {tab === "Groups" && (t.groups.length === 0 ? <div className="muted pad">The finals have not been drawn yet.</div> :
        <div className="grid2">{t.groups.map((g: J[], i: number) => <Card key={i} title={`Group ${String.fromCharCode(65 + i)}`}><Table rows={g} /></Card>)}</div>)}
      {tab === "Matches" && <Matches rows={t.matches} />}
      {tab === "Entrants" && (t.entrants.length === 0 ? <div className="muted pad">No team has qualified yet.</div> :
        <table className="data"><thead><tr><th>Team</th><th>Qualified via</th></tr></thead>
          <tbody>{t.entrants.map((e: J, i: number) => <tr key={i}><td><Link to={`/national-team/${e.team.id}`}>{e.team.name}</Link></td><td className="small">{e.via}</td></tr>)}</tbody></table>)}
      {tab === "Qualifiers" && (t.qualifiers.length === 0 ? <div className="muted pad">No qualifiers: entry by invitation, automatic places or a Nations League.</div> :
        <table className="data"><thead><tr><th>Qualifiers</th><th>Confederation</th><th className="num">Slots</th><th>Start</th><th>Phase</th></tr></thead>
          <tbody>{t.qualifiers.map((q: J) => <tr key={q.comp_id}><td><Link to={`/competition/${q.comp_id}`}>{q.name}</Link></td><td>{q.confed}</td>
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
      <PageHeader title={n.name} crumbs={[{ label: "International", to: "/international" }, { label: n.name }]}
                  chips={<><span className="pill">{n.season}–{String((n.season + 1) % 100).padStart(2, "0")}</span><Status s={n.status} /></>}
                  actions={<SeasonSelect seasons={n.seasons} value={n.season} onChange={setSeason} />} />
      <Facts items={[["Phase", n.phase], ["Winner", n.winner ? <Team t={n.winner} /> : "—"], ["Promoted", n.promoted.length], ["Relegated", n.relegated.length]]} />
      <p className="small"><Status s={n.status} /> {n.note} <span className="muted">Composition: {n.composition}. {n.promotion_rule}.</span></p>
      <Tabs tabs={n.leagues.map((x: J) => x.league)} active={L.league} onChange={setLeague} />
      <div className="grid2">{L.groups.map((g: J[], i: number) => <Card key={i} title={`League ${L.league} · group ${i + 1}`}><Table rows={g} /></Card>)}</div>
      {n.finals.length > 0 && <Card title="Finals">{n.finals.map((r: J, i: number) => <div key={i}><div className="small muted">{r.name}</div><Matches rows={r.matches} /></div>)}</Card>}
      {n.history.length > 0 && <Card title="Winners"><table className="data"><tbody>{n.history.map((h: J) => (
        <tr key={h.season}><td>{h.season}</td><td><Team t={h.winner} /></td><td><Team t={h.runner_up} /></td><td className="small muted">{h.source}</td></tr>))}</tbody></table></Card>}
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
      <PageHeader title={r.name} crumbs={[{ label: "International", to: "/international" }, { label: "Ranking" }]}
                  actions={<select aria-label="Confederation" value={confed} onChange={(e) => { setConfed(e.target.value); setPage(1); }}>
                    <option value="">All confederations</option>{["UEFA", "CONMEBOL", "CONCACAF", "AFC", "CAF", "OFC"].map((c) => <option key={c} value={c}>{c}</option>)}</select>} />
      <p className="small"><Status s={r.status} /> {r.status}{r.as_of ? ` · as of ${r.as_of}` : ""}</p>
      <table className="data"><thead><tr><th className="num">#</th><th>Team</th><th>Confed.</th><th className="num">Elo</th><th className="num">Change</th></tr></thead>
        <tbody>{r.rows.map((x: J) => (
          <tr key={x.team.id}><td className="num">{x.pos}</td><td><Link to={`/national-team/${x.team.id}`}>{x.team.name}</Link></td><td>{x.confed}</td>
            <td className="num">{x.elo}</td><td className={`num ${x.change > 0 ? "win" : x.change < 0 ? "loss" : "muted"}`}>{x.change == null ? "—" : x.change > 0 ? `▲${x.change}` : x.change < 0 ? `▼${-x.change}` : "="}</td></tr>))}</tbody></table>
      <div className="toolbar"><button disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><span className="muted small">Page {page} / {pages}</span>
        <button disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button></div>
    </div>
  );
}

/** Club page block: the club's international competitions with the basis of each entry. */
export function ClubInternational({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data } = useApi(`/api/clubs/${id}/international`, undefined, [tick]);
  if (!data || data.rows.length === 0) return null;
  return (
    <Card title="International competitions">
      <table className="data"><tbody>{data.rows.map((r: J, i: number) => (
        <tr key={i}><td><Link to={`/international/club/${r.confed}/${r.code}`}>{r.name}</Link> <span className="muted small">{r.label}</span></td>
          <td className="mono small">{r.reached ?? r.enters}</td><td>{r.winner ? <span className="chip">winner</span> : ""}</td>
          <td className="small muted">{r.basis}</td></tr>))}</tbody></table>
    </Card>
  );
}

/** National-team page block: Nations League per edition, finals entered with their basis, ranking history. */
export function TeamInternational({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data: t } = useApi(`/api/national-teams/${id}/international`, undefined, [tick]);
  if (!t) return null;
  return (
    <div className="grid2">
      <Card title="Nations League">{t.nations_league.length === 0 ? <div className="muted small">Not in a Nations League.</div> :
        <table className="data"><tbody>{t.nations_league.map((x: J, i: number) => (
          <tr key={i}><td><Link to={`/international/nations-league/${x.key}`}>{x.key}</Link> {x.season}</td><td>League {x.league}</td>
            <td className="small">{x.promoted ? "promoted" : x.relegated ? "relegated" : ""}</td></tr>))}</tbody></table>}</Card>
      <Card title="Tournament entries">{t.finals.length === 0 ? <div className="muted small">No finals tournament yet.</div> :
        <table className="data"><tbody>{t.finals.map((x: J, i: number) => (
          <tr key={i}><td><Link to={`/international/nt/${x.comp_id}`}>{x.name}</Link> {x.season}</td><td className="small muted">{x.via}</td></tr>))}</tbody></table>}</Card>
      <Card title="Ranking history">{t.ranking_history.length === 0 ? <div className="muted small">No ranking snapshot yet.</div> :
        <table className="data"><tbody>{t.ranking_history.map((x: J) => <tr key={x.date}><td className="num">{x.date}</td><td className="num">#{x.rank}</td></tr>)}</tbody></table>}</Card>
    </div>
  );
}
