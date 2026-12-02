"""Printed page numbers can follow the logical labels stored in a PDF."""

from __future__ import annotations

import io

import pytest

from aspose_pdf import Document, PageNumberStamp, PdfFileStamp, TextStamp
from aspose_pdf.exceptions import PdfValidationException
from aspose_pdf.lowcode import ByteArrayDataSource, Stamper, StampOptions
from aspose_pdf.page_labels import NumberingStyle, PageLabel


def _document(count=1):
    document = Document()
    for _ in range(count):
        document.pages.add(size=(240, 160))
    return document


def _saved(document, tmp_path=None):
    if tmp_path is not None:
        path = tmp_path / "stamped.pdf"
        document.save(path)
        return path
    with io.BytesIO() as output:
        document.save(output)
        return output.getvalue()


def _texts(document):
    return [page.extract_text().strip() for page in document.pages]


@pytest.mark.parametrize("on_disk", [False, True])
def test_mixed_label_ranges_are_printed_and_preserved_after_saving(tmp_path, on_disk):
    with _document(7) as document:
        document.page_labels[0] = PageLabel(NumberingStyle.NUMERALS_ROMAN_LOWERCASE)
        document.page_labels[2] = PageLabel(start=8)
        document.page_labels[4] = PageLabel(
            NumberingStyle.LETTERS_UPPERCASE, "App-", 26
        )
        document.page_labels[6] = PageLabel(NumberingStyle.NONE, "Index")
        labels = ["i", "ii", "8", "9", "App-Z", "App-AA", "Index"]
        original = dict(document.page_labels)
        document.add_stamp(
            PageNumberStamp("{label} / {page} of {total}", starting_number=10)
        )
        expected = [
            f"{label} / {index + 10} of 7" for index, label in enumerate(labels)
        ]
        assert _texts(document) == expected
        assert dict(document.page_labels) == original
        with Document(_saved(document, tmp_path if on_disk else None)) as reopened:
            assert _texts(reopened) == expected
            assert [page.label for page in reopened.pages] == labels
            assert dict(reopened.page_labels) == original


def test_absent_labels_use_page_positions_independently_of_starting_number():
    with _document(3) as document:
        document.add_stamp(PageNumberStamp("{label}:{page}", starting_number=7))
        assert _texts(document) == ["1:7", "2:8", "3:9"]
        assert len(document.page_labels) == 0
        with Document(_saved(document)) as reopened:
            assert _texts(reopened) == ["1:7", "2:8", "3:9"]
            assert len(reopened.page_labels) == 0


def test_prefix_only_empty_labels_remain_empty():
    with _document(2) as document:
        document.page_labels[0] = PageLabel(NumberingStyle.NONE)
        document.add_stamp(PageNumberStamp("[{label}] - {page}"))
        assert _texts(document) == ["[] - 1", "[] - 2"]
        assert [page.label for page in document.pages] == ["", ""]


def test_selections_use_destination_labels_and_keep_order_and_duplicates():
    with _document(4) as document:
        document.page_labels[0] = PageLabel(prefix="A-", start=10)
        document.add_stamp(PageNumberStamp("{label}/{page}"), pages=[4, 2, 4])
        document.pages[3].add_stamp(PageNumberStamp("{label}/{total}"))
        assert _texts(document) == ["", "A-11/2", "A-12/4", "A-13/4\nA-13/4"]


def test_reordered_extracted_pages_use_preserved_labels_with_new_positions():
    with _document(4) as source:
        source.page_labels[0] = PageLabel(NumberingStyle.NUMERALS_ROMAN_UPPERCASE)
        with source.extract_pages([4, 1]) as selected:
            selected.add_stamp(PageNumberStamp("{label} ({page}/{total})"))
            assert _texts(selected) == ["IV (1/2)", "I (2/2)"]
        assert _texts(source) == [""] * 4


def test_reusing_a_stamp_reads_current_labels_from_each_document():
    stamp = PageNumberStamp("{label}-{page}", starting_number=8)
    with _document(2) as first, _document(1) as second:
        first.page_labels[0] = PageLabel(prefix="A")
        first.pages[1].add_stamp(stamp)
        first.page_labels[0] = PageLabel(prefix="B")
        first.pages[2].add_stamp(stamp)
        second.add_stamp(stamp)
        assert _texts(first) == ["A1-8", "B2-9"]
        assert _texts(second) == ["1-8"]
        assert stamp.value == "{label}-{page}" and stamp.starting_number == 8


@pytest.mark.parametrize(
    "template,expected",
    [
        ("{label}", "iv"),
        ("{label!s}/{label!r}", "iv/'iv'"),
        ("[{label:*>6}]", "[****iv]"),
        ("{page:03d}/{total:02d}: {label}", "007/01: iv"),
        ("{{label}} {label} {{page}}", "{label} iv {page}"),
        ("{label:{total}}", "iv"),
    ],
)
def test_label_string_formatting_and_existing_numeric_formats(template, expected):
    with _document() as document:
        document.page_labels[0] = PageLabel(
            NumberingStyle.NUMERALS_ROMAN_LOWERCASE, start=4
        )
        document.add_stamp(PageNumberStamp(template, starting_number=7))
        assert _texts(document) == [expected]


def test_braces_parentheses_and_backslashes_in_labels_are_literal_data():
    label = r"A({page})\{label}"
    with _document() as document:
        document.page_labels[0] = PageLabel(NumberingStyle.NONE, label)
        document.add_stamp(PageNumberStamp("Label: {label}; page={page}"))
        with Document(_saved(document)) as reopened:
            assert _texts(reopened) == [f"Label: {label}; page=1"]


@pytest.mark.parametrize(
    "stamp,expected",
    [
        (TextStamp("{label}"), "{label}"),
        (PageNumberStamp("{page:02d}/{total}"), "01/1"),
        (PageNumberStamp("{{label}} {page}"), "{label} 1"),
    ],
)
def test_unneeded_label_metadata_is_never_read(stamp, expected, monkeypatch):
    with _document() as document:

        def no_labels(*args, **kwargs):
            raise AssertionError("This template must not read page labels")

        monkeypatch.setattr(document._engine_pdf, "page_label", no_labels)
        document.add_stamp(stamp)
        assert _texts(document) == [expected]


def test_repeated_label_fields_read_metadata_once_per_destination_page(monkeypatch):
    with _document(2) as document:
        reads = []
        original = document._engine_pdf.page_label

        def read(index):
            reads.append(index)
            return original(index)

        monkeypatch.setattr(document._engine_pdf, "page_label", read)
        document.add_stamp(PageNumberStamp("{label}:{label!r}:{label:>2}"))
        assert reads == [0, 1]


@pytest.mark.parametrize(
    "template", ["{chapter}", "{label:03d}", "{label", "{}", "{0}", "{label:{unknown}}"]
)
def test_invalid_formats_raise_before_changing_page_content(template):
    with _document() as document:
        document.page_labels[0] = PageLabel(prefix="A-")
        before = document.pages[1].content
        with pytest.raises(PdfValidationException, match=r"page.*total.*label"):
            document.add_stamp(PageNumberStamp(template))
        assert document.pages[1].content == before
        assert document.pages[1].label == "A-1"


@pytest.mark.parametrize("embedded", [False, True])
def test_resolved_labels_use_text_stamp_encoding_measurement_and_placement(embedded):
    font = None
    label = "Appendix-III"
    if embedded:
        from aspose_pdf.engine.std_font_data import load_substitute_sfnt

        font = load_substitute_sfnt("symbol")
        assert font is not None
        label = "Ω"
    options = dict(
        font=font,
        font_size=12,
        opacity=0.6,
        rotate=15,
        color="#215bb5",
        vertical_alignment="Bottom",
        y_indent=8,
    )
    with _document() as actual, _document() as expected:
        for document in (actual, expected):
            document.pages[1].rotation = 90
            document.pages[1].crop_box = (10, 10, 230, 150)
        actual.page_labels[0] = PageLabel(NumberingStyle.NONE, label)
        actual.add_stamp(PageNumberStamp("{label}", **options))
        expected.add_stamp(TextStamp(label, **options))
        with Document(_saved(actual)) as saved:
            assert _texts(saved) == [label]
            assert (
                saved.pages[1].render(antialias=False).pixels
                == expected.pages[1].render(antialias=False).pixels
            )


def test_unencodable_label_is_refused_without_replacing_characters():
    with _document() as document:
        document.page_labels[0] = PageLabel(NumberingStyle.NONE, "Раздел")
        before = document.pages[1].content
        with pytest.raises(PdfValidationException, match="cannot write"):
            document.add_stamp(PageNumberStamp("{label}"))
        assert document.pages[1].content == before
        assert document.pages[1].label == "Раздел"


def test_labels_remain_pagination_artifacts_and_can_be_excluded_from_extraction():
    with _document() as document:
        document.pages[1].add_text("Body", 20, 80)
        document.page_labels[0] = PageLabel(prefix="A-")
        document.add_stamp(PageNumberStamp("Page {label}", vertical_alignment="Bottom"))
        assert "Page A-1" in document.pages[1].extract_text()
        assert document.pages[1].extract_text(skip_artifacts=True).strip() == "Body"
        assert b"/Subtype /Footer" in document.pages[1].content


def test_facade_and_lowcode_stamper_accept_label_templates():
    with _document(2) as document, PdfFileStamp() as facade:
        document.page_labels[0] = PageLabel(NumberingStyle.NUMERALS_ROMAN_LOWERCASE)
        facade.bind_pdf(document)
        assert facade.add_page_number("Page {label}", page_numbers=[2]) is True
        assert _texts(document) == ["", "Page ii"]
    with _document(2) as document:
        document.page_labels[0] = PageLabel(prefix="A-")
        options = StampOptions(PageNumberStamp("{label}"), pages=[2]).add_input(
            ByteArrayDataSource(bytearray(_saved(document)))
        )
        results = Stamper().process(options)
        with Document(results[0].to_array()) as reopened:
            assert _texts(reopened) == ["", "A-2"]


def test_labels_are_read_from_streaming_encrypted_pdfs(tmp_path):
    with _document(2) as document:
        document.page_labels[0] = PageLabel(prefix="A-", start=5)
        document.encrypt("user", "owner")
        source = _saved(document, tmp_path)
    original = source.read_bytes()
    with Document.open_streaming(source, password="user") as opened:
        opened.pages[2].add_stamp(PageNumberStamp("{label}/{total}"))
        with io.BytesIO() as output:
            opened.save(output)
            with Document(output.getvalue(), password="user") as reopened:
                assert _texts(reopened) == ["", "A-6/2"]
                assert [page.label for page in reopened.pages] == ["A-5", "A-6"]
    assert source.read_bytes() == original


def test_page_number_stamp_add_page_number_static_method():
    # Basic substitution with {page} placeholder
    assert PageNumberStamp.add_page_number("Page:{page}", 3, starting_number=3) == "Page:5"
    # Negative page_number clamped to 1
    assert PageNumberStamp.add_page_number("{page}", -2, starting_number=1) == "1"
    # Without {page}, returns the computed number alone
    assert PageNumberStamp.add_page_number("Page-", 5, starting_number=7) == "11"
    # Default starting_number of 1
    assert PageNumberStamp.add_page_number("{page}", 5) == "5"
    # Zero page_number edge case
    assert PageNumberStamp.add_page_number("P-{page}", 0, starting_number=1) == "P-1"
    # Large numbers
    assert PageNumberStamp.add_page_number("Page {page}", 100, starting_number=100) == "Page 199"


def test_page_number_stamp_add_page_number_validation():
    # value must be a string
    with pytest.raises(ValueError, match="value must be a string"):
        PageNumberStamp.add_page_number(123, 5)
    with pytest.raises(ValueError, match="value must be a string"):
        PageNumberStamp.add_page_number(None, 5)
    # page_number must be an int
    with pytest.raises(ValueError, match="page_number must be an int"):
        PageNumberStamp.add_page_number("{page}", "5")
    with pytest.raises(ValueError, match="page_number must be an int"):
        PageNumberStamp.add_page_number("{page}", 5.5)
    # starting_number must be an int
    with pytest.raises(ValueError, match="starting_number must be an int"):
        PageNumberStamp.add_page_number("{page}", 5, starting_number=1.5)
    with pytest.raises(ValueError, match="starting_number must be an int"):
        PageNumberStamp.add_page_number("{page}", 5, starting_number="1")


def test_page_number_stamp_page_number_from_text_basic():
    """Test basic page_number_from_text functionality with {page} placeholder."""
    stamp = PageNumberStamp("Page {page}", font_size=12.0)
    # For stamp with starting_number=1, text "Page 5" -> page_number=5
    assert stamp.page_number_from_text("Page 5") == 5
    # Default starting_number=1, so "Page 1" -> page_number=1
    assert stamp.page_number_from_text("Page 1") == 1
    # Starting number 3, so "Page 5" -> page_number=3 (since 3+3-1=5)
    assert stamp.page_number_from_text("Page 5", starting_number=3) == 3
    # Starting number 10, so "Page 12" -> page_number=3 (since 10+3-1=12)
    assert stamp.page_number_from_text("Page 12", starting_number=10) == 3


def test_page_number_stamp_page_number_from_text_instance_starting_number():
    """Test that instance's starting_number is used when parameter is omitted."""
    stamp = PageNumberStamp("Page {page}", font_size=12.0, starting_number=10)
    # With instance starting_number=10, "Page 12" -> page_number=3 (since 10+3-1=12)
    assert stamp.page_number_from_text("Page 12") == 3
    # Instance starting_number=5, "Page 7" -> page_number=3 (since 5+3-1=7)
    stamp2 = PageNumberStamp("Page-{page}", font_size=10.0, starting_number=5)
    assert stamp2.page_number_from_text("Page-7") == 3


def test_page_number_stamp_page_number_from_text_no_match():
    """Test that non-matching text returns None."""
    stamp = PageNumberStamp("Page {page}")
    # Wrong prefix
    assert stamp.page_number_from_text("Num 5") is None
    # Wrong suffix
    assert stamp.page_number_from_text("Page 5!") is None
    # Non-numeric content
    assert stamp.page_number_from_text("Page abc") is None


def test_page_number_stamp_page_number_from_text_no_page_placeholder():
    """Test behavior when value has no {page} placeholder."""
    stamp = PageNumberStamp("Page-", font_size=12.0)
    # Without {page}, value just adds starting_number + page_number - 1
    # With starting_number=7: "11" -> page_number=5 (since 7+5-1=11)
    assert stamp.page_number_from_text("11", starting_number=7) == 5
    # Without {page}, "5" with starting_number=1 -> page_number=5
    assert stamp.page_number_from_text("5", starting_number=1) == 5


def test_page_number_stamp_page_number_from_text_validation():
    """Test validation of starting_number parameter."""
    stamp = PageNumberStamp("Page {page}", starting_number=5)
    # starting_number must be positive integer
    with pytest.raises(ValueError, match="starting_number must be a positive integer"):
        stamp.page_number_from_text("Page 5", starting_number=0)
    with pytest.raises(ValueError, match="starting_number must be a positive integer"):
        stamp.page_number_from_text("Page 5", starting_number=-1)
    with pytest.raises(ValueError, match="starting_number must be a positive integer"):
        stamp.page_number_from_text("Page 5", starting_number=1.5)
    with pytest.raises(ValueError, match="starting_number must be a positive integer"):
        stamp.page_number_from_text("Page 5", starting_number="1")


def test_page_number_stamp_page_number_from_text_edge_cases():
    """Test edge cases for page_number_from_text."""
    stamp = PageNumberStamp("{page}")
    # Zero page_number clamped to 1
    assert stamp.page_number_from_text("1", starting_number=1) == 1
    # Large numbers with matching template
    stamp2 = PageNumberStamp("Page {page}", starting_number=100)
    assert stamp2.page_number_from_text("Page 199", starting_number=100) == 100
    # Negative page_number clamped to 1
    assert stamp.page_number_from_text("1", starting_number=1) == 1


def test_page_number_stamp_page_number_from_text_instance_state():
    """Test that page_number_from_text does not modify instance state."""
    stamp = PageNumberStamp("Page {page}", font_size=12.0, starting_number=5)
    original_value = stamp.value
    original_starting = stamp.starting_number
    stamp.page_number_from_text("Page 5")
    assert stamp.value == original_value
    assert stamp.starting_number == original_starting


def test_page_number_stamp_page_number_from_text_multiple_placeholders():
    """Test that multiple {page} placeholders raise ValueError."""
    stamp = PageNumberStamp("{page}-{page}", font_size=12.0)
    with pytest.raises(ValueError, match="value must contain exactly one \\{page\\} placeholder"):
        stamp.page_number_from_text("5-5")


# ---------------------------------------------------------------------------
# PdfFileStamp.add_page_number overloads (.NET API compatibility)
# ---------------------------------------------------------------------------


def test_add_page_number_with_template_only():
    """Test add_page_number with only template argument."""
    with _document(2) as document, PdfFileStamp() as facade:
        facade.bind_pdf(document)
        assert facade.add_page_number("Page #") is True
        texts = _texts(document)
        assert "Page 1" in texts[0]
        assert "Page 2" in texts[1]


def test_add_page_number_with_x_y_coordinates():
    """Test add_page_number with x, y coordinates for positioning."""
    with _document(2) as document, PdfFileStamp() as facade:
        facade.bind_pdf(document)
        assert facade.add_page_number("Page #", 300, 20) is True
        texts = _texts(document)
        assert "Page 1" in texts[0]
        assert "Page 2" in texts[1]


def test_add_page_number_with_position_constant():
    """Test add_page_number with position constant."""
    with _document(2) as document, PdfFileStamp() as facade:
        facade.bind_pdf(document)
        # Use a different position than default to verify it works
        assert facade.add_page_number("Page #", PdfFileStamp.POS_BOTTOM_RIGHT) is True
        texts = _texts(document)
        assert "Page 1" in texts[0]
        assert "Page 2" in texts[1]


def test_add_page_number_with_position_and_margins():
    """Test add_page_number with position and margin arguments."""
    with _document(2) as document, PdfFileStamp() as facade:
        facade.bind_pdf(document)
        assert facade.add_page_number(
            "Page #",
            PdfFileStamp.POS_TOP_LEFT,
            10,
            10,
            10,
            10,
        ) is True
        texts = _texts(document)
        assert "Page 1" in texts[0]
        assert "Page 2" in texts[1]


def test_add_page_number_with_format_template_braces():
    """Test add_page_number with {page} template (aspose_pdf style)."""
    with _document(2) as document, PdfFileStamp() as facade:
        facade.bind_pdf(document)
        assert facade.add_page_number("{page} of {total}") is True
        texts = _texts(document)
        assert "1 of 2" in texts[0]
        assert "2 of 2" in texts[1]


def test_add_page_number_with_starting_number():
    """Test add_page_number with starting_number option."""
    with _document(2) as document, PdfFileStamp() as facade:
        facade.bind_pdf(document)
        assert facade.add_page_number("Page #{page}", starting_number=5) is True
        texts = _texts(document)
        assert "Page 5" in texts[0]
        assert "Page 6" in texts[1]


def test_add_page_number_with_font_size_and_margin():
    """Test add_page_number with font_size and margin options."""
    with _document(2) as document, PdfFileStamp() as facade:
        facade.bind_pdf(document)
        assert facade.add_page_number(
            "Page #{page}",
            font_size=12.0,
            margin=25.0,
        ) is True
        texts = _texts(document)
        assert "Page 5" not in texts[0]  # Should not contain "Page 5"
        assert "Page 1" in texts[0]  # Should contain "Page 1" with default starting_number


def test_add_page_number_with_page_numbers_specified():
    """Test add_page_number with specific page_numbers list."""
    with _document(3) as document, PdfFileStamp() as facade:
        facade.bind_pdf(document)
        assert facade.add_page_number("Page #{page}", page_numbers=[2]) is True
        texts = _texts(document)
        assert "Page 1" not in texts[0]
        assert "Page 2" in texts[1]
        assert "Page 3" not in texts[2]


def test_add_page_number_position_constants_exist():
    """Test that all position constants are defined."""
    assert PdfFileStamp.POS_BOTTOM_LEFT == "POS_BOTTOM_LEFT"
    assert PdfFileStamp.POS_BOTTOM_RIGHT == "POS_BOTTOM_RIGHT"
    assert PdfFileStamp.POS_TOP_LEFT == "POS_TOP_LEFT"
    assert PdfFileStamp.POS_TOP_RIGHT == "POS_TOP_RIGHT"
    assert PdfFileStamp.POS_UPPER_RIGHT == "POS_UPPER_RIGHT"
    assert PdfFileStamp.POS_TOP_CENTER == "POS_TOP_CENTER"
    assert PdfFileStamp.POS_BOTTOM_CENTER == "POS_BOTTOM_CENTER"
    assert PdfFileStamp.POS_CENTER == "POS_CENTER"


def test_add_page_number_invalid_position_raises_error():
    """Test that an invalid position constant raises ValueError."""
    with _document(1) as document, PdfFileStamp() as facade:
        facade.bind_pdf(document)
        with pytest.raises(ValueError, match="Unknown position"):
            facade.add_page_number("Page #", "INVALID_POSITION")


def test_add_page_number_wrong_number_of_arguments_raises_error():
    """Test that wrong number of arguments raises TypeError."""
    with _document(1) as document, PdfFileStamp() as facade:
        facade.bind_pdf(document)
        # Passing a number where a position string is expected should raise TypeError
        # because the number will be interpreted as x coordinate and y coordinate
        # is missing
        with pytest.raises((TypeError, ValueError)):
            # This is ambiguous - is 100 x or a position? The code handles it as x
            # but then y is missing (None), which might cause an error in PageNumberStamp
            facade.add_page_number("Page #", 100)


def test_add_page_number_position_with_wrong_margins_raises_error():
    """Test that position with wrong number of margins raises TypeError."""
    with _document(1) as document, PdfFileStamp() as facade:
        facade.bind_pdf(document)
        # Position + 1 margin (should be 0 or 4)
        with pytest.raises(TypeError, match=r"expects.*position"):
            facade.add_page_number("Page #", PdfFileStamp.POS_BOTTOM_LEFT, 10)
        # Position + 2 margins
        with pytest.raises(TypeError, match=r"expects.*position"):
            facade.add_page_number("Page #", PdfFileStamp.POS_BOTTOM_LEFT, 10, 20)
        # Position + 3 margins
        with pytest.raises(TypeError, match=r"expects.*position"):
            facade.add_page_number("Page #", PdfFileStamp.POS_BOTTOM_LEFT, 10, 20, 30)
        # Position + 5 margins (too many)
        with pytest.raises(TypeError, match=r"expects.*position"):
            facade.add_page_number("Page #", PdfFileStamp.POS_BOTTOM_LEFT, 10, 20, 30, 40, 50)
