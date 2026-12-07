import { pln, qty } from "@/lib/format";
import type { Feedback, VersionInfo } from "@/lib/types";

const sign = (d: string) => (Number(d) > 0 ? `+${pln(d)}` : pln(d));

export default function HistoryTab({ versions, feedback }: { versions: VersionInfo[]; feedback: Feedback | null }) {
  return (
    <div className="stack">
      <div className="card">
        <h2>Historia wersji</h2>
        <table>
          <thead><tr><th>Wersja</th><th className="num">Suma</th><th className="num">Zmiana</th><th>Co się zmieniło</th></tr></thead>
          <tbody>
            {[...versions].reverse().map((v) => (
              <tr key={v.version}>
                <td>{v.version}</td>
                <td className="num">{pln(v.total)}</td>
                <td className={`num ${v.delta && Number(v.delta) > 0 ? "diff-up" : "diff-down"}`}>{v.delta ? sign(v.delta) : "–"}</td>
                <td>{v.summary.length ? <ul style={{ margin: 0, paddingLeft: "1.1rem" }}>{v.summary.map((s) => <li key={s}>{s}</li>)}</ul> : <span className="note">{v.delta === null ? "Szkic" : "Bez zmian w pozycjach"}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {feedback ? <FeedbackCard f={feedback} /> : <p className="note">Informacja zwrotna (szkic a zatwierdzona wycena) pojawi się po zatwierdzeniu.</p>}
    </div>
  );
}

function FeedbackCard({ f }: { f: Feedback }) {
  const nothing = !f.lines_added.length && !f.lines_removed.length && !f.lines_changed.length && !f.assumptions_off.length &&
    !f.conditional_changed.length && !f.message.edited && !f.profile && Number(f.total.delta) === 0;
  return (
    <div className="card stack">
      <h2>Informacja zwrotna: szkic (wersja {f.draft_version}) a zatwierdzona (wersja {f.approved_version})</h2>
      <p>Suma: {pln(f.total.draft)} → <strong>{pln(f.total.approved)}</strong> ({sign(f.total.delta)}). Zapisane jako prywatny przypadek ewaluacji.</p>
      {nothing && <p className="note">Zatwierdzono bez zmian względem szkicu.</p>}
      {f.lines_added.length > 0 && <Block title="Dodane pozycje">{f.lines_added.map((x) => <li key={x.code}>{x.name}: {qty(x.qty)} × {x.unit_rate ? pln(x.unit_rate) : "–"}</li>)}</Block>}
      {f.lines_removed.length > 0 && <Block title="Usunięte pozycje">{f.lines_removed.map((x) => <li key={x.code}>{x.name} ({pln(x.amount)})</li>)}</Block>}
      {f.lines_changed.length > 0 && (
        <Block title="Zmienione pozycje">
          {f.lines_changed.map((x) => (
            <li key={x.code}>
              {x.name}
              {x.qty && <> · ilość {qty(x.qty.from)} → {qty(x.qty.to)}</>}
              {x.unit_rate && <> · cena {x.unit_rate.from ? pln(x.unit_rate.from) : "–"} → {x.unit_rate.to ? pln(x.unit_rate.to) : "–"}{x.price_override ? " (cena ręczna)" : ""}</>}
            </li>
          ))}
        </Block>
      )}
      {f.conditional_changed.length > 0 && <Block title="Pozycje warunkowe">{f.conditional_changed.map((x) => <li key={x.code}>{x.code}: {x.included ? "włączona" : "wyłączona"}</li>)}</Block>}
      {f.assumptions_off.length > 0 && <Block title="Wyłączone założenia">{f.assumptions_off.map((x) => <li key={x}>{x}</li>)}</Block>}
      {f.profile && <p>Profil: {f.profile.draft} → {f.profile.approved}</p>}
      {f.negotiated_discount && <p>Rabat negocjowany: {pln(f.negotiated_discount)}</p>}
      <p>
        Wiadomość: {f.message.edited ? `poprawiona ręcznie (zmienione linie: ${f.message.lines_changed}, ${f.message.chars_before} → ${f.message.chars_after} znaków)` : "bez poprawek"}.
      </p>
    </div>
  );
}

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return <div><strong>{title}</strong><ul style={{ margin: ".25rem 0 0", paddingLeft: "1.1rem" }}>{children}</ul></div>;
}
