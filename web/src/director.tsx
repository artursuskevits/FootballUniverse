/* Career start, inbox and the Continue button. The office itself is in office.tsx, the squad in squad.tsx. */
import { CSSProperties, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, J, useApi } from "./api";
import { clubStyle, Crest, Icon } from "./gfx";
import { country, date, fmt, N_, srv, t, tn } from "./i18n";
import { STOP_LABELS, useStartOp } from "./screens";
import { Card, ErrorNotice, Loading, PageHeader, useWorld } from "./ui";

const EXPERIENCE: Record<string, string> = {
  player: N_("Former player"), scout: N_("Scout"), analyst: N_("Data analyst"), coach: N_("Coach"), agent: N_("Agent"),
  business: N_("Business manager"), youth: N_("Academy director"), newcomer: N_("Newcomer"),
};

/** Start a career in the loaded world: character, experience, club (any club, or none), what stops time. */
export function CareerStart() {
  const { status } = useWorld();
  const opts = useApi<J>("/api/career/options", undefined, []);
  const [name, setName] = useState("");
  const [age, setAge] = useState(42);
  const [nation, setNation] = useState("ENG");
  const [exp, setExp] = useState("scout");
  const [club, setClub] = useState<J>(null);
  const [jobless, setJobless] = useState(false);
  const [q, setQ] = useState("");
  const [assoc, setAssoc] = useState(0);
  const [stops, setStops] = useState<Record<string, boolean>>({});
  const [autosave, setAutosave] = useState(true);
  const { start, pending, error } = useStartOp();
  const assocs = useApi<J>("/api/associations", { size: 300 }, []);
  const clubs = useApi<J>("/api/clubs", { first: 1, q, assoc, sort: "reputation", order: "desc", size: 24 }, [q, assoc]);
  useEffect(() => { if (opts.data) setStops(Object.fromEntries(opts.data.stops.map((s: string) => [s, true]))); }, [opts.data]);
  if (status?.career?.active) return <div className="notice">{t("Your career has already started.")} <Link to="/director">{t("Go to the office")}</Link></div>;
  if (!opts.data) return <Loading error={opts.error} loading />;
  const named = name.trim().length >= 2;
  const ok = named && (jobless || !!club);
  const byName = (a: J, b: J) => country(a.name).localeCompare(country(b.name));
  return (
    <>
      <PageHeader title={t("Start your career")} tile={false} crumbs={[{ label: t("Start your career") }]}
        chips={<span>{t("You begin on {date}", { date: date(opts.data.date) })}</span>} />
      {error && <ErrorNotice error={error} />}
      <div className="columns-main">
        <Card title={t("Choose your club")} right={<span className="small muted">{clubs.data ? tn(clubs.data.total, "{n} club", "{n} clubs") : ""}</span>}>
          <label className="check"><input type="checkbox" checked={jobless} onChange={(e) => setJobless(e.target.checked)} />{t("Start without a club and look for a job")}</label>
          {!jobless && <>
            <div className="toolbar">
              <input placeholder={t("Search clubs…")} aria-label={t("Search clubs…")} value={q} onChange={(e) => setQ(e.target.value)} />
              <select value={assoc} onChange={(e) => setAssoc(Number(e.target.value))} aria-label={t("Country")}>
                <option value={0}>{t("All countries")}</option>
                {[...(assocs.data?.rows ?? [])].sort(byName).map((a: J) => <option key={a.id} value={a.id}>{country(a.name)}</option>)}
              </select>
              {clubs.loading && <span className="spinner" aria-label={t("Loading…")} />}
            </div>
            {clubs.error && <ErrorNotice error={clubs.error} />}
            <div className="club-cards">
              {!clubs.data && !clubs.error && Array.from({ length: 12 }, (_, i) => <div key={i} className="skeleton tall" />)}
              {(clubs.data?.rows ?? []).map((c: J) => (
                <button key={c.id} className={`club-card ${club?.id === c.id ? "on" : ""}`} aria-pressed={club?.id === c.id}
                        style={{ "--card-a": (clubStyle(c.name) as J)["--club-a"] } as CSSProperties} onClick={() => setClub(c)}>
                  <Crest name={c.name} size={48} /><b>{c.name}</b>
                  <small>{srv(c.competition || c.assoc)}<br />{t("Reputation")} {fmt(c.reputation)}</small>
                </button>))}
            </div>
            {clubs.data?.rows.length === 0 && <div className="empty">{t("No club matches your search.")}</div>}
          </>}
        </Card>
        <div style={{ position: "sticky", top: "calc(var(--top-h) + var(--s-3))" }}>
          <Card title={t("Your character")}>
            <label>{t("Full name")}<input value={name} onChange={(e) => setName(e.target.value)} maxLength={40} autoFocus /></label>
            <div className="grid3">
              <label>{t("Age")}<input type="number" min={21} max={75} value={age} onChange={(e) => setAge(Number(e.target.value))} /></label>
              <label>{t("Nationality")}
                <select value={nation} onChange={(e) => setNation(e.target.value)}>
                  {[...opts.data.nations].sort(byName).map((n: J) => <option key={n.code} value={n.code}>{country(n.name)}</option>)}
                </select>
              </label>
            </div>
            <label>{t("Background")}
              <select value={exp} onChange={(e) => setExp(e.target.value)}>
                {opts.data.experience.map((x: J) => <option key={x.key} value={x.key}>{t(EXPERIENCE[x.key] ?? x.label)} · {srv(x.reputation)}</option>)}
              </select>
            </label>
            <p className="muted small">{t("Your background sets your starting reputation. It never closes a club to you.")}</p>
            <details>
              <summary className="small muted">{t("When should time stop for you?")}</summary>
              {Object.entries(STOP_LABELS).map(([k, l]) => (
                <label key={k} className="check"><input type="checkbox" checked={stops[k] ?? true} onChange={(e) => setStops({ ...stops, [k]: e.target.checked })} />{t(l)}</label>))}
              <label className="check"><input type="checkbox" checked={autosave} onChange={(e) => setAutosave(e.target.checked)} />{t("Autosave after long periods")}</label>
            </details>
          </Card>
          <Card title={t("Your contract")}>
            {club && !jobless ? <div className="with-icon"><Crest name={club.name} size={40} /><span>{t("You will be sporting director of {club}.", { club: club.name })}</span></div>
              : <p className="muted">{jobless ? t("You will start on the job market.") : t("Choose a club first.")}</p>}
            {!named && <p className="small faint">{t("Enter your name to continue.")}</p>}
            <button className="primary big" style={{ width: "100%", marginTop: "var(--s-3)" }} disabled={!ok || !!pending}
                    onClick={() => start("career", { name, age, nation, experience: exp, club_id: jobless ? null : club?.id ?? null, settings: { stops, autosave } })}>
              {pending ? <><span className="spinner" />{t("Starting…")}</> : t("Start career")}
            </button>
          </Card>
        </div>
      </div>
    </>
  );
}

const KIND_LABEL: Record<string, string> = {
  transfer_offer: N_("Transfer offer"), negotiation: N_("Negotiation"), offer_expiring: N_("Offer expiring"), scouting: N_("Scouting"), coach: N_("Head coach"), owner: N_("Owner"),
  finance: N_("Finance"), contract: N_("Contract"), youth: N_("Youth"), injury: N_("Injury"), registration: N_("Registration"), window: N_("Transfer window"), job_offer: N_("Job offer"),
  sack_threat: N_("Job at risk"), dismissed: N_("Dismissal"), crisis: N_("Crisis"), news: N_("News"),
};
export const KIND_ICON: Record<string, string> = {
  transfer_offer: "market", negotiation: "market", offer_expiring: "alert", scouting: "eye", coach: "whistle", owner: "crown", finance: "coins", contract: "contract",
  youth: "squad", injury: "injury", registration: "contract", window: "calendar", job_offer: "office", sack_threat: "alert", dismissed: "alert", crisis: "alert", news: "news",
};

export function linkTo(l: J): string | null {
  if (!l || !l.type) return null;
  const tab = l.tab ? `?tab=${encodeURIComponent(l.tab)}` : "";
  switch (l.type) {
    case "club": return `/club/${l.id}${tab}`;
    case "competition": return `/competition/${l.id}`;
    case "person": return `/person/${l.id}`;
    case "transfers": return "/director/transfers";
    case "negotiation": return `/director/negotiation/${l.id}`;
    case "jobs": return "/director/jobs";
    case "scouting": return "/director/scouting";
    case "staff": return "/director/people";
    default: return null;
  }
}

const BOXES: [string, string][] = [["todo", N_("Needs a decision")], ["unread", N_("Unread")], ["inbox", N_("All")], ["archive", N_("Archive|folder")]];

export function Inbox() {
  const { tick, refresh } = useWorld();
  const [state, setState] = useState("todo");
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [n, setN] = useState(0);
  const [error, setError] = useState("");
  const d = useApi<J>("/api/inbox", { state, kind }, [state, kind, tick, n]);
  const act = async (ids: number[], body: J) => {
    try { setError(""); await api("/api/inbox/mark", { body: { ids, ...body } }); setN((x) => x + 1); refresh(); } catch (e: J) { setError(e.message); }
  };
  // searched in the language on screen, not in the stored English text
  const needle = q.trim().toLowerCase();
  const msgs: J[] = (d.data?.messages ?? []).filter((m: J) => !needle || `${srv(m.title)} ${srv(m.body)}`.toLowerCase().includes(needle));
  const count = (k: string) => (k === "todo" ? d.data?.todo : k === "unread" ? d.data?.unread : 0);
  return (
    <>
      <PageHeader title={t("Inbox")} tile={false} crumbs={[{ label: t("Inbox") }]} />
      {error && <ErrorNotice error={error} />}
      <div className="toolbar">
        <div className="segmented">{BOXES.map(([k, l]) => (
          <button key={k} className={state === k ? "on" : ""} onClick={() => setState(k)}>{t(l)}{count(k) ? <span className="badge hot">{count(k)}</span> : null}</button>))}</div>
        <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label={t("Type")}>
          <option value="">{t("All types")}</option>{Object.entries(KIND_LABEL).map(([k, l]) => <option key={k} value={k}>{t(l)}</option>)}</select>
        <input placeholder={t("Search messages…")} aria-label={t("Search messages…")} value={q} onChange={(e) => setQ(e.target.value)} />
        <span className="spacer" />
        {msgs.length > 0 && state !== "archive" && <button onClick={() => act(msgs.filter((m) => !m.action || m.done).map((m) => m.id), { archived: true })}>{t("Archive all notices")}</button>}
      </div>
      {!d.data && <Loading error={d.error} loading what={t("Opening the inbox…")} />}
      {d.data && <Card flush title={tn(msgs.length, "{n} message", "{n} messages")}>
        {msgs.length === 0 && <div className="empty">{state === "todo" ? t("No decision is waiting for you.") : t("Nothing here.")}</div>}
        {msgs.map((m) => {
          const to = linkTo(m.link);
          const title = srv(m.title);
          return (
            <div key={m.id} className={`decision ${m.read ? "" : "unread"}`}>
              <span className="ico"><Icon name={KIND_ICON[m.kind] ?? "inbox"} /></span>
              <span style={{ minWidth: 0 }}>
                <small>{date(m.date)} · {t(KIND_LABEL[m.kind] ?? m.kind)}{m.pending && <span className="chip warn">{t("your answer is needed")}</span>}{m.expired && <span className="chip">{t("expired")}</span>}</small>
                <b>{to ? <Link to={to} onClick={() => act([m.id], { read: true })}>{title}</Link> : title}{!m.read && <span className="chip ok">{t("new")}</span>}</b>
                {m.body && <small>{srv(m.body)}</small>}
              </span>
              <span className="go toolbar" style={{ margin: "0 0 0 auto", flexWrap: "nowrap" }}>
                {!m.read && <button className="ghost" onClick={() => act([m.id], { read: true })}>{t("Mark as read")}</button>}
                <button className="ghost" onClick={() => act([m.id], { archived: !m.archived })}>{m.archived ? t("Restore") : t("To archive")}</button>
              </span>
            </div>);
        })}
      </Card>}
    </>
  );
}

const STEPS: [string, number][] = [[N_("1 day"), 1], [N_("1 week"), 7], [N_("1 month"), 30], [N_("3 months"), 91], [N_("1 year"), 365]];

/** One main button ("until something needs me") and a menu with every other way to let time pass. */
export function ContinueButton({ running, club, career, advance }: { running: boolean; club: boolean; career: boolean; advance: (days: number, mode?: string, date?: string) => void }) {
  const [open, setOpen] = useState(false);
  const [to, setTo] = useState("");
  if (running) return <button className="warn continue" onClick={() => { api("/api/time/cancel", { body: {} }).catch(() => {}); }}>{t("Stop")}</button>;
  const go = (days: number, mode?: string, d?: string) => { setOpen(false); advance(days, mode, d); };
  return (
    <div className="menu-wrap">
      <button className="primary continue" onClick={() => (career ? go(1, "event") : go(7))}
              title={career ? t("Advance until something needs your attention") : t("Advance one week")}>
        {career ? t("Continue") : t("Advance one week")} <Icon name="forward" />
      </button>
      <button className="caret" onClick={() => setOpen(!open)} aria-label={t("Other ways to advance")} aria-expanded={open}><Icon name="down" /></button>
      {open && (
        <div className="menu" role="menu">
          <div className="menu-h">{t("Skip ahead")}</div>
          <div className="steps">{STEPS.map(([l, d]) => <button key={d} onClick={() => go(d)}>{t(l)}</button>)}</div>
          {club && <>
            <div className="menu-h">{t("Play until")}</div>
            <button onClick={() => go(1, "match")}>{t("The next match")}</button>
            <button onClick={() => go(1, "window")}>{t("The transfer window opens or closes")}</button>
            <button onClick={() => go(1, "season_end")}>{t("The season ends")}</button>
          </>}
          <div className="menu-date"><input type="date" value={to} onChange={(e) => setTo(e.target.value)} aria-label={t("Date")} />
            <button disabled={!to} onClick={() => go(1, "date", to)}>{t("To this date")}</button></div>
        </div>)}
    </div>
  );
}
