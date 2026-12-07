import { parseAllowlist } from "./allowlist.ts";

/**
 * Local mode: the panel runs on one person's own PC and signs in without Google.
 * It needs BOTH `LOCAL_MODE=1` and an `AUTH_URL` on localhost. The server compose file never passes
 * `LOCAL_MODE` to the web container, so a stray value in the server `.env` cannot turn it on.
 */
export function localModeEnabled(env: Record<string, string | undefined>): boolean {
  if (env.LOCAL_MODE !== "1") return false;
  try {
    const host = new URL(env.AUTH_URL ?? "").hostname;
    return host === "localhost" || host === "127.0.0.1";
  } catch {
    return false;
  }
}

/** The one address local mode signs in: the first entry of ALLOWED_EMAILS. */
export function localUserEmail(raw: string | undefined): string | null {
  return parseAllowlist(raw)[0] ?? null;
}
