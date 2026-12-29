"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ADMIN_CHANGED, call } from "@/lib/client";
import { intl } from "@/lib/i18n";
import { fold } from "./CategoryCombo";
import { AdminGate, type Me } from "./KeyGate";
import LanguageSwitch from "./LanguageSwitch";
import { useLocale, useT } from "./LocaleProvider";

type Counts = { reviews_categories: number; reviews_threats: number; moderation_pending: number; usom_pending: number;
  abuse_drafts: number; mobile_waiting: number };
type Item = { href: string; en: string; tr: string; icon: string; count?: (c: Counts) => number; urgent?: (c: Counts) => boolean;
  short?: [string, string]; words?: string };

// 24×24 line icons, drawn with currentColor
const ICONS = {
  home: "M4 11.5 12 5l8 6.5M6.5 10v9h11v-9M10 19v-5h4v5",
  review: "M4 5h16v11H9l-5 4zM8.5 10.5l2.5 2.5 4.5-4.5",
  people: "M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6M3.5 19c.4-3.3 2.6-5 5.5-5s5.1 1.7 5.5 5M16 5.5a3 3 0 0 1 0 5.3M17 14.3c2 .5 3.2 2.1 3.5 4.7",
  shield: "M12 4l7 2.5v5c0 4.2-2.7 7.2-7 8.5-4.3-1.3-7-4.3-7-8.5v-5zM12 9v3.5M12 15.5v.01",
  mail: "M4 6h16v12H4zM4 7l8 6 8-6",
  phone: "M8 3h8a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1M11 18h2",
  trend: "M4 18h16M5 15l4-5 4 3 6-7M15 6h4v4",
  hosts: "M12 7a2 2 0 1 0 0-4 2 2 0 0 0 0 4M5 21a2 2 0 1 0 0-4 2 2 0 0 0 0 4M19 21a2 2 0 1 0 0-4 2 2 0 0 0 0 4M12 7v5M12 12l-6 5M12 12l6 5",
  chart: "M5 4h14v16H5zM9 16v-3M12 16V9M15 16v-5",
  bowl: "M4 12h16l-2 6H6zM8 9c0-1.5 1-1.5 1-3M12 9c0-1.5 1-1.5 1-3M16 9c0-1.5 1-1.5 1-3",
  laser: "M4 20l7-7M11 13l2-2M15 4v3M20 9h-3M18.5 5.5l-2 2M12.5 5.5l1 1.5M18.5 11.5l-1.5-1",
  menu: "M4 7h16M4 12h16M4 17h16",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14M16 16l4.5 4.5",
};

const WORK: Item[] = [
  { href: "/admin", en: "Overview", tr: "Genel bakış", icon: ICONS.home, short: ["Overview", "Genel"], words: "scan queue tarama kuyrugu ekle add" },
  { href: "/admin/reviews", en: "Review", tr: "İnceleme", icon: ICONS.review, count: (c) => c.reviews_categories + c.reviews_threats,
    urgent: (c) => c.reviews_threats > 0, words: "kategori category tehdit threat" },
  { href: "/admin/moderation", en: "Moderation", tr: "Moderasyon", icon: ICONS.people, count: (c) => c.moderation_pending,
    words: "topluluk community" },
  { href: "/admin/threats", en: "Threats", tr: "Tehditler", icon: ICONS.shield, count: (c) => c.usom_pending, urgent: () => true, words: "usom kampanya campaign" },
  { href: "/admin/abuse", en: "Abuse reports", tr: "Kötüye kullanım", icon: ICONS.mail, count: (c) => c.abuse_drafts, words: "rdap registrar" },
  { href: "/admin/mobile", en: "Mobile threats", tr: "Mobil tehditler", icon: ICONS.phone, count: (c) => c.mobile_waiting, urgent: () => true, words: "iphone ios android exploit kit apk telefon" },
];
const MEASURE: Item[] = [
  { href: "/admin/outside-hosts", en: "Outside hosts", tr: "Dış alan adları", icon: ICONS.hosts, words: "reklam izleyici ads trackers denetim audit" },
  { href: "/admin/trends", en: "Trends", tr: "Yönelim", icon: ICONS.trend, words: "ziyaretci visitor" },
  { href: "/admin/detector", en: "Laser Pointer", tr: "Lazer Pointer", icon: ICONS.laser, words: "dedektor detector" },
  { href: "/admin/yasmama", en: "Yaş Mama", tr: "Yaş Mama", icon: ICONS.bowl, words: "model siniflandirici classifier" },
  { href: "/admin/infographic", en: "Infographic", tr: "İnfografik", icon: ICONS.chart, words: "linkedin kart card" },
];
const TABS = WORK.slice(0, 4);  // the phone's bottom bar; the rest is behind "Menu"
const DOMAIN = /^(?=.{4,253}$)([a-z0-9_]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]$/;

function Icon({ d }: { d: string }) {
  return <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
              strokeLinecap="round" strokeLinejoin="round"><path d={d} /></svg>;
}

/** Ctrl/⌘ K: go to a page, open a domain's page or have it scanned, without leaving the keyboard. */
function Palette({ api, canAdd, onClose }: { api: string; canAdd: boolean; onClose: () => void }) {
  const t = useT();
  const router = useRouter();
  const box = useRef<HTMLDialogElement>(null);
  const [q, setQ] = useState("");
  const [at, setAt] = useState(0);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => { box.current?.showModal(); }, []);

  type Entry = { id: string; label: string; hint: string; icon: string; run: () => void };
  const typed = fold(q).trim();
  // a pasted address counts as its host
  const host = q.trim().toLowerCase().replace(/^[a-z]+:\/\//, "").replace(/[/?#:].*$/, "").replace(/\[\.\]/g, ".");
  const scan = async () => {
    const r = await call<{ created: number; scans_queued: number }>(api, "/api/v1/admin/domains",
      { method: "POST", body: JSON.stringify({ domains: [host] }) });
    setMsg(!r.ok ? { ok: false, text: `${r.message} (${r.code})` }
      : { ok: true, text: r.data.scans_queued ? t(`${host}: scan queued`, `${host}: tarama kuyruğa alındı`)
          : t(`${host} is already in the database; no new scan was queued`, `${host} zaten kayıtlı; yeni tarama açılmadı`) });
  };
  const go = (href: string) => { onClose(); router.push(href); };
  const entries: Entry[] = [
    ...(DOMAIN.test(host) ? [
      { id: "open", label: host, hint: t("Open the domain page", "Alan adı sayfasını aç"), icon: ICONS.search, run: () => go(`/domain/${encodeURIComponent(host)}`) },
      ...(canAdd ? [{ id: "scan", label: host, hint: t("Add and scan", "Ekle ve tara"), icon: ICONS.laser, run: () => void scan() }] : []),
    ] : []),
    ...[...WORK, ...MEASURE].filter((i) => !typed || fold(`${i.en} ${i.tr} ${i.words ?? ""}`).includes(typed))
      .map((i) => ({ id: i.href, label: t(i.en, i.tr), hint: t("Page", "Sayfa"), icon: i.icon, run: () => go(i.href) })),
  ];
  const active = Math.min(at, entries.length - 1);
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setAt(Math.min(active + 1, entries.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setAt(Math.max(active - 1, 0)); }
    else if (e.key === "Enter") { e.preventDefault(); entries[active]?.run(); }
  };
  return (
    <dialog ref={box} className="palette" aria-label={t("Go to", "Git")} onClose={onClose}
            onClick={(e) => { if (e.target === box.current) onClose(); }}>
      <div className="palette-in">
        <input autoFocus type="text" role="combobox" aria-expanded="true" aria-controls="palette-list" autoComplete="off" spellCheck={false}
               aria-activedescendant={entries[active] ? `palette-${active}` : undefined}
               placeholder={t("Page name or domain…", "Sayfa adı ya da alan adı…")} value={q} onKeyDown={onKey}
               onChange={(e) => { setQ(e.target.value); setAt(0); setMsg(null); }} />
        {msg && <div className={`notice ${msg.ok ? "ok" : "error"}`} role="status">{msg.text}</div>}
        <ul id="palette-list" role="listbox">
          {entries.map((e, i) => (
            <li key={e.id} id={`palette-${i}`} role="option" aria-selected={i === active} onMouseMove={() => setAt(i)} onClick={e.run}>
              <Icon d={e.icon} /><span className={e.id === "open" || e.id === "scan" ? "mono" : ""}>{e.label}</span><span className="muted">{e.hint}</span>
            </li>))}
          {entries.length === 0 && <li className="muted none">{t("Nothing found. Type a page name or a full domain.", "Bulunamadı. Sayfa adı ya da tam bir alan adı yazın.")}</li>}
        </ul>
      </div>
    </dialog>
  );
}

/** The admin panel's frame (admin UI only): a sidebar on wide screens, a bottom bar on phones, live counts of the work
 *  that waits on both. The sign-in happens here once, not on every page. */
function Frame({ api, me, signOut, children }: { api: string; me: Me; signOut: () => void; children: React.ReactNode }) {
  const path = usePathname();
  const t = useT();
  const locale = useLocale();
  const [counts, setCounts] = useState<Counts | null>(null);
  const [menu, setMenu] = useState(false);
  const [palette, setPalette] = useState(false);
  const sheet = useRef<HTMLDialogElement>(null);
  const number = useMemo(() => new Intl.NumberFormat(intl(locale)), [locale]);

  const load = useCallback(async () => {
    const r = await call<Counts>(api, "/api/v1/admin/overview");
    if (r.ok) setCounts(r.data);
  }, [api]);
  useEffect(() => { void load(); setMenu(false); }, [load, path]);
  // after a decision anywhere in the panel (lib/client.ts), and once a minute while the tab is looked at
  useEffect(() => {
    let timer = 0;
    const changed = () => { window.clearTimeout(timer); timer = window.setTimeout(() => void load(), 4000); };
    const every = window.setInterval(() => { if (!document.hidden) void load(); }, 60_000);
    window.addEventListener(ADMIN_CHANGED, changed);
    return () => { window.clearTimeout(timer); window.clearInterval(every); window.removeEventListener(ADMIN_CHANGED, changed); };
  }, [load]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "k") { e.preventDefault(); setMenu(false); setPalette((v) => !v); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => { if (menu) sheet.current?.showModal(); else sheet.current?.close(); }, [menu]);

  const link = (i: Item, short = false) => {
    const n = counts && i.count ? i.count(counts) : 0;
    const urgent = n > 0 && !!counts && !!i.urgent?.(counts);
    return (
      <Link key={i.href} href={i.href} aria-current={path === i.href ? "page" : undefined}>
        <Icon d={i.icon} /><span>{short && i.short ? t(...i.short) : t(i.en, i.tr)}</span>
        {n > 0 && <b className={`nav-count${urgent ? " urgent" : ""}`}>{short && n > 99 ? "99+" : number.format(n)}</b>}
      </Link>);
  };
  const find = (
    <button type="button" className="admin-find secondary" aria-label={t("Find a page or domain", "Sayfa ya da alan adı bul")} onClick={() => { setMenu(false); setPalette(true); }}>
      <Icon d={ICONS.search} /><span>{t("Page or domain", "Sayfa, alan adı")}</span><kbd>Ctrl K</kbd>
    </button>);
  const user = (
    <div className="admin-user">
      <span className="muted">{me.role} · #{me.user_id}</span>
      <button type="button" className="secondary btn-sm" onClick={signOut}>{t("Sign out", "Çıkış")}</button>
    </div>);
  const beyond = !TABS.some((i) => i.href === path);
  return (
    <div className="admin-shell">
      <aside className="admin-side">
        {find}
        <nav aria-label={t("Admin", "Yönetim")}>
          <h2>{t("Work", "İşler")}</h2>{WORK.map((i) => link(i))}
          <h2>{t("Measurement", "Ölçüm")}</h2>{MEASURE.map((i) => link(i))}
        </nav>
        {user}
      </aside>
      <div className="admin-main">{children}</div>
      <nav className="admin-tabs" aria-label={t("Admin", "Yönetim")}>
        {TABS.map((i) => link(i, true))}
        <button type="button" className="menu-button" aria-expanded={menu} data-current={beyond || undefined} onClick={() => setMenu(true)}>
          <Icon d={ICONS.menu} /><span>{t("Menu", "Menü")}</span></button>
      </nav>
      <dialog ref={sheet} className="admin-sheet" aria-label={t("Menu", "Menü")} onClose={() => setMenu(false)}
              onClick={(e) => { if (e.target === sheet.current || (e.target as HTMLElement).closest("a")) setMenu(false); }}>
        <div className="admin-sheet-in">
          {find}
          <nav aria-label={t("More pages", "Diğer sayfalar")}>{WORK.slice(4).map((i) => link(i))}{MEASURE.map((i) => link(i))}</nav>
          <div className="menu-lang"><span>{t("Language", "Dil")}</span><LanguageSwitch long /></div>
          {user}
        </div>
      </dialog>
      {palette && <Palette api={api} canAdd={me.scopes.includes("domains:write")} onClose={() => setPalette(false)} />}
    </div>
  );
}

export default function AdminShell({ api, children }: { api: string; children: React.ReactNode }) {
  return <AdminGate api={api}>{(me, signOut) => <Frame api={api} me={me} signOut={signOut}>{children}</Frame>}</AdminGate>;
}
