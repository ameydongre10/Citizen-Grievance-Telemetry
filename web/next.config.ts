import fs from "node:fs";
import path from "node:path";
import type { NextConfig } from "next";

function readRootPublicEnv(): Record<string, string> {
  const rootEnvPath = path.resolve(__dirname, "..", ".env");
  if (!fs.existsSync(rootEnvPath)) return {};
  const result: Record<string, string> = {};
  const allowedKeys = new Set([
    "NEXT_PUBLIC_API_URL",
    "NEXT_PUBLIC_DEMO_MODE",
  ]);
  for (const rawLine of fs.readFileSync(rootEnvPath, "utf-8").split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) continue;
    const eqIdx = line.indexOf("=");
    if (eqIdx <= 0) continue;
    const key = line.slice(0, eqIdx).trim();
    if (!allowedKeys.has(key)) continue;
    result[key] = line.slice(eqIdx + 1).trim();
  }
  return result;
}

const rootPublicEnv = readRootPublicEnv();

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  env: {
    NEXT_PUBLIC_API_URL:
      process.env.NEXT_PUBLIC_API_URL ??
      rootPublicEnv.NEXT_PUBLIC_API_URL ??
      "http://localhost:8000",
    NEXT_PUBLIC_DEMO_MODE:
      process.env.NEXT_PUBLIC_DEMO_MODE ??
      rootPublicEnv.NEXT_PUBLIC_DEMO_MODE ??
      "false",
  },
  turbopack: {
    root: __dirname,
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
