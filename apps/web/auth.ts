import NextAuth from "next-auth";
import Credentials from "next-auth/providers/credentials";
import Google from "next-auth/providers/google";
import { isAllowed } from "@/lib/allowlist";
import { localModeEnabled, localUserEmail } from "@/lib/localmode";

export const devLoginEnabled =
  process.env.AUTH_DEV_LOGIN === "1" && process.env.NODE_ENV !== "production";

export const localMode = localModeEnabled(process.env);

export const { handlers, auth, signIn, signOut } = NextAuth({
  providers: [
    ...(localMode ? [] : [Google]),
    // One button, no password: the panel listens on 127.0.0.1 of the user's own PC (see lib/localmode.ts).
    ...(localMode
      ? [
          Credentials({
            id: "local",
            name: "Tryb lokalny",
            credentials: {},
            authorize: async () => {
              const email = localUserEmail(process.env.ALLOWED_EMAILS);
              return email ? { id: email, email } : null;
            },
          }),
        ]
      : []),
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
