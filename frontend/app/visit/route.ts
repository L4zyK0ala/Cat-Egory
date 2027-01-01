import { countVisit } from "@/lib/api";

export const dynamic = "force-dynamic";

/** components/VisitCount.tsx calls this once per opened page. The API keeps daily totals and never learns which page it
 *  was, only whether it was the page of a domain. */
export async function POST(request: Request) {
  const visitor = request.headers.get("cf-connecting-ip");
  if (visitor && request.headers.get("sec-fetch-site") === "same-origin") {
    await countVisit(visitor, request.headers.get("user-agent") ?? "", new URL(request.url).searchParams.get("lookup") === "1");
  }
  return new Response(null, { status: 204, headers: { "Cache-Control": "no-store" } });
}
