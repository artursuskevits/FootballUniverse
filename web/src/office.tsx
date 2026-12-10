/* The sporting director's office: the screen the game opens on. It sets the visual language for every other page. */
import { Link, Navigate } from "react-router-dom";
import { J, useApi } from "./api";
import { CareerStart, KIND_ICON, linkTo } from "./director";
import { Crest, Donut, Icon } from "./gfx";
import { date, dec, fmt, money, srv, t, tn } from "./i18n";
import { Pitch } from "./pitch";
import { Card, Hero, Loading, Meter, PlayerLink, Pos, Rating, Res, useWorld } from "./ui";

const when = (s: string) => { const [d, m] = date(s).split(" "); return <span className="when"><b>{d}</b><small>{m}</small></span>; };

export function MatchRow({ m, next }: { m: J; next?: boolean }) {
  const venue = m.home ? t("H|venue") : t("A|venue");
  const body = <>
    {when(m.date)}
    <span className="opp"><Crest name={m.opponent} size={22} /><span className="ellipsis">{m.opponent}</span><span className="venue" title={m.home ? t("Home") : t("Away")}>{venue}</span></span>
    <span className="score">{m.score ? m.score.replace("-", "–") : ""}</span>
    <Res value={m.result} />
  </>;
  return m.match_id ? <Link to={`/match/${m.match_id}`} className="match-row">{body}</Link>
    : <Link to={`/club/${m.opponent_id}`} className={`match-row ${next ? "next" : ""}`}>{body}</Link>;
}

export function DirectorHome() {
  const { status, tick } = useWorld();
  const c = status?.career;
  const ready = c?.active && c?.club;
  const d = useApi<J>(ready ? "/api/director/workspace" : null, undefined, [tick, c?.club?.id]);
  const squad = useApi<J>(ready ? "/api/director/squad" : null, undefined, [tick, c?.club?.id]);
  if (!c?.active) return <CareerStart />;
  if (!c.club) return <Navigate to="/director/jobs" replace />;
  if (!d.data) return <Loading error={d.error} loading what={t("Opening your office…")} />;
  const x = d.data, f = x.finance;
  const wageShare = f.wage_budget ? f.wage_bill / f.wage_budget : 0;
  const form: J[] = [...x.last].reverse();
  const upcoming: J | undefined = x.next[0];
  // an empty calendar always says why
  const noMatches = !x.season.has_league ? t("The club plays in no league of this world, so it has no fixtures.")
    : x.season.next_start ? t("Your country is between seasons. The next league season starts on {date}.", { date: date(x.season.next_start) })
    : t("No further match is scheduled this season.");
  const club: string = x.club.name;
  const trust = Math.max(0, Math.min(100, (x.owner.trust + 100) / 2));
  return (
    <>
      <Hero club={club} title={club}
        kicker={<>{t("Sporting director")} · {x.director.name}</>}
        meta={<>
          <span>{t("Reputation")}: <b>{srv(x.director.reputation)}</b></span>
          <span>{t("In post since {date}", { date: date(x.director.since) })}</span>
          <span className="chip">{x.window_open ? t("Transfer window open") : t("Transfer window closed")}</span>
        </>}
        stats={[
          [t("League position"), x.league_position ? fmt(x.league_position) : "–"],
          [t("Transfer budget"), money(f.transfer_budget)],
        ]}
        strip={[
          [t("Recent form"), form.length ? <span className="form">{form.map((m) => <Res key={m.match_id} value={m.result} />)}</span> : <span>–</span>],
          [t("Next match"), upcoming ? <span>{upcoming.opponent} · {date(upcoming.date)}</span> : x.season.next_start ? <span>{t("season starts {date}", { date: date(x.season.next_start) })}</span> : "–"],
          [t("Head coach"), x.manager ? <Link to={`/person/${x.manager.id}`}>{x.manager.name}</Link> : t("vacant")],
          [t("Owner's view of you"), srv(x.owner.attitude)],
        ]} />

      <div className="kpis">
        <Link to="/inbox" className="kpi"><span className={`ico ${x.todo ? "gold" : ""}`}><Icon name="inbox" /></span>
          <div><small>{t("Waiting for you")}</small><b>{fmt(x.todo)}</b><span className="sub">{x.todo ? tn(x.todo, "decision to make", "decisions to make") : t("nothing urgent")}</span></div></Link>
        <Link to="/director/squad" className="kpi"><span className="ico"><Icon name="squad" /></span>
          <div><small>{t("Squad")}</small><b>{fmt(x.squad.size)}</b><span className="sub">{t("average age {age}", { age: dec(x.squad.average_age) })}</span></div></Link>
        <Link to="/director/squad" className="kpi"><span className={`ico ${x.squad.injured ? "warn" : ""}`}><Icon name="injury" /></span>
          <div><small>{t("Injured")}</small><b>{fmt(x.squad.injured)}</b><span className="sub">{x.squad.unregistered ? tn(x.squad.unregistered, "{n} not registered", "{n} not registered players") : t("all others registered")}</span></div></Link>
        <Link to="/director/squad" className="kpi"><span className={`ico ${x.expiring.length ? "warn" : ""}`}><Icon name="contract" /></span>
          <div><small>{t("Contracts ending")}</small><b>{fmt(x.expiring.length)}</b><span className="sub">{t("within six months")}</span></div></Link>
        <Link to="/director/transfers" className="kpi"><span className="ico"><Icon name="market" /></span>
          <div><small>{t("Open talks")}</small><b>{fmt(x.negotiations.length)}</b><span className="sub">{t("transfers and loans")}</span></div></Link>
      </div>

      <div className="office">
        <div>
          <Card title={t("Squad depth")} flush right={<Link to="/director/squad" className="small">{t("Squad planner")} →</Link>}>
            {squad.data ? <Pitch club={club} data={squad.data} needs={x.needs} /> : <div className="pad"><Loading loading error={squad.error} what={t("Loading the squad…")} /></div>}
          </Card>

          <Card title={t("Needs a decision")} flush right={<Link to="/inbox" className="small">{t("Open inbox")} →</Link>}>
            {x.decisions.length === 0 && <div className="empty">{t("Nothing is waiting for you.")}</div>}
            {x.decisions.map((m: J) => {
              const body = <>
                <span className="ico"><Icon name={KIND_ICON[m.kind] ?? "inbox"} /></span>
                <span><b>{srv(m.title)}</b><small>{date(m.date)}{m.body ? ` · ${srv(m.body)}` : ""}</small></span>
                <span className="go"><Icon name="forward" /></span>
              </>;
              return <Link key={m.id} to={linkTo(m.link) ?? "/inbox"} className="decision">{body}</Link>;
            })}
          </Card>

          {x.negotiations.length > 0 && <Card title={t("Negotiations")} flush>
            <div className="wide-table"><table className="data"><thead><tr><th>{t("Player")}</th><th>{t("Deal")}</th><th>{t("Stage")}</th><th className="num">{t("Fee")}</th><th>{t("Next reply")}</th></tr></thead>
              <tbody>{x.negotiations.map((n: J) => <tr key={n.id}><td><Link to={`/director/negotiation/${n.id}`}>{n.player}</Link></td>
                <td>{n.side === "buying" ? t("Buying") : t("Selling")}</td><td>{n.stage === "fee" ? t("Agreeing the fee") : t("Personal terms")}</td>
                <td className="num">{money(n.fee)}</td><td>{date(n.next)}</td></tr>)}</tbody></table></div>
          </Card>}

          {x.expiring.length > 0 && <Card title={t("Contracts running out")} flush>
            <div className="wide-table"><table className="data"><thead><tr><th>{t("Player")}</th><th>{t("Pos.")}</th><th className="num">{t("Age")}</th><th>{t("Rating")}</th><th className="num">{t("Months left")}</th></tr></thead>
              <tbody>{x.expiring.map((p: J) => <tr key={p.id}><td><PlayerLink id={p.id} name={p.name} /></td><td><Pos value={p.position} /></td><td className="num">{p.age}</td>
                <td><Rating value={p.perceived} /></td><td className="num">{p.months}</td></tr>)}</tbody></table></div>
          </Card>}
        </div>

        <div>
          <Card title={t("Next match")} flush>
            {upcoming ? (() => {
              const [home, away] = upcoming.home ? [{ name: club, id: x.club.id }, { name: upcoming.opponent, id: upcoming.opponent_id }]
                : [{ name: upcoming.opponent, id: upcoming.opponent_id }, { name: club, id: x.club.id }];
              return <div className="nextmatch">
                <Link to={`/club/${home.id}`} className="side"><Crest name={home.name} size={52} /><span>{home.name}</span></Link>
                <div className="vs">{t("vs|match")}<small>{date(upcoming.date)}</small></div>
                <Link to={`/club/${away.id}`} className="side"><Crest name={away.name} size={52} /><span>{away.name}</span></Link>
              </div>;
            })() : <div className="empty">{noMatches}</div>}
          </Card>

          <Card title={t("Calendar and results")} flush>
            <div className="matches">
              {form.slice(-3).map((m) => <MatchRow key={m.match_id} m={m} />)}
              {x.next.slice(0, 4).map((m: J, i: number) => <MatchRow key={i} m={m} next={i === 0} />)}
              {!x.last.length && !x.next.length && <div className="empty">{noMatches}</div>}
            </div>
          </Card>

          <Card title={t("Finances")} right={f.crisis ? <span className="chip warn">{srv(f.crisis_label)}</span> : <Link to={`/club/${x.club.id}?tab=Finances`} className="small">{t("Details")} →</Link>}>
            <div className="moneyrow">
              <Donut value={wageShare} label={`${Math.round(wageShare * 100)}%`} sub={t("wages used")} tone={wageShare > 1 ? "err" : wageShare > 0.95 ? "warn" : ""} />
              <div className="moneylist">
                <div className="moneyline"><div className="row"><span>{t("Wage bill a year")}</span><b>{money(f.wage_bill)}</b></div>
                  <Meter value={f.wage_bill} max={Math.max(f.wage_budget, f.wage_bill)} tone={wageShare > 0.95 ? "warn" : ""} /></div>
                <div className="moneyline"><div className="row"><span>{t("Wage budget")}</span><b>{money(f.wage_budget)}</b></div>
                  <Meter value={f.wage_budget} max={Math.max(f.wage_budget, f.wage_bill)} tone="info" /></div>
                <div className="moneyline"><div className="row"><span>{t("Room for new wages")}</span><b>{money(f.wage_room)}</b></div></div>
              </div>
            </div>
            <div className="facts">
              {([[t("Cash in the bank"), money(f.balance)], [t("Transfer budget"), money(f.transfer_budget)], [t("Expected income"), money(f.revenue)]] as const)
                .map(([k, v]) => <div className="fact" key={k}><div className="v">{v}</div><div className="k">{k}</div></div>)}
            </div>
          </Card>

          <Card title={t("The owner")} right={<Link to="/director/people" className="small">{t("Talk")} →</Link>}>
            <div className="moneyline"><div className="row"><span>{t("Trust in you")}</span><b>{srv(x.owner.attitude)}</b></div>
              <Meter value={trust} max={100} tone={trust < 35 ? "err" : trust < 55 ? "gold" : ""} /></div>
            {x.owner.strategy && <p className="muted small">{t("Club strategy")}: {srv(x.owner.strategy)}</p>}
          </Card>
        </div>
      </div>
      <p className="faint small">{t("The head coach picks the team; you decide who is in the squad.")}</p>
    </>
  );
}
