import "server-only";

/** Server-side calls to the FastAPI backend. The token stays on the server. */
const base = () => process.env.API_URL ?? "http://127.0.0.1:8100";

export async function backend<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${base()}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      ...(init?.headers ?? {}),
      Authorization: `Bearer ${process.env.API_TOKEN ?? ""}`,
    },
  });
  if (!res.ok) throw new Error(`API ${res.status} ${path}`);
  return (await res.json()) as T;
}
