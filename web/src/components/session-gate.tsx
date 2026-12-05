"use client";

// Every page of the library needs a signed-in browser (decision record 32).
// The gate asks the API who this browser is before a page renders, and sends
// anyone signed in as nobody to the sign-in page, with the address they
// asked for so signing in brings them back. The sign-in page and the guide
// are open: the guide explains Paideia and holds nothing of anyone's.
//
// The API is what keeps the library closed; the gate only spares the page
// from asking for what it would be refused.

import { useQueryClient } from "@tanstack/react-query";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { LoadError } from "@/components/query-states";
import { markSignedOut, useSession } from "@/hooks/use-session";
import { SIGNED_OUT_EVENT } from "@/lib/api";

export const OPEN_PATHS = ["/sign-in", "/guide"];

export function isOpenPath(pathname: string) {
  return OPEN_PATHS.some((open) => pathname === open || pathname.startsWith(`${open}/`));
}

export function SessionGate({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const queryClient = useQueryClient();
  const session = useSession();
  const open = isOpenPath(pathname);
  const signedOut = session.isSuccess && session.data.email === null;

  // A request refused for want of a session: it expired, or this browser
  // was signed out elsewhere.
  useEffect(() => {
    const onSignedOut = () => markSignedOut(queryClient);
    window.addEventListener(SIGNED_OUT_EVENT, onSignedOut);
    return () => window.removeEventListener(SIGNED_OUT_EVENT, onSignedOut);
  }, [queryClient]);

  useEffect(() => {
    if (open || !signedOut) return;
    const here = `${pathname}${window.location.search}`;
    router.replace(here === "/" ? "/sign-in" : `/sign-in?next=${encodeURIComponent(here)}`);
  }, [open, signedOut, pathname, router]);

  if (open) return children;
  if (session.isError) {
    return (
      <div className="px-5 pt-7 pb-16 tab:px-8 tab:pt-9 desk:px-24 desk:pt-11">
        <LoadError
          what="your session"
          error={session.error}
          onRetry={() => void session.refetch()}
          retrying={session.isFetching}
        />
      </div>
    );
  }
  // Nothing of the library shows until the API says who is reading it.
  if (!session.isSuccess || signedOut) return null;
  return children;
}
