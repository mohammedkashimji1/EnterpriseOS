import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

process.env.NEXT_TELEMETRY_DISABLED = "1";

export default {
  output: "export",
  devIndicators: false,
  outputFileTracingRoot: dirname(fileURLToPath(import.meta.url)),
  experimental: { cpus: 2 },
};
