# Writing for the site and the README

Cat-Egory is one person's project, built with a lot of AI help. The copy should sound like that person, not like a
generated landing page. These rules apply to every visible string (`t("English", "Türkçe")` pairs), the README and
release notes. Admin pages may be terser but follow the same rules.

## Say what is true, then stop

- Every claim must match the code. Threat flags come only from Ahmet, Octryx page proof or the page-proof
  detector (`OWN_THREAT_SOURCES`). Rules (registry allocation, betting mirror) set categories, not flags. There are
  **no licensed third-party threat sources**: outside lists only produce candidates. Do not write "licensed source/list" for flags or categories.
- State the AI's share plainly. Most main categories are set by the AI; Ahmet checks samples, unsure answers,
  look-alikes and threats. Do not imply more human review than there is.
- The site has one moderator. Use the name: "Ahmet onayladı", "Confirmed by Ahmet", not "a reviewer" or "a person". Reports that a
  trusted contributor's account applied are "community", never Ahmet. Software documents and the admin console keep "reviewer".
- Prefer a number or an example over an adjective: "Ahmet decided 2,362 of the active flags" beats "carefully
  human-verified".
- Explain once, where it matters. Do not repeat the same disclaimer in every box, and do not repeat the same card on
  two pages.

## Turkish

- Write Turkish first when the text is mainly for Turkish readers, then translate to English. Text translated from
  English reads translated.
- No semicolons. Split into two sentences, or use a comma or "ama", "çünkü", "yani".
- Headings in sentence case: "Bir yanlışlık mı var?", not "Bir Yanlışlık mı Var?". Proper names keep their capitals
  (Cat-Egory, Octryx, EVREN, Yaş Mama, AdGuard Home).
- Write "zeka", not "zekâ".
- Aim for sentences under about 20 words. One idea per sentence.
- Use "ben" where Ahmet speaks for himself (About, contact). Use the impersonal or "Cat-Egory" elsewhere; avoid a
  corporate "biz".

## Both languages

- No adjective or verb triplets for rhythm ("use, audit and build on", "open, independent and transparent"). Keep
  the one that carries the meaning.
- No grids of three or four slogan cards ("Why X?", "What we stand for"). Use a short paragraph or a plain list.
- No slogans that cannot be checked ("Nothing is ever relabelled silently", "never", "always") unless the code
  enforces it, and then say how.
- No emoji in headings, tables or the README.
- No "Moreover", "Furthermore", "In today's world", "seamless", "robust", "powerful", "cutting-edge"; in Turkish
  no "günümüzde", "sorunsuz", "güçlü", "son teknoloji".
- Parenthetical asides only when the reader needs them right there; otherwise drop them or move them to the page
  that explains the subject.

## Who writes what

- The About page and the home page lead are Ahmet's own words. An assistant may fix spelling and facts, not rewrite
  them.
- Mechanical copy (labels, help text, error messages) can be drafted by an assistant, following this file.
