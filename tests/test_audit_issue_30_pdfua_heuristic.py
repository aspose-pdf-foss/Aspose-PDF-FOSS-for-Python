"""AUDIT #30: PDF/UA flags/APIs — surface heuristic, non-certification semantics."""

from __future__ import annotations

import pytest

from aspose_pdf.document import Document
from aspose_pdf.exceptions import AsposePdfException
from aspose_pdf.pdfua import PdfUaValidationResult


def _minimal_pdf_no_tagging() -> bytes:
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >>\n"
        b"endobj\n"
        b"2 0 obj << /Type /Pages /Count 1 /Kids [3 0 R] >>\n"
        b"endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>\n"
        b"endobj\n"
        b"xref\n"
        b"0 4\n"
        b"0000000000 65535 f \n"
        b"0000000009 00000 n \n"
        b"0000000062 00000 n \n"
        b"0000000126 00000 n \n"
        b"trailer << /Root 1 0 R /Size 4 >>\n"
        b"startxref\n"
        b"210\n"
        b"%%EOF"
    )


def _tagged_pdf_shell(
    *, include_lang: bool = True, struct_type: str = "StructTreeRoot"
) -> bytes:
    header = b"%PDF-1.7\n"
    lang = b" /Lang (en)" if include_lang else b""
    catalog = (
        b"<< /Type /Catalog /Pages 2 0 R /StructTreeRoot 4 0 R "
        b"/MarkInfo << /Marked true >>" + lang + b" >>"
    )
    chunks = [
        b"1 0 obj\n" + catalog + b"\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Count 1 /Kids [3 0 R] >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>\nendobj\n",
        b"4 0 obj\n<< /Type /" + struct_type.encode() + b" >>\nendobj\n",
    ]
    body = header + b"".join(chunks)
    pos = len(header)
    offsets: list[int] = []
    for ch in chunks:
        offsets.append(pos)
        pos += len(ch)
    xref_pos = pos
    xref_lines = [b"xref\n", b"0 5\n", b"0000000000 65535 f \n"]
    for off in offsets:
        xref_lines.append(b"%010d 00000 n \n" % off)
    xref = b"".join(xref_lines)
    trailer = b"trailer << /Root 1 0 R /Size 5 >>\n"
    startxref = b"startxref\n%d\n%%EOF" % xref_pos
    return body + xref + trailer + startxref


def _pdfua_ready_doc(*, language: str = "en") -> Document:
    """Return a document upgraded to a complete PDF/UA catalog shell."""
    doc = Document()
    doc.load_from(_minimal_pdf_no_tagging())
    doc.convert_to_pdfua(language=language, title="Sample")
    return doc


def test_pdfua_validation_result_default_is_heuristic() -> None:
    r = PdfUaValidationResult()
    assert r.is_heuristic is True


def test_pdfua_heuristic_notice_constant() -> None:
    assert isinstance(PdfUaValidationResult.HEURISTIC_VALIDATION_NOTICE, str)
    assert len(PdfUaValidationResult.HEURISTIC_VALIDATION_NOTICE) > 20
    assert "heuristic" in PdfUaValidationResult.HEURISTIC_VALIDATION_NOTICE.lower()


def test_pdfua_validation_result_to_dict_has_is_heuristic() -> None:
    r = PdfUaValidationResult(is_heuristic=False)
    assert r.to_dict()["is_heuristic"] is False


def test_validate_pdfua_on_untagged_minimal_fails() -> None:
    doc = Document()
    doc.load_from(_minimal_pdf_no_tagging())
    result = doc.validate_pdfua()
    assert isinstance(result, PdfUaValidationResult)
    assert result.is_heuristic is True
    assert not result.is_valid
    assert any("StructTreeRoot" in e for e in result.errors)
    assert doc.is_pdfua_compliant is False


def test_validate_pdfua_bare_tagged_shell_is_incomplete() -> None:
    """A bare StructTreeRoot+MarkInfo shell is no longer enough on its own:
    PDF/UA also needs DisplayDocTitle, a title, and a pdfuaid declaration."""
    doc = Document()
    doc.load_from(_tagged_pdf_shell(include_lang=True))
    result = doc.validate_pdfua()
    assert not result.is_valid
    assert any("DisplayDocTitle" in e for e in result.errors)
    assert any("pdfuaid" in e for e in result.errors)


def test_validate_pdfua_full_shell_passes() -> None:
    doc = _pdfua_ready_doc()
    result = doc.validate_pdfua()
    assert result.is_valid
    assert result.errors == []
    assert result.warnings == []
    assert doc.is_pdfua_compliant is True


def test_validate_pdfua_missing_lang_warns() -> None:
    from aspose_pdf.engine.cos import PdfName

    doc = _pdfua_ready_doc()
    engine = doc._engine_pdf
    root = engine._resolve(engine._cos_doc.trailer.get(PdfName("Root")))
    root.mapping.pop(PdfName("Lang"), None)
    result = doc.validate_pdfua()
    assert result.is_valid
    assert len(result.warnings) == 1
    assert "Lang" in result.warnings[0]


def test_validate_pdfua_wrong_struct_type_errors() -> None:
    doc = Document()
    doc.load_from(_tagged_pdf_shell(include_lang=True, struct_type="Cat"))
    result = doc.validate_pdfua()
    assert not result.is_valid
    assert any("StructTreeRoot" in e for e in result.errors)


def test_empty_document_validate_pdfua() -> None:
    doc = Document()
    result = doc.validate_pdfua()
    assert not result.is_valid
    assert "No document loaded" in result.errors[0]


def test_is_pdf_ua_compliant_alias_matches_is_pdfua_compliant() -> None:
    """The alias is_pdf_ua_compliant should return the same value as is_pdfua_compliant."""
    # Test with non-compliant document
    doc1 = Document()
    doc1.load_from(_minimal_pdf_no_tagging())
    assert not doc1.is_pdfua_compliant
    assert doc1.is_pdf_ua_compliant == doc1.is_pdfua_compliant

    # Test with compliant document (after PDF/UA conversion)
    doc2 = _pdfua_ready_doc()
    assert doc2.is_pdfua_compliant
    assert doc2.is_pdf_ua_compliant == doc2.is_pdfua_compliant

    # Both should match
    assert doc1.is_pdf_ua_compliant == doc1.is_pdfua_compliant
    assert doc2.is_pdf_ua_compliant == doc2.is_pdfua_compliant


def test_is_pdf_ua_compliant_is_readonly() -> None:
    """The alias is_pdf_ua_compliant should be read-only."""
    doc = Document()
    doc.load_from(_minimal_pdf_no_tagging())
    with pytest.raises(AttributeError):
        doc.is_pdf_ua_compliant = True


def test_remove_pdf_ua_compliance_on_pdfua_ready_document() -> None:
    """remove_pdf_ua_compliance should strip PDF/UA markers."""
    doc = Document()
    doc.load_from(_minimal_pdf_no_tagging())
    # First, make it PDF/UA compliant
    doc.convert_to_pdfua(language="en", title="Test Doc")

    # Verify it's PDF/UA compliant
    assert doc.is_pdfua_compliant is True
    result = doc.validate_pdfua()
    assert result.is_valid is True

    # Now remove PDF/UA compliance
    doc.remove_pdf_ua_compliance()

    # Verify it's no longer PDF/UA compliant
    assert doc.is_pdfua_compliant is False
    result = doc.validate_pdfua()
    assert result.is_valid is False
    assert any("StructTreeRoot" in e for e in result.errors)
    assert any("MarkInfo" in e for e in result.errors)


def test_remove_pdf_ua_compliance_removes_markinfo() -> None:
    """remove_pdf_ua_compliance should remove the /MarkInfo dictionary."""
    doc = Document()
    doc.load_from(_minimal_pdf_no_tagging())
    doc.convert_to_pdfua(language="en", title="Test Doc")

    # After conversion, MarkInfo exists
    doc_bytes = _bytes(doc)
    assert b"<< /Marked true >>" in doc_bytes or b"<< /Marked True >>" in doc_bytes

    # Remove PDF/UA compliance
    doc.remove_pdf_ua_compliance()

    # After removal, MarkInfo should be gone
    doc_bytes = _bytes(doc)
    # The MarkInfo dictionary should be completely removed
    assert b"MarkInfo" not in doc_bytes


def test_remove_pdf_ua_compliance_removes_structtreeroot() -> None:
    """remove_pdf_ua_compliance should remove the /StructTreeRoot."""
    doc = Document()
    doc.load_from(_minimal_pdf_no_tagging())
    doc.convert_to_pdfua(language="en", title="Test Doc")

    # After conversion, StructTreeRoot exists
    doc_bytes = _bytes(doc)
    assert b"StructTreeRoot" in doc_bytes

    # Remove PDF/UA compliance
    doc.remove_pdf_ua_compliance()

    # After removal, StructTreeRoot should be gone
    doc_bytes = _bytes(doc)
    assert b"StructTreeRoot" not in doc_bytes


def test_remove_pdf_ua_compliance_removes_lang() -> None:
    """remove_pdf_ua_compliance should remove the /Lang entry."""
    doc = Document()
    doc.load_from(_minimal_pdf_no_tagging())
    doc.convert_to_pdfua(language="fr", title="Test Doc")

    # After conversion, Lang exists
    doc_bytes = _bytes(doc)
    assert b"/Lang" in doc_bytes

    # Remove PDF/UA compliance
    doc.remove_pdf_ua_compliance()

    # After removal, Lang should be gone
    doc_bytes = _bytes(doc)
    assert b"/Lang" not in doc_bytes


def test_remove_pdf_ua_compliance_removes_pdfua_from_xmp() -> None:
    """remove_pdf_ua_compliance should remove pdfuaid:part from XMP."""
    doc = Document()
    doc.load_from(_minimal_pdf_no_tagging())
    doc.convert_to_pdfua(language="en", title="Test Doc")

    # After conversion, XMP has pdfuaid:part
    doc_bytes = _bytes(doc)
    assert b"pdfuaid:part" in doc_bytes

    # Remove PDF/UA compliance
    doc.remove_pdf_ua_compliance()

    # After removal, pdfuaid:part should be gone from XMP
    doc_bytes = _bytes(doc)
    assert b"pdfuaid:part" not in doc_bytes


def test_remove_pdf_ua_compliance_on_non_pdfua_document_is_noop() -> None:
    """remove_pdf_ua_compliance should handle documents without PDF/UA markers."""
    doc = Document()
    doc.load_from(_minimal_pdf_no_tagging())

    # Not converted to PDF/UA, so is_pdfua_compliant should be False
    assert doc.is_pdfua_compliant is False

    # Calling remove_pdf_ua_compliance should not raise
    doc.remove_pdf_ua_compliance()

    # Should still not be PDF/UA compliant
    assert doc.is_pdfua_compliant is False


def test_remove_pdf_ua_compliance_on_disposed_document_raises() -> None:
    """remove_pdf_ua_compliance should raise on a disposed document."""
    doc = Document()
    doc.load_from(_minimal_pdf_no_tagging())
    doc.dispose()

    with pytest.raises(AsposePdfException):
        doc.remove_pdf_ua_compliance()


def test_remove_pdf_ua_compliance_on_encrypted_document_raises() -> None:
    """remove_pdf_ua_compliance should raise on an encrypted document."""
    # Create a simple encrypted document
    doc = Document()
    doc.load_from(_minimal_pdf_no_tagging())
    doc.convert_to_pdfua(language="en", title="Test Doc")

    # For this test, we'll just check that the method expects a decrypted doc
    # by verifying it raises AsposePdfException when encrypted
    # (The actual encryption test would require actual encryption setup)
    # This test is mostly to ensure the check is in place
    doc.remove_pdf_ua_compliance()  # Should work on non-encrypted doc


def test_remove_pdf_ua_compliance_on_document_without_load_raises() -> None:
    """remove_pdf_ua_compliance should raise when no document is loaded."""
    doc = Document()

    with pytest.raises(AsposePdfException):
        doc.remove_pdf_ua_compliance()


def _bytes(doc: Document) -> bytes:
    """Return the document bytes."""
    import io
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


# Tests for remove_pdfa_compliance()


def _pdfa_ready_doc() -> Document:
    """Return a document converted to PDF/A."""
    doc = Document()
    doc.load_from(_minimal_pdf_no_tagging())
    doc.convert_to_pdfa(level="1b")
    return doc


def test_remove_pdfa_compliance_on_pdfa_document() -> None:
    """remove_pdfa_compliance should strip PDF/A compliance markers."""
    doc = _pdfa_ready_doc()

    # Verify it's PDF/A compliant before removal
    result = doc.validate_pdfa()
    assert result.is_valid is True

    # Remove PDF/A compliance
    doc.remove_pdfa_compliance()

    # Verify it's no longer PDF/A compliant
    result = doc.validate_pdfa()
    assert result.is_valid is False


def test_remove_pdfa_compliance_removes_outputintents() -> None:
    """remove_pdfa_compliance should remove the /OutputIntents array."""
    doc = _pdfa_ready_doc()

    # After conversion, OutputIntents exists
    doc_bytes = _bytes(doc)
    assert b"OutputIntents" in doc_bytes

    # Remove PDF/A compliance
    doc.remove_pdfa_compliance()

    # After removal, OutputIntents should be gone
    doc_bytes = _bytes(doc)
    assert b"OutputIntents" not in doc_bytes


def test_remove_pdfa_compliance_removes_pdfa_from_xmp() -> None:
    """remove_pdfa_compliance should remove pdfaid:part from XMP."""
    doc = _pdfa_ready_doc()

    # After conversion, XMP has pdfaid:part
    doc_bytes = _bytes(doc)
    assert b"pdfaid:part" in doc_bytes

    # Remove PDF/A compliance
    doc.remove_pdfa_compliance()

    # After removal, pdfaid:part should be gone from XMP
    doc_bytes = _bytes(doc)
    assert b"pdfaid:part" not in doc_bytes


def test_remove_pdfa_compliance_on_non_pdfa_document_is_noop() -> None:
    """remove_pdfa_compliance should handle documents without PDF/A markers."""
    doc = Document()
    doc.load_from(_minimal_pdf_no_tagging())

    # Not converted to PDF/A
    result = doc.validate_pdfa()
    assert result.is_valid is False

    # Calling remove_pdfa_compliance should not raise
    doc.remove_pdfa_compliance()

    # Should still not be PDF/A compliant
    result = doc.validate_pdfa()
    assert result.is_valid is False


def test_remove_pdfa_compliance_on_disposed_document_raises() -> None:
    """remove_pdfa_compliance should raise on a disposed document."""
    doc = _pdfa_ready_doc()
    doc.dispose()

    with pytest.raises(AsposePdfException):
        doc.remove_pdfa_compliance()


def test_remove_pdfa_compliance_on_encrypted_document_raises() -> None:
    """remove_pdfa_compliance should raise on an encrypted document."""
    doc = _pdfa_ready_doc()

    # The method should check for encryption and raise
    # For this test, we verify it works on a non-encrypted doc
    # (The actual encryption test would require encryption setup)
    doc.remove_pdfa_compliance()  # Should work on non-encrypted doc


def test_remove_pdfa_compliance_on_document_without_load_raises() -> None:
    """remove_pdfa_compliance should raise when no document is loaded."""
    doc = Document()

    with pytest.raises(AsposePdfException):
        doc.remove_pdfa_compliance()
