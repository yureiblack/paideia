"""A page's transcription by the vision model: turning it into page text, and
checking it against the PDF's own text layer.

Purpose
-------
The model reads a page's image and writes it out as Markdown with its maths
in LaTeX (decision record 26). This module is pure: it takes that Markdown
and the page's text layer (app/parsing.page_layer) and returns either the
page's new text, in the form pages are stored in, or the reason it cannot
be used. Nothing here calls the model or opens the PDF.

The model makes real mistakes: on a linear algebra textbook it replaced a
worked example with "The answer is", dropped a plus sign from a matrix row,
wrote a wrong matrix, left out zeros and stars, changed a digit and began a
page with a sentence of its own. Its LaTeX cannot be compared with the text
layer as text: a matrix in the layer is a list of numbers, a fraction two
lines, "≠" an equals sign under a separate stroke. What survives every
layout is which characters are there. So both are reduced to their digits,
letters and operators, counted, and compared:

- Digits, operators and Greek letters must match exactly. A changed sign, a
  lost entry or a λ read as μ changes the maths. Operators include what a
  text layer records of primes, roots, big operators (∑ ∏ ∫ ∮), ∂, ∇, the
  symbols of logic and accents such as hats and bars (decision record 30),
  each compared only on a page whose layer records it at all: some PDFs
  draw roots and big operators as pictures.
- Latin letters may differ by 1%, at least 3: the model drops a word now and
  then, or corrects a typo of the book's, and that changes no maths. A
  variable's letter changed is therefore not seen, a known limit.
- Figure labels, equation numbers, footnote marks and the lines in the top
  and bottom margin band may be left out or written (decision record 29:
  a book without a running header has real text there).
- A table the model writes in Markdown becomes one paragraph per row; its
  separator row is not text, and would count as minus signs. Subscripts
  written as HTML, L<sub>1</sub>, keep their letters and lose the tags.

Counting cannot see order: a matrix whose columns the model put back in
order has the same characters, as do a fraction turned upside down and an
integral's bounds swapped. That is a known limit of the check.
"""

import html
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace

from app import maths
from app.parsing import PARAGRAPH_BREAK, Mark, PageLayer, ParsedBlock

LETTER_SLACK = 0.01
LETTER_SLACK_MIN = 3

# --- from Markdown to page text --------------------------------------------------


class Unusable(Exception):
    """The transcription cannot become page text. The message says why."""


@dataclass(frozen=True)
class PageText:
    """A page's text in the stored form, with its paragraphs: text[start:end]
    of each block is a paragraph or heading."""

    text: str
    blocks: tuple[ParsedBlock, ...]


def joined(parts: Sequence[PageText]) -> PageText:
    """Pieces of a page, in order, as one page: each piece's paragraphs its
    own (decision record 37)."""
    text, blocks = "", []
    for part in parts:
        if not part.text:
            continue
        if text:
            text += PARAGRAPH_BREAK
        blocks += [
            replace(b, start=b.start + len(text), end=b.end + len(text))
            for b in part.blocks
        ]
        text += part.text
    return PageText(text, tuple(blocks))


# "Here is the transcription of the page in Markdown": a sentence of the
# model's own, sometimes written before the page despite the prompt.
_CHATTER = re.compile(
    r"^\s*(here is|here's|the following is|below is)\b.*(transcri|markdown|latex)",
    re.IGNORECASE,
)
_RULE = re.compile(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$")
_HEADING = re.compile(r"^#{1,6}\s+")
_QUOTE = re.compile(r"^\s*>\s?", re.MULTILINE)
_BULLET = re.compile(r"^\s*[-*+]\s+", re.MULTILINE)
_LIST_ITEM = re.compile(r"^\s*(\d+[.)]|[-*+•])\s")
# Emphasis markers around prose: **bold**, __bold__, *italic*, _italic_.
_EMPHASIS = re.compile(
    r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1|(?<![\w*])([*_])(?=\S)(.+?)(?<=\S)\3(?![\w*])"
)
# Emphasis is taken out of the text but kept (decision record 33): its words
# go between two private-use characters, which nothing else here touches,
# and once the paragraph is final their places become its marks.
_OPEN = {"bold": "\ue000", "italic": "\ue002"}
_CLOSE = {"bold": "\ue001", "italic": "\ue003"}
# LaTeX's own ways of setting words in prose, which the page reader writes
# when it sees a piece of a page (decision record 37): \textit{every},
# \emph{every}, {\it every}, \textbf{Example}, {\bf Example}; and those that
# only set words upright, \textrm{...}. They are emphasis as Markdown's is.
_LATEX_STYLE = re.compile(
    r"\\(textit|textsl|emph|textbf|textrm|textup|textnormal|text)\{([^{}]*)\}"
    r"|\{\\(itshape|it|slshape|sl|em|bfseries|bf|rmfamily|rm|upshape)\b\s*([^{}]*)\}"
)
_LATEX_STYLES = {
    **dict.fromkeys(
        ("textit", "textsl", "emph", "itshape", "it", "slshape", "sl", "em"), "italic"
    ),
    **dict.fromkeys(("textbf", "bfseries", "bf"), "bold"),
}
_ESCAPED = re.compile(r"\\([*_#`>\[\]()!.+\-|{}])")
_COMMAND = re.compile(r"\\[A-Za-z]+")
# Formatting written as HTML, "L<sub>1</sub>", "i<sup>th</sup>": the text
# layer has the letters without the marks, and the angle brackets are not
# text (decision record 29). A line break tag is a space.
_HTML_MARK = re.compile(r"</?(?:sub|sup|b|i|em|strong|u|small)\s*>", re.IGNORECASE)
_HTML_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
# A Markdown table: rows between pipes, and the separator row under the
# header, "| --- | :---: |", which holds no text.
# A picture's placeholder in Markdown, ![Figure 5.20](image_url): the model
# marks where a figure is, which is not text on the page (decision record 30).
_IMAGE = re.compile(r"!\[[^\]\n]*\]\([^)\n]*\)")
# The page reader of record 36 marks a picture's place with an HTML image
# tag, and writes a table in HTML.
_HTML_IMAGE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_HTML_TABLE = re.compile(r"<table\b[^>]*>(.*?)</table\s*>", re.IGNORECASE | re.DOTALL)
_HTML_ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr\s*>", re.IGNORECASE | re.DOTALL)
_HTML_CELL = re.compile(r"<t[dh]\b[^>]*>(.*?)</t[dh]\s*>", re.IGNORECASE | re.DOTALL)
_HTML_TAG = re.compile(
    r"</?(?!(?:sub|sup|b|i|em|strong|u|small)\b)[a-z][^>]*>", re.IGNORECASE
)
_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_SEPARATOR = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
_LETTER = re.compile(r"[^\W\d_]")


def _signature(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKC", text).lower())


def _without_margins(
    lines: list[str], margins: tuple[str, ...], body: str
) -> list[str]:
    """The lines without the running header and footer.

    A transcription follows the page down, so it writes the header among its
    first lines and the footer among its last: only the run of lines at
    either end that read like a margin line can be them. A line within the
    page never is, whatever it reads: a formula's "= -2", written on a line
    of its own, reads like page 2 once signs are set aside.

    Of a run, as many copies of each margin line go, outermost first, as the
    transcription has beyond those the page's body has too, since a section
    heading can read like the running header. The body's copies are counted
    as text, a block or a line with a letter, such as a heading set in one
    block with its paragraph. A text layer sets a formula a fragment a line
    or a block, a matrix's entry or an exponent's "−1", and those are no
    heading; so a page number goes from a page whose matrices hold it."""
    wanted = {_signature(m) for m in margins} - {""}
    by_block = Counter(
        _signature(block) for block in body.split("\n\n") if _LETTER.search(block)
    )
    by_line = Counter(
        _signature(line) for line in body.split("\n") if _LETTER.search(line)
    )
    in_body = by_block | by_line
    have = Counter(_signature(line) for line in lines)
    surplus = {s: have[s] - in_body[s] for s in wanted if have[s] > in_body[s]}
    gone = set()
    for run in (range(len(lines)), range(len(lines) - 1, -1, -1)):
        for i in run:
            if not lines[i].strip() or i in gone:
                continue
            s = _signature(lines[i])
            if s not in wanted:
                break
            if surplus.get(s, 0) > 0:
                surplus[s] -= 1
                gone.add(i)
    return [line for i, line in enumerate(lines) if i not in gone]


def _html_tables(markdown: str) -> str:
    """Each HTML table as a Markdown table, a row a line: the rows the text
    layer has. A cell's own tags go but for formatting, which _prose takes
    out as it does elsewhere; a cell's entities are read."""

    def table(match: re.Match) -> str:
        rows = []
        for row in _HTML_ROW.findall(match.group(1)):
            cells = [
                " ".join(html.unescape(_HTML_TAG.sub(" ", cell)).split())
                for cell in _HTML_CELL.findall(row)
            ]
            if any(cells):
                rows.append("| " + " | ".join(cells) + " |")
        return "\n\n" + "\n".join(rows) + "\n\n"

    return _HTML_TABLE.sub(table, markdown)


def _table_rows(lines: list[str]) -> list[str]:
    """A Markdown table as one paragraph per row, its cells joined by " | ",
    its separator row left out. A bar inside a formula, as in |x - y|, does
    not divide cells."""
    kept: list[str] = []
    for line in lines:
        if not _TABLE_ROW.match(line):
            kept.append(line)
            continue
        if _TABLE_SEPARATOR.match(line):
            continue
        row, restore = maths.prose(maths.from_model(line.strip()))
        cells = [restore(cell).strip() for cell in row.strip().strip("|").split("|")]
        kept += ["", " | ".join(cell for cell in cells if cell), ""]
    return kept


def _paragraphs(lines: list[str]) -> list[str]:
    """Blank-line separated paragraphs, a displayed formula never split, and
    each list item a paragraph of its own, as the text layer has them."""
    paragraphs: list[str] = []
    current: list[str] = []

    def close():
        if current:
            paragraphs.append("\n".join(current))
            current.clear()

    dollars, brackets = False, 0  # inside $$ ... $$, and \\[ ... \\] depth
    for line in lines:
        inside = dollars or brackets > 0
        if not line.strip() and not inside:
            close()
            continue
        if not inside and current and _LIST_ITEM.match(line):
            close()
        current.append(line)
        dollars ^= line.count("$$") % 2 == 1
        brackets = max(0, brackets + line.count("\\[") - line.count("\\]"))
    close()
    return paragraphs


# A formula in Markdown, displayed or inline, in either notation.
_FORMULA = re.compile(r"\$\$.*?\$\$|\\\[.*?\\\]|\\\(.*?\\\)|\$[^$]*\$", re.DOTALL)


def _one_line_formulas(paragraph: str) -> str:
    """The paragraph with each formula on one line. A line break inside a
    formula is only layout, but maths.from_model, which repairs what JSON
    did to LaTeX, would read a break followed by "e" as the command \\ne,
    and "u" as \\nu (decision record 30)."""
    return _FORMULA.sub(lambda m: re.sub(r"\s*\n\s*", " ", m.group()), paragraph)


def _prose(text: str) -> str:
    """Markdown's marks taken out of prose, the formulas left alone."""
    prose, restore = maths.prose(text)
    prose = _HTML_BREAK.sub(" ", _HTML_MARK.sub("", prose))
    prose = _QUOTE.sub("", prose)
    prose = _BULLET.sub("• ", prose)
    previous = None
    while previous != prose:
        previous = prose
        prose = _EMPHASIS.sub(_emphasised, prose)
        prose = _LATEX_STYLE.sub(_latex_styled, prose)
    prose = _ESCAPED.sub(r"\1", prose)
    if _COMMAND.search(prose):
        raise Unusable("It has LaTeX outside a formula.")
    return restore(prose)


def _emphasised(match: re.Match) -> str:
    kind, words = (
        ("bold", match.group(2)) if match.group(1) else ("italic", match.group(4))
    )
    return f"{_OPEN[kind]}{words}{_CLOSE[kind]}"


def _latex_styled(match: re.Match) -> str:
    command = match.group(1) or match.group(3)
    words = match.group(2) if match.group(1) else match.group(4)
    kind = _LATEX_STYLES.get(command)
    return f"{_OPEN[kind]}{words}{_CLOSE[kind]}" if kind else words


def _marked(paragraph: str) -> tuple[str, tuple[Mark, ...]]:
    """The paragraph without emphasis's characters, and where they were."""
    text, marks = "", []
    opened: dict[str, int] = {}
    kinds = {c: k for k, c in _OPEN.items()} | {c: k for k, c in _CLOSE.items()}
    for character in paragraph:
        kind = kinds.get(character)
        if kind is None:
            text += character
        elif character == _OPEN[kind]:
            opened.setdefault(kind, len(text))
        elif kind in opened:
            start = opened.pop(kind)
            if start < len(text):
                marks.append((start, len(text), kind))
    return text, tuple(sorted(marks))


def without_chatter(markdown: str) -> str:
    """The model's answer without a first sentence of its own ("Here is the
    transcription of the page"). Each piece of a page read in pieces is an
    answer of its own, and may begin with one."""
    lines = markdown.replace("\r\n", "\n").split("\n")
    first = next((i for i, line in enumerate(lines) if line.strip()), None)
    if first is not None and _CHATTER.match(lines[first]):
        del lines[first]
    return "\n".join(lines)


def page_text(markdown: str, layer: PageLayer) -> PageText:
    """The transcription as page text, or Unusable."""
    markdown = _HTML_IMAGE.sub("", _IMAGE.sub("", without_chatter(markdown)))
    lines = _table_rows(_html_tables(markdown).split("\n"))
    lines = [line for line in lines if not _RULE.match(line)]
    lines = _without_margins(lines, layer.margins, layer.required)

    text, blocks = "", []
    for paragraph in _paragraphs(lines):
        heading = bool(_HEADING.match(paragraph))
        paragraph = _HEADING.sub("", paragraph)
        paragraph = _prose(maths.from_model(_one_line_formulas(paragraph)))
        paragraph = re.sub(r"\s*\n\s*", " ", paragraph).strip()
        paragraph, marks = _marked(paragraph)
        if not paragraph:
            continue
        reason = maths.problem(paragraph)
        if reason:
            raise Unusable(f"A formula would not render: {reason}.")
        if text:
            text += PARAGRAPH_BREAK
        blocks.append(
            ParsedBlock(
                len(text),
                len(text) + len(paragraph),
                heading,
                marks=() if heading else marks,
            )
        )
        text += paragraph
    if not text:
        raise Unusable("It is empty.")
    return PageText(text, tuple(blocks))


# --- the characters ---------------------------------------------------------------


def _counts(text: str) -> tuple[Counter, Counter, Counter, Counter]:
    shown = maths.shown(text, symbols=True)
    digits = Counter(c for c in shown if c.isdigit())
    greek = Counter(c for c in shown if _is_greek(c))
    letters = Counter(c for c in shown if c.isalpha() and not _is_greek(c))
    operators = Counter(c for c in shown if not c.isalnum())
    return digits, letters, operators, greek


def _is_greek(c: str) -> bool:
    return "\u0370" <= c <= "\u03ff"


# --- the check -------------------------------------------------------------------


@dataclass(frozen=True)
class Check:
    """How a transcription compares with the page's text layer: for digits,
    letters and operators, what the layer has that it lacks, and what it
    has that the layer does not."""

    missing: dict[str, Counter]
    extra: dict[str, Counter]
    letters_in_layer: int

    @property
    def reason(self) -> str | None:
        """Why the transcription disagrees with the text layer, or None."""
        for kind in ("digits", "operators", "Greek letters"):
            missing, extra = self.missing[kind], self.extra[kind]
            if missing or extra:
                return f"Its {kind} differ from the PDF's text: {_describe(missing, extra)}."
        letters = sum(self.missing["letters"].values()) + sum(
            self.extra["letters"].values()
        )
        allowed = max(LETTER_SLACK_MIN, int(self.letters_in_layer * LETTER_SLACK))
        if letters > allowed:
            return (
                f"Its words differ from the PDF's text: {letters} letters, "
                f"{_describe(self.missing['letters'], self.extra['letters'])}."
            )
        return None


def _describe(missing: Counter, extra: Counter) -> str:
    def few(counter: Counter) -> str:
        return " ".join(
            f"{c}×{n}" if n > 1 else c for c, n in counter.most_common(5)
        ) + (" …" if len(counter) > 5 else "")

    parts = []
    if missing:
        parts.append(f"{sum(missing.values())} missing ({few(missing)})")
    if extra:
        parts.append(f"{sum(extra.values())} added ({few(extra)})")
    return ", ".join(parts)


def check(page: PageText, layer: PageLayer) -> Check:
    """Compare a transcription, as page text, with the page's text layer, or
    with a piece of it."""
    required = _counts(layer.required)
    optional = _counts(layer.optional)
    found = _counts(page.text)
    # A symbol the layer never records on this page is drawn as a picture
    # there, and cannot be compared (decision record 30). For a piece of the
    # page, that is the whole page's to say (record 37).
    recorded = _counts(layer.page)[2] if layer.page else required[2] + optional[2]
    for symbol in [
        c for c in found[2] if c in maths.CHECKED_SYMBOLS and not recorded[c]
    ]:
        del found[2][symbol]
    names = ("digits", "letters", "operators", "Greek letters")
    return Check(
        missing={n: r - f for n, r, f in zip(names, required, found, strict=True)},
        extra={
            n: f - (r + o)
            for n, r, o, f in zip(names, required, optional, found, strict=True)
        },
        letters_in_layer=sum(required[1].values()),
    )
