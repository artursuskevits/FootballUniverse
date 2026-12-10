/* Country names in the interface language, from the browser's own CLDR data (offline). The server sends the English football
 * name; names that CLDR spells differently, and the football associations that are not states, are listed here. */
const ALIASES: Record<string, string> = {
  "USA": "US", "United States": "US", "China PR": "CN", "Chinese Taipei": "TW", "Korea Republic": "KR", "South Korea": "KR",
  "Korea DPR": "KP", "North Korea": "KP", "IR Iran": "IR", "Iran": "IR", "Czech Republic": "CZ", "Czechia": "CZ", "Turkey": "TR", "Türkiye": "TR",
  "Côte d'Ivoire": "CI", "Ivory Coast": "CI", "Cabo Verde": "CV", "Cape Verde": "CV", "Congo DR": "CD", "DR Congo": "CD", "Congo": "CG",
  "Republic of Ireland": "IE", "Ireland": "IE", "North Macedonia": "MK", "Bosnia and Herzegovina": "BA", "Bosnia-Herzegovina": "BA",
  "Kyrgyz Republic": "KG", "Hong Kong": "HK", "Hong Kong, China": "HK", "Macau": "MO", "Macao": "MO", "Palestine": "PS", "Brunei": "BN",
  "Brunei Darussalam": "BN", "Syria": "SY", "Laos": "LA", "Russia": "RU", "Vietnam": "VN", "Viet Nam": "VN", "Moldova": "MD", "Tanzania": "TZ",
  "Venezuela": "VE", "Bolivia": "BO", "Gambia": "GM", "The Gambia": "GM", "Eswatini": "SZ", "Timor-Leste": "TL", "East Timor": "TL",
  "Saint Kitts and Nevis": "KN", "St. Kitts and Nevis": "KN", "Saint Lucia": "LC", "St. Lucia": "LC",
  "Saint Vincent and the Grenadines": "VC", "St. Vincent and the Grenadines": "VC", "St Vincent and the Grenadines": "VC",
  "Antigua and Barbuda": "AG", "Trinidad and Tobago": "TT", "São Tomé and Príncipe": "ST", "Sao Tome and Principe": "ST",
  "US Virgin Islands": "VI", "U.S. Virgin Islands": "VI", "British Virgin Islands": "VG", "Cayman Islands": "KY", "Turks and Caicos Islands": "TC",
  "Curaçao": "CW", "Curacao": "CW", "Myanmar": "MM", "Faroe Islands": "FO", "Guinea-Bissau": "GW", "Central African Republic": "CF",
  "United Arab Emirates": "AE", "American Samoa": "AS", "Cook Islands": "CK", "New Caledonia": "NC", "Tahiti": "PF", "Kosovo": "XK",
};
const FOOTBALL_ONLY: Record<string, Record<string, string>> = {
  ru: { "England": "Англия", "Scotland": "Шотландия", "Wales": "Уэльс", "Northern Ireland": "Северная Ирландия" },
};

let byEnglish: Map<string, string> | null = null;
function codeOf(name: string): string | undefined {
  if (ALIASES[name]) return ALIASES[name];
  if (!byEnglish) {
    byEnglish = new Map();
    const en = new Intl.DisplayNames(["en"], { type: "region", fallback: "none" });
    const A = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
    for (const a of A) for (const b of A) {
      const n = en.of(a + b);
      if (n && !byEnglish.has(n)) {
        byEnglish.set(n, a + b);
        byEnglish.set(n.replace(/&/g, "and").replace(/^St\./, "Saint"), a + b);
      }
    }
  }
  return byEnglish.get(name);
}

const names: Record<string, Intl.DisplayNames> = {};
export function countryName(name: string, lang: string): string | null {
  if (lang === "en") return null;
  const own = FOOTBALL_ONLY[lang]?.[name];
  if (own) return own;
  const code = codeOf(name);
  if (!code) return null;
  names[lang] ??= new Intl.DisplayNames([lang], { type: "region", fallback: "none" });
  return names[lang].of(code) ?? null;
}
