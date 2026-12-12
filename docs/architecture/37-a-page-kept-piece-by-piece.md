# 37. A page kept piece by piece

Date: 2026-12-10
Status: accepted; a part the reader answers nothing usable for is refused like one the check refuses, by [38](38-a-long-book-read-to-the-end.md)

## Context

Record 36 has OvisOCR3 read every page that sets maths, and the check
compare what it read with the PDF's own text. On the owner's 76-page linear
algebra chapter, 8 of 75 pages were refused. A page that fails is read
again in two halves (record 26). If the halves fail too, the page keeps the
PDF's text whole.

Each of the 8 was refused for one mistake: a dropped "1" in one matrix, an
equation written twice, the book's misprint "examp1es" corrected. For that
one mistake, every formula on the page showed as the PDF's text. On page 6
a column of three vectors showed as loose numbers between columns of boxes,
though the model had read it right.

Three of the 8 set a hyphen of the prose as a minus: "the \(x-y\) plane".
A draft of record 36 had the check excuse that minus. The owner rejected it
as patching the model's mistakes: it suited the check to one habit of the
model, and left every other mistake costing the whole page.

The cause is that a page is all or nothing. Halves have the same fault, in
two larger pieces.

## Decision

### A refused page is read again piece by piece

When the check refuses the page read whole, `parsing.page_pieces` cuts it
into pieces, and each is read and checked on its own. This replaces the
halves.

**Where it is cut.** The page is drawn in grey at 144 dots per inch, its
hidden figures painted white (record 36), and cut only along rows with no
ink in them. So no line of text, formula or tall bracket is cut through.
Rows of ink are kept together in three cases:
- **The lines of one block of text**, so a paragraph is never cut.
- **A line drawn across them, or within 4 points.** A fraction's bar joins
  its numerator and denominator, and a bracket drawn as lines joins its
  rows. A drawing taller than a third of the page is a frame or a rule
  down the side, and joins nothing.
- **Rows of maths within 3 points**, each holding text in a maths font.
  TeX sets a big operator's limits 1 to 2 points above and below it, each
  a block of text of its own. The first cut, without this rule, parted
  two sums in the maths benchmark from their limits: each piece agreed
  with its own text, so the check could not see it, but the sum was shown
  in three lines. Prose set as close is still cut.
- **Ink with no text in it** joins ink within 4 points: a bracket's top
  piece, set in a font of its own, joins its formula.

On the chapter's 76 pages this gives 1,212 pieces, at most 26 on a page,
in 3 seconds. Only one piece is taller than 200 points.

**What each piece is checked against.** A piece owns a band across the
page, from halfway to the piece above to halfway to the one below. A block
of text belongs to the piece whose band holds its centre, so every block
is in exactly one piece. `parsing.page_layer` takes the band and gives only
those blocks, split as for a whole page. The check's rules are unchanged.
One thing is still the whole page's to say: which symbols the page records
at all (record 30). A root drawn as a picture on this page is not
compared, but a root added to a piece where the page records roots
elsewhere is.

**How it is read.** A piece is shown at 200 dots per inch, its ink with 3
points of white around it, figures painted out, with the same prompt as a
whole page. A piece with nothing a reading must have, such as a running
header or a page number, is not read.

**What a refused piece shows.** A piece the check refuses keeps the PDF's
own text, and nothing else does. The text is the parser's own paragraphs
whose centre lies in the piece's band (`parsing.text_layer_page`), as the
page shows them when it is not read, figure labels left out. A word broken
at a line's end is rejoined by the words of the document's other pages, as
when the whole document is parsed. The pieces are joined in order, each
its own paragraphs.

**Accepted, or not.** The page is accepted if any piece agrees, and
`reason` then names each piece that keeps the PDF's text, and why. The
update says "Page 6 keeps the PDF's own text in places." A page none of
whose pieces agree is refused as before, and keeps its text layer.

The model's own layout mode was tried first. OvisOCR3 can write a page as a
list of regions with their boxes, and a refused region could be read again
alone. Its boxes were too loose to find each region's text by: on page 20
many lay where the PDF has no text, so right formulas looked wrong. Cutting
along the PDF's own blank rows needs no coordinates from the model, and
the model's layout mode took 15 to 23 seconds a page against 10.

### The check reads LaTeX as it is drawn

The hyphen exception is gone; the check excuses nothing. Read in pieces,
the model's correct answers showed three places where the check misread
LaTeX. Each fix is about what a reading shows, not about the model:
- **`\operatorname{Ill-conditioned}` draws a hyphen.** amsmath sets a
  hyphen in an operator's name as a hyphen, and so does KaTeX; the check
  counted a minus. `\mathrm{a-b}` still shows a minus, as it should.
- **A hyphen between two formulas is the prose's.** "the \(x\)-\(y\)
  plane" shows "x-y" with a hyphen, as the book has it. A hyphen after a
  formula and before a word was already the prose's (record 30). A minus
  is set inside a formula, so "the \(x-y\) plane" is still refused: it
  shows a minus sign the book does not have.
- **LaTeX's text styles in prose are emphasis.** Read alone, the reader
  writes italics as LaTeX does: `\textit{...}`, `\emph{...}`,
  `{\it ...}`, and `\textbf{...}` or `{\bf ...}` for bold. They were
  "LaTeX outside a formula", so the piece was unusable. They are now
  italic and bold, as Markdown's `*...*` and `**...**` are (record 33);
  `\textrm{...}` and the like are their words.

### A page read in part is asked again

A page with pieces that keep the PDF's text is asked again whenever the
document is read, as a refused page is (record 36). Its new reading
replaces the old, unless the new one is refused outright: then the pieces
read before stay. A page read throughout is never asked again.

*Amended 2026-12-11 (record 38).* A page or piece the reader answers
nothing usable for, as when it keeps repeating itself until Ollama stops
it, is refused as one the check refuses: the page is read in pieces, the
piece keeps the PDF's text. It no longer fails the document's whole
reading, which on a 262-page book ended at its first such page, three
times.

### The benchmark reads as the app does

The maths benchmark (record 30) reads every page both ways the app does, now
whole and in pieces, through the app's own `read_whole` and
`read_in_pieces`, with the model's kept answers standing in for the model.
It scores each attempt's reading as the model wrote it. It also scores what
the app would keep, where a refused piece's formulas count as wrong. A
wrong formula counts as let through only on a page accepted throughout.

## Measured

On an M3 Pro with 18 GB, with Ollama on its GPU.

**The owner's 76-page chapter**, every maths page read through the app's
own code, with the strict check:

| | Halves (record 36) | Pieces |
|---|---|---|
| Pages kept read | 67 of 75 | 75 of 75 |
| Pages that show the PDF's text throughout | 8 | 0 |
| Pieces that show the PDF's text | (all or nothing) | 5, on 4 pages |
| Time for the 75 pages | 15 minutes | 15 minutes |

Of the 75 pages, 62 were accepted whole. 13 were read again in pieces: on
9 every piece agreed, and on 4 a piece or two keeps the PDF's text, 5 of
their 74 pieces. A page read again had 16 or 17 pieces, 214 in all, and
took 13 to 25 seconds of the model's time, 21 at the median, against 9 for
a page read whole.

Page 6, the owner's example, now shows its column of vectors as a matrix:
read whole, it set "the x-y plane" as a minus; read in pieces, every piece
agrees. So do the FORTRAN listing (page 30), the dropped "1" (page 37) and
the system left out (page 47), each read right alone, and on page 35 the
equation written twice. Page 70's "Ill-conditioned" is accepted whole, as
the check now reads an operator's hyphen.

The 5 pieces that keep the PDF's text, read by hand:
- **4 are lines of prose:**
  - "the x-y plane" set as a minus again (page 31);
  - an exercise's number, "56.", left out (page 35);
  - the book's misprint "examp1es" corrected (page 73);
  - a table of equations made up below a one-line piece (page 20).
- **1 is a misreading of maths:** a pair of systems of equations with a
  "0" missing (page 73).

Each was right to refuse. Before, each cost its whole page.

**The maths benchmark** (record 30), 20 pages typeset by TeX whose perfect
reading is known, each read both ways through the app's own functions; the
run is in [maths-benchmark.md](../evaluation/maths-benchmark.md):

| | Halves (record 36) | Pieces |
|---|---|---|
| Formulas right, every page read the second way | 785 of 807 (97.3%) | 771 of 808 (95.4%) |
| Pages kept whole / read again / as the PDF's text | 18 / 2 / 0 | 18 / 2 / 0 |
| Formulas right on the pages the app keeps | 838 of 860 | 835 of 860 |
| Search, MRR@10, with the readings in place | 0.879 | 0.883 |
| Planted mistakes caught | 505 of 784 | 505 of 784 |

Read in pieces, the model writes more of the same maths another way than
it does whole: `{Var}` for `\operatorname{Var}`, `mod` for `\pmod`,
`\Longleftrightarrow` for `\Leftrightarrow`. The comparison counts each
as wrong. On the two pages the app read again in pieces, 4 formulas count
as wrong: 3 are written another way, and 1 has a letter misread, "f" as
"u", which the check cannot see (record 26). The app keeps a page in
pieces only when the page read whole is refused, so this costs little.

## Testing

- **Cutting a page:**
  - it is cut along rows without ink, never inside a paragraph;
  - a bracket and a fraction's bar keep what they join in one piece, and a
    bar whose ink runs into its numerator still keeps its denominator;
  - a sum keeps its limits, but prose set as close is cut;
  - every block of text is in exactly one piece, and the pieces' texts
    are the page's;
  - a hidden figure is in no piece, its outline included, and its labels
    are not asked for;
  - a piece's layer is its own text and knows the whole page's.
- **A piece's image** is drawn larger than the page, and a hidden area in
  it is white.
- **The check:**
  - a prose hyphen read as a minus is refused;
  - written as the book shows it, between two formulas or in an operator's
    name, it agrees;
  - LaTeX's text styles in prose are emphasis;
  - a symbol a piece lacks is compared if the page records it elsewhere.
- **Reading:**
  - a page read in pieces is kept when its pieces agree;
  - a piece that disagrees keeps the PDF's text there and only there, and
    the update says so;
  - a page read in part is asked again, but a refusal keeps its pieces,
    and a page read whole after it is read throughout.
- **The parser:** a page read alone rejoins a broken word that the
  document has whole.
- **The benchmark:** each part of a page is asked for once and kept, and a
  part a page no longer has is dropped; the app keeps the whole reading,
  then the pieces, then the text layer.
- Each of these, done instead, fails a test:
  - cutting between a paragraph's lines;
  - letting no drawn line join what it touches;
  - cutting rows of maths set close;
  - painting a hidden figure without its outline;
  - comparing a piece's symbols by the piece alone;
  - dropping a refused piece instead of keeping its text;
  - counting a page read in part as done;
  - replacing a page read in part with a refusal;
  - the three readings of LaTeX, each undone.

## Consequences

- **One mistake costs its piece, not the page.** Its formulas show as the
  PDF's text, as a whole refused page's did, but nowhere else.
- **A refused page takes longer.** It is read whole, then piece by piece:
  about 21 seconds in all, against 9 for a page accepted whole. On the
  chapter, the 13 pages read again cost about 2½ minutes, and the 75
  pages took 15 minutes, as with halves.
- **A system of equations whose rows are set far apart** may be cut between
  them, as the rows are not one block of text. Each row is then a formula of
  its own: the same maths, shown as separate lines.
- **A page in two columns** is cut only where both columns are blank, so
  its pieces are larger.
- **The PDF's text kept for a piece is read from its page alone.** Its
  headings are judged by that page's own body size, and a running header is
  never in a piece read, since it holds nothing a reading must have.
- **A typo of the book's still costs its piece**: the check refuses the
  corrected "examples" on purpose (record 26). A prose piece that keeps its
  text loses nothing but the formatting of its formulas.
