import "@testing-library/jest-dom/vitest";

// jsdom does not implement URLSearchParams -> URL roundtrips fully; this is a
// no-op stub so tests that build query strings stay green.
if (typeof globalThis.URLSearchParams === "undefined") {
  class URLSearchParamsStub {
    private params = new Map<string, string>();
    constructor(init?: string | Record<string, string>) {
      if (init && typeof init === "string") {
        for (const pair of init.split("&")) {
          const [k, v] = pair.split("=");
          if (k) this.params.set(k, v ?? "");
        }
      } else if (init) {
        for (const [k, v] of Object.entries(init)) this.params.set(k, v);
      }
    }
    set(k: string, v: string) { this.params.set(k, v); }
    toString() {
      return [...this.params.entries()].map(([k, v]) => `${k}=${v}`).join("&");
    }
  }
  (globalThis as unknown as { URLSearchParams: typeof URLSearchParams }).URLSearchParams =
    URLSearchParamsStub as unknown as typeof URLSearchParams;
}
