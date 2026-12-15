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
