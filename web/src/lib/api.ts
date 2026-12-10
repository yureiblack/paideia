// One function per backend endpoint. Components never call fetch directly:
// they go through the hooks in src/hooks, which go through these.

import { API_BASE_URL } from "@/lib/config";
import type {
  Document,
  DocumentPage,
  ConceptInventory,
  CurrentSummary,
  Environment,
  EnvironmentInput,
  EnvironmentPatch,
  EnvironmentSummaryState,
  GraphState,
  Job,
  MaterialUpdate,
  Neighbourhood,
  AttemptInput,
  AttemptResult,
  PracticeItem,
  PracticeOverview,
  PracticeSession,
  RoadmapState,
  StudyPlan,
  SearchResponse,
  SessionState,
  SignInInput,
  SourcePreview,
} from "@/lib/types";

// A failed request, carrying the HTTP status so callers can tell "not found"
// apart from "the server is down". Status 0 means no response arrived at all.
// requestId is the id the API gave the request, shown beside the error so it
// can be found in the server's logs (decision record 21).
export class ApiError extends Error {
  readonly status: number;
  readonly requestId: string | null;

  constructor(status: number, message: string, requestId: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.requestId = requestId;
  }
}

type ValidationProblem = { loc: (string | number)[]; msg: string };

// FastAPI reports errors in two shapes: {"detail": "Environment not found"},
// or for invalid input a list of problems, each naming the field at fault.
// Both become one readable sentence.
async function errorMessage(response: Response): Promise<string> {
  try {
    const { detail } = (await response.json()) as {
      detail?: string | ValidationProblem[];
    };
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((problem) => `${problem.loc.at(-1)}: ${problem.msg}`)
        .join("; ");
    }
  } catch {
    // The body was not JSON; fall through to the generic message.
  }
  return `Request failed with status ${response.status}`;
}

// Said on the window when the API refuses a request for want of a session
// (decision record 32): it expired, or this browser was signed out
// elsewhere. The session gate hears it and goes to the sign-in page.
export const SIGNED_OUT_EVENT = "paideia-signed-out";

// Signing out ends the session only once no request that needs it is on its
// way: the API refuses one that arrives after (401), and the page, though
// leaving, would hear the session end under it. So while signing out, a new
// request waits, and is never sent once the page has gone to sign in; the
// requests already sent are answered first. If signing out fails, or a new
// session begins, the requests waiting are sent. Requests to /api/auth/ need
// no session, and never wait.
const inFlight = new Set<Promise<unknown>>();
let hold: { over: Promise<void>; end: () => void } | null = null;

function endHold() {
  hold?.end();
  hold = null;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (path.startsWith("/api/auth/")) return send<T>(path, init);
  while (hold) await hold.over;
  const sent = send<T>(path, init);
  inFlight.add(sent);
  try {
    return await sent;
  } finally {
    inFlight.delete(sent);
  }
}

async function signOut(): Promise<void> {
  let end = () => {};
  const over = new Promise<void>((resolve) => (end = resolve));
  hold = { over, end };
  try {
    await Promise.allSettled([...inFlight]);
    await send<void>("/api/auth/sign-out", { method: "POST" });
  } catch (error) {
    endHold();
    throw error;
  }
}

async function send<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    // credentials: the session's cookie goes with every request, to an API
    // on another port or host of the same site.
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, credentials: "include" });
  } catch {
    // fetch only throws when no response arrived: the API is down or
    // unreachable. The browser's own wording, "Failed to fetch", says nothing
    // useful to a reader, so replace it.
    throw new ApiError(0, "Could not reach the API. Is the backend running?");
  }
  // A wrong password at sign-in is a 401 too, but not a session ending.
  if (response.status === 401 && !path.startsWith("/api/auth/")) {
    window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
  }
  if (!response.ok) {
    throw new ApiError(
      response.status,
      await errorMessage(response),
      response.headers.get("X-Request-ID"),
    );
  }
  // 204 No Content has no body to parse.
  return (response.status === 204 ? undefined : await response.json()) as T;
}

// A request carrying JSON. Only requests with a body declare a content type:
// leaving it off GET and DELETE spares the browser a CORS preflight request.
function withJson(method: string, body: unknown): RequestInit {
  return {
    method,
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json" },
  };
}

const environmentPath = (id: string) =>
  `/api/environments/${encodeURIComponent(id)}`;
const documentPath = (id: string) =>
  `/api/documents/${encodeURIComponent(id)}`;

// An upload's content type: the file's own, a PDF or a PNG or JPEG picture,
// which the API turns into a one-page PDF. A file the browser cannot type
// (some systems leave .pdf untyped) goes as a PDF; the API checks the bytes
// either way.
const uploadType = (file: File) => ({ "Content-Type": file.type || "application/pdf" });

// A figure's picture, with its caption, as the API draws it from the
// document's file. Addresses for an <img>, not requests: the browser fetches
// one only once the picture is near the screen. A figure read, by its
// reading, as search shows it:
export const figureImageUrl = (figureId: string) =>
  `${API_BASE_URL}/api/figures/${encodeURIComponent(figureId)}/image`;

// A figure in its page, by its key, for one version of the file (its
// SHA-256), so a new version is a new address (decision record 31).
export const pageFigureUrl = (documentId: string, key: string, version: string) =>
  `${API_BASE_URL}${documentPath(documentId)}/figures/${encodeURIComponent(key)}/image?version=${encodeURIComponent(version)}`;

export const api = {
  // Signing in and out (decision record 32). The session's cookie is set
  // and cleared by the API; the page never sees it.
  getSession: () => request<SessionState>("/api/auth/session"),

  signIn: async (input: SignInInput) => {
    const session = await request<SessionState>(
      "/api/auth/sign-in",
      withJson("POST", input),
    );
    endHold(); // a new session: what waited can be asked
    return session;
  },

  signOut,

  listEnvironments: () => request<Environment[]>("/api/environments"),

  getEnvironment: (id: string) => request<Environment>(environmentPath(id)),

  createEnvironment: (input: EnvironmentInput) =>
    request<Environment>("/api/environments", withJson("POST", input)),

  updateEnvironment: (id: string, patch: EnvironmentPatch) =>
    request<Environment>(environmentPath(id), withJson("PATCH", patch)),

  deleteEnvironment: (id: string) =>
    request<void>(environmentPath(id), { method: "DELETE" }),

  getEnvironmentSummary: (environmentId: string) =>
    request<EnvironmentSummaryState>(`${environmentPath(environmentId)}/summary`),

  // Bring the environment's summary up to date, or try again after a failure.
  requestEnvironmentSummary: (environmentId: string) =>
    request<EnvironmentSummaryState>(`${environmentPath(environmentId)}/summary`, {
      method: "POST",
    }),

  getConcepts: (environmentId: string) =>
    request<ConceptInventory>(`${environmentPath(environmentId)}/concepts`),

  requestConcepts: (documentId: string) =>
    request<unknown>(`${documentPath(documentId)}/concepts`, { method: "POST" }),

  getGraph: (environmentId: string) =>
    request<GraphState>(`${environmentPath(environmentId)}/graph`),

  // Bring the graph up to date, or try again after a failure.
  requestGraph: (environmentId: string) =>
    request<GraphState>(`${environmentPath(environmentId)}/graph`, {
      method: "POST",
    }),

  getNeighbourhood: (conceptId: string) =>
    request<Neighbourhood>(
      `/api/concepts/${encodeURIComponent(conceptId)}/neighbourhood`,
    ),

  getRoadmap: (environmentId: string) =>
    request<RoadmapState>(`${environmentPath(environmentId)}/roadmap`),

  // Write the titles of the roadmap's current stages, or try again.
  requestRoadmap: (environmentId: string) =>
    request<RoadmapState>(`${environmentPath(environmentId)}/roadmap`, {
      method: "POST",
    }),

  // until: the end of the learner's day, so "due today" is their today.
  getPractice: (environmentId: string, until: string) =>
    request<PracticeOverview>(
      `${environmentPath(environmentId)}/practice?until=${encodeURIComponent(until)}`,
    ),

  // The last practice sessions, newest first.
  getPracticeHistory: (environmentId: string) =>
    request<PracticeSession[]>(`${environmentPath(environmentId)}/practice/history`),

  // Write practice items for these concepts, in the background.
  preparePractice: (environmentId: string, conceptIds: string[]) =>
    request<PracticeOverview>(
      `${environmentPath(environmentId)}/practice`,
      withJson("POST", { concept_ids: conceptIds }),
    ),

  // A session: the items of the concepts due today, or with concept ids (a
  // stage) theirs.
  getPracticeSession: (environmentId: string, until: string, conceptIds?: string[]) => {
    const query = new URLSearchParams({ until });
    for (const id of conceptIds ?? []) query.append("concept_id", id);
    const suffix = `?${query}`;
    return request<PracticeItem[]>(
      `${environmentPath(environmentId)}/practice/session${suffix}`,
    );
  },

  answerItem: (itemId: string, input: AttemptInput) =>
    request<AttemptResult>(
      `/api/learning-items/${encodeURIComponent(itemId)}/attempts`,
      withJson("POST", input),
    ),

  // Today's plan; until is the end of the learner's day, minutes an
  // optional time budget.
  getPlan: (environmentId: string, until: string, minutes: number | null) => {
    const query = new URLSearchParams({ until });
    if (minutes) query.set("minutes", String(minutes));
    return request<StudyPlan>(`${environmentPath(environmentId)}/plan?${query}`);
  },

  // Changes to the material, newest first, each with its steps and report.
  listUpdates: (environmentId: string) =>
    request<MaterialUpdate[]>(`${environmentPath(environmentId)}/updates`),

  // A new version of a document, as the raw file body, like an upload.
  uploadNewVersion: (documentId: string, file: File) =>
    request<Document>(`${documentPath(documentId)}/versions`, {
      method: "POST",
      body: file,
      headers: uploadType(file),
    }),

  // Background work: queued and running first, then the latest finished.
  listJobs: (environmentId: string) =>
    request<Job[]>(`${environmentPath(environmentId)}/jobs`),

  cancelJob: (jobId: string) =>
    request<Job>(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, { method: "POST" }),

  // Whether a worker is running: rejects with the reason when none is.
  workerHealth: () => request<{ status: string; workers: number }>("/health/worker"),

  listDocuments: (environmentId: string) =>
    request<Document[]>(`${environmentPath(environmentId)}/documents`),

  // The PDF or picture travels as the raw request body, not inside a form,
  // so the backend can stop an oversized upload part-way. The browser
  // announces the file's size up front, which lets it refuse one before any
  // byte is sent.
  uploadDocument: (environmentId: string, file: File) =>
    request<Document>(
      `${environmentPath(environmentId)}/documents?filename=${encodeURIComponent(file.name)}`,
      {
        method: "POST",
        body: file,
        headers: uploadType(file),
      },
    ),

  getPages: (documentId: string) =>
    request<DocumentPage[]>(`${documentPath(documentId)}/pages`),

  reprocessDocument: (documentId: string) =>
    request<Document>(`${documentPath(documentId)}/reprocess`, {
      method: "POST",
    }),

  // The document's current summary, or null if none has been asked for.
  getSummary: async (documentId: string) => {
    try {
      return await request<CurrentSummary>(`${documentPath(documentId)}/summary`);
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    }
  },

  // Make sure the document has a summary: returns it if ready, otherwise the
  // waiting one, which the server then writes in the background.
  requestSummary: (documentId: string) =>
    request<CurrentSummary>(`${documentPath(documentId)}/summary`, {
      method: "POST",
    }),

  deleteDocument: (documentId: string) =>
    request<void>(documentPath(documentId), { method: "DELETE" }),

  getPreview: (chunkId: string) =>
    request<SourcePreview>(`/api/chunks/${encodeURIComponent(chunkId)}/preview`),

  // debug asks for every candidate and its score at each stage.
  search: (environmentId: string, query: string, debug = false) =>
    request<SearchResponse>(
      "/api/search",
      withJson("POST", { environment_id: environmentId, query, debug }),
    ),
};
