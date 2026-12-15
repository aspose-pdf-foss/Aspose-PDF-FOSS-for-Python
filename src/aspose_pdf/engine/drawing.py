"""Engine functions for drawing graphics on PDF pages."""

from __future__ import annotations

from typing import Any


def draw_graph_on_page(
    engine: Any,
    page_index: int,
    graph: Any,
) -> None:
    """Draw a Graph on a page by rendering its shapes.

    Args:
        engine: The PDF engine instance.
        page_index: The zero-based page index.
        graph: The Graph object to draw.
    """
    engine._ensure_not_disposed()
    engine._validate_page_index(page_index)

    # Get graph properties
    left = graph.left if graph.left is not None else 0.0
    top = graph.top if graph.top is not None else 0.0

    # Build border path if border is set
    if graph.border is not None:
        _draw_graph_border(engine, page_index, graph, left, top)

    # Draw each shape in the graph
    for shape in graph.shapes:
        _draw_shape(engine, page_index, shape, left, top)


def _draw_graph_border(
    engine: Any,
    page_index: int,
    graph: Any,
    left: float,
    top: float,
) -> None:
    """Draw the border of a Graph.

    Args:
        engine: The PDF engine instance.
        page_index: The zero-based page index.
        graph: The Graph object.
        left: The left position of the graph.
        top: The top position of the graph.
    """
    border = graph.border
    if border is None or border.border_side is None:
        return

    # Calculate graph rectangle
    width = graph.width
    height = graph.height

    # Determine border color and width
    border_color = border.border_color
    border_width = border.border_width or 1.0

    if border_color is not None:
        from aspose_pdf.engine.content_authoring import normalize_color
        stroke_color = normalize_color(border_color)
    else:
        stroke_color = (0.0, 0.0, 0.0)

    # Determine which sides to draw based on border_side
    border_side = border.border_side

    # Draw rectangle outline if BOX or ALL
    if border_side in ("Box", "All"):
        from aspose_pdf.paths import GraphicsPath

        path = GraphicsPath()
        # Calculate position: in PDF, y=0 is bottom, so we need to convert
        # Graph top/left are typically from top-left corner
        y_position = top  # This may need adjustment based on coordinate system
        path.rect(left, y_position, width, height)

        engine.draw_path_on_page(
            page_index,
            path,
            stroke_color=stroke_color,
            fill_color=None,
            line_width=border_width,
        )


def _draw_shape(
    engine: Any,
    page_index: int,
    shape: Any,
    graph_left: float,
    graph_top: float,
) -> None:
    """Draw a single shape within a graph.

    Args:
        engine: The PDF engine instance.
        page_index: The zero-based page index.
        shape: The Shape object to draw.
        graph_left: The left position of the parent graph.
        graph_top: The top position of the parent graph.
    """
    graph_info = shape.graph_info
    graph_info_dict = _get_graph_info_dict(graph_info)

    # Handle Rectangle
    if hasattr(shape, 'width') and hasattr(shape, 'height'):
        _draw_rectangle(engine, page_index, shape, graph_left, graph_top, graph_info_dict)
    # Handle Circle
    elif hasattr(shape, 'radius'):
        _draw_circle(engine, page_index, shape, graph_left, graph_top, graph_info_dict)
    # Handle Line
    elif hasattr(shape, 'x1') and hasattr(shape, 'x2'):
        _draw_line(engine, page_index, shape, graph_left, graph_top, graph_info_dict)
    # Handle Arc
    elif hasattr(shape, 'start_angle'):
        _draw_arc(engine, page_index, shape, graph_left, graph_top, graph_info_dict)
    # Handle Curve
    elif hasattr(shape, 'x3'):
        _draw_curve(engine, page_index, shape, graph_left, graph_top, graph_info_dict)
    # Handle Ellipse
    elif hasattr(shape, 'width') and hasattr(shape, 'height') and hasattr(shape, 'x'):
        # Check if it's an ellipse (has x, y, width, height but not a y property like Rectangle does)
        _draw_ellipse(engine, page_index, shape, graph_left, graph_top, graph_info_dict)


def _get_graph_info_dict(graph_info: Any) -> dict[str, Any]:
    """Convert GraphInfo to a dictionary for engine consumption.

    Args:
        graph_info: The GraphInfo object.

    Returns:
        Dictionary with rendering parameters.
    """
    from aspose_pdf.engine.content_authoring import normalize_color

    result: dict[str, Any] = {}

    if graph_info.fill_color is not None:
        result["fill_color"] = normalize_color(graph_info.fill_color)

    if graph_info.color is not None:
        result["stroke_color"] = normalize_color(graph_info.color)

    if graph_info.line_width is not None:
        result["line_width"] = graph_info.line_width

    if graph_info.dash_array is not None:
        result["dash"] = graph_info.dash_array

    if graph_info.dash_phase is not None:
        result["dash_phase"] = graph_info.dash_phase

    return result


def _draw_rectangle(
    engine: Any,
    page_index: int,
    shape: Any,
    graph_left: float,
    graph_top: float,
    graph_info_dict: dict[str, Any],
) -> None:
    """Draw a Rectangle shape.

    Args:
        engine: The PDF engine instance.
        page_index: The zero-based page index.
        shape: The Rectangle object.
        graph_left: The left position of the parent graph.
        graph_top: The top position of the parent graph.
        graph_info_dict: Dictionary with rendering parameters.
    """
    # For Rectangle, x,y is lower-left corner in PDF coordinates
    # We need to convert graph coordinates to page coordinates
    width = shape.width
    height = shape.height

    # Calculate position relative to graph origin
    x = shape.x + graph_left
    y = shape.y + graph_top

    from aspose_pdf.paths import GraphicsPath

    path = GraphicsPath()
    path.rect(x, y, width, height)

    engine.draw_path_on_page(
        page_index,
        path,
        **graph_info_dict,
    )


def _draw_circle(
    engine: Any,
    page_index: int,
    shape: Any,
    graph_left: float,
    graph_top: float,
    graph_info_dict: dict[str, Any],
) -> None:
    """Draw a Circle shape.

    Args:
        engine: The PDF engine instance.
        page_index: The zero-based page index.
        shape: The Circle object.
        graph_left: The left position of the parent graph.
        graph_top: The top position of the parent graph.
        graph_info_dict: Dictionary with rendering parameters.
    """
    x = shape.x + graph_left
    y = shape.y + graph_top
    radius = shape.radius

    from aspose_pdf.paths import GraphicsPath

    path = GraphicsPath()
    path.add_circle(x, y, radius)

    engine.draw_path_on_page(
        page_index,
        path,
        **graph_info_dict,
    )


def _draw_line(
    engine: Any,
    page_index: int,
    shape: Any,
    graph_left: float,
    graph_top: float,
    graph_info_dict: dict[str, Any],
) -> None:
    """Draw a Line shape.

    Args:
        engine: The PDF engine instance.
        page_index: The zero-based page index.
        shape: The Line object.
        graph_left: The left position of the parent graph.
        graph_top: The top position of the parent graph.
        graph_info_dict: Dictionary with rendering parameters.
    """
    x1 = shape.x1 + graph_left
    y1 = shape.y1 + graph_top
    x2 = shape.x2 + graph_left
    y2 = shape.y2 + graph_top

    from aspose_pdf.paths import GraphicsPath

    path = GraphicsPath()
    path.move_to(x1, y1)
    path.line_to(x2, y2)

    engine.draw_path_on_page(
        page_index,
        path,
        **graph_info_dict,
    )


def _draw_arc(
    engine: Any,
    page_index: int,
    shape: Any,
    graph_left: float,
    graph_top: float,
    graph_info_dict: dict[str, Any],
) -> None:
    """Draw an Arc shape.

    Args:
        engine: The PDF engine instance.
        page_index: The zero-based page index.
        shape: The Arc object.
        graph_left: The left position of the parent graph.
        graph_top: The top position of the parent graph.
        graph_info_dict: Dictionary with rendering parameters.
    """
    x = shape.x + graph_left
    y = shape.y + graph_top
    radius = shape.radius
    start_angle = shape.start_angle
    sweep_angle = shape.sweep_angle

    from aspose_pdf.paths import GraphicsPath

    path = GraphicsPath()
    path.add_arc(x - radius, y - radius, x + radius, y + radius, start_angle, sweep_angle)

    engine.draw_path_on_page(
        page_index,
        path,
        **graph_info_dict,
    )


def _draw_curve(
    engine: Any,
    page_index: int,
    shape: Any,
    graph_left: float,
    graph_top: float,
    graph_info_dict: dict[str, Any],
) -> None:
    """Draw a Curve (Bezier) shape.

    Args:
        engine: The PDF engine instance.
        page_index: The zero-based page index.
        shape: The Curve object.
        graph_left: The left position of the parent graph.
        graph_top: The top position of the parent graph.
        graph_info_dict: Dictionary with rendering parameters.
    """
    x1 = shape.x1 + graph_left
    y1 = shape.y1 + graph_top
    x2 = shape.x2 + graph_left
    y2 = shape.y2 + graph_top
    x3 = shape.x3 + graph_left
    y3 = shape.y3 + graph_top
    x4 = shape.x4 + graph_left
    y4 = shape.y4 + graph_top

    from aspose_pdf.paths import GraphicsPath

    path = GraphicsPath()
    path.move_to(x1, y1)
    path.cubic_to(x2, y2, x3, y3, x4, y4)

    engine.draw_path_on_page(
        page_index,
        path,
        **graph_info_dict,
    )


def _draw_ellipse(
    engine: Any,
    page_index: int,
    shape: Any,
    graph_left: float,
    graph_top: float,
    graph_info_dict: dict[str, Any],
) -> None:
    """Draw an Ellipse shape.

    Args:
        engine: The PDF engine instance.
        page_index: The zero-based page index.
        shape: The Ellipse object.
        graph_left: The left position of the parent graph.
        graph_top: The top position of the parent graph.
        graph_info_dict: Dictionary with rendering parameters.
    """
    x = shape.x + graph_left
    y = shape.y + graph_top
    width = shape.width
    height = shape.height

    from aspose_pdf.paths import GraphicsPath

    path = GraphicsPath()
    path.add_ellipse(x - width / 2, y - height / 2, width, height)

    engine.draw_path_on_page(
        page_index,
        path,
        **graph_info_dict,
    )
