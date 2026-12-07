/** Pure helpers for the review screen: number parsing and the decision body. No React here. */

export type LineEdit = { qty?: string; unit_rate?: string };
export type Added = { key: string; code: string; name: string; unit: string; qty: string };
export type Custom = { key: string; name: string; unit: string; qty: string; unit_rate: string };

/** "1,5" and "1.5" both work. Empty or garbage gives null. */
export function parseNum(s: string | undefined): number | null {
  const t = (s ?? "").trim().replace(/\s/g, "").replace(",", ".");
  if (t === "" || !/^\d+(\.\d+)?$/.test(t)) return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : null;
}

export const normalize = (s: string) => (s ?? "").trim().replace(/\s/g, "").replace(",", ".");
export const qtyError = (s: string | undefined) => {
  const n = parseNum(s);
  return n === null || n <= 0 ? "Ilość musi być większa od 0." : null;
};
export const rateError = (s: string | undefined) => {
  const n = parseNum(s);
  return n === null ? "Podaj cenę (liczba, od 0)." : null;
};

export type LineValue = { code: string; qty: string; unit_rate: string | null };

/** Only the edits that differ from what the quote shows now, and that are valid. */
export function lineEditsBody(edits: Record<string, LineEdit>, lines: LineValue[]) {
  const out: { code: string; qty?: string; unit_rate?: string }[] = [];
  for (const [code, e] of Object.entries(edits)) {
    const cur = lines.find((l) => l.code === code);
    if (!cur) continue;
    const row: { code: string; qty?: string; unit_rate?: string } = { code };
    if (e.qty !== undefined && !qtyError(e.qty) && parseNum(e.qty) !== Number(cur.qty)) row.qty = normalize(e.qty);
    if (e.unit_rate !== undefined && !rateError(e.unit_rate) && parseNum(e.unit_rate) !== Number(cur.unit_rate))
      row.unit_rate = normalize(e.unit_rate);
    if (row.qty !== undefined || row.unit_rate !== undefined) out.push(row);
  }
  return out;
}

export function editErrors(edits: Record<string, LineEdit>): string[] {
  const errs: string[] = [];
  for (const e of Object.values(edits)) {
    if (e.qty !== undefined && qtyError(e.qty)) errs.push(qtyError(e.qty)!);
    if (e.unit_rate !== undefined && rateError(e.unit_rate)) errs.push(rateError(e.unit_rate)!);
  }
  return [...new Set(errs)];
}
