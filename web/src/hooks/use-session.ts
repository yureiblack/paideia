// Who this browser is signed in as, and signing in and out (decision record
// 32). The session is one query, ["session"], that the gate, the masthead
// and the sign-in page share.

import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { SessionState, SignInInput } from "@/lib/types";

export const sessionKey = ["session"] as const;

export function useSession() {
  // Asked again when the window regains focus (TanStack's default), so a
  // session that ended while the tab was away is noticed on return.
  return useQuery({ queryKey: sessionKey, queryFn: api.getSession, staleTime: 60_000 });
}

// Everything cached but the session: another account's view of the
// library, or a view that failed for want of a session, is not kept.
function forgetAllButSession(queryClient: QueryClient) {
  queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== sessionKey[0] });
}

export function useSignIn() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: SignInInput) => api.signIn(input),
    onSuccess: (session) => {
      forgetAllButSession(queryClient);
      queryClient.setQueryData(sessionKey, session);
    },
  });
}

// Signed out by the API (a 401): the session is gone, and so is the rest.
export function markSignedOut(queryClient: QueryClient) {
  queryClient.setQueryData<SessionState>(sessionKey, (current) => ({
    email: null,
    has_accounts: current?.has_accounts ?? true,
  }));
  forgetAllButSession(queryClient);
}

export function useSignOut() {
  return useMutation({
    // Ends the session only once the requests on their way are answered,
    // and holds any new one, so none is refused for want of it (lib/api.ts).
    mutationFn: api.signOut,
    // A whole new page, on purpose, rather than the router: nothing of the
    // library stays in memory, and what was held is never sent.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    onSuccess: () => window.location.assign("/sign-in"),
  });
}

// Where to go after signing in: the page that asked for it, only if it is
// a path in this app. Anything else, such as //elsewhere.example or a full
// address, goes home instead, so a link cannot send a learner away.
export function safeNext(next: string | null): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) {
    return "/";
  }
  if (next === "/sign-in" || next.startsWith("/sign-in?")) return "/";
  return next;
}
