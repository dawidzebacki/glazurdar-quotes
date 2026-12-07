"use client";

import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import HistoryTab from "@/components/HistoryTab";
import MessageTab from "@/components/MessageTab";
import ScopeEditor from "@/components/ScopeEditor";
import {
  type Added, type Custom, type LineEdit, editErrors, lineEditsBody, normalize, qtyError, rateError,
} from "@/lib/edits";
import { CONFIDENCE_PL, dateTime, MATERIAL_PL, pln, SOURCE_PL, STATUS_PL } from "@/lib/format";
import type { Catalog, OrderView } from "@/lib/types";

type Resolution = {
  entry: string;
  action: "keep" | "assign" | "custom" | "reject";
  code?: string;
  qty?: string;
  basis?: string;
  name?: string;
  unit_rate?: string;
};
type Tab = "review" | "pdf" | "message" | "history";

const resolutionOk = (r: Resolution) =>
  r.action === "keep" || r.action === "reject" ||
  (r.action === "assign" && !!r.code && (r.basis ? true : !qtyError(r.qty))) ||
  (r.action === "custom" && !!r.name?.trim() && !qtyError(r.qty) && !rateError(r.unit_rate));

export default function ReviewPanel({ order, catalog, original }: { order: OrderView; catalog: Catalog; original: string | null }) {
  const router = useRouter();
  const q = order.quote;
  const locked = order.status !== "awaiting_review";
  const [tab, setTab] = useState<Tab>(locked && order.feedback ? "history" : "review");
  const [edits, setEdits] = useState<Record<string, LineEdit>>({});
  const [dropped, setDropped] = useState<string[]>([]);
  const [added, setAdded] = useState<Added[]>([]);
  const [customs, setCustoms] = useState<Custom[]>([]);
  const [off, setOff] = useState<string[]>(order.dropped_assumptions);
  const initialCond = !(q?.lines ?? []).some((l) => l.conditional && !l.included);
  const [profile, setProfile] = useState<"standard" | "premium">(q?.profile ?? "standard");
  const [conditional, setConditional] = useState(initialCond);
  const [greeting, setGreeting] = useState(order.document.greeting ?? "");
  const [timeline, setTimeline] = useState(order.document.timeline ?? "");
  const [res, setRes] = useState<Record<string, Resolution>>(
    Object.fromEntries(order.unmapped_items.map((e) => [e, { entry: e, action: "keep" as const }])),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showOrig, setShowOrig] = useState(false);

  const allLines = useMemo(() => order.groups.flatMap((g) => g.lines), [order.groups]);
  const lineBody = lineEditsBody(edits, allLines.map((l) => ({ code: l.code, qty: l.qty, unit_rate: l.unit_rate })));
  const sameSet = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));
  const pendingRes = Object.values(res).filter((r) => r.action !== "keep");
  const invalid = editErrors(edits).length > 0 || !Object.values(res).every(resolutionOk);
  const dirty =
    lineBody.length > 0 || dropped.length > 0 || added.length > 0 || customs.length > 0 ||
    !sameSet(off, order.dropped_assumptions) || profile !== q?.profile || conditional !== initialCond ||
    greeting !== (order.document.greeting ?? "") || timeline !== (order.document.timeline ?? "") ||
    pendingRes.length > 0 || editErrors(edits).length > 0;

  async function post(body: unknown) {
    setBusy(true);
    setError(null);
    const r = await fetch(`/api/backend/orders/${order.id}/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    setBusy(false);
    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      setError(typeof d.detail === "string" ? d.detail : "Nie udało się zapisać zmian.");
      return false;
    }
    router.refresh();
    return true;
  }

  const apply = () =>
    post({
      action: "edit",
      profile,
      include_conditional: conditional,
      drop_codes: dropped,
      line_edits: lineBody,
      add_items: added.map((a) => ({ code: a.code, qty: normalize(a.qty) })),
      custom_lines: customs.map((c) => ({ name: c.name, unit: c.unit, qty: normalize(c.qty), unit_rate: normalize(c.unit_rate) })),
      dropped_assumptions: off,
      unmapped: pendingRes.map((r) => ({ ...r, qty: r.qty ? normalize(r.qty) : undefined, unit_rate: r.unit_rate ? normalize(r.unit_rate) : undefined })),
      greeting,
      timeline,
    });
  const approve = async () => { if (await post({ action: "approve" })) setTab("history"); };

  const toggleDrop = (code: string) => setDropped((d) => (d.includes(code) ? d.filter((c) => c !== code) : [...d, code]));
  const setR = (e: string, patch: Partial<Resolution>) => setRes((m) => ({ ...m, [e]: { ...m[e], ...patch } }));

  if (!q) {
    return (
      <div className="card">
        <h1>{order.title}</h1>
        <p className="err">{STATUS_PL[order.status]}. Nie powstała wycena.</p>
        {order.extraction_issues.map((i) => <p key={i} className="note">{i}</p>)}
      </div>
    );
  }

  const prev = order.previous_total;
  const delta = prev ? Number(q.total) - Number(prev) : 0;

  return (
    <>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: "1rem" }}>
        <h1 style={{ margin: 0 }}>
          {order.title}
          <span className="sub">#{order.id}</span>{" "}
          <span className={`badge ${order.status}`}>{STATUS_PL[order.status]}</span>
        </h1>
        <span className="note">{SOURCE_PL[order.source]} · {dateTime(order.created_at)} · wersja {order.version}</span>
      </div>

      <div className="tabs" role="tablist">
        {([["review", "Przegląd"], ["pdf", "Podgląd PDF"], ["message", "Wiadomość Fixly"], ["history", `Historia (${order.versions.length})`]] as [Tab, string][]).map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "active" : ""} onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>

      <div className="layout">
        <div>
          {tab === "pdf" && (
            <div className="stack">
              {dirty && <p className="warn">Masz niezastosowane zmiany. Podgląd dotyczy ostatnio zastosowanej wersji.</p>}
              <iframe className="pdf" title="Podgląd PDF" src={`/api/backend/orders/${order.id}/pdf?inline=true`} />
              {locked && <a className="btn secondary" href={`/api/backend/orders/${order.id}/pdf`}>Pobierz PDF</a>}
            </div>
          )}
          {tab === "message" && <MessageTab orderId={order.id} locked={locked} stale={dirty} />}
          {tab === "history" && <HistoryTab versions={order.versions} feedback={order.feedback} />}

          {tab === "review" && (
            <>
              {order.open_questions.length > 0 && (
                <div className="card"><h2>Pytania otwarte</h2><ul>{order.open_questions.map((x) => <li key={x}>{x}</li>)}</ul></div>
              )}

              <ScopeEditor
                groups={order.groups} extra={order.extra_lines} locked={locked}
                edits={edits} setEdits={setEdits} dropped={dropped} toggleDrop={toggleDrop}
                added={added} setAdded={setAdded} customs={customs} setCustoms={setCustoms} catalog={catalog.items}
              />

              <div className="card">
                <h2>Założenia ({q.assumptions.length})</h2>
                {q.assumptions.length === 0 && off.length === 0 ? <p className="note">Brak.</p> : (
                  <table>
                    <thead><tr><th>W wycenie</th><th>Treść</th><th>Powód</th><th>Pewność</th></tr></thead>
                    <tbody>
                      {q.assumptions.map((a) => (
                        <tr key={a.code} className={off.includes(a.code) ? "off" : ""}>
                          <td><input type="checkbox" aria-label={`Założenie: ${a.code}`} disabled={locked} checked={!off.includes(a.code)}
                            onChange={(e) => setOff((o) => (e.target.checked ? o.filter((c) => c !== a.code) : [...o, a.code]))} /></td>
                          <td>{a.text}</td><td className="note">{a.reason}</td><td>{CONFIDENCE_PL[a.confidence]}</td>
                        </tr>
                      ))}
                      {off.filter((c) => !q.assumptions.some((a) => a.code === c)).map((c) => (
                        <tr key={c} className="off">
                          <td><input type="checkbox" disabled={locked} checked={false} onChange={() => setOff((o) => o.filter((x) => x !== c))} /></td>
                          <td colSpan={3}>{c} (wyłączone)</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>

              {order.unmapped_items.length > 0 && (
                <div className="card stack">
                  <h2>Pozycje bez dopasowania ({order.unmapped_items.length})</h2>
                  <p className="note">Model nie dopasował ich do katalogu. Przypisz pozycję, dodaj własną albo odrzuć. „Zostaw” niczego nie zmienia.</p>
                  {order.unmapped_items.map((e) => {
                    const r = res[e];
                    return (
                      <div key={e} className="unmapped stack">
                        <strong>{e}</strong>
                        <div className="grid2">
                          <div>
                            <label>Decyzja</label>
                            <select value={r.action} disabled={locked} onChange={(ev) => setR(e, { action: ev.target.value as Resolution["action"] })}>
                              <option value="keep">Zostaw</option>
                              <option value="reject">Odrzuć</option>
                              <option value="assign">Przypisz do pozycji katalogu</option>
                              <option value="custom">Własna pozycja</option>
                            </select>
                          </div>
                          {r.action === "assign" && (
                            <>
                              <div>
                                <label>Pozycja katalogu</label>
                                <select value={r.code ?? ""} onChange={(ev) => setR(e, { code: ev.target.value })}>
                                  <option value="">wybierz…</option>
                                  {catalog.items.map((i) => <option key={i.code} value={i.code}>{i.name} ({i.unit})</option>)}
                                </select>
                              </div>
                              <div>
                                <label>Podstawa ilości</label>
                                <select value={r.basis ?? ""} onChange={(ev) => setR(e, { basis: ev.target.value || undefined })}>
                                  <option value="">ilość ręcznie</option>
                                  {catalog.bases.map((b) => <option key={b} value={b}>{b}</option>)}
                                </select>
                              </div>
                              {!r.basis && <div><label>Ilość</label><input inputMode="decimal" value={r.qty ?? ""} onChange={(ev) => setR(e, { qty: ev.target.value })} /></div>}
                            </>
                          )}
                          {r.action === "custom" && (
                            <>
                              <div><label>Nazwa</label><input value={r.name ?? ""} onChange={(ev) => setR(e, { name: ev.target.value })} /></div>
                              <div><label>Ilość</label><input inputMode="decimal" value={r.qty ?? ""} onChange={(ev) => setR(e, { qty: ev.target.value })} /></div>
                              <div><label>Cena jednostkowa (zł)</label><input inputMode="decimal" value={r.unit_rate ?? ""} onChange={(ev) => setR(e, { unit_rate: ev.target.value })} /></div>
                            </>
                          )}
                        </div>
                        {!resolutionOk(r) && <p className="err small">Uzupełnij dane tej pozycji.</p>}
                      </div>
                    );
                  })}
                </div>
              )}

              {Object.entries(order.materials).some(([, v]) => Number(v) > 0) && (
                <div className="card">
                  <h2>Materiały (szacunek)</h2>
                  <table><tbody>
                    {Object.entries(order.materials).filter(([, v]) => Number(v) > 0).map(([k, v]) => (
                      <tr key={k}><td>{MATERIAL_PL[k] ?? k}</td><td className="num">{String(v)}</td></tr>
                    ))}
                  </tbody></table>
                </div>
              )}

              <div className="card">
                <h2>Oryginalne zapytanie</h2>
                <button className="secondary" onClick={() => setShowOrig((s) => !s)}>{showOrig ? "Ukryj" : "Pokaż"}</button>
                {showOrig && <pre className="orig">{original ?? "Usunięte po okresie przechowywania."}</pre>}
              </div>
            </>
          )}
        </div>

        <aside className="side">
          <div className="card">
            <div className="note">Suma (wersja {order.version})</div>
            {prev && Number(prev) !== Number(q.total) ? (
              <>
                <div className="note">{pln(prev)} →</div>
                <div className="total">{pln(q.total)}</div>
                <div className={delta > 0 ? "diff-up" : "diff-down"}>{delta > 0 ? "+" : ""}{pln(delta)}</div>
              </>
            ) : <div className="total">{pln(q.total)}</div>}
            {q.variants.map((v) => (
              <p key={v.recommended} className="note">Tańszy wariant: {v.cheaper_total ? pln(v.cheaper_total) : ""}</p>
            ))}
            {dirty && !locked && <p className="warn small">Niezastosowane zmiany: suma nie jest jeszcze przeliczona.</p>}
          </div>

          <div className="card stack">
            <h2>Ustawienia wyceny</h2>
            {order.profile_proposal && (
              <p className="note">Propozycja modelu (wewnętrzna): {order.profile_proposal.profile}. {order.profile_proposal.reason}</p>
            )}
            <div>
              <label>Profil (wewnętrzny, nie pokazujemy klientowi)</label>
              <select value={profile} disabled={locked} onChange={(e) => setProfile(e.target.value as "standard" | "premium")}>
                <option value="standard">standard</option>
                <option value="premium">premium</option>
              </select>
            </div>
            <label className="row" style={{ gap: ".4rem" }}>
              <input type="checkbox" checked={conditional} disabled={locked} onChange={(e) => setConditional(e.target.checked)} />
              Uwzględnij pozycje warunkowe
            </label>
            <div><label>Powitanie (opcjonalnie)</label><input value={greeting} disabled={locked} onChange={(e) => setGreeting(e.target.value)} placeholder="np. Dzień dobry Pani Anno," /></div>
            <div><label>Termin (opcjonalnie)</label><input value={timeline} disabled={locked} onChange={(e) => setTimeline(e.target.value)} placeholder="Podaj własne zdanie o terminie" /></div>
          </div>

          {error && <p className="err">{error}</p>}
          {!locked && (
            <div className="stack">
              <button style={{ width: "100%" }} disabled={busy || !dirty || invalid} onClick={apply}>Zastosuj zmiany</button>
              <button className="secondary" style={{ width: "100%" }} disabled={busy || dirty || order.message_blocked} onClick={approve}>Zatwierdź wersję {order.version}</button>
              {dirty && <p className="note">Najpierw zastosuj zmiany.</p>}
              {order.message_blocked && (
                <p className="warn small" role="alert">
                  Kwoty w wiadomości nie zgadzają się z wyceną ({order.message_amount_errors.join(", ")}).{" "}
                  <button className="linklike inlinebtn" onClick={() => setTab("message")}>Popraw wiadomość</button>
                </p>
              )}
              {invalid && <p className="err small">Popraw zaznaczone pola.</p>}
            </div>
          )}
          {locked && order.status === "approved" && (
            <div className="stack">
              <p className="note">Zlecenie jest zatwierdzone.</p>
              <a className="btn" style={{ textAlign: "center" }} href={`/api/backend/orders/${order.id}/pdf`}>Pobierz PDF</a>
              <a className="btn secondary" style={{ textAlign: "center" }} href={`/api/backend/orders/${order.id}/message.txt`}>Pobierz tekst wiadomości</a>
            </div>
          )}
        </aside>
      </div>
    </>
  );
}
