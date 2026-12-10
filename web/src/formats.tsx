import { N_ } from "./i18n";
import { srv } from "./i18n";
import { t } from "./i18n";
// Competition formats in the browser (subphases B-D): zones, stages, groups, knockout stages, pyramid and the
// reliability of each regulation. Everything shown comes from the API; nothing here invents a rule the engine does not apply.
import { Link } from "react-router-dom";
import { J, useApi } from "./api";
import { ClubLink, CompLink, NotImplemented } from "./ui";

const ZONE_ORDER = ["relegation", "relegation_playoff", "promotion", "playoff", "continental", "title", "other"];

/** Category of a row = the most significant of its zones (relegation beats a play-off place, etc.). */
export function rowZone(r: J, zones: J[]): string | null {
  const cats = (r.zones ?? []).map((n: string) => {
    if (n === "relegation_playoff") return "relegation_playoff";
    return zones.find((z) => z.name === n)?.category ?? "other";
  });
  for (const c of ZONE_ORDER) if (cats.includes(c)) return c;
  return null;
}

const CAT_LABEL: J = {
  promotion: N_("Promotion"), relegation: N_("Relegation"), playoff: N_("Play-off place"), relegation_playoff: N_("Relegation play-off"),
  continental: N_("Continental qualification"), title: N_("Title / final stage"), other: N_("Other zone"),
};

export function ZoneLegend({ s }: { s: J }) {
  if (!s?.zones_state || s.zones_state === "none") return null;
  const used = new Set<string>();
  for (const r of s.rows ?? []) { const z = rowZone(r, s.zones); if (z) used.add(z); }
  if (!used.size) return null;
  return (
    <div className="legend small">
      {ZONE_ORDER.filter((c) => used.has(c)).map((c) => <span key={c}><i className={`zm zm-${c}`} />{t(CAT_LABEL[c])}</span>)}
      <span className="muted">{s.zones_state === "final" ? t("Final: places and movements as applied at the end of the season.")
        : t("Projected from the current table; knockout-decided places appear when decided.")}</span>
    </div>
  );
}

export function LeagueRows({ rows, s }: { rows: J[]; s: J }) {
  return (
    <table className="data table-league"><thead><tr><th>#</th><th>{t("Club")}</th><th>{t("P|played")}</th><th>{t("W|won")}</th><th>{t("D|drawn")}</th><th>{t("L|lost")}</th><th>{t("GF")}</th><th>{t("GA")}</th><th>{t("GD")}</th><th>{t("Pts")}</th></tr></thead>
      <tbody>{rows.map((r: J) => {
        const z = rowZone(r, s.zones ?? []);
        return (
          <tr key={r.club_id} className={`${r.overall === 1 && !s.stage?.groups ? "first" : ""} ${z ? `zm-row zr-${z}` : ""}`}
              title={(r.zones ?? []).length ? (r.zones as string[]).map((n) => s.zones.find((x: J) => x.name === n)?.label ?? n).map((x: string) => srv(x)).join(", ") : undefined}>
            <td>{r.pos}</td><td><ClubLink id={r.club_id} name={r.club} />{r.carried_pts && r.carried_pts !== r.pts ? <span className="muted small" title={t("points carried over from an earlier stage")}> ({r.carried_pts}{" "}{t("carried)")}</span> : null}</td>
            <td>{r.played}</td><td>{r.won}</td><td>{r.drawn}</td><td>{r.lost}</td><td>{r.gf}</td><td>{r.ga}</td><td>{r.gd}</td><td><b>{r.pts}</b></td></tr>);
      })}</tbody></table>
  );
}

/** Table of one stage: one table, or one card per group. */
export function StageTable({ s }: { s: J }) {
  if (!s?.rows?.length) return <div className="muted pad">{srv(s?.note ?? t("Loading…"))}</div>;
  const groups = [...new Set(s.rows.map((r: J) => r.group))] as number[];
  return (
    <>
      {groups.length > 1 ? (
        <div className="grid-groups">{groups.map((g) => (
          <div key={g} className="card"><header><h3>{t("Group")}{" "}{String.fromCharCode(64 + g)}</h3></header>
            <div className="body"><LeagueRows rows={s.rows.filter((r: J) => r.group === g)} s={s} /></div></div>))}</div>
      ) : <LeagueRows rows={s.rows} s={s} />}
      <ZoneLegend s={s} />
      <TiebreakNote s={s} />
    </>
  );
}

export function TiebreakNote({ s }: { s: J }) {
  if (!s?.tiebreak) return s?.rule ? <div className="muted small">{srv(s.rule)}</div> : null;
  return (
    <div className="muted small">
      {srv(s.rule)}.{s.tiebreak.between_groups && <>{" "}{t("Between groups (same place):")}{" "}{s.tiebreak.between_groups.slice(1).join(", ").replace(/_/g, " ")}.</>}
    </div>
  );
}

/** Stage chooser for multi-stage formats. Knockout stages have no table: choosing one shows its ties. */
export function StageBar({ stages, active, onPick }: { stages: J[]; active: number | undefined; onPick: (i: number) => void }) {
  if (!stages || stages.length < 2) return null;
  return (
    <div className="stagebar">{stages.map((x: J) => (
      <button key={x.index} className={active === x.index ? "on" : ""} onClick={() => onPick(x.index)}
              title={`${x.type}${x.groups > 1 ? `, ${x.groups} groups` : ""} · ${x.state}`}>
        {x.id.replace(/[_-]/g, " ")} <span className="muted small">{x.type === "knockout" ? t("KO") : x.groups > 1 ? `${x.groups} gr.` : t("table")}</span>
        {x.state !== "finished" && <span className="muted small"> · {srv(x.state)}</span>}
      </button>))}
    </div>
  );
}

/** Leg score oriented to the tie's sides (left club first), whichever club was at home; "@" marks the right club's home leg. */
function score(l: J, aId: number) {
  const flip = l.home_id !== aId;
  const at = flip && !l.neutral ? <span className="muted small" title={t("played at the right-hand club's ground")}> @</span> : null;
  if (!l.played) return <span className="muted">{t("vs")}{at}</span>;
  const [x, y] = flip ? [l.ag, l.hg] : [l.hg, l.ag];
  const p = l.pens ? (flip ? [l.pens[1], l.pens[0]] : l.pens) : null;
  const text = <>{x} – {y}{l.extra_time ? t(" aet") : ""}{p ? ` (${p[0]}–${p[1]} p)` : ""}{l.replay ? t(" (replay)") : ""}</>;
  return <>{l.match_id ? <Link to={`/match/${l.match_id}`}>{text}</Link> : text}{at}</>;
}

/** Knockout stages of a stage-based competition (liguilla, conference brackets, inter-division play-offs). */
export function KnockoutView({ cid, season, stage, tick, empty }: { cid: string | number; season?: number; stage?: number; tick: number; empty?: string }) {
  const { data: k, error } = useApi(`/api/competitions/${cid}/knockout`, { season, stage: stage === undefined ? undefined : String(stage) }, [tick]);
  if (error) return <div className="notice error">{error}</div>;
  if (!k) return <div className="muted pad">{t("Loading…")}</div>;
  if (!k.stages?.length) return <div className="muted pad">{empty ?? k.note ?? t("No knockout matches yet.")}</div>;
  return (
    <div>
      {k.participants?.length > 0 && (
        <div className="muted small">{t("Seeds:")}{" "}{k.participants.map((p: J) => `${p.seed}. ${p.club}`).join(" · ")}</div>)}
      {k.stages.map((st: J) => (
        <div key={st.index}>
          <div className="muted small stage-cap">{st.id.replace(/[_-]/g, " ")} · {st.legs === 2 ? t("two legs") : t("single match")}{st.final_legs !== st.legs && !st.partial_rounds ? `, final ${st.final_legs === 2 ? "two legs" : "single match"}` : ""}{" "}{t("· seeding")}{" "}{st.seeding}{st.partial_rounds ? ` · ${st.partial_rounds} round(s), no final` : ""}</div>
          {st.rounds.length === 0 && <div className="muted pad">{t("Not drawn yet.")}</div>}
          {st.rounds.map((r: J) => (
            <div key={r.round} className="card"><header><h3>{r.name}</h3><span className="muted small">{r.ties.length}{" "}{t("tie(s)")}</span></header>
              <div className="body"><table className="data"><tbody>{r.ties.map((tt: J) => (
                <tr key={tt.tie}>
                  <td style={{ textAlign: "right" }}><ClubLink id={tt.a_id} name={tt.a} /></td>
                  <td style={{ textAlign: "center", whiteSpace: "nowrap" }}>{tt.legs.map((l: J) => <div key={l.match_id}>{score(l, tt.a_id)}</div>)}
                    {tt.aggregate && <div className="muted small">{t("agg")}{" "}{tt.aggregate[0]}–{tt.aggregate[1]}</div>}</td>
                  <td><ClubLink id={tt.b_id} name={tt.b} /></td>
                  <td className="muted small">{tt.winner ? <>→ <b>{tt.winner}</b></> : tt.legs[0]?.date}</td></tr>))}</tbody></table></div></div>))}
        </div>))}
    </div>
  );
}

export function StatusPill({ status }: { status: string }) {
  const cls = status === "VERIFIED" ? "ok" : status === "PARTIAL" ? "part" : status === "SYNTHETIC" ? "syn" : "todo";
  return <span className={`pill ${cls}`} title={STATUS_HELP[status] ? t(STATUS_HELP[status]) : undefined}>{srv(status)}</span>;
}

const STATUS_HELP: J = {
  VERIFIED: N_("Every section checked against an official source that was read"),
  PARTIAL: N_("Some sections verified, others assumed or unknown"),
  UNKNOWN: N_("Not checked"),
  SYNTHETIC: N_("Engine default or generated: not taken from a regulation"),
};

/** Where the competition's format comes from, how reliable each part is, and what differs from the real season. */
export function FormatPanel({ f, s }: { f: J; s?: J }) {
  if (!f) return <NotImplemented>{t("No format information for this competition.")}</NotImplemented>;
  return (
    <div className="grid2">
      <div className="card"><header><h3>{t("Regulation")}</h3><StatusPill status={f.status} /></header>
        <div className="body">
          <p>{f.engine_default ? t("No real regulation is loaded for this competition: the engine default is used (double round robin, tie-break goal difference, goals scored, then club id as a placeholder).") : f.origin}</p>
          {f.season && <p className="muted small">{t("Regulation season")}{" "}{srv(f.season)}{f.checked_on ? ` · checked ${f.checked_on}` : ""}</p>}
          {f.notes && <p className="muted small">{f.notes}</p>}
          {f.sections && (
            <table className="data"><thead><tr><th>{t("Section")}</th><th>{t("Status")}</th></tr></thead>
              <tbody>{Object.entries(f.sections).map(([k, v]) => <tr key={k}><td>{k}</td><td><StatusPill status={v as string} /></td></tr>)}</tbody></table>)}
          {s?.tiebreak && (
            <p className="small">{t("Points")}{" "}{s.tiebreak.points.join(" / ")}{" "}{t("(win / draw / defeat). Ranking:")}{" "}{(s.tiebreak.labels ?? s.tiebreak.criteria).join(" → ")}
              {s.tiebreak.reapply_head_to_head ? t(" (head-to-head re-applied to clubs still level)") : ""}.</p>)}
        </div></div>
      <div className="card"><header><h3>{t("Sources and differences")}</h3></header>
        <div className="body">
          {f.sources?.length ? (
            <ul className="plain">{f.sources.map((x: J) => (
              <li key={x.id}><a href={x.url} target="_blank" rel="noreferrer">{x.id}</a>{" "}
                <span className="muted small">{x.official ? t("official") : t("secondary")}{x.read ? t(" · read") : t(" · not read (reference only)")}{x.note ? ` · ${x.note}` : ""}</span></li>))}</ul>
          ) : <p className="muted">{t("No source:")}{" "}{f.engine_default ? t("engine default.") : t("format not taken from a document.")}</p>}
          {f.mismatches?.length > 0 && (<>
            <h4>{t("World data differs from the regulation season")}</h4>
            <ul className="plain">{f.mismatches.map((m: string, i: number) => <li key={i} className="small">{m}</li>)}</ul></>)}
        </div></div>
    </div>
  );
}

/** Association pyramid: divisions per tier, movements between them, eligibility rules and the source status. */
export function PyramidView({ aid, tick }: { aid: string | number; tick: number }) {
  const { data: p, error } = useApi(`/api/associations/${aid}/pyramid`, undefined, [tick]);
  if (error) return <div className="notice error">{error}</div>;
  if (!p) return <div className="muted pad">{t("Loading…")}</div>;
  if (!p.tiers.length) return <div className="muted pad">{srv(p.note)}</div>;
  const el = p.eligibility ?? {};
  return (
    <div>
      <div className="toolbar"><StatusPill status={p.status} /><span className="muted">{p.engine_default
        ? t("Engine default pyramid (not a real regulation): up to two clubs swap between consecutive single-division tiers; no play-offs; parallel or regional divisions get no invented movement.") : p.origin}</span></div>
      <div className="pyramid">{p.tiers.map((tt: J) => (
        <div key={tt.tier} className="tier"><span className="tier-n">{t("Tier")}{" "}{tt.tier}</span>
          <div className="tier-divs">{tt.divisions.map((d: J) => (
            <div key={d.id} className="div-box"><CompLink id={d.comp_id} name={d.name} />
              <span className="muted small"> {d.clubs}{" "}{t("clubs")}{d.regions.length ? ` · regions ${d.regions.join(", ")}` : ""}{d.closed ? t(" · closed") : ""}</span></div>))}</div>
        </div>))}</div>
      {p.outside?.length > 0 && (
        <p className="muted small">{t("Also simulated, but outside this pyramid (no promotion or relegation to or from them):")}{" "}
          {p.outside.map((d: J, i: number) => <span key={d.comp_id}>{i ? ", " : ""}<CompLink id={d.comp_id} name={d.name} />{" "}{t("(tier")}{" "}{d.tier}, {d.clubs}{" "}{t("clubs)")}</span>)}.</p>)}
      <h4>{t("Movements")}</h4>
      {p.movements.length === 0 ? <div className="muted pad">{t("No promotion or relegation (closed league or suspended).")}</div> : (
        <table className="data"><thead><tr><th>{t("Movement")}</th><th>{t("From / participants")}</th><th>{t("To")}</th><th>{t("If a club is ineligible")}</th></tr></thead>
          <tbody>{p.movements.map((m: J) => m.type === "direct" ? (
            <tr key={m.id}><td>{t("direct:")}{" "}{srv(m.zone)}</td><td>{m.from}</td><td>{m.to.join(" / ")}{m.assign ? ` (${m.assign})` : ""}</td><td>{m.if_ineligible.replace(/_/g, " ")}</td></tr>
          ) : (
            <tr key={m.id}><td>{t("play-off:")}{" "}{m.comp_id ? <CompLink id={m.comp_id} name={m.name} /> : m.name}</td><td>{m.participants.join("; ")}</td>
              <td>{t("winner to")}{" "}{m.upper}</td><td>{m.if_ineligible.replace(/_/g, " ")}</td></tr>))}</tbody></table>)}
      <p className="muted small">
        {t("Eligibility (separate from sporting merit): reserve teams")}{" "}{el.reserve_max_tier ? `not above tier ${el.reserve_max_tier}` : t("no tier limit")}
        {el.reserve_below_first_team ? t(", always below their first team") : ""}{el.reserve_same_division ? "" : t(", never in their first team's division")}{t("; vacancy:")}{" "}{String(el.vacancy ?? "").replace(/_/g, " ")}.
        {p.suspended_seasons?.length ? ` Movements suspended in ${p.suspended_seasons.join(", ")}.` : ""}{" "}{t("Licensing: no club economy is simulated, so no licence is refused unless set explicitly.")}
      </p>
    </div>
  );
}
