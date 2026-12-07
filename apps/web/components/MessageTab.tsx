"use client";

import { useCallback, useEffect, useState } from "react";
import type { MessageOut } from "@/lib/types";

export default function MessageTab({ orderId, locked, stale }: { orderId: string; locked: boolean; stale: boolean }) {
  const [msg, setMsg] = useState<MessageOut | null>(null);
  const [text, setText] = useState("");
  const [state, setState] = useState<"idle" | "saving" | "copied" | "error">("idle");
  const [bad, setBad] = useState<string[]>([]);

  const load = useCallback(async () => {
    const r = await fetch(`/api/backend/orders/${orderId}/message`, { cache: "no-store" });
    if (!r.ok) return setState("error");
    const m = (await r.json()) as MessageOut;
    setMsg(m);
    setText(m.text);
  }, [orderId]);
  useEffect(() => { void load(); }, [load]);

  // The server checks the amounts of whatever is in the box against the current quote.
  useEffect(() => {
    if (!msg) return;
    const t = setTimeout(async () => {
      const r = await fetch(`/api/backend/orders/${orderId}/message/check`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      if (r.ok) setBad(((await r.json()) as { amount_errors: string[] }).amount_errors);
    }, 300);
    return () => clearTimeout(t);
  }, [text, msg, orderId]);

  async function save(next: string | null) {
    setState("saving");
    const r = await fetch(`/api/backend/orders/${orderId}/message`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: next }),
    });
    if (!r.ok) return setState("error");
    const m = (await r.json()) as MessageOut;
    setMsg(m);
    setText(m.text);
    setState("idle");
  }

  async function copy() {
    await navigator.clipboard.writeText(text);
    setState("copied");
    setTimeout(() => setState("idle"), 1800);
  }

  if (state === "error" && !msg) return <p className="err">Nie udało się przygotować wiadomości.</p>;
  if (!msg) return <p className="note">Przygotowuję wiadomość…</p>;
  const dirty = text !== msg.text;
  // Characters of the whole text, and of the body without the assumptions block (the Fixly limit).
  return (
    <div className="stack">
      {stale && <p className="warn">Masz niezastosowane zmiany. Wiadomość dotyczy ostatnio zastosowanej wersji.</p>}
      {bad.length > 0 && (
        <p className="warn bad-amounts" role="alert">
          <strong>Kwoty w wiadomości nie zgadzają się z wyceną:</strong> {bad.join(", ")}. Popraw tekst albo użyj „Przywróć wygenerowaną”. Kopiowanie i zatwierdzenie są zablokowane.
        </p>
      )}
      {msg.warnings.map((w) => <p key={w} className="warn">{w}</p>)}
      <textarea className="msg" aria-label="Wiadomość Fixly" value={text} readOnly={locked} onChange={(e) => setText(e.target.value)} />
      <div className="row" style={{ justifyContent: "space-between" }}>
        <span className="note">
          {text.length} znaków łącznie · treść bez założeń: {msg.body_chars}
          {msg.edited && " · ręcznie poprawiona"}
        </span>
        <div className="row">
          {!locked && dirty && <button className="secondary" disabled={state === "saving"} onClick={() => save(text)}>Zapisz poprawki</button>}
          {!locked && (msg.edited || dirty || bad.length > 0) && <button className="secondary" onClick={() => save(null)}>Przywróć wygenerowaną</button>}
          <button disabled={bad.length > 0} onClick={copy}>{state === "copied" ? "Skopiowano" : "Kopiuj wiadomość"}</button>
          {locked && <a className="btn secondary" href={`/api/backend/orders/${orderId}/message.txt`}>Pobierz tekst</a>}
        </div>
      </div>
      {!locked && <p className="note">Poprawki zapisane przy zatwierdzeniu trafiają do informacji zwrotnej. Poprawki zostają po nowej wersji wyceny, ale kwoty w nich są sprawdzane.</p>}
    </div>
  );
}
