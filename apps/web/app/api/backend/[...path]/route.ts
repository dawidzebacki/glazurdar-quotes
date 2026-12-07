import { auth } from "@/auth";

/** Browser to FastAPI proxy. Needs a session, adds the shared token, passes bytes through. */
async function forward(req: Request, ctx: { params: Promise<{ path: string[] }> }) {
  const session = await auth();
  if (!session?.user?.email) return new Response("Brak dostępu", { status: 401 });
  const { path } = await ctx.params;
  const url = new URL(req.url);
  const target = `${process.env.API_URL ?? "http://127.0.0.1:8100"}/${path.join("/")}${url.search}`;
  const hasBody = !["GET", "HEAD"].includes(req.method);
  const res = await fetch(target, {
    method: req.method,
    headers: {
      Authorization: `Bearer ${process.env.API_TOKEN ?? ""}`,
      ...(hasBody ? { "Content-Type": req.headers.get("content-type") ?? "application/json" } : {}),
    },
    body: hasBody ? await req.text() : undefined,
    cache: "no-store",
  });
  const headers = new Headers();
  for (const h of ["content-type", "content-disposition"]) {
    const v = res.headers.get(h);
    if (v) headers.set(h, v);
  }
  return new Response(res.body, { status: res.status, headers });
}

export { forward as GET, forward as POST, forward as PUT };
