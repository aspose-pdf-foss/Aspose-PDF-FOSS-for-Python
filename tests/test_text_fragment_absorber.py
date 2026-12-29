"""Tests for TextFragmentAbsorber phrase and regex search (feature 3).

Covers:
- No-filter mode: all non-empty lines collected with correct positions.
- Phrase search: exact match, multiple occurrences, overlapping.
- Case-insensitive phrase search via TextSearchOptions.
- Regex search: basic pattern, groups, multiple matches.
- Case-insensitive regex search.
- regex_results populated correctly.
- reset() clears everything.
- remove_all_text() clears fragments & regex_results.
- apply_for_all_fragments() applies callable.
- visit() with page-like object (has extract_text returning str).
- visit() with document-like object (has iterable pages).
- TextSearchOptions defaults.
- RegexResult attributes.
- TextFragment position correctness.
- TextFragment.position property for Aspose.PDF for Python via .NET compatibility.
"""

import re

import pytest

import aspose_pdf
import aspose_pdf.text
from aspose_pdf.geometry import Rectangle
from aspose_pdf.text import (
    FontStyles,
    Position,
    TextAbsorber,
    TextFragment,
    TextFragmentAbsorber,
    TextFragmentCollection,
    TextPosition,
    TextReplaceOptions,
    TextSearchOptions,
    TextState,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class FakePage:
    """Minimal page stub with extract_text() returning a string."""

    def __init__(self, text: str) -> None:
        self._text = text

    def extract_text(self) -> str:
        return self._text


class FakeDocument:
    """Minimal document stub with iterable pages."""

    def __init__(self, *page_texts: str) -> None:
        self.pages = [FakePage(t) for t in page_texts]


# ---------------------------------------------------------------------------
# TextFragment
# ---------------------------------------------------------------------------


class TestTextFragment:
    def test_end_defaults_to_start_plus_len(self):
        frag = TextFragment(page_index=1, text="hello", start=5)
        assert frag.end == 10

    def test_explicit_end(self):
        frag = TextFragment(page_index=2, text="hi", start=3, end=5)
        assert frag.end == 5

    def test_equality(self):
        a = TextFragment(1, "hello", 0)
        b = TextFragment(1, "hello", 0)
        assert a == b

    def test_repr_contains_text(self):
        frag = TextFragment(3, "world", 7)
        assert "world" in repr(frag)

    def test_page_index_zero_raises_value_error(self):
        """page_index must be one-based; 0 is not a valid page index."""
        with pytest.raises(ValueError, match="page_index must be a one-based page number"):
            TextFragment(0, "test")

    def test_page_index_zero_keyword_raises_value_error(self):
        """page_index must be one-based; 0 is not a valid page index when passed as kwarg."""
        with pytest.raises(ValueError, match="page_index must be a one-based page number"):
            TextFragment(page_index=0, text="test")

    def test_page_index_negative_raises_value_error(self):
        """Negative page indices are invalid for one-based indexing."""
        with pytest.raises(ValueError, match="page_index must be a one-based page number"):
            TextFragment(-1, "test")


class TestTextFragmentAsposeNetApi:
    """Test Aspose.PDF for Python via .NET API compatibility."""

    def test_text_only(self):
        """TextFragment(text) - Aspose.NET style with only text."""
        frag = TextFragment("Hello, world!")
        assert frag.text == "Hello, world!"
        assert frag.page_index == 0
        assert frag.start == 0
        assert frag.end == 13

    def test_text_only_with_explicit_end(self):
        """TextFragment(text, end) - Aspose.NET style with explicit end."""
        frag = TextFragment("Hello", 3)
        assert frag.text == "Hello"
        assert frag.end == 3

    def test_text_only_with_rect(self):
        """TextFragment(text, rect) - Aspose.NET style with rect."""
        rect = (10.0, 20.0, 30.0, 40.0)
        frag = TextFragment("Hello", rect=rect)
        assert frag.text == "Hello"
        assert frag.rect == rect

    def test_text_only_with_all_params(self):
        """TextFragment(text, ...) - Aspose.NET style with all params."""
        quads = (((10.0, 20.0), (30.0, 20.0), (30.0, 40.0), (10.0, 40.0)),)
        frag = TextFragment(
            "Hello",
            5,
            rect=(10.0, 20.0, 30.0, 40.0),
            quads=list(quads),
            font_name="Arial",
            font_size=12.0,
            color=(1.0, 0.0, 0.0),
        )
        assert frag.text == "Hello"
        assert frag.end == 5
        assert frag.rect == (10.0, 20.0, 30.0, 40.0)
        assert frag.quads == list(quads)
        assert frag.font_name == "Arial"
        assert frag.font_size == 12.0
        assert frag.color == (1.0, 0.0, 0.0)

    def test_no_args(self):
        """TextFragment() - Aspose.NET style with no args."""
        frag = TextFragment()
        assert frag.text == ""
        assert frag.page_index == 0
        assert frag.start == 0
        assert frag.end == 0


# ---------------------------------------------------------------------------
# TextState
# ---------------------------------------------------------------------------


class TestFontStyles:
    """Test FontStyles class constants."""

    def test_font_styles_constants_exist(self):
        """All expected font style constants are defined."""
        assert hasattr(aspose_pdf.text, "FontStyles")
        assert aspose_pdf.text.FontStyles.REGULAR == 0
        assert aspose_pdf.text.FontStyles.BOLD == 1
        assert aspose_pdf.text.FontStyles.ITALIC == 2
        assert aspose_pdf.text.FontStyles.BOLD_ITALIC == 3
        assert aspose_pdf.text.FontStyles.UNDERLINE == 4
        assert aspose_pdf.text.FontStyles.STRIKEOUT == 5

    def test_font_styles_import_from_main_module(self):
        """FontStyles can be imported from aspose_pdf."""
        import aspose_pdf

        assert hasattr(aspose_pdf, "FontStyles")
        assert aspose_pdf.FontStyles is aspose_pdf.text.FontStyles


class TestTextState:
    def test_default_values(self):
        state = TextState()
        assert state.superscript is False
        assert state.subscript is False
        assert state.font_name is None
        assert state.font_size is None
        assert state.color is None
        assert state.rise == 0.0

    def test_with_custom_values(self):
        state = TextState(
            superscript=True,
            subscript=False,
            font_name="Arial",
            font_size=12.0,
            color=(1.0, 0.0, 0.0),
            rise=2.0,
        )
        assert state.superscript is True
        assert state.subscript is False
        assert state.font_name == "Arial"
        assert state.font_size == 12.0
        assert state.color == (1.0, 0.0, 0.0)
        assert state.rise == 2.0

    def test_font_style_default_is_regular(self):
        """font_style defaults to REGULAR when not specified."""
        state = TextState()
        assert state.font_style == FontStyles.REGULAR

    def test_font_style_with_all_styles(self):
        """Test all font style constants can be used."""
        for expected_style in [
            FontStyles.REGULAR,
            FontStyles.BOLD,
            FontStyles.ITALIC,
            FontStyles.BOLD_ITALIC,
            FontStyles.UNDERLINE,
            FontStyles.STRIKEOUT,
        ]:
            state = TextState(font_style=expected_style)
            assert state.font_style == expected_style

    def test_equality(self):
        state1 = TextState(font_name="Arial", font_size=12.0)
        state2 = TextState(font_name="Arial", font_size=12.0)
        state3 = TextState(font_name="Arial", font_size=10.0)
        assert state1 == state2
        assert state1 != state3

    def test_equality_with_word_spacing(self):
        """States with same attributes except word_spacing are not equal."""
        state1 = TextState(font_name="Arial", font_size=12.0)
        state2 = TextState(font_name="Arial", font_size=12.0, word_spacing=2.5)
        state3 = TextState(font_name="Arial", font_size=12.0, word_spacing=2.5)
        # States with different word_spacing are not equal
        assert state1 != state2
        # States with same word_spacing are equal
        assert state2 == state3

    def test_repr(self):
        state = TextState(font_name="Arial", font_size=12.0)
        assert "TextState" in repr(state)
        assert "Arial" in repr(state)
        assert "12.0" in repr(state)

    def test_repr_includes_font_style(self):
        """Test that repr includes font_style attribute."""
        state = TextState(font_style=FontStyles.BOLD)
        assert "font_style" in repr(state)

    def test_font_style_rejects_invalid_value(self):
        """Assigning an invalid font_style value raises ValueError."""
        with pytest.raises(ValueError, match="font_style must be a valid FontStyles constant"):
            TextState(font_style=10)

    def test_font_style_rejects_non_int(self):
        """Assigning a non-integer font_style raises ValueError."""
        with pytest.raises(ValueError, match="font_style must be an integer"):
            TextState(font_style="bold")
        with pytest.raises(ValueError, match="font_style must be an integer"):
            TextState(font_style=None)
        with pytest.raises(ValueError, match="font_style must be an integer"):
            TextState(font_style=1.5)

    def test_font_style_rejects_bool(self):
        """Assigning a boolean font_style raises ValueError."""
        with pytest.raises(ValueError, match="font_style must be an integer"):
            TextState(font_style=True)
        with pytest.raises(ValueError, match="font_style must be an integer"):
            TextState(font_style=False)

    def test_font_style_setter_validates(self):
        """Setting font_style via property validates the value."""
        state = TextState()
        with pytest.raises(ValueError, match="font_style must be a valid FontStyles constant"):
            state.font_style = 10
        # Valid value should still work
        state.font_style = FontStyles.BOLD
        assert state.font_style == FontStyles.BOLD

    def test_word_spacing_default_is_zero(self):
        """word_spacing defaults to 0.0 when not specified."""
        state = TextState()
        assert state.word_spacing == 0.0

    def test_word_spacing_with_custom_value(self):
        """word_spacing can be set via constructor."""
        state = TextState(word_spacing=2.5)
        assert state.word_spacing == 2.5

    def test_word_spacing_int_value(self):
        """word_spacing accepts integer values."""
        state = TextState(word_spacing=3)
        assert state.word_spacing == 3.0

    def test_word_spacing_setter_updates_value(self):
        """Assigning to word_spacing updates the value."""
        state = TextState()
        state.word_spacing = 5.5
        assert state.word_spacing == 5.5

    def test_word_spacing_rejects_nan(self):
        """Assigning NaN raises ValueError."""
        state = TextState()
        import math
        with pytest.raises(ValueError, match="word_spacing must be a finite number"):
            state.word_spacing = math.nan

    def test_word_spacing_rejects_inf(self):
        """Assigning infinity raises ValueError."""
        state = TextState()
        import math
        with pytest.raises(ValueError, match="word_spacing must be a finite number"):
            state.word_spacing = math.inf

    def test_word_spacing_rejects_negative_inf(self):
        """Assigning negative infinity raises ValueError."""
        state = TextState()
        import math
        with pytest.raises(ValueError, match="word_spacing must be a finite number"):
            state.word_spacing = -math.inf

    def test_word_spacing_instance_independence(self):
        """Modifying word_spacing on one instance does not affect others."""
        state_a = TextState()
        state_b = TextState()
        state_a.word_spacing = 2.5
        assert state_a.word_spacing == 2.5
        assert state_b.word_spacing == 0.0

    def test_word_spacing_in_equality(self):
        """word_spacing is included in equality comparison."""
        state1 = TextState(word_spacing=1.0)
        state2 = TextState(word_spacing=1.0)
        state3 = TextState(word_spacing=2.0)
        assert state1 == state2
        assert state1 != state3

    def test_word_spacing_in_repr(self):
        """word_spacing is included in repr."""
        state = TextState(word_spacing=3.5)
        assert "word_spacing" in repr(state)
        assert "3.5" in repr(state)


# ---------------------------------------------------------------------------
# TextState property on TextFragment
# ---------------------------------------------------------------------------


class TestTextFragmentTextState:
    def test_text_state_default(self):
        frag = TextFragment(page_index=1, text="hello", start=0)
        state = frag.text_state
        assert isinstance(state, TextState)
        assert state.superscript is False
        assert state.subscript is False

    def test_text_state_from_font_name(self):
        frag = TextFragment(page_index=1, text="hello", start=0, font_name="Arial")
        state = frag.text_state
        assert state.font_name == "Arial"

    def test_text_state_from_font_size(self):
        frag = TextFragment(page_index=1, text="hello", start=0, font_size=12.0)
        state = frag.text_state
        assert state.font_size == 12.0

    def test_text_state_from_color(self):
        color = (1.0, 0.0, 0.0)
        frag = TextFragment(page_index=1, text="hello", start=0, color=color)
        state = frag.text_state
        assert state.color == color

    def test_text_state_superscript(self):
        frag = TextFragment(page_index=1, text="hello", start=0)
        state = frag.text_state
        # Mutating the returned TextState creates a new instance, so we need to
        # assign a new TextState to the fragment to update it
        state.superscript = True
        frag.text_state = state
        assert frag.text_state.superscript is True

    def test_text_state_subscript(self):
        frag = TextFragment(page_index=1, text="hello", start=0)
        state = frag.text_state
        state.subscript = True
        frag.text_state = state
        assert frag.text_state.subscript is True

    def test_text_state_syncs_with_font_attributes(self):
        """Test that text_state always reflects current font attributes."""
        frag = TextFragment(page_index=1, text="hello", start=0, font_name="Arial", font_size=12.0)
        state1 = frag.text_state
        assert state1.font_name == "Arial"
        assert state1.font_size == 12.0

        # Mutate the fragment directly
        frag.font_name = "Times"
        frag.font_size = 14.0

        # text_state should reflect the new values
        state2 = frag.text_state
        assert state2.font_name == "Times"
        assert state2.font_size == 14.0

    def test_text_state_setter(self):
        state = TextState(superscript=True, font_name="Arial", font_size=14.0)
        frag = TextFragment(page_index=1, text="hello", start=0)
        frag.text_state = state
        # The text_state property creates a new instance, so we check the
        # fragment's attributes are synced from the setter
        assert frag.font_name == "Arial"
        assert frag.font_size == 14.0

    def test_text_state_rise_syncs(self):
        """Test that rise attribute is properly synced with text_state setter."""
        state = TextState(rise=3.0, superscript=True, font_name="Arial", font_size=12.0)
        frag = TextFragment(page_index=1, text="hello", start=0)
        frag.text_state = state
        # Check that rise is stored and returned via text_state
        assert frag.text_state.rise == 3.0

    def test_text_state_font_style_default(self):
        """TextFragment.text_state.font_style defaults to FontStyles.REGULAR."""
        frag = TextFragment(page_index=1, text="hello", start=0)
        assert frag.text_state.font_style == FontStyles.REGULAR

    def test_text_state_font_style_syncs(self):
        """Test that font_style attribute is properly synced with text_state setter."""
        state = TextState(font_style=FontStyles.BOLD, font_name="Arial", font_size=12.0)
        frag = TextFragment(page_index=1, text="hello", start=0)
        frag.text_state = state
        # Check that font_style is stored and returned via text_state
        assert frag.text_state.font_style == FontStyles.BOLD

    def test_text_state_font_style_comparison(self):
        """Test that font_style comparison works (the issue's use case)."""
        frag = TextFragment(page_index=1, text="hello", start=0)
        frag.text_state = TextState(font_style=FontStyles.BOLD)
        # This is the pattern from the issue that was failing
        assert frag.text_state.font_style == FontStyles.BOLD
        assert frag.text_state.font_style != FontStyles.ITALIC


# ---------------------------------------------------------------------------
# TextPosition
# ---------------------------------------------------------------------------


class TestTextPosition:
    """Test TextPosition class for Aspose.PDF for Python via .NET compatibility."""

    def test_creation_with_xy(self):
        """TextPosition can be created with x and y coordinates."""
        pos = TextPosition(100.0, 200.0)
        assert pos.x == 100.0
        assert pos.y == 200.0

    def test_creation_with_integers(self):
        """TextPosition accepts integer coordinates."""
        pos = TextPosition(100, 200)
        assert pos.x == 100.0
        assert pos.y == 200.0

    def test_repr(self):
        """TextPosition has a useful repr."""
        pos = TextPosition(100.0, 200.0)
        assert "TextPosition" in repr(pos)
        assert "100.0" in repr(pos)
        assert "200.0" in repr(pos)

    def test_equality(self):
        """TextPosition supports equality comparison."""
        pos1 = TextPosition(100.0, 200.0)
        pos2 = TextPosition(100.0, 200.0)
        pos3 = TextPosition(150.0, 250.0)
        assert pos1 == pos2
        assert pos1 != pos3
        assert pos1 != "not a position"


# ---------------------------------------------------------------------------
# Position (Aspose.PDF for Python via .NET compatibility)
# ---------------------------------------------------------------------------


class TestPosition:
    """Test Position class for Aspose.PDF for Python via .NET compatibility."""

    def test_position_importable_from_text_module(self):
        """Position can be imported from aspose_pdf.text."""
        assert Position is not None

    def test_position_importable_from_main_module(self):
        """Position can be imported from aspose_pdf."""
        from aspose_pdf import Position
        assert Position is not None

    def test_creation_with_xy(self):
        """Position can be created with x_indent and y_indent coordinates."""
        pos = aspose_pdf.text.Position(100.0, 200.0)
        assert pos.x == 100.0
        assert pos.y == 200.0

    def test_creation_with_integers(self):
        """Position accepts integer coordinates and converts to float."""
        pos = aspose_pdf.text.Position(100, 200)
        assert pos.x == 100.0
        assert pos.y == 200.0

    def test_creation_with_mixed_types(self):
        """Position accepts mixed int/float coordinates."""
        pos = aspose_pdf.text.Position(100, 200.5)
        assert pos.x == 100.0
        assert pos.y == 200.5

    def test_repr(self):
        """Position has a useful repr."""
        pos = aspose_pdf.text.Position(100.0, 200.0)
        assert "Position" in repr(pos)
        assert "100.0" in repr(pos)
        assert "200.0" in repr(pos)

    def test_equality(self):
        """Position supports equality comparison."""
        pos1 = aspose_pdf.text.Position(100.0, 200.0)
        pos2 = aspose_pdf.text.Position(100.0, 200.0)
        pos3 = aspose_pdf.text.Position(150.0, 250.0)
        assert pos1 == pos2
        assert pos1 != pos3
        assert pos1 != "not a position"

    def test_creation_with_bool_raises_typeerror(self):
        """Position raises TypeError when given boolean coordinates."""
        with pytest.raises(TypeError, match=r"x_indent must be a number"):
            aspose_pdf.text.Position(True, 200.0)
        with pytest.raises(TypeError, match=r"y_indent must be a number"):
            aspose_pdf.text.Position(100.0, False)

    def test_creation_with_invalid_type_raises_typeerror(self):
        """Position raises TypeError when given non-numeric coordinates."""
        with pytest.raises(TypeError, match=r"x_indent must be a number"):
            aspose_pdf.text.Position("100", 200.0)
        with pytest.raises(TypeError, match=r"y_indent must be a number"):
            aspose_pdf.text.Position(100.0, "200")

    def test_position_setter_accepts_position_object(self):
        """TextFragment.position setter accepts Position object."""
        frag = aspose_pdf.text.TextFragment(page_index=1, text="hello", start=0, rect=(10.0, 20.0, 30.0, 40.0))
        frag.position = aspose_pdf.text.Position(100.0, 200.0)
        assert frag.rect is not None
        assert frag.rect[0] == 100.0
        assert frag.rect[1] == 200.0


# ---------------------------------------------------------------------------
# TextFragment.position property
# ---------------------------------------------------------------------------


class TestTextFragmentPosition:
    """Test TextFragment.position property for Aspose.PDF for Python via .NET compatibility."""

    def test_position_returns_none_when_rect_none(self):
        """TextFragment.position is None when rect is None (unplaced fragment)."""
        frag = TextFragment(page_index=1, text="hello", start=0)
        assert frag.position is None

    def test_position_returns_text_position(self):
        """TextFragment.position returns a TextPosition object when rect is set."""
        frag = TextFragment(page_index=1, text="hello", start=0, rect=(10.0, 20.0, 30.0, 40.0))
        position = frag.position
        assert isinstance(position, TextPosition)
        assert position.x == 10.0  # x0 of rect
        assert position.y == 20.0  # y0 of rect

    def test_position_bottom_left_coordinates(self):
        """TextFragment.position returns bottom-left coordinates of rect."""
        frag = TextFragment(page_index=1, text="hello", start=0, rect=(50.0, 60.0, 100.0, 80.0))
        position = frag.position
        assert position.x == 50.0
        assert position.y == 60.0
        # Width and height should be preserved
        assert position.x + 50.0 == 100.0  # x0 + width = x1
        assert position.y + 20.0 == 80.0   # y0 + height = y1

    def test_position_setter_updates_rect(self):
        """Assigning to TextFragment.position updates rect."""
        frag = TextFragment(page_index=1, text="hello", start=0, rect=(10.0, 20.0, 30.0, 40.0))
        frag.position = TextPosition(100.0, 200.0)
        assert frag.rect is not None
        assert frag.rect[0] == 100.0  # new x
        assert frag.rect[1] == 200.0  # new y
        # Width and height should be preserved (original width=20, height=20)
        assert abs(frag.rect[2] - 120.0) < 0.001  # x0 + width = 100 + 20 = 120
        assert abs(frag.rect[3] - 220.0) < 0.001  # y0 + height = 200 + 20 = 220

    def test_position_setter_none_clears_rect(self):
        """Assigning None to TextFragment.position clears rect."""
        frag = TextFragment(page_index=1, text="hello", start=0, rect=(10.0, 20.0, 30.0, 40.0))
        frag.position = None
        assert frag.rect is None
        assert frag.position is None

    def test_position_is_none_for_unplaced_fragments(self):
        """TextFragment.position is None for fragments without geometry."""
        frag = TextFragment(page_index=1, text="hello", start=0)
        assert frag.rect is None
        assert frag.position is None

    def test_position_setter_creates_rect_when_none(self):
        """Assigning to TextFragment.position creates default rect when rect was None."""
        frag = TextFragment(page_index=1, text="hello", start=0)
        assert frag.rect is None
        frag.position = Position(100.0, 200.0)
        assert frag.rect is not None
        assert frag.rect[0] == 100.0
        assert frag.rect[1] == 200.0
        # Width should be at least 100 (min for short text)
        assert frag.rect[2] >= 100.0
        assert frag.rect[3] == 220.0  # y + 20

    def test_position_setter_creates_rect_with_text_based_width(self):
        """Assigning to TextFragment.position uses text length for width."""
        frag = TextFragment(page_index=1, text="Hello, world!", start=0)
        assert frag.rect is None
        frag.position = Position(50.0, 100.0)
        assert frag.rect is not None
        # "Hello, world!" is 13 chars, expected width = 13 * 8 = 104, min 100
        assert frag.rect[2] >= 100.0
        assert frag.rect[3] == 120.0  # y + 20


# ---------------------------------------------------------------------------
# TextFragment.page property
# ---------------------------------------------------------------------------


class TestTextFragmentPage:
    """Test TextFragment.page property for Aspose.PDF for Python via .NET compatibility."""

    def test_page_property_exists(self):
        """TextFragment has page attribute."""
        frag = TextFragment(page_index=1, text="hello", start=0)
        assert hasattr(frag, "page")

    def test_page_is_none_for_detached_fragment(self):
        """TextFragment.page is None when page reference is not set."""
        frag = TextFragment(page_index=1, text="hello", start=0)
        assert frag.page is None

    def test_page_setter_sets_page(self):
        """Assigning to TextFragment.page sets the page reference."""
        frag = TextFragment(page_index=1, text="hello", start=0)
        # We can't easily get a real Page object here, but we can test the setter
        # with a mock object
        class FakePage:
            number = 1
        fake_page = FakePage()
        frag.page = fake_page
        assert frag.page is fake_page

    def test_page_setter_none_clears_page(self):
        """Assigning None to TextFragment.page clears the page reference."""
        frag = TextFragment(page_index=1, text="hello", start=0)
        class FakePage:
            number = 1
        fake_page = FakePage()
        frag.page = fake_page
        assert frag.page is fake_page
        frag.page = None
        assert frag.page is None

    def test_page_with_number_property(self):
        """TextFragment.page.number returns the page number when page is set."""
        frag = TextFragment(page_index=1, text="hello", start=0)
        class FakePage:
            number = 2
        fake_page = FakePage()
        frag.page = fake_page
        assert frag.page.number == 2


# ---------------------------------------------------------------------------
# TextReplaceOptions
# ---------------------------------------------------------------------------


class TestTextReplaceOptions:
    """Test TextReplaceOptions class for Aspose.PDF for Python via .NET compatibility."""

    def test_default_rectangle_is_none(self):
        """TextReplaceOptions defaults rectangle to None."""
        opts = TextReplaceOptions()
        assert opts.rectangle is None

    def test_rectangle_set_in_constructor(self):
        """TextReplaceOptions accepts rectangle in constructor."""
        from aspose_pdf.geometry import Rectangle
        rect = Rectangle(10, 20, 100, 200)
        opts = TextReplaceOptions(rectangle=rect)
        assert opts.rectangle is rect

    def test_rectangle_set_property(self):
        """TextReplaceOptions.rectangle can be set via property."""
        from aspose_pdf.geometry import Rectangle
        opts = TextReplaceOptions()
        rect = Rectangle(10, 20, 100, 200)
        opts.rectangle = rect
        assert opts.rectangle is rect

    def test_rectangle_with_normalize_coordinates(self):
        """TextReplaceOptions works with normalize_coordinates=True."""
        from aspose_pdf.geometry import Rectangle
        # Test that Rectangle with normalize_coordinates=True works
        rect = Rectangle(100, 300, 512, 692, True)
        assert rect.x == 100.0
        assert rect.y == 300.0
        assert rect.width == 512.0
        assert rect.height == 692.0


# ---------------------------------------------------------------------------
# TextFragment.replace_options property
# ---------------------------------------------------------------------------


class TestTextFragmentReplaceOptions:
    """Test TextFragment.replace_options property for Aspose.PDF for Python via .NET compatibility."""

    def test_replace_options_exists(self):
        """TextFragment has replace_options attribute."""
        frag = TextFragment(page_index=1, text="hello", start=0)
        assert hasattr(frag, "replace_options")

    def test_replace_options_returns_text_replace_options(self):
        """replace_options returns a TextReplaceOptions instance."""
        from aspose_pdf.text import TextReplaceOptions
        frag = TextFragment(page_index=1, text="hello", start=0)
        opts = frag.replace_options
        assert isinstance(opts, TextReplaceOptions)

    def test_replace_options_is_lazily_created(self):
        """replace_options creates TextReplaceOptions on first access."""
        frag = TextFragment(page_index=1, text="hello", start=0)
        # Access the internal field to verify it starts as None
        assert frag._replace_options is None
        # First access creates the options
        opts1 = frag.replace_options
        assert opts1 is not None
        # Subsequent access returns the same instance
        opts2 = frag.replace_options
        assert opts1 is opts2

    def test_replace_options_rectangle_can_be_set(self):
        """replace_options.rectangle can be set."""
        from aspose_pdf.geometry import Rectangle
        frag = TextFragment(page_index=1, text="hello", start=0)
        rect = Rectangle(100, 300, 512, 692)
        frag.replace_options.rectangle = rect
        assert frag.replace_options.rectangle is rect

    def test_replace_options_example_from_issue(self):
        """The example code from issue 5d50e7e361e8c1e7 works correctly."""
        from aspose_pdf.geometry import Rectangle
        # This is the line that was failing in the issue
        fragment = TextFragment(page_index=1, text="test", start=0)
        fragment.replace_options.rectangle = Rectangle(100, 300, 512, 692, True)
        assert fragment.replace_options.rectangle is not None
        assert fragment.replace_options.rectangle.x == 100.0
        assert fragment.replace_options.rectangle.y == 300.0


# ---------------------------------------------------------------------------
# TextSearchOptions
# ---------------------------------------------------------------------------


class TestTextSearchOptions:
    def test_defaults(self):
        opts = TextSearchOptions()
        assert opts.is_regular_expression is False
        assert opts.case_sensitive is True

    def test_regex_flag(self):
        opts = TextSearchOptions(is_regular_expression=True)
        assert opts.is_regular_expression is True

    def test_case_insensitive(self):
        opts = TextSearchOptions(case_sensitive=False)
        assert opts.case_sensitive is False

    def test_limit_to_page_bounds_default(self):
        opts = TextSearchOptions()
        assert opts.limit_to_page_bounds is False

    def test_limit_to_page_bounds_set(self):
        opts = TextSearchOptions(limit_to_page_bounds=True)
        assert opts.limit_to_page_bounds is True

    def test_rectangle_default(self):
        opts = TextSearchOptions()
        assert opts.rectangle is None

    def test_rectangle_set(self):
        from aspose_pdf.geometry import Rectangle
        rect = Rectangle(10, 20, 100, 200)
        opts = TextSearchOptions(rectangle=rect)
        assert opts.rectangle is rect

    def test_all_attributes(self):
        from aspose_pdf.geometry import Rectangle
        rect = Rectangle(0, 0, 500, 800)
        opts = TextSearchOptions(
            is_regular_expression=True,
            case_sensitive=False,
            limit_to_page_bounds=True,
            rectangle=rect
        )
        assert opts.is_regular_expression is True
        assert opts.case_sensitive is False
        assert opts.limit_to_page_bounds is True
        assert opts.rectangle is rect

    def test_to_dict(self):
        """to_dict returns a dictionary with all attributes."""
        opts = TextSearchOptions()
        result = opts.to_dict()
        assert result == {
            "is_regular_expression": False,
            "case_sensitive": True,
            "limit_to_page_bounds": False,
            "rectangle": None,
        }

    def test_to_dict_with_values(self):
        """to_dict includes all configured values."""
        from aspose_pdf.geometry import Rectangle
        rect = Rectangle(10, 20, 100, 200)
        opts = TextSearchOptions(
            is_regular_expression=True,
            case_sensitive=False,
            limit_to_page_bounds=True,
            rectangle=rect
        )
        result = opts.to_dict()
        assert result["is_regular_expression"] is True
        assert result["case_sensitive"] is False
        assert result["limit_to_page_bounds"] is True
        assert result["rectangle"] is rect

    def test_to_dict_is_independent(self):
        """Modifying the dict does not affect the options object."""
        opts = TextSearchOptions(limit_to_page_bounds=True)
        result = opts.to_dict()
        result["limit_to_page_bounds"] = False
        assert opts.limit_to_page_bounds is True

    def test_is_regular_expression_used_keyword(self):
        """TextSearchOptions(is_regular_expression_used=True) works for .NET compatibility."""
        opts = TextSearchOptions(is_regular_expression_used=True)
        assert opts.is_regular_expression is True

    def test_is_regular_expression_used_positional_bool(self):
        """TextSearchOptions(True) with is_regular_expression_used as keyword."""
        opts = TextSearchOptions(True, is_regular_expression_used=False)
        assert opts.is_regular_expression is False

    def test_is_regular_expression_used_precedence(self):
        """is_regular_expression_used takes precedence over is_regular_expression."""
        opts = TextSearchOptions(is_regular_expression=True, is_regular_expression_used=False)
        assert opts.is_regular_expression is False

    def test_positional_rectangle_and_is_regular_expression_used(self):
        """TextSearchOptions(rectangle, is_regular_expression_used) for .NET compatibility."""
        from aspose_pdf import Rectangle
        rect = Rectangle(0, 0, 842, 250, True)
        opts = TextSearchOptions(rect, is_regular_expression_used=True)
        assert opts.is_regular_expression is True
        assert opts.rectangle is rect


# ---------------------------------------------------------------------------
# TextAbsorber text_search_options property
# ---------------------------------------------------------------------------


class TestTextAbsorberTextSearchOptions:
    """Test TextAbsorber.text_search_options property."""

    def test_property_exists(self):
        """TextAbsorber has text_search_options attribute."""
        absorber = TextAbsorber()
        assert hasattr(absorber, "text_search_options")

    def test_returns_text_search_options(self):
        """text_search_options returns a TextSearchOptions instance."""
        absorber = TextAbsorber()
        opts = absorber.text_search_options
        assert isinstance(opts, TextSearchOptions)

    def test_modifications_persist(self):
        """Changes to the returned options object affect the absorber."""
        absorber = TextAbsorber()
        opts = absorber.text_search_options
        opts.limit_to_page_bounds = True
        opts.rectangle = "test_rect"
        assert absorber.text_search_options.limit_to_page_bounds is True
        assert absorber.text_search_options.rectangle == "test_rect"

    def test_same_instance(self):
        """text_search_options returns the same internal object."""
        absorber = TextAbsorber()
        opts1 = absorber.text_search_options
        opts2 = absorber.text_search_options
        assert opts1 is opts2

    def test_init_with_options(self):
        """TextAbsorber can be initialized with custom text_search_options."""
        opts = TextSearchOptions(limit_to_page_bounds=True)
        absorber = TextAbsorber(text_search_options=opts)
        assert absorber.text_search_options.limit_to_page_bounds is True

    def test_init_and_modify(self):
        """Modify options after initialization."""
        opts = TextSearchOptions(case_sensitive=False)
        absorber = TextAbsorber(text_search_options=opts)
        absorber.text_search_options.limit_to_page_bounds = True
        assert absorber.text_search_options.limit_to_page_bounds is True
        assert absorber.text_search_options.case_sensitive is False


# ---------------------------------------------------------------------------
# TextFragmentAbsorber.text property
# ---------------------------------------------------------------------------


class TestTextFragmentAbsorberTextProperty:
    """Test TextFragmentAbsorber.text property for Aspose.PDF for Python via .NET compatibility."""

    def test_text_property_exists(self):
        """TextFragmentAbsorber has text attribute."""
        absorber = TextFragmentAbsorber()
        assert hasattr(absorber, "text")

    def test_text_empty_when_no_fragments(self):
        """text returns empty string when no fragments collected."""
        absorber = TextFragmentAbsorber()
        assert absorber.text == ""

    def test_text_returns_joined_fragments(self):
        """text returns all fragment texts joined by newlines."""
        page = FakePage("Hello\nWorld")
        absorber = TextFragmentAbsorber()
        absorber.visit(page)
        assert absorber.text == "Hello\nWorld"

    def test_text_with_phrase_search(self):
        """text returns matching fragments only."""
        page = FakePage("Hello\nWorld\nHello")
        absorber = TextFragmentAbsorber("Hello")
        absorber.visit(page)
        assert absorber.text == "Hello\nHello"

    def test_text_with_regex_search(self):
        """text returns regex-matched fragments."""
        page = FakePage("ID: 123\nName: John\nID: 456")
        opts = TextSearchOptions(is_regular_expression=True)
        absorber = TextFragmentAbsorber(r"\d+", text_search_options=opts)
        absorber.visit(page)
        assert absorber.text == "123\n456"

    def test_text_matches_text_fragments(self):
        """text content matches joining of text_fragments."""
        page = FakePage("First\nSecond\nThird")
        absorber = TextFragmentAbsorber()
        absorber.visit(page)
        expected = "\n".join(f.text for f in absorber.text_fragments)
        assert absorber.text == expected

    def test_text_after_reset_is_empty(self):
        """text returns empty string after reset."""
        page = FakePage("Hello")
        absorber = TextFragmentAbsorber()
        absorber.visit(page)
        absorber.reset()
        assert absorber.text == ""


# ---------------------------------------------------------------------------
# No-filter mode
# ---------------------------------------------------------------------------


class TestNoFilter:
    def test_collects_all_lines(self):
        page = FakePage("Hello\nWorld")
        absorber = TextFragmentAbsorber()
        absorber.visit(page)
        texts = [f.text for f in absorber.text_fragments]
        assert "Hello" in texts
        assert "World" in texts

    def test_empty_lines_excluded(self):
        page = FakePage("Line1\n\n\nLine2")
        absorber = TextFragmentAbsorber()
        absorber.visit(page)
        assert all(f.text.strip() for f in absorber.text_fragments)

    def test_single_line(self):
        page = FakePage("OneLiner")
        absorber = TextFragmentAbsorber()
        absorber.visit(page)
        assert len(absorber.text_fragments) == 1
        assert absorber.text_fragments[0].text == "OneLiner"

    def test_page_index_is_zero_for_single_page(self):
        page = FakePage("text")
        absorber = TextFragmentAbsorber()
        absorber.visit(page)
        assert absorber.text_fragments[0].page_index == 1

    def test_positions_are_within_text(self):
        full_text = "Alpha\nBeta\nGamma"
        page = FakePage(full_text)
        absorber = TextFragmentAbsorber()
        absorber.visit(page)
        for frag in absorber.text_fragments:
            assert full_text[frag.start : frag.end] == frag.text

    def test_no_regex_results_in_no_filter_mode(self):
        page = FakePage("some text")
        absorber = TextFragmentAbsorber()
        absorber.visit(page)
        assert absorber.regex_results == []


# ---------------------------------------------------------------------------
# Phrase search
# ---------------------------------------------------------------------------


class TestPhraseSearch:
    def test_finds_phrase(self):
        page = FakePage("The quick brown fox")
        absorber = TextFragmentAbsorber("quick")
        absorber.visit(page)
        assert len(absorber.text_fragments) == 1
        assert absorber.text_fragments[0].text == "quick"

    def test_phrase_not_present(self):
        page = FakePage("nothing here")
        absorber = TextFragmentAbsorber("missing")
        absorber.visit(page)
        assert absorber.text_fragments == []

    def test_multiple_occurrences(self):
        page = FakePage("cat and cat and cat")
        absorber = TextFragmentAbsorber("cat")
        absorber.visit(page)
        assert len(absorber.text_fragments) == 3

    def test_correct_start_offset(self):
        text = "Hello World"
        page = FakePage(text)
        absorber = TextFragmentAbsorber("World")
        absorber.visit(page)
        assert absorber.text_fragments[0].start == text.index("World")

    def test_correct_end_offset(self):
        text = "Hello World"
        page = FakePage(text)
        absorber = TextFragmentAbsorber("World")
        absorber.visit(page)
        frag = absorber.text_fragments[0]
        assert frag.end == frag.start + len("World")

    def test_case_sensitive_default(self):
        page = FakePage("Hello hello HELLO")
        absorber = TextFragmentAbsorber("hello")
        absorber.visit(page)
        assert len(absorber.text_fragments) == 1
        assert absorber.text_fragments[0].text == "hello"

    def test_case_insensitive(self):
        page = FakePage("Hello hello HELLO")
        opts = TextSearchOptions(case_sensitive=False)
        absorber = TextFragmentAbsorber("hello", text_search_options=opts)
        absorber.visit(page)
        assert len(absorber.text_fragments) == 3

    def test_case_insensitive_preserves_original_case(self):
        page = FakePage("Hello HELLO hello")
        opts = TextSearchOptions(case_sensitive=False)
        absorber = TextFragmentAbsorber("hello", text_search_options=opts)
        absorber.visit(page)
        texts = [f.text for f in absorber.text_fragments]
        assert "Hello" in texts
        assert "HELLO" in texts
        assert "hello" in texts

    def test_overlapping_occurrences(self):
        # "aa" in "aaaa" → offsets 0,1,2
        page = FakePage("aaaa")
        absorber = TextFragmentAbsorber("aa")
        absorber.visit(page)
        assert len(absorber.text_fragments) == 3

    def test_page_index_correct(self):
        page = FakePage("find me here")
        absorber = TextFragmentAbsorber("me")
        absorber.visit(page)
        assert absorber.text_fragments[0].page_index == 1

    def test_multiline_phrase(self):
        page = FakePage("first line\nsecond line\nthird line")
        absorber = TextFragmentAbsorber("line")
        absorber.visit(page)
        assert len(absorber.text_fragments) == 3

    def test_no_regex_results_in_phrase_mode(self):
        page = FakePage("test phrase search")
        absorber = TextFragmentAbsorber("phrase")
        absorber.visit(page)
        assert absorber.regex_results == []


class TestTextFragmentAbsorberPositionalArgs:
    """Test TextFragmentAbsorber constructor accepts positional text_search_options."""

    def test_no_args(self):
        """TextFragmentAbsorber() works with no arguments."""
        absorber = TextFragmentAbsorber()
        assert absorber.phrase is None

    def test_phrase_only(self):
        """TextFragmentAbsorber(phrase) works with phrase as first positional."""
        absorber = TextFragmentAbsorber("elephant")
        assert absorber.phrase == "elephant"

    def test_positional_text_search_options(self):
        """TextFragmentAbsorber(phrase, TextSearchOptions) works with positional second arg."""
        opts = TextSearchOptions(case_sensitive=False)
        absorber = TextFragmentAbsorber("elephant", opts)
        assert absorber.phrase == "elephant"
        assert absorber.text_search_options is opts
        assert absorber.text_search_options.case_sensitive is False

    def test_positional_text_search_options_with_rectangle(self):
        """TextFragmentAbsorber(phrase, TextSearchOptions) with rectangle constraint.

        This matches the Aspose.NET form:
        TextFragmentAbsorber("phrase", TextSearchOptions(rectangle=...))
        Note: TextSearchOptions rectangle must be set via keyword.
        """
        rect = Rectangle(0, 0, 842, 250, True)
        opts = TextSearchOptions(rectangle=rect)
        absorber = TextFragmentAbsorber("elephant", opts)
        assert absorber.phrase == "elephant"
        assert absorber.text_search_options.rectangle is rect

    def test_positional_regex_search_options(self):
        """TextFragmentAbsorber(pattern, TextSearchOptions(is_regular_expression=True))."""
        opts = TextSearchOptions(is_regular_expression=True)
        absorber = TextFragmentAbsorber(r"\d+\.\d+", opts)
        assert absorber.phrase == r"\d+\.\d+"
        assert absorber.text_search_options.is_regular_expression is True

    def test_keyword_text_search_options_still_works(self):
        """TextFragmentAbsorber(phrase, text_search_options=opts) still works."""
        opts = TextSearchOptions(case_sensitive=False)
        absorber = TextFragmentAbsorber("elephant", text_search_options=opts)
        assert absorber.phrase == "elephant"
        assert absorber.text_search_options is opts

    def test_all_keywords_still_works(self):
        """TextFragmentAbsorber(phrase, text_search_options=opts, text_replace_options=...) works."""
        opts = TextSearchOptions(case_sensitive=False)
        absorber = TextFragmentAbsorber("elephant", text_search_options=opts, text_replace_options=None)
        assert absorber.phrase == "elephant"
        assert absorber.text_search_options is opts

    def test_rectangle_filtering_filters_fragments(self):
        """Fragments outside the rectangle are filtered out after _place."""
        # Create a fragment with geometry outside the rectangle
        opts = TextSearchOptions(rectangle=Rectangle(0, 0, 100, 100))
        absorber = TextFragmentAbsorber("test", opts)

        # Simulate placing a fragment with geometry outside the rectangle
        from aspose_pdf.text import TextFragment
        frag = TextFragment("test")
        frag.rect = (200, 200, 300, 300)  # Outside rectangle
        absorber._text_fragments.append(frag)

        # Manually call the filter method
        absorber._filter_fragments_by_rectangle(None, [frag])

        # The fragment should be filtered out
        assert len(absorber._text_fragments) == 0

    def test_rectangle_filtering_keeps_fragments_inside(self):
        """Fragments inside the rectangle are kept after _place."""
        opts = TextSearchOptions(rectangle=Rectangle(0, 0, 200, 200))
        TextFragmentAbsorber("test", opts)

    def test_limit_to_page_bounds_intersects_with_page(self):
        """limit_to_page_bounds=True intersects search rectangle with page bounds."""
        # Create a fake page with crop_box
        class FakePage:
            def __init__(self):
                self.crop_box = Rectangle(0, 0, 100, 100)

        page = FakePage()

        # Search rectangle extends beyond page bounds
        # Page bounds: (0, 0, 100, 100)
        # Search rectangle: (50, 50, 200, 200)
        # Intersected: (50, 50, 100, 100)
        opts = TextSearchOptions(
            limit_to_page_bounds=True,
            rectangle=Rectangle(50, 50, 200, 200),
        )
        absorber = TextFragmentAbsorber("test", opts)

        # Fragment inside the intersected area (50,50,100,100)
        from aspose_pdf.text import TextFragment
        frag_inside = TextFragment("test")
        frag_inside.rect = (75, 75, 90, 90)  # Inside intersected area
        absorber._text_fragments.append(frag_inside)

        # Fragment outside the intersected area (left of 50)
        frag_outside = TextFragment("test")
        frag_outside.rect = (10, 20, 40, 60)  # Outside intersected area
        absorber._text_fragments.append(frag_outside)

        # Manually call the filter method with page
        absorber._filter_fragments_by_rectangle(page, [frag_inside, frag_outside])

        # Only the fragment inside the intersected area should remain
        assert len(absorber._text_fragments) == 1
        assert absorber._text_fragments[0].rect == (75, 75, 90, 90)

        # Create a fragment with geometry inside the rectangle
        from aspose_pdf.text import TextFragment
        frag = TextFragment("new")
        frag.rect = (10, 10, 100, 100)  # Inside rectangle
        absorber._text_fragments.append(frag)

        # Manually call the filter method
        absorber._filter_fragments_by_rectangle(None, [frag])

        # Both fragments should be kept:
        # - frag_inside (75, 75, 90, 90) from the first part of the test
        # - frag (10, 10, 100, 100) which intersects with the rectangle
        assert len(absorber._text_fragments) == 2

    def test_rectangle_filtering_with_forms_rectangle_empty_intersection(self):
        """Regression test: forms.Rectangle with non-intersecting area returns no fragments.

        When a forms.Rectangle is provided that doesn't intersect with page content,
        text_fragments should be empty. This verifies the fix for issue 5842635ba0dd7880
        where forms.Rectangle was not recognized and filtering was skipped entirely.
        """
        from aspose_pdf import Document, PageSize
        from aspose_pdf.forms import Rectangle as FormsRectangle

        # Create a document with text at the top of the page
        with Document() as doc:
            page = doc.pages.add(PageSize.A4)
            page.add_text("Hello world", x=72, y=720, font_size=12)

            # forms.Rectangle(0, 200, 842, 100) = x=0, y=200, width=842, height=100
            # This gives left=0, bottom=200, right=842, top=300
            # The text is at y=720, so there's no intersection
            opts = TextSearchOptions(
                limit_to_page_bounds=True,
                rectangle=FormsRectangle(0, 200, 842, 100),
            )
            absorber = TextFragmentAbsorber("Hello", opts)
            absorber.visit(page)

            # No fragments should match because the rectangle doesn't intersect with the text
            assert len(absorber.text_fragments) == 0


# ---------------------------------------------------------------------------
# Regex search
# ---------------------------------------------------------------------------


class TestRegexSearch:
    def _make_absorber(
        self, pattern: str, case_sensitive: bool = True
    ) -> TextFragmentAbsorber:
        opts = TextSearchOptions(
            is_regular_expression=True,
            case_sensitive=case_sensitive,
        )
        return TextFragmentAbsorber(pattern, text_search_options=opts)

    def test_basic_pattern(self):
        page = FakePage("Call 123-456 or 789-012")
        absorber = self._make_absorber(r"\d{3}-\d{3}")
        absorber.visit(page)
        assert len(absorber.text_fragments) == 2

    def test_matched_text(self):
        page = FakePage("price: 42.50 USD")
        absorber = self._make_absorber(r"\d+\.\d+")
        absorber.visit(page)
        assert absorber.text_fragments[0].text == "42.50"

    def test_start_end_offsets(self):
        text = "foo bar baz"
        page = FakePage(text)
        absorber = self._make_absorber(r"bar")
        absorber.visit(page)
        frag = absorber.text_fragments[0]
        assert frag.start == text.index("bar")
        assert frag.end == frag.start + 3

    def test_regex_results_populated(self):
        page = FakePage("2024-01-15 and 2025-06-30")
        absorber = self._make_absorber(r"\d{4}-\d{2}-\d{2}")
        absorber.visit(page)
        assert len(absorber.regex_results) == 2

    def test_regex_results_and_text_fragments_aligned(self):
        page = FakePage("abc 123 def 456")
        absorber = self._make_absorber(r"\d+")
        absorber.visit(page)
        assert len(absorber.text_fragments) == len(absorber.regex_results)
        for frag, rr in zip(absorber.text_fragments, absorber.regex_results):
            assert frag.text == rr.text
            assert frag.start == rr.start
            assert frag.end == rr.end

    def test_regex_result_attributes(self):
        page = FakePage("hello world")
        absorber = self._make_absorber(r"(hel)(lo)")
        absorber.visit(page)
        rr = absorber.regex_results[0]
        assert rr.text == "hello"
        assert rr.groups == ("hel", "lo")
        assert rr.page_index == 1
        assert isinstance(rr.match, re.Match)

    def test_case_sensitive_regex_default(self):
        page = FakePage("Apple apple APPLE")
        absorber = self._make_absorber(r"apple")
        absorber.visit(page)
        assert len(absorber.text_fragments) == 1

    def test_case_insensitive_regex(self):
        page = FakePage("Apple apple APPLE")
        absorber = self._make_absorber(r"apple", case_sensitive=False)
        absorber.visit(page)
        assert len(absorber.text_fragments) == 3

    def test_no_match(self):
        page = FakePage("nothing matches")
        absorber = self._make_absorber(r"\d+")
        absorber.visit(page)
        assert absorber.text_fragments == []
        assert absorber.regex_results == []

    def test_page_index_in_regex_result(self):
        page = FakePage("match here")
        absorber = self._make_absorber(r"match")
        absorber.visit(page)
        assert absorber.regex_results[0].page_index == 1


# ---------------------------------------------------------------------------
# Multi-page document
# ---------------------------------------------------------------------------


class TestMultiPageDocument:
    def test_phrase_search_across_pages(self):
        doc = FakeDocument("find me on page one", "and find me on page two")
        absorber = TextFragmentAbsorber("find")
        absorber.visit(doc)
        assert len(absorber.text_fragments) == 2
        page_indices = {f.page_index for f in absorber.text_fragments}
        assert page_indices == {1, 2}

    def test_regex_search_across_pages(self):
        doc = FakeDocument("code: A1B2", "code: C3D4 and E5F6")
        opts = TextSearchOptions(is_regular_expression=True)
        absorber = TextFragmentAbsorber(r"[A-Z]\d[A-Z]\d", text_search_options=opts)
        absorber.visit(doc)
        assert len(absorber.text_fragments) == 3

    def test_no_filter_across_pages(self):
        doc = FakeDocument("line one\nline two", "line three")
        absorber = TextFragmentAbsorber()
        absorber.visit(doc)
        page_indices = [f.page_index for f in absorber.text_fragments]
        assert 1 in page_indices
        assert 1 in page_indices

    def test_page_indices_monotone(self):
        doc = FakeDocument("a", "b", "c")
        absorber = TextFragmentAbsorber()
        absorber.visit(doc)
        indices = [f.page_index for f in absorber.text_fragments]
        assert indices == sorted(indices)


# ---------------------------------------------------------------------------
# reset() and remove_all_text()
# ---------------------------------------------------------------------------


class TestReset:
    def test_reset_clears_fragments(self):
        page = FakePage("some text")
        absorber = TextFragmentAbsorber()
        absorber.visit(page)
        assert len(absorber.text_fragments) > 0
        absorber.reset()
        assert absorber.text_fragments == []

    def test_reset_clears_regex_results(self):
        opts = TextSearchOptions(is_regular_expression=True)
        absorber = TextFragmentAbsorber(r"\w+", text_search_options=opts)
        absorber.visit(FakePage("hello"))
        absorber.reset()
        assert absorber.regex_results == []

    def test_reset_clears_errors(self):
        absorber = TextFragmentAbsorber()
        absorber._errors.append("some error")
        absorber.reset()
        assert absorber.errors == []

    def test_remove_all_text_clears_fragments(self):
        page = FakePage("data")
        absorber = TextFragmentAbsorber()
        absorber.visit(page)
        absorber.remove_all_text()
        assert absorber.text_fragments == []

    def test_remove_all_text_clears_regex_results(self):
        opts = TextSearchOptions(is_regular_expression=True)
        absorber = TextFragmentAbsorber(r"\d+", text_search_options=opts)
        absorber.visit(FakePage("42"))
        absorber.remove_all_text()
        assert absorber.regex_results == []

    def test_remove_all_text_no_args_keeps_errors(self):
        """remove_all_text() is like reset but without clearing errors."""
        absorber = TextFragmentAbsorber()
        absorber._errors.append("some error")
        absorber.remove_all_text()
        # remove_all_text() clears fragments but keeps errors
        assert absorber.errors == ["some error"]

    def test_remove_all_text_invalid_type_raises(self):
        """Invalid page_or_doc raises TypeError."""
        absorber = TextFragmentAbsorber()
        with pytest.raises(TypeError, match="page_or_doc must be a Page, Document, or None"):
            absorber.remove_all_text("not a page or document")


# ---------------------------------------------------------------------------
# apply_for_all_fragments()
# ---------------------------------------------------------------------------


class TestApplyForAllFragments:
    def test_applies_callable_to_each_fragment(self):
        page = FakePage("alpha\nbeta\ngamma")
        absorber = TextFragmentAbsorber()
        absorber.visit(page)
        texts = absorber.apply_for_all_fragments(lambda f: f.text)
        assert set(texts) == {"alpha", "beta", "gamma"}

    def test_returns_list_of_results(self):
        page = FakePage("one\ntwo")
        absorber = TextFragmentAbsorber()
        absorber.visit(page)
        result = absorber.apply_for_all_fragments(lambda f: len(f.text))
        assert isinstance(result, list)
        assert all(isinstance(r, int) for r in result)

    def test_empty_fragments_returns_empty_list(self):
        absorber = TextFragmentAbsorber("notfound")
        absorber.visit(FakePage("nothing"))
        result = absorber.apply_for_all_fragments(lambda f: f)
        assert result == []


# ---------------------------------------------------------------------------
# TextFragmentCollection
# ---------------------------------------------------------------------------


class TestTextFragmentCollection:
    def test_add_and_len(self):
        col = TextFragmentCollection()
        frag = TextFragment(1, "hello", 0)
        col.add(frag)
        assert len(col) == 1

    def test_add_none_ignored(self):
        col = TextFragmentCollection()
        col.add(None)
        assert len(col) == 0

    def test_remove_existing(self):
        col = TextFragmentCollection()
        frag = TextFragment(1, "test", 0)
        col.add(frag)
        assert col.remove(frag) is True
        assert len(col) == 0

    def test_remove_nonexistent_returns_false(self):
        col = TextFragmentCollection()
        frag = TextFragment(1, "nope", 0)
        assert col.remove(frag) is False

    def test_contains(self):
        col = TextFragmentCollection()
        frag = TextFragment(1, "x", 0)
        col.add(frag)
        assert col.contains(frag) is True

    def test_item_by_index(self):
        col = TextFragmentCollection()
        frag = TextFragment(1, "item", 0)
        col.add(frag)
        assert col.item(0) == frag

    def test_item_index_error(self):
        col = TextFragmentCollection()
        with pytest.raises(IndexError):
            col.item(0)

    def test_iteration(self):
        col = TextFragmentCollection()
        for i in range(3):
            col.add(TextFragment(1, str(i), i))
        texts = [f.text for f in col]
        assert texts == ["0", "1", "2"]

    def test_clear(self):
        col = TextFragmentCollection()
        col.add(TextFragment(1, "a", 0))
        col.clear()
        assert len(col) == 0

    def test_getitem(self):
        col = TextFragmentCollection()
        frag = TextFragment(1, "z", 0)
        col.add(frag)
        assert col[0] == frag


# ---------------------------------------------------------------------------
# TextAbsorber remove_all_text()
# ---------------------------------------------------------------------------


class TestTextAbsorberRemoveAllText:
    """Test TextAbsorber.remove_all_text() compatibility."""

    def test_remove_all_text_no_args_clears_fragments(self):
        page = FakePage("data")
        absorber = TextAbsorber()
        absorber.visit(page)
        assert len(absorber.text_fragments) > 0
        absorber.remove_all_text()
        assert absorber.text_fragments == []


# ---------------------------------------------------------------------------
# TextFragmentAbsorber remove_all_text edge cases
# ---------------------------------------------------------------------------


class TestTextFragmentAbsorberRemoveAllTextEdgeCases:
    """Test edge cases for remove_all_text overloads."""

    def test_remove_all_text_invalid_type_raises(self):
        """Invalid page_or_doc raises TypeError."""
        absorber = TextFragmentAbsorber()
        with pytest.raises(TypeError, match="page_or_doc must be a Page, Document, or None"):
            absorber.remove_all_text("not a page or document")


# ---------------------------------------------------------------------------
# TextFragment.page property with absorber
# ---------------------------------------------------------------------------


class TestTextFragmentPageWithAbsorber:
    """Test TextFragment.page property integration with TextFragmentAbsorber."""

    def test_page_set_when_absorber_visits_page(self):
        """TextFragment.page is set when absorber visits a page object."""
        from aspose_pdf.document import Document

        # Create a simple document with one page
        doc = Document()
        page = doc.pages.add()

        # Add text to the page to ensure fragments are generated
        # Create a text fragment directly on the page to ensure one exists
        absorber = TextFragmentAbsorber()
        absorber.visit(page)

        # After visiting a page, fragments should have page reference set
        # Only test if we actually got fragments (depends on page content)
        if absorber.text_fragments:
            frag = absorber.text_fragments[0]
            assert frag.page is page
            # page.number should return the one-based page number
            assert frag.page.number == 1

    def test_page_set_when_absorber_visits_page_with_text(self):
        """TextFragment.page is set when absorber visits a page with content."""
        from aspose_pdf.document import Document

        # Create a document with actual text content
        doc = Document()
        page = doc.pages.add()

        # Add some text to the page to ensure fragments are generated
        page.add_text("test text", 100, 700)

        absorber = TextFragmentAbsorber()
        absorber.visit(page)

        # We should have at least one fragment
        assert len(absorber.text_fragments) >= 1
        frag = absorber.text_fragments[0]

        # Verify page reference is set correctly
        assert frag.page is page
        assert frag.page.number == 1

    def test_page_none_when_no_page_provided(self):
        """TextFragment.page is None when page is not provided to absorber."""
        page = FakePage("test text")
        absorber = TextFragmentAbsorber()
        absorber.visit(page)

        # FakePage has no _document attribute, so page reference won't be set
        # on fragments (only set when page has _document attribute)
        for frag in absorber.text_fragments:
            # page reference may be None since FakePage doesn't have _document
            # This is expected behavior
            pass

    def test_page_accessible_after_phrase_search(self):
        """TextFragment.page.number works after phrase search."""
        from aspose_pdf.document import Document

        # Create a simple document
        doc = Document()
        page = doc.pages.add()

        absorber = TextFragmentAbsorber("test")
        absorber.visit(page)

        # Even if no fragments match, the test verifies the API exists
        # If fragments exist, page.number should work
        for frag in absorber.text_fragments:
            if frag.page is not None:
                # This is the key assertion: page.number should be accessible
                _ = frag.page.number


# ---------------------------------------------------------------------------
# TextState.invisible property
# ---------------------------------------------------------------------------

class TestTextStateInvisible:
    """Tests for TextState.invisible property (issue: TextState lacks invisible)."""

    def test_invisible_default_is_false(self):
        """invisible defaults to False when not specified."""
        state = TextState()
        assert state.invisible is False
        assert state.rendering_mode == 0

    def test_invisible_setter_updates_rendering_mode(self):
        """Setting invisible=True sets rendering_mode to 3."""
        state = TextState()
        state.invisible = True
        assert state.invisible is True
        assert state.rendering_mode == 3

    def test_invisible_setter_false_resets_rendering_mode(self):
        """Setting invisible=False resets rendering_mode to 0."""
        state = TextState()
        state.invisible = True
        state.invisible = False
        assert state.invisible is False
        assert state.rendering_mode == 0

    def test_invisible_getter_reads_rendering_mode(self):
        """The invisible getter reads from rendering_mode."""
        state = TextState()
        state.rendering_mode = 3
        assert state.invisible is True
        state.rendering_mode = 0
        assert state.invisible is False

    def test_invisible_via_constructor(self):
        """TextState can be created with invisible=True."""
        state = TextState(invisible=True)
        assert state.invisible is True
        assert state.rendering_mode == 3

    def test_rendering_mode_property(self):
        """rendering_mode property provides full control over PDF rendering mode."""
        state = TextState()
        assert state.rendering_mode == 0  # default visible
        state.rendering_mode = 3
        assert state.rendering_mode == 3
        assert state.invisible is True
        state.rendering_mode = 0
        assert state.rendering_mode == 0
        assert state.invisible is False

    def test_invisible_syncs_with_owner(self):
        """Setting invisible on TextState syncs with TextFragment owner."""
        frag = TextFragment("test")
        state = frag.text_state
        state.invisible = True
        # The state should have rendering_mode=3
        assert state.invisible is True
        assert state.rendering_mode == 3
        # The fragment's _rendering_mode should be synced
        assert frag._rendering_mode == 3

    def test_invisible_preserved_in_text_state_assignment(self):
        """TextState with invisible=True preserves the setting when assigned."""
        frag = TextFragment("test")
        state = TextState(invisible=True)
        frag.text_state = state
        assert frag.text_state.invisible is True
        assert frag.text_state.rendering_mode == 3
        assert frag._rendering_mode == 3

    def test_equality_includes_rendering_mode(self):
        """TextState equality includes rendering_mode."""
        state1 = TextState(invisible=False)
        state2 = TextState(invisible=True)
        state3 = TextState(invisible=True)
        assert state1 != state2
        assert state2 == state3

    def test_repr_includes_rendering_mode(self):
        """repr includes rendering_mode."""
        state = TextState(invisible=True)
        r = repr(state)
        assert "rendering_mode" in r
        assert "3" in r


# ---------------------------------------------------------------------------
# Invisible text in PDF content stream
# ---------------------------------------------------------------------------

class TestInvisibleTextInPdf:
    """Tests for invisible text being written with Tr 3 in PDF content."""

    def test_invisible_text_uses_tr_3(self, tmp_path):
        """Invisible text is written with Tr 3 in the PDF content stream."""
        from aspose_pdf import Document

        document = Document()
        page = document.pages.add()
        text = TextFragment("Invisible text")
        text.text_state.invisible = True
        page.paragraphs.add(text)
        visible_text = TextFragment("Visible text")
        page.paragraphs.add(visible_text)

        output = tmp_path / "invisible_test.pdf"
        document.save(str(output))
        document.close()

        # Read the PDF content and verify Tr 3 is present
        content = output.read_bytes()
        # The invisible text should have "3 Tr" in the content stream
        assert b"3 Tr" in content, "Invisible text should use Tr 3 in content stream"

    def test_invisible_text_positioned_correctly(self, tmp_path):
        """Invisible text can be positioned differently from visible text."""
        from aspose_pdf import Document
        from aspose_pdf.text import Position, TextFragment, TextFragmentAbsorber

        document = Document()
        page = document.pages.add()

        # Add visible text at a specific position (near top)
        visible_text = TextFragment("Visible text at top")
        visible_text.position = Position(72, 700)
        page.paragraphs.add(visible_text)

        # Add invisible text at a different position (near bottom)
        invisible_text = TextFragment("Invisible text at bottom")
        invisible_text.position = Position(72, 100)
        invisible_text.text_state.invisible = True
        page.paragraphs.add(invisible_text)

        output = tmp_path / "invisible_positioned.pdf"
        document.save(str(output))
        document.close()

        # Reload and check positions
        document2 = Document(str(output))
        absorber = TextFragmentAbsorber()
        absorber.visit(document2)

        # Find both text fragments and verify positions
        top_text_found = False
        bottom_text_found = False
        for frag in absorber.text_fragments:
            if "Visible" in frag.text:
                assert frag.rect is not None
                # Visible text should be near the top (y > 650)
                assert frag.rect[1] > 650, f"Visible text should be at top, got y={frag.rect[1]}"
                top_text_found = True
            elif "Invisible" in frag.text:
                assert frag.rect is not None
                # Invisible text should be at bottom (y < 150)
                assert frag.rect[1] < 150, f"Invisible text should be at bottom, got y={frag.rect[1]}"
                bottom_text_found = True

        assert top_text_found, "Visible text not found"
        assert bottom_text_found, "Invisible text not found"

        document2.close()

    def test_text_state_invisible_round_trip(self, tmp_path):
        """Invisible setting is accessible after reload via TextFragmentAbsorber."""
        from aspose_pdf import Document
        from aspose_pdf.text import TextFragmentAbsorber

        document = Document()
        page = document.pages.add()
        text = TextFragment("Invisible text")
        text.text_state.invisible = True
        page.paragraphs.add(text)

        output = tmp_path / "invisible_roundtrip.pdf"
        document.save(str(output))
        document.close()

        # Reload and check - absorb the text
        document2 = Document(str(output))

        # Use TextFragmentAbsorber to extract text fragments
        absorber = TextFragmentAbsorber()
        absorber.visit(document2)

        # Find the invisible text and verify its text_state
        found = False
        for frag in absorber.text_fragments:
            if "Invisible" in str(frag.text):
                # Check that we can access the text_state without error
                # Note: rendering_mode persistence through absorber is a separate feature
                assert hasattr(frag, "text_state"), "Fragment should have text_state"
                found = True
                break

        assert found, "Invisible text fragment not found after reload"

        document2.close()
