"""Engine functions for drawing graphics on PDF pages."""

from __future__ import annotations

from typing import Any


def _top_to_pdf_y(top: float, height: float, page_rect: tuple[float, float, float, float]) -> float:
    """Convert Aspose.PDF .NET 'top' coordinate to PDF y-coordinate.

    Aspose.PDF .NET uses a top-left coordinate system (y increases downward),
    while PDF uses a bottom-left coordinate system (y=0 at bottom).
    This converts the 'top' position (distance from top of page) to the
    PDF y-coordinate (distance from bottom of page).

    Args:
        top: Distance from top of page in points (Aspose.PDF .NET style).
        height: Height of the object being drawn.
        page_rect: The page's MediaBox as (x0, y0, x1, y1).

    Returns:
        The y-coordinate in PDF coordinate system.
    """
    page_height = abs(page_rect[3] - page_rect[1])
    # top is distance from top, so PDF y = page_height - top - height
    return page_height - top - height


def _draw_shape_text(
    engine: Any,
    page_index: int,
    shape: Any,
    center_x: float,
    center_y: float,
) -> None:
    """Draw text centered inside a shape.

    Args:
        engine: The PDF engine instance.
        page_index: The zero-based page index.
        shape: The shape object with text to draw.
        center_x: X-coordinate of the center of the shape.
        center_y: Y-coordinate of the center of the shape.
    """
    text_fragment = shape.text
    if text_fragment is None:
        return

    # Get text content
    text = getattr(text_fragment, "text", "")
    if not text or not str(text).strip():
        return

    # Get font properties from text_fragment's text_state
    font_name = None
    font_size = 12.0
    text_color = (0.0, 0.0, 0.0)

    text_state = getattr(text_fragment, "text_state", None)
    if text_state is not None:
        font_name = getattr(text_state, "font_name", None)
        font_size = getattr(text_state, "font_size", 12.0) or 12.0
        # Color can be a Color object or tuple
        color = getattr(text_state, "color", None)
        if color is not None:
            if isinstance(color, tuple) and len(color) == 3:
                text_color = color
            # Try to get RGB values from Color object
            elif hasattr(color, "_red") and hasattr(color, "_green") and hasattr(color, "_blue"):
                text_color = (
                    getattr(color, "_red", 0.0) or 0.0,
                    getattr(color, "_green", 0.0) or 0.0,
                    getattr(color, "_blue", 0.0) or 0.0,
                )

    # Normalize color
    try:
        from aspose_pdf.engine.content_authoring import normalize_color
        color = normalize_color(text_color)
    except Exception:
        color = (0.0, 0.0, 0.0)

    # Use center of shape for text position (centered)
    x = center_x
    y = center_y

    # Add text to page
    engine.add_text_to_page(
        page_index,
        text=str(text),
        x=float(x),
        y=float(y),
        font_name=str(font_name) if font_name else None,
        font_size=float(font_size),
        color=color,
    )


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
        # Calculate position: in PDF, y=0 is bottom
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
    # Handle Curve (must check x3 before Line, as Curve also has x1, x2)
    elif hasattr(shape, 'x3'):
        _draw_curve(engine, page_index, shape, graph_left, graph_top, graph_info_dict)
    # Handle Line
    elif hasattr(shape, 'x1') and hasattr(shape, 'x2'):
        _draw_line(engine, page_index, shape, graph_left, graph_top, graph_info_dict)
    # Handle Arc
    elif hasattr(shape, 'start_angle'):
        _draw_arc(engine, page_index, shape, graph_left, graph_top, graph_info_dict)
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
        if graph_info.dash_phase is not None:
            result["dash"] = (graph_info.dash_array, graph_info.dash_phase)
        else:
            result["dash"] = graph_info.dash_array
    elif graph_info.dash_phase is not None:
        result["dash"] = ([], graph_info.dash_phase)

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

    # Draw text if set (centered in rectangle)
    center_x = x + width / 2
    center_y = y + height / 2
    if hasattr(shape, "text") and shape.text is not None:
        _draw_shape_text(engine, page_index, shape, center_x, center_y)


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

    # Draw text if set (centered in circle)
    if hasattr(shape, "text") and shape.text is not None:
        _draw_shape_text(engine, page_index, shape, x, y)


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
    from aspose_pdf.paths import GraphicsPath

    path = GraphicsPath()

    # Handle empty line (backward compatibility with Line())
    # Line() creates an empty line with _coordinates = []
    if hasattr(shape, "_coordinates") and len(shape._coordinates) == 0:
        return

    # Handle single segment line (original format with x1, y1, x2, y2)
    if hasattr(shape, "_coordinates") and len(shape._coordinates) == 4:
        x1 = shape.x1 + graph_left
        y1 = shape.y1 + graph_top
        x2 = shape.x2 + graph_left
        y2 = shape.y2 + graph_top
        path.move_to(x1, y1)
        path.line_to(x2, y2)
    elif hasattr(shape, "_coordinates") and len(shape._coordinates) >= 6:
        # Handle polyline with 6+ coordinates (3+ points)
        points = []
        for i in range(0, len(shape._coordinates), 2):
            x = shape._coordinates[i] + graph_left
            y = shape._coordinates[i + 1] + graph_top
            points.append((x, y))
        if len(points) >= 2:
            path.polyline(points)
    else:
        # Fallback to x1, y1, x2, y2 for backward compatibility
        x1 = shape.x1 + graph_left
        y1 = shape.y1 + graph_top
        x2 = shape.x2 + graph_left
        y2 = shape.y2 + graph_top
        path.move_to(x1, y1)
        path.line_to(x2, y2)

    engine.draw_path_on_page(
        page_index,
        path,
        **graph_info_dict,
    )

    # Draw text if set (centered on the line)
    if hasattr(shape, "text") and shape.text is not None:
        if hasattr(shape, "_coordinates") and len(shape._coordinates) >= 6:
            # Calculate bounding box for polyline
            xs = [shape._coordinates[i] + graph_left for i in range(0, len(shape._coordinates), 2)]
            ys = [shape._coordinates[i + 1] + graph_top for i in range(0, len(shape._coordinates), 2)]
            center_x = (min(xs) + max(xs)) / 2
            center_y = (min(ys) + max(ys)) / 2
            width = max(xs) - min(xs)
            height = max(ys) - min(ys)
        else:
            center_x = (shape.x1 + graph_left + shape.x2 + graph_left) / 2
            center_y = (shape.y1 + graph_top + shape.y2 + graph_top) / 2
            width = abs(shape.x2 - shape.x1)
            height = abs(shape.y2 - shape.y1)
        # Ensure minimum size for text visibility
        if width < 50:
            width = 50
        if height < 30:
            height = 30
        _draw_shape_text(engine, page_index, shape, center_x, center_y)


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

    # Draw text if set (centered in the arc's bounding area)
    if hasattr(shape, "text") and shape.text is not None:
        _draw_shape_text(engine, page_index, shape, x, y)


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
    path.curve_to(x2, y2, x3, y3, x4, y4)

    engine.draw_path_on_page(
        page_index,
        path,
        **graph_info_dict,
    )

    # Draw text if set (centered in the curve's bounding area)
    if hasattr(shape, "text") and shape.text is not None:
        # Calculate approximate bounding box
        center_x = (x1 + x4) / 2
        center_y = (y1 + y4) / 2
        _draw_shape_text(engine, page_index, shape, center_x, center_y)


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

    # Draw text if set
    if hasattr(shape, "text") and shape.text is not None:
        _draw_shape_text(engine, page_index, shape, x, y)


def draw_floating_box_on_page(
    engine: Any,
    page_index: int,
    floating_box: Any,
) -> None:
    """Draw a FloatingBox on a page by rendering its border and content.

    Args:
        engine: The PDF engine instance.
        page_index: The zero-based page index.
        floating_box: The FloatingBox object to draw.
    """
    engine._ensure_not_disposed()
    engine._validate_page_index(page_index)

    # Get floating box properties
    left = getattr(floating_box, "_left", 0.0) if hasattr(floating_box, "_left") else 0.0
    top = getattr(floating_box, "_top", 0.0) if hasattr(floating_box, "_top") else 0.0
    width = getattr(floating_box, "_width", 0.0) if hasattr(floating_box, "_width") else 0.0
    height = getattr(floating_box, "_height", 0.0) if hasattr(floating_box, "_height") else 0.0
    is_need_repeating = getattr(floating_box, "_is_need_repeating", False)

    # Get page rectangle for coordinate conversion
    page_rect = engine.pages[page_index] if page_index < len(engine.pages) else (0.0, 0.0, 612.0, 792.0)

    # Build border path if border is set
    border = getattr(floating_box, "_border", None)
    if border is not None and border.border_side is not None:
        _draw_floating_box_border(engine, page_index, floating_box, left, top, width, height, is_need_repeating, page_rect)

    # Draw paragraphs content if any
    paragraphs = getattr(floating_box, "_paragraphs", [])
    if hasattr(paragraphs, "_items"):
        paragraphs = paragraphs._items
    if paragraphs:
        _draw_floating_box_paragraphs(
            engine, page_index, floating_box, left, top, width, height, paragraphs, is_need_repeating, page_rect
        )


def _draw_floating_box_border(
    engine: Any,
    page_index: int,
    floating_box: Any,
    left: float,
    top: float,
    width: float,
    height: float,
    is_need_repeating: bool,
    page_rect: tuple[float, float, float, float],
) -> None:
    """Draw the border of a FloatingBox.

    Args:
        engine: The PDF engine instance.
        page_index: The zero-based page index.
        floating_box: The FloatingBox object.
        left: The left position of the floating box.
        top: The top position of the floating box.
        width: The width of the floating box.
        height: The height of the floating box.
        is_need_repeating: Whether the box should repeat on subsequent pages.
        page_rect: The page's MediaBox as (x0, y0, x1, y1).
    """
    border = getattr(floating_box, "_border", None)
    if border is None or getattr(border, "border_side", None) is None:
        return

    # Determine border color and width
    border_color = getattr(border, "border_color", None)
    border_width = getattr(border, "border_width", 1.0) or 1.0

    if border_color is not None:
        from aspose_pdf.engine.content_authoring import normalize_color
        stroke_color = normalize_color(border_color)
    else:
        stroke_color = (0.0, 0.0, 0.0)

    # Determine which sides to draw based on border_side
    border_side = getattr(border, "border_side", None)

    # Draw rectangle outline if BOX or ALL
    if border_side in ("Box", "All"):
        from aspose_pdf.paths import GraphicsPath

        path = GraphicsPath()
        # Convert top from Aspose.PDF .NET (distance from top) to PDF y-coordinate
        # top is distance from top, so PDF y = page_height - top - height
        page_height = abs(page_rect[3] - page_rect[1])
        y_position = page_height - top - height

        # Apply repeating behavior: offset for repeating boxes
        if is_need_repeating:
            # When repeating, we could add visual cues like dashed lines or patterns
            # For now, we keep the same border but the is_need_repeating flag
            # affects the rendering logic in more complex scenarios
            pass

        path.rect(left, y_position, width, height)

        engine.draw_path_on_page(
            page_index,
            path,
            stroke_color=stroke_color,
            fill_color=None,
            line_width=border_width,
        )


def _draw_floating_box_paragraphs(
    engine: Any,
    page_index: int,
    floating_box: Any,
    left: float,
    top: float,
    width: float,
    height: float,
    paragraphs: list,
    is_need_repeating: bool,
    page_rect: tuple[float, float, float, float],
) -> None:
    """Draw the paragraphs inside a FloatingBox.

    Args:
        engine: The PDF engine instance.
        page_index: The zero-based page index.
        floating_box: The FloatingBox object.
        left: The left position of the floating box.
        top: The top position of the floating box.
        width: The width of the floating box.
        height: The height of the floating box.
        paragraphs: List of paragraphs to draw.
        is_need_repeating: Whether the box should repeat on subsequent pages.
        page_rect: The page's MediaBox as (x0, y0, x1, y1).
    """
    # Get page height for coordinate conversion
    page_height = abs(page_rect[3] - page_rect[1])

    # Convert top from Aspose.PDF .NET (distance from top) to PDF y-coordinate
    # top is distance from top, so PDF y = page_height - top - height
    pdf_y = page_height - top - height

    # Check if column_info is present and valid for multi-column layout
    column_info = getattr(floating_box, "_column_info", None)
    if column_info is not None:
        column_count = getattr(column_info, "column_count", 0)
        column_widths_str = getattr(column_info, "column_widths", "")
        column_spacing_str = getattr(column_info, "column_spacing", "")

        # Parse column widths and spacing
        column_widths = []
        if column_widths_str:
            try:
                column_widths = [float(w.strip()) for w in column_widths_str.split()]
            except (ValueError, TypeError):
                column_widths = []

        column_spacing = 0.0
        if column_spacing_str:
            try:
                column_spacing = float(column_spacing_str.strip())
            except (ValueError, TypeError):
                column_spacing = 0.0

        # If we have valid column settings, use multi-column layout
        if column_count > 1 and len(column_widths) >= column_count:
            # Calculate total column width and spacing
            total_columns_width = sum(column_widths[:column_count])
            total_spacing = (column_count - 1) * column_spacing

            # Calculate starting x position to center the columns
            total_width_needed = total_columns_width + total_spacing
            # If width is 0 (not set), use page's usable width for centering
            effective_width = width if width > 0 else (page_rect[2] - page_rect[0])
            column_start_x = left + (effective_width - total_width_needed) / 2

            # Pre-compute X positions for each column based on cumulative widths and spacing
            col_x = [column_start_x]
            for i in range(1, column_count):
                prev_width = column_widths[i - 1]
                col_x.append(col_x[i - 1] + prev_width + column_spacing)

            # Track y position for each column
            # Convert from Aspose.PDF .NET's top-based to PDF's bottom-based
            column_y = [pdf_y + height - 15.0] * column_count  # Start from top with padding
            line_height = 15.0  # Approximate line height

            # Draw each paragraph in its column (round-robin distribution)
            for i, paragraph in enumerate(paragraphs):
                if hasattr(paragraph, "text") and paragraph.text:
                    text = str(paragraph.text)
                    if not text.strip():
                        continue

                    # Determine which column this paragraph goes to
                    col_index = i % column_count

                    # Get text properties from paragraph
                    font_name = getattr(paragraph, "font_name", None) or "Helvetica"
                    font_size = getattr(paragraph, "font_size", 11.0) or 11.0
                    text_color = getattr(paragraph, "text_color", (0.0, 0.0, 0.0))

                    # Normalize color
                    try:
                        from aspose_pdf.engine.content_authoring import normalize_color
                        color = normalize_color(text_color)
                    except Exception:
                        color = (0.0, 0.0, 0.0)

                    # Position in the current column using pre-computed X
                    x = col_x[col_index] + 5.0  # Small margin from left

                    # Add text to page using the engine's text rendering
                    engine.add_text_to_page(
                        page_index,
                        text=text,
                        x=float(x),
                        y=float(column_y[col_index]),
                        font_name=str(font_name),
                        font_size=float(font_size),
                        color=color,
                    )

                    # Move y position down for next paragraph in this column
                    column_y[col_index] -= line_height
            return

    # Fallback: draw all paragraphs vertically (one below another)
    # Start 15 points below the top of the box (height - 15)
    # For a box at pdf_y (top of box), text baseline is at pdf_y + height - 15
    line_height = 15.0  # Approximate line height

    for paragraph in paragraphs:
        if hasattr(paragraph, "text") and paragraph.text:
            text = str(paragraph.text)
            if not text.strip():
                continue

            # Get text properties from paragraph
            font_name = getattr(paragraph, "font_name", None) or "Helvetica"
            font_size = getattr(paragraph, "font_size", 11.0) or 11.0
            text_color = getattr(paragraph, "text_color", (0.0, 0.0, 0.0))

            # Normalize color
            try:
                from aspose_pdf.engine.content_authoring import normalize_color
                color = normalize_color(text_color)
            except Exception:
                color = (0.0, 0.0, 0.0)

            # Apply position offset - convert to PDF coordinates
            # y = pdf_y + height - 15 places text baseline 15 points below top of box
            x = left + 5.0  # Small margin from left
            y = pdf_y + height - 15.0

            # Add text to page using the engine's text rendering
            engine.add_text_to_page(
                page_index,
                text=text,
                x=float(x),
                y=float(y),
                font_name=str(font_name),
                font_size=float(font_size),
                color=color,
            )

            # Move down for next paragraph by subtracting line_height from y position
            pdf_y -= line_height
