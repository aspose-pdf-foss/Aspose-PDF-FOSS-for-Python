"""Tests for ParagraphAbsorber and related classes."""
from __future__ import annotations

import pytest

from aspose_pdf.document import Document
from aspose_pdf.page_size import PageSize
from aspose_pdf.text import (
    Line,
    PageMarkup,
    Paragraph,
    ParagraphAbsorber,
    Section,
    TextFragment,
)


def _page(size: PageSize = PageSize.A4):
    """Create a document with a blank page."""
    document = Document()
    page = document.pages.add(size)
    return document, page


class TestParagraphAbsorber:
    """Tests for the ParagraphAbsorber class."""

    def test_paragraph_absorber_construction_no_args(self) -> None:
        """Test that ParagraphAbsorber can be constructed with no arguments."""
        absorber = ParagraphAbsorber()
        assert absorber is not None
        assert absorber.page_markups == []

    def test_paragraph_absorber_construction_with_none(self) -> None:
        """Test that ParagraphAbsorber can be constructed with sections_search_depth=None."""
        absorber = ParagraphAbsorber(sections_search_depth=None)
        assert absorber is not None
        assert absorber.page_markups == []

    def test_paragraph_absorber_construction_with_depth_raises(self) -> None:
        """Test that ParagraphAbsorber raises TypeError for non-None sections_search_depth."""
        with pytest.raises(TypeError, match="sections_search_depth"):
            ParagraphAbsorber(sections_search_depth=1)

    def test_paragraph_absorber_visit_document(self) -> None:
        """Test that ParagraphAbsorber.visit works with a Document."""
        document, page = _page()
        page.add_text("Test text", 50, 750)
        absorber = ParagraphAbsorber()
        absorber.visit(document)
        assert len(absorber.page_markups) == 1
        assert absorber.page_markups[0].number == 1

    def test_paragraph_absorber_visit_page(self) -> None:
        """Test that ParagraphAbsorber.visit works with a Page."""
        _document, page = _page()
        page.add_text("Test text", 50, 750)
        absorber = ParagraphAbsorber()
        absorber.visit(page)
        assert len(absorber.page_markups) == 1
        assert absorber.page_markups[0].number == 1

    def test_paragraph_absorber_visit_none_raises(self) -> None:
        """Test that ParagraphAbsorber.visit raises TypeError for None."""
        absorber = ParagraphAbsorber()
        with pytest.raises(TypeError, match="page_or_doc cannot be None"):
            absorber.visit(None)

    def test_paragraph_absorber_visit_invalid_type_raises(self) -> None:
        """Test that ParagraphAbsorber.visit raises TypeError for invalid type."""
        absorber = ParagraphAbsorber()
        with pytest.raises(TypeError, match="must be a Document or Page"):
            absorber.visit("not a document")

    def test_page_markup_properties(self) -> None:
        """Test PageMarkup properties."""
        document, page = _page()
        page.add_text("Test text", 50, 750)
        absorber = ParagraphAbsorber()
        absorber.visit(document)
        page_markup = absorber.page_markups[0]
        assert page_markup.number == 1
        assert isinstance(page_markup.sections, list)

    def test_section_properties(self) -> None:
        """Test Section properties."""
        document, page = _page()
        page.add_text("Test text", 50, 750)
        absorber = ParagraphAbsorber()
        absorber.visit(document)
        page_markup = absorber.page_markups[0]
        assert len(page_markup.sections) >= 1
        section = page_markup.sections[0]
        assert isinstance(section, Section)
        assert isinstance(section.paragraphs, list)

    def test_paragraph_properties(self) -> None:
        """Test Paragraph properties."""
        document, page = _page()
        page.add_text("Test text", 50, 750)
        absorber = ParagraphAbsorber()
        absorber.visit(document)
        page_markup = absorber.page_markups[0]
        section = page_markup.sections[0]
        assert len(section.paragraphs) >= 1
        paragraph = section.paragraphs[0]
        assert isinstance(paragraph, Paragraph)
        assert isinstance(paragraph.lines, list)

    def test_line_properties(self) -> None:
        """Test Line properties."""
        document, page = _page()
        page.add_text("Test text", 50, 750)
        absorber = ParagraphAbsorber()
        absorber.visit(document)
        page_markup = absorber.page_markups[0]
        section = page_markup.sections[0]
        paragraph = section.paragraphs[0]
        assert len(paragraph.lines) >= 1
        line = paragraph.lines[0]
        assert isinstance(line, Line)
        assert isinstance(line.text, str)


class TestLineIterator:
    """Tests for Line.__iter__."""

    def test_line_iter_yields_text_fragments(self) -> None:
        """Test that Line iteration yields TextFragment objects."""
        line = Line(text="test line")
        fragments = list(line)
        assert len(fragments) == 1
        assert isinstance(fragments[0], TextFragment)
        assert fragments[0].text == "test line"

    def test_line_iter_empty_line(self) -> None:
        """Test that Line with empty text yields empty iterator."""
        line = Line(text="")
        fragments = list(line)
        assert len(fragments) == 1
        assert fragments[0].text == ""


class TestPageMarkup:
    """Tests for PageMarkup class."""

    def test_page_markup_initial_sections_empty(self) -> None:
        """Test that a new PageMarkup has an empty sections list."""
        page_markup = PageMarkup(page_number=1)
        assert page_markup.sections == []

    def test_page_markup_number(self) -> None:
        """Test that PageMarkup.number is correct."""
        page_markup = PageMarkup(page_number=5)
        assert page_markup.number == 5


class TestSection:
    """Tests for Section class."""

    def test_section_initial_paragraphs_empty(self) -> None:
        """Test that a new Section has an empty paragraphs list."""
        section = Section()
        assert section.paragraphs == []


class TestParagraph:
    """Tests for Paragraph class."""

    def test_paragraph_initial_lines_empty(self) -> None:
        """Test that a new Paragraph has an empty lines list."""
        paragraph = Paragraph()
        assert paragraph.lines == []


class TestLine:
    """Tests for Line class."""

    def test_line_default_text_empty(self) -> None:
        """Test that Line default text is empty."""
        line = Line()
        assert line.text == ""

    def test_line_custom_text(self) -> None:
        """Test that Line can be created with custom text."""
        line = Line(text="custom text")
        assert line.text == "custom text"
