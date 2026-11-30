# Data Licence

| Data | Licence |
|---|---|
| Categorisations created by Cat-Egory (AI classification validated by our pipeline, human review, accepted community contributions) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) — attribution: "Cat-Egory contributors" |
| The taxonomy (`classification/taxonomy.yaml`) | CC BY 4.0 |
| Our own security-threat confirmations (a Cat-Egory reviewer's, our page-proof detector `cat-egory-detector`, or a finding Octryx proved on the page): the threat lists, `security.rpz`, `profile-security.*`, the MISP/RSS threat feeds and the threat dataset `threats.csv` / `threats.json` | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) — public domain, no attribution required. Block-list tools adopt CC0 more easily. Withdrawn false positives are not in the dataset. `profile-family.*` and `profile-business.*` mix in content categories and stay CC BY 4.0 |
| Data imported from third-party lists and threat feeds | The source's own licence. Stored with provenance; redistributed only where that licence allows, with its attribution. Never relicensed under CC BY. |
| Screenshots and HTML of third-party websites | Not published. Kept private for review and deleted according to the retention policy. |

> **Provider confirmation (23 November 2026):** The [EVREN](https://evren.ssyz.org.tr/) team confirmed that
> classification outputs produced with their open-weights models may be published openly under CC BY 4.0.

Every feed and API response states the licence and attribution that apply to it.

Domain names that reached Cat-Egory through a third-party list keep that list's provenance (shown per domain).
Approved lists, used only to choose which sites to scan first (their order is not republished): the Majestic
Million (© Majestic, CC BY 3.0) and the Chrome UX Report top sites for Türkiye (CrUX by Google, CC BY 4.0).
Other candidates are in `integrations/sources.yaml`.
