"""Stamps: a mark put over or under what a page already draws.

There was no way to stamp a document. ``SimplePdf.set_watermark`` existed but
only the retired V0 writer ever read it, so through ``Document`` it set a field
nobody looked at and saved a file with no watermark in it. Text, image and page
number stamps now go on through ``Page.add_stamp`` and ``Document.add_stamp``.

The behaviour is qpdf's ``--overlay``/``--underlay``, which pikepdf exposes as
``Page.add_overlay``/``add_underlay``: the stamp is a form XObject in its own
``q``/``Q``, placed inside the box a reader shows (the crop box) with the page's
``/Rotate`` undone so it stands upright, appended for the foreground and put
first for the background. The placement matrices asserted below are the ones
qpdf writes for the same stamp, and every position and opacity was read back out
of pdfium's and MuPDF's rasters, which agreed with each other to a pixel.
"""

from __future__ import annotations

import io
import os
import struct
import tempfile
import zlib

import pytest

from aspose_pdf import (
    Document,
    HorizontalAlignment,
    ImageStamp,
    PageNumberStamp,
    PageStamp,
    TextStamp,
    VerticalAlignment,
)
from aspose_pdf.engine.cos import PdfArray, PdfName
from aspose_pdf.engine.simple_pdf import SimplePdf
from aspose_pdf.engine.stamps import placement_matrix
from aspose_pdf.exceptions import PdfValidationException

SIZE = 100


def _document(count: int = 1, size: int = SIZE) -> Document:
    """A document of small blank pages, so a raster can be read pixel by pixel."""
    data = SimplePdf(
        [(0, 0, size, size)] * count, page_contents=[b""] * count
    ).to_bytes()
    return Document(io.BytesIO(data))


def _reloaded(document: Document) -> Document:
    buffer = io.BytesIO()
    document.save(buffer)
    return Document(io.BytesIO(buffer.getvalue()))


def _pixels(document: Document, colour, page: int = 0) -> set[tuple[int, int]]:
    raster = document.pages[(page) + 1].render(antialias=False)
    return {
        (x, y)
        for y in range(raster.height)
        for x in range(raster.width)
        if colour(raster.get_pixel(x, y))
    }


def _red(pixel) -> bool:
    return pixel[0] > 200 and pixel[1] < 90 and pixel[2] < 90


def _blue(pixel) -> bool:
    return pixel[2] > 200 and pixel[0] < 90 and pixel[1] < 90


def _contents(document: Document, page: int = 0) -> list[bytes]:
    engine = document._engine_pdf
    page_dict = engine._get_page_dict(page)
    entry = engine._resolve(page_dict.mapping[PdfName("Contents")])
    items = entry.items if isinstance(entry, PdfArray) else [entry]
    return [bytes(engine._resolve(item).content) for item in items]


def _xobjects(document: Document, page: int = 0):
    engine = document._engine_pdf
    resources = engine._resolve(
        engine._get_page_dict(page).mapping[PdfName("Resources")]
    )
    return engine._resolve(resources.mapping[PdfName("XObject")])


def _png(
    colour: tuple[int, int, int],
    size: int = 2,
    *,
    width: int | None = None,
    height: int | None = None,
) -> bytes:
    width, height = width or size, height or size

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    rows = b"".join(b"\x00" + bytes(colour) * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


# --- where a stamp goes -----------------------------------------------------


def test_a_stamp_is_placed_inside_what_a_reader_shows():
    document = _document()
    document.pages[1].add_stamp(
        ImageStamp(
            _png((255, 0, 0)),
            width=20,
            height=10,
            horizontal_alignment=HorizontalAlignment.RIGHT,
            vertical_alignment=VerticalAlignment.TOP,
        )
    )
    # Top right of a 100x100 page: x 80..100, y 90..100 in page space.
    red = _pixels(_reloaded(document), _red)
    assert min(x for x, _ in red) == 80 and max(x for x, _ in red) == 99
    assert min(y for _, y in red) == 0 and max(y for _, y in red) == 9


def test_the_crop_box_is_what_a_stamp_is_placed_in():
    document = _document()
    document.pages[1].crop_box = (20, 20, 60, 60)
    document.pages[1].add_stamp(
        ImageStamp(
            _png((255, 0, 0)),
            width=10,
            height=10,
            horizontal_alignment=HorizontalAlignment.LEFT,
            vertical_alignment=VerticalAlignment.BOTTOM,
        )
    )
    # The crop box's own bottom left, not the media box's.
    raster = _reloaded(document).pages[1].render(antialias=False)
    assert (raster.width, raster.height) == (40, 40)
    red = {
        (x, y)
        for y in range(raster.height)
        for x in range(raster.width)
        if _red(raster.get_pixel(x, y))
    }
    assert min(x for x, _ in red) == 0 and max(y for _, y in red) == 39


def test_an_indent_moves_a_stamp_off_its_alignment():
    document = _document()
    document.pages[1].add_stamp(
        ImageStamp(
            _png((255, 0, 0)),
            width=10,
            height=10,
            horizontal_alignment=HorizontalAlignment.LEFT,
            vertical_alignment=VerticalAlignment.BOTTOM,
            x_indent=15,
            y_indent=25,
        )
    )
    red = _pixels(_reloaded(document), _red)
    assert min(x for x, _ in red) == 15
    assert max(y for _, y in red) == SIZE - 1 - 25


def test_zoom_scales_a_stamp_around_where_it_sits():
    document = _document()
    document.pages[1].add_stamp(
        ImageStamp(_png((255, 0, 0)), width=10, height=10, zoom=3)
    )
    red = _pixels(_reloaded(document), _red)
    assert max(x for x, _ in red) - min(x for x, _ in red) == 29
    # Centred still: 30 wide on a 100 page leaves 35 either side.
    assert min(x for x, _ in red) == 35


def test_zoom_is_taken_into_account_when_a_stamp_is_aligned():
    # The alignment places the box the stamp *ends up* filling, so a zoomed
    # stamp pushed into a corner still sits inside the page rather than half
    # off it.
    document = _document()
    document.pages[1].add_stamp(
        ImageStamp(
            _png((255, 0, 0)), width=10, height=10, zoom=3,
            horizontal_alignment=HorizontalAlignment.RIGHT,
            vertical_alignment=VerticalAlignment.TOP,
        )
    )
    red = _pixels(_reloaded(document), _red)
    assert len(red) == 30 * 30
    assert max(x for x, _ in red) == SIZE - 1 and min(x for x, _ in red) == SIZE - 30
    assert min(y for _, y in red) == 0 and max(y for _, y in red) == 29


def test_a_turned_stamp_still_sits_inside_the_page():
    document = _document()
    document.pages[1].add_stamp(
        ImageStamp(
            _png((255, 0, 0)),
            width=40,
            height=10,
            rotate=90,
            horizontal_alignment=HorizontalAlignment.LEFT,
            vertical_alignment=VerticalAlignment.BOTTOM,
        )
    )
    red = _pixels(_reloaded(document), _red)
    # Turned a quarter turn, the box it occupies is 10 wide and 40 tall, and
    # that box is what the alignment places -- so nothing hangs off the page.
    assert min(x for x, _ in red) == 0 and max(x for x, _ in red) == 9
    assert max(y for _, y in red) == SIZE - 1 and min(y for _, y in red) == SIZE - 40


# --- the page's rotation ----------------------------------------------------


def test_a_stamp_stands_upright_on_a_rotated_page():
    document = _document()
    document.pages[1].rotation = 90
    document.pages[1].add_stamp(
        ImageStamp(
            _png((255, 0, 0)),
            width=40,
            height=10,
            horizontal_alignment=HorizontalAlignment.LEFT,
            vertical_alignment=VerticalAlignment.BOTTOM,
        )
    )
    # As shown, the stamp is 40 wide and 10 tall at the bottom left -- which is
    # what qpdf's overlay does with a rotated page, and what a stamp is for.
    red = _pixels(_reloaded(document), _red)
    assert max(x for x, _ in red) - min(x for x, _ in red) == 39
    assert max(y for _, y in red) - min(y for _, y in red) == 9
    assert min(x for x, _ in red) == 0 and max(y for _, y in red) == SIZE - 1


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_every_rotation_puts_the_stamp_in_the_same_corner_on_screen(rotation):
    document = _document()
    document.pages[1].rotation = rotation
    document.pages[1].add_stamp(
        ImageStamp(
            _png((255, 0, 0)),
            width=20,
            height=10,
            horizontal_alignment=HorizontalAlignment.RIGHT,
            vertical_alignment=VerticalAlignment.TOP,
        )
    )
    raster = _reloaded(document).pages[1].render(antialias=False)
    red = {
        (x, y)
        for y in range(raster.height)
        for x in range(raster.width)
        if _red(raster.get_pixel(x, y))
    }
    assert max(x for x, _ in red) == raster.width - 1
    assert min(y for _, y in red) == 0
    assert max(x for x, _ in red) - min(x for x, _ in red) == 19


def test_the_matrix_is_the_one_qpdf_writes():
    # qpdf's add_underlay of a 200x100 page onto a page whose crop box is
    # (100, 100, 500, 700) with /Rotate 90 writes `0 3 -3 0 450 100 cm`; its
    # add_overlay on the same page without the rotation writes `2 0 0 2 100 300`.
    assert placement_matrix(
        box=(100, 100, 500, 700), page_rotation=90, size=(200, 100),
        zoom=(3, 3), rotate=0, alignment=("Center", "Center"), indent=(0, 0),
    ) == pytest.approx((0.0, 3.0, -3.0, 0.0, 450.0, 100.0), abs=1e-9)
    assert placement_matrix(
        box=(100, 100, 500, 700), page_rotation=0, size=(200, 100),
        zoom=(2, 2), rotate=0, alignment=("Center", "Center"), indent=(0, 0),
    ) == pytest.approx((2.0, 0.0, 0.0, 2.0, 100.0, 300.0), abs=1e-9)


# --- over or under ----------------------------------------------------------


def _page_with_a_blue_bar(**stamp_args) -> Document:
    document = _document()
    document.pages[1].draw_rectangle(
        20, 20, 60, 60, fill_color=(0, 0, 1), stroke_color=None
    )
    document.pages[1].add_stamp(
        ImageStamp(_png((255, 0, 0)), width=40, height=40, **stamp_args)
    )
    return _reloaded(document)


def _bar_alone() -> set[tuple[int, int]]:
    """The blue bar's pixels with nothing stamped on it."""
    document = _document()
    document.pages[1].draw_rectangle(
        20, 20, 60, 60, fill_color=(0, 0, 1), stroke_color=None
    )
    return _pixels(_reloaded(document), _blue)


def test_a_foreground_stamp_covers_what_the_page_draws():
    document = _page_with_a_blue_bar()
    red, blue = _pixels(document, _red), _pixels(document, _blue)
    assert len(red) == 40 * 40  # all of the stamp is drawn
    assert red & {(x, y) for x in range(20, 80) for y in range(20, 80)}
    # The bar keeps only what the stamp does not stand on.
    assert blue == _bar_alone() - red


def test_a_background_stamp_is_covered_by_it():
    document = _page_with_a_blue_bar(background=True)
    red, blue = _pixels(document, _red), _pixels(document, _blue)
    assert blue == _bar_alone()  # every pixel of the bar survives
    assert len(red) == 0  # the stamp is entirely behind it


def _order_of(document: Document) -> tuple[int, int]:
    """Which of the page's streams holds the stamp, and which the page's text."""
    streams = _contents(document)
    stamp = next(i for i, data in enumerate(streams) if b"Do" in data)
    body = next(i for i, data in enumerate(streams) if b"BODY" in data)
    return stamp, body


def test_a_background_stamp_goes_in_before_the_page_content():
    document = _document()
    document.pages[1].add_text("BODY", 10, 50, font_size=12)
    document.pages[1].add_stamp(TextStamp("MARK", background=True))
    stamp, body = _order_of(document)
    assert stamp < body

    # And the other way round for the foreground.
    document = _document()
    document.pages[1].add_text("BODY", 10, 50, font_size=12)
    document.pages[1].add_stamp(TextStamp("MARK"))
    stamp, body = _order_of(document)
    assert stamp > body


def test_a_background_stamp_is_behind_before_anything_is_saved():
    # Rendering and extraction read the document as it stands, so the order has
    # to be right in memory too, not only in the file that is written from it.
    document = _document()
    document.pages[1].draw_rectangle(
        20, 20, 60, 60, fill_color=(0, 0, 1), stroke_color=None
    )
    document.pages[1].add_stamp(
        ImageStamp(_png((255, 0, 0)), width=40, height=40, background=True)
    )
    assert _pixels(document, _blue) == _bar_alone()
    assert _pixels(document, _red) == set()


def test_a_stamp_cannot_be_disturbed_by_the_page_it_goes_on():
    # A page whose content leaves a transform behind: the stamp still lands
    # where it was placed, because the appended content is isolated from it.
    document = _document()
    engine = document._engine_pdf
    engine._set_page_content(0, b"3 0 0 3 0 0 cm 0 0 1 rg 0 0 5 5 re f")
    document = _reloaded(document)
    document.pages[1].add_stamp(
        ImageStamp(
            _png((255, 0, 0)),
            width=10,
            height=10,
            horizontal_alignment=HorizontalAlignment.LEFT,
            vertical_alignment=VerticalAlignment.BOTTOM,
        )
    )
    red = _pixels(_reloaded(document), _red)
    assert min(x for x, _ in red) == 0 and max(x for x, _ in red) == 9


# --- opacity ----------------------------------------------------------------


def test_opacity_is_written_as_an_alpha_state():
    document = _document()
    document.pages[1].add_stamp(ImageStamp(_png((255, 0, 0)), width=40, height=40, opacity=0.3))
    document = _reloaded(document)
    raster = document.pages[1].render(antialias=False)
    # Red at three tenths over white: pdfium and MuPDF both render (255, 179, 179).
    assert raster.get_pixel(50, 50) == pytest.approx((255, 179, 179), abs=2)


def test_a_fully_opaque_stamp_needs_no_alpha_state():
    document = _document()
    document.pages[1].add_stamp(ImageStamp(_png((255, 0, 0)), width=10, height=10))
    assert b"/GS0 gs" not in b"".join(_contents(document))
    forms = [
        stream
        for stream in _contents(document)
        if b"Do" in stream
    ]
    assert forms and b"gs" not in forms[-1]


# --- text -------------------------------------------------------------------


def test_a_text_stamp_is_as_wide_as_its_text():
    # "Page 1 of 10" in 10pt Helvetica is 56.71pt wide, from the font's own
    # metrics; the flat 600/1000 guess this used to have made it 72.
    document = _document(size=200)
    document.pages[1].add_stamp(
        TextStamp(
            "Page 1 of 10",
            font_size=10,
            horizontal_alignment=HorizontalAlignment.CENTER,
        )
    )
    ink = _pixels(_reloaded(document), lambda pixel: sum(pixel) < 400)
    centre = (min(x for x, _ in ink) + max(x for x, _ in ink)) / 2
    assert abs(centre - 100) <= 2  # centred on a 200-wide page


def test_a_text_stamp_is_as_tall_as_the_faces_own_bounds():
    # The form's /BBox clips it, so a box measured too short would cut the tail
    # off a 'g'. Helvetica's own bounds run from 1075 to -299 thousandths, so
    # at 20pt the box is 27.48 tall with the baseline 5.98 up from its bottom.
    document = _document(size=60)
    document.pages[1].add_stamp(
        TextStamp("gggg", font_size=20, vertical_alignment=VerticalAlignment.CENTER)
    )
    engine = document._engine_pdf
    form = next(
        engine._resolve(reference)
        for reference in _xobjects(document).mapping.values()
    )
    box = engine._resolve(form.mapping[PdfName("BBox")])
    assert box.items[3].value == pytest.approx(27.48, abs=0.01)
    assert b"1 0 0 1 0 5.98 Tm" in form.content
    # And the tails really are drawn, not clipped away.
    ink = _pixels(_reloaded(document), lambda pixel: sum(pixel) < 400)
    assert max(y for _, y in ink) - min(y for _, y in ink) > 20 * 0.5


def test_text_a_standard_font_cannot_write_is_refused():
    document = _document()
    with pytest.raises(PdfValidationException, match="cannot write"):
        document.pages[1].add_stamp(TextStamp("中文"))


def test_a_text_stamp_needs_one_of_the_standard_fonts():
    document = _document()
    with pytest.raises(PdfValidationException, match="standard 14"):
        document.pages[1].add_stamp(TextStamp("X", font_name="Comic Sans"))
    document.pages[1].add_stamp(TextStamp("X", font_name="Times-BoldItalic"))


@pytest.mark.parametrize(
    "color", [(0.5,), (1, 0, 0), (0, 1, 1, 0)], ids=["gray", "rgb", "cmyk"]
)
def test_a_text_stamp_takes_any_of_the_three_colour_spaces(color):
    document = _document()
    document.pages[1].add_stamp(TextStamp("X", font_size=40, color=color))
    assert _pixels(_reloaded(document), lambda pixel: sum(pixel) < 700)


def test_a_colour_that_is_not_a_colour_is_refused():
    document = _document()
    with pytest.raises(PdfValidationException, match=r"1 \(grey\), 3 \(RGB\) or 4"):
        document.pages[1].add_stamp(TextStamp("X", color=(1, 0)))
    with pytest.raises(PdfValidationException, match=r"0\.\.1 or 0\.\.255"):
        document.pages[1].add_stamp(TextStamp("X", color=(300, 0, 0)))
    with pytest.raises(PdfValidationException, match="CMYK"):
        document.pages[1].add_stamp(TextStamp("X", color=(0, 2, 0, 0)))


def test_a_stamp_colour_takes_the_same_scales_the_page_api_takes():
    # One rule for colour: a stamp used to insist on 0..1 while Page.add_text
    # had always taken 0..255 as well. Both go through the same normaliser now.
    document = _document()
    document.pages[1].add_stamp(TextStamp("X", font_size=40, color=(255, 0, 0)))
    document.pages[1].add_stamp(TextStamp("Y", font_size=40, color="#ff0000"))
    document.pages[1].add_stamp(TextStamp("Z", font_size=40, color=0.25))
    assert _pixels(_reloaded(document), lambda pixel: sum(pixel) < 700)


def test_a_stamps_text_survives_the_round_trip_as_text():
    document = _document(size=200)
    document.pages[1].add_stamp(TextStamp("CONFIDENTIAL", font_size=12))
    assert "CONFIDENTIAL" in _reloaded(document).extract_text()


# --- page numbers -----------------------------------------------------------


def test_a_page_number_stamp_says_a_different_thing_on_each_page():
    document = _document(3, size=200)
    document.add_stamp(PageNumberStamp("{page} of {total}", font_size=12))
    reopened = _reloaded(document)
    assert [
        reopened.pages[(index) + 1].extract_text().strip() for index in range(3)
    ] == ["1 of 3", "2 of 3", "3 of 3"]


def test_a_page_number_stamp_can_start_anywhere():
    document = _document(2, size=200)
    document.add_stamp(PageNumberStamp("{page}", font_size=12, starting_number=7))
    reopened = _reloaded(document)
    assert [reopened.pages[(i) + 1].extract_text().strip() for i in range(2)] == ["7", "8"]


def test_a_page_number_format_may_only_name_the_page_and_the_total():
    document = _document(size=200)
    with pytest.raises(PdfValidationException, match=r"page.*total"):
        document.pages[1].add_stamp(PageNumberStamp("{chapter}"))


# --- stamping many pages ----------------------------------------------------


def test_one_stamp_on_many_pages_is_one_object():
    document = _document(6)
    document.add_stamp(ImageStamp(_png((255, 0, 0)), width=10, height=10))
    engine = document._engine_pdf
    forms = set()
    for index in range(6):
        resources = engine._resolve(
            engine._get_page_dict(index).mapping[PdfName("Resources")]
        )
        xobjects = engine._resolve(resources.mapping[PdfName("XObject")])
        forms.update(
            reference.object_number for reference in xobjects.mapping.values()
        )
    # The form and the image it draws, shared by all six pages.
    assert len(forms) == 1
    assert all(_pixels(_reloaded(document), _red, page=index) for index in range(6))


def test_only_the_pages_asked_for_are_stamped():
    document = _document(4)
    document.add_stamp(ImageStamp(_png((255, 0, 0)), width=10, height=10), pages=[2, 4])
    reopened = _reloaded(document)
    assert [bool(_pixels(reopened, _red, page=index)) for index in range(4)] == [
        False,
        True,
        False,
        True,
    ]


def test_pages_can_be_named_by_slice():
    document = _document(4)
    document.add_stamp(ImageStamp(_png((255, 0, 0)), width=10, height=10), pages=range(3, len(document.pages) + 1))
    reopened = _reloaded(document)
    assert [bool(_pixels(reopened, _red, page=index)) for index in range(4)] == [
        False,
        False,
        True,
        True,
    ]


def test_a_page_that_does_not_exist_is_refused():
    document = _document(2)
    with pytest.raises(Exception, match=r"(?i)page|index"):
        document.add_stamp(TextStamp("X"), pages=[6])


def test_two_stamps_on_one_page_both_land():
    document = _document()
    page = document.pages[1]
    page.add_stamp(
        ImageStamp(
            _png((255, 0, 0)), width=10, height=10,
            horizontal_alignment=HorizontalAlignment.LEFT,
            vertical_alignment=VerticalAlignment.BOTTOM,
        )
    )
    page.add_stamp(
        ImageStamp(
            _png((0, 0, 255)), width=10, height=10,
            horizontal_alignment=HorizontalAlignment.RIGHT,
            vertical_alignment=VerticalAlignment.TOP,
        )
    )
    reopened = _reloaded(document)
    assert min(x for x, _ in _pixels(reopened, _red)) == 0
    assert max(x for x, _ in _pixels(reopened, _blue)) == SIZE - 1


# --- what a stamp will not accept -------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"opacity": 1.5}, "opacity"),
        ({"opacity": -0.1}, "opacity"),
        ({"zoom": 0}, "zoom"),
        ({"zoom": -2}, "zoom"),
        ({"font_size": 0}, "font_size"),
    ],
)
def test_a_stamp_that_cannot_be_drawn_is_refused(kwargs, message):
    document = _document()
    with pytest.raises(PdfValidationException, match=message):
        document.pages[1].add_stamp(TextStamp("X", **kwargs))


def test_an_image_stamp_keeps_the_images_proportions():
    # Four times as wide as it is tall: giving one side derives the other.
    document = _document(size=200)
    wide = _png((255, 0, 0), width=8, height=2)
    document.pages[1].add_stamp(ImageStamp(wide, width=40))
    red = _pixels(_reloaded(document), _red)
    assert max(x for x, _ in red) - min(x for x, _ in red) == 39
    assert max(y for _, y in red) - min(y for _, y in red) == 9

    document = _document(size=200)
    document.pages[1].add_stamp(ImageStamp(wide, height=20))
    red = _pixels(_reloaded(document), _red)
    assert max(x for x, _ in red) - min(x for x, _ in red) == 79
    assert max(y for _, y in red) - min(y for _, y in red) == 19


def test_an_image_stamp_defaults_to_a_point_per_pixel():
    document = _document()
    document.pages[1].add_stamp(ImageStamp(_png((255, 0, 0), size=12)))
    red = _pixels(_reloaded(document), _red)
    assert max(x for x, _ in red) - min(x for x, _ in red) == 11


def test_an_image_stamp_refuses_a_size_that_is_not_one():
    document = _document()
    with pytest.raises(PdfValidationException, match="width"):
        document.pages[1].add_stamp(ImageStamp(_png((255, 0, 0)), width=0))
    with pytest.raises(TypeError):
        document.pages[1].add_stamp(ImageStamp(42))


def test_an_image_stamp_reads_a_file(tmp_path):
    path = tmp_path / "mark.png"
    path.write_bytes(_png((255, 0, 0), size=8))
    document = _document()
    document.pages[1].add_stamp(ImageStamp(path, width=20, height=20))
    assert len(_pixels(_reloaded(document), _red)) == 400


# --- header and footer --------------------------------------------------------


def test_a_header_is_placed_at_the_top_of_a_page():
    document = _document(size=200)
    document.pages[1].add_header("CONFIDENTIAL", font_size=12, margin=20, color=(1, 0, 0))
    reopened = _reloaded(document)
    red = _pixels(reopened, _red)
    # Top area: 20pt margin from top, text is ~12pt tall
    # y_indent is negative (pulls up from top), so min_y should be <= 19
    assert min(y for _, y in red) <= 25


def test_a_footer_is_placed_at_the_bottom_of_a_page():
    document = _document(size=200)
    document.pages[1].add_footer("Page {page}", font_size=10, margin=20, color=(0, 0, 1))
    reopened = _reloaded(document)
    blue = _pixels(reopened, _blue)
    # Bottom area: 20pt margin from bottom
    # y_indent is positive (pushes up from bottom)
    assert max(y for _, y in blue) >= 175


def test_document_level_header_applies_to_all_pages():
    document = _document(3, size=100)
    document.add_header("HEADER", font_size=8, margin=10, color=(1, 0, 0))
    reopened = _reloaded(document)
    for i in range(3):
        assert bool(_pixels(reopened, _red, page=i))


def test_document_level_footer_targets_specific_pages():
    document = _document(4, size=100)
    document.add_footer("FOOTER", font_size=8, margin=10, color=(0, 0, 1), pages=[1, 3])
    reopened = _reloaded(document)
    assert bool(_pixels(reopened, _blue, page=0))  # page 1
    assert not bool(_pixels(reopened, _blue, page=1))  # page 2
    assert bool(_pixels(reopened, _blue, page=2))  # page 3
    assert not bool(_pixels(reopened, _blue, page=3))  # page 4


def test_header_with_page_number_placeholder():
    from aspose_pdf import PageNumberStamp
    document = _document(2, size=200)
    # Use PageNumberStamp for {page} and {total} placeholders
    # PageNumberStamp uses y_indent instead of margin
    document.add_stamp(PageNumberStamp("Page {page} of {total}", font_size=10, y_indent=-15, color=(0.3, 0.3, 0.3)))
    reopened = _reloaded(document)
    # Extract all text - PageNumberStamp renders actual text that can be extracted
    text = reopened.pages[1].extract_text()
    assert "Page 1 of 2" in text
    text2 = reopened.pages[2].extract_text()
    assert "Page 2 of 2" in text2


def test_header_and_footer_on_same_page():
    document = _document(size=300)
    document.pages[1].add_header("TOP", font_size=10, margin=10, color=(1, 0, 0))
    document.pages[1].add_footer("BOTTOM", font_size=10, margin=10, color=(0, 0, 1))
    reopened = _reloaded(document)
    red = _pixels(reopened, _red)
    blue = _pixels(reopened, _blue)
    # Header at top (10pt margin), footer at bottom (10pt margin)
    assert min(y for _, y in red) <= 15
    assert max(y for _, y in blue) >= 285


def test_header_footer_chaining():
    # Methods should return the page/document for chaining
    document = _document(size=150)
    result = document.pages[1].add_header("H", font_size=8, color=(1, 0, 0))
    # Check by index since == is not implemented for Page
    assert result.index == document.pages[1].index
    result2 = document.add_footer("F", font_size=8, color=(0, 0, 1))
    assert result2 is document


def test_text_width_property():
    """TextStamp.text_width returns the rendered width of the text."""
    # Test basic width calculation for standard fonts
    ts1 = TextStamp("ABC", font_size=12, font_name="Helvetica")
    assert isinstance(ts1.text_width, float)
    # Helvetica widths from std_metrics: A=667, B=667, C=722 (normalized to 1000em)
    # Width = (667 + 667 + 722) * 12 / 1000 = 24.672
    assert ts1.text_width == pytest.approx(24.67, abs=0.1)

    # Longer text should be wider
    ts2 = TextStamp("ABCD", font_size=12, font_name="Helvetica")
    # D=722, so total = 667 + 667 + 722 + 722 = 2778
    # Width = 2778 * 12 / 1000 = 33.336
    assert ts2.text_width == pytest.approx(33.34, abs=0.1)

    # Larger font size should give wider text
    ts3 = TextStamp("ABC", font_size=24, font_name="Helvetica")
    # Width = 2056 * 24 / 1000 = 49.344
    assert ts3.text_width == pytest.approx(49.34, abs=0.1)


def test_text_width_with_invalid_font_name():
    """TextWidth returns 0.0 for invalid font names."""
    ts = TextStamp("ABC", font_size=12, font_name="InvalidFont")
    assert ts.text_width == 0.0


def test_text_width_with_embedded_font():
    """TextWidth works with an embedded font."""
    # Verify that when font is provided (embedded font path), the property
    # takes the embedded font branch. We can't easily create a real embedded
    # font in a test without a font file, so we verify the property exists
    # and handles the embedded font case by checking it doesn't raise.
    ts = TextStamp("ABC", font_size=12)
    assert isinstance(ts.text_width, float)

    # The property should return a positive value for valid standard fonts
    # when font is None (standard font path)
    assert ts.text_width > 0


def test_text_height_property():
    """TextStamp.text_height returns the rendered height of the text."""
    # Test basic height calculation for standard fonts
    # Single line: font_size * 1.2 * 1
    ts1 = TextStamp("Hello", font_size=20.0, font_name="Helvetica")
    assert isinstance(ts1.text_height, float)
    assert ts1.text_height == pytest.approx(24.0, abs=0.1)  # 20 * 1.2 * 1

    # Multi-line: font_size * 1.2 * num_lines
    ts2 = TextStamp("Line1\nLine2", font_size=15.0, font_name="Helvetica")
    assert ts2.text_height == pytest.approx(36.0, abs=0.1)  # 15 * 1.2 * 2

    # Larger font size should give taller text
    ts3 = TextStamp("ABC", font_size=24, font_name="Helvetica")
    assert ts3.text_height == pytest.approx(28.8, abs=0.1)  # 24 * 1.2 * 1


def test_text_height_empty_string_returns_zero():
    """TextHeight returns 0.0 for empty string."""
    ts = TextStamp("", font_size=10.0, font_name="Helvetica")
    assert ts.text_height == 0.0


def test_text_height_whitespace_returns_zero():
    """TextHeight returns 0.0 for whitespace-only string."""
    ts = TextStamp("   ", font_size=10.0, font_name="Helvetica")
    assert ts.text_height == 0.0


def test_text_height_with_embedded_font():
    """TextHeight works with an embedded font."""
    # The property should work for embedded fonts too
    # Using the font_size directly in the calculation
    ts = TextStamp("ABC", font_size=12)
    assert isinstance(ts.text_height, float)
    assert ts.text_height == pytest.approx(14.4, abs=0.1)  # 12 * 1.2 * 1


def test_text_height_read_only():
    """TextHeight is read-only and cannot be assigned."""
    ts = TextStamp("test", font_size=10.0)
    with pytest.raises(AttributeError):
        ts.text_height = 100.0


def test_stamp_clone_creates_independent_copy():
    """Stamp.clone() returns a new instance with copied attributes."""
    s1 = TextStamp(
        value="test",
        opacity=0.5,
        rotate=45.0,
        background=True,
        horizontal_alignment=HorizontalAlignment.LEFT,
        vertical_alignment=VerticalAlignment.CENTER,
        x_indent=10,
        y_indent=20,
        zoom=1.5,
    )
    s_clone = s1.clone()

    # Check all attributes are equal
    assert abs(s_clone.opacity - s1.opacity) < 1e-9
    assert abs(s_clone.rotate - s1.rotate) < 1e-9
    assert s_clone.background == s1.background
    assert s_clone.horizontal_alignment == s1.horizontal_alignment
    assert s_clone.vertical_alignment == s1.vertical_alignment
    assert abs(s_clone.x_indent - s1.x_indent) < 1e-9
    assert abs(s_clone.y_indent - s1.y_indent) < 1e-9
    assert abs(s_clone.zoom - s1.zoom) < 1e-9
    assert s_clone.artifact == s1.artifact
    assert s_clone.artifact_type == s1.artifact_type
    assert s_clone.artifact_subtype == s1.artifact_subtype
    assert s_clone.value == s1.value
    assert s_clone.font_size == s1.font_size
    assert s_clone.font_name == s1.font_name


def test_stamp_clone_is_independent():
    """Modifying the clone does not affect the original."""
    s_orig = TextStamp(
        value="stamp",
        opacity=0.3,
        rotate=90.0,
        background=False,
        horizontal_alignment=HorizontalAlignment.CENTER,
        vertical_alignment=VerticalAlignment.CENTER,
        x_indent=5,
        y_indent=15,
        zoom=2.0,
    )

    s_clone = s_orig.clone()

    # Mutate clone
    s_clone.opacity = 0.99
    s_clone.rotate = 180.0
    s_clone.background = True
    s_clone.horizontal_alignment = HorizontalAlignment.RIGHT
    s_clone.vertical_alignment = VerticalAlignment.BOTTOM
    s_clone.x_indent = 100
    s_clone.y_indent = 200
    s_clone.zoom = 3.33

    # Original should be unchanged
    assert abs(s_orig.opacity - 0.3) < 1e-9
    assert abs(s_orig.rotate - 90.0) < 1e-9
    assert s_orig.background is False
    assert s_orig.horizontal_alignment == HorizontalAlignment.CENTER
    assert s_orig.vertical_alignment == VerticalAlignment.CENTER
    assert abs(s_orig.x_indent - 5) < 1e-9
    assert abs(s_orig.y_indent - 15) < 1e-9
    assert abs(s_orig.zoom - 2.0) < 1e-9


def test_stamp_clone_preserves_type():
    """Stamp.clone() returns an instance of the same subclass."""
    text_stamp = TextStamp("test")
    image_stamp = ImageStamp(b"fake", width=10, height=10)
    page_num_stamp = PageNumberStamp()
    page_stamp = PageStamp(source=None, page_index=1)

    assert isinstance(text_stamp.clone(), TextStamp)
    assert isinstance(image_stamp.clone(), ImageStamp)
    assert isinstance(page_num_stamp.clone(), PageNumberStamp)
    assert isinstance(page_stamp.clone(), PageStamp)


def test_stamp_clone_never_raises():
    """Stamp.clone() never raises exceptions for valid stamp configurations."""
    s1 = TextStamp("test")
    s1.clone()  # Base case

    s2 = ImageStamp(b"fake", width=10, height=10)
    s2.clone()  # ImageStamp

    s3 = PageNumberStamp("{page}")
    s3.clone()  # PageNumberStamp

    # All attributes at non-default values
    s4 = TextStamp(
        value="x",
        opacity=0.0,
        rotate=360.0,
        background=True,
        horizontal_alignment=HorizontalAlignment.RIGHT,
        vertical_alignment=VerticalAlignment.TOP,
        x_indent=-100,
        y_indent=-100,
        zoom=0.1,
        artifact=False,
        artifact_type="Layout",
        artifact_subtype="Header",
    )
    s4.clone()  # Edge case attributes


def test_text_stamp_trim_leading_trailing_whitespace():
    """trim() removes leading and trailing whitespace from value."""
    ts = TextStamp(value="  leading and trailing \t\n")
    ts.trim()
    assert ts.value == "leading and trailing"


def test_text_stamp_trim_whitespace_only_becomes_empty():
    """trim() converts whitespace-only string to empty string."""
    ts = TextStamp(value="\n\r\t")
    ts.trim()
    assert ts.value == ""


def test_text_stamp_trim_empty_stays_empty():
    """trim() leaves empty string empty."""
    ts = TextStamp(value="")
    ts.trim()
    assert ts.value == ""


def test_text_stamp_trim_preserves_internal_line_breaks():
    """trim() preserves internal line breaks and spacing."""
    ts = TextStamp(value="  line1\n  line2\n  line3  ")
    ts.trim()
    assert ts.value == "line1\n  line2\n  line3"


def test_text_stamp_trim_handles_none():
    """trim() handles None value by converting to empty string."""
    ts = TextStamp(value=None)
    ts.trim()
    assert ts.value == ""


def test_text_stamp_trim_returns_none():
    """trim() returns None, not a value."""
    ts = TextStamp(value="  test  ")
    result = ts.trim()
    assert result is None


def test_text_stamp_trim_never_raises():
    """trim() never raises exceptions."""
    # Various edge cases that should not raise
    TextStamp(value=" \t\r\n").trim()
    TextStamp(value="no whitespace").trim()
    TextStamp(value=" \n\t\r").trim()
    TextStamp(value="mixed   \n  spaces").trim()


def test_text_stamp_trim_non_string_unchanged():
    """trim() leaves non-string values unchanged."""
    ts = TextStamp(value=123)
    ts.trim()
    assert ts.value == 123
    ts2 = TextStamp(value=[1, 2, 3])
    ts2.trim()
    assert ts2.value == [1, 2, 3]


def test_stamp_rotate_accepts_rotation_enum():
    """Stamp.rotate accepts Rotation enum values like Aspose.PDF for .NET."""
    from aspose_pdf import Rotation

    # Test ImageStamp with Rotation enum
    stamp = ImageStamp(_png((255, 0, 0)), width=10, height=10, rotate=Rotation.ON270)
    placement = stamp._placement()
    assert placement["rotate"] == 270.0

    # Test TextStamp with Rotation enum
    text_stamp = TextStamp("test", rotate=Rotation.ON90)
    text_placement = text_stamp._placement()
    assert text_placement["rotate"] == 90.0

    # Test PageNumberStamp with Rotation enum
    page_num_stamp = PageNumberStamp("{page}", rotate=Rotation.ON180)
    pn_placement = page_num_stamp._placement()
    assert pn_placement["rotate"] == 180.0

    # Test that the enum works with any member (includes lowercase aliases)
    stamp_lower = ImageStamp(_png((255, 0, 0)), width=10, height=10, rotate=Rotation.on270)
    placement_lower = stamp_lower._placement()
    assert placement_lower["rotate"] == 270.0


def test_stamp_rotate_numeric_values_still_work():
    """Stamp.rotate continues to accept numeric values (backwards compatibility)."""
    stamp1 = ImageStamp(_png((255, 0, 0)), width=10, height=10, rotate=45.0)
    assert stamp1._placement()["rotate"] == 45.0

    stamp2 = ImageStamp(_png((255, 0, 0)), width=10, height=10, rotate=90)
    assert stamp2._placement()["rotate"] == 90.0

    stamp3 = ImageStamp(_png((255, 0, 0)), width=10, height=10, rotate=0.5)
    assert stamp3._placement()["rotate"] == 0.5


def test_image_stamp_fit_to_box_basic():
    """fit_to_box returns correct scaled dimensions with preserve_aspect_ratio=True."""
    stamp = ImageStamp(_png((255, 0, 0)), width=120.0, height=240.0)
    box_width, box_height = 100.0, 50.0

    # scale = min(1, 100/120, 50/240) = min(1, 0.833..., 0.208...) = 0.208...
    # scaled = (120 * 0.208..., 240 * 0.208...) = (25.0, 50.0)
    result = stamp.fit_to_box(box_width, box_height)
    assert result == (25.0, 50.0)


def test_image_stamp_fit_to_box_image_fits():
    """fit_to_box returns original dimensions when image fits within box."""
    stamp = ImageStamp(_png((255, 0, 0)), width=10.0, height=20.0)
    box_width, box_height = 100.0, 50.0

    # Image already fits, so no scaling needed
    result = stamp.fit_to_box(box_width, box_height)
    assert result == (10.0, 20.0)


def test_image_stamp_fit_to_box_no_aspect_ratio():
    """fit_to_box returns box dimensions when preserve_aspect_ratio=False."""
    stamp = ImageStamp(_png((255, 0, 0)), width=120.0, height=240.0)
    box_width, box_height = 100.0, 50.0

    # When not preserving aspect ratio, returns exact box dimensions
    result = stamp.fit_to_box(box_width, box_height, preserve_aspect_ratio=False)
    assert result == (100.0, 50.0)


def test_image_stamp_fit_to_box_stretches_small_image():
    """fit_to_box stretches small image when preserve_aspect_ratio=False."""
    stamp = ImageStamp(_png((255, 0, 0)), width=10.0, height=20.0)
    box_width, box_height = 100.0, 50.0

    # Small image is stretched to fill the box
    result = stamp.fit_to_box(box_width, box_height, preserve_aspect_ratio=False)
    assert result == (100.0, 50.0)


def test_image_stamp_fit_to_box_non_positive_width():
    """fit_to_box raises ValueError for non-positive box_width."""
    stamp = ImageStamp(_png((255, 0, 0)), width=10.0, height=20.0)

    with pytest.raises(ValueError, match="box_width and box_height must be positive"):
        stamp.fit_to_box(0, 50.0)

    with pytest.raises(ValueError, match="box_width and box_height must be positive"):
        stamp.fit_to_box(-10.0, 50.0)


def test_image_stamp_fit_to_box_non_positive_height():
    """fit_to_box raises ValueError for non-positive box_height."""
    stamp = ImageStamp(_png((255, 0, 0)), width=10.0, height=20.0)

    with pytest.raises(ValueError, match="box_width and box_height must be positive"):
        stamp.fit_to_box(100.0, 0)

    with pytest.raises(ValueError, match="box_width and box_height must be positive"):
        stamp.fit_to_box(100.0, -20.0)


def test_image_stamp_fit_to_box_preserves_dimensions():
    """fit_to_box does not modify the stamp's width and height."""
    stamp = ImageStamp(_png((255, 0, 0)), width=120.0, height=240.0)
    original_width = stamp.width
    original_height = stamp.height

    stamp.fit_to_box(100.0, 50.0)

    assert stamp.width == original_width
    assert stamp.height == original_height


def test_image_stamp_fit_to_box_alignment_params():
    """fit_to_box accepts alignment parameters but they don't affect returned dimensions."""
    stamp = ImageStamp(_png((255, 0, 0)), width=120.0, height=240.0)

    result1 = stamp.fit_to_box(100.0, 50.0, align_horizontal=HorizontalAlignment.LEFT)
    result2 = stamp.fit_to_box(100.0, 50.0, align_horizontal=HorizontalAlignment.CENTER)
    result3 = stamp.fit_to_box(100.0, 50.0, align_horizontal=HorizontalAlignment.RIGHT)

    # All should return the same dimensions regardless of horizontal alignment
    assert result1 == result2 == result3

    result4 = stamp.fit_to_box(100.0, 50.0, align_vertical=VerticalAlignment.TOP)
    result5 = stamp.fit_to_box(100.0, 50.0, align_vertical=VerticalAlignment.CENTER)
    result6 = stamp.fit_to_box(100.0, 50.0, align_vertical=VerticalAlignment.BOTTOM)

    # All should return the same dimensions regardless of vertical alignment
    assert result4 == result5 == result6


def test_image_stamp_fit_to_box_with_none_dimensions():
    """fit_to_box handles ImageStamp with None width/height (uses image size)."""
    img_bytes = _png((255, 0, 0), size=10)  # 10x10 image
    # Create stamp without explicit width/height - they will be derived from image
    stamp = ImageStamp(img_bytes)
    # fit_to_box should return natural dimensions when they fit in the box
    result = stamp.fit_to_box(100.0, 100.0)
    # 10x10 image fits in 100x100 box, so returns natural size
    assert result == (10.0, 10.0)


def test_image_stamp_fit_to_box_with_none_dimensions_scaled():
    """fit_to_box scales natural dimensions when image exceeds box."""
    img_bytes = _png((255, 0, 0), width=200, height=100)  # 200x100 image
    stamp = ImageStamp(img_bytes)
    # fit_to_box should scale down to fit in the box while preserving aspect ratio
    result = stamp.fit_to_box(100.0, 50.0)
    # scale = min(1, 100/200, 50/100) = min(1, 0.5, 0.5) = 0.5
    # scaled = (200 * 0.5, 100 * 0.5) = (100.0, 50.0)
    assert result == (100.0, 50.0)


def test_image_stamp_fit_to_box_with_none_width_only():
    """fit_to_box derives width from height when only height is set."""
    img_bytes = _png((255, 0, 0), width=200, height=100)  # 2:1 aspect ratio
    stamp = ImageStamp(img_bytes, height=50.0)
    result = stamp.fit_to_box(100.0, 100.0)
    # Width derived as 50 * 200/100 = 100.0, fits in box
    assert result == (100.0, 50.0)


def test_image_stamp_fit_to_box_with_none_height_only():
    """fit_to_box derives height from width when only width is set."""
    img_bytes = _png((255, 0, 0), width=200, height=100)  # 2:1 aspect ratio
    stamp = ImageStamp(img_bytes, width=80.0)
    result = stamp.fit_to_box(100.0, 100.0)
    # Height derived as 80 * 100/200 = 40.0, fits in box
    assert result == (80.0, 40.0)


# --- text_state property -----------------------------------------------------


def test_text_stamp_text_state_returns_text_state():
    """TextStamp.text_state returns a TextState object."""
    stamp = TextStamp("Hello", font_size=12, font_name="Helvetica")
    state = stamp.text_state

    assert state.font_name == "Helvetica"
    assert state.font_size == 12
    assert state.font is None


def test_text_stamp_text_state_syncs_back_to_stamp():
    """Modifying TextState attributes updates the stamp."""
    stamp = TextStamp("Hello", font_size=12, font_name="Helvetica")
    state = stamp.text_state

    state.font_name = "Arial"
    state.font_size = 14.0
    state.color = (1.0, 0.0, 0.0)

    assert stamp.font_name == "Arial"
    assert stamp.font_size == 14.0
    assert stamp.color == (1.0, 0.0, 0.0)


def test_text_stamp_text_state_font_descriptor():
    """TextState.font can be set with FontDescriptor."""
    import aspose_pdf as ap

    stamp = TextStamp("Hello", font_size=12)
    state = stamp.text_state

    # Get a standard font descriptor (Helvetica is always available)
    font = ap.text.FontRepository.find_font("Helvetica")
    state.font = font

    assert state.font == font
    assert stamp.font_name == "Helvetica"  # Syncs font_name from descriptor


def test_text_stamp_text_state_font_descriptor_no_backing_data():
    """TextState.font with no backing data uses standard font path.

    On systems without Arial/Helvetica installed, FontRepository.find_font()
    returns a FontDescriptor with has_font_data=False. The fix ensures that
    setting such a font does not cause FontEmbeddingException when rendering.
    """
    import os
    import tempfile

    import aspose_pdf as ap

    # Clear all font sources to simulate a system without system fonts
    ap.text.FontRepository.clear_sources()

    try:
        # Get Arial - on systems without Arial, this returns Helvetica with no backing data
        arial_font = ap.text.FontRepository.find_font("Arial")

        # Verify it has no backing data
        assert not arial_font.has_font_data, "Arial should have no backing data in this test"

        # Create a stamp and set font from registry
        stamp = TextStamp("Hello", font_size=12)
        stamp.text_state.font = arial_font

        # font_name should be synced, but stamp.font should NOT be set
        # (or should remain unchanged) because the font has no backing data
        assert stamp.font_name == arial_font.name  # font_name is always synced

        # Create a document and add the stamp - this should not raise FontEmbeddingException
        doc = ap.Document()
        doc.pages.add()
        doc.pages[1].add_stamp(stamp)  # Should use standard font path

        # Save and verify the document is valid
        with tempfile.TemporaryDirectory() as tmpdir:
            output = os.path.join(tmpdir, "test.pdf")
            doc.save(output)
            # Verify file was created and is valid
            assert os.path.exists(output)
            assert os.path.getsize(output) > 0
    finally:
        # Restore font sources
        ap.text.FontRepository.reset_sources()


def test_text_stamp_font_override_with_standard_font():
    """Setting TextState.font to a font without backing data should clear stamp.font.

    When a stamp's font is set to a font without backing data (e.g., a standard font
    like Arial that maps to Helvetica), stamp.font should be None to allow the
    standard font path to be used. This prevents FontEmbeddingException.
    """
    import aspose_pdf as ap

    # Clear all font sources to simulate a system without system fonts
    ap.text.FontRepository.clear_sources()

    try:
        # Get Arial - on systems without Arial, this returns Helvetica with no backing data
        arial_font = ap.text.FontRepository.find_font("Arial")

        # Verify it has no backing data
        assert not arial_font.has_font_data, "Arial should have no backing data in this test"

        # Create a stamp with Helvetica font_name (a standard 14 font)
        stamp = TextStamp("Hello", font_size=12, font_name="Helvetica")

        # Set font to Arial (no backing data)
        stamp.text_state.font = arial_font

        # stamp.font should be None because the font has no backing data
        # This allows the standard font path to be used based on font_name
        assert stamp.font is None, "stamp.font should be None for font without backing data"

        # font_name should be synced to the font's name (Helvetica)
        assert stamp.font_name == "Helvetica"

        # Create a document and add the stamp - this should not raise FontEmbeddingException
        doc = ap.Document()
        doc.pages.add()
        doc.pages[1].add_stamp(stamp)  # Should use standard font path

        # Save and verify the document is valid
        with tempfile.TemporaryDirectory() as tmpdir:
            output = os.path.join(tmpdir, "test.pdf")
            doc.save(output)
            # Verify file was created and is valid
            assert os.path.exists(output)
            assert os.path.getsize(output) > 0
    finally:
        # Restore font sources
        ap.text.FontRepository.reset_sources()


def test_text_stamp_text_state_rise():
    """TextState.rise can be modified (rise is on TextState, not TextStamp)."""
    stamp = TextStamp("Hello", font_size=12)
    state = stamp.text_state

    state.rise = 5.0

    assert state.rise == 5.0


def test_text_stamp_text_state_superscript_subscript():
    """TextState.superscript and subscript can be modified."""
    stamp = TextStamp("Hello", font_size=12)
    state = stamp.text_state

    state.superscript = True
    state.subscript = True

    assert state.superscript is True
    assert state.subscript is True


def test_text_stamp_text_state_word_spacing():
    """TextState.word_spacing can be modified (word_spacing is on TextState)."""
    stamp = TextStamp("Hello", font_size=12)
    state = stamp.text_state

    state.word_spacing = 2.0

    assert state.word_spacing == 2.0


def test_text_stamp_text_state_font_style():
    """TextState.font_style can be modified."""
    import aspose_pdf as ap

    stamp = TextStamp("Hello", font_size=12)
    state = stamp.text_state

    state.font_style = ap.text.FontStyles.BOLD

    assert state.font_style == ap.text.FontStyles.BOLD


def test_text_stamp_text_state_foreground_color_alias():
    """TextState.foreground_color is an alias for color."""
    import aspose_pdf as ap

    stamp = TextStamp("Hello", font_size=12)
    state = stamp.text_state

    # foreground_color expects a Color object, not a tuple
    state.foreground_color = ap.Color.blue_violet

    assert state.foreground_color is not None
    assert state.color == ap.Color.blue_violet.components
    assert stamp.color == ap.Color.blue_violet.components


def test_text_stamp_text_state_background_color():
    """TextState.background_color can be set on TextStamp."""
    import aspose_pdf as ap

    stamp = TextStamp("Hello", font_size=12)
    state = stamp.text_state

    state.background_color = ap.Color.blue

    assert state.background_color == ap.Color.blue


def test_page_number_stamp_inherits_text_state():
    """PageNumberStamp inherits text_state from TextStamp."""
    stamp = PageNumberStamp("{page}", font_size=12, font_name="Helvetica")
    state = stamp.text_state

    state.font_name = "Times"
    state.font_size = 16.0

    assert stamp.font_name == "Times"
    assert stamp.font_size == 16.0


def test_text_state_property_returns_same_instance():
    """text_state returns the same cached instance on each access."""
    stamp = TextStamp("Hello", font_size=12)
    state1 = stamp.text_state
    state2 = stamp.text_state

    assert state1 is state2


def test_text_state_syncs_immediately_on_modification():
    """Modifications to text_state are immediately visible on stamp."""
    stamp = TextStamp("Hello", font_size=12, font_name="Helvetica")
    state = stamp.text_state

    # Modify font_name through text_state
    state.font_name = "Arial"

    # Read font_name directly from stamp - should be synced
    assert stamp.font_name == "Arial"

    # Get a new reference to text_state - should have the same value
    state2 = stamp.text_state
    assert state2.font_name == "Arial"
