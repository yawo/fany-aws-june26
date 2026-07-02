// Unit tests for the BFF client: header attachment, error mapping, 401/403.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  BffError,
  clearAccessToken,
  getAccessToken,
  listDocuments,
  login,
  setAccessToken,
  submitFeedback,
} from "./bff";

const TOKEN = "tok.abc";

function fetchJson(json: unknown, status = 200): typeof fetch {
  return vi.fn(async () => ({
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 401 ? "Unauthorized" : "OK",
    headers: new Headers({ "content-type": "application/json" }),
    json: async () => json,
    text: async () => JSON.stringify(json),
  })) as unknown as typeof fetch;
}

beforeEach(() => {
  clearAccessToken();
  globalThis.fetch = vi.fn() as unknown as typeof fetch;
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("bff token storage", () => {
  it("stores and reads the access token", () => {
    setAccessToken(TOKEN);
    expect(getAccessToken()).toBe(TOKEN);
    clearAccessToken();
    expect(getAccessToken()).toBeNull();
  });
});

describe("login", () => {
  it("exchanges email + password for a token and stores it", async () => {
    globalThis.fetch = fetchJson({ access_token: TOKEN });
    const out = await login("a@b.co", "correct-horse");
    expect(out).toBe(TOKEN);
    expect(getAccessToken()).toBe(TOKEN);
  });

  it("posts credentials to /bff/auth/login", async () => {
    const f = fetchJson({ access_token: TOKEN });
    globalThis.fetch = f;
    await login("a@b.co", "correct-horse");
    const call = (f as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(call[0]).toBe("/bff/auth/login");
    expect(JSON.parse((call[1] as RequestInit).body as string)).toEqual({
      email: "a@b.co",
      password: "correct-horse",
    });
  });

  it("throws BffError on non-200", async () => {
    globalThis.fetch = fetchJson({ detail: "bad creds" }, 401);
    await expect(login("u@b.co", "wrong")).rejects.toMatchObject({
      name: "BffError",
      status: 401,
    });
  });
});

describe("auth header attachment", () => {
  it("sends Authorization: Bearer when a token is present", async () => {
    setAccessToken(TOKEN);
    const f = fetchJson({ documents: [] });
    globalThis.fetch = f;
    await listDocuments("d1");
    const call = (f as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    const init = call[1] as RequestInit;
    const headers = new Headers(init.headers);
    expect(headers.get("Authorization")).toBe(`Bearer ${TOKEN}`);
  });

  it("omits the header when no token is stored", async () => {
    const f = fetchJson({ documents: [] });
    globalThis.fetch = f;
    await listDocuments("d1");
    const call = (f as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    const init = call[1] as RequestInit;
    const headers = new Headers(init.headers);
    expect(headers.get("Authorization")).toBeNull();
  });
});

describe("error mapping", () => {
  it("maps 401 to BffError with status 401", async () => {
    globalThis.fetch = fetchJson({ detail: "missing" }, 401);
    await expect(listDocuments("d1")).rejects.toMatchObject({
      name: "BffError",
      status: 401,
    });
  });

  it("maps 403 to BffError with status 403", async () => {
    globalThis.fetch = fetchJson({ detail: "cross-deal" }, 403);
    await expect(submitFeedback({
      target_ulid: "x",
      decision: "rejected",
      reason: "r",
      analyst_id: "a",
    })).rejects.toMatchObject({ name: "BffError", status: 403 });
  });

  it("BffError carries the detail message", async () => {
    globalThis.fetch = fetchJson({ detail: "custom message" }, 422);
    try {
      await listDocuments("d1");
    } catch (err) {
      expect(err).toBeInstanceOf(BffError);
      expect((err as BffError).message).toBe("custom message");
    }
  });
});
