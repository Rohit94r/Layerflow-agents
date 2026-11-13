import type { NextConfig } from "next";

// On Vercel the platform routes /api and /site to the `api` service (see vercel.json).
// The rewrites below are only for running `next dev` against a local FastAPI server;
// they are baked into the build at compile time, so they must not be used on Vercel.
const localApi = process.env.API_INTERNAL_URL || "http://localhost:8000";
const usesPlatformRouting = Boolean(process.env.VERCEL);

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  reactStrictMode: true,
  async rewrites() {
    if (usesPlatformRouting) return [];
    return [
      { source: "/api/:path*", destination: `${localApi}/api/:path*` },
      { source: "/site/:path*", destination: `${localApi}/site/:path*` },
    ];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "same-origin" },
        ],
      },
    ];
  },
};

export default nextConfig;
