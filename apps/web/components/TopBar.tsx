import { signOut } from "@/auth";

export default function TopBar({ email }: { email: string }) {
  return (
    <header className="top">
      <a className="brand" href="/">Glazur-Dar · wyceny</a>
      <a href="/">Zlecenia</a>
      <a href="/orders/new">Nowa wycena</a>
      <div className="who">
        <span>{email}</span>
        <form
          action={async () => {
            "use server";
            await signOut({ redirectTo: "/login" });
          }}
        >
          <button className="secondary" type="submit">Wyloguj</button>
        </form>
      </div>
    </header>
  );
}
