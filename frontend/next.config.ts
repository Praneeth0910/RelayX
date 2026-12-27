import type { NextConfig } from "next";

const target = (process.env.RELAYX_API_REWRITE_TARGET ?? "http://127.0.0.1:8000").replace(/\/+$/, "");
const parsedTarget = new URL(target);
if (!["http:", "https:"].includes(parsedTarget.protocol) || parsedTarget.username || parsedTarget.password) {
  throw new Error("RELAYX_API_REWRITE_TARGET must be an HTTP(S) origin without credentials.");
}
if (parsedTarget.pathname !== "/" || parsedTarget.search || parsedTarget.hash) {
  throw new Error("RELAYX_API_REWRITE_TARGET must be an origin only (no path, query or fragment).");
}

const nextConfig: NextConfig = {
  poweredByHeader: false,
  reactStrictMode: true,
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${target}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
