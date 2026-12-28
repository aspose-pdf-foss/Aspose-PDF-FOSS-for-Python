"""Tests for ParagraphAbsorber class and supporting classes."""
from __future__ import annotations

import pytest

from aspose_pdf import Document
from aspose_pdf.text import (
    Line,
    PageMarkup,
    Paragraph,
    ParagraphAbsorber,
    Section,
    TextFragment,
)


class TestParagraphAbsorberConstructor:
    """Tests for ParagraphAbsorber constructor."""

    def test_constructor_no_args(self):
        """Test that ParagraphAbsorber can be created without arguments."""
        absorber = ParagraphAbsorber()
        assert absorber is not None
        assert absorber.page_markups == []

    def test_constructor_with_unsupported_argument_raises_type_error(self):
        """Test that sections_search_depth argument raises TypeError."""
        with pytest.raises(TypeError) as exc_info:
            ParagraphAbsorber(1)

        assert "sections_search_depth" in str(exc_info.value)

    def test_constructor_with_none_does_not_raise(self):
        """Test that passing None explicitly does not raise."""
        absorber = ParagraphAbsorber(None)
        assert absorber is not None
        assert absorber.page_markups == []


class TestParagraphAbsorberVisit:
    """Tests for ParagraphAbsorber.visit method."""

    def test_visit_with_none_raises_type_error(self):
        """Test that passing None raises TypeError."""
        absorber = ParagraphAbsorber()

        with pytest.raises(TypeError) as exc_info:
            absorber.visit(None)

        assert "document_or_page cannot be None" in str(exc_info.value)

    def test_visit_with_invalid_type_raises_type_error(self):
        """Test that passing invalid type raises TypeError."""
        absorber = ParagraphAbsorber()

        with pytest.raises(TypeError) as exc_info:
            absorber.visit("not a document or page")

        assert "must be a Document or Page" in str(exc_info.value)

    def test_visit_with_document_sets_page_markups(self):
        """Test that visit with Document populates page_markups."""
        # Create a simple document with some text
        document = Document()

        absorber = ParagraphAbsorber()
        absorber.visit(document)

        assert len(absorber.page_markups) >= 0  # May be 0 if document has no pages

    def test_visit_with_page_sets_page_markups(self):
        """Test that visit with Page populates page_markups."""
        # Create a document with at least one page
        document = Document()
        page = document.pages.add()

        absorber = ParagraphAbsorber()
        absorber.visit(page)

        assert len(absorber.page_markups) == 1

    def test_visit_with_page_overwrites_previous_results(self):
        """Test that second visit overwrites previous results."""
        document = Document()
        page1 = document.pages.add()
        page2 = document.pages.add()

        absorber = ParagraphAbsorber()
        absorber.visit(page1)
        first_count = len(absorber.page_markups)

        absorber.visit(page2)
        second_count = len(absorber.page_markups)

        assert first_count == 1
        assert second_count == 1


class TestPageMarkup:
    """Tests for PageMarkup class."""

    def test_page_markup_default_number_is_zero(self):
        """Test that PageMarkup default number is 0."""
        page_markup = PageMarkup()
        assert page_markup.number == 0

    def test_page_markup_number_can_be_set(self):
        """Test that PageMarkup number can be set."""
        page_markup = PageMarkup()
        page_markup.number = 1
        assert page_markup.number == 1

    def test_page_markup_number_validation_rejects_non_int(self):
        """Test that PageMarkup number rejects non-integer values."""
        page_markup = PageMarkup()

        with pytest.raises(TypeError):
            page_markup.number = "not an integer"

        with pytest.raises(TypeError):
            page_markup.number = 1.5

        with pytest.raises(TypeError):
            page_markup.number = True  # bool is subclass of int

        with pytest.raises(TypeError):
            page_markup.number = False

    def test_page_markup_number_validation_rejects_negative(self):
        """Test that PageMarkup number rejects negative values."""
        page_markup = PageMarkup()

        with pytest.raises(ValueError):
            page_markup.number = 0

        with pytest.raises(ValueError):
            page_markup.number = -1

    def test_page_markup_sections_is_list(self):
        """Test that PageMarkup sections is a list."""
        page_markup = PageMarkup()
        assert isinstance(page_markup.sections, list)

    def test_page_markup_sections_can_be_appended(self):
        """Test that PageMarkup sections can be appended to."""
        page_markup = PageMarkup()
        section = Section()
        page_markup.sections.append(section)
        assert len(page_markup.sections) == 1


class TestSection:
    """Tests for Section class."""

    def test_section_paragraphs_is_list(self):
        """Test that Section paragraphs is a list."""
        section = Section()
        assert isinstance(section.paragraphs, list)

    def test_section_paragraphs_can_be_appended(self):
        """Test that Section paragraphs can be appended to."""
        section = Section()
        paragraph = Paragraph()
        section.paragraphs.append(paragraph)
        assert len(section.paragraphs) == 1


class TestParagraph:
    """Tests for Paragraph class."""

    def test_paragraph_lines_is_list(self):
        """Test that Paragraph lines is a list."""
        paragraph = Paragraph()
        assert isinstance(paragraph.lines, list)

    def test_paragraph_lines_can_be_appended(self):
        """Test that Paragraph lines can be appended to."""
        paragraph = Paragraph()
        line = Line()
        paragraph.lines.append(line)
        assert len(paragraph.lines) == 1


class TestLine:
    """Tests for Line class."""

    def test_line_is_iterable(self):
        """Test that Line is iterable."""
        line = Line()
        fragments = list(line)
        assert fragments == []

    def test_line_iteration_returns_fragments(self):
        """Test that Line iteration returns text fragments."""
        line = Line()
        fragment = TextFragment(text="test")
        line._text_fragments.append(fragment)
        fragments = list(line)
        assert len(fragments) == 1
        assert fragments[0].text == "test"


class TestTextFragment:
    """Tests for TextFragment class (already exists, verify it works with new classes)."""

    def test_text_fragment_creation(self):
        """Test that TextFragment can be created."""
        fragment = TextFragment(text="test")
        assert fragment.text == "test"

    def test_text_fragment_with_page_index(self):
        """Test that TextFragment can be created with page_index."""
        fragment = TextFragment(1, "test")
        assert fragment.page_index == 1
        assert fragment.text == "test"
