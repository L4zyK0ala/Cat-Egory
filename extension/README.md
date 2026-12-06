# Cat-Egory Guard (Browser Extension)

Zero-tracking phishing and malware protection for **Chrome, Edge, Brave and Firefox** (Manifest V3), powered by
Cat-Egory's open **CC0 1.0** confirmed threat index.

## Privacy Guarantee

- The extension makes **only one** periodic network request: `GET https://api.cat-egory.org/api/v1/feeds/guard.json`
  (hourly, cached with `ETag`), which downloads compact 8-byte SHA-256 prefixes of active confirmed threats (~20 KB).
- Every visited hostname is hashed **locally inside your browser** using Web Crypto (`SHA-256`) and checked against
  the local prefix set.
- **No browsing history, URL or hostname ever leaves your device.**

## Install

- [Chrome Web Store](https://chromewebstore.google.com/detail/cat-egory-guard/gijbgonihkfbijbbimehhlgfflngkekh) (also Brave)
- [Firefox Add-ons](https://addons.mozilla.org/firefox/addon/cat-egory-guard/)
- [Microsoft Edge Add-ons](https://microsoftedge.microsoft.com/addons/detail/category-guard/obgniimbgalccobmoejfedhkbdceadhk)

## Load Locally (Development / Testing)

- **Chrome / Edge / Brave:** Open `chrome://extensions`, enable **Developer mode**, click **Load unpacked**, and
  select this `extension/` directory.
- **Firefox:** Open `about:debugging#/runtime/this-firefox`, click **Load Temporary Add-on…**, and select
  `extension/manifest.json`.
