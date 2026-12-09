import { DirectorActions } from "./transfers";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, J, useApi } from "./api";
import {
  AssocLink, Card, ClubLink, Col, CompLink, fmt, Loading, MONTHS, NotImplemented, PlayerLink, Rating, ServerTable,
  Tabs, useTable, useWorld, Facts, PageHeader } from "./ui";
import { ClubInternational, TeamInternational } from "./international";
import { ClubContractsView, ClubFinanceView, ClubManagementView, ClubTransfersView, NewsList, PersonBusiness, PersonCareer, RegistrationView, StaffMarket } from "./business";
import { FormatPanel, KnockoutView, PyramidView, StageBar, StageTable, StatusPill } from "./formats";

// ------------------------------------------------------------------------------------------------ world setup
export function Setup() {
  const { status, refresh } = useWorld();
  const [scale, setScale] = useState("small");
  const [mode, setMode] = useState("synthetic");
  const [seed, setSeed] = useState(1);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const nav = useNavigate();
  const scales: J = status?.scales ?? {};
  const create = async () => {
    setBusy("Generating world…"); setErr("");
    try { await api("/api/world/new", { body: { mode, scale, seed } }); refresh(); nav("/career/new"); }
    catch (e: J) { setErr(e.message); } finally { setBusy(""); }
  };
  const load = async (name: string) => {
    setBusy(`Loading ${name}…`); setErr("");
    try { await api("/api/world/load", { body: { name } }); refresh(); nav("/"); }
    catch (e: J) { setErr(e.message); } finally { setBusy(""); }
  };
  return (
    <div className="grid2">
      <Card title="New world">
        <label>Database
          <select value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="synthetic">Synthetic World</option>
            {(status?.modes ?? []).includes("hybrid") && <option value="hybrid">Hybrid World — real clubs and players where available, synthetic elsewhere</option>}
            {(status?.modes ?? []).includes("real") && <option value="real">Real Database — only countries with real data</option>}
          </select>
        </label>
        {mode === "synthetic" && <p className="muted">All players, clubs and competitions are <b>synthetic</b>: generated for development, not real people.</p>}
        {mode !== "synthetic" && <p className="muted">Real clubs and players come from a locally imported Transfermarkt-derived dataset (licence unverified, local use only).
          Abilities are <b>estimates</b> from market value; managers are synthetic; {mode === "real" ? "only the covered countries have football." : "uncovered countries are filled with synthetic clubs."}</p>}
        <label>Database size {mode === "real" && <span className="muted">(ignored in Real mode)</span>}
          <select value={scale} disabled={mode === "real"} onChange={(e) => setScale(e.target.value)}>
            {Object.entries(scales).map(([k, v]: [string, J]) => (
              <option key={k} value={k}>{k} — {fmt(v.clubs)} clubs, ≈{fmt(v.approx_persons)} people</option>
            ))}
          </select>
        </label>
        <label>Seed
          <input type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value))} />
        </label>
        <button className="primary" disabled={!!busy} onClick={create}>Create world</button>
        {busy && <div className="muted pad">{busy}</div>}
        {err && <div className="notice error">{err}</div>}
      </Card>
      <Card title="Saved worlds">
        {(status?.saves ?? []).length === 0 && <div className="muted">No saves yet.</div>}
        <table className="data">
          <tbody>
            {(status?.saves ?? []).map((s: J) => (
              <tr key={s.name}><td>{s.name}</td><td className="muted">{s.modified}</td>
                <td style={{ textAlign: "right" }}><button disabled={!!busy} onClick={() => load(s.name)}>Load</button></td></tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ dashboard
export function Home() {
  const { tick } = useWorld();
  const ov = useApi("/api/overview", undefined, [tick]);
  const confs = useApi("/api/confederations", undefined, []);
  const o = ov.data;
  return (
    <div>
      <PageHeader title="Football world" tile={false} chips={o && <><span className="chip">{o.data_origin}</span><span className="mono">{o.date}</span></>} />
      <Loading error={ov.error} />
      {o && (
        <>
          {o.data_origin === "synthetic" && (
            <div className="notice warn">Synthetic world: names, ratings and clubs are generated, not real data.</div>
          )}
          {o.real_data && (
            <div className="notice warn"><b>{o.data_origin === "hybrid" ? "Hybrid" : "Real"} world.</b> {fmt(o.real_data.real_persons)} real players in {fmt(o.real_data.clubs)} real clubs / {o.real_data.leagues} leagues
              (Transfermarkt-derived, licence unverified). Abilities are estimates from market value; {fmt(o.real_data.synthetic_persons)} synthetic people (managers{o.data_origin === "hybrid" ? " and uncovered countries" : ""}).</div>
          )}
          <Facts items={[["Associations", o.counts.associations], ["Competitions", o.counts.competitions], ["Clubs", fmt(o.counts.clubs)],
              ["Active players", fmt(o.counts.players_active)], ["Played", fmt(o.counts.matches_played)],
              ["Scheduled", fmt(o.counts.matches_scheduled)], ["Today", fmt(o.matches_today)],
              ["In season", `${o.associations_in_season} / ${o.counts.associations}`]]} />
          <div className="grid2">
            <Card title="Confederations">
              <table className="data"><thead><tr><th>Confederation</th><th style={{ textAlign: "right" }}>Associations</th><th style={{ textAlign: "right" }}>Clubs</th></tr></thead>
                <tbody>
                  {(confs.data ?? []).map((c: J) => (
                    <tr key={c.id}><td><Link to={`/confederation/${c.id}`}><b>{c.code}</b></Link> <span className="muted">{c.name}</span></td>
                      <td style={{ textAlign: "right" }}>{c.associations}</td><td style={{ textAlign: "right" }}>{fmt(c.clubs)}</td></tr>
                  ))}
                </tbody></table>
            </Card>
            <Card title="Latest champions">
              {o.recent_champions.length === 0
                ? <div className="muted">No season has finished yet. Advance time to play the first seasons.</div>
                : <table className="data"><tbody>
                    {o.recent_champions.map((c: J, i: number) => (
                      <tr key={i}><td><CompLink id={c.competition_id} name={c.competition} /></td><td className="muted">{c.label}</td>
                        <td><ClubLink id={c.champion_id} name={c.champion} /></td><td style={{ textAlign: "right" }}>{c.points} pts</td></tr>
                    ))}
                  </tbody></table>}
            </Card>
          </div>
          <Card title="Status of the simulation">
            <ul className="plain">{o.notes.map((n: string) => <li key={n}>{n}</li>)}</ul>
          </Card>
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ associations
export function Associations() {
  const { id } = useParams();
  const confed = Number(id ?? 0);
  const [q, setQ] = useState("");
  const t = useTable("name");
  const confs = useApi("/api/confederations", undefined, []);
  const title = confed ? (confs.data ?? []).find((c: J) => c.id === confed) : null;
  const cols: Col[] = [
    { key: "name", label: "Association", sort: "name", render: (r) => <AssocLink id={r.id} name={r.name} /> },
    { key: "code", label: "Code", sort: "code", width: 70 },
    { key: "confed", label: "Confederation", render: (r) => <Link to={`/confederation/${r.confed_id}`}>{r.confed}</Link> },
    { key: "clubs", label: "Clubs", sort: "clubs", align: "right" },
    { key: "state", label: "Season" },
    { key: "next_start", label: "Next season starts" },
  ];
  return (
    <div>
      <h1>{title ? `${title.code} — ${title.name}` : "All national associations"}</h1>
      <div className="toolbar"><input placeholder="Filter associations…" value={q} onChange={(e) => { setQ(e.target.value); t.reset(); }} /></div>
      <ServerTable url="/api/associations" params={{ confed, q }} columns={cols} sort={t.sort} order={t.order} onSort={t.onSort}
                   page={t.page} onPage={t.setPage} size={30} />
    </div>
  );
}

export function AssociationPage() {
  const { id } = useParams();
  const { tick } = useWorld();
  const { data: a, error } = useApi(`/api/associations/${id}`, undefined, [tick]);
  const [tab, setTab] = useState("Competitions");
  const t = useTable("name");
  if (!a) return <Loading error={error} loading />;
  const cal = a.calendar;
  return (
    <div>
      <PageHeader title={a.name} crumbs={[{ label: "Associations", to: "/associations" }, { label: a.confed, to: `/confederation/${a.confed_id}` }, { label: a.name }]}
                  chips={<><span className="pill">{a.code}</span><span className="chip">{cal.state}</span>{a.national_team?.team_id && <Link to={`/national-team/${a.national_team.team_id}`}>National team (#{a.national_team.elo})</Link>}</>} />
      <Facts items={[["Season starts (typical)", MONTHS[cal.season_start_month]], ["Current / last season", cal.current_or_last_season ?? "—"],
        ["Next season starts", cal.next_season_starts], ["Clubs", fmt(a.clubs)], ["Active players (nationality)", fmt(a.players_of_nationality)]]} />
      <Tabs tabs={["Competitions", "Pyramid", "Clubs", "Players", "Registration", "National team"]} active={tab} onChange={setTab} />
      {tab === "Pyramid" && <PyramidView aid={a.id} tick={tick} />}
      {tab === "Competitions" && (
        <table className="data"><thead><tr><th>Competition</th><th>Type</th><th>Tier</th><th style={{ textAlign: "right" }}>Clubs</th><th>Simulation</th></tr></thead>
          <tbody>{a.competitions.map((c: J) => (
            <tr key={c.id}><td><CompLink id={c.id} name={c.name} /></td><td>{c.kind}</td><td>{c.tier}</td>
              <td style={{ textAlign: "right" }}>{c.kind === "league" ? c.clubs : "—"}</td>
              <td>{c.simulated ? <span className="pill ok">simulated</span> : <span className="pill todo">not implemented</span>}</td></tr>
          ))}</tbody></table>
      )}
      {tab === "Clubs" && <ServerTable url="/api/clubs" params={{ assoc: a.id }} sort={t.sort} order={t.order} onSort={t.onSort}
        page={t.page} onPage={t.setPage} columns={[
          { key: "name", label: "Club", sort: "name", render: (r) => <ClubLink id={r.id} name={r.name} /> },
          { key: "competition", label: "Competition", render: (r) => <CompLink id={r.comp_id} name={r.competition} /> },
          { key: "reputation", label: "Reputation", sort: "reputation", align: "right" }]} />}
      {tab === "Players" && <PlayerTable fixed={{ nation: a.id }} />}
      {tab === "Registration" && <RegistrationView aid={a.id} />}
      {tab === "National team" && <NotImplemented>National teams, their squads and fixtures are planned for a later phase.</NotImplemented>}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ competition
function scoreText(l: J) {
  if (!l.played) return "vs";
  return `${l.hg} – ${l.ag}${l.extra_time ? " aet" : ""}${l.pens ? ` (${l.pens[0]}–${l.pens[1]} pens)` : ""}`;
}

function GroupsView({ g }: { g: J }) {
  if (!g || !g.groups?.length) return <div className="muted pad">{g?.note ?? "Loading…"}</div>;
  return (
    <div>
      <div className="muted small">Season {g.season} · {g.format_origin}</div>
      <div className="grid-groups">
        {g.groups.map((gr: J) => (
          <div key={gr.group} className="card"><header><h3>{gr.name}</h3></header>
            <div className="body"><table className="data table-league"><thead><tr><th>#</th><th>Club</th><th>P</th><th>W</th><th>D</th><th>L</th><th>GD</th><th>Pts</th></tr></thead>
              <tbody>{gr.rows.map((r: J) => (
                <tr key={r.club_id} className={r.advances ? "zone-up" : ""}><td>{r.pos}</td><td><ClubLink id={r.club_id} name={r.club} /></td>
                  <td>{r.played}</td><td>{r.won}</td><td>{r.drawn}</td><td>{r.lost}</td><td>{r.gd}</td><td><b>{r.pts}</b></td></tr>))}</tbody></table></div></div>))}
      </div>
      <div className="muted small">{g.rule}</div>
    </div>
  );
}

function CupView({ c, id, b, s, mt, g }: { c: J; id?: string; b: J; s?: number; mt: J; g?: J }) {
  const [tab, setTab] = useState(c.has_groups ? "Groups" : "Bracket");
  return (
    <>
      <Tabs tabs={c.has_groups ? ["Groups", "Bracket", "History"] : ["Bracket", "History"]} active={tab} onChange={setTab} />
      {tab === "Groups" && <GroupsView g={g as J} />}
      {tab === "Bracket" && (!b || !b.rounds?.length ? <div className="muted pad">{b?.note ?? "Loading…"}</div> : (
        <div>
          <div className="muted small">Season {b.season} · {b.state} · {b.entrants} clubs · {b.format_note}</div>
          {b.rounds.map((r: J) => (
            <div key={r.round} className="card"><header><h3>{r.name}</h3><span className="muted small">{r.ties.length} tie(s)</span></header>
              <div className="body"><table className="data"><tbody>{r.ties.map((t: J) => (
                <tr key={t.tie}>
                  <td style={{ textAlign: "right" }}><ClubLink id={t.a_id} name={t.a} /></td>
                  <td style={{ textAlign: "center", whiteSpace: "nowrap" }}>{t.legs.map((l: J, i: number) => <div key={i}>{l.played && l.match_id ? <Link to={`/match/${l.match_id}`}>{scoreText(l)}</Link> : scoreText(l)}</div>)}
                    {t.aggregate && <div className="muted small">agg {t.aggregate[0]}–{t.aggregate[1]}</div>}</td>
                  <td><ClubLink id={t.b_id} name={t.b} /></td>
                  <td className="muted small">{t.winner ? <>→ <b>{t.winner}</b></> : t.legs[0].date}</td></tr>))}</tbody></table></div></div>))}
        </div>))}
      {tab === "History" && (c.champions.length === 0 ? <div className="muted pad">No completed seasons yet.</div> :
        <table className="data"><thead><tr><th>Season</th><th>Winner</th><th>Runner-up</th></tr></thead>
          <tbody>{c.champions.map((h: J) => (<tr key={h.season}><td>{h.label}</td><td><ClubLink id={h.champion_id} name={h.champion} /></td><td>{h.runner_up}</td></tr>))}</tbody></table>)}
    </>
  );
}

export function CompetitionPage() {
  const { id } = useParams();
  const { tick } = useWorld();
  const { data: c, error } = useApi(`/api/competitions/${id}`, undefined, [tick]);
  const [tab, setTab] = useState("Table");
  const [season, setSeason] = useState<number | undefined>(undefined);
  const [round, setRound] = useState(0);
  const [stage, setStage] = useState<number | undefined>(undefined);
  const mt = useTable("name");
  const layout = c?.layout ?? "league";
  const isCup = layout === "cup" || layout === "groups_cup";
  const isLeague = layout === "league";
  const isPlayoff = layout === "playoff";
  const hasGroupsOnly = layout === "groups";
  const stageInfo = useApi(c?.simulated && isLeague ? `/api/competitions/${id}/standings` : null, { season }, [tick]);
  const stages: J[] = stageInfo.data?.stages ?? [];
  const pick = stage !== undefined && stages[stage] ? stages[stage] : null;
  const tableStage = pick && pick.has_table ? String(stage) : undefined;
  const standings = useApi(c?.simulated && isLeague && tableStage !== undefined ? `/api/competitions/${id}/standings` : null, { season, stage: tableStage }, [tick]);
  const bracket = useApi(isCup ? `/api/competitions/${id}/bracket` : null, { season }, [tick]);
  const groups = useApi(c?.has_groups ? `/api/competitions/${id}/groups` : null, { season }, [tick]);
  const scorers = useApi(c?.simulated && isLeague && tab === "Top scorers" ? `/api/competitions/${id}/scorers` : null, { season }, [tick, tab]);
  if (!c) return <Loading error={error} loading />;
  const s = tableStage !== undefined ? standings.data : stageInfo.data;
  const koStage = pick && pick.type === "knockout";
  return (
    <div>
      <PageHeader title={c.name} crumbs={[{ label: "Associations", to: "/associations" }, ...(c.assoc_id ? [{ label: c.assoc, to: `/association/${c.assoc_id}` }] : []), { label: c.name }]}
                  chips={<><span className="chip">{c.kind}</span><span className="chip">tier {c.tier}</span>{c.origin && <span className="chip">{c.origin}</span>}{c.existence && <span className="chip">{c.existence}</span>}{c.format && <StatusPill status={c.format.status} />}</>} />
      {c.format_reliability && <p className="muted small">Format: {c.format_reliability}.</p>}
      {!c.simulated ? <NotImplemented>{c.note}</NotImplemented> : (
        <>
          <div className="toolbar">
            <label className="inline">Season
              <select value={season ?? ""} onChange={(e) => { setSeason(e.target.value ? Number(e.target.value) : undefined); setRound(0); setStage(undefined); mt.reset(); }}>
                <option value="">latest</option>
                {c.seasons.map((x: J) => <option key={x.season} value={x.season}>{x.label}</option>)}
              </select>
            </label>
            {s?.label && <span className="muted">Showing {s.label}</span>}
          </div>
          {isCup && <CupView c={c} id={id} b={bracket.data} s={season} mt={mt} g={groups.data} />}
          {hasGroupsOnly && <><Tabs tabs={["Groups", "Matches"]} active={tab === "Matches" ? "Matches" : "Groups"} onChange={setTab} />
            {tab !== "Matches" && <GroupsView g={groups.data as J} />}</>}
          {!isCup && !isLeague && !hasGroupsOnly && !isPlayoff && <div className="muted small">{c.format_note}</div>}
          {isPlayoff && <Tabs tabs={["Bracket", "Matches", "Format"]} active={["Matches", "Format"].includes(tab) ? tab : "Bracket"} onChange={setTab} />}
          {isPlayoff && !["Matches", "Format"].includes(tab) && <KnockoutView cid={id!} season={season} tick={tick} empty={c.note} />}
          {isLeague && <Tabs tabs={["Table", "Matches", "Top scorers", "History", "Format"]} active={tab} onChange={setTab} />}
          {isLeague && tab === "Table" && <>
            <StageBar stages={stages} active={pick ? stage : s?.stage?.index} onPick={(i) => setStage(i)} />
            {koStage ? <KnockoutView cid={id!} season={stageInfo.data?.season} stage={stage} tick={tick} /> : <StageTable s={s} />}
          </>}
          {(isLeague || isPlayoff) && tab === "Format" && <FormatPanel f={c.format} s={s} />}
          {!isCup && (tab === "Matches" || layout === "matches") && (!hasGroupsOnly || tab === "Matches") && (
            <>
              <div className="toolbar"><label className="inline">Round
                <input type="number" min={0} max={s?.rounds ?? 0} value={round} onChange={(e) => { setRound(Number(e.target.value)); mt.reset(); }} /> <span className="muted">0 = all</span></label></div>
              <ServerTable url={`/api/competitions/${id}/matches`} params={{ season: s?.season ?? season, round }} sort="" page={mt.page} onPage={mt.setPage} size={30}
                columns={[{ key: "date", label: "Date", width: 110 }, { key: "round", label: "Rd", width: 50 },
                  { key: "home", label: "Home", render: (r) => <ClubLink id={r.home_id} name={r.home} />, align: "right" },
                  { key: "score", label: "Score", align: "center", width: 80, render: (r) => r.played ? <Link to={`/match/${r.id}`}><b>{r.hg} – {r.ag}</b></Link> : <span className="muted">vs</span> },
                  { key: "away", label: "Away", render: (r) => <ClubLink id={r.away_id} name={r.away} /> }]} />
            </>
          )}
          {isLeague && tab === "Top scorers" && (
            <table className="data"><thead><tr><th>Player</th><th>Club</th><th>Apps</th><th>Min</th><th>Goals</th><th>Assists</th><th>xG</th><th>Shots</th><th title="Average match rating">Avg</th></tr></thead>
              <tbody>{(scorers.data?.rows ?? []).map((r: J) => (
                <tr key={r.person_id}><td><PlayerLink id={r.person_id} name={r.name} /></td><td><ClubLink id={r.club_id} name={r.club} /></td>
                  <td>{r.apps}</td><td>{fmt(r.minutes)}</td><td><b>{r.goals}</b></td><td>{r.assists}</td><td>{r.xg.toFixed(1)}</td><td>{r.shots}</td><td>{r.rating?.toFixed(2) ?? "–"}</td></tr>))}
                {scorers.data && scorers.data.rows.length === 0 && <tr><td colSpan={9} className="muted pad">No goals scored yet in this season.</td></tr>}
              </tbody></table>
          )}
          {isLeague && tab === "History" && (
            c.champions.length === 0 ? <div className="muted pad">No completed seasons yet.</div> :
              <table className="data"><thead><tr><th>Season</th><th>Champion</th><th style={{ textAlign: "right" }}>Points</th></tr></thead>
                <tbody>{c.champions.map((h: J) => (
                  <tr key={h.season}><td>{h.label}</td><td><ClubLink id={h.champion_id} name={h.champion} /></td><td style={{ textAlign: "right" }}>{h.points}</td></tr>))}</tbody></table>
          )}
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ club
function AcademyTable({ rows, retired }: { rows: J[]; retired?: boolean }) {
  return (
    <div className="wide-table"><table className="data"><thead><tr><th>Name</th><th>Pos</th><th>Age</th><th title="Public perceived rating">Rating</th>
      <th>Career apps</th><th>Goals</th><th>{retired ? "Retired" : "Now at"}</th></tr></thead>
      <tbody>{rows.map((p: J) => (<tr key={p.id}><td><PlayerLink id={p.id} name={p.name} /></td><td>{p.position}</td><td>{p.age}</td>
        <td><Rating value={p.perceived} /></td><td>{p.career_apps}</td><td>{p.career_goals}</td>
        <td>{retired || p.retired_on ? p.retired_on : p.club_id ? <ClubLink id={p.club_id} name={p.club} /> : "no club"}</td></tr>))}</tbody></table></div>
  );
}

function AcademyView({ id }: { id: string }) {
  const { tick } = useWorld();
  const { data: a, error } = useApi(`/api/clubs/${id}/academy`, undefined, [tick]);
  const [year, setYear] = useState<number>();
  if (!a) return <Loading error={error} loading />;
  const intake = a.intakes.find((i: J) => i.year === year) ?? a.intakes[0];
  return (
    <div>
      <Card title="Academy and facilities">
        <p className="muted small">{a.note}</p>
        <Facts items={[...Object.entries(a.facilities).map(([k, v]) => [k, v ?? "not set yet"] as [string, any]), ["Recruitment reach", a.reach]]} />
      </Card>
      <Card title="Youth intakes">
        {!intake ? <div className="muted">No youth intake yet: it comes when the national season turns over.</div> : <>
          <div className="toolbar">{a.intakes.map((i: J) => (
            <button key={i.year} className={intake.year === i.year ? "on" : ""} onClick={() => setYear(i.year)}>{i.year} ({i.count})</button>))}</div>
          <AcademyTable rows={intake.players} />
        </>}
      </Card>
      <Card title={`Academy graduates with senior appearances (${a.graduates_total})`}>
        {a.graduates.length === 0 ? <div className="muted">None yet.</div> : <AcademyTable rows={a.graduates} />}
      </Card>
      <Card title={`Retired players of the club (${a.retired_total})`}>
        {a.retired.length === 0 ? <div className="muted">None yet.</div> : <AcademyTable rows={a.retired} retired />}
      </Card>
    </div>
  );
}

const ATTR_BLOCKS = ["technical", "goalkeeping", "mental", "physical"];

function DevelopmentCard({ d }: { d: J }) {
  const h: J[] = d.history;
  const shown = h.length > 9 ? [h[0], ...h.slice(h.length - 8)] : h;
  const last = h[h.length - 1];
  const blocks = last ? ATTR_BLOCKS.filter((b) => last.attributes[b]) : [];
  const mean = (o: Record<string, number>) => Object.values(o).reduce((s, v) => s + v, 0) / Object.values(o).length;
  const c = d.career, t = d.training;
  return (
    <Card title="Career and development">
      <Facts items={[["Seasons", c.seasons], ["Apps (starts)", `${c.apps} (${c.starts})`], ["Minutes", fmt(c.minutes)], ["Goals", c.goals], ["Assists", c.assists],
        ["Cards", `${c.yellow}/${c.red}`], ["Clean sheets", c.clean_sheets], ["Average rating", c.rating?.toFixed(2) ?? "–"]]} />
      {c.clubs.length > 0 && <p className="small">Clubs: {c.clubs.map((x: J, i: number) => <span key={x.id}>{i > 0 && ", "}<ClubLink id={x.id} name={x.name} /></span>)}</p>}
      {d.academy && <p className="small">Academy: <ClubLink id={d.academy.club_id} name={d.academy.club} />, joined {d.academy.joined}</p>}
      {t && <p className="small">{t.squad} · training: {t.focus}, {t.intensity} load{t.learning && <> · {t.learning.stage} position {t.learning.role}</>}</p>}
      {shown.length < 2 ? <div className="muted small">The attribute history grows with each season (one record a year).</div> :
        <div className="wide-table"><table className="data"><thead><tr><th>Public estimate</th>{shown.map((x) => <th key={x.date}>{x.date.slice(0, 7)}<div className="muted">age {x.age}</div></th>)}</tr></thead>
          <tbody>
            <tr><td><b>Perceived rating</b></td>{shown.map((x) => <td key={x.date}><Rating value={x.rating} /></td>)}</tr>
            {blocks.map((b) => (<tr key={b}><td>{b} (average)</td>{shown.map((x) => <td key={x.date}>{mean(x.attributes[b]).toFixed(1)}</td>)}</tr>))}
            {blocks.flatMap((b) => Object.keys(last.attributes[b]).map((a) => (<tr key={b + a}><td className="muted">{words(a)}</td>
              {shown.map((x) => <td key={x.date}>{x.attributes[b][a]}</td>)}</tr>)))}
          </tbody></table></div>}
    </Card>
  );
}

function Availability({ a }: { a?: J }) {
  if (!a) return null;
  return <>{a.injured_until && <span className="chip" title={`Injured until ${a.injured_until}`}>injured</span>}
    {a.suspended && <span className="chip" title={`${a.suspended.matches} match(es), ${a.suspended.competition}`}>suspended</span>}</>;
}

export function ClubPage() {
  const { id } = useParams();
  const { tick } = useWorld();
  const navigate = useNavigate();
  const { data: c, error } = useApi(`/api/clubs/${id}`, undefined, [tick]);
  const isTeam = !c && !!error && /^\d+$/.test(id ?? "") && String(id).startsWith("1970");   // Kind.TEAM ids are national teams
  if (isTeam) { navigate(`/national-team/${id}`, { replace: true }); return null; }
  const squad = useApi(`/api/clubs/${id}/squad`, undefined, [tick]);
  const [sortKey, setSortKey] = useState("position");
  const [view, setView] = useState("Overview");
  if (!c) return <Loading error={error} loading />;
  const order: J = { GK: 0, DEF: 1, MID: 2, FWD: 3 };
  const rows = [...(squad.data?.rows ?? [])].sort((a: J, b: J) =>
    sortKey === "position" ? order[a.position] - order[b.position] || a.name.localeCompare(b.name)
      : sortKey === "age" ? a.age - b.age : sortKey === "perceived" ? b.perceived - a.perceived : a.name.localeCompare(b.name));
  return (
    <div>
      <PageHeader title={c.name} crumbs={[{ label: "Associations", to: "/associations" }, { label: c.assoc, to: `/association/${c.assoc_id}` },
                  ...(c.comp_id ? [{ label: c.competition, to: `/competition/${c.comp_id}` }] : []), { label: c.name }]}
                  chips={<><AssocLink id={c.assoc_id} name={c.assoc} /><span>·</span><CompLink id={c.comp_id} name={c.competition} />{c.origin && <span className="chip">{c.origin}</span>}</>} />
      <Facts items={[["Reputation (1–99)", c.reputation], ...(c.table?.row ? [[`${c.table.label} · ${c.table.row.pts} pts`, `#${c.table.row.pos}`] as [string, any]] : []),
        ["Manager", c.staff.find((s: J) => s.role === "Manager")?.name ?? "—"], ["Squad size", squad.data?.rows.length ?? "…"]]} />
      {c.completeness && <p className="small"><span className="chip">{c.completeness.category}</span> {c.completeness.real_players} real / {c.completeness.synthetic_players} synthetic players. <span className="muted">{c.completeness.note}</span></p>}
      {c.coverage && <Card title="Incomplete data coverage"><p className="small">{c.coverage.note}</p>
        <p className="muted small">Club source: {c.coverage.source}. Squad: {c.coverage.squad} (labelled synthetic).</p></Card>}
      <Tabs tabs={["Overview", "Academy", "Management", "Finances", "Contracts", "Transfers", "News"]} active={view} onChange={setView} />
      {view === "Academy" && <AcademyView id={String(id)} />}
      {view === "Management" && <ClubManagementView id={String(id)} />}
      {view === "Finances" && <ClubFinanceView id={String(id)} />}
      {view === "Contracts" && <ClubContractsView id={String(id)} />}
      {view === "Transfers" && <ClubTransfersView id={String(id)} />}
      {view === "News" && <NewsList club={Number(id)} />}
      {view === "Overview" && <div className="grid2">
        <Card title="Squad" right={<span className="muted small">Sort by </span>}>
          <div className="toolbar">{["position", "name", "age", "perceived"].map((k) => (
            <button key={k} className={sortKey === k ? "on" : ""} onClick={() => setSortKey(k)}>{k}</button>))}</div>
          <table className="data"><thead><tr><th>Pos</th><th>Name</th><th>Age</th><th>Nation</th><th title="Public perceived rating">Rating</th><th>Apps</th><th>Goals</th><th>Ast</th><th title="Average match rating this season">Avg</th></tr></thead>
            <tbody>{rows.map((p: J) => (
              <tr key={p.id}><td>{p.position}</td><td><PlayerLink id={p.id} name={p.name} /> <Availability a={p.availability} /></td><td>{p.age}</td><td><AssocLink id={p.nation_id} name={p.nation} /></td>
                <td><Rating value={p.perceived} /></td><td>{p.season_stats?.apps ?? "–"}</td><td>{p.season_stats?.goals ?? "–"}</td><td>{p.season_stats?.assists ?? "–"}</td><td>{p.season_stats?.rating?.toFixed(2) ?? "–"}</td></tr>))}</tbody></table>
        </Card>
        <div>
          <Card title="Staff">
            <table className="data"><tbody>{c.staff.map((s: J) => (
              <tr key={s.id}><td><PlayerLink id={s.id} name={s.name} /></td><td>{s.role}</td><td>{s.age}</td></tr>))}</tbody></table>
          </Card>
          <Card title="Recent results">
            {c.recent_matches.length === 0 ? <div className="muted">No matches played yet.</div> :
              <table className="data"><tbody>{c.recent_matches.map((m: J, i: number) => (
                <tr key={i}><td className="muted">{m.date}</td><td style={{ textAlign: "right" }}><ClubLink id={m.home_id} name={m.home} /></td>
                  <td style={{ textAlign: "center" }}><Link to={`/match/${m.id}`}><b>{m.hg} – {m.ag}</b></Link></td><td><ClubLink id={m.away_id} name={m.away} /></td></tr>))}</tbody></table>}
          </Card>
          <ClubInternational id={String(id)} />
        </div>
      </div>}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ players
export function PlayerTable({ fixed = {} }: { fixed?: Record<string, J> }) {
  const [f, setF] = useState<Record<string, J>>({ q: "", position: "", age_min: "", age_max: "", perceived_min: "", status: "active" });
  const t = useTable("name");
  const set = (k: string, v: J) => { setF({ ...f, [k]: v }); t.reset(); };
  const cols: Col[] = [
    { key: "name", label: "Name", sort: "name", render: (r) => <PlayerLink id={r.id} name={r.name} /> },
    { key: "position", label: "Pos", sort: "position", width: 60 },
    { key: "age", label: "Age", sort: "age", align: "right", width: 60 },
    { key: "nation", label: "Nationality", render: (r) => <AssocLink id={r.nation_id} name={r.nation} /> },
    { key: "club", label: "Club", render: (r) => <ClubLink id={r.club_id} name={r.club} /> },
    { key: "perceived", label: "Rating", sort: "perceived", align: "right", render: (r) => <Rating value={r.perceived} /> },
    { key: "apps", label: "Apps", align: "right", render: (r) => r.season_stats?.apps ?? "–" },
    { key: "goals", label: "Goals", align: "right", render: (r) => r.season_stats?.goals ?? "–" },
  ];
  return (
    <div>
      <div className="toolbar filters">
        <input placeholder="Search name…" value={f.q} onChange={(e) => set("q", e.target.value)} />
        <select value={f.position} onChange={(e) => set("position", e.target.value)}><option value="">All positions</option>
          {["GK", "DEF", "MID", "FWD"].map((p) => <option key={p}>{p}</option>)}</select>
        <input className="num" placeholder="Age ≥" value={f.age_min} onChange={(e) => set("age_min", e.target.value.replace(/\D/g, ""))} />
        <input className="num" placeholder="Age ≤" value={f.age_max} onChange={(e) => set("age_max", e.target.value.replace(/\D/g, ""))} />
        <input className="num" placeholder="Rating ≥" value={f.perceived_min} onChange={(e) => set("perceived_min", e.target.value.replace(/\D/g, ""))} />
        <select value={f.status} onChange={(e) => set("status", e.target.value)}>
          <option value="active">Active</option><option value="free">Free agents</option><option value="former">Former players</option><option value="all">All</option></select>
      </div>
      <ServerTable url="/api/players" params={{ ...f, ...fixed }} columns={cols} sort={t.sort} order={t.order} onSort={t.onSort} page={t.page} onPage={t.setPage} />
    </div>
  );
}

export function PlayersPage() {
  return <div><h1>Players</h1><PlayerTable /></div>;
}

export function StaffPage() {
  const [q, setQ] = useState("");
  const [role, setRole] = useState("");
  const [tab, setTab] = useState("Directory");
  const t = useTable("name");
  return (
    <div>
      <h1>Staff</h1>
      <Tabs tabs={["Directory", "Job market"]} active={tab} onChange={setTab} />
      {tab === "Job market" && <StaffMarket />}
      {tab === "Directory" && <>
        <div className="toolbar"><input placeholder="Search name…" value={q} onChange={(e) => { setQ(e.target.value); t.reset(); }} />
          <select value={role} onChange={(e) => { setRole(e.target.value); t.reset(); }}><option value="">All roles</option><option>Manager</option><option>Scout</option><option value="director of football">Director of football</option>
            <option value="assistant manager">Assistant manager</option><option value="youth coach">Youth coach</option><option value="head of medical">Head of medical</option></select></div>
        <ServerTable url="/api/staff" params={{ q, role }} sort="" page={t.page} onPage={t.setPage} columns={[
          { key: "name", label: "Name", render: (r) => <PlayerLink id={r.id} name={r.name} /> }, { key: "role", label: "Role" },
          { key: "age", label: "Age", align: "right" }, { key: "club", label: "Club", render: (r) => <ClubLink id={r.club_id} name={r.club} /> },
          { key: "nation", label: "Nationality" }]} />
      </>}
    </div>
  );
}

const words = (k: string) => k.replace(/^gk_/, "").replace(/_/g, " ");

function ProfileCard({ p }: { p: J }) {
  return (
    <Card title="Attributes (public estimate, 1-20)" right={<span className="chip">{p.model}</span>}>
      <p className="muted small">{p.note} Margin about ±{p.uncertainty}. Data: {p.data_tier}.</p>
      <p>Role <b>{p.role}</b> · style <b>{p.styles.join(" / ")}</b> · foot {p.foot}{p.height_cm ? <> · {p.height_cm} cm</> : null} · outlook {p.outlook[0]}–{p.outlook[1]}</p>
      {p.observed && <p className="small">Match record: {p.observed.source}, season ending {p.observed.season_ended}, {p.observed.minutes} minutes
        {p.observed.performance_percentile != null && <>, performance rank {p.observed.performance_percentile}/100 in the role</>}. <span className="muted">{p.observed.note}</span></p>}
      <div className="attr-cols">
        {Object.entries(p.attributes as Record<string, Record<string, number>>).map(([block, attrs]) => (
          <table className="data" key={block}><thead><tr><th>{block}</th><th style={{ textAlign: "right" }}></th></tr></thead>
            <tbody>{Object.entries(attrs).map(([k, v]) => (<tr key={k}><td>{words(k)}</td><td style={{ textAlign: "right" }}><Rating value={v} /></td></tr>))}</tbody></table>))}
      </div>
    </Card>
  );
}

export function PersonPage() {
  const { id } = useParams();
  const { tick } = useWorld();
  const { data: p, error } = useApi(`/api/persons/${id}`, undefined, [tick]);
  if (!p) return <Loading error={error} loading />;
  const isPlayer = p.kind === "player";
  return (
    <div>
      <PageHeader title={p.name} crumbs={[{ label: "Players", to: "/players" }, ...(p.club_id ? [{ label: p.club, to: `/club/${p.club_id}` }] : []), { label: p.name }]}
                  chips={<><span className="pill">{isPlayer ? "Player" : p.role}</span><span className="pill">{p.status}</span><ClubLink id={p.club_id} name={p.club} /><span>·</span><AssocLink id={p.nation_id} name={p.nation} /><span className="chip">{p.origin}</span>{isPlayer && <Link to={`/compare?ids=${id}`}>Compare</Link>}</>} />
      <Facts items={[[`Age (born ${p.born})`, p.age], [isPlayer ? "Position" : "Role", isPlayer ? p.position : p.role], ["Nationality", p.nation],
        ...(isPlayer ? [["Perceived rating ±3", <Rating value={p.perceived} />] as [string, any]] : []),
        ...(p.free_since ? [["Without a club since", p.free_since] as [string, any]] : []),
        ...(p.retired_on ? [["Retired from playing", p.retired_on] as [string, any]] : [])]} />
      <div className="grid2">
        <Card title="Public information">
          <p className="muted small">{p.perceived_note ?? "Public profile."} Data origin: <b>{p.origin}</b> — {p.origin_note}</p>
          <p>Club: <ClubLink id={p.club_id} name={p.club} /> <Availability a={p.availability} /></p>
        </Card>
        <Card title="Scouting report"><NotImplemented>{p.scouting.note}</NotImplemented></Card>
      </div>
      <DirectorActions p={p} />
      {p.profile && <ProfileCard p={p.profile} />}
      {p.development && <DevelopmentCard d={p.development} />}
      <div className="grid2">
        <Card title="Citizenships">
          <ul className="plain">{p.citizenships?.map((c: J, i: number) => (<li key={i}><AssocLink id={c.assoc_id} name={c.nation} /> <span className="muted small">({c.basis})</span></li>))}</ul>
        </Card>
        <Card title="International record">
          {p.coach_of ? <p>Head coach of <Link to={`/national-team/${p.coach_of.team_id}`}>{p.coach_of.nation}</Link></p> : null}
          {p.international?.teams.length ? (<><table className="data"><thead><tr><th>Team</th><th>Caps</th><th>Goals</th><th>Minutes</th></tr></thead>
            <tbody>{p.international.teams.map((t: J) => (<tr key={t.team_id}><td><Link to={`/national-team/${t.team_id}`}>{t.nation}</Link></td><td>{t.caps}</td><td>{t.goals}</td><td>{fmt(t.minutes)}</td></tr>))}</tbody></table>
            <div className="muted small">{p.international.rule}</div></>) : <div className="muted">No international appearances.</div>}
        </Card>
      </div>
      {p.recent_matches?.length > 0 && <Card title="Recent matches">
        <table className="data"><thead><tr><th>Date</th><th>Match</th><th>Min</th><th>G</th><th>A</th><th>Rating</th></tr></thead>
          <tbody>{p.recent_matches.map((m: J) => (<tr key={m.id}><td>{m.date}</td><td><Link to={`/match/${m.id}`}>{m.home} {m.hg} – {m.ag} {m.away}</Link></td>
            <td>{m.minutes}</td><td>{m.goals}</td><td>{m.assists}</td><td><b>{m.rating.toFixed(1)}</b></td></tr>))}</tbody></table>
      </Card>}
      {isPlayer && <PersonBusiness id={String(id)} />}
      {!isPlayer && <PersonCareer id={String(id)} />}
      <Card title="Season statistics (by club, competition and season)">
        {p.season_history.length === 0 ? <div className="muted">No recorded appearances yet.</div> :
          <div className="wide-table"><table className="data"><thead><tr><th>Season</th><th>Club</th><th>Competition</th>
            <th title="Appearances (started)">Apps</th><th>Min</th><th>G</th><th>A</th><th>xG</th><th>xA</th><th title="Shots (on target)">Shots</th>
            <th title="Passes, accuracy">Passes</th><th title="Key passes">KP</th><th title="Dribbles completed / attempted">Drb</th><th title="Tackles">Tkl</th>
            <th title="Interceptions">Int</th><th title="Duels won / contested">Duels</th><th title="Yellow / red cards">Cards</th>
            {p.position === "GK" && <><th>Saves</th><th title="Goals conceded">Conc</th></>}<th title="Clean sheets">CS</th><th title="Average rating">Avg</th></tr></thead>
            <tbody>{p.season_history.map((h: J, i: number) => (
              <tr key={i}><td>{h.label}</td><td><ClubLink id={h.club_id} name={h.club} /></td><td><CompLink id={h.comp_id} name={h.competition} /></td>
                <td>{h.apps} ({h.starts})</td><td>{fmt(h.minutes)}</td><td>{h.goals}</td><td>{h.assists}</td><td>{h.xg.toFixed(1)}</td><td>{h.xa.toFixed(1)}</td>
                <td>{h.shots} ({h.sot})</td><td>{fmt(h.passes)}{h.passes ? ` · ${Math.round(100 * h.passes_ok / h.passes)}%` : ""}</td><td>{h.key_passes}</td>
                <td>{h.dribbles_ok}/{h.dribbles}</td><td>{h.tackles}</td><td>{h.interceptions}</td><td>{h.duels_won}/{h.duels}</td><td>{h.yellow}/{h.red}</td>
                {p.position === "GK" && <><td>{h.saves}</td><td>{h.conceded}</td></>}<td>{h.clean_sheets}</td><td><b>{h.rating?.toFixed(2) ?? "–"}</b></td></tr>))}</tbody></table></div>}
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ national teams
export function NationalTeamsPage() {
  const { tick } = useWorld();
  const [confed, setConfed] = useState(0);
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const meta = useApi("/api/confederations", undefined, []);
  const r = useApi("/api/national-teams", { confed_id: confed || undefined, q: q || undefined, page, size: 60 }, [tick, confed, q, page]);
  return (
    <div>
      <PageHeader title="National teams" crumbs={[{ label: "National teams" }]} chips={<span className="chip">rating: Elo (synthetic approximation)</span>} />
      <div className="toolbar">
        <label className="inline">Confederation
          <select value={confed} onChange={(e) => { setConfed(Number(e.target.value)); setPage(1); }}>
            <option value={0}>all</option>
            {(meta.data?.rows ?? meta.data ?? []).map?.((c: J) => <option key={c.id} value={c.id}>{c.code}</option>)}
          </select></label>
        <input placeholder="Filter by name" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
      </div>
      <Loading error={r.error} />
      {r.data && (
        <>
          <table className="data"><thead><tr><th>#</th><th>Team</th><th>Conf.</th><th style={{ textAlign: "right" }}>Rating</th><th style={{ textAlign: "right" }}>Peak</th>
            <th>P</th><th>W</th><th>D</th><th>L</th><th>GF</th><th>GA</th></tr></thead>
            <tbody>{r.data.rows.map((t: J) => (
              <tr key={t.team_id} className={t.active ? "" : "muted"}><td>{t.rank}</td><td><Link to={`/national-team/${t.team_id}`}>{t.name}</Link>{!t.active && <span className="chip">inactive</span>}</td>
                <td>{t.confed}</td><td style={{ textAlign: "right" }}><b>{t.elo}</b></td><td style={{ textAlign: "right" }}>{t.peak}</td>
                <td>{t.games}</td><td>{t.won}</td><td>{t.drawn}</td><td>{t.lost}</td><td>{t.gf}</td><td>{t.ga}</td></tr>))}</tbody></table>
          <div className="pager"><button disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
            <span className="muted">Page {r.data.page} · {r.data.total} teams</span>
            <button disabled={page * r.data.size >= r.data.total} onClick={() => setPage(page + 1)}>Next</button></div>
          <div className="muted small">{r.data.rating}</div>
        </>)}
    </div>
  );
}

export function NationalTeamPage() {
  const { id } = useParams();
  const { tick } = useWorld();
  const { data: t, error } = useApi(`/api/national-teams/${id}`, undefined, [tick]);
  const [tab, setTab] = useState("Squad");
  if (!t) return <Loading error={error} loading />;
  const rec = t.record;
  return (
    <div>
      <PageHeader title={`${t.name} national team`} crumbs={[{ label: "National teams", to: "/national-teams" }, { label: t.name }]}
                  chips={<><span className="pill">{t.code}</span><span className="chip">{t.confed}</span><AssocLink id={t.assoc_id} name="Association" /></>} />
      <Facts items={[["Rating (Elo)", t.elo], ["World rank", `#${t.rank}`], ["Peak", t.peak], ["Record (W-D-L)", `${rec.won}-${rec.drawn}-${rec.lost}`],
        ["Goals", `${rec.gf}:${rec.ga}`], ["Head coach", <PlayerLink id={t.coach.id} name={t.coach.name} />]]} />
      {t.inactive_note && <NotImplemented>{t.inactive_note}</NotImplemented>}
      <Tabs tabs={["Squad", "Matches", "Tournaments", "International", "Most capped", "Coaches"]} active={tab} onChange={setTab} />
      {tab === "International" && <TeamInternational id={String(id)} />}
      {tab === "Squad" && (t.squad.length === 0 ? <div className="muted pad">{t.squad_note}</div> :
        <><div className="muted small">{t.squad_note}</div>
          <table className="data"><thead><tr><th>Player</th><th>Pos</th><th>Age</th><th>Club</th><th>Rating ±3</th></tr></thead>
            <tbody>{t.squad.map((p: J) => (<tr key={p.id}><td><PlayerLink id={p.id} name={p.name} /></td><td>{p.position}</td><td>{p.age}</td>
              <td><ClubLink id={p.club_id} name={p.club} /></td><td><Rating value={p.perceived} /></td></tr>))}</tbody></table></>)}
      {tab === "Matches" && (t.recent_matches.length === 0 ? <div className="muted pad">No matches played yet.</div> :
        <table className="data"><thead><tr><th>Date</th><th>Competition</th><th style={{ textAlign: "right" }}>Home</th><th>Score</th><th>Away</th></tr></thead>
          <tbody>{t.recent_matches.map((m: J, i: number) => (<tr key={i}><td>{m.date}</td><td><CompLink id={m.comp_id} name={m.competition} /></td>
            <td style={{ textAlign: "right" }}><ClubLink id={m.home_id} name={m.home} /></td>
            <td style={{ textAlign: "center" }}>{m.id ? <Link to={`/match/${m.id}`}><b>{m.hg} – {m.ag}</b></Link> : <b>{m.hg} – {m.ag}</b>}{m.extra_time ? " aet" : ""}{m.pens ? ` (${m.pens[0]}–${m.pens[1]} pens)` : ""}</td>
            <td><ClubLink id={m.away_id} name={m.away} /></td></tr>))}</tbody></table>)}
      {tab === "Tournaments" && (t.tournaments.length === 0 ? <div className="muted pad">No finals tournament played yet.</div> :
        <table className="data"><thead><tr><th>Season</th><th>Competition</th><th>Result</th></tr></thead>
          <tbody>{t.tournaments.map((h: J, i: number) => (<tr key={i}><td>{h.season}</td><td><CompLink id={h.comp_id} name={h.competition} /></td><td>{h.result}{h.state === "in progress" ? " (in progress)" : ""}</td></tr>))}</tbody></table>)}
      {tab === "Most capped" && (t.most_capped.length === 0 ? <div className="muted pad">No caps yet.</div> :
        <table className="data"><thead><tr><th>Player</th><th>Caps</th><th>Goals</th><th>Minutes</th></tr></thead>
          <tbody>{t.most_capped.map((p: J) => (<tr key={p.id}><td><PlayerLink id={p.id} name={p.name} /></td><td>{p.caps}</td><td>{p.goals}</td><td>{fmt(p.minutes)}</td></tr>))}</tbody></table>)}
      {tab === "Coaches" && (
        <table className="data"><thead><tr><th>Coach</th><th>From</th><th>To</th></tr></thead>
          <tbody>{t.coach_history.map((c: J, i: number) => (<tr key={i}><td><PlayerLink id={c.person_id} name={c.name} /></td><td>{c.from}</td><td>{c.to ?? "present"}</td></tr>))}</tbody></table>)}
      <div className="muted small">Coaches are synthetic: no real manager data is imported.</div>
    </div>
  );
}

/** REAL football history (martj42/international_results + OpenFootball, CC0) - separate from the history of the simulated world. */
export function HistoryPage() {
  const [tab, setTab] = useState("International");
  const [team, setTeam] = useState("");
  const [tournament, setTournament] = useState("");
  const [country, setCountry] = useState("");
  const [season, setSeason] = useState("");
  const [from, setFrom] = useState("");
  const [page, setPage] = useState(0);
  const sum = useApi("/api/history/summary", undefined, []);
  const tours = useApi("/api/history/tournaments", undefined, []);
  const intl = useApi("/api/history/international", { team, tournament, year_from: from ? Number(from) : undefined, limit: 50, offset: page * 50 }, [team, tournament, from, page, tab]);
  const clubs = useApi("/api/history/clubs", { country, season, team, limit: 50, offset: page * 50 }, [country, season, team, page, tab]);
  const s = sum.data;
  const r = tab === "International" ? intl.data : clubs.data;
  return (
    <div>
      <PageHeader title="Real football history" crumbs={[{ label: "History" }]} chips={<span className="chip">real records · separate from the simulation</span>} />
      <Loading error={sum.error} />
      {s && !s.available && <div className="notice">Real history is not built yet. {s.how_to_build}</div>}
      {s?.available && (
        <div className="muted small" style={{ marginBottom: 8 }}>
          International: {s.international.matches.toLocaleString()} matches {s.international.from}–{s.international.to}, {s.international.goals_with_scorer.toLocaleString()} goals with scorer, {s.international.shootouts} shootouts. {s.international.scope}.<br />
          Clubs (OpenFootball): {s.clubs.matches.toLocaleString()} matches, {s.clubs.countries} countries, seasons {s.clubs.first_season}–{s.clubs.last_season}. {s.clubs.scope}.<br />
          Sources: {s.sources.map((x: J) => `${x.name}/${x.file} @${String(x.version).slice(0, 7)} (${x.licence}, ${x.imported})`).join("; ")}
        </div>)}
      <div className="tabs">{["International", "Clubs"].map((t) => <button key={t} className={tab === t ? "active" : ""} onClick={() => { setTab(t); setPage(0); }}>{t}</button>)}</div>
      <div className="toolbar">
        <input placeholder={tab === "International" ? "National team (exact name)" : "Club (exact name)"} value={team} onChange={(e) => { setTeam(e.target.value); setPage(0); }} />
        {tab === "International" ? (
          <>
            <select value={tournament} onChange={(e) => { setTournament(e.target.value); setPage(0); }}>
              <option value="">all tournaments</option>
              {(tours.data ?? []).slice(0, 40).map((t: J) => <option key={t.tournament} value={t.tournament}>{t.tournament} ({t.n})</option>)}
            </select>
            <input placeholder="From year" value={from} onChange={(e) => { setFrom(e.target.value.replace(/\D/g, "")); setPage(0); }} style={{ width: 90 }} />
          </>
        ) : (
          <>
            <input placeholder="Country (e.g. England)" value={country} onChange={(e) => { setCountry(e.target.value); setPage(0); }} />
            <input placeholder="Season (e.g. 2024/25)" value={season} onChange={(e) => { setSeason(e.target.value); setPage(0); }} style={{ width: 130 }} />
          </>)}
      </div>
      {r && r.items && (
        <>
          <table className="data"><thead><tr><th>Date</th><th>Home</th><th style={{ textAlign: "center" }}>Score</th><th>Away</th><th>{tab === "International" ? "Tournament" : "Competition"}</th></tr></thead>
            <tbody>{r.items.map((m: J, i: number) => (
              <tr key={i}><td>{m.date}</td><td>{m.home}{m.home_reserve ? <span className="chip">reserve</span> : null}</td><td style={{ textAlign: "center" }}><b>{m.hg}–{m.ag}</b></td>
                <td>{m.away}{m.away_reserve ? <span className="chip">reserve</span> : null}</td><td>{tab === "International" ? `${m.tournament}${m.neutral ? " (neutral)" : ""}` : `${m.competition} ${m.season}`}</td></tr>))}</tbody></table>
          <div className="pager"><button disabled={page <= 0} onClick={() => setPage(page - 1)}>Previous</button>
            <span className="muted">{r.total.toLocaleString()} matches · page {page + 1}</span>
            <button disabled={(page + 1) * 50 >= r.total} onClick={() => setPage(page + 1)}>Next</button></div>
          <div className="muted small">Source: {r.source} · licence {r.licence}. Real records; not part of any simulated world.</div>
        </>)}
    </div>
  );
}
