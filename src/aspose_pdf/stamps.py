"""Stamps: a mark put over or under what a page already draws.

A stamp is placed, not authored at a coordinate: say which corner it belongs in
and how far off it, and it lands there on any page size::

    document.pages[1].add_stamp(TextStamp("DRAFT", font_size=64, rotate=45,
                                          opacity=0.2, background=True))
    document.add_stamp(PageNumberStamp("{page} of {total}", font_size=9,
                                       vertical_alignment=VerticalAlignment.BOTTOM,
                                       y_indent=24))
    document.pages[1].add_stamp(ImageStamp(logo_png, width=80, height=40,
                                           horizontal_alignment=HorizontalAlignment.RIGHT,
                                           vertical_alignment=VerticalAlignment.TOP,
                                           x_indent=-24, y_indent=-24))

A stamp is positioned inside the part of the page a reader shows -- the crop
box -- and the page's rotation is undone, so it stands upright on screen
whatever ``/Rotate`` says. ``background`` puts it under the page's own content
instead of over it. One stamp added to many pages is one object in the file.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from enum import Enum
from pathlib import Path
from typing import Any

from aspose_pdf.drawing import Graph
from aspose_pdf.exceptions import PdfValidationException
from aspose_pdf.rotation import Rotation
from aspose_pdf.text import TextFragment
from aspose_pdf.text_block import FloatingBox, MarginInfo

__all__ = [
    "HeaderFooter",
    "HorizontalAlignment",
    "ImageStamp",
    "PageNumberStamp",
    "PageStamp",
    "Stamp",
    "TextStamp",
    "VerticalAlignment",
]


class HorizontalAlignment(str, Enum):  # noqa: UP042
    """Which way a stamp is placed across the page."""

    LEFT = "Left"
    CENTER = "Center"
    RIGHT = "Right"


class VerticalAlignment(str, Enum):  # noqa: UP042
    """Which way a stamp is placed up the page."""

    BOTTOM = "Bottom"
    CENTER = "Center"
    TOP = "Top"


class HeaderFooter:
    """Represents a header or footer on a PDF page.

    This class provides compatibility with Aspose.PDF for Python via .NET's
    HeaderFooter API. It serves as a container for paragraph-like content
    that can be added to a page's header or footer section.

    Attributes:
        paragraphs: Collection of paragraph-like elements (TextFragment, Graph, FloatingBox).
        margin: Margin information for the header or footer.

    Example:
        header = HeaderFooter()
        header.paragraphs.add(TextFragment("Header text"))
        header.margin = MarginInfo(50, 0, 50, 20)
    """

    def __init__(self) -> None:
        """Initialize a new HeaderFooter instance.

        Creates an empty header or footer with default settings.
        Paragraphs and margin can be set after initialization.
        """
        from aspose_pdf.text_block import MarginInfo

        self._margin: MarginInfo = MarginInfo(0.0, 0.0, 0.0, 0.0)
        self._paragraphs_collection: HeaderFooterParagraphsCollection | None = None

    @property
    def paragraphs(self) -> HeaderFooterParagraphsCollection:
        """Get the collection of paragraph-like elements.

        Returns:
            HeaderFooterParagraphsCollection: The collection that holds paragraph-like
            elements such as TextFragment, Graph, and FloatingBox objects.

        Example:
            header = HeaderFooter()
            header.paragraphs.add(TextFragment("Sample text"))
        """
        if self._paragraphs_collection is None:
            self._paragraphs_collection = HeaderFooterParagraphsCollection(self)
        return self._paragraphs_collection

    @paragraphs.setter
    def paragraphs(self, value: HeaderFooterParagraphsCollection) -> None:
        """Set the collection of paragraph-like elements.

        Args:
            value: The HeaderFooterParagraphsCollection to assign.

        Raises:
            TypeError: If value is not a HeaderFooterParagraphsCollection instance.
        """
        if not isinstance(value, HeaderFooterParagraphsCollection):
            raise TypeError(
                f"paragraphs must be a HeaderFooterParagraphsCollection, got {type(value).__name__}"
            )
        self._paragraphs_collection = value

    @property
    def margin(self) -> MarginInfo:
        """Get the margin information.

        Returns:
            MarginInfo: The current margin settings for the header or footer.
        """
        return self._margin

    @margin.setter
    def margin(self, value: MarginInfo) -> None:
        """Set the margin information.

        Args:
            value: The MarginInfo object containing margin values.

        Raises:
            TypeError: If value is not a MarginInfo instance.
        """
        if not isinstance(value, MarginInfo):
            raise TypeError(
                f"margin must be a MarginInfo, got {type(value).__name__}"
            )
        self._margin = value

    def _apply_to_page(self, page: Any) -> None:
        """Apply this HeaderFooter's content to a page.

        This method is called when the HeaderFooter is assigned to a page's
        header or footer property. It renders the paragraph content to the page.

        Args:
            page: The Page object to render the content on.
        """
        self._page = page

        # Render each element in the paragraphs collection
        if self._paragraphs_collection:
            for element in self._paragraphs_collection._elements:
                if isinstance(element, TextFragment):
                    self._render_text_fragment(page, element)
                elif isinstance(element, Graph):
                    self._render_graph(page, element)
                elif isinstance(element, FloatingBox):
                    self._render_floating_box(page, element)

    def _render_text_fragment(self, page: Any, text_fragment: TextFragment) -> None:
        """Render a TextFragment to a page.

        Args:
            page: The Page object to render on.
            text_fragment: The TextFragment to render.
        """
        # Get text content
        text = getattr(text_fragment, "text", "")
        if not text:
            return

        # Get position from TextFragment - use position property or rect
        position = getattr(text_fragment, "position", None)
        if position is not None:
            x = position.x
            y = position.y
        elif text_fragment.rect is not None:
            # Use rect[0], rect[1] as x, y (lower-left corner)
            x = text_fragment.rect[0]
            y = text_fragment.rect[1]
        else:
            # Default to 0, 0 if no position info
            x = 0.0
            y = 0.0

        # Get font properties - use defaults when None
        font_size = getattr(text_fragment, "font_size", None)
        if font_size is None:
            font_size = 12.0
        font_name = getattr(text_fragment, "font_name", None)
        color = getattr(text_fragment, "color", None)
        if color is None:
            color = (0.0, 0.0, 0.0)
        text_state = getattr(text_fragment, "text_state", None)

        if text_state:
            fs = getattr(text_state, "font_size", None)
            if fs is not None:
                font_size = fs
            fn = getattr(text_state, "font_name", None)
            if fn is not None:
                font_name = fn

        # Apply margin offset
        x += self._margin.left
        y += self._margin.top

        # Add text to page
        page.add_text(
            text,
            x,
            y,
            font_size=font_size,
            font_name=font_name,
            color=color,
        )

    def _render_graph(self, page: Any, graph: Graph) -> None:
        """Render a Graph to a page.

        Args:
            page: The Page object to render on.
            graph: The Graph to render.
        """
        # Add the graph to the page's paragraphs collection
        page.paragraphs.add(graph)

    def _render_floating_box(self, page: Any, fb: FloatingBox) -> None:
        """Render a FloatingBox to a page.

        Args:
            page: The Page object to render on.
            fb: The FloatingBox to render.
        """
        # Add the floating box to the page's paragraphs collection
        page.paragraphs.add(fb)


class HeaderFooterParagraphsCollection:
    """Collection of paragraph-like elements for a HeaderFooter.

    This class provides an add() method for adding paragraph-like content
    (TextFragment, Graph, FloatingBox) to a HeaderFooter.

    Args:
        owner: The HeaderFooter this collection belongs to.
    """

    __slots__ = ("_elements",)

    def __init__(self, owner: HeaderFooter) -> None:
        self._elements: list[Any] = []

    def add(self, element: Any) -> None:
        """Add a paragraph or text fragment to the header/footer.

        Args:
            element: The TextFragment, Graph, or FloatingBox to add.

        Raises:
            TypeError: If element is not a supported type.
        """
        from aspose_pdf.drawing import Graph
        from aspose_pdf.text import TextFragment
        from aspose_pdf.text_block import FloatingBox

        if isinstance(element, Graph):
            self._elements.append(element)
        elif isinstance(element, TextFragment):
            self._elements.append(element)
        elif isinstance(element, FloatingBox):
            self._elements.append(element)
        else:
            raise TypeError(
                f"element must be a Graph, TextFragment, or FloatingBox, got {type(element).__name__}"
            )

    def __len__(self) -> int:
        return len(self._elements)

    def __iter__(self):
        return iter(self._elements)

    def __getitem__(self, index):
        return self._elements[index]


@dataclass(kw_only=True)
class Stamp:
    """What every stamp says about where it goes and how it is drawn."""

    opacity: float = 1.0
    """How opaque the stamp is, ``0.0`` to ``1.0`` (``/ca`` and ``/CA``)."""

    rotate: float | Rotation = 0.0
    """Degrees to turn the stamp counter-clockwise, about its own centre.

    Can be a number of degrees or a :class:`Rotation` enum value.
    """

    background: bool = False
    """Draw under the page's own content rather than over it."""

    horizontal_alignment: HorizontalAlignment = HorizontalAlignment.CENTER
    vertical_alignment: VerticalAlignment = VerticalAlignment.CENTER

    x_indent: float = 0.0
    """Points to move the stamp right of where the alignment puts it."""

    y_indent: float = 0.0
    """Points to move the stamp up from where the alignment puts it."""

    zoom: float = 1.0
    """Scale the stamp by this much, after it is measured."""

    artifact: bool = True
    """Mark the stamp as an ``/Artifact``: decoration, not what the page says.

    A stamp is not part of the document's content -- that is what stamping
    means -- and ISO 14289-1 7.1 requires every mark on a page of a *tagged*
    document to be either tagged as real content or marked as an artifact. So a
    stamp says which it is, and the answer is always the same one. On an
    untagged document the marking is inert: a reader that is not looking for
    structure ignores it.

    Set it to ``False`` to put the stamp on as bare content, which is what a
    stamp that *is* part of the document -- an imposed page, a form being filled
    in -- would want.
    """

    artifact_type: str | None = None
    """``Pagination`` (the default), ``Layout`` or ``Page``; see 14.8.2.2."""

    artifact_subtype: str | None = None
    """``Header``, ``Footer`` or ``Watermark`` for a ``Pagination`` artifact.

    ``None`` takes the subclass's own answer: a page number placed at the top or
    bottom of the sheet is a header or a footer, and anything else a stamp puts
    on a page is a watermark.
    """

    def clone(self) -> Stamp:
        """Return a new stamp instance with all attribute values copied from this one.

        The returned instance is independent: modifying its attributes does not
        affect this instance. The method preserves the current configuration
        exactly and never raises exceptions.

        Returns:
            A new Stamp instance with the same attribute values.
        """
        kwargs: dict[str, Any] = {}
        for f in fields(self):
            if f.init:
                kwargs[f.name] = getattr(self, f.name)
        return type(self)(**kwargs)

    def _validate(self) -> None:
        if not 0.0 <= float(self.opacity) <= 1.0:
            raise PdfValidationException("opacity must be between 0 and 1")
        if float(self.zoom) <= 0.0:
            raise PdfValidationException("zoom must be above zero")
        HorizontalAlignment(self.horizontal_alignment)
        VerticalAlignment(self.vertical_alignment)
        if self.artifact:
            # Through the writer, so one rule decides what a valid artifact is.
            from aspose_pdf.engine.content_authoring import wrap_artifact

            wrap_artifact(
                b"",
                artifact_type=self.artifact_type or "Pagination",
                subtype=self._artifact_subtype(),
            )

    def _artifact_subtype(self) -> str | None:
        """Which kind of running matter this stamp is, when it is Pagination."""
        if self.artifact_subtype is not None:
            return self.artifact_subtype
        if (self.artifact_type or "Pagination") != "Pagination":
            return None
        return "Watermark"

    def _artifact(self) -> dict[str, Any] | None:
        """What to say about the stamp in its ``/Artifact`` property list.

        ``None`` when the stamp is to go on as bare content. ``/Attached`` is
        written only for a header or a footer, which is the only case where a
        stamp really is fixed to an edge of the sheet: a watermark sits wherever
        it was aligned and is attached to nothing.
        """
        if not self.artifact:
            return None
        artifact_type = self.artifact_type or "Pagination"
        subtype = self._artifact_subtype()
        attached: list[str] | None = None
        if subtype in ("Header", "Footer"):
            vertical = VerticalAlignment(self.vertical_alignment).value
            if vertical in ("Top", "Bottom"):
                attached = [vertical]
        return {
            "artifact_type": artifact_type,
            "subtype": subtype,
            "attached": attached,
        }

    def _placement(self) -> dict[str, Any]:
        rotate_deg: float
        if isinstance(self.rotate, Rotation):
            rotate_deg = float(int(self.rotate))
        else:
            rotate_deg = float(self.rotate)
        return {
            "zoom": (float(self.zoom), float(self.zoom)),
            "rotate": rotate_deg,
            "alignment": (
                HorizontalAlignment(self.horizontal_alignment).value,
                VerticalAlignment(self.vertical_alignment).value,
            ),
            "indent": (float(self.x_indent), float(self.y_indent)),
        }

    def _content(self, pdf: Any, page_index: int) -> tuple[bytes, tuple[float, float], Any]:
        """The stamp's drawing, the box it needs, and the form's resources."""
        raise NotImplementedError

    def _reusable(self) -> bool:
        """Whether one form serves every page, or each page needs its own."""
        return True


def _opacity_resources(pdf: Any, opacity: float, **rest: Any) -> Any:
    """The form's ``/Resources``, with an alpha state when one is called for."""
    states = {}
    if opacity < 1.0:
        states["GS0"] = {"ca": opacity, "CA": opacity}
    return pdf._build_appearance_resources(states, **rest)


def _with_opacity(content: bytes, opacity: float) -> bytes:
    return b"/GS0 gs\n" + content if opacity < 1.0 else content


def _colour_operator(color: Any) -> bytes:
    """The stamp's fill colour, read by the one rule every authored colour is.

    A stamp has taken grey, RGB and CMYK since it was written; the page
    authoring API took RGB only. Both go through
    ``content_authoring.color_operator`` now, so a colour means the same thing
    whichever of them it is handed to -- including a single number for grey and a
    ``"#rrggbb"`` string.
    """
    from aspose_pdf.engine.content_authoring import color_operator

    return color_operator(color, stroking=False).encode("ascii")


@dataclass
class TextStamp(Stamp):
    """A line of text, set in one of the 14 standard fonts.

    The stamp is as wide as the text and as tall as the face's own bounding
    box, so nothing it draws is clipped, and the box is what the alignment
    places. The text is written in the encoding the face uses
    (``WinAnsiEncoding``, or the font's own for ``Symbol`` and
    ``ZapfDingbats``); a character that encoding has no code for is refused
    rather than drawn as something else.
    """

    value: str
    font_size: float = 14.0
    font_name: str = "Helvetica"
    color: Any = field(default=(0.0, 0.0, 0.0))
    font: Any = None
    """A font to embed instead: bytes, a path, or a ``FontDescriptor``.

    With one, the text is written through a subset Type0/CID font, so a stamp can
    say something the standard fonts' encodings have no codes for -- a Cyrillic or
    a CJK watermark. Without one, the stamp is set in one of the 14 standard
    fonts, which is what :attr:`font_name` picks.
    """

    def _text(self, page_index: int, page_count: int) -> str:
        return str(self.value)

    @property
    def text_state(self) -> Any:
        """Get text properties of the stamp.

        Returns a TextState object that reflects the current text settings
        of the stamp. Modifying attributes on the returned TextState object
        updates the stamp's text properties.

        This property is provided for compatibility with Aspose.PDF for
        Python via .NET where TextStamp.text_state is declared as
        public TextState TextState { get; }.

        Example:
            >>> stamp = TextStamp("Hello", font_size=12)
            >>> state = stamp.text_state
            >>> state.font_name = "Arial"
            >>> state.font_size = 14.0
            >>> stamp.font_name == "Arial"
            True

        Note: The same TextState instance is returned on each access,
        allowing multiple modifications to accumulate before the state
        is applied to the stamp.
        """
        from aspose_pdf.text import TextState

        # Use cached TextState if available, otherwise create a new one
        state = getattr(self, '_text_state', None)
        if state is None:
            state = TextState(
                font_name=self.font_name,
                font_size=self.font_size,
                color=self.color,
                font=self.font,
                _owner=self,
            )
            self._text_state = state
        return state

    def _text_for_page(self, pdf: Any, page_index: int) -> str:
        """Resolve text with document context before measuring or encoding it."""
        return self._text(page_index, len(pdf.pages))

    def trim(self) -> None:
        """Remove leading and trailing whitespace from the text value.

        Strips space, tab, carriage-return, and newline characters from the
        beginning and end of ``value``. Internal line breaks and spacing are
        preserved. If ``value`` is empty or contains only whitespace, sets it
        to an empty string. Non-string values are left unchanged.

        The method never raises exceptions.
        """
        if isinstance(self.value, str):
            self.value = self.value.strip(" \t\r\n")
        elif self.value is None:
            self.value = ""

    @property
    def text_width(self) -> float:
        """The horizontal space the text would occupy when rendered.

        Returns the width in points that this stamp's text would occupy when
        drawn with the current ``font_name``, ``font_size``, and ``font`` settings.
        The value is computed from the font's glyph advance widths and does not
        consider rotation, zoom, or alignment.

        If the font cannot be resolved (e.g., an invalid ``font_name`` with no
        ``font`` object), returns ``0.0``.
        """
        if self.font is not None:
            # Embedded font path (Type0/CID font with 2-byte CID codes)
            try:
                from aspose_pdf.engine.font_authoring import prepare_authored_font

                authored = prepare_authored_font(self.font, limits=None)
                text = self._text(0, 1)
                encoded = authored.encode(text)
                widths = authored.cid_widths()
                total = sum(
                    widths.get((encoded[i] << 8) | encoded[i + 1], 0)
                    for i in range(0, len(encoded) - 1, 2)
                )
                return total / 1000.0 * float(self.font_size)
            except Exception:
                return 0.0
        else:
            # Standard font path
            try:
                from aspose_pdf.engine.std_metrics import text_width as std_text_width

                face = str(self.font_name).lstrip("/")
                text = self._text(0, 1)
                from aspose_pdf.engine.agl import encode_with_base_encoding
                from aspose_pdf.engine.std_fonts import StandardFonts

                encoding = StandardFonts.get_default_encoding(face)
                codes = encode_with_base_encoding(text, encoding)
                if codes is None:
                    return 0.0
                size = float(self.font_size)
                width = std_text_width(codes, face, size)
                return width if width is not None else 0.0
            except Exception:
                return 0.0

    @property
    def text_height(self) -> float:
        """The vertical space the text would occupy when rendered.

        Returns the height in points that this stamp's text would occupy when
        drawn with the current ``font_name``, ``font_size``, and ``font`` settings.
        The value is computed as ``font_size * 1.2 * num_lines``, where ``num_lines``
        is the number of lines obtained by splitting ``value`` on newline characters.

        If ``value`` is empty or contains only whitespace, returns ``0.0``.
        """
        text = str(self.value) if self.value is not None else ""
        if not text or text.isspace():
            return 0.0

        num_lines = text.count("\n") + 1
        return float(self.font_size) * 1.2 * num_lines

    def _validate(self) -> None:
        super()._validate()
        if float(self.font_size) <= 0.0:
            raise PdfValidationException("font_size must be above zero")
        if self.font is not None:
            # The face comes from the font itself; ``font_name`` names a standard
            # one and has nothing to say about an embedded program.
            return
        from aspose_pdf.engine.std_metrics import WIDTHS

        if str(self.font_name).lstrip("/") not in WIDTHS:
            allowed = ", ".join(sorted(WIDTHS))
            raise PdfValidationException(
                f"font_name must be one of the standard 14 fonts: {allowed}"
            )

    def _content(self, pdf: Any, page_index: int) -> tuple[bytes, tuple[float, float], Any]:
        if self.font is not None:
            return self._embedded_content(pdf, page_index)
        return self._standard_content(pdf, page_index)

    def _embedded_content(
        self, pdf: Any, page_index: int
    ) -> tuple[bytes, tuple[float, float], Any]:
        """The stamp set in an embedded Type0 font, written in CID codes."""
        from aspose_pdf.engine.content_authoring import format_number
        from aspose_pdf.engine.font_authoring import prepare_authored_font

        self._validate()
        size = float(self.font_size)
        text = self._text_for_page(pdf, page_index)
        authored = prepare_authored_font(self.font, limits=pdf._load_limits)
        encoded = authored.encode(text)
        widths = authored.cid_widths()
        total = sum(
            widths.get((encoded[i] << 8) | encoded[i + 1], 0)
            for i in range(0, len(encoded) - 1, 2)
        )
        width = total / 1000.0 * size
        metrics = dict(authored.descriptor_metrics)
        box = metrics.get("FontBBox")
        if isinstance(box, (list, tuple)) and len(box) == 4:
            top, bottom = float(box[3]), float(box[1])
        else:
            top = float(metrics.get("Ascent", 750) or 750)
            bottom = float(metrics.get("Descent", -250) or -250)
        height = (top - bottom) / 1000.0 * size
        baseline = -bottom / 1000.0 * size

        type0_ref, _parts = pdf._build_type0_font_graph(authored)
        opacity = float(self.opacity)
        content = _with_opacity(
            b"BT "
            + _colour_operator(self.color)
            + b" /F1 "
            + format_number(size).encode("ascii")
            + b" Tf 1 0 0 1 0 "
            + format_number(baseline).encode("ascii")
            + b" Tm <"
            + encoded.hex().encode("ascii")
            + b"> Tj ET\n",
            opacity,
        )
        resources = _opacity_resources(pdf, opacity)
        from aspose_pdf.engine.cos import PdfDictionary, PdfName

        if not isinstance(resources, PdfDictionary):
            resources = PdfDictionary()
        resources.mapping[PdfName("Font")] = PdfDictionary({PdfName("F1"): type0_ref})
        return bytes(content), (max(width, 1e-6), max(height, 1e-6)), resources

    def _standard_content(
        self, pdf: Any, page_index: int
    ) -> tuple[bytes, tuple[float, float], Any]:
        from aspose_pdf.engine.agl import (
            encode_with_base_encoding,
            unencodable_characters,
        )
        from aspose_pdf.engine.content_authoring import format_number
        from aspose_pdf.engine.std_fonts import StandardFonts
        from aspose_pdf.engine.std_metrics import bounds, text_width

        self._validate()
        face = str(self.font_name).lstrip("/")
        size = float(self.font_size)
        text = self._text_for_page(pdf, page_index)
        encoding = StandardFonts.get_default_encoding(face)
        codes = encode_with_base_encoding(text, encoding)
        if codes is None:
            missing = "".join(unencodable_characters(text, encoding))
            raise PdfValidationException(
                f"{face} cannot write these characters: {missing!r}"
            )

        width = text_width(codes, face, size) or 0.0
        top, bottom = bounds(face)
        height = (top - bottom) / 1000.0 * size
        baseline = -bottom / 1000.0 * size

        literal = bytearray(b"(")
        for code in codes:
            if code in b"()\\":
                literal.append(0x5C)
            literal.append(code)
        literal.append(0x29)
        opacity = float(self.opacity)
        content = _with_opacity(
            b"BT "
            + _colour_operator(self.color)
            + b" /F1 "
            + format_number(size).encode("ascii")
            + b" Tf 1 0 0 1 0 "
            + format_number(baseline).encode("ascii")
            + b" Tm "
            + bytes(literal)
            + b" Tj ET\n",
            opacity,
        )
        declared = StandardFonts.declared_encoding(face)
        spec = {"Subtype": "Type1", "BaseFont": face}
        if declared:
            spec["Encoding"] = declared
        resources = _opacity_resources(pdf, opacity, fonts={"F1": spec})
        return bytes(content), (max(width, 1e-6), max(height, 1e-6)), resources


class _PageNumberValues(dict[str, Any]):
    """Read labels only when a format field requests them, once per page."""

    def __init__(self, page_index, page_count, starting_number, pdf=None):
        super().__init__(page=int(starting_number) + page_index, total=page_count)
        self.page_index = page_index
        self.pdf = pdf

    def __missing__(self, key):
        if key != "label":
            raise KeyError(key)
        label = None if self.pdf is None else self.pdf.page_label(self.page_index)
        self[key] = value = str(self.page_index + 1) if label is None else label
        return value


@dataclass
class PageNumberStamp(TextStamp):
    """A text stamp whose text is the page's number.

    *value* is a format string: ``{page}`` is the page's number counting from
    :attr:`starting_number`, and ``{total}`` is how many pages the document
    has. ``{label}`` is the PDF's current page label (such as ``iv`` or ``A-3``),
    falling back to its one-based position when labels are absent. An explicit
    empty label stays empty. ``starting_number`` only affects ``{page}``.
    Labels are resolved when applying the stamp and never change the PDF's
    label ranges. Each page gets its own form, because each can say something
    different. Font encoding follows :class:`TextStamp`.
    """

    value: str = "{page}"
    starting_number: int = 1

    @staticmethod
    def add_page_number(value: str, page_number: int, starting_number: int = 1) -> str:
        """Compute a formatted page number string without creating a stamp instance.

        Args:
            value: Format string containing ``{page}`` placeholder or a plain string.
            page_number: The page number offset (can be negative or zero).
            starting_number: The base number to start counting from. Defaults to 1.

        Returns:
            The formatted string with ``{page}`` replaced by the computed number,
            or the computed number as a string if ``{page}`` is not present.

        Raises:
            ValueError: If ``value`` is not a string, ``page_number`` is not an int,
                or ``starting_number`` is not an int.
        """
        if not isinstance(value, str):
            raise ValueError("value must be a string")
        if not isinstance(page_number, int):
            raise ValueError("page_number must be an int")
        if not isinstance(starting_number, int):
            raise ValueError("starting_number must be an int")

        n = max(1, starting_number + page_number - 1)
        if "{page}" in value:
            return value.replace("{page}", str(n))
        return str(n)

    def page_number_from_text(self, text: str, *, starting_number: int | None = None) -> int | None:
        """Determine which page number would produce the given text.

        This method inverts the formatting performed by :meth:`add_page_number`
        to infer the page number offset that would generate the supplied text
        using the stamp's current ``value`` template and the given (or instance)
        ``starting_number``.

        Args:
            text: The formatted text to parse.
            starting_number: The base number to start counting from. Defaults to the
                instance's ``starting_number``. This parameter overrides the instance's
                ``starting_number`` for this call.

        Returns:
            The integer page offset that would produce the text when passed to
            :meth:`add_page_number`, or ``None`` if the text does not match the
            expected format.

        Raises:
            ValueError: If ``starting_number`` is not a positive integer.

        Note:
            This method uses the instance's ``value`` attribute for parsing.
            The comparison is case-sensitive and exact (no trimming or normalization).
        """
        sn = self.starting_number if starting_number is None else starting_number
        if not isinstance(sn, int) or sn < 1:
            raise ValueError("starting_number must be a positive integer")

        # Get the value template from the instance
        value = self.value

        if "{page}" in value:
            # The format must have exactly one {page} placeholder
            if value.count("{page}") != 1:
                raise ValueError("value must contain exactly one {page} placeholder")
            # Extract the prefix and suffix around {page} from the template
            prefix, suffix = value.split("{page}", 1)

            # Check if text has the expected prefix and suffix
            if text.startswith(prefix) and text.endswith(suffix):
                # Extract the page number part
                inner = text[len(prefix):len(text) - len(suffix) if suffix else len(text)]

                try:
                    page_num = int(inner)
                except ValueError:
                    return None

                # Calculate the page_number offset that would produce this
                # n = max(1, starting_number + page_number - 1)
                # If n = page_num, then page_number = page_num - starting_number + 1
                computed = page_num - sn + 1
                # Verify this produces the same output
                expected = self.add_page_number(value, computed, sn)
                if expected == text:
                    return computed
                return None
            return None
        else:
            # No {page} placeholder - text should be just the computed number
            try:
                page_num = int(text)
            except ValueError:
                return None

            # The value represents the computed number directly
            computed = page_num - sn + 1
            # Verify this produces the same output
            expected = self.add_page_number(value, computed, sn)
            if expected == text:
                return computed
            return None

    def _validate(self) -> None:
        super()._validate()
        if int(self.starting_number) != self.starting_number:
            raise PdfValidationException("starting_number must be a whole number")

    def _artifact_subtype(self) -> str | None:
        """A page number at the top of the sheet is a header, at the foot a footer.

        Not a guess: the caller has already said where the stamp goes, and 14.8.2.2
        names exactly these two for running matter at an edge. A page number
        placed in the middle of the page is left as a watermark, which is the
        honest answer for something that is not at an edge at all.
        """
        if self.artifact_subtype is not None:
            return self.artifact_subtype
        if (self.artifact_type or "Pagination") != "Pagination":
            return None
        return {
            "Top": "Header",
            "Bottom": "Footer",
        }.get(VerticalAlignment(self.vertical_alignment).value, "Watermark")

    def _text_for_page(self, pdf: Any, page_index: int) -> str:
        return self._text(page_index, len(pdf.pages), pdf=pdf)

    def _text(self, page_index: int, page_count: int, *, pdf: Any = None) -> str:
        try:
            return str(self.value).format_map(
                _PageNumberValues(page_index, page_count, self.starting_number, pdf)
            )
        except (IndexError, KeyError, ValueError) as error:
            raise PdfValidationException(
                "a page number format must use valid {page}, {total} and {label} fields"
            ) from error

    def _reusable(self) -> bool:
        return False


@dataclass
class PageStamp(Stamp):
    """A page of a document, drawn onto a page -- a letterhead, a background form.

    *source* is the page to place: an :class:`aspose_pdf.Page`, or a
    :class:`aspose_pdf.Document` with *page_index* saying which of its pages. The
    page is brought across as a form XObject with everything it draws with -- its
    fonts, its images, the forms nested inside it -- which is the same deep copy a
    merge makes, so the source document can be closed afterwards.

    What is placed is the page as a reader *shows* it: its crop box, with its
    ``/Rotate`` applied. All of :class:`Stamp`'s placement applies on top --
    ``zoom`` to scale it, ``rotate`` to turn it, the alignments and indents to put
    it somewhere, ``opacity`` to see through it, and ``background=True`` to put it
    *under* the page's own content, which is what a letterhead wants::

        letterhead = Document("letterhead.pdf")
        document.add_stamp(PageStamp(letterhead.pages[1], background=True))

    A page of the document being stamped may be placed on another of its pages;
    placing a page on *itself* is refused, since the content being drawn would be
    the content being added to.
    """

    source: Any = None
    page_index: int = 1

    def _validate(self) -> None:
        super()._validate()
        if self.source is None:
            raise PdfValidationException("A page stamp needs a page to place")
        if int(self.page_index) != self.page_index or int(self.page_index) < 1:
            raise PdfValidationException("page_index must be a page number from one")

    def _resolved(self) -> tuple[Any, int]:
        """The engine document and page index the stamp places, whatever it was given."""
        from aspose_pdf.document import Document
        from aspose_pdf.pages import Page

        self._validate()
        source = self.source
        if isinstance(source, Page):
            document = source._document
            index = source._index
        elif isinstance(source, Document):
            document = source
            index = int(self.page_index) - 1
        else:
            raise PdfValidationException(
                "A page stamp places a Page or a Document, not "
                f"{type(source).__name__}"
            )
        document._ensure_not_disposed()
        engine = document._engine_pdf
        if engine is None:
            raise PdfValidationException("The page to place has no document loaded")
        return engine, index

    def _form(self, pdf: Any) -> tuple[Any, tuple[float, float]]:
        from aspose_pdf.engine.stamps import import_page_form

        engine, index = self._resolved()
        return import_page_form(pdf, engine, index, opacity=float(self.opacity))

    def _content(self, pdf: Any, page_index: int) -> tuple[bytes, tuple[float, float], Any]:
        # Unused: this stamp hands over a form instead of content to wrap, since
        # importing the page *is* the work. Kept so the class still answers the
        # base's contract if something asks.
        raise PdfValidationException(
            "A page stamp is placed as an imported form, not as content"
        )


@dataclass
class ImageStamp(Stamp):
    """An image, scaled to the box it is given.

    Accepts JPEG and PNG, plus static BMP/GIF/WebP with the ``images`` extra.
    Image transparency is preserved; animated inputs are rejected.

    Without *width* and *height* the image is one point per pixel, which is
    what :meth:`Page.add_image <aspose_pdf.pages.Page.add_image>` does; giving
    one of the two keeps the image's proportions and derives the other.
    """

    image: bytes | bytearray | str | Path
    width: float | None = None
    height: float | None = None

    def _validate(self) -> None:
        super()._validate()
        for name in ("width", "height"):
            value = getattr(self, name)
            if value is not None and float(value) <= 0.0:
                raise PdfValidationException(f"{name} must be above zero")

    def _content(self, pdf: Any, page_index: int) -> tuple[bytes, tuple[float, float], Any]:
        from aspose_pdf.engine.content_authoring import format_number, prepare_image

        self._validate()
        source = self.image
        if isinstance(source, (str, Path)):
            path = Path(source)
            pdf._load_budget.check(
                path.stat().st_size, "max_input_bytes", "stamp image input bytes"
            )
            data = path.read_bytes()
        elif isinstance(source, (bytes, bytearray)):
            data = bytes(source)
        else:
            raise TypeError("image must be bytes, bytearray, str, or Path")

        prepared = prepare_image(data, limits=pdf._load_limits, budget=pdf._load_budget)
        reference = pdf._register_image_xobject(prepared)
        width, height = self.width, self.height
        if width is None and height is None:
            width, height = float(prepared.width), float(prepared.height)
        elif width is None:
            width = float(height) * prepared.width / prepared.height
        elif height is None:
            height = float(width) * prepared.height / prepared.width
        width, height = float(width), float(height)

        opacity = float(self.opacity)
        # The image is drawn in its own box: the unit square scaled to it.
        content = _with_opacity(
            format_number(width).encode("ascii")
            + b" 0 0 "
            + format_number(height).encode("ascii")
            + b" 0 0 cm /Im0 Do\n",
            opacity,
        )
        resources = _opacity_resources(pdf, opacity, xobjects={"Im0": reference})
        return bytes(content), (width, height), resources

    def fit_to_box(
        self,
        box_width: float,
        box_height: float,
        *,
        preserve_aspect_ratio: bool = True,
        align_horizontal: HorizontalAlignment = HorizontalAlignment.CENTER,
        align_vertical: VerticalAlignment = VerticalAlignment.CENTER,
    ) -> tuple[float, float]:
        """Compute the scaled dimensions if the image were rendered within a box.

        Returns the dimensions (scaled_width, scaled_height) that would result if
        the image were rendered within a box of the given size, respecting the
        preserve_aspect_ratio and alignment preferences. The stamp itself is not
        modified.

        Args:
            box_width: Width of the bounding box in points. Must be positive.
            box_height: Height of the bounding box in points. Must be positive.
            preserve_aspect_ratio: If True (default), scale uniformly so the image
                fits entirely within the box. If False, stretch to fill the box exactly.
            align_horizontal: Horizontal alignment within the box (does not affect
                returned dimensions). Defaults to CENTER.
            align_vertical: Vertical alignment within the box (does not affect
                returned dimensions). Defaults to CENTER.

        Returns:
            A tuple (scaled_width, scaled_height) of the rendered dimensions.

        Raises:
            ValueError: If box_width or box_height is non-positive.
        """
        if box_width <= 0 or box_height <= 0:
            raise ValueError("box_width and box_height must be positive")

        # Determine the effective stamp dimensions, using natural image dimensions
        # when width or height are not explicitly set
        source = self.image
        if isinstance(source, (str, Path)):
            source_data = Path(source).read_bytes()
        elif isinstance(source, (bytes, bytearray)):
            source_data = bytes(source)
        else:
            raise TypeError("image must be bytes, bytearray, str, or Path")

        from aspose_pdf.engine.content_authoring import prepare_image
        from aspose_pdf.engine.simple_pdf import PdfLoadLimits, _LoadBudget

        prepared = prepare_image(
            source_data, limits=PdfLoadLimits(), budget=_LoadBudget(PdfLoadLimits())
        )

        # Use explicit dimensions or derive from image natural dimensions
        stamp_width = self.width
        stamp_height = self.height

        if stamp_width is None and stamp_height is None:
            # Both None: use natural dimensions
            stamp_width = float(prepared.width)
            stamp_height = float(prepared.height)
        elif stamp_width is None:
            # Only width None: derive from height using aspect ratio
            stamp_width = float(stamp_height) * prepared.width / prepared.height
        elif stamp_height is None:
            # Only height None: derive from width using aspect ratio
            stamp_height = float(stamp_width) * prepared.height / prepared.width

        stamp_width = float(stamp_width)
        stamp_height = float(stamp_height)

        if preserve_aspect_ratio:
            if stamp_width <= 0 or stamp_height <= 0:
                return (stamp_width, stamp_height)
            scale = min(1.0, box_width / stamp_width, box_height / stamp_height)
            return (stamp_width * scale, stamp_height * scale)
        else:
            return (box_width, box_height)
