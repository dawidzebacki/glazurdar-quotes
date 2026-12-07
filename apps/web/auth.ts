import NextAuth from "next-auth";
import Credentials from "next-auth/providers/credentials";
import Google from "next-auth/providers/google";
import { isAllowed } from "@/lib/allowlist";

export const devLoginEnabled =
  process.env.AUTH_DEV_LOGIN === "1" && process.env.NODE_ENV !== "production";

export const { handlers, auth, signIn, signOut } = NextAuth({
  providers: [
    Google,
    ...(devLoginEnabled
      ? [
          Credentials({
            name: "Logowanie deweloperskie",
            credentials: { email: { label: "E-mail", type: "email" } },
            authorize: async (c) => {
              const email = String(c?.email ?? "").trim().toLowerCase();
              return isAllowed(email, process.env.ALLOWED_EMAILS) ? { id: email, email } : null;
            },
          }),
        ]
      : []),
  ],
  session: { strategy: "jwt", maxAge: 60 * 60 * 12 },
  pages: { signIn: "/login" },
  trustHost: true,
  callbacks: {
    // The allowlist is the only gate: an address that is not on it never gets a session.
    signIn: async ({ user, account, profile }) => {
      // Google must confirm the address, otherwise an unverified address could pass the list.
      if (account?.provider === "google" && profile?.email_verified !== true) return false;
      return isAllowed(user.email, process.env.ALLOWED_EMAILS);
    },
  },
});
