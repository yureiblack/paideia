// The API client: what a failed request becomes on the page, and what a
// request sends. Every section's error message and Reference come from here.

import { describe, expect, it, vi } from "vitest";

import { api, ApiError, SIGNED_OUT_EVENT } from "@/lib/api";
import { fakeApi } from "@/test/network";

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  const error = await promise.then(
    () => null,
    (e: unknown) => e,
  );
  expect(error).toBeInstanceOf(ApiError);
  return error as ApiError;
}

describe("a failed request", () => {
  it("carries the API's message, its status and its request id", async () => {
    fakeApi([
      {
        method: "GET",
        path: "/api/environments/e1",
        answer: {
          status: 404,
          body: { detail: "Environment not found", request_id: "4f2a9c1e77" },
          headers: { "X-Request-ID": "4f2a9c1e77" },
        },
      },
    ]);

    const error = await failure(api.getEnvironment("e1"));

    expect(error.status).toBe(404);
    expect(error.message).toBe("Environment not found");
    expect(error.requestId).toBe("4f2a9c1e77");
  });

  it("turns a list of invalid fields into one sentence", async () => {
    fakeApi([
      {
        method: "POST",
        path: "/api/environments",
        answer: {
          status: 422,
          body: {
            detail: [
              { loc: ["body", "name"], msg: "Field required" },
              { loc: ["body", "description"], msg: "String too long" },
            ],
          },
        },
      },
    ]);

    const error = await failure(api.createEnvironment({ name: "", description: null }));

    expect(error.message).toBe("name: Field required; description: String too long");
    expect(error.requestId).toBeNull();
  });

  it("says only the status when the answer is not JSON", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("<html>Bad gateway</html>", { status: 502 })),
    );

    const error = await failure(api.listEnvironments());

    expect(error.message).toBe("Request failed with status 502");
  });

  it("says the API could not be reached when no answer arrived", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );

    const error = await failure(api.listEnvironments());

    expect(error.status).toBe(0);
    expect(error.message).toBe("Could not reach the API. Is the backend running?");
  });
});

describe("a request", () => {
  it("sends JSON with its content type only when it has a body", async () => {
    const sent = fakeApi([
      { method: "GET", path: "/api/environments", answer: { body: [] } },
      {
        method: "POST",
        path: "/api/environments",
        answer: { status: 201, body: { id: "e1", name: "Networks" } },
      },
    ]);
    const fetch = vi.mocked(globalThis.fetch);

    await api.listEnvironments();
    await api.createEnvironment({ name: "Networks", description: null });

    // Without a content type a GET needs no CORS preflight request. Every
    // request carries the session's cookie (decision record 32).
    expect(fetch.mock.calls[0][1]).toEqual({ credentials: "include" });
    expect(fetch.mock.calls[1][1]?.credentials).toBe("include");
    expect(fetch.mock.calls[1][1]?.headers).toEqual({ "Content-Type": "application/json" });
    expect(sent[1].body).toEqual({ name: "Networks", description: null });
  });

  it("resolves to nothing for 204 No Content", async () => {
    fakeApi([{ method: "DELETE", path: "/api/environments/e1", answer: { status: 204 } }]);

    await expect(api.deleteEnvironment("e1")).resolves.toBeUndefined();
  });

  it("escapes ids placed in the path", async () => {
    const sent = fakeApi([
      { method: "GET", path: "/api/environments/a%2Fb", answer: { body: {} } },
    ]);

    await api.getEnvironment("a/b");

    expect(sent[0].path).toBe("/api/environments/a%2Fb");
  });
});

describe("a request refused for want of a session", () => {
  it("tells the page the session has ended", async () => {
    fakeApi([
      { method: "GET", path: "/api/environments", answer: { status: 401, body: { detail: "Sign in to continue." } } },
    ]);
    const heard = vi.fn();
    window.addEventListener(SIGNED_OUT_EVENT, heard);

    const error = await failure(api.listEnvironments());

    window.removeEventListener(SIGNED_OUT_EVENT, heard);
    expect(error.status).toBe(401);
    expect(heard).toHaveBeenCalledOnce();
  });

  it("but a wrong password at sign-in is only a wrong password", async () => {
    fakeApi([
      {
        method: "POST",
        path: "/api/auth/sign-in",
        answer: { status: 401, body: { detail: "That email and password do not match." } },
      },
    ]);
    const heard = vi.fn();
    window.addEventListener(SIGNED_OUT_EVENT, heard);

    const error = await failure(api.signIn({ email: "learner@example.com", password: "wrong" }));

    window.removeEventListener(SIGNED_OUT_EVENT, heard);
    expect(error.message).toBe("That email and password do not match.");
    expect(heard).not.toHaveBeenCalled();
  });
});

describe("signing out", () => {
  // A fetch whose answers wait until let go, and which records what was
  // sent, in order.
  function heldFetch() {
    const sent: string[] = [];
    const waiting: Array<() => void> = [];
    let failSignOut = false;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const { pathname } = new URL(url);
        sent.push(`${init?.method ?? "GET"} ${pathname}`);
        if (pathname === "/api/environments") {
          await new Promise<void>((resolve) => waiting.push(resolve));
        }
        if (pathname === "/api/auth/sign-out" && init?.method === "POST" && failSignOut) {
          return new Response(JSON.stringify({ detail: "Down" }), { status: 503 });
        }
        if (pathname === "/api/auth/sign-out") return new Response(null, { status: 204 });
        if (pathname === "/api/auth/sign-in") {
          return Response.json({ email: "learner@example.com", has_accounts: true });
        }
        return Response.json([]);
      }),
    );
    return {
      sent,
      answer: () => waiting.shift()?.(),
      failNextSignOut: () => (failSignOut = true),
    };
  }

  const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

  it("ends the session only after the requests on their way, and sends none after", async () => {
    // Decision record 32: a request answered after the session ended was
    // refused, as the learner left the practice page.
    const network = heldFetch();
    const onItsWay = api.listEnvironments();
    await settle();

    const signingOut = api.signOut();
    const startedAfter = api.getEnvironment("e1");
    await settle();
    expect(network.sent).toEqual(["GET /api/environments"]);

    network.answer();
    await onItsWay;
    await signingOut;
    await settle();
    expect(network.sent).toEqual(["GET /api/environments", "POST /api/auth/sign-out"]);

    // A new session lets what waited be asked.
    await api.signIn({ email: "learner@example.com", password: "right" });
    await startedAfter;
    expect(network.sent).toEqual([
      "GET /api/environments",
      "POST /api/auth/sign-out",
      "POST /api/auth/sign-in",
      "GET /api/environments/e1",
    ]);
  });

  it("sends what waited if signing out fails", async () => {
    const network = heldFetch();
    network.failNextSignOut();

    const signingOut = failure(api.signOut());
    const startedDuring = api.getEnvironment("e1");

    expect((await signingOut).status).toBe(503);
    await startedDuring;
    expect(network.sent).toEqual(["POST /api/auth/sign-out", "GET /api/environments/e1"]);
  });
});
