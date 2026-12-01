import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Self-contained server bundle for the container image (frontend/Dockerfile).
  output: "standalone",
  devIndicators: false,
  poweredByHeader: false,
};

export default nextConfig;
