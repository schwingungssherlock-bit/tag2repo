import { defineConfig } from "vitest/config";

export default defineConfig({
  ssr: {
    external: ["node:sqlite"],
  },
  test: {
    testTimeout: 30000,
    hookTimeout: 30000,
  },
});
