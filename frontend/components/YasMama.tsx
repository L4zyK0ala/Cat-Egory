"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "@/lib/client";
import { BarRows, Columns, Legend, LineChart, Ring, Stat, type Series } from "./Charts";
import KeyGate from "./KeyGate";
import { useLocale, useT } from "./LocaleProvider";
import { categoryName, intl, type Locale, type T } from "@/lib/i18n";

type Threshold = { threshold: number; answered: number; correct: number };
type Group = { pages: number; correct: number; thresholds: Threshold[] };
type Model = { version: string; trained_at: string; current: boolean; train_examples: number; test_examples: number;
  ai_labels: boolean | null; seconds: number | null; peak_memory_mb: number | null;
  class_balance: number | null; macro_recall: number | null; set_aside?: string | null; human: Group | null; ai: Group | null };
type Day = { day: string; models: string[]; guesses: number; compared: number; agree: number; alone: number;
  alone_agree: number };
type Data = { shadow: boolean; cascade?: boolean; cascade_threshold?: number; graduated?: string[]; cascade_saved?: number;
  alone_threshold: number; auto_approve: number; days: number; since: string;
  current: Model | null; categories: { category: string; pages: number; guessed: number; correct: number }[];
  too_small: string[]; models: Model[]; compared: number; thresholds: Threshold[]; daily: Day[];
  people: { decided: number; agree: number } };

const ratio = (part: number, whole: number): number | null => (whole ? part / whole : null);

function useFormat() {
  const locale = useLocale();
  return useMemo(() => {
    const pct = new Intl.NumberFormat(intl(locale), { style: "percent", maximumFractionDigits: 0 });
    const num = new Intl.NumberFormat(intl(locale));
    const dec = new Intl.NumberFormat(intl(locale), { minimumFractionDigits: 1, maximumFractionDigits: 2 });
    return {
      pct: (v: number | null) => (v === null ? "–" : pct.format(v)),
      num: (v: number) => num.format(v),
      dec: (v: number) => dec.format(v),
      day: (iso: string) => new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString(intl(locale), { day: "numeric", month: "short" }),
      when: (iso: string) => new Date(iso).toLocaleString(intl(locale), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }),
    };
  }, [locale]);
}

/** Every day of the period, oldest first, so the time axis has no jumps; days without guesses stay empty. */
function allDays(since: string, days: number, daily: Day[]): Day[] {
  const byDay = new Map(daily.map((d) => [d.day, d]));
  const start = new Date(`${since}T12:00:00Z`);
  return Array.from({ length: days }, (_, i) => {
    const day = new Date(start.getTime() + i * 86_400_000).toISOString().slice(0, 10);
    return byDay.get(day) ?? { day, models: [], guesses: 0, compared: 0, agree: 0, alone: 0, alone_agree: 0 };
  });
}

// --------------------------------------------------------------------------- page

/** What happens when the model answers alone above a confidence: how many pages it takes and how often it is right.
 *  Both are shares of pages, on one scale; the numbers are in the table under it. */
function Curve({ rows, whole, took, right }: { rows: Threshold[]; whole: number; took: string; right: string }) {
  const t = useT();
  const f = useFormat();
  const series: Series[] = [{ name: right, tone: "a", values: rows.map((r) => ratio(r.correct, r.answered)) },
    { name: took, tone: "b", values: rows.map((r) => ratio(r.answered, whole)) }];
  return (<>
    <Legend series={series} />
    <LineChart share height={220} label={`${right}, ${took}`} labels={rows.map((r) => `≥ ${f.dec(r.threshold)}`)} series={series}
      tip={(i) => (<><strong>{t("Confidence", "Güven")} ≥ {f.dec(rows[i].threshold)}</strong>
        <div><i className="key key-a" />{right}: {f.pct(ratio(rows[i].correct, rows[i].answered))} ({f.num(rows[i].correct)}/{f.num(rows[i].answered)})</div>
        <div><i className="key key-b" />{took}: {f.pct(ratio(rows[i].answered, whole))} ({f.num(rows[i].answered)})</div></>)} />
    <details className="admin-how"><summary>{t("As a table", "Tablo olarak")}</summary><table>
      <thead><tr><th>{t("Model confidence ≥", "Model güveni ≥")}</th><th className="num">{took}</th><th className="num">{right}</th></tr></thead>
      <tbody>{rows.map((r) => (
        <tr key={r.threshold}><td>{f.dec(r.threshold)}</td>
          <td className="num">{f.num(r.answered)} ({f.pct(ratio(r.answered, whole))})</td>
          <td className="num">{f.num(r.correct)}/{f.num(r.answered)} ({f.pct(ratio(r.correct, r.answered))})</td></tr>))}</tbody>
    </table></details>
  </>);
}

function HeldOut({ title, group }: { title: string; group: Group | null }) {
  const t = useT();
  const f = useFormat();
  if (!group) return null;
  return (
    <section className="panel"><h2>{title}</h2>
      <p className="muted">{t(`Right on ${f.num(group.correct)} of ${f.num(group.pages)} pages (${f.pct(ratio(group.correct, group.pages))}).`,
        `${f.num(group.pages)} sayfanın ${f.num(group.correct)} tanesinde doğru (${f.pct(ratio(group.correct, group.pages))}).`)}</p>
      <Curve rows={group.thresholds} whole={group.pages} took={t("Answers alone", "Kendi başına cevaplar")} right={t("Right", "Doğru")} />
    </section>);
}

function View({ api }: { api: string }) {
  const t = useT();
  const locale = useLocale() as Locale;
  const f = useFormat();
  const [days, setDays] = useState(30);
  const [data, setData] = useState<Data | null>(null);
  const [msg, setMsg] = useState("");
  const [part, setPart] = useState<"daily" | "alone" | "models" | "categories">("daily");

  const load = useCallback(async () => {
    const r = await call<Data>(api, `/api/v1/admin/yasmama?days=${days}`);
    if (r.ok) { setData(r.data); setMsg(""); } else setMsg(`${r.message} (${r.code})`);
  }, [api, days]);
  useEffect(() => { void load(); }, [load]);

  if (!data) return <p className="muted">{msg || t("Loading…", "Yükleniyor…")}</p>;
  const alone = f.dec(data.alone_threshold);
  const series = allDays(data.since, data.days, data.daily);
  const labels = series.map((d) => f.day(d.day));
  const totals = series.reduce((a, d) => ({ agree: a.agree + d.agree, alone: a.alone + d.alone,
    aloneAgree: a.aloneAgree + d.alone_agree }), { agree: 0, alone: 0, aloneAgree: 0 });
  const changes = series.flatMap((d, i) => {
    const before = series.slice(0, i).reverse().find((p) => p.models.length);
    return before && d.models.length && d.models[d.models.length - 1] !== before.models[before.models.length - 1]
      ? [{ at: i, text: t("new model", "yeni model") }] : [];
  });
  const agreeName = t("Agrees with EVREN", "EVREN'le aynı");
  const aloneName = t(`Agrees when ≥ ${alone} sure`, `≥ ${alone} eminken EVREN'le aynı`);
  const daySeries: Series[] = [
    { name: agreeName, tone: "a", values: series.map((d) => ratio(d.agree, d.compared)) },
    { name: aloneName, tone: "b", values: series.map((d) => ratio(d.alone_agree, d.alone)) },
  ];
  const peopleName = t("Pages people labelled", "İnsanların etiketlediği sayfalar");
  const aiName = t("Pages EVREN labelled", "EVREN'in etiketlediği sayfalar");
  // every category counts the same: shows whether the small ones are learnt too (local_class_balance)
  const macroName = t("Category average", "Kategori ortalaması");
  const modelSeries: Series[] = [
    { name: peopleName, tone: "a", values: data.models.map((m) => (m.human ? ratio(m.human.correct, m.human.pages) : null)) },
    { name: aiName, tone: "b", values: data.models.map((m) => (m.ai ? ratio(m.ai.correct, m.ai.pages) : null)) },
  ];
  const cur = data.current;

  const PARTS: [typeof part, string][] = [["daily", t("Day by day", "Gün gün")], ["alone", t("If it answered alone", "Kendi başına cevaplasa")],
    ["models", t("Weekly models", "Haftalık modeller")], ["categories", t("By category", "Kategoriye göre")]];
  const recall = [...data.categories].sort((a, b) => b.pages - a.pages);
  return (
    <div className="stack">
      <div className="row">
        <div className="sub-tabs" role="group" aria-label={t("Period", "Dönem")}>
          {[7, 30, 90].map((d) => <button key={d} type="button" aria-pressed={days === d} onClick={() => setDays(d)}>{t(`${d} days`, `${d} gün`)}</button>)}</div>
        <span className="muted">{t(`Since ${f.day(data.since)} (Türkiye time)`, `${f.day(data.since)} tarihinden beri (Türkiye saati)`)}</span>
        {msg && <span className="muted">{msg}</span>}
      </div>
      {!data.shadow && <div className="notice">{t(
        "Shadow mode is off (CATEGORY_LOCAL_SHADOW): no new guesses and no weekly training. Older numbers stay visible.",
        "Gölge mod kapalı (CATEGORY_LOCAL_SHADOW): yeni tahmin ve haftalık eğitim yok. Eski sayılar görünmeye devam eder.")}</div>}
      {!cur && <div className="notice">{t("No model trained yet.", "Henüz eğitilmiş model yok.")}</div>}

      <div className="stats">
        <Stat label={t("Agrees with EVREN", "EVREN'le uyum")} value={null} ring={<Ring size={92} value={ratio(totals.agree, data.compared)} text={f.pct(ratio(totals.agree, data.compared))} label={agreeName} />}
              sub={t(`${f.num(totals.agree)} of ${f.num(data.compared)} confident answers`, `${f.num(data.compared)} emin cevabın ${f.num(totals.agree)} tanesinde aynı`)} />
        <Stat label={t(`When it is sure (≥ ${alone})`, `Emin olduğunda (≥ ${alone})`)} value={null}
              ring={<Ring size={92} tone="ok" value={ratio(totals.aloneAgree, totals.alone)} text={f.pct(ratio(totals.aloneAgree, totals.alone))} label={aloneName} />}
              sub={t(`agrees; it is this sure on ${f.pct(ratio(totals.alone, data.compared))} of pages`, `aynı cevap; sayfaların ${f.pct(ratio(totals.alone, data.compared))} kadarında bu kadar emin`)} />
        <Stat label={t("People's later decisions", "Sonraki insan kararları")} value={null}
              ring={<Ring size={92} tone="n" value={ratio(data.people.agree, data.people.decided)} text={f.pct(ratio(data.people.agree, data.people.decided))} label={t("People", "İnsan")} />}
              sub={t(`same on ${f.num(data.people.agree)} of ${f.num(data.people.decided)}; these are the hard pages`, `${f.num(data.people.decided)} karardan ${f.num(data.people.agree)} tanesinde aynı; bunlar zor sayfalar`)} />
        <Stat label={t("Current model", "Güncel model")} value={cur ? f.day(cur.trained_at) : "–"}
              sub={cur ? t(`${f.num(cur.train_examples)} pages learnt, ${f.num(cur.test_examples)} held out`,
                `${f.num(cur.train_examples)} sayfa öğrendi, ${f.num(cur.test_examples)} sayfa sınav için ayrıldı`) : ""} />
      </div>

      <section className="panel graduates">
        <div><h2>{t("Categories it answers alone", "Kendi başına cevapladığı kategoriler")}</h2>
          <p className="muted">{data.cascade
            ? t(`On these it answers without asking EVREN when it is at least ${f.dec(data.cascade_threshold ?? 0)} sure. Every training decides anew.`, `Bunlarda en az ${f.dec(data.cascade_threshold ?? 0)} emin olduğunda EVREN'e sormadan cevap verir. Liste her eğitimde yeniden belirlenir.`)
            : t("Off (CATEGORY_LOCAL_CASCADE): it only watches.", "Kapalı (CATEGORY_LOCAL_CASCADE): yalnızca izliyor.")}</p>
          <div>{(data.graduated ?? []).length === 0 ? <span className="muted">{t("None meet the gate yet.", "Henüz eşiği geçen kategori yok.")}</span>
            : (data.graduated ?? []).map((c) => <span key={c} className="chip primary">{categoryName(locale, c, c)}</span>)}</div></div>
        <div className="big-n"><b>{f.num(data.cascade_saved ?? 0)}</b><span className="muted">{t(`AI calls saved in ${days} days`, `yapay zeka çağrısı ${days} günde tasarruf edildi`)}</span></div>
      </section>

      <div className="sub-tabs" role="group" aria-label={t("Part", "Bölüm")}>
        {PARTS.map(([k, l]) => <button key={k} type="button" aria-pressed={part === k} onClick={() => setPart(k)}>{l}</button>)}</div>

      {part === "daily" && (data.compared === 0 ? <div className="notice">{t("No compared guesses in this period yet.", "Bu dönemde henüz karşılaştırılan tahmin yok.")}</div> : (<>
        <section className="panel"><h2>{t("How often it agrees with EVREN", "EVREN'le ne sıklıkla aynı")}</h2>
          <Legend series={daySeries} />
          <LineChart share height={260} label={t("Agreement with EVREN per day", "Günlük EVREN uyumu")} labels={labels} series={daySeries} marks={changes}
            tip={(i) => { const d = series[i]; return (<>
              <strong>{f.day(d.day)}</strong>
              <div><i className="key key-a" />{agreeName}: {f.pct(ratio(d.agree, d.compared))} ({f.num(d.agree)}/{f.num(d.compared)})</div>
              <div><i className="key key-b" />{aloneName}: {f.pct(ratio(d.alone_agree, d.alone))} ({f.num(d.alone_agree)}/{f.num(d.alone)})</div>
              {d.models.length > 0 && <div className="muted">{t("Model", "Model")}: {d.models.join(", ")}</div>}
            </>); }} />
          <p className="muted small">{t(
            `Only pages EVREN was at least ${f.dec(data.auto_approve)} sure of are compared. EVREN is mostly right there, not always, so a disagreement is usually the local model's mistake, not surely.`,
            `Yalnız EVREN'in en az ${f.dec(data.auto_approve)} emin olduğu sayfalar karşılaştırılır. EVREN orada çoğunlukla haklıdır ama her zaman değil; yani bir ayrılık genelde, ama kesin olarak değil, yerel modelin hatasıdır.`)}</p></section>
        <section className="panel"><h2>{t("Pages compared per day", "Günde karşılaştırılan sayfa")}</h2>
          <Columns label={t("Pages compared per day", "Günlük karşılaştırılan sayfa")} labels={labels} values={series.map((d) => d.compared)}
            tip={(i) => { const d = series[i]; return (<><strong>{f.day(d.day)}</strong>
              <div>{t("Compared", "Karşılaştırılan")}: {f.num(d.compared)}</div>
              <div className="muted">{t("All guesses", "Tüm tahminler")}: {f.num(d.guesses)}</div></>); }} />
          <details className="admin-how"><summary>{t("Both charts as a table", "İki grafik tablo olarak")}</summary><div className="scroll"><table>
            <thead><tr><th>{t("Day", "Gün")}</th><th className="num">{t("Guesses", "Tahmin")}</th><th className="num">{t("Compared", "Karşılaştırılan")}</th>
              <th className="num">{agreeName}</th><th className="num">{t(`≥ ${alone}`, `≥ ${alone}`)}</th><th className="num">{aloneName}</th><th>{t("Model", "Model")}</th></tr></thead>
            <tbody>{[...series].reverse().filter((d) => d.guesses).map((d) => (
              <tr key={d.day}><td>{f.day(d.day)}</td><td className="num">{f.num(d.guesses)}</td><td className="num">{f.num(d.compared)}</td>
                <td className="num">{f.num(d.agree)} ({f.pct(ratio(d.agree, d.compared))})</td><td className="num">{f.num(d.alone)}</td>
                <td className="num">{f.num(d.alone_agree)} ({f.pct(ratio(d.alone_agree, d.alone))})</td><td className="mono small">{d.models.join(", ")}</td></tr>
            ))}</tbody>
          </table></div></details></section>
      </>))}

      {part === "alone" && (<>
        <section className="panel"><h2>{t("In real work, this period", "Gerçek işte, bu dönem")}</h2>
          <p className="muted">{t("The further right, the surer it has to be before it answers: it takes fewer pages and agrees with EVREN more often.",
            "Sağa gidildikçe cevap vermek için daha emin olması gerekir: daha az sayfaya cevap verir, EVREN'le daha sık aynı fikirde olur.")}</p>
          <Curve rows={data.thresholds} whole={data.compared} took={t("Would answer alone", "Kendi başına cevaplardı")} right={agreeName} /></section>
        {cur && <div className="two"><HeldOut title={peopleName} group={cur.human} /><HeldOut title={aiName} group={cur.ai} /></div>}
      </>)}

      {part === "models" && data.models.length > 0 && (
        <section className="panel"><h2>{t("Each training on the same exam", "Her eğitim aynı sınavda")}</h2>
          <p className="muted">{t("Every training is scored on the same fixed fifth of the domains it never learns from.",
            "Her eğitim, hiç öğrenmediği aynı sabit beşte birlik alan adı dilimiyle sınanır.")}</p>
          <Legend series={modelSeries} />
          <LineChart share label={t("Held-out accuracy per model", "Model başına ayrılmış sayfa doğruluğu")}
            labels={data.models.map((m) => f.day(m.trained_at))} series={modelSeries}
            tip={(i) => { const m = data.models[i]; return (<>
              <strong>{m.version}{m.current ? ` · ${t("current", "güncel")}` : ""}</strong>
              <div><i className="key key-a" />{peopleName}: {m.human ? `${f.pct(ratio(m.human.correct, m.human.pages))} (${f.num(m.human.correct)}/${f.num(m.human.pages)})` : "–"}</div>
              <div><i className="key key-b" />{aiName}: {m.ai ? `${f.pct(ratio(m.ai.correct, m.ai.pages))} (${f.num(m.ai.correct)}/${f.num(m.ai.pages)})` : "–"}</div>
              <div className="muted">{t(`${f.num(m.train_examples)} pages learnt`, `${f.num(m.train_examples)} sayfa öğrendi`)}</div>
              {m.macro_recall !== null && <div className="muted">{macroName}: {f.pct(m.macro_recall)}</div>}
            </>); }} />
          <div className="scroll"><table>
            <thead><tr><th>{t("Model", "Model")}</th><th>{t("Trained", "Eğitim")}</th><th className="num">{t("Learnt", "Öğrenilen")}</th>
              <th className="num">{peopleName}</th><th className="num">{aiName}</th><th className="num">{macroName}</th>
              <th className="num">{t("Balance", "Denge")}</th><th className="num">{t("Time", "Süre")}</th></tr></thead>
            <tbody>{[...data.models].reverse().map((m) => (
              <tr key={m.version}><td className="mono small">{m.version}{m.current && <> <span className="badge ok">{t("current", "güncel")}</span></>}
                {m.set_aside && <> <span className="badge" title={m.set_aside}>{m.set_aside.startsWith("exam")
                  ? t("not used: worse in the exam", "kullanılmadı: sınavda daha kötü") : t("set aside: worse in real work", "bırakıldı: gerçek işte kötü")}</span></>}</td>
                <td>{f.when(m.trained_at)}</td><td className="num">{f.num(m.train_examples)}</td>
                <td className="num">{m.human ? f.pct(ratio(m.human.correct, m.human.pages)) : "–"}</td>
                <td className="num">{m.ai ? f.pct(ratio(m.ai.correct, m.ai.pages)) : "–"}</td>
                <td className="num">{m.macro_recall !== null ? f.pct(m.macro_recall) : "–"}</td>
                <td className="num">{f.num(m.class_balance ?? 0)}</td>
                <td className="num">{m.seconds !== null ? t(`${f.num(Math.round(m.seconds))} s`, `${f.num(Math.round(m.seconds))} sn`) : "–"}</td></tr>
            ))}</tbody>
          </table></div></section>)}

      {part === "categories" && cur && (<>
        <div className="two">
          <section className="panel"><h2>{t("Finds them (recall)", "Bulma")}</h2>
            <p className="muted">{t("Of the pages in a category, how many it put there.", "Bir kategorideki sayfaların kaçını oraya koydu.")}</p>
            <BarRows limit={15} more={(k) => t(`Show all ${k}`, `Tümünü göster (${k})`)} rows={recall.map((c) => ({ key: c.category, name: categoryName(locale, c.category, undefined),
              value: ratio(c.correct, c.pages) ?? 0, text: f.pct(ratio(c.correct, c.pages)), note: t(`${f.num(c.pages)} pages`, `${f.num(c.pages)} sayfa`) }))} full /></section>
          <section className="panel"><h2>{t("Is right (precision)", "İsabet")}</h2>
            <p className="muted">{t("Of the pages it put in a category, how many belong there.", "Bir kategoriye koyduğu sayfaların kaçı gerçekten oraya ait.")}</p>
            <BarRows limit={15} more={(k) => t(`Show all ${k}`, `Tümünü göster (${k})`)} rows={recall.map((c) => ({ key: c.category, name: categoryName(locale, c.category, undefined),
              value: ratio(c.correct, c.guessed) ?? 0, text: f.pct(ratio(c.correct, c.guessed)), note: t(`${f.num(c.guessed)} guesses`, `${f.num(c.guessed)} tahmin`) }))} full /></section>
        </div>
        {data.too_small.length > 0 && <p className="muted small">{t("Too few pages to learn yet: ", "Öğrenmek için henüz az sayfa var: ")}
          {data.too_small.map((c) => categoryName(locale, c, undefined)).join(", ")}</p>}
      </>)}
    </div>
  );
}

export default function YasMama({ api }: { api: string }) {
  return <KeyGate api={api}>{() => <View api={api} />}</KeyGate>;
}
