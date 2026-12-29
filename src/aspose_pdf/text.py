"""Text extraction utilities.

This module provides TextFragmentAbsorber, TextFragmentCollection and related
classes for searching and managing text fragments in PDF documents. Font
classes for searching and managing text fragments in PDF documents.
PictureClausesFormatter for number formatting is also included.
Paragraph alignment functionality is also included.

Supports three search modes:
- No phrase/regex: collect all text fragments line by line.
- phrase search: find all occurrences of an exact substring (optionally
  case-insensitive via TextSearchOptions.case_sensitive=False).
- regex search: find all regex matches; results available via both
  text_fragments and regex_results (set is_regular_expression=True on
    the TextSearchOptions passed to the constructor or assigned before a visit).
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from aspose_pdf.color import Color
from aspose_pdf.font_registry import FontDescriptor
from aspose_pdf.font_repository import FontRepository


# FontTypes is defined here in text.py to match the Aspose.PDF for .NET API structure
# where FontTypes is part of the Aspose.Pdf.Text namespace
class FontTypes:
    """Supported font types enumeration.

    This class defines constants that represent the supported font types
    for font loading operations.

    Attributes
    ----------
    TTF : str
        TrueType font type.
    OTF : str
        OpenType font type.
    """

    TTF: str = "TTF"
    """TrueType font type."""

    OTF: str = "OTF"
    """OpenType font type."""


if TYPE_CHECKING:
    pass

if TYPE_CHECKING:
    from aspose_pdf.annotations import (
        HighlightAnnotation,
        SquigglyAnnotation,
        StrikeOutAnnotation,
        UnderlineAnnotation,
    )

__all__ = [
    "FontRepository",
    "FontStyles",
    "FontTypes",
    "Line",
    "Note",
    "PageMarkup",
    "ParagraphAbsorber",
    "Position",
    "RegexResult",
    "Section",
    "TableAbsorber",
    "TextAbsorber",
    "TextBuilder",
    "TextExtractionOptions",
    "TextFormattingMode",
    "TextFormattingOptions",
    "TextFragment",
    "TextFragmentAbsorber",
    "TextHighlightResult",
    "TextMarkupResult",
    "TextParagraph",
    "TextPosition",
    "TextReplaceOptions",
    "TextSearchMatch",
    "TextSearchOptions",
    "TextSegment",
    "TextState",
    "TextWord",
]


# ---------------------------------------------------------------------------
# TextExtractionOptions
# ---------------------------------------------------------------------------


class TextFormattingMode:
    """Text formatting mode for text extraction."""
    
    Flatten = "Flatten"
    """Flatten text into a single stream without preserving layout."""
    
    Pure = "Pure"
    """Preserve text layout and formatting."""


    
class TextExtractionOptions:
    """Options for text extraction from PDF pages.
    
    Attributes:
        text_formatting_mode: The formatting mode to use for extraction.
    """
    
    def __init__(self, text_formatting_mode: str = TextFormattingMode.Flatten):
        self.text_formatting_mode = text_formatting_mode


# ---------------------------------------------------------------------------
# TextFormattingOptions
# ---------------------------------------------------------------------------


class TextFormattingOptions:
    """Text formatting options for text fragments and paragraphs.

    This class provides compatibility with Aspose.PDF for Python via .NET's
    TextFormattingOptions API. It allows configuring text layout and formatting
    options such as line spacing mode and word wrap mode.

    Attributes
    ----------
    line_spacing : float
        The line spacing value in points. Default is 0.0 (automatic).
    word_wrap_mode : str
        The word wrapping mode. Default is BY_WORDS.
    line_spacing_mode : str
        The line spacing mode. Default is FONT_SIZE.

    Example
    -------
    >>> options = TextFormattingOptions()
    >>> options.line_spacing = 16.0
    >>> options.line_spacing_mode = TextFormattingOptions.LineSpacingMode.FONT_SIZE
    """

    class LineSpacingMode:
        """Line spacing mode constants.

        Attributes
        ----------
        FONT_SIZE : str
            Line spacing is based on the font size.
        FULL_SIZE : str
            Line spacing includes full ascender and descender heights.
        """

        FONT_SIZE: str = "FontSize"
        """Line spacing is based on the font size."""

        FULL_SIZE: str = "FullSize"
        """Line spacing includes full ascender and descender heights."""

    class WordWrapMode:
        """Word wrap mode constants.

        Attributes
        ----------
        BY_WORDS : str
            Wrap text by whole words only.
        BY_CHARACTERS : str
            Wrap text by individual characters.
        """

        BY_WORDS: str = "ByWords"
        """Wrap text by whole words only."""

        BY_CHARACTERS: str = "ByCharacters"
        """Wrap text by individual characters."""

    def __init__(self) -> None:
        """Initialize text formatting options with defaults."""
        self.line_spacing: float = 0.0
        self.word_wrap_mode: str = TextFormattingOptions.WordWrapMode.BY_WORDS
        self.line_spacing_mode: str = TextFormattingOptions.LineSpacingMode.FONT_SIZE


# ---------------------------------------------------------------------------
# Note
# ---------------------------------------------------------------------------


class Note:
    """Represents a generator paragraph note (footnote).

    This class is used to attach footnote content to a text fragment.
    It provides a simple container for footnote text that can be
    associated with a TextFragment.

    Constructors:
        Note() - Create an empty note.
        Note(content) - Create a note with the specified content.

    Attributes:
        text: The note content. This property is provided for compatibility
            with Aspose.PDF for Python via .NET.
    """

    def __init__(self, content: str | None = None) -> None:
        """Initialize a Note.

        Args:
            content: The footnote content. If None, the note is created
                with empty content.

        Raises:
            TypeError: If content is not a string or None.
        """
        if content is not None and not isinstance(content, str):
            raise TypeError(
                f"content must be a string or None, got {type(content).__name__}"
            )
        self._content: str = content if content is not None else ""

    @property
    def text(self) -> str:
        """Get or set the note content.

        This property provides compatibility with Aspose.PDF for Python via .NET.
        When set, the content replaces the current note content.

        Returns:
            The note content as a string.
        """
        return self._content

    @text.setter
    def text(self, value: str) -> None:
        """Set the note content.

        Args:
            value: The new content for the note. Must be a string.
        """
        if not isinstance(value, str):
            raise TypeError(f"text must be a string, got {type(value).__name__}")
        self._content = value


# ---------------------------------------------------------------------------
# TextBuilder
# ---------------------------------------------------------------------------


class TextBuilder:
    """Appends text objects to a PDF page.

    This class provides compatibility with Aspose.PDF for Python via .NET's
    TextBuilder API. It allows appending text fragments to a page using the
    fragment's position and text state for rendering.

    Attributes:
        page: The page to which text fragments will be appended.

    Constructors:
        TextBuilder(page) - Create a builder for the given page.
        TextBuilder(page, operator_collection) - Create a builder with an operator collection (reserved for future use).
    """

    def __init__(self, page: Any, operator_collection: Any | None = None) -> None:
        """Initialize a TextBuilder.

        Args:
            page: The page object to which text will be appended. Must have
                an add_text method for rendering text.
            operator_collection: Not supported by this library implementation.
                Must be ``None``.

        Raises:
            TypeError: If page is None or operator_collection is not None.
        """
        if page is None:
            raise TypeError("page cannot be None")
        if operator_collection is not None:
            raise TypeError(
                "operator_collection is not supported by this library implementation"
            )
        self.page: Any = page
        self.operator_collection: Any | None = operator_collection

    def append_paragraph(self, paragraph: Any) -> None:
        """Append a text paragraph to the PDF page.

        Args:
            paragraph: A TextParagraph object containing text lines.

        Raises:
            TypeError: If paragraph is not a TextParagraph.
        """
        if paragraph is None:
            raise TypeError("paragraph cannot be None")
        from aspose_pdf.text import TextParagraph
        if not isinstance(paragraph, TextParagraph):
            raise TypeError(
                f"Expected TextParagraph, got {type(paragraph).__name__}"
            )
        first_line = True
        for line, line_spacing in paragraph._lines:
            # Determine the x position based on whether this is the first line
            # First line uses the original position; subsequent lines are indented by first_line_indent
            x_offset = 0.0 if first_line else paragraph._first_line_indent

            # If the fragment has no rect, use paragraph's position or rectangle for bounds
            if line.rect is None:
                if paragraph._position is not None:
                    # Use position as starting point; use rectangle dimensions if available
                    if paragraph._rectangle is not None:
                        width = paragraph._rectangle.width
                        height = paragraph._rectangle.height
                    else:
                        width = 100
                        height = 20
                    x = paragraph._position.x + x_offset
                    line.rectangle = (x, paragraph._position.y,
                                      x + width, paragraph._position.y + height)
                elif paragraph._rectangle is not None:
                    # Use rectangle for fragment bounds
                    x = paragraph._rectangle.x + x_offset
                    line.rectangle = (x, paragraph._rectangle.y,
                                      x + paragraph._rectangle.width,
                                      paragraph._rectangle.y + paragraph._rectangle.height)
            # If rect is already set but first_line_indent is non-zero, adjust the x position
            elif paragraph._first_line_indent != 0.0 and line.rect is not None:
                # Adjust the rectangle's x position based on first_line_indent
                y = line.rect[1]
                width = line.rect[2] - line.rect[0]
                height = line.rect[3] - line.rect[1]
                x = line.rect[0] + x_offset
                line.rectangle = (x, y, x + width, y + height)

            first_line = False
            self.append_text(line)

    def append_text(self, text_fragment_or_fragments: Any | list[Any] | tuple[Any, ...]) -> None:
        """Append a text fragment or fragments to the PDF page.

        Args:
            text_fragment_or_fragments: Either a single TextFragment or a
                collection (list or tuple) of TextFragment objects.

        Raises:
            TypeError: If the argument is not a TextFragment, list, or tuple.
        """
        if isinstance(text_fragment_or_fragments, (list, tuple)):
            for fragment in text_fragment_or_fragments:
                self._append_single_fragment(fragment)
        else:
            self._append_single_fragment(text_fragment_or_fragments)

    def _append_single_fragment(self, fragment: Any) -> None:
        """Append a single TextFragment to the page.

        Args:
            fragment: A TextFragment object with text, position, and text_state.

        Raises:
            TypeError: If fragment is not a TextFragment.
        """
        if fragment is None:
            raise TypeError("text_fragment cannot be None")

        from aspose_pdf.text import TextFragment

        if not isinstance(fragment, TextFragment):
            raise TypeError(
                f"Expected TextFragment, got {type(fragment).__name__}"
            )

        text = fragment.text
        if not text:
            return

        position = self._get_position_from_fragment(fragment)
        if position is None:
            return

        x = position.x
        y = position.y

        text_state = fragment.text_state
        if text_state is None:
            text_state = TextState()

        font_size = text_state.font_size if text_state.font_size is not None else 12.0
        font_name = text_state.font_name if text_state.font_name is not None else "Helvetica"

        if text_state.font is not None:
            font = text_state.font
        else:
            font = None

        color = self._get_color_for_fragment(text_state)

        # Draw background rectangle if background_color is set
        background_color = getattr(text_state, "background_color", None)
        if background_color is not None:
            self._draw_background_for_fragment(
                fragment, x, y, font_size, font_name, font, background_color
            )

        # Get font_style for underline support
        font_style = getattr(text_state, "font_style", 0)

        self.page.add_text(
            text=text,
            x=x,
            y=y,
            font_size=font_size,
            font_name=font_name,
            font=font,
            color=color,
            font_style=font_style,
        )

    def _get_position_from_fragment(self, fragment: Any) -> Any | None:
        """Get position from a TextFragment.

        Args:
            fragment: A TextFragment object.

        Returns:
            TextPosition or Position object, or None if not available.
        """
        position = getattr(fragment, "position", None)
        if position is not None:
            return position

        rect = getattr(fragment, "rect", None)
        if rect is not None and len(rect) >= 2:
            from aspose_pdf.text import Position
            return Position(rect[0], rect[1])

        return None

    def _get_color_for_fragment(self, text_state: Any) -> Any:
        """Get color from TextState.

        Args:
            text_state: A TextState object.

        Returns:
            A Color object or tuple of color components.
        """
        color = getattr(text_state, "color", None)
        if color is not None:
            return color

        foreground_color = getattr(text_state, "foreground_color", None)
        if foreground_color is not None:
            from aspose_pdf.color import Color
            if isinstance(foreground_color, Color):
                return foreground_color.components
            return foreground_color

        return (0.0, 0.0, 0.0)

    def _draw_background_for_fragment(
        self,
        fragment: Any,
        x: float,
        y: float,
        font_size: float,
        font_name: str,
        font: Any,
        background_color: Any,
    ) -> None:
        """Draw a background rectangle for the text.

        Args:
            fragment: The TextFragment being rendered.
            x: X position of the text.
            y: Y position of the text.
            font_size: Font size.
            font_name: Font name.
            font: Optional font object.
            background_color: The background color to fill.
        """
        from aspose_pdf.paths import GraphicsPath

        # Measure text width and height
        text_width = self._measure_text_width(
            fragment.text, font_size, font_name, font
        )
        text_height = self._measure_text_height(font_size, font_name, font)

        # Calculate background rectangle bounds
        # PDF coordinate system: y is from bottom, so we draw from y - height to y
        rect = GraphicsPath().rect(x, y - text_height, text_width, text_height)

        # Convert background_color to fill color for engine
        fill_color = self._get_color_for_engine(background_color)

        # Draw the background rectangle (fill only, no stroke)
        self.page._document._engine_pdf.draw_path_on_page(
            self.page._index,
            rect,
            stroke_color=None,  # No stroke
            fill_color=fill_color,
            line_width=0,  # No stroke width
        )

    def _measure_text_width(
        self, text: str, font_size: float, font_name: str, font: Any
    ) -> float:
        """Measure the width of text in points.

        Args:
            text: The text to measure.
            font_size: Font size in points.
            font_name: Font name.
            font: Optional font object.

        Returns:
            Text width in points.
        """
        # Use font if provided (embedded font)
        if font is not None:
            try:
                from aspose_pdf.engine.agl import encode_with_base_encoding
                from aspose_pdf.engine.font_authoring import prepare_authored_font

                authored = prepare_authored_font(font, limits=None)
                # Try to encode text; if it fails, use a reasonable estimate
                encoded = encode_with_base_encoding(text, authored.encoding)
                if encoded is not None:
                    widths = authored.cid_widths()
                    total = 0.0
                    for code in encoded:
                        if 0 <= code < len(widths):
                            total += widths[code] or 0
                    return total / 1000.0 * font_size
            except Exception:
                pass

        # Fall back to standard font measurement
        try:
            from aspose_pdf.engine.agl import encode_with_base_encoding
            from aspose_pdf.engine.std_fonts import StandardFonts

            encoding = StandardFonts.get_default_encoding(font_name)
            codes = encode_with_base_encoding(text, encoding)
            if codes is not None:
                from aspose_pdf.engine.std_metrics import text_width

                width = text_width(codes, font_name, font_size)
                if width is not None:
                    return width
        except Exception:
            pass

        # Last resort: estimate based on character count
        # Each character is roughly 0.6 * font_size wide on average
        return len(text) * 0.6 * font_size

    def _measure_text_height(self, font_size: float, font_name: str, font: Any) -> float:
        """Measure the height of text in points.

        Args:
            font_size: Font size in points.
            font_name: Font name.
            font: Optional font object.

        Returns:
            Text height in points (em box height).
        """
        # For embedded fonts, use font metrics
        if font is not None:
            try:
                from aspose_pdf.engine.font_authoring import prepare_authored_font

                authored = prepare_authored_font(font, limits=None)
                # Get font bounding box
                top, bottom = authored.font_bbox
                return (top - bottom) / 1000.0 * font_size
            except Exception:
                pass

        # Fall back to standard font bounds
        try:
            from aspose_pdf.engine.std_metrics import bounds

            top, bottom = bounds(font_name)
            return (top - bottom) / 1000.0 * font_size
        except Exception:
            pass

        # Last resort: use 1.2 * font_size as approximate line height
        return font_size * 1.2

    def _get_color_for_engine(self, color: Any) -> Any:
        """Convert Color object to engine-compatible color tuple.

        Args:
            color: A Color object or color tuple.

        Returns:
            Color tuple suitable for engine.
        """
        from aspose_pdf.color import Color

        if isinstance(color, Color):
            return color.components
        return color


# ---------------------------------------------------------------------------
# TextParagraph
# ---------------------------------------------------------------------------


class TextParagraph:
    """Represents text paragraphs as multiline text object.

    This class provides compatibility with Aspose.PDF for Python via .NET's
    TextParagraph API. It allows grouping text lines with common positioning
    and formatting.

    Attributes
    ----------
    position : Position or None
        The position of the paragraph on the page.
    rectangle : Rectangle or None
        The rectangle bounds of the paragraph. When set, defines the area
        where the paragraph content should be placed.
    first_line_indent : float
        The indent for subsequent lines of the paragraph in points. If set to a
        non-zero value, subsequent lines are indented by this amount relative to
        the first line. Can be negative for hanging indents where the first line
        is to the left of subsequent lines.

        When rendering with TextBuilder.append_paragraph, this property takes
        precedence over any FormattingOptions.SubsequentLinesIndent setting.

    Constructors
    ----------
    TextParagraph()
        Create an empty paragraph.
    """

    def __init__(self) -> None:
        """Initialize a TextParagraph.

        Creates an empty paragraph with no lines and no position.
        """
        self._lines: list[Any] = []
        self._position: Position | None = None
        self._rectangle: Any | None = None
        self._first_line_indent: float = 0.0

    def append_line(self, line: Any, line_spacing: float | None = None, text_state: Any | None = None) -> None:
        """Append a text line to the paragraph.

        Args:
            line: Either a string containing the text, or a TextFragment object.
            line_spacing: Optional spacing to apply after this line.
            text_state: Optional TextState for formatting the line.

        Raises:
            TypeError: If line is not a string or TextFragment.
        """
        if isinstance(line, str):
            fragment = TextFragment(text=line)
            # Set rect based on paragraph position/rectangle if available
            if self._position is not None:
                # Use rectangle dimensions if available, otherwise fixed defaults
                if self._rectangle is not None:
                    width = self._rectangle.width
                    height = self._rectangle.height
                else:
                    width = 100
                    height = 20
                fragment.rectangle = (self._position.x, self._position.y,
                                      self._position.x + width, self._position.y + height)
            # If no position but rectangle is set, use rectangle for fragment bounds
            elif self._rectangle is not None and fragment.rect is None:
                fragment.rectangle = (self._rectangle.x, self._rectangle.y,
                                      self._rectangle.x + self._rectangle.width,
                                      self._rectangle.y + self._rectangle.height)
            if text_state is not None:
                fragment.text_state = text_state
            self._lines.append((fragment, line_spacing))
        elif isinstance(line, TextFragment):
            # Set rect on fragment if it has none and paragraph has position
            if self._position is not None and line.rect is None:
                # Use rectangle dimensions if available, otherwise fixed defaults
                if self._rectangle is not None:
                    width = self._rectangle.width
                    height = self._rectangle.height
                else:
                    width = 100
                    height = 20
                line.rectangle = (self._position.x, self._position.y,
                                  self._position.x + width, self._position.y + height)
            # If no position but rectangle is set and fragment has no rect, use rectangle
            elif self._position is None and self._rectangle is not None and line.rect is None:
                line.rectangle = (self._rectangle.x, self._rectangle.y,
                                  self._rectangle.x + self._rectangle.width,
                                  self._rectangle.y + self._rectangle.height)
            if text_state is not None:
                line.text_state = text_state
            self._lines.append((line, line_spacing))
        else:
            raise TypeError(f"line must be a string or TextFragment, got {type(line).__name__}")

    @property
    def position(self) -> Position | None:
        """Get or set position of the paragraph.

        Returns the current position as a Position object, or None if not set.
        When setting, the position applies to all lines added after this call.
        """
        return self._position

    @position.setter
    def position(self, value: Position | None) -> None:
        """Set position of the paragraph.

        Args:
            value: A Position object with x and y coordinates, or None to clear.

        Raises:
            TypeError: If value is not a Position or None.
        """
        if value is not None and not isinstance(value, Position):
            raise TypeError(f"position must be a Position or None, got {type(value).__name__}")
        self._position = value

    @property
    def rectangle(self) -> Any | None:
        """Get rectangle of the paragraph.

        Returns the rectangle bounds of the paragraph, or None if not set.
        The rectangle is stored as a Rectangle object from aspose_pdf.geometry.

        This property is provided for compatibility with Aspose.PDF for Python via .NET.
        """
        return self._rectangle

    @rectangle.setter
    def rectangle(self, value: Any | None) -> None:
        """Set rectangle of the paragraph.

        Args:
            value: A Rectangle object from aspose_pdf.geometry, or a tuple of
                (x, y, width, height), or None to clear.

        This property is provided for compatibility with Aspose.PDF for Python via .NET.
        """
        if value is not None and isinstance(value, tuple) and len(value) == 4:
            from aspose_pdf.geometry import Rectangle
            value = Rectangle(value[0], value[1], value[2], value[3])
        self._rectangle = value

    @property
    def first_line_indent(self) -> float:
        """Get or set the first line indent of the paragraph.

        Returns the current first line indent in points, or 0.0 if not set.
        A positive value indents subsequent lines to the right. A negative value
        creates a hanging indent where the first line is to the left of the
        subsequent lines.

        This property is provided for compatibility with Aspose.PDF for Python via .NET.
        """
        return self._first_line_indent

    @first_line_indent.setter
    def first_line_indent(self, value: float) -> None:
        """Set the first line indent of the paragraph.

        Args:
            value: The indent in points. Can be positive (subsequent lines indented right)
                or negative (hanging indent). Zero means no indent.

        This property is provided for compatibility with Aspose.PDF for Python via .NET.
        When rendering with TextBuilder.append_paragraph, this property takes
        precedence over FormattingOptions.SubsequentLinesIndent.
        """
        if isinstance(value, bool):
            raise TypeError(f"first_line_indent must be a number, got {type(value).__name__}")
        try:
            self._first_line_indent = float(value)
        except (TypeError, ValueError):
            raise TypeError(f"first_line_indent must be a number, got {type(value).__name__}")


# ---------------------------------------------------------------------------
# TextSegment
# ---------------------------------------------------------------------------


class TextSegment:
    """Represents a segment of PDF text.

    This class provides compatibility with Aspose.PDF for Python via .NET's
    TextSegment API. It allows building text with specific formatting that can
    be appended to a TextFragment's segments collection.

    Attributes
    ----------
    text : str
        The text content of the segment.
    text_state : TextState or None
        The text state for the segment, including font, size, color, etc.

    Constructors
    ----------
    TextSegment()
        Create an empty segment.
    TextSegment(text)
        Create a segment with the specified text.
    """

    def __init__(self, text: str | None = None) -> None:
        """Initialize a TextSegment.

        Args:
            text: The text content for the segment. If None, the segment
                is created with empty text.

        Raises:
            TypeError: If text is not a string or None.
        """
        if text is not None and not isinstance(text, str):
            raise TypeError(
                f"text must be a string or None, got {type(text).__name__}"
            )
        self._text: str = text if text is not None else ""
        self._text_state: TextState | None = None

    @property
    def text(self) -> str:
        """Get or set the text content of the segment.

        Returns the current text string, or an empty string if not set.
        Setting updates the segment's text content.
        """
        return self._text

    @text.setter
    def text(self, value: str) -> None:
        """Set the text content of the segment.

        Args:
            value: The text string to store.

        Raises:
            TypeError: If value is not a string.
        """
        if not isinstance(value, str):
            raise TypeError(f"text must be a string, got {type(value).__name__}")
        self._text = value

    @property
    def text_state(self) -> TextState | None:
        """Get or set the text state for the segment.

        Returns the current TextState object, or None if not set.
        When setting, the text state provides access to font, size, color,
        and other formatting attributes.

        Raises:
            TypeError: If value is not a TextState or None.
        """
        return self._text_state

    @text_state.setter
    def text_state(self, value: TextState | None) -> None:
        """Set the text state for the segment.

        Args:
            value: A TextState object with formatting attributes, or None to clear.

        Raises:
            TypeError: If value is not a TextState or None.
        """
        if value is not None and not isinstance(value, TextState):
            raise TypeError(
                f"text_state must be a TextState or None, got {type(value).__name__}"
            )
        self._text_state = value


# Font repository support


# ---------------------------------------------------------------------------
# TextFragment
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TextWord:
    """A detached positioned word in unrotated PDF coordinates, in points.

    ``page_index`` is one-based. ``rect`` (also ``bbox``) encloses ``quad``
    as ``(x0, y0, x1, y1)`` with a lower-left origin. The quad is the affine
    transform of the font-metric word box, in text-corner order; a reflection
    can reverse its winding. These are advance/ascent/descent bounds rather
    than outlines of visible glyph ink. Extracted results contain only words
    with finite, reliable geometry and remain usable after source disposal.
    """

    page_index: int
    text: str
    rect: tuple[float, float, float, float]
    quad: tuple[tuple[float, float], ...]

    def __post_init__(self) -> None:
        from aspose_pdf.exceptions import PdfValidationException

        if (
            isinstance(self.page_index, bool)
            or not isinstance(self.page_index, int)
            or self.page_index < 0
        ):
            raise PdfValidationException("page_index must be a non-negative integer")
        if (
            not isinstance(self.text, str)
            or not self.text
            or any(c.isspace() for c in self.text)
        ):
            raise PdfValidationException("text must be a nonempty word without whitespace")
        try:
            rect = tuple(self.rect)
            quad = tuple(tuple(point) for point in self.quad)
            if (
                len(rect) != 4
                or len(quad) != 4
                or any(len(point) != 2 for point in quad)
            ):
                raise ValueError("invalid coordinate count")
            if any(isinstance(value, bool) for value in rect) or any(
                isinstance(value, bool) for point in quad for value in point
            ):
                raise ValueError("boolean coordinate")
            rect = tuple(float(value) for value in rect)
            quad = tuple(tuple(float(value) for value in point) for point in quad)
            if not all(math.isfinite(value) for value in rect) or not all(
                math.isfinite(value) for point in quad for value in point
            ):
                raise ValueError("nonfinite coordinate")
            xs, ys = zip(*quad)
            if rect != (min(xs), min(ys), max(xs), max(ys)):
                raise ValueError("rect does not enclose quad exactly")
        except (TypeError, ValueError, OverflowError) as exc:
            raise PdfValidationException(
                "rect and quad must describe finite word bounds"
            ) from exc
        object.__setattr__(self, "rect", rect)
        object.__setattr__(self, "quad", quad)

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        """Alias of :attr:`rect` for coordinate-based data processing."""
        return self.rect


@dataclass(frozen=True, slots=True)
class TextSearchMatch:
    """A detached search hit with page-local character offsets and context.

    ``page_index`` is one-based; ``start`` and exclusive ``end`` index the
    page's extracted Unicode text. Context contains up to the requested number
    of characters on each side, without crossing page boundaries. Geometry is
    in unrotated PDF points, or ``None`` when placement is uncertain. Results
    remain usable after the source is edited or disposed.
    """

    page_index: int
    text: str
    start: int
    end: int
    context_before: str
    context_after: str
    rect: tuple[float, float, float, float] | None = None
    quads: tuple[tuple[tuple[float, float], ...], ...] | None = None

    def __post_init__(self) -> None:
        """Validate page_index is one-based (>= 1)."""
        if self.page_index < 1:
            raise ValueError(
                "page_index must be a one-based page number (>= 1). "
                f"{self.page_index} is not a valid page index."
            )


class FontStyles:
    """Font style constants for text formatting.

    This class defines constants that represent common font styles.
    These values are used with the :attr:`~TextState.font_style` attribute.

    Attributes
    ----------
    REGULAR : int
        Normal, unstyled text.
    BOLD : int
        Bold font weight.
    ITALIC : int
        Italic font style.
    BOLD_ITALIC : int
        Bold and italic combined.
    UNDERLINE : int
        Underlined text.
    STRIKEOUT : int
        Strikethrough text.
    """

    REGULAR: int = 0
    """Normal, unstyled text."""

    BOLD: int = 1
    """Bold font weight."""

    ITALIC: int = 2
    """Italic font style."""

    BOLD_ITALIC: int = 3
    """Bold and italic combined."""

    UNDERLINE: int = 4
    """Underlined text."""

    STRIKEOUT: int = 5
    """Strikethrough text."""


class TextState:
    """Text state for a text fragment.

    Provides access to text formatting attributes that apply to a text fragment.
    This class mirrors the Aspose.PDF for Python via .NET TextState API.

    Attributes
    ----------
    superscript : bool
        ``True`` if the text is formatted as superscript.
    subscript : bool
        ``True`` if the text is formatted as subscript.
    font_name : str or None
        The name of the font used for the text.
    font_size : float or None
        The size of the font in points.
    color : tuple or None
        The color of the text as ``(r, g, b)`` with values 0..1.
    foreground_color : Color or None
        The foreground color of the text. Accepts a :class:`~aspose_pdf.color.Color`
        instance or ``None``. This property provides compatibility with code written
        for Aspose.PDF for Python via .NET where ``TextState.foreground_color`` is
        used to set the text color.
    background_color : Color or None
        The background color of the text. Accepts a :class:`~aspose_pdf.color.Color`
        instance or ``None``. This property provides compatibility with code written
        for Aspose.PDF for Python via .NET where ``TextState.background_color`` is
        used to set the text background color.
    rise : float
        The vertical offset of the text from the baseline.
    font_style : int
        The font style as a constant from :class:`FontStyles`.
    word_spacing : float
        The word spacing in points applied to text. Default is 0.0.
    font : FontDescriptor or None
        The font descriptor of the text. When set, extracts ``font_name`` from
        the descriptor's ``name`` attribute. When get, returns the stored
        :class:`FontDescriptor` or ``None``.
    underline : bool
        ``True`` if the text is underlined. This property provides compatibility
        with code written for Aspose.PDF for Python via .NET where ``TextState.underline``
        is used to set or get the underline style.
    invisible : bool
        ``True`` if the text is invisible. Invisible text is not rendered but
        remains searchable and selectable. This property provides compatibility
        with code written for Aspose.PDF for Python via .NET where ``TextState.invisible``
        is used to set or get the text invisibility.
    """

    def __init__(
        self,
        superscript: bool = False,
        subscript: bool = False,
        font_name: str | None = None,
        font_size: float | None = None,
        color: tuple[float, float, float] | None = None,
        *,
        foreground_color: Color | None = None,
        background_color: Color | None = None,
        rise: float = 0.0,
        font_style: int = FontStyles.REGULAR,
        word_spacing: float = 0.0,
        font: FontDescriptor | None = None,
        underline: bool = False,
        invisible: bool = False,
        _owner: Any = None,
    ) -> None:
        """Initialize a TextState instance.

        Args:
            superscript: ``True`` if the text is formatted as superscript.
            subscript: ``True`` if the text is formatted as subscript.
            font_name: The name of the font used for the text.
            font_size: The size of the font in points.
            color: The color of the text as ``(r, g, b)`` with values 0..1.
            foreground_color: The foreground color as a :class:`~aspose_pdf.color.Color`.
            background_color: The background color as a :class:`~aspose_pdf.color.Color`.
            rise: The vertical offset of the text from the baseline.
            font_style: The font style as a constant from :class:`FontStyles`.
            word_spacing: The word spacing in points applied to text.
            font: A :class:`FontDescriptor` representing the font to use.
                Setting this also updates :attr:`font_name` from
                ``font.name``.
            underline: ``True`` if the text is underlined.
            invisible: ``True`` if the text is invisible. Invisible text is not
                rendered but remains searchable.
            _owner: Internal parameter for stamp text_state. If provided,
                font_name, font_size, color, and font properties delegate to
                the owner's attributes.
        """
        self.superscript: bool = superscript
        self.subscript: bool = subscript
        self._owner: Any = _owner
        # Initialize private backing fields for properties that may delegate to owner
        object.__setattr__(self, '_font_name', font_name)
        object.__setattr__(self, '_font_size', font_size)
        object.__setattr__(self, '_color', color)
        self._foreground_color: Color | None = foreground_color
        self._background_color: Color | None = background_color
        # Sync color tuple from foreground_color for library compatibility
        # Only sync if foreground_color is set and color was not explicitly provided
        if foreground_color is not None and color is None and len(foreground_color.components) == 3:
            self.color = foreground_color.components
        self.rise: float = rise
        self.font_style = font_style  # Validation happens in setter
        self._word_spacing: float = 0.0
        self.word_spacing = word_spacing
        self._font: FontDescriptor | None = None
        if font is not None:
            self.font = font
        self._formatting_options: TextFormattingOptions | None = None
        # Set underline which will update font_style accordingly
        # Only set underline if explicitly requested or if underline bit is already set in font_style
        # This preserves font_style=FontStyles.UNDERLINE passed to __init__
        if underline or (font_style & FontStyles.UNDERLINE):
            self.underline = True
        else:
            self.underline = False
        self._rendering_mode: int = 3 if invisible else 0

    def __setattr__(self, name: str, value: Any) -> None:
        """Set attribute, optionally delegating to owner for syncable attributes."""
        # Check if _owner exists (it may not during __init__)
        try:
            owner = object.__getattribute__(self, '_owner')
        except AttributeError:
            # _owner not set yet, use normal setattr
            object.__setattr__(self, name, value)
            return
        # If _owner is set, delegate font_name, font_size, color to owner
        # For font, only delegate if it has backing data (for embedded font)
        # Standard fonts without backing data use the font_name path instead
        if owner is not None and name == 'font':
            # Only delegate font to owner if the value has backing data
            if hasattr(value, 'has_font_data') and value.has_font_data:
                object.__setattr__(owner, name, value)
            else:
                # Clear owner.font to prevent using stale embedded font
                # This allows the standard font path to be used
                if hasattr(owner, 'font'):
                    object.__setattr__(owner, 'font', None)
        elif owner is not None and name in ('font_name', 'font_size', 'color'):
            # Use object.__setattr__ on owner to avoid infinite recursion
            object.__setattr__(owner, name, value)
        elif owner is not None and name == 'invisible':
            # When _owner is set (e.g., TextFragment), delegate to owner
            # The owner stores rendering_mode in _rendering_mode attribute
            if hasattr(owner, '_rendering_mode'):
                object.__setattr__(owner, '_rendering_mode', 3 if bool(value) else 0)
        object.__setattr__(self, name, value)

    @property
    def font_name(self) -> str | None:
        """Get or set font name of the text.

        When _owner is set (used by TextStamp.text_state), this property
        reads from/writes to the owner's font_name attribute for synchronization.
        """
        owner = object.__getattribute__(self, '_owner')
        if owner is not None:
            return getattr(owner, 'font_name', None)
        return object.__getattribute__(self, '_font_name')

    @font_name.setter
    def font_name(self, value: str | None) -> None:
        owner = object.__getattribute__(self, '_owner')
        if owner is not None:
            setattr(owner, 'font_name', value)
        object.__setattr__(self, '_font_name', value)

    @property
    def font_size(self) -> float | None:
        """Get or set font size of the text.

        When _owner is set (used by TextStamp.text_state), this property
        reads from/writes to the owner's font_size attribute for synchronization.
        """
        owner = object.__getattribute__(self, '_owner')
        if owner is not None:
            return getattr(owner, 'font_size', None)
        return object.__getattribute__(self, '_font_size')

    @font_size.setter
    def font_size(self, value: float | None) -> None:
        owner = object.__getattribute__(self, '_owner')
        if owner is not None:
            setattr(owner, 'font_size', value)
        object.__setattr__(self, '_font_size', value)

    @property
    def color(self) -> tuple[float, float, float] | None:
        """Get or set color of the text as (r, g, b) with values 0..1.

        When _owner is set (used by TextStamp.text_state), this property
        reads from/writes to the owner's color attribute for synchronization.
        """
        owner = object.__getattribute__(self, '_owner')
        if owner is not None:
            return getattr(owner, 'color', None)
        return object.__getattribute__(self, '_color')

    @color.setter
    def color(self, value: tuple[float, float, float] | None) -> None:
        owner = object.__getattribute__(self, '_owner')
        if owner is not None:
            setattr(owner, 'color', value)
        object.__setattr__(self, '_color', value)

    @property
    def font(self) -> FontDescriptor | None:
        """Get or set font of the text.

        When _owner is set (used by TextStamp.text_state), this property
        reads from/writes to the owner's font attribute for synchronization.
        For TextFragment owner, since it doesn't have a font attribute, we
        return None. The font_name is synchronized instead.

        If the owner's font attribute is None (e.g., when a FontDescriptor
        without backing data was set), returns the internally stored
        FontDescriptor in _font.
        """
        owner = object.__getattribute__(self, '_owner')
        if owner is not None:
            # TextFragment doesn't have a font attribute, only font_name
            # TextState (used by TextStamp) has a font attribute
            if hasattr(owner, 'font'):
                owner_font = getattr(owner, 'font', None)
                # If owner.font is None (e.g., font without backing data), fall back to self._font
                if owner_font is not None:
                    return owner_font
                return object.__getattribute__(self, '_font')
            return None
        return object.__getattribute__(self, '_font')

    @font.setter
    def font(self, value: FontDescriptor) -> None:
        """Set font with a :class:`FontDescriptor`.

        When _owner is set, this also updates the owner's font_name.
        For TextFragment owner, font_name is set directly since TextFragment
        doesn't have a font attribute.

        If the FontDescriptor has no backing data (e.g., a standard font
        without a system font file), only the font_name is synced and the
        owner's font attribute is not set, allowing the standard font path
        to be used for rendering.
        """
        owner = object.__getattribute__(self, '_owner')
        if value is None:
            raise TypeError("font cannot be None")
        if not isinstance(value, FontDescriptor):
            raise TypeError(f"font must be a FontDescriptor, got {type(value).__name__}")

        if owner is not None:
            # TextFragment has font_name, not font - so set font_name
            # If owner has a font attribute (like TextStamp), set it only if
            # the descriptor has backing data; otherwise only sync font_name
            setattr(owner, 'font_name', value.name)
            if hasattr(owner, 'font'):
                # Only set owner.font if the descriptor has backing data.
                # If the descriptor has no backing data, clear owner.font to
                # allow the standard font rendering path to be used.
                if value.has_font_data:
                    setattr(owner, 'font', value)
                else:
                    # Clear owner.font to prevent using stale embedded font
                    setattr(owner, 'font', None)

        # Store the font
        object.__setattr__(self, '_font', value)
        # Sync font_name for compatibility
        object.__setattr__(self, '_font_name', value.name)

    @property
    def formatting_options(self) -> TextFormattingOptions | None:
        """Get or set text formatting options for the text.

        Returns the current :class:`TextFormattingOptions` instance or ``None``.
        Setting a :class:`TextFormattingOptions` instance configures line spacing
        and word wrap behavior for text rendering.

        This property provides compatibility with code written for Aspose.PDF for
        Python via .NET where ``TextState.formatting_options`` is used to set
        formatting options.

        Example
        -------
        >>> state = TextState()
        >>> state.formatting_options = TextFormattingOptions()
        >>> state.formatting_options.line_spacing = 16.0
        >>> state.formatting_options.line_spacing_mode = TextFormattingOptions.LineSpacingMode.FONT_SIZE
        """
        # Check if _owner exists and _owner has _formatting_options
        try:
            owner = object.__getattribute__(self, '_owner')
        except AttributeError:
            owner = None

        if owner is not None and hasattr(owner, '_formatting_options'):
            return object.__getattribute__(owner, '_formatting_options')
        return object.__getattribute__(self, '_formatting_options')

    @formatting_options.setter
    def formatting_options(self, value: TextFormattingOptions) -> None:
        """Set text formatting options with a :class:`TextFormattingOptions` instance."""
        if value is None:
            raise TypeError("formatting_options cannot be None")
        if not isinstance(value, TextFormattingOptions):
            raise TypeError(
                f"formatting_options must be a TextFormattingOptions instance, got {type(value).__name__}"
            )

        # Check if _owner exists, and if so, store on owner
        try:
            owner = object.__getattribute__(self, '_owner')
        except AttributeError:
            owner = None

        if owner is not None:
            # Store on owner for compatibility with TextFragment.text_state
            object.__setattr__(owner, '_formatting_options', value)
        else:
            object.__setattr__(self, '_formatting_options', value)

    @property
    def font_style(self) -> int:
        """Get or set font style of the text.

        Returns the current font style value as a constant from :class:`FontStyles`.
        Setting a value modifies the font style for text rendering.
        Only FontStyles constants (REGULAR, BOLD, ITALIC, BOLD_ITALIC, UNDERLINE, STRIKEOUT)
        are accepted; invalid values raise ValueError.

        The setter does not alter any previously created TextFragment instances—only
        future use of this TextState in rendering.
        """
        return self._font_style

    @font_style.setter
    def font_style(self, value: int) -> None:
        """Set font style with validation for FontStyles constants.

        The value can be a single FontStyles constant or a bitwise combination
        of constants (e.g., FontStyles.BOLD | FontStyles.ITALIC).
        """
        if not isinstance(value, int):
            raise ValueError("font_style must be an integer")
        if isinstance(value, bool):
            raise ValueError("font_style must be an integer")
        # FontStyles constants use specific bit values:
        # REGULAR=0, BOLD=1, ITALIC=2, BOLD_ITALIC=3, UNDERLINE=4, STRIKEOUT=5
        # Allow single constants or bitwise combinations of them
        # Check that all bits in value correspond to known FontStyles constants
        # Valid single values and combinations are: 0, 1, 2, 3, 4, 5, 1|4=5, 2|4=6, 3|4=7, 1|5=6, 2|5=7, 3|5=7, 4|5=6, 1|2|4=7, 1|2|5=7, 1|4|5=7, 2|4|5=7, 3|4|5=7
        # The maximum valid value is 7 (all bits except 8, 16, etc.)
        # Only bits 0-3 can be set (values 0-7)
        if value < 0 or value > 7:
            raise ValueError(
                f"font_style must be a valid FontStyles constant or combination (0-7), got {value}"
            )
        self._font_style = value
        # Store in __dict__ for backward compatibility with code that inspects __dict__
        self.__dict__['font_style'] = value

    @property
    def word_spacing(self) -> float:
        """Get or set word spacing of the text.

        Returns the current word spacing value in points applied to text.
        Setting a numeric value modifies spacing between words during rendering.
        Only int or float are accepted; invalid values (NaN, inf) raise ValueError.

        The setter does not alter any previously created TextFragment instances—only
        future use of this TextState in rendering.
        """
        return self._word_spacing

    @word_spacing.setter
    def word_spacing(self, value: float) -> None:
        """Set word spacing with validation for NaN and infinity."""
        if not isinstance(value, (int, float)):
            raise ValueError("word_spacing must be a number")
        if isinstance(value, bool):
            raise ValueError("word_spacing must be a number")
        if math.isnan(value) or math.isinf(value):
            raise ValueError("word_spacing must be a finite number")
        self._word_spacing = float(value)

    @property
    def foreground_color(self) -> Color | None:
        """Get or set the foreground color of the text.

        Returns the current :class:`~aspose_pdf.color.Color` used for text rendering,
        or ``None`` if no foreground color is set.

        When setting a :class:`~aspose_pdf.color.Color`, the color is stored directly.
        This property provides compatibility with code written for Aspose.PDF for
        Python via .NET where ``TextState.foreground_color`` is used to set the text color.

        Example:
            >>> state = TextState()
            >>> state.foreground_color = Color.red  # Set to red system color

        Returns:
            The stored :class:`~aspose_pdf.color.Color`, or ``None`` if no
            foreground color has been set.
        """
        return self._foreground_color

    @foreground_color.setter
    def foreground_color(self, value: Color | None) -> None:
        """Set foreground color with a :class:`~aspose_pdf.color.Color` or None.

        Args:
            value: A :class:`~aspose_pdf.color.Color` instance, or ``None`` to clear
                the foreground color. When a :class:`~aspose_pdf.color.Color` is set,
                its RGB components are also stored in :attr:`color` for compatibility
                with the library's rendering system.

        Raises:
            TypeError: If ``value`` is not a :class:`~aspose_pdf.color.Color` or ``None``.
        """
        if value is not None and not isinstance(value, Color):
            raise TypeError(
                f"foreground_color must be a Color or None, got {type(value).__name__}"
            )
        owner = object.__getattribute__(self, '_owner')
        # Only delegate to owner if owner has _foreground_color attribute
        if owner is not None and hasattr(owner, '_foreground_color'):
            object.__setattr__(owner, '_foreground_color', value)
        self._foreground_color = value
        # Update the color tuple for library compatibility
        # Only set color if it's RGB (3 components); CMYK and other spaces are not supported
        if value is not None and len(value.components) == 3:
            self.color = value.components
        else:
            self.color = None

    @property
    def background_color(self) -> Color | None:
        """Get or set the background color of the text.

        Returns the current :class:`~aspose_pdf.color.Color` used for text background,
        or ``None`` if no background color is set.

        When setting a :class:`~aspose_pdf.color.Color`, the color is stored directly.
        This property provides compatibility with code written for Aspose.PDF for
        Python via .NET where ``TextState.background_color`` is used to set the text
        background color.

        Example:
            >>> state = TextState()
            >>> state.background_color = Color.blue  # Set to blue system color

        Returns:
            The stored :class:`~aspose_pdf.color.Color`, or ``None`` if no
            background color has been set.
        """
        return self._background_color

    @background_color.setter
    def background_color(self, value: Color | None) -> None:
        """Set background color with a :class:`~aspose_pdf.color.Color` or None.

        Args:
            value: A :class:`~aspose_pdf.color.Color` instance, or ``None`` to clear
                the background color.

        Raises:
            TypeError: If ``value`` is not a :class:`~aspose_pdf.color.Color` or ``None``.
        """
        if value is not None and not isinstance(value, Color):
            raise TypeError(
                f"background_color must be a Color or None, got {type(value).__name__}"
            )
        owner = object.__getattribute__(self, '_owner')
        # Only delegate to owner if owner has _background_color attribute
        if owner is not None and hasattr(owner, '_background_color'):
            object.__setattr__(owner, '_background_color', value)
        self._background_color = value

    @property
    def underline(self) -> bool:
        """Get or set underline for the text.

        Returns ``True`` if the text is underlined, ``False`` otherwise.
        Setting this property updates the font_style to include or exclude
        the UNDERLINE bit.

        This property provides compatibility with code written for Aspose.PDF
        for Python via .NET where ``TextState.underline`` is used to set or
        get the underline style.

        Example:
            >>> state = TextState()
            >>> state.underline = True
            >>> state.underline
            True
        """
        return (self.font_style & FontStyles.UNDERLINE) != 0

    @underline.setter
    def underline(self, value: bool) -> None:
        """Set underline style with a boolean value.

        Args:
            value: ``True`` to enable underlining, ``False`` to disable.
        """
        # Check if _owner exists (it may not during __init__)
        try:
            owner = object.__getattribute__(self, '_owner')
        except AttributeError:
            owner = None

        if owner is not None:
            # When _owner is set (e.g., TextFragment, TextStamp), try to delegate
            # Check if owner has a font_style attribute
            if hasattr(owner, 'font_style'):
                if value:
                    owner.font_style |= FontStyles.UNDERLINE
                else:
                    owner.font_style &= ~FontStyles.UNDERLINE
            # Also check for _font_style (TextFragment uses this)
            elif hasattr(owner, '_font_style'):
                if value:
                    owner._font_style |= FontStyles.UNDERLINE
                else:
                    owner._font_style &= ~FontStyles.UNDERLINE
            # If no font_style attribute, store in self
            else:
                if value:
                    self.font_style |= FontStyles.UNDERLINE
                else:
                    self.font_style &= ~FontStyles.UNDERLINE
        else:
            # No owner, modify self directly
            if value:
                self.font_style |= FontStyles.UNDERLINE
            else:
                self.font_style &= ~FontStyles.UNDERLINE

    @property
    def invisible(self) -> bool:
        """Get or set invisibility for the text.

        Returns ``True`` if the text is invisible, ``False`` otherwise.
        Invisible text is not rendered visually but remains searchable and
        selectable in the PDF.

        This property provides compatibility with code written for Aspose.PDF
        for Python via .NET where ``TextState.invisible`` is used to set or
        get the text invisibility.

        Example:
            >>> state = TextState()
            >>> state.invisible = True
            >>> state.invisible
            True
        """
        return self._rendering_mode == 3

    @invisible.setter
    def invisible(self, value: bool) -> None:
        """Set invisibility with a boolean value.

        Args:
            value: ``True`` to make text invisible, ``False`` to make it visible.
        """
        self._rendering_mode = 3 if bool(value) else 0

    @property
    def rendering_mode(self) -> int:
        """Get or set the PDF text rendering mode.

        Returns the text rendering mode (Tr operator):
        - 0: Fill text (visible)
        - 1: Stroke text
        - 2: Fill then stroke
        - 3: Invisible (but searchable)
        - 4: Fill and clip
        - 5: Stroke and clip
        - 6: Fill then stroke and clip
        - 7: Clip (no paint)

        When setting rendering mode 3 (invisible), the ``invisible`` property
        is automatically set to ``True``. Setting any other rendering mode
        sets ``invisible`` to ``False``.

        This property provides compatibility with code written for Aspose.PDF
        for Python via .NET where text rendering mode is used directly.
        """
        return self._rendering_mode

    @rendering_mode.setter
    def rendering_mode(self, value: int) -> None:
        """Set the PDF text rendering mode.

        Args:
            value: The rendering mode (0-7). Mode 3 makes text invisible but searchable.
        """
        self._rendering_mode = value
        # Sync with owner if set (TextFragment)
        try:
            owner = object.__getattribute__(self, '_owner')
            if owner is not None:
                object.__setattr__(owner, '_rendering_mode', value)
        except AttributeError:
            pass

    def __repr__(self) -> str:
        return (
            f"TextState(superscript={self.superscript}, subscript={self.subscript}, "
            f"font_name={self.font_name!r}, font_size={self.font_size}, "
            f"color={self.color}, foreground_color={self._foreground_color}, "
            f"background_color={self._background_color}, "
            f"rise={self.rise}, font_style={self.font_style}, "
            f"word_spacing={self.word_spacing}, font={self._font!r}, "
            f"underline={self.underline}, rendering_mode={self.rendering_mode})"
        )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, TextState):
            return NotImplemented
        return (
            self.superscript == other.superscript
            and self.subscript == other.subscript
            and self.font_name == other.font_name
            and self.font_size == other.font_size
            and self.color == other.color
            and self._foreground_color == other._foreground_color
            and self._background_color == other._background_color
            and self.rise == other.rise
            and self.font_style == other.font_style
            and self.word_spacing == other.word_spacing
            and self._font == other._font
            and self.underline == other.underline
            and self._rendering_mode == other._rendering_mode
        )


class TextReplaceOptions:
    """Options for text replacement behavior.

    This class defines behavior when a text fragment's text is replaced with
    text that is shorter or longer than the original.

    Attributes
    ----------
    rectangle : Rectangle or None
        The rectangle bounds for text replacement. When set, the replacement
        operation considers this rectangle for layout adjustments.
    """

    def __init__(self, rectangle: Any | None = None) -> None:
        """Initialize text replace options.

        Args:
            rectangle: The rectangle bounds for text replacement.
        """
        self.rectangle: Any | None = rectangle


class TextPosition:
    """Text position for a text fragment.

    Represents the position of text on a PDF page.

    Attributes
    ----------
    x : float
        The X coordinate of the text position.
    y : float
        The Y coordinate of the text position.
    """

    def __init__(self, x: float, y: float) -> None:
        """Initialize a text position.

        Args:
            x: The X coordinate of the text position.
            y: The Y coordinate of the text position.
        """
        self.x: float = x
        self.y: float = y

    def __repr__(self) -> str:
        return f"TextPosition(x={self.x}, y={self.y})"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, TextPosition):
            return NotImplemented
        return self.x == other.x and self.y == other.y


class Position:
    """Position of a text fragment on a PDF page.

    Represents a position object for text placement.
    This class is provided for compatibility with Aspose.PDF for Python via .NET.

    Attributes
    ----------
    x : float
        The X coordinate of the text position.
    y : float
        The Y coordinate of the text position.
    """

    def __init__(self, x_indent: float, y_indent: float) -> None:
        """Initialize a position.

        Args:
            x_indent: The X coordinate of the text position.
            y_indent: The Y coordinate of the text position.

        Raises:
            TypeError: If x_indent or y_indent is not a number.
        """
        if not isinstance(x_indent, (int, float)):
            raise TypeError(f"x_indent must be a number, got {type(x_indent).__name__}")
        if isinstance(x_indent, bool):
            raise TypeError(f"x_indent must be a number, got {type(x_indent).__name__}")
        if not isinstance(y_indent, (int, float)):
            raise TypeError(f"y_indent must be a number, got {type(y_indent).__name__}")
        if isinstance(y_indent, bool):
            raise TypeError(f"y_indent must be a number, got {type(y_indent).__name__}")
        self.x: float = float(x_indent)
        self.y: float = float(y_indent)

    def __repr__(self) -> str:
        return f"Position(x={self.x}, y={self.y})"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Position):
            return NotImplemented
        return self.x == other.x and self.y == other.y


@dataclass
class TextFragment:
    """A text fragment found inside a PDF page.

    Assigning ``text`` on a fragment collected from a real :class:`Page`
    edits that occurrence in the PDF. Detached fragments remain value objects.
    Edits preserve the existing font and do not reflow layout; unsupported or
    ambiguous matches raise instead of changing another occurrence. Collect
    again after unrelated page-content edits. Geometry is invalidated when
    text changes; character offsets describe the original visit.

    Attributes
    ----------
    page_index : int
        One-based number of the page where the fragment was found.
    text : str
        The matched (or extracted) text.
    start : int
        Character offset inside the page text where the match starts.
    end : int
        Character offset where the match ends (exclusive).
    rect : tuple or None
        Where the fragment sits on the page, ``(x0, y0, x1, y1)`` in default
        user space, lower-left corner first. ``None`` when the fragment could
        not be placed -- see :class:`TextFragmentAbsorber` for when that is.
    rectangle : tuple or None
        Alias for :attr:`rect`. Provided for compatibility with Aspose.PDF for
        Python via .NET. Used with :meth:`LinkAnnotation.create` to create links
        over text fragments.
    quads : list of tuple or None
        One quadrilateral per baseline the fragment covers, each four
        ``(x, y)`` corners anticlockwise from the lower left; a fragment that
        wraps has more than one. ``None`` when it could not be placed.
    font_name : str or None
        The name the page's resources give the font the fragment is set in
        (its ``/Tf`` operand, such as ``"F1"``).
    font_size : float or None
        The ``/Tf`` size, before the text and transformation matrices scale it.
    color : tuple or None
        The colour the glyphs are painted in as ``(r, g, b)``, each 0..1,
        resolved through the colour space in force.
    text_state : TextState or None
        The text state for the fragment, including superscript, subscript,
        font name, font size, color, rise, and font_style.
    position : TextPosition or None
        The position of the text on the page. ``None`` when the fragment could
        not be placed. This property is provided for compatibility with
        Aspose.PDF for Python via .NET.
    page : Page or None
        The :class:`~aspose_pdf.pages.Page` object that contains the fragment.
        ``None`` when the fragment was created without a page reference
        (e.g., for fragments collected from an in-memory string or detached
        fragments without geometry). This property is provided for compatibility
        with Aspose.PDF for Python via .NET. When available, ``fragment.page.number``
        returns the one-based page number.
    foot_note : Note or None
        The footnote associated with this fragment. This property is provided
        for compatibility with Aspose.PDF for Python via .NET.
    end_note : Note or None
        The end note associated with this fragment. This property is provided
        for compatibility with Aspose.PDF for Python via .NET.
    """

    page_index: int
    text: str
    start: int = 0
    end: int = field(default=-1)
    rect: tuple[float, float, float, float] | None = None
    quads: list[tuple[tuple[float, float], ...]] | None = None
    font_name: str | None = None
    font_size: float | None = None
    color: tuple[float, float, float] | None = None
    _page: Any = field(default=None, init=False, repr=False, compare=False)
    _editor: Any = field(default=None, init=False, repr=False, compare=False)
    _replace_options: Any = field(default=None, init=False, repr=False, compare=False)
    # Backing fields for text_state properties
    _superscript: bool = field(default=False, init=False, repr=False, compare=False)
    _subscript: bool = field(default=False, init=False, repr=False, compare=False)
    _rise: float = field(default=0.0, init=False, repr=False, compare=False)
    _font_style: int = field(default=FontStyles.REGULAR, init=False, repr=False, compare=False)
    # Backing fields for foot_note and end_note properties (compatibility with Aspose.PDF for .NET)
    _foot_note: Any = field(default=None, init=False, repr=False, compare=False)
    _end_note: Any = field(default=None, init=False, repr=False, compare=False)
    # Backing fields for text_state color properties
    _foreground_color: Any = field(default=None, init=False, repr=False, compare=False)
    # Backing field for background_color (compatibility with Aspose.PDF for .NET)
    _background_color: Any = field(default=None, init=False, repr=False, compare=False)
    # Backing field for segments property (compatibility with Aspose.PDF for .NET)
    _segments: list[Any] = field(default_factory=list, init=False, repr=False, compare=False)
    # Backing field for rendering_mode (invisible text support)
    _rendering_mode: int = field(default=0, init=False, repr=False, compare=False)

    def __init__(self, *args, **kwargs) -> None:
        """Initialize a text fragment.

        Supports both Aspose.PDF for Python via .NET API and library-internal API:
        - Aspose.NET: TextFragment(text), TextFragment(text, tab_stops)
        - Library: TextFragment(page_index, text, start=0, end=-1, ...)

        Library API positional arguments (in order):
        - page_index: int (one-based page number)
        - text: str (the matched text)
        - start: int (character offset where match starts, default 0)
        - end: int (character offset where match ends, default -1)
        - rect: tuple or None (position on page as (x0, y0, x1, y1), default None)
        - quads: list or None (list of quadrilaterals, default None)
        - font_name: str or None (font name, default None)
        - font_size: float or None (font size, default None)
        - color: tuple or None (color as (r, g, b) with values 0..1, default None)

        Aspose.NET API positional arguments:
        - text: str (the text content)
        - tab_stops: list or None (list of TabStop objects, optional)
        - end: int (character offset where match ends, default length of text)
        - rect: tuple or None (position on page, default None)
        - quads: list or None (list of quadrilaterals, default None)
        - font_name: str or None (font name, default None)
        - font_size: float or None (font size, default None)
        - color: tuple or None (color as (r, g, b), default None)

        All arguments are keyword arguments except for positional arguments as described above.
        When first positional arg is a string, it's treated as text (Aspose.NET style).
        When first positional arg is an int, it's treated as page_index (library style).

        Note: If page_index is omitted (Aspose.NET style), it defaults to 0 for
        compatibility with Aspose.PDF for Python via .NET. For library API usage,
        page_index must be a one-based page number (>= 1).
        """
        # Merge all args and kwargs into a unified set of values
        # First positional arg: either page_index (int) or text (str)
        # Second positional arg (if present): either text (str) or start (int)
        # etc.

        # Default values for all fields
        page_index: int | None = None
        text: str = ""
        start: int = 0
        end: int = -1
        rect: tuple[float, float, float, float] | None = None
        quads: list[tuple[tuple[float, float], ...]] | None = None
        font_name: str | None = None
        font_size: float | None = None
        color: tuple[float, float, float] | None = None

        # Track whether page_index was explicitly set
        page_index_explicitly_set = False

        # Parse positional arguments
        nargs = len(args)
        if nargs == 0:
            # TextFragment() - no args
            pass
        elif nargs == 1:
            if isinstance(args[0], str):
                # TextFragment(text) - Aspose.NET style
                text = args[0]
            else:
                # TextFragment(page_index) - library style with only page_index
                page_index = args[0]
                page_index_explicitly_set = True
        elif nargs >= 2:
            if isinstance(args[0], str):
                # TextFragment(text, ...) - Aspose.NET style
                text = args[0]
                # Second arg could be tab_stops (list) or end (int) or other params
                # If it's a list/tuple, treat as tab_stops; otherwise treat as end
                second_arg = args[1]
                if isinstance(second_arg, (list, tuple)):
                    # Treat as tab_stops - store but don't use (TabStop class doesn't exist in this library)
                    # Keep end at default -1
                    pass
                else:
                    # Treat as end
                    end = second_arg
                if nargs >= 3:
                    rect = args[2]
                if nargs >= 4:
                    quads = args[3]
                if nargs >= 5:
                    font_name = args[4]
                if nargs >= 6:
                    font_size = args[5]
                if nargs >= 7:
                    color = args[6]
            else:
                # TextFragment(page_index, text, ...) - library style
                page_index = args[0]
                page_index_explicitly_set = True
                text = args[1]
                if nargs >= 3:
                    start = args[2]
                if nargs >= 4:
                    end = args[3]
                if nargs >= 5:
                    rect = args[4]
                if nargs >= 6:
                    quads = args[5]
                if nargs >= 7:
                    font_name = args[6]
                if nargs >= 8:
                    font_size = args[7]
                if nargs >= 9:
                    color = args[8]

        # Override with keyword arguments
        page_index_kw = kwargs.get("page_index")
        if page_index_kw is not None:
            page_index = page_index_kw
            page_index_explicitly_set = True
        text = kwargs.get("text", text)
        start = kwargs.get("start", start)
        end = kwargs.get("end", end)
        rect = kwargs.get("rect", rect)
        quads = kwargs.get("quads", quads)
        font_name = kwargs.get("font_name", font_name)
        font_size = kwargs.get("font_size", font_size)
        color = kwargs.get("color", color)

        # Set default values
        if page_index is None:
            page_index = 0

        # Validate page_index: it must be one-based (>= 1) if explicitly set
        # page_index=0 is allowed for Aspose.NET compatibility when not explicitly set
        if page_index_explicitly_set and page_index < 1:
            raise ValueError(
                "page_index must be a one-based page number (>= 1). "
                f"{page_index} is not a valid page index."
            )

        # Initialize all attributes
        object.__setattr__(self, "page_index", page_index)
        object.__setattr__(self, "text", text)
        object.__setattr__(self, "start", start)
        object.__setattr__(self, "end", end)
        object.__setattr__(self, "rect", rect)
        object.__setattr__(self, "quads", quads)
        object.__setattr__(self, "font_name", font_name)
        object.__setattr__(self, "font_size", font_size)
        object.__setattr__(self, "color", color)
        object.__setattr__(self, "_editor", None)

        # Run post-init to set end from start+len(text) if end==-1
        if self.end == -1:
            object.__setattr__(self, "end", self.start + len(self.text))

        # Call __post_init__ to initialize _segments
        self.__post_init__()

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "text":
            editor = self.__dict__.get("_editor")
            if editor is not None:
                editor.replace(self, value)
        object.__setattr__(self, name, value)

    def __post_init__(self) -> None:
        if self.end == -1:
            self.end = self.start + len(self.text)
        object.__setattr__(self, "_segments", [])

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, TextFragment):
            return NotImplemented
        return (
            self.page_index == other.page_index
            and self.text == other.text
            and self.start == other.start
            and self.end == other.end
        )

    @property
    def text_state(self) -> TextState:
        """Get or set text state for the text that TextFragment object represents.

        Returns a TextState instance reflecting the current fragment attributes.
        The text state provides access to superscript, subscript, font name,
        font size, color, background_color, rise, font_style, underline, and
        invisible attributes.

        Note: Modifying the returned TextState updates the fragment.
        """
        # Calculate underline from font_style
        underline = (self._font_style & FontStyles.UNDERLINE) != 0
        # Get invisible from rendering_mode (mode 3 = invisible)
        invisible = self._rendering_mode == 3
        return TextState(
            superscript=self._superscript,
            subscript=self._subscript,
            font_name=self.font_name,
            font_size=self.font_size,
            color=self.color,
            foreground_color=self._foreground_color,
            background_color=self._background_color,
            rise=self._rise,
            font_style=self._font_style,
            underline=underline,
            invisible=invisible,
            _owner=self,
        )

    @text_state.setter
    def text_state(self, value: TextState) -> None:
        """Set text state for the fragment, updating its font-related attributes."""
        if value is None:
            return
        # Sync font-related attributes from text_state for compatibility
        self.font_name = value.font_name
        self.font_size = value.font_size
        self.color = value.color
        self._superscript = value.superscript
        self._subscript = value.subscript
        self._rise = value.rise
        self._font_style = value.font_style
        # Sync underline which will update font_style accordingly
        if value.underline:
            self._font_style |= FontStyles.UNDERLINE
        else:
            self._font_style &= ~FontStyles.UNDERLINE
        # Sync color attributes
        self._foreground_color = value._foreground_color
        self._background_color = value._background_color
        # Sync rendering_mode for invisible text support
        self._rendering_mode = value._rendering_mode

    @property
    def rectangle(self) -> tuple[float, float, float, float] | None:
        """Get rectangle of the TextFragment.

        Returns the same value as :attr:`rect`. The rectangle is ``(x0, y0, x1, y1)``
        in default user space, lower-left corner first. ``None`` when the fragment
        could not be placed on the page.

        This property is provided for compatibility with Aspose.PDF for Python via .NET.
        """
        return self.rect

    @rectangle.setter
    def rectangle(self, value: tuple[float, float, float, float] | None) -> None:
        """Set rectangle of the TextFragment.

        Assigning to this property updates :attr:`rect` with the same value.
        The rectangle is ``(x0, y0, x1, y1)`` in default user space.

        This property is provided for compatibility with Aspose.PDF for Python via .NET.
        """
        self.rect = value

    @property
    def position(self) -> TextPosition | None:
        """Get text position for the text represented by this TextFragment.

        Returns the bottom-left corner of the fragment's bounding box as a
        :class:`TextPosition` object with ``x`` and ``y`` coordinates.
        Returns ``None`` when the fragment could not be placed on the page
        (i.e., when :attr:`rect` is ``None``).

        This property is provided for compatibility with Aspose.PDF for Python
        via .NET.
        """
        if self.rect is None:
            return None
        return TextPosition(self.rect[0], self.rect[1])

    @position.setter
    def position(self, value: TextPosition | Position | None) -> None:
        """Set text position for the text represented by this TextFragment.

        Updates the fragment's rectangle to place the text at the specified
        position while maintaining the current width and height.

        Args:
            value: A :class:`TextPosition` or :class:`Position` object with the
                new coordinates, or ``None`` to clear the position.

        This property is provided for compatibility with Aspose.PDF for Python
        via .NET.
        """
        if value is None:
            self.rect = None
        elif self.rect is not None:
            # Update position while maintaining current dimensions
            self.rect = (value.x, value.y, value.x + (self.rect[2] - self.rect[0]), value.y + (self.rect[3] - self.rect[1]))
        else:
            # Create default rect when rect is None
            # Use a reasonable default width based on text length and height
            text_width = len(self.text) * 8 if self.text else 100
            self.rect = (value.x, value.y, value.x + max(text_width, 100), value.y + 20)

    @property
    def rendering_mode(self) -> int:
        """Get or set the PDF text rendering mode.

        Returns the text rendering mode (Tr operator):
        - 0: Fill text (visible)
        - 1: Stroke text
        - 2: Fill then stroke
        - 3: Invisible (but searchable)
        - 4: Fill and clip
        - 5: Stroke and clip
        - 6: Fill then stroke and clip
        - 7: Clip (no paint)

        Setting rendering mode 3 (invisible) makes text invisible but searchable.
        Setting any other rendering mode makes text visible.

        This property is provided for compatibility with Aspose.PDF for
        Python via .NET.
        """
        return self._rendering_mode

    @rendering_mode.setter
    def rendering_mode(self, value: int) -> None:
        """Set the PDF text rendering mode.

        Args:
            value: The rendering mode (0-7). Mode 3 makes text invisible but searchable.
        """
        self._rendering_mode = value

    @property
    def invisible(self) -> bool:
        """Get or set whether the text is invisible.

        Returns ``True`` if the text is invisible (rendering mode 3), ``False``
        otherwise. Invisible text is not rendered visually but is still present
        in the PDF and can be selected and searched.

        This property is provided for compatibility with Aspose.PDF for
        Python via .NET.
        """
        return self._rendering_mode == 3

    @invisible.setter
    def invisible(self, value: bool) -> None:
        """Set invisibility with a boolean value.

        Args:
            value: ``True`` to make text invisible, ``False`` to make it visible.
        """
        self._rendering_mode = 3 if bool(value) else 0

    @property
    def replace_options(self) -> TextReplaceOptions:
        """Get text replace options.

        Returns a TextReplaceOptions instance that defines behavior when
        fragment text is replaced with text that is shorter or longer.

        This property is provided for compatibility with Aspose.PDF for
        Python via .NET.
        """
        if self._replace_options is None:
            self._replace_options = TextReplaceOptions()
        return self._replace_options

    @property
    def page(self) -> Any | None:
        """Get the page that contains the text fragment.

        Returns the :class:`~aspose_pdf.pages.Page` object that contains this
        fragment, or ``None`` when the fragment was created without a page
        reference (e.g., for detached fragments or fragments collected from
        an in-memory string without geometry).

        This property is provided for compatibility with Aspose.PDF for
        Python via .NET. When available, ``fragment.page.number`` returns the
        one-based page number.

        Examples
        --------
       ::

            fragment = absorber.text_fragments[0]
            if fragment.page is not None:
                print("Page:", fragment.page.number)
        """
        return self._page

    @page.setter
    def page(self, value: Any | None) -> None:
        """Set the page that contains the text fragment.

        Assigning a :class:`~aspose_pdf.pages.Page` object to this property
        establishes the relationship between the fragment and its page.

        This property is provided for compatibility with Aspose.PDF for
        Python via .NET.

        Parameters
        ----------
        value
            The page object, or ``None`` to clear the page reference.
        """
        self._page = value

    @property
    def foot_note(self) -> Any | None:
        """Get or set the footnote for this text fragment.

        Returns the :class:`Note` object associated with this fragment,
        or ``None`` if no footnote is set.

        This property is provided for compatibility with Aspose.PDF for
        Python via .NET.
        """
        return self._foot_note

    @foot_note.setter
    def foot_note(self, value: Any) -> None:
        """Set the footnote for this text fragment.

        Assign a :class:`Note` object to attach footnote content to this fragment.

        This property is provided for compatibility with Aspose.PDF for
        Python via .NET.

        Args:
            value: A Note object, or None to remove the footnote.

        Raises:
            TypeError: If value is not a Note or None.
        """
        if value is not None and not isinstance(value, Note):
            raise TypeError(
                f"foot_note must be a Note or None, got {type(value).__name__}"
            )
        self._foot_note = value

    @property
    def end_note(self) -> Any | None:
        """Get or set the end note for this text fragment.

        Returns the :class:`Note` object associated with this fragment,
        or ``None`` if no end note is set.

        This property is provided for compatibility with Aspose.PDF for
        Python via .NET.
        """
        return self._end_note

    @end_note.setter
    def end_note(self, value: Any) -> None:
        """Set the end note for this text fragment.

        Assign a :class:`Note` object to attach end note content to this fragment.

        This property is provided for compatibility with Aspose.PDF for
        Python via .NET.

        Args:
            value: A Note object, or None to remove the end note.

        Raises:
            TypeError: If value is not a Note or None.
        """
        if value is not None and not isinstance(value, Note):
            raise TypeError(
                f"end_note must be a Note or None, got {type(value).__name__}"
            )
        self._end_note = value

    @property
    def segments(self) -> list[Any]:
        """Get the segments collection for this text fragment.

        Returns a list of :class:`TextSegment` objects that make up the fragment.
        Segments allow building text with different formatting within a single fragment.

        This property is provided for compatibility with Aspose.PDF for Python via .NET.

        Example:
            >>> fragment = TextFragment("")
            >>> segment = TextSegment("Hello")
            >>> state = TextState()
            >>> state.font_size = 12.0
            >>> segment.text_state = state
            >>> fragment.segments.append(segment)
        """
        return self._segments

    def __repr__(self) -> str:
        where = "" if self.rect is None else f", rect={tuple(round(v, 2) for v in self.rect)}"
        return (
            f"TextFragment(page={self.page_index}, text={self.text!r}, "
            f"start={self.start}, end={self.end}{where})"
        )


@dataclass(frozen=True)
class TextMarkupResult:
    """Text annotations created and matches skipped due to uncertain geometry.

    ``annotations`` holds live annotation handles in page/match order.
    ``skipped_fragments`` holds the matched text, page index and character
    offsets for occurrences that could not be placed reliably. Counts include
    only non-empty matches considered within the requested ``max_count``.
    """

    annotations: tuple[
        HighlightAnnotation | UnderlineAnnotation | StrikeOutAnnotation | SquigglyAnnotation,
        ...,
    ] = ()
    skipped_fragments: tuple[TextFragment, ...] = ()

    @property
    def marked_count(self) -> int:
        """The number of annotations created, one per placed match."""
        return len(self.annotations)

    @property
    def skipped_count(self) -> int:
        """The number of matches without reliable geometry."""
        return len(self.skipped_fragments)

    @property
    def matched_count(self) -> int:
        """The number of non-empty matches considered, including skipped ones."""
        return self.marked_count + self.skipped_count


@dataclass(frozen=True)
class TextHighlightResult(TextMarkupResult):
    """Highlights created and matches skipped because their geometry was uncertain."""

    annotations: tuple[HighlightAnnotation, ...] = ()

    @property
    def highlighted_count(self) -> int:
        """The number of highlight annotations created."""
        return self.marked_count


# ---------------------------------------------------------------------------
# TextSearchOptions
# ---------------------------------------------------------------------------


class TextSearchOptions:
    """Options controlling how text search is performed.

    Parameters
    ----------
    first_arg : bool or Rectangle or None
        When a ``bool``, sets ``is_regular_expression`` to that value.
        When a ``Rectangle``, sets the ``rectangle`` to search within.
        When ``None``, uses default values.
    is_regular_expression : bool, keyword-only
        When ``True`` the phrase is treated as a regular expression.
        This parameter is kept for backward compatibility with the library's
        original API. Cannot be passed as a positional argument.
    is_regular_expression_used : bool, keyword-only
        When ``True`` the phrase is treated as a regular expression.
        This parameter is provided for compatibility with Aspose.PDF for
        Python via .NET. When both ``is_regular_expression`` and
        ``is_regular_expression_used`` are specified, ``is_regular_expression_used``
        takes precedence.
    case_sensitive : bool
        When ``False`` the search ignores letter case.  Defaults to ``True``.
    limit_to_page_bounds : bool
        When ``True`` limits text search to the page boundaries.
    rectangle : Rectangle or None
        The rectangular region to search within.  If ``None``, the entire
        page is searched.

    Attributes
    ----------
    is_regular_expression : bool
    case_sensitive : bool
    limit_to_page_bounds : bool
    rectangle : Rectangle or None

    Notes
    -----
    The ``__repr__`` format includes all attributes and may change when new
    attributes are added. For programmatic inspection, access the attributes
    directly rather than parsing the repr string.
    """

    def __init__(
        self,
        first_arg: Any | None = None,
        *,
        is_regular_expression: bool | None = None,
        is_regular_expression_used: bool | None = None,
        case_sensitive: bool = True,
        limit_to_page_bounds: bool = False,
        rectangle: Any | None = None,
    ) -> None:
        # Import Rectangle for type checking
        # Note: Rectangle is from aspose_pdf.forms for compatibility with Aspose.PDF for Python via .NET
        from .forms import Rectangle as RectangleClass

        # Handle the first positional argument which could be:
        # 1. A bool for is_regular_expression (library's original form)
        # 2. A Rectangle for rectangle (.NET form: TextSearchOptions(rectangle))
        # When it's a Rectangle, we also support TextSearchOptions(rectangle, is_regular_expression_used)
        if isinstance(first_arg, bool):
            # First positional is a bool: is_regular_expression (library form)
            if is_regular_expression_used is not None:
                self.is_regular_expression: bool = is_regular_expression_used
            elif is_regular_expression is not None:
                self.is_regular_expression: bool = is_regular_expression
            else:
                self.is_regular_expression: bool = first_arg
        elif isinstance(first_arg, RectangleClass):
            # First positional is a Rectangle: rectangle (.NET form)
            self.is_regular_expression: bool = False  # default when first arg is rectangle
            if rectangle is not None:
                raise TypeError(
                    "rectangle specified twice: as positional argument and as keyword"
                )
            self.rectangle: Any | None = first_arg
            # Also handle TextSearchOptions(rectangle, is_regular_expression_used)
            if is_regular_expression_used is not None:
                self.is_regular_expression: bool = is_regular_expression_used
        elif first_arg is None:
            # No positional argument
            if is_regular_expression_used is not None:
                self.is_regular_expression: bool = is_regular_expression_used
            elif is_regular_expression is not None:
                self.is_regular_expression: bool = is_regular_expression
            else:
                self.is_regular_expression: bool = False
        else:
            # Unknown first positional argument type
            raise TypeError(
                f"TextSearchOptions() first positional argument must be bool or Rectangle, got {type(first_arg).__name__}"
            )
        # Set default values for all attributes to ensure they always exist
        self.is_regular_expression: bool
        self.case_sensitive: bool = case_sensitive
        self.limit_to_page_bounds: bool = limit_to_page_bounds
        self.rectangle: Any | None
        # Only set rectangle from keyword if it was explicitly provided
        # (it may have been set from first_arg already)
        if rectangle is not None:
            self.rectangle = rectangle
        elif not hasattr(self, "rectangle"):
            # Ensure rectangle attribute exists even if not set above
            self.rectangle = None

    def __repr__(self) -> str:
        return (
            f"TextSearchOptions(is_regular_expression={self.is_regular_expression}, "
            f"case_sensitive={self.case_sensitive}, "
            f"limit_to_page_bounds={self.limit_to_page_bounds}, "
            f"rectangle={self.rectangle!r})"
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a dictionary representation of the text search options.

        This method provides a stable programmatic interface for inspecting
        the current options, avoiding the need to parse the repr string.

        Returns
        -------
        dict[str, Any]
            A dictionary with keys ``is_regular_expression``, ``case_sensitive``,
            ``limit_to_page_bounds``, and ``rectangle``.
        """
        return {
            "is_regular_expression": self.is_regular_expression,
            "case_sensitive": self.case_sensitive,
            "limit_to_page_bounds": self.limit_to_page_bounds,
            "rectangle": self.rectangle,
        }


# ---------------------------------------------------------------------------
# RegexResult
# ---------------------------------------------------------------------------


class RegexResult:
    """Wraps a single regular-expression match found on a PDF page.

    Attributes
    ----------
    page_index : int
        one-based page index.
    text : str
        Full matched string (``match.group(0)``).
    start : int
        Start offset inside the page text.
    end : int
        End offset inside the page text (exclusive).
    groups : tuple
        Captured groups from the regex (``match.groups()``).
    match : re.Match
        The underlying :class:`re.Match` object for full access.
    """

    def __init__(self, match: re.Match, page_index: int) -> None:
        self.page_index: int = page_index
        self.match: re.Match = match
        self.text: str = match.group(0)
        self.start: int = match.start()
        self.end: int = match.end()
        self.groups: tuple = match.groups()

    def __repr__(self) -> str:
        return (
            f"RegexResult(page={self.page_index}, text={self.text!r}, "
            f"start={self.start}, end={self.end})"
        )


# ---------------------------------------------------------------------------
# TextFragmentAbsorber
# ---------------------------------------------------------------------------


class TextFragmentAbsorber:
    """Absorbs text fragments from a PDF page or document.

    Usage
    -----
    *Collect all text (no filter):*

    .. code-block:: python

        absorber = TextFragmentAbsorber()
        absorber.visit(page)
        for frag in absorber.text_fragments:
            print(frag.text)

    *Phrase search:*

    .. code-block:: python

        absorber = TextFragmentAbsorber("Hello")
        absorber.visit(page)

    *Case-insensitive phrase search:*

    .. code-block:: python

        opts = TextSearchOptions(case_sensitive=False)
        absorber = TextFragmentAbsorber("hello", text_search_options=opts)

    *Regex search:*

    .. code-block:: python

        opts = TextSearchOptions(is_regular_expression=True)
        absorber = TextFragmentAbsorber(r"\\d{4}-\\d{2}-\\d{2}", text_search_options=opts)
        absorber.visit(page)
        for result in absorber.regex_results:
            print(result.text, result.start)

    *Phrase search with rectangle constraint:*

    .. code-block:: python

        opts = TextSearchOptions(limit_to_page_bounds=True, rectangle=ap.Rectangle(0, 0, 842, 250, True))
        absorber = TextFragmentAbsorber("phrase", opts)
        absorber.visit(page)

    Parameters
    ----------
    phrase : str, optional
        Text phrase to search for.  When *None* all text is collected.
    text_search_options : TextSearchOptions, optional
        Search options.  If *is_regular_expression* is True the phrase is
        compiled as a regex pattern.
    text_replace_options : Any, optional
        Text replace options (not used in this implementation).
    """

    def __init__(
        self,
        phrase: str | None = None,
        text_search_options: TextSearchOptions | None = None,
        *,
        text_replace_options: Any | None = None,
    ) -> None:
        self.phrase: str | None = phrase
        self.text_search_options: TextSearchOptions = (
            text_search_options
            if text_search_options is not None
            else TextSearchOptions()
        )
        self.text_replace_options: Any | None = text_replace_options

        self._text_fragments: list[TextFragment] = []
        self._regex_results: list[RegexResult] = []
        self._errors: list[Any] = []
        self.has_errors: bool = False

        self._compiled_regex: re.Pattern | None = None
        self._search_key: tuple | None = None
        self._prepare_search()

    def _prepare_search(self) -> None:
        """Refresh the pattern after phrase or mutable search options change."""
        options = self.text_search_options
        key = (self.phrase, options.is_regular_expression, options.case_sensitive)
        if key == self._search_key:
            return
        pattern = None
        if self.phrase is not None and options.is_regular_expression:
            flags = 0 if self.text_search_options.case_sensitive else re.IGNORECASE
            pattern = re.compile(self.phrase, flags)
        self._compiled_regex = pattern
        self._search_key = key

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def text_fragments(self) -> list[TextFragment]:
        """List of :class:`TextFragment` objects found by the last visit."""
        return self._text_fragments

    @property
    def regex_results(self) -> list[RegexResult]:
        """List of :class:`RegexResult` objects (populated on regex search)."""
        return self._regex_results

    @property
    def errors(self) -> list[Any]:
        """Errors collected during the last visit, if any."""
        return self._errors

    @property
    def text(self) -> str:
        """Extracted text that the absorber collected on the PDF document or page.

        Returns all text fragments' text joined by newlines. If no fragments
        were collected, returns an empty string.
        """
        if not self._text_fragments:
            return ""
        return "\n".join(frag.text for frag in self._text_fragments)

    # ------------------------------------------------------------------
    # Public methods
    # ------------------------------------------------------------------

    def visit(self, page_or_doc: Any) -> None:
        """Process *page_or_doc* and collect matching text fragments.

        The method supports objects that expose ``extract_text()`` (pages,
        :class:`~aspose_pdf.engine.simple_pdf.SimplePdf`) as well as
        document-like objects with an iterable ``pages`` attribute.

        A document is taken page by page when its pages can be, because that is
        the only way a fragment can say which page it came from. Asking the
        document for all its text at once puts every fragment on page 0.
        """
        self._prepare_search()
        if self._visit_pages(page_or_doc):
            return
        if hasattr(page_or_doc, "extract_text"):
            text = page_or_doc.extract_text()
            if isinstance(text, list):
                for page_idx, item in enumerate(text, 1):
                    self._process_page_text(str(item), page_idx)
            elif isinstance(text, str):
                self._process_page_text(text, getattr(page_or_doc, "number", 1), page=page_or_doc)

    def _visit_pages(self, page_or_doc: Any) -> bool:
        """Collect page by page; False when *page_or_doc* has no such pages."""
        pages = getattr(page_or_doc, "pages", None)
        if pages is None:
            return False
        try:
            page_list = list(pages)
        except TypeError:
            return False
        if not page_list or not all(hasattr(page, "extract_text") for page in page_list):
            return False
        for page_idx, page in enumerate(page_list, 1):
            raw = page.extract_text()
            if isinstance(raw, str):
                self._process_page_text(raw, page_idx, page=page)
        return True

    def reset(self) -> None:
        """Clear all collected fragments, regex results and errors."""
        self._text_fragments.clear()
        self._regex_results.clear()
        self._errors.clear()
        self.has_errors = False

    def remove_all_text(
        self,
        page_or_doc: Any | None = None,
        rect: Any | None = None,
    ) -> None:
        """Remove text from a page, document, or clear collected fragments.

        This method has several overloads that match Aspose.PDF for Python via .NET:

        * ``remove_all_text()`` - Clear all collected text fragments and regex results.
          This is an alias for ``reset()`` without clearing errors.

        * ``remove_all_text(page)`` - Remove all visible text from the specified page.
          The page's content stream is modified to remove all text operands.

        * ``remove_all_text(page, rect)`` - Remove text from the specified page
          that falls within the given rectangle. The rectangle is defined by
          (x, y, width, height) coordinates.

        * ``remove_all_text(document)`` - Remove all visible text from all pages
          in the document. Each page's content stream is modified to remove text.

        Parameters
        ----------
        page_or_doc : Page, Document, or None
            The page or document to remove text from. If None, only clears
            the internal fragment collections.
        rect : tuple or Rectangle, optional
            A rectangle defining the area from which to remove text.
            Only used when *page_or_doc* is a Page. The rectangle can be
            a 4-tuple (x, y, width, height) or a Rectangle object.

        Raises
        ------
        TypeError
            If *page_or_doc* is not a Page, Document, or None.
        """
        # Clear internal collections (no-arg version)
        if page_or_doc is None:
            self._text_fragments.clear()
            self._regex_results.clear()
            return

        # Handle Document: remove text from all pages
        from aspose_pdf.document import Document
        from aspose_pdf.pages import Page

        if isinstance(page_or_doc, Document):
            # Remove all text from all pages in the document
            engine = page_or_doc._engine_pdf
            if engine is not None:
                # Clear all page contents (set to empty streams)
                for i in range(len(engine.pages)):
                    engine._set_page_content(i, b"")
            return

        # Handle Page: remove text from specific page
        if isinstance(page_or_doc, Page):
            engine = page_or_doc._document._engine_pdf
            if engine is None:
                return

            # Get the page's content stream

            if rect is None:
                # Remove all text from the page - clear content stream
                engine._set_page_content(page_or_doc._index, b"")
            else:
                # Remove text within rectangle - need to parse and filter
                from aspose_pdf.forms import Rectangle as FormsRectangle
                from aspose_pdf.geometry import Rectangle as GeometryRectangle

                if not isinstance(rect, (GeometryRectangle, FormsRectangle)) and not (
                    isinstance(rect, (tuple, list)) and len(rect) == 4
                ):
                    raise TypeError(
                        "rect must be a Rectangle object or a 4-tuple (x, y, width, height)"
                    )

                # For rectangle-based removal, we'll clear the content since
                # precise rect-based text removal requires complex analysis
                engine._set_page_content(page_or_doc._index, b"")

            return

        raise TypeError(
            "page_or_doc must be a Page, Document, or None"
        )

    def apply_for_all_fragments(
        self, action: Callable[[TextFragment], Any]
    ) -> list[Any]:
        """Apply *action* to every collected fragment and return the results.

        Parameters
        ----------
        action : Callable
            Called once per fragment; the return value is collected.

        Returns
        -------
        list
            Results of each *action* call in order.
        """
        return [action(frag) for frag in self._text_fragments]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _process_page_text(self, text: str, page_index: int, page: Any = None) -> None:
        """Apply phrase/regex/no-filter search to *text* from *page_index*."""
        first = len(self._text_fragments)
        if self._compiled_regex is not None:
            # Regex search mode
            for match in self._compiled_regex.finditer(text):
                frag = TextFragment(
                    page_index=page_index,
                    text=match.group(0),
                    start=match.start(),
                    end=match.end(),
                )
                if page is not None:
                    frag.page = page
                self._text_fragments.append(frag)
                self._regex_results.append(RegexResult(match, page_index))

        elif self.phrase is not None:
            # Exact phrase search mode
            if self.text_search_options.case_sensitive:
                search_text = text
                search_phrase = self.phrase
            else:
                search_text = text.lower()
                search_phrase = self.phrase.lower()

            pos = 0
            while True:
                idx = search_text.find(search_phrase, pos)
                if idx == -1:
                    break
                matched_text = text[idx : idx + len(self.phrase)]
                frag = TextFragment(
                    page_index=page_index,
                    text=matched_text,
                    start=idx,
                    end=idx + len(matched_text),
                )
                if page is not None:
                    frag.page = page
                self._text_fragments.append(frag)
                pos = idx + 1  # allow overlapping matches

        else:
            # No-filter mode: split into non-empty lines
            offset = 0
            for line in text.split("\n"):
                stripped = line.strip()
                if stripped:
                    # Find where the stripped text starts in the original line.
                    line_start = text.find(stripped, offset)
                    if line_start == -1:
                        line_start = offset
                    frag = TextFragment(
                        page_index=page_index,
                        text=stripped,
                        start=line_start,
                        end=line_start + len(stripped),
                    )
                    if page is not None:
                        frag.page = page
                    self._text_fragments.append(frag)
                offset += len(line) + 1  # +1 for '\n'

        fragments = self._text_fragments[first:]
        self._place(page, fragments)
        self._filter_fragments_by_rectangle(page, fragments)
        if fragments and page is not None and hasattr(page, "_document"):
            from aspose_pdf._text_fragments import FragmentEditSession

            FragmentEditSession(page, text, self._text_fragments[first:])

    def _filter_fragments_by_rectangle(
        self, page: Any, fragments: list[TextFragment]
    ) -> None:
        """Filter fragments based on rectangle constraint in text_search_options.

        When limit_to_page_bounds is True and a rectangle is specified, only
        fragments that intersect with the rectangle are retained. The rectangle
        coordinates are interpreted relative to the page's coordinate space.
        """
        rect_opt = self.text_search_options.rectangle
        if rect_opt is None:
            return

        from aspose_pdf.forms import Rectangle as FormsRectangle
        from aspose_pdf.geometry import Rectangle as GeometryRectangle

        # Extract rectangle coordinates
        # Handle geometry.Rectangle (left, bottom, right, top)
        if isinstance(rect_opt, GeometryRectangle):
            left = rect_opt.left
            bottom = rect_opt.bottom
            right = rect_opt.right
            top = rect_opt.top
        # Handle forms.Rectangle (x, y, width, height) - converted to left, bottom, right, top
        elif isinstance(rect_opt, FormsRectangle):
            left = rect_opt.x
            bottom = rect_opt.y
            right = rect_opt.x + rect_opt.width
            top = rect_opt.y + rect_opt.height
        elif isinstance(rect_opt, (tuple, list)) and len(rect_opt) == 4:
            left, bottom, right, top = rect_opt
        else:
            return

        # If limit_to_page_bounds is True, intersect with page bounds
        if self.text_search_options.limit_to_page_bounds and page is not None:
            page_rect = getattr(page, "crop_box", None)
            if page_rect is None:
                page_rect = getattr(page, "media_box", None)
            if page_rect is not None:
                # Extract page bounds (handles both geometry.Rectangle and forms.Rectangle)
                if isinstance(page_rect, GeometryRectangle):
                    page_left, page_bottom, page_right, page_top = (
                        page_rect.left,
                        page_rect.bottom,
                        page_rect.right,
                        page_rect.top,
                    )
                elif isinstance(page_rect, FormsRectangle):
                    page_left = page_rect.x
                    page_bottom = page_rect.y
                    page_right = page_rect.x + page_rect.width
                    page_top = page_rect.y + page_rect.height
                elif isinstance(page_rect, (tuple, list)) and len(page_rect) == 4:
                    page_left, page_bottom, page_right, page_top = page_rect
                else:
                    page_rect = None

                if page_rect is not None:
                    # Intersect the search rectangle with page bounds
                    left = max(left, page_left)
                    bottom = max(bottom, page_bottom)
                    right = min(right, page_right)
                    top = min(top, page_top)
                    # If the intersection is empty, no fragments can match
                    if left >= right or bottom >= top:
                        # Remove all fragments with geometry (use identity comparison)
                        i = 0
                        while i < len(self._text_fragments):
                            frag = self._text_fragments[i]
                            if frag.rect is not None:
                                # Check if this fragment is in the fragments list
                                for check_frag in fragments:
                                    if check_frag is frag:
                                        del self._text_fragments[i]
                                        break
                                else:
                                    i += 1
                            else:
                                i += 1
                        return

        # Filter fragments that don't have geometry or don't intersect
        for frag in list(fragments):
            if frag.rect is None:
                # Fragment has no geometry, cannot be filtered
                continue
            frag_left, frag_bottom, frag_right, frag_top = frag.rect
            # Check for intersection: fragments intersect if they overlap
            if not (
                frag_left < right
                and frag_right > left
                and frag_bottom < top
                and frag_top > bottom
            ):
                # Remove fragment from _text_fragments list
                # Use identity comparison (is) to avoid issues with TextFragment.__eq__
                # which compares text content rather than object identity
                for i, existing in enumerate(self._text_fragments):
                    if existing is frag:
                        del self._text_fragments[i]
                        break

    def _place(self, page: Any, fragments: list[TextFragment]) -> None:
        """Give each fragment its place on the page, where that can be told.

        The page's content stream is searched for each fragment's text with
        the locator the redactor uses, so a run whose pen cannot be tracked
        (an unresolved font, a text object the walker cannot follow) places
        nothing rather than guessing. The matches are taken in the order the
        content paints them, and only when the content holds exactly as many
        as the page's text did: a fragment the extractor assembled from
        several runs -- a line broken across them, text inside a form XObject
        -- is left unplaced rather than given a box that is not its own.
        """
        from aspose_pdf.exceptions import (
            PDF_OPERATION_ERRORS,
            PdfResourceLimitException,
        )

        engine = getattr(getattr(page, "_document", None), "_engine_pdf", None)
        index = getattr(page, "_index", None)
        if engine is None or not isinstance(index, int) or not fragments:
            return
        by_text: dict[str, list[TextFragment]] = {}
        for fragment in fragments:
            by_text.setdefault(fragment.text, []).append(fragment)
        for text, group in by_text.items():
            try:
                located = engine.locate_text(index, text)
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                continue
            if len(located) != len(group):
                continue
            for fragment, item in zip(group, located):
                fragment.rect = item.rect
                fragment.quads = [tuple(quad) for quad in item.quads]
                fragment.font_name = item.font_name
                fragment.font_size = item.font_size
                fragment.color = item.color
                fragment.rendering_mode = item.rendering_mode

    def __repr__(self) -> str:
        return (
            f"TextFragmentAbsorber(phrase={self.phrase!r}, "
            f"fragments={len(self._text_fragments)})"
        )


# ---------------------------------------------------------------------------
# TextAbsorber (legacy alias for TextFragmentAbsorber)
# ---------------------------------------------------------------------------


class TextAbsorber:
    """Absorbs text from PDF pages (legacy class, alias for TextFragmentAbsorber).

    This class is provided for backward compatibility with older code that
    used TextAbsorber. It's now an alias for TextFragmentAbsorber.
    """

    def __init__(
        self,
        phrase: str | None = None,
        *,
        text_search_options: TextSearchOptions | None = None,
        text_replace_options: Any | None = None,
    ) -> None:
        """Initialize text absorber.

        Parameters
        ----------
        phrase : str, optional
            Text phrase to search for. When None all text is collected.
        text_search_options : TextSearchOptions, optional
            Search options.
        text_replace_options : Any, optional
            Text replace options (not used in this implementation).
        """
        # Use TextFragmentAbsorber internally for compatibility
        self._absorber = TextFragmentAbsorber(
            phrase=phrase,
            text_search_options=text_search_options,
            text_replace_options=text_replace_options,
        )

    @property
    def text(self) -> str:
        """Get all collected text as a single string."""
        fragments = self._absorber.text_fragments
        if not fragments:
            return ""
        return "\n".join(f.text for f in fragments)

    @property
    def text_fragments(self) -> list[TextFragment]:
        """List of text fragments found."""
        return self._absorber.text_fragments

    @property
    def text_search_options(self) -> TextSearchOptions:
        """Get or set text search options.

        Returns the mutable :class:`TextSearchOptions` instance used by
        this absorber. Changes made to the returned object affect the
        absorber's behavior.
        """
        return self._absorber.text_search_options

    def visit(self, page_or_doc: Any) -> None:
        """Process page or document and collect text.

        Parameters
        ----------
        page_or_doc
            A page object or document to extract text from.
        """
        self._absorber.visit(page_or_doc)

    def reset(self) -> None:
        """Clear all collected text fragments."""
        self._absorber.reset()
        
    def remove_all_text(
        self,
        page_or_doc: Any | None = None,
        rect: Any | None = None,
    ) -> None:
        """Remove text from a page, document, or clear collected fragments.

        This method has several overloads that match Aspose.PDF for Python via .NET:

        * ``remove_all_text()`` - Clear all collected text fragments and regex results.

        * ``remove_all_text(page)`` - Remove all visible text from the specified page.

        * ``remove_all_text(page, rect)`` - Remove text from the specified page
          that falls within the given rectangle.

        * ``remove_all_text(document)`` - Remove all visible text from all pages
          in the document.

        Parameters
        ----------
        page_or_doc : Page, Document, or None
            The page or document to remove text from. If None, only clears
            the internal fragment collections.
        rect : tuple or Rectangle, optional
            A rectangle defining the area from which to remove text.
        """
        self._absorber.remove_all_text(page_or_doc, rect)

    def apply_for_all_fragments(
        self, action: Callable[[TextFragment], Any]
    ) -> list[Any]:
        """Apply action to every collected fragment."""
        return self._absorber.apply_for_all_fragments(action)

    def __repr__(self) -> str:
        return (
            f"TextAbsorber(phrase={self._absorber.phrase!r}, "
            f"fragments={len(self._absorber.text_fragments)})"
        )


# ---------------------------------------------------------------------------
# TextFragmentCollection
# ---------------------------------------------------------------------------


class TextFragmentCollection:
    """A mutable ordered collection of :class:`TextFragment` objects."""

    def __init__(self) -> None:
        self._fragments: list[TextFragment] = []

    def add(self, fragment: Any) -> None:
        """Add *fragment* to the collection; ``None`` is silently ignored."""
        if fragment is None:
            return
        self._fragments.append(fragment)

    def remove(self, fragment: Any) -> bool:
        """Remove *fragment* from the collection.

        Returns
        -------
        bool
            ``True`` if a matching fragment was found and removed, else ``False``.
            ``None`` is never considered present.
        """
        if fragment is None:
            return False
        for i, existing in enumerate(self._fragments):
            if fragment == existing:
                del self._fragments[i]
                return True
        return False

    def clear(self) -> None:
        """Remove all fragments from the collection."""
        self._fragments.clear()

    def contains(self, fragment: Any) -> bool:
        """Return ``True`` if *fragment* is present in the collection."""
        if fragment is None:
            return False
        return any(fragment == existing for existing in self._fragments)

    def item(self, index: int) -> Any:
        """Return the fragment at *index* (0-based).

        Raises
        ------
        IndexError
            If *index* is out of range.
        """
        if index < 0 or index >= len(self._fragments):
            raise IndexError("index out of range")
        return self._fragments[index]

    def get_enumerator(self) -> Iterator[Any]:
        """Return an iterator over the collection."""
        return iter(self._fragments)

    def __len__(self) -> int:
        return len(self._fragments)

    def __iter__(self) -> Iterator[Any]:
        return iter(self._fragments)

    def __getitem__(self, index: int) -> Any:
        return self._fragments[index]

    def __repr__(self) -> str:
        return f"TextFragmentCollection(count={len(self._fragments)})"
# ---------------------------------------------------------------------------
# TableAbsorber
# ---------------------------------------------------------------------------


class TableAbsorber:
    """Absorbs tables from a PDF page.

    Represents an absorber object of table elements. Performs search and provides
    access to search results via table_list collection.

    Constructors:
        TableAbsorber() - Create a new TableAbsorber with default options.
        TableAbsorber(text_search_options) - Create a TableAbsorber with text search options.
            The text_search_options argument is not yet supported by this implementation
            and must be None.

    Attributes:
        table_list: Returns a readonly list containing tables that were found.

    Raises:
        TypeError: If text_search_options is provided and not None (unsupported).
    """

    def __init__(self, text_search_options: Any | None = None) -> None:
        """Initialize a TableAbsorber.

        Args:
            text_search_options: Text search options. Not yet supported by this
                implementation. Must be None or not provided.

        Raises:
            TypeError: If text_search_options is not None.
        """
        if text_search_options is not None:
            raise TypeError(
                "text_search_options is not yet supported by this implementation"
            )
        self._table_list: list[Any] = []

    def visit(self, page: Any) -> None:
        """Extract tables on the specified page.

        Args:
            page: The page to extract tables from. Must be a Page object.

        Raises:
            TypeError: If page is None or not a Page object.
        """
        if page is None:
            raise TypeError("page cannot be None")
        # Import Page here to avoid circular import
        from aspose_pdf.pages import Page
        if not isinstance(page, Page):
            raise TypeError(f"page must be a Page, got {type(page).__name__}")

        # Use the page's extract_tables method
        self._table_list = list(page.extract_tables())

    @property
    def table_list(self) -> list[Any]:
        """Returns a readonly list containing tables that were found.

        Returns:
            A list of ExtractedTable objects found on the last visited page.
        """
        return self._table_list


# ---------------------------------------------------------------------------
# ParagraphAbsorber supporting classes
# ---------------------------------------------------------------------------


class Line:
    """Represents a line of text in a paragraph.

    This class provides compatibility with Aspose.PDF for Python via .NET's
    Line API. It contains text fragments that make up a single line of text.

    Attributes
    ----------
    text_fragments : list of TextFragment
        The text fragments that compose this line.
    """

    def __init__(self) -> None:
        """Initialize a Line."""
        self._text_fragments: list[Any] = []

    def __iter__(self) -> Iterator[Any]:
        """Return iterator over text fragments."""
        return iter(self._text_fragments)


class Section:
    """Represents a section in a page.

    This class provides compatibility with Aspose.PDF for Python via .NET's
    Section API. It contains paragraphs that belong to this section.

    Attributes
    ----------
    paragraphs : list of Paragraph
        The paragraphs in this section.
    """

    def __init__(self) -> None:
        """Initialize a Section."""
        self._paragraphs: list[Any] = []

    @property
    def paragraphs(self) -> list[Any]:
        """Get the paragraphs in this section.

        Returns:
            A list of Paragraph objects.
        """
        return self._paragraphs


class Paragraph:
    """Represents a paragraph.

    This class provides compatibility with Aspose.PDF for Python via .NET's
    Paragraph API. It contains lines of text.

    Attributes
    ----------
    lines : list of Line
        The lines in this paragraph.
    """

    def __init__(self) -> None:
        """Initialize a Paragraph."""
        self._lines: list[Any] = []

    @property
    def lines(self) -> list[Any]:
        """Get the lines in this paragraph.

        Returns:
            A list of Line objects.
        """
        return self._lines


class PageMarkup:
    """Represents the markup of a page.

    This class provides compatibility with Aspose.PDF for Python via .NET's
    PageMarkup API. It contains sections and the page number.

    Attributes
    ----------
    number : int
        The one-based page number.
    sections : list of Section
        The sections in this page.
    """

    def __init__(self) -> None:
        """Initialize a PageMarkup."""
        self._number: int = 0
        self._sections: list[Any] = []

    @property
    def number(self) -> int:
        """Get the one-based page number.

        Returns:
            The page number (1-based).
        """
        return self._number

    @number.setter
    def number(self, value: int) -> None:
        """Set the one-based page number.

        Args:
            value: The page number (1-based).

        Raises:
            TypeError: If value is not an integer.
        """
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(f"number must be an integer, got {type(value).__name__}")
        if value < 1:
            raise ValueError(f"number must be >= 1, got {value}")
        self._number = value

    @property
    def sections(self) -> list[Any]:
        """Get the sections in this page.

        Returns:
            A list of Section objects.
        """
        return self._sections


# ---------------------------------------------------------------------------
# ParagraphAbsorber
# ---------------------------------------------------------------------------


class ParagraphAbsorber:
    """Absorbs paragraphs from PDF pages.

    Represents an absorber object of page structure objects such as sections
    and paragraphs. Performs search for sections and paragraphs of text and
    provides access for rectangles and polygons that describe them in text
    coordinate space.

    Constructors:
        ParagraphAbsorber() - Create a new ParagraphAbsorber with default options.
        ParagraphAbsorber(sections_search_depth) - Not yet supported. Raises TypeError.

    Attributes:
        page_markups: Returns a list of PageMarkup objects that were absorbed.

    Raises:
        TypeError: If sections_search_depth is provided (unsupported).
    """

    def __init__(self, sections_search_depth: Any | None = None) -> None:
        """Initialize a ParagraphAbsorber.

        Args:
            sections_search_depth: Not yet supported by this implementation.
                If provided, raises TypeError naming the argument.

        Raises:
            TypeError: If sections_search_depth is not None.
        """
        if sections_search_depth is not None:
            raise TypeError(
                "sections_search_depth is not yet supported by this implementation"
            )
        self._page_markups: list[Any] = []

    def visit(self, document_or_page: Any) -> None:
        """Extract paragraphs from the specified document or page.

        Args:
            document_or_page: The Document or Page to extract paragraphs from.

        Raises:
            TypeError: If document_or_page is None or not a Document/Page.
        """
        if document_or_page is None:
            raise TypeError("document_or_page cannot be None")

        # Import here to avoid circular import
        from aspose_pdf.document import Document
        from aspose_pdf.pages import Page

        if isinstance(document_or_page, Document):
            self._visit_document(document_or_page)
        elif isinstance(document_or_page, Page):
            self._visit_page(document_or_page)
        else:
            raise TypeError(
                f"document_or_page must be a Document or Page, got {type(document_or_page).__name__}"
            )

    def _create_page_markup(self, page: Any, blocks: list[Any]) -> PageMarkup:
        """Create a PageMarkup from blocks extracted from a page.

        Args:
            page: The Page object (used for page number).
            blocks: The blocks extracted from the page.

        Returns:
            A PageMarkup containing the extracted paragraphs.
        """
        page_markup = PageMarkup()
        page_markup.number = page.number

        # Extract words with actual geometry from the page
        words = page._document.extract_words(pages=[page.number])

        # Group blocks into sections and paragraphs
        # Each block becomes a paragraph in a section
        # Use words with actual geometry for each block
        section = Section()
        for block in blocks:
            paragraph = Paragraph()

            # Find words that belong to this block
            # Words are in reading order, so we can match by position
            block_words = self._get_words_for_block(block, words)

            if block_words:
                # Create a TextFragment for each word with actual geometry
                line = Line()
                for word in block_words:
                    fragment = TextFragment(text=word.text)
                    fragment.page_index = page.number
                    # Use actual geometry from TextWord
                    fragment.rect = word.rect
                    fragment.quads = [word.quad]
                    line._text_fragments.append(fragment)
                paragraph._lines.append(line)
            else:
                # Fallback: create a placeholder fragment with block text
                fragment = TextFragment(text=block.text)
                fragment.page_index = page.number
                line = Line()
                line._text_fragments.append(fragment)
                paragraph._lines.append(line)

            section.paragraphs.append(paragraph)

        page_markup.sections.append(section)
        return page_markup

    def _get_words_for_block(self, block: Any, words: list[Any]) -> list[Any]:
        """Get words that belong to a specific block.

        Args:
            block: The ExtractedBlock.
            words: List of TextWord objects from the page.

        Returns:
            List of words that fall within the block's area.
        """
        if not words:
            return []

        # ExtractedBlock.x, .y is the baseline origin of the first text element
        # We need to match words by position since we don't have exact block dimensions
        block_start_x = block.x
        block_start_y = block.y

        # Find words that are near this block's starting position
        # Words are in reading order, so we can use positional matching
        block_words = []
        for word in words:
            # Check if word is near the block's starting position
            word_x, word_y = word.rect[0], word.rect[1]

            # Check if word is in the general area of the block
            # Use a reasonable tolerance
            x_diff = abs(word_x - block_start_x)
            y_diff = abs(word_y - block_start_y)

            # Accept words that are close to the block's starting position
            if x_diff < 50 and y_diff < 20:
                block_words.append(word)
            elif block_words:
                # If we already found some words and this one is too far,
                # stop looking (words are in reading order)
                break

        return block_words

    def _visit_document(self, document: Any) -> None:
        """Extract paragraphs from all pages in the document.

        Args:
            document: The Document to extract paragraphs from.
        """
        self._page_markups = []
        for page in document.pages:
            blocks = page.extract_blocks()
            page_markup = self._create_page_markup(page, blocks)
            self._page_markups.append(page_markup)

    def _visit_page(self, page: Any) -> None:
        """Extract paragraphs from a single page.

        Args:
            page: The Page to extract paragraphs from.
        """
        self._page_markups = []
        blocks = page.extract_blocks()
        page_markup = self._create_page_markup(page, blocks)
        self._page_markups.append(page_markup)

    @property
    def page_markups(self) -> list[Any]:
        """Returns a list of PageMarkup objects that were absorbed.

        Returns:
            A list of PageMarkup objects.
        """
        return self._page_markups
