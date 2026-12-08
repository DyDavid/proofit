import path from "node:path";
import { loadEnvConfig } from "@next/env";
import type { NextConfig } from "next";

// Also load environment variables from the repo-root `.env` so developers
// don't have to duplicate NEXT_PUBLIC_* keys into `web/.env.local`.
loadEnvConfig(path.resolve(__dirname, ".."));

/**
 * PERSON_B_PLAN_v2.md §8.3: the browser only ever talks to its own origin.
 * `/api/*` is rewritten to the FastAPI service, so there is no CORS
 * configuration and no second origin in the client code.
 *
 * Locally this defaults to the uvicorn dev server; on Vercel it is set to the
 * Render service URL via the NEXT_PUBLIC_API_URL environment variable.
 */
const apiBaseUrl = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"
).replace(/\/+$/, "");

const isDev = process.env.NODE_ENV !== "production";

// Third-party origins the browser legitimately talks to: Supabase (auth, REST,
// realtime) and Cloudflare Turnstile (script + challenge iframe). Everything
// else is same-origin, since /api/* is proxied (see rewrites below).
// 'unsafe-inline' on script-src is required for Next's inline bootstrap and
// the JSON-LD block; moving to per-request nonces would force dynamic
// rendering of every page.
const contentSecurityPolicy = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""} https://challenges.cloudflare.com`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob: https:",
  "font-src 'self' data:",
  `connect-src 'self' https://*.supabase.co wss://*.supabase.co https://challenges.cloudflare.com${isDev ? " http://localhost:* ws://localhost:*" : ""}`,
  "frame-src https://challenges.cloudflare.com",
  "frame-ancestors 'self'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
  { key: "X-Frame-Options", value: "SAMEORIGIN" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  {
    key: "Permissions-Policy",
    value: "camera=(), microphone=(), geolocation=()",
  },
];

const nextConfig: NextConfig = {
  poweredByHeader: false,

  // Emits .next/standalone: a self-contained server.js plus only the
  // node_modules actually reachable at runtime. Required by web/Dockerfile's
  // runner stage, which powers `docker compose up` and the offline laptop
  // fallback at the defense (PERSON_B_PLAN_v2.md §5 Phase 7 task 2b).
  // Vercel ignores this and uses its own build output, so it is safe in both.
  output: "standalone",

  env: {
    NEXT_PUBLIC_SUPABASE_URL:
      process.env.NEXT_PUBLIC_SUPABASE_URL || process.env.SUPABASE_URL || "",
    NEXT_PUBLIC_SUPABASE_ANON_KEY:
      process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || "",
    NEXT_PUBLIC_TURNSTILE_SITE_KEY:
      process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY || "",
    NEXT_PUBLIC_CAMPUS_CONTACT_EMAIL:
      process.env.NEXT_PUBLIC_CAMPUS_CONTACT_EMAIL || "dydavid168@gmail.com",
    NEXT_PUBLIC_SITE_URL:
      process.env.NEXT_PUBLIC_SITE_URL ||
      process.env.SITE_URL ||
      (process.env.VERCEL_PROJECT_PRODUCTION_URL
        ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}`
        : "") ||
      (process.env.VERCEL_URL ? `https://${process.env.VERCEL_URL}` : "") ||
      "http://localhost:3001",
    NEXT_PUBLIC_GOOGLE_SITE_VERIFICATION:
      process.env.NEXT_PUBLIC_GOOGLE_SITE_VERIFICATION || "",
  },

  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },

  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${apiBaseUrl}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
