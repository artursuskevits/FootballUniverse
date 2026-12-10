import { srv } from "./i18n";
import { t } from "./i18n";
import { Fragment, useMemo, useState } from "react";
import { J, useApi } from "./api";
import { AssocLink, Card, fmt, Loading } from "./ui";
import { StatusPill } from "./formats";

const STATUS_CLASS: J = {
  "several tiers": "ok", "top division only": "part", "clubs without a simulated league": "part",
  "no league in local data (gap)": "todo", "no national league (confirmed)": "syn",
};

const SORTS: J = {
  code: (r: J) => r.code, depth: (r: J) => r.pyramid_depth, known: (r: J) => r.competitions_known, sim: (r: J) => r.competitions_simulated,
  clubs: (r: J) => r.clubs, real: (r: J) => r.players_real, complete: (r: J) => r.squad_completeness ?? -1,
};

/** Global coverage matrix: what the world contains per association, what is known but not simulated, and why. */
export function CoveragePage() {
  const { data, error, loading } = useApi("/api/coverage", undefined, []);
  const [q, setQ] = useState("");
  const [confed, setConfed] = useState("");
  const [status, setStatus] = useState("");
  const [sort, setSort] = useState("code");
  const [desc, setDesc] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const rows = useMemo(() => {
    if (!data) return [];
    const ql = q.toLowerCase();
    const r = data.rows.filter((x: J) => (!confed || x.confed === confed) && (!status || x.status === status)
      && (!ql || x.code.toLowerCase().includes(ql) || x.association.toLowerCase().includes(ql)));
    const f = SORTS[sort];
    r.sort((a: J, b: J) => { const u = f(a), v = f(b); return (u < v ? -1 : u > v ? 1 : 0) * (desc ? -1 : 1); });
    return r;
  }, [data, q, confed, status, sort, desc]);
  if (!data) return <Loading error={error} loading={loading} />;
  const s = data.summary;
  const confeds = Array.from(new Set(data.rows.map((x: J) => x.confed))).sort() as string[];
  const th = (k: string, label: string, right = false) => (
    <th className={right ? "num" : ""} style={{ cursor: "pointer" }} aria-sort={sort === k ? (desc ? "descending" : "ascending") : "none"}
        onClick={() => { if (sort === k) setDesc(!desc); else { setSort(k); setDesc(k !== "code"); } }}>
      {label}{sort === k ? (desc ? " ↓" : " ↑") : ""}
    </th>);
  return (
    <div>
      <h1>{t("Global data coverage")}</h1>
      <p className="muted small">{srv(s.note)}</p>
      <div className="grid2">
        <Card title={t("Associations")}>
          <div className="small">{s.associations}{" "}{t("associations;")}{" "}{s.with_simulated_league}{" "}{t("with a simulated league;")}{" "}{s.with_real_players_in_clubs}{" "}{t("with real players in their clubs.")}</div>
          <div className="small" style={{ marginTop: 6 }}>{Object.entries(s.by_status).map(([k, v]) => (
            <button key={k} className={`chip ${status === k ? "active" : ""}`} style={{ marginRight: 4, marginBottom: 4, cursor: "pointer" }}
                    onClick={() => setStatus(status === k ? "" : k)} aria-pressed={status === k}>{k}: {String(v)}</button>))}</div>
        </Card>
        <Card title={t("Competitions and clubs")}>
          <div className="small">{t("Known leagues")}{" "}{fmt(s.competitions_known)}{t(", simulated")}{" "}{fmt(s.competitions_simulated)}{t(", regional groups")}{" "}{s.regional_groups} <span className="muted">(+{fmt(s.minor_items_not_counted)}{" "}{t("found items naming fewer than 6 clubs, not counted as leagues)")}</span>.</div>
          <div className="small">{t("Clubs")}{" "}{fmt(s.clubs)}{t("; players: real")}{" "}{fmt(s.players_real)}{t(", synthetic (labelled)")}{" "}{fmt(s.players_synthetic)}.</div>
        </Card>
      </div>
      <div className="toolbar">
        <input placeholder={t("Filter by code or name…")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t("Filter associations")} />
        <select value={confed} onChange={(e) => setConfed(e.target.value)} aria-label={t("Confederation")}>
          <option value="">{t("All confederations")}</option>{confeds.map((c) => <option key={c}>{c}</option>)}
        </select>
        <span className="muted small">{rows.length}{" "}{t("shown")}</span>
      </div>
      <div className="tablewrap cov-table"><table className="data">
        <thead><tr>{th("code", "Association")}<th>{t("Confed")}</th><th>{t("Status")}</th>{th("known", "Known", true)}{th("sim", "Simulated", true)}
          {th("depth", "Tiers", true)}<th className="num">{t("Groups")}</th>{th("clubs", "Clubs", true)}{th("real", "Real players", true)}
          {th("complete", "Squads real", true)}<th>{t("Regulation")}</th></tr></thead>
        <tbody>{rows.map((r: J) => (
          <Fragment key={r.code}>
            <tr onClick={() => setOpen(open === r.code ? null : r.code)} style={{ cursor: "pointer" }} aria-expanded={open === r.code}>
              <td><AssocLink id={r.id} name={`${r.code} — ${r.association}`} /></td><td>{srv(r.confed)}</td>
              <td><span className={`pill ${STATUS_CLASS[r.status] ?? "todo"}`}>{srv(r.status)}</span></td>
              <td className="num">{r.competitions_known}</td><td className="num">{r.competitions_simulated}</td>
              <td className="num">{r.pyramid_depth || "—"}</td><td className="num">{r.regional_groups || "—"}</td>
              <td className="num">{fmt(r.clubs)}</td><td className="num">{fmt(r.players_real)}</td>
              <td className="num">{r.squad_completeness == null ? "—" : `${Math.round(r.squad_completeness * 100)}%`}</td>
              <td><StatusPill status={r.regulation_status} /></td>
            </tr>
            {open === r.code && <tr><td colSpan={11}><Detail r={r} /></td></tr>}
          </Fragment>))}</tbody>
      </table></div>
    </div>
  );
}

function Detail({ r }: { r: J }) {
  return (
    <div className="small" style={{ padding: "6px 4px" }}>
      <div><b>{t("Sources:")}</b> {r.sources.length ? r.sources.join("; ") : t("none in the local data")}{r.data_date ? ` · Wikidata retrieved ${r.data_date}` : ""}</div>
      {r.gaps.length > 0 && <div><b>{t("Gaps:")}</b> {r.gaps.join("; ")}</div>}
      <div><b>{t("Squads:")}</b> {Object.entries(r.squads).map(([k, v]) => `${k} ${v}`).join(", ") || t("no clubs")}
        {r.registry_clubs ? ` · ${r.registry_clubs} registry clubs (names only, synthetic squads)` : ""}
        {r.teams_non_first ? ` · ${r.teams_non_first} reserve/youth teams` : ""}</div>
      {r.leagues.length > 0 && <div><b>{t("Simulated:")}</b> {r.leagues.map((l: J) => `${l.name} (T${l.tier}, ${l.clubs} clubs${l.real ? "" : ", synthetic"})`).join("; ")}</div>}
      {r.known_not_simulated.length > 0 && <div><b>{t("Known, not simulated:")}</b>
        <ul style={{ margin: "2px 0 0 16px" }}>{r.known_not_simulated.map((k: J, i: number) => <li key={i}>{k.name} ({k.clubs}{" "}{t("clubs):")}{" "}{srv(k.reason)}</li>)}</ul></div>}
      {r.minor_items_not_counted > 0 && <div className="muted">{r.minor_items_not_counted}{" "}{t("other found item(s) name fewer than 6 clubs (season items, unnamed ids): not counted as leagues.")}</div>}
    </div>
  );
}
