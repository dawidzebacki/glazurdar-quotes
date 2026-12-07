import { notFound } from "next/navigation";
import ReviewPanel from "@/components/ReviewPanel";
import TopBar from "@/components/TopBar";
import { backend } from "@/lib/api";
import { requireUser } from "@/lib/session";
import type { Catalog, OrderView } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function OrderPage({ params }: { params: Promise<{ id: string }> }) {
  const user = await requireUser();
  const { id } = await params;
  let order: OrderView;
  try {
    order = await backend<OrderView>(`/orders/${id}`);
  } catch {
    notFound();
  }
  const [catalog, original] = await Promise.all([
    backend<Catalog>("/catalog"),
    backend<{ text: string | null }>(`/orders/${id}/original`),
  ]);
  return (
    <>
      <TopBar email={user.email!} />
      <main>
        {/* The key resets the local edit state whenever a new version arrives. */}
        <ReviewPanel key={`${order.version}-${order.status}`} order={order} catalog={catalog} original={original.text} />
      </main>
    </>
  );
}
