import { redirect } from "next/navigation";
import { auth, devLoginEnabled, localMode, signIn } from "@/auth";

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const session = await auth();
  if (session?.user?.email) redirect("/");
  const { error } = await searchParams;
  return (
    <main style={{ maxWidth: 420, marginTop: "12vh" }}>
      <div className="card stack">
        <h1>Glazur-Dar · wyceny</h1>
        <p className="note">
          {localMode
            ? "Panel działa na tym komputerze. Kliknij, żeby wejść."
            : "Panel jest prywatny. Zaloguj się kontem Google, które jest na liście dostępu."}
        </p>
        {error && <p className="err">Logowanie nie powiodło się. Ten adres nie ma dostępu.</p>}
        {localMode ? (
          <form
            action={async () => {
              "use server";
              await signIn("local", { redirectTo: "/" });
            }}
          >
            <button type="submit">Wejdź do panelu</button>
          </form>
        ) : (
          <form
            action={async () => {
              "use server";
              await signIn("google", { redirectTo: "/" });
            }}
          >
            <button type="submit">Zaloguj przez Google</button>
          </form>
        )}
        {devLoginEnabled && (
          <form
            className="stack"
            action={async (data: FormData) => {
              "use server";
              await signIn("credentials", { email: String(data.get("email") ?? ""), redirectTo: "/" });
            }}
          >
            <p className="note">Logowanie deweloperskie (tylko lokalnie, wyłączone na serwerze).</p>
            <input name="email" type="email" placeholder="adres z listy dostępu" required />
            <button className="secondary" type="submit">Zaloguj lokalnie</button>
          </form>
        )}
      </div>
    </main>
  );
}
