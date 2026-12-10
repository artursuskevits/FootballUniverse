import { createContext, CSSProperties, ReactNode, useContext, useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { J, useApi } from "./api";
import { clubStyle, Crest, Flag, initials as clubInitials } from "./gfx";
import { country, date, fmt, N_, srv, t, tn } from "./i18n";

export { fmt };

export type WorldCtx = { status: J; tick: number; refresh: () => void };
export const World = createContext<WorldCtx>({ status: null, tick: 0, refresh: () => {} });
export const useWorld = () => useContext(World);

export type Crumb = { label: string; to?: string };
export type Saved = { path: string; title: string };
export type Prefs = {
  theme: string; density: string; bookmarks: Saved[]; recent: Saved[];
  setTheme: (t: string) => void; setDensity: (d: string) => void; toggleBookmark: (s: Saved) => void;
};
export const PrefsCtx = createContext<Prefs>({ theme: "dark", density: "normal", bookmarks: [], recent: [],
  setTheme: () => {}, setDensity: () => {}, toggleBookmark: () => {} });
export const usePrefs = () => useContext(PrefsCtx);
export const MetaCtx = createContext<{ crumbs: Crumb[]; set: (title: string, crumbs: Crumb[], path: string) => void }>({ crumbs: [], set: () => {} });

/** An error of the server in the user's language, with a way forward. */
/** A club page opened by a director without a club: not an error, there is simply nothing to show yet. */
export function NoClub() {
  return (
    <div className="notice">
      <b>{t("You have no club at the moment.")}</b>{" "}{t("The squad, the coach and the owner appear here once you take a job.")}
      <div className="actions"><Link className="btn" to="/director/jobs">{t("Look for a job")}</Link></div>
    </div>
  );
}

export function ErrorNotice({ error, onRetry }: { error: string; onRetry?: () => void }) {
  if (error === "you have no club") return <NoClub />;
  const offline = /failed to fetch|networkerror|load failed/i.test(error);
  return (
    <div className="notice error" role="alert">
      <b>{offline ? t("The game server does not answer.") : t("Something went wrong.")}</b>{" "}
      {offline ? t("Check that the game window is still open, then try again.") : srv(error)}
      <div className="actions">
        <button onClick={onRetry ?? (() => window.location.reload())}>{t("Try again")}</button>
        <Link className="btn ghost" to="/setup">{t("Main menu")}</Link>
      </div>
    </div>
  );
}

/** Placeholder while a page loads; after a few seconds it says that the work is still going on. */
export function Loading({ error, loading, what }: { error?: string; loading?: boolean; what?: string }) {
  const [slow, setSlow] = useState(0);
  useEffect(() => {
    if (!loading || error) return;
    const start = Date.now();
    const h = window.setInterval(() => setSlow(Math.round((Date.now() - start) / 1000)), 1000);
    return () => window.clearInterval(h);
  }, [loading, error]);
  if (error) return <ErrorNotice error={error} />;
  if (!loading) return null;
  return (
    <div className="loading" role="status">
      <div className="what"><span className="spinner" />{what ?? t("Loading…")}{slow >= 3 && <span className="faint">{tn(slow, "{n} second", "{n} seconds")}</span>}
        {slow >= 15 && <span className="faint">{t("A large world takes longer. The game has not stopped.")}</span>}</div>
      <div className="skeleton tall" /><div className="skeleton" /><div className="skeleton" style={{ width: "70%" }} />
    </div>
  );
}

export function NotImplemented({ children }: { children: ReactNode }) {
  return <div className="notice todo"><b>{t("Not implemented yet.")}</b> {children}</div>;
}

export function Card({ title, children, right, flush, className = "" }: { title?: ReactNode; children: ReactNode; right?: ReactNode; flush?: boolean; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {title && (
        <header>
          <h3>{title}</h3>
          <div>{right}</div>
        </header>
      )}
      <div className={`body ${flush ? "flush" : ""}`}>{children}</div>
    </section>
  );
}

export type Col = {
  key: string;
  label: string;
  sort?: string;
  align?: "right" | "center";
  render?: (row: J) => ReactNode;
  width?: number;
};

/** Server-paginated, server-sorted table. The browser never receives more than one page. */
export function ServerTable({
  url, params, columns, sort, order, onSort, page, onPage, size = 25, rowKey = "id", empty,
}: {
  url: string; params: Record<string, J>; columns: Col[]; sort?: string; order?: "asc" | "desc";
  onSort?: (s: string, o: "asc" | "desc") => void; page: number; onPage: (p: number) => void; size?: number;
  rowKey?: string; empty?: string;
}) {
  const { tick } = useWorld();
  const { data, error, loading } = useApi(url, { ...params, sort, order, page, size }, [tick]);
  const total: number = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / size));
  return (
    <div className="tablewrap" aria-busy={loading}>
      {error && <ErrorNotice error={error} />}
      <table className="data">
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} style={{ textAlign: c.align, width: c.width }}
                  className={c.sort ? "sortable" : ""}
                  aria-sort={c.sort && sort === c.sort ? (order === "asc" ? "ascending" : "descending") : undefined}
                  onClick={() => c.sort && onSort?.(c.sort, sort === c.sort && order === "asc" ? "desc" : "asc")}>
                {c.label}{c.sort && sort === c.sort ? (order === "asc" ? " ▲" : " ▼") : ""}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {(data?.rows ?? []).map((r: J) => (
            <tr key={r[rowKey]}>
              {columns.map((c) => (
                <td key={c.key} style={{ textAlign: c.align }}>{c.render ? c.render(r) : typeof r[c.key] === "string" ? srv(r[c.key]) : r[c.key]}</td>
              ))}
            </tr>
          ))}
          {!data && loading && Array.from({ length: 8 }, (_, i) => <tr key={i}><td colSpan={columns.length}><div className="skeleton" /></td></tr>)}
          {!loading && data && data.rows.length === 0 && (
            <tr><td colSpan={columns.length} className="empty">{empty ?? t("No results.")}</td></tr>
          )}
        </tbody>
      </table>
      <div className="pager">
        <span className="muted">{tn(total, "{n} result", "{n} results")} {loading && <span className="spinner" aria-label={t("Loading…")} />}</span>
        <span>
          <button disabled={page <= 1} onClick={() => onPage(1)} aria-label={t("First page")}>«</button>
          <button disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label={t("Previous page")}>‹</button>
          <span className="pageno">{t("Page {page} of {pages}", { page: fmt(page), pages: fmt(pages) })}</span>
          <button disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label={t("Next page")}>›</button>
          <button disabled={page >= pages} onClick={() => onPage(pages)} aria-label={t("Last page")}>»</button>
        </span>
      </div>
    </div>
  );
}

/** Convenience state for table params. */
export function useTable(defaultSort = "name", defaultOrder: "asc" | "desc" = "asc") {
  const [sort, setSort] = useState(defaultSort);
  const [order, setOrder] = useState<"asc" | "desc">(defaultOrder);
  const [page, setPage] = useState(1);
  return {
    sort, order, page, setPage,
    onSort: (s: string, o: "asc" | "desc") => { setSort(s); setOrder(o); setPage(1); },
    reset: () => setPage(1),
  };
}

const none = <span className="faint">—</span>;
export const PlayerLink = ({ id, name }: { id: number; name: string }) => <Link to={`/person/${id}`}>{name}</Link>;
export const ClubLink = ({ id, name, crest = true }: { id?: number | null; name?: string | null; crest?: boolean }) =>
  !id || !name ? none : <span className="with-icon">{crest && <Crest name={name} size={16} />}<Link to={`/club/${id}`}>{name}</Link></span>;
export const AssocLink = ({ id, name, flag = true }: { id?: number | null; name?: string | null; flag?: boolean }) =>
  !id || !name ? none : <span className="with-icon">{flag && <Flag name={name} />}<Link to={`/association/${id}`}>{country(name)}</Link></span>;
export const CompLink = ({ id, name }: { id?: number | null; name?: string | null }) => (id && name ? <Link to={`/competition/${id}`}>{srv(name)}</Link> : none);
/** A nationality: flag and localised country name. */
export const Nation = ({ name }: { name: string | null | undefined }) =>
  name ? <span className="with-icon"><Flag name={name} /><span>{country(name)}</span></span> : none;

export const POSITIONS = [N_("GK"), N_("DEF"), N_("MID"), N_("FWD")];
export const Pos = ({ value }: { value: string }) => <span className={`pos ${value}`}>{t(value)}</span>;
export const Res = ({ value }: { value?: string }) => <span className={`res ${value ?? "none"}`}>{value ? t(`${value}|result`) : ""}</span>;
export const _results = [N_("W|result"), N_("D|result"), N_("L|result")];

/** Publishes breadcrumbs and the page title (for recent pages and bookmarks) and returns the bookmark button. */
function useHeader(text: string, crumbs: Crumb[]) {
  const loc = useLocation();
  const { set } = useContext(MetaCtx);
  const { bookmarks, toggleBookmark } = usePrefs();
  const key = JSON.stringify(crumbs);
  useEffect(() => { set(text, crumbs, loc.pathname); /* eslint-disable-next-line */ }, [text, key, loc.pathname]);
  const on = bookmarks.some((b) => b.path === loc.pathname);
  const label = on ? t("Remove bookmark") : t("Bookmark this page");
  return text ? <button className={`star ${on ? "on" : ""}`} aria-pressed={on} aria-label={label} title={label}
                        onClick={() => toggleBookmark({ path: loc.pathname, title: text })}>{on ? "★" : "☆"}</button> : null;
}

/** Page header of a page without a club identity. */
export function PageHeader({ title, crumbs = [], chips, actions, tile = true, flag }:
  { title: ReactNode; crumbs?: Crumb[]; chips?: ReactNode; actions?: ReactNode; tile?: boolean; flag?: string }) {
  const text = typeof title === "string" ? title : "";
  const star = useHeader(text, crumbs);
  return (
    <div className="page-head">
      {flag ? <Flag name={flag} size={54} /> : tile && text ? <div className="avatar" aria-hidden>{clubInitials(text)}</div> : null}
      <div className="titles">
        <h1>{title}</h1>
        {chips && <div className="meta">{chips}</div>}
      </div>
      {actions}
      {star}
    </div>
  );
}

/** The expressive header: the club's colours, crest and key numbers. */
export function Hero({ club, title, kicker, meta, crumbs = [], stats, actions, strip, badge }: {
  club: string; title: string; kicker?: ReactNode; meta?: ReactNode; crumbs?: Crumb[]; stats?: [string, ReactNode][];
  actions?: ReactNode; strip?: [string, ReactNode][]; badge?: ReactNode;
}) {
  const star = useHeader(title, crumbs);
  return (
    <div className="hero" style={clubStyle(club) as CSSProperties}>
      <div className="hero-main">
        {badge ?? <Crest name={club} size={76} />}
        <div className="hero-name">
          {kicker && <div className="kicker">{kicker}</div>}
          <h1>{title}</h1>
          {meta && <div className="meta">{meta}</div>}
        </div>
        {stats && <div className="hero-side">{stats.map(([k, v]) => <div className="hero-stat" key={k}><small>{k}</small><b>{v}</b></div>)}</div>}
        {actions}
        {star}
      </div>
      {strip && <div className="hero-strip">{strip.map(([k, v]) => <div key={k}><small>{k}</small><b>{v}</b></div>)}</div>}
    </div>
  );
}

export function Facts({ items }: { items: [string, ReactNode][] }) {
  return <div className="facts">{items.map(([k, v]) => <div className="fact" key={k}><div className="v">{v}</div><div className="k">{k}</div></div>)}</div>;
}

export function Rating({ value, big }: { value: number; big?: boolean }) {
  const cls = value >= 18 ? "r-elite" : value >= 16 ? "r-high" : value >= 13 ? "r-good" : value >= 10 ? "r-mid" : "r-low";
  return <span className={`rating ${big ? "big" : ""} ${cls}`} title={t("Public estimate on a scale of 1–20; it can be wrong by about 3")}>{value}</span>;
}

export function Meter({ value, max, tone = "", title }: { value: number; max: number; tone?: "" | "warn" | "info" | "gold" | "err"; title?: string }) {
  const pct = Math.max(0, Math.min(100, (value / Math.max(max, 1)) * 100));
  return <div className="meter" title={title}><div className={tone} style={{ width: `${pct}%` }} /></div>;
}

/** Tabs keep a stable (English) value as their state; only the label on screen is translated. */
export function Tabs({ tabs, active, onChange, counts }: { tabs: string[]; active: string; onChange: (t: string) => void; counts?: Record<string, number> }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((x) => (
        <button key={x} role="tab" aria-selected={x === active} className={x === active ? "on" : ""} onClick={() => onChange(x)}>
          {t(x)}{counts?.[x] !== undefined && <span className="count">{fmt(counts[x])}</span>}
        </button>
      ))}
    </div>
  );
}

export const MONTHS = ["", N_("January"), N_("February"), N_("March"), N_("April"), N_("May"), N_("June"), N_("July"), N_("August"), N_("September"),
  N_("October"), N_("November"), N_("December")];
export const day = date;
