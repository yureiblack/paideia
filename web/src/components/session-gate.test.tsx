// The session gate (decision record 32): no page of the library shows until
// the API says who is reading; anyone signed in as nobody goes to the sign-in
// page with the address they asked for; a request refused later for want of
// a session does the same; the sign-in page and the guide stay open.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const replace = vi.fn();
let pathname = "/environments/e1";
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }), usePathname: () => pathname }));

import { isOpenPath, SessionGate } from "@/components/session-gate";
import { safeNext } from "@/hooks/use-session";
import { api } from "@/lib/api";
import { fakeApi } from "@/test/network";

function show() {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <SessionGate>
        <p>The library</p>
      </SessionGate>
    </QueryClientProvider>,
  );
}

const session = (email: string | null) => ({
  method: "GET",
  path: "/api/auth/session",
  answer: { body: { email, has_accounts: true } },
});

beforeEach(() => {
  replace.mockReset();
  pathname = "/environments/e1";
  window.history.replaceState(null, "", "/environments/e1?tab=2");
});

describe("SessionGate", () => {
  it("shows the page to a signed-in browser", async () => {
    fakeApi([session("learner@example.com")]);
    show();

    expect(await screen.findByText("The library")).toBeVisible();
    expect(replace).not.toHaveBeenCalled();
  });

  it("sends a browser signed in as nobody to sign in, and back afterwards", async () => {
    fakeApi([session(null)]);
    show();

    await vi.waitFor(() =>
      expect(replace).toHaveBeenCalledWith("/sign-in?next=%2Fenvironments%2Fe1%3Ftab%3D2"),
    );
    expect(screen.queryByText("The library")).not.toBeInTheDocument();
  });

  it("sends home's visitor to sign in with no address to return to", async () => {
    pathname = "/";
    window.history.replaceState(null, "", "/");
    fakeApi([session(null)]);
    show();

    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/sign-in"));
  });

  it("closes the page when a request is refused for want of a session", async () => {
    fakeApi([
      session("learner@example.com"),
      { method: "GET", path: "/api/environments", answer: { status: 401, body: { detail: "Sign in to continue." } } },
    ]);
    show();
    expect(await screen.findByText("The library")).toBeVisible();

    await api.listEnvironments().catch(() => null);

    await vi.waitFor(() => expect(screen.queryByText("The library")).not.toBeInTheDocument());
    expect(replace).toHaveBeenCalledWith("/sign-in?next=%2Fenvironments%2Fe1%3Ftab%3D2");
  });

  it("says so when the API cannot be reached", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    show();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load your session: Could not reach the API.",
    );
    expect(screen.queryByText("The library")).not.toBeInTheDocument();
  });

  it("leaves the sign-in page and the guide open", async () => {
    pathname = "/guide";
    fakeApi([session(null)]);
    show();

    expect(screen.getByText("The library")).toBeVisible();
    expect(isOpenPath("/sign-in")).toBe(true);
    expect(isOpenPath("/environments/e1")).toBe(false);
    expect(isOpenPath("/guidebook")).toBe(false);
    expect(replace).not.toHaveBeenCalled();
  });
});

describe("safeNext", () => {
  it("keeps a path in this app", () => {
    expect(safeNext("/environments/e1/practice?stage=2")).toBe("/environments/e1/practice?stage=2");
  });

  it.each([null, "", "https://elsewhere.example", "//elsewhere.example", "/\\elsewhere.example", "/sign-in", "/sign-in?next=%2F"])(
    "goes home instead of %s",
    (next) => {
      expect(safeNext(next)).toBe("/");
    },
  );
});
