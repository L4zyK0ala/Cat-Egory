/** @type {import('next').NextConfig} */
const securityHeaders = [
  // Acted on only over HTTPS (through the tunnel); browsers ignore it on plain HTTP, so the LAN address is unaffected.
  { key: "Strict-Transport-Security", value: "max-age=31536000" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];  // the Content-Security-Policy is set in proxy.ts: it depends on this container's API address

const nextConfig = {
  output: "standalone",
  poweredByHeader: false,
  reactStrictMode: true,
  // the three setup pages became one on 2026-12-31 (components/OldAnchors.tsx takes care of the "#fortigate" in old links)
  async redirects() {
    return [["/integrations", "/setup"], ["/setup/home", "/setup"], ["/business", "/setup/office"], ["/developers", "/setup/dev"]]
      .map(([source, destination]) => ({ source, destination, permanent: true }));
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
