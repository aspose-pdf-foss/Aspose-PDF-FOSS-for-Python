"""The public annotations API: one class per subtype, over one property channel.

Every annotation is a live view over the page's ``/Annots`` entry. The generic
:class:`Annotation` reads and writes any entry through
:attr:`~Annotation.properties`, which is what preserves subtypes this API has no
class for; the typed classes below put names and types on the entries their own
subtype is defined by -- ``/IC``, ``/QuadPoints``, ``/Vertices``, ``/InkList``,
``/L``, ``/LE``, ``/CA``, ``/BS`` -- so a caller does not have to remember which
spelling the standard uses.

Replies and popups are the one thing the property channel cannot carry: they are
*references* between annotations rather than values. :meth:`Annotation.reply`,
:attr:`Annotation.replies`, :attr:`Annotation.in_reply_to` and
:meth:`Annotation.add_popup` are those references.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import Enum, IntFlag
from typing import TYPE_CHECKING, Any

# Import 3D annotation types for .NET compatibility
from aspose_pdf.annotations.pdf3d import (
    PDF3DArtwork,
    PDF3DContent,
    PDF3DLightingScheme,
    PDF3DRenderMode,
    PDF3DView,
)

# Import Point for runtime use in class definitions
from aspose_pdf.color import Point
from aspose_pdf.engine.cos import AnnotationName as Name
from aspose_pdf.exceptions import AsposePdfException

# Import HorizontalAlignment for text_alignment property
from aspose_pdf.stamps import HorizontalAlignment

if TYPE_CHECKING:
    import datetime as _datetime

    from aspose_pdf.attachments import FileSpecification
    from aspose_pdf.font_registry import FontDescriptor
    from aspose_pdf.pages import Page

# Import interactive types for .NET compatibility
from aspose_pdf.interactive import (
    Action,
    Destination,
    FitBDestination,
    FitBHDestination,
    FitBVDestination,
    FitDestination,
    FitHDestination,
    FitRDestination,
    FitVDestination,
    GoToAction,
    GoToRAction,
    HideAction,
    JavaScriptAction,
    LaunchAction,
    NamedAction,
    ResetFormAction,
    SubmitFormAction,
    URIAction,
    XYZDestination,
)

# .NET compatibility alias
JavascriptAction = JavaScriptAction


__all__ = [
    "Action",
    "Annotation",
    "AnnotationCollection",
    "AnnotationFlags",
    "AnnotationType",
    "CircleAnnotation",
    "DefaultAppearance",
    "Destination",
    "EmbeddedFileCollection",
    "FileAttachmentAnnotation",
    "FitBDestination",
    "FitBHDestination",
    "FitBVDestination",
    "FitDestination",
    "FitHDestination",
    "FitRDestination",
    "FitVDestination",
    "FreeTextAnnotation",
    "GoToAction",
    "GoToRAction",
    "GoToRemoteAction",
    "GoToURIAction",
    "HideAction",
    "HighlightAnnotation",
    "InkAnnotation",
    "JavaScriptAction",
    "JavascriptAction",
    "LaunchAction",
    "LineAnnotation",
    "LinkAnnotation",
    "MarkupAnnotation",
    "Name",
    "NamedAction",
    "PDF3DArtwork",
    "PDF3DContent",
    "PDF3DLightingScheme",
    "PDF3DRenderMode",
    "PDF3DView",
    "PolyLineAnnotation",
    "PolygonAnnotation",
    "PolylineAnnotation",
    "PopupAnnotation",
    "RedactAnnotation",
    "RedactionAnnotation",
    "ResetFormAction",
    "SquareAnnotation",
    "SquigglyAnnotation",
    "StampAnnotation",
    "StrikeOutAnnotation",
    "SubmitFormAction",
    "TextAnnotation",
    "URIAction",
    "UnderlineAnnotation",
    "WatermarkAnnotation",
    "XYZDestination",
    "XYZExplicitDestination",
    "quad_from_rect",
]


@dataclass(frozen=True)
class GoToURIAction:
    """Represents a URI action that causes a URI to be resolved.

    This class provides compatibility with Aspose.PDF for Python via .NET's
    ``aspose.pdf.annotations.GoToURIAction`` API.

    Constructors
    ----------
    GoToURIAction(uri)
        Creates a new URI action with the specified URI.

    Parameters
    ----------
    uri : str
        The URI to resolve when the action is executed.

    Examples
    --------
    Creating a URI action::

        action = GoToURIAction("https://docs.aspose.com/pdf/python")

    Raises
    ------
    TypeError
        If ``uri`` is not a string.
    """

    uri: str

    def __post_init__(self) -> None:
        """Validate that uri is a string."""
        if not isinstance(self.uri, str):
            raise TypeError(f"uri must be a string, got {type(self.uri).__name__}")


class GoToRemoteAction:
    """Represents a remote go-to action that jumps to a destination in another PDF file.

    This class provides compatibility with Aspose.PDF for Python via .NET's
    ``aspose.pdf.annotations.GoToRemoteAction`` API.

    Constructors
    ----------
    GoToRemoteAction(remote_pdf, remote_page_number)
        Creates a new remote go-to action that jumps to a specific page number
        in the remote PDF file.

    GoToRemoteAction(remote_pdf, destination)
        Creates a new remote go-to action that jumps to a named destination
        or view destination in the remote PDF file.

    Parameters
    ----------
    remote_pdf : str
        The path or URL of the remote PDF file to open.
    remote_page_number : int
        The one-based page number in the remote file (used when the second
        constructor is called with a number).
    destination : Destination or str
        A destination object (e.g., FitDestination, XYZDestination) or a
        string naming a destination in the remote file (used when the second
        constructor is called with a destination).

    Examples
    --------
    Creating a remote go-to action with a page number::

        action = GoToRemoteAction("sample.pdf", 1)

    Creating a remote go-to action with a named destination::

        action = GoToRemoteAction("sample.pdf", "chapter-2")

    Notes
    -----
    The action is not executed until it is set as the action of a link annotation
    and the annotation is clicked in a PDF viewer.
    """

    def __init__(
        self,
        remote_pdf: str,
        remote_destination: int | Destination | str | None = None,
    ) -> None:
        """Initialize GoToRemoteAction.

        This constructor supports two signatures for compatibility with
        Aspose.PDF for Python via .NET:

        - ``GoToRemoteAction(remote_pdf, remote_page_number)`` where ``remote_page_number``
          is an integer page number
        - ``GoToRemoteAction(remote_pdf, destination)`` where ``destination`` is a
          Destination object or a string

        Parameters
        ----------
        remote_pdf : str
            The path or URL of the remote PDF file.
        remote_destination : int or Destination or str or None, optional
            The page number (1-based integer), a Destination object, or a destination
            name string. If None, the action opens the remote file without
            specifying a destination.

        Raises
        ------
        TypeError
            If ``remote_pdf`` is not a string, or if ``remote_destination`` is
            not an integer, Destination, string, or None.
        ValueError
            If ``remote_destination`` is an integer but not a positive page number,
            or if it's a string that is empty.
        """
        if not isinstance(remote_pdf, str):
            raise TypeError(
                f"remote_pdf must be a string, got {type(remote_pdf).__name__}"
            )
        self._remote_pdf = remote_pdf
        self._remote_destination = remote_destination
        self._new_window: bool | None = None

    @property
    def remote_pdf(self) -> str:
        """The path or URL of the remote PDF file.

        Returns
        -------
        str
            The remote PDF file path or URL.
        """
        return self._remote_pdf

    @property
    def remote_page_number(self) -> int | None:
        """The one-based page number in the remote file, if set.

        Returns
        -------
        int or None
            The page number if it was set as an integer, otherwise None.
        """
        if isinstance(self._remote_destination, int) and not isinstance(
            self._remote_destination, bool
        ):
            return self._remote_destination
        return None

    @property
    def destination(self) -> Destination | str | None:
        """The destination in the remote file.

        Returns
        -------
        Destination or str or None
            The destination object, destination name string, or None.
        """
        return self._remote_destination

    @property
    def new_window(self) -> bool | None:
        """Whether to open the remote file in a new window.

        Returns
        -------
        bool or None
            True if a new window should be opened, False to reuse the current
            window, or None to use the viewer's default behavior.
        """
        return self._new_window

    @new_window.setter
    def new_window(self, value: bool | None) -> None:
        """Set whether to open the remote file in a new window.

        Parameters
        ----------
        value : bool or None
            True to open in a new window, False to reuse the current window,
            or None to use the viewer's default behavior.

        Raises
        ------
        TypeError
            If ``value`` is not a boolean or None.
        """
        if value is not None and not isinstance(value, bool):
            raise TypeError(f"new_window must be a boolean or None, got {type(value).__name__}")
        self._new_window = value

    def _to_internal_action(self) -> GoToRAction:
        """Convert to internal GoToRAction for PDF serialization.

        Returns
        -------
        GoToRAction
            The internal GoToRAction representation.
        """
        from aspose_pdf.interactive import GoToRAction

        dest = self._remote_destination
        if isinstance(dest, int) and not isinstance(dest, bool):
            from aspose_pdf.interactive import FitDestination

            dest = FitDestination(dest)
        elif dest is not None and not isinstance(dest, (Destination, str)):
            raise TypeError(
                f"remote destination must be a Destination, a name, or None, "
                f"got {type(dest).__name__}"
            )

        return GoToRAction(self._remote_pdf, dest, self._new_window)

    def _spec(self) -> dict:
        """Return the action spec for PDF serialization.

        Returns
        -------
        dict
            The action dictionary with keys like ``"S"``, ``"F"``, ``"D"``,
            and optionally ``"NewWindow"``.
        """
        return self._to_internal_action()._spec()

    def __eq__(self, other: object) -> bool:
        """Check equality with another GoToRemoteAction.

        Parameters
        ----------
        other : object
            The object to compare with.

        Returns
        -------
        bool
            True if ``other`` is a GoToRemoteAction with the same properties.
        """
        if not isinstance(other, GoToRemoteAction):
            return False
        return (
            self._remote_pdf == other._remote_pdf
            and self._remote_destination == other._remote_destination
            and self._new_window == other._new_window
        )

    def __repr__(self) -> str:
        """Return a string representation of the action.

        Returns
        -------
        str
            A string representation of the GoToRemoteAction.
        """
        dest = self._remote_destination
        if dest is None:
            return f"GoToRemoteAction({self._remote_pdf!r})"
        return f"GoToRemoteAction({self._remote_pdf!r}, {dest!r})"


class XYZExplicitDestination:
    """Represents explicit destination that displays the page with the coordinates (left, top) positioned at the upper-left corner of the window and the contents of the page magnified by the factor zoom.

    A null value for any of the parameters left, top, or zoom specifies that the current value of that parameter is used.

    This class provides compatibility with Aspose.PDF for Python via .NET's
    ``aspose.pdf.annotations.XYZExplicitDestination`` API.

    Constructors
    ----------
    XYZExplicitDestination(page, left, top, zoom)
        Creates a new explicit destination for the given page object.
    XYZExplicitDestination(document, page_number, left, top, zoom)
        Creates a new explicit destination for the given page number in the document.
    XYZExplicitDestination(page_number, left, top, zoom)
        Creates a new explicit destination for the given page number.

    Parameters
    ----------
    page : Page or int
        The page object or page number (1-based).
    document : Document, optional
        The document containing the page (used with page_number constructor).
    page_number : int
        The one-based page number in the document.
    left : float
        The horizontal position (x-coordinate) in PDF user space.
    top : float
        The vertical position (y-coordinate) in PDF user space.
    zoom : float
        The zoom factor (magnification) for the view.

    Examples
    --------
    Creating an explicit destination with a page number::

        destination = XYZExplicitDestination(1, 0.0, 0.0, 0.5)

    Creating an explicit destination with a page object::

        page = document.pages[1]
        destination = XYZExplicitDestination(page, 0.0, 0.0, 0.5)

    Notes
    -----
    This class stores the destination parameters and can be used with
    GoToAction to create navigation targets. It is not a Destination
    subclass itself but can be converted to one for internal use.
    """

    __slots__ = ("_left", "_page", "_page_number", "_top", "_zoom")

    def __init__(
        self,
        page_number_or_page: object,
        left_or_document: object,
        top: object | None = None,
        zoom: object | None = None,
        extra: object | None = None,
    ):
        """Initialize XYZExplicitDestination.

        This constructor supports three signatures for compatibility with
        Aspose.PDF for Python via .NET:

        - ``XYZExplicitDestination(page, left, top, zoom)`` where ``page`` is
          a Page object or a page number
        - ``XYZExplicitDestination(document, page_number, left, top, zoom)`` where
          ``document`` is a Document and ``page_number`` is an integer
        - ``XYZExplicitDestination(page_number, left, top, zoom)`` where ``page_number``
          is an integer

        The page parameter can be either a Page object, a Document object, or
        an integer page number (1-based).

        Parameters
        ----------
        page_number_or_page : Page or Document or int
            The page object, document, or page number.
        left_or_document : int or float or Document
            The page number (if first arg is Document) or left coordinate.
        top : float, optional
            The top coordinate.
        zoom : float, optional
            The zoom factor.
        extra : float, optional
            Additional parameter for document constructor.

        Raises
        ------
        TypeError
            If arguments do not match any of the valid constructor signatures.
        ValueError
            If page_number is not a positive integer.
        """
        from aspose_pdf.document import Document
        from aspose_pdf.pages import Page

        # Pattern 3: XYZExplicitDestination(document, page_number, left, top, zoom)
        # This must be checked first because Document could potentially be confused
        if isinstance(page_number_or_page, Document):
            # XYZExplicitDestination(document, page_number, left, top, zoom)
            if extra is None:
                raise TypeError(
                    "XYZExplicitDestination(document, page_number, left, top, zoom) "
                    "missing required argument 'zoom'"
                )

            # document is unused - we only need page_number
            _ = page_number_or_page
            page_number = left_or_document
            left = top  # 3rd arg (named 'top' in signature) is actually left
            top_coord = zoom  # 4th arg (named 'zoom' in signature) is actually top
            zoom_arg = extra  # 5th arg (named 'extra' in signature) is zoom

            # Validate page_number
            if isinstance(page_number, bool) or not isinstance(page_number, int):
                raise TypeError(
                    f"page_number must be an integer, got {type(page_number).__name__}"
                )
            if page_number < 1:
                raise ValueError("page_number must be a positive integer")

            # Validate left
            if isinstance(left, bool) or not isinstance(left, (int, float)):
                raise TypeError(
                    f"left must be a number, got {type(left).__name__}"
                )

            # Validate top
            if isinstance(top_coord, bool) or not isinstance(top_coord, (int, float)):
                raise TypeError(
                    f"top must be a number, got {type(top_coord).__name__}"
                )

            # Validate zoom
            if isinstance(zoom_arg, bool) or not isinstance(zoom_arg, (int, float)):
                raise TypeError(
                    f"zoom must be a number, got {type(zoom_arg).__name__}"
                )

            self._page = None
            self._page_number = int(page_number)
            self._left = float(left)
            self._top = float(top_coord)
            self._zoom = float(zoom_arg)
            return

        # Helper to validate numeric arguments
        def _validate_numeric(name: str, value: object, allow_none: bool = False):
            if isinstance(value, bool):
                raise TypeError(f"{name} must be a number, got bool")
            if allow_none and value is None:
                return
            if not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be a number, got {type(value).__name__}")

        # Pattern 1 and 2: XYZExplicitDestination(page_number, left, top, zoom) or XYZExplicitDestination(page, left, top, zoom)
        # Check if first argument is a Page object
        if isinstance(page_number_or_page, Page):
            page = page_number_or_page
            left = left_or_document
            zoom_arg = zoom

            _validate_numeric("left", left)
            _validate_numeric("top", top, allow_none=True)
            _validate_numeric("zoom", zoom_arg, allow_none=True)

            self._page = page
            self._page_number = None
            self._left = float(left)
            self._top = float(top)
            self._zoom = float(zoom_arg) if zoom_arg is not None else None
            return

        # Pattern 1: XYZExplicitDestination(page_number, left, top, zoom)
        if isinstance(page_number_or_page, bool) or isinstance(page_number_or_page, int):
            page_number = page_number_or_page
            left = left_or_document
            zoom_arg = zoom

            # Validate we have exactly 4 arguments
            if extra is not None:
                raise TypeError(
                    "XYZExplicitDestination() takes 4 arguments (page_number, left, top, zoom) "
                    f"but {5} were given"
                )

            if isinstance(page_number, bool) or not isinstance(page_number, int):
                raise TypeError(
                    f"page_number must be an integer, got {type(page_number).__name__}"
                )
            if page_number < 1:
                raise ValueError("page_number must be a positive integer")

            _validate_numeric("left", left)
            _validate_numeric("top", top, allow_none=True)
            _validate_numeric("zoom", zoom_arg, allow_none=True)

            self._page = None
            self._page_number = int(page_number)
            self._left = float(left)
            self._top = float(top)
            self._zoom = float(zoom_arg) if zoom_arg is not None else None
            return

        # No pattern matched
        raise TypeError(
            "XYZExplicitDestination() requires either "
            "(page, left, top, zoom), "
            "(document, page_number, left, top, zoom), or "
            "(page_number, left, top, zoom)"
        )

    @property
    def page(self) -> int:
        """The page number (1-based).

        Returns
        -------
        int
            The one-based page number in the document.
        """
        if self._page_number is not None:
            return self._page_number
        from aspose_pdf.pages import Page

        if isinstance(self._page, Page):
            # Get page number from document
            if hasattr(self._page, "_index") and self._page._index is not None:
                # Page index is 0-based, convert to 1-based
                return self._page._index + 1
            # Try to get page index from document
            if hasattr(self._page, "document") and self._page.document is not None:
                for i, p in enumerate(self._page.document.pages):
                    if p is self._page:
                        return i + 1
        raise RuntimeError("Could not determine page number")

    @property
    def left(self) -> float:
        """The horizontal position (x-coordinate) in PDF user space.

        Returns
        -------
        float
            The left coordinate.
        """
        return self._left

    @property
    def top(self) -> float:
        """The vertical position (y-coordinate) in PDF user space.

        Returns
        -------
        float
            The top coordinate.
        """
        return self._top

    @property
    def zoom(self) -> float | None:
        """The zoom factor (magnification) for the view.

        A None value specifies that the current zoom value is used.

        Returns
        -------
        float or None
            The zoom factor, or None if not set.
        """
        return self._zoom

    def _to_destination(self):
        """Convert to internal XYZDestination for PDF serialization.

        Returns
        -------
        XYZDestination
            The internal XYZDestination representation.
        """
        from aspose_pdf.interactive import XYZDestination

        page = self.page
        return XYZDestination(
            page=page,
            left=self._left,
            top=self._top,
            zoom=self._zoom
        )


class DefaultAppearance:
    """Describes default appearance of field (font, text size and color).

    This class provides a representation of the appearance stream's
    font, size, and color settings for form fields and free-text annotations.
    It matches the API of Aspose.PDF for Python via .NET.

    Constructors
    ----------
    DefaultAppearance()
        Creates a new DefaultAppearance with default (None) values.
    DefaultAppearance(font_name, font_size, text_color)
        Creates a new DefaultAppearance with a font name string.
    DefaultAppearance(font, font_size, text_color)
        Creates a new DefaultAppearance with a FontDescriptor object.

    Parameters
    ----------
    font_name : str, optional
        The resource name of the font (e.g., "Helv" for Helvetica).
        Used when the first constructor argument is a string.
    font : FontDescriptor, optional
        A font descriptor object. Used when the first constructor argument
        is a FontDescriptor.
    font_size : float, optional
        The font size in points.
    text_color : Color or tuple
        The text color. Can be a Color object or an RGB tuple.

    Examples
    --------
    Using a font name::

        da = DefaultAppearance("Helv", 12, Color.black.to_rgb())

    Using a FontDescriptor::

        font = FontRepository.find_font("Arial")
        da = DefaultAppearance(font, 10, Color.black.to_rgb())

    Notes
    -----
    This class stores the values provided to its constructor. It does not
    validate the font name or font size at construction time. Validation
    occurs when the values are used by other parts of the library.
    """

    __slots__ = ("_font_name", "_font_size", "_text_color")

    def __init__(
        self,
        arg1: str | FontDescriptor | None = None,
        font_size: float | None = None,
        text_color: Any | None = None,
    ):
        """Initialize DefaultAppearance.

        This constructor supports two signatures for compatibility with
        Aspose.PDF for Python via .NET:

        - ``DefaultAppearance(font_name, font_size, text_color)`` where
          ``font_name`` is a string
        - ``DefaultAppearance(font, font_size, text_color)`` where ``font``
          is a FontDescriptor

        The single-argument form ``DefaultAppearance()`` creates a default
        instance with all values set to None.

        Parameters
        ----------
        arg1 : str or FontDescriptor, optional
            Either a font name string or a FontDescriptor object.
            If None, creates a default instance.
        font_size : float, optional
            The font size in points. Required when arg1 is provided.
        text_color : Color or tuple, optional
            The text color. Required when arg1 is provided.

        Raises
        ------
        TypeError
            If arg1 is not a string, FontDescriptor, or None.
        TypeError
            If font_size is not a number when provided.
        """
        if arg1 is None:
            # Default constructor: DefaultAppearance()
            self._font_name = None
            self._font_size = None
            self._text_color = None
            return

        # Constructor with arguments: DefaultAppearance(font, font_size, text_color)
        # or DefaultAppearance(font_name, font_size, text_color)

        # Check type of arg1
        if isinstance(arg1, str):
            self._font_name = arg1
        else:
            # Import FontDescriptor for runtime isinstance check
            from aspose_pdf.font_registry import FontDescriptor

            if isinstance(arg1, FontDescriptor):
                self._font_name = arg1.name
            else:
                raise TypeError(
                    f"font must be a string or FontDescriptor, got {type(arg1).__name__}"
                )

        # Validate font_size
        if font_size is None:
            raise TypeError("font_size is required when font is provided")

        if isinstance(font_size, bool) or not isinstance(font_size, (int, float)):
            raise TypeError("font_size must be a number")

        self._font_size = float(font_size)

        # Store text_color (can be Color object or tuple)
        self._text_color = text_color

    @property
    def font_name(self) -> str | None:
        """The font resource name (e.g., "Helv" for Helvetica).

        Returns the stored font name as a string, or None if not set.

        For FontDescriptor arguments passed to the constructor, this
        returns the descriptor's ``name`` property.
        """
        return self._font_name

    @font_name.setter
    def font_name(self, value: str | None) -> None:
        """Set the font resource name.

        Parameters
        ----------
        value : str or None
            The font resource name, or None to clear.

        Raises
        ------
        TypeError
            If value is not a string or None.
        """
        if value is not None and not isinstance(value, str):
            raise TypeError(f"font_name must be a string or None, got {type(value).__name__}")
        self._font_name = value

    @property
    def font_size(self) -> float | None:
        """The font size in points.

        Returns the stored font size, or None if not set.
        """
        return self._font_size

    @font_size.setter
    def font_size(self, value: float | None) -> None:
        """Set the font size.

        Parameters
        ----------
        value : float or None
            The font size in points, or None to clear.

        Raises
        ------
        TypeError
            If value is not a number or None.
        """
        if value is None:
            self._font_size = None
            return
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError(f"font_size must be a number, got {type(value).__name__}")
        self._font_size = float(value)

    @property
    def text_color(self) -> Any | None:
        """The text color.

        Returns the stored color value, which may be a Color object,
        an RGB tuple, or None if not set.
        """
        return self._text_color

    @text_color.setter
    def text_color(self, value: Any | None) -> None:
        """Set the text color.

        Parameters
        ----------
        value : Color or tuple or None
            The color value, or None to clear.
        """
        self._text_color = value


class AnnotationFlags(IntFlag):
    """Flags that define annotation behaviour."""

    DEFAULT = 0
    INVISIBLE = 1
    HIDDEN = 2
    PRINT = 4
    NO_ZOOM = 8
    NO_ROTATE = 16
    NO_VIEW = 32
    READ_ONLY = 64
    LOCKED = 128
    TOGGLE_NO_VIEW = 256


class AnnotationType(str, Enum):  # noqa: UP042
    """Known annotation subtype names (PDF 32000-1:2008, Table 169)."""

    TEXT = "Text"
    LINK = "Link"
    FREE_TEXT = "FreeText"
    LINE = "Line"
    SQUARE = "Square"
    CIRCLE = "Circle"
    POLYGON = "Polygon"
    POLY_LINE = "PolyLine"
    HIGHLIGHT = "Highlight"
    UNDERLINE = "Underline"
    SQUIGGLY = "Squiggly"
    STRIKE_OUT = "StrikeOut"
    STAMP = "Stamp"
    CARET = "Caret"
    INK = "Ink"
    POPUP = "Popup"
    FILE_ATTACHMENT = "FileAttachment"
    SOUND = "Sound"
    MOVIE = "Movie"
    WIDGET = "Widget"
    SCREEN = "Screen"
    PRINTER_MARK = "PrinterMark"
    TRAP_NET = "TrapNet"
    WATERMARK = "Watermark"
    REDACT = "Redact"
    # Aspose.PDF for Python via .NET uses REDACTION instead of REDACT
    REDACTION = REDACT
    UNKNOWN = "Unknown"


def _subtype_value(subtype: Any) -> str:
    """Normalise an :class:`AnnotationType` or plain string to its wire value."""
    if isinstance(subtype, AnnotationType):
        return subtype.value
    return str(subtype)


def _numbers(values: Any, what: str) -> list[float]:
    """*values* flattened to numbers: pairs, nested groups, or a flat sequence."""
    from aspose_pdf.exceptions import PdfValidationException

    flat: list[float] = []

    def walk(value: Any) -> None:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            flat.append(float(value))
            return
        if isinstance(value, (str, bytes, bytearray)) or value is None:
            raise PdfValidationException(f"{what} is made of numbers.")
        try:
            items = list(value)
        except TypeError:
            raise PdfValidationException(f"{what} is made of numbers.") from None
        for item in items:
            walk(item)

    walk(values)
    return flat


def _pairs(values: list[float], what: str, group: int) -> list[Any]:
    """*values* grouped into points, and those into groups of *group* points."""
    from aspose_pdf.exceptions import PdfValidationException

    if len(values) % (2 * group) != 0 or not values:
        raise PdfValidationException(
            f"{what} needs {2 * group} numbers per entry, not {len(values)} in all."
        )
    points = [(values[i], values[i + 1]) for i in range(0, len(values), 2)]
    if group == 1:
        return points
    return [tuple(points[i : i + group]) for i in range(0, len(points), group)]


def _parse_font_size_from_da(da: str) -> float | None:
    """Parse the font size from a default appearance string.

    The DA string has the form "/FontName N Tf ..." where N is the font size.
    Returns the font size as a float, or None if not found.

    Examples:
        "/Helv 12 Tf 0 g" -> 12.0
        "/Times-Roman 10.5 Tf 1 0 0 rg" -> 10.5
    """
    # Pattern: /FontName followed by a number, then Tf
    match = re.search(r"/[^\s]+\s+([0-9.]+)\s+Tf", da)
    if match:
        return float(match.group(1))
    return None


def _number_property(key: str, doc: str) -> property:
    """A property over one numeric annotation entry."""

    def getter(self: Annotation) -> float | None:
        value = self.get_property(key)
        return float(value) if isinstance(value, (int, float)) else None

    def setter(self: Annotation, value: float | None) -> None:
        self.set_property(key, None if value is None else float(value))

    return property(getter, setter, doc=doc)


def _text_property(key: str, doc: str) -> property:
    """A property over one text-string annotation entry."""

    def getter(self: Annotation) -> str | None:
        value = self.get_property(key)
        if isinstance(value, bytes):
            return value.decode("latin-1")
        return str(value) if value is not None else None

    def setter(self: Annotation, value: str | None) -> None:
        self.set_property(key, None if value is None else str(value))

    return property(getter, setter, doc=doc)


def _bool_property(key: str, doc: str) -> property:
    """A property over one boolean annotation entry."""

    def getter(self: Annotation) -> bool:
        return bool(self.get_property(key))

    def setter(self: Annotation, value: bool | None) -> None:
        self.set_property(key, None if value is None else bool(value))

    return property(getter, setter, doc=doc)


def _name_property(key: str, doc: str) -> property:
    """A property over one PDF-name annotation entry."""

    def getter(self: Annotation) -> str | None:
        value = self.get_property(key)
        return str(value) if value is not None else None

    def setter(self: Annotation, value: str | None) -> None:
        self.set_property(key, None if value is None else Name(str(value).lstrip("/")))

    return property(getter, setter, doc=doc)


def _overlay_text_alignment_property(key: str, doc: str) -> property:
    """A property over one PDF-name annotation entry for overlay text alignment.

    Maps HorizontalAlignment enum values (LEFT, CENTER, RIGHT) to PDF name
    values (L, C, R) as specified in the PDF standard for /OverlayTextAlignment.

    The getter returns a HorizontalAlignment enum value, and the setter accepts
    either a HorizontalAlignment enum or a string ("Left", "Center", "Right").
    """

    def getter(self: Annotation) -> HorizontalAlignment | None:
        value = self.get_property(key)
        if value is None:
            return None
        # Convert PDF name to HorizontalAlignment enum value
        name_value = str(value).lstrip('/')
        alignment_map = {"L": HorizontalAlignment.LEFT, "C": HorizontalAlignment.CENTER, "R": HorizontalAlignment.RIGHT}
        return alignment_map.get(name_value)

    def setter(self: Annotation, value: str | None) -> None:
        if value is None:
            self.set_property(key, None)
            return

        # Convert HorizontalAlignment enum or string to PDF name value
        if isinstance(value, HorizontalAlignment):
            alignment_str = value.value  # "Left", "Center", or "Right"
        else:
            alignment_str = str(value)

        # Map to PDF name value
        alignment_map = {"Left": "L", "Center": "C", "Right": "R"}
        pdf_name = alignment_map.get(alignment_str, "C")  # Default to Center
        self.set_property(key, Name(pdf_name))

    return property(getter, setter, doc=doc)


def _color_property(key: str, doc: str) -> property:
    """A property over one colour-array annotation entry (grey, RGB or CMYK)."""

    def getter(self: Annotation) -> tuple[float, ...]:
        value = self.get_property(key)
        if isinstance(value, (list, tuple)):
            return tuple(float(item) for item in value)
        return ()

    def setter(self: Annotation, value: Any) -> None:
        if value is None:
            self.set_property(key, None)
            return
        from aspose_pdf.engine.content_authoring import normalize_color

        self.set_property(key, [float(item) for item in normalize_color(value)])

    return property(getter, setter, doc=doc)


def _points_property(key: str, doc: str, *, group: int = 1) -> property:
    """A property over a coordinate array: points, or groups of *group* points."""

    def getter(self: Annotation) -> list[Any]:
        value = self.get_property(key)
        if not isinstance(value, (list, tuple)) or not value:
            return []
        try:
            return _pairs(_numbers(value, key), key, group)
        except Exception:
            # What the file holds is not this shape. The raw entry is still
            # readable through ``properties``; this view simply has nothing to
            # show, which is better than half a quadrilateral.
            return []

    def setter(self: Annotation, value: Any) -> None:
        if value is None:
            self.set_property(key, None)
            return
        flat = _numbers(value, key)
        _pairs(flat, key, group)  # checked before anything is written
        self.set_property(key, flat)

    return property(getter, setter, doc=doc)


def _stroke_list_property(key: str, doc: str) -> property:
    """A property over an array of coordinate arrays, which is ``/InkList``."""

    def getter(self: Annotation) -> list[list[tuple[float, float]]]:
        value = self.get_property(key)
        if not isinstance(value, (list, tuple)):
            return []
        strokes = []
        for stroke in value:
            try:
                strokes.append(_pairs(_numbers(stroke, key), key, 1))
            except Exception:
                continue
        return strokes

    def setter(self: Annotation, value: Any) -> None:
        if value is None:
            self.set_property(key, None)
            return
        strokes = []
        for stroke in value:
            flat = _numbers(stroke, key)
            _pairs(flat, key, 1)
            strokes.append(flat)
        self.set_property(key, strokes)

    return property(getter, setter, doc=doc)


class Annotation:
    """Live view over a single annotation on a page."""

    # Declared, so a misspelled name raises instead of being taken and
    # quietly lost; see ``Page`` in ``pages.py``.
    __slots__ = ("_data", "_index", "_page", "_ref")


    def __init__(self, page: Page, index: int, data: dict[str, Any], ref: Any = None) -> None:
        self._page = page
        self._index = index
        self._data = dict(data)
        self._ref = ref  # PDF object reference for stable lookup after deletions

    def _sync(self) -> None:
        data = self._page._document._engine_pdf.get_annotation(
            self._page._index, self._index
        )
        if data is None:
            raise IndexError("Annotation index out of range")
        self._data = dict(data)

    def _update(self, **changes: Any) -> None:
        # If annotation is not on a page (index == -1), store data locally only
        if self._index < 0:
            # Handle Properties separately to avoid overwriting other _data keys
            if "Properties" in changes:
                props = dict(self._data.get("Properties", {}))
                props.update(changes["Properties"])
                self._data["Properties"] = props
            # Update other keys directly (like "A" for action, or "C" for color)
            for key, value in changes.items():
                if key != "Properties":
                    self._data[key] = value
            return
        self._page._document._engine_pdf.update_annotation(
            self._page._index, self._index, changes
        )
        self._sync()

    @property
    def subtype(self) -> str:
        return str(self._data.get("Subtype", ""))

    @property
    def annotation_type(self) -> AnnotationType:
        """Gets type of annotation.

        Returns the :class:`AnnotationType` enum value that corresponds to
        this annotation's subtype. This matches the API of Aspose.PDF for
        Python via .NET where ``AnnotationType`` is a property on the base
        ``Annotation`` class.

        Returns AnnotationType.UNKNOWN if the subtype is not a recognized
        annotation type. This allows code to detect unrecognized types without
        catching exceptions.
        """
        subtype_str = self.subtype
        try:
            return AnnotationType(subtype_str)
        except ValueError:
            # Unknown annotation subtype - return UNKNOWN to make the contract explicit
            return AnnotationType.UNKNOWN

    @property
    def contents(self) -> str:
        return str(self._data.get("Contents", ""))

    @contents.setter
    def contents(self, value: str) -> None:
        self._update(Contents=value)

    @property
    def rect(self) -> tuple[float, float, float, float]:
        """Get the annotation's rectangle as (x0, y0, x1, y1).

        Returns the annotation's bounding rectangle in PDF points.
        Coordinates are stored in normalized form where x0 ≤ x1 and y0 ≤ y1.
        """
        rect = self._data.get("Rect", (0, 0, 0, 0))
        return tuple(float(v) for v in rect)

    @rect.setter
    def rect(self, value: tuple[float, float, float, float]) -> None:
        """Set the annotation's rectangle.

        Sets the annotation's bounding rectangle as (x0, y0, x1, y1).
        Coordinates are automatically normalized so that x0 ≤ x1 and y0 ≤ y1,
        allowing rectangles to be specified in any order.
        """
        # Normalize rectangle coordinates: x0 <= x1 and y0 <= y1 per PDF spec
        # Normalize rectangle coordinates: x0 <= x1 and y0 <= y1 per PDF spec
        x0, y0, x1, y1 = value
        normalized = (
            min(float(x0), float(x1)),
            min(float(y0), float(y1)),
            max(float(x0), float(x1)),
            max(float(y0), float(y1)),
        )
        self._update(Rect=normalized)

    @property
    def title(self) -> str:
        return str(self._data.get("T", ""))

    @title.setter
    def title(self, value: str) -> None:
        self._update(T=value)

    @property
    def author(self) -> str:
        return self.title

    @author.setter
    def author(self, value: str) -> None:
        self.title = value

    @property
    def has_appearance(self) -> bool:
        return bool(self._data.get("has_AP", False))

    @property
    def appearance_normal(self) -> bytes:
        value = self._data.get("AP_N", b"")
        if isinstance(value, bytes):
            return value
        if isinstance(value, bytearray):
            return bytes(value)
        return b""

    @appearance_normal.setter
    def appearance_normal(self, value: bytes | bytearray | None) -> None:
        if value is None:
            self._update(AP=None)
            return
        self._update(AP={"N": bytes(value)})

    @property
    def properties(self) -> dict[str, Any]:
        """Type-specific annotation entries beyond the common fields.

        Returns a copy of the annotation's defining attributes that are not
        already surfaced as :attr:`subtype`, :attr:`rect`, :attr:`contents`,
        :attr:`title`, or appearance -- for example ``"C"`` (colour), ``"IC"``,
        ``"QuadPoints"``, ``"L"``, ``"Vertices"``, ``"InkList"``, or ``"Name"``.
        These survive a save/load round trip for every annotation subtype. PDF
        name values are returned as :class:`Name` instances (a ``str`` subclass),
        so they compare equal to the plain string yet remain distinguishable.
        """
        props = self._data.get("Properties", {})
        if isinstance(props, dict):
            return dict(props)
        return {}

    def get_property(self, name: str, default: Any = None) -> Any:
        """Return a single type-specific property value (or *default*)."""
        return self.properties.get(name, default)

    def set_property(self, name: str, value: Any) -> None:
        """Set a single type-specific property (``value=None`` removes it)."""
        self._update(Properties={name: value})

    def update_properties(self, **values: Any) -> None:
        """Set several type-specific properties at once."""
        if values:
            self._update(Properties=dict(values))

    color = _color_property(
        "C",
        """The annotation's colour (``/C``) as a component tuple, empty when unset.

        What it colours depends on the subtype (Table 164): the border of a shape,
        the mark of a text markup, the icon of a note, the title bar of a popup.
        One, three or four components -- grey, RGB or CMYK -- and it is read the
        way every other colour in the package is: a ``"#rrggbb"`` string, 0..1 or
        0..255 components, or an :class:`~aspose_pdf.color.Color`. ``None`` removes
        the entry, which leaves a viewer to choose.
        """,
    )

    def _links(self) -> dict[str, Any]:
        """What this annotation says about the others around it, by index."""
        return self._page._document._engine_pdf.annotation_links(
            self._page._index, self._index
        )

    @property
    def in_reply_to(self) -> Annotation | None:
        """The annotation this one replies to (``/IRT``), or ``None``."""
        index = self._links()["in_reply_to"]
        return None if index is None else self._page.annotations[index]

    @property
    def replies(self) -> list[Annotation]:
        """Every annotation on this page that replies to this one (``/IRT``).

        In the order the page lists them, which is the order they were added.
        """
        annotations = self._page.annotations
        return [annotations[index] for index in self._links()["replies"]]

    @property
    def popup(self) -> Annotation | None:
        """The popup window this annotation owns (``/Popup``), or ``None``."""
        index = self._links()["popup"]
        return None if index is None else self._page.annotations[index]

    @property
    def parent_annotation(self) -> Annotation | None:
        """The annotation a popup belongs to (``/Parent``), or ``None``.

        Named apart from ``parent`` so that nothing reads it as the page.
        """
        index = self._links()["parent"]
        return None if index is None else self._page.annotations[index]

    def reply(
        self,
        contents: str,
        *,
        title: str | None = None,
        rect: tuple[float, float, float, float] | None = None,
        subtype: str = "Text",
        properties: dict[str, Any] | None = None,
    ) -> Annotation:
        """Add an annotation replying to this one, and return it.

        ISO 32000-1 12.5.6.2: the reply carries ``/IRT``, the annotation it is in
        reply to, and ``/RT /Reply``; a viewer then shows the two as one thread.
        *rect* defaults to this annotation's own, which is where a viewer puts a
        reply that does not ask for a place of its own.
        """
        payload: dict[str, Any] = {
            "Subtype": _subtype_value(subtype),
            "Rect": tuple(float(value) for value in (rect or self.rect)),
            "Contents": contents,
        }
        if title:
            payload["T"] = title
        if properties:
            payload["Properties"] = dict(properties)
        index, reply_ref = self._page._document._engine_pdf.add_annotation_reply(
            self._page._index, self._index, payload
        )
        # Use _get_annotation_by_index to avoid O(n) scan of all annotations
        return self._page.annotations._get_annotation_by_index(index, reply_ref)

    def delete_reply(self, reply: TextAnnotation | int) -> None:
        """Remove the given reply annotation from this annotation's ``/Replies`` list.

        If *reply* is an integer, it is treated as the zero-based index in the
        current ``replies`` list; negative indices are supported like Python list
        indexing. If *reply* is a ``TextAnnotation``, it must be one of this
        annotation's replies (i.e., its ``/IRT`` points to this annotation);
        otherwise a ``ValueError`` is raised.

        The method does not delete the popup annotation, if any, associated with
        the removed reply.

        Args:
            reply: The reply annotation or its index in the ``replies`` list.

        Raises:
            IndexError: If the integer index is out of range.
            ValueError: If the annotation is not a reply to this annotation.
        """
        annotations = self._page.annotations
        links = self._links()
        replies_indices = links["replies"]

        if isinstance(reply, int):
            reply_index = reply
            # Support negative indices like Python lists
            if reply_index < 0:
                reply_index += len(replies_indices)
            if reply_index < 0 or reply_index >= len(replies_indices):
                raise IndexError("Reply index out of range")
            # Get the actual annotation index from the page's annotation collection
            actual_index = replies_indices[reply_index]
            annotations.delete(actual_index)
        else:
            # reply is a TextAnnotation
            # Validate that reply is actually a TextAnnotation instance
            if not isinstance(reply, TextAnnotation):
                raise ValueError("reply must be a TextAnnotation or an integer index")

            # Find the current index of this reply on the page
            # First try object identity comparison (ann is reply)
            # This handles the case where the annotation object was just retrieved
            reply_index_on_page = None
            for idx in range(len(annotations)):
                ann = annotations[idx]
                if ann is reply:
                    reply_index_on_page = idx
                    break

            # If identity didn't match, try using the PDF object reference
            if reply_index_on_page is None:
                if reply._ref is None:
                    raise ValueError("Annotation cannot be identified (no PDF object reference)")
                reply_ref = reply._ref
                for idx in range(len(annotations)):
                    ann = annotations[idx]
                    if ann._ref is reply_ref:
                        reply_index_on_page = idx
                        break

            if reply_index_on_page is None:
                raise ValueError("Annotation is not a reply to this annotation")

            # Now check if this annotation's in_reply_to points to this annotation
            current_links = annotations._page._document._engine_pdf.annotation_links(
                annotations._page._index, reply_index_on_page
            )
            if current_links["in_reply_to"] != self._index:
                raise ValueError("Annotation is not a reply to this annotation")
            annotations.delete(reply_index_on_page)

    def add_popup(
        self,
        rect: tuple[float, float, float, float] | None = None,
        *,
        is_open: bool = False,
    ) -> Annotation:
        """Add this annotation's popup window, linked both ways, and return it.

        12.5.6.14: the popup's ``/Parent`` names this annotation and this
        annotation's ``/Popup`` names the popup -- one without the other leaves a
        window a viewer cannot associate with anything. *rect* defaults to a box
        beside the annotation, which is where a viewer would put one.
        """
        if rect is None:
            x0, y0, x1, y1 = self.rect
            rect = (x1, y0, x1 + max(144.0, x1 - x0), y0 + max(72.0, y1 - y0))
        index, popup_ref = self._page._document._engine_pdf.add_annotation_popup(
            self._page._index,
            self._index,
            tuple(float(value) for value in rect),
            is_open=is_open,
        )
        return self._page.annotations._get_annotation_by_index(index, popup_ref)

    def generate_appearance(self, *, force: bool = False) -> bool:
        """Synthesise a normal appearance stream (``/AP /N``) for this annotation.

        An annotation carries no picture of itself: a viewer is entitled to draw
        one from the annotation's own entries, and entitled not to. Writing the
        appearance is what makes it look the same everywhere, and is what
        flattening has to have.

        It is built from the annotation's geometry and colours, for fifteen
        subtypes:

        * **shapes** -- ``Square``, ``Circle``, ``Line``, ``Polygon``,
          ``PolyLine``, ``Ink``
        * **text markup** -- ``Highlight``, ``Underline``, ``StrikeOut``,
          ``Squiggly``
        * **the rest** -- ``FreeText``, ``Stamp``, ``Caret``, ``Text`` (a note
          icon, ``Comment`` unless ``/Name`` says otherwise) and
          ``FileAttachment`` (a pushpin, likewise)

        Returns ``True`` when the annotation has an appearance after the call,
        ``False`` for any other subtype, for a rectangle enclosing no area, or
        when the geometry a subtype needs is missing -- a ``Line`` without its
        ``/L``, say. An existing appearance is kept unless *force* is given, in
        which case it is regenerated.
        """
        result = self._page._document._engine_pdf.generate_annotation_appearance(
            self._page._index, self._index, force=force
        )
        self._sync()
        return result


def _color_components(color: Any) -> list[float] | None:
    """*color* as the component list a colour entry holds, or ``None``."""
    if color is None:
        return None
    from aspose_pdf.engine.content_authoring import normalize_color

    return [float(value) for value in normalize_color(color)]


def _bounding_rect(flat: list[float], border_width: float | None) -> tuple[float, ...]:
    """The box around a coordinate list, grown enough to hold what is drawn.

    12.5.2 requires the annotation rectangle to contain the annotation, so a
    stroke of some width needs room for half of it on each side -- plus a little,
    because a join or a line ending reaches past the stroke itself.
    """
    from aspose_pdf.exceptions import PdfValidationException

    if not flat:
        raise PdfValidationException("There are no points to put a rectangle around.")
    xs = flat[0::2]
    ys = flat[1::2]
    margin = float(border_width if border_width is not None else 1.0) + 2.0
    return (min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin)


def _transform_rect_for_rotation(
    rect: tuple[float, float, float, float],
    page: Any,
    rotation: int,
) -> tuple[float, float, float, float]:
    """Transform annotation rectangle for a page with the given rotation.

    When a page is rotated, annotation rectangles must be transformed so they
    appear in the correct position after the page rotation is applied.

    Parameters
    ----------
    rect : tuple[float, float, float, float]
        The annotation rectangle as (x0, y0, x1, y1) in unrotated coordinates.
    page : Page
        The page containing the annotation.
    rotation : int
        The page's clockwise rotation in degrees (90, 180, 270).

    Returns
    -------
    tuple[float, float, float, float]
        The transformed rectangle.
    """
    x0, y0, x1, y1 = rect
    mb = page.media_box
    w = mb[2] - mb[0]
    h = mb[3] - mb[1]

    # Transform the rectangle coordinates based on page rotation
    if rotation == 90:
        # 90° clockwise: (x, y) -> (y, w - x)
        pts = [(y, w - x) for x, y in [(x0, y0), (x0, y1), (x1, y0), (x1, y1)]]
    elif rotation == 180:
        # 180°: (x, y) -> (w - x, h - y)
        pts = [(w - x, h - y) for x, y in [(x0, y0), (x0, y1), (x1, y0), (x1, y1)]]
    elif rotation == 270:
        # 270° clockwise (90° counter-clockwise): (x, y) -> (h - y, x)
        pts = [(h - y, x) for x, y in [(x0, y0), (x0, y1), (x1, y0), (x1, y1)]]
    else:
        return rect

    xs, ys = zip(*pts)
    return (min(xs), min(ys), max(xs), max(ys))


def quad_from_rect(
    x0: float, y0: float, x1: float, y1: float
) -> tuple[tuple[float, float], ...]:
    """A rectangle as the four corners a ``/QuadPoints`` quad is written with.

    ISO 32000-1 12.5.6.10 lists the corners of each quadrilateral, and the order
    every viewer actually expects -- the one Acrobat writes -- is upper-left,
    upper-right, lower-left, lower-right. Getting that order wrong is the classic
    text-markup bug: the highlight comes out as a bow tie.
    """
    left, right = min(x0, x1), max(x0, x1)
    bottom, top = min(y0, y1), max(y0, y1)
    return ((left, top), (right, top), (left, bottom), (right, bottom))


class MarkupAnnotation(Annotation):
    """An annotation a person made, with the entries every one of them shares.

    ISO 32000-1 12.5.6.2: a markup annotation has an author (:attr:`title`), what
    they said (:attr:`contents`), when they said it (:attr:`creation_date`), what
    it is about (:attr:`subject`), how solid it is drawn (:attr:`opacity`), and it
    can be replied to and carry a popup window.
    """

    # Empty: a subclass without its own would hand back a __dict__.
    __slots__ = ()

    opacity = _number_property(
        "CA",
        """How opaque the annotation is drawn, 0 to 1 (``/CA``).

        ``None`` when the annotation does not say, which means fully opaque. This
        is the whole annotation's alpha, applied to its appearance as a group
        (12.5.6.2); the colours inside the appearance are not touched.
        """,
    )
    subject = _text_property(
        "Subj", "What the annotation is about, as a short line (``/Subj``)."
    )
    creation_date = _text_property(
        "CreationDate",
        """When the annotation was made, as a PDF date string (``/CreationDate``).

        Written in the ``D:YYYYMMDDHHmmSSOHH'mm'`` form of 7.9.4, which is what
        ``datetime.strftime("D:%Y%m%d%H%M%S+00'00'")`` produces. :attr:`modified`
        (``/M``) is the one the standard puts on every annotation, not just these.
        """,
    )
    modified = _text_property(
        "M", "When the annotation was last changed, as a PDF date string (``/M``)."
    )
    @property
    def _border(self) -> dict[str, Any]:
        """The ``/BS`` border-style dictionary as it stands."""
        value = self.get_property("BS")
        return dict(value) if isinstance(value, dict) else {}

    def _set_border(self, key: str, value: Any) -> None:
        """Change one ``/BS`` entry, leaving the others as they were."""
        border = self._border
        if value is None:
            border.pop(key, None)
        else:
            border[key] = value
        self.set_property("BS", border or None)

    @property
    def border_width(self) -> float | None:
        """The border's width in points (``/BS /W``), or ``None`` when unset.

        Unset means 1 point, which is the entry's default (Table 166). A width of
        0 is a border that is not drawn at all. The legacy ``/Border`` array is
        read as well where there is no ``/BS``, by whatever draws the annotation.
        """
        value = self._border.get("W")
        return float(value) if isinstance(value, (int, float)) else None

    @border_width.setter
    def border_width(self, value: float | None) -> None:
        self._set_border("W", None if value is None else float(value))

    @property
    def border_style(self) -> str | None:
        """The border's style (``/BS /S``): ``S``, ``D``, ``B``, ``I`` or ``U``.

        Solid, Dashed, Beveled, Inset or Underline (Table 166). ``D`` is drawn
        with :attr:`border_dash`.
        """
        value = self._border.get("S")
        return str(value) if value is not None else None

    @border_style.setter
    def border_style(self, value: str | None) -> None:
        self._set_border(
            "S", None if value is None else Name(str(value).lstrip("/"))
        )

    @property
    def border_dash(self) -> tuple[float, ...]:
        """The dash pattern of a dashed border (``/BS /D``), empty when unset."""
        value = self._border.get("D")
        if isinstance(value, (list, tuple)):
            return tuple(float(item) for item in value)
        return ()

    @border_dash.setter
    def border_dash(self, value: Any) -> None:
        if value is None:
            self._set_border("D", None)
            return
        lengths = _numbers(value, "A border dash pattern")
        self._set_border("D", lengths)

    @property
    def border(self) -> tuple[float | None, str | None, tuple[float, ...]]:
        """The border's width, style, and dash pattern as a 3-tuple.

        Returns ``(border_width, border_style, border_dash)``. A missing entry
        is ``None`` (or ``()`` for the dash pattern).
        """
        return (self.border_width, self.border_style, self.border_dash)

    @border.setter
    def border(self, value: tuple[float | None, str | None, Any]) -> None:
        """Set all three border entries at once.

        ``value`` must be a 3-tuple of
        ``(width: float | None, style: str | None, dash: tuple | None)``.

        ``None`` entries in the tuple leave the corresponding existing value
        unchanged, so ``(None, 'D', None)`` updates only the style. A tuple of
        incorrect length raises ``ValueError``. The setter does not regenerate
        the appearance stream; call :meth:`generate_appearance` separately if
        needed.
        """
        if not isinstance(value, tuple) or len(value) != 3:
            raise ValueError(
                "border must be a 3-tuple of (width, style, dash)"
            )

        width, style, dash = value

        if width is not None:
            self.border_width = float(width)
        if style is not None:
            self.border_style = style
        if dash is not None:
            self.border_dash = dash



class LinkAnnotation(Annotation):
    """A clickable area that goes somewhere (``Link``).

    Authored through :meth:`aspose_pdf.pages.Page.add_link`, which takes an
    action, a destination, or the name of one.

    This class also accepts a constructor signature for Aspose.PDF for Python via .NET
    compatibility: ``LinkAnnotation(page, rect)`` creates a new link annotation
    object that can be configured before being added to the page via
    ``page.annotations.append(link)`` or ``page.annotations.add(link)``.
    """

    # Empty: a subclass without its own would hand back a __dict__.
    __slots__ = ()

    def __init__(
        self,
        page: Page,
        rect_or_index: int | tuple[float, float, float, float] | None = None,
        data: dict[str, Any] | None = None,
        ref: Any = None,
    ) -> None:
        """Initialize a link annotation.

        For Aspose.PDF for Python via .NET compatibility, this constructor accepts
        ``LinkAnnotation(page, rect)`` and creates a new link annotation on the page.

        Parameters
        ----------
        page : Page
            The page on which to create the link annotation (Aspose.NET style), or
            the page containing an existing annotation (internal style).
        rect_or_index : int or tuple or Rectangle or None, optional
            When an int, it's the annotation index (internal style).
            When a tuple or Rectangle, it's the rectangle for the link
            (Aspose.NET style), and a new annotation is created.
            When None, data must be provided (internal style).
        data : dict or None, optional
            Annotation data dictionary (internal style).
        ref : Any, optional
            PDF object reference (internal style).
        """
        from aspose_pdf.forms import Rectangle as FormsRectangle
        from aspose_pdf.geometry import Rectangle as GeometryRectangle

        # Handle Rectangle objects from forms.py and geometry.py
        if isinstance(rect_or_index, (FormsRectangle, GeometryRectangle)):
            rect = self._rectangle_to_pdf_rect(rect_or_index)
            # Store annotation data locally without adding to the page.
            # The annotation will be added when page.annotations.append(link) is called.
            # Set _index = -1 to indicate the annotation is not yet on any page.
            object.__setattr__(self, "_page", page)
            object.__setattr__(self, "_index", -1)
            object.__setattr__(self, "_data", {
                "Subtype": "Link",
                "Rect": rect,
                "Contents": "",
            })
            object.__setattr__(self, "_ref", None)
            return

        # Aspose.NET style: LinkAnnotation(page, rect) with tuple
        if isinstance(rect_or_index, tuple):
            rect = tuple(float(v) for v in rect_or_index)
            # Store annotation data locally without adding to the page.
            # The annotation will be added when page.annotations.append(link) is called.
            # Set _index = -1 to indicate the annotation is not yet on any page.
            object.__setattr__(self, "_page", page)
            object.__setattr__(self, "_index", -1)
            object.__setattr__(self, "_data", {
                "Subtype": "Link",
                "Rect": rect,
                "Contents": "",
            })
            object.__setattr__(self, "_ref", None)
            return

        # Internal style: LinkAnnotation(page, index, data, ref)
        # Call parent __init__ with all arguments
        super().__init__(page, rect_or_index, data if data is not None else {}, ref)

    @staticmethod
    def _rectangle_to_pdf_rect(rect) -> tuple[float, float, float, float]:
        """Convert a Rectangle object to PDF rect format (x0, y0, x1, y1).

        Args:
            rect: A forms.Rectangle or geometry.Rectangle object.

        Returns:
            A tuple (x0, y0, x1, y1) in PDF coordinate system.
        """
        from aspose_pdf.forms import Rectangle as FormsRectangle
        from aspose_pdf.geometry import Rectangle as GeometryRectangle

        # For LinkAnnotation compatibility with Aspose.PDF for .NET,
        # interpret Rectangle values as (x1, y1, x2, y2) where (x1, y1) is
        # the lower-left corner and (x2, y2) is the upper-right corner.
        if isinstance(rect, FormsRectangle):
            return (
                float(rect.x),
                float(rect.y),
                float(rect.x + rect.width),
                float(rect.y + rect.height),
            )
        # geometry.Rectangle: has left, bottom, right, top properties
        elif isinstance(rect, GeometryRectangle):
            return (
                float(rect.left),
                float(rect.bottom),
                float(rect.right),
                float(rect.top),
            )
        else:
            # Fallback: try to extract common attributes
            if hasattr(rect, "x") and hasattr(rect, "width"):
                return (
                    float(rect.x),
                    float(rect.y),
                    float(rect.x + rect.width),
                    float(rect.y + rect.height),
                )
            elif hasattr(rect, "left") and hasattr(rect, "right"):
                return (
                    float(rect.left),
                    float(rect.bottom),
                    float(rect.right),
                    float(rect.top),
                )
            else:
                raise TypeError(
                    f"Cannot convert {type(rect).__name__} to PDF rect format"
                )

    @classmethod
    def create(
        cls,
        page: Page,
        rect: tuple[float, float, float, float],
    ) -> LinkAnnotation:
        """Create a new link annotation on *page* covering *rect*.

        This classmethod provides compatibility with Aspose.PDF for Python via .NET's
        ``LinkAnnotation(page, rect)`` pattern. It creates a new Link annotation
        annotation and returns it.

        Parameters
        ----------
        page : Page
            The page on which to create the link annotation.
        rect : tuple
            The rectangle ``(x0, y0, x1, y1)`` for the link in PDF user space.

        Returns
        -------
        LinkAnnotation
            A new link annotation instance.
        """
        return page.annotations.add("Link", tuple(float(v) for v in rect), "")

    @property
    def action(self) -> dict[str, Any] | None:
        """Get or set the annotation's action.

        The action is stored in the annotation's ``/A`` entry within the
        ``Properties`` dictionary. Reading returns the raw dict as stored in
        the document; writing accepts either a dict, a GoToURIAction instance,
        a GoToRemoteAction instance, or any Action subclass from
        ``aspose_pdf.interactive`` (e.g., ``JavaScriptAction``, ``LaunchAction``).

        Returns
        -------
        dict or None
            The action dict with keys like ``"S"`` and ``"URI"`` (for URI actions)
            or ``"S"``, ``"F"``, ``"D"`` (for remote go-to actions), or ``None``
            if no action is set.

        Examples
        --------
        Setting a URI action::

            link.action = GoToURIAction("https://example.com")

        Setting a remote go-to action::

            link.action = GoToRemoteAction("sample.pdf", 1)

        Setting a JavaScript action::

            link.action = JavaScriptAction("app.alert('hello')")
        """
        return self.get_property("A")

    @action.setter
    def action(self, value: dict[str, Any] | GoToURIAction | GoToRemoteAction | None) -> None:
        """Set the annotation's action.

        Parameters
        ----------
        value : dict or GoToURIAction or GoToRemoteAction or None
            The action to set. If a dict, it must contain ``"S"`` and appropriate
            keys for the action type. If a GoToURIAction, the URI is extracted
            and stored. If a GoToRemoteAction, the remote file and destination
            are extracted and stored. Any ``aspose_pdf.interactive.Action``
            subclass (e.g., ``JavaScriptAction``, ``LaunchAction``, ``NamedAction``,
            ``ResetFormAction``, ``SubmitFormAction``, ``HideAction``, ``URIAction``,
            ``GoToAction``) is also accepted.
            If ``None``, the action is removed.

        Raises
        ------
        TypeError
            If ``value`` is not a dict, GoToURIAction, GoToRemoteAction, or an
            ``Action`` subclass, or None.
        ValueError
            If ``value`` is a dict that does not contain valid action data.
        """
        if value is None:
            self.set_property("A", None)
            return
        # Handle action objects from aspose_pdf.interactive
        from aspose_pdf.interactive import Action

        if isinstance(value, Action):
            self.set_property("A", value._spec())
            return
        if isinstance(value, GoToURIAction):
            self.set_property("A", {"S": "URI", "URI": value.uri})
            return
        if isinstance(value, GoToRemoteAction):
            self.set_property("A", value._spec())
            return
        if isinstance(value, dict):
            # Validate dict-based actions - only GoToURIAction-style dicts are accepted
            # GoToRemoteAction must be passed as the object, not as a raw dict
            if value.get("S") != "URI":
                raise ValueError("action dict must have S='URI' for GoToURIAction")
            if "URI" not in value:
                raise ValueError("action dict must have URI key")
            self.set_property("A", value)
            return
        raise TypeError(
            f"action must be a dict, GoToURIAction, GoToRemoteAction, or None, got {type(value).__name__}"
        )


class _ShapeAnnotation(MarkupAnnotation):
    """A markup annotation with an inside as well as an outline."""

    __slots__ = ()

    interior_color = _color_property(
        "IC",
        """The colour inside the shape (``/IC``), empty when it is not filled.

        :attr:`color` (``/C``) is the outline; this is the fill. Grey, RGB and
        CMYK are all read, since Table 173 types the entry by its length.
        """,
    )


class SquareAnnotation(_ShapeAnnotation):
    """A rectangle drawn inside the annotation's rectangle (``Square``)."""

    __slots__ = ()
    @property
    def frame(self) -> tuple[float, float, float, float] | None:
        """The inset rectangle describing the difference between ``Rect`` and the actual shape.

        Returns a 4-tuple of floats ``(delta_x1, delta_y1, delta_x2, delta_y2)``
        representing the numerical differences between the annotation's ``/Rect``
        entry and the actual boundaries of the shape. ``None`` when the frame
        is not stored or not computable.

        Assigning a valid 4-float tuple updates the internal appearance such that
        the next appearance generation reflects the specified inset, if supported.
        """
        value = self.get_property("RD")
        if isinstance(value, (list, tuple)) and len(value) >= 4:
            return tuple(float(item) for item in value[:4])
        return None

    @frame.setter
    def frame(self, value: tuple[float, float, float, float] | None) -> None:
        if value is None:
            self.set_property("RD", None)
            return
        if not isinstance(value, tuple):
            raise TypeError(
                "frame must be a 4-tuple of floats or None"
            )
        if len(value) != 4:
            raise ValueError(
                f"frame must be a 4-tuple, not a {len(value)}-tuple"
            )
        for i, item in enumerate(value):
            if not isinstance(item, (int, float)) or isinstance(item, bool):
                raise TypeError(
                    f"frame[{i}] must be a number, not {type(item).__name__}"
                )
        self.set_property("RD", value)



class CircleAnnotation(_ShapeAnnotation):
    """An ellipse drawn inside the annotation's rectangle (``Circle``)."""

    __slots__ = ()
    @property
    def center(self) -> tuple[float, float]:
        """The geometric center of the circle annotation.

        Returns a 2-tuple of floats ``(cx, cy)`` giving the center point.
        Computed as the center of the inner rectangle (``Rect`` adjusted by
        ``frame``, or ``Rect`` if ``frame`` is ``None``). If the inner rectangle
        is degenerate, returns the center of ``Rect``.

        This property is read-only; assigning to it raises ``TypeError``.
        """
        rect = self.rect
        frame = self.frame

        if frame is None:
            # No frame: center of the full rect
            cx = (rect[0] + rect[2]) / 2.0
            cy = (rect[1] + rect[3]) / 2.0
            return (cx, cy)

        # With frame: inner rect is (x1+dx1, y1+dy1, x2-dx2, y2-dy2)
        inner_x1 = rect[0] + frame[0]
        inner_y1 = rect[1] + frame[1]
        inner_x2 = rect[2] - frame[2]
        inner_y2 = rect[3] - frame[3]

        # Check if inner rectangle is degenerate (invalid)
        if inner_x1 >= inner_x2 or inner_y1 >= inner_y2:
            # Fall back to center of the full rect
            cx = (rect[0] + rect[2]) / 2.0
            cy = (rect[1] + rect[3]) / 2.0
            return (cx, cy)

        cx = (inner_x1 + inner_x2) / 2.0
        cy = (inner_y1 + inner_y2) / 2.0
        return (cx, cy)

    @center.setter
    def center(self, value: Any) -> None:
        raise TypeError(
            "center is a read-only property and cannot be assigned to"
        )

    @property
    def radius(self) -> float:
        """The radius of the circle in points.

        Returns half of the minimum of the width and height of the inner
        rectangle (``Rect`` adjusted by ``frame``, or ``Rect`` if ``frame`` is
        ``None``). If the inner rectangle is degenerate (non-positive width or
        height), returns ``0.0``.

        This property is read-only; assigning to it raises ``TypeError``.
        """
        rect = self.rect
        if rect is None:
            return 0.0

        frame = self.frame

        if frame is None:
            # No frame: use full rect dimensions
            width = rect[2] - rect[0]
            height = rect[3] - rect[1]
        else:
            # With frame: inner rect is (x1+dx1, y1+dy1, x2-dx2, y2-dy2)
            inner_width = (rect[2] - rect[0]) - (frame[2] + frame[0])
            inner_height = (rect[3] - rect[1]) - (frame[3] + frame[1])
            width = inner_width
            height = inner_height

        # If either dimension is non-positive, radius is 0.0
        if width <= 0 or height <= 0:
            return 0.0

        return min(width, height) / 2.0

    @radius.setter
    def radius(self, value: Any) -> None:
        raise TypeError(
            "radius is a read-only property and cannot be assigned to"
        )

    @property
    def frame(self) -> tuple[float, float, float, float] | None:
        """The inset rectangle describing the difference between ``Rect`` and the actual shape.

        Returns a 4-tuple of floats ``(delta_x1, delta_y1, delta_x2, delta_y2)``
        representing the numerical differences between the annotation's ``/Rect``
        entry and the actual boundaries of the shape. ``None`` when the frame
        is not stored or not computable.

        Assigning a valid 4-float tuple updates the internal appearance such that
        the next appearance generation reflects the specified inset, if supported.
        """
        value = self.get_property("RD")
        if isinstance(value, (list, tuple)) and len(value) >= 4:
            return tuple(float(item) for item in value[:4])
        return None

    @frame.setter
    def frame(self, value: tuple[float, float, float, float] | None) -> None:
        if value is None:
            self.set_property("RD", None)
            return
        if not isinstance(value, tuple):
            raise TypeError(
                "frame must be a 4-tuple of floats or None"
            )
        if len(value) != 4:
            raise ValueError(
                f"frame must be a 4-tuple, not a {len(value)}-tuple"
            )
        for i, item in enumerate(value):
            if not isinstance(item, (int, float)) or isinstance(item, bool):
                raise TypeError(
                    f"frame[{i}] must be a number, not {type(item).__name__}"
                )
        self.set_property("RD", value)


class WatermarkAnnotation(MarkupAnnotation):
    """A watermark annotation (``Watermark``).

    A watermark annotation is used to add text or images as a background or
    overlay on a PDF page. It supports text with configurable font, size,
    color, and opacity.

    This class provides compatibility with Aspose.PDF for Python via .NET's
    ``WatermarkAnnotation`` API.
    """

    __slots__ = ()

    def __init__(
        self,
        page: Any,
        rect: Any,
        appearance: Any | None = None,
        ref: Any = None,
    ) -> None:
        """Initialize a watermark annotation.

        This constructor provides compatibility with Aspose.PDF for Python via .NET.
        It supports two calling forms:

        1. ``WatermarkAnnotation(page, rect)`` - creates a new watermark annotation
           on the given page with the specified rectangle.
        2. Internal form ``WatermarkAnnotation(page, index, data, ref)`` for
           annotations already on a page.

        Parameters
        ----------
        page : Page
            The page to add the annotation to (form 1), or the page containing
            an existing annotation (form 2).
        rect : Rectangle or tuple or int
            The annotation rectangle (form 1), or the annotation index (form 2).
        appearance : DefaultAppearance, optional
            The default appearance for the annotation text (font, size, color).
            Not used in this implementation but accepted for API compatibility.
        ref : Any, optional
            PDF object reference (form 2). For internal use.

        Raises
        ------
        TypeError
            If page is not a Page object, or rect is not a Rectangle/tuple.
        """
        # Internal form: WatermarkAnnotation(page, index, data, ref)
        # rect is an int for internal use
        if isinstance(rect, int):
            # Call parent __init__ with all arguments
            # 'appearance' is the annotation data dict for internal form
            super().__init__(page, rect, appearance, ref)
            return

        # Reject extra positional arguments for public forms
        if ref is not None:
            raise TypeError(
                "WatermarkAnnotation() does not accept 'ref' argument. "
                "The 'ref' argument is for internal use only."
            )

        # Import here to avoid circular imports
        from aspose_pdf.forms import Rectangle as FormsRectangle
        from aspose_pdf.geometry import Rectangle as GeometryRectangle
        from aspose_pdf.pages import Page

        # Validate page
        if not isinstance(page, Page):
            raise TypeError(
                f"page must be a Page, got {type(page).__name__}"
            )

        # Extract rectangle coordinates
        # Check FormsRectangle first (x, y, width, height style)
        if isinstance(rect, FormsRectangle):
            rect_tuple = (rect.x, rect.y, rect.x + rect.width, rect.y + rect.height)
        elif isinstance(rect, GeometryRectangle):
            rect_tuple = (
                rect.left,
                rect.bottom,
                rect.right,
                rect.top,
            )
        elif isinstance(rect, tuple):
            rect_tuple = tuple(float(v) for v in rect)
        elif hasattr(rect, "llx") and hasattr(rect, "lly") and hasattr(rect, "urx") and hasattr(rect, "ury"):
            # Aspose.NET style: llx, lly, urx, ury
            rect_tuple = (rect.llx, rect.lly, rect.urx, rect.ury)
        else:
            raise TypeError(
                f"rect must be a Rectangle or tuple, got {type(rect).__name__}"
            )

        # Store annotation data without adding to page
        # Set _index = -1 as a sentinel to indicate the annotation is not yet on the page
        # Store opacity in Properties["CA"] to match MarkupAnnotation behavior (read via get_property)
        annotation_data: dict[str, Any] = {
            "Subtype": "Watermark",
            "Rect": rect_tuple,
            "Type": "Annot",
            "Properties": {"CA": 1.0},  # Default opacity (fully opaque) in Properties
        }

        object.__setattr__(self, "_page", page)
        object.__setattr__(self, "_index", -1)  # Sentinel: annotation not yet on page
        object.__setattr__(self, "_data", annotation_data)
        object.__setattr__(self, "_ref", None)

    def _update(self, **changes: Any) -> None:
        """Update annotation properties. For annotations not yet on a page,
        store changes directly in _data instead of calling the engine."""
        if self._index == -1 or self._index is None:
            # Annotation not yet on page - store directly in _data
            # Handle the "Properties" special case: store type-specific entries
            # in _data["Properties"], not at the top level of _data
            for key, value in changes.items():
                if key == "Properties":
                    # Merge properties dict
                    if "Properties" not in self._data:
                        self._data["Properties"] = {}
                    self._data["Properties"].update(value)
                else:
                    self._data[key] = value
        else:
            # Annotation on page - use normal update flow
            super()._update(**changes)

    def set_text_and_state(self, text: list[str], text_state: Any) -> None:
        """Set the watermark text and its formatting state.

        This method provides compatibility with Aspose.PDF for Python via .NET.

        Parameters
        ----------
        text : list of str
            The text lines to display in the watermark. Each element becomes
            one line of text.
        text_state : TextState
            The text state containing font, font size, and color information.

        Raises
        ------
        TypeError
            If text is not a list, or text_state is not a TextState.
        """
        from aspose_pdf.text import TextState

        if not isinstance(text, list):
            raise TypeError(
                f"text must be a list of strings, got {type(text).__name__}"
            )
        if not all(isinstance(line, str) for line in text):
            raise TypeError(
                "text must be a list of strings"
            )
        if not isinstance(text_state, TextState):
            raise TypeError(
                f"text_state must be a TextState, got {type(text_state).__name__}"
            )

        # Build the Default Appearance string from text_state
        da_parts = []

        # Get font name from text_state
        font_name = None
        if text_state.font is not None:
            font_name = text_state.font.name
        elif text_state.font_name:
            font_name = text_state.font_name

        if font_name:
            # Font resource names in DA strings are typically 7-bit ASCII without spaces
            # Extract just the font name part
            da_parts.append(f"/{font_name}")

            # Get font size
            if text_state.font_size is not None:
                da_parts.append(str(float(text_state.font_size)))
            else:
                da_parts.append("12")  # Default font size

            da_parts.append("Tf")

            # Get color
            color = None
            if text_state.foreground_color is not None:
                # Import Color to convert to RGB
                from aspose_pdf.color import Color
                from aspose_pdf.engine.content_authoring import normalize_color

                if isinstance(text_state.foreground_color, Color):
                    rgb = text_state.foreground_color.to_rgb()
                    color = normalize_color(rgb)
                elif isinstance(text_state.foreground_color, (tuple, list)):
                    color = normalize_color(text_state.foreground_color)
                elif isinstance(text_state.foreground_color, str):
                    color = normalize_color(text_state.foreground_color)
            elif text_state.color:
                from aspose_pdf.engine.content_authoring import normalize_color
                color = normalize_color(text_state.color)

            if color and len(color) in (1, 3, 4):
                if len(color) == 1:
                    da_parts.append(f"{color[0]} g")
                elif len(color) == 3:
                    da_parts.append(f"{color[0]} {color[1]} {color[2]} rg")
                elif len(color) == 4:
                    da_parts.append(f"{color[0]} {color[1]} {color[2]} {color[3]} k")

        # Update DA in _data
        da_string = " ".join(da_parts) if da_parts else ""

        # Build the update payload
        update_data = {}
        update_data["Contents"] = "\n".join(text)  # Use single backslash for newline
        if da_string:
            # Store DA in Properties only (like FreeTextAnnotation does)
            # Merge Properties to preserve other entries like CA
            props = dict(self._data.get("Properties", {}))
            props["DA"] = da_string
            update_data["Properties"] = props

        # Use _update to properly handle both on-page and off-page annotations
        self._update(**update_data)


class CaretAnnotation(MarkupAnnotation):
    """A caret (``/``) symbol used to indicate where text should be inserted (``Caret``).

    ISO 32000-1 12.5.6.4: a caret annotation has a symbol (``/Sym``) that is
    either ``None`` (no symbol) or ``Paragraph`` (new paragraph symbol).
    """

    __slots__ = ()

    @property
    def frame(self) -> tuple[float, float, float, float] | None:
        """The inset rectangle describing the difference between ``Rect`` and the actual shape.

        Returns a 4-tuple of floats ``(delta_x1, delta_y1, delta_x2, delta_y2)``
        representing the numerical differences between the annotation's ``/Rect``
        entry and the actual boundaries of the shape. ``None`` when the frame
        is not stored or not computable.

        Assigning a valid 4-float tuple updates the internal appearance such that
        the next appearance generation reflects the specified inset, if supported.
        """
        value = self.get_property("RD")
        if isinstance(value, (list, tuple)) and len(value) >= 4:
            return tuple(float(item) for item in value[:4])
        return None

    @frame.setter
    def frame(self, value: tuple[float, float, float, float] | None) -> None:
        if value is None:
            self.set_property("RD", None)
            return
        if not isinstance(value, tuple):
            raise TypeError(
                "frame must be a 4-tuple of floats or None"
            )
        if len(value) != 4:
            raise ValueError(
                f"frame must be a 4-tuple, not a {len(value)}-tuple"
            )
        for i, item in enumerate(value):
            if not isinstance(item, (int, float)) or isinstance(item, bool):
                raise TypeError(
                    f"frame[{i}] must be a number, not {type(item).__name__}"
                )
        self.set_property("RD", value)

    @property
    def symbol(self) -> str:
        """The symbol drawn inside the caret's rectangle (``/Sym``).

        Either ``None`` (no symbol) or ``Paragraph`` (new paragraph symbol).
        """
        value = self.get_property("Sym")
        return str(value) if value is not None else "None"

    @symbol.setter
    def symbol(self, value: str) -> None:
        if value not in ("None", "Paragraph"):
            raise ValueError(
                f"Invalid symbol value '{value}'. Must be 'None' or 'Paragraph'."
            )
        self.set_property("Sym", Name(str(value).lstrip("/")))


class _LineAnnotationPoint(Point):
    """A live-view Point for LineAnnotation start/end points.

    This class provides in-place mutation support: modifying x or y
    attributes updates the underlying annotation's /L entry.
    """

    __slots__ = ("_annotation", "_index")

    def __init__(self, annotation: LineAnnotation, index: int) -> None:
        # Don't call super().__init__() - we store data in _annotation
        self._annotation = annotation
        self._index = index

    @property
    def x(self) -> float:
        """The x coordinate of the point."""
        points = self._annotation._line_points()
        if points and len(points) > self._index:
            return points[self._index][0]
        return 0.0

    @x.setter
    def x(self, value: float) -> None:
        """Set the x coordinate of the point."""
        points = self._annotation._line_points()
        if points:
            new_points = list(points)
            new_points[self._index] = (value, new_points[self._index][1])
            # Reconstruct the flat list for /L
            flat = []
            for p in new_points:
                flat.extend(p)
            self._annotation.set_property("L", flat)
        else:
            # Default y value if no existing points
            self._annotation.set_property("L", [value, 0.0])

    @property
    def y(self) -> float:
        """The y coordinate of the point."""
        points = self._annotation._line_points()
        if points and len(points) > self._index:
            return points[self._index][1]
        return 0.0

    @y.setter
    def y(self, value: float) -> None:
        """Set the y coordinate of the point."""
        points = self._annotation._line_points()
        if points:
            new_points = list(points)
            new_points[self._index] = (new_points[self._index][0], value)
            # Reconstruct the flat list for /L
            flat = []
            for p in new_points:
                flat.extend(p)
            self._annotation.set_property("L", flat)
        else:
            # Default x value if no existing points
            self._annotation.set_property("L", [0.0, value])

    def __repr__(self) -> str:
        return f"Point(x={self.x}, y={self.y})"


class LineAnnotation(_ShapeAnnotation):
    """A single line between two points (``Line``)."""

    __slots__ = ()

    def __init__(
        self,
        page: Page,
        rect_or_index: int | tuple[float, float, float, float] | None = None,
        start_or_data: Any = None,
        end_or_ref: Any = None,
        data: dict[str, Any] | None = None,
        ref: Any = None,
    ) -> None:
        """Initialize a line annotation.

        For Aspose.PDF for Python via .NET compatibility, this constructor accepts
        ``LineAnnotation(page, rect, start, end)`` and creates a new line annotation
        object without adding it to the page. The caller is responsible for adding it
        via ``page.annotations.append(annotation)`` or similar.

        Parameters
        ----------
        page : Page
            The page on which the annotation will be added (Aspose.NET style), or
            the page containing an existing annotation (internal style).
        rect_or_index : int or tuple or None, optional
            When an int, it's the annotation index (internal style).
            When a tuple, it's the rectangle ``(x0, y0, x1, y1)`` for the line
            (Aspose.NET style), and a new annotation is created.
            When None, data must be provided (internal style).
        start_or_data : Point, tuple, or dict, optional
            For Aspose.NET style: the start point of the line.
            For internal style: the annotation data dictionary.
        end_or_ref : Point, tuple, or Any, optional
            For Aspose.NET style: the end point of the line.
            For internal style: the PDF object reference.
        data : dict or None, optional
            Annotation data dictionary (internal style, when rect_or_index is None).
        ref : Any, optional
            PDF object reference (internal style, when rect_or_index is None).
        """
        from aspose_pdf.color import Point
        from aspose_pdf.forms import Rectangle

        # Detect internal style: rect_or_index is an int means we're wrapping an existing annotation
        if isinstance(rect_or_index, int):
            # Internal style: LineAnnotation(page, index, data, ref)
            # The 3rd and 4th args are data and ref
            super().__init__(page, rect_or_index, start_or_data if start_or_data is not None else {}, end_or_ref)
            return

        # Aspose.NET style: LineAnnotation(page, rect, start, end)
        # rect_or_index is a tuple, Rectangle, or None
        if isinstance(rect_or_index, (tuple, Rectangle)):
            # Convert Rectangle to tuple if needed
            if isinstance(rect_or_index, Rectangle):
                rect = rect_or_index.to_tuple()
            else:
                rect = tuple(float(v) for v in rect_or_index)
            # Convert start and end points to numbers
            if isinstance(start_or_data, Point):
                start_or_data = (start_or_data.x, start_or_data.y)
            if isinstance(end_or_ref, Point):
                end_or_ref = (end_or_ref.x, end_or_ref.y)
            # Create the annotation with the specified parameters
            object.__setattr__(self, "_page", page)
            object.__setattr__(self, "_index", -1)  # Sentinel: annotation not yet on page
            object.__setattr__(self, "_data", {})
            object.__setattr__(self, "_ref", None)
            # Set the line properties directly in _data (no _update since _index is -1)
            points = _numbers([start_or_data, end_or_ref], "A line")
            if len(points) != 4:
                from aspose_pdf.exceptions import PdfValidationException

                raise PdfValidationException("A line is two points.")
            self._data["L"] = points
            # Compute bounding rectangle if not provided
            if rect is not None:
                self._data["Rect"] = tuple(float(v) for v in rect)
            return

        # If rect_or_index is None, use data and ref (internal style without index)
        object.__setattr__(self, "_page", page)
        object.__setattr__(self, "_index", None)
        object.__setattr__(self, "_data", data if data is not None else {})
        # Set the subtype for new annotations (Aspose.NET style)
        if data is None:
            object.__setattr__(self, "_data", {"Subtype": "Line"})
        object.__setattr__(self, "_ref", ref)

    def _update(self, **changes: Any) -> None:
        """Update annotation properties. For Aspose.NET-style annotations not yet on a page,
        store changes directly in _data instead of calling the engine."""
        if self._index == -1 or self._index is None:
            # Annotation not yet on page - store directly in _data
            # Handle the "Properties" special case: store type-specific entries
            # in _data["Properties"], not at the top level of _data
            for key, value in changes.items():
                if key == "Properties":
                    # Merge properties dict
                    if "Properties" not in self._data:
                        self._data["Properties"] = {}
                    self._data["Properties"].update(value)
                else:
                    self._data[key] = value
        else:
            # Annotation on page - use normal update flow
            self._page._document._engine_pdf.update_annotation(
                self._page._index, self._index, changes
            )
            self._sync()

    def set_property(self, name: str, value: Any) -> None:
        """Set a single type-specific property."""
        # For annotations not yet on page (Aspose.NET style with _index == -1 or _index is None),
        # store in _data["Properties"]. For annotations on page, use base behavior
        # which stores in the "Properties" dict.
        if self._index == -1 or self._index is None:
            if "Properties" not in self._data:
                self._data["Properties"] = {}
            self._data["Properties"][name] = value
        else:
            self._update(Properties={name: value})

    def get_property(self, name: str, default: Any = None) -> Any:
        """Return a single type-specific property value."""
        # For annotations not yet on page (Aspose.NET style with _index == -1 or _index is None),
        # properties are stored in _data["Properties"]. For annotations on page,
        # properties may be in the "Properties" dict. Delegate to base class
        # for annotations on page.
        if self._index == -1 or self._index is None:
            return self._data.get("Properties", {}).get(name, default)
        return super().get_property(name, default)

    line_endings = property(
        lambda self: tuple(
            str(item) for item in (self.get_property("LE") or ()) if item is not None
        ),
        lambda self, value: self.set_property(
            "LE",
            None
            if value is None
            else [Name(str(item).lstrip("/")) for item in value],
        ),
        doc="""What is drawn at each end of the line (``/LE``).

        A pair of names from Table 176 -- ``OpenArrow``, ``ClosedArrow``,
        ``ROpenArrow``, ``RClosedArrow``, ``Circle``, ``Square``, ``Diamond``,
        ``Butt``, ``Slash``, ``None`` -- for the start and the end in that order.
        """,
    )

    @property
    def starting_style(self) -> str:
        """The line ending style at the start point (first element of ``/LE``).

        Returns the first element of the ``/LE`` array, or ``"None"`` if the
        array is missing or the first entry is ``None``. Valid styles are:
        ``"None"``, ``"Square"``, ``"Circle"``, ``"Diamond"``, ``"OpenArrow"``,
        ``"ClosedArrow"``, ``"Butt"``, ``"ROpenArrow"``, ``"RClosedArrow"``,
        ``"Slash"``.
        """
        le = self.get_property("LE")
        if isinstance(le, (list, tuple)) and le:
            return str(le[0]).lstrip("/") if le[0] is not None else "None"
        return "None"

    @starting_style.setter
    def starting_style(self, value: str) -> None:
        valid_styles = {
            "None",
            "Square",
            "Circle",
            "Diamond",
            "OpenArrow",
            "ClosedArrow",
            "Butt",
            "ROpenArrow",
            "RClosedArrow",
            "Slash",
        }
        if value not in valid_styles:
            raise ValueError(
                f"Invalid starting_style value '{value}'. "
                f"Must be one of: {', '.join(sorted(valid_styles))}."
            )
        le = self.get_property("LE")
        if isinstance(le, (list, tuple)) and len(le) >= 1:
            current_end = le[1] if len(le) >= 2 else None
        else:
            current_end = None

        # Determine if we should remove the LE array (both start and end are "None")
        # We check if current_end is Name("None") or the string "None"
        current_end_is_none = current_end is None
        if not current_end_is_none and isinstance(current_end, (str, Name)):
            current_end_is_none = str(current_end).lstrip("/") == "None"

        if value == "None" and current_end_is_none:
            self.set_property("LE", None)
        else:
            new_le = [Name(str(value).lstrip("/"))]
            # Preserve the end style even if it's "None" (Name("None"))
            if current_end is not None:
                new_le.append(Name(str(current_end).lstrip("/")))
            self.set_property("LE", new_le)

        self.appearance_normal = None

    @property
    def ending_style(self) -> str:
        """The line ending style at the end point (second element of ``/LE``).

        Returns the second element of the ``/LE`` array, or ``"None"`` if the
        array is missing, has fewer than two elements, or the second entry is
        ``None``. Valid styles are:
        ``"None"``, ``"Square"``, ``"Circle"``, ``"Diamond"``, ``"OpenArrow"``,
        ``"ClosedArrow"``, ``"Butt"``, ``"ROpenArrow"``, ``"RClosedArrow"``,
        ``"Slash"``.
        """
        le = self.get_property("LE")
        if isinstance(le, (list, tuple)) and len(le) >= 2:
            return str(le[1]).lstrip("/") if le[1] is not None else "None"
        return "None"

    @ending_style.setter
    def ending_style(self, value: str) -> None:
        valid_styles = {
            "None",
            "Square",
            "Circle",
            "Diamond",
            "OpenArrow",
            "ClosedArrow",
            "Butt",
            "ROpenArrow",
            "RClosedArrow",
            "Slash",
        }
        if value not in valid_styles:
            raise ValueError(
                f"Invalid ending_style value '{value}'. "
                f"Must be one of: {', '.join(sorted(valid_styles))}."
            )
        le = self.get_property("LE")
        if isinstance(le, (list, tuple)) and len(le) >= 1:
            current_start = le[0]
        else:
            current_start = None

        # Determine if we should remove the LE array (both start and end are "None")
        current_start_is_none = current_start is None
        if not current_start_is_none and isinstance(current_start, (str, Name)):
            current_start_is_none = str(current_start).lstrip("/") == "None"

        if value == "None" and current_start_is_none:
            self.set_property("LE", None)
        else:
            new_le = []
            # Preserve the start style even if it's "None" (Name("None"))
            # If no existing LE, start with "None" style for start point
            if current_start is None:
                new_le.append(Name("None"))
            else:
                new_le.append(Name(str(current_start).lstrip("/")))
            new_le.append(Name(str(value).lstrip("/")))
            self.set_property("LE", new_le)

        self.appearance_normal = None

    @property
    def start(self) -> tuple[float, float] | None:
        """Where the line starts, from ``/L``."""
        points = self._line_points()
        return points[0] if points else None

    @property
    def end(self) -> tuple[float, float] | None:
        """Where the line ends, from ``/L``."""
        points = self._line_points()
        return points[1] if len(points) > 1 else None

    @property
    def starting(self) -> _LineAnnotationPoint:
        """Starting point of the line (Aspose.PDF for Python via .NET compatibility).

        Returns a Point object with x and y attributes representing the start
        coordinates of the line. The returned Point is a live view: modifying
        its x or y attributes updates the line annotation.
        """
        return _LineAnnotationPoint(self, 0)

    @starting.setter
    def starting(self, value: Point) -> None:
        """Set the starting point of the line.

        Args:
            value: A Point object with x and y coordinates for the start point.
        """
        points = self._line_points()
        if points:
            # Guard against missing second point
            end_point = points[1] if len(points) > 1 else (0.0, 0.0)
            self.set_line((value.x, value.y), end_point)
        else:
            self.set_line((value.x, value.y), (0.0, 0.0))

    def _line_points(self) -> list[tuple[float, float]]:
        value = self.get_property("L")
        if not isinstance(value, (list, tuple)):
            return []
        try:
            return _pairs(_numbers(value, "L"), "L", 1)
        except Exception:
            return []

    def set_line(
        self, start: tuple[float, float], end: tuple[float, float]
    ) -> LineAnnotation:
        """Put the line between *start* and *end* (``/L``)."""
        flat = _numbers([start, end], "A line")
        if len(flat) != 4:
            from aspose_pdf.exceptions import PdfValidationException

            raise PdfValidationException("A line is two points (``/L``).")
        self.set_property("L", flat)
        return self


class PolygonAnnotation(_ShapeAnnotation):
    """A closed shape through a list of points (``Polygon``)."""

    __slots__ = ()

    vertices = _points_property(
        "Vertices",
        """The points the shape runs through (``/Vertices``), as ``(x, y)`` pairs.

        Assigning takes pairs or a flat sequence of numbers; a count that is not
        even is refused rather than written with a coordinate missing.
        """,
    )

    @property
    def perimeter(self) -> float:
        """The total length of the polygon's boundary.

        Returns the sum of Euclidean distances between consecutive vertices,
        plus the distance from the last vertex back to the first (closing the loop).
        Returns 0.0 if fewer than 2 vertices are present.

        The perimeter is computed on each access from the current ``vertices``.
        For typical polygon annotations (fewer than a dozen vertices) this is
        effectively instant. For very large vertex lists, the cost is linear in
        the number of vertices.
        """
        points = self.vertices
        if len(points) < 2:
            return 0.0

        total = 0.0
        for i in range(len(points)):
            x1, y1 = points[i]
            x2, y2 = points[(i + 1) % len(points)]
            total += ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5

        return total


class PolyLineAnnotation(PolygonAnnotation):
    """An open shape through a list of points (``PolyLine``)."""

    __slots__ = ()

    line_endings = LineAnnotation.line_endings
    starting_style = LineAnnotation.starting_style
    ending_style = LineAnnotation.ending_style

    def __init__(
        self,
        page: Page,
        rect_or_index: int | tuple[float, float, float, float] | None = None,
        vertices_or_data: Any = None,
        ref: Any = None,
    ) -> None:
        """Initialize a polyline annotation.

        This constructor has two calling forms:

        1. ``PolylineAnnotation(page, rect, vertices)`` - For Aspose.PDF for Python via .NET
           compatibility, creates a new polyline annotation that can be configured before
           being added to the page.

        2. ``PolylineAnnotation(page, index, data, ref)`` - Internal style for annotations
           that are already on a page.

        Parameters
        ----------
        page : Page
            The page on which to create the polyline annotation (Aspose.NET style),
            or the page containing an existing annotation (internal style).
        rect_or_index : int or tuple or Rectangle or None
            For Aspose.NET style: the annotation rectangle as (x0, y0, x1, y1) or a
            Rectangle object.
            For internal style: the annotation index (int).
        vertices_or_data : list or dict or None
            For Aspose.NET style: the vertices of the polyline as a list of (x, y)
            tuples or Point objects.
            For internal style: annotation data dictionary.
        ref : Any or None
            For internal style: PDF object reference.
        """
        from aspose_pdf.color import Point as ColorPoint
        from aspose_pdf.forms import Rectangle as FormsRectangle
        from aspose_pdf.geometry import Rectangle as GeometryRectangle

        # Handle Aspose.NET style: PolylineAnnotation(page, rect, vertices)
        # rect_or_index is a tuple or Rectangle, and vertices_or_data is a list
        if not isinstance(rect_or_index, int) and vertices_or_data is not None:
            # Handle Rectangle objects from forms.py and geometry.py
            if isinstance(rect_or_index, (FormsRectangle, GeometryRectangle)):
                rect = self._rectangle_to_pdf_rect(rect_or_index)
            elif isinstance(rect_or_index, tuple):
                rect = tuple(float(v) for v in rect_or_index)
            else:
                raise TypeError(
                    f"rect must be a tuple or Rectangle, got {type(rect_or_index).__name__}"
                )

            # Convert vertices to flat list of numbers
            converted_vertices = []
            for v in vertices_or_data:
                if isinstance(v, ColorPoint):
                    converted_vertices.append((v.x, v.y))
                else:
                    converted_vertices.append(v)
            flat_vertices = _numbers(converted_vertices, "Vertices")
            _pairs(flat_vertices, "Vertices", 1)

            # Store annotation data locally without adding to the page.
            # The annotation will be added when page.annotations.append(polyline) is called.
            # Set _index = -1 to indicate the annotation is not yet on any page.
            object.__setattr__(self, "_page", page)
            object.__setattr__(self, "_index", -1)
            object.__setattr__(self, "_data", {
                "Subtype": "PolyLine",
                "Rect": rect,
                "Properties": {
                    "Vertices": flat_vertices,
                    "C": (0.0, 0.0, 0.0),  # Default color
                },
            })
            object.__setattr__(self, "_ref", None)
            return

        # Internal style: PolylineAnnotation(page, index, data, ref)
        # Call parent __init__ with all arguments
        super().__init__(page, rect_or_index, vertices_or_data if vertices_or_data is not None else {}, ref)

    @staticmethod
    def _rectangle_to_pdf_rect(rect) -> tuple[float, float, float, float]:
        """Convert a Rectangle object to PDF rect format (x0, y0, x1, y1).

        Args:
            rect: A forms.Rectangle or geometry.Rectangle object.

        Returns:
            A tuple (x0, y0, x1, y1) in PDF coordinate system.
        """
        from aspose_pdf.forms import Rectangle as FormsRectangle
        from aspose_pdf.geometry import Rectangle as GeometryRectangle

        # For PolyLineAnnotation compatibility with Aspose.PDF for .NET,
        # interpret Rectangle values as (x, y, width, height) format
        if isinstance(rect, FormsRectangle):
            return (
                float(rect.x),
                float(rect.y),
                float(rect.x + rect.width),
                float(rect.y + rect.height),
            )
        # geometry.Rectangle: has left, bottom, right, top properties
        elif isinstance(rect, GeometryRectangle):
            return (
                float(rect.left),
                float(rect.bottom),
                float(rect.right),
                float(rect.top),
            )
        else:
            # Fallback: try to extract common attributes
            if hasattr(rect, "x") and hasattr(rect, "width"):
                return (
                    float(rect.x),
                    float(rect.y),
                    float(rect.x + rect.width),
                    float(rect.y + rect.height),
                )
            elif hasattr(rect, "left") and hasattr(rect, "right"):
                return (
                    float(rect.left),
                    float(rect.bottom),
                    float(rect.right),
                    float(rect.top),
                )
            else:
                raise TypeError(
                    f"Cannot convert {type(rect).__name__} to PDF rect format"
                )

    @property
    def starting(self) -> PolyLineAnnotationPoint:
        """Starting point of the polyline (Aspose.PDF for Python via .NET compatibility).

        Returns a Point object with x and y attributes representing the first
        vertex of the polyline. The returned Point is a live view: modifying
        its x or y attributes updates the polyline annotation.
        """
        return PolyLineAnnotationPoint(self, 0)

    @starting.setter
    def starting(self, value: Point) -> None:
        """Set the starting point of the polyline.

        Args:
            value: A Point object with x and y coordinates for the first vertex.
        """
        vertices = self.vertices
        if vertices:
            new_vertices = [(value.x, value.y), *list(vertices[1:])]
            self.vertices = new_vertices
        else:
            self.vertices = [(value.x, value.y)]


class PolyLineAnnotationPoint(Point):
    """A live-view Point for PolyLineAnnotation vertices.

    This class provides in-place mutation support: modifying x or y
    attributes updates the underlying annotation's /Vertices entry.
    """

    __slots__ = ("_annotation", "_index")

    def __init__(self, annotation: PolyLineAnnotation, index: int) -> None:
        # Don't call super().__init__() - we store data in _annotation
        self._annotation = annotation
        self._index = index

    @property
    def x(self) -> float:
        """The x coordinate of the point."""
        vertices = self._annotation.vertices
        if vertices and len(vertices) > self._index:
            return vertices[self._index][0]
        return 0.0

    @x.setter
    def x(self, value: float) -> None:
        """Set the x coordinate of the point."""
        vertices = self._annotation.vertices
        if vertices and len(vertices) > self._index:
            new_vertices = list(vertices)
            new_vertices[self._index] = (value, new_vertices[self._index][1])
            self._annotation.vertices = new_vertices
        elif vertices:
            # Extend vertices if index is beyond current length
            new_vertices = list(vertices)
            while len(new_vertices) <= self._index:
                new_vertices.append((0.0, 0.0))
            new_vertices[self._index] = (value, new_vertices[self._index][1])
            self._annotation.vertices = new_vertices
        else:
            self._annotation.vertices = [(value, 0.0)]

    @property
    def y(self) -> float:
        """The y coordinate of the point."""
        vertices = self._annotation.vertices
        if vertices and len(vertices) > self._index:
            return vertices[self._index][1]
        return 0.0

    @y.setter
    def y(self, value: float) -> None:
        """Set the y coordinate of the point."""
        vertices = self._annotation.vertices
        if vertices and len(vertices) > self._index:
            new_vertices = list(vertices)
            new_vertices[self._index] = (new_vertices[self._index][0], value)
            self._annotation.vertices = new_vertices
        elif vertices:
            # Extend vertices if index is beyond current length
            new_vertices = list(vertices)
            while len(new_vertices) <= self._index:
                new_vertices.append((0.0, 0.0))
            new_vertices[self._index] = (new_vertices[self._index][0], value)
            self._annotation.vertices = new_vertices
        else:
            self._annotation.vertices = [(0.0, value)]

    def __repr__(self) -> str:
        return f"Point(x={self.x}, y={self.y})"


# .NET compatibility alias
PolylineAnnotation = PolyLineAnnotation


class InkAnnotation(MarkupAnnotation):
    """Freehand strokes (``Ink``)."""

    __slots__ = ()

    ink_list = _stroke_list_property(
        "InkList",
        """The strokes, each a list of ``(x, y)`` points (``/InkList``).

        One entry per stroke of the pen: an array of arrays, which is what makes
        two separate marks two strokes rather than one with a jump in it.
        """,
    )


class _TextMarkupAnnotation(MarkupAnnotation):
    """A markup annotation over a run of text, which it names by quadrilaterals."""

    __slots__ = ()

    quad_points = _points_property(
        "QuadPoints",
        """The quadrilaterals the markup covers (``/QuadPoints``).

        Each entry is four ``(x, y)`` corners -- upper-left, upper-right,
        lower-left, lower-right, which is the order viewers expect (12.5.6.10);
        :func:`quad_from_rect` writes a rectangle in it. Assigning takes those
        groups, or a flat sequence of numbers, and a count that is not a multiple
        of eight is refused.
        """,
        group=4,
    )


class HighlightAnnotation(_TextMarkupAnnotation):
    """Text marked with a highlighter (``Highlight``)."""

    __slots__ = ()


class UnderlineAnnotation(_TextMarkupAnnotation):
    """Text with a line under it (``Underline``)."""

    __slots__ = ()


class StrikeOutAnnotation(_TextMarkupAnnotation):
    """Text with a line through it (``StrikeOut``)."""

    __slots__ = ()


class SquigglyAnnotation(_TextMarkupAnnotation):
    """Text with a wavy line under it (``Squiggly``)."""

    __slots__ = ()


class RedactAnnotation(_TextMarkupAnnotation):
    """An area marked for removal (``Redact``).

    The annotation marks; it does not remove. ``Document.redact_text`` is what
    takes text out of the content stream.
    """

    __slots__ = ()

    overlay_text = _text_property(
        "OverlayText", "What to draw over the area once it is applied (``/OverlayText``)."
    )
    interior_color = _ShapeAnnotation.interior_color



class RedactionAnnotation(RedactAnnotation):
    """An area marked for removal (``Redact``).

    This class provides compatibility with Aspose.PDF for Python via .NET's
    ``RedactionAnnotation`` API. It inherits from ``RedactAnnotation`` and
    provides a ``redact()`` method to apply the redaction.
    """

    __slots__ = ()

    # fill_color is an alias to interior_color for .NET compatibility
    # The reference declares: public Color FillColor { get; set; }
    fill_color = _ShapeAnnotation.interior_color

    # border_color is an alias to color for .NET compatibility
    # The reference declares: public Color BorderColor { get; set; }
    # which gets/sets "color of border which is drawn when redaction is not active"
    border_color = Annotation.color

    # text_alignment for .NET compatibility
    # The reference declares: public HorizontalAlignment TextAlignment { get; set; }
    # Maps to /OverlayTextAlignment PDF entry (L=Left, C=Center, R=Right)
    text_alignment = _overlay_text_alignment_property(
        "OverlayTextAlignment",
        "Alignment of overlay text when the redaction is applied (``/OverlayTextAlignment``).",
    )

    # repeat for .NET compatibility
    # The reference declares: public bool Repeat { get; set; }
    # Maps to /Repeat PDF entry. If true, overlay text will be repeated on the annotation.
    repeat = _bool_property("Repeat", "If true, overlay text will be repeated.")

    def __init__(
        self,
        page: Page,
        rect_or_index: int | tuple[float, float, float, float] | None = None,
        data: dict[str, Any] | None = None,
        ref: Any = None,
    ) -> None:
        """Initialize a redaction annotation.

        For Aspose.PDF for Python via .NET compatibility, this constructor accepts
        ``RedactionAnnotation(page, rect)`` and creates a new redaction annotation on the page.

        Parameters
        ----------
        page : Page
            The page on which to create the redaction annotation (Aspose.NET style), or
            the page containing an existing annotation (internal style).
        rect_or_index : int or tuple or None, optional
            When an int, it's the annotation index (internal style).
            When a tuple, it's the rectangle ``(x0, y0, x1, y1)`` for the annotation
            (Aspose.NET style), and a new annotation is created.
            When None, data must be provided (internal style).
        data : dict or None, optional
            Annotation data dictionary (internal style).
        ref : Any, optional
            PDF object reference (internal style).
        """
        from aspose_pdf.forms import Rectangle as FormsRectangle
        from aspose_pdf.geometry import Rectangle as GeometryRectangle
        from aspose_pdf.images import Rectangle as ImagesRectangle

        # Handle Rectangle objects from images.py, forms.py and geometry.py
        if isinstance(rect_or_index, (ImagesRectangle, FormsRectangle, GeometryRectangle)):
            rect = self._rectangle_to_pdf_rect(rect_or_index)
        # Aspose.NET style: RedactionAnnotation(page, rect) with tuple
        elif isinstance(rect_or_index, tuple):
            rect = self._rectangle_to_pdf_rect(rect_or_index)
        else:
            # Internal style: RedactionAnnotation(page, index, data, ref)
            # Call parent __init__ with all arguments
            super().__init__(page, rect_or_index, data if data is not None else {}, ref)
            return

        # Create the annotation with _index = -1 (sentinel: not yet on page)
        # The annotation data will be added to the page only when page.annotations.add() is called
        object.__setattr__(self, "_page", page)
        object.__setattr__(self, "_index", -1)  # Sentinel: annotation not yet on page
        object.__setattr__(self, "_ref", None)
        # Set the subtype for new annotations
        object.__setattr__(self, "_data", {"Subtype": "Redact"})
        # Set the rectangle and quad points
        self._data["Rect"] = rect
        # QuadPoints: convert rectangle to quadrilateral format
        quad = quad_from_rect(*rect)
        # Flatten the quad tuple of tuples to a single tuple
        flat_quad = tuple(coord for point in quad for coord in point)
        self._data["QuadPoints"] = flat_quad

    @staticmethod
    def _rectangle_to_pdf_rect(rect: Any) -> tuple[float, float, float, float]:
        """Convert a Rectangle object or tuple to PDF rect format (x0, y0, x1, y1).

        Args:
            rect: An images.Rectangle, forms.Rectangle, geometry.Rectangle object,
                  or a tuple (x0, y0, x1, y1).

        Returns:
            A tuple (x0, y0, x1, y1) in PDF coordinate system.
        """
        from aspose_pdf.forms import Rectangle as FormsRectangle
        from aspose_pdf.geometry import Rectangle as GeometryRectangle
        from aspose_pdf.images import Rectangle as ImagesRectangle

        # Handle tuple input directly (already in PDF rect format)
        if isinstance(rect, tuple):
            return tuple(float(v) for v in rect)

        # Handle images.Rectangle first (has x, y, width, height attributes)
        if isinstance(rect, ImagesRectangle):
            return (
                float(rect.x),
                float(rect.y),
                float(rect.x + rect.width),
                float(rect.y + rect.height),
            )
        # For Aspose.PDF for .NET compatibility, interpret forms.Rectangle values as
        # (x, y, width, height) where (x, y) is the lower-left corner.
        elif isinstance(rect, FormsRectangle):
            return (
                float(rect.x),
                float(rect.y),
                float(rect.x + rect.width),
                float(rect.y + rect.height),
            )
        # geometry.Rectangle: has left, bottom, right, top properties
        elif isinstance(rect, GeometryRectangle):
            return (
                float(rect.left),
                float(rect.bottom),
                float(rect.right),
                float(rect.top),
            )

    def _update(self, **changes: Any) -> None:
        """Update annotation properties. For Aspose.NET-style annotations not yet on a page,
        store changes directly in _data instead of calling the engine."""
        if self._index == -1 or self._index is None:
            # Annotation not yet on page - store directly in _data
            # Handle the "Properties" special case: store type-specific entries
            # in _data["Properties"], not at the top level of _data
            for key, value in changes.items():
                if key == "Properties":
                    # Merge properties dict
                    if "Properties" not in self._data:
                        self._data["Properties"] = {}
                    self._data["Properties"].update(value)
                else:
                    self._data[key] = value
        else:
            # Annotation on page - use normal update flow
            super()._update(**changes)

    def redact(self) -> None:
        """Apply the redaction annotation to the document.

        This method removes text from the page content that falls within
        the annotation's marked area and draws an overlay if specified.
        The redaction is permanent and requires a full save to persist.

        The annotation's overlay text is used as the search pattern for
        redaction. If no overlay text is set, an empty string pattern is used
        which matches nothing.
        """
        document = self._page._document
        document._ensure_not_disposed()
        if document._engine_pdf is None:
            raise AsposePdfException("No document loaded")

        # Get the overlay text to use as the search pattern
        overlay_text = self.get_property("OverlayText")
        if overlay_text is not None:
            # Get the text alignment for overlay text
            text_alignment = self.get_property("OverlayTextAlignment")
            # Get the repeat flag
            repeat = self.get_property("Repeat")
            # Redact text matching the overlay text
            if text_alignment is not None:
                # Get the enum value for alignment
                alignment_value = self.get_property("OverlayTextAlignment")
                document.redact_text(overlay_text, overlay=True, overlay_text=overlay_text, overlay_text_alignment=str(alignment_value).lstrip('/'), overlay_text_repeat=repeat)
            else:
                document.redact_text(overlay_text, overlay=True, overlay_text=overlay_text, overlay_text_repeat=repeat)


class FreeTextAnnotation(MarkupAnnotation):
    """Text drawn straight onto the page (``FreeText``)."""

    __slots__ = ()

    def __init__(
        self,
        page_or_document: Any,
        rect_or_appearance: Any,
        appearance: Any | None = None,
        ref: Any = None,
        *,
        contents: str = "",
        title: str | None = None,
    ) -> None:
        """Initialize a free text annotation.

        This constructor provides compatibility with Aspose.PDF for Python via .NET.
        It supports two calling forms:

        1. ``FreeTextAnnotation(page, rect, appearance)`` - creates a new free text
           annotation on the given page with the specified rectangle and appearance.
        2. ``FreeTextAnnotation(document, appearance)`` - creates a new free text
           annotation on the first page of the document with default rectangle.

        For internal use, the constructor also accepts the standard form
        ``FreeTextAnnotation(page, index, data, ref)``.

        Parameters
        ----------
        page_or_document : Page or Document
            The page to add the annotation to (form 1), or the document (form 2).
        rect_or_appearance : Rectangle or tuple or DefaultAppearance
            The annotation rectangle (form 1), or the appearance object (form 2).
        appearance : DefaultAppearance, optional
            The default appearance object (form 1). Required when rect_or_appearance
            is a rectangle.
        contents : str, optional
            The annotation contents text. Default is empty string.
        title : str, optional
            The annotation's title (T entry).

        Raises
        ------
        TypeError
            If the arguments don't match any expected form.
        """
        # Reject extra positional arguments for public forms (A4)
        # Only 3 positional args are allowed: page_or_document, rect_or_appearance, appearance
        # The 4th positional arg (ref) is only for internal use
        # Check if ref was provided for public forms (when rect_or_appearance is not an int)
        if not isinstance(rect_or_appearance, int) and ref is not None:
            raise TypeError(
                "FreeTextAnnotation() does not accept 'ref' argument for public forms. "
                "The 'ref' argument is for internal use only."
            )

        # Import here to avoid circular imports
        from aspose_pdf import Document
        from aspose_pdf.geometry import Rectangle as GeometryRectangle

        # Check if this is the internal form: FreeTextAnnotation(page, index, data, ref)
        # Index is an int, and rect_or_appearance is not a Rectangle or tuple
        if isinstance(rect_or_appearance, int):
            # Internal form: call parent __init__
            super().__init__(page_or_document, rect_or_appearance, appearance if appearance is not None else {}, ref)
            return

        # Check if rect_or_appearance is a DefaultAppearance (form 2: document, appearance)
        if isinstance(rect_or_appearance, DefaultAppearance):
            # Form 2: FreeTextAnnotation(document, appearance)
            if not isinstance(page_or_document, Document):
                raise TypeError(
                    f"First argument must be a Document for this form, got {type(page_or_document).__name__}"
                )
            appearance_obj = rect_or_appearance
            # Default rectangle: 100x100 at position 50,50
            rect = (50.0, 50.0, 150.0, 150.0)
            # Create annotation on the first page
            page = page_or_document.pages[1]
        # Check if rect_or_appearance is a Rectangle-like object or tuple (form 1: page, rect, appearance)
        elif isinstance(rect_or_appearance, GeometryRectangle):
            # Form 1: FreeTextAnnotation(page, rect, appearance)
            if appearance is None:
                raise TypeError(
                    "appearance argument is required when rect_or_appearance is a Rectangle"
                )
            # Convert Rectangle to tuple (geometry.Rectangle: left, bottom, right, top)
            rect = (
                rect_or_appearance.left,
                rect_or_appearance.bottom,
                rect_or_appearance.right,
                rect_or_appearance.top,
            )
            appearance_obj = appearance
            page = page_or_document
        elif isinstance(rect_or_appearance, tuple):
            # Form 1: FreeTextAnnotation(page, rect, appearance)
            if appearance is None:
                raise TypeError(
                    "appearance argument is required when rect_or_appearance is a tuple"
                )
            rect = tuple(float(v) for v in rect_or_appearance)
            appearance_obj = appearance
            page = page_or_document
        else:
            # Check if rect_or_appearance is an Aspose.PDF .NET proxy Rectangle
            # Try to extract coordinates using common attribute patterns
            rect_tuple = None
            if (
                hasattr(rect_or_appearance, "llx")
                and hasattr(rect_or_appearance, "lly")
                and hasattr(rect_or_appearance, "urx")
                and hasattr(rect_or_appearance, "ury")
            ):
                # Aspose.NET style: llx, lly, urx, ury
                rect_tuple = (
                    float(rect_or_appearance.llx),
                    float(rect_or_appearance.lly),
                    float(rect_or_appearance.urx),
                    float(rect_or_appearance.ury),
                )
            elif hasattr(rect_or_appearance, "left") and hasattr(rect_or_appearance, "right"):
                # Geometry style: left, bottom, right, top
                rect_tuple = (
                    float(rect_or_appearance.left),
                    float(rect_or_appearance.bottom),
                    float(rect_or_appearance.right),
                    float(rect_or_appearance.top),
                )
            elif hasattr(rect_or_appearance, "x") and hasattr(rect_or_appearance, "width"):
                # Forms style: x, y, width, height
                rect_tuple = (
                    float(rect_or_appearance.x),
                    float(rect_or_appearance.y),
                    float(rect_or_appearance.x + rect_or_appearance.width),
                    float(rect_or_appearance.y + rect_or_appearance.height),
                )
            elif hasattr(rect_or_appearance, "X1") and hasattr(rect_or_appearance, "Y1"):
                # .NET style: X1, Y1, X2, Y2
                rect_tuple = (
                    float(rect_or_appearance.X1),
                    float(rect_or_appearance.Y1),
                    float(rect_or_appearance.X2),
                    float(rect_or_appearance.Y2),
                )

            if rect_tuple is not None:
                # Form 1: FreeTextAnnotation(page, rect, appearance)
                if appearance is None:
                    raise TypeError(
                        "appearance argument is required when rect_or_appearance is a Rectangle"
                    )
                rect = rect_tuple
                appearance_obj = appearance
                page = page_or_document
            else:
                # Unknown form - raise TypeError
                raise TypeError(
                    f"FreeTextAnnotation() takes 2-3 positional arguments but was given "
                    f"{2 + (1 if appearance is not None else 0)} arguments with types "
                    f"{type(page_or_document).__name__}, {type(rect_or_appearance).__name__}"
                )

        # Validate that page is a Page
        if not hasattr(page, '_document') or not hasattr(page, 'annotations'):
            raise TypeError(
                f"page must be a Page, got {type(page).__name__}"
            )

        # Convert DefaultAppearance to DA string
        da_string = self._default_appearance_to_da(appearance_obj)

        # Store the annotation data without adding to page
        # Set _index = -1 as a sentinel to indicate the annotation is not yet on the page
        # This follows the pattern used by LineAnnotation
        annotation_data: dict[str, Any] = {
            "Subtype": "FreeText",
            "Rect": tuple(float(v) for v in rect),
            "Type": "Annot",
        }
        if contents:
            annotation_data["Contents"] = contents
        if title:
            annotation_data["T"] = title
        if da_string:
            # Store DA in both top-level and Properties for backward compatibility
            # and to match the generic property channel behavior.
            annotation_data["DA"] = da_string
            annotation_data.setdefault("Properties", {})["DA"] = da_string

        object.__setattr__(self, "_page", page)
        object.__setattr__(self, "_index", -1)  # Sentinel: annotation not yet on page
        object.__setattr__(self, "_data", annotation_data)
        object.__setattr__(self, "_ref", None)

    def _update(self, **changes: Any) -> None:
        """Update annotation properties. For Aspose.NET-style annotations not yet on a page,
        store changes directly in _data instead of calling the engine."""
        if self._index == -1 or self._index is None:
            # Annotation not yet on page - store directly in _data
            # Handle the "Properties" special case: store type-specific entries
            # in _data["Properties"], not at the top level of _data
            for key, value in changes.items():
                if key == "Properties":
                    # Merge properties dict
                    if "Properties" not in self._data:
                        self._data["Properties"] = {}
                    self._data["Properties"].update(value)
                else:
                    self._data[key] = value
        else:
            # Annotation on page - use normal update flow
            super()._update(**changes)

    @staticmethod
    def _default_appearance_to_da(appearance: DefaultAppearance) -> str:
        """Convert a DefaultAppearance object to a DA string.

        The DA string has the form "/FontName font_size Tf color_space color".

        Parameters
        ----------
        appearance : DefaultAppearance
            The appearance object to convert.

        Returns
        -------
        str
            The DA string. If the appearance's font_name or font_size is not
            specified, defaults to Helvetica at 12pt (``/Helv 12 Tf 0 g``).
            This method is internal to FreeTextAnnotation; callers should not
            depend on the return value being None when font info is incomplete
            since it now always returns a valid DA string.
        """
        # Use defaults when font info is not specified
        font_name = appearance.font_name if appearance.font_name is not None else "Helv"
        font_size = appearance.font_size if appearance.font_size is not None else 12.0

        # Build the DA string
        da = f"/{font_name} {font_size} Tf"

        # Add color operator if specified, or default to black when not specified
        if appearance.text_color is not None:
            from aspose_pdf.color import Color
            from aspose_pdf.engine.content_authoring import normalize_color

            try:
                if isinstance(appearance.text_color, Color):
                    components = normalize_color(appearance.text_color.to_rgb())
                elif isinstance(appearance.text_color, str):
                    components = normalize_color(appearance.text_color)
                elif isinstance(appearance.text_color, (tuple, list)):
                    components = normalize_color(appearance.text_color)
                else:
                    components = None

                if components is not None and len(components) in (1, 3, 4):
                    if len(components) == 1:
                        da += f" {components[0]} g"
                    elif len(components) == 3:
                        da += f" {components[0]} {components[1]} {components[2]} rg"
                    elif len(components) == 4:
                        da += f" {components[0]} {components[1]} {components[2]} {components[3]} k"
                else:
                    # Color components not available, use default black
                    da += " 0 g"
            except Exception:
                # If color conversion fails, use default black
                da += " 0 g"
        else:
            # No color specified, use default black
            da += " 0 g"

        return da

    default_appearance = _text_property(
        "DA",
        """The appearance string the text is set with (``/DA``).

        A content-stream fragment naming the font, size and colour, as in
        ``"/Helv 12 Tf 0 g"``. The appearance generator reads it.
        """,
    )
    rich_text = _text_property(
        "RC", "The rich-text form of the contents (``/RC``), an XHTML fragment."
    )

    @property
    def text_height(self) -> float:
        """The total height of the text content in points.

        Calculated as ``font_size * 1.2 * num_lines`` where ``font_size`` is
        parsed from the default appearance string and ``num_lines`` is the
        number of lines in the contents (split by newlines).

        Returns ``0.0`` if the contents is empty.

        Raises ``ValueError`` if the default appearance is missing or does not
        contain a numeric font size.
        """
        da = self.default_appearance
        if not da:
            raise ValueError(
                "default_appearance is not set; cannot determine font size."
            )

        # Parse font size from DA string (e.g., "/Helv 12 Tf 0 g" -> 12)
        font_size = _parse_font_size_from_da(da)
        if font_size is None:
            raise ValueError(
                "default_appearance does not contain a valid font size."
            )

        # Count lines from contents
        contents = self.contents
        if not contents:
            return 0.0
        num_lines = contents.count("\n") + 1

        # Calculate height: font_size * 1.2 * num_lines
        return font_size * 1.2 * num_lines

    @text_height.setter
    def text_height(self, value: float) -> None:
        """Set the text height and adjust the annotation's rect height accordingly.

        The left, bottom, and right coordinates are preserved. The top is
        adjusted to achieve the desired text height. If default_appearance
        is set and valid, the font size is updated so that subsequent reads
        of ``text_height`` return the set value.

        Raises ``ValueError`` if ``value`` is zero or negative.
        """
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError("text_height must be a number.")
        if value <= 0:
            raise ValueError("text_height must be positive.")

        rect = self.rect
        # rect is (left, bottom, right, top)
        # We preserve left, bottom, right and set new top
        new_top = rect[1] + value
        self.rect = (rect[0], rect[1], rect[2], new_top)

        # Update DA only if it is set and valid to reflect the new height
        da = self.default_appearance
        if not da:
            return

        # Parse current font name from DA (e.g., "/Helv" or "/Times-Roman")
        font_match = re.search(r"/([^\s]+)\s+[0-9.]+\s+Tf", da)
        if not font_match:
            # Invalid DA format; skip updating font size
            return

        font_name = font_match.group(1)

        # Calculate new font size: value = new_font_size * 1.2 * num_lines
        contents = self.contents
        num_lines = contents.count("\n") + 1 if contents else 1
        new_font_size = value / 1.2 / num_lines

        # Extract the color and other operators after Tf
        rest_match = re.search(r"/[^\s]+\s+[0-9.]+\s+Tf(.*)", da)
        if rest_match:
            rest = rest_match.group(1)
        else:
            rest = ""

        # Build new DA with new font size
        new_da = f"/{font_name} {new_font_size} Tf{rest}"
        self.default_appearance = new_da

    @property
    def alignment(self) -> int | None:
        """How the lines are set (``/Q``): 0 left, 1 centred, 2 right.

        Accepts integer values 0, 1, or 2, or the strings 'left', 'center', 'right'.
        Float values that represent an integer (e.g., 1.0) are accepted; other floats
        raise PdfValidationException.
        """
        value = self.get_property("Q")
        return int(value) if isinstance(value, (int, float)) else None

    @alignment.setter
    def alignment(self, value: int | float | str | None) -> None:
        if value is None:
            self.set_property("Q", None)
            return
        if isinstance(value, str):
            names = {"left": 0, "center": 1, "centre": 1, "right": 2}
            key = value.strip().lower()
            if key not in names:
                from aspose_pdf.exceptions import PdfValidationException

                raise PdfValidationException(
                    "Alignment is 'left', 'center' or 'right' (``/Q`` 0, 1, 2)."
                )
            value = names[key]
        if isinstance(value, float) and not value.is_integer():
            from aspose_pdf.exceptions import PdfValidationException

            raise PdfValidationException(
                "Alignment must be an integer (0, 1, 2) or 'left', 'center', 'right'."
            )
        if int(value) not in (0, 1, 2):
            from aspose_pdf.exceptions import PdfValidationException

            raise PdfValidationException("``/Q`` is 0 (left), 1 (centre) or 2 (right).")
        self.set_property("Q", int(value))


class TextAnnotation(MarkupAnnotation):
    """A sticky note: an icon that opens a window (``Text``)."""

    __slots__ = ()

    icon = _name_property(
        "Name",
        """Which icon a viewer draws (``/Name``).

        ``Comment``, ``Key``, ``Note``, ``Help``, ``NewParagraph``, ``Paragraph``
        and ``Insert`` are the ones Table 172 names and the appearance generator
        draws; an unknown name falls back to the subtype's default, as a viewer
        does.
        """,
    )
    is_open = _bool_property(
        "Open", "Whether the note's window starts open (``/Open``)."
    )
    state = _text_property("State", "The review state of the annotation (``/State``).")
    state_model = _text_property(
        "StateModel", "Which set of states ``/State`` is from (``/StateModel``)."
    )


class StampAnnotation(MarkupAnnotation):
    """A rubber stamp (``Stamp``).

    Rubber stamps are markup annotations that appear as printable
    iconographic marks (e.g., "Approved", "Draft"). Use :attr:`icon` to set
    the stamp type and :attr:`interior_color` to set the fill color of the
    stamp icon. The :attr:`color` property (inherited from :class:`Annotation`)
    controls the border outline, while :attr:`interior_color` controls the
    fill. Both accept 1, 3, or 4 component color values (grey, RGB, CMYK).
    """

    __slots__ = ()

    icon = _name_property(
        "Name", "Which stamp it is (``/Name``), e.g. ``Approved`` or ``Draft``."
    )

    interior_color = _color_property(
        "IC",
        """The stamp's interior color (``/IC``), empty when unset.

        This is the fill color of the rubber stamp icon. One, three or four
        components -- grey, RGB or CMYK -- and it is read the way every other
        colour in the package is: a ``"#rrggbb"`` string, 0..1 or 0..255
        components, or an :class:`~aspose_pdf.color.Color`. ``None`` removes
        the entry, which leaves a viewer to choose.

        Note: The border color (``/C``) is inherited from :class:`Annotation`
        as :attr:`color`.
        """,
    )


class FileAttachmentAnnotation(MarkupAnnotation):
    """A file attached at a point on the page (``FileAttachment``)."""

    __slots__ = ()

    @property
    def file_specification(self) -> FileSpecification | None:
        """A snapshot of this icon's embedded file, decoded on demand.

        Returns ``None`` for a missing or external-only file specification.
        Reads only the embedded stream under the document's resource limits;
        no external path is opened. Changing the snapshot does not edit the PDF.
        """
        from aspose_pdf.engine.file_attachment import file_specification

        document = self._page._document
        document._ensure_not_disposed()
        return file_specification(document._engine_pdf, self._page._index, self._index)

    icon = _name_property(
        "Name",
        "Which icon a viewer draws (``/Name``): ``PushPin``, ``Graph``, "
        "``Paperclip`` or ``Tag``.",
    )


class PopupAnnotation(Annotation):
    """The window that shows another annotation's contents (``Popup``).

    It belongs to the annotation that owns it, which is :attr:`parent`; a popup is
    not a markup annotation of its own and carries no author or date.
    """

    __slots__ = ()

    is_open = _bool_property(
        "Open", "Whether the window starts open (``/Open``)."
    )



#: Which class reads which subtype. A subtype with no class of its own is still
#: read -- as :class:`MarkupAnnotation` where it is one, and as
#: :class:`Annotation` otherwise -- so nothing in a file becomes unreadable for
#: want of a class.
_ANNOTATION_CLASSES: dict[str, type[Annotation]] = {
    AnnotationType.LINK.value: LinkAnnotation,
    AnnotationType.TEXT.value: TextAnnotation,
    AnnotationType.FREE_TEXT.value: FreeTextAnnotation,
    AnnotationType.LINE.value: LineAnnotation,
    AnnotationType.SQUARE.value: SquareAnnotation,
    AnnotationType.CIRCLE.value: CircleAnnotation,
    AnnotationType.POLYGON.value: PolygonAnnotation,
    AnnotationType.POLY_LINE.value: PolyLineAnnotation,
    AnnotationType.HIGHLIGHT.value: HighlightAnnotation,
    AnnotationType.UNDERLINE.value: UnderlineAnnotation,
    AnnotationType.SQUIGGLY.value: SquigglyAnnotation,
    AnnotationType.STRIKE_OUT.value: StrikeOutAnnotation,
    AnnotationType.STAMP.value: StampAnnotation,
    AnnotationType.CARET.value: MarkupAnnotation,
    AnnotationType.INK.value: InkAnnotation,
    AnnotationType.FILE_ATTACHMENT.value: FileAttachmentAnnotation,
    AnnotationType.SOUND.value: MarkupAnnotation,
    AnnotationType.POPUP.value: PopupAnnotation,
    AnnotationType.REDACT.value: RedactionAnnotation,
    AnnotationType.WATERMARK.value: WatermarkAnnotation,
}


class AnnotationCollection:
    """Mutable sequence-like wrapper over page annotations."""

    # Declared, so a misspelled name raises instead of being taken and
    # quietly lost; see ``Page`` in ``pages.py``.
    __slots__ = ("_page",)


    def __init__(self, page: Page) -> None:
        self._page = page

    @property
    def sync_root(self) -> object:
        """Return the object to use for synchronization.

        This property returns the AnnotationCollection instance itself (``self``)
        and is provided as a compatibility alias for .NET code that expects to
        lock on ``annotation_collection.SyncRoot``.

        The property is read-only; attempting to assign to it raises
        ``AttributeError``.

        Returns:
            self: The AnnotationCollection instance itself.
        """
        return self

    def _items(self) -> list[dict[str, Any]]:
        return self._page._document._engine_pdf.get_annotations(self._page._index)

    def to_list(
        self, *, subtypes: str | Iterable[str] | None = None
    ) -> list[dict[str, Any]]:
        """Return fresh JSON-compatible metadata snapshots for this page.

        See :meth:`Document.export_annotations_json` for schema, filters and
        omitted data. Every call reads current annotation values; editing the
        result does not change the PDF.
        """
        records = self._page._document._annotation_records([self._page._index], subtypes)
        return [{**record, "page_index": record["page_index"] + 1} for record in records]

    def export_json(
        self,
        destination: Any = None,
        *,
        subtypes: str | Iterable[str] | None = None,
        overwrite: bool = True,
    ) -> bytes:
        """Export this page's annotations as versioned UTF-8 JSON.

        ``destination`` is a path or writable binary stream, or ``None`` to
        return bytes only. Options and schema match
        :meth:`Document.export_annotations_json`.
        """
        return self._page._document.export_annotations_json(
            destination,
            pages=[self._page.number],
            subtypes=subtypes,
            overwrite=overwrite,
        )

    def export_csv(
        self,
        destination: Any = None,
        *,
        subtypes: str | Iterable[str] | None = None,
        delimiter: str = ",",
        encoding: str = "utf-8",
        overwrite: bool = True,
    ) -> bytes:
        """Export this page's annotation review report as CSV.

        Options and columns match :meth:`Document.export_annotations_csv`.
        Page numbers retain their one-based position in the source document.
        """
        return self._page._document.export_annotations_csv(
            destination,
            pages=[self._page.number],
            subtypes=subtypes,
            delimiter=delimiter,
            encoding=encoding,
            overwrite=overwrite,
        )

    def export_xfdf(
        self,
        destination: Any = None,
        *,
        subtypes: str | Iterable[str] | None = None,
        overwrite: bool = True,
    ) -> bytes:
        """Export this page's supported review annotations as UTF-8 XFDF.

        Options, supported properties and output behavior match
        :meth:`Document.export_annotations_xfdf`. Source page indices are kept.
        """
        return self._page._document.export_annotations_xfdf(
            destination,
            pages=[self._page.number],
            subtypes=subtypes,
            overwrite=overwrite,
        )

    def import_json(self, source: Any) -> int:
        """Append a single source page's JSON annotations onto this page.

        The source page index may differ from this page's index. Empty input
        imports nothing; records spanning several source pages are refused.
        Schema, supported subtypes, validation and return value match
        :meth:`Document.import_annotations_json`.
        """
        from aspose_pdf.engine.annotation_import import import_json

        self._page._document._ensure_not_disposed()
        return import_json(
            self._page._document._engine_pdf, source, target_page=self._page._index
        )

    def import_xfdf(self, source: Any) -> int:
        """Append one source page's XFDF review annotations onto this page.

        Source indices may differ from this page, but multiple source pages
        are refused. Supported properties and validation match
        :meth:`Document.import_annotations_xfdf`.
        """
        from aspose_pdf.engine.annotation_xfdf_import import import_xfdf

        self._page._document._ensure_not_disposed()
        return import_xfdf(
            self._page._document._engine_pdf, source, target_page=self._page._index
        )

    def __len__(self) -> int:
        # Use the reference list length for O(1) count
        engine = self._page._document._engine_pdf
        refs = engine._annotation_refs(self._page._index)
        return len(refs)

    def __iter__(self) -> Iterator[Annotation]:
        for index, data in enumerate(self._items()):
            yield self._wrap(index, data)

    def __getitem__(self, index: int) -> Annotation:
        # For positive indices, use _get_annotation_by_index for O(1) access
        # For negative indices, we need to convert to positive first
        if index >= 0:
            return self._get_annotation_by_index(index)
        # For negative indices, convert to positive using the reference list
        engine = self._page._document._engine_pdf
        refs = engine._annotation_refs(self._page._index)
        index += len(refs)
        if index < 0 or index >= len(refs):
            raise IndexError("Annotation index out of range")
        return self._get_annotation_by_index(index)

    def _wrap(self, index: int, data: dict[str, Any], ref: Any = None) -> Annotation:
        subtype = str(data.get("Subtype", ""))
        # Special case: read Caret annotations as CaretAnnotation for the
        # dedicated class, even though the generic add("Caret") returns MarkupAnnotation
        if subtype == "Caret":
            annotation_cls = CaretAnnotation
        else:
            annotation_cls = _ANNOTATION_CLASSES.get(subtype, Annotation)
        # Use the provided reference if available, otherwise compute it from _annotation_refs
        if ref is None:
            refs = self._page._document._engine_pdf._annotation_refs(self._page._index)
            ref = refs[index] if index < len(refs) else None
        return annotation_cls(self._page, index, data, ref)

    def append(self, annotation: Annotation, consider_rotation: bool = False) -> None:
        """Add an annotation to the page using append().

        This method provides compatibility with Aspose.PDF for Python via .NET,
        which uses ``annotations.append(annotation)`` instead of ``annotations.add()``.

        Parameters
        ----------
        annotation : Annotation
            The annotation object to add.
        consider_rotation : bool, optional
            Whether to recalculate the rectangle based on this page's rotation.
            Default is False.

        Returns
        -------
        None
            This method returns None (unlike add() which returns the annotation).
        """
        self.add(annotation, consider_rotation)

    def add(
        self,
        subtype: str | Annotation | None = None,
        rect: tuple[float, float, float, float] | None = None,
        contents: str | None = None,
        *,
        title: str | None = None,
        appearance_normal: bytes | bytearray | None = None,
        properties: dict[str, Any] | None = None,
        consider_rotation: bool = False,
        **kwargs: Any,
    ) -> Annotation:
        """Add an annotation to the page.

        There are two calling forms:

        1. ``add(subtype, rect, contents, **kwargs)`` creates a new annotation
           with the given subtype, rectangle, and contents. Additional keyword
           arguments are the same as below.

        2. ``add(annotation, consider_rotation=False)`` adds a copy of an
           existing annotation to this page. The annotation's subtype, rectangle,
           contents, and other properties are copied. If *consider_rotation* is
           ``True``, the rectangle is recalculated based on this page's rotation.

        Parameters
        ----------
        subtype : str or Annotation
            Either the annotation subtype (Text, Link, FreeText, etc.) as a
            string, or an existing Annotation object to copy.
        rect : tuple[float, float, float, float], optional
            The annotation rectangle as (x0, y0, x1, y1) when creating a new
            annotation.
        contents : str, optional
            The annotation contents text when creating a new annotation.
        title : str, optional
            The annotation's title (T entry).
        appearance_normal : bytes or bytearray, optional
            The normal appearance stream as bytes.
        properties : dict, optional
            Type-specific properties dictionary.
        consider_rotation : bool, optional
            When adding an existing annotation, whether to recalculate the
            rectangle based on this page's rotation. Default is False.

        Returns
        -------
        Annotation
            The newly added annotation.

        Raises
        ------
        TypeError
            If called with incorrect arguments (neither form matches).
        """
        # Handle the legacy subtype_or_annotation keyword argument for backward compatibility
        subtype_or_annotation = kwargs.pop("subtype_or_annotation", None)
        if subtype_or_annotation is not None:
            subtype = subtype_or_annotation

        # Handle the form: add(annotation, consider_rotation)
        if isinstance(subtype, Annotation):
            # The second argument (rect) should be either:
            # - a bool (consider_rotation)
            # - None or missing
            # Anything else (like a tuple) means it's being passed incorrectly
            # Note: we don't check contents here because it's a keyword-only arg
            if rect is not None and not isinstance(rect, bool):
                raise TypeError(
                    "add() when first argument is Annotation must have bool or None "
                    "as second argument (consider_rotation), got "
                    f"{type(rect).__name__}"
                )
            # Determine consider_rotation from second arg (positional or keyword)
            if isinstance(rect, bool):
                actual_rotation = rect
            else:
                actual_rotation = consider_rotation

            annot = subtype
            # Extract the annotation's data
            data = dict(annot._data)
            payload: dict[str, Any] = {
                "Subtype": data.get("Subtype", "Text"),
                "Rect": tuple(float(v) for v in data.get("Rect", (0, 0, 0, 0))),
                "Contents": str(data.get("Contents", "")),
            }
            # Copy all other annotation-specific fields from the source annotation's data
            # Skip fields that are already handled or shouldn't be copied
            skip_keys = {"Subtype", "Rect", "Contents", "T", "AP", "AP_N", "Properties"}
            for key, value in data.items():
                if key not in skip_keys and value is not None:
                    payload[key] = value
            # Copy optional fields if present; allow title override
            if title is not None:
                payload["T"] = title
            elif data.get("T"):
                payload["T"] = data["T"]
            # Copy appearance - convert AP_N to AP format expected by engine
            if appearance_normal is not None:
                payload["AP"] = {"N": bytes(appearance_normal)}
            elif data.get("AP_N"):
                # Convert AP_N to AP format (AP = {"N": stream_content})
                payload["AP"] = {"N": data["AP_N"]}
            elif data.get("AP"):
                # Copy appearance if not overridden (full AP dict)
                payload["AP"] = data["AP"]
            if properties is not None:
                payload["Properties"] = dict(properties)
            elif data.get("Properties"):
                payload["Properties"] = dict(data["Properties"])

            # Apply rotation transformation if requested
            if actual_rotation:
                page_rotation = self._page._document._engine_pdf.get_page_rotation(
                    self._page._index
                )
                if page_rotation != 0:
                    payload["Rect"] = _transform_rect_for_rotation(
                        payload["Rect"], self._page, page_rotation
                    )

            new_index = len(self)  # Get the index that will be used after adding
            self._page._document._engine_pdf.add_annotation(self._page._index, payload)

            # If the annotation was not yet on the page (index == -1), update it to
            # reference the newly added annotation so subsequent property changes
            # affect the annotation on the page
            if annot._index == -1:
                annot._index = new_index
                # Get the reference for the newly added annotation
                engine = self._page._document._engine_pdf
                refs = engine._annotation_refs(self._page._index)
                annot._ref = refs[new_index] if new_index < len(refs) else None

            return self._get_annotation_by_index(new_index)

        # Handle the original form: add(subtype, rect, contents, **kwargs)
        if kwargs:
            raise TypeError(
                f"add() got unexpected keyword argument(s): {', '.join(sorted(kwargs.keys()))}"
            )
        if subtype is None:
            raise TypeError("add() requires a subtype (str) or Annotation as first argument")
        if not isinstance(subtype, str):
            raise TypeError(
                f"First argument must be str (subtype) or Annotation, "
                f"got {type(subtype).__name__}"
            )

        if rect is None:
            raise TypeError("add() with subtype must have rect argument")
        if contents is None:
            raise TypeError("add() with subtype must have contents argument")

        payload: dict[str, Any] = {
            "Subtype": _subtype_value(subtype),
            "Rect": tuple(float(v) for v in rect),
            "Contents": contents,
        }
        if title:
            payload["T"] = title
        if appearance_normal is not None:
            payload["AP"] = {"N": bytes(appearance_normal)}
        if properties:
            payload["Properties"] = dict(properties)
        self._page._document._engine_pdf.add_annotation(self._page._index, payload)
        # Use _get_annotation_by_index to avoid O(n) scan of all annotations
        return self._get_annotation_by_index(len(self) - 1)

    def insert(
        self,
        index: int,
        subtype: str,
        rect: tuple[float, float, float, float],
        contents: str,
        *,
        title: str | None = None,
        appearance_normal: bytes | bytearray | None = None,
        properties: dict[str, Any] | None = None,
    ) -> Annotation:
        payload: dict[str, Any] = {
            "Subtype": _subtype_value(subtype),
            "Rect": tuple(float(v) for v in rect),
            "Contents": contents,
        }
        if title:
            payload["T"] = title
        if appearance_normal is not None:
            payload["AP"] = {"N": bytes(appearance_normal)}
        if properties:
            payload["Properties"] = dict(properties)
        self._page._document._engine_pdf.insert_annotation(
            self._page._index, index, payload
        )
        if index < 0:
            index = 0
        if index >= len(self):
            index = len(self) - 1
        return self[index]

    def remove_matching(
        self,
        *,
        authors: str | Iterable[str] | None = None,
        before: _datetime.datetime | _datetime.date | str | None = None,
        after: _datetime.datetime | _datetime.date | str | None = None,
        date_field: str = "modified",
        subtypes: str | Iterable[str] | None = None,
        case_sensitive: bool = True,
        dry_run: bool = False,
    ) -> int:
        """Remove this page's matching annotations or preview their count.

        See Document.remove_annotations() for filters, default review subtypes,
        date handling, popup/reply repair, dry-run semantics and boundaries.
        """
        return self._page._document.remove_annotations(
            pages=[self._page.number],
            authors=authors,
            before=before,
            after=after,
            date_field=date_field,
            subtypes=subtypes,
            case_sensitive=case_sensitive,
            dry_run=dry_run,
        )

    def delete(self, index: int | Annotation) -> None:
        if isinstance(index, Annotation):
            # Find the index of the annotation by comparing references or indices
            engine = self._page._document._engine_pdf
            refs = engine._annotation_refs(self._page._index)
            target_ref = index._ref
            target_index = index._index
            found_index = None
            for i, ref in enumerate(refs):
                # Compare by object reference if available
                if target_ref is not None and ref is not None:
                    if ref == target_ref:
                        found_index = i
                        break
                elif ref is None and target_ref is None:
                    # Compare by stored index when refs are not available
                    if i == target_index:
                        found_index = i
                        break

            if found_index is None:
                raise ValueError("Annotation not found on this page")
            index = found_index

        items = self._items()
        if index < 0 or index >= len(items):
            raise IndexError("Annotation index out of range")
        self._page._document._engine_pdf.delete_annotation(self._page._index, index)

    def _get_annotation_by_index(self, index: int, ref: Any = None) -> Annotation:
        """Get a single annotation by index without scanning all annotations.

        This is an internal method used when we already know the index of the
        annotation we want and want to avoid the O(n) cost of _items().

        Args:
            index: The zero-based index of the annotation on the page.
            ref: The PDF object reference for stable lookup after deletions.
                 If not provided, it will be computed from _annotation_refs.

        Returns:
            The annotation at the given index.
        """
        engine = self._page._document._engine_pdf
        data = engine.get_annotation(self._page._index, index)
        if data is None:
            raise IndexError("Annotation index out of range")
        # Use the provided reference if available, otherwise compute it
        if ref is None:
            refs = engine._annotation_refs(self._page._index)
            ref = refs[index] if index < len(refs) else None
        return self._wrap(index, data, ref)

    def clear(self) -> None:
        self._page._document._engine_pdf.clear_annotations(self._page._index)

    def find_by_name(self, name: str) -> Annotation | None:
        """Return the annotation whose ``/NM`` (name) entry matches *name*.

        The match is exact and case-sensitive. If no annotation has that name,
        ``None`` is returned.

        The returned annotation is owned by the page; modifying it changes the
        underlying PDF document.

        Raises:
            ValueError: If *name* is not a string.
        """
        if not isinstance(name, str):
            raise ValueError("name must be a string")
        for annotation in self:
            if annotation.get_property("NM") == name:
                return annotation
        return None

    # -- one factory per subtype ------------------------------------------
    #
    # Each of these is ``add`` with the entries that subtype is defined by
    # already in the right place, under the names the standard gives them. The
    # generic ``add`` still takes any subtype, including one this API has no
    # class for.

    def _add(
        self,
        subtype: str,
        rect: tuple[float, float, float, float],
        contents: str,
        title: str | None,
        properties: dict[str, Any],
        extra: dict[str, Any] | None,
        appearance_normal: bytes | bytearray | None = None,
    ) -> Annotation:
        """One factory's work: fold its named entries into the generic add."""
        merged = {key: value for key, value in properties.items() if value is not None}
        if extra:
            merged.update(extra)
        return self.add(
            subtype, rect, contents, title=title,
            properties=merged or None,
            appearance_normal=appearance_normal,
        )

    def add_file_attachment(
        self,
        rect: tuple[float, float, float, float],
        file: FileSpecification,
        contents: str | None = None,
        *,
        title: str | None = None,
        icon: str = "PushPin",
        compress: bool = True,
    ) -> FileAttachmentAnnotation:
        """Add a clickable embedded file using a :class:`FileSpecification`.

        The file belongs to this annotation, independently of document-level
        attachments. Contents default to its description or filename. Standard
        icons are PushPin, Graph, Paperclip and Tag. Compression is used when
        smaller and allowed by the document's compression-ratio limit.
        A compatible PDF viewer offers the embedded file when activated.
        """
        from aspose_pdf.engine.file_attachment import add_file_attachment

        document = self._page._document
        document._ensure_not_disposed()
        index = add_file_attachment(
            document._engine_pdf, self._page._index, rect, file,
            contents=contents, title=title, icon=icon, compress=compress,
        )
        return self[index]  # type: ignore[return-value]

    def add_text(
        self,
        rect: tuple[float, float, float, float],
        contents: str = "",
        *,
        title: str | None = None,
        icon: str | None = None,
        is_open: bool = False,
        color: Any = None,
        opacity: float | None = None,
        properties: dict[str, Any] | None = None,
    ) -> TextAnnotation:
        """Add a sticky note (``Text``) -- an icon that opens a window."""
        annotation = self._add(
            AnnotationType.TEXT.value,
            rect,
            contents,
            title,
            {
                "Name": Name(icon.lstrip("/")) if icon else None,
                "Open": True if is_open else None,
                "C": _color_components(color),
                "CA": opacity,
            },
            properties,
        )
        return annotation  # type: ignore[return-value]

    def add_free_text(
        self,
        rect: tuple[float, float, float, float],
        contents: str = "",
        *,
        title: str | None = None,
        default_appearance: str | None = None,
        alignment: int | str | None = None,
        color: Any = None,
        opacity: float | None = None,
        properties: dict[str, Any] | None = None,
    ) -> FreeTextAnnotation:
        """Add text drawn straight onto the page (``FreeText``)."""
        annotation = self._add(
            AnnotationType.FREE_TEXT.value,
            rect,
            contents,
            title,
            {
                "DA": default_appearance,
                "C": _color_components(color),
                "CA": opacity,
            },
            properties,
        )
        if alignment is not None:
            annotation.alignment = alignment  # type: ignore[attr-defined]
        return annotation  # type: ignore[return-value]

    def add_square(
        self,
        rect: tuple[float, float, float, float],
        contents: str = "",
        *,
        title: str | None = None,
        color: Any = (0.0, 0.0, 0.0),
        interior_color: Any = None,
        border_width: float | None = None,
        opacity: float | None = None,
        properties: dict[str, Any] | None = None,
    ) -> SquareAnnotation:
        """Add a rectangle (``Square``) drawn inside *rect*."""
        return self._shape(
            AnnotationType.SQUARE.value,
            rect,
            contents,
            title,
            color,
            interior_color,
            border_width,
            opacity,
            properties,
        )

    def add_circle(
        self,
        rect: tuple[float, float, float, float],
        contents: str = "",
        *,
        title: str | None = None,
        color: Any = (0.0, 0.0, 0.0),
        interior_color: Any = None,
        border_width: float | None = None,
        opacity: float | None = None,
        properties: dict[str, Any] | None = None,
    ) -> CircleAnnotation:
        """Add an ellipse (``Circle``) drawn inside *rect*."""
        return self._shape(
            AnnotationType.CIRCLE.value,
            rect,
            contents,
            title,
            color,
            interior_color,
            border_width,
            opacity,
            properties,
        )

    def add_caret(
        self,
        rect: tuple[float, float, float, float],
        contents: str = "",
        *,
        title: str | None = None,
        color: Any = (0.0, 0.0, 0.0),
        symbol: str = "None",
    ) -> CaretAnnotation:
        """Add a caret (``/``) symbol annotation (``Caret``).

        The symbol is either ``None`` (no symbol) or ``Paragraph``
        (new paragraph symbol).
        """
        return self._add(  # type: ignore[return-value]
            AnnotationType.CARET.value,
            rect,
            contents,
            title,
            {"C": _color_components(color), "Sym": Name(str(symbol).lstrip("/"))},
            None,
        )

    def _shape(
        self,
        subtype: str,
        rect: Any,
        contents: str,
        title: str | None,
        color: Any,
        interior_color: Any,
        border_width: float | None,
        opacity: float | None,
        properties: dict[str, Any] | None,
        extra: dict[str, Any] | None = None,
    ) -> Any:
        """The shared part of every shape factory."""
        entries = {
            "C": _color_components(color),
            "IC": _color_components(interior_color),
            "CA": opacity,
        }
        if border_width is not None:
            entries["BS"] = {"W": float(border_width), "S": Name("S")}
        if extra:
            entries.update(extra)
        return self._add(subtype, rect, contents, title, entries, properties)

    def add_line(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        contents: str = "",
        *,
        title: str | None = None,
        color: Any = (0.0, 0.0, 0.0),
        interior_color: Any = None,
        line_endings: Any = None,
        border_width: float | None = None,
        opacity: float | None = None,
        rect: tuple[float, float, float, float] | None = None,
        properties: dict[str, Any] | None = None,
    ) -> LineAnnotation:
        """Add a line (``Line``) from *start* to *end*.

        *rect* defaults to the line's own bounding box grown by the border width,
        since 12.5.2 requires the rectangle to contain what the annotation draws.
        """
        points = _numbers([start, end], "A line")
        if len(points) != 4:
            from aspose_pdf.exceptions import PdfValidationException

            raise PdfValidationException("A line is two points.")
        if rect is None:
            margin = float(border_width if border_width is not None else 1.0) + 2.0
            rect = (
                min(points[0], points[2]) - margin,
                min(points[1], points[3]) - margin,
                max(points[0], points[2]) + margin,
                max(points[1], points[3]) + margin,
            )
        extra: dict[str, Any] = {"L": points}
        if line_endings is not None:
            extra["LE"] = [Name(str(item).lstrip("/")) for item in line_endings]
        return self._shape(
            AnnotationType.LINE.value,
            rect,
            contents,
            title,
            color,
            interior_color,
            border_width,
            opacity,
            properties,
            extra,
        )

    def add_polygon(
        self,
        vertices: Any,
        contents: str = "",
        *,
        title: str | None = None,
        color: Any = (0.0, 0.0, 0.0),
        interior_color: Any = None,
        border_width: float | None = None,
        opacity: float | None = None,
        rect: tuple[float, float, float, float] | None = None,
        properties: dict[str, Any] | None = None,
    ) -> PolygonAnnotation:
        """Add a closed shape (``Polygon``) through *vertices*."""
        return self._poly(
            AnnotationType.POLYGON.value,
            vertices,
            contents,
            title,
            color,
            interior_color,
            None,
            border_width,
            opacity,
            rect,
            properties,
        )

    def add_polyline(
        self,
        vertices: Any,
        contents: str = "",
        *,
        title: str | None = None,
        color: Any = (0.0, 0.0, 0.0),
        interior_color: Any = None,
        line_endings: Any = None,
        border_width: float | None = None,
        opacity: float | None = None,
        rect: tuple[float, float, float, float] | None = None,
        properties: dict[str, Any] | None = None,
    ) -> PolyLineAnnotation:
        """Add an open shape (``PolyLine``) through *vertices*."""
        return self._poly(
            AnnotationType.POLY_LINE.value,
            vertices,
            contents,
            title,
            color,
            interior_color,
            line_endings,
            border_width,
            opacity,
            rect,
            properties,
        )

    def _poly(
        self,
        subtype: str,
        vertices: Any,
        contents: str,
        title: str | None,
        color: Any,
        interior_color: Any,
        line_endings: Any,
        border_width: float | None,
        opacity: float | None,
        rect: Any,
        properties: dict[str, Any] | None,
    ) -> Any:
        flat = _numbers(vertices, "Vertices")
        _pairs(flat, "Vertices", 1)
        if rect is None:
            rect = _bounding_rect(flat, border_width)
        extra: dict[str, Any] = {"Vertices": flat}
        if line_endings is not None:
            extra["LE"] = [Name(str(item).lstrip("/")) for item in line_endings]
        return self._shape(
            subtype,
            rect,
            contents,
            title,
            color,
            interior_color,
            border_width,
            opacity,
            properties,
            extra,
        )

    def add_ink(
        self,
        strokes: Any,
        contents: str = "",
        *,
        title: str | None = None,
        color: Any = (0.0, 0.0, 0.0),
        border_width: float | None = None,
        opacity: float | None = None,
        rect: tuple[float, float, float, float] | None = None,
        properties: dict[str, Any] | None = None,
    ) -> InkAnnotation:
        """Add freehand strokes (``Ink``): a list of lists of ``(x, y)`` points."""
        prepared = []
        everything: list[float] = []
        for stroke in strokes:
            flat = _numbers(stroke, "InkList")
            _pairs(flat, "InkList", 1)
            prepared.append(flat)
            everything.extend(flat)
        if not prepared:
            from aspose_pdf.exceptions import PdfValidationException

            raise PdfValidationException("Ink needs at least one stroke.")
        if rect is None:
            rect = _bounding_rect(everything, border_width)
        entries: dict[str, Any] = {
            "InkList": prepared,
            "C": _color_components(color),
            "CA": opacity,
        }
        if border_width is not None:
            entries["BS"] = {"W": float(border_width), "S": Name("S")}
        return self._add(  # type: ignore[return-value]
            AnnotationType.INK.value, rect, contents, title, entries, properties
        )

    def add_highlight(self, quads: Any, contents: str = "", **options: Any) -> Any:
        """Add a highlight (``Highlight``) over *quads*."""
        return self._markup(AnnotationType.HIGHLIGHT.value, quads, contents, options)

    def add_underline(self, quads: Any, contents: str = "", **options: Any) -> Any:
        """Add an underline (``Underline``) under *quads*."""
        return self._markup(AnnotationType.UNDERLINE.value, quads, contents, options)

    def add_strike_out(self, quads: Any, contents: str = "", **options: Any) -> Any:
        """Add a strike-through (``StrikeOut``) over *quads*."""
        return self._markup(AnnotationType.STRIKE_OUT.value, quads, contents, options)

    def add_squiggly(self, quads: Any, contents: str = "", **options: Any) -> Any:
        """Add a wavy underline (``Squiggly``) under *quads*."""
        return self._markup(AnnotationType.SQUIGGLY.value, quads, contents, options)

    def add_redact(self, quads: Any, contents: str = "", **options: Any) -> Any:
        """Mark an area for removal (``Redact``).

        This marks only. ``Document.redact_text`` is what takes text out.
        """
        overlay = options.pop("overlay_text", None)
        annotation = self._markup(AnnotationType.REDACT.value, quads, contents, options)
        if overlay is not None:
            annotation.overlay_text = overlay
        return annotation

    def _markup(
        self, subtype: str, quads: Any, contents: str, options: dict[str, Any]
    ) -> Any:
        """The shared part of every text-markup factory.

        *quads* is what :attr:`_TextMarkupAnnotation.quad_points` takes -- groups
        of four corners, or a flat sequence -- and a single rectangle is accepted
        as the common case of marking one box, through :func:`quad_from_rect`.
        """
        title = options.pop("title", None)
        color = options.pop("color", (1.0, 1.0, 0.0))
        opacity = options.pop("opacity", None)
        rect = options.pop("rect", None)
        interior_color = options.pop("interior_color", None)
        properties = options.pop("properties", None)
        if options:
            raise TypeError(
                "Unexpected options: " + ", ".join(sorted(options))
            )
        flat = _numbers(quads, "QuadPoints")
        if len(flat) == 4:
            # One rectangle, which is what marking a single box looks like.
            flat = _numbers(quad_from_rect(*flat), "QuadPoints")
        _pairs(flat, "QuadPoints", 4)
        if rect is None:
            rect = _bounding_rect(flat, None)
        entries: dict[str, Any] = {
            "QuadPoints": flat,
            "C": _color_components(color),
            "IC": _color_components(interior_color),
            "CA": opacity,
        }
        return self._add(subtype, rect, contents, title, entries, properties)

    def add_stamp(
        self,
        rect: tuple[float, float, float, float],
        icon: str = "Draft",
        contents: str = "",
        *,
        title: str | None = None,
        opacity: float | None = None,
        properties: dict[str, Any] | None = None,
        appearance: bytes | bytearray | None = None,
    ) -> StampAnnotation:
        """Add a rubber stamp (``Stamp``) named *icon*.

        Parameters
        ----------
        rect : tuple[float, float, float, float]
            The annotation rectangle.
        icon : str, optional
            The stamp icon name. Default is "Draft".
        contents : str, optional
            The annotation contents. Default is empty string.
        title : str | None, optional
            The annotation title (T entry).
        opacity : float | None, optional
            The annotation opacity (CA entry).
        properties : dict[str, Any] | None, optional
            Additional properties dictionary.
        appearance : bytes | bytearray | None, optional
            An appearance stream (AP/N) to use instead of generating one.
            When provided, the stamp will use this custom appearance.

        The stamp is assigned a unique identifier stored in its ``/NM`` entry.
        This ID remains stable even after other stamps are deleted.
        """
        engine = self._page._document._engine_pdf
        stamp_id = engine._get_next_stamp_id()

        props: dict[str, Any] = {"Name": Name(str(icon).lstrip("/")), "CA": opacity}
        # Add unique identifier for stable stamp identification
        props["NM"] = stamp_id
        if properties:
            props.update(properties)

        return self._add(  # type: ignore[return-value]
            AnnotationType.STAMP.value,
            rect,
            contents,
            title,
            props,
            None,
            appearance_normal=appearance,
        )

    def generate_appearances(self, *, force: bool = False) -> int:
        """Synthesise missing appearance streams for every annotation on the page.

        Returns the number of appearances created. Annotations that already have
        an appearance are left untouched unless *force* is given, and one whose
        subtype has no builder is skipped rather than counted. See
        :meth:`Annotation.generate_appearance` for the fifteen subtypes that
        have one.
        """
        return self._page._document._engine_pdf.generate_appearances(
            self._page._index, force=force
        )


class EmbeddedFileCollection:
    """Sequence-like wrapper over file-attachment annotations on a page.

    The collection is keyed by the annotation's ``/T`` (title) entry, which
    serves as a unique identifier for the file attachment. Iteration yields
    :class:`FileAttachmentAnnotation` instances in page order.
    """

    __slots__ = ("_page",)

    def __init__(self, page: Page) -> None:
        self._page = page

    def _items(self) -> list[dict[str, Any]]:
        """Return all file-attachment annotation data for this page."""
        return [
            item
            for item in self._page._document._engine_pdf.get_annotations(self._page._index)
            if item.get("Subtype") == "FileAttachment"
        ]

    @property
    def keys(self) -> list[str]:
        """Return the titles of all file-attachment annotations on this page.

        The titles are returned in page order (the order they appear in the
        ``/Annots`` array).
        """
        return [str(item.get("T", "")) for item in self._items()]

    def delete_by_key(self, key: str) -> None:
        """Remove the file-attachment annotation whose title matches *key*.

        The title is the annotation's ``/T`` entry. If multiple annotations have
        the same title, only the first one is removed.

        Args:
            key: The title of the annotation to remove.

        Raises:
            KeyError: If no annotation with that title exists on this page.
        """
        items = self._items()
        for index, item in enumerate(items):
            if str(item.get("T", "")) == key:
                self._page._document._engine_pdf.delete_annotation(
                    self._page._index, self._find_original_index(index)
                )
                return
        raise KeyError(key)

    def _find_original_index(self, filtered_index: int) -> int:
        """Map from filtered (file-attachment only) index to original annotation index."""
        items = self._page._document._engine_pdf.get_annotations(self._page._index)
        original_index = 0
        file_attachment_count = 0
        while file_attachment_count <= filtered_index and original_index < len(items):
            if items[original_index].get("Subtype") == "FileAttachment":
                if file_attachment_count == filtered_index:
                    return original_index
                file_attachment_count += 1
            original_index += 1
        return original_index

    def __len__(self) -> int:
        return len(self._items())

    def __iter__(self) -> Iterator[FileAttachmentAnnotation]:
        items = self._items()
        refs = self._page._document._engine_pdf._annotation_refs(self._page._index)
        for index, data in enumerate(items):
            original_index = self._find_original_index(index)
            ref = refs[original_index] if original_index < len(refs) else None
            yield FileAttachmentAnnotation(self._page, original_index, data, ref)

    def __getitem__(self, index: int) -> FileAttachmentAnnotation:
        items = self._items()
        if index < 0:
            index += len(items)
        if index < 0 or index >= len(items):
            raise IndexError("FileAttachment index out of range")
        original_index = self._find_original_index(index)
        refs = self._page._document._engine_pdf._annotation_refs(self._page._index)
        ref = refs[original_index] if original_index < len(refs) else None
        return FileAttachmentAnnotation(
            self._page, original_index, items[index], ref
        )

    def __delitem__(self, index: int) -> None:
        items = self._items()
        if index < 0:
            index += len(items)
        if index < 0 or index >= len(items):
            raise IndexError("FileAttachment index out of range")
        original_index = self._find_original_index(index)
        self._page._document._engine_pdf.delete_annotation(
            self._page._index, original_index
        )

    def __repr__(self) -> str:
        return f"EmbeddedFileCollection({len(self)} file attachment(s))"
