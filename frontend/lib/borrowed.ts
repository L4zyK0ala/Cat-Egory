// The same rule as classification/engine.py borrowed_category: a confirmed imitation has the category of whoever it
// imitates, and no threat site is a government site. The four below describe the page itself and stay.
const OWN = ["parked-domains", "illegal-gambling", "adult-content", "piracy"];
const IMITATIONS = ["phishing", "lookalike-domain"];

export function borrowed(primary: string | null | undefined, risk: string[]): boolean {
  if (!primary || risk.length === 0) return false;
  return primary === "government" || (risk.some((r) => IMITATIONS.includes(r)) && !OWN.includes(primary));
}
