/* Screens of the game itself: language choice, main menu, settings, long operations and the passing of time. */
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, J, useApi } from "./api";
import { Icon, Logo } from "./gfx";
import { date, fmt, getLang, Lang, LANGUAGES, N_, setLang, srv, t, tn } from "./i18n";
import { Card, ErrorNotice, PageHeader, usePrefs, useWorld } from "./ui";

export const Wordmark = () => <span className="wordmark"><Logo size={32} /><span>Football <em>Universe</em></span></span>;

export function LanguageSwitch() {
  return (
    <div className="segmented" role="group" aria-label="Language / Язык">
      {LANGUAGES.map((l) => <button key={l.code} className={getLang() === l.code ? "on" : ""} lang={l.code} onClick={() => setLang(l.code)}>{l.name}</button>)}
    </div>
  );
}

/** First launch: nothing is chosen yet, so both languages speak for themselves. */
export function LanguageChooser({ onDone }: { onDone: () => void }) {
  const pick = (l: Lang) => { setLang(l); onDone(); };
  return (
    <div className="start lang-screen">
      <div>
        <Logo size={72} />
        <h1>Football Universe</h1>
        <p className="muted">Choose your language · Выберите язык</p>
        <div className="choices">
          {LANGUAGES.map((l) => <button key={l.code} className="big" lang={l.code} onClick={() => pick(l.code)}>{l.name}</button>)}
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ main menu
const MODES: { key: string; icon: string; title: string; text: string }[] = [
  { key: "real", icon: "world", title: N_("Real world"), text: N_("The full imported database: real countries, clubs and players. Creating it takes a few minutes.") },
  { key: "hybrid", icon: "shuffle", title: N_("Hybrid world"), text: N_("Real clubs and players where there is data, invented ones everywhere else.") },
  { key: "synthetic", icon: "dice", title: N_("Fictional world"), text: N_("Every club and player is invented by the game. Ready in seconds.") },
];
export const SCALE_NAMES: Record<string, string> = {
  tiny: N_("Tiny"), small: N_("Small"), medium: N_("Medium"), large: N_("Large"), huge: N_("Huge"), xl: N_("Very large"), full: N_("Full"),
};
const START_DATES: [string, string][] = [["2026-07-01", N_("Summer 2026")], ["2027-01-01", N_("January 2027")], ["2027-03-01", N_("March 2027")]];
export const MODE_NAMES: Record<string, string> = { real: N_("Real world"), hybrid: N_("Hybrid world"), synthetic: N_("Fictional world") };

/** Starts a long operation once; further clicks are ignored until the server has answered. */
export function useStartOp() {
  const { refresh } = useWorld();
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  const start = async (kind: string, body: J) => {
    if (pending) return;
    setPending(kind); setError("");
    try { await api(`/api/ops/${kind}`, { body }); refresh(); }
    catch (e: J) { setError(e.message); }
    finally { setPending(""); }
  };
  return { start, pending, error };
}

export function MainMenu() {
  const { status, refresh } = useWorld();
  const modes: string[] = status?.modes ?? ["synthetic"];
  const [mode, setMode] = useState(modes.includes("real") ? "real" : "synthetic");
  const [scale, setScale] = useState("small");
  const [seed, setSeed] = useState(1);
  const [name, setName] = useState("");
  const [startDate, setStartDate] = useState("2026-07-01");
  const { start, pending, error } = useStartOp();
  const nav = useNavigate();
  const saves: J[] = [...(status?.saves ?? [])].sort((a, b) => String(b.modified).localeCompare(String(a.modified)));
  const scales: J = status?.scales ?? {};
  const loaded = !!status?.loaded;
  useEffect(() => { refresh(); }, [refresh]);
  return (
    <div className="start">
      <div className="start-bar">
        <Wordmark />
        <div className="toolbar">
          <LanguageSwitch />
          <button onClick={() => nav("/settings")} disabled={!loaded}><Icon name="menu" />{t("Settings")}</button>
        </div>
      </div>
      <div className="start-body">
        <div className="title-block">
          <h1>{t("Run the club.")}<em>{t("Live in its world.")}</em></h1>
          <p>{t("You are the sporting director. Transfers, contracts, staff and the owner are yours to handle while a whole football world plays on around you.")}</p>
          {loaded && <button className="primary big" onClick={() => nav(status.career?.active ? "/director" : "/")}>
            {t("Return to the game")} <Icon name="forward" /></button>}
        </div>
        {error && <ErrorNotice error={error} onRetry={refresh} />}
        <div className="start-columns">
          <Card title={t("New world")}>
            <div className="modes" role="radiogroup" aria-label={t("Type of world")}>
              {MODES.filter((m) => modes.includes(m.key)).map((m) => (
                <button key={m.key} role="radio" aria-checked={mode === m.key} className={`mode ${mode === m.key ? "on" : ""}`} onClick={() => setMode(m.key)}>
                  <Icon name={m.icon} /><b>{t(m.title)}</b><span>{t(m.text)}</span>
                </button>))}
            </div>
            {!modes.includes("real") && <div className="notice">{t("The real database is not installed on this computer, so only a fictional world can be created.")}</div>}
            <div className="grid3">
              {mode !== "real" && <label>{t("World size")}
                <select value={scale} onChange={(e) => setScale(e.target.value)}>
                  {Object.entries(scales).map(([k, v]: [string, J]) => (
                    <option key={k} value={k}>{t(SCALE_NAMES[k] ?? k)} · {tn(v.clubs, "{n} club", "{n} clubs")}</option>))}
                </select>
              </label>}
              <label>{t("Save name (optional)")}
                <input value={name} maxLength={40} placeholder={t("Chosen automatically")} onChange={(e) => setName(e.target.value.replace(/[^A-Za-z0-9_-]/g, ""))} />
              </label>
              <label title={t("The same number always creates the same world.")}>{t("World number")}
                <input type="number" min={0} value={seed} onChange={(e) => setSeed(Number(e.target.value))} />
              </label>
            </div>
            {mode !== "synthetic" && <p className="muted small">{t("Real data comes from a local copy made for personal, non-commercial use. Player ratings are the game's own estimates; invented people are labelled.")}</p>}
            <div className="start-date">
              <label>{t("First day of the world")}
                <input type="date" min="2026-07-01" max="2027-06-30" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
              </label>
              <div className="segmented" role="group" aria-label={t("First day of the world")}>
                {START_DATES.map(([d, label]) => <button key={d} type="button" className={startDate === d ? "on" : ""} onClick={() => setStartDate(d)}>{t(label)}</button>)}
              </div>
              <p className="muted small">{mode === "synthetic" ? t("Seasons already under way on this day are played up to it.")
                : t("Seasons already under way on this day are played up to it, with real results where they are known and simulated matches elsewhere. Squads and divisions are the same for any date: those of the downloaded data (2025/26 in most of Europe, 2026 elsewhere).")}</p>
            </div>
            <button className="primary big" disabled={!!pending || !startDate} onClick={() => start("create", { mode, scale, seed, name, start_date: startDate })}>
              {pending === "create" ? <><span className="spinner" />{t("Starting…")}</> : t("Create world")}
            </button>
          </Card>
          <Card title={t("Saved games")} flush>
            {saves.length === 0 && <div className="empty">{t("No saved games yet.")}</div>}
            {saves.map((s) => (
              <div className="save-row" key={s.name}>
                <Icon name="folder" />
                <div className="grow"><b>{s.name}</b><small>{date(String(s.modified).slice(0, 10))} · {String(s.modified).slice(11)}</small></div>
                <button disabled={!!pending} onClick={() => start("load", { name: s.name })}>{t("Load")}</button>
              </div>))}
          </Card>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ settings
export const STOP_LABELS: Record<string, string> = {
  offer: N_("An offer for my player"), negotiation: N_("A reply in a negotiation"), offer_expiry: N_("An offer about to expire"), coach: N_("A request from the head coach"),
  owner: N_("A decision of the owner"), injury: N_("A serious injury"), contract: N_("A contract running out"), job: N_("A job offer or dismissal"),
  sack_threat: N_("A threat of dismissal"), finance: N_("A financial problem"), youth: N_("New youth players"), window: N_("The transfer window opening or closing"),
  scouting: N_("A scouting report"),
};

export function SettingsPage() {
  const { status, refresh } = useWorld();
  const prefs = usePrefs();
  const [error, setError] = useState("");
  const settings = status?.career?.settings;
  const update = async (body: J) => { try { setError(""); await api("/api/career/settings", { body }); refresh(); } catch (e: J) { setError(e.message); } };
  const choice = (value: string, set: (v: string) => void, options: [string, string][]) => (
    <div className="segmented">{options.map(([k, l]) => <button key={k} className={value === k ? "on" : ""} onClick={() => set(k)}>{l}</button>)}</div>);
  return (
    <>
      <PageHeader title={t("Settings")} tile={false} crumbs={[{ label: t("Settings") }]} />
      {error && <ErrorNotice error={error} />}
      <div className="grid2">
        <Card title={t("Interface")}>
          <div className="settings-row"><span>{t("Language")}</span><LanguageSwitch /></div>
          <div className="settings-row"><span>{t("Theme")}</span>{choice(prefs.theme, prefs.setTheme, [["dark", t("Dark")], ["light", t("Light")]])}</div>
          <div className="settings-row"><span>{t("Tables")}</span>{choice(prefs.density, prefs.setDensity, [["normal", t("Roomy")], ["compact", t("Compact")]])}</div>
          <div className="settings-row"><span>{t("Keyboard")}</span>
            <span className="muted small"><span className="kbd">Ctrl K</span> {t("search")} · <span className="kbd">[</span> <span className="kbd">]</span> {t("back and forward")} · <span className="kbd">\</span> {t("compact tables")}</span></div>
        </Card>
        {settings && <Card title={t("Time stops for")}>
          <div className="checks">
            {Object.entries(STOP_LABELS).map(([k, l]) => (
              <label key={k} className="check"><input type="checkbox" checked={settings.stops?.[k] ?? true} onChange={(e) => update({ stops: { [k]: e.target.checked } })} />{t(l)}</label>))}
          </div>
          <div className="settings-row"><label className="check"><input type="checkbox" checked={!!settings.autosave} onChange={(e) => update({ autosave: e.target.checked })} />{t("Autosave after long periods")}</label></div>
        </Card>}
        <Card title={t("Saved games")}>
          <p className="muted">{t("Create a world or load another save in the main menu.")}</p>
          <Link className="btn" to="/setup"><Icon name="folder" />{t("Main menu")}</Link>
        </Card>
      </div>
    </>
  );
}

// ------------------------------------------------------------------------------------------------ long operations
const OP_TITLES: Record<string, string> = { create: N_("Creating your football world"), load: N_("Loading your game"), career: N_("Preparing your career") };
const STAGES: Record<string, string> = {
  read_database: N_("Reading the player database"),
  associations: N_("Setting up football associations"),
  clubs_competitions: N_("Creating clubs and competitions"),
  players: N_("Creating players and staff"),
  base_players: N_("Importing players of the main leagues"),
  open_data: N_("Adding open match statistics"),
  snapshot_check: N_("Checking the local data snapshot"),
  clubs_players: N_("Creating clubs and importing players"),
  build_world: N_("Building squads, contracts and economy"),
  calendars: N_("Preparing season calendars"),
  attributes: N_("Generating player attributes"),
  preseason: N_("Playing the seasons already under way"),
  prepare_world: N_("Preparing the game world"),
  read_save: N_("Reading the save file"),
  career_staff: N_("Appointing the club's staff"),
  career_director: N_("Signing your contract as director"),
  career_squad: N_("Loading the squad"),
  career_finances: N_("Preparing the finances and opening day"),
  career_workspace: N_("Setting up your office"),
};

const Ball = ({ still }: { still?: boolean }) => (
  <svg className={`op-ball ${still ? "still" : ""}`} viewBox="0 0 60 60" aria-hidden="true">
    <circle cx="30" cy="30" r="27" fill="none" stroke="currentColor" strokeWidth="2.5" />
    <path d="M30 18l11 8-4 13H23l-4-13z" fill="var(--accent)" />
    <path d="M30 18V4M41 26l13-5M37 39l9 12M23 39l-9 12M19 26 6 21" stroke="currentColor" strokeWidth="2.5" />
  </svg>
);

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** The full screen of a running operation. Every line is a stage the server has really entered; the bar shows a percentage only
 *  when the stage can count its work, otherwise it just moves. */
export function OperationScreen({ op }: { op: J }) {
  const { refresh } = useWorld();
  const nav = useNavigate();
  const [elapsed, setElapsed] = useState<number>(op.elapsed);
  const running = op.state === "running";
  useEffect(() => { setElapsed(op.elapsed); }, [op.elapsed, op.id]);
  useEffect(() => {
    if (!running) return;
    const h = window.setInterval(() => setElapsed((e) => e + 1), 1000);
    return () => window.clearInterval(h);
  }, [running]);
  const dismiss = async (to?: string) => {
    try { await api("/api/ops/dismiss", { body: {} }); } catch { /* the next poll shows the state again */ }
    if (to) nav(to);
    refresh();
  };
  useEffect(() => {
    if (op.state !== "done") return;
    if (op.kind === "career") dismiss(op.result?.club_id ? "/director" : "/director/jobs");
    if (op.kind === "load") dismiss("/director");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [op.state, op.id]);

  const entered: J[] = op.stages;
  const seen = new Set(entered.map((s) => s.key));
  const lastIndex = Math.max(-1, ...op.plan.map((k: string, i: number) => (seen.has(k) ? i : -1)));
  const waiting: string[] = running ? op.plan.slice(lastIndex + 1).filter((k: string) => !seen.has(k)) : [];
  const current = entered.find((s) => s.running);
  const share = current?.total ? Math.round((current.done / current.total) * 100) : null;
  const info: J = op.info ?? {};
  const facts: [string, string][] = [];
  if (info.mode) facts.push([t("Type of world"), t(MODE_NAMES[info.mode] ?? info.mode)]);
  if (info.scale) facts.push([t("World size"), t(SCALE_NAMES[info.scale] ?? info.scale)]);
  if (info.seed !== undefined) facts.push([t("World number"), String(info.seed)]);
  if (info.club) facts.push([t("Club"), info.club]);
  if (info.director) facts.push([t("Director"), info.director]);
  if (info.name && op.kind !== "career") facts.push([t("Save name"), info.name]);
  if (op.state === "done" && op.result?.clubs) facts.push([t("Clubs"), fmt(op.result.clubs)], [t("People"), fmt(op.result.persons)]);
  const title = op.state === "done" ? t("Your world is ready") : op.state === "failed" ? t("It did not work") : op.state === "cancelled" ? t("Cancelled") : t(OP_TITLES[op.kind] ?? op.kind);
  return (
    <div className="op-screen" role="dialog" aria-modal="true" aria-label={title}>
      <div className="op-panel">
        <div className="op-head">
          <Ball still={!running} />
          <div><div className="brandline">Football Universe</div><h1>{title}</h1></div>
        </div>
        {facts.length > 0 && <div className="op-info">{facts.map(([k, v]) => <div key={k}><small>{k}</small><b>{v}</b></div>)}</div>}
        <div className={`op-bar ${running && share === null ? "indeterminate" : ""}`}>
          <i style={running && share === null ? undefined : { width: `${op.state === "done" ? 100 : share ?? 0}%` }} />
        </div>
        <ul className="op-stages" aria-live="polite">
          {entered.map((s, i) => (
            <li key={i} className={s.running ? "running" : "done"}>
              <span className="mark">{s.running ? <span className="spinner" /> : op.state === "failed" && i === entered.length - 1 ? "✕" : "✓"}</span>
              <span>{t(STAGES[s.key] ?? s.key)}{s.running && s.total ? ` — ${t("{done} of {total}", { done: fmt(s.done), total: fmt(s.total) })}` : ""}</span>
              <span className="time">{clock(s.seconds)}</span>
            </li>))}
          {waiting.map((k, i) => <li key={`w${i}`}><span className="mark todo" /><span>{t(STAGES[k] ?? k)}</span></li>)}
        </ul>
        {op.state === "failed" && <div style={{ padding: "0 var(--s-5)" }}><div className="notice error">{srv(op.error)}<br />{t("Your current game and saves were not changed.")}</div></div>}
        <div className="op-foot">
          <span>{t("Time passed")}: <b className="mono">{clock(elapsed)}</b></span>
          {running && op.cancellable && <button disabled={op.cancel_requested} onClick={() => api("/api/ops/cancel", { body: {} }).then(refresh).catch(() => {})}>
            {op.cancel_requested ? t("Stopping after this step…") : t("Cancel")}</button>}
          {running && !op.cancellable && <span>{t("This step cannot be interrupted.")}</span>}
          {op.state === "done" && op.kind === "create" && <span className="toolbar" style={{ margin: 0 }}>
            <button onClick={() => dismiss("/")}>{t("Look around the world")}</button>
            <button className="primary" onClick={() => dismiss("/career/new")}>{t("Choose a club")}</button></span>}
          {(op.state === "failed" || op.state === "cancelled") && <button className="primary" onClick={() => dismiss("/setup")}>{t("Back to the main menu")}</button>}
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ time is passing
export function SimPanel({ job, onClose }: { job: J; onClose: () => void }) {
  const running = job.state === "running";
  const failed = job.state === "failed";
  // "until something happens" and "until the window moves" have no known end date: no percentage is invented for them
  const known = !["event", "window"].includes(job.mode) && !!job.target;
  const share = known && job.total ? Math.min(100, Math.round((job.done / job.total) * 100)) : null;
  useEffect(() => {
    if (job.state !== "done") return;
    const h = window.setTimeout(onClose, 12000);
    return () => window.clearTimeout(h);
  }, [job.state, job.started, onClose]);
  return (
    <div className={`sim-panel ${failed ? "failed" : ""}`} role="status">
      {running && <div className={`op-bar ${share === null ? "indeterminate" : ""}`}><i style={share === null ? undefined : { width: `${share}%` }} /></div>}
      <div className="body">
        <div className="head">
          {running ? <span className="spinner" /> : <Icon name={failed ? "alert" : "check"} />}
          <span className="grow">{running ? t("Time is passing") : failed ? t("Time could not be advanced") : t("Stopped")}</span>
          {!running && <button className="ghost iconbtn" onClick={onClose} aria-label={t("Close")}><Icon name="close" /></button>}
        </div>
        {!failed && <div className="big-date">{date(job.date)}</div>}
        {running && <>
          <div className="row"><span>{known ? t("Until {date}", { date: date(job.target) }) : t("Until something needs your attention")}</span>
            <span>{tn(job.done, "{n} day", "{n} days")}{share !== null && ` · ${share}%`}</span></div>
          <div style={{ marginTop: 10, textAlign: "right" }}><button onClick={() => api("/api/time/cancel", { body: {} }).catch(() => {})}>{t("Stop after this day")}</button></div>
        </>}
        {job.state === "done" && <>
          {job.reason && <p><b>{srv(job.reason)}</b></p>}
          <div className="row"><span>{tn(job.done, "{n} day simulated", "{n} days simulated")}</span><span>{tn(job.matches ?? 0, "{n} match played", "{n} matches played")}</span></div>
        </>}
        {failed && <>
          <div className="notice error">{srv(job.error)}</div>
          <p className="small muted">{t("Load your last save from the main menu to continue.")}</p>
          <Link className="btn" to="/setup">{t("Main menu")}</Link>
        </>}
      </div>
    </div>
  );
}

export function useSaves() { return useApi<J>("/api/saves", undefined, []); }
