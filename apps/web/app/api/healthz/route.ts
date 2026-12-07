/** Open health check for Caddy, Docker and the host cron. Shows nothing but up or degraded. */
export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const r = await fetch(`${process.env.API_URL ?? "http://127.0.0.1:8100"}/health`, {
      cache: "no-store",
      signal: AbortSignal.timeout(4000),
    });
    if (r.ok) return Response.json({ status: "ok" });
  } catch {
    /* fall through */
  }
  return Response.json({ status: "degraded" }, { status: 503 });
}
