import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  eslint: {
    // Skip ESLint during CI/build for demo deployment.
    ignoreDuringBuilds: true,
  },
};

export default nextConfig;
