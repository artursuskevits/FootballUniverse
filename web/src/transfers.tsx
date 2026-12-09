import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, J, useApi } from "./api";
import { money } from "./business";
import { ConfirmButton, TextButton } from "./dialogs";
import { Card, ClubLink, Facts, Loading, PlayerLink, Rating, Tabs, fmt, useWorld } from "./ui";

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
      <div className="page-head"><h1>Transfers</h1><div className="toolbar"><Link to="/director"><button>Workspace</button></Link> <Link to="/director/squad"><button>Squad planner</button></Link> <Link to="/director/scouting"><button>Scouting</button></Link></div></div>
      <Tabs tabs={["Search", "Negotiations", "Shortlist", "Compare"]} active={tab} onChange={setTab} />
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
    <label className="inline">{label}<input style={{ width: 70 }} type="number" value={f[`${k}_min`] ?? ""} onChange={(e) => set(`${k}_min`, e.target.value)} placeholder="min" />
      <input style={{ width: 70 }} type="number" value={f[`${k}_max`] ?? ""} onChange={(e) => set(`${k}_max`, e.target.value)} placeholder="max" /></label>);
  return (
    <div>
      <div className="toolbar">
        <input placeholder="Name…" value={f.q ?? ""} onChange={(e) => set("q", e.target.value)} />
        {POS.map((p) => <label key={p} className="check"><input type="checkbox" checked={(f.positions ?? []).includes(p)}
          onChange={(e) => set("positions", e.target.checked ? [...(f.positions ?? []), p] : (f.positions ?? []).filter((x: string) => x !== p))} />{p}</label>)}
        <select value={f.assoc ?? ""} onChange={(e) => set("assoc", e.target.value)} aria-label="Country of the club">
          <option value="">Any country</option>{(assocs.data?.rows ?? []).map((a: J) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
        <select value={f.status ?? ""} onChange={(e) => set("status", e.target.value)} aria-label="Status">
          <option value="">Any status</option><option value="free">Free agents</option><option value="expiring">Contract ends within 6 months</option><option value="employed">Under contract</option><option value="loan">On loan</option></select>
      </div>
      <div className="toolbar">{range("age", "Age")}{range("rating", "Rating")}{range("value", "Value €")}{range("wage", "Wage €")}{range("months", "Months left")}
        <select value={f.sort} onChange={(e) => set("sort", e.target.value)} aria-label="Sort"><option value="rating">Rating</option><option value="value">Value</option><option value="age">Age</option>
          <option value="wage">Wage</option><option value="contract">Contract end</option><option value="name">Name</option></select>
        <select value={f.order} onChange={(e) => set("order", e.target.value)} aria-label="Order"><option value="desc">High first</option><option value="asc">Low first</option></select>
        <button className="primary" onClick={apply}>Search</button><TextButton label="Save search" prompt="Name this search" onDone={save} />
        {(saved.data ?? []).length > 0 && <select value="" onChange={(e) => { const s = saved.data.find((x: J) => x.name === e.target.value); if (s) { const g = { positions: [], sort: "rating", order: "desc", ...s.filters }; setF(g); setApplied(g); setPage(1); } }} aria-label="Saved searches">
          <option value="">Saved searches…</option>{saved.data.map((s: J) => <option key={s.name}>{s.name}</option>)}</select>}
      </div>
      <div className="muted small">Ratings are the public view (±3). Scouting reports refine them for players you have studied. {fmt(d.data?.total)} players match.</div>
      <div className="wide-table">
      <table className="data"><thead><tr><th>Pos</th><th>Name</th><th>Age</th><th>Nation</th><th>Club</th><th>Rating</th><th>Value</th><th>Wage</th><th>Contract</th><th /></tr></thead>
        <tbody>
          {rows.map((p) => (
            <tr key={p.id}><td>{p.position}</td><td><PlayerLink id={p.id} name={p.name} /></td><td>{p.age}</td><td>{p.nation}</td>
              <td>{p.club_id ? <ClubLink id={p.club_id} name={p.club} /> : <span className="chip">free agent</span>}</td>
              <td><Rating value={p.perceived} /></td><td>{money(p.value)}</td><td>{p.wage ? money(p.wage) : "–"}</td><td>{p.contract ?? "–"}</td>
              <td className="nowrap"><button onClick={() => watch(p.id, !p.watched)}>{p.watched ? "★" : "☆"}</button></td></tr>))}
        </tbody></table>
      </div>
      <div className="toolbar"><button disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><span className="muted">Page {page}</span>
        <button disabled={page * 40 >= (d.data?.total ?? 0)} onClick={() => setPage(page + 1)}>Next</button></div>
      <Loading error={d.error} />
    </div>
  );
}

function Shortlist() {
  return <div><div className="muted">Stars you set in the search or on a player's page.</div><Watchlist /></div>;
}

function Watchlist() {
  const { tick } = useWorld();
  const d = useApi<J>("/api/director/watchlist", undefined, [tick]);
  if (!d.data) return <Loading error={d.error} loading />;
  return (
    <table className="data"><thead><tr><th>Pos</th><th>Name</th><th>Age</th><th>Club</th><th>Rating</th><th>Value</th><th>Note</th></tr></thead><tbody>
      {d.data.rows.length === 0 && <tr><td colSpan={7} className="muted">Nobody is on your shortlist yet.</td></tr>}
      {d.data.rows.map((p: J) => <tr key={p.id}><td>{p.position}</td><td><PlayerLink id={p.id} name={p.name} /></td><td>{p.age}</td>
        <td>{p.club_id ? <ClubLink id={p.club_id} name={p.club} /> : "free agent"}</td><td><Rating value={p.perceived} /></td><td>{money(p.value)}</td><td className="muted">{p.note}</td></tr>)}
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
      <div className="muted small">Pick up to four players from your shortlist. Scouted ranges are your own scouts' estimates and can differ from the public rating.</div>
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
      <div className="toolbar"><button className={!closed ? "on" : ""} onClick={() => setClosed(false)}>Open</button><button className={closed ? "on" : ""} onClick={() => setClosed(true)}>Closed</button></div>
      <table className="data"><thead><tr><th>Date</th><th>Player</th><th>Side</th><th>Kind</th><th>Fee</th><th>State</th><th /></tr></thead><tbody>
        {(d.data ?? []).length === 0 && <tr><td colSpan={7} className="muted">{closed ? "Nothing has been closed yet." : "No talks are open. Find a player in the search and make an offer."}</td></tr>}
        {(d.data ?? []).map((n: J) => <tr key={n.id} className={n.needs ? "unread" : ""}><td className="muted">{n.date}</td><td><PlayerLink id={n.player_id} name={n.player} /></td><td>{n.side}</td>
          <td>{n.kind}</td><td>{money(n.fee)}</td><td>{n.state}</td><td><Link to={`/director/negotiation/${n.id}`}><button>{n.needs ? "Answer" : "Open"}</button></Link></td></tr>)}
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
  const [t, setT] = useState<J>({ wage: "", years: "3", role: "3", signing: "", appearance_bonus: "", clause: "", option: false });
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
      <div className="page-head"><h1>{x.player.name} <span className="muted small">· {x.side} · {x.kind}</span></h1>
        <div className="toolbar"><Link to="/director/transfers"><button>All negotiations</button></Link></div></div>
      <div className="grid2">
        <Card title="Player">
          <Facts items={[["Age", x.player.age], ["Position", x.player.position], ["Rating (public ±3)", <Rating value={x.player.perceived} />],
            ["Club", x.player.club_id ? <ClubLink id={x.player.club_id} name={x.player.club} /> : "free agent"], ["Public value", money(x.hints.value)], ["Usual wage for his level here", money(tw)]]} />
          <p><Link to={`/person/${x.player.id}`}>Full profile</Link></p>
        </Card>
        <Card title="Status">
          {x.closed ? <p><b>{x.done ? "Completed." : `Closed: ${x.reason || "ended"}.`}</b></p>
            : <p>{x.waiting}{x.expires ? <span className="muted"> · answer by {x.expires}</span> : null}</p>}
          <Facts items={[["With " + (x.side === "buying" ? "seller" : "buyer"), x.other_club ? <ClubLink id={x.other_club_id} name={x.other_club} /> : "–"], ["Offer", money(x.club_terms.offer)],
            ...(x.club_terms.asking ? [["Their price", money(x.club_terms.asking)] as [string, J]] : []),
            ...(x.club_terms.installments > 1 ? [["Instalments", x.club_terms.installments] as [string, J]] : []), ...(x.club_terms.addon ? [["Bonuses", money(x.club_terms.addon)] as [string, J]] : []),
            ...(x.club_terms.sellon ? [["Sell-on share", `${x.club_terms.sellon}%`] as [string, J]] : [])]} />
          {x.player_terms.wage > 0 && <Facts items={[["Your contract offer", `${money(x.player_terms.wage)} a year for ${x.player_terms.years} years`]]} />}
        </Card>
      </div>
      {msg && <div className="notice">{msg}</div>}{err && <div className="notice error">{err}</div>}
      {x.needs === "answer_offer" && (
        <Card title="Their offer">
          <p>{x.other_club} offer {money(x.club_terms.offer)} for {x.player.name}. You do not have to sell, and there is no other buyer waiting.</p>
          <div className="toolbar"><button className="primary" onClick={() => call(`${base}/answer`, { action: "accept" })}>Accept</button>
            <button onClick={() => call(`${base}/answer`, { action: "reject" })}>Reject</button>
            <Money label="Counter with" value={price} set={setPrice} /><button disabled={!price} onClick={() => call(`${base}/answer`, { action: "counter", price: num(price) })}>Name my price</button></div>
        </Card>)}
      {x.needs === "answer_counter" && (
        <Card title="The seller's price">
          <p>They want {money(x.club_terms.asking)}. Your last offer was {money(x.club_terms.offer)}.</p>
          <div className="toolbar"><button className="primary" onClick={() => call(`${base}/counter`, { action: "accept" })}>Accept {money(x.club_terms.asking)}</button>
            <Money label="Or offer" value={fee} set={setFee} /><button disabled={!fee} onClick={() => call(`${base}/counter`, { action: "revise", fee: num(fee) })}>Revise offer</button>
            <button onClick={() => call(`${base}/counter`, { action: "reject" })}>Walk away</button></div>
        </Card>)}
      {x.needs === "terms" && (
        <Card title="Contract for the player">
          {x.player_terms.wanted_wage && <div className="notice">He turned your terms down. He would sign for about <b>{money(x.player_terms.wanted_wage)}</b> a year.</div>}
          <div className="grid3">
            <Money label="Wage a year (€)" value={t.wage} set={(v) => setT({ ...t, wage: v })} hint={`usual for his level: ${money(tw)}`} />
            <label>Years<select value={t.years} onChange={(e) => setT({ ...t, years: e.target.value })}>{[1, 2, 3, 4, 5].map((y) => <option key={y}>{y}</option>)}</select></label>
            <label>Promised status<select value={t.role} onChange={(e) => setT({ ...t, role: e.target.value })}>{Object.entries(x.roles).map(([k, l]) => <option key={k} value={k}>{String(l)}</option>)}</select></label>
            <Money label="Signing bonus (€)" value={t.signing} set={(v) => setT({ ...t, signing: v })} />
            <Money label="Bonus per appearance (€)" value={t.appearance_bonus} set={(v) => setT({ ...t, appearance_bonus: v })} />
            <Money label="Release clause (€, 0 = none)" value={t.clause} set={(v) => setT({ ...t, clause: v })} />
          </div>
          <label className="check"><input type="checkbox" checked={t.option} onChange={(e) => setT({ ...t, option: e.target.checked })} /> One-year extension option for the club</label>
          <div className="muted small">The status you promise is a promise: a player kept out of the team will remember. He weighs the money, the role, your club's standing and his own ambitions;
            another club may sign him first.</div>
          <div className="toolbar"><button className="primary" disabled={!t.wage} onClick={() => call(`${base}/terms`, { terms: { wage: num(t.wage), years: num(t.years), role: num(t.role), signing: num(t.signing),
            appearance_bonus: num(t.appearance_bonus), clause: num(t.clause), option: t.option } })}>Offer contract</button>
            <button onClick={() => call(`${base}/withdraw`)}>Walk away</button></div>
        </Card>)}
      {!x.closed && !x.needs && <div className="toolbar"><button onClick={() => call(`${base}/withdraw`)}>Withdraw from the talks</button></div>}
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
    <Card title={own ? "Your player" : "Sporting director"}>
      {own ? (
        <div className="toolbar">
          <Link to={`/director/sell/${p.id}`}><button>Sell, loan or renew…</button></Link>
          <TextButton label="Note" prompt="Note on this player" onDone={(t) => run(() => api("/api/director/note", { body: { person_id: p.id, text: t } }))} />
        </div>
      ) : (
        <>
          <div className="toolbar">
            <button onClick={ask}>Ask about availability</button>
            {p.club_id ? <button onClick={() => setOpen(open === "offer" ? "" : "offer")}>Make an offer…</button> : <button className="primary" onClick={talk}>Talk to the player</button>}
            <button onClick={() => run(() => api("/api/director/watch", { body: { person_id: p.id, on: true } }))}>Add to shortlist</button>
            <button onClick={() => run(() => api("/api/director/coach/advise", { body: { kind: "sign", player_id: p.id } }))}>Recommend to the coach</button>
            <TextButton label="Note" prompt="Note on this player" onDone={(t) => run(() => api("/api/director/note", { body: { person_id: p.id, text: t } }))} />
          </div>
          {info && <Facts items={[["Club says", info.status], ["Indicative price", money(info.fee)], ["Public value", money(info.value)], ["Months left", info.months_left], ["Expected wage here", money(info.wage_hint)], ["Wage room", money(info.wage_room)],
            ...(info.clause ? [["Release clause", money(info.clause)] as [string, J]] : [])]} />}
          {open === "offer" && (
            <div>
              <div className="grid3">
                <label>Type<select value={kind} onChange={(e) => setKind(e.target.value)}><option value="transfer">Transfer</option><option value="loan">Loan</option></select></label>
                <Money label={kind === "loan" ? "Loan fee (€)" : "Fee (€)"} value={fee} set={setFee} />
                {kind === "transfer" ? <>
                  <label>Instalments<select value={parts} onChange={(e) => setParts(e.target.value)}><option>1</option><option>2</option><option>3</option></select></label>
                  <Money label="Bonuses on appearances (€)" value={addon} set={setAddon} />
                  <Money label="Sell-on share (%)" value={sellon} set={setSellon} /></> : <>
                  <Money label="Share of wages you pay (%)" value={share} set={setShare} />
                  <Money label="Buy option price (€, 0 = none)" value={option} set={setOption} /></>}
              </div>
              {kind === "transfer" && info?.clause && <label className="check"><input type="checkbox" checked={clause} onChange={(e) => setClause(e.target.checked)} /> Pay his release clause ({money(info.clause)}) instead</label>}
              <div className="toolbar"><button className="primary" onClick={offer}>Send offer</button>
                <span className="muted small">The club decides in its own interest. A high offer does not guarantee a yes.</span></div>
            </div>)}
        </>)}
      {msg && <div className="notice">{msg}</div>}{err && <div className="notice error">{err}</div>}
    </Card>
  );
}

// ------------------------------------------------------------------------------------------------------------ selling and contracts
export function SellPage() {
  const { pid } = useParams();
  const { refresh, status } = useWorld();
  const mine = status?.career?.club?.id;
  const p = useApi<J>(`/api/persons/${pid}`, undefined, [pid]);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [price, setPrice] = useState("");
  const [club, setClub] = useState<J>(null);
  const [q, setQ] = useState("");
  const clubs = useApi<J>("/api/clubs", { q, sort: "reputation", order: "desc", size: 9 }, [q]);
  const [t, setT] = useState<J>({ wage: "", years: "3", role: "3", signing: "", appearance_bonus: "", clause: "", option: false });
  if (!p.data) return <Loading error={p.error} loading />;
  const run = async (url: string, body: J) => { setErr(""); setMsg(""); try { const r = await api(url, { body }); setMsg(r.message ?? "Done."); refresh(); } catch (e: J) { setErr(e.message); } };
  const id = Number(pid);
  return (
    <div>
      <div className="page-head"><h1>{p.data.name} <span className="muted small">· sell, loan, renew</span></h1><div className="toolbar"><Link to={`/person/${pid}`}>Profile</Link> · <Link to="/director/squad">Squad planner</Link></div></div>
      {msg && <div className="notice">{msg}</div>}{err && <div className="notice error">{err}</div>}
      <div className="grid2">
        <Card title="Put on a list">
          <p className="muted small">Listed players are noticed by clubs that need his position. Nothing creates a buyer: if no club needs him at that price, nobody will call.</p>
          <Money label="Asking price (€, 0 = the market's price)" value={price} set={setPrice} />
          <div className="toolbar"><button onClick={() => run("/api/director/list", { player_id: id, price: num(price) })}>Transfer list</button>
            <button onClick={() => run("/api/director/list", { player_id: id, loan: true })}>Loan list</button>
            <button onClick={() => run("/api/director/list", { player_id: id, off: true })}>Remove from sale list</button>
            <button onClick={() => run("/api/director/list", { player_id: id, loan: true, off: true })}>Remove from loan list</button></div>
        </Card>
        <Card title="Offer him to a club">
          <div className="toolbar"><input placeholder="Search clubs…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <table className="data"><tbody>{(clubs.data?.rows ?? []).filter((c: J) => c.id !== mine).slice(0, 8).map((c: J) => (
            <tr key={c.id} className={club?.id === c.id ? "zone-up" : ""}><td>{c.name}</td><td className="muted">{c.competition}</td>
              <td style={{ textAlign: "right" }}><button onClick={() => setClub(c)}>{club?.id === c.id ? "Chosen" : "Choose"}</button></td></tr>))}</tbody></table>
          <Money label="Price (€)" value={price} set={setPrice} />
          <button disabled={!club || !price} onClick={() => run("/api/director/shop", { player_id: id, club_id: club.id, price: num(price) })}>Offer to {club?.name ?? "a club"}</button>
        </Card>
        <Card title="Renew his contract">
          <div className="grid3">
            <Money label="Wage a year (€)" value={t.wage} set={(v) => setT({ ...t, wage: v })} />
            <label>Years<select value={t.years} onChange={(e) => setT({ ...t, years: e.target.value })}>{[1, 2, 3, 4, 5].map((y) => <option key={y}>{y}</option>)}</select></label>
            <label>Promised status<select value={t.role} onChange={(e) => setT({ ...t, role: e.target.value })}>
              {["", "key player", "important player", "rotation", "backup", "prospect"].map((l, i) => i ? <option key={i} value={i}>{l}</option> : null)}</select></label>
            <Money label="Signing bonus (€)" value={t.signing} set={(v) => setT({ ...t, signing: v })} />
            <Money label="Bonus per appearance (€)" value={t.appearance_bonus} set={(v) => setT({ ...t, appearance_bonus: v })} />
            <Money label="Release clause (€)" value={t.clause} set={(v) => setT({ ...t, clause: v })} />
          </div>
          <div className="toolbar"><button className="primary" disabled={!t.wage} onClick={() => run("/api/director/renew", { player_id: id, terms: { wage: num(t.wage), years: num(t.years), role: num(t.role),
            signing: num(t.signing), appearance_bonus: num(t.appearance_bonus), clause: num(t.clause) } })}>Offer new contract</button></div>
        </Card>
        <Card title="End his contract">
          <p className="muted small">By mutual agreement: you pay the remaining wages up to one year and he becomes a free agent.</p>
          <ConfirmButton label="Release…" question="Release this player? Compensation is paid at once." onYes={() => run("/api/director/release", { player_id: id })} />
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
    <Card title="Scouting report">
      {r ? <>
        <Facts items={[["Level (your scouts)", <b>{lvl(r.range)}</b>], ["Potential", lvl(r.potential)], ["Confidence", r.confidence], ["Viewings", r.views], ["Last seen", r.last]]} />
        {!r.agree && <div className="notice">Your scouts disagree about him: their ranges do not overlap. Another look may help.</div>}
        <table className="data"><thead><tr><th>Scout</th><th>Date</th><th>Looks</th><th>Level</th><th>Potential</th><th>Confidence</th></tr></thead><tbody>
          {r.reports.map((x: J) => <tr key={x.scout_id}><td>{x.scout}</td><td>{x.date}</td><td>{x.views}</td><td>{x.lo}–{x.hi}</td><td>{x.plo}–{x.phi}</td><td>{x.confidence}</td></tr>)}
        </tbody></table></> : <p className="muted">No report yet. Only the public rating is known.</p>}
      <div className="toolbar"><span className="muted small">Send a scout to watch him:</span>
        {(sc.data?.scouts ?? []).map((s: J) => <button key={s.id} onClick={() => give(s.id)}>{s.name} ({s.skill})</button>)}</div>
      {msg && <div className="notice">{msg}</div>}{err && <div className="notice error">{err}</div>}
    </Card>
  );
}

function NotImplementedCard({ note }: { note: string }) { return <Card title="Scouting report"><p className="muted">{note}</p></Card>; }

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
      <div className="page-head"><h1>Scouting</h1><div className="toolbar"><Link to="/director/transfers"><button>Transfers</button></Link></div></div>
      <div className="muted small">Scouts give estimates, not facts: each has his own blind spots, young players and distant leagues are harder, and every extra viewing narrows the range.
        Reports from different scouts can disagree.</div>
      {msg && <div className="notice">{msg}</div>}{err && <div className="notice error">{err}</div>}
      <div className="grid2">
        <Card title="Your scouts"><table className="data"><thead><tr><th>Name</th><th>Skill</th><th>Knows best</th><th>Tasks</th></tr></thead><tbody>
          {d.data.scouts.map((s: J) => <tr key={s.id}><td>{s.name}</td><td>{s.skill}</td><td>{s.region}</td><td>{s.busy}</td></tr>)}</tbody></table>
          <p className="muted small">More scouts: hire them on the Staff page.</p></Card>
        <Card title="New assignment">
          <div className="grid3">
            <label>Scout<select value={scout} onChange={(e) => setF({ ...f, scout: Number(e.target.value) })}>{d.data.scouts.map((s: J) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
            <label>Task<select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="region">Scout a country</option><option value="profile">Search for a profile</option></select></label>
            {f.kind === "region" && <label>Country<select value={f.target} onChange={(e) => setF({ ...f, target: Number(e.target.value) })}><option value={0}>Choose…</option>
              {(assocs.data?.rows ?? []).map((a: J) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>}
            <label>Position<select value={f.pos} onChange={(e) => setF({ ...f, pos: e.target.value })}><option value="">Any</option>{POS.map((p) => <option key={p}>{p}</option>)}</select></label>
            <Money label="Max age" value={f.age_max} set={(v) => setF({ ...f, age_max: v })} />
            <Money label="Min public rating" value={f.rating_min} set={(v) => setF({ ...f, rating_min: v })} />
            <Money label="Weeks" value={f.weeks} set={(v) => setF({ ...f, weeks: v })} />
          </div>
          <button className="primary" onClick={() => go("/api/director/scouting/assign", { ...f, scout, age_max: num(f.age_max), rating_min: num(f.rating_min), weeks: num(f.weeks) })}>Send</button>
        </Card>
      </div>
      <Card title="Assignments"><table className="data"><thead><tr><th>Scout</th><th>Task</th><th>Target</th><th>Progress</th><th>Found</th><th /></tr></thead><tbody>
        {d.data.assignments.length === 0 && <tr><td colSpan={6} className="muted">No assignments.</td></tr>}
        {d.data.assignments.map((a: J) => <tr key={a.id}><td>{a.scout}</td><td>{a.kind}{a.pos ? ` · ${a.pos}` : ""}</td><td>{a.player_id ? <PlayerLink id={a.player_id} name={a.target} /> : a.target || "–"}</td>
          <td>{a.done ? "finished" : `week ${a.week}${a.weeks ? `/${a.weeks}` : ""}`}</td><td>{a.found}</td><td>{!a.done && <button onClick={() => go("/api/director/scouting/cancel", { id: a.id })}>End</button>}</td></tr>)}</tbody></table></Card>
      <Card title="Players you have studied"><table className="data"><thead><tr><th>Pos</th><th>Name</th><th>Age</th><th>Club</th><th>Level</th><th>Potential</th><th>Confidence</th><th>Looks</th><th>Last</th></tr></thead><tbody>
        {d.data.studied.map((s: J) => <tr key={s.id}><td>{s.position}</td><td><PlayerLink id={s.id} name={s.name} /></td><td>{s.age}</td><td>{s.club ?? "free agent"}</td><td>{lvl(s.range)}</td><td>{lvl(s.potential)}</td><td>{s.confidence}</td><td>{s.views}</td><td className="muted">{s.last}</td></tr>)}</tbody></table></Card>
    </div>
  );
}
