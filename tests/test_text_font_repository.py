"""Tests for FontRepository as exposed in aspose_pdf.text.

This verifies that FontRepository is accessible from the text module
to match the Aspose.PDF for Python via .NET API.
"""

import aspose_pdf
import aspose_pdf.text


def test_font_repository_exists_in_text_module():
    """FontRepository must be accessible from aspose_pdf.text."""
    assert hasattr(aspose_pdf.text, "FontRepository")


def test_font_repository_in_text_all():
    """FontRepository must be listed in aspose_pdf.text.__all__."""
    assert "FontRepository" in aspose_pdf.text.__all__


def test_font_repository_same_object():
    """aspose_pdf.text.FontRepository must be the same class as font_repository.FontRepository."""
    from aspose_pdf.font_repository import FontRepository as FR
    assert aspose_pdf.text.FontRepository is FR


def test_font_repository_accessible_from_main_package():
    """FontRepository must also be accessible from the main aspose_pdf package."""
    assert hasattr(aspose_pdf, "FontRepository")
    assert aspose_pdf.text.FontRepository is aspose_pdf.FontRepository


def test_font_repository_find_font():
    """FontRepository.find_font must work through the text module."""
    result = aspose_pdf.text.FontRepository.find_font("Arial")
    # The font may or may not be found depending on system fonts,
    # but the method should be callable without error
    assert result is None or hasattr(result, "name")


def test_font_repository_methods_available():
    """All expected class methods must be available on FontRepository."""
    repo = aspose_pdf.text.FontRepository
    assert callable(repo.find_font)
    assert callable(repo.add_source)
    assert callable(repo.clear_sources)
    assert callable(repo.reset_sources)
    assert callable(repo.get_sources)
    assert callable(repo.get_available_fonts)
    assert callable(repo.open_font)


def test_no_circular_import_issue():
    """Importing aspose_pdf.text must not fail due to circular imports.

    This test verifies that importing aspose_pdf.text works correctly
    even though it imports FontRepository from font_repository.
    All existing text module members should still be accessible.
    """
    import aspose_pdf.text as txt
    # All expected members should be accessible
    assert hasattr(txt, "TextFragment")
    assert hasattr(txt, "TextAbsorber")
    assert hasattr(txt, "TextState")
    assert hasattr(txt, "FontRepository")
    assert hasattr(txt, "TextSearchOptions")
    # Test that we can actually use them
    frag = txt.TextFragment(page_index=1, text="test")
    assert frag.text == "test"
