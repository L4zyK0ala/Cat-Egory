import type { T } from "@/lib/i18n";

/** Who set the main category of the published sites: the AI, a person (or the community) or a rule. */
export default function WhoDecides({ origins, pct, t }: { origins: Record<string, number>; pct: (v: number) => string; t: T }) {
  const ai = origins.ai ?? 0, people = (origins.human ?? 0) + (origins.community ?? 0), rules = (origins.rule ?? 0) + (origins.source ?? 0);
  const all = ai + people + rules;
  if (all === 0) return null;
  return (<>
    <div className="share" aria-hidden="true">
      {([["ai", ai], ["people", people], ["rules", rules]] as const).map(([k, v]) => v > 0 && (
        <span key={k} className={k} style={{ flexGrow: v }}>{v / all >= 0.08 && pct(v / all)}</span>))}
    </div>
    <ul className="share-key">
      <li className="ai">{t(`The AI set it: ${pct(ai / all)}`, `Yapay zekâ belirledi: ${pct(ai / all)}`)}</li>
      <li className="people">{t(`A person set or confirmed it: ${pct(people / all)}`, `Bir kişi belirledi ya da onayladı: ${pct(people / all)}`)}</li>
      <li className="rules">{t(`A rule, such as names reserved for schools and public bodies: ${pct(rules / all)}`, `Kural, ör. okul ve kamu kurumlarına ayrılmış adlar: ${pct(rules / all)}`)}</li>
    </ul>
  </>);
}
