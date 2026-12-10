"""Tests for the maths side of app/parsing.py (decision record 26): which pages
hold maths, a page's image for the vision model, and its text layer split as
a transcription is checked against it.

Purpose: prove that maths is found by the fonts a PDF names and only where
there is enough of it, and that the running header and a figure's labels
are set apart while a framed box of text is not; that the page reader is
not shown a figure whose text is labels only, nor the labels beside it,
while a table and a framed box of text stay in view (decision record 36);
and that a page is cut into pieces along rows with no ink, never inside a
paragraph nor across a bracket or a fraction's bar, each piece checked
against its own text (decision record 37).
"""

import itertools
from pathlib import Path

import pymupdf

from app import parsing
from tests import pdfs


def saved(tmp_path: Path, data: bytes) -> Path:
    path = tmp_path / "document.pdf"
    path.write_bytes(data)
    return path


def test_pages_with_enough_maths_in_maths_fonts_are_found(tmp_path):
    path = saved(
        tmp_path,
        pdfs.maths_pdf(
            ("The characteristic polynomial is", "l2 - 6l + 1 = 0"),
            "A page of prose only, about the determinant.",
            ("A stray symbol", "l"),
        ),
    )

    found = parsing.maths_pages(path)

    assert list(found) == [1]
    assert found[1] >= parsing.MATHS_MIN_CHARS


def test_maths_fonts_are_known_by_their_names():
    for font in ("MathDesign-CH-Regular-Sy", "CMMI10", "CambriaMath", "Symbol"):
        assert parsing.MATHS_FONT.search(font), font
    for font in ("CharterBT-Roman", "Helvetica", "TimesNewRoman"):
        assert not parsing.MATHS_FONT.search(font), font


def test_the_running_header_is_set_apart(tmp_path):
    path = saved(
        tmp_path,
        pdfs.maths_pdf(("Some prose.", "l2 - 6l + 1 = 0"), header="5.2. EIGENVALUES"),
    )

    layer = parsing.page_layer(path, 1)

    assert "5.2. EIGENVALUES" in layer.margins
    assert "EIGENVALUES" not in layer.required
    assert "Some prose." in layer.required
    assert "l2 - 6l + 1 = 0" in layer.required


def test_a_figures_labels_are_optional_but_a_framed_box_is_not(tmp_path):
    framed = (
        "Recipe: parametric form. Write the system as an augmented matrix, row "
        "reduce it, and move every free variable to the right-hand side."
    )
    path = saved(tmp_path, pdfs.figure_pdf("(0, 2)", framed))

    layer = parsing.page_layer(path, 1)

    assert layer.optional == "(0, 2)"
    assert "Recipe: parametric form." in layer.required
    assert "(0, 2)" not in layer.required


def test_a_page_image_is_a_png_whole_or_of_a_piece_seen_larger(tmp_path):
    path = saved(tmp_path, pdfs.maths_pdf(("Some prose.", "l2 - 6l + 1 = 0")))
    with pymupdf.open(path) as opened:
        size = opened[0].rect
    view = (72.0, 300.0, 372.0, 350.0)

    whole = pymupdf.Pixmap(parsing.page_image(path, 1))
    piece = pymupdf.Pixmap(parsing.page_image(path, 1, view))

    def pixels(points: float, dpi: int) -> float:
        return points * dpi / 72

    assert abs(whole.width - pixels(size.width, parsing.PAGE_DPI)) <= 1
    # A piece is seen larger: drawn at a higher resolution than the page.
    assert abs(piece.width - pixels(300, parsing.PIECE_DPI)) <= 2
    assert abs(piece.height - pixels(50, parsing.PIECE_DPI)) <= 2


# --- figures hidden from the page reader (decision record 36) ---------------------

FRAMED = (
    "Recipe: parametric form. Write the system as an augmented matrix, row "
    "reduce it, and move every free variable to the right-hand side."
)


def test_a_figure_of_labels_is_hidden_but_a_table_and_a_framed_box_are_not(
    tmp_path,
):
    figures = saved(tmp_path, pdfs.figures_pdf())
    table = next(f for f in parsing.figures(figures) if f.is_table)
    framed = tmp_path / "framed.pdf"
    framed.write_bytes(pdfs.figure_pdf("(0, 2)", FRAMED))

    # Page 2: a figure of two drawings, and a ruled table with its caption.
    [hidden] = parsing.hidden_figures(figures, 2)
    assert not pymupdf.Rect(hidden).intersects(pymupdf.Rect(table.rect))
    # A drawing holding a label is hidden; a framed box of text is not.
    assert parsing.hidden_figures(framed, 1) == ((100.0, 150.0, 500.0, 350.0),)
    assert len([f for f in parsing.figures(framed) if f.page == 1]) == 2


def test_labels_set_beside_a_figure_are_hidden_with_it(tmp_path):
    path = saved(
        tmp_path, pdfs.labelled_figure_pdf("Some prose.", "l2 = 0", "x 7", ("b =", "5"))
    )

    [hidden] = parsing.hidden_figures(path, 1)
    shown = parsing.page_layer(path, 1)
    unseen = parsing.page_layer(path, 1, (hidden,))

    # "5" is set beside the figure, "b =" beside "5": both go with it.
    assert hidden[0] < 130 and hidden[1:] == pdfs.FIGURE[1:]
    assert "b =" in shown.required and "5" in shown.required
    assert "b =" in unseen.optional and "5" in unseen.optional
    assert unseen.required == "Some prose.\n\nl2 = 0"


def dark(pixmap: pymupdf.Pixmap, area: pymupdf.IRect) -> int:
    """How many pixels in the area are not white."""
    return sum(
        pixmap.pixel(x, y) != (255, 255, 255)
        for x in range(area.x0, area.x1)
        for y in range(area.y0, area.y1)
    )


def test_hidden_areas_are_painted_white_whole_and_in_a_piece(tmp_path):
    path = saved(
        tmp_path, pdfs.labelled_figure_pdf("Some prose.", "l2 = 0", "x 7", ("b =",))
    )
    [hidden] = parsing.hidden_figures(path, 1)
    with pymupdf.open(path) as opened:
        page = opened[0].rect

    def area(dpi: int, part: pymupdf.Rect) -> pymupdf.IRect:
        """The hidden area, inside its edges, in the pixels of the image of
        that part of the page."""
        box = (pymupdf.Rect(hidden) + (1, 1, -1, -1)) & part
        return ((box - (part.x0, part.y0, part.x0, part.y0)) * (dpi / 72)).irect

    def image(clip=None, hide=()):
        return pymupdf.Pixmap(parsing.page_image(path, 1, clip, hide))

    whole = area(parsing.PAGE_DPI, page)
    assert dark(image(), whole) > 0  # the drawing and its labels
    assert dark(image(hide=(hidden,)), whole) == 0
    prose = (pymupdf.Rect(72, 100, 140, 115) * (parsing.PAGE_DPI / 72)).irect
    assert dark(image(hide=(hidden,)), prose) > 0  # the prose stays
    part = pymupdf.Rect(100, 380, 400, 520)  # across the figure's top
    seen = area(parsing.PIECE_DPI, part)
    assert dark(image(tuple(part)), seen) > 0
    assert dark(image(tuple(part), (hidden,)), seen) == 0


# --- a page in pieces (decision record 37) -----------------------------------------


def page_with(bracket: bool = False, bar: bool = False) -> bytes:
    """A paragraph of two lines; a column vector, its rows far apart, with
    a bracket drawn beside them or not; a fraction, with its bar or not; and
    a last paragraph."""
    document = pymupdf.open()
    page = document.new_page()
    page.insert_textbox(
        pymupdf.Rect(72, 100, 540, 160),
        "First paragraph, long enough to take two lines of the page. " * 3,
    )
    for i, entry in enumerate(("2", "4", "-2")):
        page.insert_text((300, 220 + 18 * i), entry, fontsize=11)
    if bracket:
        page.draw_line((292, 208), (292, 262))
    page.insert_text((300, 320), "a + b", fontsize=11)
    if bar:
        page.draw_line((296, 324), (336, 324))
    page.insert_text((308, 334), "c", fontsize=11)
    page.insert_textbox(pymupdf.Rect(72, 380, 540, 440), "Last paragraph. " * 8)
    data = document.tobytes()
    document.close()
    return data


def texts(path: Path, hidden=()) -> list[str]:
    """Each piece's required text."""
    return [
        parsing.page_layer(path, 1, hidden, piece.area).required
        for piece in parsing.page_pieces(path, 1, hidden)
    ]


def test_a_page_is_cut_along_rows_without_ink_never_inside_a_paragraph(tmp_path):
    path = saved(tmp_path, page_with())

    found = texts(path)

    # Each line set apart by blank rows is a piece, but a paragraph's lines,
    # a block of text, are one.
    assert [t.split()[0] for t in found] == ["First", "2", "4", "-2", "a", "c", "Last"]
    assert found[0].count("\n") == 1


def test_a_bracket_and_a_fractions_bar_keep_what_they_join_in_one_piece(tmp_path):
    path = saved(tmp_path, page_with(bracket=True, bar=True))

    assert texts(path)[1:3] == ["2\n\n4\n\n-2", "a + b\n\nc"]


def test_a_bar_touching_its_numerator_still_keeps_its_denominator(tmp_path):
    # The bar's ink runs into the numerator's descender, so only the line
    # drawn, not a run of ink of its own, says the denominator below is its.
    def fraction(denominator_at: float) -> Path:
        document = pymupdf.open()
        page = document.new_page()
        page.insert_text((300, 320), "a + y", fontsize=11)
        page.draw_line((296, 321.5), (336, 321.5))
        page.insert_text((308, denominator_at), "c", fontsize=11)
        path = tmp_path / f"fraction-{denominator_at}.pdf"
        path.write_bytes(document.tobytes())
        return path

    assert texts(fraction(331)) == ["a + y\n\nc"]  # 3 points below the bar
    assert texts(fraction(335)) == ["a + y", "c"]  # 7 points: a line apart


def test_a_sum_keeps_its_limits_but_prose_set_as_close_is_cut(tmp_path):
    # TeX sets a big operator's limits 1 to 2 points from it, each a block
    # of its own; set in a maths font, they are one formula.
    def page(font: str, gap: float) -> Path:
        document = pymupdf.open()
        page = document.new_page()
        sigma = 300 + gap + 12  # its ink about 12 points high
        page.insert_text((296, sigma), "S", fontname=font, fontsize=18)
        page.insert_text((320, sigma - 4), "a = b + c", fontname=font, fontsize=11)
        page.insert_text((296, sigma + gap + 5.6), "k=1", fontname=font, fontsize=8)
        page.insert_text((300, 300), "n", fontname=font, fontsize=8)
        path = tmp_path / f"{font}-{gap}.pdf"
        path.write_bytes(document.tobytes())
        return path

    def prose(gap: float) -> Path:
        document = pymupdf.open()
        page = document.new_page()
        page.insert_text((72, 300 + gap + 8), "and the second one", fontsize=11)
        page.insert_text((300, 300), "The first block", fontsize=11)
        path = tmp_path / f"prose-{gap}.pdf"
        path.write_bytes(document.tobytes())
        return path

    assert texts(page("symb", 1.5)) == ["S\na = b + c\nk=1\n\nn"]
    assert texts(page("symb", 6)) == ["n", "S\na = b + c", "k=1"]
    assert texts(prose(1.5)) == ["The first block", "and the second one"]


def test_every_block_of_text_is_in_exactly_one_piece(tmp_path):
    path = saved(tmp_path, page_with(bracket=True))
    pieces = parsing.page_pieces(path, 1)

    # The pieces' areas cover the page, top to bottom, each view inside its
    # area; so the pieces' texts are the page's.
    assert pieces[0].area[1] == 0
    for above, below in itertools.pairwise(pieces):
        assert above.area[3] == below.area[1]
    assert all(pymupdf.Rect(p.area).contains(pymupdf.Rect(p.view)) for p in pieces)
    assert "\n\n".join(texts(path)) == parsing.page_layer(path, 1).required


def test_a_hidden_figure_is_in_no_piece_and_its_labels_are_not_asked_for(tmp_path):
    path = saved(
        tmp_path, pdfs.labelled_figure_pdf("Some prose.", "l2 = 0", "x 7", ("b =",))
    )
    [hidden] = parsing.hidden_figures(path, 1)

    pieces = parsing.page_pieces(path, 1, (hidden,))

    assert not any(
        pymupdf.Rect(p.view).intersects(pymupdf.Rect(hidden) + (1, 1, -1, -1))
        for p in pieces
    )
    assert texts(path, (hidden,)) == ["Some prose.", "l2 = 0"]


def test_a_pieces_layer_is_its_own_text_and_knows_the_whole_page(tmp_path):
    path = saved(tmp_path, page_with())
    second = parsing.page_pieces(path, 1)[1]

    layer = parsing.page_layer(path, 1, (), second.area)

    assert layer.required == "2"
    # Which symbols the page records at all is the whole page's to say.
    assert "First paragraph" in layer.page and "Last paragraph" in layer.page
    assert parsing.page_layer(path, 1).page == ""


def test_symbols_whose_text_layer_is_a_letter_are_read_as_what_they_draw():
    # TeX's symbol fonts set the radical sign where "p" would be, and the
    # extension fonts a summation sign where "X" would be (decision record
    # 30). A test PDF cannot embed those fonts, so the rule is checked on
    # spans as PyMuPDF gives them.
    assert parsing._span_text("p", "MathDesign-CH-Regular-Sy") == "√"
    assert parsing._span_text("−A", "CMSY10") == "−A"  # capitals: calligraphic
    assert parsing._span_text("bx", "CMSY10") == ""  # other symbols: left out
    assert parsing._span_text("X", "MathDesign-CH-Regular-Ex") == "∑"
    assert parsing._span_text("PQRZISTp", "CMEX10") == "∑ ∏ ∫ ∫ ∮ ∪ ∩ √"
    assert parsing._span_text('()[]"#{}DE', "CMEX10") == ""  # big brackets
    assert parsing._span_text("∑∫√", "CMEX10") == "∑ ∫ √"  # already symbols
    assert parsing._span_text("det p", "CharterBT-Roman") == "det p"


def test_lines_in_the_margin_band_are_optional_as_well(tmp_path):
    # A running header, or a book's own first line where it has none: the
    # transcription may have it or not (decision record 29).
    path = saved(
        tmp_path,
        pdfs.maths_pdf(("Some prose.", "l2 - 6l + 1 = 0"), header="5.2. EIGENVALUES"),
    )

    layer = parsing.page_layer(path, 1)

    assert "5.2. EIGENVALUES" in layer.optional


def test_equation_numbers_and_footnote_marks_are_optional(tmp_path):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 120), "Bregman Divergence* This section is optional.")
    page.insert_text((72, 160), "d(x, y) = x - y,")
    page.insert_text((400, 160), "(2.1)")
    page.insert_text((72, 200), "The value x* is the optimum, see (2.1) above.")
    path = saved(tmp_path, document.tobytes())

    layer = parsing.page_layer(path, 1)

    assert "Bregman Divergence This section is optional." in layer.required
    assert "(2.1)" in layer.optional.split("\n")
    assert "*" in layer.optional.split("\n")
    # A star after one letter is maths, and a number mid-sentence is text.
    assert "The value x* is the optimum, see (2.1) above." in layer.required


def test_a_figures_labels_beside_its_drawing_are_optional_too(tmp_path):
    # A plot's tick labels sit beside its axes, outside the drawing: the
    # figure as found by its caption takes them in (record 29).
    path = saved(tmp_path, pdfs.figures_pdf())

    layer = parsing.page_layer(path, 3)

    assert ["1", "2", "3", "4"] == [
        n for n in layer.optional.split("\n\n") if n.isdigit()
    ]
    assert "1" not in layer.required.split("\n\n")
