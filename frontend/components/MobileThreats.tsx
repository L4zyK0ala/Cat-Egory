"use client";
import Link from "@/components/SiteLink";
import { useCallback, useEffect, useRef, useState } from "react";
import { call, postConfirmed } from "@/lib/client";
import { intl } from "@/lib/i18n";
import { Stat } from "./Charts";
import KeyGate from "./KeyGate";
import { useLocale, useT } from "./LocaleProvider";

type SiteStatus = "open" | "notified" | "false_alarm";
type Site = { domain: string; status: SiteStatus; first_seen: string; last_seen: string; gone_at: string | null; notice: string;
  usom: "queued" | "sent" | "failed" | null; usom_at: string | null; warned_at: string | null; may_warn_at: string | null;
  subject: string; owner_mail: "queued" | "sent" | "failed" | null; owner_mail_to: string | null; owner_mail_at: string | null;
  traces: { trace: string; family: string | null; detail: string | null; source: string | null }[] };
type Spreading = { id: number; name: string; gained: number; sites: number; examples: string[]; corroborated: string | null;
  status: "open" | "attacker" | "harmless"; first_seen: string };
type Listed = { domain: string; danger: "fake-app" | "exploit-delivery"; family: string | null; first_seen: string; last_seen: string };
type Letter = { ready: boolean; sender: string | null; reply_to: string | null; recipient: string; domains: string[]; subject: string; body: string };
type Mail = { id: number; status: "queued" | "sent" | "failed"; recipient: string; error?: string | null };
type Report = { feed: string; title: string; url: string; published_at: string; family: string | null; platforms: string[]; learned: number; refused: number };
type Data = { letter: Letter; reports: Report[]; reports_waiting: number; published: boolean; traces_known: number; counts: Record<"waiting" | "live" | "cleaned" | "spreading" | "listed", number>;
  sites: Site[]; spreading: Spreading[]; listed: Listed[] };

/** Hand a mail to the worker and wait up to a minute for what became of it. */
async function sendMail(api: string, path: string, body: Record<string, unknown>, t: ReturnType<typeof useT>): Promise<{ ok: boolean; accepted: boolean; text: string }> {
  const r = await call<Mail>(api, path, { method: "POST", body: JSON.stringify(body) });
  if (!r.ok) return { ok: false, accepted: false, text: `${r.message} (${r.code})` };
  let mail = r.data;
  for (let i = 0; i < 30 && mail.status === "queued"; i++) {
    await new Promise((ok) => setTimeout(ok, 2000));
    const s = await call<Mail>(api, `/api/v1/admin/threats/usom/mails/${mail.id}`);
    if (s.ok) mail = s.data;
  }
  return { ok: mail.status !== "failed", accepted: true, text: mail.status === "sent" ? t(`Sent to ${mail.recipient}.`, `${mail.recipient} adresine gönderildi.`)
    : mail.status === "failed" ? t(`Not sent: ${mail.error}`, `Gönderilemedi: ${mail.error}`) : t("Still being sent.", "Gönderim sürüyor.") };
}

/** The notice to the owner of one site: type the address the site publishes, read the text, send. */
function OwnerMail({ api, s, letter, onDone }: { api: string; s: Site; letter: Letter; onDone: (ok: boolean, text: string) => void }) {
  const t = useT();
  const [to, setTo] = useState("");
  const [open, setOpen] = useState(false);
  const [subject, setSubject] = useState(s.subject);
  const [body, setBody] = useState(s.notice);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function send() {
    if (!window.confirm(t(`Send this mail about ${s.domain} to ${to.trim()}?`, `${s.domain} hakkındaki bu posta ${to.trim()} adresine gönderilsin mi?`))) return;
    setBusy(true); setError("");
    const r = await sendMail(api, "/api/v1/admin/mobile/sites/mail", { domain: s.domain, recipient: to.trim(), subject, body }, t);
    setBusy(false);
    if (r.accepted) onDone(r.ok, `${s.domain}: ${r.text}`); else setError(r.text);
  }
  return (
    <form className="stack" onSubmit={(e) => { e.preventDefault(); if (open) void send(); else setOpen(true); }}>
      <div className="row owner-mail">
        <label htmlFor={`to-${s.domain}`}>{t("Owner's e-mail", "Site sahibinin e-postası")}</label>
        <input id={`to-${s.domain}`} type="email" required maxLength={254} value={to} disabled={busy} onChange={(e) => setTo(e.target.value)} placeholder={`info@${s.domain}`} autoComplete="off" />
        {open ? <button type="button" className="secondary btn-sm" onClick={() => setOpen(false)}>{t("Close", "Kapat")}</button>
          : s.status === "notified" ? <button className="secondary btn-sm">{t("Write a reminder", "Hatırlatma yaz")}</button>
          : <button className="btn-sm">{t("Read the text and send", "Metni oku ve gönder")}</button>}
      </div>
      {open && <div className="mobile-letter stack">
        {!letter.ready && <div className="notice">{t("Sending is not set up (CATEGORY_USOM_MAIL_FROM and CATEGORY_RESEND_API_KEY in .env).", "Gönderim ayarlı değil (.env içinde CATEGORY_USOM_MAIL_FROM ve CATEGORY_RESEND_API_KEY).")}</div>}
        {letter.ready && !letter.reply_to && <div className="notice">{t("No address for answers is set (CATEGORY_CONTACT_EMAIL in .env). The text asks the owner to write back.", "Yanıtların geleceği adres ayarlı değil (.env içinde CATEGORY_CONTACT_EMAIL). Metin, site sahibinden yanlışlık varsa yazmasını istiyor.")}</div>}
        <dl className="mobile-envelope"><dt>{t("From", "Gönderen")}</dt><dd>{letter.sender ?? "–"}</dd><dt>{t("To", "Alıcı")}</dt><dd>{to.trim() || "–"}</dd>
          <dt>{t("Answers go to", "Yanıtlar")}</dt><dd>{letter.reply_to ?? "–"}</dd></dl>
        <label>{t("Subject", "Konu")}<input value={subject} required maxLength={200} onChange={(e) => setSubject(e.target.value)} /></label>
        <label>{t("Text", "Metin")}<textarea rows={16} required value={body} onChange={(e) => setBody(e.target.value)} /></label>
        <div className="row"><button disabled={busy || !letter.ready || !to.trim()}>{busy ? t("Sending…", "Gönderiliyor…") : t("Send to the owner", "Site sahibine gönder")}</button>
          <span className="muted">{s.status === "notified" ? t("Change the text if you like: it is the same as the first notice.", "İsterseniz metni değiştirin, ilk bildirimle aynıdır.")
            : t("Once it has left, the site counts as told.", "Posta gidince site kendiliğinden “haber verildi” olur.")}</span></div>
        {error && <div className="notice error" role="alert">{error}</div>}
      </div>}
    </form>);
}

function SiteCard({ api, s, letter, day, onDecide, onWarn, onMailed }: { api: string; s: Site; letter: Letter; day: (v: string) => string; onDecide: (status: SiteStatus) => void;
  onWarn: (warn: boolean) => void; onMailed: (ok: boolean, text: string) => void }) {
  const t = useT();
  const [copied, setCopied] = useState("");
  async function copy() {
    try { await navigator.clipboard.writeText(s.notice); setCopied(t("Copied.", "Kopyalandı.")); }
    catch { setCopied(t("Copying is blocked here: open the text and select it.", "Kopyalama engelli: metni açıp seçerek kopyalayın.")); }
  }
  return (
    <li className="mobile-site">
      <div className="row">
        <Link href={`/domain/${s.domain}`} target="_blank" className="mono"><b>{s.domain}</b></Link>
        {s.gone_at ? <span className="badge ok">{t("Clean again", "Temizlendi")}</span>
          : s.status === "open" ? <span className="badge danger">{t("Owner not told yet", "Sahibine henüz haber verilmedi")}</span>
          : s.status === "notified" ? <span className="badge pending">{t("Owner told, not clean yet", "Sahibine haber verildi, henüz temiz değil")}</span>
          : <span className="badge">{t("False alarm", "Yanlış alarm")}</span>}
        {s.owner_mail === "sent" && <span className="badge ok">{s.owner_mail_at ? t(`Mailed on ${day(s.owner_mail_at)}: ${s.owner_mail_to}`, `Posta gitti, ${day(s.owner_mail_at)}: ${s.owner_mail_to}`) : s.owner_mail_to}</span>}
        {s.owner_mail === "queued" && <span className="badge pending">{t("Mail to the owner on its way", "Sahibine posta gönderiliyor")}</span>}
        {s.owner_mail === "failed" && <span className="badge danger">{t("Mail to the owner failed", "Sahibine posta gönderilemedi")}</span>}
        {s.usom === "sent" && <span className="badge ok">{s.usom_at ? t(`USOM told on ${day(s.usom_at)}`, `USOM'a bildirildi: ${day(s.usom_at)}`) : t("USOM told", "USOM'a bildirildi")}</span>}
        {s.usom === "queued" && <span className="badge pending">{t("Mail to USOM on its way", "USOM postası gönderiliyor")}</span>}
        {s.usom === "failed" && <span className="badge danger">{t("Mail to USOM failed", "USOM postası gönderilemedi")}</span>}
        <span className="muted">{s.gone_at ? t(`gone since ${day(s.gone_at)}`, `${day(s.gone_at)} tarihinden beri yok`)
          : t(`seen ${day(s.first_seen)} to ${day(s.last_seen)}`, `ilk ${day(s.first_seen)}, son ${day(s.last_seen)}`)}</span>
      </div>
      <ul className="mobile-traces">{s.traces.map((x) => (
        <li key={x.trace}><b>{x.family ?? t("Kit not known", "Kit bilinmiyor")}</b> <span className="muted">{x.trace}</span>
          {x.source && <> · <a href={x.source} target="_blank" rel="noopener noreferrer">{t("source", "kaynak")}</a></>}
          {x.detail && <code>{x.detail}</code>}</li>))}</ul>
      {!s.gone_at && s.status !== "false_alarm" && s.owner_mail !== "queued" && <OwnerMail api={api} s={s} letter={letter} onDone={onMailed} />}
      {!s.gone_at && s.status !== "false_alarm" && (
        <div className="row">
          <button className="secondary btn-sm" onClick={() => void copy()}>{t("Copy the notice", "Bildirim metnini kopyala")}</button>
          {s.status === "open" && <button className="secondary btn-sm" onClick={() => onDecide("notified")}>{t("I told them another way", "Başka yoldan haber verdim")}</button>}
          <button className="secondary btn-sm" onClick={() => onDecide("false_alarm")}>{t("False alarm", "Yanlış alarm")}</button>
          {copied && <span className="muted" role="status">{copied}</span>}
        </div>)}
      {!s.gone_at && s.status === "notified" && (s.warned_at
        ? <div className="row"><span className="badge danger">{t(`Visitors warned since ${day(s.warned_at)}`, `Ziyaretçi uyarısı açık: ${day(s.warned_at)}`)}</span>
            <button className="secondary btn-sm" onClick={() => onWarn(false)}>{t("Stop the warning", "Uyarıyı kaldır")}</button></div>
        : s.may_warn_at && (new Date(s.may_warn_at) <= new Date()
          ? <div className="row"><span>{t("The owner had time and the trace is still there.", "Sahibinin süresi doldu, iz hâlâ duruyor.")}</span>
              <button className="secondary btn-sm" onClick={() => { if (window.confirm(t(`Show a warning on the public page of ${s.domain}?`, `${s.domain} sayfasında herkese açık bir uyarı gösterilsin mi?`))) onWarn(true); }}>{t("Warn visitors", "Ziyaretçileri uyar")}</button></div>
          : <span className="muted">{t(`A public warning is possible from ${day(s.may_warn_at)}, if it is not clean by then.`, `O zamana kadar temizlenmezse ${day(s.may_warn_at)} tarihinden sonra herkese açık uyarı açılabilir.`)}</span>))}
      {s.status === "false_alarm" && !s.gone_at && <button className="secondary btn-sm" onClick={() => onDecide("open")}>{t("Not a false alarm after all", "Yanlış alarm değilmiş")}</button>}
    </li>);
}

/** The mail to the national CERT, sent from Cat-Egory's own address after a person has read it. Always in Turkish. */
function UsomLetter({ api, letter, onDone }: { api: string; letter: Letter; onDone: (ok: boolean, text: string) => void }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [subject, setSubject] = useState(letter.subject);
  const [body, setBody] = useState(letter.body);
  const [busy, setBusy] = useState(false);
  async function send() {
    if (!window.confirm(t(`Send this mail from ${letter.sender} to ${letter.recipient}?`, `Bu posta ${letter.sender} adresinden ${letter.recipient} adresine gönderilsin mi?`))) return;
    setBusy(true);
    const r = await sendMail(api, "/api/v1/admin/mobile/usom", { domains: letter.domains, subject, body }, t);
    setBusy(false);
    onDone(r.ok, r.text);
  }
  const n = letter.domains.length;
  return (
    <div className="mobile-letter stack">
      <div className="row"><b>{t(`USOM has not been told about ${n} of these sites`, `Bu sitelerden ${n} tanesi USOM'a bildirilmedi`)}</b>
        <button type="button" className={open ? "secondary btn-sm" : "btn-sm"} aria-expanded={open} onClick={() => setOpen(!open)}>{open ? t("Close", "Kapat") : t("Write to USOM", "USOM'a yaz")}</button></div>
      {open && <>
        {!letter.ready && <div className="notice">{t("Sending is not set up (CATEGORY_USOM_MAIL_FROM and CATEGORY_RESEND_API_KEY in .env).", "Gönderim ayarlı değil (.env içinde CATEGORY_USOM_MAIL_FROM ve CATEGORY_RESEND_API_KEY).")}</div>}
        <dl className="mobile-envelope"><dt>{t("From", "Gönderen")}</dt><dd>{letter.sender ?? "–"}</dd><dt>{t("To", "Alıcı")}</dt><dd>{letter.recipient}</dd>
          <dt>{t("About", "Siteler")}</dt><dd className="mono">{letter.domains.join(", ")}</dd></dl>
        <label>{t("Subject", "Konu")}<input value={subject} maxLength={200} onChange={(e) => setSubject(e.target.value)} /></label>
        <label>{t("Text", "Metin")}<textarea rows={18} value={body} onChange={(e) => setBody(e.target.value)} /></label>
        <div className="row"><button type="button" disabled={busy || !letter.ready || !subject.trim() || !body.trim()} onClick={() => void send()}>{busy ? t("Sending…", "Gönderiliyor…") : t("Send to USOM", "USOM'a gönder")}</button>
          <span className="muted">{t("Read it first; you can change everything.", "Önce okuyun; her yerini değiştirebilirsiniz.")}</span></div></>}
    </div>);
}

function Page({ api }: { api: string }) {
  const t = useT();
  const locale = useLocale();
  const [data, setData] = useState<Data | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [name, setName] = useState("");
  const [family, setFamily] = useState("");
  const n = (v: number) => v.toLocaleString(intl(locale));
  const day = (v: string) => new Date(v).toLocaleDateString(intl(locale), { dateStyle: "medium" });

  const load = useCallback(async () => {
    const r = await call<Data>(api, "/api/v1/admin/mobile");
    if (r.ok) setData(r.data); else setMsg({ ok: false, text: `${r.message} (${r.code})` });
  }, [api]);
  useEffect(() => { void load(); }, [load]);
  const said = useRef<HTMLDivElement>(null);
  useEffect(() => { if (msg && !msg.ok) said.current?.scrollIntoView({ block: "center" }); }, [msg]);  // a failure is not missed

  async function post(path: string, body: Record<string, unknown>, done: string) {
    const r = await postConfirmed(api, `/api/v1/admin/mobile${path}`, body);
    setMsg(r.ok ? { ok: true, text: done } : { ok: false, text: `${r.message} (${r.code})` });
    if (r.ok) void load();
    return r.ok;
  }

  if (!data) return msg ? <div className="notice error">{msg.text}</div> : <p className="muted">{t("Loading…", "Yükleniyor…")}</p>;
  const suspect = data.spreading.filter((h) => h.status === "open" && h.corroborated);
  const watched = data.spreading.filter((h) => h.status === "open" && !h.corroborated);
  const c = data.counts;
  return (
    <div className="stack mobile-threats">
      <div className="stats">
        <Stat label={t("Waits for you", "Sizi bekleyen")} value={n(c.waiting)} sub={t("sites to tell, names to judge", "haber verilecek site, bakılacak adres")} />
        <Stat label={t("Broken into now", "Şu an ele geçirilmiş")} value={n(c.live)} sub={t(`${n(c.cleaned)} clean again`, `${n(c.cleaned)} site temizlendi`)} />
        <Stat label={t("On the list", "Listede")} value={n(c.listed)} sub={data.published ? t("public", "herkese açık") : t("not published yet", "henüz yayında değil")} />
        <Stat label={t("Traces known", "Bilinen iz")} value={n(data.traces_known)} sub={t("looked for in every scan", "her taramada aranır")} />
      </div>
      {msg && <div ref={said} className={`notice ${msg.ok ? "ok" : "error"}`} role="status">{msg.text}</div>}

      <section className="panel stack">
        <div><h2>{t("Sites that were broken into", "Ele geçirilmiş siteler")}</h2>
          <p className="muted">{t("Victims, not attackers: never on a block list. Tell the owner, the daily scan shows when it is clean.", "Bunlar saldırgan değil, mağdur: engelleme listesine girmezler. Sahibine haber verin; temizlendiğini günlük tarama gösterir.")}</p></div>
        {data.letter.domains.length > 0 && <UsomLetter key={data.letter.domains.join()} api={api} letter={data.letter}
          onDone={(ok, text) => { setMsg({ ok, text }); void load(); }} />}
        {data.sites.length === 0 ? <div className="notice">{t("No scanned site shows a known trace. That does not prove them clean.", "Taranan hiçbir sitede bilinen bir iz yok. Bu, hepsinin temiz olduğunu kanıtlamaz.")}</div>
          : <ul className="mobile-sites">{data.sites.map((s) => <SiteCard key={`${s.domain}-${s.owner_mail_at}`} api={api} s={s} letter={data.letter} day={day}
              onMailed={(ok, text) => { setMsg({ ok, text }); void load(); }}
              onWarn={(warn) => void post("/sites/warn", { domain: s.domain, warn }, warn ? t(`${s.domain}: visitors are warned.`, `${s.domain}: ziyaretçiler uyarılıyor.`) : t(`${s.domain}: warning removed.`, `${s.domain}: uyarı kaldırıldı.`))}
              onDecide={(status) => void post("/sites", { domain: s.domain, status },
              status === "notified" ? t(`${s.domain}: marked as told.`, `${s.domain}: haber verildi olarak işaretlendi.`) : t(`${s.domain}: saved.`, `${s.domain}: kaydedildi.`))} />)}</ul>}
      </section>

      <section className="panel stack">
        <div><h2>{t("Names that spread suddenly", "Aniden yayılan adresler")}</h2>
          <p className="muted">{t("Unrelated sites began to load them within two weeks. Only those with something else against them need a look.", "Birbiriyle ilgisiz siteler iki hafta içinde bunları yüklemeye başladı. Yalnız aleyhinde başka bir kanıt olanlara bakmanız gerekir.")}</p></div>
        {suspect.length === 0 && <div className="notice ok">{t("None needs a look.", "Bakmanız gereken yok.")}</div>}
        {suspect.length > 0 && <ul className="mobile-sites">{suspect.map((h) => (
          <li key={h.id} className="mobile-site">
            <div className="row"><b className="mono">{h.name}</b><span className="badge danger">{h.corroborated!.startsWith("list:")
              ? t(`On ${h.corroborated!.slice(6)}`, `${h.corroborated!.slice(6)} listesinde`) : t("Our own threat record", "Kendi tehdit kaydımız var")}</span>
              <span className="muted">{t(`${n(h.gained)} new sites since ${day(h.first_seen)}`, `${day(h.first_seen)} tarihinden beri ${n(h.gained)} yeni site`)}</span></div>
            <span className="mono muted">{h.examples.join(", ")}</span>
            <div className="row"><button className="btn-sm" onClick={() => void post(`/spreading/${h.id}`, { status: "attacker" }, t(`${h.name} is on the list.`, `${h.name} listeye eklendi.`))}>{t("It is the attacker's", "Saldırganın adresi")}</button>
              <button className="secondary btn-sm" onClick={() => void post(`/spreading/${h.id}`, { status: "harmless" }, t(`${h.name}: harmless.`, `${h.name}: zararsız.`))}>{t("Harmless", "Zararsız")}</button></div>
          </li>))}</ul>}
        {watched.length > 0 && <details className="admin-how"><summary>{t(`${n(watched.length)} more are only watched`, `${n(watched.length)} adres yalnız izleniyor`)}</summary>
          <div className="cards-sm"><table><thead><tr><th>{t("Name", "Adres")}</th><th>{t("New sites", "Yeni site")}</th><th>{t("All sites", "Bütün siteler")}</th><th>{t("For example", "Örneğin")}</th></tr></thead>
            <tbody>{watched.map((h) => <tr key={h.id}><td className="mono card-title">{h.name}</td><td data-label={t("New sites", "Yeni site")}>{n(h.gained)}</td>
              <td data-label={t("All sites", "Bütün siteler")}>{n(h.sites)}</td><td data-label={t("For example", "Örneğin")} className="mono muted">{h.examples.slice(0, 3).join(", ")}</td></tr>)}</tbody></table></div></details>}
      </section>

      <section className="panel stack">
        <div><h2>{t("Learned from research", "Araştırmalardan öğrenilenler")}</h2>
          <p className="muted">{t("Every six hours the project reads what security teams publish and looks for the attackers' hosts in every scan. You do not have to decide anything here.", "Proje altı saatte bir güvenlik ekiplerinin yayımladıklarını okur ve saldırganların adreslerini her taramada arar. Burada karar vermeniz gereken bir şey yok.")}
            {data.reports_waiting > 0 && t(` ${n(data.reports_waiting)} articles wait to be read.`, ` ${n(data.reports_waiting)} yazı okunmayı bekliyor.`)}</p></div>
        {data.reports.length === 0 ? <div className="notice">{t("Nothing learned yet.", "Henüz öğrenilen bir şey yok.")}</div> : (
          <ul className="mobile-reports">{data.reports.map((r) => (
            <li key={r.url}><a href={r.url} target="_blank" rel="noopener noreferrer" lang="en">{r.title}</a>
              <span className="muted">{r.feed} · {day(r.published_at)}{r.family && ` · ${r.family}`}{" · "}
                {r.learned ? t(`${n(r.learned)} hosts looked for`, `${n(r.learned)} adres aranıyor`) : t("no host to look for", "aranacak adres yok")}
                {r.refused > 0 && t(`, ${n(r.refused)} refused`, `, ${n(r.refused)} adres elendi`)}</span></li>))}</ul>)}
      </section>

      <section className="panel stack">
        <div><h2>{t("The list", "Liste")}</h2>
          <p className="muted">{data.published ? t("Public, rebuilt every hour.", "Herkese açık, saatte bir yenilenir.") : t("Not published yet (CATEGORY_MOBILE_THREATS_LIST).", "Henüz yayında değil (CATEGORY_MOBILE_THREATS_LIST).")}</p></div>
        {data.listed.length === 0 ? <div className="notice">{t("Empty so far. Only what we saw ourselves goes on it.", "Şimdilik boş. Yalnız kendi gördüklerimiz girer.")}</div> : (
          <div className="cards-sm"><table><thead><tr><th>{t("Name", "Adres")}</th><th>{t("Danger", "Tehlike")}</th><th>{t("Seen", "Görüldü")}</th></tr></thead>
            <tbody>{data.listed.map((x) => <tr key={x.domain}><td className="mono card-title">{x.domain}</td>
              <td data-label={t("Danger", "Tehlike")}>{x.danger === "fake-app" ? t("Fake Android app", "Sahte Android uygulaması") : t("Delivers an exploit kit", "Exploit kiti dağıtıyor")}{x.family && ` · ${x.family}`}</td>
              <td data-label={t("Seen", "Görüldü")}>{day(x.first_seen)} – {day(x.last_seen)}</td></tr>)}</tbody></table></div>)}
        <details className="admin-how"><summary>{t("Add an attacker's name", "Saldırgan adresi ekle")}</summary>
          <form className="row" onSubmit={(e) => { e.preventDefault(); void post("/attackers", { domain: name, family: family || null }, t(`${name} is on the list.`, `${name} listeye eklendi.`)).then((ok) => { if (ok) { setName(""); setFamily(""); } }); }}>
            <input required value={name} onChange={(e) => setName(e.target.value)} placeholder="ornek.icu" aria-label={t("Name", "Adres")} autoCapitalize="none" spellCheck={false} />
            <input value={family} maxLength={40} onChange={(e) => setFamily(e.target.value)} placeholder={t("Kit, if known", "Kit, biliniyorsa")} aria-label={t("Kit", "Kit")} />
            <button className="btn-sm">{t("Add", "Ekle")}</button></form>
          <p className="muted">{t("Only the attacker's own name. It also becomes a malware record.", "Yalnız saldırganın kendi adresi. Zararlı yazılım kaydı da oluşur.")}</p></details>
      </section>
    </div>);
}

export default function MobileThreats({ api }: { api: string }) {
  return <KeyGate api={api}>{() => <Page api={api} />}</KeyGate>;
}
