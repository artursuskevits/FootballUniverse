import { createContext, ReactNode, useContext, useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { J, useApi } from "./api";

export type WorldCtx = { status: J; tick: number; refresh: () => void };
export const World = createContext<WorldCtx>({ status: null, tick: 0, refresh: () => {} });
export const useWorld = () => useContext(World);

export type Crumb = { label: string; to?: string };
export type Saved = { path: string; title: string };
export type Prefs = {
  theme: string; density: string; bookmarks: Saved[]; recent: Saved[]; collapsed: boolean;
  setTheme: (t: string) => void; setDensity: (d: string) => void; toggleBookmark: (s: Saved) => void; setCollapsed: (c: boolean) => void;
};
export const PrefsCtx = createContext<Prefs>({ theme: "dark", density: "normal", bookmarks: [], recent: [], collapsed: false,
  setTheme: () => {}, setDensity: () => {}, toggleBookmark: () => {}, setCollapsed: () => {} });
export const usePrefs = () => useContext(PrefsCtx);
export const MetaCtx = createContext<{ crumbs: Crumb[]; set: (title: string, crumbs: Crumb[], path: string) => void }>({ crumbs: [], set: () => {} });

export const fmt = (n: number | undefined | null) => (n === undefined || n === null ? "–" : n.toLocaleString("en-US"));

export function Loading({ error, loading }: { error?: string; loading?: boolean }) {
  if (error) return <div className="notice error">{error}</div>;
  if (loading) return <div className="muted pad">Loading…</div>;
  return null;
}

export function NotImplemented({ children }: { children: ReactNode }) {
  return <div className="notice todo"><b>Not implemented yet.</b> {children}</div>;
}

export function Card({ title, children, right }: { title?: string; children: ReactNode; right?: ReactNode }) {
  return (
    <section className="card">
      {title && (
        <header>
          <h3>{title}</h3>
          <div>{right}</div>
        </header>
      )}
      <div className="body">{children}</div>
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
    <div className="tablewrap">
      <Loading error={error} />
      <table className="data">
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} style={{ textAlign: c.align, width: c.width }}
                  className={c.sort ? "sortable" : ""}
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
                <td key={c.key} style={{ textAlign: c.align }}>{c.render ? c.render(r) : r[c.key]}</td>
              ))}
            </tr>
          ))}
          {!loading && data && data.rows.length === 0 && (
            <tr><td colSpan={columns.length} className="muted pad">{empty ?? "No results."}</td></tr>
          )}
        </tbody>
      </table>
      <div className="pager">
        <span className="muted">{fmt(total)} results{loading ? " · loading…" : ""}</span>
        <span>
          <button disabled={page <= 1} onClick={() => onPage(1)}>«</button>
          <button disabled={page <= 1} onClick={() => onPage(page - 1)}>‹</button>
          <span className="pageno">Page {page} / {fmt(pages)}</span>
          <button disabled={page >= pages} onClick={() => onPage(page + 1)}>›</button>
          <button disabled={page >= pages} onClick={() => onPage(pages)}>»</button>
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

export const PlayerLink = ({ id, name }: { id: number; name: string }) => <Link to={`/person/${id}`}>{name}</Link>;
export const ClubLink = ({ id, name }: { id?: number | null; name?: string | null }) =>
  id ? <Link to={`/club/${id}`}>{name}</Link> : <span className="muted">—</span>;
export const AssocLink = ({ id, name }: { id?: number | null; name?: string | null }) =>
  id ? <Link to={`/association/${id}`}>{name}</Link> : <span className="muted">—</span>;
export const CompLink = ({ id, name }: { id?: number | null; name?: string | null }) =>
  id ? <Link to={`/competition/${id}`}>{name}</Link> : <span className="muted">—</span>;

/** Stable identity colour per entity name (fixed saturation/lightness keeps contrast). */
export function identityColor(name: string) {
  let h = 0;
  for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) % 360;
  return `hsl(${h} 38% 36%)`;
}
export const initials = (name: string) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((x) => x[0]).join("").toUpperCase();

/** Page header: identity tile, title, meta chips, bookmark; also publishes breadcrumbs and the title for history/recent. */
export function PageHeader({ title, crumbs = [], chips, actions, tile = true }: { title: ReactNode; crumbs?: Crumb[]; chips?: ReactNode; actions?: ReactNode; tile?: boolean }) {
  const loc = useLocation();
  const { set } = useContext(MetaCtx);
  const { bookmarks, toggleBookmark } = usePrefs();
  const text = typeof title === "string" ? title : "";
  const key = JSON.stringify(crumbs);
  useEffect(() => { set(text, crumbs, loc.pathname); /* eslint-disable-next-line */ }, [text, key, loc.pathname]);
  const on = bookmarks.some((b) => b.path === loc.pathname);
  return (
    <div className="page-head">
      {tile && text && <div className="tile" style={{ background: identityColor(text) }} aria-hidden>{initials(text)}</div>}
      <div className="titles">
        <h1>{title}</h1>
        {chips && <div className="meta">{chips}</div>}
      </div>
      {actions}
      {text && <button className={`star ${on ? "on" : ""}`} aria-pressed={on} aria-label={on ? "Remove bookmark" : "Bookmark this page"}
                       title={on ? "Remove bookmark" : "Bookmark"} onClick={() => toggleBookmark({ path: loc.pathname, title: text })}>{on ? "★" : "☆"}</button>}
    </div>
  );
}

export function Facts({ items }: { items: [string, ReactNode][] }) {
  return <div className="facts">{items.map(([k, v]) => <div className="fact" key={k}><div className="v">{v}</div><div className="k">{k}</div></div>)}</div>;
}

export function Rating({ value }: { value: number }) {
  const cls = value >= 18 ? "r-elite" : value >= 16 ? "r-high" : value >= 13 ? "r-good" : value >= 10 ? "r-mid" : "r-low";
  return <span className={`rating ${cls}`} title="Public perceived rating (1–20), margin of error about 3">{value}</span>;
}

export function Tabs({ tabs, active, onChange }: { tabs: string[]; active: string; onChange: (t: string) => void }) {
  return (
    <div className="tabs">
      {tabs.map((t) => (
        <button key={t} className={t === active ? "on" : ""} onClick={() => onChange(t)}>{t}</button>
      ))}
    </div>
  );
}

export const MONTHS = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
