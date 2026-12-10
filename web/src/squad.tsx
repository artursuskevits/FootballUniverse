import { useState } from "react";
import { Link } from "react-router-dom";
import { api, J, useApi } from "./api";
import { TextButton } from "./dialogs";
import { date, dec, money, N_, srv, t } from "./i18n";
import { Pitch } from "./pitch";
import { Card, ErrorNotice, Hero, Loading, Nation, NoClub, PlayerLink, Pos, Rating, Tabs, useWorld } from "./ui";

// values sent to the server; only the label is translated
const PLAN: [string, string][] = [["", "–"], ["keep", N_("Keep")], ["sell", N_("Sell|plan")], ["loan out", N_("Loan out")], ["key player", N_("Key player")], ["prospect", N_("Prospect")]];
const GROUPS: [string, string][] = [["first", N_("First team")], ["reserve", N_("Reserves")], ["youth", N_("Youth team")], ["loaned_out", N_("Out on loan")],
  ["loaned_in", N_("Here on loan")], ["unregistered", N_("Not registered")]];

export function SquadPlanner() {
  const { status, tick, refresh } = useWorld();
  const [n, setN] = useState(0);
  const [tab, setTab] = useState("First team");
  const [sort, setSort] = useState("pos");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const d = useApi<J>("/api/director/squad", undefined, [tick, n]);
  if (status?.career && !status.career.club) return <NoClub />;
  if (!d.data) return <Loading error={d.error} loading what={t("Loading the squad…")} />;
  const g = d.data.groups;
  const key = GROUPS.find(([, l]) => l === tab)![0];
  const club: string = status?.career?.club?.name ?? "";
  const act = async (url: string, body: J) => {
    if (busy) return;
    setBusy(true);
    try { setErr(""); await api(url, { body }); setN((x) => x + 1); refresh(); } catch (e: J) { setErr(e.message); } finally { setBusy(false); }
  };
  const rows: J[] = [...g[key]].sort((a, b) => sort === "age" ? a.age - b.age : sort === "rating" ? b.perceived - a.perceived : sort === "value" ? b.value - a.value
    : sort === "contract" ? a.contract_months - b.contract_months : 0);
  const all: J[] = [...g.first, ...g.reserve, ...g.youth];
  return (
    <>
      <Hero club={club} title={t("Squad planner")} kicker={club} crumbs={[{ label: t("Office"), to: "/director" }, { label: t("Squad planner") }]}
        stats={[[t("Players"), all.length], [t("Squad value"), money(all.reduce((s, p) => s + p.value, 0))], [t("Wages a year"), money(all.reduce((s, p) => s + p.wage, 0))]]} />
      {err && <ErrorNotice error={err} onRetry={() => setErr("")} />}
      <Card title={t("Squad depth")} flush right={<span className="small muted">{t("Best available by public rating")}</span>}>
        <Pitch club={club} data={d.data} />
      </Card>
      <div className="toolbar" style={{ alignItems: "flex-end" }}>
        <div style={{ flex: 1, minWidth: 0 }}><Tabs tabs={GROUPS.map(([, l]) => l)} active={tab} onChange={setTab}
          counts={Object.fromEntries(GROUPS.map(([k, l]) => [l, g[k].length]))} /></div>
        <select value={sort} onChange={(e) => setSort(e.target.value)} aria-label={t("Sort")} style={{ marginBottom: "var(--s-3)" }}>
          <option value="pos">{t("By position")}</option><option value="rating">{t("By rating")}</option>
          <option value="age">{t("By age")}</option><option value="value">{t("By value")}</option><option value="contract">{t("By contract end")}</option></select>
      </div>
      <div className="wide-table">
        <table className="data"><thead><tr><th>{t("Pos.")}</th><th>{t("Name")}</th><th className="num">{t("Age")}</th><th>{t("Nationality")}</th><th>{t("Rating")}</th>
          <th className="num">{t("Value")}</th><th className="num">{t("Wage")}</th><th>{t("Contract until")}</th><th className="num">{t("Apps")}</th><th className="num">{t("Avg. mark")}</th>
          <th>{t("Plan")}</th><th /></tr></thead>
          <tbody>
            {rows.length === 0 && <tr><td colSpan={12} className="empty">{t("Nobody is in this group.")}</td></tr>}
            {rows.map((p) => (
              <tr key={p.id}>
                <td><Pos value={p.position} /></td>
                <td><PlayerLink id={p.id} name={p.name} />
                  {p.availability.injured_until && <span className="chip warn">✚ {t("until {date}", { date: date(p.availability.injured_until) })}</span>}
                  {!p.registered && <span className="chip">{t("not registered")}</span>}{p.listed && <span className="chip">{t("for sale")}</span>}{p.loan_listed && <span className="chip">{t("for loan")}</span>}
                  {p.host && <span className="muted small"> → {p.host}</span>}{p.parent && <span className="muted small"> ← {p.parent}</span>}
                  {p.note && <div className="muted small">{p.note}</div>}</td>
                <td className="num">{p.age}</td><td><Nation name={p.nation} /></td><td><Rating value={p.perceived} /></td>
                <td className="num">{money(p.value)}</td><td className="num">{money(p.wage)}</td>
                <td className={p.contract_months <= 6 ? "loss" : ""}>{p.contract_end ? date(p.contract_end) : srv("–")}</td>
                <td className="num">{p.stats ? p.stats.apps : "–"}</td><td className="num">{p.stats?.rating ? dec(p.stats.rating, 2) : "–"}</td>
                <td><select value={p.plan} disabled={busy} onChange={(e) => act("/api/director/plan", { player_id: p.id, status: e.target.value })} aria-label={t("Plan")}>
                  {PLAN.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}</select></td>
                <td><div className="cell-actions">
                  {key === "first" && p.age < 22 && <button disabled={busy} onClick={() => act("/api/director/move-team", { player_id: p.id, team: "youth" })}>{t("To youth")}</button>}
                  {key === "youth" && <button disabled={busy} onClick={() => act("/api/director/move-team", { player_id: p.id, team: "first" })}>{t("To first team")}</button>}{" "}
                  <TextButton label={t("Note")} prompt={t("Note on this player")} initial={p.note ?? ""} onDone={(text) => act("/api/director/note", { person_id: p.id, text })} />{" "}
                  {(key === "first" || key === "reserve") && <Link className="btn" to={`/director/sell/${p.id}`}>{t("Sell or loan")}</Link>}
                </div></td>
              </tr>))}
          </tbody></table>
      </div>
    </>
  );
}
