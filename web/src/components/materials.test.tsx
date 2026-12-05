// The Materials tab (decision record 28): each document opens on its own
// page, its menu leads to its summary, maths and figures there, a document
// being read shows the step it is at, and PDFs and pictures (decision record
// 29) are added from one button, or from the band an empty environment
// shows, several at a time.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Materials } from "@/components/materials";
import type { Document, Job, MaterialUpdate } from "@/lib/types";
import { fakeApi } from "@/test/network";

const ready: Document = {
  id: "d1",
  environment_id: "e1",
  filename: "Memory.pdf",
  size_bytes: 489_472,
  sha256: "a".repeat(64),
  status: "ready",
  error: null,
  page_count: 4,
  pages_with_text: 4,
  pages_ocr: 0,
  repaired: false,
  created_at: "2026-11-10T09:00:00Z",
  updated_at: "2026-11-10T09:01:00Z",
};

const reading: Document = {
  ...ready,
  id: "d2",
  filename: "Synchronization.pdf",
  sha256: "b".repeat(64),
  status: "processing",
  page_count: null,
  pages_with_text: null,
};

const update: MaterialUpdate = {
  id: "u2",
  kind: "added",
  document_id: "d2",
  filename: "Synchronization.pdf",
  status: "running",
  steps: [],
  report: null,
  started_at: "2026-11-22T09:00:00Z",
  finished_at: null,
};

const job = (fields: Partial<Job>): Job => ({
  id: "j1",
  kind: "read",
  title: "Reading Synchronization.pdf",
  lane: "read",
  status: "running",
  progress: 0,
  step: "Reading the document",
  error: null,
  attempts: 0,
  max_attempts: 3,
  cancel_requested: false,
  update_id: "u2",
  created_at: "2026-11-22T09:00:00Z",
  started_at: "2026-11-22T09:00:01Z",
  finished_at: null,
  not_before: null,
  ...fields,
});

function open(documents: Document[], jobs: Job[] = [], updates: MaterialUpdate[] = []) {
  const sent = fakeApi([
    { method: "GET", path: "/api/environments/e1/documents", answer: { body: documents } },
    { method: "POST", path: "/api/environments/e1/documents", answer: { status: 202, body: ready } },
    { method: "GET", path: "/api/environments/e1/jobs", answer: { body: jobs } },
    { method: "GET", path: "/api/environments/e1/updates", answer: { body: updates } },
    { method: "GET", path: "/api/documents/d1/summary", answer: { status: 404, body: {} } },
    { method: "POST", path: "/api/documents/d1/reprocess", answer: { status: 202, body: ready } },
  ]);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <Materials environmentId="e1" />
    </QueryClientProvider>,
  );
  return sent;
}

afterEach(() => window.localStorage.clear());

describe("Materials", () => {
  it("opens a document on its own page, and its summary there", async () => {
    open([{ ...ready, pages_ocr: 2 }]);

    const row = await screen.findByRole("listitem");
    expect(within(row).getByText(/^478 KB · added .* · 2 pages read from pictures$/)).toBeInTheDocument();
    expect(within(row).getByRole("link", { name: "Read Memory.pdf" })).toHaveAttribute(
      "href",
      "/environments/e1/materials/d1",
    );

    await userEvent.click(within(row).getByRole("button", { name: "More for Memory.pdf" }));

    expect(within(row).getByRole("link", { name: "Summarize" })).toHaveAttribute(
      "href",
      "/environments/e1/materials/d1?tab=summary",
    );
    // Its maths and figures are read with it, never asked for apart.
    expect(within(row).queryByRole("link", { name: /maths|figures/ })).toBeNull();
    expect(within(row).getByRole("button", { name: "Upload a new version" })).toBeInTheDocument();
    expect(within(row).getByRole("button", { name: "Delete" })).toBeInTheDocument();
    // Nothing being read: no note on the first upload.
    expect(screen.queryByRole("complementary")).toBeNull();
  });

  it("reads a document again when asked, as after a failure", async () => {
    const sent = open([ready]);

    const row = await screen.findByRole("listitem");
    await userEvent.click(within(row).getByRole("button", { name: "More for Memory.pdf" }));
    expect(within(row).queryByRole("button", { name: "Try again" })).toBeNull();
    await userEvent.click(within(row).getByRole("button", { name: "Read again" }));

    await vi.waitFor(() =>
      expect(sent.some((s) => s.method === "POST" && s.path === "/api/documents/d1/reprocess")).toBe(true),
    );
  });

  it("shows the step a document being read is at, and what happens now", async () => {
    open(
      [ready, reading],
      [job({ kind: "derive", title: "Updating from Synchronization.pdf", step: "Extracting concepts" })],
      [update],
    );

    expect(await screen.findByText(/^Two documents\.One is being read\.$/)).toBeInTheDocument();
    const steps = await screen.findByRole("list", { name: "Steps for Synchronization.pdf" });
    expect(steps.querySelector('[aria-current="step"]')).toHaveTextContent("Concepts");
    expect(
      screen.getByRole("progressbar", { name: "Updating from Synchronization.pdf" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("complementary", { name: "First upload — what happens now" }),
    ).toHaveTextContent("You can leave this page: the rail shows the progress.");
  });

  it("shows its maths and figures being read as a bar, before the reading after them", async () => {
    // The chain of an upload, queued in order: the text read, the maths and
    // figures, the text again with them, what is made from it.
    const at = (second: number) => `2026-11-22T09:00:0${second}.${second}00000Z`;
    open(
      [ready, reading],
      [
        job({ id: "j4", kind: "derive", status: "queued", created_at: at(4), title: "Updating from Synchronization.pdf" }),
        job({ id: "j3", kind: "read", status: "queued", created_at: at(3), title: "Reading Synchronization.pdf with its maths and figures" }),
        job({
          id: "j2",
          kind: "vision",
          status: "queued",
          created_at: at(2),
          title: "Reading the maths and figures of Synchronization.pdf",
        }),
      ],
      [update],
    );

    expect(
      await screen.findByRole("progressbar", {
        name: "Reading the maths and figures of Synchronization.pdf",
      }),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("progressbar")).toHaveLength(1);
    expect(screen.queryByRole("list", { name: "Steps for Synchronization.pdf" })).toBeNull();
  });

  it("offers the band when there is nothing yet, and uploads each PDF dropped on it", async () => {
    const sent = open([]);

    expect(await screen.findByText("No documents yet.")).toBeInTheDocument();
    expect(screen.getAllByLabelText("Choose a PDF or picture to upload")).toHaveLength(1);

    const band = screen.getByText("Drop PDFs or pictures here").closest("div")!.parentElement!;
    const pdf = (name: string) => new File(["%PDF-1.7"], name, { type: "application/pdf" });
    fireEvent.drop(band, {
      dataTransfer: { files: [pdf("Week 1.pdf"), new File(["hi"], "notes.txt"), pdf("Week 2.pdf")] },
    });

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "“notes.txt” is not a PDF or a picture (PNG or JPEG).",
    );
    const uploads = () =>
      sent.filter((r) => r.method === "POST" && r.path === "/api/environments/e1/documents");
    await expect.poll(() => uploads().map((r) => r.search)).toEqual([
      "?filename=Week%201.pdf",
      "?filename=Week%202.pdf",
    ]);
  });

  it("uploads several PDFs chosen at once", async () => {
    const sent = open([ready]);
    await screen.findByRole("listitem");

    await userEvent.upload(screen.getByLabelText("Choose a PDF or picture to upload"), [
      new File(["%PDF-1.7"], "Week 1.pdf", { type: "application/pdf" }),
      new File(["%PDF-1.7"], "Week 2.pdf", { type: "application/pdf" }),
    ]);

    await expect
      .poll(() => sent.filter((r) => r.method === "POST").length)
      .toBe(2);
  });

  it("uploads a picture as a picture, and refuses a file that is neither", async () => {
    const sent = open([ready]);
    await screen.findByRole("listitem");
    const input = screen.getByLabelText("Choose a PDF or picture to upload");
    expect(input).toHaveAttribute(
      "accept",
      "application/pdf,.pdf,image/png,.png,image/jpeg,.jpg,.jpeg",
    );

    await userEvent.upload(input, new File(["\x89PNG"], "Board.png", { type: "image/png" }));

    await expect
      .poll(() => sent.filter((r) => r.method === "POST").map((r) => r.search))
      .toEqual(["?filename=Board.png"]);
    const upload = vi
      .mocked(globalThis.fetch)
      .mock.calls.find(([, init]) => init?.method === "POST");
    expect(upload?.[1]?.headers).toEqual({ "Content-Type": "image/png" });

    // A picker that offers every file, as dropping one would.
    await userEvent
      .setup({ applyAccept: false })
      .upload(input, new File(["GIF89a"], "Board.gif", { type: "image/gif" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "“Board.gif” is not a PDF or a picture (PNG or JPEG).",
    );
    expect(sent.filter((r) => r.method === "POST")).toHaveLength(1);
  });
});
