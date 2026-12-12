# 38. A long book read to the end

Date: 2026-12-11
Status: accepted

## Context

The owner added a 262-page book, *Combinatorics From Zero* (694 passages), at
02:54. In the morning nothing about it was ready: its maths was unread, and
"No concepts yet". They suspected that reading and rewriting the PDF for the
Materials tab was the slow part, and asked whether showing the PDF itself
would make each document quicker. The jobs table said otherwise:

| Job | Linear algebra chapter (76 pages) | Combinatorics book (262 pages) |
|---|---|---|
| Reading the text | under a minute | 1 minute |
| Reading the maths and figures | 16 minutes | failed after 36 seconds |
| Summary, concepts, map and roadmap | 31 minutes; once failed after 7 hours | failed after 6 hours |

Reading takes minutes. The language model's writing took the hours, and was
then lost. Three faults:

1. **One page stopped the whole reading.** The page reader caught itself in
   a loop on a page, and Ollama stopped it: "prediction aborted, token
   repeat limit reached". A model error on any page was left to the job,
   which tried again from the same page. Three attempts in 36 seconds met
   the same loop, and the book's maths was never read.
2. **Hours of writing were thrown away at the end.** A long document is
   summarized section by section, then the sections' notes are combined
   (record 08). The summary failed after about 4 hours, and the concepts
   after about 6, with "The language model's answer did not have the
   expected form". Every section done was lost with it. Asking the book's
   sections again, one at a time, showed why:

   | Section | Its prompt | Room left for the answer | Answer |
   |---|---|---|---|
   | 1 | 14,393 tokens | 1,991 | usable, in 115 s |
   | 2 | 15,530 tokens | 854 | cut off; a retry happened to be shorter |
   | 3 | 16,170 tokens | 214 | cut off, every try |
   | 4 | about as long | little | cut off, every try |

   Sections were sized at four characters a token. On this text a token is
   about 2.5 characters: the tokenizer splits digits and symbols one by one.
   The estimate gave 64 to 71% of the model's own count, so a section filled
   the 16,384-token context, and the answer was cut off however often it was
   asked. A retry only re-read the same prompt.
3. **The Mac slept.** The update began at 03:02:46. macOS went to idle sleep
   at 03:03:24, on battery, and until 09:40 woke only 61 times, for 5 to 20
   seconds each. The job advanced in those seconds. Awake, a section takes
   92 to 190 seconds.

## Decisions

### A part the reader answers nothing usable for is refused, not the document

The client now tells two failures apart. `UnusableAnswer` means the model
answered every time it was asked, but nothing usable came back: it kept
repeating itself, or its answers did not have the expected form. Any other
`LLMError` means the model could not answer at all: unreachable, too slow,
or not downloaded.

- **An unusable answer is about the page.** A page part with one is
  refused, just as the check refuses a wrong reading (record 37). A page is
  read again in pieces; a piece keeps the PDF's own text. A figure keeps its
  text. The reading goes on to the next page.
- **Any other error is about the model.** It still fails the job, which
  tries again later, since every page would fail alike.

### Parts sized by the model's tokens, and halved when full

- **A better estimate.** Tokens are estimated as letters and spaces at four
  a token, plus one for every digit and every other character. On the
  book's first three sections this came within 3% of the model's own
  count, where four characters a token gave 64 to 71% of it. For prose it
  is about the old estimate, so ordinary documents are cut as before.
- **A full context is recognised.** Ollama says when it stopped for length,
  and how many tokens it read and wrote. When those fill the context, the
  client raises `TooLong` at once: asking again cannot help.
- **A part too long is asked in halves,** down to a single passage, for the
  summary and for concepts alike.

### Notes combined in rounds; no document too long

The 20-section limit (record 09) assumed notes of about 450 tokens. A maths
book's run from 540 to 850. Notes that fit one request are combined in one
call, as before. Otherwise they are combined in groups that fit, at least
two to a group, and then the groups' results, until one is left. The prompt
is unchanged. The limit is gone: a book of any length is summarized, given
time.

### Every answer kept; a stubborn section set aside

- **Kept as it comes.** Each part's answer is kept on its summary or
  extraction as it arrives, by the passages it holds ("115-142"), and so is
  each round of combined notes. Work stopped part way, by an error or by
  the worker stopping, resumes at the first part without an answer. Each
  kept answer also refreshes the row, so a summary longer than an hour is
  never taken for abandoned while it is still being written.
- **Set aside, and said.** A section the model answers nothing usable for,
  after its tries, is left out, and the summary or the concepts come from
  the rest. Trying it again would repeat the very same requests, as their
  seeds are fixed. The update says what was left out: "Left out, as the
  model gave no usable answer: passages 115 to 170 (the model kept
  repeating itself)."

### The Mac kept awake while the worker has a job

While any job runs, the worker runs macOS's `caffeinate -i -w <its own
pid>`, as a download or a backup keeps the Mac awake:

- It is held from the first job to start until the last running one ends,
  across both lanes.
- It ends with the worker, so a worker that is killed never leaves the Mac
  awake.
- It cannot keep awake a laptop whose lid is closed on battery; macOS does
  not allow that.
- Where `caffeinate` is not found, as on a Linux server, nothing is done.
  `KEEP_AWAKE=false` turns it off.

Rejected:

- **Showing the PDF in Materials instead of the reading, to save time.** The
  reading took minutes of the hours, and the summary, concepts and practice
  need the read text anyway. Search results and citations open the read
  text at their passage; a PDF viewer opens only the page.
- **A larger context, 32,768 tokens.** Its memory comes beside the page
  reader's in 18 GB, every call slows, and a dense enough section would
  fill it too. The estimate, with halving behind it, fits any size.
- **Asking a stubborn section again with other seeds.** It doubles the time
  spent on the sections that fail, for answers that failed three times
  already. Leaving it out, and saying so, costs one stretch of the book.

## Measured

The book's whole summary, written with this code and the real model, in
memory, on the owner's Mac (M3 Pro, 18 GB):

- **Sections:** 19 by the new estimate, where the old one made 13. Every one
  was answered usably the first time it was asked: none cut off, none
  split, none left out. Each took 35 to 306 seconds, most about 100.
- **Combining:** in two rounds, three calls: two groups of notes, then the
  two together.
- **In all, 38 minutes** (2,290 s), where the night's run failed after about
  4 hours.
- **The summary:** an overview and 5 key points. Two more were dropped, as
  before, for maths their sources do not show.

The book's maths reading had failed, so its passages hold the PDF's text
layer, and the summary quotes some of it garbled ("\(\frac{\to \to}{\to
\to}\)"). Read again, with its maths read, it quotes the reading. Concept
extraction uses the same sizing, keeping and halving, but was not run on
the book here.

## Testing

- **The client:**
  - a model that keeps repeating itself, and answers that stay malformed,
    give an `UnusableAnswer`;
  - a server error, an unreachable model and a timeout do not;
  - an answer cut off by a full context raises `TooLong` after one request,
    while one cut off by its own length is asked again;
  - the estimate counts a digit or a symbol as a token.
- **Reading:**
  - a whole page and then its prose looping keeps the PDF's text there, with
    the formula read;
  - a page looped on throughout keeps its text, and the page after it is
    still read;
  - a figure looped on keeps its text, and the others are read.
- **Summaries and concepts:**
  - stopped part way, they resume at the part they stopped at, asking
    nothing kept again;
  - a stubborn section is left out and said;
  - none usable fails with the reason;
  - a part too long is asked in halves;
  - notes too long for one request are combined in rounds.
- **The worker:** one hold however many jobs overlap, released by the last;
  nothing asked when off; a job runs though `caffeinate` cannot start; the
  worker holds it exactly as long as a job; and, on a Mac, `caffeinate`
  holds macOS's idle-sleep assertion.
- **Deliberate breaks:** 22, each caught by a test. One, allowing a group of
  one notes, first made the combining loop run forever; a round that leaves
  as many parts as it began with now fails at once instead.

## Consequences

- **A long book takes about an hour of the model's time,** and the Mac stays
  awake for it, on battery too.
- **Pages read before keep their text.** A page refused, or a document whose
  maths reading failed, is asked again when the document is read again.
- **A section left out stays out.** Its summary is ready, and says what it
  left out; it is written again only for new text, a new model or a new
  prompt.
- **A long book's summary is a summary of summaries.** The detail of a
  section that only one round of combining kept can fade in the next.
