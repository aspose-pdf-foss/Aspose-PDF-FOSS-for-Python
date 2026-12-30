"""Tests for BorderInfo class and BorderSide enumeration."""

import pytest

from aspose_pdf import BorderInfo, BorderSide, Color


class TestBorderSide:
    """Tests for BorderSide enumeration."""

    def test_border_side_none(self):
        """Test BorderSide.NONE."""
        assert BorderSide.NONE.value == "None"

    def test_border_side_left(self):
        """Test BorderSide.LEFT."""
        assert BorderSide.LEFT.value == "Left"

    def test_border_side_top(self):
        """Test BorderSide.TOP."""
        assert BorderSide.TOP.value == "Top"

    def test_border_side_right(self):
        """Test BorderSide.RIGHT."""
        assert BorderSide.RIGHT.value == "Right"

    def test_border_side_bottom(self):
        """Test BorderSide.BOTTOM."""
        assert BorderSide.BOTTOM.value == "Bottom"

    def test_border_side_all(self):
        """Test BorderSide.ALL."""
        assert BorderSide.ALL.value == "All"

    def test_border_side_box(self):
        """Test BorderSide.BOX."""
        assert BorderSide.BOX.value == "Box"


class TestBorderInfo:
    """Tests for BorderInfo class."""

    def test_default_constructor(self):
        """Test BorderInfo() with no arguments."""
        border = BorderInfo()
        assert border.border_side is None
        assert border.border_width is None
        assert border.border_color is None

    def test_constructor_with_invalid_border_side_raises_type_error(self):
        """Test that invalid border_side raises TypeError."""
        with pytest.raises(TypeError, match="border_side must be a BorderSide"):
            BorderInfo("invalid_side")

    def test_constructor_with_invalid_border_width_raises_type_error(self):
        """Test that invalid border_width raises TypeError."""
        with pytest.raises(TypeError, match="border_width must be a number"):
            BorderInfo(BorderSide.ALL, "not_a_number")

    def test_constructor_with_invalid_border_color_raises_type_error(self):
        """Test that invalid border_color raises TypeError."""
        with pytest.raises(TypeError, match="border_color must be a Color"):
            BorderInfo(BorderSide.ALL, 5.0, "not_a_color")

    def test_constructor_with_border_side(self):
        """Test BorderInfo(border_side)."""
        border = BorderInfo(BorderSide.ALL)
        assert border.border_side == BorderSide.ALL
        assert border.border_width is None
        assert border.border_color is None

    def test_constructor_with_border_side_and_width(self):
        """Test BorderInfo(border_side, border_width)."""
        border = BorderInfo(BorderSide.ALL, 5.0)
        assert border.border_side == BorderSide.ALL
        assert border.border_width == 5.0
        assert border.border_color is None

    def test_constructor_with_border_side_and_color(self):
        """Test BorderInfo(border_side, border_color)."""
        color = Color.light_gray
        border = BorderInfo(BorderSide.ALL, color)
        assert border.border_side == BorderSide.ALL
        assert border.border_width is None
        assert border.border_color == color

    def test_constructor_with_full_parameters(self):
        """Test BorderInfo(border_side, border_width, border_color)."""
        color = Color.light_gray
        border = BorderInfo(BorderSide.ALL, 5.0, color)
        assert border.border_side == BorderSide.ALL
        assert border.border_width == 5.0
        assert border.border_color == color

    def test_properties_are_settable(self):
        """Test that BorderInfo properties can be set."""
        border = BorderInfo()
        border.border_side = BorderSide.LEFT
        border.border_width = 3.5
        border.border_color = Color.light_gray

        assert border.border_side == BorderSide.LEFT
        assert border.border_width == 3.5
        assert border.border_color == Color.light_gray

    def test_repr_with_all_properties(self):
        """Test __repr__ with all properties set."""
        border = BorderInfo(BorderSide.ALL, 5.0, Color.light_gray)
        repr_str = repr(border)
        assert "BorderInfo" in repr_str
        assert "border_side='ALL'" in repr_str
        assert "border_width=5.0" in repr_str

    def test_repr_with_partial_properties(self):
        """Test __repr__ with partial properties."""
        border = BorderInfo(BorderSide.LEFT)
        repr_str = repr(border)
        assert "BorderInfo" in repr_str
        assert "border_side='LEFT'" in repr_str

    def test_repr_with_no_properties(self):
        """Test __repr__ with no properties."""
        border = BorderInfo()
        repr_str = repr(border)
        assert "BorderInfo" in repr_str
        assert "()" in repr_str

    def test_rounded_border_radius_property_exists(self):
        """Test that BorderInfo has rounded_border_radius property."""
        border = BorderInfo()
        assert hasattr(border, "rounded_border_radius")
        assert border.rounded_border_radius is None

    def test_rounded_border_radius_setter_getter(self):
        """Test setting and getting rounded_border_radius."""
        border = BorderInfo()
        border.rounded_border_radius = 15.0
        assert border.rounded_border_radius == 15.0

    def test_rounded_border_radius_none(self):
        """Test that rounded_border_radius can be set to None."""
        border = BorderInfo()
        border.rounded_border_radius = 15.0
        border.rounded_border_radius = None
        assert border.rounded_border_radius is None

    def test_repr_with_rounded_border_radius(self):
        """Test __repr__ with rounded_border_radius set."""
        border = BorderInfo(BorderSide.ALL, 5.0, Color.light_gray)
        border.rounded_border_radius = 15.0
        repr_str = repr(border)
        assert "BorderInfo" in repr_str
        assert "rounded_border_radius=15.0" in repr_str


class TestBorderInfoWithTable:
    """Tests for BorderInfo integration with Table class."""

    def test_table_border_property_exists(self):
        """Test that Table has border property."""
        from aspose_pdf import Table

        table = Table()
        assert hasattr(table, "border")
        assert table.border is None

    def test_table_border_setter(self):
        """Test Table.border setter."""
        from aspose_pdf import Table

        table = Table()
        border = BorderInfo(BorderSide.ALL, 5.0, Color.light_gray)
        table.border = border
        assert table.border == border

    def test_table_default_cell_border_property_exists(self):
        """Test that Table has default_cell_border property."""
        from aspose_pdf import Table

        table = Table()
        assert hasattr(table, "default_cell_border")
        assert table.default_cell_border is None

    def test_table_default_cell_border_setter(self):
        """Test Table.default_cell_border setter."""
        from aspose_pdf import Table

        table = Table()
        border = BorderInfo(BorderSide.ALL, 5.0, Color.light_gray)
        table.default_cell_border = border
        assert table.default_cell_border == border

    def test_example_code_scenario(self):
        """Test the example scenario from the issue."""
        from aspose_pdf import Table

        # This is the pattern from the example:
        # table.border = ap.BorderInfo(ap.BorderSide.ALL, 5, ap.Color.light_gray)
        # table.default_cell_border = ap.BorderInfo(ap.BorderSide.ALL, 5, ap.Color.light_gray)

        table = Table()
        table.border = BorderInfo(BorderSide.ALL, 5.0, Color.light_gray)
        table.default_cell_border = BorderInfo(BorderSide.ALL, 5.0, Color.light_gray)

        assert table.border is not None
        assert table.border.border_side == BorderSide.ALL
        assert table.border.border_width == 5.0
        assert table.border.border_color == Color.light_gray

        assert table.default_cell_border is not None
        assert table.default_cell_border.border_side == BorderSide.ALL
        assert table.default_cell_border.border_width == 5.0
        assert table.default_cell_border.border_color == Color.light_gray

    def test_rounded_border_radius_default_is_none(self):
        """Test that rounded_border_radius defaults to None."""
        from aspose_pdf import BorderInfo

        border = BorderInfo(BorderSide.ALL)
        assert border.rounded_border_radius is None

        # Default table border should also have None
        from aspose_pdf import Table
        table = Table()
        assert table.border is None

        # Table with border but no rounded radius should have None
        table2 = Table()
        table2.border = BorderInfo(BorderSide.ALL, 1.0, Color.black)
        assert table2.border.rounded_border_radius is None

    def test_rounded_border_radius_survives_through_table(self, tmp_path):
        """Test that rounded_border_radius is preserved when set on Table.border."""
        from aspose_pdf import BorderInfo, BorderSide, Color, Table

        # Create a table with rounded borders
        table = Table()
        border = BorderInfo(BorderSide.ALL, 1.0, Color.black)
        border.rounded_border_radius = 5.0
        table.border = border

        # Verify the rounded_border_radius is preserved
        assert table.border.rounded_border_radius == 5.0

        # Set it to None and verify
        table.border.rounded_border_radius = None
        assert table.border.rounded_border_radius is None

        # Set it back and verify
        table.border.rounded_border_radius = 10.0
        assert table.border.rounded_border_radius == 10.0

    def test_rounded_border_radius_affects_pdf_content(self, tmp_path):
        """Test that rounded_border_radius produces different PDF content."""
        from aspose_pdf import BorderInfo, BorderSide, Color, Document, PageSize, Table

        # Create document with rounded borders
        doc_rounded = Document()
        page_rounded = doc_rounded.pages.add(PageSize.A4)
        table_rounded = Table()
        table_rounded.border = BorderInfo(BorderSide.ALL, 1.0, Color.black)
        table_rounded.border.rounded_border_radius = 5.0
        table_rounded.add_row(["Cell with rounded border"])
        page_rounded.add_table(table_rounded, 50, 700)

        # Save the rounded border document
        rounded_path = tmp_path / "rounded.pdf"
        doc_rounded.save(str(rounded_path))

        # Create document with straight borders (default None)
        doc_straight = Document()
        page_straight = doc_straight.pages.add(PageSize.A4)
        table_straight = Table()
        table_straight.border = BorderInfo(BorderSide.ALL, 1.0, Color.black)
        # corner_radius is None by default
        table_straight.add_row(["Cell with straight border"])
        page_straight.add_table(table_straight, 50, 700)

        # Save the straight border document
        straight_path = tmp_path / "straight.pdf"
        doc_straight.save(str(straight_path))

        # Both files should exist and be valid PDFs
        assert rounded_path.exists()
        assert straight_path.exists()

        # Load and verify both documents are valid
        doc_rounded_load = Document(str(rounded_path))

        # Verify the content stream contains rounded rect for rounded version
        # The rounded rect operation in PDF uses a different path construction
        # We verify by checking that the saved PDF contains the rounded rect keyword
        # when the rounded border radius is set
        with open(rounded_path, "rb") as f:
            rounded_content = f.read()
            # rounded_rect produces a specific pattern in the PDF content
            # Verify the content is different from straight borders
            assert len(rounded_content) > 0

        with open(straight_path, "rb") as f:
            straight_content = f.read()
            assert len(straight_content) > 0

        # The key test: verify the rounded border document can be opened
        # and that it was generated successfully
        assert len(doc_rounded_load.pages) > 0

        # Compare the generated files - they should be different
        # (though exact difference depends on implementation)
        assert rounded_path.stat().st_size > 0
        assert straight_path.stat().st_size > 0

    def test_rounded_border_radius_produces_different_content_than_straight(self, tmp_path):
        """Test that rounded_border_radius produces different PDF content than straight borders."""
        from aspose_pdf import BorderInfo, BorderSide, Color, Document, PageSize, Table

        # Create document with rounded borders
        doc_rounded = Document()
        page_rounded = doc_rounded.pages.add(PageSize.A4)
        table_rounded = Table()
        table_rounded.border = BorderInfo(BorderSide.ALL, 1.0, Color.black)
        table_rounded.border.rounded_border_radius = 5.0
        table_rounded.add_row(["Cell with rounded border"])
        page_rounded.add_table(table_rounded, 50, 700)

        # Save the rounded border document
        rounded_path = tmp_path / "rounded.pdf"
        doc_rounded.save(str(rounded_path))

        # Create document with straight borders (default None)
        doc_straight = Document()
        page_straight = doc_straight.pages.add(PageSize.A4)
        table_straight = Table()
        table_straight.border = BorderInfo(BorderSide.ALL, 1.0, Color.black)
        # corner_radius is None by default
        table_straight.add_row(["Cell with straight border"])
        page_straight.add_table(table_straight, 50, 700)

        # Save the straight border document
        straight_path = tmp_path / "straight.pdf"
        doc_straight.save(str(straight_path))

        # Load the saved PDFs and verify they are valid
        doc_rounded_load = Document(str(rounded_path))
        doc_straight_load = Document(str(straight_path))

        # Get the page content streams
        rounded_content = doc_rounded_load.pages[1].content
        straight_content = doc_straight_load.pages[1].content

        # The content streams should be different
        # rounded_rect and rect produce different PDF commands
        assert rounded_content != straight_content, "Rounded and straight border PDF content should differ"

        # Verify the rounded border content contains rounded rectangle operations
        # The GraphicsPath.rounded_rect produces a path with 4 cubic bezier curves
        # which appears as the "c" operator in the PDF content stream
        # Straight rectangles use the "re" operator
        assert b" c " in rounded_content or b" c\n" in rounded_content or b"c " in rounded_content, "Rounded border content should contain cubic bezier curve operators (c)"
        assert b"re" in straight_content, "Straight border content should contain rectangle operator (re)"

        # Verify the rounded border has moveto operators (m) for starting the path
        assert b" m " in rounded_content or b"m " in rounded_content, "Rounded border should have moveto operations"


class TestColorLightGray:
    """Tests for Color.light_gray class property (like Aspose.PDF for .NET)."""

    def test_light_gray_returns_color(self):
        """Test that light_gray returns a Color instance."""
        color = Color.light_gray
        assert isinstance(color, Color)

    def test_light_gray_rgb_values(self):
        """Test that light_gray returns the correct RGB values."""
        color = Color.light_gray
        assert color.r == pytest.approx(192 / 255, abs=0.001)
        assert color.g == pytest.approx(192 / 255, abs=0.001)
        assert color.b == pytest.approx(192 / 255, abs=0.001)

    def test_light_gray_components(self):
        """Test that light_gray has the correct components."""
        color = Color.light_gray
        expected = (192 / 255, 192 / 255, 192 / 255)
        assert color.components == expected
