"""Tests for MarginInfo and PageInfo classes."""

import pytest

from aspose_pdf import Document, MarginInfo, PageInfo, PageSize


class TestMarginInfo:
    """Tests for the MarginInfo class."""

    def test_constructor_with_numeric_values(self):
        """MarginInfo constructor accepts numeric values."""
        margin = MarginInfo(36, 18, 36, 18)
        assert margin.left == 36.0
        assert margin.bottom == 18.0
        assert margin.right == 36.0
        assert margin.top == 18.0

    def test_constructor_with_integer_values(self):
        """MarginInfo constructor accepts integer values."""
        margin = MarginInfo(10, 20, 30, 40)
        assert margin.left == 10.0
        assert margin.bottom == 20.0
        assert margin.right == 30.0
        assert margin.top == 40.0

    def test_constructor_with_float_values(self):
        """MarginInfo constructor accepts float values."""
        margin = MarginInfo(10.5, 20.5, 30.5, 40.5)
        assert margin.left == 10.5
        assert margin.bottom == 20.5
        assert margin.right == 30.5
        assert margin.top == 40.5

    def test_constructor_rejects_boolean(self):
        """MarginInfo constructor rejects boolean values."""
        with pytest.raises(TypeError, match="left must be a number"):
            MarginInfo(True, 18, 36, 18)

    def test_constructor_rejects_string(self):
        """MarginInfo constructor rejects string values."""
        with pytest.raises(TypeError, match="left must be a number"):
            MarginInfo("36", 18, 36, 18)

    def test_constructor_rejects_none(self):
        """MarginInfo constructor rejects None values."""
        with pytest.raises(TypeError, match="left must be a number"):
            MarginInfo(None, 18, 36, 18)

    def test_constructor_rejects_infinity(self):
        """MarginInfo constructor rejects infinity values."""
        with pytest.raises(TypeError, match="left must be finite"):
            MarginInfo(float("inf"), 18, 36, 18)

    def test_constructor_rejects_negative_infinity(self):
        """MarginInfo constructor rejects negative infinity values."""
        with pytest.raises(TypeError, match="bottom must be finite"):
            MarginInfo(36, float("-inf"), 36, 18)

    def test_constructor_rejects_nan(self):
        """MarginInfo constructor rejects NaN values."""
        with pytest.raises(TypeError, match="right must be finite"):
            MarginInfo(36, 18, float("nan"), 18)

    def test_attribute_access(self):
        """MarginInfo attributes are accessible."""
        margin = MarginInfo(10, 20, 30, 40)
        assert margin.left == 10.0
        assert margin.bottom == 20.0
        assert margin.right == 30.0
        assert margin.top == 40.0


class TestPageInfo:
    """Tests for the PageInfo class."""

    def test_page_info_from_page(self):
        """Page.page_info returns PageInfo instance."""
        with Document() as document:
            page = document.pages.add()
            page_info = page.page_info
            assert isinstance(page_info, PageInfo)

    def test_page_info_width(self):
        """PageInfo.width returns page width from MediaBox."""
        with Document() as document:
            page = document.pages.add()
            # Default A4 size is 595.28 x 841.89 points
            width = page.page_info.width
            assert width > 0

    def test_page_info_height(self):
        """PageInfo.height returns page height from MediaBox."""
        with Document() as document:
            page = document.pages.add()
            # Default A4 size is 595.28 x 841.89 points
            height = page.page_info.height
            assert height > 0

    def test_page_info_margin(self):
        """PageInfo.margin returns MarginInfo instance."""
        with Document() as document:
            page = document.pages.add()
            margin = page.page_info.margin
            assert isinstance(margin, MarginInfo)

    def test_page_info_with_custom_size(self):
        """PageInfo.width/height reflect custom page size."""
        with Document() as document:
            page = document.pages.add(PageSize(300, 400))
            assert page.page_info.width == 300.0
            assert page.page_info.height == 400.0

    def test_page_info_margin_returns_zeros_by_default(self):
        """PageInfo.margin returns default zeros for compatibility."""
        with Document() as document:
            page = document.pages.add()
            margin = page.page_info.margin
            assert margin.left == 0.0
            assert margin.bottom == 0.0
            assert margin.right == 0.0
            assert margin.top == 0.0

    def test_page_info_margin_setter_stores_value(self):
        """PageInfo.margin setter stores the provided MarginInfo value."""
        with Document() as document:
            page = document.pages.add()
            page.page_info.margin = MarginInfo(36, 18, 36, 18)
            # Verify the margin value is stored and returned on subsequent reads
            margin = page.page_info.margin
            assert margin.left == 36.0
            assert margin.bottom == 18.0
            assert margin.right == 36.0
            assert margin.top == 18.0

    def test_page_info_margin_setter_is_cached(self):
        """PageInfo.margin setter value persists across page_info property accesses."""
        with Document() as document:
            page = document.pages.add()
            page.page_info.margin = MarginInfo(36, 18, 36, 18)
            # Access page_info multiple times - should return same cached instance
            margin1 = page.page_info.margin
            margin2 = page.page_info.margin
            assert margin1 is margin2  # Same instance
            assert margin1.left == 36.0
            assert margin2.left == 36.0


class TestMarginInfoInDocument:
    """Tests for MarginInfo integration with Document and Page."""

    def test_example_multi_column_layout(self):
        """Test the multi_column_layout example scenario from working_with_text."""
        with Document() as document:
            page = document.pages.add()
            # This is the line that was failing in the example
            page.page_info.margin = MarginInfo(36, 18, 36, 18)
            # Verify the margin values are stored and can be read back
            margin = page.page_info.margin
            assert margin.left == 36.0
            assert margin.bottom == 18.0
            assert margin.right == 36.0
            assert margin.top == 18.0

    def test_margin_used_in_width_calculation(self):
        """Test margin values used in width calculation like the example."""
        with Document() as document:
            page = document.pages.add(PageSize(612, 792))  # Letter size
            page.page_info.margin = MarginInfo(36, 18, 36, 18)

            # Simulate the example's width calculation
            margin = page.page_info.margin
            column_count = 3
            spacing = 10
            width = (
                page.page_info.width
                - margin.left
                - margin.right
                - (column_count - 1) * spacing
            )
            column_width = width / 3

            # 612 - 36 - 36 - 2*10 = 520
            # column_width = 520 / 3
            assert width == 520.0
            assert column_width == 520.0 / 3

    def test_margin_setter_rejects_invalid(self):
        """PageInfo.margin setter rejects non-MarginInfo values."""
        with Document() as document:
            page = document.pages.add()
            with pytest.raises(TypeError, match="margin must be a MarginInfo"):
                page.page_info.margin = "invalid"
