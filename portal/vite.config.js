var _a, _b, _c, _d;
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
                target: (_a = process.env.BFF_URL) !== null && _a !== void 0 ? _a : "http://localhost:8089",
                changeOrigin: true,
            },
            "/auth": {
                // AGENTS_16: MFA/SSO flows hit the auth service directly (the IdP).
                // Production routes these through /bff/auth/*; the contract is stable.
                target: (_b = process.env.AUTH_URL) !== null && _b !== void 0 ? _b : "http://localhost:8093",
                changeOrigin: true,
            },
            "/healthz": {
                target: (_c = process.env.BFF_URL) !== null && _c !== void 0 ? _c : "http://localhost:8089",
                changeOrigin: true,
            },
            "/readyz": {
                target: (_d = process.env.BFF_URL) !== null && _d !== void 0 ? _d : "http://localhost:8089",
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
