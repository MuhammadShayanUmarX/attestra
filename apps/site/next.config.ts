import path from "node:path";
import type { NextConfig } from "next";

// Static export: the marketing site is plain HTML/CSS/JS on a CDN (docs/architecture/02-containers.md).
const nextConfig: NextConfig = {
  output: "export",
  images: { unoptimized: true },
  turbopack: {
    root: path.join(__dirname, "../.."),
    rules: {
      "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" },
    },
  },
};

export default nextConfig;
