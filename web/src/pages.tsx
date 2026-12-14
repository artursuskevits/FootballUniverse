import { ClubHistoryView } from "./world";
import { country, date, N_, srv, t } from "./i18n";
import { Crest, Flag } from "./gfx";
import { Availability } from "./player";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, J, useApi } from "./api";
import {
  AssocLink, Card, ClubLink, Col, CompLink, fmt, Loading, MONTHS, NotImplemented, PlayerLink, Rating, ServerTable,
  Tabs, useTable, useWorld, Facts, PageHeader, Hero, Pos, Res } from "./ui";
import { ClubInternational, TeamInternational } from "./international";
import { ClubContractsView, ClubFinanceView, ClubManagementView, ClubTransfersView, NewsList, RegistrationView, StaffMarket } from "./business";
import { FormatPanel, KnockoutView, PyramidView, StageBar, StageTable, StatusPill } from "./formats";

// ------------------------------------------------------------------------------------------------ world setup
// ------------------------------------------------------------------------------------------------ dashboard
export function Home() {
  const { tick } = useWorld();
  const ov = useApi("/api/overview", undefined, [tick]);
  const confs = useApi("/api/confederations", undefined, []);
  const o = ov.data;
  return (
    <div>
      <PageHeader title={t("Football world")} tile={false} chips={o && <><span className="chip">{srv(o.data_origin)}</span><span>{date(o.date)}</span></>} />
      <Loading error={ov.error} />
      {o && (
        <>
          {o.data_origin === "synthetic"
            ? <div className="notice">{t("Synthetic world: names, ratings and clubs are generated, not real data.")}</div>
            : o.real_data && <div className="notice">{t("{real} real players and {synthetic} synthetic people. Data is derived from Transfermarkt (licence unverified); abilities are estimates from market value.", { real: fmt(o.real_data.real_persons), synthetic: fmt(o.real_data.synthetic_persons) })}</div>}
          <Facts items={[[t("Associations"), fmt(o.counts.associations)], [t("Competitions"), fmt(o.counts.competitions)], [t("Clubs"), fmt(o.counts.clubs)],
              [t("Active players"), fmt(o.counts.players_active)], [t("Matches played"), fmt(o.counts.matches_played)],
              [t("Matches scheduled"), fmt(o.counts.matches_scheduled)], [t("Matches today"), fmt(o.matches_today)],
              [t("Countries in season"), `${o.associations_in_season} / ${o.counts.associations}`]]} />
          <div className="grid2">
            <Card title={t("Confederations")}>
              <table className="data"><thead><tr><th>{t("Confederation")}</th><th style={{ textAlign: "right" }}>{t("Associations")}</th><th style={{ textAlign: "right" }}>{t("Clubs")}</th></tr></thead>
                <tbody>
                  {(confs.data ?? []).map((c: J) => (
                    <tr key={c.id}><td><Link to={`/confederation/${c.id}`}><b>{c.code}</b></Link> <span className="muted">{c.name}</span></td>
                      <td style={{ textAlign: "right" }}>{c.associations}</td><td style={{ textAlign: "right" }}>{fmt(c.clubs)}</td></tr>
                  ))}
                </tbody></table>
            </Card>
            <Card title={t("Latest champions")}>
              {o.recent_champions.length === 0
                ? <div className="muted">{t("No season has finished yet. Advance time to play the first seasons.")}</div>
                : <table className="data"><tbody>
                    {o.recent_champions.map((c: J, i: number) => (
                      <tr key={i}><td><CompLink id={c.competition_id} name={c.competition} /></td><td className="muted">{srv(c.label)}</td>
                        <td><ClubLink id={c.champion_id} name={c.champion} /></td><td style={{ textAlign: "right" }}>{c.points}{" "}{t("pts")}</td></tr>
                    ))}
                  </tbody></table>}
            </Card>
          </div>
          <Card title={t("Status of the simulation")}>
            <ul className="plain">{o.notes.map((n: string) => <li key={n}>{srv(n)}</li>)}</ul>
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
  const tbl = useTable("name");
  const confs = useApi("/api/confederations", undefined, []);
  const title = confed ? (confs.data ?? []).find((c: J) => c.id === confed) : null;
  const cols: Col[] = [
    { key: "name", label: t("Association"), sort: "name", render: (r) => <AssocLink id={r.id} name={r.name} /> },
    { key: "code", label: t("Code"), sort: "code", width: 70 },
    { key: "confed", label: t("Confederation"), render: (r) => <Link to={`/confederation/${r.confed_id}`}>{srv(r.confed)}</Link> },
    { key: "clubs", label: t("Clubs"), sort: "clubs", align: "right" },
    { key: "state", label: t("Season") },
    { key: "next_start", label: t("Next season starts") },
  ];
  return (
    <div>
      <h1>{title ? `${title.code} — ${title.name}` : t("All national associations")}</h1>
      <div className="toolbar"><input placeholder={t("Filter associations…")} value={q} onChange={(e) => { setQ(e.target.value); tbl.reset(); }} /></div>
      <ServerTable url="/api/associations" params={{ confed, q }} columns={cols} sort={tbl.sort} order={tbl.order} onSort={tbl.onSort}
                   page={tbl.page} onPage={tbl.setPage} size={30} />
    </div>
  );
}

export function AssociationPage() {
  const { id } = useParams();
  const { tick } = useWorld();
  const { data: a, error } = useApi(`/api/associations/${id}`, undefined, [tick]);
  const [tab, setTab] = useState("Competitions");
  const tbl = useTable("name");
  if (!a) return <Loading error={error} loading />;
  const cal = a.calendar;
  return (
    <div>
      <PageHeader title={country(a.name)} flag={a.name} crumbs={[{ label: t("Associations"), to: "/associations" }, { label: a.confed, to: `/confederation/${a.confed_id}` }, { label: country(a.name) }]}
                  chips={<><span className="pill">{a.code}</span><span className="chip">{srv(cal.state)}</span>{a.national_team?.team_id && <Link to={`/national-team/${a.national_team.team_id}`}>{t("National team (#")}{a.national_team.elo})</Link>}</>} />
      <Facts items={[[t("Season starts (typical)"), MONTHS[cal.season_start_month]], [t("Current / last season"), cal.current_or_last_season ?? "—"],
        [t("Next season starts"), cal.next_season_starts], [t("Clubs"), fmt(a.clubs)], [t("Active players (nationality)"), fmt(a.players_of_nationality)]]} />
      <Tabs tabs={[N_("Competitions"), N_("Pyramid"), N_("Clubs"), N_("Players"), N_("Registration"), N_("National team")]} active={tab} onChange={setTab} />
      {tab === "Pyramid" && <PyramidView aid={a.id} tick={tick} />}
      {tab === "Competitions" && (
        <table className="data"><thead><tr><th>{t("Competition")}</th><th>{t("Type")}</th><th>{t("Tier")}</th><th style={{ textAlign: "right" }}>{t("Clubs")}</th><th>{t("Simulation")}</th></tr></thead>
          <tbody>{a.competitions.map((c: J) => (
            <tr key={c.id}><td><CompLink id={c.id} name={c.name} /></td><td>{srv(c.kind)}</td><td>{c.tier}</td>
              <td style={{ textAlign: "right" }}>{c.kind === "league" ? c.clubs : "—"}</td>
              <td>{c.simulated ? <span className="pill ok">{t("simulated")}</span> : <span className="pill todo">{t("not implemented")}</span>}</td></tr>
          ))}</tbody></table>
      )}
      {tab === "Clubs" && <ServerTable url="/api/clubs" params={{ assoc: a.id }} sort={tbl.sort} order={tbl.order} onSort={tbl.onSort}
        page={tbl.page} onPage={tbl.setPage} columns={[
          { key: "name", label: t("Club"), sort: "name", render: (r) => <ClubLink id={r.id} name={r.name} /> },
          { key: "competition", label: t("Competition"), render: (r) => <CompLink id={r.comp_id} name={r.competition} /> },
          { key: "reputation", label: t("Reputation"), sort: "reputation", align: "right" }]} />}
      {tab === "Players" && <PlayerTable fixed={{ nation: a.id }} />}
      {tab === "Registration" && <RegistrationView aid={a.id} />}
      {tab === "National team" && <NotImplemented>{t("National teams, their squads and fixtures are planned for a later phase.")}</NotImplemented>}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ competition
function scoreText(l: J) {
  if (!l.played) return "vs";
  return `${l.hg} – ${l.ag}${l.extra_time ? " aet" : ""}${l.pens ? ` (${l.pens[0]}–${l.pens[1]} pens)` : ""}`;
}

function GroupsView({ g }: { g: J }) {
  if (!g || !g.groups?.length) return <div className="muted pad">{srv(g?.note ?? t("Loading…"))}</div>;
  return (
    <div>
      <div className="muted small">{t("Season")}{" "}{srv(g.season)} · {g.format_origin}</div>
      <div className="grid-groups">
        {g.groups.map((gr: J) => (
          <div key={gr.group} className="card"><header><h3>{gr.name}</h3></header>
            <div className="body"><table className="data table-league"><thead><tr><th>#</th><th>{t("Club")}</th><th>{t("P|played")}</th><th>{t("W|won")}</th><th>{t("D|drawn")}</th><th>{t("L|lost")}</th><th>{t("GD")}</th><th>{t("Pts")}</th></tr></thead>
              <tbody>{gr.rows.map((r: J) => (
                <tr key={r.club_id} className={r.advances ? "zone-up" : ""}><td>{r.pos}</td><td><ClubLink id={r.club_id} name={r.club} /></td>
                  <td>{r.played}</td><td>{r.won}</td><td>{r.drawn}</td><td>{r.lost}</td><td>{r.gd}</td><td><b>{r.pts}</b></td></tr>))}</tbody></table></div></div>))}
      </div>
      <div className="muted small">{srv(g.rule)}</div>
    </div>
  );
}

function CupView({ c, id, b, s, mt, g }: { c: J; id?: string; b: J; s?: number; mt: J; g?: J }) {
  const [tab, setTab] = useState(c.has_groups ? "Groups" : "Bracket");
  return (
    <>
      <Tabs tabs={c.has_groups ? [N_("Groups"), N_("Bracket"), N_("History")] : [N_("Bracket"), N_("History")]} active={tab} onChange={setTab} />
      {tab === "Groups" && <GroupsView g={g as J} />}
      {tab === "Bracket" && (!b || !b.rounds?.length ? <div className="muted pad">{srv(b?.note ?? t("Loading…"))}</div> : (
        <div>
          <div className="muted small">{t("Season")}{" "}{srv(b.season)} · {srv(b.state)} · {b.entrants}{" "}{t("clubs ·")}{" "}{srv(b.format_note)}</div>
          {b.rounds.map((r: J) => (
            <div key={r.round} className="card"><header><h3>{r.name}</h3><span className="muted small">{r.ties.length}{" "}{t("tie(s)")}</span></header>
              <div className="body"><table className="data"><tbody>{r.ties.map((tt: J) => (
                <tr key={tt.tie}>
                  <td style={{ textAlign: "right" }}><ClubLink id={tt.a_id} name={tt.a} /></td>
                  <td style={{ textAlign: "center", whiteSpace: "nowrap" }}>{tt.legs.map((l: J, i: number) => <div key={i}>{l.played && l.match_id ? <Link to={`/match/${l.match_id}`}>{scoreText(l)}</Link> : scoreText(l)}</div>)}
                    {tt.aggregate && <div className="muted small">{t("agg")}{" "}{tt.aggregate[0]}–{tt.aggregate[1]}</div>}</td>
                  <td><ClubLink id={tt.b_id} name={tt.b} /></td>
                  <td className="muted small">{tt.winner ? <>→ <b>{tt.winner}</b></> : tt.legs[0].date}</td></tr>))}</tbody></table></div></div>))}
        </div>))}
      {tab === "History" && (c.champions.length === 0 ? <div className="muted pad">{t("No completed seasons yet.")}</div> :
        <table className="data"><thead><tr><th>{t("Season")}</th><th>{t("Winner")}</th><th>{t("Runner-up")}</th></tr></thead>
          <tbody>{c.champions.map((h: J) => (<tr key={h.season}><td>{srv(h.label)}</td><td><ClubLink id={h.champion_id} name={h.champion} /></td><td>{h.runner_up}</td></tr>))}</tbody></table>)}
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
      <PageHeader title={srv(c.name)} crumbs={[{ label: t("Associations"), to: "/associations" }, ...(c.assoc_id ? [{ label: country(c.assoc), to: `/association/${c.assoc_id}` }] : []), { label: srv(c.name) }]}
                  chips={<><span className="chip">{srv(c.kind)}</span><span className="chip">{t("tier")}{" "}{c.tier}</span>{c.origin && <span className="chip">{srv(c.origin)}</span>}{c.existence && <span className="chip">{srv(c.existence)}</span>}{c.format && <StatusPill status={c.format.status} />}</>} />
      {c.preseason && <div className="notice">{c.preseason.real
        ? t("Played before your world began on {date}: {real} real results and {sim} matches simulated by the game.", { date: date(c.preseason.until), real: c.preseason.real, sim: c.preseason.simulated })
        : t("The {sim} matches before {date} were simulated by the game: no real results are available for them.", { sim: c.preseason.simulated, date: date(c.preseason.until) })}</div>}
      {c.format_reliability && <p className="muted small">{t("Format:")}{" "}{srv(c.format_reliability)}.</p>}
      {!c.simulated ? <NotImplemented>{srv(c.note)}</NotImplemented> : (
        <>
          <div className="toolbar">
            <label className="inline">{t("Season")}
              <select value={season ?? ""} onChange={(e) => { setSeason(e.target.value ? Number(e.target.value) : undefined); setRound(0); setStage(undefined); mt.reset(); }}>
                <option value="">{t("latest")}</option>
                {c.seasons.map((x: J) => <option key={x.season} value={x.season}>{srv(x.label)}</option>)}
              </select>
            </label>
            {s?.label && <span className="muted">{t("Showing")}{" "}{s.label}</span>}
          </div>
          {isCup && <CupView c={c} id={id} b={bracket.data} s={season} mt={mt} g={groups.data} />}
          {hasGroupsOnly && <><Tabs tabs={[N_("Groups"), N_("Matches")]} active={tab === "Matches" ? "Matches" : "Groups"} onChange={setTab} />
            {tab !== "Matches" && <GroupsView g={groups.data as J} />}</>}
          {!isCup && !isLeague && !hasGroupsOnly && !isPlayoff && <div className="muted small">{srv(c.format_note)}</div>}
          {isPlayoff && <Tabs tabs={[N_("Bracket"), N_("Matches"), N_("Format")]} active={["Matches", "Format"].includes(tab) ? tab : "Bracket"} onChange={setTab} />}
          {isPlayoff && !["Matches", "Format"].includes(tab) && <KnockoutView cid={id!} season={season} tick={tick} empty={c.note} />}
          {isLeague && <Tabs tabs={[N_("Table"), N_("Matches"), N_("Top scorers"), N_("History"), N_("Format")]} active={tab} onChange={setTab} />}
          {isLeague && tab === "Table" && <>
            <StageBar stages={stages} active={pick ? stage : s?.stage?.index} onPick={(i) => setStage(i)} />
            {koStage ? <KnockoutView cid={id!} season={stageInfo.data?.season} stage={stage} tick={tick} /> : <StageTable s={s} />}
          </>}
          {(isLeague || isPlayoff) && tab === "Format" && <FormatPanel f={c.format} s={s} />}
          {!isCup && (tab === "Matches" || layout === "matches") && (!hasGroupsOnly || tab === "Matches") && (
            <>
              <div className="toolbar"><label className="inline">{t("Round")}
                <input type="number" min={0} max={s?.rounds ?? 0} value={round} onChange={(e) => { setRound(Number(e.target.value)); mt.reset(); }} /> <span className="muted">{t("0 = all")}</span></label></div>
              <ServerTable url={`/api/competitions/${id}/matches`} params={{ season: s?.season ?? season, round }} sort="" page={mt.page} onPage={mt.setPage} size={30}
                columns={[{ key: "date", label: t("Date"), width: 110 }, { key: "round", label: t("Rd"), width: 50 },
                  { key: "home", label: t("Home"), render: (r) => <ClubLink id={r.home_id} name={r.home} />, align: "right" },
                  { key: "score", label: t("Score"), align: "center", width: 80, render: (r) => r.played ? <Link to={`/match/${r.id}`}><b>{r.hg} – {r.ag}</b></Link> : <span className="muted">{t("vs")}</span> },
                  { key: "away", label: t("Away"), render: (r) => <ClubLink id={r.away_id} name={r.away} /> }]} />
            </>
          )}
          {isLeague && tab === "Top scorers" && (
            <table className="data"><thead><tr><th>{t("Player")}</th><th>{t("Club")}</th><th>{t("Apps")}</th><th>{t("Min")}</th><th>{t("Goals")}</th><th>{t("Assists")}</th><th>{t("xG")}</th><th>{t("Shots")}</th><th title={t("Average match rating")}>{t("Avg")}</th></tr></thead>
              <tbody>{(scorers.data?.rows ?? []).map((r: J) => (
                <tr key={r.person_id}><td><PlayerLink id={r.person_id} name={r.name} /></td><td><ClubLink id={r.club_id} name={r.club} /></td>
                  <td>{r.apps}</td><td>{fmt(r.minutes)}</td><td><b>{r.goals}</b></td><td>{r.assists}</td><td>{r.xg.toFixed(1)}</td><td>{r.shots}</td><td>{r.rating?.toFixed(2) ?? "–"}</td></tr>))}
                {scorers.data && scorers.data.rows.length === 0 && <tr><td colSpan={9} className="muted pad">{t("No goals scored yet in this season.")}</td></tr>}
              </tbody></table>
          )}
          {isLeague && tab === "History" && (
            c.champions.length === 0 ? <div className="muted pad">{t("No completed seasons yet.")}</div> :
              <table className="data"><thead><tr><th>{t("Season")}</th><th>{t("Champion")}</th><th style={{ textAlign: "right" }}>{t("Points")}</th></tr></thead>
                <tbody>{c.champions.map((h: J) => (
                  <tr key={h.season}><td>{srv(h.label)}</td><td><ClubLink id={h.champion_id} name={h.champion} /></td><td style={{ textAlign: "right" }}>{h.points}</td></tr>))}</tbody></table>
          )}
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ club
function AcademyTable({ rows, retired }: { rows: J[]; retired?: boolean }) {
  return (
    <div className="wide-table"><table className="data"><thead><tr><th>{t("Name")}</th><th>{t("Pos")}</th><th>{t("Age")}</th><th title={t("Public perceived rating")}>{t("Rating")}</th>
      <th>{t("Career apps")}</th><th>{t("Goals")}</th><th>{retired ? t("Retired") : t("Now at")}</th></tr></thead>
      <tbody>{rows.map((p: J) => (<tr key={p.id}><td><PlayerLink id={p.id} name={p.name} /></td><td>{srv(p.position)}</td><td>{p.age}</td>
        <td><Rating value={p.perceived} /></td><td>{p.career_apps}</td><td>{p.career_goals}</td>
        <td>{retired || p.retired_on ? p.retired_on : p.club_id ? <ClubLink id={p.club_id} name={p.club} /> : t("no club")}</td></tr>))}</tbody></table></div>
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
      <Card title={t("Academy and facilities")}>
        <p className="muted small">{srv(a.note)}</p>
        <Facts items={[...Object.entries(a.facilities).map(([k, v]) => [k, v ?? "not set yet"] as [string, any]), [t("Recruitment reach"), a.reach]]} />
      </Card>
      <Card title={t("Youth intakes")}>
        {!intake ? <div className="muted">{t("No youth intake yet: it comes when the national season turns over.")}</div> : <>
          <div className="toolbar">{a.intakes.map((i: J) => (
            <button key={i.year} className={intake.year === i.year ? "on" : ""} onClick={() => setYear(i.year)}>{i.year} ({i.count})</button>))}</div>
          <AcademyTable rows={intake.players} />
        </>}
      </Card>
      <Card title={`Academy graduates with senior appearances (${a.graduates_total})`}>
        {a.graduates.length === 0 ? <div className="muted">{t("None yet.")}</div> : <AcademyTable rows={a.graduates} />}
      </Card>
      <Card title={`Retired players of the club (${a.retired_total})`}>
        {a.retired.length === 0 ? <div className="muted">{t("None yet.")}</div> : <AcademyTable rows={a.retired} retired />}
      </Card>
    </div>
  );
}

export function ClubPage() {
  const { id } = useParams();
  const { tick } = useWorld();
  const navigate = useNavigate();
  const { data: c, error } = useApi(`/api/clubs/${id}`, undefined, [tick]);
  const isTeam = !c && !!error && /^\d+$/.test(id ?? "") && String(id).startsWith("1970");   // Kind.TEAM ids are national teams
  useEffect(() => { if (isTeam) navigate(`/national-team/${id}`, { replace: true }); }, [isTeam, id, navigate]);
  const squad = useApi(`/api/clubs/${id}/squad`, undefined, [tick]);
  const [sortKey, setSortKey] = useState("position");
  const [view, setView] = useState("Overview");
  if (!c) return <Loading error={isTeam ? "" : error} loading />;
  const order: J = { GK: 0, DEF: 1, MID: 2, FWD: 3 };
  const rows = [...(squad.data?.rows ?? [])].sort((a: J, b: J) =>
    sortKey === "position" ? order[a.position] - order[b.position] || b.perceived - a.perceived
      : sortKey === "age" ? a.age - b.age : sortKey === "perceived" ? b.perceived - a.perceived : a.name.localeCompare(b.name));
  const manager = c.staff.find((s: J) => s.role === "Manager");
  const row = c.table?.row;
  const best = rows.length ? Math.round(10 * [...rows].sort((a: J, b: J) => b.perceived - a.perceived).slice(0, 11)
    .reduce((n: number, p: J) => n + p.perceived, 0) / Math.min(11, rows.length)) / 10 : null;
  const age = rows.length ? (rows.reduce((n: number, p: J) => n + p.age, 0) / rows.length).toFixed(1) : null;
  return (
    <div>
      <Hero club={c.name} title={c.name}
        crumbs={[{ label: t("Associations"), to: "/associations" }, { label: country(c.assoc), to: `/association/${c.assoc_id}` },
          ...(c.comp_id ? [{ label: srv(c.competition), to: `/competition/${c.comp_id}` }] : []), { label: c.name }]}
        kicker={<><Flag name={c.assoc} /><AssocLink id={c.assoc_id} name={c.assoc} flag={false} /></>}
        meta={<><CompLink id={c.comp_id} name={c.competition} />{c.origin && <span className="chip">{srv(c.origin)}</span>}</>}
        stats={[...(row ? [[t("League position"), `#${row.pos}`] as [string, any]] : []), [t("Reputation"), c.reputation]]}
        strip={[[t("Head coach"), manager ? <PlayerLink id={manager.id} name={manager.name} /> : "—"],
          [t("Squad size"), squad.data?.rows.length ?? "…"], [t("Best eleven"), best ?? "…"], [t("Average age"), age ?? "…"],
          ...(row ? [[t("Points"), `${row.pts} · ${row.won}-${row.drawn}-${row.lost}`] as [string, any]] : [])]} />
      {c.coverage && <div className="notice warn"><b>{t("Incomplete data coverage")}.</b> {srv(c.coverage.note)}</div>}
      <Tabs tabs={[N_("Overview"), N_("Academy"), N_("Management"), N_("Finances"), N_("Contracts"), N_("Transfers"), N_("History"), N_("News")]} active={view} onChange={setView} />
      {view === "Academy" && <AcademyView id={String(id)} />}
      {view === "Management" && <ClubManagementView id={String(id)} />}
      {view === "Finances" && <ClubFinanceView id={String(id)} />}
      {view === "Contracts" && <ClubContractsView id={String(id)} />}
      {view === "Transfers" && <ClubTransfersView id={String(id)} />}
      {view === "History" && <ClubHistoryView id={String(id)} />}
      {view === "News" && <NewsList club={Number(id)} />}
      {view === "Overview" && <div className="grid-main">
        <Card title={t("Squad")} flush right={<div className="segmented">{([["position", N_("Position")], ["perceived", N_("Rating")], ["age", N_("Age")], ["name", N_("Name")]] as const).map(([k, label]) => (
            <button key={k} className={sortKey === k ? "on" : ""} onClick={() => setSortKey(k)}>{t(label)}</button>))}</div>}>
          {!squad.data ? <Loading error={squad.error} loading /> :
          <div className="wide-table"><table className="data"><thead><tr><th>{t("Pos")}</th><th>{t("Name")}</th><th>{t("Age")}</th><th>{t("Nation")}</th><th title={t("Public perceived rating")}>{t("Rating")}</th><th>{t("Apps")}</th><th>{t("Goals")}</th><th title={t("Assists")}>{t("Ast")}</th><th title={t("Average match rating this season")}>{t("Avg")}</th></tr></thead>
            <tbody>{rows.map((p: J) => (
              <tr key={p.id}><td><Pos value={p.position} /></td><td><PlayerLink id={p.id} name={p.name} /> <Availability a={p.availability} /></td><td>{p.age}</td><td><AssocLink id={p.nation_id} name={p.nation} /></td>
                <td><Rating value={p.perceived} /></td><td>{p.season_stats?.apps ?? "–"}</td><td>{p.season_stats?.goals ?? "–"}</td><td>{p.season_stats?.assists ?? "–"}</td><td>{p.season_stats?.rating?.toFixed(2) ?? "–"}</td></tr>))}</tbody></table></div>}
        </Card>
        <div>
          <Card title={t("Recent results")}>
            {c.recent_matches.length === 0 ? <div className="muted">{t("No matches played yet.")}</div> :
              c.recent_matches.map((m: J) => {
                const home = m.home_id === c.id, mine = home ? m.hg : m.ag, theirs = home ? m.ag : m.hg;
                return (
                  <Link className="result-line" to={`/match/${m.id}`} key={m.id}>
                    <Res value={mine > theirs ? "W" : mine < theirs ? "L" : "D"} />
                    <Crest name={home ? m.away : m.home} size={20} />
                    <span className="who">{home ? m.away : m.home}<small>{home ? t("home") : t("away")} · {date(m.date)}</small></span>
                    <b>{m.hg} – {m.ag}</b>
                  </Link>);
              })}
          </Card>
          <Card title={t("Staff")}>
            <table className="data"><tbody>{c.staff.map((s: J) => (
              <tr key={s.id}><td><PlayerLink id={s.id} name={s.name} /></td><td>{srv(s.role)}</td><td>{s.age}</td></tr>))}</tbody></table>
          </Card>
          <ClubInternational id={String(id)} />
        </div>
      </div>}
      {c.completeness && <p className="muted small">{srv(c.completeness.category)}: {t("{real} real, {synthetic} synthetic players.", { real: c.completeness.real_players, synthetic: c.completeness.synthetic_players })} {srv(c.completeness.note)}</p>}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ players
export function PlayerTable({ fixed = {} }: { fixed?: Record<string, J> }) {
  const [f, setF] = useState<Record<string, J>>({ q: "", position: "", age_min: "", age_max: "", perceived_min: "", status: "active" });
  const tbl = useTable("name");
  const set = (k: string, v: J) => { setF({ ...f, [k]: v }); tbl.reset(); };
  const cols: Col[] = [
    { key: "name", label: t("Name"), sort: "name", render: (r) => <PlayerLink id={r.id} name={r.name} /> },
    { key: "position", label: t("Pos"), sort: "position", width: 60 },
    { key: "age", label: t("Age"), sort: "age", align: "right", width: 60 },
    { key: "nation", label: t("Nationality"), render: (r) => <AssocLink id={r.nation_id} name={r.nation} /> },
    { key: "club", label: t("Club"), render: (r) => <ClubLink id={r.club_id} name={r.club} /> },
    { key: "perceived", label: t("Rating"), sort: "perceived", align: "right", render: (r) => <Rating value={r.perceived} /> },
    { key: "apps", label: t("Apps"), align: "right", render: (r) => r.season_stats?.apps ?? "–" },
    { key: "goals", label: t("Goals"), align: "right", render: (r) => r.season_stats?.goals ?? "–" },
  ];
  return (
    <div>
      <div className="toolbar filters">
        <input placeholder={t("Search name…")} value={f.q} onChange={(e) => set("q", e.target.value)} />
        <select value={f.position} onChange={(e) => set("position", e.target.value)}><option value="">{t("All positions")}</option>
          {["GK", "DEF", "MID", "FWD"].map((p) => <option key={p}>{p}</option>)}</select>
        <input className="num" placeholder={t("Age ≥")} value={f.age_min} onChange={(e) => set("age_min", e.target.value.replace(/\D/g, ""))} />
        <input className="num" placeholder={t("Age ≤")} value={f.age_max} onChange={(e) => set("age_max", e.target.value.replace(/\D/g, ""))} />
        <input className="num" placeholder={t("Rating ≥")} value={f.perceived_min} onChange={(e) => set("perceived_min", e.target.value.replace(/\D/g, ""))} />
        <select value={f.status} onChange={(e) => set("status", e.target.value)}>
          <option value="active">{t("Active")}</option><option value="free">{t("Free agents")}</option><option value="former">{t("Former players")}</option><option value="all">{t("All")}</option></select>
      </div>
      <ServerTable url="/api/players" params={{ ...f, ...fixed }} columns={cols} sort={tbl.sort} order={tbl.order} onSort={tbl.onSort} page={tbl.page} onPage={tbl.setPage} />
    </div>
  );
}

export function PlayersPage() {
  return <div><h1>{t("Players")}</h1><PlayerTable /></div>;
}

export function StaffPage() {
  const [q, setQ] = useState("");
  const [role, setRole] = useState("");
  const [tab, setTab] = useState("Directory");
  const tbl = useTable("name");
  return (
    <div>
      <h1>{t("Staff")}</h1>
      <Tabs tabs={[N_("Directory"), N_("Job market")]} active={tab} onChange={setTab} />
      {tab === "Job market" && <StaffMarket />}
      {tab === "Directory" && <>
        <div className="toolbar"><input placeholder={t("Search name…")} value={q} onChange={(e) => { setQ(e.target.value); tbl.reset(); }} />
          <select value={role} onChange={(e) => { setRole(e.target.value); tbl.reset(); }}><option value="">{t("All roles")}</option><option value="Manager">{t("Manager")}</option><option value="Scout">{t("Scout")}</option><option value="director of football">{t("Director of football")}</option>
            <option value="assistant manager">{t("Assistant manager")}</option><option value="youth coach">{t("Youth coach")}</option><option value="head of medical">{t("Head of medical")}</option></select></div>
        <ServerTable url="/api/staff" params={{ q, role }} sort="" page={tbl.page} onPage={tbl.setPage} columns={[
          { key: "name", label: t("Name"), render: (r) => <PlayerLink id={r.id} name={r.name} /> }, { key: "role", label: t("Role") },
          { key: "age", label: t("Age"), align: "right" }, { key: "club", label: t("Club"), render: (r) => <ClubLink id={r.club_id} name={r.club} /> },
          { key: "nation", label: t("Nationality") }]} />
      </>}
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
      <PageHeader title={t("National teams")} crumbs={[{ label: t("National teams") }]} chips={<span className="chip">{t("rating: Elo (synthetic approximation)")}</span>} />
      <div className="toolbar">
        <label className="inline">{t("Confederation")}
          <select value={confed} onChange={(e) => { setConfed(Number(e.target.value)); setPage(1); }}>
            <option value={0}>{t("all")}</option>
            {(meta.data?.rows ?? meta.data ?? []).map?.((c: J) => <option key={c.id} value={c.id}>{c.code}</option>)}
          </select></label>
        <input placeholder={t("Filter by name")} value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
      </div>
      <Loading error={r.error} />
      {r.data && (
        <>
          <table className="data"><thead><tr><th>#</th><th>{t("Team")}</th><th>{t("Conf.")}</th><th style={{ textAlign: "right" }}>{t("Rating")}</th><th style={{ textAlign: "right" }}>{t("Peak")}</th>
            <th>{t("P|played")}</th><th>{t("W|won")}</th><th>{t("D|drawn")}</th><th>{t("L|lost")}</th><th>{t("GF")}</th><th>{t("GA")}</th></tr></thead>
            <tbody>{r.data.rows.map((tt: J) => (
              <tr key={tt.team_id} className={tt.active ? "" : "muted"}><td>{tt.rank}</td><td><Link to={`/national-team/${tt.team_id}`}>{tt.name}</Link>{!tt.active && <span className="chip">{t("inactive")}</span>}</td>
                <td>{srv(tt.confed)}</td><td style={{ textAlign: "right" }}><b>{tt.elo}</b></td><td style={{ textAlign: "right" }}>{tt.peak}</td>
                <td>{tt.games}</td><td>{tt.won}</td><td>{tt.drawn}</td><td>{tt.lost}</td><td>{tt.gf}</td><td>{tt.ga}</td></tr>))}</tbody></table>
          <div className="pager"><button disabled={page <= 1} onClick={() => setPage(page - 1)}>{t("Previous")}</button>
            <span className="muted">{t("Page")}{" "}{r.data.page} · {r.data.total}{" "}{t("teams")}</span>
            <button disabled={page * r.data.size >= r.data.total} onClick={() => setPage(page + 1)}>{t("Next")}</button></div>
          <div className="muted small">{srv(r.data.rating)}</div>
        </>)}
    </div>
  );
}

export function NationalTeamPage() {
  const { id } = useParams();
  const { tick } = useWorld();
  const { data: item, error } = useApi(`/api/national-teams/${id}`, undefined, [tick]);
  const [tab, setTab] = useState("Squad");
  if (!item) return <Loading error={error} loading />;
  const rec = item.record;
  return (
    <div>
      <PageHeader title={`${item.name} national team`} crumbs={[{ label: t("National teams"), to: "/national-teams" }, { label: item.name }]}
                  chips={<><span className="pill">{item.code}</span><span className="chip">{srv(item.confed)}</span><AssocLink id={item.assoc_id} name="Association" /></>} />
      <Facts items={[[t("Rating (Elo)"), item.elo], [t("World rank"), `#${item.rank}`], [t("Peak"), item.peak], [t("Record (W-D-L)"), `${rec.won}-${rec.drawn}-${rec.lost}`],
        [t("Goals"), `${rec.gf}:${rec.ga}`], [t("Head coach"), <PlayerLink id={item.coach.id} name={item.coach.name} />]]} />
      {item.inactive_note && <NotImplemented>{item.inactive_note}</NotImplemented>}
      <Tabs tabs={[N_("Squad"), N_("Matches"), N_("Tournaments"), N_("International"), N_("Most capped"), N_("Coaches")]} active={tab} onChange={setTab} />
      {tab === "International" && <TeamInternational id={String(id)} />}
      {tab === "Squad" && (item.squad.length === 0 ? <div className="muted pad">{srv(item.squad_note)}</div> :
        <><div className="muted small">{srv(item.squad_note)}</div>
          <table className="data"><thead><tr><th>{t("Player")}</th><th>{t("Pos")}</th><th>{t("Age")}</th><th>{t("Club")}</th><th>{t("Rating ±3")}</th></tr></thead>
            <tbody>{item.squad.map((p: J) => (<tr key={p.id}><td><PlayerLink id={p.id} name={p.name} /></td><td>{srv(p.position)}</td><td>{p.age}</td>
              <td><ClubLink id={p.club_id} name={p.club} /></td><td><Rating value={p.perceived} /></td></tr>))}</tbody></table></>)}
      {tab === "Matches" && (item.recent_matches.length === 0 ? <div className="muted pad">{t("No matches played yet.")}</div> :
        <table className="data"><thead><tr><th>{t("Date")}</th><th>{t("Competition")}</th><th style={{ textAlign: "right" }}>{t("Home")}</th><th>{t("Score")}</th><th>{t("Away")}</th></tr></thead>
          <tbody>{item.recent_matches.map((m: J, i: number) => (<tr key={i}><td>{srv(m.date)}</td><td><CompLink id={m.comp_id} name={m.competition} /></td>
            <td style={{ textAlign: "right" }}><ClubLink id={m.home_id} name={m.home} /></td>
            <td style={{ textAlign: "center" }}>{m.id ? <Link to={`/match/${m.id}`}><b>{m.hg} – {m.ag}</b></Link> : <b>{m.hg} – {m.ag}</b>}{m.extra_time ? t(" aet") : ""}{m.pens ? ` (${m.pens[0]}–${m.pens[1]} pens)` : ""}</td>
            <td><ClubLink id={m.away_id} name={m.away} /></td></tr>))}</tbody></table>)}
      {tab === "Tournaments" && (item.tournaments.length === 0 ? <div className="muted pad">{t("No finals tournament played yet.")}</div> :
        <table className="data"><thead><tr><th>{t("Season")}</th><th>{t("Competition")}</th><th>{t("Result")}</th></tr></thead>
          <tbody>{item.tournaments.map((h: J, i: number) => (<tr key={i}><td>{srv(h.season)}</td><td><CompLink id={h.comp_id} name={h.competition} /></td><td>{srv(h.result)}{h.state === "in progress" ? t(" (in progress)") : ""}</td></tr>))}</tbody></table>)}
      {tab === "Most capped" && (item.most_capped.length === 0 ? <div className="muted pad">{t("No caps yet.")}</div> :
        <table className="data"><thead><tr><th>{t("Player")}</th><th>{t("Caps")}</th><th>{t("Goals")}</th><th>{t("Minutes")}</th></tr></thead>
          <tbody>{item.most_capped.map((p: J) => (<tr key={p.id}><td><PlayerLink id={p.id} name={p.name} /></td><td>{p.caps}</td><td>{p.goals}</td><td>{fmt(p.minutes)}</td></tr>))}</tbody></table>)}
      {tab === "Coaches" && (
        <table className="data"><thead><tr><th>{t("Coach")}</th><th>{t("From")}</th><th>{t("To")}</th></tr></thead>
          <tbody>{item.coach_history.map((c: J, i: number) => (<tr key={i}><td><PlayerLink id={c.person_id} name={c.name} /></td><td>{c.from}</td><td>{c.to ?? t("present")}</td></tr>))}</tbody></table>)}
      <div className="muted small">{t("Coaches are synthetic: no real manager data is imported.")}</div>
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
      <PageHeader title={t("Real football history")} crumbs={[{ label: t("History") }]} chips={<span className="chip">{t("real records · separate from the simulation")}</span>} />
      <Loading error={sum.error} />
      {s && !s.available && <div className="notice">{t("Real history is not built yet.")}{" "}{s.how_to_build}</div>}
      {s?.available && (
        <div className="muted small" style={{ marginBottom: 8 }}>
          {t("International:")}{" "}{s.international.matches.toLocaleString()}{" "}{t("matches")}{" "}{s.international.from}–{s.international.to}, {s.international.goals_with_scorer.toLocaleString()}{" "}{t("goals with scorer,")}{" "}{s.international.shootouts}{" "}{t("shootouts.")}{" "}{s.international.scope}.<br />
          {t("Clubs (OpenFootball):")}{" "}{s.clubs.matches.toLocaleString()}{" "}{t("matches,")}{" "}{s.clubs.countries}{" "}{t("countries, seasons")}{" "}{s.clubs.first_season}–{s.clubs.last_season}. {s.clubs.scope}.<br />
          {t("Sources:")}{" "}{s.sources.map((x: J) => `${x.name}/${x.file} @${String(x.version).slice(0, 7)} (${x.licence}, ${x.imported})`).join("; ")}
        </div>)}
      <div className="tabs">{["International", "Clubs"].map((tt) => <button key={tt} className={tab === tt ? "active" : ""} onClick={() => { setTab(tt); setPage(0); }}>{tt}</button>)}</div>
      <div className="toolbar">
        <input placeholder={tab === "International" ? t("National team (exact name)") : t("Club (exact name)")} value={team} onChange={(e) => { setTeam(e.target.value); setPage(0); }} />
        {tab === "International" ? (
          <>
            <select value={tournament} onChange={(e) => { setTournament(e.target.value); setPage(0); }}>
              <option value="">{t("all tournaments")}</option>
              {(tours.data ?? []).slice(0, 40).map((tt: J) => <option key={tt.tournament} value={tt.tournament}>{srv(tt.tournament)} ({tt.n})</option>)}
            </select>
            <input placeholder={t("From year")} value={from} onChange={(e) => { setFrom(e.target.value.replace(/\D/g, "")); setPage(0); }} style={{ width: 90 }} />
          </>
        ) : (
          <>
            <input placeholder={t("Country (e.g. England)")} value={country} onChange={(e) => { setCountry(e.target.value); setPage(0); }} />
            <input placeholder={t("Season (e.g. 2024/25)")} value={season} onChange={(e) => { setSeason(e.target.value); setPage(0); }} style={{ width: 130 }} />
          </>)}
      </div>
      {r && r.items && (
        <>
          <table className="data"><thead><tr><th>{t("Date")}</th><th>{t("Home")}</th><th style={{ textAlign: "center" }}>{t("Score")}</th><th>{t("Away")}</th><th>{tab === "International" ? t("Tournament") : t("Competition")}</th></tr></thead>
            <tbody>{r.items.map((m: J, i: number) => (
              <tr key={i}><td>{srv(m.date)}</td><td>{m.home}{m.home_reserve ? <span className="chip">{t("reserve")}</span> : null}</td><td style={{ textAlign: "center" }}><b>{m.hg}–{m.ag}</b></td>
                <td>{m.away}{m.away_reserve ? <span className="chip">{t("reserve")}</span> : null}</td><td>{tab === "International" ? `${m.tournament}${m.neutral ? " (neutral)" : ""}` : `${m.competition} ${m.season}`}</td></tr>))}</tbody></table>
          <div className="pager"><button disabled={page <= 0} onClick={() => setPage(page - 1)}>{t("Previous")}</button>
            <span className="muted">{r.total.toLocaleString()}{" "}{t("matches · page")}{" "}{page + 1}</span>
            <button disabled={(page + 1) * 50 >= r.total} onClick={() => setPage(page + 1)}>{t("Next")}</button></div>
          <div className="muted small">{t("Source:")}{" "}{srv(r.source)}{" "}{t("· licence")}{" "}{r.licence}{t(". Real records; not part of any simulated world.")}</div>
        </>)}
    </div>
  );
}
