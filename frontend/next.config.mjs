/** API requests are proxied to the FastAPI backend so the session cookie stays same-origin.
 *  NOTE: Next.js fixes rewrite destinations at BUILD time, so API_INTERNAL_URL must be set when
 *  running `next build` (the Dockerfile passes it as a build argument). */
const API = process.env.API_INTERNAL_URL || "http://localhost:8000";
const isProd = process.env.NODE_ENV === "production";

// Next.js injects small inline bootstrap scripts, hence 'unsafe-inline' for scripts; everything else is same-origin.
// Stripe Checkout is a full-page redirect, so no Stripe origins are needed here.
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isProd ? "" : " 'unsafe-eval'"}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob: https:",
  "font-src 'self' data:",
  "connect-src 'self'",
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "object-src 'none'",
].join("; ");

/** @type {import('next').NextConfig} */
export default {
  reactStrictMode: true,
  poweredByHeader: false,
  output: "standalone",
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "Content-Security-Policy", value: csp },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
        ...(isProd ? [{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" }] : []),
      ],
    }];
  },
};
