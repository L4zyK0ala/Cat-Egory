# Cat-Egory Guard (Browser Extension)

Zero-tracking phishing and malware protection for **Chrome, Edge, Brave and Firefox** (Manifest V3), powered by
Cat-Egory's open **CC0 1.0** confirmed threat index.

## Privacy Guarantee

- The extension makes **only one** periodic network request:
  `GET https://api.cat-egory.org/api/v1/feeds/guard.json?format=domains` (hourly, cached with `ETag`). It downloads
  the chosen list, which is public anyway (CC0 / CC BY 4.0); nothing about your browser is sent.
- Since 0.3.0 the list is handed to the browser's own blocker (`declarativeNetRequest`): a listed site, or any of its
  subdomains, is stopped **before any request is sent to it**, and the extension's warning page is shown instead.
  0.2.x hashed each visited name and redirected the tab, so a fast site could start loading for a moment.
- **No browsing history, URL or hostname ever leaves your device.** "Proceed anyway" allows that site until the
  browser closes; the allow list in the options excludes names (and their subdomains) for good.
- The `declarativeNetRequest` permission is why the browser asks again when updating from 0.2.x ("block content on
  any page").

## Install

- [Chrome Web Store](https://chromewebstore.google.com/detail/cat-egory-guard/gijbgonihkfbijbbimehhlgfflngkekh) (also Brave)
- [Firefox Add-ons](https://addons.mozilla.org/firefox/addon/cat-egory-guard/)
- [Microsoft Edge Add-ons](https://microsoftedge.microsoft.com/addons/detail/category-guard/obgniimbgalccobmoejfedhkbdceadhk)

## Load Locally (Development / Testing)

- **Chrome / Edge / Brave:** Open `chrome://extensions`, enable **Developer mode**, click **Load unpacked**, and
  select this `extension/` directory.
- **Firefox:** Open `about:debugging#/runtime/this-firefox`, click **Load Temporary Add-on…**, and select
  `extension/manifest.json`.
