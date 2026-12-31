"use client";
import Link from "@/components/SiteLink";
import { usePathname } from "next/navigation";

function isActive(href: string, path: string): boolean {
  return href === "/" ? path === "/" : path === href || path.startsWith(`${href}/`);
}

/** Desktop main navigation with active-page highlight (aria-current="page"). */
export default function MainNav({ links, label }: { links: { href: string; label: string }[]; label: string }) {
  const path = usePathname();
  return (
    <nav className="main-nav" aria-label={label}>
      {links.map((l) => (
        <Link key={l.href} href={l.href} aria-current={isActive(l.href, path) ? "page" : undefined}>
          {l.label}
        </Link>
      ))}
    </nav>
  );
}
