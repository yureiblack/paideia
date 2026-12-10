# 36. A page reader made for documents

Date: 2026-12-08
Status: accepted

## Context

Records 26 and 31 have the language model, ministral-3:8b, read every page
that sets maths. It writes the page as Markdown with LaTeX, and the check
compares every digit, operator and Greek letter with the PDF's own text. A
page that fails is read again in two halves, and a page that fails twice
keeps the PDF's text.

The project's owner added a 76-page linear algebra chapter, "Matrices &
Gaussian Elimination". After 5½ hours the model had read 69 pages, at about
80 seconds a page, and the owner cancelled it. Only 31 of the 69 passed the
check. The rest showed the PDF's text, where a determinant
y = |1 3; 4 6| / |1 2; 4 5| reads as a column of loose numbers and dashes.
Of the time spent, two-thirds went on pages read twice and kept as they
were. Their mistakes were the model's: digits added or dropped in matrices,
a minus sign lost.

The owner asked for a model from Hugging Face that reads maths better.

## Decision

### A small model made for reading documents reads pages

Pages are read by **OvisOCR3**, a 0.8-billion-parameter model made for one
job: a page's image in, its text in reading order as Markdown with LaTeX
out. It was released in October 2026 under Apache-2.0. Its predecessor,
OvisOCR2, had the best formula score on OmniDocBench v1.6 of the small
models in late 2026: the others were TeleOCR, PaddleOCR-VL-1.6 and GLM-OCR.
PaddleOCR-VL and GLM-OCR read a page in regions that a separate layout
model finds first, and TeleOCR also parses layout before content. The Ovis
models read a whole page in one pass, which is how the app already reads
pages.

It is served by the same Ollama as the language model, from a GGUF
conversion on Hugging Face, `hf.co/mradermacher/OvisOCR3-GGUF:Q8_0`, of
927 MB. Nothing new is installed. It is the setting `page_model`. The
provider gives it as `reader()`, a second provider on the same Ollama. The
fake models in the tests are their own readers. Ollama's health check names
either model if it is missing.

Everything else stays with ministral-3:8b: summaries, concepts, practice,
and reading figures. OvisOCR3 writes out text; it does not describe a
picture.

### It is asked in its own words

`page_transcription/v2` is the model card's document prompt, word for word,
with no system message: the model was trained on it. It writes formulas in
LaTeX, marks a picture's place with an HTML image tag, and writes tables in
HTML. The transcription now drops image tags and turns each HTML table into
rows, one a line, as it already did for Markdown tables. A cell keeps its
formatting marks, which are taken out as elsewhere.

### The check keeps its rules

Every digit, operator and Greek letter must still match the PDF's text. A
page that fails is read again, since record 37 piece by piece. A page is
read again when the reader or the prompt changes: a reading counts as done
only for the same model and prompt. The reading in use is still the newest
accepted one, so a page an earlier model read well keeps that reading if
the new one is refused.

### Figures are painted out of what the reader sees

OvisOCR3 writes out everything on the page, a figure's drawing included. On
page 26 it wrote Figure 1.7, a drawing of a matrix product, as a matrix.
The drawing's subscripts are not in the PDF's text, so the check refused
the page, though every formula on it was right.

So before a page is read, `parsing.hidden_figures` finds its figures (record
29), and the app paints them white, in the page image and in each piece
of it (record 37). The caption stays in view. The figure is shown and read on its own, as before.
Some figures are left in view:
- **A table, by its caption.** Its cells are the PDF's text, which the
  check can compare and search needs.
- **A drawing holding a sentence or more**, such as a framed box of text.
  Only a figure whose every block of text is a label (60 characters or
  fewer) is hidden, so no prose is lost.
- **A picture that is the page itself.**

A hidden figure takes the labels beside it with it. A label counts as
beside when it lies within its height and within 6 points of its side, and
a label beside such a label counts too. On page 7, Figure 1.4's
"b = [5, −2, 9]" stood 25 points to the left. Painting the figure alone cut
through it, and the model read what was left as a fraction. The check does
not ask for text in a hidden area.

### A refused page is asked again

A reading counted as done once the reader had read the page with the
prompt, refused or not, and a refused reading's text is not kept. So a
page refused before a fix to the check would have stayed refused. Now only
an accepted reading counts as done. A refused page is asked again whenever the
document is read, as Read again does, and its new reading replaces the
refused one. The check may have changed since, and the reader takes seconds
a page. An accepted page is never asked again.

### The pieces of a drawn bracket are not text

A page whose reading is refused keeps its text layer. In the chapter, a
column vector's tall brackets are drawn from pieces of the Symbol font: a
top, an extension and a bottom. The layer reads them as Adobe's private
codes, U+F8EE to U+F8FB, which no font draws, so the reader showed each
bracket as a column of boxes between the vector's numbers. The parser now
leaves out these pieces, of brackets, braces and parentheses: the Symbol
font's private codes U+F8E5 to U+F8FE, and Unicode's own U+239B to U+23AE.
It keeps the private range's ®, © and ™, which are text. A block of pieces
alone is gone. The check never counted these pieces.

A refused page's matrix is still its numbers in a row, as the layer has
them: "2 4 −2".

## Measured

On an M3 Pro with 18 GB, with Ollama on its GPU.

**The owner's 76-page chapter**, every maths page read through the app's
own code, figures hidden and halves on failure, before record 37:

| | ministral-3:8b | OvisOCR3 |
|---|---|---|
| Pages accepted | 31 of 69 (45%) | 67 of 75 (89%) |
| Time | 5½ hours for 69 pages, cancelled | 15 minutes for 75 |

Read by hand, OvisOCR3's page 1 has the determinant exactly right, and
keeps the book's own typos ("we cheek that").

8 pages were refused. Read by hand:
- **3 set a hyphen of the prose as a minus** (pages 6, 20 and 70): "the
  \(x-y\) plane".
- **5 are other mistakes of the model's:**
  - a FORTRAN listing written with `\cdot` (page 30);
  - a matrix equation written twice (page 35);
  - a "1" dropped from an elimination matrix (page 37);
  - a system of equations and its arrow left out (page 47);
  - the book's misprint "examp1es" corrected, which the check refuses on
    purpose (page 73, record 26).

Each such page kept the PDF's text whole, its every formula included, for
one mistake. Record 37 reads a refused page again piece by piece, so that a
mistake costs its piece, not the page.

**The maths benchmark** (record 30): 20 pages typeset by TeX, whose perfect
reading is known, scored by the benchmark's own comparison. OvisOCR2 was
scored the same way, outside the benchmark. The run for OvisOCR3 is in
[maths-benchmark.md](../evaluation/maths-benchmark.md).

| | ministral-3:8b | OvisOCR3 | OvisOCR2 |
|---|---|---|---|
| Pages kept whole / in halves (before record 37) / as the PDF's text | 7 / 7 / 6 | 18 / 2 / 0 | 13 / 6 / 1 |
| Formulas right, the whole page read | 775 of 860 | 831 of 860 | 817 of 860 |
| Seconds a page, as the app reads | 83 | 10 | 11 |
| Search, MRR@10, with the readings in place | 0.836 | 0.879 | |

On the PDF's text alone, search scores 0.869, and with perfect readings
0.891. ministral-3:8b's readings made search worse than no readings;
OvisOCR3's make it better.

The comparison counts a formula wrong if any token differs. Of the formulas
it counted wrong on pages OvisOCR3's reading was kept, most are the same
maths written another way:
- `\mathrm{Var}` for `\operatorname{Var}`;
- `\Longleftrightarrow`, which is what `\iff` draws;
- `^2_0` for `_0^2`;
- `p/q` for a stacked fraction.

Read by hand, its real mistakes were:
- an "R" read as "D";
- a conjugate bar added.

ministral-3:8b's were on fewer pages kept:
- a binomial's "− 1" dropped;
- a repeating decimal's bar dropped;
- absolute-value bars dropped.

The two make about as many real mistakes, while OvisOCR3 reads every page.

## Testing

- **The provider:**
  - pages are read by the page model, on the same Ollama;
  - without one, the model reads pages itself;
  - the health check names a page model not downloaded.
- **The transcription:**
  - an HTML table becomes a paragraph a row, checked like a Markdown one;
  - an image tag is no text.
- **The parser:** the pieces of a drawn bracket are not text, and no
  paragraph of them is left.
- **Reading again:** a refused page is asked again when the document is read
  again, and its reading is replaced, not added.
- **Hiding:**
  - a figure of labels is hidden, but a table and a framed box of text are
    not;
  - labels beside a figure, one beside the next, are hidden with it, and
    their text is not asked for;
  - a hidden area is white in the whole page and in a piece of it, and
    the prose stays.
- **End to end:** a page with maths and a figure is read by the page
  reader, never the language model, with its figure and the label beside it
  painted out. The reading is kept, recorded with the reader's model and
  `page_transcription/v2`.
- Each of these, done instead, fails a test:
  - painting nothing;
  - reading pages with the language model;
  - keeping the pieces;
  - counting a refused page as done.

## Consequences

- **A second model to download**, 927 MB:
  `ollama pull hf.co/mradermacher/OvisOCR3-GGUF:Q8_0`. Both models fit in
  memory together.
- **Documents read before are read again by OvisOCR3** when they are read
  again, as Read again does: every page, at about 10 seconds. Their
  accepted readings stay in use until a newer one is accepted.
- **A page the reader keeps getting wrong is asked again** each time the
  document is read, whole and in pieces (record 37).
- **The conversion is a community one.** The official weights are
  `ATH-MaaS/OvisOCR3`. The conversion was chosen because Ollama runs it with
  nothing more installed. Another can be set with `PAGE_MODEL`.
- **Text inside a hidden figure is not in the page's text.** It is in the
  figure's own reading, when that is accepted. A plot's tick labels and a
  diagram's labels are all it loses.
- **A table without a caption is hidden.** Its cells are then in the
  figure's reading, not in the page's text.
- **Some readings are not shaped like the book.** OvisOCR3 sometimes writes
  words inside a formula without `\text`, as in an aligned pair of
  equations with their labels. They show in maths italics, run together.
  The check cannot see this, since it compares characters.
