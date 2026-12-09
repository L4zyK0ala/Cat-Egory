#!/bin/sh
# Build store-ready ZIP packages for Chrome/Edge and Firefox from extension/.
set -eu

DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
OUT="$DIR/dist"
rm -rf "$OUT"
mkdir -p "$OUT/chrome" "$OUT/firefox"

# Copy shared extension files
for f in background.js i18n.js popup.html popup.js options.html options.js warning.html warning.js icons _locales; do
  cp -r "$DIR/$f" "$OUT/chrome/"
  cp -r "$DIR/$f" "$OUT/firefox/"
done

# Chrome / Edge manifest: pure MV3 service_worker, no Firefox-specific keys
python3 - "$DIR/manifest.json" "$OUT/chrome/manifest.json" "$OUT/firefox/manifest.json" <<'PY'
import json, sys
src, chrome_dst, ff_dst = sys.argv[1:4]
m = json.load(open(src, encoding="utf-8"))

chrome_m = {k: v for k, v in m.items() if k != "browser_specific_settings"}
json.dump(chrome_m, open(chrome_dst, "w", encoding="utf-8"), indent=2)

ff_m = dict(m)
ff_m["background"] = {"scripts": ["background.js"]}
json.dump(ff_m, open(ff_dst, "w", encoding="utf-8"), indent=2)
PY

(cd "$OUT/chrome" && zip -qr "$OUT/cat-egory-guard-chrome.zip" .)
(cd "$OUT/firefox" && zip -qr "$OUT/cat-egory-guard-firefox.zip" .)
rm -rf "$OUT/chrome" "$OUT/firefox"
echo "Built:"
ls -lh "$OUT"/cat-egory-guard-*.zip
