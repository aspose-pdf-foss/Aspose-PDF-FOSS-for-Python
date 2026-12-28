"""Tests for the Note class (footnote support in TextFragment).

Covers:
- Note class instantiation with and without content
- foot_note property on TextFragment
- Type checking when assigning foot_note
"""

import pytest

import aspose_pdf
from aspose_pdf.text import Note, TextFragment


class TestNote:
    """Tests for the Note class."""

    def test_note_default_constructor(self) -> None:
        """Note() creates a note with empty content."""
        note = Note()
        assert note._content == ""

    def test_note_constructor_with_content(self) -> None:
        """Note(content) creates a note with the specified content."""
        note = Note("This is the footnote content.")
        assert note._content == "This is the footnote content."

    def test_note_content_empty_string(self) -> None:
        """Note('') creates a note with empty string content."""
        note = Note("")
        assert note._content == ""

    def test_note_content_none_allowed(self) -> None:
        """Note(None) creates a note with empty content."""
        note = Note(None)
        assert note._content == ""

    def test_note_content_type_error(self) -> None:
        """Note(content) raises TypeError for non-string content."""
        with pytest.raises(TypeError) as exc_info:
            Note(123)
        assert "content must be a string or None" in str(exc_info.value)
        assert "int" in str(exc_info.value)


class TestTextFragmentFootNote:
    """Tests for TextFragment.foot_note property."""

    def test_foot_note_default_is_none(self) -> None:
        """TextFragment.foot_note defaults to None."""
        fragment = TextFragment("test text")
        assert fragment.foot_note is None

    def test_foot_note_set_with_note(self) -> None:
        """TextFragment.foot_note can be set with a Note object."""
        fragment = TextFragment("test text")
        note = Note("Footnote content")
        fragment.foot_note = note
        assert fragment.foot_note is note

    def test_foot_note_set_empty_note(self) -> None:
        """TextFragment.foot_note can be set with an empty Note."""
        fragment = TextFragment("test text")
        note = Note()
        fragment.foot_note = note
        assert fragment.foot_note is note

    def test_foot_note_set_none(self) -> None:
        """TextFragment.foot_note can be set to None."""
        fragment = TextFragment("test text")
        note = Note("Content")
        fragment.foot_note = note
        fragment.foot_note = None
        assert fragment.foot_note is None

    def test_foot_note_type_error(self) -> None:
        """TextFragment.foot_note raises TypeError for non-Note value."""
        fragment = TextFragment("test text")
        with pytest.raises(TypeError) as exc_info:
            fragment.foot_note = "not a note"
        assert "foot_note must be a Note or None" in str(exc_info.value)
        assert "str" in str(exc_info.value)

    def test_foot_note_int_type_error(self) -> None:
        """TextFragment.foot_note raises TypeError for int value."""
        fragment = TextFragment("test text")
        with pytest.raises(TypeError) as exc_info:
            fragment.foot_note = 123
        assert "foot_note must be a Note or None" in str(exc_info.value)
        assert "int" in str(exc_info.value)

    def test_foot_note_with_aspose_pdf_import(self) -> None:
        """Note can be imported and used as aspose_pdf.Note."""
        fragment = TextFragment("test text")
        note = aspose_pdf.Note("Content from import")
        fragment.foot_note = note
        assert fragment.foot_note is note
        assert fragment.foot_note._content == "Content from import"


class TestNoteTextProperty:
    """Tests for Note.text property."""

    def test_note_text_default_empty(self) -> None:
        """Note.text defaults to empty string."""
        note = Note()
        assert note.text == ""

    def test_note_text_getter(self) -> None:
        """Note.text returns the content set via constructor."""
        note = Note("Footnote content")
        assert note.text == "Footnote content"

    def test_note_text_setter(self) -> None:
        """Note.text can be set to a new value."""
        note = Note("Original content")
        note.text = "New content"
        assert note.text == "New content"
        assert note._content == "New content"

    def test_note_text_type_error(self) -> None:
        """Note.text raises TypeError for non-string value."""
        note = Note("Content")
        with pytest.raises(TypeError) as exc_info:
            note.text = 123
        assert "text must be a string" in str(exc_info.value)
        assert "int" in str(exc_info.value)


class TestTextFragmentEndNote:
    """Tests for TextFragment.end_note property."""

    def test_end_note_default_is_none(self) -> None:
        """TextFragment.end_note defaults to None."""
        fragment = TextFragment("test text")
        assert fragment.end_note is None

    def test_end_note_set_with_note(self) -> None:
        """TextFragment.end_note can be set with a Note object."""
        fragment = TextFragment("test text")
        note = Note("Endnote content")
        fragment.end_note = note
        assert fragment.end_note is note

    def test_end_note_set_empty_note(self) -> None:
        """TextFragment.end_note can be set with an empty Note."""
        fragment = TextFragment("test text")
        note = Note()
        fragment.end_note = note
        assert fragment.end_note is note

    def test_end_note_set_none(self) -> None:
        """TextFragment.end_note can be set to None."""
        fragment = TextFragment("test text")
        note = Note("Content")
        fragment.end_note = note
        fragment.end_note = None
        assert fragment.end_note is None

    def test_end_note_type_error(self) -> None:
        """TextFragment.end_note raises TypeError for non-Note value."""
        fragment = TextFragment("test text")
        with pytest.raises(TypeError) as exc_info:
            fragment.end_note = "not a note"
        assert "end_note must be a Note or None" in str(exc_info.value)
        assert "str" in str(exc_info.value)

    def test_end_note_int_type_error(self) -> None:
        """TextFragment.end_note raises TypeError for int value."""
        fragment = TextFragment("test text")
        with pytest.raises(TypeError) as exc_info:
            fragment.end_note = 123
        assert "end_note must be a Note or None" in str(exc_info.value)
        assert "int" in str(exc_info.value)

    def test_end_note_with_aspose_pdf_import(self) -> None:
        """end_note can be imported and used as aspose_pdf.Note."""
        fragment = TextFragment("test text")
        note = aspose_pdf.Note("Endnote content from import")
        fragment.end_note = note
        assert fragment.end_note is note
        assert fragment.end_note._content == "Endnote content from import"

    def test_end_note_text_property(self) -> None:
        """TextFragment.end_note.text can be accessed and modified."""
        fragment = TextFragment("test text")
        fragment.end_note = Note("Original text")
        fragment.end_note.text = "***"
        assert fragment.end_note.text == "***"
        assert fragment.end_note._content == "***"

    def test_end_note_affects_document_size(self, tmp_path) -> None:
        """TextFragment.end_note affects the saved PDF file size."""
        import aspose_pdf as ap

        # Create document with endnote
        doc_with_endnote = ap.Document()
        page1 = doc_with_endnote.pages.add()
        frag1 = ap.text.TextFragment("Text with endnote")
        frag1.text_state.font = ap.text.FontRepository.find_font("Helvetica")
        frag1.text_state.font_size = 12
        frag1.end_note = ap.Note("Endnote content")
        page1.paragraphs.add(frag1)

        # Create document without endnote (same content)
        doc_without_endnote = ap.Document()
        page2 = doc_without_endnote.pages.add()
        frag2 = ap.text.TextFragment("Text with endnote")
        frag2.text_state.font = ap.text.FontRepository.find_font("Helvetica")
        frag2.text_state.font_size = 12
        page2.paragraphs.add(frag2)

        # Save both documents
        path_with = tmp_path / "with_endnote.pdf"
        path_without = tmp_path / "without_endnote.pdf"
        doc_with_endnote.save(path_with)
        doc_without_endnote.save(path_without)

        # The document with endnote should be larger (endnote content is rendered)
        size_with = path_with.stat().st_size
        size_without = path_without.stat().st_size
        assert size_with > size_without, (
            f"Document with endnote ({size_with} bytes) should be larger "
            f"than without ({size_without} bytes)"
        )
