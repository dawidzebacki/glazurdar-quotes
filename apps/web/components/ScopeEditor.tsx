"use client";

import { Fragment, useMemo, useState } from "react";
import { type Added, type Custom, type LineEdit, qtyError, rateError } from "@/lib/edits";
import { pln, qty as fmtQty, unit as fmtUnit } from "@/lib/format";
import type { CatalogItem, Group, QuoteLine } from "@/lib/types";

type Props = {
  groups: Group[];
  extra: QuoteLine[];
  locked: boolean;
  edits: Record<string, LineEdit>;
  setEdits: (e: Record<string, LineEdit>) => void;
  dropped: string[];
  toggleDrop: (code: string) => void;
  added: Added[];
  setAdded: (a: Added[]) => void;
  customs: Custom[];
  setCustoms: (c: Custom[]) => void;
  catalog: CatalogItem[];
};

export default function ScopeEditor(p: Props) {
  const [showZero, setShowZero] = useState<Record<string, boolean>>({});
  const setField = (code: string, f: keyof LineEdit, v: string) =>
    p.setEdits({ ...p.edits, [code]: { ...p.edits[code], [f]: v } });

  return (
    <div className="card">
      <h2>Zakres i ceny</h2>
      {p.groups.map((g) => {
        const zero = g.lines.filter((l) => Number(l.qty) === 0 && p.edits[l.code]?.qty === undefined);
        const lines = [...g.lines.filter((l) => !zero.includes(l)), ...zero];
        const firstZero = lines.length - zero.length;
        return (
        <div key={g.title} className="group">
          <div className="group-head">
            <strong>{g.title}</strong>
            <span className="num">{pln(g.subtotal)}</span>
          </div>
          <table>
            <thead>
              <tr><th>Pozycja</th><th className="num">Ilość</th><th className="num">Cena jedn. (zł)</th><th className="num">Kwota</th><th /></tr>
            </thead>
            <tbody>
              {lines.map((l, idx) => {
                const off = p.dropped.includes(l.code);
                const e = p.edits[l.code] ?? {};
                const qv = e.qty ?? String(Number(l.qty));
                const rv = e.unit_rate ?? String(Number(l.unit_rate ?? 0));
                const qe = e.qty !== undefined ? qtyError(e.qty) : null;
                const re = e.unit_rate !== undefined ? rateError(e.unit_rate) : null;
                const isZero = zero.length > 0 && idx >= firstZero;
                return (
                  <Fragment key={l.code + l.name}>
                  {isZero && idx === firstZero && (
                    <tr><td colSpan={5} className="note">
                      <button type="button" className="secondary" onClick={() => setShowZero({ ...showZero, [g.title]: !showZero[g.title] })}>
                        {showZero[g.title] ? "Ukryj" : "Pokaż"} pozycje z ilością 0 ({zero.length})
                      </button>
                    </td></tr>
                  )}
                  {(!isZero || showZero[g.title]) && (
                  <tr className={off || !l.included ? "off" : ""}>
                    <td>
                      {l.name}
                      {l.conditional && <span className="note"> (warunkowa)</span>}
                      {l.price_override && (
                        <div className="override">Cena ręczna{l.catalog_rate ? ` (z katalogu: ${pln(l.catalog_rate)})` : ""}</div>
                      )}
                      {l.qty_override && <div className="override">Ilość ręczna</div>}
                      {l.note && <div className="note">{l.note}</div>}
                      {l.internal_note && <div className="internal">Wewn.: {l.internal_note}</div>}
                    </td>
                    <td className="num">
                      <div className="inline">
                        <input aria-label={`Ilość: ${l.name}`} className={qe ? "bad" : ""} inputMode="decimal" disabled={p.locked || off} value={qv}
                          onChange={(ev) => setField(l.code, "qty", ev.target.value)} />
                        <span className="note">{fmtUnit(l.unit)}</span>
                      </div>
                      {qe && <div className="err small">{qe}</div>}
                    </td>
                    <td className="num">
                      <input aria-label={`Cena jednostkowa: ${l.name}`} className={re ? "bad" : ""} inputMode="decimal" disabled={p.locked || off} value={rv}
                        onChange={(ev) => setField(l.code, "unit_rate", ev.target.value)} />
                      {re && <div className="err small">{re}</div>}
                    </td>
                    <td className="num">{pln(l.amount)}</td>
                    <td className="num">
                      {!p.locked && <button className="secondary" onClick={() => p.toggleDrop(l.code)}>{off ? "Przywróć" : "Usuń"}</button>}
                    </td>
                  </tr>
                  )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
        );
      })}

      {p.added.length > 0 && (
        <div className="group">
          <div className="group-head"><strong>Dodane (czekają na „Zastosuj zmiany”)</strong></div>
          <table>
            <tbody>
              {p.added.map((a) => (
                <tr key={a.key}>
                  <td>{a.name}</td>
                  <td className="num">{a.qty} {fmtUnit(a.unit)}</td>
                  <td className="num"><button className="secondary" onClick={() => p.setAdded(p.added.filter((x) => x.key !== a.key))}>Usuń</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {p.customs.length > 0 && (
        <div className="group">
          <div className="group-head"><strong>Własne (czekają na „Zastosuj zmiany”)</strong></div>
          <table>
            <tbody>
              {p.customs.map((c) => (
                <tr key={c.key}>
                  <td>{c.name}</td>
                  <td className="num">{c.qty} {fmtUnit(c.unit)}</td>
                  <td className="num">{pln(Number(c.qty.replace(",", ".")) * Number(c.unit_rate.replace(",", ".")))}</td>
                  <td className="num"><button className="secondary" onClick={() => p.setCustoms(p.customs.filter((x) => x.key !== c.key))}>Usuń</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <table>
        <tbody>
          {p.extra.map((l) => (
            <tr key={l.code + l.name}>
              <td>{l.name}{l.note && <div className="note">{l.note}</div>}</td>
              <td className="num">{pln(l.amount)}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {!p.locked && <AddPanel {...p} />}
    </div>
  );
}

function AddPanel(p: Props) {
  const [mode, setMode] = useState<"catalog" | "custom" | null>(null);
  return (
    <div className="addbar">
      <div className="row">
        <button className="secondary" onClick={() => setMode(mode === "catalog" ? null : "catalog")}>+ Pozycja z katalogu</button>
        <button className="secondary" onClick={() => setMode(mode === "custom" ? null : "custom")}>+ Pozycja własna</button>
      </div>
      {mode === "catalog" && <CatalogAdd {...p} done={() => setMode(null)} />}
      {mode === "custom" && <CustomAdd {...p} done={() => setMode(null)} />}
    </div>
  );
}

function CatalogAdd(p: Props & { done: () => void }) {
  const [q, setQ] = useState("");
  const [pick, setPick] = useState<CatalogItem | null>(null);
  const [qty, setQty] = useState("1");
  const hits = useMemo(() => {
    const t = q.trim().toLowerCase();
    if (!t) return [];
    return p.catalog.filter((i) => i.name.toLowerCase().includes(t) || i.code.toLowerCase().includes(t)).slice(0, 8);
  }, [q, p.catalog]);
  const err = pick ? qtyError(qty) : null;
  return (
    <div className="unmapped stack">
      <div>
        <label htmlFor="cat-search">Szukaj w katalogu (nazwa lub kod)</label>
        <input id="cat-search" value={pick ? pick.name : q} onChange={(e) => { setPick(null); setQ(e.target.value); }} placeholder="np. gładź, lampa, plytki_sciana" />
      </div>
      {!pick && hits.length > 0 && (
        <ul className="hits">
          {hits.map((h) => (
            <li key={h.code}><button className="linklike" onClick={() => setPick(h)}>{h.name} <span className="note">({h.code}, {fmtUnit(h.unit)})</span></button></li>
          ))}
        </ul>
      )}
      {!pick && q.trim() && hits.length === 0 && <p className="note">Brak wyników.</p>}
      {pick && (
        <div className="row">
          <div style={{ width: 140 }}>
            <label htmlFor="cat-qty">Ilość ({fmtUnit(pick.unit)})</label>
            <input id="cat-qty" inputMode="decimal" className={err ? "bad" : ""} value={qty} onChange={(e) => setQty(e.target.value)} />
          </div>
          <button
            disabled={!!err}
            onClick={() => {
              p.setAdded([...p.added, { key: crypto.randomUUID(), code: pick.code, name: pick.name, unit: pick.unit, qty }]);
              p.done();
            }}
          >Dodaj</button>
          {err && <span className="err small">{err}</span>}
        </div>
      )}
    </div>
  );
}

function CustomAdd(p: Props & { done: () => void }) {
  const [f, setF] = useState({ name: "", unit: "szt", qty: "1", unit_rate: "" });
  const errs = [
    f.name.trim() ? null : "Podaj nazwę.",
    qtyError(f.qty),
    rateError(f.unit_rate),
  ].filter(Boolean) as string[];
  return (
    <div className="unmapped stack">
      <div className="grid2">
        <div><label htmlFor="c-name">Nazwa</label><input id="c-name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></div>
        <div>
          <label htmlFor="c-unit">Jednostka</label>
          <select id="c-unit" value={f.unit} onChange={(e) => setF({ ...f, unit: e.target.value })}>
            {["szt", "m2", "mb", "kpl", "pkt"].map((u) => <option key={u} value={u}>{fmtUnit(u)}</option>)}
          </select>
        </div>
        <div><label htmlFor="c-qty">Ilość</label><input id="c-qty" inputMode="decimal" value={f.qty} onChange={(e) => setF({ ...f, qty: e.target.value })} /></div>
        <div><label htmlFor="c-rate">Cena jednostkowa (zł)</label><input id="c-rate" inputMode="decimal" value={f.unit_rate} onChange={(e) => setF({ ...f, unit_rate: e.target.value })} /></div>
      </div>
      <div className="row">
        <button
          disabled={errs.length > 0}
          onClick={() => {
            p.setCustoms([...p.customs, { key: crypto.randomUUID(), ...f, name: f.name.trim() }]);
            p.done();
          }}
        >Dodaj</button>
        {errs.length > 0 && f.unit_rate !== "" && <span className="err small">{errs[0]}</span>}
      </div>
    </div>
  );
}
