# 33. Headings and emphasis in the reader

Date: 2026-12-04
Status: accepted

## Context

A document's page showed its text as plain paragraphs. A textbook's
section headings, its "**Definition** 2.1." labels, the terms it defines in
bold and the words it sets in italics all read alike. The project's owner
asked: "Is it possible to bold the headings/subheadings in the pdf content
and italicise wherever needed?"

What the app already knew:

- **The parser found headings** by size, or by bold at body size, to name
  each passage's heading for search. It did not keep them in the page.
- **Each span of a PDF's text layer** comes with its font's flags: bold and
  italic among them.
- **On a page whose maths was read** (record 26), the vision model writes
  Markdown. Its `#` headings were already kept as headings; its `**bold**`
  and `*italic*` were taken out with the rest of Markdown's marks.

## Decisions

### The formatting lies beside the text, not in it

A page's `content` stays plain text. Its formatting is a list beside it,
`styles`: `[start, end, kind]`, `kind` being `heading`, `bold` or `italic`,
counted in the content's characters like a figure's place (record 31).

Search, passages, citations, summaries, concepts and practice all read
`content`, so none of them changes. Reading a document again to give it its
styles leaves its text as it was: every passage, embedding and summary is
kept, and the model writes nothing.

Rejected: Markdown or HTML in the content. Every consumer of the text would
have to strip it, and a mark inside a passage would change its fingerprint,
writing everything built from it again.

### From the PDF's fonts

A heading is a whole block, as the parser judged it before. Within any
other block:
- Each span of the text layer is found in the paragraph in turn, after
  nothing but spaces. A span the joining of lines changed, as a word broken
  at a line's end, is found without its hyphen. One not found is left
  unmarked.
- A span set in a bold font is bold; in an italic font, italic.
- Neighbouring runs with only spaces between them are one run, so "very
  important" is one, not two.
- A span with no letter or digit is never marked. A maths symbol set in an
  italic font, `<` or `≤`, looks no different, and the combining stroke
  that makes `=` into `≠` must not be set apart from its `=`.
- A run never begins or ends inside a character made of two.

The marks belong to their block, counted from its start, so they follow it
when a figure gathers its text (records 29 and 31) and the page is put back
together.

### From the model's Markdown

On a page whose maths was read, the model's emphasis is kept as Markdown's
marks are taken out:
- Its words go between two private-use characters, which nothing else in
  the conversion touches.
- Once the paragraph is final, their places become its marks, and the
  characters go.

A transcription stores each paragraph as `[start, end, heading, marks]`.
One stored before this keeps `[start, end, heading]`: its headings are set,
its emphasis is lost. Getting it back would mean asking the model again.

A page read by OCR has no fonts, and so no marks.

### In the reader

- **Headings and bold runs** are set in the reading face's semibold, at
  its size. There is no new type role: record 28's reading column carries
  them.
- **Italic runs** are set in Instrument Sans's own italic. It is now loaded
  with the page, instead of a slant the browser makes up.
- **A style that would cut a formula in two is left out,** so a formula is
  always typeset whole, bold or italic around it if a style covers it all.
- **Headings are not heading elements.** The parser's judgement is a
  guess, and a wrong guess in a screen reader's list of headings misleads
  more than bold text does.

### Read again

A ready document's menu on Materials offers Read again, as a failed one
offers Try again. It is the same request. A document read before this has
no styles until it is read again; one uploaded now has them at once.

## Testing

- **Backend,** 9 new tests:
  - headings, bold and italic from a PDF's fonts, the text unchanged;
  - a word broken at a line's end keeping its mark, and neighbouring runs
    as one;
  - symbols in an italic font, and the stroke of `≠`, left unmarked;
  - a number in a bold run, as in "Example 2.3 (Employee Age).", bold with
    it;
  - the model's emphasis and headings kept, a formula inside a bold run
    included, and no marker left in the text;
  - a stored transcription with marks, and one without;
  - marks following their paragraph when a figure moves it;
  - the API returning each page's styles.
- **Frontend,** 5 new tests:
  - strong and emphasised runs, and the text unchanged;
  - bold and italic together;
  - a formula typeset inside a bold run, and a style that would cut one
    left out;
  - Read again on a ready document sending the request.
- **On the project owner's documents,** read but not stored:
  - every document's section headings are found;
  - the data chapter's definitions, examples, defined terms and italics
    match the book's.
- **In a browser,** the data chapter's second part, uploaded to a stack of
  its own, was checked light and dark. Its pages read as the book sets
  them. This check found the numbers of "Example 2.3" left out of their
  bold run, now fixed.

## Consequences

- **Documents read before need reading again** to show their styles: Read
  again, on Materials. Nothing is rewritten.
- **A heading is the parser's judgement.** A short bold line that is not
  one is still bold, as it is in the PDF.
- **A formula in a PDF's text layer keeps its italics:** its letters are
  set in italic fonts, as in the book.
- **Pages whose maths was read before** show their headings, not their
  emphasis.
- **The summary, search results and the source panel** show text as
  before. Only the document's own page is set.
