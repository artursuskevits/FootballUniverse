/* One translation mechanism for the whole browser.
 *
 * - The key of a string is its English text: t("Squad planner"). A language is a folder of dictionaries in ./locales; a key that
 *   is missing there is shown in English (a test lists every missing key, see tests/test_i18n.py).
 * - "Open|state" disambiguates equal English words: the part after "|" is never shown.
 * - Plurals: tn(n, "{n} match", "{n} matches"); the dictionary holds the forms of the language under the second string.
 * - Text produced by the server (messages, reasons, errors - also those stored inside old saves) goes through srv(): it is
 *   matched against the message templates of the language, which turns it back into a message type with parameters.
 */
import ruUi from "./locales/ru/ui.json";
import ruServer from "./locales/ru/server.json";
import { countryName } from "./countries";

export type Lang = "en" | "ru";
export const LANGUAGES: { code: Lang; name: string; locale: string }[] = [
  { code: "en", name: "English", locale: "en-GB" },
  { code: "ru", name: "Русский", locale: "ru-RU" },
];

type Dict = Record<string, string | string[]>;
type Pack = { ui: Dict; server: Record<string, string>; months: string[] };
const PACKS: Partial<Record<Lang, Pack>> = {
  ru: { ui: ruUi as Dict, server: ruServer as Record<string, string>,
        months: ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"] },
};
const EN_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const KEY = "fu.lang";
export function storedLang(): Lang | null {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "null");
    return LANGUAGES.some((l) => l.code === v) ? v : null;
  } catch { return null; }
}
export const browserLang = (): Lang => (typeof navigator !== "undefined" && navigator.language?.toLowerCase().startsWith("ru") ? "ru" : "en");

let lang: Lang = storedLang() ?? browserLang();
const listeners = new Set<(l: Lang) => void>();
export const getLang = () => lang;
export const locale = () => LANGUAGES.find((l) => l.code === lang)!.locale;
export function setLang(l: Lang) {
  lang = l;
  try { localStorage.setItem(KEY, JSON.stringify(l)); } catch { /* private mode */ }
  document.documentElement.lang = l;
  listeners.forEach((f) => f(l));
}
export function onLang(f: (l: Lang) => void) { listeners.add(f); return () => { listeners.delete(f); }; }

const fill = (s: string, params?: Record<string, unknown>) =>
  params ? s.replace(/\{(\w+)\}/g, (m, k) => (k in params ? String(params[k]) : m)) : s;

export function t(key: string, params?: Record<string, unknown>): string {
  const hit = PACKS[lang]?.ui[key];
  const text = typeof hit === "string" ? hit : key.split("|")[0];
  return fill(text, params);
}

/** Marks a string for translation where it is defined (constant lists); translate it with t() where it is shown. */
export const N_ = (key: string) => key;

function pluralIndex(n: number): number {
  const c = new Intl.PluralRules(locale()).select(n);
  return c === "one" ? 0 : c === "few" ? 1 : 2;
}

export function tn(n: number, one: string, other: string, params: Record<string, unknown> = {}): string {
  const hit = PACKS[lang]?.ui[other];
  const text = Array.isArray(hit) ? hit[Math.min(pluralIndex(n), hit.length - 1)] : Math.abs(n) === 1 ? one : other;
  return fill(text, { n: fmt(n), ...params });
}

// ------------------------------------------------------------------------------------------------ numbers, money, dates
export const fmt = (n: number | undefined | null) => (n === undefined || n === null ? "–" : n.toLocaleString(locale()));
export const dec = (n: number | undefined | null, digits = 1) =>
  n === undefined || n === null ? "–" : n.toLocaleString(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits });

export function money(n: number | null | undefined): string {
  if (n === null || n === undefined) return "–";
  const a = Math.abs(n), s = n < 0 ? "−" : "";
  const num = (x: number, digits: number) => x.toLocaleString(locale(), { maximumFractionDigits: digits });
  const [value, unit] = a >= 1e9 ? [num(a / 1e9, 1), t("bn|money")] : a >= 1e6 ? [num(a / 1e6, 1), t("m|money")]
    : a >= 1e3 ? [num(Math.round(a / 1e3), 0), t("k|money")] : [num(a, 0), ""];
  return `${s}€${value}${unit}`;
}

/** "2026-08-16" -> "16 Aug 2026"; "2026-08" -> "Aug 2026"; anything else is returned unchanged. */
export function date(s: string | null | undefined): string {
  if (!s) return "–";
  const m = /^(\d{4})-(\d{2})(?:-(\d{2}))?$/.exec(s);
  if (!m) return s;
  const month = (PACKS[lang]?.months ?? EN_MONTHS)[Number(m[2]) - 1];
  return m[3] ? `${Number(m[3])} ${month} ${m[1]}` : `${month} ${m[1]}`;
}

// ------------------------------------------------------------------------------------------------ server text
type Template = { re: RegExp; names: string[]; types: string[]; out: string; weight: number };
const compiled: Partial<Record<Lang, Template[]>> = {};
const TYPE_RE: Record<string, string> = { int: "(-?\\d+)", money: "(-?[\\d,]+)", date: "(\\d{4}-\\d{2}-\\d{2})", eur: "(€-?[\\d.]+[km]?)" };

function templates(): Template[] {
  if (!compiled[lang]) {
    compiled[lang] = Object.entries(PACKS[lang]?.server ?? {}).filter(([k]) => k.includes("{")).map(([k, out]) => {
      const names: string[] = [], types: string[] = [];
      const parts = k.split(/\{(\w+(?::\w+)?)\}/);
      const re = parts.map((p, i) => {
        if (i % 2 === 0) return p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        const [name, type = ""] = p.split(":");
        names.push(name); types.push(type);
        return TYPE_RE[type] ?? "(.+?)";
      }).join("");
      return { re: new RegExp(`^${re}$`, "s"), names, types, out, weight: parts.filter((_, i) => i % 2 === 0).join("").length };
    }).sort((a, b) => b.weight - a.weight);
  }
  return compiled[lang]!;
}

/** Translate a piece of text that came from the server. Unknown text is shown as it is. */
/** Server texts shown without a translation (read it from the console as window.__fuUntranslated). */
const untranslated = new Set<string>();
if (typeof window !== "undefined") (window as unknown as { __fuUntranslated: Set<string> }).__fuUntranslated = untranslated;

export function srv(s: unknown, depth = 0): string {
  if (s === null || s === undefined) return "";
  const text = String(s);
  const pack = PACKS[lang];
  if (!pack || !text) return text;
  if (pack.server[text] !== undefined) return pack.server[text];
  if (typeof pack.ui[text] === "string") return pack.ui[text] as string;
  const c = countryName(text, lang);
  if (c) return c;
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return date(text);
  if (depth > 3) return text;
  for (const tp of templates()) {
    const m = tp.re.exec(text);
    if (!m) continue;
    const values: Record<string, string> = {}, numbers: Record<string, number> = {};
    tp.names.forEach((name, i) => {
      const raw = m[i + 1], type = tp.types[i];
      if (type === "money") values[name] = money(Number(raw.replace(/,/g, "")));
      else if (type === "int") { numbers[name] = Number(raw); values[name] = fmt(Number(raw)); }
      else if (type === "date") values[name] = date(raw);
      else if (type === "eur") {
        const n = parseFloat(raw.slice(1));
        values[name] = money(n * (raw.endsWith("m") ? 1e6 : raw.endsWith("k") ? 1e3 : 1));
      }
      else if (type === "t") {
        // a whole phrase if the language knows it, otherwise a comma separated list
        const whole = srv(raw, depth + 1);
        values[name] = whole !== raw ? whole : raw.split(", ").map((x) => srv(x, depth + 1)).join(", ");
      }
      else values[name] = raw;
    });
    // "[n:неделя|недели|недель]" picks the plural form for the number n
    return tp.out.replace(/\[(\w+):([^\]]+)\]/g, (_, name, forms) => {
      const f = forms.split("|");
      return f[Math.min(pluralIndex(numbers[name] ?? 0), f.length - 1)];
    }).replace(/\{(\w+)\}/g, (x, k) => values[k] ?? x);
  }
  if (depth === 0 && /[a-z]{3,} |^[a-z_ -]{3,}$/.test(text)) untranslated.add(text);
  return text;
}

/** A country (association, national team) name in the current language. */
export const country = (name: string | null | undefined) => (name ? countryName(name, lang) ?? name : "");
