/* Cat-Egory Guard: text in the browser's language (_locales/tr, else _locales/en).
 * data-i18n sets the text, data-i18n-html static markup from our own messages, data-i18n-placeholder and
 * data-i18n-alt the attributes. */
const msg = (key, subs) => chrome.i18n.getMessage(key, subs) || key;
const LANG = msg("lang");
const num = (n) => Number(n || 0).toLocaleString(LANG);

document.documentElement.lang = LANG;
for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = msg(el.dataset.i18n);
for (const el of document.querySelectorAll("[data-i18n-html]")) el.innerHTML = msg(el.dataset.i18nHtml);
for (const el of document.querySelectorAll("[data-i18n-placeholder]")) el.placeholder = msg(el.dataset.i18nPlaceholder);
for (const el of document.querySelectorAll("[data-i18n-alt]")) el.alt = msg(el.dataset.i18nAlt);

const PROFILE_KEYS = { security: "profileSecurity", family: "profileFamily", business: "profileBusiness", custom: "profileCustom" };
const profileLabel = (mode) => msg(PROFILE_KEYS[mode] || "profileSecurity");
