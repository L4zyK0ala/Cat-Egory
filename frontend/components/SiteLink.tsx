import Link from "next/link";
import type { ComponentProps } from "react";

/** next/link without prefetching. Every page here is rendered per request, so a prefetch brings nothing ready, but it
 *  asks once for every link in view: 52 requests for one look at /categories. Three pages in ten seconds ran into the
 *  per-visitor limit at Cloudflare (measured on 2026-12-31). */
export default function SiteLink(props: ComponentProps<typeof Link>) {
  return <Link prefetch={false} {...props} />;
}
