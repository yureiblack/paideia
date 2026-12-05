// The sign-in page (decision record 32): the form signs in and goes on to
// the page that asked; a wrong password is said plainly and the password is
// selected to type again; with no account yet the page says how one is made.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));

import { SignIn } from "@/components/sign-in";
import { fakeApi } from "@/test/network";

const EMAIL = "learner@example.com";
const PASSWORD = "correct horse battery";

function show() {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <SignIn />
    </QueryClientProvider>,
  );
}

const signedOut = { method: "GET", path: "/api/auth/session", answer: { body: { email: null, has_accounts: true } } };

beforeEach(() => {
  replace.mockReset();
  window.history.replaceState(null, "", "/sign-in");
});

describe("SignIn", () => {
  it("signs in and goes on to the page that asked", async () => {
    window.history.replaceState(null, "", "/sign-in?next=%2Fenvironments%2Fe1%2Fpractice");
    const sent = fakeApi([
      signedOut,
      { method: "POST", path: "/api/auth/sign-in", answer: { body: { email: EMAIL, has_accounts: true } } },
    ]);
    show();

    expect(await screen.findByRole("heading", { level: 1, name: "Your library is where you left it." })).toBeVisible();
    const submit = screen.getByRole("button", { name: "Sign in" });
    await userEvent.type(screen.getByLabelText("Email"), EMAIL);
    await userEvent.type(screen.getByLabelText("Password"), PASSWORD);
    await userEvent.click(submit);

    expect(sent.find((s) => s.method === "POST")?.body).toEqual({ email: EMAIL, password: PASSWORD });
    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/environments/e1/practice"));
  });

  it("goes home rather than to an address outside the app", async () => {
    window.history.replaceState(null, "", "/sign-in?next=%2F%2Felsewhere.example");
    fakeApi([{ method: "GET", path: "/api/auth/session", answer: { body: { email: EMAIL, has_accounts: true } } }]);
    show();

    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/"));
  });

  it("says plainly when the email and password do not match", async () => {
    fakeApi([
      signedOut,
      {
        method: "POST",
        path: "/api/auth/sign-in",
        answer: { status: 401, body: { detail: "That email and password do not match." } },
      },
    ]);
    show();

    await userEvent.type(await screen.findByLabelText("Email"), EMAIL);
    const password = screen.getByLabelText("Password");
    await userEvent.type(password, "wrong password!");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("That email and password do not match.");
    expect(password).toHaveAttribute("aria-invalid", "true");
    expect(password).toHaveFocus();
    expect(replace).not.toHaveBeenCalled();
  });

  it("says which field is empty instead of sending it", async () => {
    const sent = fakeApi([signedOut]);
    show();

    const submit = await screen.findByRole("button", { name: "Sign in" });
    await userEvent.click(submit);
    expect(screen.getByRole("alert")).toHaveTextContent("Type the email of your account.");
    expect(screen.getByLabelText("Email")).toHaveFocus();

    await userEvent.type(screen.getByLabelText("Email"), EMAIL);
    await userEvent.click(submit);
    expect(screen.getByRole("alert")).toHaveTextContent("Type its password.");
    expect(screen.getByLabelText("Password")).toHaveFocus();
    expect(sent.filter((s) => s.method === "POST")).toEqual([]);
  });

  it("shows the password when asked, and hides it again", async () => {
    fakeApi([signedOut]);
    show();

    const password = await screen.findByLabelText("Password");
    expect(password).toHaveAttribute("type", "password");
    await userEvent.click(screen.getByRole("button", { name: "Show password" }));
    expect(password).toHaveAttribute("type", "text");
    await userEvent.click(screen.getByRole("button", { name: "Hide password" }));
    expect(password).toHaveAttribute("type", "password");
  });

  it("says how to set a forgotten password, for the email typed", async () => {
    fakeApi([signedOut]);
    show();

    await userEvent.type(await screen.findByLabelText("Email"), EMAIL);
    const fold = screen.getByRole("button", { name: /Forgotten the password\?/ });
    expect(fold).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(fold);

    expect(fold).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(`python -m app.accounts password ${EMAIL}`)).toBeVisible();
  });

  it("says how the first account is made when there is none", async () => {
    let made = false;
    fakeApi([
      { method: "GET", path: "/api/auth/session", answer: () => ({ body: { email: null, has_accounts: made } }) },
    ]);
    show();

    expect(await screen.findByRole("heading", { level: 1, name: "Your library needs a key." })).toBeVisible();
    expect(screen.queryByLabelText("Password")).not.toBeInTheDocument();
    expect(screen.getByText("python -m app.accounts create you@example.com")).toBeVisible();

    // Asked before the account exists: it says so.
    await userEvent.click(screen.getByRole("button", { name: "I have made it" }));
    expect(await screen.findByRole("status")).toHaveTextContent("No account yet.");

    // Asked again once it does: the form.
    made = true;
    await userEvent.click(screen.getByRole("button", { name: "I have made it" }));
    expect(await screen.findByLabelText("Password")).toBeVisible();
    expect(screen.getByRole("heading", { level: 1, name: "Your library is where you left it." })).toBeVisible();
  });
});
