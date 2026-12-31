"""One annotation class per subtype, and the links the property channel cannot carry.

Reading and writing annotations worked: every entry travelled through
``Annotation.properties``, which is what preserves subtypes this API has no class
for. What it meant in practice is that a caller had to know the standard's
spellings -- ``/IC``, ``/QuadPoints``, ``/Vertices``, ``/InkList``, ``/L``,
``/LE``, ``/CA``, ``/BS`` -- and get the corner order of a quadrilateral right by
hand. The typed classes put names on those entries; the property channel is still
underneath, so nothing is hidden and nothing new can be lost.

The one real capability added here is **replies and popups**. Those are
references between annotations rather than values, which the property channel
drops on purpose (a reference handed out as a nested dictionary could be written
back as a second copy of an annotation that already exists), so there was no way
to thread a comment or give one a window.

Cross-checked with **qpdf 12.4.2**: a reply's ``/IRT`` is the same object as the
annotation it answers and carries ``/RT /Reply``; a popup's ``/Parent`` and its
annotation's ``/Popup`` are each other, as 12.5.6.14 requires; and the entries the
factories write are the ones the tables name.
"""

from __future__ import annotations

import io

import pytest

from aspose_pdf import Color, Document, PageSize
from aspose_pdf.annotations import (
    AnnotationType,
    CaretAnnotation,
    CircleAnnotation,
    FreeTextAnnotation,
    HighlightAnnotation,
    InkAnnotation,
    LineAnnotation,
    MarkupAnnotation,
    Name,
    PolygonAnnotation,
    PolyLineAnnotation,
    PopupAnnotation,
    RedactAnnotation,
    RedactionAnnotation,
    SquareAnnotation,
    SquigglyAnnotation,
    StampAnnotation,
    StrikeOutAnnotation,
    TextAnnotation,
    UnderlineAnnotation,
    quad_from_rect,
)
from aspose_pdf.exceptions import PdfValidationException


def _page(text: bool = True):
    document = Document()
    page = document.pages.add(PageSize.A5)
    if text:
        page.add_text("The quick brown fox jumps over the lazy dog", 50, 500)
    return document, page


def _roundtrip(document: Document) -> Document:
    buffer = io.BytesIO()
    document.save(buffer)
    buffer.seek(0)
    return Document(buffer)


def _saved(document: Document) -> bytes:
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Which class reads which subtype
# ---------------------------------------------------------------------------


def test_each_subtype_is_read_as_its_own_class():
    document, page = _page()
    annotations = page.annotations
    annotations.add_text((40, 560, 60, 580), "note")
    annotations.add_free_text((200, 400, 380, 440), "typed")
    annotations.add_square((50, 300, 200, 360))
    annotations.add_circle((220, 300, 340, 360))
    annotations.add_line((50, 260), (340, 280))
    annotations.add_polygon([(50, 150), (120, 220), (190, 150)])
    annotations.add_polyline([(210, 150), (260, 210), (310, 150)])
    annotations.add_ink([[(50, 80), (70, 110)]])
    annotations.add_highlight((48, 495, 300, 515))
    annotations.add_underline((48, 475, 300, 492))
    annotations.add_strike_out((48, 455, 300, 472))
    annotations.add_squiggly((48, 435, 300, 452))
    annotations.add_stamp((250, 560, 380, 590), "Approved")
    annotations.add_redact((48, 415, 200, 432))
    annotations.add_caret((50, 50, 80, 80), "insert here", symbol="Paragraph")

    expected = [
        TextAnnotation,
        FreeTextAnnotation,
        SquareAnnotation,
        CircleAnnotation,
        LineAnnotation,
        PolygonAnnotation,
        PolyLineAnnotation,
        InkAnnotation,
        HighlightAnnotation,
        UnderlineAnnotation,
        StrikeOutAnnotation,
        SquigglyAnnotation,
        StampAnnotation,
        RedactionAnnotation,
        CaretAnnotation,
    ]
    assert [type(item) for item in page.annotations] == expected
    # And the classes come back after a save, from the file's own /Subtype.
    assert [type(item) for item in _roundtrip(document).pages[1].annotations] == expected


def test_a_subtype_with_no_class_of_its_own_is_still_read():
    _, page = _page()
    page.annotations.add("Movie", (40, 10, 60, 30), "a movie")
    kinds = [type(item) for item in page.annotations]
    # Movie is not a markup annotation at all.
    assert kinds[0].__name__ == "Annotation"
    assert page.annotations[0].subtype == "Movie"


def test_the_typed_classes_are_slotted_like_the_base():
    for cls in (TextAnnotation, SquareAnnotation, HighlightAnnotation, PopupAnnotation):
        assert "__dict__" not in dir(cls), cls.__name__


# ---------------------------------------------------------------------------
# What every markup annotation carries
# ---------------------------------------------------------------------------


def test_opacity_subject_and_dates():
    document, page = _page()
    note = page.annotations.add_text((40, 560, 60, 580), "note", title="Sergey")
    assert note.opacity is None  # unsaid means fully opaque
    note.opacity = 0.5
    note.subject = "A question"
    note.creation_date = "D:20261007120000+02'00'"
    note.modified = "D:20261007130000+02'00'"
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.opacity == 0.5
    assert reloaded.subject == "A question"
    assert reloaded.creation_date.startswith("D:20261007120000")
    assert reloaded.modified.startswith("D:20261007130000")
    assert b"/CA 0.5" in _saved(document)


def test_the_border_is_one_dictionary_edited_entry_by_entry():
    document, page = _page()
    square = page.annotations.add_square((50, 300, 200, 360))
    square.border_width = 3
    square.border_style = "D"
    square.border_dash = [4, 2]
    assert (square.border_width, square.border_style) == (3.0, "D")
    assert square.border_dash == (4.0, 2.0)
    # Setting one entry leaves the others alone, rather than replacing /BS.
    square.border_width = 1
    assert square.border_style == "D"
    assert square.border_dash == (4.0, 2.0)
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert (reloaded.border_width, reloaded.border_style) == (1.0, "D")
    assert reloaded.border_dash == (4.0, 2.0)


def test_removing_the_last_border_entry_removes_the_dictionary():
    document, page = _page()
    square = page.annotations.add_square((50, 300, 200, 360), border_width=2)
    square.border_style = None
    square.border_width = None
    assert square.border_width is None
    assert b"/BS" not in _saved(document)


def test_the_border_property_returns_a_3_tuple():
    _document, page = _page()
    square = page.annotations.add_square((50, 300, 200, 360))

    # Initially all entries are absent
    assert square.border == (None, None, ())

    # Set individual entries
    square.border_width = 2.5
    square.border_style = "D"
    square.border_dash = (4.0, 2.0)

    # The border property returns all three as a tuple
    assert square.border == (2.5, "D", (4.0, 2.0))


def test_the_border_property_sets_all_entries_at_once():
    _document, page = _page()
    square = page.annotations.add_square((50, 300, 200, 360))
    square.border_width = 2.5
    square.border_style = "D"
    square.border_dash = (4.0, 2.0)

    # Set all three at once with a new value
    square.border = (1.0, "S", ())

    assert square.border_width == 1.0
    assert square.border_style == "S"
    assert square.border_dash == ()


def test_the_border_property_allows_partial_update_with_none():
    _document, page = _page()
    square = page.annotations.add_square((50, 300, 200, 360))
    square.border = (2.5, "D", (4.0, 2.0))

    # Update only style and dash, leave width unchanged
    square.border = (None, "B", (1.0, 1.0))

    # Width stays at 2.5, style and dash change
    assert square.border == (2.5, "B", (1.0, 1.0))


def test_the_border_property_raises_valueerror_for_wrong_length():
    _document, page = _page()
    square = page.annotations.add_square((50, 300, 200, 360))

    with pytest.raises(ValueError) as exc_info:
        square.border = (1.0, "D")
    assert "3-tuple" in str(exc_info.value)

    with pytest.raises(ValueError) as exc_info:
        square.border = (1.0, "D", (1.0,), "extra")
    assert "3-tuple" in str(exc_info.value)


def test_the_border_property_works_independently_per_instance():
    _document, page = _page()
    sq1 = page.annotations.add_square((50, 300, 200, 360))
    sq2 = page.annotations.add_square((50, 200, 200, 260))

    sq1.border = (2.5, "D", (4.0, 2.0))
    sq2.border = (1.0, "S", ())

    assert sq1.border == (2.5, "D", (4.0, 2.0))
    assert sq2.border == (1.0, "S", ())

    # Update sq1 only
    sq1.border = (None, "B", (1.0, 1.0))

    assert sq1.border == (2.5, "B", (1.0, 1.0))
    assert sq2.border == (1.0, "S", ())


def test_roundtrip_preserves_border_property():
    document, page = _page()
    square = page.annotations.add_square((50, 300, 200, 360))
    square.border = (2.5, "D", (4.0, 2.0))

    reloaded = _roundtrip(document).pages[1].annotations[0]

    assert reloaded.border == (2.5, "D", (4.0, 2.0))


def test_a_colour_entry_takes_grey_rgb_or_cmyk():
    _, page = _page()
    square = page.annotations.add_square((50, 300, 200, 360))
    square.color = "#cc3300"
    assert square.color == pytest.approx((0.8, 0.2, 0.0))
    square.interior_color = (0, 0.2, 1, 0.05)
    assert square.interior_color == (0.0, 0.2, 1.0, 0.05)
    square.interior_color = 0.5
    assert square.interior_color == (0.5,)
    square.interior_color = None
    assert square.interior_color == ()


# ---------------------------------------------------------------------------
# The geometry each subtype is defined by
# ---------------------------------------------------------------------------


def test_a_line_knows_where_it_runs():
    document, page = _page()
    line = page.annotations.add_line(
        (50, 260), (340, 280), line_endings=["OpenArrow", "ClosedArrow"]
    )
    assert line.start == (50.0, 260.0)
    assert line.end == (340.0, 280.0)
    assert line.line_endings == ("OpenArrow", "ClosedArrow")
    line.set_line((10, 20), (30, 40))
    assert (line.start, line.end) == ((10.0, 20.0), (30.0, 40.0))
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.end == (30.0, 40.0)


def test_line_annotation_has_starting_property():
    """Verify starting property exists and is accessible."""
    _, page = _page()
    line = page.annotations.add_line((50, 260), (340, 280))
    assert hasattr(line, "starting")
    assert "starting" in dir(line)


def test_line_annotation_starting_returns_point():
    """Verify starting returns a Point object with x and y attributes."""
    from aspose_pdf.color import Point

    _, page = _page()
    line = page.annotations.add_line((50, 260), (340, 280))
    starting = line.starting
    assert isinstance(starting, Point)
    assert starting.x == 50.0
    assert starting.y == 260.0


def test_line_annotation_starting_setter():
    """Verify starting setter updates the line start point."""
    document, page = _page()
    line = page.annotations.add_line((50, 260), (340, 280))
    from aspose_pdf.color import Point

    line.starting = Point(100, 200)
    assert line.starting.x == 100.0
    assert line.starting.y == 200.0
    assert line.start == (100.0, 200.0)
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.start == (100.0, 200.0)


def test_line_annotation_starting_empty_line():
    """Verify starting returns default Point for empty line."""
    _, page = _page()
    line = page.annotations.add_line((50, 260), (340, 280))
    # Clear the line points
    line.set_line((0, 0), (0, 0))
    assert line.starting.x == 0.0
    assert line.starting.y == 0.0


def test_a_line_gets_a_rectangle_that_holds_it():
    # 12.5.2: the annotation rectangle has to contain what the annotation draws,
    # and a stroke needs room for its width plus what an arrow head reaches past.
    _, page = _page()
    line = page.annotations.add_line((50, 100), (150, 100), border_width=4)
    x0, y0, x1, y1 = line.rect
    assert x0 < 50 and x1 > 150
    assert y0 < 100 < y1


def test_vertices_are_points_in_and_points_out():
    document, page = _page()
    polygon = page.annotations.add_polygon([(50, 150), (120, 220), (190, 150)])
    assert polygon.vertices == [(50.0, 150.0), (120.0, 220.0), (190.0, 150.0)]
    polygon.vertices = [10, 20, 30, 40]  # a flat sequence is taken too
    assert polygon.vertices == [(10.0, 20.0), (30.0, 40.0)]
    assert _roundtrip(document).pages[1].annotations[0].vertices == [
        (10.0, 20.0),
        (30.0, 40.0),
    ]


def test_a_polyline_also_has_line_endings():
    _, page = _page()
    polyline = page.annotations.add_polyline(
        [(10, 10), (20, 20)], line_endings=["None", "OpenArrow"]
    )
    assert polyline.line_endings == ("None", "OpenArrow")
    assert polyline.vertices == [(10.0, 10.0), (20.0, 20.0)]


def test_polygon_perimeter():
    document, page = _page()
    # Triangle with vertices at (0,0), (3,0), (0,4) -> perimeter = 3 + 4 + 5 = 12
    polygon = page.annotations.add_polygon([(0.0, 0.0), (3.0, 0.0), (0.0, 4.0)])
    assert polygon.perimeter == 12.0

    # Single point -> perimeter = 0.0 (fewer than 2 vertices)
    single = page.annotations.add_polygon([(10.0, 10.0)])
    assert single.perimeter == 0.0

    # Two points -> perimeter = 2 * distance (closing the loop)
    two = page.annotations.add_polygon([(0.0, 0.0), (3.0, 0.0)])
    assert two.perimeter == 6.0

    # Round-trip preserves perimeter
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.perimeter == 12.0


def test_ink_is_a_list_of_strokes():
    document, page = _page()
    ink = page.annotations.add_ink(
        [[(50, 80), (70, 110), (90, 80)], [(110, 80), (130, 110)]]
    )
    assert ink.ink_list == [
        [(50.0, 80.0), (70.0, 110.0), (90.0, 80.0)],
        [(110.0, 80.0), (130.0, 110.0)],
    ]
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert len(reloaded.ink_list) == 2  # two marks, not one with a jump in it


def test_quad_points_are_groups_of_four_corners():
    document, page = _page()
    highlight = page.annotations.add_highlight([quad_from_rect(48, 495, 300, 515)])
    quads = highlight.quad_points
    assert len(quads) == 1
    assert quads[0] == ((48.0, 515.0), (300.0, 515.0), (48.0, 495.0), (300.0, 495.0))
    assert _roundtrip(document).pages[1].annotations[0].quad_points == quads


def test_a_single_rectangle_is_taken_as_the_one_quad_it_describes():
    # Marking one box is the common case, and the corner order is the thing
    # everyone gets wrong (12.5.6.10), so it is done here rather than by hand.
    _, page = _page()
    direct = page.annotations.add_highlight((48, 495, 300, 515))
    by_hand = page.annotations.add_highlight([quad_from_rect(48, 495, 300, 515)])
    assert direct.quad_points == by_hand.quad_points


def test_quad_from_rect_puts_the_corners_in_the_order_viewers_expect():
    (ul, ur, ll, lr) = quad_from_rect(10, 20, 110, 70)
    assert ul == (10, 70)
    assert ur == (110, 70)
    assert ll == (10, 20)
    assert lr == (110, 20)
    # Either pair of opposite corners describes the same rectangle.
    assert quad_from_rect(110, 70, 10, 20) == quad_from_rect(10, 20, 110, 70)


def test_several_quads_mark_several_lines():
    _, page = _page()
    highlight = page.annotations.add_highlight(
        [quad_from_rect(48, 495, 300, 515), quad_from_rect(48, 475, 200, 492)]
    )
    assert len(highlight.quad_points) == 2


def test_a_coordinate_count_that_cannot_be_the_shape_is_refused():
    _, page = _page()
    square = page.annotations.add_square((0, 0, 10, 10))
    with pytest.raises(PdfValidationException, match="numbers per entry"):
        square.set_property("Vertices", None)  # clear, then write a bad one
        page.annotations.add_polygon([(1, 2), (3,)])
    with pytest.raises(PdfValidationException, match="numbers per entry"):
        page.annotations.add_highlight([1, 2, 3, 4, 5, 6])
    with pytest.raises(PdfValidationException, match="made of numbers"):
        page.annotations.add_polygon(["a", "b"])


def test_the_text_entries_of_a_free_text_annotation():
    document, page = _page()
    free_text = page.annotations.add_free_text(
        (200, 400, 380, 440),
        "Typed on the page",
        default_appearance="/Helv 11 Tf 0 g",
        alignment="center",
    )
    assert free_text.default_appearance == "/Helv 11 Tf 0 g"
    assert free_text.alignment == 1
    free_text.alignment = "right"
    assert free_text.alignment == 2
    free_text.rich_text = "<p>rich</p>"
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.alignment == 2
    assert reloaded.rich_text == "<p>rich</p>"
    with pytest.raises(PdfValidationException, match="left"):
        free_text.alignment = "sideways"
    with pytest.raises(PdfValidationException, match=r"0 \(left\)"):
        free_text.alignment = 7
    # Float 1.0 is accepted (represents integer 1)
    free_text.alignment = 1.0
    assert free_text.alignment == 1
    # Float 1.5 is rejected (non-zero fractional part)
    with pytest.raises(PdfValidationException, match="integer"):
        free_text.alignment = 1.5


def test_the_sticky_note_entries():
    document, page = _page()
    note = page.annotations.add_text(
        (40, 560, 60, 580), "note", icon="Help", is_open=True
    )
    assert note.icon == "Help"
    assert note.is_open is True
    note.state_model = "Review"
    note.state = "Accepted"
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert (reloaded.state, reloaded.state_model) == ("Accepted", "Review")
    assert b"/Name /Help" in _saved(document)


def test_a_stamp_is_named():
    document, page = _page()
    stamp = page.annotations.add_stamp((250, 560, 380, 590), "Approved")
    assert stamp.icon == "Approved"
    stamp.icon = "Draft"
    assert _roundtrip(document).pages[1].annotations[0].icon == "Draft"
    assert b"/Name /Draft" in _saved(document)


def test_a_redaction_marks_and_says_what_to_write_over_it():
    document, page = _page()
    redact = page.annotations.add_redact(
        (48, 415, 200, 432), overlay_text="REDACTED", interior_color=(0, 0, 0)
    )
    assert redact.overlay_text == "REDACTED"
    assert redact.interior_color == (0.0, 0.0, 0.0)
    assert len(redact.quad_points) == 1
    assert _roundtrip(document).pages[1].annotations[0].overlay_text == "REDACTED"


def test_redaction_annotation_is_alias_for_redact_annotation():
    """RedactionAnnotation is the .NET-compatible class name for RedactAnnotation."""
    _, page = _page()
    # Annotations created with add_redact should be RedactionAnnotation instances
    redact = page.annotations.add_redact((48, 415, 200, 432))
    assert isinstance(redact, RedactionAnnotation)
    assert isinstance(redact, RedactAnnotation)
    # Both classes should be the same or RedactionAnnotation should inherit from RedactAnnotation
    assert issubclass(RedactionAnnotation, RedactAnnotation)


def test_redaction_annotation_constructor_accepts_page_rect():
    """RedactionAnnotation can be created with (page, rect) for .NET compatibility."""
    _, page = _page()
    # The constructor should NOT add the annotation to the page
    initial_count = len(page.annotations)
    redact = RedactionAnnotation(page, (48, 415, 200, 432))
    assert isinstance(redact, RedactionAnnotation)
    assert isinstance(redact, RedactAnnotation)
    # After construction, annotation should NOT be on the page yet
    assert len(page.annotations) == initial_count
    # The annotation should have been created - rect may be normalized by add_redact
    assert redact.rect is not None
    # After adding to page, the count should increase by 1
    page.annotations.add(redact, True)
    assert len(page.annotations) == initial_count + 1


def test_redaction_annotation_redact_method():
    """RedactionAnnotation.redact() applies the redaction."""
    _, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432), overlay_text="REDACTED")
    # The redact() method should not raise an error
    redact.redact()
    # After redact(), the annotation should still exist
    assert len(page.annotations) == 1


def test_redaction_annotation_fill_color_is_alias():
    """RedactionAnnotation.fill_color is an alias to interior_color for .NET compatibility."""
    _, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # fill_color should exist as a property on RedactionAnnotation
    from aspose_pdf.annotations import RedactionAnnotation
    assert hasattr(RedactionAnnotation, 'fill_color')
    assert 'fill_color' in RedactionAnnotation.__dict__

    # Setting fill_color should update interior_color (same underlying storage)
    redact.fill_color = Color.red
    assert redact.interior_color == (1.0, 0.0, 0.0)
    assert redact.fill_color == (1.0, 0.0, 0.0)

    # Setting interior_color should update fill_color
    redact.interior_color = Color.blue
    assert redact.fill_color == (0.0, 0.0, 1.0)
    assert redact.interior_color == (0.0, 0.0, 1.0)


def test_redaction_annotation_fill_color_with_system_colors():
    """RedactionAnnotation.fill_color accepts system-defined Color properties like Color.gray."""
    _, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # Set fill_color using Color.gray (system color property)
    redact.fill_color = Color.gray
    # The color should be stored correctly (50% gray: 0.502 RGB)
    assert redact.fill_color is not None
    assert len(redact.fill_color) == 3
    # Each component should be approximately 0.5 (50% gray)
    assert all(abs(c - 0.5) < 0.01 for c in redact.fill_color)


def test_redaction_annotation_fill_color_survives_round_trip():
    """RedactionAnnotation.fill_color is preserved when saving and reloading."""
    document, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # Set fill_color using Color.gray
    redact.fill_color = Color.gray

    # Save and reload
    reloaded = _roundtrip(document)
    reloaded_redact = reloaded.pages[1].annotations[0]

    # fill_color should be preserved
    assert reloaded_redact.fill_color is not None
    assert len(reloaded_redact.fill_color) == 3
    # Each component should be approximately 0.5 (50% gray)
    assert all(abs(c - 0.5) < 0.01 for c in reloaded_redact.fill_color)


def test_redaction_annotation_with_images_rectangle():
    """RedactionAnnotation can be created with images.Rectangle (from ImagePlacement.rectangle)."""
    from aspose_pdf.images import Rectangle as ImagesRectangle

    document, page = _page()

    # Create an images.Rectangle (simulating what ImagePlacement.rectangle returns)
    rect = ImagesRectangle(48, 415, 152, 17)  # x=48, y=415, width=152, height=17

    # Create RedactionAnnotation with the images.Rectangle
    redact = RedactionAnnotation(page, rect)

    # The annotation should be created successfully with _index = -1 (not yet on page)
    assert redact._index == -1
    assert redact.rect == (48, 415, 200, 432)  # (x, y, x+width, y+height)

    # Setting fill_color should work without TypeError
    redact.fill_color = Color.gray
    assert redact.fill_color is not None

    # Add to page and save
    page.annotations.add(redact, True)

    # Save and reload to verify fill_color is preserved
    reloaded = _roundtrip(document)
    reloaded_redact = reloaded.pages[1].annotations[0]

    # fill_color should be preserved
    assert reloaded_redact.fill_color is not None
    assert len(reloaded_redact.fill_color) == 3
    # Each component should be approximately 0.5 (50% gray)
    assert all(abs(c - 0.5) < 0.01 for c in reloaded_redact.fill_color)


def test_redaction_annotation_not_added_twice():
    """RedactionAnnotation should not be added to page annotations twice.

    When RedactionAnnotation(page, rect) is called, it should NOT add the annotation
    to the page. The annotation should only be added when page.annotations.add() is
    explicitly called. Otherwise, the annotation ends up in page.annotations twice.
    """
    _, page = _page()
    initial_count = len(page.annotations)

    # Create a RedactionAnnotation using the Aspose.NET style constructor
    # This should NOT add the annotation to the page
    redact = RedactionAnnotation(page, (48, 415, 200, 432))

    # After construction, annotation should NOT be on the page yet
    assert len(page.annotations) == initial_count

    # Now add the annotation to the page
    page.annotations.add(redact, True)

    # After adding, there should be exactly one annotation
    assert len(page.annotations) == initial_count + 1

    # The annotation should be a RedactionAnnotation instance
    added_annotation = page.annotations[initial_count]
    assert isinstance(added_annotation, RedactionAnnotation)
    assert isinstance(added_annotation, RedactAnnotation)

    # The annotation's properties should be correct
    assert added_annotation.rect == (48.0, 415.0, 200.0, 432.0)


def test_redaction_annotation_properties_after_add():
    """Properties set on RedactionAnnotation after adding to page should persist.

    When a RedactionAnnotation is created and then added to the page, properties
    set on the original annotation object after it's added should be reflected
    in the annotation on the page and persist through save/reload.
    """
    document, page = _page()
    initial_count = len(page.annotations)

    # Create a RedactionAnnotation
    redact = RedactionAnnotation(page, (48, 415, 200, 432))
    assert len(page.annotations) == initial_count

    # Add it to the page
    page.annotations.add(redact, True)
    assert len(page.annotations) == initial_count + 1

    # The annotation object should now be tied to the page annotation
    assert redact._index == initial_count

    # Set properties after adding
    redact.fill_color = Color.gray
    redact.color = Color.white
    redact.overlay_text = "REDACTED"

    # Verify properties are set on the original object
    assert redact.fill_color == (0.5019607843137255, 0.5019607843137255, 0.5019607843137255)
    assert redact.color == (1.0, 1.0, 1.0)
    assert redact.overlay_text == "REDACTED"

    # The annotation on the page should have the same properties
    page_annotation = page.annotations[initial_count]
    assert page_annotation.fill_color == redact.fill_color
    assert page_annotation.color == redact.color
    assert page_annotation.overlay_text == redact.overlay_text

    # Save and reload to verify properties persist
    reloaded = _roundtrip(document)
    reloaded_annotation = reloaded.pages[1].annotations[initial_count]

    # Note: color values may have slight precision differences after save/reload
    assert all(abs(c - 0.5) < 0.01 for c in reloaded_annotation.fill_color)
    assert reloaded_annotation.color == (1.0, 1.0, 1.0)
    assert reloaded_annotation.overlay_text == "REDACTED"


def test_redaction_annotation_text_alignment_property_exists():
    """RedactionAnnotation.text_alignment property exists for .NET compatibility."""
    _, page = _page()
    page.annotations.add_redact((48, 415, 200, 432))

    # text_alignment should exist as a property on RedactionAnnotation
    from aspose_pdf.annotations import RedactionAnnotation
    assert hasattr(RedactionAnnotation, 'text_alignment')
    assert 'text_alignment' in RedactionAnnotation.__dict__


def test_redaction_annotation_text_alignment_accepts_enum():
    """RedactionAnnotation.text_alignment accepts HorizontalAlignment enum values."""
    from aspose_pdf.stamps import HorizontalAlignment
    _, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # Set text_alignment using HorizontalAlignment.CENTER
    redact.text_alignment = HorizontalAlignment.CENTER
    assert redact.text_alignment == HorizontalAlignment.CENTER

    # Set text_alignment using HorizontalAlignment.LEFT
    redact.text_alignment = HorizontalAlignment.LEFT
    assert redact.text_alignment == HorizontalAlignment.LEFT

    # Set text_alignment using HorizontalAlignment.RIGHT
    redact.text_alignment = HorizontalAlignment.RIGHT
    assert redact.text_alignment == HorizontalAlignment.RIGHT


def test_redaction_annotation_text_alignment_stores_pdf_name():
    """RedactionAnnotation.text_alignment stores the PDF name value in /OverlayTextAlignment."""
    from aspose_pdf.stamps import HorizontalAlignment
    _document, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # Set text_alignment
    redact.text_alignment = HorizontalAlignment.CENTER

    # The underlying PDF entry should be "C" (PDF name)
    assert redact.get_property("OverlayTextAlignment") == "C"

    # Test LEFT
    redact.text_alignment = HorizontalAlignment.LEFT
    assert redact.get_property("OverlayTextAlignment") == "L"

    # Test RIGHT
    redact.text_alignment = HorizontalAlignment.RIGHT
    assert redact.get_property("OverlayTextAlignment") == "R"


def test_redaction_annotation_repeat_property_exists():
    """RedactionAnnotation.repeat property exists for .NET compatibility."""
    _, page = _page()
    page.annotations.add_redact((48, 415, 200, 432))

    # repeat should exist as a property on RedactionAnnotation
    from aspose_pdf.annotations import RedactionAnnotation
    assert hasattr(RedactionAnnotation, 'repeat')
    assert 'repeat' in RedactionAnnotation.__dict__


def test_redaction_annotation_repeat_accepts_bool():
    """RedactionAnnotation.repeat accepts boolean values."""
    _, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # Set repeat to True
    redact.repeat = True
    assert redact.repeat is True

    # Set repeat to False
    redact.repeat = False
    assert redact.repeat is False


def test_redaction_annotation_repeat_stores_pdf_bool():
    """RedactionAnnotation.repeat stores the PDF boolean value in /Repeat."""
    document, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # Set repeat to True
    redact.repeat = True

    # Save and check the raw PDF contains /Repeat
    saved = _saved(document)
    assert b"/Repeat" in saved
    assert b"true" in saved

    # Reload and verify the value is preserved
    reloaded = _roundtrip(document)
    reloaded_redact = reloaded.pages[1].annotations[0]
    assert reloaded_redact.repeat is True


def test_redaction_annotation_repeat_with_constructor():
    """RedactionAnnotation.repeat can be set after construction with (page, rect)."""
    _, page = _page()
    redact = RedactionAnnotation(page, (48, 415, 200, 432))

    # repeat should be accessible after construction
    assert hasattr(redact, 'repeat')

    # Set repeat before adding to page
    redact.repeat = True
    assert redact.repeat is True

    # Add to page
    page.annotations.add(redact, True)

    # Save and reload
    document = page._document
    reloaded = _roundtrip(document)
    reloaded_redact = reloaded.pages[1].annotations[0]
    assert reloaded_redact.repeat is True


def test_redaction_annotation_repeat_is_property_not_method():
    """RedactionAnnotation.repeat is a boolean property, not a callable method.

    The base class RedactAnnotation has no repeat() method. The repeat property
    must be accessible as a boolean attribute to match Aspose.PDF for Python via .NET.
    """
    _, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # repeat should be a property (not a method)
    assert isinstance(RedactionAnnotation.repeat, property)

    # It should be settable and readable as a boolean
    redact.repeat = True
    assert redact.repeat is True

    redact.repeat = False
    assert redact.repeat is False

    # The base class RedactAnnotation should not have a repeat() method
    from aspose_pdf.annotations import RedactAnnotation
    assert not callable(getattr(RedactAnnotation, 'repeat', None))


def test_redaction_annotation_text_alignment_survives_round_trip():
    """RedactionAnnotation.text_alignment is preserved when saving and reloading."""
    from aspose_pdf.stamps import HorizontalAlignment
    document, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # Set text_alignment
    redact.text_alignment = HorizontalAlignment.CENTER

    # Save and reload
    reloaded = _roundtrip(document)
    reloaded_redact = reloaded.pages[1].annotations[0]

    # text_alignment should be preserved
    assert reloaded_redact.text_alignment == HorizontalAlignment.CENTER


def test_redaction_annotation_text_alignment_string_value():
    """RedactionAnnotation.text_alignment accepts string values."""
    from aspose_pdf.stamps import HorizontalAlignment
    _, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # Set text_alignment using string values - should return enum
    redact.text_alignment = "Center"
    assert redact.text_alignment == HorizontalAlignment.CENTER

    redact.text_alignment = "Left"
    assert redact.text_alignment == HorizontalAlignment.LEFT

    redact.text_alignment = "Right"
    assert redact.text_alignment == HorizontalAlignment.RIGHT


# ---------------------------------------------------------------------------
# Replies
# ---------------------------------------------------------------------------


def test_a_reply_threads_onto_the_annotation_it_answers():
    _, page = _page()
    note = page.annotations.add_text((40, 560, 60, 580), "Look here", title="Sergey")
    first = note.reply("Agreed", title="Reviewer")
    second = note.reply("Still open", title="Sergey")

    assert [item.contents for item in note.replies] == ["Agreed", "Still open"]
    assert first.in_reply_to.contents == "Look here"
    assert second.in_reply_to.contents == "Look here"
    assert note.in_reply_to is None
    assert first.replies == []


def test_a_reply_says_it_is_a_reply():
    # 12.5.6.2: /RT /Reply is what distinguishes a reply from a group.
    document, page = _page()
    note = page.annotations.add_text((40, 560, 60, 580), "note")
    note.reply("Agreed")
    data = _saved(document)
    assert b"/RT /Reply" in data
    assert b"/IRT" in data


def test_a_reply_survives_the_round_trip_as_a_reply():
    document, page = _page()
    note = page.annotations.add_text((40, 560, 60, 580), "Look here")
    note.reply("Agreed")
    note.reply("And again")
    reloaded = _roundtrip(document).pages[1].annotations
    assert [item.contents for item in reloaded[0].replies] == ["Agreed", "And again"]
    assert reloaded[1].in_reply_to.contents == "Look here"


def test_a_reply_takes_its_own_place_and_subtype_when_asked():
    _, page = _page()
    note = page.annotations.add_text((40, 560, 60, 580), "note")
    reply = note.reply("Over here", rect=(100, 100, 120, 120), subtype="Text")
    assert reply.rect == (100.0, 100.0, 120.0, 120.0)
    # Without a rectangle a reply sits where the annotation it answers does.
    assert note.reply("Here").rect == note.rect


def test_replies_can_be_threaded_onto_a_reply():
    _, page = _page()
    note = page.annotations.add_text((40, 560, 60, 580), "note")
    reply = note.reply("first")
    nested = reply.reply("second")
    assert [item.contents for item in reply.replies] == ["second"]
    assert nested.in_reply_to.contents == "first"
    assert [item.contents for item in note.replies] == ["first"]


def test_reply_performance_is_linear():
    """Test that adding n replies to the same annotation runs in O(n) time.

    The reply() operation should not scale quadratically with the number of
    annotations on the page. This test verifies that adding 256 replies completes
    quickly (under 200ms) without scanning all annotations for each reply.
    """
    import time

    doc = Document()
    page = doc.pages.add(PageSize.A4)

    # Pre-create 256 annotations (repliable) to simulate a realistic workload
    annos = []
    for i in range(256):
        annos.append(page.annotations.add_text((100 + i, 100, 100 + i + 10, 110), f"Annotation {i}"))

    # Reply to the first annotation 256 times
    start = time.perf_counter()
    for i in range(256):
        annos[0].reply(f"Reply {i}")
    elapsed = (time.perf_counter() - start) * 1000

    # Verify correctness
    assert len(annos[0].replies) == 256
    assert all(r.contents == f"Reply {i}" for i, r in enumerate(annos[0].replies))

    # Performance check: 256 replies should complete in under 200ms (linear scaling)
    # With the old O(n²) implementation, this would take several seconds
    assert elapsed < 200, f"reply() took {elapsed:.1f}ms for 256 replies, expected < 200ms"


# ---------------------------------------------------------------------------
# Popups
# ---------------------------------------------------------------------------


def test_a_popup_is_linked_both_ways():
    document, page = _page()
    note = page.annotations.add_text((40, 560, 60, 580), "Look here")
    popup = note.add_popup(is_open=True)

    assert isinstance(popup, PopupAnnotation)
    assert popup.is_open is True
    assert popup.parent_annotation.contents == "Look here"
    assert note.popup.rect == popup.rect
    reloaded = _roundtrip(document).pages[1].annotations
    assert reloaded[0].popup is not None
    assert reloaded[1].parent_annotation.contents == "Look here"


def test_a_popup_takes_a_rectangle_or_gets_one_beside_the_annotation():
    _, page = _page()
    note = page.annotations.add_text((40, 560, 60, 580), "note")
    given = note.add_popup((200, 400, 380, 480))
    assert given.rect == (200.0, 400.0, 380.0, 480.0)

    other = page.annotations.add_text((40, 200, 60, 220), "another")
    automatic = other.add_popup()
    assert automatic.rect[0] >= other.rect[2]  # beside it, not on top of it


def test_a_popup_is_not_a_markup_annotation():
    # It has no author and no date of its own: it is the window of the one that
    # does (12.5.6.14).
    _, page = _page()
    popup = page.annotations.add_text((40, 560, 60, 580), "note").add_popup()
    assert not isinstance(popup, MarkupAnnotation)
    assert not hasattr(popup, "opacity")


def test_an_annotation_without_either_link_says_so():
    _, page = _page()
    square = page.annotations.add_square((50, 300, 200, 360))
    assert square.popup is None
    assert square.in_reply_to is None
    assert square.parent_annotation is None
    assert square.replies == []


def test_delete_reply_by_integer_index():
    _, page = _page()
    note = page.annotations.add_text((40, 560, 60, 580), "Main", title="Alice")
    note.reply("First reply", title="Bob")
    note.reply("Second reply", title="Carol")
    note.reply("Third reply", title="Dave")

    # Delete by positive index (0)
    note.delete_reply(0)
    assert [r.contents for r in note.replies] == ["Second reply", "Third reply"]

    # Delete by positive index (1)
    note.delete_reply(1)
    assert [r.contents for r in note.replies] == ["Second reply"]

    # Re-add for negative index test
    note.reply("Fourth reply", title="Eve")
    note.delete_reply(-1)  # Delete last
    assert [r.contents for r in note.replies] == ["Second reply"]


def test_delete_reply_by_annotation_object():
    _, page = _page()
    note = page.annotations.add_text((40, 560, 60, 580), "Main", title="Alice")
    reply1 = note.reply("First reply", title="Bob")
    reply2 = note.reply("Second reply", title="Carol")

    # Delete by annotation object
    note.delete_reply(reply1)
    assert [r.contents for r in note.replies] == ["Second reply"]

    # Delete remaining reply
    note.delete_reply(reply2)
    assert note.replies == []


def test_delete_reply_invalid_index_raises_indexerror():
    _, page = _page()
    note = page.annotations.add_text((40, 560, 60, 580), "Main", title="Alice")
    note.reply("Reply", title="Bob")

    with pytest.raises(IndexError, match="out of range"):
        note.delete_reply(5)

    with pytest.raises(IndexError, match="out of range"):
        note.delete_reply(-5)


def test_delete_reply_wrong_annotation_raises_valueerror():
    _, page = _page()
    note1 = page.annotations.add_text((40, 560, 60, 580), "Main1", title="Alice")
    note2 = page.annotations.add_text((40, 540, 60, 560), "Main2", title="Alice")
    reply = note1.reply("Reply", title="Bob")

    # Try to delete a reply that belongs to note1 from note2
    with pytest.raises(ValueError, match="Annotation is not a reply to this annotation"):
        note2.delete_reply(reply)


def test_delete_reply_preserves_popup():
    _, page = _page()
    note = page.annotations.add_text((40, 560, 60, 580), "Main", title="Alice")
    reply = note.reply("Reply", title="Bob")
    reply.add_popup()

    popup_ref = reply.popup
    assert popup_ref is not None

    note.delete_reply(0)

    # Popup should still exist (it's not deleted with the reply)
    assert popup_ref is not None
    assert popup_ref.contents == ""  # Popup still exists, just detached


def test_linking_to_an_annotation_that_is_not_there_is_refused():
    document, page = _page()
    page.annotations.add_square((0, 0, 10, 10))
    engine = document._engine_pdf
    with pytest.raises(PdfValidationException, match="out of range"):
        engine.add_annotation_reply(0, 5, {"Subtype": "Text", "Rect": (0, 0, 1, 1)})
    with pytest.raises(PdfValidationException, match="out of range"):
        engine.annotation_links(0, 5)


# ---------------------------------------------------------------------------
# The typed layer is the property channel, not a second one
# ---------------------------------------------------------------------------


def test_a_typed_property_and_the_raw_entry_are_the_same_thing():
    _, page = _page()
    square = page.annotations.add_square((50, 300, 200, 360))
    square.interior_color = (1, 1, 0.8)
    assert square.get_property("IC") == [1.0, 1.0, 0.8]
    square.set_property("IC", [0.0, 0.0, 0.0])
    assert square.interior_color == (0.0, 0.0, 0.0)


def test_an_entry_the_typed_layer_does_not_name_still_round_trips():
    document, page = _page()
    square = page.annotations.add_square((50, 300, 200, 360))
    square.set_property("BE", {"S": "C", "I": 2})  # a cloud border
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.get_property("BE") == {"S": "C", "I": 2}


def test_the_generated_appearance_uses_the_typed_entries():
    document, page = _page()
    page.annotations.add_square(
        (50, 300, 200, 360), interior_color=(1, 0, 0), border_width=3
    )
    assert page.annotations.generate_appearances() == 1
    raster = _roundtrip(document).pages[1].render(dpi=72)
    # The inside of the square is the interior colour it was given.
    assert raster.get_pixel(125, 595 - 330)[0] > 200


def test_a_shape_rectangle_is_not_moved_by_the_typed_layer():
    _, page = _page()
    square = page.annotations.add_square((50, 300, 200, 360))
    square.interior_color = (1, 0, 0)
    square.opacity = 0.5
    assert square.rect == (50.0, 300.0, 200.0, 360.0)


# ---------------------------------------------------------------------------
# CaretAnnotation
# ---------------------------------------------------------------------------


def test_caret_annotation_is_read_as_its_own_class():
    _document, page = _page()
    caret = page.annotations.add_caret((50, 300, 90, 340), "insert text here", symbol="Paragraph")
    assert type(caret) is CaretAnnotation
    assert caret.symbol == "Paragraph"
    assert caret.subtype == "Caret"


def test_caret_annotation_symbol_property():
    document, page = _page()
    caret = page.annotations.add_caret((50, 300, 90, 340), "insert text here", symbol="Paragraph")
    assert caret.symbol == "Paragraph"
    caret.symbol = "None"
    assert caret.symbol == "None"
    # Round trip preserves symbol
    reloaded = _roundtrip(document).pages[1].annotations[-1]
    assert reloaded.symbol == "None"


def test_caret_annotation_with_none_symbol():
    _, page = _page()
    caret = page.annotations.add_caret((150, 300, 190, 340), "break para", symbol="None")
    assert caret.symbol == "None"
    assert type(caret) is CaretAnnotation


def test_caret_annotation_survives_round_trip():
    document, page = _page()
    page.annotations.add_caret((50, 100, 90, 140), "test caret", symbol="Paragraph")
    reloaded = _roundtrip(document).pages[1].annotations[-1]
    assert type(reloaded) is CaretAnnotation
    assert reloaded.symbol == "Paragraph"
    assert reloaded.contents == "test caret"


def test_generic_add_caret_returns_caret_annotation():
    """Verify generic add("Caret") returns the new dedicated CaretAnnotation class."""
    _, page = _page()
    caret = page.annotations.add("Caret", (10, 10, 30, 30), "note")
    assert type(caret) is CaretAnnotation
    assert caret.subtype == "Caret"
    assert hasattr(caret, "symbol")


def test_caret_symbol_validation():
    """Verify symbol property only accepts 'None' or 'Paragraph'."""
    _, page = _page()
    caret = page.annotations.add_caret((50, 300, 90, 340), "test", symbol="Paragraph")
    # Valid values work
    caret.symbol = "None"
    assert caret.symbol == "None"
    caret.symbol = "Paragraph"
    assert caret.symbol == "Paragraph"
    # Invalid value raises ValueError
    with pytest.raises(ValueError, match="Invalid symbol value"):
        caret.symbol = "InvalidValue"


def test_circle_frame_initial_value_is_none():
    """Verify a newly created circle annotation has no frame by default."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    assert circle.frame is None


def test_circle_frame_set_and_get():
    """Verify frame can be set and retrieved."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    circle.frame = (1.0, 2.0, 3.0, 4.0)
    assert circle.frame == (1.0, 2.0, 3.0, 4.0)


def test_circle_frame_set_none():
    """Verify frame can be set to None."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    circle.frame = (1.0, 1.0, 1.0, 1.0)
    assert circle.frame == (1.0, 1.0, 1.0, 1.0)
    circle.frame = None
    assert circle.frame is None


def test_circle_frame_validation_type():
    """Verify frame raises TypeError for non-tuple input."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    with pytest.raises(TypeError, match="frame must be a 4-tuple"):
        circle.frame = "invalid"


def test_circle_frame_validation_length():
    """Verify frame raises ValueError for wrong-length tuple."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    with pytest.raises(ValueError, match="frame must be a 4-tuple"):
        circle.frame = (1.0, 2.0, 3.0)


def test_circle_frame_validation_numeric():
    """Verify frame raises TypeError for non-numeric items."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    with pytest.raises(TypeError, match="frame\\[2\\] must be a number"):
        circle.frame = (1.0, 2.0, "text", 4.0)


def test_circle_frame_validation_boolean():
    """Verify frame raises TypeError for boolean items (bools are not numbers)."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    with pytest.raises(TypeError, match="frame\\[2\\] must be a number"):
        circle.frame = (1.0, 2.0, True, 4.0)


def test_circle_frame_survives_round_trip():
    """Verify frame value is preserved after save/load."""
    document, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    circle.frame = (0.5, 1.0, 1.5, 2.0)
    reloaded = _roundtrip(document).pages[1].annotations[-1]
    assert reloaded.frame == (0.5, 1.0, 1.5, 2.0)


def test_circle_center_initial_no_frame():
    """Verify a newly created circle annotation without frame has correct center."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    # center of rect (100,200,300,400) = ((100+300)/2, (200+400)/2) = (200, 300)
    assert circle.center == (200.0, 300.0)


def test_circle_center_with_frame():
    """Verify center is computed from inner rect when frame is set."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    # frame = (10, 30, 50, 70) -> inner rect = (110, 230, 250, 330)
    # center = ((110+250)/2, (230+330)/2) = (180.0, 280.0)
    circle.frame = (10, 30, 50, 70)
    assert circle.center == (180.0, 280.0)


def test_circle_center_read_only():
    """Verify center is read-only and assignment raises TypeError."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    with pytest.raises(TypeError, match="read-only"):
        circle.center = (100.0, 200.0)


def test_circle_center_degenerate_frame():
    """Verify center falls back to rect center when inner rect is degenerate."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    # frame = (100, 100, 100, 100) -> inner rect = (200, 300, 200, 300) which is degenerate
    circle.frame = (100, 100, 100, 100)
    # Should fall back to center of rect: (200.0, 300.0)
    assert circle.center == (200.0, 300.0)


def test_circle_center_updates_when_frame_changes():
    """Verify center value updates when frame is changed."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    # Without frame: center of rect (100,200,300,400) = (200.0, 300.0)
    assert circle.center == (200.0, 300.0)
    # With frame (10,10,10,10): inner rect (110,210,290,390), center (200.0, 300.0)
    circle.frame = (10, 10, 10, 10)
    assert circle.center == (200.0, 300.0)
    # Back to no frame
    circle.frame = None
    assert circle.center == (200.0, 300.0)


def test_circle_center_updates_when_rect_changes():
    """Verify center value updates when rect is changed."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    circle.frame = (10, 10, 10, 10)
    # Initial: rect (100,200,300,400), frame (10,10,10,10)
    # Inner rect (110,210,290,390), center = (200.0, 300.0)
    assert circle.center == (200.0, 300.0)
    # Change rect
    circle.rect = (0, 0, 100, 100)
    # New: rect (0,0,100,100), frame (10,10,10,10)
    # Inner rect (10,10,90,90), center = (50.0, 50.0)
    assert circle.center == (50.0, 50.0)


def test_circle_center_type():
    """Verify center returns a tuple of floats."""
    _, page = _page()
    circle = page.annotations.add_circle((0, 0, 100, 100))
    center = circle.center
    assert isinstance(center, tuple)
    assert len(center) == 2
    assert isinstance(center[0], float)
    assert isinstance(center[1], float)


def test_circle_center_round_trip():
    """Verify center value is consistent after save/load."""
    document, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    circle.frame = (10, 20, 30, 40)
    expected_center = circle.center
    reloaded = _roundtrip(document).pages[1].annotations[-1]
    assert reloaded.center == expected_center


def test_circle_radius_exists():
    """Verify radius property exists and is accessible."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    assert hasattr(circle, "radius")
    assert "radius" in dir(circle)


def test_circle_radius_basic():
    """Verify radius returns correct value without frame."""
    _, page = _page()
    # Circle1: rect (100,100,300,300) -> width=200, height=200 -> radius=100
    circle1 = page.annotations.add_circle((100, 100, 300, 300))
    assert circle1.radius == 100.0
    # Circle2: rect (100,100,300,200) -> width=200, height=100 -> radius=50
    circle2 = page.annotations.add_circle((100, 100, 300, 200))
    assert circle2.radius == 50.0


def test_circle_radius_with_frame():
    """Verify radius computes from inner rectangle when frame is set."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 100, 300, 300))
    # rect (100,100,300,300), no frame -> width=200, height=200, radius=100
    assert circle.radius == 100.0
    # frame (10,20,30,40) -> inner_width = 200-(30+10)=160, inner_height = 200-(40+20)=140
    # radius = min(160, 140)/2 = 70
    circle.frame = (10, 20, 30, 40)
    assert circle.radius == 70.0


def test_circle_radius_degenerate():
    """Verify radius returns 0.0 for degenerate inner rectangle."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 100, 300, 300))
    # frame (150,0,150,0) -> inner_width = 200-(150+150)=-100 (degenerate)
    circle.frame = (150, 0, 150, 0)
    assert circle.radius == 0.0
    # frame (0,150,0,150) -> inner_height = 200-(150+150)=-100 (degenerate)
    circle.frame = (0, 150, 0, 150)
    assert circle.radius == 0.0


def test_circle_radius_read_only():
    """Verify radius is read-only and assignment raises TypeError."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    with pytest.raises(TypeError, match="read-only"):
        circle.radius = 50.0


def test_circle_radius_type():
    """Verify radius returns a float."""
    _, page = _page()
    circle = page.annotations.add_circle((0, 0, 100, 100))
    radius = circle.radius
    assert isinstance(radius, float)


def test_circle_radius_updates_with_rect():
    """Verify radius value updates when rect is changed."""
    _, page = _page()
    circle = page.annotations.add_circle((0, 0, 100, 100))
    # rect (0,0,100,100) -> width=100, height=100 -> radius=50
    assert circle.radius == 50.0
    # Change rect to (0,0,200,100) -> width=200, height=100 -> radius=50
    circle.rect = (0, 0, 200, 100)
    assert circle.radius == 50.0
    # Change rect to (0,0,200,200) -> width=200, height=200 -> radius=100
    circle.rect = (0, 0, 200, 200)
    assert circle.radius == 100.0


def test_circle_radius_updates_with_frame():
    """Verify radius value updates when frame is changed."""
    _, page = _page()
    circle = page.annotations.add_circle((100, 100, 300, 300))
    # Without frame: radius = min(200,200)/2 = 100
    assert circle.radius == 100.0
    # With frame (10,10,10,10): inner_width=180, inner_height=180, radius=90
    circle.frame = (10, 10, 10, 10)
    assert circle.radius == 90.0
    # No frame: radius = min(200,200)/2 = 100
    circle.frame = None
    assert circle.radius == 100.0


def test_circle_radius_round_trip():
    """Verify radius value is consistent after save/load."""
    document, page = _page()
    circle = page.annotations.add_circle((100, 200, 300, 400))
    circle.frame = (10, 20, 30, 40)
    expected_radius = circle.radius
    reloaded = _roundtrip(document).pages[1].annotations[-1]
    assert reloaded.radius == expected_radius


def test_square_frame_works_like_circle():
    """Verify SquareAnnotation also has the frame property."""
    _, page = _page()
    square = page.annotations.add_square((50, 50, 150, 150))
    assert hasattr(square, "frame")
    assert square.frame is None
    square.frame = (2.0, 2.0, 2.0, 2.0)
    assert square.frame == (2.0, 2.0, 2.0, 2.0)


def test_caret_annotation_has_frame_property():
    """Verify CaretAnnotation has the frame property like Square and Circle."""
    _, page = _page()
    caret = page.annotations.add_caret((50, 50, 150, 150), "test")
    assert hasattr(caret, "frame")
    assert caret.frame is None
    caret.frame = (1.0, 2.0, 3.0, 4.0)
    assert caret.frame == (1.0, 2.0, 3.0, 4.0)


def test_caret_annotation_frame_set_none():
    """Verify setting frame to None removes the /RD entry."""
    _, page = _page()
    caret = page.annotations.add_caret((50, 50, 150, 150), "test")
    caret.frame = (1.0, 2.0, 3.0, 4.0)
    assert caret.frame == (1.0, 2.0, 3.0, 4.0)
    caret.frame = None
    assert caret.frame is None


def test_caret_annotation_frame_validation():
    """Verify frame setter validates input types and lengths."""
    _, page = _page()
    caret = page.annotations.add_caret((50, 50, 150, 150), "test")

    with pytest.raises(TypeError, match="frame must be a 4-tuple of floats or None"):
        caret.frame = [1.0, 2.0, 3.0, 4.0]

    with pytest.raises(ValueError, match="frame must be a 4-tuple, not a 3-tuple"):
        caret.frame = (1.0, 2.0, 3.0)

    with pytest.raises(TypeError, match="frame\\[0\\] must be a number, not str"):
        caret.frame = ("a", 2.0, 3.0, 4.0)

    with pytest.raises(TypeError, match="frame\\[1\\] must be a number, not bool"):
        caret.frame = (1.0, True, 3.0, 4.0)


# ---------------------------------------------------------------------------
# LineAnnotation.starting_style
# ---------------------------------------------------------------------------


def test_line_annotation_has_starting_style_property():
    """Verify starting_style property exists and is accessible via dir()."""
    _, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    assert hasattr(line, "starting_style")
    assert "starting_style" in dir(line)


def test_line_annotation_starting_style_getter():
    """Verify starting_style returns the first element of LE array."""
    _, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    line.set_property("LE", [Name("Square"), Name("OpenArrow")])
    assert line.starting_style == "Square"


def test_line_annotation_starting_style_getter_default():
    """Verify starting_style returns 'None' when LE array is missing."""
    _, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    assert line.starting_style == "None"


def test_line_annotation_starting_style_setter():
    """Verify starting_style setter updates the LE array."""
    document, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    line.starting_style = "Square"
    assert line.get_property("LE") == [Name("Square")]
    assert line.starting_style == "Square"
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.starting_style == "Square"


def test_line_annotation_starting_style_setter_preserves_end():
    """Verify starting_style setter preserves the end style."""
    document, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    line.set_property("LE", [Name("OpenArrow"), Name("ClosedArrow")])
    line.starting_style = "Square"
    assert line.get_property("LE") == [Name("Square"), Name("ClosedArrow")]
    assert line.line_endings == ("Square", "ClosedArrow")
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.line_endings == ("Square", "ClosedArrow")


def test_line_annotation_starting_style_setter_clears_le_when_both_none():
    """Verify starting_style setter removes LE array when both start and end are None."""
    document, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    line.set_property("LE", [Name("Square"), Name("None")])
    line.starting_style = "None"
    assert line.get_property("LE") is None
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.starting_style == "None"


def test_line_annotation_starting_style_validation():
    """Verify starting_style setter raises ValueError for invalid values."""
    _, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    with pytest.raises(ValueError, match="Invalid starting_style"):
        line.starting_style = "InvalidValue"


def test_line_annotation_ending_style_validation():
    """Verify ending_style setter raises ValueError for invalid values."""
    _, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    with pytest.raises(ValueError, match="Invalid ending_style"):
        line.ending_style = "InvalidValue"


def test_line_annotation_starting_style_clears_appearance():
    """Verify starting_style setter clears existing appearance stream."""
    _document, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    line.starting_style = "Square"
    line.generate_appearance()
    assert line.has_appearance is True
    line.starting_style = "OpenArrow"
    assert line.has_appearance is False


def test_all_valid_starting_styles():
    """Verify all valid line ending styles can be set."""
    valid_styles = ["None", "Square", "Circle", "Diamond", "OpenArrow", "ClosedArrow", "Butt", "ROpenArrow", "RClosedArrow", "Slash"]
    _, page = _page()
    for style in valid_styles:
        line = page.annotations.add_line((10, 10), (100, 10))
        line.starting_style = style
        assert line.starting_style == style


def test_starting_style_preserves_end_none():
    """Verify starting_style preserves Name(\"None\") end style."""
    document, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    # Start with LE = [Name("Square"), Name("None")]
    line.set_property("LE", [Name("Square"), Name("None")])
    assert line.get_property("LE") == [Name("Square"), Name("None")]
    assert line.line_endings == ("Square", "None")

    # Change start style to "Circle" - should preserve the "None" end
    line.starting_style = "Circle"
    assert line.get_property("LE") == [Name("Circle"), Name("None")]
    assert line.line_endings == ("Circle", "None")

    # Roundtrip should preserve the end style
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.line_endings == ("Circle", "None")


def test_all_valid_ending_styles():
    """Verify all valid line ending styles can be set via ending_style."""
    valid_styles = ["None", "Square", "Circle", "Diamond", "OpenArrow", "ClosedArrow", "Butt", "ROpenArrow", "RClosedArrow", "Slash"]
    _, page = _page()
    for style in valid_styles:
        line = page.annotations.add_line((10, 10), (100, 10))
        line.ending_style = style
        assert line.ending_style == style


def test_ending_style_preserves_start_none():
    """Verify ending_style preserves Name(\"None\") start style."""
    document, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    # Start with LE = [Name("None"), Name("Square")]
    line.set_property("LE", [Name("None"), Name("Square")])
    assert line.get_property("LE") == [Name("None"), Name("Square")]
    assert line.line_endings == ("None", "Square")

    # Change end style to "Circle" - should preserve the "None" start
    line.ending_style = "Circle"
    assert line.get_property("LE") == [Name("None"), Name("Circle")]
    assert line.line_endings == ("None", "Circle")

    # Roundtrip should preserve the start style
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.line_endings == ("None", "Circle")


def test_ending_style_with_start_none_removes_array():
    """Verify setting end to \"None\" with start \"None\" removes the LE array."""
    document, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    # Start with LE = [Name("None"), Name("Square")]
    line.set_property("LE", [Name("None"), Name("Square")])

    # Change end style to "None" - should remove the LE array
    line.ending_style = "None"
    assert line.get_property("LE") is None
    assert line.line_endings == ()

    # Roundtrip should have no LE array
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.line_endings == ()


def test_ending_style_setter_preserves_start():
    """Verify ending_style setter preserves the start style."""
    document, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    line.set_property("LE", [Name("OpenArrow"), Name("ClosedArrow")])
    line.ending_style = "Square"
    assert line.get_property("LE") == [Name("OpenArrow"), Name("Square")]
    assert line.line_endings == ("OpenArrow", "Square")
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.line_endings == ("OpenArrow", "Square")


def test_ending_style_read_write_symmetry():
    """Verify ending_style read-write symmetry with line_endings[1]."""
    _document, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    line.line_endings = (None, "Square")

    # Read via ending_style should match line_endings[1]
    assert line.ending_style == line.line_endings[1]

    # Write via ending_style should update line_endings[1]
    line.ending_style = "Circle"
    assert line.line_endings[1] == "Circle"
    assert line.ending_style == "Circle"


def test_polyline_has_ending_style_property():
    """Verify PolyLineAnnotation inherits the ending_style property."""
    _, page = _page()
    polyline = page.annotations.add_polyline([(10, 10), (100, 10)])
    assert hasattr(polyline, "ending_style")
    polyline.ending_style = "Square"
    assert polyline.ending_style == "Square"


def test_starting_style_with_end_none_removes_array():
    """Verify setting start to \"None\" with end \"None\" removes the LE array."""
    document, page = _page()
    line = page.annotations.add_line((10, 10), (100, 10))
    # Start with LE = [Name("Square"), Name("None")]
    line.set_property("LE", [Name("Square"), Name("None")])

    # Change start style to "None" - should remove the LE array
    line.starting_style = "None"
    assert line.get_property("LE") is None
    assert line.line_endings == ()

    # Roundtrip should have no LE array
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.line_endings == ()


def test_polyline_has_starting_style_property():
    """Verify PolyLineAnnotation inherits the starting_style property."""
    _, page = _page()
    polyline = page.annotations.add_polyline([(10, 10), (100, 10)])
    assert hasattr(polyline, "starting_style")
    polyline.starting_style = "Square"
    assert polyline.starting_style == "Square"


def test_polyline_has_starting_property():
    """Verify PolyLineAnnotation has starting property."""
    _, page = _page()
    polyline = page.annotations.add_polyline([(10, 10), (100, 10)])
    assert hasattr(polyline, "starting")
    assert "starting" in dir(polyline)


def test_polyline_starting_returns_point():
    """Verify PolyLineAnnotation starting returns a Point object."""
    from aspose_pdf.color import Point

    _, page = _page()
    polyline = page.annotations.add_polyline([(10, 10), (100, 10)])
    starting = polyline.starting
    assert isinstance(starting, Point)
    assert starting.x == 10.0
    assert starting.y == 10.0


def test_polyline_starting_setter():
    """Verify PolyLineAnnotation starting setter updates first vertex."""
    document, page = _page()
    polyline = page.annotations.add_polyline([(10, 10), (100, 10)])
    from aspose_pdf.color import Point

    polyline.starting = Point(50, 60)
    assert polyline.starting.x == 50.0
    assert polyline.starting.y == 60.0
    assert polyline.vertices[0] == (50.0, 60.0)
    reloaded = _roundtrip(document).pages[1].annotations[0]
    assert reloaded.vertices[0] == (50.0, 60.0)


def test_page_stamp_count_property_exists():
    """Verify Page.stamp_count property exists and is accessible."""
    _, page = _page()
    assert hasattr(page, "stamp_count")
    # Property should be a read-only property
    assert isinstance(type(page).stamp_count, property)


def test_page_stamp_count_returns_zero_when_no_stamps():
    """Verify stamp_count returns 0 when there are no stamp annotations."""
    _, page = _page()
    assert page.stamp_count == 0


def test_page_stamp_count_returns_one_after_adding_stamp():
    """Verify stamp_count returns 1 after adding a stamp annotation."""
    _, page = _page()
    page.annotations.add_stamp((100, 100, 200, 200), "Approved")
    assert page.stamp_count == 1


def test_page_stamp_count_counts_all_stamps():
    """Verify stamp_count counts all stamp annotations, not other annotation types."""
    _, page = _page()
    page.annotations.add_stamp((100, 100, 200, 200), "Approved")
    page.annotations.add_stamp((200, 200, 300, 300), "Draft")
    page.annotations.add_text((50, 50, 60, 60), "note")
    page.annotations.add_square((50, 300, 200, 360))
    assert page.stamp_count == 2


def test_page_stamp_count_is_page_specific():
    """Verify stamp_count is per-page, not shared across pages."""
    document = Document()
    page1 = document.pages.add(PageSize.A4)
    page2 = document.pages.add(PageSize.A4)

    page1.annotations.add_stamp((100, 100, 200, 200), "Approved")
    page1.annotations.add_stamp((200, 200, 300, 300), "Draft")
    page2.annotations.add_stamp((50, 50, 100, 100), "Signed")

    assert page1.stamp_count == 2
    assert page2.stamp_count == 1


# ---------------------------------------------------------------------------
# annotation_type property (matches Aspose.PDF for Python via .NET API)
# ---------------------------------------------------------------------------


def test_annotation_type_property_exists_on_base_annotation():
    """Verify Annotation class has annotation_type property."""
    _, page = _page()
    text_anno = page.annotations.add_text((40, 560, 60, 580), "note")
    assert hasattr(text_anno, "annotation_type")


def test_annotation_type_returns_annotation_type_enum():
    """Verify annotation_type returns AnnotationType enum, not plain string."""
    _, page = _page()
    text_anno = page.annotations.add_text((40, 560, 60, 580), "note")
    assert hasattr(text_anno.annotation_type, "value")


def test_annotation_type_text_annotation():
    """Verify TextAnnotation has annotation_type TEXT."""
    _, page = _page()
    text_anno = page.annotations.add_text((40, 560, 60, 580), "note")
    from aspose_pdf.annotations import AnnotationType
    assert text_anno.annotation_type == AnnotationType.TEXT


def test_annotation_type_highlight_annotation():
    """Verify HighlightAnnotation has annotation_type HIGHLIGHT."""
    _, page = _page()
    highlight_anno = page.annotations.add_highlight((48, 495, 300, 515))
    from aspose_pdf.annotations import AnnotationType
    assert highlight_anno.annotation_type == AnnotationType.HIGHLIGHT


def test_annotation_type_underline_annotation():
    """Verify UnderlineAnnotation has annotation_type UNDERLINE."""
    _, page = _page()
    underline_anno = page.annotations.add_underline((48, 475, 300, 492))
    from aspose_pdf.annotations import AnnotationType
    assert underline_anno.annotation_type == AnnotationType.UNDERLINE


def test_annotation_type_strikeout_annotation():
    """Verify StrikeOutAnnotation has annotation_type STRIKE_OUT."""
    _, page = _page()
    strikeout_anno = page.annotations.add_strike_out((48, 455, 300, 472))
    from aspose_pdf.annotations import AnnotationType
    assert strikeout_anno.annotation_type == AnnotationType.STRIKE_OUT


def test_annotation_type_squiggly_annotation():
    """Verify SquigglyAnnotation has annotation_type SQUIGGLY."""
    _, page = _page()
    squiggly_anno = page.annotations.add_squiggly((48, 435, 300, 452))
    from aspose_pdf.annotations import AnnotationType
    assert squiggly_anno.annotation_type == AnnotationType.SQUIGGLY


def test_annotation_type_redact_annotation():
    """Verify RedactAnnotation has annotation_type REDACT/REDACTION."""
    _, page = _page()
    redact_anno = page.annotations.add_redact((48, 415, 200, 432))
    from aspose_pdf.annotations import AnnotationType
    # Aspose.PDF for Python via .NET uses REDACTION, the library uses REDACT
    assert redact_anno.annotation_type == AnnotationType.REDACTION
    assert redact_anno.annotation_type == AnnotationType.REDACT


def test_annotation_type_square_annotation():
    """Verify SquareAnnotation has annotation_type SQUARE."""
    _, page = _page()
    square_anno = page.annotations.add_square((50, 300, 200, 360))
    from aspose_pdf.annotations import AnnotationType
    assert square_anno.annotation_type == AnnotationType.SQUARE


def test_annotation_type_circle_annotation():
    """Verify CircleAnnotation has annotation_type CIRCLE."""
    _, page = _page()
    circle_anno = page.annotations.add_circle((220, 300, 340, 360))
    from aspose_pdf.annotations import AnnotationType
    assert circle_anno.annotation_type == AnnotationType.CIRCLE


def test_annotation_type_line_annotation():
    """Verify LineAnnotation has annotation_type LINE."""
    _, page = _page()
    line_anno = page.annotations.add_line((50, 260), (340, 280))
    from aspose_pdf.annotations import AnnotationType
    assert line_anno.annotation_type == AnnotationType.LINE


def test_annotation_type_polygon_annotation():
    """Verify PolygonAnnotation has annotation_type POLYGON."""
    _, page = _page()
    polygon_anno = page.annotations.add_polygon([(50, 150), (120, 220), (190, 150)])
    from aspose_pdf.annotations import AnnotationType
    assert polygon_anno.annotation_type == AnnotationType.POLYGON


def test_annotation_type_polyline_annotation():
    """Verify PolyLineAnnotation has annotation_type POLY_LINE."""
    _, page = _page()
    polyline_anno = page.annotations.add_polyline([(210, 150), (260, 210), (310, 150)])
    assert polyline_anno.annotation_type == AnnotationType.POLY_LINE


def test_annotation_type_ink_annotation():
    """Verify InkAnnotation has annotation_type Ink."""
    _, page = _page()
    ink_anno = page.annotations.add_ink([[(50, 80), (70, 110)]])
    assert ink_anno.annotation_type == AnnotationType.INK


def test_annotation_type_free_text_annotation():
    """Verify FreeTextAnnotation has annotation_type FREE_TEXT."""
    _, page = _page()
    freetext_anno = page.annotations.add_free_text((200, 400, 380, 440), "typed")
    assert freetext_anno.annotation_type == AnnotationType.FREE_TEXT


def test_free_text_annotation_constructor_with_page_rect_appearance():
    """Verify FreeTextAnnotation(page, rect, DefaultAppearance) works."""
    from aspose_pdf.annotations import DefaultAppearance
    from aspose_pdf.geometry import Rectangle
    _, page = _page()
    da = DefaultAppearance("Helv", 12, "#000000")
    rect = Rectangle(100, 100, 100, 50)
    # Constructor creates object without adding to page
    ft = FreeTextAnnotation(page, rect, da)
    assert ft.annotation_type == AnnotationType.FREE_TEXT
    # Object is not yet on page - must be added
    assert len(page.annotations) == 0  # Not added by constructor
    page.annotations.add(ft)
    assert len(page.annotations) == 1
    # The annotation added to the page is a copy - check it has the same data
    page_ft = page.annotations[0]
    assert page_ft.annotation_type == AnnotationType.FREE_TEXT
    assert page_ft.rect == ft.rect
    assert page_ft.default_appearance == ft.default_appearance


def test_free_text_annotation_constructor_with_page_tuple_appearance():
    """Verify FreeTextAnnotation(page, tuple, DefaultAppearance) works."""
    from aspose_pdf.annotations import DefaultAppearance
    _, page = _page()
    da = DefaultAppearance("Times-Roman", 10, (0.0, 0.0, 0.0))
    rect = (50, 50, 200, 100)
    # Constructor creates object without adding to page
    ft = FreeTextAnnotation(page, rect, da)
    assert ft.annotation_type == AnnotationType.FREE_TEXT
    # Object is not yet on page - must be added
    assert len(page.annotations) == 0  # Not added by constructor
    page.annotations.add(ft)
    assert len(page.annotations) == 1
    # The annotation added to the page is a copy - check it has the same data
    page_ft = page.annotations[0]
    assert page_ft.annotation_type == AnnotationType.FREE_TEXT
    assert page_ft.rect == ft.rect


def test_free_text_annotation_constructor_with_document_appearance():
    """Verify FreeTextAnnotation(document, DefaultAppearance) works."""
    from aspose_pdf.annotations import DefaultAppearance
    doc = Document()
    page = doc.pages.add()
    da = DefaultAppearance("Helv", 12, None)
    # Constructor creates object on first page without adding to page
    ft = FreeTextAnnotation(doc, da)
    assert ft.annotation_type == AnnotationType.FREE_TEXT
    # Object is not yet on page - must be added
    assert len(page.annotations) == 0  # Not added by constructor
    page.annotations.add(ft)
    assert len(page.annotations) == 1
    # The annotation added to the page is a copy - check it has the same data
    page_ft = page.annotations[0]
    assert page_ft.annotation_type == AnnotationType.FREE_TEXT
    assert page_ft.rect == ft.rect


def test_free_text_annotation_constructor_missing_appearance_raises():
    """Verify FreeTextAnnotation raises TypeError when appearance is missing."""
    from aspose_pdf.geometry import Rectangle
    _, page = _page()
    rect = Rectangle(100, 100, 100, 50)
    with pytest.raises(TypeError, match="appearance argument is required"):
        FreeTextAnnotation(page, rect)


def test_free_text_annotation_constructor_wrong_first_arg_raises():
    """Verify FreeTextAnnotation raises TypeError for wrong first argument with DefaultAppearance."""
    from aspose_pdf.annotations import DefaultAppearance
    _, page = _page()
    da = DefaultAppearance("Helv", 12, None)
    with pytest.raises(TypeError, match="First argument must be a Document"):
        FreeTextAnnotation(page, da)


def test_free_text_annotation_constructor_with_contents_and_title():
    """Verify FreeTextAnnotation supports contents and title kwargs."""
    from aspose_pdf.annotations import DefaultAppearance
    from aspose_pdf.geometry import Rectangle
    _, page = _page()
    da = DefaultAppearance("Helv", 12, None)
    rect = Rectangle(100, 100, 100, 50)
    ft = FreeTextAnnotation(page, rect, da, contents="Test text", title="Test Title")
    assert ft.annotation_type == AnnotationType.FREE_TEXT
    assert len(page.annotations) == 0  # Not added by constructor
    page.annotations.add(ft)
    assert len(page.annotations) == 1
    # The annotation added to the page is a copy - check it has the same data
    page_ft = page.annotations[0]
    assert page_ft.contents == "Test text"
    assert page_ft.title == "Test Title"


def test_free_text_annotation_empty_default_appearance_produces_da():
    """Verify FreeTextAnnotation with empty DefaultAppearance produces valid /DA.

    This is a regression test for the issue where FreeText annotations saved
    without a /DA entry, which violates ISO 32000-1 that requires FreeText
    annotations to have a /DA. When DefaultAppearance() is called without
    arguments, font_name and font_size are None; the library should provide
    a sensible default (/Helv 12 Tf 0 g) rather than omitting /DA entirely.
    """
    import io

    from aspose_pdf.annotations import DefaultAppearance
    from aspose_pdf.geometry import Rectangle

    doc = Document()
    page = doc.pages.add()

    # Create FreeTextAnnotation with empty DefaultAppearance (no font info)
    # This should still produce a valid /DA entry
    rect = Rectangle(100, 100, 100, 50)
    da = DefaultAppearance()  # No arguments - font_name and font_size will be None
    ft = FreeTextAnnotation(page, rect, da, contents="Test text")

    # Add to page and save
    page.annotations.add(ft)

    # Save to bytes and reload
    output = io.BytesIO()
    doc.save(output)
    output.seek(0)

    # Reload and verify the annotation has /DA
    reloaded_doc = Document(output)
    reloaded_page = reloaded_doc.pages[1]
    assert len(reloaded_page.annotations) == 1

    reloaded_anno = reloaded_page.annotations[0]
    assert reloaded_anno.annotation_type == AnnotationType.FREE_TEXT
    assert reloaded_anno.contents == "Test text"

    # The /DA entry should be present with the default Helvetica 12pt
    da_value = reloaded_anno.default_appearance
    assert da_value is not None, "FreeText annotation must have /DA entry"
    assert "/Helv" in da_value, f"Expected Helvetica font in DA, got: {da_value}"
    assert "12" in da_value, f"Expected font size 12 in DA, got: {da_value}"


def test_annotation_type_roundtrip_preserves_type():
    """Verify annotation_type is preserved after save/load roundtrip."""
    document, page = _page()
    highlight_anno = page.annotations.add_highlight((48, 495, 300, 515))
    original_type = highlight_anno.annotation_type

    reloaded = _roundtrip(document)
    reloaded_anno = reloaded.pages[1].annotations[0]  # Highlight is first (text is at index 0)
    assert reloaded_anno.annotation_type == original_type


def test_annotation_type_unknown_subtype_returns_unknown():
    """Verify unknown annotation subtype returns AnnotationType.UNKNOWN."""
    _, page = _page()
    # Add a custom subtype using the generic add method
    custom_anno = page.annotations.add("CustomType", (40, 10, 60, 30), "custom")

    assert custom_anno.annotation_type == AnnotationType.UNKNOWN


def test_annotation_type_matches_subtype():
    """Verify annotation_type.value matches the subtype string."""
    _, page = _page()
    text_anno = page.annotations.add_text((40, 560, 60, 580), "note")
    assert text_anno.annotation_type.value == text_anno.subtype


def test_annotation_type_link_annotation():
    """Verify LinkAnnotation has annotation_type LINK."""
    from aspose_pdf.annotations import LinkAnnotation
    _, page = _page()
    link_anno = LinkAnnotation.create(page, (50, 300, 200, 360))
    assert link_anno.annotation_type == AnnotationType.LINK


def test_link_annotation_with_forms_rectangle():
    """Verify LinkAnnotation works with forms.Rectangle (Aspose.NET compatibility).

    This test addresses the bug where LinkAnnotation.__init__ did not handle
    Rectangle objects from forms.py, causing a TypeError when setting color
    because the Rectangle was incorrectly stored as the annotation index.
    """
    from aspose_pdf import Color
    from aspose_pdf.annotations import LinkAnnotation
    from aspose_pdf.forms import Rectangle
    _, page = _page()

    # Test with forms.Rectangle (x, y, width, height format)
    rect = Rectangle(50, 300, 150, 60)
    link = LinkAnnotation(page, rect)

    # LinkAnnotation(page, rect) does not add to the page.
    # It must be explicitly added via append().
    page.annotations.append(link)

    # The annotation should be created with correct rect in PDF format
    assert isinstance(link, LinkAnnotation)
    assert link.rect == (50.0, 300.0, 200.0, 360.0)

    # Setting color should work without TypeError
    link.color = Color.green
    assert link.color == (0.0, 0.5019607843137255, 0.0)

    # Verify annotation was added to page
    assert len(page.annotations) == 1


def test_link_annotation_with_geometry_rectangle():
    """Verify LinkAnnotation works with geometry.Rectangle."""
    from aspose_pdf import Color
    from aspose_pdf.annotations import LinkAnnotation
    from aspose_pdf.geometry import Rectangle as GeometryRectangle
    _, page = _page()

    # Test with geometry.Rectangle (has left, bottom, right, top properties)
    rect = GeometryRectangle(50, 300, 150, 60)
    link = LinkAnnotation(page, rect)

    # LinkAnnotation(page, rect) does not add to the page.
    # It must be explicitly added via append().
    page.annotations.append(link)

    # The annotation should be created with correct rect
    assert isinstance(link, LinkAnnotation)
    assert link.rect == (50.0, 300.0, 200.0, 360.0)

    # Setting color should work without TypeError
    link.color = Color.blue
    assert link.color == (0.0, 0.0, 1.0)

    # Verify annotation was added to page
    assert len(page.annotations) == 1


def test_link_annotation_color_with_forms_rectangle_round_trip():
    """Verify color is preserved through save/load with forms.Rectangle."""
    import io

    from aspose_pdf import Color
    from aspose_pdf.annotations import LinkAnnotation
    from aspose_pdf.forms import Rectangle
    doc = Document()
    page = doc.pages.add()

    rect = Rectangle(50, 300, 150, 60)
    link = LinkAnnotation(page, rect)
    link.color = Color.green

    # LinkAnnotation(page, rect) does not add to the page.
    # It must be explicitly added via append() before save.
    page.annotations.append(link)

    # Save and reload
    output = io.BytesIO()
    doc.save(output)
    output.seek(0)

    doc2 = Document(output)
    page2 = doc2.pages[1]

    assert len(page2.annotations) == 1
    saved_link = page2.annotations[0]
    # Color components may have slight precision loss during save/load
    # Allow small tolerance (1e-5)
    expected = (0.0, 0.5019607843137255, 0.0)
    actual = saved_link.color
    assert len(actual) == 3
    for i, (a, e) in enumerate(zip(actual, expected)):
        assert abs(a - e) < 1e-5, f"Color component {i}: expected {e}, got {a}"


def test_annotation_type_popup_annotation():
    """Verify PopupAnnotation has annotation_type POPUP."""
    _, page = _page()
    text_anno = page.annotations.add_text((40, 560, 60, 580), "note")
    popup_anno = text_anno.add_popup((50, 500, 200, 600))
    assert popup_anno.annotation_type == AnnotationType.POPUP


def test_annotation_type_stamp_annotation():
    """Verify StampAnnotation has annotation_type STAMP."""
    _, page = _page()
    stamp_anno = page.annotations.add_stamp((250, 560, 380, 590), "Approved")
    assert stamp_anno.annotation_type == AnnotationType.STAMP


def test_annotation_type_caret_annotation():
    """Verify CaretAnnotation has annotation_type CARET."""
    _, page = _page()
    caret_anno = page.annotations.add_caret((50, 50, 80, 80), "insert here", symbol="Paragraph")
    assert caret_anno.annotation_type == AnnotationType.CARET


def test_annotation_type_file_attachment_annotation():
    """Verify FileAttachmentAnnotation has annotation_type FILE_ATTACHMENT."""
    _, page = _page()
    # Add a simple file attachment annotation
    # Use add method to create a file attachment
    file_anno = page.annotations.add("FileAttachment", (50, 300, 80, 330), "attachment")
    assert file_anno.annotation_type == AnnotationType.FILE_ATTACHMENT


def test_annotation_type_redact_scenario_matches_aspose_net():
    """Verify the scenario from working_with_annotations/example_security_annotation.py works.

    This test matches the scenario in Aspose.PDF for Python via .NET's
    working_with_annotations/example_security_annotation.py where the code
    does: if annotation.annotation_type == ap.annotations.AnnotationType.REDACTION

    The issue was that HighlightAnnotation and other annotation types didn't
    have the annotation_type property, causing AttributeError.
    """
    _, page = _page()
    # Add a highlight annotation
    highlight_anno = page.annotations.add_highlight((48, 495, 300, 515))

    # This should not raise AttributeError anymore
    assert hasattr(highlight_anno, 'annotation_type')

    # Check we can access annotation_type and compare it
    assert highlight_anno.annotation_type == AnnotationType.HIGHLIGHT

    # Also verify REDACTION works correctly (Aspose.NET uses REDACTION)
    redact_anno = page.annotations.add_redact((48, 415, 200, 432))
    assert redact_anno.annotation_type == AnnotationType.REDACTION


def test_delete_annotation_by_integer_index():
    """Verify annotations.delete works with integer index."""
    _, page = _page()
    page.annotations.add_text((40, 560, 60, 580), "First")
    page.annotations.add_text((40, 540, 60, 560), "Second")
    page.annotations.add_text((40, 520, 60, 540), "Third")

    # Delete by positive index
    page.annotations.delete(1)
    assert len(page.annotations) == 2
    assert page.annotations[0].contents == "First"
    assert page.annotations[1].contents == "Third"


def test_delete_annotation_by_annotation_object():
    """Verify annotations.delete works with annotation object (matching Aspose.NET API)."""
    _, page = _page()
    page.annotations.add_text((40, 560, 60, 580), "First")
    ann2 = page.annotations.add_text((40, 540, 60, 560), "Second")
    ann3 = page.annotations.add_text((40, 520, 60, 540), "Third")

    # Delete by annotation object (this is what Aspose.PDF for Python via .NET supports)
    page.annotations.delete(ann2)
    assert len(page.annotations) == 2
    assert page.annotations[0].contents == "First"
    assert page.annotations[1].contents == "Third"

    # Delete another by object (ann3 is now at index 1)
    page.annotations.delete(ann3)
    assert len(page.annotations) == 1
    assert page.annotations[0].contents == "First"


def test_delete_annotation_invalid_index_raises_indexerror():
    """Verify annotations.delete raises IndexError for invalid integer indices."""
    _, page = _page()
    page.annotations.add_text((40, 560, 60, 580), "Only one")

    with pytest.raises(IndexError, match="out of range"):
        page.annotations.delete(5)

    with pytest.raises(IndexError, match="out of range"):
        page.annotations.delete(-5)


def test_delete_annotation_wrong_annotation_raises_valueerror():
    """Verify annotations.delete raises ValueError for annotation not on the page."""
    _, page1 = _page()
    _, page2 = _page()
    ann1 = page1.annotations.add_text((40, 560, 60, 580), "Page 1")

    # Try to delete an annotation that belongs to a different page
    with pytest.raises(ValueError, match="not found on this page"):
        page2.annotations.delete(ann1)


def test_free_text_annotation_with_llx_lly_rectangle():
    """Verify FreeTextAnnotation handles Rectangle with llx, lly but no urx, ury.

    This tests the fix for the AttributeError when a Rectangle object has
    llx and lly attributes but not urx and ury (such as forms.Rectangle).
    The code should fall through to the Geometry or Forms style extraction.
    """
    from aspose_pdf.annotations import DefaultAppearance
    from aspose_pdf.forms import Rectangle
    _, page = _page()

    # Create a Rectangle with llx, lly, x, width attributes but no urx, ury
    rect = Rectangle(100, 100, 50, 30)
    da = DefaultAppearance("Helv", 12, "#000000")

    # This should not raise AttributeError
    ft = FreeTextAnnotation(page, rect, da)
    assert ft.annotation_type == AnnotationType.FREE_TEXT


def test_polyline_annotation_alias():
    """Verify PolylineAnnotation is an alias for PolyLineAnnotation (.NET compatibility)."""
    from aspose_pdf.annotations import PolyLineAnnotation, PolylineAnnotation
    assert PolylineAnnotation is PolyLineAnnotation


def test_polyline_annotation_importable_from_main_module():
    """Verify PolylineAnnotation can be imported from aspose_pdf.annotations."""
    from aspose_pdf.annotations import PolylineAnnotation
    assert PolylineAnnotation is not None


def test_polyline_annotation_in_all():
    """Verify PolylineAnnotation is listed in __all__."""
    import aspose_pdf.annotations
    assert "PolylineAnnotation" in aspose_pdf.annotations.__all__


def test_polyline_annotation_add():
    """Verify PolylineAnnotation works identically to PolyLineAnnotation."""
    _, page = _page()
    # Use the PolylineAnnotation alias to add a polyline
    polyline = page.annotations.add_polyline([(210, 150), (260, 210), (310, 150)])
    assert polyline.annotation_type == AnnotationType.POLY_LINE


def test_redaction_annotation_border_color_exists():
    """Verify RedactionAnnotation has border_color property for .NET compatibility."""
    # border_color should exist as a property on RedactionAnnotation
    from aspose_pdf.annotations import RedactionAnnotation
    assert hasattr(RedactionAnnotation, 'border_color')
    assert 'border_color' in RedactionAnnotation.__dict__


def test_redaction_annotation_border_color_set_get():
    """Verify border_color can be set and read back."""
    _, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # Set border_color using Color.red
    redact.border_color = Color.red
    assert redact.border_color == (1.0, 0.0, 0.0)

    # Set border_color using Color.blue
    redact.border_color = Color.blue
    assert redact.border_color == (0.0, 0.0, 1.0)

    # Set border_color using Color.gray
    redact.border_color = Color.gray
    assert redact.border_color is not None
    assert len(redact.border_color) == 3
    # Each component should be approximately 0.5 (50% gray)
    assert all(abs(c - 0.5) < 0.01 for c in redact.border_color)


def test_redaction_annotation_border_color_round_trip():
    """Verify border_color is preserved when saving and reloading."""
    document, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # Set border_color using Color.red
    redact.border_color = Color.red

    # Save and reload
    reloaded = _roundtrip(document)
    reloaded_redact = reloaded.pages[1].annotations[0]

    # border_color should be preserved
    assert reloaded_redact.border_color == (1.0, 0.0, 0.0)


def test_redaction_annotation_border_color_with_hex():
    """Verify border_color accepts hex color strings."""
    _, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # Set border_color using hex string
    redact.border_color = "#FF0000"
    assert redact.border_color == (1.0, 0.0, 0.0)

    # Set border_color using short hex string
    redact.border_color = "#00F"
    assert redact.border_color == (0.0, 0.0, 1.0)


def test_redaction_annotation_border_color_none():
    """Verify border_color can be set to None to remove the color."""
    _, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # Set and then remove border_color
    redact.border_color = Color.red
    assert redact.border_color is not None
    redact.border_color = None
    assert redact.border_color is None or redact.border_color == ()


def test_redaction_annotation_border_color_and_color_same_storage():
    """Verify border_color and color use the same underlying storage."""
    _, page = _page()
    redact = page.annotations.add_redact((48, 415, 200, 432))

    # Set border_color and verify color reflects the same value
    redact.border_color = Color.red
    assert redact.color == (1.0, 0.0, 0.0)

    # Set color and verify border_color reflects the same value
    redact.color = Color.blue
    assert redact.border_color == (0.0, 0.0, 1.0)
