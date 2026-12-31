import type { T } from "@/lib/i18n";

/** Who set the main category of the published sites: the AI, Ahmet (the moderator), a trusted contributor or a rule. */
export default function WhoDecides({ origins, pct, t }: { origins: Record<string, number>; pct: (v: number) => string; t: T }) {
  const ai = origins.ai ?? 0, people = origins.human ?? 0, community = origins.community ?? 0, rules = (origins.rule ?? 0) + (origins.source ?? 0);
  const all = ai + people + community + rules;
  if (all === 0) return null;
  const share = (v: number) => (v / all < 0.01 ? t(`${v} sites`, `${v} site`) : pct(v / all));
  return (<>
    <div className="share" aria-hidden="true">
      {([["ai", ai], ["people", people], ["community", community], ["rules", rules]] as const).map(([k, v]) => v / all >= 0.01 && (
        <span key={k} className={k} style={{ flexGrow: v }}>{v / all >= 0.08 && pct(v / all)}</span>))}
    </div>
    <ul className="share-key">
      <li className="ai">{t(`The AI set it: ${pct(ai / all)}`, `Yapay zeka belirledi: ${pct(ai / all)}`)}</li>
      <li className="people">{t(`Ahmet set or confirmed it: ${pct(people / all)}`, `Ahmet belirledi ya da onayladı: ${pct(people / all)}`)}</li>
      {community > 0 && <li className="community">{t(`A report from a visitor: ${share(community)}`, `Ziyaretçi bildirimi: ${share(community)}`)}</li>}
      <li className="rules">{t(`A rule, such as names reserved for schools and public bodies: ${pct(rules / all)}`, `Kural, ör. okul ve kamu kurumlarına ayrılmış adlar: ${pct(rules / all)}`)}</li>
    </ul>
  </>);
}
