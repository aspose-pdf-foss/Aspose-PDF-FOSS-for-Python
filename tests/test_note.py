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
