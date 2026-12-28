"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "@/lib/client";
import { Ring, Split } from "./Charts";
import KeyGate from "./KeyGate";
import { useLocale, useT } from "./LocaleProvider";
import { intl } from "@/lib/i18n";

type Measure = { rule: string; verdicts: number; positive: number; tp: number; fp: number; fn: number; tn: number;
  pending: number; precision: number | null; recall: number | null; listed: number; flagged: number; withdrawn: number };
type Gate = { auto: boolean; qualified: boolean; min_decisions: number; min_precision: number; max_per_day: number;
  flagged_today: number };
type Signals = { kind?: string | null; phone?: boolean; invest_terms?: string[]; fee_terms?: string[];
  exfiltration?: string[]; clickfix?: boolean; final_host?: string | null; secrets?: string[]; brand?: string | null;
  brand_via?: string | null; listed_brands?: string[]; turkish?: boolean; official?: boolean; protected?: string | null;
  popular?: string | null; suspicious_name?: string | null; fresh_cert?: boolean; doubt?: string | null };
type Verdict = { domain: string; rule: string; positive: boolean; signals: Signals; action: string | null; created_at: string };
type Feed = { slug: string; enabled: boolean; last_success_at: string | null; last_error: string | null; listed: number;
  brand: number; tr: number; picked: number };
type Data = { measure: Measure; gate: Gate; recent: Verdict[]; wrong: Verdict[]; feeds: Feed[]; per_hour: number };

function useFormat() {
  const locale = useLocale();
  return useMemo(() => {
    const pct = new Intl.NumberFormat(intl(locale), { style: "percent", maximumFractionDigits: 1 });
    const num = new Intl.NumberFormat(intl(locale));
    const when = new Intl.DateTimeFormat(intl(locale), { dateStyle: "short", timeStyle: "short", timeZone: "Europe/Istanbul" });
    return { pct: (v: number | null) => (v === null ? "–" : pct.format(v)), num: (v: number) => num.format(v),
             when: (v: string | null) => (v ? when.format(new Date(v)) : "–") };
  }, [locale]);
}

function View({ api }: { api: string }) {
  const t = useT();
  const f = useFormat();
  const [data, setData] = useState<Data | null>(null);
  const [msg, setMsg] = useState("");
  const load = useCallback(async () => {
    const r = await call<Data>(api, "/api/v1/admin/detector?limit=50");
    if (r.ok) { setData(r.data); setMsg(""); } else setMsg(`${r.message} (${r.code})`);
  }, [api]);
  useEffect(() => { void load(); }, [load]);
  if (!data) return <p className="muted">{msg || t("Loading…", "Yükleniyor…")}</p>;

  const m = data.measure, g = data.gate;
  const judged = m.tp + m.fp;
  const progress = Math.min(1, judged / g.min_decisions);
  const secretName: Record<string, string> = { password: t("password", "şifre"), card: t("card", "kart"),
    sms_code: t("SMS code", "SMS kodu"), tr_id: t("TR ID no.", "TC kimlik no"),
    crypto_seed: t("crypto seed phrase", "kripto kurtarma ifadesi") };
  const doubtName: Record<string, string> = {
    brand_inside_word: t("brand letters inside another word", "marka harfleri başka bir kelimenin içinde"),
    turkish_brand_foreign_page: t("Turkish brand, page not in Turkish", "Türk markası, sayfa Türkçe değil"),
    social_subdomain: t("social platform only in a subdomain", "sosyal platform yalnız alt alan adında"),
    host_is_own_name: t("the address is the site's own name", "adres sitenin kendi adı"),
    other_brand: t("the address resembles another brand than the page names", "adresin benzediği marka, sayfadaki marka değil"),
    own_spelling: t("a similar name, but the site's own", "benzer bir ad, ama sitenin kendi adı") };
  const kindBadge = (k?: string | null) => {
    if (k === "investment_scam" || k === "fee_scam") return t("scam", "dolandırıcılık");
    if (k === "clickfix_malware") return t("malware", "zararlı yazılım");
    return t("phishing", "oltalama");
  };
  const reason = (s: Signals) => [
    s.kind === "investment_scam" ? t("investment scam", "yatırım dolandırıcılığı") : null,
    s.kind === "fee_scam" ? t("delivery/fee scam", "kargo/ödeme dolandırıcılığı") : null,
    s.clickfix ? t("ClickFix command lure", "ClickFix komut tuzağı") : null,
    ...(s.secrets ?? []).map((x) => secretName[x] ?? x),
    s.exfiltration?.length ? `${t("exfiltration", "veri sızdırma")}: ${s.exfiltration.join(", ")}` : null,
    s.phone ? t("phone number", "telefon numarası") : null,
    s.invest_terms?.length ? `${t("investment talk", "yatırım dili")}: ${s.invest_terms.slice(0, 3).join(", ")}` : null,
    s.fee_terms?.length ? `${t("fee lure", "ücret tuzağı")}: ${s.fee_terms.slice(0, 3).join(", ")}` : null,
    s.brand ? `${t("brand", "marka")}: ${s.brand}${s.brand_via === "host" ? ` (${t("in the address", "adreste")})` : s.brand_via === "logo" ? ` (${t("logo", "logo")})` : ""}` : null,
    s.listed_brands?.length ? `${t("lists brands", "marka listesi")}: ${s.listed_brands.join(", ")}` : null,
    s.suspicious_name ? s.suspicious_name : null,
    s.fresh_cert ? t("new certificate", "yeni sertifika") : null,
    s.final_host ? `→ ${s.final_host}` : null,
    s.official ? t("official site", "resmi site") : null,
    s.protected ? `${t("protected", "korumalı")}: ${s.protected}` : null,
    s.popular ? `${t("popular", "popüler")}: ${s.popular}` : null,
    s.doubt ? `${t("not enough on its name alone", "yalnız adıyla yetmez")}: ${doubtName[s.doubt] ?? s.doubt}` : null,
  ].filter(Boolean).join(" · ");
  const state = g.auto
    ? (g.qualified ? t("Flagging by itself", "Kendi başına işaretliyor") : t("Allowed, not proven yet", "İzinli, henüz kanıtlanmadı"))
    : t("Shadow mode (measuring only)", "Gölge mod (yalnız ölçüyor)");

  const left = Math.max(0, g.min_decisions - judged);
  const steps = [
    { ok: judged >= g.min_decisions, text: t(`${f.num(g.min_decisions)} of its positives decided by people`, `${f.num(g.min_decisions)} pozitifine insan karar vermiş olmalı`),
      now: left ? t(`${f.num(judged)} so far, ${f.num(left)} to go`, `şu an ${f.num(judged)}, kalan ${f.num(left)}`) : t(`${f.num(judged)} decided`, `${f.num(judged)} karar`) },
    { ok: m.precision !== null && m.precision >= g.min_precision, text: t(`At least ${f.pct(g.min_precision)} of them right`, `En az ${f.pct(g.min_precision)} doğru çıkmalı`),
      now: m.precision === null ? t("no decision yet", "henüz karar yok") : f.pct(m.precision) },
    { ok: g.auto, text: t("The switch is on", "Anahtar açık olmalı"), now: g.auto ? t("on", "açık") : t("off (CATEGORY_THREAT_DETECTOR_AUTO)", "kapalı (CATEGORY_THREAT_DETECTOR_AUTO)") },
  ];
  const cell = (n: number, kind: "good" | "bad", what: string) => <td className={`matrix-${kind}`}><b>{f.num(n)}</b><span>{what}</span></td>;

  return (<div className="stack">
    <section className="panel gate">
      <div className="gate-state"><span className={`badge ${g.auto && g.qualified ? "ok" : "pending"}`}>{state}</span>
        <h2>{t("Towards flagging by itself", "Kendi başına işaretlemeye doğru")}</h2>
        <ol>{steps.map((s, i) => <li key={i} className={s.ok ? "ok" : ""}><i aria-hidden="true">{s.ok ? "✓" : i + 1}</i><span>{s.text}<small className="muted">{s.now}</small></span></li>)}</ol>
        <p className="muted small">{t(`Then up to ${g.max_per_day} flags a day; every 10th still goes to a person. Today: ${g.flagged_today}. Rule: `,
          `Sonra günde en fazla ${g.max_per_day} işaret koyar; her 10 işaretten biri yine insana gider. Bugün: ${g.flagged_today}. Kural: `)}<span className="mono">{m.rule}</span></p></div>
      <div className="gate-rings">
        <figure><Ring value={progress} text={`${f.num(judged)}/${f.num(g.min_decisions)}`} label={t("Decisions", "Karar")} tone={progress >= 1 ? "ok" : "a"} size={124} />
          <figcaption>{t("Decided positives", "Karar verilen pozitif")}</figcaption></figure>
        <figure><Ring value={m.precision} text={f.pct(m.precision)} label={t("Precision", "İsabet")} goal={g.min_precision} tone={m.precision !== null && m.precision >= g.min_precision ? "ok" : "a"} size={124} />
          <figcaption>{t("Right when it says threat", "Tehdit dediğinde haklı")}</figcaption></figure>
      </div>
    </section>

    <div className="two">
      <section className="panel"><h2>{t("Against people's decisions", "İnsan kararlarıyla karşılaştırma")}</h2>
        <table className="matrix">
          <thead><tr><th></th><th>{t("Person: threat", "İnsan: tehdit")}</th><th>{t("Person: not a threat", "İnsan: tehdit değil")}</th></tr></thead>
          <tbody>
            <tr><th>{t("It said threat", "Tehdit dedi")}</th>{cell(m.tp, "good", t("right", "haklı"))}{cell(m.fp, "bad", t("false alarm", "yanlış alarm"))}</tr>
            <tr><th>{t("It saw no proof", "Kanıt görmedi")}</th>{cell(m.fn, "bad", t("missed", "kaçırdı"))}{cell(m.tn, "good", t("right", "haklı"))}</tr>
          </tbody>
        </table>
        <p className="muted small">{t("It only speaks up when the page itself proves the threat, so it misses many on purpose: a person still sees those.",
          "Yalnız sayfanın kendisi tehdidi kanıtladığında konuşur; bu yüzden çoğunu bilerek geçer. Onları yine bir insan görür.")}</p></section>
      <section className="panel"><h2>{t("Its work so far", "Şimdiye kadarki işi")}</h2>
        <Split parts={[{ key: "pos", name: t("said threat", "tehdit dedi"), value: m.positive, tone: "bad" }, { key: "neg", name: t("no proof", "kanıt yok"), value: Math.max(0, m.verdicts - m.positive), tone: "n" }]} />
        <dl className="facts-list">
          <div><dt>{t("Waiting for a person's decision", "İnsan kararı bekleyen")}</dt><dd>{f.num(m.pending)}</dd></div>
          <div><dt>{t("Of all threats people flagged, it caught", "İnsanların işaretlediği tehditlerden yakaladığı")}</dt><dd>{f.pct(m.recall)}</dd></div>
          <div><dt>{t("Its positives a threat list also names", "Pozitiflerinden bir tehdit listesinde de olan")}</dt><dd>{f.num(m.listed)}</dd></div>
          <div><dt>{t("Flags it added / taken back", "Kendi koyduğu / geri alınan işaret")}</dt><dd>{f.num(m.flagged)} / {f.num(m.withdrawn)}</dd></div>
        </dl></section>
    </div>

    <h2>{t("Wrong Positives", "Yanlış Pozitifler")}</h2>
    <p className="muted">{t(
      "Pages it called a threat and a person decided were not, from every version of the rule, newest first. Read these before changing the rule.",
      "Tehdit dediği ama insanın tehdit değil dediği sayfalar. Kuralın her sürümünden, en yenisi üstte. Kural değişmeden önce bunlara bakılır.")}</p>
    <div className="panel cards-sm"><table>
      <thead><tr><th>{t("When", "Zaman")}</th><th>{t("Domain", "Alan adı")}</th><th>{t("Rule", "Kural")}</th>
        <th>{t("Why it said threat", "Neden tehdit dedi")}</th></tr></thead>
      <tbody>{data.wrong.length === 0 && <tr><td colSpan={4} className="muted">{t("None yet.", "Henüz yok.")}</td></tr>}
        {data.wrong.map((v, i) => (
          <tr key={`${v.domain}-${v.rule}-${i}`}><td className="small muted">{f.when(v.created_at)}</td>
            <td className="mono small card-title"><a href={`/domain/${encodeURIComponent(v.domain)}`}>{v.domain}</a></td>
            <td className="mono small">{v.rule.replace("page_proven_", "")}</td>
            <td className="small">{reason(v.signals) || "–"}</td></tr>
        ))}</tbody>
    </table></div>

    <h2>{t("Candidate Lists", "Aday Listeleri")}</h2>
    <p className="muted">{t(
      `Hosts these lists name are only candidates: ${data.per_hour} an hour are scanned, those resembling a Turkish brand first, then .tr names. Their verdicts are never published.`,
      `Bu listelerdeki adlar yalnız aday: saatte ${data.per_hour} tanesi taranır, önce Türk markasına benzeyenler, sonra .tr adlar. Listelerin hükmü hiçbir zaman yayımlanmaz.`)}</p>
    <div className="panel"><table>
      <thead><tr><th>{t("List", "Liste")}</th><th className="num">{t("Listed", "Listede")}</th>
        <th className="num">{t("Brand-like", "Markaya benzeyen")}</th><th className="num">.tr</th>
        <th className="num">{t("Scanned", "Taranan")}</th><th>{t("Last sync", "Son eşitleme")}</th></tr></thead>
      <tbody>{data.feeds.length === 0 && <tr><td colSpan={6} className="muted">{t("No list approved yet.", "Henüz onaylı liste yok.")}</td></tr>}
        {data.feeds.map((s) => (
          <tr key={s.slug}><td className="mono small">{s.slug}{!s.enabled && <> · {t("off", "kapalı")}</>}</td>
            <td className="num">{f.num(s.listed)}</td><td className="num">{f.num(s.brand)}</td><td className="num">{f.num(s.tr)}</td>
            <td className="num">{f.num(s.picked)}</td>
            <td>{s.last_error ? <span className="badge danger">{s.last_error}</span> : f.when(s.last_success_at)}</td></tr>
        ))}</tbody>
    </table></div>

    <h2>{t("Latest Verdicts", "Son Kararlar")}</h2>
    <div className="panel cards-sm"><table>
      <thead><tr><th>{t("When", "Zaman")}</th><th>{t("Domain", "Alan adı")}</th><th>{t("Verdict", "Karar")}</th>
        <th>{t("Why", "Neden")}</th></tr></thead>
      <tbody>{data.recent.length === 0 && <tr><td colSpan={4} className="muted">{t("No verdict yet.", "Henüz karar yok.")}</td></tr>}
        {data.recent.map((v, i) => (
          <tr key={`${v.domain}-${i}`}><td className="small muted">{f.when(v.created_at)}</td>
            <td className="mono small card-title"><a href={`/domain/${encodeURIComponent(v.domain)}`}>{v.domain}</a></td>
            <td><span className={`badge ${v.positive ? "danger" : "ok"}`}>{v.positive ? kindBadge(v.signals.kind) : t("no proof", "kanıt yok")}</span>
              {v.action === "flagged" && <> <span className="badge pending">{t("flagged", "işaretledi")}</span></>}</td>
            <td className="small">{reason(v.signals) || "–"}</td></tr>
        ))}</tbody>
    </table></div>
  </div>);
}

export default function Detector({ api }: { api: string }) {
  return <KeyGate api={api}>{() => <View api={api} />}</KeyGate>;
}
