"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

export default function NewOrderForm() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");
  const [touched, setTouched] = useState(false);
  const [guessed, setGuessed] = useState(false);
  const [elapsed, setElapsed] = useState(0);

  // The server answers once, when the draft is ready, so there is no real percentage to show.
  // The bar is honest about that: it moves, and the clock shows that the work is still going.
  useEffect(() => {
    if (!busy) { setElapsed(0); return; }
    const t0 = Date.now();
    const id = setInterval(() => setElapsed(Math.floor((Date.now() - t0) / 1000)), 500);
    return () => clearInterval(id);
  }, [busy]);
  const stage = elapsed < 5 ? "Anonimizuję i czytam zapytanie" : elapsed < 40 ? "Model wyciąga zakres prac" : "Liczę wycenę i składam szkic";

  // The name is found on the server by local rules, nothing goes to a model. The user can edit it.
  async function detect(text: string) {
    if (touched || text.trim().length < 10) return;
    const r = await fetch("/api/backend/detect-client", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    if (!r.ok) return;
    const d = (await r.json()) as { first_name: string | null; last_name: string | null };
    if (d.first_name) {
      setFirst(d.first_name);
      setLast(d.last_name ?? "");
      setGuessed(true);
    }
  }

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const val = (k: string) => String(f.get(k) ?? "").trim() || null;
    setBusy(true);
    setError(null);
    const res = await fetch("/api/backend/orders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: String(f.get("text") ?? ""),
        source: String(f.get("source")),
        client: { first_name: val("first_name"), last_name: val("last_name"), city: val("city"), district: val("district") },
      }),
    });
    if (!res.ok) {
      setBusy(false);
      setError(res.status === 422 ? "Zapytanie jest za krótkie albo ma niepoprawne dane." : "Nie udało się przygotować szkicu.");
      return;
    }
    const order = (await res.json()) as { id: string };
    router.push(`/orders/${order.id}`);
  }

  return (
    <form className="stack" onSubmit={submit}>
      <div className="card stack">
        <div>
          <label htmlFor="text">Treść zapytania</label>
          <textarea id="text" name="text" required minLength={10} style={{ minHeight: "14rem" }} placeholder="Wklej zapytanie klienta" onBlur={(e) => void detect(e.target.value)} />
          <p className="note">Tekst jest anonimizowany przed wysłaniem do modelu. Oryginał zostaje zaszyfrowany w bazie.</p>
        </div>
        <div className="grid2">
          <div>
            <label htmlFor="source">Źródło</label>
            <select id="source" name="source" defaultValue="fixly">
              <option value="fixly">Fixly</option>
              <option value="email">E-mail</option>
              <option value="phone">Telefon</option>
              <option value="other">Inne</option>
            </select>
          </div>
        </div>
      </div>
      <div className="card stack">
        <h2>Dane klienta</h2>
        <p className="note">Trafiają tylko do dokumentów (powitanie, nagłówek PDF). Nie są wysyłane do modelu.</p>
        <div className="grid2">
          <div>
            <label htmlFor="first_name">Imię</label>
            <input id="first_name" name="first_name" value={first} onChange={(e) => { setFirst(e.target.value); setTouched(true); }} />
            {guessed && !touched && <span className="note">Znalezione w treści zapytania. Sprawdź i popraw.</span>}
          </div>
          <div><label htmlFor="last_name">Nazwisko</label><input id="last_name" name="last_name" value={last} onChange={(e) => { setLast(e.target.value); setTouched(true); }} /></div>
          <div><label htmlFor="city">Miejscowość</label><input id="city" name="city" /></div>
          <div><label htmlFor="district">Dzielnica</label><input id="district" name="district" /></div>
        </div>
      </div>
      {error && <p className="err">{error}</p>}
      <div className="row">
        <button type="submit" disabled={busy}>{busy ? "Przygotowuję szkic…" : "Przygotuj szkic"}</button>
      </div>
      {busy && (
        <div role="status" aria-live="polite" className="progress-wrap">
          <div className="progress"><div className="progress-bar" /></div>
          <span className="note">{stage}… {elapsed} s. Model lokalny może potrzebować kilku minut, nie zamykaj karty.</span>
        </div>
      )}
    </form>
  );
}
