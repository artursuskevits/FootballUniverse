import { useState } from "react";
import { useParams } from "react-router-dom";
import { J, useApi } from "./api";
import { Card, ClubLink, CompLink, Loading, PageHeader, PlayerLink, Tabs, useWorld } from "./ui";

const TEAM_ROWS: [string, string][] = [["possession", "Possession %"], ["xg", "Expected goals (xG)"], ["shots", "Shots"], ["sot", "On target"],
  ["passes", "Passes"], ["passes_ok", "Completed passes"], ["corners", "Corners"], ["offsides", "Offsides"], ["fouls", "Fouls"],
  ["yellow", "Yellow cards"], ["red", "Red cards"], ["penalties", "Penalties"], ["subs", "Substitutions"]];
const EVENT: J = { goal: "Goal", "penalty goal": "Penalty scored", "penalty missed": "Penalty missed", "yellow card": "Yellow card", "red card": "Red card",
  substitution: "Substitution", injury: "Injury", "big chance missed": "Big chance missed" };

function Player({ p }: { p: J }) {
  return <tr><td className="muted small">{p.role}</td><td><PlayerLink id={p.person_id} name={p.name} />
    {p.goals > 0 && <span className="chip">{p.goals} goal{p.goals > 1 ? "s" : ""}</span>}{p.red > 0 ? <span className="chip">red</span> : p.yellow > 0 && <span className="chip">yellow</span>}</td>
    <td className="muted small">{p.started ? (p.minutes < 90 ? `off ${p.off}'` : "") : `on ${p.on}'`}</td><td>{p.minutes}'</td><td><b>{p.rating.toFixed(1)}</b></td></tr>;
}

export function MatchPage() {
  const { id } = useParams();
  const { tick } = useWorld();
  const { data: m, error } = useApi(`/api/matches/${id}`, undefined, [tick]);
  const [tab, setTab] = useState("Overview");
  const [side, setSide] = useState(0);
  if (!m) return <Loading error={error} loading />;
  const score = m.played ? `${m.hg} – ${m.ag}` : "vs";
  const teams = [m.home, m.away];
  return (
    <div>
      <PageHeader title={`${m.home} ${score} ${m.away}`} tile={false}
        crumbs={[{ label: m.competition, to: `/competition/${m.comp_id}` }, { label: `${m.home} – ${m.away}` }]}
        chips={<><CompLink id={m.comp_id} name={m.competition} /><span>·</span><span>{m.label}</span><span>·</span><span>{m.date}</span>
          {m.extra_time && <span className="chip">after extra time</span>}{m.pens && <span className="chip">penalties {m.pens[0]}–{m.pens[1]}</span>}
          {m.neutral && <span className="chip">neutral venue</span>}</>} />
      <p><ClubLink id={m.home_id} name={m.home} /> {m.formations && <span className="chip">{m.formations.home}</span>} <span className="muted">against</span>{" "}
        <ClubLink id={m.away_id} name={m.away} /> {m.formations && <span className="chip">{m.formations.away}</span>}</p>
      {m.note && <div className="notice">{m.note}</div>}
      {m.stats && <Tabs tabs={["Overview", "Player statistics"]} active={tab} onChange={setTab} />}
      {m.stats && tab === "Overview" && <>
        <div className="grid2">
          <Card title="Timeline">
            {m.events.length === 0 ? <div className="muted">No events recorded.</div> :
              <table className="data"><tbody>{m.events.map((e: J, i: number) => (
                <tr key={i} className={e.type === "big chance missed" ? "muted" : ""}><td>{e.minute}'</td><td>{EVENT[e.type] ?? e.type}</td><td className="muted small">{teams[e.side]}</td>
                  <td><PlayerLink id={e.person_id} name={e.name} />
                    {e.other && <span className="muted small"> {e.type === "substitution" ? "for" : e.type === "penalty missed" ? "keeper" : "assist"} {e.other}</span>}</td></tr>))}</tbody></table>}
          </Card>
          <Card title="Team statistics">
            <table className="data"><thead><tr><th style={{ textAlign: "right" }}>{m.home}</th><th style={{ textAlign: "center" }}></th><th>{m.away}</th></tr></thead>
              <tbody>{TEAM_ROWS.map(([k, label]) => (<tr key={k}><td style={{ textAlign: "right" }}><b>{m.stats.home[k]}</b></td>
                <td className="muted small" style={{ textAlign: "center" }}>{label}</td><td><b>{m.stats.away[k]}</b></td></tr>))}</tbody></table>
          </Card>
        </div>
        {m.players.length > 0 && <div className="grid2">{[0, 1].map((s) => (
          <Card key={s} title={`${teams[s]} line-up`}>
            <table className="data"><tbody>{m.players.filter((p: J) => p.side === s && p.started).map((p: J) => <Player key={p.person_id} p={p} />)}</tbody></table>
            <h4>Substitutes used</h4>
            <table className="data"><tbody>{m.players.filter((p: J) => p.side === s && !p.started).map((p: J) => <Player key={p.person_id} p={p} />)}</tbody></table>
          </Card>))}</div>}
      </>}
      {m.stats && tab === "Player statistics" && <>
        <div className="toolbar">{[0, 1].map((s) => <button key={s} className={side === s ? "on" : ""} onClick={() => setSide(s)}>{teams[s]}</button>)}</div>
        <div className="wide-table"><table className="data"><thead><tr><th>Player</th><th>Role</th><th>Min</th><th>G</th><th>A</th><th>xG</th><th>xA</th>
          <th title="Shots (on target)">Shots</th><th>Passes</th><th title="Key passes">KP</th><th title="Dribbles">Drb</th><th title="Tackles">Tkl</th><th title="Interceptions">Int</th>
          <th>Duels</th><th>Fouls</th><th>Saves</th><th>Rating</th></tr></thead>
          <tbody>{m.players.filter((p: J) => p.side === side).map((p: J) => (<tr key={p.person_id}><td><PlayerLink id={p.person_id} name={p.name} /></td><td>{p.role}</td>
            <td>{p.minutes}</td><td>{p.goals}</td><td>{p.assists}</td><td>{p.xg.toFixed(2)}</td><td>{p.xa.toFixed(2)}</td><td>{p.shots} ({p.sot})</td>
            <td>{p.passes_ok}/{p.passes}</td><td>{p.key_passes}</td><td>{p.dribbles_ok}/{p.dribbles}</td><td>{p.tackles}</td><td>{p.interceptions}</td>
            <td>{p.duels_won}/{p.duels}</td><td>{p.fouls}</td><td>{p.saves}</td><td><b>{p.rating.toFixed(1)}</b></td></tr>))}</tbody></table></div>
      </>}
    </div>
  );
}
