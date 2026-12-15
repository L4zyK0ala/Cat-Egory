"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { call, getKey } from "@/lib/client";
import { useT } from "./LocaleProvider";

type Overview = {
  reviews_categories: number;
  reviews_threats: number;
  moderation_pending: number;
  usom_pending: number;
  abuse_drafts: number;
};

type NavItem = { href: string; en: string; tr: string; badge?: keyof Overview | "reviews_total" };

const OPS_LINKS: NavItem[] = [
  { href: "/admin", en: "Overview", tr: "Genel bakış" },
  { href: "/admin/reviews", en: "Review", tr: "İnceleme", badge: "reviews_total" },
  { href: "/admin/moderation", en: "Moderation", tr: "Moderasyon", badge: "moderation_pending" },
  { href: "/admin/threats", en: "Threats & USOM", tr: "Tehditler & USOM", badge: "usom_pending" },
  { href: "/admin/abuse", en: "Abuse", tr: "Abuse", badge: "abuse_drafts" },
];

const INSIGHT_LINKS: NavItem[] = [
  { href: "/admin/trends", en: "Trends", tr: "Yönelim" },
  { href: "/admin/outside-hosts", en: "Outside Hosts", tr: "Dış alan adları" },
  { href: "/admin/infographic", en: "Infographic", tr: "İnfografik" },
  { href: "/admin/yasmama", en: "Yaş Mama", tr: "Yaş Mama" },
  { href: "/admin/detector", en: "Laser Pointer", tr: "Lazer Pointer" },
];

/** One grouped navigation bar with live pending counts for every admin page (admin UI only). */
export default function AdminNav({ api }: { api?: string }) {
  const path = usePathname();
  const t = useT();
  const [counts, setCounts] = useState<Overview | null>(null);

  useEffect(() => {
    if (!api || !getKey()) return;
    let alive = true;
    call<Overview>(api, "/api/v1/admin/overview").then((r) => {
      if (alive && r.ok) setCounts(r.data);
    });
    return () => { alive = false; };
  }, [api, path]);

  function badgeValue(item: NavItem): { n: number; urgent: boolean } | null {
    if (!counts || !item.badge) return null;
    if (item.badge === "reviews_total") {
      const n = counts.reviews_categories + counts.reviews_threats;
      return n > 0 ? { n, urgent: counts.reviews_threats > 0 } : null;
    }
    const n = counts[item.badge];
    return n > 0 ? { n, urgent: item.badge === "usom_pending" } : null;
  }

  const renderLink = (item: NavItem) => {
    const b = badgeValue(item);
    return (
      <Link key={item.href} href={item.href} aria-current={path === item.href ? "page" : undefined}>
        <span>{t(item.en, item.tr)}</span>
        {b && <span className={`nav-count${b.urgent ? " urgent" : ""}`}>{b.n > 99 ? "99+" : b.n}</span>}
      </Link>
    );
  };

  return (
    <nav className="admin-nav" aria-label={t("Admin", "Yönetim")}>
      <div className="admin-nav-group">{OPS_LINKS.map(renderLink)}</div>
      <span className="admin-nav-sep" aria-hidden="true" />
      <div className="admin-nav-group">{INSIGHT_LINKS.map(renderLink)}</div>
    </nav>
  );
}
