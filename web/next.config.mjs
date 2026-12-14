import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

export default {
  output: "export",
  devIndicators: false,
  outputFileTracingRoot: dirname(fileURLToPath(import.meta.url)),
  experimental: { cpus: 2 },
};
