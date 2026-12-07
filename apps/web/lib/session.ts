import "server-only";
import { redirect } from "next/navigation";
import { auth } from "@/auth";

/** Every page calls this first. No session, no page. */
export async function requireUser() {
  const session = await auth();
  if (!session?.user?.email) redirect("/login");
  return session.user;
}
