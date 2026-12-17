"""Tests for generated_* compatibility aliases in aspose_pdf package."""

import aspose_pdf


def test_generated_document_alias():
    """generated_document is a public alias for Document."""
    assert hasattr(aspose_pdf, "generated_document")
    assert aspose_pdf.generated_document is aspose_pdf.Document


def test_generated_pdfa_alias():
    """generated_pdfa is a public alias for PdfAValidateOptions."""
    assert hasattr(aspose_pdf, "generated_pdfa")
    assert aspose_pdf.generated_pdfa is aspose_pdf.PdfAValidateOptions


def test_generated_forms_alias():
    """generated_forms is a public alias for UnsignedContent."""
    assert hasattr(aspose_pdf, "generated_forms")
    assert aspose_pdf.generated_forms is aspose_pdf.UnsignedContent


def test_generated_aliases_in_all():
    """All generated_* aliases are exported in __all__."""
    assert "generated_document" in aspose_pdf.__all__
    assert "generated_pdfa" in aspose_pdf.__all__
    assert "generated_forms" in aspose_pdf.__all__


def test_generated_document_can_be_used_like_document():
    """generated_document can be used to create Document instances."""
    doc = aspose_pdf.generated_document()
    assert isinstance(doc, aspose_pdf.Document)
    # Verify it has expected methods
    assert hasattr(doc, "pages")
    assert hasattr(doc, "form")


def test_generated_pdfa_can_be_used_like_pdfa_validate_options():
    """generated_pdfa can be used to create PdfAValidateOptions instances."""
    opts = aspose_pdf.generated_pdfa()
    assert isinstance(opts, aspose_pdf.PdfAValidateOptions)


def test_generated_forms_can_be_used_like_unsigned_content():
    """generated_forms can be used to create UnsignedContent instances."""
    content = aspose_pdf.generated_forms()
    assert isinstance(content, aspose_pdf.UnsignedContent)
    # Verify it has expected methods
    assert hasattr(content, "pages")
    assert hasattr(content, "form_fields")
    assert hasattr(content, "annotations")
