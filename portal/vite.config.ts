/// <reference types="vitest" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Vite config for the Fany client portal (AGENTS_10).
// - dev: proxies /bff + /healthz to the local BFF (default :8089) so the SPA
//   and the gateway share an origin in development (cookies/CORS-free).
// - test: jsdom + @testing-library/react for component unit tests.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/bff": {
        target: process.env.BFF_URL ?? "http://localhost:8089",
        changeOrigin: true,
      },
      "/auth": {
        // AGENTS_16: MFA/SSO flows hit the auth service directly (the IdP).
        // Production routes these through /bff/auth/*; the contract is stable.
        target: process.env.AUTH_URL ?? "http://localhost:8093",
        changeOrigin: true,
      },
      "/healthz": {
        target: process.env.BFF_URL ?? "http://localhost:8089",
        changeOrigin: true,
      },
      "/readyz": {
        target: process.env.BFF_URL ?? "http://localhost:8089",
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: true,
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: true,
  },
});
