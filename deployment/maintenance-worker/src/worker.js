// Cloudflare Worker on cat-egory.org/*: passes every request to the origin and shows the maintenance page when the
// home server cannot answer (power or internet cut, `make up`). The decisions are in fallback.js.
import page from "./maintenance.html";   // bundled as text (wrangler.jsonc, "rules")
import { handle } from "./fallback.js";

export default {
  async fetch(request, env, ctx) {
    // if this code ever throws, Cloudflare sends the request on to the origin as if there were no Worker
    ctx.passThroughOnException();
    return handle(request, { origin: (r) => fetch(r), page });
  },
};
