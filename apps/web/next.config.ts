import type { NextConfig } from "next";

const api = process.env.API_INTERNAL_URL || "http://localhost:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  agentRules: false,
  experimental: { agentUpgrade: false },
  reactStrictMode: true,
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${api}/api/:path*` },
      { source: "/site/:path*", destination: `${api}/site/:path*` },
    ];
  },
  // The rooms live under /teams. Keep the older /rooms links (bookmarks, emails, the previous dashboard) working.
  async redirects() {
    return [
      { source: "/rooms", destination: "/teams", permanent: true },
      { source: "/rooms/:team", destination: "/teams/:team", permanent: true },
      { source: "/rooms/:team/:agent", destination: "/teams/:team/:agent", permanent: true },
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
