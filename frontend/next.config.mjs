const api = process.env.API_URL || "http://localhost:8000";
const dev = process.env.NODE_ENV === "development";

const security = [
  { key: "Content-Security-Policy", value: [
    "default-src 'self'", `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}`, "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:", "font-src 'self'", "connect-src 'self'", "object-src 'none'", "base-uri 'self'",
    "form-action 'self'", "frame-ancestors 'none'"].join("; ") },
  { key: "X-Content-Type-Options", value: "nosniff" },
  // Invoice links are secret, so never tell another site where the visitor came from.
  { key: "Referrer-Policy", value: "no-referrer" },
];
// Only the booking page may load the CAPTCHA from Cloudflare.
const captcha = "https://challenges.cloudflare.com";
const booking = security.map((h) => h.key !== "Content-Security-Policy" ? h
  : { ...h, value: h.value.replace("script-src 'self'", `script-src 'self' ${captcha}`) + `; frame-src ${captcha}` });
const hidden = [{ key: "X-Robots-Tag", value: "noindex, nofollow" }];

/** @type {import('next').NextConfig} */
export default {
  output: "standalone",
  poweredByHeader: false,
  rewrites: async () => [{ source: "/api/:path*", destination: `${api}/api/:path*` }],
  headers: async () => [
    { source: "/:path*", headers: security },
    { source: "/b/:path*", headers: booking },
    ...["/i/:path*", "/a/:path*", "/b/:path*", "/v/:path*", "/opt-out/:path*", "/app/:path*", "/admin/:path*", "/set-password"].map((source) => ({ source, headers: hidden })),
  ],
};
