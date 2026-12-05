"""Tests for how the reader sets a page (decision record 33): headings, and
where the text is bold or italic.

Purpose: prove that the marks come from the PDF's fonts on a page read from
its text layer, and from the model's Markdown on a page whose maths was read;
that they follow their paragraph when a figure moves it; that a stored
transcription keeps them, and one stored before them still reads; that the
page's text is unchanged by any of it; and that the API returns them.
"""

from pathlib import Path

from fastapi.testclient import TestClient

from app.parsing import (
    PARAGRAPH_BREAK,
    Figure,
    PageLayer,
    ParsedBlock,
    ParsedPage,
    PyMuPDFParser,
    _marks,
    _RawBlock,
    styles,
)
from app.services.figures import _place
from app.services.maths_reading import _block
from app.transcription import page_text
from tests import pdfs
from tests.test_documents_api import new_environment, uploaded

HTML = (
    "<h2>Processes</h2>"
    "<p>A <i>process</i> is a <b>program in execution</b>, with its own"
    " <i>address space</i>.</p>"
)


def styled(page: ParsedPage) -> list[tuple[str, str]]:
    """The page's styles as the words they cover."""
    return [(page.text[start:end], kind) for start, end, kind in styles(page)]


def test_headings_bold_and_italic_come_from_the_pdfs_fonts(tmp_path: Path):
    path = tmp_path / "styled.pdf"
    path.write_bytes(pdfs.html_pdf(HTML))

    page = PyMuPDFParser().parse(path).pages[0]

    assert styled(page) == [
        ("Processes", "heading"),
        ("process", "italic"),
        ("program in execution", "bold"),
        ("address space", "italic"),
    ]
    # The text is as plain as ever: search and summaries read it unchanged.
    assert page.text == (
        "Processes"
        + PARAGRAPH_BREAK
        + "A process is a program in execution, with its own address space."
    )


def test_a_word_broken_at_a_lines_end_keeps_its_mark():
    raw = _RawBlock(
        lines=("an ex-", "ample of it"),
        size=10.0,
        bold=False,
        in_margin=False,
        chars_by_size=((10.0, 20),),
        spans=(("an ", 4), ("ex-", 6), ("ample", 6), (" of it", 4)),
    )

    assert _marks(raw, "an example of it") == ((3, 10, "italic"),)


def test_neighbouring_runs_with_only_a_space_between_are_one():
    raw = _RawBlock(
        lines=("very important words",),
        size=10.0,
        bold=False,
        in_margin=False,
        chars_by_size=((10.0, 20),),
        spans=(("very", 6), (" ", 4), ("important", 6), (" words", 4)),
    )

    assert _marks(raw, "very important words") == ((0, 14, "italic"),)


def test_a_transcription_keeps_the_models_emphasis_and_headings():
    markdown = (
        "## 2.1 Types of Data\n\n"
        "A **data set** is a collection of *data objects*, as in \\(x_1\\)"
        " and **the set \\(S\\)**."
    )
    layer = PageLayer("2.1 Types of Data\n\nA data set is a collection", "", ())

    page = page_text(markdown, layer)
    parsed = ParsedPage(1, page.text, page.blocks)

    assert "*" not in page.text and "" not in page.text
    assert styled(parsed) == [
        ("2.1 Types of Data", "heading"),
        ("data set", "bold"),
        ("data objects", "italic"),
        (r"the set \(S\)", "bold"),
    ]


def test_a_stored_transcription_keeps_its_marks_and_an_older_one_still_reads():
    assert _block([0, 9, False, [[2, 5, "italic"]]]).marks == ((2, 5, "italic"),)
    older = _block([0, 9, True])
    assert (older.is_heading, older.marks) == (True, ())


def test_marks_follow_their_paragraph_when_a_figure_moves_it():
    caption = "Figure 1. Two points."
    text = PARAGRAPH_BREAK.join(["Inside.", caption, "A plain one and a bold one."])
    first, second, third = (
        ParsedBlock(0, 7, False, (100, 120, 200, 130)),
        ParsedBlock(9, 9 + len(caption), False, (100, 205, 300, 215)),
        ParsedBlock(
            11 + len(caption),
            len(text),
            False,
            (100, 300, 300, 310),
            marks=((18, 26, "bold"),),
        ),
    )
    figure = Figure(
        1, (100.0, 100.0, 300.0, 200.0), caption, (100.0, 205.0, 300.0, 215.0)
    )

    placed = _place(ParsedPage(1, text, (first, second, third)), [(figure, None)])

    # The figure's text moved together; the paragraph after it keeps its
    # bold words, wherever the move put them.
    assert styled(placed) == [("bold one", "bold")]


def test_the_api_returns_each_pages_styles(client: TestClient):
    document = uploaded(client, new_environment(client), pdfs.html_pdf(HTML))

    page = client.get(f"/api/documents/{document['id']}/pages").json()[0]

    assert [
        (page["content"][start:end], kind) for start, end, kind in page["styles"]
    ] == [
        ("Processes", "heading"),
        ("process", "italic"),
        ("program in execution", "bold"),
        ("address space", "italic"),
    ]


def test_a_symbol_in_an_italic_font_is_not_marked():
    raw = _RawBlock(
        lines=("x \u2264 y and a =\u0338 b",),
        size=10.0,
        bold=False,
        in_margin=False,
        chars_by_size=((10.0, 20),),
        spans=(
            ("x", 6),
            (" ", 4),
            ("\u2264", 6),
            (" y and a =", 4),
            ("\u0338", 6),
            (" b", 4),
        ),
    )

    # x is a letter in italics; the inequality and the stroke of the not
    # equal sign are not worth marking, and the stroke stays with its =.
    assert _marks(raw, "x \u2264 y and a =\u0338 b") == ((0, 1, "italic"),)


def test_a_number_in_a_bold_run_is_bold_with_it():
    # "Example 2.3 (Employee Age)." as the data chapter sets it, all bold.
    raw = _RawBlock(
        lines=("Example 2.3 (Employee Age). Two attributes",),
        size=10.0,
        bold=False,
        in_margin=False,
        chars_by_size=((10.0, 40),),
        spans=(
            ("Example", 20),
            (" ", 4),
            ("2.3", 20),
            (" (Employee Age).", 20),
            (" Two attributes", 4),
        ),
    )

    assert _marks(raw, "Example 2.3 (Employee Age). Two attributes") == (
        (0, 27, "bold"),
    )
