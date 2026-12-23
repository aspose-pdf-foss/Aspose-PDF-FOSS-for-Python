"""Flowing text: paragraphs wrapped to a width, and placed on a page.

Until now authored text was placed one string at a time at one point, and
wrapping it meant measuring the font yourself -- or passing
``layout=TextLayoutOptions(...)`` to :meth:`Page.add_text`, which shapes with
HarfBuzz and so needs both an embedded font and the optional ``text-layout``
extra. A text block is the plain case: wrap to a measure, align the lines, and
carry on to the next page when the room runs out, with nothing to install::

    from aspose_pdf import Document, PageSize, TextBlock

    block = TextBlock(width=440, font_size=11, alignment="justify")
    block.add_paragraph("Of Man's first disobedience, and the fruit", tag="H1",
                        font_size=18, alignment="center", space_after=12)
    block.add_paragraph(long_text, first_line_indent=18)

    with Document() as document:
        page = document.pages.add(PageSize.A4)
        end = page.add_text_block(block, 72, 740)
        document.save("essay.pdf")

``x``/``y`` are the top-left corner of the first line's measure, with ``y``
counting up from the bottom of the page as everywhere else in the package, and
everything is in points. The return value says where the text ended, so the next
thing on the page knows where to go.

A plain string is one paragraph, and a **blank line starts a new one** -- the
convention of every plain-text format there is. A single newline stays a hard
break inside the paragraph it is in.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from aspose_pdf.pages import Page

from aspose_pdf.exceptions import PdfValidationException
from aspose_pdf.tables import BorderInfo

__all__ = ["FloatingBox", "MarginInfo", "PageInfo", "Paragraph", "TextBlock"]

#: How a paragraph's lines sit across the measure. ``justify`` spreads every
#: line but the last of each hard-break segment; see :mod:`.engine.text_blocks`.
_ALIGNMENTS = ("left", "center", "centre", "right", "justify")


def _measurement(
    value: Any, name: str, *, allow_zero: bool = True, allow_negative: bool = False
) -> float:
    """*value* as a finite number of points, refused when it cannot be one."""
    if isinstance(value, bool):
        raise PdfValidationException(f"{name} must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise PdfValidationException(f"{name} must be a number") from None
    if number != number or number in (float("inf"), float("-inf")):
        raise PdfValidationException(f"{name} must be finite")
    if not allow_negative and number < 0:
        raise PdfValidationException(f"{name} must not be negative")
    if number == 0 and not allow_zero:
        raise PdfValidationException(f"{name} must be above zero")
    return number


def _alignment(value: Any, name: str = "alignment") -> str | None:
    """One of :data:`_ALIGNMENTS`, normalised, or ``None`` when nothing said."""
    if value is None:
        return None
    key = str(value).strip().lower()
    if key not in _ALIGNMENTS:
        raise PdfValidationException(
            f"{name} is one of: " + ", ".join(sorted(set(_ALIGNMENTS)))
        )
    return "center" if key == "centre" else key


def _line_count(value: Any, name: str) -> int | None:
    """Validate an optional positive, finite, whole number of lines."""
    if value is None:
        return None
    try:
        number = _measurement(value, name, allow_zero=False)
    except OverflowError:
        raise PdfValidationException(f"{name} must be finite") from None
    if number != int(number):
        raise PdfValidationException(f"{name} must be a whole number of lines")
    return int(number)


def _split_paragraphs(text: str) -> list[str]:
    """*text* cut into paragraphs at blank lines.

    A single newline is left where it is -- the wrap treats it as a hard break
    inside the paragraph -- while a run of two or more ends the paragraph. Text
    that is nothing but whitespace is one empty paragraph rather than none, so
    that a block built from it still occupies the room it was given.
    """
    normalised = str(text).replace("\r\n", "\n").replace("\r", "\n")
    paragraphs: list[str] = []
    current: list[str] = []
    for line in normalised.split("\n"):
        if line.strip():
            current.append(line)
        elif current:
            paragraphs.append("\n".join(current))
            current = []
    if current:
        paragraphs.append("\n".join(current))
    return paragraphs or [""]


@dataclass
class Paragraph:
    """One paragraph: what it says, and how it differs from the block.

    Every style is ``None`` by default, which means *take the block's* -- so a
    block is styled once and a paragraph only says where it departs from it.
    ``space_before``/``space_after`` are added to the block's ``paragraph_gap``
    rather than replacing it, since the gap is about the space *between*
    paragraphs and these are about this one.

    Page-breaking controls:

    - ``keep_together``: move the whole paragraph rather than split it when it fits.
    - ``widow_lines``: minimum lines before a page break within this paragraph.
    - ``orphan_lines``: minimum lines after a page break within this paragraph.
    - ``keep_with_next``: keep a paragraph with the start of the following one.

    Line counts default to ``None`` (unrestricted). Linked paragraph chains are
    kept whole when they fit a fresh page; long paragraphs can still split.
    Constraints that cannot fit a fresh page are relaxed to keep text within
    the page bounds. Spacing before a paragraph is not repeated on continuation
    pages.
    """

    text: str = ""
    alignment: str | None = None
    font_name: str | None = None
    font_size: float | None = None
    text_color: Any = None
    line_height: float | None = None
    space_before: float = 0.0
    space_after: float = 0.0
    first_line_indent: float | None = None
    left_indent: float = 0.0
    right_indent: float = 0.0
    #: Structure type for the paragraph, or ``None`` to leave it untagged.
    #: ``"H1"``, ``"Lbl"`` and the rest of ISO 32000-1 Table 333 all work.
    tag: str | None = "P"
    #: Keep the paragraph whole when possible; oversized paragraphs still split.
    keep_together: bool = False
    #: Minimum lines in the fragment before a page break; None is unrestricted.
    widow_lines: int | None = None
    #: Minimum lines in the fragment after a page break; None is unrestricted.
    orphan_lines: int | None = None
    #: Keep the paragraph with the start of the next; chains move whole when possible.
    keep_with_next: bool = False

    def __post_init__(self) -> None:
        self.text = "" if self.text is None else str(self.text)
        self.alignment = _alignment(self.alignment)
        if self.font_size is not None:
            self.font_size = _measurement(
                self.font_size, "font_size", allow_zero=False
            )
        if self.line_height is not None:
            self.line_height = _measurement(
                self.line_height, "line_height", allow_zero=False
            )
        self.space_before = _measurement(self.space_before, "space_before")
        self.space_after = _measurement(self.space_after, "space_after")
        if self.first_line_indent is not None:
            # A negative first-line indent is a hanging indent, which is how a
            # dictionary entry or a bibliography is set.
            self.first_line_indent = _measurement(
                self.first_line_indent, "first_line_indent", allow_negative=True
            )
        self.left_indent = _measurement(self.left_indent, "left_indent")
        self.right_indent = _measurement(self.right_indent, "right_indent")
        self.keep_together = bool(self.keep_together)
        self.widow_lines = _line_count(self.widow_lines, "widow_lines")
        self.orphan_lines = _line_count(self.orphan_lines, "orphan_lines")
        self.keep_with_next = bool(self.keep_with_next)


@dataclass
class TextBlock:
    """Paragraphs ready to be placed on a page, with the styles they share.

    ``text`` takes a string (one paragraph per blank-line-separated block), a
    sequence of strings, or :class:`Paragraph` objects -- or build it up with
    :meth:`add_paragraph`.

    ``width`` is the measure the lines wrap to. Without one the block uses the
    room between where it is placed and the right edge of the page, which is
    what a page of running text wants.

    ``font_name`` picks one of the standard 14 fonts and ``font`` embeds a
    Unicode font instead, exactly as for a :class:`~aspose_pdf.Table`.
    """

    text: Any = ""
    width: float | None = None
    font_name: str = "Helvetica"
    font_size: float = 11.0
    font: Any = None
    text_color: Any = (0.0, 0.0, 0.0)
    alignment: str = "left"
    line_height: float | None = None
    #: Space between one paragraph and the next, on top of their own
    #: ``space_after``/``space_before``.
    paragraph_gap: float = 0.0
    first_line_indent: float = 0.0

    #: Filled from *text*; append to it directly or through
    #: :meth:`add_paragraph`.
    paragraphs: list[Paragraph] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.paragraphs = [
            item if isinstance(item, Paragraph) else Paragraph(str(item))
            for item in self.paragraphs
        ]
        if isinstance(self.text, Paragraph):
            self.paragraphs.append(self.text)
        elif isinstance(self.text, (bytes, bytearray)):
            raise PdfValidationException("text is a string, not bytes")
        elif isinstance(self.text, str):
            if self.text.strip():
                self.paragraphs.extend(
                    Paragraph(part) for part in _split_paragraphs(self.text)
                )
        elif isinstance(self.text, Sequence):
            for item in self.text:
                self.paragraphs.append(
                    item if isinstance(item, Paragraph) else Paragraph(str(item))
                )
        elif self.text is not None:
            raise PdfValidationException(
                "text is a string, a Paragraph, or a sequence of either"
            )
        self.text = ""

        if self.width is not None:
            self.width = _measurement(self.width, "width", allow_zero=False)
        self.font_size = _measurement(self.font_size, "font_size", allow_zero=False)
        if self.line_height is not None:
            self.line_height = _measurement(
                self.line_height, "line_height", allow_zero=False
            )
        self.paragraph_gap = _measurement(self.paragraph_gap, "paragraph_gap")
        self.first_line_indent = _measurement(
            self.first_line_indent, "first_line_indent", allow_negative=True
        )
        self.alignment = _alignment(self.alignment) or "left"

    # -- building ----------------------------------------------------------

    def add_paragraph(self, text: Any = "", **options: Any) -> Paragraph:
        """Append a paragraph and return it.

        *text* is a string, or a :class:`Paragraph` that carries its own
        options.
        """
        if isinstance(text, Paragraph):
            if options:
                raise PdfValidationException(
                    "A Paragraph carries its own options; pass one or the other"
                )
            self.paragraphs.append(text)
            return text
        paragraph = Paragraph(str(text), **options)
        self.paragraphs.append(paragraph)
        return paragraph

    def add_paragraphs(self, text: str, **options: Any) -> list[Paragraph]:
        """Append one paragraph per blank-line-separated block of *text*."""
        return [
            self.add_paragraph(part, **options) for part in _split_paragraphs(text)
        ]

    def remove_paragraph(self, index: int) -> Paragraph:
        """Remove and return the paragraph at the given index.

        Supports negative indices (e.g., -1 for the last paragraph).
        Raises IndexError if the index is out of range.
        """
        return self.paragraphs.pop(index)

    @property
    def is_empty(self) -> bool:
        """Whether there is nothing here that would put a mark on a page."""
        return not any(paragraph.text.strip() for paragraph in self.paragraphs)


class _FloatingBoxParagraphsCollection:
    """Collection of paragraph-like elements for a FloatingBox.

    This class provides an add() method for adding paragraphs to a FloatingBox,
    matching Aspose.PDF for Python via .NET's API where box.paragraphs.add(...) is used.
    """

    __slots__ = ("_items", "_owner")

    def __init__(self, owner: FloatingBox) -> None:
        self._items: list[Any] = []
        self._owner = owner

    def add(self, item: Any) -> None:
        """Add a paragraph or text fragment to the floating box.

        Args:
            item: The Paragraph, TextFragment, or other paragraph-like object to add.
        """
        self._items.append(item)

    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self):
        return iter(self._items)

    def __getitem__(self, index):
        return self._items[index]

    def __setitem__(self, index, value):
        self._items[index] = value

    def __delitem__(self, index):
        del self._items[index]


class FloatingBox:
    """A floating box container for paragraph-like content.

    This class provides compatibility with Aspose.PDF for Python via .NET's
    FloatingBox API. It is a container that can hold paragraphs and be added
    to a page.

    Attributes:
        border: BorderInfo object for the box border.
        is_need_repeating: Boolean indicating if the box should repeat.
        paragraphs: Collection of paragraphs in the box.
    """

    def __init__(self, width: float | None = None, height: float | None = None) -> None:
        """Initialize a FloatingBox.

        Supports both Aspose.PDF for Python via .NET API and library-internal API:
        - Aspose.NET: FloatingBox(width, height)
        - Library: FloatingBox() (no-arg) or FloatingBox(width, height)

        Args:
            width: The width of the floating box (optional).
            height: The height of the floating box (optional).

        Raises:
            TypeError: If width or height is not a number when provided.
        """

        # Store dimensions
        if width is not None:
            if isinstance(width, bool) or not isinstance(width, (int, float)):
                raise TypeError("width must be a number")
            self._width = float(width)
        else:
            self._width = 0.0

        if height is not None:
            if isinstance(height, bool) or not isinstance(height, (int, float)):
                raise TypeError("height must be a number")
            self._height = float(height)
        else:
            self._height = 0.0

        # Initialize other properties
        self._border: BorderInfo | None = None
        self._is_need_repeating: bool = False
        self._paragraphs: _FloatingBoxParagraphsCollection = _FloatingBoxParagraphsCollection(self)

    @property
    def border(self) -> BorderInfo | None:
        """Get or set the border of the floating box."""
        return self._border

    @border.setter
    def border(self, value: BorderInfo | None) -> None:
        if value is not None and not isinstance(value, BorderInfo):
            raise TypeError(f"border must be a BorderInfo, got {type(value).__name__}")
        self._border = value

    @property
    def is_need_repeating(self) -> bool:
        """Get or set whether the floating box needs repeating."""
        return self._is_need_repeating

    @is_need_repeating.setter
    def is_need_repeating(self, value: bool) -> None:
        # Accept any truthy/falsy value and convert to bool
        self._is_need_repeating = bool(value)

    @property
    def paragraphs(self) -> _FloatingBoxParagraphsCollection:
        """Get the collection of paragraphs in the floating box."""
        return self._paragraphs


class MarginInfo:
    """This class represents a margin for different objects.

    The constructor accepts four numeric arguments in the order:
    left, bottom, right, top (matching Aspose.PDF for Python via .NET).
    """

    __slots__ = ("bottom", "left", "right", "top")

    def __init__(self, left: float, bottom: float, right: float, top: float) -> None:
        """Initialize margin with left, bottom, right, top values.

        Args:
            left: Left margin in points.
            bottom: Bottom margin in points.
            right: Right margin in points.
            top: Top margin in points.

        Raises:
            TypeError: If any argument is not a number.
        """
        for name, value in [("left", left), ("bottom", bottom), ("right", right), ("top", top)]:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be a number, got {type(value).__name__}")
            # Check for NaN and infinity
            if value != value or value in (float("inf"), float("-inf")):
                raise TypeError(f"{name} must be finite, got {value!r}")
        self.left = float(left)
        self.bottom = float(bottom)
        self.right = float(right)
        self.top = float(top)


class PageInfo:
    """Page information including size and margin.

    This class provides page dimensions and margin information for compatibility
    with Aspose.PDF for Python via .NET's page.page_info API.
    """

    __slots__ = ("_margin", "_page")

    def __init__(self, page: Page) -> None:
        """Initialize PageInfo with a reference to a Page.

        Args:
            page: The Page instance to get size and margin information from.
        """
        self._page = page
        self._margin: MarginInfo = MarginInfo(0.0, 0.0, 0.0, 0.0)

    @property
    def width(self) -> float:
        """Get the page width in points from the MediaBox."""
        rect = self._page.rect
        return abs(rect[2] - rect[0])

    @property
    def height(self) -> float:
        """Get the page height in points from the MediaBox."""
        rect = self._page.rect
        return abs(rect[3] - rect[1])

    @property
    def margin(self) -> MarginInfo:
        """Get the page margin.

        Returns:
            MarginInfo: The current margin settings.
        """
        return self._margin

    @margin.setter
    def margin(self, value: MarginInfo) -> None:
        """Set the page margin.

        Args:
            value: The MarginInfo object containing margin values.

        Raises:
            TypeError: If value is not a MarginInfo instance.
        """
        if not isinstance(value, MarginInfo):
            raise TypeError(f"margin must be a MarginInfo, got {type(value).__name__}")
        self._margin = value
