"""Page collection implementation for Aspose.PDF Python SDK."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO

from aspose_pdf._page_numbers import layout_api, page_index, page_indices
from aspose_pdf.actions import PAGE_TRIGGERS, ActionCollection
from aspose_pdf.annotations import (
    AnnotationCollection,
    AnnotationType,
    EmbeddedFileCollection,
)
from aspose_pdf.artifacts import ArtifactCollection
from aspose_pdf.color import ColorValue
from aspose_pdf.drawing import _ParagraphsCollection
from aspose_pdf.exceptions import (
    AsposePdfException,
    FontEmbeddingException,
    PdfValidationException,
)
from aspose_pdf.image_resolution import ImageResolutionIssue
from aspose_pdf.images import Image
from aspose_pdf.page_size import PageSize
from aspose_pdf.paths import GraphicsPath
from aspose_pdf.viewer_preferences import PageBoundary
from aspose_pdf.visual_comparison import PageVisualComparison

if TYPE_CHECKING:
    from aspose_pdf.auto_links import AutoLinkResult
    from aspose_pdf.block_extraction import ExtractedBlock
    from aspose_pdf.document import Document
    from aspose_pdf.engine.rasterizer import RasterizedPage
    from aspose_pdf.font_registry import FontDescriptor
    from aspose_pdf.images import Image
    from aspose_pdf.interactive import Destination
    from aspose_pdf.link_extraction import ExtractedLink
    from aspose_pdf.link_validation import LinkValidationIssue
    from aspose_pdf.lists import TextList
    from aspose_pdf.rotation import Rotation
    from aspose_pdf.stamps import Stamp
    from aspose_pdf.table_extraction import ExtractedTable
    from aspose_pdf.tables import Table
    from aspose_pdf.text import (
        TextHighlightResult,
        TextMarkupResult,
        TextSearchMatch,
        TextWord,
    )
    from aspose_pdf.text_block import TextBlock
    from aspose_pdf.text_layout import TextLayoutOptions


from aspose_pdf.text_block import PageInfo


def _box_name(boundary: PageBoundary | str) -> str:
    """The ``/`` entry name *boundary* stands for, however it was spelled."""
    try:
        return str(PageBoundary(boundary).value)
    except ValueError:
        allowed = ", ".join(member.value for member in PageBoundary)
        raise PdfValidationException(f"A page box is one of: {allowed}") from None


def _split_page_argument(
    page: Any, size: PageSize | Sequence[float] | str | None
) -> tuple[Any, PageSize | None]:
    """Tell a page to copy from a size to create, however the two arrived.

    ``add`` and ``insert`` took one positional argument long before there were
    page sizes, so a size may be given there as well as by keyword -- but not
    both at once, which would be two answers to one question.
    """
    if isinstance(page, PageSize):
        if size is not None:
            raise PdfValidationException(
                "Pass a page size once: as the argument or as size=, not both."
            )
        return None, page
    if size is None:
        return page, None
    if page is not None:
        raise PdfValidationException(
            "size= makes a blank page of that size; it cannot be combined with "
            "a page to copy."
        )
    return None, _coerce_page_size(size)


def _coerce_page_size(value: PageSize | Sequence[float] | str) -> PageSize:
    """*value* as a :class:`PageSize`: one already, a name, or a ``(w, h)`` pair."""
    if isinstance(value, PageSize):
        return value
    if isinstance(value, str):
        try:
            return PageSize.by_name(value)
        except (TypeError, ValueError) as error:
            raise PdfValidationException(str(error)) from None
    try:
        width, height = tuple(value)
    except (TypeError, ValueError):
        raise PdfValidationException(
            "A page size is a PageSize, its name, or a (width, height) pair."
        ) from None
    try:
        return PageSize(width, height)
    except (TypeError, ValueError) as error:
        raise PdfValidationException(f"Invalid page size: {error}") from None


class _LayerSection:
    """The open optional content section of :meth:`Page.layer`."""

    __slots__ = ("_engine", "_object_number", "_page_index")

    def __init__(self, engine: Any, page_index: int, object_number: int) -> None:
        self._engine = engine
        self._page_index = page_index
        self._object_number = object_number

    def __enter__(self) -> _LayerSection:
        self._engine.begin_page_layer(self._page_index, self._object_number)
        return self

    def __exit__(self, *exc: object) -> None:
        self._engine.end_page_layer(self._page_index)


def _resolve_path(
    path: Any, even_odd: bool | None, transform: Any
) -> tuple[Any, bool, Any]:
    """The path to draw, its fill rule and its matrix, whichever kind it is.

    An :class:`~aspose_pdf.presentation.IPath` carries the fill rule and the
    matrix on itself, where a :class:`~aspose_pdf.paths.GraphicsPath` leaves both
    to the drawing call. An argument given here wins over what the path says,
    since the caller said it last.
    """
    from aspose_pdf.presentation import FillMode

    converted = getattr(path, "to_graphics_path", None)
    if callable(converted):
        if even_odd is None:
            even_odd = getattr(path, "fill_mode", None) == FillMode.ALTERNATE
        if transform is None:
            transform = getattr(path, "transform", None)
        path = converted()
    if not isinstance(path, GraphicsPath):
        raise PdfValidationException(
            "draw_path takes a GraphicsPath (or an IPath), not "
            f"{type(path).__name__}."
        )
    return path, bool(even_odd), transform


class _GraphicsSection:
    """The open graphics state of :meth:`Page.graphics`."""

    __slots__ = ("_engine", "_page_index", "_state")

    def __init__(self, engine: Any, page_index: int, state: dict[str, Any]) -> None:
        self._engine = engine
        self._page_index = page_index
        self._state = state

    def __enter__(self) -> _GraphicsSection:
        self._engine.begin_page_graphics(self._page_index, **self._state)
        return self

    def __exit__(self, *exc: object) -> None:
        self._engine.end_page_graphics(self._page_index)


class Page:
    """A page of a PDF document."""

    # Declared, so a name that is not one of these raises instead of being
    # taken and quietly lost. These objects are rebuilt on demand -- ``pages[1]``
    # hands back a new one each time -- so an attribute set on a misspelling used
    # to vanish before the next statement, with the document saved unchanged.
    __slots__ = (
        "_annotations",
        "_artifacts_collection",
        "_document",
        "_index",
        "_page_info",
        "_paragraphs",
    )

    def __init__(self, document: Document, index: int):
        self._document = document
        self._index = page_index(index)
        self._page_info: Any = None

    @classmethod
    def _from_index(cls, document: Document, index: int) -> Page:
        """Create an internal page view from an engine index."""
        return cls(document, index + 1)

    @property
    def number(self) -> int:
        """The one-based number of this page, matching the .NET API."""
        return self._index + 1

    @property
    def page_info(self) -> PageInfo:
        """Get page information including size and margin.

        This property provides compatibility with Aspose.PDF for Python via .NET's
        page.page_info API. It returns a PageInfo object with width, height, and
        margin properties.

        Returns:
            PageInfo: Object containing page dimensions and margin information.
        """
        if self._page_info is None:
            self._page_info = PageInfo(self)
        return self._page_info

    @property
    def index(self) -> int:
        """The one-based page number; an alias of :attr:`number`."""
        return self.number

    @index.setter
    def index(self, value: int):
        # Internal use only or for legacy compatibility
        self._index = page_index(value)

    @property
    def label(self) -> str | None:
        """The page's label -- ``"iii"``, ``"12"``, ``"A-1"`` -- as a viewer shows it.

        ``None`` when the document has no page labels, where viewers show the
        page's position instead. Set labels through
        :attr:`Document.page_labels <aspose_pdf.Document.page_labels>`.
        """
        self._document._ensure_not_disposed()
        engine = self._document._engine_pdf
        return None if engine is None else engine.page_label(self._index)

    @property
    def rect(self) -> tuple[float, float, float, float]:
        """Get the page rectangle (MediaBox)."""
        self._document._ensure_not_disposed()
        if self._document._engine_pdf and self._index < len(
            self._document._engine_pdf.pages
        ):
            return self._document._engine_pdf.pages[self._index]
        return (0, 0, 0, 0)

    @property
    def annotations(self) -> AnnotationCollection:
        """Get the collection of annotations on the page."""
        self._document._ensure_not_disposed()
        if not hasattr(self, "_annotations"):
            self._annotations = AnnotationCollection(self)
        return self._annotations

    @property
    def _artifacts(self) -> ArtifactCollection:
        """Get the collection of artifacts on the page (internal use).

        This property provides access to the artifacts collection for
        internal use. For external code, artifacts should be managed
        through the page's annotation system.
        """
        self._document._ensure_not_disposed()
        if not hasattr(self, "_artifacts_collection"):
            self._artifacts_collection = ArtifactCollection(self)
        return self._artifacts_collection

    @property
    def artifacts(self) -> ArtifactCollection:
        """Get the collection of artifacts on the page.

        This property provides access to the artifacts collection for
        managing artifact annotations on the page.

        Returns
        -------
        ArtifactCollection
            The collection of artifacts on this page.
        """
        return self._artifacts

    @property
    def paragraphs(self) -> _ParagraphsCollection:
        """Get the collection of paragraph-like elements on the page.

        This collection holds graphics elements like :class:`~aspose_pdf.drawing.Graph`
        that can be added to the page.
        """
        self._document._ensure_not_disposed()
        if not hasattr(self, "_paragraphs"):
            from aspose_pdf.drawing import _ParagraphsCollection
            self._paragraphs = _ParagraphsCollection(self)
        return self._paragraphs

    @property
    def stamp_count(self) -> int:
        """Get the number of stamp annotations on this page.

        Returns:
            The count of annotations whose subtype is ``Stamp``.
        """
        self._document._ensure_not_disposed()
        return sum(
            1 for ann in self.annotations if ann.subtype == AnnotationType.STAMP
        )

    @property
    def file_attachments(self) -> EmbeddedFileCollection:
        """Get the collection of file-attachment annotations on this page.

        The collection is keyed by the annotation's ``/T`` (title) entry.
        Iteration yields :class:`FileAttachmentAnnotation` instances in page order.
        """
        self._document._ensure_not_disposed()
        return EmbeddedFileCollection(self)

    @property
    def media_box(self) -> tuple[float, float, float, float]:
        """The page's ``/MediaBox`` ``(x0, y0, x1, y1)`` -- the sheet it is on.

        The same rectangle as :attr:`rect`. Setting it changes the page's size;
        the sheet is the one box a page cannot be without, so it cannot be
        removed and has to have a width and a height above zero. A box that
        reaches outside the new sheet is not touched in the file -- it is
        intersected with it when read, as a reader does (ISO 32000-1 Table 30 for
        the crop box, 14.11.2 for the production boxes).
        """
        return self.rect

    @media_box.setter
    def media_box(self, value: tuple[float, float, float, float]) -> None:
        self._set_box("MediaBox", value)

    @property
    def size(self) -> PageSize:
        """The page's size in points, from its media box.

        Setting it resizes the sheet from its existing origin, so content keeps
        the coordinates it was authored at. Accepts a :class:`PageSize`, the name
        of one, or a plain ``(width, height)`` pair in points::

            page.size = PageSize.A4
            page.size = PageSize.A4.landscape()
            page.size = "legal"
            page.size = (300, 400)
        """
        x0, y0, x1, y1 = self.rect
        return PageSize(abs(x1 - x0), abs(y1 - y0))

    @size.setter
    def size(self, value: PageSize | tuple[float, float] | str) -> None:
        size = _coerce_page_size(value)
        x0, y0, _, _ = self.rect
        self._set_box("MediaBox", size.as_rect(x0, y0))

    @property
    def rotation(self) -> int:
        """The page rotation in degrees, clockwise (one of 0, 90, 180, 270).

        Inherited from parent page-tree nodes when not set on the page itself.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None or not hasattr(eng, "get_page_rotation"):
            return 0
        return eng.get_page_rotation(self._index)

    @rotation.setter
    def rotation(self, value: int) -> None:
        self._document._ensure_not_disposed()
        try:
            degrees = int(value)
        except (TypeError, ValueError):
            raise PdfValidationException("Rotation must be an integer number of degrees.")
        if degrees % 90 != 0:
            raise PdfValidationException("Rotation must be a multiple of 90 degrees.")
        eng = self._document._engine_pdf
        if eng is None or not hasattr(eng, "set_page_rotation"):
            raise AsposePdfException("Cannot set rotation: no underlying document.")
        eng.set_page_rotation(self._index, degrees)

    @property
    def rotate(self) -> int:
        """The page rotation in degrees (compatibility with Aspose.PDF for .NET).

        This property provides an alias for :attr:`rotation` that allows
        Aspose.PDF for Python via .NET code to set rotation using the
        :class:`Rotation` enum. Reading returns the rotation as an integer
        number of degrees.

        Examples:
            >>> page.rotate = Rotation.ON90  # Set to 90 degrees
            >>> deg = page.rotate  # Get rotation: 90
        """
        return self.rotation

    @rotate.setter
    def rotate(self, value: int | Rotation) -> None:
        self._document._ensure_not_disposed()
        from .rotation import Rotation

        # Convert Rotation enum to int, or pass through int
        if isinstance(value, Rotation):
            degrees = int(value)
        else:
            try:
                degrees = int(value)
            except (TypeError, ValueError):
                raise PdfValidationException(
                    "Rotation must be a Rotation enum value or an integer number of degrees."
                )
        if degrees % 90 != 0:
            raise PdfValidationException("Rotation must be a multiple of 90 degrees.")
        eng = self._document._engine_pdf
        if eng is None or not hasattr(eng, "set_page_rotation"):
            raise AsposePdfException("Cannot set rotation: no underlying document.")
        eng.set_page_rotation(self._index, degrees)

    def add_rotation(self, degrees: int | float) -> Page:
        """Rotate the page by a specified amount relative to its current rotation.

        The rotation is added to the page's current rotation and normalized to
        the range [0, 360) degrees. The result is always a multiple of 90 degrees.

        Parameters
        ----------
        degrees : int or float
            Degrees to rotate clockwise. Must be a multiple of 90 degrees.
            Negative values rotate counter-clockwise.

        Returns
        -------
        Page
            The same page for method chaining.

        Raises
        ------
        PdfValidationException
            If *degrees* is not a multiple of 90.

        Examples
        --------
        ::

            # Rotate 90 degrees clockwise from current orientation
            page.add_rotation(90)

            # Rotate 180 degrees (flip upright)
            page.add_rotation(180)

            # Rotate 90 degrees counter-clockwise
            page.add_rotation(-90)

            # Chain with other operations
            page.add_rotation(90).scale_content(0.9)
        """
        self._document._ensure_not_disposed()
        # Validate that the original value is a numeric type
        # Accept int, float, and any numeric type with __int__ (e.g., numpy.int64, Decimal)
        if isinstance(degrees, bool):
            raise PdfValidationException("Rotation degrees must be a numeric value.")
        if not (isinstance(degrees, (int, float)) or hasattr(degrees, "__int__")):
            raise PdfValidationException("Rotation degrees must be a numeric value.")

        # Validate that the value is a multiple of 90 before truncation
        # For floats, check the original value directly
        if isinstance(degrees, float):
            if degrees % 90 != 0.0:
                raise PdfValidationException("Rotation must be a multiple of 90 degrees.")
        # For other numeric types (int, Decimal, numpy types), convert to float for modulo check
        # to catch cases like Decimal('90.5') or numpy.int64(90) with fractional component
        else:
            try:
                degrees_float = float(degrees)
                if degrees_float % 90 != 0.0:
                    raise PdfValidationException("Rotation must be a multiple of 90 degrees.")
            except (TypeError, ValueError):
                raise PdfValidationException("Rotation degrees must be a numeric value.")

        delta = int(degrees)

        current = self.rotation
        new_rotation = (current + delta) % 360
        self.rotation = new_rotation
        return self

    @property
    def crop_box(self) -> tuple[float, float, float, float]:
        """The page CropBox ``(x0, y0, x1, y1)``; falls back to the MediaBox when unset.

        Assigning ``None`` removes the entry, which is how the page goes back to
        taking its visible region from the media box.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is not None and hasattr(eng, "get_page_crop_box"):
            box = eng.get_page_crop_box(self._index)
            if box is not None:
                return box
        return self.rect

    @crop_box.setter
    def crop_box(self, value: tuple[float, float, float, float] | None) -> None:
        self._set_box("CropBox", value)

    @property
    def bleed_box(self) -> tuple[float, float, float, float]:
        """The page's ``/BleedBox`` -- what a production run clips the page to.

        ISO 32000-1 14.11.2. Falls back to the :attr:`crop_box` when the page
        does not state one, as the entry's default is; a stated box is reported
        intersected with the media box, since no production box extends beyond
        the sheet. Assigning ``None`` removes the entry.

        Unlike the media and crop boxes this one is **not inheritable**, so a
        value on a page-tree node is not this page's bleed box.
        """
        return self._production_box("BleedBox")

    @bleed_box.setter
    def bleed_box(self, value: tuple[float, float, float, float] | None) -> None:
        self._set_box("BleedBox", value)

    @property
    def trim_box(self) -> tuple[float, float, float, float]:
        """The page's ``/TrimBox`` -- the finished page's size after trimming.

        Falls back to the :attr:`crop_box`, and behaves in every other way like
        :attr:`bleed_box`.
        """
        return self._production_box("TrimBox")

    @trim_box.setter
    def trim_box(self, value: tuple[float, float, float, float] | None) -> None:
        self._set_box("TrimBox", value)

    @property
    def art_box(self) -> tuple[float, float, float, float]:
        """The page's ``/ArtBox`` -- the extent of its meaningful content.

        Falls back to the :attr:`crop_box`, and behaves in every other way like
        :attr:`bleed_box`.
        """
        return self._production_box("ArtBox")

    @art_box.setter
    def art_box(self, value: tuple[float, float, float, float] | None) -> None:
        self._set_box("ArtBox", value)

    def scale_content(
        self,
        factor: float,
        factor_y: float | None = None,
        *,
        about: str = "center",
    ) -> Page:
        """Scale everything this page draws, leaving the sheet the size it is.

        One factor scales both axes; two scale them apart. ``about="center"``,
        the default, keeps the drawing centred on the sheet -- so
        ``page.scale_content(0.95)`` adds an even margin all round, which is what
        a printer's non-printable edge wants -- while ``about="origin"`` scales
        from the sheet's own origin and leaves the drawing's lower-left corner
        where it was.

        The page's operators are not rewritten: the content is put inside one
        ``q`` ... ``Q`` with the matrix at the top. Annotations travel with it,
        since an appearance stream is fitted to its ``/Rect`` by the reader.

        To change the sheet *and* the drawing together, use :meth:`resize`;
        to change the sheet alone, set :attr:`size`.

        Raises
        ------
        PdfValidationException
            If a factor is not a positive finite number, *about* is neither
            name, or the page's content restores a graphics state it never
            saved -- a page that cannot be wrapped without changing how it
            draws.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        if about not in ("center", "centre", "origin"):
            raise PdfValidationException(
                "about is 'center' or 'origin'"
            )
        # Through the engine's own validator, so "what a factor is" is decided
        # in one place: the centre anchor needs the numbers before the engine
        # would otherwise see them.
        from aspose_pdf.engine.simple_pdf import _positive_factor

        sx = _positive_factor(factor, "factor")
        sy = sx if factor_y is None else _positive_factor(factor_y, "factor_y")
        dx = dy = 0.0
        if about != "origin":
            x0, y0, x1, y1 = self.media_box
            # Keep the middle of the sheet where it is.
            dx = (x0 + x1) / 2 * (1.0 - sx)
            dy = (y0 + y1) / 2 * (1.0 - sy)
        eng.scale_page_content(self._index, sx, sy, dx=dx, dy=dy)
        return self

    def translate_content(self, dx: float, dy: float) -> Page:
        """Move existing content and annotations without changing the sheet.

        Offsets are finite PDF points in unrotated page coordinates: positive
        ``dx`` moves right and positive ``dy`` moves up. Text, images, paths and
        annotation geometry, including form widgets, move together. Page boxes
        and rotation are preserved; content moved outside them is clipped by
        the viewer as usual. Content added afterwards uses its own coordinates.

        Only this page's content is decoded, including in streaming mode.
        ``(0, 0)`` leaves the document untouched and reads no content. Invalid
        offsets and content that cannot be wrapped safely raise
        :class:`~aspose_pdf.exceptions.PdfValidationException` before edits.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        eng.scale_page_content(self._index, 1.0, dx=dx, dy=dy)
        return self

    def resize(
        self,
        size: PageSize | Sequence[float] | str,
        *,
        mode: str = "fit",
    ) -> Page:
        """Give this page a new sheet size and scale its drawing onto it.

        Setting :attr:`size` changes the sheet and leaves the drawing where it
        was, so a smaller sheet crops it and a larger one pads it. This scales
        the drawing with the sheet, which is what resizing a page usually means:
        ``page.resize(PageSize.LETTER)`` on an A4 page gives a Letter page
        showing the same thing.

        ``mode`` says what to do when the two shapes differ: ``"fit"`` (the
        default) keeps the aspect ratio and leaves an even margin on the long
        side, ``"fill"`` keeps it and lets the drawing run past the short side,
        and ``"stretch"`` scales the axes apart so the drawing fills the sheet
        exactly. The drawing is **centred** either way, and the sheet keeps its
        own origin.

        The crop and production boxes travel with the drawing; the media box
        becomes the size asked for.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        resolved = _coerce_page_size(size)
        eng.resize_page(
            self._index, resolved.width, resolved.height, mode=str(mode)
        )
        return self

    def set_page_size(self, width: float, height: float) -> Page:
        """Set the page size to the given width and height, scaling content to fit.

        This is a compatibility name for :meth:`resize` with ``mode="fit"``.
        It sets the page's MediaBox to ``(0, 0, width, height)`` and scales
        the page's drawing content onto the new sheet, centred with the
        aspect ratio preserved.

        Parameters
        ----------
        width : float
            Page width in points. Must be a finite positive number.
        height : float
            Page height in points. Must be a finite positive number.

        Returns
        -------
        Page
            The same page for method chaining.

        Raises
        ------
        ValueError
            If *width* or *height* is negative, zero, NaN, or infinite.

        Notes
        -----
        After calling ``page.set_page_size(w, h)``, ``page.size.width == w``
        and ``page.size.height == h`` (within floating-point tolerance),
        and ``page.media_box`` reflects the new size. The page's rotation
        is unchanged, and other boxes (CropBox, TrimBox, etc.) travel with
        the content as they are scaled.

        This method is provided for compatibility with Aspose.PDF for .NET
        code; it delegates to :meth:`resize` so the behavior is identical.
        """
        # Validate inputs early, raising ValueError as per the API contract.
        # This matches what PageSize.__post_init__ does internally.
        try:
            width = float(width)
        except (TypeError, ValueError):
            raise ValueError("width must be a number") from None
        try:
            height = float(height)
        except (TypeError, ValueError):
            raise ValueError("height must be a number") from None
        import math
        if not math.isfinite(width):
            raise ValueError("width must be finite")
        if not math.isfinite(height):
            raise ValueError("height must be finite")
        if width <= 0:
            raise ValueError("width must be above zero")
        if height <= 0:
            raise ValueError("height must be above zero")

        # Delegate to resize so the two can never disagree.
        return self.resize((width, height), mode="fit")

    def get_box(self, boundary: PageBoundary | str) -> tuple[float, float, float, float]:
        """The page box *boundary* names, with its default applied.

        Takes a :class:`~aspose_pdf.viewer_preferences.PageBoundary` -- the same
        enumeration the viewer preferences use to say which box to view or print
        -- so code holding one of those can ask for the geometry it names::

            page.get_box(document.viewer_preferences.view_area)
        """
        name = _box_name(boundary)
        if name == "MediaBox":
            return self.media_box
        if name == "CropBox":
            return self.crop_box
        return self._production_box(name)

    def get_page_rect(self, consider_rotation: bool = True) -> tuple[float, float, float, float]:
        """The page rectangle (CropBox or MediaBox fallback), optionally adjusted for rotation.

        This method provides compatibility with Aspose.PDF for .NET's ``GetPageRect``
        method. When *consider_rotation* is ``False``, it returns the same value as
        :meth:`get_box("CropBox")`. When ``True``, the rectangle is transformed
        according to the page's rotation so that after transformation the top-right
        corner is at (max X, max Y).

        Parameters
        ----------
        consider_rotation : bool, optional
            If ``True``, the rectangle is rotated according to the page's rotation
            (0, 90, 180, 270 degrees). Default is ``True``.

        Returns
        -------
        tuple[float, float, float, float]
            The page rectangle as ``(x0, y0, x1, y1)``.

        Raises
        ------
        ValueError
            If the page's rotation is not a multiple of 90 degrees.

        Notes
        -----
        The rotation is applied relative to the page's MediaBox. For a 90° or 270°
        rotation, the width and height are swapped in the resulting rectangle.
        """
        # Get the raw box (CropBox or MediaBox fallback)
        raw_box = self.get_box("CropBox")

        if not consider_rotation:
            return raw_box

        # Get the page's rotation, normalized to [0, 360)
        rot = self.rotation % 360

        # For 0° rotation, no transformation needed
        if rot == 0:
            return raw_box

        x0, y0, x1, y1 = raw_box
        mb = self.media_box
        w = mb[2] - mb[0]
        h = mb[3] - mb[1]

        # Rotate the rectangle coordinates based on page rotation
        # The rotation transforms coordinates so that after rotation, the
        # top-right corner is at (max X, max Y)
        if rot == 90:
            # 90° clockwise: (x, y) -> (y, w - x)
            pts = [(y, w - x) for x, y in [(x0, y0), (x0, y1), (x1, y0), (x1, y1)]]
        elif rot == 180:
            # 180°: (x, y) -> (w - x, h - y)
            pts = [(w - x, h - y) for x, y in [(x0, y0), (x0, y1), (x1, y0), (x1, y1)]]
        elif rot == 270:
            # 270° clockwise (90° counter-clockwise): (x, y) -> (h - y, x)
            pts = [(h - y, x) for x, y in [(x0, y0), (x0, y1), (x1, y0), (x1, y1)]]
        else:
            raise ValueError(f"Rotation {rot} is not a multiple of 90 degrees")

        xs, ys = zip(*pts)
        return (min(xs), min(ys), max(xs), max(ys))

    def set_box(
        self,
        boundary: PageBoundary | str,
        rect: tuple[float, float, float, float] | None,
    ) -> Page:
        """Set the page box *boundary* names; ``rect=None`` removes the entry.

        The media box cannot be removed, and returns this page so calls chain.
        """
        self._set_box(_box_name(boundary), rect)
        return self

    def _production_box(self, name: str) -> tuple[float, float, float, float]:
        """A bleed/trim/art box as stated, or the crop box it defaults to."""
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is not None and hasattr(eng, "get_page_box"):
            box = eng.get_page_box(self._index, name)
            if box is not None:
                return box
        return self.crop_box

    def _set_box(
        self, name: str, value: tuple[float, float, float, float] | None
    ) -> None:
        """Write one page box, validating it the way its own entry is read."""
        self._document._ensure_not_disposed()
        if value is not None:
            try:
                rect = tuple(float(v) for v in value)
            except (TypeError, ValueError):
                raise PdfValidationException(
                    f"{name} must be four numbers (x0, y0, x1, y1)."
                ) from None
            if len(rect) != 4:
                raise PdfValidationException(
                    f"{name} must be four numbers (x0, y0, x1, y1)."
                )
        else:
            rect = None
        eng = self._document._engine_pdf
        if eng is None or not hasattr(eng, "set_page_box"):
            raise AsposePdfException(f"Cannot set {name}: no underlying document.")
        eng.set_page_box(self._index, name, rect)

    @property
    def tab_order(self) -> str | None:
        """The page's explicit annotation tab order: row, column or structure.

        ``None`` means no supported setting is present. The PDF ``/Tabs`` entry
        is local to the page, not inherited. Unknown entries remain untouched.
        A compatible viewer applies the order to form widgets and annotations;
        structure order uses the document's existing structure tree.
        """
        self._document._ensure_not_disposed()
        engine = self._document._engine_pdf
        return None if engine is None else engine.get_page_tab_order(self._index)

    @tab_order.setter
    def tab_order(self, value: str | None) -> None:
        """Set ``row``, ``column`` or ``structure``, or clear with ``None``.

        Names and PDF codes R/C/S are case insensitive; surrounding whitespace
        is ignored. This writes metadata without reordering annotations or
        creating structure tags. The document's PDF version stays caller-set;
        ``/Tabs`` requires PDF 1.5 or newer.
        """
        self._document._ensure_not_disposed()
        engine = self._document._engine_pdf
        if engine is None:
            raise AsposePdfException("Cannot set tab order: no underlying document.")
        engine.set_page_tab_order(self._index, value)

    @property
    def actions(self) -> ActionCollection:
        """What the page does when it is opened or closed (``/AA``).

        ISO 32000-1 12.6.3, Table 194: ``open`` fires when the page becomes the
        one on screen, ``close`` when it stops being it::

            page.actions["open"] = JavaScriptAction("app.alert('here')")
            del page.actions["open"]
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        index = self._index
        return ActionCollection(
            PAGE_TRIGGERS,
            lambda: eng.get_page_actions(index),
            lambda key, action: eng.set_page_action(index, key, action),
            "page",
        )

    @property
    def content(self) -> bytes:
        """Get the page content stream.

        In streaming/lazy mode (opened via :meth:`~aspose_pdf.document.Document.open_streaming`)
        the content is decoded from the underlying COS document on demand.
        In normal mode the pre-loaded ``page_contents`` list is used.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            return b""
        if hasattr(eng, "get_page_content"):
            return eng.get_page_content(self._index)
        if self._index < len(eng.page_contents):
            return eng.page_contents[self._index]
        return b""

    def extract_images(self) -> list[Image]:
        """Extract all images from this page.

        Returns a list of :class:`Image` objects, each containing the raw image
        data, resource name, size in bytes, and detected format (e.g., "png", "jpg").

        The image bytes are the *decoded* sample bytes that the stream decoder
        produces, not the original encoded payload. To obtain the original bytes
        (e.g., a JPEG payload from a ``DCTDecode`` image), use the engine's
        :meth:`~aspose_pdf.engine.simple_pdf.SimplePdf.extract_images` directly.

        Returns
        -------
        list[Image]
            A list of image objects. Empty if the page has no images.
        """
        self._document._ensure_not_disposed()
        engine = self._document._engine_pdf
        if engine is None:
            return []

        # Get the engine's extract_images method - returns dict[name, bytes]
        if hasattr(engine, "extract_images"):
            images_dict = engine.extract_images()
        else:
            return []

        if not isinstance(images_dict, dict):
            return []

        # Filter to only images on this page
        page_index = self._index
        result = []

        # Get per-page image mapping if available
        if hasattr(engine, "extract_images_per_page"):
            page_map = engine.extract_images_per_page()
            image_names = page_map.get(page_index, [])
            for name in image_names:
                if name in images_dict:
                    data = images_dict[name]
                    result.append(Image(
                        data=data,
                        name=name,
                        size=len(data),
                        format=None,  # Format detection would require more logic
                    ))
        else:
            # Fallback: try to extract all images and return them
            for name, data in images_dict.items():
                result.append(Image(
                    data=data,
                    name=name,
                    size=len(data),
                    format=None,
                ))

        return result

    def extract_text(
        self, *, clip: Sequence[float] | None = None, skip_artifacts: bool = False,
        exclude_regions: Iterable[Sequence[float]] | None = None,
    ) -> str:
        """The text this page says, with the line breaks it was written in.

        Text-positioning operators are what separate one line from the next, so
        the result keeps them; how those lines are grouped into paragraphs is a
        judgement :meth:`to_markdown` and :meth:`to_html` make and this does
        not.
        ``clip=(x0, y0, x1, y1)`` selects glyphs whose font-metric bounding
        boxes overlap a rectangle in unrotated PDF coordinates with a lower-left
        origin. Characters without reliable geometry are omitted in this mode.
        The rectangle is independent of the page's CropBox and rotation; it
        does not modify the PDF. ``None`` preserves ordinary full-page extraction.
        ``skip_artifacts=True`` omits explicitly marked ``/Artifact`` content,
        such as tagged page numbers and watermarks. It defaults to ``False``.
        ``exclude_regions`` is an iterable of rectangles in the same coordinate
        space, removing any overlapping glyphs, including untagged headers and
        footers. Exclusions take priority over ``clip``. All rectangles are
        validated before decoding; ``None`` and empty iterables do not filter.
        Gaps between retained pieces are separated to avoid merging words.
        Logical /ActualText replacements are omitted whole when any underlying
        glyph is excluded. Unmeasurable text is omitted conservatively, without
        raw-string recovery, as with ``clip``. This only filters returned text;
        it is not PDF redaction and never changes the document.
        """
        self._document._ensure_not_disposed()
        engine = self._document._engine_pdf
        if engine is None:
            return ""
        return engine.extract_page_text(
            self._index, clip=clip, skip_artifacts=skip_artifacts,
            exclude_regions=exclude_regions,
        )

    def extract_words(
        self,
        *,
        clip: Sequence[float] | None = None,
        skip_artifacts: bool = False,
    ) -> list[TextWord]:
        """Return this page's words and PDF-coordinate bounds as frozen snapshots.

        See :meth:`Document.extract_words` for word boundaries and positioning
        limits. ``clip`` selects whole words with overlapping bounding boxes.
        Results retain this page's original one-based document number.
        """
        return self._document.extract_words(
            pages=[self.number], clip=clip, skip_artifacts=skip_artifacts
        )

    def export_words_json(
        self,
        destination: str | Path | BinaryIO | None = None,
        *,
        clip: Sequence[float] | None = None,
        skip_artifacts: bool = False,
        overwrite: bool = True,
    ) -> bytes:
        """Export this page's words with their original one-based page number.

        See :meth:`Document.export_words_json` for the schema and output policy.
        """
        return self._document.export_words_json(
            destination,
            pages=[self.number],
            clip=clip,
            skip_artifacts=skip_artifacts,
            overwrite=overwrite,
        )

    def export_words_csv(
        self,
        destination: str | Path | BinaryIO | None = None,
        *,
        clip: Sequence[float] | None = None,
        skip_artifacts: bool = False,
        delimiter: str = ",",
        encoding: str = "utf-8",
        overwrite: bool = True,
    ) -> bytes:
        """Export this page's words; see Document.export_words_csv."""
        return self._document.export_words_csv(
            destination, pages=[self.number], clip=clip,
            skip_artifacts=skip_artifacts, delimiter=delimiter,
            encoding=encoding, overwrite=overwrite,
        )

    def export_words_zip(
        self,
        destination: str | Path | BinaryIO | None = None,
        *,
        clip: Sequence[float] | None = None,
        skip_artifacts: bool = False,
        delimiter: str = ",",
        encoding: str = "utf-8",
        compression: str = "deflate",
        compresslevel: int = 6,
        include_manifest: bool = False,
        overwrite: bool = True,
    ) -> bytes:
        """Return this page's words as CSV in a ZIP archive.

        Names are ``words-page-0001.csv``, ``words-page-0002.csv``, etc.,
        following the requested one-based page order (including repeats).
        ``None`` selects all pages; ``[]`` selects none. Extraction and
        clipping follow :meth:`extract_words`. Selected pages are read one
        at a time, without rendering or image decoding.

        CSV preserves cell strings, with standard quoting and CRLF records.
        ``encoding='utf-8-sig'`` adds a spreadsheet BOM per CSV.

        ``include_manifest=True`` adds a versioned UTF-8 ``manifest.json``
        with archive names, original page indices, word counts and encoded
        file sizes.

        ZIP uses ``'deflate'`` (level 0..9) or ``'stored'``, fixed timestamps
        and regular-file permissions. Empty results produce a valid empty ZIP
        or a manifest with no pages. Selection, word counts, CSV bytes,
        manifest and archive buffers obey :class:`PdfLoadLimits`.

        The archive is completed before output is touched. Paths are written
        atomically with parent directories created; ``overwrite=False`` refuses
        existing files. Binary streams retry short writes at their current
        position and remain open; write failures can leave partial stream output.
        The source PDF is not edited.

        This is a convenience method that delegates to
        ``Document.export_words_zip`` with ``pages=[self.number]``.
        """
        return self._document.export_words_zip(
            destination, pages=[self.number], clip=clip,
            skip_artifacts=skip_artifacts, delimiter=delimiter,
            encoding=encoding, compression=compression,
            compresslevel=compresslevel, include_manifest=include_manifest,
            overwrite=overwrite,
        )

    def export_annotations_zip(
        self,
        destination: str | Path | BinaryIO | None = None,
        *,
        subtypes: str | Iterable[str] | None = None,
        delimiter: str = ",",
        encoding: str = "utf-8",
        compression: str = "deflate",
        compresslevel: int = 6,
        include_manifest: bool = False,
        overwrite: bool = True,
    ) -> bytes:
        """Return this page's annotations as CSV in a ZIP archive.

        Names are ``annotations-page-0001.csv``, ``annotations-page-0002.csv``,
        etc., following the requested one-based page order (including repeats).
        ``None`` selects all pages; ``[]`` selects none. Filters and snapshot
        IDs match :meth:`export_annotations_json`, including popups/widgets by
        default. Selected pages are read one at a time without decoding page
        content or appearance streams.

        CSV follows :meth:`export_annotations_csv`: columns are ``page_number``
        (one-based), ``annotation_index`` (zero-based), ``id``, ``subtype``,
        ``author``, ``subject``, ``contents``, ``created``, ``modified``,
        ``in_reply_to``, ``popup`` and ``parent``. Quoting preserves Unicode,
        double quotes, delimiters and embedded newlines with CRLF records.
        ``encoding="utf-8-sig"`` adds a spreadsheet BOM; semicolon, tab and
        other single-character delimiters are supported.

        ZIP uses ``'deflate'`` (level 0..9) or ``'stored'``, fixed timestamps
        and regular-file permissions. Empty results produce a valid empty ZIP
        or a manifest with no pages. Selection, entry counts, annotation counts,
        member bytes and cumulative CSV/manifest bytes obey :class:`PdfLoadLimits`.

        The archive is completed before output is touched. Paths are written
        atomically with parent directories created; ``overwrite=False`` refuses
        existing files. Binary streams retry short writes at their current
        position and remain open; write failures can leave partial stream output.
        The source PDF is not edited.

        This is a convenience method that delegates to
        ``Document.export_annotations_zip`` with ``pages=[self.number]``.
        """
        return self._document.export_annotations_zip(
            destination, pages=[self.number], subtypes=subtypes,
            delimiter=delimiter, encoding=encoding, compression=compression,
            compresslevel=compresslevel, include_manifest=include_manifest,
            overwrite=overwrite,
        )

    def search_text(
        self,
        pattern: str | re.Pattern[str],
        *,
        regex: bool = False,
        case_sensitive: bool = True,
        context_chars: int = 40,
    ) -> list[TextSearchMatch]:
        """Search this page with context; see Document.search_text."""
        return self._document.search_text(
            pattern, pages=[self.number], regex=regex,
            case_sensitive=case_sensitive, context_chars=context_chars,
        )

    def find_text(
        self,
        pattern: str | re.Pattern[str],
        *,
        regex: bool = False,
        case_sensitive: bool = True,
    ) -> list[str]:
        """Return matched text strings for this page; see Document.find_text."""
        return self._document.find_text(
            pattern, pages=[self.number], regex=regex,
            case_sensitive=case_sensitive,
        )

    def find_texts(
        self,
        patterns: Mapping[str | re.Pattern[str], str],
        *,
        regex: bool = False,
        case_sensitive: bool = True,
    ) -> dict:
        """Return matched text strings for multiple patterns on this page.

        This is a batch version of :meth:`find_text`. It performs the same
        pattern matching for each pattern but returns only the matched
        substrings for each pattern in a dictionary.

        Args:
            patterns: A mapping of search patterns to names. Keys may be strings
                or compiled regex patterns; values are labels used in the result.
            regex: Treat all string patterns as regular expressions (default: False).
            case_sensitive: Match case exactly (default: True).

        Returns:
            A dictionary mapping each pattern key to a list of matched text strings
            in page order. Empty lists for patterns with no matches.

        Example:
            >>> results = page.find_texts({"Old": "old_name", "New": "new_name"})
            >>> # results is {"Old": ["Old", "Old"], "New": ["New"]}
        """
        return self._document.find_texts(
            patterns, pages=[self.number], regex=regex,
            case_sensitive=case_sensitive,
        )

    def search_texts(
        self,
        patterns: Mapping[str | re.Pattern[str], str],
        *,
        regex: bool = False,
        case_sensitive: bool = True,
        context_chars: int = 40,
    ) -> dict:
        """Return search results for multiple patterns on this page with context.

        This is a batch version of :meth:`search_text`. It performs the same
        pattern matching for each pattern, returning matches with page-local
        character offsets, context, and geometry.

        Args:
            patterns: A mapping of search patterns to names. Keys may be strings
                or compiled regex patterns; values are labels used in the result.
            regex: Treat all string patterns as regular expressions (default: False).
            case_sensitive: Match case exactly (default: True).
            context_chars: Number of context characters before and after each
                match (default: 40).

        Returns:
            A dictionary mapping each pattern key to a list of :class:`TextSearchMatch`
            instances in page order. Empty lists for patterns with no matches.

        Example:
            >>> results = page.search_texts({"invoice": "inv", "amount": "amt"})
            >>> # results is {"invoice": [TextSearchMatch(...), ...], "amount": [...]}
        """
        return self._document.search_texts(
            patterns, pages=[self.number], regex=regex,
            case_sensitive=case_sensitive, context_chars=context_chars,
        )

    def export_search_json(
        self,
        pattern: str | re.Pattern[str],
        destination: str | Path | BinaryIO | None = None,
        *,
        regex: bool = False,
        case_sensitive: bool = True,
        context_chars: int = 40,
        overwrite: bool = True,
    ) -> bytes:
        """Export this page's matches; see Document.export_search_json."""
        return self._document.export_search_json(
            pattern, destination, pages=[self.number], regex=regex,
            case_sensitive=case_sensitive, context_chars=context_chars,
            overwrite=overwrite,
        )

    def export_search_csv(
        self,
        pattern: str | re.Pattern[str],
        destination: str | Path | BinaryIO | None = None,
        *,
        regex: bool = False,
        case_sensitive: bool = True,
        context_chars: int = 40,
        delimiter: str = ",",
        encoding: str = "utf-8",
        overwrite: bool = True,
    ) -> bytes:
        """Export this page's matches; see Document.export_search_csv."""
        return self._document.export_search_csv(
            pattern, destination, pages=[self.number], regex=regex,
            case_sensitive=case_sensitive, context_chars=context_chars,
            delimiter=delimiter, encoding=encoding, overwrite=overwrite,
        )

    def add_text(
        self,
        text: str,
        x: float,
        y: float,
        *,
        font_size: float = 12.0,
        font_name: str | None = None,
        font: FontDescriptor | bytes | bytearray | str | Path | None = None,
        color: ColorValue = (0.0, 0.0, 0.0),
        tag: str | None = None,
        actual_text: str | None = None,
        artifact: bool | str | None = None,
        layout: TextLayoutOptions | None = None,
        font_style: int = 0,
        invisible: bool = False,
    ) -> Page:
        """Append positioned text to this page.

        ``font_name`` selects the Standard-14 path. Pass ``font`` as a
        :class:`FontDescriptor`, bytes, bytearray, or filesystem path to embed
        and subset a Unicode Type0/CID font. Pass ``layout`` to enable
        OpenType shaping, bidirectional text, font fallback, wrapping, and
        alignment through :class:`~aspose_pdf.text_layout.TextLayoutOptions`.

        ``color`` is grey, RGB or CMYK: one, three or four components, a single
        number for grey, a ``"#rrggbb"`` string, or an
        :class:`~aspose_pdf.color.Color`. Grey and RGB channels may be 0..1 or
        0..255; CMYK is 0..1.

        ``font_style`` sets the font style for the text. Use constants from
        :class:`~aspose_pdf.text.FontStyles` (e.g., ``FontStyles.UNDERLINE``)
        or combine them with bitwise OR.

        ``artifact`` marks this as **decoration** rather than content:
        ``True`` for a bare ``/Artifact``, or one of ``"Pagination"``,
        ``"Layout"``, ``"Page"`` to say which kind (ISO 32000-1 14.8.2.2). A
        tagged document needs every mark to be one or the other (ISO 14289-1
        7.1), so a rule or a running head drawn by hand says so this way.
        Asking for an artifact *and* a tag is refused.

        ``invisible`` makes the text invisible in the rendered output while
        keeping it searchable. Invisible text uses PDF text rendering mode 3.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        eng.add_text_to_page(
            self._index,
            text,
            x,
            y,
            font_size=font_size,
            font_name=font_name,
            font=font,
            color=color,
            tag=tag,
            actual_text=actual_text,
            artifact=artifact,
            layout=layout,
            font_style=font_style,
            invisible=invisible,
        )
        return self

    def get_text_width(
        self, text: str, *, font_name: str = "Helvetica", font_size: float = 12.0
    ) -> float:
        """Return the width in points that *text* would occupy when rendered.

        The width is calculated using the same font metrics resolution as
        :meth:`add_text`. Standard 14 fonts are resolved through the library's
        internal font registry (e.g., ``"Arial"`` → ``"Helvetica"``).

        Args:
            text: The text to measure. Must not be empty.
            font_name: The font name. Defaults to ``"Helvetica"``. Standard
                font aliases like ``"Arial"`` are supported.
            font_size: Font size in points. Must be positive.

        Returns:
            The width in points that *text* would occupy with the given font
            and size.

        Raises:
            ValueError: If *text* is empty or *font_size* is less than or
                equal to zero.
            FontEmbeddingException: If *font_name* cannot be resolved to a
                standard font.

        Example:
            >>> doc = Document()
            >>> page = doc.pages.add()
            >>> page.get_text_width("H", font_name="Helvetica", font_size=12.0)
            8.664
        """
        self._document._ensure_not_disposed()
        if not text:
            raise ValueError("text must not be empty")
        if font_size <= 0:
            raise ValueError("font_size must be positive")

        # Normalize font name using the same mechanism as add_text
        from aspose_pdf.engine.std_fonts import StandardFonts
        from aspose_pdf.font_registry import FontRegistry

        raw_font_name = str(font_name).lstrip("/")
        normalized_name = FontRegistry.STANDARD_FONTS.get(raw_font_name, raw_font_name)

        # Check if font is a standard 14 font
        if normalized_name not in StandardFonts.ALL():
            raise FontEmbeddingException(
                f"Font '{font_name}' cannot be resolved: not a standard 14 font"
            )

        # Encode text to codes using the font's encoding
        encoding = StandardFonts.get_default_encoding(normalized_name)
        from aspose_pdf.engine.agl import encode_with_base_encoding

        codes = encode_with_base_encoding(text, encoding)
        if codes is None:
            raise ValueError(
                f"text contains characters not present in the '{font_name}' font encoding"
            )

        # Calculate width using std_metrics
        from aspose_pdf.engine.std_metrics import text_width

        width = text_width(codes, normalized_name, font_size)

        return width

    def add_image(
        self,
        image: bytes | bytearray | str | Path,
        x: float,
        y: float,
        width: float | None = None,
        height: float | None = None,
        *,
        fit: str = "stretch",
        anchor: str = "center",
        pixel_width: int | None = None,
        pixel_height: int | None = None,
        color_space: str = "DeviceRGB",
        bits_per_component: int = 8,
        name: str | None = None,
        tag: str | None = None,
        alt: str | None = None,
        actual_text: str | None = None,
        artifact: bool | str | None = None,
    ) -> str:
        """Place an image on this page and return its resource name.

        JPEG, PNG and explicit raw samples work without optional dependencies.
        Static BMP, GIF and WebP require the ``images`` extra; transparency is
        preserved, and animated inputs are rejected. Omitted display dimensions
        default to the corresponding pixel dimensions in PDF points.

        ``fit="stretch"`` (the default) scales each axis independently.
        ``fit="contain"`` preserves proportions and fits the entire image
        within ``(x, y, width, height)``, leaving unused space transparent.
        ``fit="cover"`` preserves proportions and clips the image to that
        frame. Both require positive finite width and height. ``anchor`` chooses
        its position: ``"center"`` (default), ``"top_left"``, ``"top"``,
        ``"top_right"``, ``"left"``, ``"right"``, ``"bottom_left"``,
        ``"bottom"`` or ``"bottom_right"``. For cover, it chooses the retained
        part of the image. Top/bottom follow the frame's current user space,
        before surrounding transforms or page rotation. Valid anchors have no
        effect with stretch. Invalid anchors raise ``PdfValidationException``
        before reading image files or decoding pixels. Fitting changes placement
        only: source pixels and page boxes are preserved.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        from aspose_pdf.engine.image_fitting import validate_anchor

        validate_anchor(anchor)
        if isinstance(image, (str, Path)):
            path = Path(image)
            eng._load_budget.check(
                path.stat().st_size,
                "max_input_bytes",
                "authored image input bytes",
            )
            data = path.read_bytes()
        elif isinstance(image, (bytes, bytearray)):
            data = bytes(image)
        else:
            raise TypeError("image must be bytes, bytearray, str, or Path")
        return eng.add_image_to_page(
            self._index,
            data,
            x,
            y,
            width,
            height,
            fit=fit,
            anchor=anchor,
            pixel_width=pixel_width,
            pixel_height=pixel_height,
            color_space=color_space,
            bits_per_component=bits_per_component,
            name=name,
            tag=tag,
            alt=alt,
            actual_text=actual_text,
            artifact=artifact,
        )

    def draw_rectangle(
        self,
        x: float,
        y: float,
        width: float,
        height: float,
        *,
        stroke_color: ColorValue | None = (0.0, 0.0, 0.0),
        fill_color: ColorValue | None = None,
        line_width: float = 1.0,
        tag: str | None = None,
        alt: str | None = None,
        actual_text: str | None = None,
        artifact: bool | str | None = None,
        **style: Any,
    ) -> Page:
        """Append a stroked and/or filled rectangle to this page.

        Both colours take grey, RGB or CMYK -- see :meth:`add_text` -- and
        ``None`` leaves that half of the paint out: no fill, or no stroke.
        ``**style`` is the rest of :meth:`draw_path`'s painting options -- dash,
        caps, joins, opacity, blend mode, transform -- since a rectangle is one
        path like any other.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        eng.draw_rectangle_on_page(
            self._index,
            x,
            y,
            width,
            height,
            stroke_color=stroke_color,
            fill_color=fill_color,
            line_width=line_width,
            tag=tag,
            alt=alt,
            actual_text=actual_text,
            artifact=artifact,
            **style,
        )
        return self

    def draw_path(
        self,
        path: GraphicsPath | Any,
        *,
        stroke_color: ColorValue | None = (0.0, 0.0, 0.0),
        fill_color: ColorValue | None = None,
        line_width: float = 1.0,
        even_odd: bool | None = None,
        line_cap: str | int | None = None,
        line_join: str | int | None = None,
        miter_limit: float | None = None,
        dash: Any = None,
        opacity: float | None = None,
        fill_opacity: float | None = None,
        stroke_opacity: float | None = None,
        blend_mode: str | None = None,
        transform: Any = None,
        tag: str | None = None,
        alt: str | None = None,
        actual_text: str | None = None,
        artifact: bool | str | None = None,
    ) -> Page:
        """Append a :class:`~aspose_pdf.paths.GraphicsPath` to this page.

        Build the path first -- lines, cubic curves, rectangles, ellipses,
        polygons -- then say how to paint it::

            from aspose_pdf import GraphicsPath

            wedge = GraphicsPath().move_to(300, 400).line_to(400, 460).curve_to(
                430, 470, 450, 440, 460, 410
            ).close()
            page.draw_path(wedge, fill_color="#336699", stroke_color=(0, 0, 0))

        ``stroke_color`` and ``fill_color`` take grey, RGB or CMYK (see
        :meth:`add_text`); ``None`` leaves that half of the paint out, and a path
        with neither is refused rather than written as an invisible operator.
        ``even_odd`` fills by the even-odd rule instead of the nonzero winding
        rule (ISO 32000-1 8.5.3.3), which is what decides whether a hole inside a
        shape is a hole. An :class:`~aspose_pdf.presentation.IPath` is accepted
        too, and its own ``fill_mode`` and ``transform`` are used for whichever of
        the two is not given here.

        The line is drawn with ``line_width``, ``line_cap`` (``"butt"``,
        ``"round"``, ``"square"``), ``line_join`` (``"miter"``, ``"round"``,
        ``"bevel"``), ``miter_limit`` and ``dash`` -- a sequence of on/off lengths,
        or ``(pattern, phase)``.

        ``opacity`` makes the whole drawing transparent, ``fill_opacity`` and
        ``stroke_opacity`` each half of it, and ``blend_mode`` is one of the
        sixteen of 11.3.5; the three are written as an ``/ExtGState``, and a state
        the page already has is reused rather than added again. ``transform`` is
        six numbers ``(a, b, c, d, e, f)`` -- or an
        :class:`~aspose_pdf.presentation.IMatrix` -- applied to this drawing only.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        path, even_odd, transform = _resolve_path(path, even_odd, transform)
        eng.draw_path_on_page(
            self._index,
            path,
            stroke_color=stroke_color,
            fill_color=fill_color,
            line_width=line_width,
            even_odd=even_odd,
            line_cap=line_cap,
            line_join=line_join,
            miter_limit=miter_limit,
            dash=dash,
            opacity=opacity,
            fill_opacity=fill_opacity,
            stroke_opacity=stroke_opacity,
            blend_mode=blend_mode,
            transform=transform,
            tag=tag,
            alt=alt,
            actual_text=actual_text,
            artifact=artifact,
        )
        return self

    def graphics(
        self,
        *,
        transform: Any = None,
        clip: GraphicsPath | None = None,
        clip_even_odd: bool = False,
        opacity: float | None = None,
        fill_opacity: float | None = None,
        stroke_opacity: float | None = None,
        blend_mode: str | None = None,
    ) -> Any:
        """A context manager holding a graphics state over what is drawn inside it.

        Everything appended to the page in the block is drawn under that state --
        text and images included, which is how either of those is rotated, scaled
        or made transparent::

            with page.graphics(transform=(0, 1, -1, 0, 500, 100)):
                page.add_text("sideways", 0, 0, font_size=18)

            with page.graphics(clip=GraphicsPath().circle(300, 400, 80)):
                page.add_image("photo.jpg", 220, 320, 160, 160)

        ``clip`` confines the block to the inside of a path (``W n``, ISO 32000-1
        8.5.4), and the state is undone when the block ends, so the rest of the
        page is unaffected. The other arguments are :meth:`draw_path`'s.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        return _GraphicsSection(
            eng,
            self._index,
            {
                "transform": transform,
                "clip": clip,
                "clip_even_odd": clip_even_odd,
                "opacity": opacity,
                "fill_opacity": fill_opacity,
                "stroke_opacity": stroke_opacity,
                "blend_mode": blend_mode,
            },
        )

    def draw_line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        stroke_color: ColorValue = (0.0, 0.0, 0.0),
        line_width: float = 1.0,
        tag: str | None = None,
        alt: str | None = None,
        actual_text: str | None = None,
        artifact: bool | str | None = None,
        **style: Any,
    ) -> Page:
        """Append a stroked line segment to this page.

        ``stroke_color`` takes grey, RGB or CMYK -- see :meth:`add_text` --
        and ``**style`` is the rest of :meth:`draw_path`'s painting options, so a
        line can be dashed, capped, transparent or turned.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        eng.draw_line_on_page(
            self._index,
            x1,
            y1,
            x2,
            y2,
            stroke_color=stroke_color,
            line_width=line_width,
            tag=tag,
            alt=alt,
            actual_text=actual_text,
            artifact=artifact,
            **style,
        )
        return self

    @layout_api
    def add_table(
        self,
        table: Table,
        x: float,
        y: float,
        *,
        bottom_margin: float = 36.0,
        tag: bool = True,
    ) -> dict[str, Any]:
        """Draw *table* with its top-left corner at ``(x, y)`` on this page.

        Cell text is wrapped to its column with the font's own advances, rows
        grow to hold what they are given, and a table taller than the room left
        **continues onto the next page** -- repeating the rows marked as headers,
        adding a page like this one when there is none to continue onto. Pass
        ``bottom_margin`` to say how much to leave at the foot of a page.

        The structure is tagged as it is drawn -- a ``/Table`` of ``/TR`` of
        ``/TH`` and ``/TD``, nested as ISO 32000-1 14.8.4.3 asks -- unless
        ``tag=False``.

        Returns ``{"pages": [...], "bottom": y, "rows": n}``: the pages drawn on,
        where the last row ended, and how many rows were placed -- so the next
        thing on the page knows where to go.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        from aspose_pdf.engine import tables as engine_tables

        return engine_tables.draw(
            eng,
            self._index,
            table,
            float(x),
            float(y),
            bottom_margin=float(bottom_margin),
            tag=bool(tag),
        )

    @layout_api
    def add_text_block(
        self,
        block: TextBlock,
        x: float,
        y: float,
        *,
        bottom_margin: float = 36.0,
        tag: bool = True,
    ) -> dict[str, Any]:
        """Draw *block* with the top-left of its measure at ``(x, y)``.

        Text is wrapped to the block's ``width`` -- or to the room between *x*
        and the right edge of the page -- with the font's own advances, lines
        are aligned (``left``, ``center``, ``right`` or ``justify``), and a
        block taller than the room left **continues onto the next page**, adding
        a page like this one when there is none to continue onto. Pass
        ``bottom_margin`` to say how much to leave at the foot of a page.

        Unlike :meth:`add_text` with ``layout=TextLayoutOptions(...)``, this
        needs no embedded font and no optional dependency: the standard 14 fonts
        are measured by their own advances. What it does not do is shape, so
        right-to-left and complex scripts still want that path.

        Paragraphs can set ``widow_lines`` and ``orphan_lines`` for minimum
        fragment lengths before and after page breaks, and ``keep_with_next``
        to keep headings with following text. Impossible constraints are
        relaxed so every line stays within the page bounds.

        Each paragraph is tagged with its own structure type -- ``/P`` unless it
        says otherwise -- and a paragraph continued onto the next page stays one
        element. Pass ``tag=False`` to leave the text untagged.

        Returns ``{"pages": [...], "bottom": y, "lines": n}``: the pages drawn
        on, where the text ended, and how many lines were placed -- so the next
        thing on the page knows where to go.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        from aspose_pdf.engine import text_blocks as engine_text_blocks

        return engine_text_blocks.draw(
            eng,
            self._index,
            block,
            float(x),
            float(y),
            bottom_margin=float(bottom_margin),
            tag=bool(tag),
        )

    @layout_api
    def add_list(
        self,
        text_list: TextList,
        x: float,
        y: float,
        *,
        bottom_margin: float = 36.0,
        tag: bool = True,
    ) -> dict[str, Any]:
        """Draw *text_list* with the top-left of its measure at ``(x, y)``.

        Items are bulleted, or numbered with ``ordered=True``, and the marker
        sits in a gutter to the left of a body wrapped to the list's ``width``
        -- or to the room between *x* and the right edge of the page. Sub-items
        are set in one step further and get the next depth's marker, with an
        ordered list's numbering restarting at each sub-list. A list taller than
        the room left **continues onto the next page**, adding a page like this
        one when there is none, and an item's marker always goes on the page its
        first line goes on.

        The result is tagged as the nested ``/L`` → ``/LI`` → ``/Lbl`` +
        ``/LBody`` that ISO 32000-1 asks for, with the ``/ListNumbering`` of
        Table 345 where the markers have a standard name -- so a reader that
        cannot see the glyphs still knows an ordered list from an unordered one.
        A list continued onto the next page stays one list. Pass ``tag=False``
        to leave it untagged.

        Returns ``{"pages": [...], "bottom": y, "items": n}``: the pages drawn
        on, where the list ended, and how many items were placed -- so the next
        thing on the page knows where to go.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        from aspose_pdf.engine import lists as engine_lists

        return engine_lists.draw(
            eng,
            self._index,
            text_list,
            float(x),
            float(y),
            bottom_margin=float(bottom_margin),
            tag=bool(tag),
        )

    def add_stamp(self, stamp: Stamp) -> Page:
        """Put *stamp* on this page, over or under what it already draws.

        See :mod:`aspose_pdf.stamps`: the stamp is placed inside the part of
        the page a reader shows, with the page's rotation undone so it stands
        upright.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        from aspose_pdf.engine import stamps as engine_stamps

        engine_stamps.apply(eng, stamp, [self._index])
        return self

    def add_header(
        self,
        text: str,
        font_size: float = 10.0,
        margin: float = 18.0,
        **options: Any,
    ) -> Page:
        """Put *text* along the top of this page.

        Args:
            text: The header text to display. Use ``{page}`` and ``{total}`` for
                dynamic page numbers (requires PageNumberStamp).
            font_size: Font size in points (default: 10).
            margin: Distance from the top edge in points (default: 18).
            **options: Additional TextStamp options (font_name, color, etc.).

        Returns:
            Self for method chaining.

        Example:
            page.add_header("Confidential", font_size=12, color=(1, 0, 0))
            page.add_header("Page {page}", font_size=9)  # uses PageNumberStamp
        """
        from aspose_pdf.stamps import PageNumberStamp, TextStamp, VerticalAlignment

        y_indent = -float(margin)
        # Use PageNumberStamp for {page} or {total} placeholders
        if "{page}" in text or "{total}" in text:
            stamp = PageNumberStamp(
                value=text,
                font_size=font_size,
                vertical_alignment=VerticalAlignment.TOP,
                y_indent=y_indent,
                **options,
            )
        else:
            stamp = TextStamp(
                value=text,
                font_size=font_size,
                vertical_alignment=VerticalAlignment.TOP,
                y_indent=y_indent,
                **options,
            )
        return self.add_stamp(stamp)

    def add_footer(
        self,
        text: str,
        font_size: float = 10.0,
        margin: float = 18.0,
        **options: Any,
    ) -> Page:
        """Put *text* along the bottom of this page.

        Args:
            text: The footer text to display. Use ``{page}`` and ``{total}`` for
                dynamic page numbers (requires PageNumberStamp).
            font_size: Font size in points (default: 10).
            margin: Distance from the bottom edge in points (default: 18).
            **options: Additional TextStamp options (font_name, color, etc.).

        Returns:
            Self for method chaining.

        Example:
            page.add_footer("Page {page} of {total}", font_size=9, color=(0.5, 0.5, 0.5))
        """
        from aspose_pdf.stamps import PageNumberStamp, TextStamp, VerticalAlignment

        y_indent = float(margin)
        # Use PageNumberStamp for {page} or {total} placeholders
        if "{page}" in text or "{total}" in text:
            stamp = PageNumberStamp(
                value=text,
                font_size=font_size,
                vertical_alignment=VerticalAlignment.BOTTOM,
                y_indent=y_indent,
                **options,
            )
        else:
            stamp = TextStamp(
                value=text,
                font_size=font_size,
                vertical_alignment=VerticalAlignment.BOTTOM,
                y_indent=y_indent,
                **options,
            )
        return self.add_stamp(stamp)

    def __repr__(self) -> str:
        return f"Page({self.number})"

    def accept(self, visitor: Any) -> None:
        """Dispatch this page to an object implementing ``visit(page)``.

        Args:
            visitor: The visitor object to accept.

        Raises:
            TypeError: If ``visitor`` does not provide a callable ``visit`` method.
        """
        visit = getattr(visitor, "visit", None)
        if not callable(visit):
            raise TypeError("Page visitor must provide a callable visit(page) method.")
        visit(self)

    def is_blank(
        self,
        *,
        dpi: float = 72.0,
        white_threshold: int = 250,
        max_ink_ratio: float = 0.0,
        include_annotations: bool = True,
    ) -> bool:
        """Whether this page renders blank on white paper at the chosen DPI.

        A pixel is ink if any RGB channel is below ``white_threshold`` (1-255).
        The page is blank if the ink fraction is at most ``max_ink_ratio``
        (0-1). Defaults tolerate near-white paper and no darker pixels. Increase
        the ratio explicitly to tolerate scan noise. Visible annotations count
        unless ``include_annotations=False``. CropBox, rotation and layer
        visibility follow :meth:`render`; antialiasing is disabled.

        This is a visual heuristic at a finite resolution, with the shared
        renderer's limitations. Hidden data can remain on a blank-looking page.
        Nothing is removed or modified; render errors and resource limits
        propagate. Higher DPI can reveal smaller marks at a higher cost.
        """
        from aspose_pdf.engine.blank_pages import is_blank

        self._document._ensure_not_disposed()
        return is_blank(
            self,
            dpi=dpi,
            white_threshold=white_threshold,
            max_ink_ratio=max_ink_ratio,
            include_annotations=include_annotations,
        )

    def get_content_bounds(
        self,
        *,
        dpi: float = 72.0,
        white_threshold: int = 250,
        include_annotations: bool = True,
    ) -> tuple[float, float, float, float] | None:
        """Measure visible ink without modifying this page or its boxes.

        Return ``(x0, y0, x1, y1)`` in unrotated PDF user coordinates with a
        lower-left origin, clamped to the effective CropBox. Return None when
        no ink is found. A full-bleed page returns its visible box. The tuple
        is detached and remains usable after the document is closed.

        Render on white paper without antialiasing at finite positive ``dpi``.
        A pixel is ink if any RGB channel is strictly below the integer
        ``white_threshold`` (1-255). Visible annotation and widget appearances
        count unless ``include_annotations=False``. Rotation, clipping, layer
        visibility and font substitution follow render(). Pixel edges are
        mapped back using DPI, not rounded raster dimensions. Coordinates are
        page user units; UserUnit is not applied separately by this helper.

        This is a visual heuristic, not exact object geometry or OCR. Tiny or
        faint marks may be missed; dark speckles and scan borders count as ink.
        Cropped-out or invisible stored data is not measured. Higher DPI costs
        more time and memory. Only this page is rendered, under resource limits;
        parser/render failures propagate. No page box, content, annotation or
        extraction cursor is changed. See auto_crop() to apply a crop later.
        """
        from aspose_pdf.engine.content_bounds import page_bounds

        self._document._ensure_not_disposed()
        return page_bounds(
            self,
            dpi=dpi,
            white_threshold=white_threshold,
            include_annotations=include_annotations,
        )

    def auto_crop(
        self,
        margin: float = 0.0,
        *,
        dpi: float = 72.0,
        white_threshold: int = 250,
        include_annotations: bool = True,
    ) -> Page:
        """Trim visible white margins by shrinking only this page's CropBox.

        Render the current visible area on white paper at ``dpi`` without
        antialiasing. A pixel is ink if any RGB channel is below
        ``white_threshold`` (1-255). The outer ink pixel edges, mapped back to
        unrotated PDF coordinates, define the new crop. ``margin`` adds a finite
        nonnegative number of PDF points on each side, clamped to the current
        visible area. Visible annotations count unless explicitly excluded.

        Return this page for chaining. A blank-looking page is left unchanged.
        MediaBox, rotation, content and object coordinates are preserved;
        explicit production boxes are not rewritten. This changes visibility,
        not the stored content: cropped-out data remains in the PDF.

        Detection is approximate at the chosen DPI and shares the renderer's
        limitations, like :meth:`is_blank`. Tiny or faint marks may be missed;
        scan borders and dark speckles count as content. Rendering and resource
        limit failures propagate before any CropBox is changed.
        """
        from aspose_pdf.engine.auto_crop import auto_crop

        self._document._ensure_not_disposed()
        auto_crop(
            self,
            margin,
            dpi=dpi,
            white_threshold=white_threshold,
            include_annotations=include_annotations,
        )
        return self

    def render(
        self,
        *,
        dpi: float = 72.0,
        scale: float = 1.0,
        background: tuple[int, int, int] = (255, 255, 255),
        antialias: bool | int = True,
        clip: Sequence[float] | None = None,
        shape_substitute_text: bool = True,
        draw_annotations: bool = True,
        font_substitution: Any = None,
        performance: Any = None,
    ) -> RasterizedPage:
        """Render this page to an RGB raster image.

        The renderer is dependency-free and supports common page content:
        paths, fills/strokes, image XObjects, form XObjects, and embedded-font
        text. The returned object can be encoded to PNG/TIFF/JPEG, or to WebP
        with the optional ``images`` extra, and saved directly.

        ``antialias`` smooths edges by supersampling (``True`` = 3x, an integer
        1-8 sets the factor, ``False`` disables it for a hard-edged raster).
        ``clip=(x0, y0, x1, y1)`` selects an area in unrotated PDF coordinates
        with a lower-left origin. Ordered corners and a positive intersection
        with the effective CropBox are required. Only that intersection is
        rasterized, with page rotation applied and page boxes preserved.
        ``shape_substitute_text`` (default on) joins complex-script runs drawn
        with a bundled substitute face; it needs the optional ``text-layout``
        extra and only affects non-embedded fonts.
        ``draw_annotations`` (default on) composites each visible annotation's
        normal appearance over the page, the way a viewer shows it.
        ``font_substitution`` overrides the document's
        :attr:`~aspose_pdf.Document.font_substitution` for this call, naming
        the font sources non-embedded fonts may be drawn with.
        ``performance`` is an optional
        :class:`~aspose_pdf.visualization.PerformanceLogger` the render records
        its per-phase timings into; without one nothing is measured.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        from aspose_pdf.engine.rasterizer import render_page

        return render_page(
            eng,
            self._index,
            dpi=dpi,
            scale=scale,
            background=background,
            antialias=antialias,
            clip=clip,
            shape_substitute_text=shape_substitute_text,
            draw_annotations=draw_annotations,
            font_substitution=font_substitution,
            performance=performance,
        )

    def render_thumbnail(
        self,
        *,
        size: tuple[int, int] = (160, 220),
        background: tuple[int, int, int] = (255, 255, 255),
        antialias: bool | int = True,
        include_annotations: bool = True,
    ) -> RasterizedPage:
        """Render this page inside pixel bounds without padding or stretching.

        See :meth:`Document.render_thumbnail` for options and rendering limits.
        Save the returned raster with ``.save(path)`` to choose an image format.
        """
        return self._document.render_thumbnail(
            self.number,
            size=size,
            background=background,
            antialias=antialias,
            include_annotations=include_annotations,
        )

    def to_svg(
        self,
        *,
        background: tuple[int, int, int] | None = (255, 255, 255),
        draw_annotations: bool = True,
        font_substitution: Any = None,
        precision: int = 3,
        text: str = "outlines",
    ) -> str:
        """Return this page as an SVG document.

        Paths, clips, text (as glyph outlines), images and axial/radial
        shadings are exported by the shared rendering interpreter. Blend modes
        and isolated groups use CSS compositing; soft masks embed alpha maps.
        Function and mesh shadings are sampled into images. Knockout groups,
        non-isolated groups with group-level alpha/blend/mask, tiling patterns,
        patterned strokes/text and overprint preview fall back to a complete
        embedded RGBA page at 72 dpi, preserving the renderer's limitations.
        Vector blending requires a viewer supporting CSS Compositing Level 1.

        ``background`` paints an opaque page behind the content; pass ``None``
        for a transparent SVG. ``precision`` is the number of decimal places
        coordinates are written with, trading file size against exactness.

        ``text`` decides how the page's words are written out:

        ``"outlines"``
            Each glyph as the curves its font gives it. Exact, and no more
            selectable than a photograph of the page. The default, and what
            this has always done.
        ``"text"``
            ``<text>`` elements instead, which a reader can select, search and
            copy. Every glyph keeps the position the PDF gave it, so the
            layout does not move; the glyph *shapes* are whatever font the
            viewer resolves the name to, so they will not match exactly.
        ``"both"``
            The outlines, with the ``<text>`` over them unfilled. The page
            looks exactly as ``"outlines"`` does and the words are still
            there to select. The largest of the three.

        Text a font gives no meaning to -- no ``/ToUnicode``, and an encoding
        that resolves nothing -- stays outlines whatever this says, because
        the alternative is putting a guess in someone's copy buffer. Invisible
        text (rendering mode 3) is collected too: a scanned page's OCR layer is
        made of nothing else, and this is what makes it searchable.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        from aspose_pdf.engine.svg_export import page_to_svg

        return page_to_svg(
            eng,
            self._index,
            background=background,
            draw_annotations=draw_annotations,
            font_substitution=font_substitution,
            precision=precision,
            text=text,
        )

    def save_as_svg(
        self,
        path: str | Path,
        *,
        background: tuple[int, int, int] | None = (255, 255, 255),
        draw_annotations: bool = True,
        font_substitution: Any = None,
        precision: int = 3,
        text: str = "outlines",
    ) -> Path:
        """Write this page to *path* as SVG and return the path.

        See :meth:`to_svg` for *text*, which chooses between glyph outlines
        and selectable ``<text>``.
        """
        from aspose_pdf.engine.file_output import write_file_atomically

        target = Path(path)
        svg = self.to_svg(
            background=background,
            draw_annotations=draw_annotations,
            font_substitution=font_substitution,
            precision=precision,
            text=text,
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        write_file_atomically(target, svg.encode("utf-8"))
        return target


    @classmethod
    def from_image(
        cls,
        document: Document,
        image: str | Path | bytes | bytearray | BinaryIO,
        *,
        size: PageSize | Sequence[float] | str | None = None,
        dpi: float = 72.0,
        fit: str = "cover",
    ) -> Page:
        """Create a new page from an image file, bytes, or stream.

        The image is embedded as a full-page image at the specified or
        natural resolution. The page size is derived from the image dimensions
        unless *size* is given.

        Parameters
        ----------
        document : Document
            The document to which the page will be added.
        image : str, Path, bytes, bytearray, or BinaryIO
            Image file path, raw bytes, bytearray, or a file-like object with a
            ``read()`` method (JPEG, PNG, BMP, GIF, WebP).
        size : PageSize, (width, height), or str, optional
            Page size to use instead of the image's natural size.
            A :class:`~aspose_pdf.page_size.PageSize`, its name, or a
            ``(width, height)`` pair in points.
        dpi : float, optional
            Resolution to use when deriving page size from image pixels.
            Default is 72 DPI (1 point = 1 pixel).
        fit : str, optional
            How to fit the image within the page. ``"cover"`` (default)
            scales the image to cover the entire page, cropping if necessary.
            ``"contain"`` scales the image to fit entirely within the page,
            preserving aspect ratio. ``"stretch"`` stretches the image to
            fill the page, potentially distorting it.

        Returns
        -------
        Page
            The newly created page containing the image.

        Raises
        ------
        PdfValidationException
            If the image data is invalid or the size is malformed.
        FileNotFoundError
            If the image path does not exist.
        OSError
            If the image file cannot be read.
        TypeError
            If the image is not a supported type or a file-like object's
            ``read()`` method does not return bytes or bytearray.

        Notes
        -----
        JPEG and PNG work without optional dependencies. Static BMP, GIF,
        and WebP require the ``images`` extra. Animated GIFs are not supported.

        Examples
        --------
        ::

            # From a file, page matches image size
            page = Page.from_image(doc, "photo.jpg")

            # From bytes with explicit A4 size
            with open("scan.png", "rb") as f:
                page = Page.from_image(doc, f.read(), size="A4")

            # From file-like object (e.g., BytesIO)
            from io import BytesIO
            page = Page.from_image(doc, BytesIO(image_data))

            # From path with custom size in points
            page = Page.from_image(doc, "chart.jpg", size=(400, 600))

            # Use fit mode to control image placement
            page = Page.from_image(doc, "photo.jpg", fit="contain")
        """
        from aspose_pdf.engine.content_authoring import prepare_image

        document._ensure_not_disposed()
        eng = document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")

        # Handle file-like objects
        if hasattr(image, "read") and callable(image.read):
            data = image.read()
            if not isinstance(data, (bytes, bytearray)):
                raise TypeError(f"read() must return bytes or bytearray, got {type(data).__name__}")
        elif isinstance(image, (str, Path)):
            path = Path(image)
            try:
                file_size = path.stat().st_size
                eng._load_budget.check(
                    file_size,
                    "max_input_bytes",
                    "image input bytes",
                )
                data = path.read_bytes()
            except FileNotFoundError:
                raise FileNotFoundError(f"Image not found: {image}")
            except OSError as exc:
                raise OSError(f"Could not read image file '{image}': {exc}")
        elif isinstance(image, (bytes, bytearray)):
            data = bytes(image)
        else:
            raise TypeError(f"image must be bytes, bytearray, str, Path, or BinaryIO, got {type(image).__name__}")

        # Prepare the image
        try:
            image_obj = prepare_image(
                data,
                limits=eng._load_limits,
                budget=eng._load_budget,
            )
        except Exception as exc:
            raise PdfValidationException(f"Invalid image data: {exc}") from exc

        # Determine page size
        if size is None:
            # Use image dimensions at the specified DPI
            # Image pixels -> points: points = pixels * (72 / dpi)
            width_pts = image_obj.width * (72.0 / dpi)
            height_pts = image_obj.height * (72.0 / dpi)
            page_size = PageSize(width_pts, height_pts)
        else:
            page_size = _coerce_page_size(size)

        # Create a new page with the determined size
        new_page = document.pages.add(page_size)

        # Validate fit parameter - must be one of the supported modes
        if fit not in ("stretch", "contain", "cover"):
            raise PdfValidationException(
                "fit must be 'stretch', 'contain', or 'cover'"
            )

        # Place the image to fill the entire page
        # Add image at (0, 0) filling the whole page
        new_page.add_image(
            data,
            x=0,
            y=0,
            width=page_size.width,
            height=page_size.height,
            fit=fit,
        )

        return new_page

    @classmethod
    def from_pdf(
        cls,
        document: Document,
        pdf_source: str | Path | bytes | bytearray | BinaryIO,
        page_number: int = 1,
    ) -> Page:
        """Create a new page from a specific page in a PDF file.

        The specified page from the source PDF is imported into the target
        document. The page's content, resources, annotations, and other
        properties are preserved during the import.

        Parameters
        ----------
        document : Document
            The document to which the page will be added.
        pdf_source : str, Path, bytes, bytearray, or BinaryIO
            PDF file path, raw bytes, bytearray, or a file-like object with a
            ``read()`` method.
        page_number : int, optional
            One-based page number to import from the source PDF. Default is 1.

        Returns
        -------
        Page
            The newly created page containing the imported PDF content.

        Raises
        ------
        PdfValidationException
            If the PDF data is invalid or the page number is out of range.
        FileNotFoundError
            If the PDF path does not exist.
        IndexError
            If the page_number exceeds the number of pages in the source PDF.
        TypeError
            If the pdf_source is not a supported type or a file-like object's
            ``read()`` method does not return bytes or bytearray.

        Notes
        -----
        The source PDF is loaded temporarily during the import and closed
        afterwards. The imported page retains its original properties:
        content, annotations, form fields, layers, and page boxes.

        Examples
        --------
        ::

            # From a file, uses page 1 by default
            page = Page.from_pdf(doc, "document.pdf")

            # From a specific page
            page = Page.from_pdf(doc, "report.pdf", page_number=3)

            # From bytes
            with open("source.pdf", "rb") as f:
                page = Page.from_pdf(doc, f.read(), page_number=2)

            # From file-like object (e.g., BytesIO)
            from io import BytesIO
            page = Page.from_pdf(doc, BytesIO(pdf_bytes), page_number=1)
        """
        from aspose_pdf.document import Document as DocumentClass

        document._ensure_not_disposed()
        eng = document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")

        # Load the source PDF
        if hasattr(pdf_source, "read") and callable(pdf_source.read):
            # File-like object
            data = pdf_source.read()
            if not isinstance(data, (bytes, bytearray)):
                raise TypeError(f"read() must return bytes or bytearray, got {type(data).__name__}")
            source_pdf = DocumentClass()
            source_pdf.load_from(data)
        elif isinstance(pdf_source, (str, Path)):
            # File path
            path = Path(pdf_source)
            if not path.is_file():
                raise FileNotFoundError(f"PDF not found: {path}")
            source_pdf = DocumentClass(path)
        elif isinstance(pdf_source, (bytes, bytearray)):
            # Raw bytes
            data = bytes(pdf_source) if isinstance(pdf_source, bytearray) else pdf_source
            source_pdf = DocumentClass()
            source_pdf.load_from(data)
        else:
            raise TypeError(f"pdf_source must be bytes, bytearray, str, Path, or BinaryIO, got {type(pdf_source).__name__}")

        try:
            # Validate page number
            if page_number < 1 or page_number > source_pdf.page_count:
                raise IndexError(
                    f"page_number must be between 1 and {source_pdf.page_count}, got {page_number}"
                )

            # Get the source page (using 1-based index from user)
            source_page = source_pdf.pages[page_number]

            # Import the page - use insert directly to get the correct return value
            # The insert method properly handles importing pages from other documents
            new_page = document.pages.insert(len(document.pages) + 1, source_page)
            return new_page
        finally:
            # Close the temporary document
            source_pdf.dispose()

    def layer(self, layer: Any) -> Any:
        """Author content onto *layer*, as a context manager.

        Everything added inside the block is marked as belonging to the layer,
        so switching the layer off hides it -- in a viewer, in
        :meth:`render`, in text extraction and in every export::

            draft = document.layers.add("Draft", visible=False)
            with page.layer(draft):
                page.add_text("DRAFT", 200, 400, font_size=64)

        Blocks may nest; each closes its own section.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        number = getattr(layer, "object_number", None)
        if not isinstance(number, int):
            raise PdfValidationException(
                "layer must be a Layer from Document.layers"
            )
        return _LayerSection(eng, self._index, number)

    def extract_tables(self, *, clip_to_page: bool = True, skip_artifacts: bool = False) -> list[ExtractedTable]:
        """Extract this page's text grids as detached table snapshots.

        See :meth:`Document.extract_tables` for recognition limits and output
        methods. Results retain this page's one-based number in the document.
        """
        return self._document.extract_tables(
            pages=[self.number], clip_to_page=clip_to_page, skip_artifacts=skip_artifacts
        )

    def export_tables_zip(
        self, destination: str | Path | BinaryIO | None = None, *,
        clip_to_page: bool = True, skip_artifacts: bool = False, delimiter: str = ",", encoding: str = "utf-8",
        compression: str = "deflate", compresslevel: int = 6,
        include_manifest: bool = False, overwrite: bool = True,
    ) -> bytes:
        """Package this page's tables; see :meth:`Document.export_tables_zip`.

        Manifest records keep this page's original one-based document number.
        """
        return self._document.export_tables_zip(
            destination, pages=[self.number], clip_to_page=clip_to_page, skip_artifacts=skip_artifacts,
            delimiter=delimiter, encoding=encoding, compression=compression,
            compresslevel=compresslevel, include_manifest=include_manifest,
            overwrite=overwrite,
        )

    def extract_blocks(
        self, *, include_images: bool = False, paragraph_gap: float | None = None,
        clip_to_page: bool = True, skip_artifacts: bool = False,
    ) -> list[ExtractedBlock]:
        """Return this page's detached structure; see Document.extract_blocks."""
        return self._document.extract_blocks(
            pages=[self.number], include_images=include_images,
            paragraph_gap=paragraph_gap, clip_to_page=clip_to_page, skip_artifacts=skip_artifacts,
        )

    def export_blocks_json(
        self, destination: str | Path | BinaryIO | None = None, *, include_images: bool = False,
        paragraph_gap: float | None = None, clip_to_page: bool = True, skip_artifacts: bool = False,
        overwrite: bool = True,
    ) -> bytes:
        """Export this page with its original index; see Document.export_blocks_json."""
        return self._document.export_blocks_json(
            destination, pages=[self.number], include_images=include_images,
            paragraph_gap=paragraph_gap, clip_to_page=clip_to_page, skip_artifacts=skip_artifacts, overwrite=overwrite,
        )

    def to_html(self, *, embed_images: bool = True) -> str:
        """Return this page's inferred structure as an HTML fragment document.

        The conversion answers "what does this page *say*", not "what does it
        look like": the same layout analysis :meth:`Document.auto_tag` uses
        infers headings, paragraphs, lists, tables and figures, and the text is
        decoded exactly as :meth:`Document.extract_text` decodes it. Exact
        positioning, colour and fonts are deliberately dropped -- for a
        facsimile, use :meth:`to_svg`.
        """
        from aspose_pdf.engine.text_export import to_html

        return to_html(
            [self._blocks(embed_images)], embed_images=embed_images
        )

    def to_markdown(self, *, embed_images: bool = True) -> str:
        """Return this page's inferred structure as Markdown (GFM).

        See :meth:`to_html` for what the conversion does and does not carry.
        """
        from aspose_pdf.engine.text_export import to_markdown

        return to_markdown(
            [self._blocks(embed_images)], embed_images=embed_images
        )

    def _blocks(self, embed_images: bool) -> list:
        from aspose_pdf.engine.text_export import page_blocks

        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        return page_blocks(eng, self._index, include_images=embed_images)

    def save_as_image(
        self,
        path: str | Path,
        *,
        dpi: float = 72.0,
        scale: float = 1.0,
        background: tuple[int, int, int] = (255, 255, 255),
        antialias: bool | int = True,
        clip: Sequence[float] | None = None,
        mode: str = "rgb",
        compression: str = "deflate",
        quality: int = 85,
        threshold: int = 128,
        lossless: bool = False,
        method: int = 4,
        dither: bool = False,
    ) -> Path:
        """Render this page and save it as PNG, TIFF, JPEG or WebP.

        The format follows the suffix (``.png``, ``.tif``/``.tiff``,
        ``.jpg``/``.jpeg``, ``.webp``). ``mode`` selects ``"rgb"``, ``"gray"`` or
        ``"bilevel"`` output, ``compression`` applies to TIFF (``"deflate"`` by
        default, or ``"none"``) and ``quality`` to JPEG/WebP. ``lossless`` and
        ``method`` apply to WebP, which requires the optional ``images`` extra.
        ``dither`` applies Floyd-Steinberg dithering when ``mode`` is ``"bilevel"``.
        ``clip`` selects a region as described in :meth:`render`.
        """
        return self.render(
            dpi=dpi,
            scale=scale,
            background=background,
            antialias=antialias,
            clip=clip,
        ).save(
            path,
            mode=mode,
            compression=compression,
            quality=quality,
            threshold=threshold,
            lossless=lossless,
            method=method,
            dither=dither,
        )

    def replace_text(
        self,
        search: str | re.Pattern[str],
        replacement: str,
        *,
        case_sensitive: bool = True,
        max_count: int = 0,
        regex: bool = False,
        font: FontDescriptor | bytes | bytearray | str | Path | None = None,
        layout: TextLayoutOptions | None = None,
    ) -> int:
        """Replace existing text in simple text-showing operands on this page.

        ``max_count=0`` means unlimited. This is a conservative content-stream
        edit: it handles simple ``Tj``/``TJ`` operands and does not reflow layout.
        Returns the number of replacements made.

        A replacement with right-to-left or complex-script characters is shaped
        (HarfBuzz + Unicode bidi): reused in the run's own embedded font when it
        already carries every shaped glyph, otherwise a shaping-capable *font* is
        embedded and the replacement drawn at the match position (see
        :meth:`Document.replace_text`). Reshaping needs the optional
        ``text-layout`` extra.

        With ``regex=True``, or a compiled :class:`re.Pattern` as *search*, the
        search is a regular expression and *replacement* is a template whose
        ``\\1`` and ``\\g<name>`` expand to what each match captured. See
        :meth:`aspose_pdf.document.Document.replace_text` for what a pattern is
        matched against.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        return eng.replace_text(
            search,
            replacement,
            page_index=self._index,
            case_sensitive=case_sensitive,
            max_count=max_count,
            regex=regex,
            font=font,
            layout=layout,
        )

    def replace_texts(
        self,
        replacements: Mapping[str | re.Pattern[str], str],
        *,
        case_sensitive: bool = True,
        max_count: int = 0,
        regex: bool = False,
        font: FontDescriptor | bytes | bytearray | str | Path | None = None,
        layout: TextLayoutOptions | None = None,
    ) -> int:
        """Replace multiple text patterns on this page in a single call.

        This is a convenience method that applies multiple text replacements
        to the page. It is equivalent to calling :meth:`replace_text`
        for each key-value pair in *replacements*, but more efficient as it
        performs a single scan of the content stream.

        Parameters
        ----------
        replacements
            A mapping of search patterns to replacement strings. Keys may be
            strings or compiled regex patterns; values are the replacement text.
        case_sensitive
            If ``True`` (default), matching is case-sensitive. Ignored for
            compiled regex patterns.
        max_count
            Maximum replacements to perform across all patterns. ``0`` (default)
            means unlimited. The count is shared across all patterns.
        regex
            If ``True``, all keys are treated as regular expressions. Not
            required for compiled :class:`re.Pattern` keys.
        font
            Optional font descriptor for shaping complex-script replacements.
        layout
            Optional layout options for complex-script replacements.

        Returns
        -------
        int
            Total number of replacements made across all patterns.

        See Also
        --------
        replace_text : Replace a single text pattern.
        redact_text : Remove matching text with an optional overlay.

        Examples
        --------
        Replace multiple strings in one call:

        >>> page.replace_texts({"Old Co": "New Co", "2023": "2024"})

        Use with regex patterns:

        >>> import re
        >>> page.replace_texts(
        ...     {re.compile(r"\\d{4}"): "2024", "Mr.": "Ms."},
        ...     regex=True
        ... )
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")

        total_count = 0
        remaining_count = max_count

        for search, replacement in replacements.items():
            # Determine if this specific pattern should use regex mode
            use_regex = regex or isinstance(search, re.Pattern)
            pattern_count = eng.replace_text(
                search,
                replacement,
                page_index=self._index,
                case_sensitive=case_sensitive,
                max_count=remaining_count if remaining_count > 0 else 0,
                regex=use_regex,
                font=font,
                layout=layout,
            )
            total_count += pattern_count
            if remaining_count > 0:
                remaining_count -= pattern_count
                if remaining_count <= 0:
                    break

        return total_count

    def markup_text(
        self,
        search: str | re.Pattern[str],
        *,
        kind: str = "highlight",
        case_sensitive: bool = True,
        max_count: int = 0,
        regex: bool = False,
        color: ColorValue | None = None,
        opacity: float = 0.5,
        contents: str = "",
        title: str | None = None,
    ) -> TextMarkupResult:
        """Mark phrase or regex matches on this page and report skipped matches.

        See :meth:`aspose_pdf.document.Document.markup_text` for styles,
        defaults, search options and geometry limitations.
        """
        return self._document.markup_text(
            search,
            kind=kind,
            page_index=self.number,
            case_sensitive=case_sensitive,
            max_count=max_count,
            regex=regex,
            color=color,
            opacity=opacity,
            contents=contents,
            title=title,
        )

    def highlight_text(
        self,
        search: str | re.Pattern[str],
        *,
        case_sensitive: bool = True,
        max_count: int = 0,
        regex: bool = False,
        color: ColorValue = (1.0, 1.0, 0.0),
        opacity: float = 0.5,
        contents: str = "",
        title: str | None = None,
    ) -> TextHighlightResult:
        """Highlight phrase or regex matches on this page and report skips.

        See :meth:`aspose_pdf.document.Document.highlight_text` for search
        options, geometry limitations and the result's counts/annotation handles.
        """
        return self._document.highlight_text(
            search,
            page_index=self.number,
            case_sensitive=case_sensitive,
            max_count=max_count,
            regex=regex,
            color=color,
            opacity=opacity,
            contents=contents,
            title=title,
        )

    def markup_texts(
        self,
        patterns: dict[str | re.Pattern[str], dict[str, Any] | None],
        *,
        kind: str = "highlight",
        case_sensitive: bool = True,
        max_count: int = 0,
        regex: bool = False,
    ) -> TextMarkupResult:
        """Mark multiple text patterns on this page in a single call.

        This is a convenience method that applies multiple text markup patterns
        to the page. It is equivalent to calling :meth:`markup_text`
        for each pattern, but more efficient as it performs a single scan
        of the content stream.

        Parameters
        ----------
        patterns
            A dictionary mapping search patterns to options. Each key is a string
            or compiled regex pattern; each value is a dict of options for that
            pattern (color, opacity, contents, title, kind), or None for defaults.
            The ``kind`` option specifies the markup style for that pattern
            ('highlight', 'underline', 'strike_out', or 'squiggly'). When omitted,
            the global ``kind`` parameter is used.
        kind
            The default markup kind: 'highlight', 'underline', 'strike_out', or
            'squiggly'. Patterns without a ``kind`` option use this value.
        case_sensitive
            If ``True`` (default), matching is case-sensitive. Ignored for
            compiled regex patterns.
        max_count
            Maximum marks to perform across all patterns. ``0`` (default)
            means unlimited. The count is shared across all patterns.
        regex
            If ``True``, all string patterns are treated as regular expressions.
            Not required for compiled :class:`re.Pattern` keys.

        Returns
        -------
        TextMarkupResult
            A result object with annotations, skipped_fragments, marked_count,
            skipped_count, and matched_count.

        See Also
        --------
        markup_text : Mark a single text pattern.
        highlight_texts : Highlight multiple text patterns on this page.

        Examples
        --------
        Mark multiple patterns with different colors (same kind):

        >>> page.markup_texts(
        ...     {"review": {"color": (1, 0, 0)}, "draft": {"color": (0, 1, 0)}},
        ...     kind="highlight"
        ... )

        Mix different markup kinds:

        >>> page.markup_texts(
        ...     {"review": {"kind": "highlight", "color": (1, 0, 0)},
        ...      "draft": {"kind": "underline", "color": (0, 1, 0)}}
        ... )

        Use with regex patterns:

        >>> import re
        >>> page.markup_texts(
        ...     {re.compile(r"\\d{4}"): {}, "Mr.": {"title": "Formal Title"}},
        ...     kind="underline",
        ...     regex=True
        ... )

        Limit marks:

        >>> page.markup_texts(
        ...     {"important": {}, "critical": {}},
        ...     max_count=5,
        ...     kind="strike_out"
        ... )
        """
        return self._document.markup_texts(
            patterns,
            kind=kind,
            page_index=self.number,
            case_sensitive=case_sensitive,
            max_count=max_count,
            regex=regex,
        )

    def highlight_texts(
        self,
        patterns: dict[str | re.Pattern[str], dict[str, Any] | None],
        *,
        case_sensitive: bool = True,
        max_count: int = 0,
        regex: bool = False,
    ) -> TextHighlightResult:
        """Highlight multiple text patterns on this page in a single call.

        This is a convenience method that applies multiple highlight patterns
        to the page. It is equivalent to calling :meth:`highlight_text`
        for each pattern, but more efficient as it performs a single scan
        of the content stream.

        Parameters
        ----------
        patterns
            A dictionary mapping search patterns to options. Each key is a string
            or compiled regex pattern; each value is a dict of options for that
            pattern (color, opacity, contents, title, kind). The color defaults
            to yellow for highlights if not specified. The ``kind`` option is
            also accepted but only 'highlight' is valid for this method.
        case_sensitive
            If ``True`` (default), matching is case-sensitive. Ignored for
            compiled regex patterns.
        max_count
            Maximum highlights to perform across all patterns. ``0`` (default)
            means unlimited. The count is shared across all patterns.
        regex
            If ``True``, all string patterns are treated as regular expressions.
            Not required for compiled :class:`re.Pattern` keys.

        Returns
        -------
        TextHighlightResult
            A result object with highlights, skipped_fragments, highlighted_count,
            skipped_count, and matched_count.

        See Also
        --------
        highlight_text : Highlight a single text pattern.
        markup_texts : Mark multiple text patterns with different styles on this page.

        Examples
        --------
        Highlight multiple patterns:

        >>> page.highlight_texts({"review": {}, "approved": {}})

        Use with regex patterns:

        >>> import re
        >>> page.highlight_texts(
        ...     {re.compile(r"\\d{4}"): {"color": (1, 0, 0)}, "Mr.": {}},
        ...     regex=True
        ... )

        Limit highlights:

        >>> page.highlight_texts(
        ...     {"important": {}, "critical": {}},
        ...     max_count=5
        ... )
        """
        return self._document.highlight_texts(
            patterns,
            page_index=self.number,
            case_sensitive=case_sensitive,
            max_count=max_count,
            regex=regex,
        )

    def redact_text(
        self,
        search: str | re.Pattern[str],
        *,
        case_sensitive: bool = True,
        max_count: int = 0,
        regex: bool = False,
        overlay: bool = False,
        overlay_color: ColorValue = (0.0, 0.0, 0.0),
    ) -> int:
        """Remove existing text from simple text-showing operands on this page.

        With ``overlay=True`` a filled rectangle (``overlay_color`` -- grey, RGB
        or CMYK, default black) is drawn over each removed run -- the
        classic redaction bar. The bar is cosmetic (the text is already removed);
        runs whose position cannot be tracked are left unmarked.

        Saving after a match requires a full rewrite and removes obsolete
        content storage. Incremental saves are refused and existing signatures
        are invalidated. Shared content still used by other pages is retained.
        See :meth:`aspose_pdf.document.Document.redact_text` for alternate-text
        handling, unsupported cases and output-stream requirements.

        With ``regex=True``, or a compiled :class:`re.Pattern` as *search*, a
        *shape* is redacted rather than a phrase -- an account number, a date, a
        card -- and the overlay bars come from the same spans the removal used.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        return eng.redact_text(
            search,
            page_index=self._index,
            case_sensitive=case_sensitive,
            max_count=max_count,
            regex=regex,
            overlay=overlay,
            overlay_color=overlay_color,
        )

    def redact_texts(
        self,
        patterns: Mapping[str | re.Pattern[str], None],
        *,
        case_sensitive: bool = True,
        max_count: int = 0,
        regex: bool = False,
        overlay: bool = False,
        overlay_color: ColorValue = (0.0, 0.0, 0.0),
    ) -> int:
        """Remove multiple text patterns on this page in a single call.

        This is a convenience method that redacts multiple text patterns
        from the page. It is equivalent to calling :meth:`redact_text`
        for each pattern in *patterns*, but more efficient as it performs
        a single scan of the content stream.

        Parameters
        ----------
        patterns
            A mapping of search patterns to ``None``. Keys may be strings or
            compiled regex patterns; values are ignored (redaction removes text
            rather than replacing it with something).
        case_sensitive
            If ``True`` (default), matching is case-sensitive. Ignored for
            compiled regex patterns.
        max_count
            Maximum redactions to perform across all patterns. ``0`` (default)
            means unlimited. The count is shared across all patterns.
        regex
            If ``True``, all keys are treated as regular expressions. Not
            required for compiled :class:`re.Pattern` keys.
        overlay
            If ``True``, draw a filled rectangle over each removed run
            (the classic redaction bar). The default is ``False``, which
            removes the text without marking its location.
        overlay_color
            The color of the overlay bar when ``overlay=True``. Grey, RGB
            or CMYK values are accepted. Default is black.

        Returns
        -------
        int
            Total number of redactions made across all patterns.

        See Also
        --------
        redact_text : Remove a single text pattern.
        replace_texts : Replace multiple text patterns.

        Examples
        --------
        Redact multiple patterns in one call:

        >>> page.redact_texts({"password": None, "secret": None})

        Use with regex patterns:

        >>> import re
        >>> page.redact_texts(
        ...     {re.compile(r"\\d{3}-\\d{2}-\\d{4}"): None},  # SSN pattern
        ...     regex=True,
        ...     overlay=True
        ... )
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")

        total_count = 0
        remaining_count = max_count

        for search, _ in patterns.items():
            # Determine if this specific pattern should use regex mode
            use_regex = regex or isinstance(search, re.Pattern)
            pattern_count = eng.redact_text(
                search,
                page_index=self._index,
                case_sensitive=case_sensitive,
                max_count=remaining_count if remaining_count > 0 else 0,
                regex=use_regex,
                overlay=overlay,
                overlay_color=overlay_color,
            )
            total_count += pattern_count
            if remaining_count > 0:
                remaining_count -= pattern_count
                if remaining_count <= 0:
                    break

        return total_count

    def find_low_resolution_images(
        self,
        min_dpi: float = 150,
    ) -> list[ImageResolutionIssue]:
        """Find image placements on this page below ``min_dpi``.

        See :meth:`Document.find_low_resolution_images` for full details.
        """
        return self._document.find_low_resolution_images(
            min_dpi, pages=[self.number]
        )

    def find_low_resolution_images_batch(
        self,
        thresholds: Mapping[float, str],
    ) -> dict[float, list[ImageResolutionIssue]]:
        """Find image placements on this page below multiple DPI thresholds.

        This is a batch version of :meth:`find_low_resolution_images`. It
        performs the same resolution check for each threshold but returns
        results grouped by threshold in a dictionary.

        Parameters
        ----------
        thresholds
            A mapping of minimum DPI thresholds to names. Each key is a finite,
            positive DPI threshold; each value is an identifier used in the
            result dictionary.

        Returns
        -------
        dict[float, list[ImageResolutionIssue]]
            A dictionary mapping each threshold to its list of issues, in page
            order. Empty lists for thresholds with no matches.

        See Also
        --------
        find_low_resolution_images : Check images against a single threshold.
        find_texts : Find text for multiple patterns on this page.
        """
        return self._document.find_low_resolution_images_batch(
            thresholds, pages=[self.number]
        )

    def compare_visual(
        self,
        other: Document,
        *,
        other_page: int | None = None,
        dpi: float = 72.0,
        tolerance: int = 0,
        max_diff_ratio: float = 0.0,
        include_annotations: bool = True,
        include_diff_images: bool = False,
        ignore_regions: Sequence[Sequence[float]] | None = None,
    ) -> PageVisualComparison:
        """Compare this page visually with a page from another document.

        Return a comparison result with changed pixel counts, difference ratio,
        and optional difference images. This is a convenience method that calls
        :meth:`Document.compare_visual` with this page as the only comparison.

        Parameters
        ----------
        other
            The other document to compare against. Must be an open Document.
        other_page
            The one-based page index in the other document. ``None`` (default)
            compares against the first page.
        dpi
            Render at finite positive DPI for pixel-level comparison. Higher
            DPI reveals smaller differences at a higher cost.
        tolerance
            Integer 0-255 specifying how much RGB channel difference is allowed.
            Default 0 requires exact pixel equality. Increase to tolerate minor
            rendering differences.
        max_diff_ratio
            Float 0-1 specifying the maximum allowed difference ratio for a
            match. Default 0 requires exact equality. Increase to allow some
            differences.
        include_annotations
            Include visible annotations and form appearances in the comparison.
            Default is ``True``.
        include_diff_images
            Include a difference image in the result showing changed pixels in
            red over pale gray unchanged content. Default is ``False``.
        ignore_regions
            An iterable of ``(x0, y0, x1, y1)`` rectangles in PDF points to
            exclude from comparison. Pixels inside these regions are ignored.
            Default is ``None`` (no exclusions).

        Returns
        -------
        PageVisualComparison
            A result object with pixel counts, difference ratio, bounding box
            of changes, match status, and optional difference image.

        See Also
        --------
        Document.compare_visual : Compare multiple page pairs between documents.

        Examples
        --------
        Compare this page with the first page of another document:

        >>> result = page.compare_visual(other_document)

        Compare with a specific page:

        >>> result = page.compare_visual(other_document, other_page=3)

        Allow some tolerance for minor rendering differences:

        >>> result = page.compare_visual(
        ...     other_document, tolerance=10, max_diff_ratio=0.01
        ... )
        """
        results = self._document.compare_visual(
            other,
            pages=[self.number],
            other_pages=[other_page] if other_page is not None else None,
            dpi=dpi,
            tolerance=tolerance,
            max_diff_ratio=max_diff_ratio,
            include_annotations=include_annotations,
            include_diff_images=include_diff_images,
            ignore_regions=ignore_regions,
        )
        # Document.compare_visual returns a list; for a single page pair, return the first result
        return results[0] if results else None

    def auto_link(
        self, *, urls: bool = True, emails: bool = True, max_count: int = 0
    ) -> AutoLinkResult:
        """Link recognized addresses on this page and report skips/duplicates.

        See :meth:`Document.auto_link` for recognition and geometry limits.
        """
        return self._document.auto_link(
            pages=[self.number], urls=urls, emails=emails, max_count=max_count
        )

    def link_text(
        self,
        search: str,
        uri: str | None = None,
        *,
        target: Destination | str | None = None,
        case_sensitive: bool = True,
        max_count: int = 0,
    ) -> AutoLinkResult:
        """Link this page's literal phrases to a URI or a local destination.

        Use ``uri`` for an external address, or ``target`` for a typed
        Destination or an existing destination name. See
        :meth:`Document.link_text` for validation, placement and result fields.
        """
        return self._document.link_text(
            search,
            uri,
            target=target,
            pages=[self.number],
            case_sensitive=case_sensitive,
            max_count=max_count,
        )

    def link_texts(
        self,
        patterns: dict[str | re.Pattern[str], dict[str, Any] | None],
        uri: str | None = None,
        *,
        target: Destination | str | None = None,
        case_sensitive: bool = True,
        max_count: int = 0,
        regex: bool = False,
    ) -> AutoLinkResult:
        """Link multiple text patterns on this page in a single call.

        This is a convenience method that links multiple text patterns
        to the same URI or destination. It is equivalent to calling
        :meth:`link_text` for each pattern, but more efficient as it
        performs a single scan of the content stream.

        Parameters
        ----------
        patterns
            A dictionary mapping search patterns to options. Each key is a string
            or compiled regex pattern; each value is a dict of options for that
            pattern (currently unused, kept for consistency with other batch APIs).
        uri
            The URI to link to. Exactly one of ``uri`` and ``target`` must be provided.
        target
            A destination to link to. Exactly one of ``uri`` and ``target`` must be provided.
        case_sensitive
            If True (default), matching is case-sensitive. Ignored for compiled
            regex patterns.
        max_count
            Maximum links to create across all patterns. ``0`` (default) means
            unlimited. The count is shared across all patterns.
        regex
            If True, all string patterns are treated as regular expressions.
            Not required for compiled :class:`re.Pattern` keys.

        Returns
        -------
        AutoLinkResult
            A result object with annotations, skipped_fragments, existing_fragments,
            and counts (linked_count, skipped_count, existing_count, matched_count).

        See Also
        --------
        link_text : Link a single text pattern.
        highlight_texts : Highlight multiple text patterns on this page.

        Examples
        --------
        Link multiple patterns to a URI:

        >>> page.link_texts({"review": {}, "approved": {}}, uri="https://example.com")

        Link multiple patterns to a named destination:

        >>> import re
        >>> page.link_texts(
        ...     {re.compile(r"\\d{4}"): {}, "chapter": {}},
        ...     target="appendix",
        ...     regex=True
        ... )

        Limit links:

        >>> page.link_texts(
        ...     {"important": {}, "critical": {}},
        ...     uri="https://example.com",
        ...     max_count=5
        ... )
        """
        return self._document.link_texts(
            patterns,
            uri=uri,
            target=target,
            pages=[self.number],
            case_sensitive=case_sensitive,
            max_count=max_count,
            regex=regex,
        )

    def add_link(
        self,
        rect: Sequence[float],
        target: Any,
    ) -> None:
        """Add a clickable link over *rect* triggering *target*.

        *rect* is ``(x0, y0, x1, y1)`` in PDF user space. *target* is an
        :class:`~aspose_pdf.interactive.Action` (e.g. ``URIAction``,
        ``GoToAction``) or a :class:`~aspose_pdf.interactive.Destination`
        (a bare destination becomes an implicit go-to within this document).
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("No document loaded")
        eng.add_link(self._index, tuple(rect), target)

    def extract_links(self) -> list[ExtractedLink]:
        """Inventory this page's Link targets, retaining document page indices.

        See :meth:`Document.extract_links` for fields, ordering and boundaries.
        """
        return self._document.extract_links(pages=[self.number])

    def export_links_json(
        self,
        destination: str | Path | BinaryIO | None = None,
        *,
        overwrite: bool = True,
    ) -> bytes:
        """Return a versioned UTF-8 JSON link report, optionally writing it.

        The report contains only links from this page. Schema version 2 contains
        a ``links`` array with each inventory entry's fields and ``target_page_index``.
        Page indices are one-based. A destination is ``{page_index, view,
        parameters}``; its page index is remote for GoToR. Null parameters
        and invalid targets are retained without executable action payloads.

        No page content, images or appearances are decoded, and no links or
        files are opened. Metadata and encoded output obey the document's load_limits.
        All output is prepared before writing. Paths are replaced atomically,
        creating parent folders; ``overwrite=False`` refuses existing files.
        Binary streams are written at their current position with short-write
        handling and remain open. The PDF is unchanged.

        See :meth:`Document.export_links_json` for full details.
        """
        return self._document.export_links_json(
            destination, pages=[self.number], overwrite=overwrite
        )

    def export_links_csv(
        self,
        destination: str | Path | BinaryIO | None = None,
        *,
        delimiter: str = ",",
        encoding: str = "utf-8",
        overwrite: bool = True,
    ) -> bytes:
        """Return CSV with one row per inventoried link target or action.

        The report contains only links from this page. Selection, ordering,
        scope and output handling match :meth:`Document.export_links_csv`.

        Columns include source ``page_number`` (one-based),
        ``annotation_index`` (zero-based), ``action_type``, ``action_path``,
        ``uri``, ``resolved_uri``, local ``target_page_number``
        and ``remote_page_number`` (both one-based), ``destination_name``,
        ``destination_view``, ``destination_parameters``, ``file``,
        ``named_action``, rectangle ``x0,y0,x1,y1`` and ``issues``.

        Parameters and issues are JSON arrays within CSV cells. Other missing
        values are empty cells. Empty selections return a header-only report.
        Standard CSV quoting preserves delimiters, quotes, Unicode and newlines
        with CRLF records. ``encoding="utf-8-sig"`` adds a spreadsheet BOM.
        No optional dependencies are needed; the PDF is unchanged.

        See :meth:`Document.export_links_csv` for full details.
        """
        return self._document.export_links_csv(
            destination,
            pages=[self.number],
            delimiter=delimiter,
            encoding=encoding,
            overwrite=overwrite,
        )

    def replace_link_urls(
        self,
        search: str | re.Pattern[str],
        replacement: str,
        *,
        regex: bool = False,
        case_sensitive: bool = True,
        dry_run: bool = False,
    ) -> int:
        """Replace primary Link URI URLs on this page; see Document.replace_link_urls."""
        return self._document.replace_link_urls(
            search, replacement, pages=[self.number], regex=regex,
            case_sensitive=case_sensitive, dry_run=dry_run,
        )

    def replace_link_urls_batch(
        self,
        replacements: Mapping[str | re.Pattern[str], str],
        *,
        regex: bool = False,
        case_sensitive: bool = True,
        dry_run: bool = False,
    ) -> int:
        """Replace multiple URL patterns on this page; see Document.replace_link_urls_batch."""
        return self._document.replace_link_urls_batch(
            replacements, pages=[self.number], regex=regex,
            case_sensitive=case_sensitive, dry_run=dry_run,
        )

    def replace_annotation_contents(
        self,
        search_or_replacements: str | re.Pattern[str] | Mapping[str | re.Pattern[str], str] | None = None,
        replacement: str | None = None,
        *,
        replacements: Mapping[str | re.Pattern[str], str] | None = None,
        case_sensitive: bool = True,
        max_count: int = 0,
        regex: bool = False,
        dry_run: bool = False,
    ) -> int:
        """Replace annotation contents patterns on this page.

        This method can be called with either a single pattern or multiple patterns.

        For a single pattern, use positional arguments:
        ``replace_annotation_contents(search, replacement, ...)``

        For multiple patterns, pass a mapping as the first argument:
        ``replace_annotation_contents({search: replacement, ...}, ...)``

        The ``replacements`` keyword argument is also accepted for backward
        compatibility with batch mode:
        ``replace_annotation_contents(replacements={search: replacement, ...})``

        In single-pattern mode, strings match literal substrings unless
        ``regex=True``; compiled text regexes retain their flags.
        ``case_sensitive=False`` adds IGNORECASE. All occurrences are replaced
        in each annotation. Regex replacement strings support Python
        backreferences; literal replacements stay literal.

        In multiple-pattern mode, a mapping of search patterns to replacement
        strings is provided. This is more efficient than calling this method
        multiple times for each pattern.

        Parameters
        ----------
        search_or_replacements
            Either a single search pattern (string or compiled regex), or a
            mapping of search patterns to replacement strings.
        replacement
            Replacement text for a single search pattern.
            Required when ``search_or_replacements`` is a single pattern.
        replacements
            A mapping of search patterns to replacement strings for batch mode.
            This argument is accepted for backward compatibility; it cannot be
            used together with ``search_or_replacements`` or ``replacement``.
        case_sensitive
            If ``True`` (default), matching is case-sensitive. Ignored for
            compiled regex patterns that already have flags set.
        max_count
            Maximum replacements to perform. ``0`` (default)
            means unlimited for single-pattern mode, or shared across all patterns
            in multiple-pattern mode.
        regex
            If ``True``, string search patterns are treated as regular expressions.
            Not required for compiled :class:`re.Pattern` keys.
        dry_run
            If ``True``, perform all checks and count changes without
            modifying the document. Return the number of changes that
            would be made.

        Returns
        -------
        int
            Total number of annotation contents modified.

        See Also
        --------
        replace_text : Replace a single text pattern in page content.
        replace_texts : Replace multiple text patterns in page content.
        replace_link_urls : Replace a single link URL pattern.
        replace_link_urls_batch : Replace multiple link URL patterns.
        Document.replace_annotation_contents : Replace annotation contents in the whole document.

        Examples
        --------
        Replace a single annotation content pattern:

        >>> page.replace_annotation_contents("Old Co", "New Co")

        Replace multiple annotation contents in one call:

        >>> page.replace_annotation_contents({"Old Co": "New Co", "2023": "2024"})

        Use with regex patterns:

        >>> import re
        >>> page.replace_annotation_contents(
        ...     re.compile(r"\\d{4}"), "2024", regex=True
        ... )
        """
        return self._document.replace_annotation_contents(
            search_or_replacements, replacement,
            replacements=replacements,
            pages=[self.number], regex=regex,
            case_sensitive=case_sensitive, max_count=max_count, dry_run=dry_run,
        )

    def remove_annotations_by_contents(
        self,
        patterns: Mapping[str | re.Pattern[str], None],
        *,
        case_sensitive: bool = True,
        regex: bool = False,
        dry_run: bool = False,
    ) -> int:
        """Remove annotations whose contents match patterns on this page.

        This is a convenience method that removes multiple annotations based on
        patterns in their contents. It is more efficient than calling
        :meth:`remove_annotations` multiple times for each pattern.

        Parameters
        ----------
        patterns
            A mapping of search patterns to ``None``. Keys may be strings or
            compiled regex patterns; values must be ``None``.
        case_sensitive
            If ``True`` (default), matching is case-sensitive. Ignored for
            compiled regex patterns that already have flags set.
        regex
            If ``True``, string patterns are treated as regular expressions.
            Compiled :class:`re.Pattern` keys always use regex mode.
        dry_run
            If ``True``, perform all checks and count changes without
            modifying the document. Return the number of changes that
            would be made.

        Returns
        -------
        int
            Total number of annotations removed.

        See Also
        --------
        replace_annotation_contents : Replace annotation contents patterns.
        remove_annotations : Remove annotations by author, date, subtype.
        redact_texts : Remove multiple text patterns from page content.
        Document.remove_annotations_by_contents : Remove annotations in the whole document.

        Examples
        --------
        Remove annotations with "confidential" in their contents:

        >>> page.remove_annotations_by_contents({"confidential": None})

        Use with regex patterns:

        >>> import re
        >>> page.remove_annotations_by_contents(
        ...     {re.compile(r"\\d{4}-\\d{4}"): None}
        ... )
        """
        return self._document.remove_annotations_by_contents(
            patterns, pages=[self.number], regex=regex,
            case_sensitive=case_sensitive, dry_run=dry_run,
        )

    def validate_links(self) -> list[LinkValidationIssue]:
        """Check this page's link annotations, resolving names as needed.

        Bookmark and standalone destination-definition diagnostics are omitted.
        Source locations retain this page's document index. See
        :meth:`Document.validate_links` for checked targets and limitations.
        """
        return self._document.validate_links(
            pages=[self.number], include_outlines=False,
            include_named_destinations=False,
        )

    @property
    def transition(self) -> dict[str, Any] | None:
        """The page's transition effect for slide shows (``/Trans``, ISO 32000-1 14.12.3).

        Returns a dictionary with keys such as:

        ``"Type"`` - transition type (e.g. ``"Split"``, ``"Blinds"``, ``"Box"``, ``"Wipe"``,
        ``"Dissolve"``, ``"Glitter"``); required

        ``"D"`` - duration in seconds (float, optional)

        ``"DI"`` - direction for split/wipe transitions (int, optional)

        ``"M"`` - transition sub-type (e.g. ``"H"``, ``"V"``, ``"I"`` for horizontal/vertical/inward)

        ``None`` when the page has no transition effect.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        return None if eng is None else eng.get_page_transition(self._index)

    @transition.setter
    def transition(self, value: dict[str, Any] | None) -> None:
        """Set the page's transition effect or remove it with ``None``."""
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("Cannot set transition: no underlying document.")
        eng.set_page_transition(self._index, value)

    @property
    def duration(self) -> float | None:
        """The page's display duration in seconds for automated slide shows (``/Dur``, ISO 32000-1 14.12.4).

        ``None`` when the page has no duration set.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        return None if eng is None else eng.get_page_duration(self._index)

    @duration.setter
    def duration(self, value: float | None) -> None:
        """Set the page's display duration or remove it with ``None``."""
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("Cannot set duration: no underlying document.")
        eng.set_page_duration(self._index, value)


class _CountInt(int):
    """An int subclass that is also callable, allowing both doc.pages.count (property) and doc.pages.count() (method call) to work."""
    def __call__(self) -> int:
        return self


class PageCollection:
    """A collection to manage PDF pages within a Document."""

    # Declared, so a misspelled name raises instead of being taken and
    # quietly lost; see ``Page`` in ``pages.py``.
    __slots__ = ("_document",)


    def __init__(self, document: Document):
        """Create a new collection.

        Parameters
        ----------
        document:
            Parent Document.
        """
        self._document = document

    def _ensure_not_disposed(self) -> None:
        """Raise AsposePdfException if the collection or its document is disposed."""
        if getattr(self._document, "_disposed", False):
            raise AsposePdfException("Cannot operate on a disposed document.")

    def __len__(self) -> int:
        self._ensure_not_disposed()
        return len(self._document._engine_pdf.pages)

    @property
    def count(self) -> int:
        """Return the number of pages in the collection.

        This is an alias for ``len(pages)`` provided for compatibility with
        .NET-style APIs.

        Returns
        -------
        int
            Number of pages.

        Examples
        --------
        ::

            pages = document.pages
            count = pages.count
            # Same as: count = len(pages)

        Both property access and method calls work:

            count = pages.count      # property access
            count = pages.count()    # method call (deprecated, kept for backward compatibility)
        """
        return _CountInt(len(self))

    def __iter__(self) -> Iterator[Page]:
        self._ensure_not_disposed()
        for i in range(len(self)):
            yield Page._from_index(self._document, i)

    def __getitem__(self, index: int) -> Page:
        """Return the page numbered *index*, starting at one."""
        self._ensure_not_disposed()
        return Page._from_index(self._document, page_index(index, len(self)))

    def item(self, index: int) -> Page:
        """Legacy accessor mirroring the original Item method."""
        return self.__getitem__(index)

    def get_enumerator(self) -> Iterator[Page]:
        """Legacy iterator name - returns an iterator over the pages."""
        return self.__iter__()

    def accept(self, visitor: Any) -> None:
        """Dispatch this collection's pages to a visitor.

        Iterates over all pages in the collection and calls the visitor's
        ``visit(page)`` method for each page.

        Parameters
        ----------
        visitor
            The visitor object. Must provide a callable ``visit(page)`` method.

        Raises
        ------
        TypeError
            If the visitor does not provide a callable ``visit`` method.

        Examples
        --------
        .. code-block:: python

            # Extract text from all pages
            absorber = ap.text.TextAbsorber()
            document.pages.accept(absorber)
            text = absorber.text

            # Access a specific page and accept the visitor
            document.pages[1].accept(absorber)
        """
        self._ensure_not_disposed()
        visit = getattr(visitor, "visit", None)
        if not callable(visit):
            raise TypeError("PageCollection visitor must provide a callable visit(page) method.")
        for page in self:
            visit(page)

    def add(
        self,
        page: Page | PageCollection | PageSize | Any | None = None,
        *,
        size: PageSize | Sequence[float] | str | None = None,
    ) -> Page | None:
        """Append a page, or import every page of a page collection.

        A blank page is US Letter unless a size is given, either as the first
        argument or as *size* -- a :class:`~aspose_pdf.page_size.PageSize`, one of
        its names, or a ``(width, height)`` pair in points::

            document.pages.add(PageSize.A4)
            document.pages.add(PageSize.A4.landscape())
            document.pages.add(size=(300, 400))

        Passing a :class:`Page` copies it, as :meth:`insert` describes --
        including one from another document. Passing a :class:`PageCollection`
        imports its pages together, preserving resources and references between
        them, and returns ``None``. An empty collection adds nothing. Adding
        this document's own collection copies its original pages once.
        """
        self._ensure_not_disposed()
        idx = len(self)
        page, size = _split_page_argument(page, size)
        if isinstance(page, PageCollection):
            page._ensure_not_disposed()
            if not len(page):
                return None
            if page._document is self._document:
                with self._document.extract_pages(range(1, idx + 1)) as source:
                    self._document._import_pages_from(source)
            else:
                self._document._import_pages_from(page._document)
            return None
        if page is None and size is None:
            # Apply document page info settings when creating a new page
            if self._document._page_info is not None:
                doc_page_info = self._document._page_info
                # Determine page size
                page_width = doc_page_info.width
                page_height = doc_page_info.height
                # Determine rotation
                rotation = 90 if doc_page_info._is_landscape else 0
                # Create page with specified size (MediaBox)
                media_box = (0, 0, page_width, page_height)
                self._document._engine_pdf.add((media_box, b""))
                # Apply rotation if needed (landscape)
                if rotation != 0:
                    page_idx = len(self._document._engine_pdf.pages) - 1
                    if hasattr(self._document._engine_pdf, "set_page_rotation"):
                        self._document._engine_pdf.set_page_rotation(page_idx, rotation)
                # Apply margin by setting crop box
                # Margin is the distance from MediaBox edge to CropBox edge
                margin = doc_page_info.margin
                crop_box = (
                    media_box[0] + margin.left,
                    media_box[1] + margin.bottom,
                    media_box[2] - margin.right,
                    media_box[3] - margin.top
                )
                page_idx = len(self._document._engine_pdf.pages) - 1
                if hasattr(self._document._engine_pdf, "set_page_crop_box"):
                    self._document._engine_pdf.set_page_crop_box(page_idx, crop_box)
            else:
                self._document._engine_pdf.add_page_break()
        elif page is None:
            self._document._engine_pdf.add((size.as_rect(), b""))
        elif isinstance(page, Page):
            # Through insert(), so a page from another document is imported
            # with what it names rather than copied bare. Appending one used to
            # take the page dictionary alone: its content kept naming ``/F1``,
            # the page carried no ``/Resources`` of its own, and the name then
            # resolved to the *target's* ``/F1`` -- so the text drew in
            # whatever font happened to be there, silently.
            return self.insert(idx + 1, page)
        else:
            self._document._engine_pdf.add(page)
        return Page._from_index(self._document, idx)

    @property
    def transition(self) -> dict[str, Any] | list[dict[str, Any] | None] | None:
        """The transition effect for slide shows for pages in this collection.

        For a single page, returns the transition dict or ``None``.
        For multiple pages, returns a list of transition dicts (one per page).
        Empty collections return ``None``.

        A dictionary with keys:
        ``"Type"`` - transition type (e.g. ``"Split"``, ``"Blinds"``, ``"Box"``, ``"Wipe"``,
        ``"Dissolve"``, ``"Glitter"``, ``"Overwrite"``, ``"Push"``, ``"Fade"``)
        ``"D"`` - duration in seconds (float, optional)
        ``"DI"`` - direction for split/wipe transitions (int, optional)
        ``"M"`` - transition sub-type (e.g. ``"H"``, ``"V"``, ``"I"`` for horizontal/vertical/inward)
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            return None
        count = len(self)
        if count == 0:
            return None
        elif count == 1:
            return eng.get_page_transition(0)
        else:
            return [eng.get_page_transition(i) for i in range(count)]

    @transition.setter
    def transition(self, value: dict[str, Any] | None) -> None:
        """Set the transition effect for all pages in this collection."""
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("Cannot set transition: no underlying document.")
        for i in range(len(self)):
            eng.set_page_transition(i, value)

    @property
    def duration(self) -> float | list[float | None] | None:
        """The display duration in seconds for automated slide shows for pages in this collection.

        For a single page, returns the duration as a float or ``None``.
        For multiple pages, returns a list of durations (one per page).
        Empty collections return ``None``.
        """
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            return None
        count = len(self)
        if count == 0:
            return None
        elif count == 1:
            return eng.get_page_duration(0)
        else:
            return [eng.get_page_duration(i) for i in range(count)]

    @duration.setter
    def duration(self, value: float | None) -> None:
        """Set the display duration for all pages in this collection."""
        self._document._ensure_not_disposed()
        eng = self._document._engine_pdf
        if eng is None:
            raise AsposePdfException("Cannot set duration: no underlying document.")
        for i in range(len(self)):
            eng.set_page_duration(i, value)

    def insert(
        self,
        index: int,
        page: Page | PageSize | Any | None = None,
        *,
        size: PageSize | Sequence[float] | str | None = None,
    ) -> Page:
        """Insert a page at *index*, blank or a copy of an existing one.

        A blank page takes a *size* exactly as :meth:`add` does, and is US Letter
        without one.

        A :class:`Page` of *this* document is copied whole -- its resources,
        rotation and boxes, and its annotations as fresh objects.

        A page of a **different** document is imported, with everything it
        names: the resources its content draws with, its annotations, the form
        fields its widgets belong to, the optional content groups it mentions,
        its part of the structure tree, its label, and any bookmark that
        pointed at it. That is the same import :meth:`aspose_pdf.Document.merge`
        does, for one page and at a position::

            report.pages.insert(1, cover.pages[1])

        Import every page together with ``pages.add(other.pages)`` or
        :meth:`~aspose_pdf.Document.merge`. A selected run is cheaper through
        :meth:`~aspose_pdf.Document.extract_pages` and a merge than one call
        each, since each import walks the other document's forms, outlines and
        structure tree.
        """
        self._ensure_not_disposed()
        count = len(self)
        index = page_index(index, count, insertion=True)
        page, size = _split_page_argument(page, size)

        if page is None:
            # Insert a blank page, of the size asked for or the default sheet.
            rect = size.as_rect() if size is not None else (0, 0, 612, 792)
            self._document._engine_pdf.insert(index, (rect, b""))
        elif isinstance(page, Page):
            if page._document is not self._document:
                self._import_page(page, index)
            else:
                self._document._engine_pdf.copy_page(page._index, index)
        else:
            self._document._engine_pdf.insert(index, page)

        return Page._from_index(self._document, index)

    def append(self, page: Page | PageCollection | PageSize | Any | None = None, *, size: PageSize | Sequence[float] | str | None = None) -> Page | None:
        """Append a page at the end of the document.

        This is a convenience method equivalent to ``add(page, size=...)``.
        Unlike ``insert()`` which uses 1-based indexing, this method always
        appends to the end.

        A blank page is US Letter unless a size is given, either as the first
        argument or as *size* -- a :class:`~aspose_pdf.page_size.PageSize`, one of
        its names, or a ``(width, height)`` pair in points::

            document.pages.append(PageSize.A4)
            document.pages.append(PageSize.A4.landscape())
            document.pages.append(size=(300, 400))

        Passing a :class:`Page` copies it, as :meth:`insert` describes --
        including one from another document. Passing a :class:`PageCollection`
        imports its pages together, preserving resources and references between
        them, and returns ``None``. An empty collection adds nothing. Adding
        this document's own collection copies its original pages once.
        """
        return self.add(page, size=size)

    def prepend(self, page: Page | PageSize | Any | None = None, *, size: PageSize | Sequence[float] | str | None = None) -> Page:
        """Insert a page at the beginning of the document.

        This is a convenience method equivalent to ``insert_first(page, size=...)``
        or ``insert(1, page, size=...)``.

        A blank page takes a *size* exactly as :meth:`add` does, and is US Letter
        without one.

        A :class:`Page` of *this* document is copied whole -- its resources,
        rotation and boxes, and its annotations as fresh objects.

        A page of a **different** document is imported, with everything it
        names: the resources its content draws with, its annotations, the form
        fields its widgets belong to, the optional content groups it mentions,
        its part of the structure tree, its label, and any bookmark that
        pointed at it.

        Returns the inserted page.
        """
        return self.insert_first(page, size=size)

    def insert_first(self, page: Page | PageSize | Any | None = None, *, size: PageSize | Sequence[float] | str | None = None) -> Page:
        """Insert a page at the beginning of the document.

        This is a convenience method equivalent to ``insert(1, page, size=...)``.

        A blank page takes a *size* exactly as :meth:`add` does, and is US Letter
        without one.

        A :class:`Page` of *this* document is copied whole -- its resources,
        rotation and boxes, and its annotations as fresh objects.

        A page of a **different** document is imported, with everything it
        names: the resources its content draws with, its annotations, the form
        fields its widgets belong to, the optional content groups it mentions,
        its part of the structure tree, its label, and any bookmark that
        pointed at it.

        Returns the inserted page.
        """
        return self.insert(1, page, size=size)

    def insert_last(self, page: Page | PageSize | Any | None = None, *, size: PageSize | Sequence[float] | str | None = None) -> Page:
        """Append a page at the end of the document.

        This is a convenience method equivalent to ``append(page, size=...)`` or
        ``add(page, size=...)``. Unlike ``insert()`` which uses 1-based indexing,
        this method always appends to the end.

        A blank page takes a *size* exactly as :meth:`add` does, and is US Letter
        without one.

        A :class:`Page` of *this* document is copied whole -- its resources,
        rotation and boxes, and its annotations as fresh objects.

        A page of a **different** document is imported, with everything it
        names: the resources its content draws with, its annotations, the form
        fields its widgets belong to, the optional content groups it mentions,
        its part of the structure tree, its label, and any bookmark that
        pointed at it.

        Returns the inserted page.
        """
        return self.add(page, size=size)

    def _import_page(self, page: Page, index: int) -> None:
        """Bring *page* in from the document it belongs to, at *index*."""
        source = page._document
        if source is None:
            raise PdfValidationException(
                "The page belongs to no document, so there is nothing to bring "
                "it from."
            )
        source._ensure_not_disposed()
        if source._engine_pdf is None:
            raise PdfValidationException(
                "The page's document holds nothing to import."
            )
        count = len(source.pages)
        if not 0 <= page._index < count:
            raise IndexError(
                f"The page is index {page.index} of a document with {count} "
                "page(s); it may have been deleted since."
            )
        self._document._import_pages_from(source, pages=[page._index], at=index)

    def delete(self, index: int | Iterable[int] | None = None) -> None:
        """Delete one page, original page numbers, or every page if omitted.

        The complete selection is validated before any deletion. Repeated
        numbers name the same original page and are deleted only once.
        """
        self._ensure_not_disposed()
        if index is None:
            self.clear()
            return
        if isinstance(index, int):
            indices = (page_index(index, len(self)),)
        else:
            indices = page_indices(
                index, len(self), limits=self._document.load_limits
            )
        for position in sorted(set(indices), reverse=True):
            self._document._engine_pdf.delete(position)

    def Delete(self, index: int | Iterable[int] | None = None) -> None:
        """Public API alias for :meth:`delete`."""
        self.delete(index)

    def clear(self) -> None:
        """Remove all pages from the collection."""
        self._ensure_not_disposed()
        # Delete from last to first to avoid index shifting issues if engine didn't handle it,
        # but our engine's delete_pages handles it now.
        self._document._engine_pdf.delete_pages(0, len(self))

    def pop(self, index: int | None = None) -> Page:
        """Remove and return a page from the collection.

        This method removes a page from the collection and returns it as a
        :class:`~aspose_pdf.pages.Page` object that can be inserted into
        another document or used elsewhere.

        Parameters
        ----------
        index : int, optional
            The one-based page number to remove. Defaults to ``None``, which
            removes and returns the last page (following Python's list.pop()
            convention). Page numbers start at 1.

        Returns
        -------
        Page
            The removed page, which can be inserted into another document
            using :meth:`~aspose_pdf.pages.PageCollection.insert` or
            :meth:`~aspose_pdf.pages.PageCollection.add`.

        Raises
        ------
        IndexError
            If the collection is empty or if *index* is not a valid page number.
        TypeError
            If *index* is not an integer or ``None``.

        Examples
        --------
        ::

            # Remove and get the last page
            last_page = document.pages.pop()

            # Remove and get a specific page (e.g., first page)
            first_page = document.pages.pop(1)

            # Insert the popped page into another document
            other_doc.pages.insert(1, popped_page)

        Notes
        -----
        After removal, the page count decreases by one, and all page numbers
        after the removed page are shifted down by one. For example, if you
        pop page 2 from a 5-page document, the former page 3 becomes page 2,
        page 4 becomes page 3, and page 5 becomes page 4.

        The removed page retains all its properties: content, annotations,
        form fields, layer assignments, page labels, and bookmarks that point
        to it.
        """
        self._ensure_not_disposed()
        count = len(self)

        if count == 0:
            raise IndexError("Cannot pop from an empty page collection")

        # Default to the last page (Python's list.pop() behavior)
        if index is None:
            index = count

        # Validate the index
        index = page_index(index, count)

        # Extract the page first (to return it)
        # We need to extract just this page into a temporary document
        extracted = self._document.extract_pages([index + 1])

        # Now delete the page from the original document
        self._document._engine_pdf.delete(index)

        # Return the first (and only) page from the extracted document
        return extracted.pages[1]

    def Pop(self, index: int | None = None) -> Page:
        """Public API alias for :meth:`pop`."""
        return self.pop(index)

    def reverse(self) -> None:
        """Reverse the order of pages in the collection in-place.

        The first page becomes the last, the second-to-last becomes the second,
        etc. The method modifies the collection and the underlying document;
        no new document is created.

        If the collection is empty or has one page, the method is a no-op.

        The operation preserves all page metadata and properties (e.g., rotation,
        annotations, form fields, page labels, bookmarks that point to pages).

        Returns
        -------
        None
        """
        self._ensure_not_disposed()
        self._document._engine_pdf.reverse()

    def contains(self, page: Page) -> bool:
        """Return True if page is present in the collection."""
        self._ensure_not_disposed()
        if not isinstance(page, Page):
            return False
        return page._document == self._document and 0 <= page._index < len(self)

    def index_of(self, page: Page) -> int:
        """Return the one-based page number, or zero if the page is absent."""
        self._ensure_not_disposed()
        if not isinstance(page, Page):
            raise TypeError("Argument must be a Page instance.")
        if self.contains(page):
            return page.number
        return 0

    def remove(self, page: Page) -> Page:
        """Remove a specific page from the collection.

        This method removes the first occurrence of *page* from the collection,
        similar to Python's built-in list.remove(). The removed page is returned
        as a :class:`~aspose_pdf.pages.Page` object that can be inserted into
        another document.

        Parameters
        ----------
        page : Page
            The Page object to remove from the collection.

        Returns
        -------
        Page
            The removed page, which can be inserted into another document
            using :meth:`~aspose_pdf.pages.PageCollection.insert` or
            :meth:`~aspose_pdf.pages.PageCollection.add`.

        Raises
        ------
        TypeError
            If *page* is not a Page instance.
        ValueError
            If *page* is not found in the collection.
        PdfValidationException
            If the collection or its document has been disposed.

        Examples
        --------
        Remove a specific page by reference::

            page_to_remove = document.pages[2]
            removed_page = document.pages.remove(page_to_remove)

        Remove and insert into another document::

            source_page = source_doc.pages[1]
            removed = target_doc.pages.remove(source_page)
            other_doc.pages.add(removed)

        Notes
        -----
        After removal, the page count decreases by one, and all page numbers
        after the removed page are shifted down. The removed page retains
        all its properties: content, annotations, form fields, layer
        assignments, page labels, and bookmarks that point to it.
        """
        self._ensure_not_disposed()
        if not isinstance(page, Page):
            raise TypeError(
                f"Argument must be a Page instance, got {type(page).__name__}"
            )

        if not self.contains(page):
            raise ValueError("Page is not in the collection")

        # Get the one-based page number before extraction
        # We need to extract the page first to return it, similar to pop()
        one_based_index = page.number

        # Extract the page first (to return it)
        extracted = self._document.extract_pages([one_based_index])

        # Now delete the page from the original document
        zero_based_index = one_based_index - 1
        self._document._engine_pdf.delete(zero_based_index)

        # Return the first (and only) page from the extracted document
        return extracted.pages[1]

    def extend(self, pages: Iterable[Page]) -> None:
        """Add all pages from an iterable to the collection.

        This method adds each page from the given iterable to the end of the
        collection, preserving all page content, resources, annotations, form
        fields, and other properties. Pages from the same document are copied,
        while pages from other documents are imported with their full resource
        hierarchy.

        Parameters
        ----------
        pages : iterable of Page
            An iterable (list, tuple, generator, etc.) of Page objects to add.
            Each item must be a Page instance belonging to a valid document.

        Raises
        ------
        TypeError
            If *pages* is not iterable, or if any item is not a Page instance.
        PdfValidationException
            If the collection or its document has been disposed.
        AsposePdfException
            If a page's document has been disposed or has no content.

        Examples
        --------
        Extend with a list of pages::

            pages_to_add = [doc1.pages[1], doc1.pages[3], doc1.pages[5]]
            document.pages.extend(pages_to_add)

        Extend with pages from another document::

            document.pages.extend(source_document.pages)

        Extend with pages selected by index::

            selected_pages = [source_document.pages[i] for i in [0, 2, 4]]
            document.pages.extend(selected_pages)

        Notes
        -----
        - Pages are added in the order they appear in the iterable.
        - Pages from the same document are copied (resources are duplicated).
        - Pages from other documents are imported with their resources.
        - After adding, page counts increase and later page numbers shift.
        """
        self._ensure_not_disposed()

        # Validate that pages is iterable (reject non-iterables like None, int, etc.)
        # Note: strings are iterable in Python but shouldn't be valid, so we reject them explicitly
        if isinstance(pages, (str, bytes)):
            raise TypeError(
                "pages must be an iterable of Page instances, not a string or bytes"
            )

        try:
            pages_list = list(pages)
        except TypeError as exc:
            raise TypeError("pages must be an iterable of Page instances") from exc

        # Validate all items are Page instances BEFORE adding any pages
        # This ensures the collection remains unchanged on failure
        for i, page in enumerate(pages_list):
            if not isinstance(page, Page):
                raise TypeError(
                    f"Item at index {i} is not a Page instance, got {type(page).__name__}"
                )

        # Now add all pages (this can still fail if a page's document is disposed)
        for page in pages_list:
            self.add(page)

    def _dispose(self) -> None:
        """Internal use only."""
        pass
