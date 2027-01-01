const api = process.env.API_URL || "http://localhost:8000";
// Vercel and Netlify cannot run the app, because it needs a database and a program that sends emails all day. They show
// the public pages only, and every page that needs the app says that accounts are not open. With APP_URL, the address of
// the server that runs the real app, they send every visitor there instead.
const siteOnly = !!(process.env.VERCEL || process.env.NETLIFY);
const appUrl = siteOnly ? (process.env.APP_URL || "").trim().replace(/\/$/, "") : "";
if (appUrl && !/^https:\/\/[^/\s]+$/.test(appUrl)) throw new Error("APP_URL must look like https://clivoy.example.com");
const needsApp = ["/login", "/forgot", "/set-password", "/apply", "/report", "/opt-out/:path*", "/app/:path*", "/admin/:path*", "/a/:path*", "/b/:path*", "/book/:path*", "/embed/:path*", "/i/:path*", "/p/:path*", "/v/:path*"];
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
// Other websites may show this page inside their own.
const embed = booking.map((h) => h.key !== "Content-Security-Policy" ? h : { ...h, value: h.value.replace("frame-ancestors 'none'", "frame-ancestors *") });
const hidden = [{ key: "X-Robots-Tag", value: "noindex, nofollow" }];

/** @type {import('next').NextConfig} */
export default {
  output: siteOnly ? undefined : "standalone",
  poweredByHeader: false,
  env: { SITE_ONLY: siteOnly ? "1" : "" },
  redirects: async () => appUrl ? [{ source: "/:path*", destination: `${appUrl}/:path*`, permanent: false }] : [],
  rewrites: async () => siteOnly ? { beforeFiles: needsApp.map((source) => ({ source, destination: "/not-open" })) }
    : [{ source: "/api/:path*", destination: `${api}/api/:path*` }],
  headers: async () => [
    { source: "/:path*", headers: security },
    ...(siteOnly ? [{ source: "/:path*", headers: hidden }] : []), // search engines should find the real address
    { source: "/book/:path*", headers: booking },
    { source: "/embed/:path*", headers: embed },
    ...["/p/:path*", "/i/:path*", "/a/:path*", "/b/:path*", "/book/:path*", "/embed/:path*", "/v/:path*", "/opt-out/:path*", "/app/:path*", "/admin/:path*", "/set-password"].map((source) => ({ source, headers: hidden })),
  ],
};
