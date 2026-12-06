# Decision records

One record per phase of the project. Each one says what was decided, what
was tried or rejected and why, how it was tested, and what it costs. Records
are not rewritten when a later one changes a decision; the later record says
what it replaces. All 29 are accepted.

Records 01 to 22 follow the original roadmap; its phase 23, the
documentation, has no record of its own. From record 24 on, the project
extends to mathematics, starting with linear algebra: maths notation (24),
reading maths from PDFs (26), computed exercises (27), and a maths
evaluation (30), which widens to every area of maths and its notation. Record 24 sets out that plan and the decisions that hold
across it. Between them, records 25 and 28 design the interface and then
refine it for reading and for finding one's way. Record 29 reads what a PDF
shows as pictures: figures and tables by the vision model, scans and
photographs by OCR.

| # | Record | What was decided | Date |
|---|---|---|---|
| 01 | [Foundation](01-foundation.md) | One PostgreSQL database with pgvector instead of a separate vector database; FastAPI and Next.js; the AI parts run locally, behind interfaces. | 2026-09-18 |
| 02 | [Environments, migrations and testing](02-environments.md) | Every schema change is an Alembic migration, checked against the models; tests run on their own database, rolled back after each test. | 2026-10-13 |
| 03 | [PDF ingestion](03-pdf-ingestion.md) | Files on disk and page text in Postgres; uploads streamed as the raw body; PyMuPDF behind a parser interface; every dependency pinned. | 2026-11-02 |
| 04 | [Chunking and the content index](04-chunking.md) | Deterministic chunks along paragraphs and headings, with ids derived from content; keyword search inside Postgres. | 2026-11-02 |
| 05 | [Local embeddings and vector search](05-embeddings.md) | fastembed on ONNX Runtime instead of Sentence Transformers, bge-small-en-v1.5, vectors on the chunk rows, an HNSW index with iterative scans. | 2026-11-07 |
| 06 | [Hybrid retrieval and reranking](06-hybrid-retrieval.md) | Keyword and semantic search fused by Reciprocal Rank Fusion, then reranked by a local cross-encoder, every stage visible. | 2026-11-07 |
| 07 | [Citations and the evidence model](07-citations.md) | One citation shape built in one place; a document's version is its file's SHA-256; "Show in page" opens the passage in its page. | 2026-11-08 |
| 08 | [The language model as a service](08-llm-service.md) | ministral-3:8b on Ollama behind one structured-output interface, with timeouts, retries and versioned, locked prompts. | 2026-11-09 |
| 09 | [Automatic document summaries](09-document-summaries.md) | Summaries written in the background into one table of generated artifacts, keyed by what they were written from; history never overwritten. | 2026-11-09 |
| 10 | [The environment's summary](10-environment-summary.md) | The subject's summary is built from the documents' summaries, and rebuilt by itself only when they change. | 2026-11-09 |
| 11 | [Concept extraction](11-concepts.md) | The model proposes concepts; the backend normalizes names by fixed rules, validates every proposal and merges by name, never by alias. | 2026-11-09 |
| 12 | [Knowledge graph](12-knowledge-graph.md) | The backend finds the pairs a passage connects; the model only picks one of six statements per pair; decisions are remembered. | 2026-11-10 |
| 13 | [Learning roadmap](13-learning-roadmap.md) | Fixed rules decide the stages and their order; the model only writes each stage's title. | 2026-11-10 |
| 14 | [Practice engine](14-practice-engine.md) | Four items per concept, each checked against its passages before it is kept; graded by the stored answer or the learner, never the model. | 2026-11-11 |
| 15 | [Learner state and spaced review](15-learner-state.md) | Each concept's state is worked out from the answers, never stored apart; reviews 1 to 32 days apart; "due" is the learner's own day. | 2026-11-11 |
| 16 | [Automatic study plan](16-study-plan.md) | Today's plan by fixed rules: strengthen, review, learn, skim, with effort estimates and a reason for each, never written by the model. | 2026-11-12 |
| 17 | [Incremental updates](17-incremental-updates.md) | Embeddings reused by text, document versions, practice kept while its passages are, and a report of what every change did. | 2026-11-14 |
| 18 | [Background processing](18-background-jobs.md) | A job table in Postgres is the queue and Redis only wakes a worker with two lanes, heartbeats, retries and cancellation. | 2026-11-14 |
| 19 | [Dashboard and product polish](19-dashboard-polish.md) | The Overview tab is the dashboard, built from the tabs' own queries; session history from the answers; shared loading and failure states. | 2026-11-14 |
| 20 | [Evaluation and benchmarking](20-evaluation.md) | A corpus written for the benchmark, 80 questions labelled by quote, four search methods compared, every number written by a script. | 2026-11-15 |
| 21 | [Reliability, security and data integrity](21-reliability.md) | An audit of eleven risks: safe names, a page limit, duplicate jobs refused by the database, an orphan sweep, structured logs with request ids. | 2026-11-15 |
| 22 | [Automated testing and CI](22-testing-and-ci.md) | mypy, coverage reported but never enforced, component tests, one end-to-end journey with a stand-in model, three CI jobs. | 2026-11-15 |
| 24 | [Maths notation](24-maths-notation.md) | Maths stored as LaTeX between `\(` `\)` and `\[` `\]`, typeset by a bundled KaTeX with trust off; the model's dollar signs moved and its JSON damage repaired; every formula checked against KaTeX's own commands; prose rules blind to formulas. | 2026-11-19 |
| 25 | [Interface design](25-interface-design.md) | Designed first in a design file kept with the code; three colours as CSS variables with a chosen light or dark theme; type, rules and marks instead of boxes and badges; one frame for phone, tablet and desktop. | 2026-11-21 |
| 26 | [Reading maths from PDFs](26-reading-maths.md) | The vision model reads a page's maths when asked, for a range of pages; a page is used only if the digits, operators and letters it shows agree with the PDF's own text, else read again in halves, else kept as it was; readings kept per file version and put in place by reading the document again; the model may quote maths, never work it out. | 2026-11-21 |
| 27 | [Computed exercises](27-computed-exercises.md) | Nine linear algebra types the backend writes from a seed, solves in exact fractions and marks; the model only picks which fit a concept, kept if the concept's passages use the type's words; new numbers every review; answers typed in cells, read exactly, never evaluated; many-form answers checked by what they must satisfy. | 2026-11-22 |
| 28 | [A refined interface](28-refined-interface.md) | The serif names, the sans carries every sentence, the monospace only labels, at 11 px or more; contents grouped as Overview, Library and Learn; Home opens on where you left off; a first-visit welcome, a guide and one note per place; each page shows one thing first; a document gets its own page for reading. | 2026-11-22 |
| 29 | [Reading figures, tables and scans](29-figures-and-scans.md) | Scans and pictures read by Tesseract as they arrive, pictures stored as one-page PDFs; figures found by their captions and read by the vision model when asked, what is written in them checked against them and every number theirs; the description shown as the model's and never a source; four faults of record 26's check fixed. | 2026-11-23 |
| 30 | [Maths evaluation](30-maths-evaluation.md) | Ten lectures across maths, typeset by TeX, so every page's perfect reading is known; 41 kinds of notation, each at least five times; the check given perfect readings and 22 kinds of planted mistake; every page read whole and in halves, the readings kept so any change is measured again without the model; search asked of three versions of the lectures; two real textbooks read but not committed; record 26's check fixed and taught to see primes, roots, big operators, accents, logic and Greek letters. | 2026-11-24 |
| 31 | [One reading](31-one-reading.md) | A document's maths and figures read by the vision model with it, after its text and before its summary, never asked for apart; every figure shown in its page as its picture, in place of its text; what is written in a figure a source for summaries, concepts and practice, the model's description in no passage; cancelling the model's job skips it and the chain goes on. | 2026-11-26 |
| 32 | [Signing in](32-authentication.md) | Every /api route behind one check, 401 without a session; accounts made only from the terminal, every one seeing the same library; scrypt hashes from the standard library; a random token in an HttpOnly, SameSite=Lax cookie, kept in the database only as its hash; the same answer for a wrong email and a wrong password; five wrong passwords lock an account for five minutes; changes from unknown pages refused; a sign-in page drawn by records 25 and 28. | 2026-12-02 |
| 33 | [Headings and emphasis](33-headings-and-emphasis.md) | A page's headings, bold and italic kept beside its plain text, so nothing read from the text changes; from the PDF's fonts, or the model's Markdown on a page whose maths was read; set in the reader's semibold and italic, never cutting a formula; Read again on Materials for documents read before. | 2026-12-04 |
| 34 | [Multiple choice keyed by its answer](34-multiple-choice-keyed-by-its-answer.md) | The model named the right option by number and sometimes counted from 0, keying one item in five one option early, which grounding could not see; it now writes the right answer in words and three wrong ones, the backend makes the options, items keyed by number are retired, and practice an earlier prompt wrote is out of date. | 2026-12-05 |
| 35 | [Multiple choice checked option by option](35-multiple-choice-checked-option-by-option.md) | After grounding, the model is asked of each option alone whether it answers the question by the item's passages; the item is kept only if its own answer is the one judged right; on the owner's 20 older items it dropped the 4 flawed ones and none of the 16 sound ones, for about 4 seconds a concept. | 2026-12-06 |

How to run the project is in [../setup.md](../setup.md); the benchmarks'
results are in [../evaluation/retrieval-benchmark.md](../evaluation/retrieval-benchmark.md)
and [../evaluation/maths-benchmark.md](../evaluation/maths-benchmark.md).
