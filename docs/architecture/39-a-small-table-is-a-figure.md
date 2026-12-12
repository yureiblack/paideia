# 39. A small table is a figure

Date: 2026-12-11
Status: accepted

## Context

On page 10 of *Combinatorics From Zero*, a table of n, n! and 2ⁿ for n from
0 to 10 showed in the reader as three lines of numbers: "n 0 1 2 … 10",
"n! 1 1 2 6 … 3628800", "2ⁿ 1 2 4 … 1024". The PDF draws it as a ruled
table of 3 rows and 12 columns, its header row shaded.

The book draws 106 tables. Since record 31, a figure is shown as its
picture, and its text kept for search and the summary. 101 of the tables
were shown that way, each found as a drawing. The other 5 were left as
text:

| Page | Table | Height |
|---|---|---|
| 10 | n, n! and 2ⁿ, 3 × 12 | 60 points |
| 46 | 2 × 14 | 40 points |
| 125 | 3 × 8 | 60 points |
| 258 | μ(n) for n = 1 to 12, 2 × 2 | 40 points |
| 258 | φ(n) for n = 1 to 12, 2 × 2 | 40 points |

A drawing is a figure when it is at least 15% of the page wide and 8% high
(record 29), 67 points on this page. Each of the 5 is shorter. The limit
keeps rules, underlines and small marks from being figures. A table is told
apart by its grid, not by its size.

Letting the 5 in showed a second fault. A figure takes the short blocks
just above it, within 24 points, as its labels, such as a row of plot
titles (record 29). It did not ask whether a block was already inside
another figure. On page 258 each small table took the last row of the
large table above it. The same fault was already in 8 of the book's
figures: on page 51 a worked-example box took the last row of the table
above it ("7 1 63 301 …"), and on page 128 one took the bottom node of a
graph. Each picture showed a strip of the figure above.

## Decision

### A drawn table is found by its grid, however small

A drawing too small to be a figure is one when it is a table:

- **A grid:** PyMuPDF's table finder, looking only at that drawing, finds
  rules making at least two rows and two columns. One row is a framed line,
  as a key and its value, and stays text.
- **Its text cell by cell:** every word within it lies inside one of its
  cells, give or take 1.5 points. A plot's axes or a matrix's brackets also
  make a grid, but one that cuts through their words. The slack is for
  tables ruled as tight as LaTeX rules them, 12 points a row for 10-point
  text, where a word's box reaches a point past its row.
- **On its own:** a small table is never joined to the figure or framed
  box beside it, as drawings within 6 points are (record 29). On page 10
  the table lies 6 points below a framed definition. A small table inside
  a figure is part of that figure.

A small table is then a figure like any other. The reader shows its
picture. The page reader is not shown it, since its text is short cells
(record 36). The figure reader reads it as a table (record 29), and its
rows stay in the page's text for search and the summary.

### A figure takes no label from another figure

A block whose centre lies inside another figure's drawing is never this
figure's label, however near.

Rejected:

- **Setting a table out as an HTML table in the reader.** It would read
  well in the dark theme. But the 101 other tables, and every figure, are
  shown as their pictures (record 31), and tables would then be set two
  ways in one book. It is a decision for all tables at once, not this one.
- **A lower minimum height for every drawing.** Rules and underlines would
  become figures.
- **Finding tables over every page.** Asked of the whole page, PyMuPDF
  found 106 tables in the book, and in other documents grids that are a
  plot's axes or a matrix's brackets. Those are already figures, found as
  drawings. Asking only of the drawings too small to be figures finds what
  was missed, and nothing else.

## Measured

The finder, run on the owner's 8 documents, against their stored pages:

- **Combinatorics From Zero:** 811 figures became 816. The 5 added are the
  5 tables, each exactly the table. The 8 figures that took a label from
  the figure above now end at their own edge. No other figure changed.
- **The 7 other documents:** no figure changed. Their grids that are not
  tables (the plots of the linear algebra chapter, the slides' layout in
  Data part 2) are already inside figures.
- **Time:** finding the book's figures takes 10 seconds, up from 6. A
  document is read in minutes, and its maths and summary take far longer.

## Testing

- A table of 3 rows, 60 points high, 4 points below a framed box, is a
  figure of its own: the box alone, and the table with its 9 cells.
- A table ruled 12 points a row for 10-point text is a table.
- A small grid whose rules cross its words, and a framed line with a rule
  down it, are no figures.
- A framed box takes no label from the figure 12 points above it.
- **Deliberate breaks:** 6, each caught by a test: no small tables; the
  words not checked; one row or column enough; small tables joined to their
  neighbours; labels taken from other figures; and no slack.

## Consequences

- **A document read again** finds its small tables. Until then its stored
  pages keep them as text. The 5 tables of *Combinatorics From Zero* show
  as pictures once it is read again, which its maths needs anyway
  (record 38).
- **The 8 corrected figures** change their area, and with it their key.
  None of them had been read, as the book's figures had not been: only 2
  of its figures were.
- **A table drawn without rules**, its columns set apart only by space, has
  no grid to find. It stays text, as before.
