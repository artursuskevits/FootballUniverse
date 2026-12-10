import { srv } from "./i18n";
import { t } from "./i18n";
// Side-by-side comparison of up to four players. Uses only the public person view: no hidden values can appear here.
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { J, useApi } from "./api";
import { Card, ClubLink, Loading, PlayerLink, Rating, useWorld } from "./ui";

const MAX = 4;
const words = (k: string) => k.replace(/^gk_/, "").replace(/_/g, " ");

export function ComparePage() {
  const [sp, setSp] = useSearchParams();
  const { tick } = useWorld();
  const ids = (sp.get("ids") ?? "").split(",").filter(Boolean).slice(0, MAX);
  const [q, setQ] = useState("");
  const found = useApi(q.trim().length >= 2 ? "/api/players" : null, { q: q.trim(), size: 8, sort: "perceived", order: "desc" }, [tick]);
  const a = useApi(ids[0] ? `/api/persons/${ids[0]}` : null, undefined, [tick]);
  const b = useApi(ids[1] ? `/api/persons/${ids[1]}` : null, undefined, [tick]);
  const c = useApi(ids[2] ? `/api/persons/${ids[2]}` : null, undefined, [tick]);
  const d = useApi(ids[3] ? `/api/persons/${ids[3]}` : null, undefined, [tick]);
  const slots = [a, b, c, d].slice(0, ids.length);
  const players: J[] = slots.map((s, i) => (s.data && String(s.data.id ?? ids[i]) === ids[i] ? s.data : null)).filter((p): p is J => !!p?.profile);
  const set = (next: string[]) => setSp(next.length ? { ids: next.join(",") } : {});
  const idOf = (p: J) => ids[slots.findIndex((s) => s.data === p)];

  const blocks: Record<string, string[]> = {};
  players.forEach((p) => Object.entries(p.profile.attributes as Record<string, Record<string, number>>).forEach(([block, attrs]) => {
    blocks[block] = [...new Set([...(blocks[block] ?? []), ...Object.keys(attrs)])];
  }));
  const line = (label: string, cell: (p: J) => any) => (
    <tr key={label}><th scope="row">{label}</th>{players.map((p) => <td key={idOf(p)}>{cell(p)}</td>)}</tr>);

  return (
    <div>
      <h1>{t("Compare players")}</h1>
      <div className="toolbar">
        <input placeholder={t("Add a player: type a name…")} value={q} onChange={(e) => setQ(e.target.value)} disabled={ids.length >= MAX} />
        <span className="muted small">{ids.length}{" "}{t("of")}{" "}{MAX}</span>
      </div>
      {q.trim().length >= 2 && ids.length < MAX && (
        <ul className="plain">{(found.data?.rows ?? []).filter((r: J) => !ids.includes(String(r.id))).map((r: J) => (
          <li key={r.id}><button onClick={() => { set([...ids, String(r.id)]); setQ(""); }}>{t("Add")}</button> {r.name}
            <span className="muted small"> · {srv(r.position)} · {r.age} · {r.club ?? t("no club")}</span></li>))}</ul>)}
      {!ids.length && <p className="muted">{t("Search for two to four players, or use “Compare” on a player's page.")}</p>}
      {ids.length > 0 && !players.length && <Loading error={slots.find((s) => s.error)?.error} loading />}
      {players.length > 0 && (
        <Card title={t("Public estimates (1-20)")}>
          <p className="muted small">{t("These are estimates with a margin of two points or more: small differences mean nothing.")}</p>
          <table className="data compare">
            <thead><tr><th></th>{players.map((p) => (
              <th key={idOf(p)}><PlayerLink id={p.id ?? idOf(p)} name={p.name} />{" "}
                <button aria-label={`Remove ${p.name}`} onClick={() => set(ids.filter((x) => x !== idOf(p)))}>×</button></th>))}</tr></thead>
            <tbody>
              {line("Club", (p) => <ClubLink id={p.club_id} name={p.club} />)}
              {line("Nationality", (p) => p.nation)}
              {line("Age", (p) => p.age)}
              {line("Role", (p) => p.profile.role)}
              {line("Style", (p) => p.profile.styles.join(" / "))}
              {line("Height", (p) => (p.profile.height_cm ? `${p.profile.height_cm} cm` : "–"))}
              {line("Foot", (p) => p.profile.foot)}
              {line("Rating", (p) => <Rating value={p.perceived} />)}
              {line("Outlook", (p) => `${p.profile.outlook[0]}–${p.profile.outlook[1]}`)}
              {line("Data", (p) => <span className="small">{srv(p.profile.data_tier)}</span>)}
              {line("Match record", (p) => p.profile.observed
                ? <span className="small">{p.profile.observed.season_ended}, {p.profile.observed.minutes}{" "}{t("min")}
                  {p.profile.observed.performance_percentile != null && <>{t(", performance rank")}{" "}{p.profile.observed.performance_percentile}/100</>}</span>
                : <span className="muted small">{t("none")}</span>)}
              {Object.entries(blocks).flatMap(([block, keys]) => [
                <tr key={block} className="block"><th colSpan={players.length + 1}>{words(block)}</th></tr>,
                ...keys.map((k) => {
                  const values: (number | undefined)[] = players.map((p) => p.profile.attributes[block]?.[k]);
                  const best = Math.max(...values.map((v) => v ?? 0));
                  return (<tr key={k}><th scope="row">{words(k)}</th>{values.map((v, i) => (
                    <td key={idOf(players[i])} className={players.length > 1 && v === best ? "win" : ""}>{v == null ? "–" : <Rating value={v} />}</td>))}</tr>);
                }),
              ])}
            </tbody>
          </table>
        </Card>)}
    </div>
  );
}
