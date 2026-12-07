import TopBar from "@/components/TopBar";
import { backend } from "@/lib/api";
import { dateTime, pln, SOURCE_PL, STATUS_PL } from "@/lib/format";
import { requireUser } from "@/lib/session";
import type { OrderSummary } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function Home() {
  const user = await requireUser();
  const orders = await backend<OrderSummary[]>("/orders");
  return (
    <>
      <TopBar email={user.email!} />
      <main>
        <div className="row" style={{ justifyContent: "space-between", marginBottom: "1rem" }}>
          <h1 style={{ margin: 0 }}>Zlecenia</h1>
          <a className="btn" href="/orders/new">Nowa wycena</a>
        </div>
        <div className="card">
          {orders.length === 0 ? (
            <p className="note">Brak zleceń. Zacznij od „Nowa wycena”.</p>
          ) : (
            <table>
              <thead>
                <tr><th>Utworzono</th><th>Klient</th><th>Miejscowość</th><th>Rodzaj</th><th>Źródło</th><th>Status</th><th className="num">Wersja</th><th className="num">Suma</th><th /></tr>
              </thead>
              <tbody>
                {orders.map((o) => (
                  <tr key={o.id}>
                    <td>{dateTime(o.created_at)}</td>
                    <td>{o.client_first_name ?? "–"}</td>
                    <td>{o.place ?? "–"}</td>
                    <td>{o.job_type ?? "–"}</td>
                    <td>{SOURCE_PL[o.source] ?? o.source}</td>
                    <td><span className={`badge ${o.status}`}>{STATUS_PL[o.status] ?? o.status}</span></td>
                    <td className="num">{o.version ?? "–"}</td>
                    <td className="num">{o.total ? pln(o.total) : "–"}</td>
                    <td className="num"><a href={`/orders/${o.id}`}>Otwórz</a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </main>
    </>
  );
}
