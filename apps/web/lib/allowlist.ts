/** Parses the ALLOWED_EMAILS env var: comma separated, spaces trimmed, case-insensitive, empty entries dropped. */
export function parseAllowlist(raw: string | undefined): string[] {
  return (raw ?? "")
    .split(",")
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean);
}

export function isAllowed(email: string | null | undefined, raw: string | undefined): boolean {
  const e = (email ?? "").trim().toLowerCase();
  return e !== "" && parseAllowlist(raw).includes(e);
}
