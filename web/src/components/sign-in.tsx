"use client";

// The sign-in page (decision record 32), set like the rest of Paideia
// (records 25 and 28): one point and one action. On a desktop it is a
// spread: the headline large in the serif on the left, the form in a narrow
// ruled column on the right, and the one entry of a dictionary that names
// the app at the foot. On a tablet and a phone the three follow each other.
//
// With no account yet there is nothing to sign in to, so the column says how
// the first account is made, on the computer that runs Paideia.

import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";

import { LoadError } from "@/components/query-states";
import { button, Mark, OpenSign } from "@/components/ui";
import { safeNext, useSession, useSignIn } from "@/hooks/use-session";

// The address asked for before the sign-in page, read when it is needed
// rather than through a hook, so the page needs no suspense boundary.
function readNext() {
  return new URLSearchParams(window.location.search).get("next");
}

export function SignIn() {
  const router = useRouter();
  const session = useSession();
  const signedIn = session.isSuccess && session.data.email !== null;

  // Signed in, now or already: on to the page that asked.
  useEffect(() => {
    if (signedIn) router.replace(safeNext(readNext()));
  }, [signedIn, router]);

  if (session.isError) {
    return (
      <div className="px-5 pt-7 pb-16 tab:px-8 tab:pt-9 desk:px-24 desk:pt-11">
        <LoadError
          what="the sign-in page"
          error={session.error}
          onRetry={() => void session.refetch()}
          retrying={session.isFetching}
        />
      </div>
    );
  }
  if (!session.isSuccess || signedIn) return null;

  const firstVisit = !session.data.has_accounts;

  return (
    <div className="flex flex-1 flex-col gap-12 px-5 pt-8 pb-14 tab:gap-14 tab:px-8 tab:pt-12 desk:grid desk:grid-cols-[minmax(0,1fr)_400px] desk:grid-rows-[auto_1fr] desk:gap-x-0 desk:gap-y-14 desk:px-24 desk:pt-16 desk:pb-16">
      <section
        aria-labelledby="sign-in-heading"
        className="flex flex-col gap-5 desk:col-start-1 desk:row-start-1 desk:pr-16"
      >
        <p className="label">{firstVisit ? "Before the first visit" : "Welcome back"}</p>
        <h1
          id="sign-in-heading"
          className="display text-[48px] leading-[0.92] tracking-[-0.03em] text-balance tab:text-[64px] desk:text-[88px]"
        >
          {firstVisit ? "Your library needs a key." : "Your library is where you left it."}
        </h1>
        <p className="max-w-[34rem] text-[18px] leading-[1.5] text-ink-2 tab:text-[20px]">
          {firstVisit
            ? "Paideia keeps your library behind a password. Its first account is made on the computer that runs it, so nobody who finds this address can claim it before you."
            : "Sign in to return to your environments, today’s plan and the page you were reading."}
        </p>
      </section>

      <div className="flex w-full flex-col tab:max-w-[440px] desk:col-start-2 desk:row-span-2 desk:row-start-1 desk:max-w-none desk:border-l desk:border-rule desk:pl-14">
        {firstVisit ? (
          <FirstAccount checking={session.isFetching} onCheck={() => void session.refetch()} />
        ) : (
          <SignInForm />
        )}
      </div>

      <TheName />
    </div>
  );
}

// An input in the Broadsheet manner: no box, an ink rule underneath that
// turns orange and thickens while it has the focus.
const field =
  "w-full rounded-none border-b border-ink bg-transparent pt-1 pb-2.5 text-[20px] leading-[1.3] text-ink placeholder:text-ink-3 focus:border-b-2 focus:border-accent focus:pb-[9px] focus:outline-none";

function SignInForm() {
  const signIn = useSignIn();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [shown, setShown] = useState(false);
  const [forgotten, setForgotten] = useState(false);
  // A field left empty, said in words rather than by a grey button.
  const [missing, setMissing] = useState<string | null>(null);
  const emailRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const passwordId = useId();
  const errorId = useId();
  const forgottenId = useId();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!email.trim() || !password) {
      setMissing(!email.trim() ? "Type the email of your account." : "Type its password.");
      (!email.trim() ? emailRef : passwordRef).current?.focus();
      return;
    }
    setMissing(null);
    signIn.mutate(
      { email, password },
      // A wrong password is usually a mistyped one: back to it.
      {
        onError: () => {
          passwordRef.current?.focus();
          passwordRef.current?.select();
        },
      },
    );
  }

  const problem = missing ?? signIn.error?.message ?? null;

  return (
    <section aria-labelledby="account-heading" className="flex flex-col">
      <h2 id="account-heading" className="label border-t border-ink pt-2.5 pb-7">
        Your account
      </h2>
      <form onSubmit={submit} noValidate className="flex flex-col gap-7">
        <label className="flex flex-col gap-2.5">
          <span className="label">Email</span>
          <input
            ref={emailRef}
            type="email"
            name="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            autoFocus
            required
            className={field}
          />
        </label>

        <div className="flex flex-col gap-2.5">
          <div className="flex items-baseline justify-between gap-4">
            <label htmlFor={passwordId} className="label">
              Password
            </label>
            <button
              type="button"
              onClick={() => setShown(!shown)}
              aria-controls={passwordId}
              aria-label={shown ? "Hide password" : "Show password"}
              className="label text-ink-3 hover:text-ink"
            >
              {shown ? "Hide" : "Show"}
            </button>
          </div>
          <input
            ref={passwordRef}
            id={passwordId}
            type={shown ? "text" : "password"}
            name="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            autoComplete="current-password"
            required
            aria-invalid={signIn.isError ? true : undefined}
            aria-describedby={problem ? errorId : undefined}
            className={field}
          />
        </div>

        {problem && (
          <p id={errorId} role="alert" className="flex items-start gap-2.5 text-[15px] leading-[1.45]">
            <span className="pt-[7px]">
              <Mark />
            </span>
            <span>{problem}</span>
          </p>
        )}

        <button type="submit" disabled={signIn.isPending} className={`${button.primary} w-full py-[15px]`}>
          {signIn.isPending ? (
            "Signing in…"
          ) : (
            <>
              Sign in <span aria-hidden>→</span>
            </>
          )}
        </button>
      </form>

      <div className="mt-9 border-t border-rule pt-3.5">
        <button
          type="button"
          onClick={() => setForgotten(!forgotten)}
          aria-expanded={forgotten}
          aria-controls={forgottenId}
          className="label flex items-center gap-2 text-ink-2 hover:text-ink"
        >
          <OpenSign open={forgotten} /> Forgotten the password?
        </button>
        <div id={forgottenId} hidden={!forgotten} className="flex flex-col gap-3 pt-3.5">
          <p className="text-[15px] leading-[1.55] text-ink-2">
            A new one is set on the computer that runs Paideia, from its api folder. Setting it signs
            the account out everywhere.
          </p>
          <Command>python -m app.accounts password {email.trim() || "you@example.com"}</Command>
        </div>
      </div>
    </section>
  );
}

function FirstAccount({ checking, onCheck }: { checking: boolean; onCheck: () => void }) {
  // Asked once and still nothing: say so, rather than seem to do nothing.
  const [asked, setAsked] = useState(false);

  const steps: { number: string; text: ReactNode; command?: string }[] = [
    {
      number: "01",
      text: (
        <>
          On the computer that runs Paideia, open a terminal in its <Code>api</Code> folder, with the
          virtual environment active.
        </>
      ),
    },
    {
      number: "02",
      text: "Make the account. It asks for a password of at least six characters, twice.",
      command: "python -m app.accounts create you@example.com",
    },
    { number: "03", text: "Come back to this page and sign in with it." },
  ];

  return (
    <section aria-labelledby="first-account-heading" className="flex flex-col">
      <h2 id="first-account-heading" className="label border-t border-ink pt-2.5 pb-2">
        The first account
      </h2>
      <ol className="flex flex-col">
        {steps.map(({ number, text, command }) => (
          <li key={number} className="grid grid-cols-[2.5rem_minmax(0,1fr)] gap-y-3 border-b border-rule py-4.5">
            <span aria-hidden className="label pt-[5px] text-ink-3">
              {number}
            </span>
            <p className="text-[16px] leading-[1.55]">{text}</p>
            {command && (
              <div className="col-start-2">
                <Command>{command}</Command>
              </div>
            )}
          </li>
        ))}
      </ol>
      <div className="flex flex-col gap-3 pt-7">
        <button
          type="button"
          onClick={() => {
            setAsked(true);
            onCheck();
          }}
          disabled={checking}
          className={`${button.primary} w-full py-[15px]`}
        >
          {checking ? "Looking…" : "I have made it"}
        </button>
        {asked && !checking && (
          <p role="status" className="flex items-start gap-2.5 text-[15px] leading-[1.45]">
            <span className="pt-[7px]">
              <Mark />
            </span>
            <span>
              No account yet. The terminal says &ldquo;Made the account&rdquo; once there is one.
            </span>
          </p>
        )}
      </div>
    </section>
  );
}

// The one entry of a dictionary, at the foot of the spread: what the name
// means. Quiet on purpose: the second ink, below everything that matters.
function TheName() {
  return (
    <aside
      aria-label="The name"
      className="flex max-w-[440px] flex-col gap-2 border-t border-rule pt-3.5 desk:col-start-1 desk:row-start-2 desk:self-end desk:pr-16"
    >
      <p className="label text-ink-3">From the Greek</p>
      <p className="display text-[30px] leading-none tracking-[-0.015em] italic">paideía</p>
      <p className="text-[15px] leading-[1.55] text-ink-2">
        Upbringing and education: to the Greeks, the learning that shapes the whole person.
      </p>
    </aside>
  );
}

// A command to type, on the darker paper, in the monospace. A long one
// wraps at its spaces rather than run out of its column.
function Command({ children }: { children: ReactNode }) {
  return (
    <pre className="bg-paper-2 px-3.5 py-3 font-mono text-[13px] leading-[1.5] break-words whitespace-pre-wrap text-ink">
      <code>{children}</code>
    </pre>
  );
}

function Code({ children }: { children: ReactNode }) {
  return <code className="font-mono text-[14px]">{children}</code>;
}
