"""Tests for finding a document's figures (app/parsing.figures, decision
record 29).

Purpose: prove that a figure is found with its labels and its caption, that
the parts of one figure are one figure, that a table's caption above it is
its own, that a figure of thin lines is found by its caption, and that
neither a paragraph about a figure, a framed box of text, nor a scanned
page is taken for one. A drawn table is a figure however small, but a
small grid that cuts through its words is none, and a figure never takes
another's text for its label (decision record 39).
"""

from pathlib import Path

import pymupdf

from app import parsing
from tests import pdfs


def saved(tmp_path: Path, data: bytes) -> Path:
    path = tmp_path / "document.pdf"
    path.write_bytes(data)
    return path


def test_figures_are_found_with_their_captions_and_labels(tmp_path):
    path = saved(tmp_path, pdfs.figures_pdf())

    found = parsing.figures(path)

    assert [(f.page, f.caption) for f in found] == [
        (1, "Figure 1. A drawn figure with two labels."),
        (2, "Figure 2. Two parts of one figure."),
        (2, "Table 1. Some values."),
        (3, "Figure 4. Lines of four lengths."),
    ]
    first = found[0]
    assert "p1" in parsing.figure_text(path, first)
    assert "p2" in parsing.figure_text(path, first)
    # The caption lies outside the figure, inside what is cropped.
    assert pymupdf.Rect(first.caption_rect).y0 >= first.rect[3] - 1
    assert pymupdf.Rect(first.crop).contains(pymupdf.Rect(first.caption_rect))


def test_the_parts_of_one_figure_are_one_figure(tmp_path):
    path = saved(tmp_path, pdfs.figures_pdf())

    both = parsing.figures(path)[1]

    rect = pymupdf.Rect(both.rect)
    assert rect.x0 <= 80 and rect.x1 >= 530  # both drawings
    text = parsing.figure_text(path, both)
    assert "(a) Before." in text and "(b) After." in text


def test_a_tables_caption_above_it_is_its_own(tmp_path):
    path = saved(tmp_path, pdfs.figures_pdf())

    table = parsing.figures(path)[2]

    assert table.caption_rect[3] <= table.rect[1] + 1
    assert parsing.figure_text(path, table).split() == [
        "Name",
        "Value",
        "alpha",
        "12",
        "beta",
        "34",
    ]


def test_a_figure_of_thin_lines_is_found_by_its_caption(tmp_path):
    path = saved(tmp_path, pdfs.figures_pdf())

    lines = parsing.figures(path)[3]

    assert parsing.figure_text(path, lines).split() == ["1", "2", "3", "4"]


def test_a_paragraph_about_a_figure_and_a_framed_box_are_no_figures(tmp_path):
    path = saved(tmp_path, pdfs.figures_pdf())

    found = parsing.figures(path)

    assert not any("Figure 3" in (f.caption or "") for f in found)
    assert all(f.page != 3 or f.caption for f in found)  # the framed box


def test_a_table_whose_rules_run_past_the_page_edge_is_found_whole(tmp_path):
    # A textbook's wide table, set with its rules a few points past both
    # edges of the page (Data.pdf, Table 2.2). Clustering left out every
    # drawing not wholly on the page, and without its rules the table was
    # no cluster at all.
    document = pymupdf.open()
    page = document.new_page()
    width = page.rect.width
    page.insert_textbox(pymupdf.Rect(72, 40, 540, 110), pdfs.PROSE, fontsize=10)
    page.insert_text((180, 135), "Table 2. A wide table.", fontsize=8)
    for y in (145, 175, 205, 235):
        page.draw_line((-7, y), (width + 7, y))
    for x in (150, 300, 450):
        page.draw_line((x, 145), (x, 235))
    rows = [("Kind", "Meaning", "Example"), ("ratio", "a * x", "mass")]
    for n, row in enumerate(rows):
        for x, cell in zip((40, 170, 320), row):
            page.insert_text((x, 165 + n * 30), cell, fontsize=10)
    path = saved(tmp_path, document.tobytes())

    found = parsing.figures(path)

    assert [f.caption for f in found] == ["Table 2. A wide table."]
    rect = pymupdf.Rect(found[0].rect)
    assert rect.x0 <= 1 and rect.x1 >= width - 1  # all of it, cut at the page
    assert "Kind" in parsing.figure_text(path, found[0])


def test_a_page_that_is_one_picture_is_a_scan_unless_it_is_the_document(tmp_path):
    assert parsing.figures(saved(tmp_path, pdfs.picture_pdf(pages=2))) == []
    single = parsing.figures(saved(tmp_path, pdfs.picture_pdf(pages=1)))
    assert len(single) == 1 and single[0].caption is None


def test_a_figure_image_is_a_png_of_the_figure_and_its_caption(tmp_path):
    path = saved(tmp_path, pdfs.figures_pdf())
    figure = parsing.figures(path)[0]

    image = pymupdf.Pixmap(parsing.figure_image(path, figure))

    crop = pymupdf.Rect(figure.crop)
    assert abs(image.width - (crop.width + 12) * parsing.FIGURE_DPI / 72) < 3


def test_a_figures_key_is_its_page_and_place():
    figure = parsing.Figure(page=3, rect=(10.4, 20.6, 300.0, 400.2))
    assert figure.key == "3:10,21,300,400"


def test_captions_are_known_by_their_label_and_punctuation():
    for caption in (
        "Figure 2.1. Lines",
        "Fig. 3: A plot",
        "Table 4 - Values",
        "FIGURE 7. X",
    ):
        assert parsing.CAPTION.match(caption), caption
    for prose in ("Figure 2.15 shows four points", "Tables are text", "A figure 1."):
        assert not parsing.CAPTION.match(prose), prose


def test_labels_just_beside_a_figure_are_its_own(tmp_path):
    # As panel (d) of the data chapter's Figure 2.4 sets it: a colour scale's
    # numbers just right of the figure's edge, past every drawing. A short
    # note further off is not the figure's.
    document = pymupdf.open()
    page = document.new_page()
    page.insert_textbox(pymupdf.Rect(72, 60, 540, 120), pdfs.PROSE)
    page.draw_rect(pymupdf.Rect(100, 150, 400, 350), fill=(0.8, 0.8, 0.8))
    for i, label in enumerate(("10", "15", "20", "25", "30")):
        page.insert_text((402, 345 - 45 * i), label, fontsize=7)
    page.insert_text((470, 250), "Note", fontsize=7)
    page.insert_text((200, 370), "Figure 7. A map with its colour scale.", fontsize=9)
    page.insert_textbox(pymupdf.Rect(72, 400, 540, 480), pdfs.PROSE)
    path = saved(tmp_path, document.tobytes())

    [figure] = parsing.figures(path)

    assert figure.rect[2] >= 408  # out to the numbers' right edge
    text = parsing.figure_text(path, figure).split()
    assert all(n in text for n in ("10", "15", "20", "25", "30"))
    assert "Note" not in text


def ruled(page: pymupdf.Page, x: list[float], y: list[float]) -> None:
    """A grid of rules: a line along each y, from the first x to the last,
    and down each x."""
    for at in y:
        page.draw_line((x[0], at), (x[-1], at))
    for at in x:
        page.draw_line((at, y[0]), (at, y[-1]))


def small_table(tmp_path: Path, row: float) -> Path:
    """A page with a framed box and, 4 points below it, a table of three
    rows each row points high: n, n! and 2n for 0 and 1."""
    document = pymupdf.open()
    page = document.new_page()
    page.insert_textbox(pymupdf.Rect(72, 60, 540, 140), pdfs.PROSE, fontsize=10)
    page.draw_rect(pymupdf.Rect(72, 300, 540, 396), fill=(0.9, 0.95, 0.95))
    page.insert_text((80, 320), "DEFINITION", fontsize=9)
    x, y = [72.0, 150.0, 230.0, 310.0], [400 + n * row for n in range(4)]
    ruled(page, x, y)
    for n, cells in enumerate((("n", "0", "1"), ("n!", "1", "1"), ("2n", "1", "2"))):
        for left, cell in zip(x, cells):
            # A 10-point word's box is 13.7 points high, 10.75 of them above
            # its baseline: centred in its row.
            page.insert_text((left + 6, y[n] + row / 2 + 4.0), cell, fontsize=10)
    page.insert_textbox(pymupdf.Rect(72, 480, 540, 560), pdfs.PROSE, fontsize=10)
    return saved(tmp_path, document.tobytes())


def test_a_small_drawn_table_is_a_figure_of_its_own(tmp_path):
    # Combinatorics From Zero, page 10: a table of n, n! and 2ⁿ, three rows
    # and 60 points high, under the height a drawing needs to be a figure,
    # just below a framed box. It was left as text, three rows of numbers,
    # while the book's taller tables were each shown as a picture.
    path = small_table(tmp_path, row=20)
    assert 60 < pymupdf.open(path)[0].rect.height * parsing.FIGURE_MIN_HEIGHT

    box, table = parsing.figures(path)

    assert pymupdf.Rect(box.rect).y1 < 400  # the box alone
    assert pymupdf.Rect(table.rect).y0 >= 399 and pymupdf.Rect(table.rect).y1 <= 461
    assert table.caption is None
    assert parsing.figure_text(path, table).split() == [
        "n", "0", "1", "n!", "1", "1", "2n", "1", "2",
    ]  # fmt: skip


def test_a_table_ruled_tight_around_its_words_is_one(tmp_path):
    # LaTeX rules a table's rows 12 points apart for 10-point text, closer
    # than its words' boxes are high: each word reaches a point past its
    # cell, and is in it all the same.
    path = small_table(tmp_path, row=12)

    _, table = parsing.figures(path)

    assert pymupdf.Rect(table.rect).y0 >= 399
    assert "n!" in parsing.figure_text(path, table)


def test_a_small_grid_through_its_words_or_a_ruled_line_is_no_table(tmp_path):
    # Rules that cross a line of text, as a plot's axes or a matrix's
    # brackets do: a grid, but its words are not each in one cell. And a
    # line of text in a frame with a rule down it: one row, no table.
    document = pymupdf.open()
    page = document.new_page()
    page.insert_textbox(pymupdf.Rect(72, 60, 540, 140), pdfs.PROSE, fontsize=10)
    ruled(page, [72.0, 150.0, 300.0], [200.0, 222.0])
    page.insert_text((80, 215), "Ramsey", fontsize=10)
    page.insert_text((158, 215), "R(3,3) = 6", fontsize=10)
    ruled(page, [72.0, 186.0, 300.0], [400.0, 430.0, 460.0])
    page.insert_text((120, 418), "a long label across", fontsize=10)
    page.insert_text((80, 448), "x", fontsize=10)
    path = saved(tmp_path, document.tobytes())

    assert parsing.figures(path) == []


def test_a_figure_takes_no_label_from_the_figure_above_it(tmp_path):
    # Combinatorics From Zero, page 51: a table's last row, "7 1 63 301",
    # lies within reach of the labels set above the framed box under it,
    # and the box took it for its own.
    document = pymupdf.open()
    page = document.new_page()
    page.draw_rect(pymupdf.Rect(150, 100, 450, 300))
    page.insert_text((160, 296), "7 63 301", fontsize=9)
    page.draw_rect(pymupdf.Rect(150, 312, 450, 420), fill=(0.95, 0.9, 1.0))
    page.insert_text((160, 330), "WORKED EXAMPLE", fontsize=9)
    path = saved(tmp_path, document.tobytes())

    above, box = parsing.figures(path)

    assert "301" in parsing.figure_text(path, above)
    assert pymupdf.Rect(box.rect).y0 >= 311
    assert "301" not in parsing.figure_text(path, box)
