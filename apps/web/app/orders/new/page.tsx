import TopBar from "@/components/TopBar";
import NewOrderForm from "@/components/NewOrderForm";
import { requireUser } from "@/lib/session";

export default async function NewOrderPage() {
  const user = await requireUser();
  return (
    <>
      <TopBar email={user.email!} />
      <main style={{ maxWidth: 820 }}>
        <h1>Nowa wycena</h1>
        <NewOrderForm />
      </main>
    </>
  );
}
