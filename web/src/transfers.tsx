import { srv, country, date } from "./i18n";
import { t, N_ } from "./i18n";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, J, useApi } from "./api";
import { money } from "./business";
import { ConfirmButton, TextButton } from "./dialogs";
import { Card, ClubLink, Facts, Loading, PlayerLink, Rating, Tabs, fmt, useWorld, Nation, Pos } from "./ui";

const POS = ["GK", "DEF", "MID", "FWD"];
const num = (v: string) => (v === "" ? 0 : Number(v));

function Money({ label, value, set, hint }: { label: string; value: string; set: (v: string) => void; hint?: string }) {
  return <label>{label}<input type="number" min={0} value={value} onChange={(e) => set(e.target.value)} />{hint && <span className="muted small">{hint}</span>}</label>;
}

// ------------------------------------------------------------------------------------------------------------ search
export function TransferHub() {
  const [tab, setTab] = useState("Search");
  return (
    <div>
      <div className="page-head"><h1>{t("Transfers")}</h1><div className="toolbar"><Link to="/director"><button>{t("Workspace")}</button></Link> <Link to="/director/squad"><button>{t("Squad planner")}</button></Link> <Link to="/director/scouting"><button>{t("Scouting")}</button></Link></div></div>
      <Tabs tabs={[N_("Search"), N_("Negotiations"), N_("Shortlist"), N_("Compare")]} active={tab} onChange={setTab} />
      {tab === "Search" && <PlayerSearch />}
      {tab === "Negotiations" && <Negotiations />}
      {tab === "Shortlist" && <Shortlist />}
      {tab === "Compare" && <CompareTab />}
    </div>
  );
}

function PlayerSearch() {
  const { tick } = useWorld();
  const [f, setF] = useState<J>({ positions: [], sort: "rating", order: "desc" });
  const [applied, setApplied] = useState<J>(f);
  const [page, setPage] = useState(1);
  const [n, setN] = useState(0);
  const saved = useApi<J>("/api/director/searches", undefined, [n]);
  const params: J = { ...applied, positions: (applied.positions ?? []).join(","), page };
  const d = useApi<J>("/api/director/search", params, [JSON.stringify(applied), page, tick, n]);
  const set = (k: string, v: J) => setF({ ...f, [k]: v });
  const apply = () => { setApplied(f); setPage(1); };
  const save = async (name: string) => { if (name) { await api("/api/director/searches", { body: { name, filters: f } }); setN(n + 1); } };
  const watch = async (id: number, on: boolean) => { await api("/api/director/watch", { body: { person_id: id, on } }); setN(n + 1); };
  const rows: J[] = d.data?.rows ?? [];
  const assocs = useApi<J>("/api/associations", { size: 300 }, []);
  const range = (k: string, label: string) => (
    <label className="inline">{label}<input style={{ width: 70 }} type="number" value={f[`${k}_min`] ?? ""} onChange={(e) => set(`${k}_min`, e.target.value)} placeholder={t("min")} />
      <input style={{ width: 70 }} type="number" value={f[`${k}_max`] ?? ""} onChange={(e) => set(`${k}_max`, e.target.value)} placeholder={t("max")} /></label>);
  return (
    <div>
      <div className="toolbar">
        <input placeholder={t("Player name…")} value={f.q ?? ""} onChange={(e) => set("q", e.target.value)} />
        {POS.map((p) => <label key={p} className="check"><input type="checkbox" checked={(f.positions ?? []).includes(p)}
          onChange={(e) => set("positions", e.target.checked ? [...(f.positions ?? []), p] : (f.positions ?? []).filter((x: string) => x !== p))} />{t(p)}</label>)}
        <select value={f.assoc ?? ""} onChange={(e) => set("assoc", e.target.value)} aria-label={t("Country of the club")}>
          <option value="">{t("Any country")}</option>{(assocs.data?.rows ?? []).map((a: J) => <option key={a.id} value={a.id}>{country(a.name)}</option>)}</select>
        <select value={f.status ?? ""} onChange={(e) => set("status", e.target.value)} aria-label={t("Status")}>
          <option value="">{t("Any status")}</option><option value="free">{t("Free agents")}</option><option value="expiring">{t("Contract ends within 6 months")}</option><option value="employed">{t("Under contract")}</option><option value="loan">{t("On loan")}</option></select>
      </div>
      <div className="toolbar">{range("age", t("Age"))}{range("rating", t("Rating"))}{range("value", t("Value €"))}{range("wage", t("Wage €"))}{range("months", t("Months left"))}
        <select value={f.sort} onChange={(e) => set("sort", e.target.value)} aria-label={t("Sort")}><option value="rating">{t("Rating")}</option><option value="value">{t("Value")}</option><option value="age">{t("Age")}</option>
          <option value="wage">{t("Wage")}</option><option value="contract">{t("Contract end")}</option><option value="name">{t("Name")}</option></select>
        <select value={f.order} onChange={(e) => set("order", e.target.value)} aria-label={t("Order")}><option value="desc">{t("High first")}</option><option value="asc">{t("Low first")}</option></select>
        <button className="primary" onClick={apply}>{t("Search")}</button><TextButton label={t("Save search")} prompt={t("Name this search")} onDone={save} />
        {(saved.data ?? []).length > 0 && <select value="" onChange={(e) => { const s = saved.data.find((x: J) => x.name === e.target.value); if (s) { const g = { positions: [], sort: "rating", order: "desc", ...s.filters }; setF(g); setApplied(g); setPage(1); } }} aria-label={t("Saved searches")}>
          <option value="">{t("Saved searches…")}</option>{saved.data.map((s: J) => <option key={s.name}>{s.name}</option>)}</select>}
      </div>
      <div className="muted small">{t("Ratings are the public view (±3). Scouting reports refine them for players you have studied.")}{" "}{fmt(d.data?.total)}{" "}{t("players match.")}</div>
      <div className="wide-table">
      <table className="data"><thead><tr><th>{t("Pos")}</th><th>{t("Name")}</th><th>{t("Age")}</th><th>{t("Nation")}</th><th>{t("Club")}</th><th>{t("Rating")}</th><th>{t("Value")}</th><th>{t("Wage")}</th><th>{t("Contract")}</th><th /></tr></thead>
        <tbody>
          {rows.map((p) => (
            <tr key={p.id}><td><Pos value={p.position} /></td><td><PlayerLink id={p.id} name={p.name} /></td><td>{p.age}</td><td><Nation name={p.nation} /></td>
              <td>{p.club_id ? <ClubLink id={p.club_id} name={p.club} /> : <span className="chip">{t("free agent")}</span>}</td>
              <td><Rating value={p.perceived} /></td><td>{money(p.value)}</td><td>{p.wage ? money(p.wage) : "–"}</td><td>{p.contract ? date(p.contract) : "–"}</td>
              <td className="nowrap"><button onClick={() => watch(p.id, !p.watched)}>{p.watched ? "★" : "☆"}</button></td></tr>))}
        </tbody></table>
      </div>
      <div className="toolbar"><button disabled={page <= 1} onClick={() => setPage(page - 1)}>{t("Previous")}</button><span className="muted">{t("Page")}{" "}{page}</span>
        <button disabled={page * 40 >= (d.data?.total ?? 0)} onClick={() => setPage(page + 1)}>{t("Next")}</button></div>
      <Loading error={d.error} />
    </div>
  );
}

function Shortlist() {
  return <div><div className="muted">{t("Stars you set in the search or on a player's page.")}</div><Watchlist /></div>;
}

function Watchlist() {
  const { tick } = useWorld();
  const d = useApi<J>("/api/director/watchlist", undefined, [tick]);
  if (!d.data) return <Loading error={d.error} loading />;
  return (
    <table className="data"><thead><tr><th>{t("Pos")}</th><th>{t("Name")}</th><th>{t("Age")}</th><th>{t("Club")}</th><th>{t("Rating")}</th><th>{t("Value")}</th><th>{t("Note")}</th></tr></thead><tbody>
      {d.data.rows.length === 0 && <tr><td colSpan={7} className="muted">{t("Nobody is on your shortlist yet.")}</td></tr>}
      {d.data.rows.map((p: J) => <tr key={p.id}><td><Pos value={p.position} /></td><td><PlayerLink id={p.id} name={p.name} /></td><td>{p.age}</td>
        <td>{p.club_id ? <ClubLink id={p.club_id} name={p.club} /> : t("free agent")}</td><td><Rating value={p.perceived} /></td><td>{money(p.value)}</td><td className="muted">{srv(p.note)}</td></tr>)}
    </tbody></table>
  );
}

function CompareTab() {
  const wl = useApi<J>("/api/director/watchlist", undefined, []);
  const [sel, setSel] = useState<number[]>([]);
  const d = useApi<J>(sel.length ? "/api/director/compare" : null, { ids: sel.join(",") }, [sel.join(",")]);
  const rows: J[] = d.data?.players ?? [];
  const line = (label: string, f: (p: J) => any) => <tr><th>{label}</th>{rows.map((p) => <td key={p.id}>{f(p)}</td>)}</tr>;
  return (
    <div>
      <div className="muted small">{t("Pick up to four players from your shortlist. Scouted ranges are your own scouts' estimates and can differ from the public rating.")}</div>
      <div className="toolbar">{(wl.data?.rows ?? []).map((p: J) => <label key={p.id} className="check"><input type="checkbox" checked={sel.includes(p.id)} disabled={!sel.includes(p.id) && sel.length >= 4}
        onChange={(e) => setSel(e.target.checked ? [...sel, p.id] : sel.filter((x) => x !== p.id))} />{p.name}</label>)}</div>
      {rows.length > 0 && <table className="data"><tbody>
        <tr><th /> {rows.map((p) => <th key={p.id}><PlayerLink id={p.id} name={p.name} /></th>)}</tr>
        {line("Position", (p) => p.position)}{line("Age", (p) => p.age)}{line("Club", (p) => p.club)}{line("Public rating ±3", (p) => <Rating value={p.perceived} />)}
        {line("Scouted level", (p) => p.scouted ? `${p.scouted.level[0]}–${p.scouted.level[1]} (${p.scouted.confidence})` : "not scouted")}
        {line("Scouted potential", (p) => p.scouted ? `${p.scouted.potential[0]}–${p.scouted.potential[1]}` : "–")}
        {line("Value", (p) => money(p.value))}{line("Wage", (p) => (p.wage ? money(p.wage) : "–"))}{line("Contract left", (p) => (p.months !== null ? `${p.months} months` : "–"))}
      </tbody></table>}
      <Loading error={wl.error || d.error} />
    </div>
  );
}

// ------------------------------------------------------------------------------------------------------------ negotiations
function Negotiations() {
  const { tick } = useWorld();
  const [closed, setClosed] = useState(false);
  const d = useApi<J>("/api/director/negotiations", { closed }, [closed, tick]);
  return (
    <div>
      <div className="toolbar"><button className={!closed ? "on" : ""} onClick={() => setClosed(false)}>{t("Open")}</button><button className={closed ? "on" : ""} onClick={() => setClosed(true)}>{t("Closed")}</button></div>
      <table className="data"><thead><tr><th>{t("Date")}</th><th>{t("Player")}</th><th>{t("Side")}</th><th>{t("Kind")}</th><th>{t("Fee")}</th><th>{t("State")}</th><th /></tr></thead><tbody>
        {(d.data ?? []).length === 0 && <tr><td colSpan={7} className="muted">{closed ? t("Nothing has been closed yet.") : t("No talks are open. Find a player in the search and make an offer.")}</td></tr>}
        {(d.data ?? []).map((n: J) => <tr key={n.id} className={n.needs ? "unread" : ""}><td className="muted">{srv(n.date)}</td><td><PlayerLink id={n.player_id} name={n.player} /></td><td>{srv(n.side)}</td>
          <td>{srv(n.kind)}</td><td>{money(n.fee)}</td><td>{srv(n.state)}</td><td><Link to={`/director/negotiation/${n.id}`}><button>{n.needs ? t("Answer") : t("Open")}</button></Link></td></tr>)}
      </tbody></table>
      <Loading error={d.error} />
    </div>
  );
}

export function NegotiationPage() {
  const { id } = useParams();
  const { tick, refresh } = useWorld();
  const [n, setN] = useState(0);
  const d = useApi<J>(`/api/director/negotiation/${id}`, undefined, [id, tick, n]);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [fee, setFee] = useState("");
  const [price, setPrice] = useState("");
  const [item, setT] = useState<J>({ wage: "", years: "3", role: "3", signing: "", appearance_bonus: "", clause: "", option: false });
  if (!d.data) return <Loading error={d.error} loading />;
  const x = d.data;
  const call = async (url: string, body: J = {}) => {
    setErr(""); setMsg("");
    try { const r = await api(url, { body }); setMsg(r.message ?? "Done."); setN(n + 1); refresh(); } catch (e: J) { setErr(e.message); }
  };
  const base = `/api/director/negotiation/${id}`;
  const tw = x.hints.typical_wage;
  return (
    <div>
      <div className="page-head"><h1>{x.player.name} <span className="muted small">· {srv(x.side)} · {srv(x.kind)}</span></h1>
        <div className="toolbar"><Link to="/director/transfers"><button>{t("All negotiations")}</button></Link></div></div>
      <div className="grid2">
        <Card title={t("Player")}>
          <Facts items={[[t("Age"), x.player.age], [t("Position"), srv(x.player.position)], [t("Rating (public ±3)"), <Rating value={x.player.perceived} />],
            [t("Club"), x.player.club_id ? <ClubLink id={x.player.club_id} name={x.player.club} /> : t("free agent")], [t("Public value"), money(x.hints.value)], [t("Usual wage for his level here"), money(tw)]]} />
          <p><Link to={`/person/${x.player.id}`}>{t("Full profile")}</Link></p>
        </Card>
        <Card title={t("Status")}>
          {x.closed ? <p><b>{x.done ? t("Completed.") : t("Closed: {reason}.", { reason: srv(x.reason || "ended") })}</b></p>
            : <p>{srv(x.waiting)}{x.expires && x.needs ? <span className="muted">{" "}{t("· answer by")}{" "}{date(x.expires)}</span> : null}</p>}
          <Facts items={[[x.side === "buying" ? t("Selling club") : t("Buying club"), x.other_club ? <ClubLink id={x.other_club_id} name={x.other_club} /> : "–"], [t("Offer"), money(x.club_terms.offer)],
            ...(x.club_terms.asking ? [[x.side === "buying" ? t("Their price") : t("Your price"), money(x.club_terms.asking)] as [string, J]] : []),
            ...(x.club_terms.installments > 1 ? [[t("Instalments"), x.club_terms.installments] as [string, J]] : []), ...(x.club_terms.addon ? [[t("Bonuses"), money(x.club_terms.addon)] as [string, J]] : []),
            ...(x.club_terms.sellon ? [[t("Sell-on share"), `${x.club_terms.sellon}%`] as [string, J]] : [])]} />
          {x.side === "buying" && x.player_terms.wage > 0 && <Facts items={[[t("Your contract offer"), t("{wage} a year, years: {years}", { wage: money(x.player_terms.wage), years: x.player_terms.years })]]} />}
        </Card>
      </div>
      {msg && <div className="notice">{srv(msg)}</div>}{err && <div className="notice error">{srv(err)}</div>}
      {x.needs === "answer_offer" && (
        <Card title={t("Their offer")}>
          <p>{x.kind === "loan"
            ? t("{club} want {name} on loan and offer a fee of {fee}. You do not have to agree, and there is no other club waiting.", { club: x.other_club, name: x.player.name, fee: money(x.club_terms.offer) })
            : t("{club} offer {fee} for {name}. You do not have to sell, and there is no other buyer waiting.", { club: x.other_club, name: x.player.name, fee: money(x.club_terms.offer) })}</p>
          <div className="toolbar"><button className="primary" onClick={() => call(`${base}/answer`, { action: "accept" })}>{t("Accept")}</button>
            <button onClick={() => call(`${base}/answer`, { action: "reject" })}>{t("Reject")}</button>
            <Money label={t("Counter with")} value={price} set={setPrice} /><button disabled={!price} onClick={() => call(`${base}/answer`, { action: "counter", price: num(price) })}>{t("Name my price")}</button></div>
        </Card>)}
      {x.needs === "answer_counter" && (
        <Card title={t("The seller's price")}>
          <p>{t("They want")}{" "}{money(x.club_terms.asking)}{t(". Your last offer was")}{" "}{money(x.club_terms.offer)}.</p>
          <div className="toolbar"><button className="primary" onClick={() => call(`${base}/counter`, { action: "accept" })}>{t("Accept")}{" "}{money(x.club_terms.asking)}</button>
            <Money label={t("Or offer")} value={fee} set={setFee} /><button disabled={!fee} onClick={() => call(`${base}/counter`, { action: "revise", fee: num(fee) })}>{t("Revise offer")}</button>
            <button onClick={() => call(`${base}/counter`, { action: "reject" })}>{t("Walk away")}</button></div>
        </Card>)}
      {x.needs === "terms" && (
        <Card title={t("Contract for the player")}>
          {x.player_terms.wanted_wage && <div className="notice">{t("He turned your terms down. He would sign for about")}{" "}<b>{money(x.player_terms.wanted_wage)}</b>{" "}{t("a year.")}</div>}
          <div className="grid3">
            <Money label={t("Wage a year (€)")} value={item.wage} set={(v) => setT({ ...item, wage: v })} hint={t("usual for his level: {wage}", { wage: money(tw) })} />
            <label>{t("Years")}<select value={item.years} onChange={(e) => setT({ ...item, years: e.target.value })}>{[1, 2, 3, 4, 5].map((y) => <option key={y}>{y}</option>)}</select></label>
            <label>{t("Promised status")}<select value={item.role} onChange={(e) => setT({ ...item, role: e.target.value })}>{Object.entries(x.roles).map(([k, l]) => <option key={k} value={k}>{srv(String(l))}</option>)}</select></label>
            <Money label={t("Signing bonus (€)")} value={item.signing} set={(v) => setT({ ...item, signing: v })} />
            <Money label={t("Bonus per appearance (€)")} value={item.appearance_bonus} set={(v) => setT({ ...item, appearance_bonus: v })} />
            <Money label={t("Release clause (€, 0 = none)")} value={item.clause} set={(v) => setT({ ...item, clause: v })} />
          </div>
          <label className="check"><input type="checkbox" checked={item.option} onChange={(e) => setT({ ...item, option: e.target.checked })} />{" "}{t("One-year extension option for the club")}</label>
          <div className="muted small">{t("The status you promise is a promise: a player kept out of the team will remember. He weighs the money, the role, your club's standing and his own ambitions; another club may sign him first.")}</div>
          <div className="toolbar"><button className="primary" disabled={!item.wage} onClick={() => call(`${base}/terms`, { terms: { wage: num(item.wage), years: num(item.years), role: num(item.role), signing: num(item.signing),
            appearance_bonus: num(item.appearance_bonus), clause: num(item.clause), option: item.option } })}>{t("Offer contract")}</button>
            <button onClick={() => call(`${base}/withdraw`)}>{t("Walk away")}</button></div>
        </Card>)}
      {!x.closed && !x.needs && <div className="toolbar"><button onClick={() => call(`${base}/withdraw`)}>{t("Withdraw from the talks")}</button></div>}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------------------ actions on a player's page
export function DirectorActions({ p }: { p: J }) {
  const { status, refresh } = useWorld();
  const nav = useNavigate();
  const c = status?.career;
  const [open, setOpen] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [fee, setFee] = useState("");
  const [kind, setKind] = useState("transfer");
  const [parts, setParts] = useState("1");
  const [addon, setAddon] = useState("");
  const [sellon, setSellon] = useState("");
  const [share, setShare] = useState("100");
  const [option, setOption] = useState("");
  const [clause, setClause] = useState(false);
  const [info, setInfo] = useState<J>(null);
  if (!c?.active || !c.club || p.kind !== "player" || p.status === "retired") return null;
  const own = p.club_id === c.club.id;
  const run = async (fn: () => Promise<J>) => { setErr(""); setMsg(""); try { const r = await fn(); setMsg(r.message ?? "Done."); refresh(); return r; } catch (e: J) { setErr(e.message); } };
  const ask = async () => { const r = await run(() => api(`/api/director/availability/${p.id}`)); if (r) { setInfo(r); if (r.fee) setFee(String(r.fee)); setMsg(r.message); } };
  const offer = async () => { const r = await run(() => api("/api/director/offer", { body: { player_id: p.id, terms: { kind, fee: num(fee), installments: num(parts), addon: num(addon), sellon: num(sellon),
    share: num(share), option: num(option), clause_used: clause } } })); if (r?.deal_id) nav(`/director/negotiation/${r.deal_id}`); };
  const talk = async () => { const r = await run(() => api("/api/director/free-terms", { body: { player_id: p.id, terms: {} } })); if (r?.deal_id) nav(`/director/negotiation/${r.deal_id}`); };
  return (
    <Card title={own ? t("Your player") : t("Sporting director")}>
      {own ? (
        <div className="toolbar">
          <Link to={`/director/sell/${p.id}`}><button>{t("Sell, loan or renew…")}</button></Link>
          <TextButton label={t("Note")} prompt={t("Note on this player")} onDone={(tt) => run(() => api("/api/director/note", { body: { person_id: p.id, text: tt } }))} />
        </div>
      ) : (
        <>
          <div className="toolbar">
            <button onClick={ask}>{t("Ask about availability")}</button>
            {p.club_id ? <button onClick={() => setOpen(open === "offer" ? "" : "offer")}>{t("Make an offer…")}</button> : <button className="primary" onClick={talk}>{t("Talk to the player")}</button>}
            <button onClick={() => run(() => api("/api/director/watch", { body: { person_id: p.id, on: true } }))}>{t("Add to shortlist")}</button>
            <button onClick={() => run(() => api("/api/director/coach/advise", { body: { kind: "sign", player_id: p.id } }))}>{t("Recommend to the coach")}</button>
            <TextButton label={t("Note")} prompt={t("Note on this player")} onDone={(tt) => run(() => api("/api/director/note", { body: { person_id: p.id, text: tt } }))} />
          </div>
          {info && <Facts items={[[t("Club says"), srv(info.status)], [t("Indicative price"), money(info.fee)], [t("Public value"), money(info.value)], [t("Months left"), info.months_left], [t("Expected wage here"), money(info.wage_hint)], [t("Wage room"), money(info.wage_room)],
            ...(info.clause ? [[t("Release clause"), money(info.clause)] as [string, J]] : [])]} />}
          {open === "offer" && (
            <div>
              <div className="grid3">
                <label>{t("Type")}<select value={kind} onChange={(e) => setKind(e.target.value)}><option value="transfer">{t("Transfer")}</option><option value="loan">{t("Loan")}</option></select></label>
                <Money label={kind === "loan" ? t("Loan fee (€)") : t("Fee (€)")} value={fee} set={setFee} />
                {kind === "transfer" ? <>
                  <label>{t("Instalments")}<select value={parts} onChange={(e) => setParts(e.target.value)}><option>1</option><option>2</option><option>3</option></select></label>
                  <Money label={t("Bonuses on appearances (€)")} value={addon} set={setAddon} />
                  <Money label={t("Sell-on share (%)")} value={sellon} set={setSellon} /></> : <>
                  <Money label={t("Share of wages you pay (%)")} value={share} set={setShare} />
                  <Money label={t("Buy option price (€, 0 = none)")} value={option} set={setOption} /></>}
              </div>
              {kind === "transfer" && info?.clause && <label className="check"><input type="checkbox" checked={clause} onChange={(e) => setClause(e.target.checked)} />{" "}{t("Pay his release clause (")}{money(info.clause)}{t(") instead")}</label>}
              <div className="toolbar"><button className="primary" onClick={offer}>{t("Send offer")}</button>
                <span className="muted small">{t("The club decides in its own interest. A high offer does not guarantee a yes.")}</span></div>
            </div>)}
        </>)}
      {msg && <div className="notice">{srv(msg)}</div>}{err && <div className="notice error">{srv(err)}</div>}
    </Card>
  );
}

// ------------------------------------------------------------------------------------------------------------ selling and contracts
export function SellPage() {
  const { pid } = useParams();
  const { refresh, status } = useWorld();
  const mine = status?.career?.club?.id;
  const p = useApi<J>(`/api/persons/${pid}`, undefined, [pid]);
  const business = useApi<J>(`/api/persons/${pid}/business`, undefined, [pid, status?.date]);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [price, setPrice] = useState("");                           // asking price on the transfer list
  const [offer, setOffer] = useState("");                           // price named to one club
  const [club, setClub] = useState<J>(null);
  const [q, setQ] = useState("");
  const home = useApi<J>(mine ? `/api/clubs/${mine}` : null, undefined, [mine]);
  const near = q ? 0 : home.data?.assoc_id ?? 0;                    // without a search: clubs of your own country
  const clubs = useApi<J>("/api/clubs", { q, assoc: near, sort: "reputation", order: "desc", size: 9 }, [q, near]);
  const [item, setT] = useState<J>({ wage: "", years: "3", role: "3", signing: "", appearance_bonus: "", clause: "", option: false });
  if (!p.data) return <Loading error={p.error} loading />;
  const now = business.data?.contracts?.find((x: J) => x.state === "current");
  const run = async (url: string, body: J) => { setErr(""); setMsg(""); try { const r = await api(url, { body }); setMsg(r.message ?? "Done."); refresh(); } catch (e: J) { setErr(e.message); } };
  const id = Number(pid);
  return (
    <div>
      <div className="page-head"><h1>{p.data.name} <span className="muted small">{t("· sell, loan, renew")}</span></h1><div className="toolbar"><Link to={`/person/${pid}`}>{t("Profile")}</Link> · <Link to="/director/squad">{t("Squad planner")}</Link></div></div>
      {msg && <div className="notice">{srv(msg)}</div>}{err && <div className="notice error">{srv(err)}</div>}
      <div className="grid2">
        <Card title={t("Put on a list")}>
          <p className="muted small">{t("Listed players are noticed by clubs that need his position. Nothing creates a buyer: if no club needs him at that price, nobody will call.")}</p>
          <Money label={t("Asking price (€, 0 = the market's price)")} value={price} set={setPrice} />
          <div className="toolbar"><button onClick={() => run("/api/director/list", { player_id: id, price: num(price) })}>{t("Transfer list")}</button>
            <button onClick={() => run("/api/director/list", { player_id: id, loan: true })}>{t("Loan list")}</button>
            <button onClick={() => run("/api/director/list", { player_id: id, off: true })}>{t("Remove from sale list")}</button>
            <button onClick={() => run("/api/director/list", { player_id: id, loan: true, off: true })}>{t("Remove from loan list")}</button></div>
        </Card>
        <Card title={t("Offer him to a club")}>
          <p className="muted small">{t("Clubs of your country are shown first. Type a name to find any other.")}</p>
          <div className="toolbar"><input placeholder={t("Search clubs…")} value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <table className="data"><tbody>{(clubs.data?.rows ?? []).filter((c: J) => c.id !== mine).slice(0, 8).map((c: J) => (
            <tr key={c.id} className={club?.id === c.id ? "zone-up" : ""}><td>{c.name}</td><td className="muted">{srv(c.competition)}</td>
              <td style={{ textAlign: "right" }}><button onClick={() => setClub(c)}>{club?.id === c.id ? t("Chosen") : t("Choose")}</button></td></tr>))}</tbody></table>
          <Money label={t("Price (€)")} value={offer} set={setOffer} />
          <button disabled={!club || !offer} onClick={() => run("/api/director/shop", { player_id: id, club_id: club.id, price: num(offer) })}>{t("Offer to")}{" "}{club?.name ?? t("a club")}</button>
        </Card>
        <Card title={t("Renew his contract")}>
          <div className="grid3">
            <Money label={t("Wage a year (€)")} value={item.wage} set={(v) => setT({ ...item, wage: v })}
              hint={now ? t("now {wage} a year, until {date}", { wage: money(now.wage_estimate), date: date(now.end) }) : undefined} />
            <label>{t("Years")}<select value={item.years} onChange={(e) => setT({ ...item, years: e.target.value })}>{[1, 2, 3, 4, 5].map((y) => <option key={y}>{y}</option>)}</select></label>
            <label>{t("Promised status")}<select value={item.role} onChange={(e) => setT({ ...item, role: e.target.value })}>
              {["", "key player", "important player", "rotation", "backup", "prospect"].map((l, i) => i ? <option key={i} value={i}>{srv(l)}</option> : null)}</select></label>
            <Money label={t("Signing bonus (€)")} value={item.signing} set={(v) => setT({ ...item, signing: v })} />
            <Money label={t("Bonus per appearance (€)")} value={item.appearance_bonus} set={(v) => setT({ ...item, appearance_bonus: v })} />
            <Money label={t("Release clause (€)")} value={item.clause} set={(v) => setT({ ...item, clause: v })} />
          </div>
          <div className="toolbar"><button className="primary" disabled={!item.wage} onClick={() => run("/api/director/renew", { player_id: id, terms: { wage: num(item.wage), years: num(item.years), role: num(item.role),
            signing: num(item.signing), appearance_bonus: num(item.appearance_bonus), clause: num(item.clause) } })}>{t("Offer new contract")}</button></div>
        </Card>
        <Card title={t("End his contract")}>
          <p className="muted small">{t("By mutual agreement: you pay the remaining wages up to one year and he becomes a free agent.")}</p>
          <ConfirmButton label={t("Release…")} question={t("Release this player? Compensation is paid at once.")} onYes={() => run("/api/director/release", { player_id: id })} />
        </Card>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------------------ scouting
const lvl = (a: number[]) => `${a[0]}–${a[1]}`;

export function ScoutReport({ p }: { p: J }) {
  const { status, refresh } = useWorld();
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const sc = useApi<J>(status?.career?.active ? "/api/director/scouting" : null, undefined, [msg]);
  if (!status?.career?.active) return <NotImplementedCard note={p.scouting.note} />;
  const r = p.scouting.report;
  const give = async (scout: number) => { setErr(""); try { const x = await api("/api/director/scouting/assign", { body: { kind: "player", scout, target: p.id } }); setMsg(x.message); refresh(); } catch (e: J) { setErr(e.message); } };
  return (
    <Card title={t("Scouting report")}>
      {r ? <>
        <Facts items={[[t("Level (your scouts)"), <b>{lvl(r.range)}</b>], [t("Potential"), lvl(r.potential)], [t("Confidence"), r.confidence], [t("Viewings"), r.views], [t("Last seen"), r.last]]} />
        {!r.agree && <div className="notice">{t("Your scouts disagree about him: their ranges do not overlap. Another look may help.")}</div>}
        <table className="data"><thead><tr><th>{t("Scout")}</th><th>{t("Date")}</th><th>{t("Looks")}</th><th>{t("Level")}</th><th>{t("Potential")}</th><th>{t("Confidence")}</th></tr></thead><tbody>
          {r.reports.map((x: J) => <tr key={x.scout_id}><td>{x.scout}</td><td>{srv(x.date)}</td><td>{x.views}</td><td>{x.lo}–{x.hi}</td><td>{x.plo}–{x.phi}</td><td>{srv(x.confidence)}</td></tr>)}
        </tbody></table></> : <p className="muted">{t("No report yet. Only the public rating is known.")}</p>}
      <div className="toolbar"><span className="muted small">{t("Send a scout to watch him:")}</span>
        {(sc.data?.scouts ?? []).map((s: J) => <button key={s.id} onClick={() => give(s.id)}>{srv(s.name)} ({srv(s.skill)})</button>)}</div>
      {msg && <div className="notice">{srv(msg)}</div>}{err && <div className="notice error">{srv(err)}</div>}
    </Card>
  );
}

function NotImplementedCard({ note }: { note: string }) { return <Card title={t("Scouting report")}><p className="muted">{note}</p></Card>; }

export function ScoutingPage() {
  const { tick, refresh } = useWorld();
  const [n, setN] = useState(0);
  const d = useApi<J>("/api/director/scouting", undefined, [tick, n]);
  const assocs = useApi<J>("/api/associations", { size: 200 }, []);
  const [f, setF] = useState<J>({ kind: "region", scout: 0, target: 0, pos: "", age_max: "", rating_min: "", weeks: "6" });
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  if (!d.data) return <Loading error={d.error} loading />;
  const go = async (path: string, body: J) => { setErr(""); setMsg(""); try { const x = await api(path, { body }); setMsg(x.message); setN(n + 1); refresh(); } catch (e: J) { setErr(e.message); } };
  const scout = f.scout || d.data.scouts[0]?.id;
  return (
    <div>
      <div className="page-head"><h1>{t("Scouting")}</h1><div className="toolbar"><Link to="/director/transfers"><button>{t("Transfers")}</button></Link></div></div>
      <div className="muted small">{t("Scouts give estimates, not facts: each has his own blind spots, young players and distant leagues are harder, and every extra viewing narrows the range. Reports from different scouts can disagree.")}</div>
      {msg && <div className="notice">{srv(msg)}</div>}{err && <div className="notice error">{srv(err)}</div>}
      <div className="grid2">
        <Card title={t("Your scouts")}><table className="data"><thead><tr><th>{t("Name")}</th><th>{t("Skill")}</th><th>{t("Knows best")}</th><th>{t("Tasks")}</th></tr></thead><tbody>
          {d.data.scouts.map((s: J) => <tr key={s.id}><td>{srv(s.name)}</td><td>{srv(s.skill)}</td><td>{srv(s.region)}</td><td>{s.busy}</td></tr>)}</tbody></table>
          <p className="muted small">{t("More scouts: hire them on the Staff page.")}</p></Card>
        <Card title={t("New assignment")}>
          <div className="grid3">
            <label>{t("Scout")}<select value={scout} onChange={(e) => setF({ ...f, scout: Number(e.target.value) })}>{d.data.scouts.map((s: J) => <option key={s.id} value={s.id}>{srv(s.name)}</option>)}</select></label>
            <label>{t("Task")}<select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="region">{t("Scout a country")}</option><option value="profile">{t("Search for a profile")}</option></select></label>
            {f.kind === "region" && <label>{t("Country")}<select value={f.target} onChange={(e) => setF({ ...f, target: Number(e.target.value) })}><option value={0}>{t("Choose…")}</option>
              {(assocs.data?.rows ?? []).map((a: J) => <option key={a.id} value={a.id}>{country(a.name)}</option>)}</select></label>}
            <label>{t("Position")}<select value={f.pos} onChange={(e) => setF({ ...f, pos: e.target.value })}><option value="">{t("Any")}</option>{POS.map((p) => <option key={p}>{p}</option>)}</select></label>
            <Money label={t("Max age")} value={f.age_max} set={(v) => setF({ ...f, age_max: v })} />
            <Money label={t("Min public rating")} value={f.rating_min} set={(v) => setF({ ...f, rating_min: v })} />
            <Money label={t("Weeks")} value={f.weeks} set={(v) => setF({ ...f, weeks: v })} />
          </div>
          <button className="primary" onClick={() => go("/api/director/scouting/assign", { ...f, scout, age_max: num(f.age_max), rating_min: num(f.rating_min), weeks: num(f.weeks) })}>{t("Send")}</button>
        </Card>
      </div>
      <Card title={t("Assignments")}><table className="data"><thead><tr><th>{t("Scout")}</th><th>{t("Task")}</th><th>{t("Target")}</th><th>{t("Progress")}</th><th>{t("Found")}</th><th /></tr></thead><tbody>
        {d.data.assignments.length === 0 && <tr><td colSpan={6} className="muted">{t("No assignments.")}</td></tr>}
        {d.data.assignments.map((a: J) => <tr key={a.id}><td>{a.scout}</td><td>{srv(a.kind)}{a.pos ? ` · ${srv(a.pos)}` : ""}</td><td>{a.player_id ? <PlayerLink id={a.player_id} name={a.target} /> : a.kind === "region" ? country(a.target) : srv(a.target) || "–"}</td>
          <td>{a.done ? t("finished") : a.weeks ? t("week {n} of {total}", { n: a.week, total: a.weeks }) : t("week {n}", { n: a.week })}</td><td>{a.found}</td><td>{!a.done && <button onClick={() => go("/api/director/scouting/cancel", { id: a.id })}>{t("Call off")}</button>}</td></tr>)}</tbody></table></Card>
      <Card title={t("Players you have studied")}><table className="data"><thead><tr><th>{t("Pos")}</th><th>{t("Name")}</th><th>{t("Age")}</th><th>{t("Club")}</th><th>{t("Level")}</th><th>{t("Potential")}</th><th>{t("Confidence")}</th><th>{t("Looks")}</th><th>{t("Last")}</th></tr></thead><tbody>
        {d.data.studied.map((s: J) => <tr key={s.id}><td>{srv(s.position)}</td><td><PlayerLink id={s.id} name={s.name} /></td><td>{s.age}</td><td>{s.club ?? t("free agent")}</td><td>{lvl(s.range)}</td><td>{lvl(s.potential)}</td><td>{srv(s.confidence)}</td><td>{s.views}</td><td className="muted">{srv(s.last)}</td></tr>)}</tbody></table></Card>
    </div>
  );
}
