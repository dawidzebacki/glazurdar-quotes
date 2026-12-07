const NBSP = " ";

/** Same rules as core/render/format.py (the PDF): grouped thousands with a non-breaking space,
 * comma decimals, always two decimals. Intl would not group four-digit numbers in Polish. */
export function money(v: string | number): string {
  const n = Number(v);
  const neg = n < 0 || Object.is(n, -0) ? n < 0 : false;
  const [whole, frac] = Math.abs(n).toFixed(2).split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, NBSP);
  return `${neg ? "-" : ""}${grouped},${frac}`;
}

export const pln = (v: string | number) => `${money(v)}${NBSP}zł`;

/** 4.79 -> "4,79", 2 -> "2", 12.5 -> "12,5" (as core/render/format.py qty). */
export function qty(v: string | number): string {
  return String(Number(Number(v).toFixed(2))).replace(".", ",");
}

export const STATUS_PL: Record<string, string> = {
  new: "Nowe",
  awaiting_review: "Do przeglądu",
  approved: "Zatwierdzone",
  extraction_failed: "Błąd ekstrakcji",
};
export const SOURCE_PL: Record<string, string> = {
  fixly: "Fixly",
  email: "E-mail",
  phone: "Telefon",
  other: "Inne",
};
export const CONFIDENCE_PL: Record<string, string> = { low: "niska", medium: "średnia", high: "wysoka" };

export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString("pl-PL", { dateStyle: "short", timeStyle: "short", timeZone: "Europe/Warsaw" });

export const MATERIAL_PL: Record<string, string> = {
  tiles_to_buy_m2: "Płytki do zakupu (m²)",
  glue_kg: "Klej (kg)",
  grout_kg: "Fuga (kg)",
  primer_l: "Grunt (l)",
  waterproofing_kg: "Hydroizolacja (kg)",
};
export const unit = (u: string | null) => (u === "m2" ? "m²" : (u ?? ""));
