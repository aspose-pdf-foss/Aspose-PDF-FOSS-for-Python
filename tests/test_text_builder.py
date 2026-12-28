"""Tests for TextBuilder class."""
from __future__ import annotations

from typing import Any

import pytest

from aspose_pdf.text import Position, TextBuilder, TextFragment


class TestTextBuilder:
    """Tests for the TextBuilder class."""

    def test_text_builder_constructor_with_page(self, mock_page) -> None:
        """TextBuilder(page) creates a builder instance."""
        builder = TextBuilder(mock_page)
        assert builder.page is mock_page
        assert builder.operator_collection is None

    def test_text_builder_constructor_with_operator_collection_none(self, mock_page) -> None:
        """TextBuilder(page, None) creates a builder instance."""
        builder = TextBuilder(mock_page, None)
        assert builder.page is mock_page
        assert builder.operator_collection is None

    def test_text_builder_constructor_with_non_none_operator_collection_raises(self, mock_page) -> None:
        """TextBuilder(page, non_none) raises TypeError."""
        with pytest.raises(TypeError, match="operator_collection is not supported"):
            TextBuilder(mock_page, object())

    def test_text_builder_constructor_with_none_page_raises(self) -> None:
        """TextBuilder(None) raises TypeError."""
        with pytest.raises(TypeError, match="page cannot be None"):
            TextBuilder(None)

    def test_append_text_single_fragment(self, mock_page) -> None:
        """append_text(single_fragment) renders the fragment."""
        fragment = TextFragment(text="Hello, world!", rect=(100.0, 600.0, 200.0, 620.0))
        fragment.text_state.font_size = 12.0
        fragment.text_state.font_name = "Helvetica"

        builder = TextBuilder(mock_page)
        builder.append_text(fragment)

        assert len(mock_page.add_text_calls) == 1
        call = mock_page.add_text_calls[0]
        assert call["text"] == "Hello, world!"
        assert call["x"] == 100.0
        assert call["y"] == 600.0
        assert call["font_size"] == 12.0

    def test_append_text_list_of_fragments(self, mock_page) -> None:
        """append_text(list_of_fragments) renders all fragments."""
        fragment1 = TextFragment(text="First", rect=(10.0, 20.0, 50.0, 30.0))
        fragment1.text_state.font_size = 10.0

        fragment2 = TextFragment(text="Second", rect=(30.0, 40.0, 80.0, 50.0))
        fragment2.text_state.font_size = 11.0

        builder = TextBuilder(mock_page)
        builder.append_text([fragment1, fragment2])

        assert len(mock_page.add_text_calls) == 2
        assert mock_page.add_text_calls[0]["text"] == "First"
        assert mock_page.add_text_calls[1]["text"] == "Second"

    def test_append_text_tuple_of_fragments(self, mock_page) -> None:
        """append_text(tuple_of_fragments) renders all fragments."""
        fragment1 = TextFragment(text="First", rect=(10.0, 20.0, 50.0, 30.0))
        fragment1.text_state.font_size = 10.0

        fragment2 = TextFragment(text="Second", rect=(30.0, 40.0, 80.0, 50.0))
        fragment2.text_state.font_size = 11.0

        builder = TextBuilder(mock_page)
        builder.append_text((fragment1, fragment2))

        assert len(mock_page.add_text_calls) == 2

    def test_append_text_with_none_fragment_raises(self, mock_page) -> None:
        """append_text(None) raises TypeError."""
        builder = TextBuilder(mock_page)
        with pytest.raises(TypeError, match="text_fragment cannot be None"):
            builder.append_text(None)

    def test_append_text_with_invalid_type_raises(self, mock_page) -> None:
        """append_text(invalid_type) raises TypeError."""
        builder = TextBuilder(mock_page)
        with pytest.raises(TypeError, match="Expected TextFragment"):
            builder.append_text("not a fragment")

    def test_append_text_empty_string_fragment(self, mock_page) -> None:
        """append_text(fragment with empty text) does nothing."""
        fragment = TextFragment(text="", rect=(0.0, 0.0, 10.0, 20.0))

        builder = TextBuilder(mock_page)
        builder.append_text(fragment)

        assert len(mock_page.add_text_calls) == 0

    def test_append_text_position_setter(self, mock_page) -> None:
        """append_text respects fragment.position when rect is set."""
        fragment = TextFragment(text="Test", rect=(0.0, 0.0, 50.0, 20.0))
        fragment.position = Position(50.0, 100.0)
        fragment.text_state.font_size = 14.0

        builder = TextBuilder(mock_page)
        builder.append_text(fragment)

        call = mock_page.add_text_calls[0]
        assert call["x"] == 50.0
        assert call["y"] == 100.0

    def test_append_text_with_position(self, mock_page) -> None:
        """append_text respects fragment position."""
        fragment = TextFragment(text="Test", rect=(50.0, 100.0, 100.0, 120.0))
        fragment.text_state.font_size = 14.0

        builder = TextBuilder(mock_page)
        builder.append_text(fragment)

        call = mock_page.add_text_calls[0]
        assert call["x"] == 50.0
        assert call["y"] == 100.0

    def test_append_text_with_position_set_on_none_rect(self, mock_page) -> None:
        """append_text works when position is set on fragment without initial rect."""
        fragment = TextFragment(text="Hello, world!")
        fragment.position = Position(100.0, 600.0)
        fragment.text_state.font_size = 12.0
        fragment.text_state.font_name = "Helvetica"

        builder = TextBuilder(mock_page)
        builder.append_text(fragment)

        call = mock_page.add_text_calls[0]
        assert call["text"] == "Hello, world!"
        assert call["x"] == 100.0
        assert call["y"] == 600.0
        assert call["font_size"] == 12.0


class MockPage:
    """Mock page for testing TextBuilder."""

    def __init__(self) -> None:
        self.add_text_calls: list[dict] = []

    def add_text(
        self,
        text: str,
        x: float,
        y: float,
        font_size: float = 12.0,
        font_name: str | None = None,
        font: Any = None,
        color: Any = (0.0, 0.0, 0.0),
        tag: str | None = None,
        actual_text: str | None = None,
        artifact: bool | str | None = None,
        layout: Any = None,
        font_style: int = 0,
    ) -> None:
        self.add_text_calls.append({
            "text": text,
            "x": x,
            "y": y,
            "font_size": font_size,
            "font_name": font_name,
            "font": font,
            "color": color,
            "tag": tag,
            "actual_text": actual_text,
            "artifact": artifact,
            "layout": layout,
            "font_style": font_style,
        })


@pytest.fixture
def mock_page() -> MockPage:
    """Provide a mock page for testing."""
    return MockPage()


# ---------------------------------------------------------------------------
# TextParagraph tests
# ---------------------------------------------------------------------------


class TestTextParagraph:
    """Tests for the TextParagraph class."""

    def test_text_paragraph_constructor(self) -> None:
        """TextParagraph() creates an instance."""
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        assert par.position is None
        assert par._lines == []

    def test_append_line_with_string(self, mock_page) -> None:
        """append_line(string) adds a text line."""
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        par.append_line("Hello, world!")
        assert len(par._lines) == 1

    def test_append_line_with_text_fragment(self, mock_page) -> None:
        """append_line(text_fragment) adds a text fragment."""
        from aspose_pdf.text import TextFragment, TextParagraph
        fragment = TextFragment(text="Hello, world!", rect=(100.0, 600.0, 200.0, 620.0))
        par = TextParagraph()
        par.append_line(fragment)
        assert len(par._lines) == 1

    def test_append_line_with_string_and_line_spacing(self, mock_page) -> None:
        """append_line(string, line_spacing) adds a line with spacing."""
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        par.append_line("Hello", 5.0)
        assert len(par._lines) == 1
        _line, spacing = par._lines[0]
        assert spacing == 5.0

    def test_append_line_with_string_and_text_state(self, mock_page) -> None:
        """append_line(string, text_state) adds a line with formatting."""
        from aspose_pdf.text import TextParagraph, TextState
        par = TextParagraph()
        state = TextState()
        state.font_size = 14.0
        par.append_line("Hello", text_state=state)
        assert len(par._lines) == 1

    def test_append_line_with_string_text_state_and_line_spacing(self, mock_page) -> None:
        """append_line(string, text_state, line_spacing) adds a line with all params."""
        from aspose_pdf.text import TextParagraph, TextState
        par = TextParagraph()
        state = TextState()
        state.font_size = 14.0
        par.append_line("Hello", text_state=state, line_spacing=5.0)
        assert len(par._lines) == 1

    def test_append_line_with_invalid_type_raises(self) -> None:
        """append_line(invalid_type) raises TypeError."""
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        with pytest.raises(TypeError, match="line must be a string or TextFragment"):
            par.append_line(123)

    def test_position_property(self) -> None:
        """position property can be set and read."""
        from aspose_pdf.text import Position, TextParagraph
        par = TextParagraph()
        assert par.position is None
        pos = Position(100.0, 600.0)
        par.position = pos
        assert par.position is pos

    def test_position_setter_with_invalid_type_raises(self) -> None:
        """position setter with invalid type raises TypeError."""
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        with pytest.raises(TypeError, match="position must be a Position or None"):
            par.position = "invalid"

    def test_rectangle_property_exists(self) -> None:
        """TextParagraph.rectangle property exists."""
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        assert hasattr(par, "rectangle")

    def test_rectangle_property_default_is_none(self) -> None:
        """TextParagraph.rectangle defaults to None."""
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        assert par.rectangle is None

    def test_rectangle_property_set_get(self) -> None:
        """TextParagraph.rectangle can be set and read back."""
        from aspose_pdf.geometry import Rectangle
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        rect = Rectangle(100.0, 700.0, 400.0, 50.0)
        par.rectangle = rect
        assert par.rectangle is rect

    def test_rectangle_with_normalize_coordinates(self) -> None:
        """TextParagraph.rectangle works with normalize_coordinates=True."""
        from aspose_pdf.geometry import Rectangle
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        rect = Rectangle(100, 700, 500, 750, True)
        par.rectangle = rect
        assert par.rectangle is rect
        assert par.rectangle.x == 100.0
        assert par.rectangle.y == 700.0
        assert par.rectangle.width == 500.0
        assert par.rectangle.height == 750.0

    def test_rectangle_property_with_tuple(self) -> None:
        """TextParagraph.rectangle normalizes tuple to Rectangle."""
        from aspose_pdf.geometry import Rectangle
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        par.rectangle = (100.0, 700.0, 500.0, 750.0)
        assert isinstance(par.rectangle, Rectangle)
        assert par.rectangle.x == 100.0
        assert par.rectangle.y == 700.0
        assert par.rectangle.width == 500.0
        assert par.rectangle.height == 750.0

    def test_rectangle_tuple_normalization_for_positioning(self) -> None:
        """TextParagraph.rectangle with tuple is normalized for positioning."""
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        par.rectangle = (100.0, 700.0, 200.0, 30.0)
        par.append_line("Hello, world!")
        frag, _ = par._lines[0]
        assert frag.rect is not None
        assert frag.rect[0] == 100.0
        assert frag.rect[1] == 700.0

    def test_rectangle_property_clear(self) -> None:
        """TextParagraph.rectangle can be cleared to None."""
        from aspose_pdf.geometry import Rectangle
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        rect = Rectangle(100.0, 700.0, 400.0, 50.0)
        par.rectangle = rect
        assert par.rectangle is not None
        par.rectangle = None
        assert par.rectangle is None

    def test_append_line_string_uses_paragraph_rectangle(self, mock_page) -> None:
        """append_line(string) uses paragraph.rectangle when position is not set."""
        from aspose_pdf.geometry import Rectangle
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        rect = Rectangle(100.0, 700.0, 200.0, 30.0)
        par.rectangle = rect
        par.append_line("Hello, world!")
        frag, _ = par._lines[0]
        assert frag.rect is not None
        assert frag.rect[0] == 100.0
        assert frag.rect[1] == 700.0

    def test_append_line_fragment_uses_paragraph_rectangle(self, mock_page) -> None:
        """append_line(TextFragment) uses paragraph.rectangle when position is not set."""
        from aspose_pdf.geometry import Rectangle
        from aspose_pdf.text import TextFragment, TextParagraph
        par = TextParagraph()
        rect = Rectangle(100.0, 700.0, 200.0, 30.0)
        par.rectangle = rect
        fragment = TextFragment(text="Hello, world!")
        par.append_line(fragment)
        assert fragment.rect is not None
        assert fragment.rect[0] == 100.0
        assert fragment.rect[1] == 700.0

    def test_append_paragraph_uses_rectangle(self, mock_page) -> None:
        """TextBuilder.append_paragraph uses paragraph.rectangle for positioning."""
        from aspose_pdf.geometry import Rectangle
        from aspose_pdf.text import TextBuilder, TextFragment, TextParagraph
        fragment = TextFragment(text="Hello, world!")
        par = TextParagraph()
        rect = Rectangle(100.0, 700.0, 200.0, 30.0)
        par.rectangle = rect
        par.append_line(fragment)
        builder = TextBuilder(mock_page)
        builder.append_paragraph(par)
        assert len(mock_page.add_text_calls) == 1
        call = mock_page.add_text_calls[0]
        assert call["x"] == 100.0
        assert call["y"] == 700.0

    def test_append_paragraph_uses_rectangle_dimensions_with_position(self, mock_page) -> None:
        """TextBuilder.append_paragraph uses rectangle dimensions even when position is set."""
        from aspose_pdf.geometry import Rectangle
        from aspose_pdf.text import Position, TextBuilder, TextFragment, TextParagraph
        # Create a fragment without a rect - it will get positioned by append_paragraph
        fragment = TextFragment(text="Hello, world!", rect=None)
        par = TextParagraph()
        pos = Position(100.0, 700.0)
        rect = Rectangle(100.0, 700.0, 300.0, 40.0)
        par.position = pos
        par.rectangle = rect
        par.append_line(fragment)
        builder = TextBuilder(mock_page)
        builder.append_paragraph(par)
        assert len(mock_page.add_text_calls) == 1
        call = mock_page.add_text_calls[0]
        # x and y come from position, but width and height come from rectangle
        assert call["x"] == 100.0
        assert call["y"] == 700.0
        # Check the fragment's rectangle bounds use the rectangle's dimensions
        frag, _ = par._lines[0]
        assert frag.rect[2] == 400.0  # x + width = 100 + 300
        assert frag.rect[3] == 740.0  # y + height = 700 + 40

    def test_append_text_with_none_paragraph_raises(self, mock_page) -> None:
        """TextBuilder.append_paragraph(None) raises TypeError."""
        from aspose_pdf.text import TextBuilder
        builder = TextBuilder(mock_page)
        with pytest.raises(TypeError, match="paragraph cannot be None"):
            builder.append_paragraph(None)

    def test_append_text_with_invalid_type_raises(self, mock_page) -> None:
        """TextBuilder.append_paragraph(invalid_type) raises TypeError."""
        from aspose_pdf.text import TextBuilder
        builder = TextBuilder(mock_page)
        with pytest.raises(TypeError, match="Expected TextParagraph"):
            builder.append_paragraph("not a paragraph")

    def test_append_paragraph_single_line(self, mock_page) -> None:
        """append_paragraph(single_line_paragraph) renders the line."""
        from aspose_pdf.text import TextBuilder, TextFragment, TextParagraph
        fragment = TextFragment(text="Hello, world!", rect=(100.0, 600.0, 200.0, 620.0))
        fragment.text_state.font_size = 12.0
        fragment.text_state.font_name = "Helvetica"
        par = TextParagraph()
        par.append_line(fragment)
        builder = TextBuilder(mock_page)
        builder.append_paragraph(par)
        assert len(mock_page.add_text_calls) == 1
        call = mock_page.add_text_calls[0]
        assert call["text"] == "Hello, world!"
        assert call["x"] == 100.0
        assert call["y"] == 600.0
        assert call["font_size"] == 12.0

    def test_append_paragraph_multiple_lines(self, mock_page) -> None:
        """append_paragraph(multi_line_paragraph) renders all lines."""
        from aspose_pdf.text import TextBuilder, TextFragment, TextParagraph
        fragment1 = TextFragment(text="First", rect=(10.0, 20.0, 50.0, 30.0))
        fragment1.text_state.font_size = 10.0
        fragment2 = TextFragment(text="Second", rect=(30.0, 40.0, 80.0, 50.0))
        fragment2.text_state.font_size = 11.0
        par = TextParagraph()
        par.append_line(fragment1)
        par.append_line(fragment2)
        builder = TextBuilder(mock_page)
        builder.append_paragraph(par)
        assert len(mock_page.add_text_calls) == 2
        assert mock_page.add_text_calls[0]["text"] == "First"
        assert mock_page.add_text_calls[1]["text"] == "Second"

    def test_first_line_indent_property_exists(self) -> None:
        """TextParagraph.first_line_indent property exists."""
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        assert hasattr(par, "first_line_indent")

    def test_first_line_indent_default_is_zero(self) -> None:
        """TextParagraph.first_line_indent defaults to 0.0."""
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        assert par.first_line_indent == 0.0

    def test_first_line_indent_property_set_get(self) -> None:
        """TextParagraph.first_line_indent can be set and read back."""
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        par.first_line_indent = 20.0
        assert par.first_line_indent == 20.0

    def test_first_line_indent_negative_value_hanging_indent(self) -> None:
        """TextParagraph.first_line_indent supports negative values for hanging indent."""
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        par.first_line_indent = -18.0
        assert par.first_line_indent == -18.0

    def test_first_line_indent_setter_with_invalid_type_raises(self) -> None:
        """first_line_indent setter with invalid type raises TypeError."""
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        with pytest.raises(TypeError, match="first_line_indent must be a number"):
            par.first_line_indent = "invalid"

    def test_first_line_indent_setter_with_bool_raises(self) -> None:
        """first_line_indent setter with bool raises TypeError."""
        from aspose_pdf.text import TextParagraph
        par = TextParagraph()
        with pytest.raises(TypeError, match="first_line_indent must be a number"):
            par.first_line_indent = True

    def test_first_line_indent_affects_saved_pdf(self, tmp_path) -> None:
        """first_line_indent value is reflected in the saved PDF content stream."""
        from aspose_pdf import Document
        from aspose_pdf.geometry import Rectangle
        from aspose_pdf.text import Position, TextBuilder, TextParagraph

        # Create a PDF with indent
        document = Document()
        page = document.pages.add()
        par = TextParagraph()
        par.position = Position(100.0, 700.0)
        par.rectangle = Rectangle(100.0, 700.0, 300.0, 40.0)
        par.first_line_indent = 20.0
        par.append_line("First line")
        par.append_line("Second line")
        builder = TextBuilder(page)
        builder.append_paragraph(par)

        output_path = tmp_path / "test_indent.pdf"
        document.save(str(output_path))

        # Load the saved PDF and check the content
        loaded = Document(str(output_path))
        assert len(loaded.pages) == 1

        # Read the PDF content directly
        content = output_path.read_bytes().decode("latin-1", errors="ignore")
        # First line at x=100, second line at x=120
        assert "1 0 0 1 100 700 Tm" in content
        assert "1 0 0 1 120 700 Tm" in content

    def test_first_line_indent_negative_hanging_indent_saved(self, tmp_path) -> None:
        """Negative first_line_indent creates hanging indent in saved PDF."""
        from aspose_pdf import Document
        from aspose_pdf.geometry import Rectangle
        from aspose_pdf.text import Position, TextBuilder, TextParagraph

        # Create a PDF with negative indent (hanging indent)
        document = Document()
        page = document.pages.add()
        par = TextParagraph()
        par.position = Position(100.0, 700.0)
        par.rectangle = Rectangle(100.0, 700.0, 300.0, 40.0)
        par.first_line_indent = -20.0
        par.append_line("First line")
        par.append_line("Second line")
        builder = TextBuilder(page)
        builder.append_paragraph(par)

        output_path = tmp_path / "test_hanging_indent.pdf"
        document.save(str(output_path))

        # Load the saved PDF and check the content
        loaded = Document(str(output_path))
        assert len(loaded.pages) == 1

        # Read the PDF content directly
        content = output_path.read_bytes().decode("latin-1", errors="ignore")
        # First line at x=100, second line at x=80 (hanging indent)
        assert "1 0 0 1 100 700 Tm" in content
        assert "1 0 0 1 80 700 Tm" in content

    def test_append_paragraph_first_line_indent_applies_to_subsequent_lines(self, mock_page) -> None:
        """append_paragraph applies first_line_indent to subsequent lines, not the first."""
        from aspose_pdf.geometry import Rectangle
        from aspose_pdf.text import Position, TextBuilder, TextFragment, TextParagraph
        # Create two lines - first line at position, second line should be indented
        fragment1 = TextFragment(text="First line", rect=None)
        fragment2 = TextFragment(text="Second line", rect=None)
        par = TextParagraph()
        pos = Position(100.0, 700.0)
        rect = Rectangle(100.0, 700.0, 300.0, 40.0)
        par.position = pos
        par.rectangle = rect
        par.first_line_indent = 20.0  # Subsequent lines should be indented by 20 points
        par.append_line(fragment1)
        par.append_line(fragment2)
        builder = TextBuilder(mock_page)
        builder.append_paragraph(par)
        assert len(mock_page.add_text_calls) == 2
        # First line should use the original x position
        assert mock_page.add_text_calls[0]["x"] == 100.0
        # Second line should be indented by 20 points
        assert mock_page.add_text_calls[1]["x"] == 120.0

    def test_append_paragraph_first_line_indent_negative_hanging_indent(self, mock_page) -> None:
        """append_paragraph applies negative first_line_indent for hanging indent."""
        from aspose_pdf.geometry import Rectangle
        from aspose_pdf.text import Position, TextBuilder, TextFragment, TextParagraph
        # Create two lines - with negative indent, first line hangs left and subsequent lines are at original
        fragment1 = TextFragment(text="First line", rect=None)
        fragment2 = TextFragment(text="Second line", rect=None)
        par = TextParagraph()
        pos = Position(100.0, 700.0)
        rect = Rectangle(100.0, 700.0, 300.0, 40.0)
        par.position = pos
        par.rectangle = rect
        par.first_line_indent = -20.0  # Subsequent lines indented left by 20 points (hanging indent)
        par.append_line(fragment1)
        par.append_line(fragment2)
        builder = TextBuilder(mock_page)
        builder.append_paragraph(par)
        assert len(mock_page.add_text_calls) == 2
        # First line should be at the original x position (no indent for first line)
        assert mock_page.add_text_calls[0]["x"] == 100.0
        # Second line should be at x - 20 (indented left relative to first line)
        assert mock_page.add_text_calls[1]["x"] == 80.0


# ---------------------------------------------------------------------------
# TextSegment tests
# ---------------------------------------------------------------------------


class TestRectangleGeometry:
    """Tests for the Rectangle class in geometry module."""

    def test_rectangle_llx_lly_properties(self) -> None:
        """Test llx and lly properties for lower-left corner coordinates."""
        from aspose_pdf.geometry import Rectangle
        rect = Rectangle(10.0, 20.0, 100.0, 50.0)
        assert rect.llx == 10.0
        assert rect.lly == 20.0
        # llx should equal x, lly should equal y
        assert rect.llx == rect.x
        assert rect.lly == rect.y

    def test_rectangle_llx_lly_setters(self) -> None:
        """Test llx and lly setters can update position."""
        from aspose_pdf.geometry import Rectangle
        rect = Rectangle(0.0, 0.0, 100.0, 50.0)
        rect.llx = 10.0
        rect.lly = 20.0
        # Setting llx should update x, lly should update y
        assert rect.llx == 10.0
        assert rect.lly == 20.0
        assert rect.x == 10.0
        assert rect.y == 20.0

    def test_rectangle_with_zero_origin(self) -> None:
        """Test Rectangle at origin (0, 0)."""
        from aspose_pdf.geometry import Rectangle
        rect = Rectangle(0.0, 0.0, 50.0, 50.0)
        assert rect.llx == 0.0
        assert rect.lly == 0.0


class TestTextSegment:
    """Tests for the TextSegment class."""

    def test_text_segment_constructor_empty(self) -> None:
        """TextSegment() creates an empty segment."""
        from aspose_pdf.text import TextSegment
        segment = TextSegment()
        assert segment.text == ""
        assert segment.text_state is None

    def test_text_segment_constructor_with_text(self) -> None:
        """TextSegment(text) creates a segment with the given text."""
        from aspose_pdf.text import TextSegment
        segment = TextSegment("Hello World")
        assert segment.text == "Hello World"
        assert segment.text_state is None

    def test_text_segment_text_property(self) -> None:
        """text property can be set and read."""
        from aspose_pdf.text import TextSegment
        segment = TextSegment("Original")
        assert segment.text == "Original"
        segment.text = "Updated"
        assert segment.text == "Updated"

    def test_text_segment_text_state_property(self) -> None:
        """text_state property can be set and read."""
        from aspose_pdf.text import TextSegment, TextState
        segment = TextSegment("Hello")
        state = TextState()
        state.font_size = 12.0
        segment.text_state = state
        assert segment.text_state is state
        assert segment.text_state.font_size == 12.0

    def test_text_segment_text_state_none(self) -> None:
        """text_state can be set to None."""
        from aspose_pdf.text import TextSegment, TextState
        segment = TextSegment("Hello")
        state = TextState()
        segment.text_state = state
        assert segment.text_state is state
        segment.text_state = None
        assert segment.text_state is None

    def test_text_segment_invalid_text_raises(self) -> None:
        """TextSegment with invalid text raises TypeError."""
        from aspose_pdf.text import TextSegment
        with pytest.raises(TypeError, match="text must be a string or None"):
            TextSegment(123)

    def test_text_segment_invalid_text_state_raises(self) -> None:
        """text_state setter with invalid value raises TypeError."""
        from aspose_pdf.text import TextSegment
        segment = TextSegment()
        with pytest.raises(TypeError, match="text_state must be a TextState or None"):
            segment.text_state = "not a state"

    def test_text_segment_text_setter_invalid_raises(self) -> None:
        """text setter with invalid value raises TypeError."""
        from aspose_pdf.text import TextSegment
        segment = TextSegment()
        with pytest.raises(TypeError, match="text must be a string"):
            segment.text = 123

    def test_text_segment_with_text_fragment_segments(self) -> None:
        """TextSegment can be added to TextFragment.segments."""
        from aspose_pdf.text import TextFragment, TextSegment, TextState
        fragment = TextFragment("")
        segment = TextSegment("Hello")
        state = TextState()
        state.font_size = 12.0
        segment.text_state = state
        fragment.segments.append(segment)
        assert len(fragment.segments) == 1
        assert fragment.segments[0] is segment
        assert fragment.segments[0].text == "Hello"
        assert fragment.segments[0].text_state is state
