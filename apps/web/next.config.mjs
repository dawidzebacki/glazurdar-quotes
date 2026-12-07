import path from "node:path";

const root = path.resolve(import.meta.dirname);

/** @type {import('next').NextConfig} */
const nextConfig = {
  poweredByHeader: false,
  output: "standalone", // the Docker image runs `node server.js`
  outputFileTracingRoot: root,
  turbopack: { root },
  agentRules: false,
  experimental: { agentUpgrade: false },
};
export default nextConfig;
