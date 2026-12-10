/* Squad depth drawn on a pitch: the best fit player per place by public rating, and the cover behind him. */
import { CSSProperties } from "react";
import { Link } from "react-router-dom";
import { J } from "./api";
import { Shirt } from "./gfx";
import { t, tn } from "./i18n";
import { Pos } from "./ui";

const LINES: { pos: string; at: number; places: number }[] = [
  { pos: "GK", at: 10, places: 1 }, { pos: "DEF", at: 33, places: 4 }, { pos: "MID", at: 60, places: 3 }, { pos: "FWD", at: 86, places: 3 },
];
const short = (name: string) => { const p = name.split(" "); return p.length > 1 ? p.slice(1).join(" ") : name; };

export function Pitch({ club, data }: { club: string; data: J }) {
  const needs: J[] = data.needs ?? [];
  const g = data.groups;
  const pool: J[] = [...g.first, ...g.reserve.filter((p: J) => p.age >= 19), ...(g.loaned_in ?? [])];
  const unique = Array.from(new Map(pool.map((p) => [p.id, p])).values()) as J[];
  const byPos = (pos: string) => unique.filter((p) => p.position === pos).sort((a, b) =>
    Number(!!a.availability?.injured_until) - Number(!!b.availability?.injured_until) || b.perceived - a.perceived);
  return (
    <>
      <div className="pitch" aria-label={t("Squad depth")}>
        <svg className="lines" viewBox="0 0 160 94" preserveAspectRatio="none" aria-hidden="true">
          <g vectorEffect="non-scaling-stroke">
            <rect x="3" y="3" width="154" height="88" /><path d="M80 3v88" /><circle cx="80" cy="47" r="13" />
            <rect x="3" y="22" width="22" height="50" /><rect x="135" y="22" width="22" height="50" />
            <rect x="3" y="35" width="8" height="24" /><rect x="149" y="35" width="8" height="24" />
          </g>
        </svg>
        {LINES.map((line) => (
          <div className="line" key={line.pos} style={{ left: `${line.at}%` }}>
            {byPos(line.pos).slice(0, line.places).map((p, i) => (
              <Link to={`/person/${p.id}`} className="shirt" key={p.id} title={p.name} style={{ animationDelay: `${i * 40 + line.at * 2}ms` } as CSSProperties}>
                <span className="kit"><Shirt name={club} /><b>{p.perceived}</b></span>
                <span className="name">{p.availability?.injured_until && <span className="hurt" title={t("Injured")}>✚ </span>}{short(p.name)}</span>
              </Link>))}
          </div>))}
      </div>
      <div className="depthbar">
        {LINES.map((line) => {
          const info = data.depth[line.pos];
          const cover = byPos(line.pos).slice(line.places, line.places + 3);
          const short_ = needs.some((n) => n.position === line.pos);
          return (
            <div key={line.pos}>
              <div className="head"><Pos value={line.pos} /><b>{info.count} / {info.want}</b>
                {short_ ? <span className="chip warn">{t("Needs strengthening")}</span> : <span className="chip ok">{t("Covered")}</span>}</div>
              {cover.map((p) => <div className="who" key={p.id}><Link to={`/person/${p.id}`} className="ellipsis">{p.name}</Link><b>{p.perceived}</b></div>)}
              {cover.length === 0 && <div className="who faint">{t("No cover")}</div>}
              {(info.expiring > 0 || info.ageing > 0) && <div className="small faint">
                {[info.expiring ? tn(info.expiring, "{n} contract ending", "{n} contracts ending") : "", info.ageing ? tn(info.ageing, "{n} veteran", "{n} veterans") : ""].filter(Boolean).join(" · ")}</div>}
            </div>);
        })}
      </div>
    </>
  );
}
