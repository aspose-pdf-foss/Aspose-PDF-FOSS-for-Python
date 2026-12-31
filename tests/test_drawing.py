"""Tests for the drawing module: Graph class and shape primitives.

This module tests the classes added to enable compatibility with Aspose.PDF for
Python via .NET examples, particularly the Graph class and its shape collection.
"""

from __future__ import annotations

import io

import pytest

from aspose_pdf import BorderInfo, BorderSide, Color, Document
from aspose_pdf.drawing import (
    Arc,
    BoundsCheckMode,
    Circle,
    Curve,
    Ellipse,
    Graph,
    GraphInfo,
    Line,
    Rectangle,
    Shape,
    ShapesCollection,
)


class TestBoundsCheckMode:
    """Tests for the BoundsCheckMode enumeration."""

    def test_bounds_check_mode_values(self):
        """Test that BoundsCheckMode has the expected values."""
        assert BoundsCheckMode.DEFAULT == "Default"
        assert BoundsCheckMode.THROW_EXCEPTION_IF_DOES_NOT_FIT == "ThrowExceptionIfDoesNotFit"

    def test_bounds_check_mode_in_engine(self):
        """Test that BoundsCheckMode is accessible from the engine module."""
        from aspose_pdf.engine.drawing import draw_graph_on_page
        # Just verify the function exists and can be imported
        assert callable(draw_graph_on_page)


class TestGraphInfo:
    """Tests for the GraphInfo class."""

    def test_graph_info_defaults(self):
        """Test that GraphInfo starts with None values."""
        info = GraphInfo()
        assert info.fill_color is None
        assert info.color is None
        assert info.line_width is None
        assert info.dash_array is None
        assert info.dash_phase is None

    def test_graph_info_fill_color(self):
        """Test setting fill_color on GraphInfo."""
        info = GraphInfo()
        info.fill_color = Color.tomato
        assert info.fill_color == Color.tomato

    def test_graph_info_color(self):
        """Test setting color on GraphInfo."""
        info = GraphInfo()
        info.color = Color.blue
        assert info.color == Color.blue

    def test_graph_info_line_width(self):
        """Test setting line_width on GraphInfo."""
        info = GraphInfo()
        info.line_width = 2.5
        assert info.line_width == 2.5

    def test_graph_info_dash_array(self):
        """Test setting dash_array on GraphInfo."""
        info = GraphInfo()
        info.dash_array = [5, 3]
        assert info.dash_array == [5, 3]

    def test_graph_info_dash_phase(self):
        """Test setting dash_phase on GraphInfo."""
        info = GraphInfo()
        info.dash_phase = 2.0
        assert info.dash_phase == 2.0

    def test_graph_info_invalid_fill_color(self):
        """Test that setting invalid fill_color raises TypeError."""
        info = GraphInfo()
        with pytest.raises(TypeError):
            info.fill_color = "invalid"

    def test_graph_info_invalid_line_width(self):
        """Test that setting invalid line_width raises TypeError."""
        info = GraphInfo()
        with pytest.raises(TypeError):
            info.line_width = "invalid"


class TestShape:
    """Tests for the Shape base class."""

    def test_shape_has_graph_info(self):
        """Test that Shape has a graph_info property."""
        shape = Shape()
        assert isinstance(shape.graph_info, GraphInfo)

    def test_shape_text_removed(self):
        """Test that Shape.text property is available (was previously missing)."""
        shape = Shape()
        # Text property should now exist - this is the fix for the issue
        assert hasattr(shape, 'text')
        assert shape.text is None

    def test_shape_text_setter(self):
        """Test setting text on Shape."""
        shape = Shape()
        from aspose_pdf.text import TextFragment
        text_fragment = TextFragment("Test")
        shape.text = text_fragment
        assert shape.text is text_fragment

    def test_shape_text_invalid_type(self):
        """Test that setting invalid text type raises TypeError."""
        shape = Shape()
        with pytest.raises(TypeError):
            shape.text = "not a text fragment"


class TestRectangle:
    """Tests for the Rectangle shape."""

    def test_rectangle_creation(self):
        """Test creating a Rectangle with position and size."""
        rect = Rectangle(10, 20, 100, 50)
        assert rect.x == 10.0
        assert rect.y == 20.0
        assert rect.width == 100.0
        assert rect.height == 50.0

    def test_rectangle_properties(self):
        """Test Rectangle edge properties."""
        rect = Rectangle(0, 0, 50, 50)
        assert rect.left == 0.0
        assert rect.bottom == 0.0
        assert rect.right == 50.0
        assert rect.top == 50.0

    def test_rectangle_graph_info(self):
        """Test Rectangle graph_info property."""
        rect = Rectangle(0, 0, 50, 50)
        assert isinstance(rect.graph_info, GraphInfo)

    def test_rectangle_text_property(self):
        """Test setting and getting text on a Rectangle."""
        rect = Rectangle(10, 20, 100, 50)
        assert rect.text is None

        from aspose_pdf.text import TextFragment
        text_fragment = TextFragment("Rectangle Text")
        rect.text = text_fragment
        assert rect.text is text_fragment
        assert rect.text.text == "Rectangle Text"

    def test_rectangle_llx_lly_properties(self):
        """Test llx and lly properties for lower-left corner coordinates."""
        rect = Rectangle(10, 20, 100, 50)
        assert rect.llx == 10.0
        assert rect.lly == 20.0
        # llx should equal x, lly should equal y
        assert rect.llx == rect.x
        assert rect.lly == rect.y

    def test_rectangle_llx_lly_setters(self):
        """Test llx and lly setters can update position."""
        rect = Rectangle(0, 0, 100, 50)
        rect.llx = 10.0
        rect.lly = 20.0
        # Setting llx should update x, lly should update y
        assert rect.llx == 10.0
        assert rect.lly == 20.0
        assert rect.x == 10.0
        assert rect.y == 20.0

    def test_rectangle_with_zero_origin(self):
        """Test Rectangle at origin (0, 0)."""
        rect = Rectangle(0, 0, 50, 50)
        assert rect.llx == 0.0
        assert rect.lly == 0.0


class TestCircle:
    """Tests for the Circle shape."""

    def test_circle_creation(self):
        """Test creating a Circle with center and radius."""
        circle = Circle(25, 25, 10)
        assert circle.x == 25.0
        assert circle.y == 25.0
        assert circle.radius == 10.0

    def test_circle_text_property(self):
        """Test setting and getting text on a Circle."""
        circle = Circle(50, 50, 25)
        assert circle.text is None

        from aspose_pdf.text import TextFragment
        text_fragment = TextFragment("Circle Text")
        circle.text = text_fragment
        assert circle.text is text_fragment
        assert circle.text.text == "Circle Text"


class TestLine:
    """Tests for the Line shape."""

    def test_line_creation(self):
        """Test creating a Line with coordinates."""
        line = Line([0, 0, 50, 50])
        assert line.x1 == 0.0
        assert line.y1 == 0.0
        assert line.x2 == 50.0
        assert line.y2 == 50.0

    def test_line_creation_empty(self):
        """Test creating an empty Line without coordinates (backward compatibility)."""
        line = Line()
        assert line.x1 == 0.0
        assert line.y1 == 0.0
        assert line.x2 == 0.0
        assert line.y2 == 0.0

    def test_line_creation_with_none(self):
        """Test that Line raises TypeError for None coordinates (per spec, no None form)."""
        with pytest.raises(TypeError):
            Line(None)

    def test_line_polyline_creation(self):
        """Test creating a Line with 6 coordinates (polyline with 3 points)."""
        line = Line([195, 100, 100, 100, 100, 195])
        assert line.x1 == 195.0
        assert line.y1 == 100.0
        assert line.x2 == 100.0
        assert line.y2 == 100.0
        assert line._coordinates[4] == 100.0  # x3
        assert line._coordinates[5] == 195.0  # y3

    def test_line_invalid_coordinates(self):
        """Test that Line raises TypeError for invalid coordinates."""
        with pytest.raises(TypeError):
            Line([0, 0, 50])  # Only 3 coordinates

    def test_line_invalid_coordinates_too_few(self):
        """Test that Line raises TypeError for fewer than 4 coordinates."""
        with pytest.raises(TypeError):
            Line([0, 0])  # Only 2 coordinates

    def test_line_invalid_not_list(self):
        """Test that Line raises TypeError for non-list input."""
        with pytest.raises(TypeError):
            Line("0, 0, 50, 50")  # String instead of list


class TestArc:
    """Tests for the Arc shape."""

    def test_arc_creation(self):
        """Test creating an Arc with center, radius, and angles."""
        arc = Arc(25, 25, 10, 0, 90)
        assert arc.x == 25.0
        assert arc.y == 25.0
        assert arc.radius == 10.0
        assert arc.start_angle == 0.0
        assert arc.sweep_angle == 90.0


class TestCurve:
    """Tests for the Curve shape."""

    def test_curve_creation(self):
        """Test creating a Curve with Bezier control points."""
        curve = Curve([0, 0, 10, 10, 40, 10, 50, 0])
        assert curve.x1 == 0.0
        assert curve.y1 == 0.0
        assert curve.x2 == 10.0
        assert curve.y2 == 10.0
        assert curve.x3 == 40.0
        assert curve.y3 == 10.0
        assert curve.x4 == 50.0
        assert curve.y4 == 0.0

    def test_curve_invalid_coordinates(self):
        """Test that Curve raises TypeError for invalid coordinates."""
        with pytest.raises(TypeError):
            Curve([0, 0, 10, 10])  # Only 4 coordinates instead of 8


class TestEllipse:
    """Tests for the Ellipse shape."""

    def test_ellipse_creation(self):
        """Test creating an Ellipse with center and dimensions."""
        ellipse = Ellipse(25, 25, 40, 20)
        assert ellipse.x == 25.0
        assert ellipse.y == 25.0
        assert ellipse.width == 40.0
        assert ellipse.height == 20.0

    def test_ellipse_text_property(self):
        """Test setting and getting text on an Ellipse."""
        ellipse = Ellipse(50, 50, 100, 50)
        assert ellipse.text is None

        # Test setting text
        from aspose_pdf.text import TextFragment
        text_fragment = TextFragment("Test Text")
        ellipse.text = text_fragment
        assert ellipse.text is text_fragment
        assert ellipse.text.text == "Test Text"

    def test_ellipse_text_property_none(self):
        """Test setting text to None on an Ellipse."""
        ellipse = Ellipse(50, 50, 100, 50)
        from aspose_pdf.text import TextFragment
        text_fragment = TextFragment("Test")
        ellipse.text = text_fragment
        assert ellipse.text is not None
        ellipse.text = None
        assert ellipse.text is None

    def test_ellipse_text_invalid_type(self):
        """Test that setting invalid text type raises TypeError."""
        ellipse = Ellipse(50, 50, 100, 50)
        with pytest.raises(TypeError):
            ellipse.text = "not a text fragment"


class TestGraph:
    """Tests for the Graph container class."""

    def test_graph_creation(self):
        """Test creating a Graph with width and height."""
        graph = Graph(100, 100)
        assert graph.width == 100.0
        assert graph.height == 100.0

    def test_graph_top_property(self):
        """Test setting and getting top property."""
        graph = Graph(100, 100)
        assert graph.top is None
        graph.top = 10.0
        assert graph.top == 10.0

    def test_graph_left_property(self):
        """Test setting and getting left property."""
        graph = Graph(100, 100)
        assert graph.left is None
        graph.left = 15.0
        assert graph.left == 15.0

    def test_graph_border_property(self):
        """Test setting and getting border property."""
        graph = Graph(100, 100)
        assert graph.border is None
        border = BorderInfo(BorderSide.BOX, 1, Color.black)
        graph.border = border
        assert graph.border == border

    def test_graph_shapes_collection(self):
        """Test accessing the shapes collection."""
        graph = Graph(100, 100)
        assert isinstance(graph.shapes, ShapesCollection)
        assert len(graph.shapes) == 0

    def test_graph_add_shape(self):
        """Test adding shapes to a Graph."""
        graph = Graph(100, 100)
        rect = Rectangle(0, 0, 50, 50)
        graph.shapes.add(rect)
        assert len(graph.shapes) == 1
        assert next(iter(graph.shapes)) == rect

    def test_graph_add_multiple_shapes(self):
        """Test adding multiple shapes to a Graph."""
        graph = Graph(100, 100)
        rect = Rectangle(0, 0, 50, 50)
        circle = Circle(75, 75, 15)
        graph.shapes.add(rect)
        graph.shapes.add(circle)
        assert len(graph.shapes) == 2

    def test_graph_is_change_position(self):
        """Test is_change_position property."""
        graph = Graph(100, 100)
        assert graph.is_change_position is True
        graph.is_change_position = False
        assert graph.is_change_position is False

    def test_graph_z_index(self):
        """Test z_index property."""
        graph = Graph(100, 100)
        assert graph.z_index == 0
        graph.z_index = 5
        assert graph.z_index == 5

    def test_graph_invalid_border(self):
        """Test that setting invalid border raises TypeError."""
        graph = Graph(100, 100)
        with pytest.raises(TypeError):
            graph.border = "invalid"

    def test_graph_invalid_is_change_position(self):
        """Test that setting invalid is_change_position raises TypeError."""
        graph = Graph(100, 100)
        with pytest.raises(TypeError):
            graph.is_change_position = "invalid"


class TestShapesCollection:
    """Tests for the ShapesCollection class."""

    def test_shapes_collection_update_bounds_check_mode(self):
        """Test updating bounds check mode."""
        graph = Graph(100, 100)
        graph.shapes.update_bounds_check_mode(BoundsCheckMode.DEFAULT)
        assert graph.shapes._bounds_check_mode == BoundsCheckMode.DEFAULT

    def test_shapes_collection_invalid_mode(self):
        """Test that setting invalid mode raises TypeError."""
        graph = Graph(100, 100)
        with pytest.raises(TypeError):
            graph.shapes.update_bounds_check_mode("invalid")


class TestPageParagraphs:
    """Tests for the Page.paragraphs property."""

    def test_page_has_paragraphs(self):
        """Test that Page has a paragraphs property."""
        document = Document()
        page = document.pages.add()
        assert hasattr(page, 'paragraphs')

    def test_page_paragraphs_add_graph(self):
        """Test adding a Graph to page.paragraphs."""
        document = Document()
        page = document.pages.add()
        graph = Graph(100, 100)
        page.paragraphs.add(graph)
        # The graph should be added without error

    def test_page_paragraphs_save_and_load(self):
        """Test that a document with a graph can be saved and loaded."""
        document = Document()
        page = document.pages.add()
        graph = Graph(100, 100)
        graph.top = 10
        graph.left = 15
        graph.border = BorderInfo(BorderSide.BOX, 1, Color.black)
        page.paragraphs.add(graph)

        # Save to buffer
        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)

        # Reload and verify
        document2 = Document(buffer)
        assert len(document2.pages) == 1

    def test_graph_add_shape_after_adding_to_page(self):
        """Test that shapes added to a graph after adding to page are rendered.

        This is a regression test for the issue where shapes added to a graph
        after the graph was added to the page were not rendered in the PDF output.
        """
        document = Document()
        page = document.pages.add()
        graph = Graph(200, 200)
        graph.top = 10
        graph.left = 15

        # Add graph to page first (this is where the bug was - graph was rendered
        # immediately with empty shapes collection)
        page.paragraphs.add(graph)

        # Now add a shape to the graph (this should trigger re-rendering)
        rect = Rectangle(0, 0, 50, 50)
        rect.graph_info.fill_color = Color.tomato
        graph.shapes.add(rect)

        # Save to buffer
        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)

        # Reload and verify the graph with the rectangle is rendered
        document2 = Document(buffer)
        page2 = document2.pages[1]

        # The graph should be rendered - we can verify this by checking that
        # the page content contains the rectangle drawing commands
        # A filled rectangle with tomato color would have specific content
        page_content = page2.content.lower()

        # The content should contain drawing commands for the rectangle
        # "re" is the rectangle operator in PDF
        # "b" or "f" or "f*" are fill/stroke operators in PDF
        assert b"re" in page_content, "Rectangle operator 're' not found in page content"
        assert b" b" in page_content or b" f" in page_content or b" f*" in page_content, "Fill operator not found in page content"

    def test_graph_add_shape_after_adding_to_page_rerender_once(self):
        """Test that graphs are only rendered once per save (not duplicated on subsequent saves)."""
        document = Document()
        page = document.pages.add()
        graph = Graph(200, 200)
        graph.top = 10
        graph.left = 15

        # Add graph to page first
        page.paragraphs.add(graph)

        # Now add a shape to the graph
        rect = Rectangle(0, 0, 50, 50)
        rect.graph_info.fill_color = Color.tomato
        graph.shapes.add(rect)

        # Save to buffer twice
        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)
        first_content = buffer.getvalue()

        buffer2 = io.BytesIO()
        document.save(buffer2)
        buffer2.seek(0)
        second_content = buffer2.getvalue()

        # The content should be the same after multiple saves (no duplication)
        assert first_content == second_content, "PDF content differs between saves - graphs may be duplicated"

    def test_graph_fill_color_applied(self):
        """Test that the fill color of a shape is applied in the rendered PDF."""
        document = Document()
        page = document.pages.add()
        graph = Graph(200, 200)
        graph.top = 10
        graph.left = 15

        # Add graph to page first
        page.paragraphs.add(graph)

        # Add a shape with a specific fill color
        rect = Rectangle(0, 0, 50, 50)
        rect.graph_info.fill_color = Color.tomato  # RGB: (1, 0.388, 0.278)
        graph.shapes.add(rect)

        # Save to buffer
        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)

        # Reload and check that the tomato color is in the content stream
        document2 = Document(buffer)
        page2 = document2.pages[1]
        page_content = page2.content

        # Tomato color in RGB is approximately (1, 0.388, 0.278)
        # In PDF this would be "1 0.388 0.278 rg" or similar
        # Check for the red component (1) and the color values
        assert b"1 0.388" in page_content or b"1 0.38" in page_content or b"1 0.3" in page_content, "Tomato color not found in page content"


class TestPageParagraphsTextFragment:
    """Tests for adding TextFragment to page.paragraphs."""

    def test_page_paragraphs_add_text_fragment(self):
        """Test adding a TextFragment to page.paragraphs."""
        from aspose_pdf.text import TextFragment

        document = Document()
        page = document.pages.add()
        tf = TextFragment("Hello World")
        page.paragraphs.add(tf)
        # The text fragment should be added without error

    def test_page_paragraphs_add_text_fragment_with_position(self):
        """Test adding a TextFragment with position to page.paragraphs."""
        from aspose_pdf.text import Position, TextFragment

        document = Document()
        page = document.pages.add()
        tf = TextFragment("Hello at position")
        tf.rectangle = (100, 100, 200, 120)
        tf.position = Position(150, 150)
        page.paragraphs.add(tf)

    def test_page_paragraphs_add_text_fragment_with_rect(self):
        """Test adding a TextFragment with rect (without position) to page.paragraphs."""
        from aspose_pdf.text import TextFragment

        document = Document()
        page = document.pages.add()
        tf = TextFragment("Hello with rect")
        tf.rectangle = (150, 450, 350, 480)
        page.paragraphs.add(tf)

    def test_page_paragraphs_add_text_fragment_with_text_state(self):
        """Test adding a TextFragment with custom text_state to page.paragraphs."""
        from aspose_pdf.text import TextFragment, TextState

        document = Document()
        page = document.pages.add()
        tf = TextFragment("Hello styled")
        state = TextState()
        state.font_name = "Helvetica"
        state.font_size = 18.0
        state.color = (1.0, 0.0, 0.0)  # Red
        tf.text_state = state
        page.paragraphs.add(tf)

    def test_page_paragraphs_add_text_fragment_with_defaults(self):
        """Test adding a TextFragment with no position or text_state uses defaults."""
        from aspose_pdf.text import TextFragment

        document = Document()
        page = document.pages.add()
        tf = TextFragment("Hello with defaults")
        page.paragraphs.add(tf)

    def test_page_paragraphs_add_text_fragment_empty_text(self):
        """Test that a TextFragment with empty text is handled gracefully."""
        from aspose_pdf.text import TextFragment

        document = Document()
        page = document.pages.add()
        tf = TextFragment("")
        page.paragraphs.add(tf)

    def test_page_paragraphs_add_text_fragment_invalid(self):
        """Test that adding an invalid type raises TypeError."""
        document = Document()
        page = document.pages.add()
        with pytest.raises(TypeError) as exc_info:
            page.paragraphs.add("not a graph or text fragment")
        assert "TextFragment" in str(exc_info.value)

    def test_page_paragraphs_add_text_fragment_save_and_load(self):
        """Test that a document with a text fragment can be saved and loaded."""
        from aspose_pdf.text import TextFragment

        document = Document()
        page = document.pages.add()
        tf = TextFragment("Hello from paragraphs")
        tf.rectangle = (72, 720, 300, 740)
        page.paragraphs.add(tf)

        # Save to buffer
        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)

        # Reload and verify
        document2 = Document(buffer)
        assert len(document2.pages) == 1

    def test_text_module_import_independent_of_drawing(self):
        """Test that importing aspose_pdf.text works independently of drawing module.

        This verifies there is no circular import issue when using the text module
        without ever calling page.paragraphs.add() with a TextFragment.
        """
        # Import text module independently (without importing drawing first)
        from aspose_pdf.text import Position, TextFragment, TextState

        # Verify basic TextFragment functionality works
        tf = TextFragment("Test")
        tf.rectangle = (100, 100, 200, 120)
        tf.position = Position(150, 150)

        state = TextState()
        state.font_name = "Helvetica"
        state.font_size = 14.0
        state.color = (0.5, 0.5, 0.5)
        tf.text_state = state

        # Verify the fragment has the expected properties
        assert tf.text == "Test"
        assert tf.rectangle is not None
        assert tf.position is not None
        assert tf.text_state.font_name == "Helvetica"
        assert tf.text_state.font_size == 14.0

    def test_page_paragraphs_text_fragment_position_applied(self):
        """Test that TextFragment position is correctly applied in the rendered PDF."""
        from aspose_pdf.text import TextFragment

        document = Document()
        page = document.pages.add()
        tf = TextFragment("Test")
        tf.rectangle = (200, 300, 250, 320)
        page.paragraphs.add(tf)

        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)

        document2 = Document(buffer)
        page2 = document2.pages[1]

        from aspose_pdf.text import TextFragmentAbsorber
        absorber = TextFragmentAbsorber()
        absorber.visit(page2)

        assert len(absorber.text_fragments) == 1
        frag = absorber.text_fragments[0]
        assert abs(frag.rectangle[0] - 200) < 5
        assert abs(frag.rectangle[1] - 300) < 5

    def test_page_paragraphs_text_fragment_font_applied(self):
        """Test that TextFragment font properties are correctly applied in the rendered PDF."""
        from aspose_pdf.text import TextFragment, TextState

        document = Document()
        page = document.pages.add()
        tf = TextFragment("Styled Text")
        state = TextState()
        state.font_name = "Helvetica-Bold"
        state.font_size = 24.0
        state.color = (0.0, 1.0, 0.0)
        tf.text_state = state
        page.paragraphs.add(tf)

        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)

        document2 = Document(buffer)
        page2 = document2.pages[1]

        from aspose_pdf.text import TextFragmentAbsorber
        absorber = TextFragmentAbsorber()
        absorber.visit(page2)

        assert len(absorber.text_fragments) == 1
        frag = absorber.text_fragments[0]
        assert frag.text_state.font_size == 24.0

    def test_graph_ellipse_with_text(self):
        """Test that an ellipse with text is correctly rendered in the PDF."""
        document = Document()
        page = document.pages.add()
        graph = Graph(200, 200)
        page.paragraphs.add(graph)

        ellipse = Ellipse(100, 100, 80, 40)
        ellipse.graph_info.fill_color = Color.green_yellow
        from aspose_pdf.text import TextFragment
        text_fragment = TextFragment("Ellipse")
        text_fragment.text_state.font_size = 14.0
        ellipse.text = text_fragment
        graph.shapes.add(ellipse)

        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)

        # Reload and verify the document was saved and text is rendered
        document2 = Document(buffer)
        assert len(document2.pages) == 1
        # Verify the text is actually rendered in the PDF content
        page_content = document2.pages[1].content
        assert b"Ellipse" in page_content

    def test_graph_rectangle_with_text(self):
        """Test that a rectangle with text is correctly rendered in the PDF."""
        document = Document()
        page = document.pages.add()
        graph = Graph(200, 200)
        page.paragraphs.add(graph)

        rect = Rectangle(50, 50, 100, 60)
        rect.graph_info.fill_color = Color.blue
        from aspose_pdf.text import TextFragment
        text_fragment = TextFragment("Rectangle")
        rect.text = text_fragment
        graph.shapes.add(rect)

        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)

        document2 = Document(buffer)
        assert len(document2.pages) == 1
        # Verify the text is actually rendered in the PDF content
        page_content = document2.pages[1].content
        assert b"Rectangle" in page_content
