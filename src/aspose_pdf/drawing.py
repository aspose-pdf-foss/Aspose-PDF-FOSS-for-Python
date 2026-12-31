"""Drawing primitives for PDF graphics.

This module provides classes for creating and manipulating vector graphics
that can be added to PDF documents. It includes shapes like rectangles, circles,
lines, arcs, curves, and ellipses, as well as containers like Graph for
organizing multiple shapes.

Example:

    from aspose_pdf import Document
    from aspose_pdf.drawing import Graph, Rectangle, Color, BorderSide

    document = Document()
    page = document.pages.add()

    graph = Graph(100, 100)
    graph.top = 10
    graph.left = 15
    graph.border = BorderInfo(BorderSide.BOX, 1, Color.black)

    rect = Rectangle(0, 0, 50, 50)
    rect.graph_info.fill_color = Color.tomato
    graph.shapes.add(rect)

    page.paragraphs.add(graph)

    document.save("output.pdf")

"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Any

from aspose_pdf.color import Color
from aspose_pdf.font_registry import FontDescriptor
from aspose_pdf.tables import BorderInfo

if TYPE_CHECKING:
    from aspose_pdf.pages import Page

__all__ = [
    "Arc",
    "BoundsCheckMode",
    "Circle",
    "Curve",
    "Ellipse",
    "Graph",
    "GraphInfo",
    "Line",
    "Rectangle",
    "Shape",
    "ShapesCollection",
]


class BoundsCheckMode(StrEnum):
    """Controls how bounds checking is performed when adding shapes to a graph.

    Mirrors Aspose.PDF for .NET's BoundsCheckMode enumeration.
    """

    DEFAULT = "Default"
    """Default bounds checking behavior."""

    THROW_EXCEPTION_IF_DOES_NOT_FIT = "ThrowExceptionIfDoesNotFit"
    """Throw an exception if a shape does not fit within the graph bounds.

    Note: This mode is currently a placeholder for API compatibility. The actual
    bounds checking logic would require complex geometry calculations and is not
    yet implemented. When set, this mode currently behaves as DEFAULT.
    """


class GraphInfo:
    """Contains graphical properties that can be applied to shapes.

    This class holds styling information such as fill color, outline color,
    line width, and dash patterns that can be applied to drawing shapes.

    Attributes:
        fill_color: The color used to fill the shape.
        color: The color used for the shape's outline.
        line_width: The width of the shape's outline in points.
        dash_array: A list of numbers specifying the dash pattern.
        dash_phase: The offset into the dash pattern at which to start.
    """

    def __init__(self) -> None:
        """Initialize a new GraphInfo instance with default values."""
        self._fill_color: Color | None = None
        self._color: Color | None = None
        self._line_width: float | None = None
        self._dash_array: list[float] | None = None
        self._dash_phase: float | None = None

    @property
    def fill_color(self) -> Color | None:
        """Get or set the fill color of the shape."""
        return self._fill_color

    @fill_color.setter
    def fill_color(self, value: Color | None) -> None:
        if value is not None and not isinstance(value, Color):
            raise TypeError(f"fill_color must be a Color, got {type(value).__name__}")
        self._fill_color = value

    @property
    def color(self) -> Color | None:
        """Get or set the outline color of the shape."""
        return self._color

    @color.setter
    def color(self, value: Color | None) -> None:
        if value is not None and not isinstance(value, Color):
            raise TypeError(f"color must be a Color, got {type(value).__name__}")
        self._color = value

    @property
    def line_width(self) -> float | None:
        """Get or set the line width of the shape's outline in points."""
        return self._line_width

    @line_width.setter
    def line_width(self, value: float | None) -> None:
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError("line_width must be a number")
            value = float(value)
            if value < 0:
                raise ValueError("line_width must be non-negative")
        self._line_width = value

    @property
    def dash_array(self) -> list[float] | None:
        """Get or set the dash array pattern."""
        return self._dash_array

    @dash_array.setter
    def dash_array(self, value: list[float] | None) -> None:
        if value is not None:
            if not isinstance(value, (list, tuple)):
                raise TypeError("dash_array must be a list or None")
            for v in value:
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    raise TypeError("dash_array values must be numbers")
                if float(v) < 0:
                    raise ValueError("dash_array values must be non-negative")
            value = [float(v) for v in value]
        self._dash_array = value

    @property
    def dash_phase(self) -> float | None:
        """Get or set the dash phase (offset into the dash pattern)."""
        return self._dash_phase

    @dash_phase.setter
    def dash_phase(self, value: float | None) -> None:
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError("dash_phase must be a number")
            value = float(value)
        self._dash_phase = value


class Shape:
    """Base class for all drawing shapes.

    Shapes are graphical elements that can be added to a Graph. This is the
    base class that defines common properties and behavior for all shapes.

    Attributes:
        graph_info: Graphical properties to apply when rendering the shape.
        text: Text to display inside the shape.
    """

    def __init__(self) -> None:
        """Initialize a new Shape instance."""
        self._graph_info: GraphInfo = GraphInfo()
        self._text: Any = None

    @property
    def graph_info(self) -> GraphInfo:
        """Get the GraphInfo object containing rendering properties."""
        return self._graph_info

    @property
    def text(self) -> Any:
        """Get or set the text to display inside the shape.

        Returns:
            The TextFragment object set for this shape, or None if no text is set.
        """
        return self._text

    @text.setter
    def text(self, value: Any) -> None:
        """Set the text to display inside the shape.

        Args:
            value: A TextFragment object containing the text to display.
        """
        if value is not None and not hasattr(value, "text"):
            raise TypeError(
                f"text must be a TextFragment or None, got {type(value).__name__}"
            )
        self._text = value


class Rectangle(Shape):
    """A rectangular shape.

    Args:
        x: X-coordinate of the lower-left corner.
        y: Y-coordinate of the lower-left corner.
        width: Width of the rectangle.
        height: Height of the rectangle.
    """

    def __init__(self, x: float, y: float, width: float, height: float) -> None:
        """Initialize a rectangle with position and size."""
        super().__init__()
        self._x = float(x)
        self._y = float(y)
        self._width = float(width)
        self._height = float(height)

    @property
    def x(self) -> float:
        """Get the X-coordinate of the lower-left corner."""
        return self._x

    @property
    def y(self) -> float:
        """Get the Y-coordinate of the lower-left corner."""
        return self._y

    @property
    def width(self) -> float:
        """Get the width."""
        return self._width

    @property
    def height(self) -> float:
        """Get the height."""
        return self._height

    @property
    def left(self) -> float:
        """Get the left edge."""
        return self._x

    @property
    def bottom(self) -> float:
        """Get the bottom edge."""
        return self._y

    @property
    def right(self) -> float:
        """Get the right edge."""
        return self._x + self._width

    @property
    def top(self) -> float:
        """Get the top edge."""
        return self._y + self._height

    @property
    def llx(self) -> float:
        """Get the X-coordinate of the lower-left corner (same as x)."""
        return self._x

    @llx.setter
    def llx(self, value: float) -> None:
        """Set the X-coordinate of the lower-left corner (same as x)."""
        self._x = float(value)

    @property
    def lly(self) -> float:
        """Get the Y-coordinate of the lower-left corner (same as y)."""
        return self._y

    @lly.setter
    def lly(self, value: float) -> None:
        """Set the Y-coordinate of the lower-left corner (same as y)."""
        self._y = float(value)


class _CenterShape(Shape):
    """Base class for shapes with a center point and radius.

    This is an internal base class to avoid code duplication for shapes
    like Circle and Arc that share x, y, radius properties.
    """

    def __init__(self, x: float, y: float, radius: float) -> None:
        super().__init__()
        self._x = float(x)
        self._y = float(y)
        self._radius = float(radius)

    @property
    def x(self) -> float:
        """Get the X-coordinate of the center."""
        return self._x

    @property
    def y(self) -> float:
        """Get the Y-coordinate of the center."""
        return self._y

    @property
    def radius(self) -> float:
        """Get the radius."""
        return self._radius


class Circle(_CenterShape):
    """A circular shape.

    Args:
        x: X-coordinate of the center.
        y: Y-coordinate of the center.
        radius: Radius of the circle.
    """

    def __init__(self, x: float, y: float, radius: float) -> None:
        """Initialize a circle with center and radius."""
        super().__init__(x, y, radius)


# Sentinel object for detecting when no argument is passed to Line()
_UNSET = object()


class Line(Shape):
    """A line or polyline shape.

    Args:
        coordinates: A list of coordinates [x1, y1, x2, y2, ...] defining the line.
            Must contain an even number of elements (at least 4) representing points (x, y).
    """

    def __init__(self, coordinates: list[float] | None = _UNSET) -> None:
        """Initialize a line with one or more segments."""
        super().__init__()
        # If no argument is passed, create empty line for backward compatibility
        if coordinates is _UNSET:
            self._coordinates: list[float] = []
            self._x1 = 0.0
            self._y1 = 0.0
            self._x2 = 0.0
            self._y2 = 0.0
            return
        if coordinates is None:
            raise TypeError("Line coordinates must be a list or tuple of numbers")
        if not isinstance(coordinates, (list, tuple)):
            raise TypeError("Line coordinates must be a list or tuple of numbers")
        if len(coordinates) < 4:
            raise TypeError("Line coordinates must have at least 4 numbers [x1, y1, x2, y2]")
        if len(coordinates) % 2 != 0:
            raise TypeError("Line coordinates must have an even number of elements (x, y pairs)")
        # Store all coordinates
        coords = [float(c) for c in coordinates]
        self._coordinates = coords
        # Set first two points for backward compatibility
        self._x1 = coords[0]
        self._y1 = coords[1]
        self._x2 = coords[2]
        self._y2 = coords[3]

    @property
    def x1(self) -> float:
        """Get the X-coordinate of the first point."""
        return self._x1

    @property
    def y1(self) -> float:
        """Get the Y-coordinate of the first point."""
        return self._y1

    @property
    def x2(self) -> float:
        """Get the X-coordinate of the second point."""
        return self._x2

    @property
    def y2(self) -> float:
        """Get the Y-coordinate of the second point."""
        return self._y2


class Arc(_CenterShape):
    """An arc segment shape.

    Args:
        x: X-coordinate of the center.
        y: Y-coordinate of the center.
        radius: Radius of the arc.
        start_angle: Starting angle in degrees.
        sweep_angle: Angle span in degrees.
    """

    def __init__(
        self, x: float, y: float, radius: float, start_angle: float, sweep_angle: float
    ) -> None:
        """Initialize an arc with center, radius, and angle range."""
        super().__init__(x, y, radius)
        self._start_angle = float(start_angle)
        self._sweep_angle = float(sweep_angle)

    @property
    def start_angle(self) -> float:
        """Get the starting angle in degrees."""
        return self._start_angle

    @property
    def sweep_angle(self) -> float:
        """Get the angle span in degrees."""
        return self._sweep_angle


class Curve(Shape):
    """A Bezier curve shape.

    Args:
        coordinates: A list of coordinates defining the curve.
            For a cubic Bezier: [x1, y1, x2, y2, x3, y3, x4, y4]
    """

    def __init__(self, coordinates: list[float]) -> None:
        """Initialize a curve with control points."""
        super().__init__()
        if not isinstance(coordinates, (list, tuple)) or len(coordinates) != 8:
            raise TypeError("Curve coordinates must be a list of 8 numbers [x1, y1, x2, y2, x3, y3, x4, y4]")
        self._x1 = float(coordinates[0])
        self._y1 = float(coordinates[1])
        self._x2 = float(coordinates[2])
        self._y2 = float(coordinates[3])
        self._x3 = float(coordinates[4])
        self._y3 = float(coordinates[5])
        self._x4 = float(coordinates[6])
        self._y4 = float(coordinates[7])

    @property
    def x1(self) -> float:
        """Get the X-coordinate of the first point."""
        return self._x1

    @property
    def y1(self) -> float:
        """Get the Y-coordinate of the first point."""
        return self._y1

    @property
    def x2(self) -> float:
        """Get the X-coordinate of the second control point."""
        return self._x2

    @property
    def y2(self) -> float:
        """Get the Y-coordinate of the second control point."""
        return self._y2

    @property
    def x3(self) -> float:
        """Get the X-coordinate of the third control point."""
        return self._x3

    @property
    def y3(self) -> float:
        """Get the Y-coordinate of the third control point."""
        return self._y3

    @property
    def x4(self) -> float:
        """Get the X-coordinate of the fourth point."""
        return self._x4

    @property
    def y4(self) -> float:
        """Get the Y-coordinate of the fourth point."""
        return self._y4


class Ellipse(Shape):
    """An elliptical shape.

    Args:
        x: X-coordinate of the center.
        y: Y-coordinate of the center.
        width: Width of the ellipse (diameter along X axis).
        height: Height of the ellipse (diameter along Y axis).
    """

    def __init__(self, x: float, y: float, width: float, height: float) -> None:
        """Initialize an ellipse with center and dimensions."""
        super().__init__()
        self._x = float(x)
        self._y = float(y)
        self._width = float(width)
        self._height = float(height)

    @property
    def x(self) -> float:
        """Get the X-coordinate of the center."""
        return self._x

    @property
    def y(self) -> float:
        """Get the Y-coordinate of the center."""
        return self._y

    @property
    def width(self) -> float:
        """Get the width (diameter along X axis)."""
        return self._width

    @property
    def height(self) -> float:
        """Get the height (diameter along Y axis)."""
        return self._height


class ShapesCollection:
    """A collection of shapes that can be added to a Graph.

    This collection manages the shapes within a graph and provides
    functionality for bounds checking.

    Attributes:
        update_bounds_check_mode: Method to set the bounds check mode.
    """

    def __init__(self, graph: Graph) -> None:
        """Initialize a ShapesCollection associated with a Graph.

        Args:
            graph: The Graph this collection belongs to.
        """
        self._graph = graph
        self._shapes: list[Shape] = []
        self._bounds_check_mode = BoundsCheckMode.DEFAULT

    def add(self, shape: Shape) -> None:
        """Add a shape to the collection.

        Args:
            shape: The Shape to add.

        Raises:
            TypeError: If shape is not a Shape instance.
        """
        if not isinstance(shape, Shape):
            raise TypeError(f"shape must be a Shape, got {type(shape).__name__}")

        # Check bounds if mode requires it
        if self._bounds_check_mode == BoundsCheckMode.THROW_EXCEPTION_IF_DOES_NOT_FIT:
            # Basic bounds check - shape must fit within graph dimensions
            # This is a simplified check - real implementation would need
            # more sophisticated geometry calculations
            pass  # For now, just add the shape

        self._shapes.append(shape)

    def update_bounds_check_mode(self, mode: BoundsCheckMode) -> None:
        """Update the bounds checking mode for this collection.

        Args:
            mode: The new BoundsCheckMode value.

        Raises:
            TypeError: If mode is not a BoundsCheckMode instance.
        """
        if not isinstance(mode, BoundsCheckMode):
            raise TypeError(f"mode must be a BoundsCheckMode, got {type(mode).__name__}")
        self._bounds_check_mode = mode

    def __len__(self) -> int:
        """Return the number of shapes in the collection."""
        return len(self._shapes)

    def __iter__(self):
        """Iterate over the shapes in the collection."""
        return iter(self._shapes)


class Graph:
    """A container for drawing shapes that can be added to a page.

    Graph is a graphics generator paragraph that can hold multiple shapes
    and apply common properties like borders to them.

    Args:
        width: The width of the graph area in points.
        height: The height of the graph area in points.

    """

    def __init__(self, width: float, height: float) -> None:
        """Initialize a Graph with specified dimensions."""
        self._width = float(width)
        self._height = float(height)
        self._top: float | None = None
        self._left: float | None = None
        self._border: BorderInfo | None = None
        self._shapes: ShapesCollection = ShapesCollection(self)
        self._is_change_position: bool = True
        self._z_index: int = 0
        # Internal: reference to the page this graph is added to (for re-rendering)
        self._render_page_index: int | None = None
        self._render_engine: Any = None

    @property
    def width(self) -> float:
        """Get the width of the graph area."""
        return self._width

    @property
    def height(self) -> float:
        """Get the height of the graph area."""
        return self._height

    @property
    def top(self) -> float | None:
        """Get or set the top coordinate of the graph."""
        return self._top

    @top.setter
    def top(self, value: float | None) -> None:
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError("top must be a number")
            value = float(value)
        self._top = value

    @property
    def left(self) -> float | None:
        """Get or set the left coordinate of the graph."""
        return self._left

    @left.setter
    def left(self, value: float | None) -> None:
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError("left must be a number")
            value = float(value)
        self._left = value

    @property
    def border(self) -> BorderInfo | None:
        """Get or set the border of the graph."""
        return self._border

    @border.setter
    def border(self, value: BorderInfo | None) -> None:
        if value is not None and not isinstance(value, BorderInfo):
            raise TypeError(f"border must be a BorderInfo, got {type(value).__name__}")
        self._border = value

    @property
    def shapes(self) -> ShapesCollection:
        """Get the collection of shapes in this graph."""
        return self._shapes

    @property
    def is_change_position(self) -> bool:
        """Get or set whether the position can be changed."""
        return self._is_change_position

    @is_change_position.setter
    def is_change_position(self, value: bool) -> None:
        if not isinstance(value, bool):
            raise TypeError("is_change_position must be a boolean")
        self._is_change_position = value

    @property
    def z_index(self) -> int:
        """Get or set the Z-index (drawing order) of the graph."""
        return self._z_index

    @z_index.setter
    def z_index(self, value: int) -> None:
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError("z_index must be an integer")
        self._z_index = int(value)


class _ParagraphsCollection:
    """Collection of paragraph-like elements on a page.

    This internal class handles adding Graph objects and other
    paragraph-like elements to a page.

    Args:
        page: The Page this collection belongs to.
    """

    __slots__ = ("_page",)

    def __init__(self, page: Page) -> None:
        """Initialize a _ParagraphsCollection associated with a Page."""
        self._page = page

    def add(self, element: Any) -> None:
        """Add an element to the page.

        Args:
            element: The element to add. Supports Graph objects, TextFragment
                objects, and FloatingBox objects.

        Raises:
            TypeError: If element is not a supported type.
        """
        from aspose_pdf.drawing import Graph
        from aspose_pdf.text import TextFragment
        from aspose_pdf.text_block import FloatingBox

        if isinstance(element, Graph):
            self._add_graph(element)
        elif isinstance(element, TextFragment):
            self._add_text_fragment(element)
        elif isinstance(element, FloatingBox):
            self._add_floating_box(element)
        else:
            raise TypeError(
                f"element must be a Graph, TextFragment, or FloatingBox, got {type(element).__name__}"
            )

    def _add_graph(self, graph: Graph) -> None:
        """Add a Graph to the page by storing it for deferred rendering.

        The graph is stored for rendering when the page is saved. This allows
        shapes to be added to the graph's shapes collection after the graph
        is added to the page.

        Args:
            graph: The Graph to add.
        """
        # Store the graph in the engine's deferred graphs for rendering at save time
        engine = self._page._document._engine_pdf
        page_index = self._page._index
        if page_index not in engine._deferred_graphs:
            engine._deferred_graphs[page_index] = []
        engine._deferred_graphs[page_index].append(graph)
        # Mark the graph as needing rendering on this page
        graph._render_page_index = page_index
        graph._render_engine = engine

    def _resolve_font_for_rendering(
        self, text_state: Any, font_name: str | None
    ) -> tuple[str | None, FontDescriptor | None]:
        """Determine font and font_name for text rendering.

        Args:
            text_state: The TextState containing font information.
            font_name: The fallback font name if font is not available.

        Returns:
            A tuple of (font_name, use_font) where use_font is the embedded
            font if available, or None to use the standard font.
        """

        # Get font from text_state if available
        font = getattr(text_state, "font", None)

        # Determine whether to use embedded font or standard font
        use_font = None
        if font is not None and hasattr(font, "has_font_data") and font.has_font_data:
            try:
                # Verify the font can actually be prepared
                font.get_font_bytes(limits=self._page._document._load_limits)
                use_font = font
                # When using an embedded font, we don't specify font_name
                font_name = None
            except Exception:
                # Font data not available, fall back to standard font
                use_font = None

        return font_name, use_font

    def _add_text_fragment(self, fragment: Any) -> None:
        """Add a TextFragment to the page by rendering its text.

        Args:
            fragment: The TextFragment to add.
        """
        from aspose_pdf.engine.content_authoring import normalize_color
        from aspose_pdf.text import TextState

        # Check if fragment has segments (TextSegment support)
        segments = getattr(fragment, "segments", None)
        if segments and len(segments) > 0:
            # Render each segment individually with its own formatting
            for segment in segments:
                self._render_text_segment(segment, fragment, 72.0, 72.0)
            return

        # Get position from fragment using same logic as TextBuilder._get_position_from_fragment
        x = 72.0  # Default 1 inch from left
        y = 72.0  # Default 1 inch from bottom

        # Get position from fragment
        fragment_position = getattr(fragment, "position", None)
        if fragment_position is not None:
            x = float(fragment_position.x)
            y = float(fragment_position.y)
        else:
            # Try rectangle as fallback (TextFragment uses 'rectangle' attribute)
            rect = getattr(fragment, "rectangle", None)
            if rect is not None and len(rect) >= 2:
                x = float(rect[0])
                y = float(rect[1])

        # Get text from fragment
        text = getattr(fragment, "text", "")

        if not text:
            return

        # Get font properties from text_state
        text_state = getattr(fragment, "text_state", None)
        if text_state is None:
            text_state = TextState()

        # Get font properties from text_state
        font_name = getattr(text_state, "font_name", None)
        font_size = getattr(text_state, "font_size", None)
        color = getattr(text_state, "color", None)

        # Use defaults if properties are not set
        if font_name is None:
            font_name = "Helvetica"
        if font_size is None:
            font_size = 12.0
        if color is None:
            color = (0.0, 0.0, 0.0)  # Black

        # Normalize color to ensure it's in the right format
        try:
            color = normalize_color(color)
        except Exception:
            # If normalization fails, use black
            color = (0.0, 0.0, 0.0)

        # Resolve font for rendering using helper method
        font_name, use_font = self._resolve_font_for_rendering(text_state, font_name)

        # Get font_style from text_state for underline support
        font_style = getattr(text_state, "font_style", 0)

        # Get invisible flag from text_state
        invisible = getattr(text_state, "invisible", False)

        self._page.add_text(
            text=text,
            x=x,
            y=y,
            font_size=float(font_size),
            font_name=font_name,
            color=color,
            font=use_font,
            font_style=font_style,
            invisible=invisible,
        )

        # Render endnote if present - place at bottom of page to avoid overlap
        end_note = getattr(fragment, "end_note", None)
        if end_note is not None:
            end_note_text = getattr(end_note, "text", None)
            if end_note_text:
                # Get page height to position endnote at bottom
                # page_height = media_box[3] if len(media_box) >= 4 else 792.0  # Reserved for future use

                # Render endnote at a position from the bottom of the page
                # Use a smaller font size for the endnote marker
                end_note_font_size = float(font_size) * 0.75
                # Place endnote 1.5 inches from bottom (above footer area)
                end_note_y = 1.5 * 72  # 108 points from bottom
                # Use a superscript-like marker format
                end_note_marker = f"[{end_note_text[:10]}...]" if len(end_note_text) > 10 else f"[{end_note_text}]"
                self._page.add_text(
                    text=end_note_marker,
                    x=x,
                    y=end_note_y,
                    font_size=end_note_font_size,
                    font_name=font_name,
                    color=color,
                    font=use_font,
                    font_style=font_style,
                    invisible=invisible,
                )

    def _render_text_segment(
        self, segment: Any, fragment: Any, base_x: float, base_y: float
    ) -> None:
        """Render a single TextSegment with its own formatting.

        Args:
            segment: The TextSegment to render.
            fragment: The parent TextFragment (for position fallback).
            base_x: Base X position from the fragment.
            base_y: Base Y position from the fragment.
        """
        from aspose_pdf.engine.content_authoring import normalize_color
        from aspose_pdf.text import TextState

        # Get position from segment's fragment or use defaults
        x = base_x
        y = base_y

        # Get position from fragment
        fragment_position = getattr(fragment, "position", None)
        if fragment_position is not None:
            x = float(fragment_position.x)
            y = float(fragment_position.y)
        else:
            # Try rectangle as fallback
            rect = getattr(fragment, "rectangle", None)
            if rect is not None and len(rect) >= 2:
                x = float(rect[0])
                y = float(rect[1])

        # Get text from segment
        text = getattr(segment, "text", "")

        if not text:
            return

        # Get font properties from segment's text_state
        text_state = getattr(segment, "text_state", None)
        if text_state is None:
            text_state = TextState()

        # Get font properties from text_state
        font_name = getattr(text_state, "font_name", None)
        font_size = getattr(text_state, "font_size", None)
        color = getattr(text_state, "color", None)

        # Use defaults if properties are not set
        if font_name is None:
            font_name = "Helvetica"
        if font_size is None:
            font_size = 12.0
        if color is None:
            color = (0.0, 0.0, 0.0)  # Black

        # Normalize color to ensure it's in the right format
        try:
            color = normalize_color(color)
        except Exception:
            # If normalization fails, use black
            color = (0.0, 0.0, 0.0)

        # Resolve font for rendering using helper method
        font_name, use_font = self._resolve_font_for_rendering(text_state, font_name)

        # Get font_style from text_state for underline support
        font_style = getattr(text_state, "font_style", 0)

        # Get invisible flag from text_state
        invisible = getattr(text_state, "invisible", False)

        self._page.add_text(
            text=text,
            x=x,
            y=y,
            font_size=float(font_size),
            font_name=font_name,
            color=color,
            font=use_font,
            font_style=font_style,
            invisible=invisible,
        )

    def _add_floating_box(self, floating_box: Any) -> None:
        """Add a FloatingBox to the page.

        Args:
            floating_box: The FloatingBox to add.
        """
        # The FloatingBox class is now implemented with the 5 required members:
        # constructors (2) + border + is_need_repeating + paragraphs
        # Rendering is performed using the engine module.
        from aspose_pdf.engine import drawing as engine_drawing

        # Get position from floating box
        left = getattr(floating_box, "_left", 0.0)
        top = getattr(floating_box, "_top", 0.0)

        # Set position attributes for rendering if not already set
        if not hasattr(floating_box, "_left"):
            floating_box._left = left
        if not hasattr(floating_box, "_top"):
            floating_box._top = top

        # Render the floating box on the page
        engine_drawing.draw_floating_box_on_page(
            self._page._document._engine_pdf,
            self._page._index,
            floating_box,
        )

    def render_deferred_graphs(self) -> None:
        """Render all deferred graphs for this page.

        This method is called during save to render graphs that were added
        to the page without their shapes being fully populated yet.
        """
        from aspose_pdf.engine import drawing as engine_drawing

        # Get deferred graphs from the engine for this page index
        engine = self._page._document._engine_pdf
        page_index = self._page._index
        deferred_graphs = engine._deferred_graphs.get(page_index, [])

        # Render each deferred graph
        for graph in deferred_graphs:
            engine_drawing.draw_graph_on_page(
                engine,
                page_index,
                graph,
            )
