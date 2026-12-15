"use client";
import { useCallback, useEffect, useState } from "react";
import { call } from "@/lib/client";
import KeyGate from "./KeyGate";
import { useLocale, useT } from "./LocaleProvider";
import { intl } from "@/lib/i18n";

type Row = { name: string; sites: number; turkish_sites: number; hosts: number; kinds: string[]; examples: string[] };
type Data = { days: number; since: string; turkish_only: boolean; min_sites: number; sites: number;
  turkish_sites: number; names: number; rows: Row[] };

const MIN_SITES = [1, 3, 10, 25, 100];

function download(data: Data) {
  const lines = ["name\tsites\tturkish_sites\thosts\tkinds\texamples",
    ...data.rows.map((r) => [r.name, r.sites, r.turkish_sites, r.hosts, r.kinds.join(","), r.examples.join(" ")].join("\t"))];
  const url = URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "text/tab-separated-values" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `outside-hosts-${data.days}d${data.turkish_only ? "-tr" : ""}-min${data.min_sites}.tsv`;
  a.click();
  URL.revokeObjectURL(url);
}

function View({ api }: { api: string }) {
  const t = useT();
  const locale = useLocale();
  const [days, setDays] = useState(30);
  const [minSites, setMinSites] = useState(3);
  const [turkish, setTurkish] = useState(true);
  const [data, setData] = useState<Data | null>(null);
  const [msg, setMsg] = useState("");
  const n = (v: number) => v.toLocaleString(intl(locale));

  const load = useCallback(async () => {
    setMsg("");
    const r = await call<Data>(api,
      `/api/v1/admin/trends/outside-hosts?days=${days}&min_sites=${minSites}&turkish=${turkish}&limit=500`);
    if (r.ok) setData(r.data); else setMsg(`${r.message} (${r.code})`);
  }, [api, days, minSites, turkish]);
  useEffect(() => { void load(); }, [load]);

  if (!data) return <p className="muted">{msg || t("Loading…", "Yükleniyor…")}</p>;
  return (
    <div className="stack">
      <div className="row">
        <select value={days} aria-label={t("Period", "Dönem")} onChange={(e) => setDays(Number(e.target.value))}>
          {[7, 14, 30, 90].map((d) => <option key={d} value={d}>{t(`Last ${d} days`, `Son ${d} gün`)}</option>)}
        </select>
        <select value={minSites} aria-label={t("Minimum sites", "En az site")} onChange={(e) => setMinSites(Number(e.target.value))}>
          {MIN_SITES.map((m) => <option key={m} value={m}>{t(`On ≥ ${m} sites`, `≥ ${m} sitede`)}</option>)}
        </select>
        <label><input type="checkbox" checked={turkish} onChange={(e) => setTurkish(e.target.checked)} />{" "}
          {t("Turkish sites only", "Yalnız Türk siteleri")}</label>
        {data.rows.length > 0 && (
          <button className="secondary" onClick={() => download(data)}>{t("Download TSV", "TSV indir")}</button>)}
        {msg && <span className="muted">{msg}</span>}
      </div>

      <div className="panel"><table>
        <tbody>
          <tr><td>{t("Sites measured", "Ölçülen site")}</td><td className="num">{n(data.sites)}</td></tr>
          <tr><td>{t("Of those Turkish (.tr or CrUX Türkiye)", "Bunlardan Türk (.tr ya da CrUX Türkiye)")}</td>
            <td className="num">{n(data.turkish_sites)}</td></tr>
          <tr><td>{t("Distinct outside names", "Farklı dış alan adı")}</td><td className="num">{n(data.names)}</td></tr>
        </tbody>
      </table></div>
      <p className="muted">{t(`Since ${data.since}. Showing up to 500 names, most sites first.`,
        `${data.since} tarihinden beri. En çok sitede görülen ilk 500 ad.`)}</p>

      {data.rows.length === 0 ? (
        <div className="notice">{t("No outside name reaches this many sites yet.", "Bu kadar sitede görülen bir dış alan adı henüz yok.")}</div>
      ) : (
        <div className="panel"><table>
          <thead><tr><th>{t("Name", "Ad")}</th><th className="num">{t("Sites", "Site")}</th>
            <th className="num">{t("Turkish", "Türk")}</th><th className="num">{t("Hosts", "Alt ad")}</th>
            <th>{t("Request types", "İstek türleri")}</th><th>{t("Examples", "Örnekler")}</th></tr></thead>
          <tbody>{data.rows.map((r) => (
            <tr key={r.name}><td className="mono">{r.name}</td><td className="num">{n(r.sites)}</td>
              <td className="num">{n(r.turkish_sites)}</td><td className="num">{n(r.hosts)}</td>
              <td className="muted">{r.kinds.join(", ")}</td>
              <td className="mono muted">{r.examples.join(" ")}</td></tr>
          ))}</tbody>
        </table></div>
      )}
    </div>
  );
}

export default function OutsideHosts({ api }: { api: string }) {
  return <KeyGate api={api}>{() => <View api={api} />}</KeyGate>;
}
