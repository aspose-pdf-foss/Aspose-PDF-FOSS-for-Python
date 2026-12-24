"""Tests for HeaderFooter class."""

import tempfile
from pathlib import Path

import pytest

from aspose_pdf import Document, HeaderFooter, MarginInfo
from aspose_pdf.drawing import Graph
from aspose_pdf.text import TextFragment
from aspose_pdf.text_block import FloatingBox


class TestHeaderFooter:
    """Tests for the HeaderFooter class."""

    def test_constructor(self):
        """Test that HeaderFooter can be instantiated without arguments."""
        header = HeaderFooter()
        assert header is not None

    def test_paragraphs_property_default(self):
        """Test that paragraphs property returns a collection by default."""
        header = HeaderFooter()
        assert header.paragraphs is not None

    def test_paragraphs_add_text_fragment(self):
        """Test adding TextFragment to paragraphs collection."""
        header = HeaderFooter()
        text = TextFragment("Test header text")
        header.paragraphs.add(text)
        assert len(header.paragraphs) == 1

    def test_paragraphs_add_graph(self):
        """Test adding Graph to paragraphs collection."""
        header = HeaderFooter()
        graph = Graph(width=100, height=50)
        header.paragraphs.add(graph)
        assert len(header.paragraphs) == 1

    def test_paragraphs_add_floating_box(self):
        """Test adding FloatingBox to paragraphs collection."""
        header = HeaderFooter()
        fb = FloatingBox(100, 50)
        header.paragraphs.add(fb)
        assert len(header.paragraphs) == 1

    def test_margin_property_default(self):
        """Test that margin property has default values."""
        header = HeaderFooter()
        margin = header.margin
        assert margin is not None
        assert margin.left == 0.0
        assert margin.bottom == 0.0
        assert margin.right == 0.0
        assert margin.top == 0.0

    def test_margin_setter(self):
        """Test setting margin property."""
        header = HeaderFooter()
        margin = MarginInfo(50, 0, 50, 20)
        header.margin = margin
        assert header.margin is margin
        assert header.margin.left == 50.0

    def test_margin_setter_type_error(self):
        """Test that margin setter raises TypeError for invalid type."""
        header = HeaderFooter()
        with pytest.raises(TypeError, match="margin must be a MarginInfo"):
            header.margin = "not a margin"

    def test_paragraphs_setter(self):
        """Test setting paragraphs property."""
        header = HeaderFooter()
        from aspose_pdf.stamps import HeaderFooterParagraphsCollection
        # Create another collection and set it
        header.paragraphs.add(TextFragment("Original"))
        collection = HeaderFooterParagraphsCollection(header)
        collection.add(TextFragment("New"))
        header.paragraphs = collection
        assert len(header.paragraphs) == 1

    def test_paragraphs_setter_type_error(self):
        """Test that paragraphs setter raises TypeError for invalid type."""
        header = HeaderFooter()
        with pytest.raises(TypeError, match="paragraphs must be a HeaderFooterParagraphsCollection"):
            header.paragraphs = "not a collection"

    def test_iteration_over_paragraphs(self):
        """Test iterating over paragraphs collection."""
        header = HeaderFooter()
        header.paragraphs.add(TextFragment("First"))
        header.paragraphs.add(TextFragment("Second"))
        items = list(header.paragraphs)
        assert len(items) == 2
        assert items[0].text == "First"
        assert items[1].text == "Second"

    def test_indexing_paragraphs(self):
        """Test indexing into paragraphs collection."""
        header = HeaderFooter()
        header.paragraphs.add(TextFragment("Item"))
        item = header.paragraphs[0]
        assert item.text == "Item"

    def test_paragraphs_length(self):
        """Test len() on paragraphs collection."""
        header = HeaderFooter()
        assert len(header.paragraphs) == 0
        header.paragraphs.add(TextFragment("One"))
        header.paragraphs.add(TextFragment("Two"))
        assert len(header.paragraphs) == 2


class TestPageHeaderFooter:
    """Tests for Page.header and Page.footer properties."""

    def test_page_header_default(self):
        """Test that page header is None by default."""
        doc = Document()
        page = doc.pages.add()
        assert page.header is None

    def test_page_footer_default(self):
        """Test that page footer is None by default."""
        doc = Document()
        page = doc.pages.add()
        assert page.footer is None

    def test_page_header_setter(self):
        """Test setting page header."""
        doc = Document()
        page = doc.pages.add()
        header = HeaderFooter()
        header.paragraphs.add(TextFragment("Header"))
        page.header = header
        assert page.header is header

    def test_page_footer_setter(self):
        """Test setting page footer."""
        doc = Document()
        page = doc.pages.add()
        footer = HeaderFooter()
        footer.paragraphs.add(TextFragment("Footer"))
        page.footer = footer
        assert page.footer is footer

    def test_page_header_setter_none(self):
        """Test setting page header to None."""
        doc = Document()
        page = doc.pages.add()
        header = HeaderFooter()
        page.header = header
        page.header = None
        assert page.header is None

    def test_page_footer_setter_none(self):
        """Test setting page footer to None."""
        doc = Document()
        page = doc.pages.add()
        footer = HeaderFooter()
        page.footer = footer
        page.footer = None
        assert page.footer is None

    def test_page_header_setter_type_error(self):
        """Test that page header setter raises TypeError for invalid type."""
        doc = Document()
        page = doc.pages.add()
        with pytest.raises(TypeError, match="header must be a HeaderFooter or None"):
            page.header = "not a header"

    def test_page_footer_setter_type_error(self):
        """Test that page footer setter raises TypeError for invalid type."""
        doc = Document()
        page = doc.pages.add()
        with pytest.raises(TypeError, match="footer must be a HeaderFooter or None"):
            page.footer = "not a footer"

    def test_full_workflow(self):
        """Test the full HeaderFooter workflow from the example."""
        # Create a new document
        doc = Document()

        # Create header
        header = HeaderFooter()
        header_text = TextFragment("This is a header")
        header.paragraphs.add(header_text)
        header.margin = MarginInfo(50, 0, 50, 20)

        # Create footer
        footer = HeaderFooter()
        footer_text = TextFragment("This is a footer")
        footer.paragraphs.add(footer_text)
        footer.margin = MarginInfo(50, 0, 50, 20)

        # Add a page
        page = doc.pages.add()

        # Assign header and footer
        page.header = header
        page.footer = footer

        # Verify assignment
        assert page.header is header
        assert page.footer is footer
        assert len(page.header.paragraphs) == 1
        assert len(page.footer.paragraphs) == 1
        assert page.header.margin.left == 50.0

        # Save to temporary file
        output_path = tempfile.mktemp(suffix=".pdf")

        try:
            doc.save(output_path)
            # Verify file was created
            assert Path(output_path).exists()
        finally:
            # Clean up
            if Path(output_path).exists():
                Path(output_path).unlink()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
