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


class TestDocumentPageInfo:
    """Tests for the PageInfo class and Document.page_info property."""

    def test_document_page_info_property_exists(self):
        """Document.page_info property exists and returns PageInfo."""
        with Document() as document:
            assert hasattr(document, "page_info")
            page_info = document.page_info
            assert page_info is not None

    def test_document_page_info_returns_page_info(self):
        """Document.page_info returns PageInfo instance."""
        with Document() as document:
            from aspose_pdf.text_block import PageInfo
            page_info = document.page_info
            assert isinstance(page_info, PageInfo)

    def test_document_page_info_margin(self):
        """PageInfo.margin returns MarginInfo instance."""
        with Document() as document:
            margin = document.page_info.margin
            assert isinstance(margin, MarginInfo)

    def test_document_page_info_is_landscape_default_false(self):
        """PageInfo.is_landscape defaults to False."""
        with Document() as document:
            assert document.page_info.is_landscape is False

    def test_document_page_info_is_landscape_setter(self):
        """PageInfo.is_landscape setter works correctly."""
        with Document() as document:
            document.page_info.is_landscape = True
            assert document.page_info.is_landscape is True

            document.page_info.is_landscape = False
            assert document.page_info.is_landscape is False

    def test_document_page_info_is_landscape_type_error(self):
        """PageInfo.is_landscape setter rejects non-bool values."""
        with Document() as document:
            with pytest.raises(TypeError, match="is_landscape must be a bool"):
                document.page_info.is_landscape = "true"

    def test_document_page_info_width_height(self):
        """PageInfo.width and height return default values."""
        with Document() as document:
            # Default is US Letter (612 x 792 points)
            assert document.page_info.width > 0
            assert document.page_info.height > 0

    def test_document_page_info_width_height_setter(self):
        """PageInfo.width and height setters work correctly."""
        with Document() as document:
            document.page_info.width = 500
            document.page_info.height = 600
            assert document.page_info.width == 500.0
            assert document.page_info.height == 600.0

    def test_document_page_info_clone(self):
        """PageInfo.clone creates a copy."""
        with Document() as document:
            doc_page_info = document.page_info
            doc_page_info.is_landscape = True
            doc_page_info.margin = MarginInfo(36, 18, 36, 18)

            cloned = doc_page_info.clone()
            assert cloned.is_landscape is True
            assert cloned.margin.left == 36.0
            assert cloned.margin.bottom == 18.0

            # Changes to clone don't affect original
            cloned.is_landscape = False
            assert doc_page_info.is_landscape is True

    def test_document_page_info_setter(self):
        """Document.page_info setter accepts PageInfo instance."""
        with Document() as document:
            from aspose_pdf.text_block import PageInfo
            new_info = PageInfo(page=None)
            new_info.is_landscape = True
            new_info.margin = MarginInfo(40, 40, 40, 40)

            document.page_info = new_info
            assert document.page_info.is_landscape is True
            assert document.page_info.margin.left == 40.0

    def test_document_page_info_setter_type_error(self):
        """Document.page_info setter rejects non-PageInfo values."""
        with Document() as document:
            with pytest.raises(TypeError, match="page_info must be a PageInfo"):
                document.page_info = "invalid"

    def test_document_page_info_applies_to_new_pages(self):
        """Document.page_info settings apply to new pages created with pages.add()."""
        with Document() as document:
            # Set document page info
            document.page_info.is_landscape = True
            document.page_info.margin = MarginInfo(40, 40, 40, 40)

            # Add a new page
            page = document.pages.add()

            # The new page should have the settings applied
            # (is_landscape affects page rotation)
            page_info = page.page_info
            assert page_info.is_landscape is True

            # Verify margin is applied to the page's CropBox
            # Default MediaBox: (0, 0, 612, 792)
            # With 40pt margins: CropBox should be (40, 40, 572, 752)
            expected_crop = (40.0, 40.0, 572.0, 752.0)
            assert page.crop_box == expected_crop

    def test_document_page_info_custom_size_applies_to_new_pages(self):
        """Document.page_info custom size applies to new pages."""
        with Document() as document:
            # Set custom page size
            document.page_info.width = 500
            document.page_info.height = 700

            # Add a new page
            page = document.pages.add()

            # The new page should have the custom size
            page_info = page.page_info
            # Note: the page_info reflects the actual page size
            assert page_info.width == 500.0
            assert page_info.height == 700.0
