import { CSSProperties, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { J, useApi } from "./api";
import { date, N_, srv, t } from "./i18n";
import { clubStyle, Crest } from "./gfx";
import { Card, Loading, PageHeader, PlayerLink, Tabs, useWorld } from "./ui";

const TEAM_ROWS: [string, string][] = [["possession", N_("Possession %")], ["xg", N_("Expected goals (xG)")], ["shots", N_("Shots")], ["sot", N_("On target")],
  ["passes", N_("Passes")], ["passes_ok", N_("Completed passes")], ["corners", N_("Corners")], ["offsides", N_("Offsides")], ["fouls", N_("Fouls")],
  ["yellow", N_("Yellow cards")], ["red", N_("Red cards")], ["penalties", N_("Penalties")], ["subs", N_("Substitutions")]];
const EVENT: Record<string, string> = { goal: N_("Goal"), "penalty goal": N_("Penalty scored"), "penalty missed": N_("Penalty missed"),
  "yellow card": N_("Yellow card"), "red card": N_("Red card"), substitution: N_("Substitution"), injury: N_("Injury"), "big chance missed": N_("Big chance missed") };
const MARK: Record<string, string> = { goal: "mark-goal", "penalty goal": "mark-goal", "yellow card": "mark-yellow", "red card": "mark-red" };

function LineupRow({ p }: { p: J }) {
  return (
    <tr>
      <td className="muted small">{srv(p.role)}</td>
      <td><PlayerLink id={p.person_id} name={p.name} />
        {p.goals > 0 && <span className="chip ok">{t("Goal")}{p.goals > 1 ? ` ×${p.goals}` : ""}</span>}
        {p.red > 0 ? <span className="mark-red inline-mark" title={t("Red card")} /> : p.yellow > 0 && <span className="mark-yellow inline-mark" title={t("Yellow card")} />}</td>
      <td className="muted small">{p.started ? (p.minutes < 90 && p.off ? t("off {n}'", { n: p.off }) : "") : t("on {n}'", { n: p.on })}</td>
      <td className="muted">{p.minutes}'</td>
      <td><span className="match-rating">{p.rating.toFixed(1)}</span></td>
    </tr>
  );
}

function EventLine({ e }: { e: J }) {
  const how = e.type === "substitution" ? t("for") : e.type === "penalty missed" ? t("keeper") : t("assist");
  return (
    <li>
      <span className="minute">{e.minute}'</span>
      <span className={`ev ${e.side === 0 ? "home" : "away"}`} title={t(EVENT[e.type] ?? e.type)}>
        <span className={MARK[e.type] ?? "mark-other"} />
        <span><PlayerLink id={e.person_id} name={e.name} /> <span className="muted small">{t(EVENT[e.type] ?? e.type)}{e.other ? ` · ${how} ${e.other}` : ""}</span></span>
      </span>
    </li>
  );
}

export function MatchPage() {
  const { id } = useParams();
  const { tick } = useWorld();
  const { data: m, error } = useApi(`/api/matches/${id}`, undefined, [tick]);
  const [tab, setTab] = useState("Overview");
  const [side, setSide] = useState(0);
  if (!m) return <Loading error={error} loading />;
  const teams = [m.home, m.away];
  const colours = { ...clubStyle(m.home), "--club-b": clubStyle(m.away)["--club-a"] } as CSSProperties;
  return (
    <div>
      <PageHeader title={`${m.home} – ${m.away}`} tile={false}
        crumbs={[{ label: srv(m.competition), to: `/competition/${m.comp_id}` }, { label: `${m.home} – ${m.away}` }]}
        chips={<><Link to={`/competition/${m.comp_id}`}>{srv(m.competition)}</Link><span>·</span><span>{srv(m.label)}</span><span>·</span><span>{date(m.date)}</span>
          {m.neutral && <span className="chip">{t("neutral venue")}</span>}</>} />
      <div className="hero match" style={colours}>
        <div className="scoreboard">
          <Link className="team home" to={`/club/${m.home_id}`}>{m.home}<Crest name={m.home} size={72} /></Link>
          <div className="score">{m.played ? `${m.hg} – ${m.ag}` : t("vs|match")}
            <small>{!m.played ? date(m.date) : m.pens ? t("penalties {a}–{b}", { a: m.pens[0], b: m.pens[1] }) : m.extra_time ? t("after extra time") : t("full time")}</small></div>
          <Link className="team away" to={`/club/${m.away_id}`}><Crest name={m.away} size={72} />{m.away}</Link>
        </div>
        {m.formations && <div className="hero-strip">
          <div className="right"><small>{t("Formation")}</small><b>{m.formations.home}</b></div>
          <div><small>{t("Formation")}</small><b>{m.formations.away}</b></div>
        </div>}
      </div>
      {m.note && <div className="notice">{srv(m.note)}</div>}
      {m.preseason === "real" && <div className="notice">{t("A real result, from before your world began. Line-ups and match statistics are not known.")}</div>}
      {m.preseason === "simulated" && <div className="notice">{t("Simulated by the game: this match was played before your world began, it is not a real result.")}</div>}
      {m.stats && <Tabs tabs={[N_("Overview"), N_("Player statistics")]} active={tab} onChange={setTab} />}
      {m.stats && tab === "Overview" && <>
        <div className="grid2">
          <Card title={t("Timeline")}>
            {m.events.length === 0 ? <div className="muted">{t("No events recorded.")}</div> :
              <ul className="timeline">{m.events.map((e: J, i: number) => <EventLine key={i} e={e} />)}</ul>}
          </Card>
          <Card title={t("Team statistics")}>
            {TEAM_ROWS.map(([k, label]) => {
              const a = Number(m.stats.home[k]) || 0, b = Number(m.stats.away[k]) || 0, most = Math.max(a, b) || 1;
              return (
                <div className="versus" key={k}>
                  <span className="a">{m.stats.home[k]}</span><span className="label">{t(label)}</span><span className="b">{m.stats.away[k]}</span>
                  <div className="bars"><span><i style={{ width: `${(a / most) * 100}%` }} /></span><span><i style={{ width: `${(b / most) * 100}%` }} /></span></div>
                </div>
              );
            })}
          </Card>
        </div>
        {m.players.length > 0 && <div className="grid2">{[0, 1].map((s) => (
          <Card key={s} title={<span className="with-icon"><Crest name={teams[s]} size={18} />{teams[s]}</span>}>
            <table className="data"><tbody>{m.players.filter((p: J) => p.side === s && p.started).map((p: J) => <LineupRow key={p.person_id} p={p} />)}</tbody></table>
            <h4>{t("Substitutes used")}</h4>
            <table className="data"><tbody>{m.players.filter((p: J) => p.side === s && !p.started).map((p: J) => <LineupRow key={p.person_id} p={p} />)}</tbody></table>
          </Card>))}</div>}
      </>}
      {m.stats && tab === "Player statistics" && <>
        <div className="segmented">{[0, 1].map((s) => <button key={s} className={side === s ? "on" : ""} onClick={() => setSide(s)}>{teams[s]}</button>)}</div>
        <div className="wide-table"><table className="data"><thead><tr><th>{t("Player")}</th><th>{t("Role")}</th><th>{t("Min")}</th><th title={t("Goals")}>{t("G|goals")}</th><th title={t("Assists")}>{t("A|assists")}</th><th>{t("xG")}</th><th>{t("xA")}</th>
          <th title={t("Shots (on target)")}>{t("Shots")}</th><th>{t("Passes")}</th><th title={t("Key passes")}>{t("KP")}</th><th title={t("Dribbles")}>{t("Drb")}</th><th title={t("Tackles")}>{t("Tkl")}</th><th title={t("Interceptions")}>{t("Int")}</th>
          <th>{t("Duels")}</th><th>{t("Fouls")}</th><th>{t("Saves")}</th><th>{t("Rating")}</th></tr></thead>
          <tbody>{m.players.filter((p: J) => p.side === side).map((p: J) => (<tr key={p.person_id}><td><PlayerLink id={p.person_id} name={p.name} /></td><td>{srv(p.role)}</td>
            <td>{p.minutes}</td><td>{p.goals}</td><td>{p.assists}</td><td>{p.xg.toFixed(2)}</td><td>{p.xa.toFixed(2)}</td><td>{p.shots} ({p.sot})</td>
            <td>{p.passes_ok}/{p.passes}</td><td>{p.key_passes}</td><td>{p.dribbles_ok}/{p.dribbles}</td><td>{p.tackles}</td><td>{p.interceptions}</td>
            <td>{p.duels_won}/{p.duels}</td><td>{p.fouls}</td><td>{p.saves}</td><td><span className="match-rating">{p.rating.toFixed(1)}</span></td></tr>))}</tbody></table></div>
      </>}
    </div>
  );
}
