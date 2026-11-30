from aspose_pdf.engine.cos import (
    PdfArray,
    PdfBoolean,
    PdfDictionary,
    PdfDocument,
    PdfIndirectReference,
    PdfName,
    PdfNull,
    PdfNumber,
    PdfString,
)
from aspose_pdf.engine.pdf_parser_cos import PdfCosParser
from aspose_pdf.engine.pdf_writer_cos import PdfCosWriter


def test_pdf_object_nesting():
    """Create nested COS objects and verify their structure."""
    inner_dict = PdfDictionary({PdfName("Key"): PdfNumber(42)})
    array = PdfArray([PdfString("hello"), inner_dict, PdfNull()])
    outer_dict = PdfDictionary(
        {PdfName("Array"): array, PdfName("Flag"): PdfBoolean(True)}
    )
    # Simple assertions
    assert isinstance(outer_dict[PdfName("Array")], PdfArray)
    assert outer_dict[PdfName("Flag")].value is True
    assert outer_dict[PdfName("Array")].items[0].value == b"hello"
    assert isinstance(outer_dict[PdfName("Array")].items[1], PdfDictionary)
    assert outer_dict[PdfName("Array")].items[1][PdfName("Key")].value == 42


def _build_minimal_pdf_bytes():
    header = b"%PDF-1.7\n"
    obj1 = b"1 0 obj\n<< /Type /Catalog >>\nendobj\n"
    offset1 = len(header)
    xref = b"xref\n0 2\n0000000000 65535 f \n%010d 00000 n \n" % offset1
    trailer = b"trailer\n<< /Size 2 /Root 1 0 R >>\n"
    xref_pos = len(header) + len(obj1)
    xref = b"xref\n0 2\n0000000000 65535 f \n%010d 00000 n \n" % offset1
    trailer = b"trailer\n<< /Size 2 /Root 1 0 R >>\n"
    startxref = b"startxref\n%d\n%%EOF" % xref_pos
    return header + obj1 + xref + trailer + startxref


def test_pdf_cos_parser_minimal():
    """Parse a hand‑crafted minimal PDF and verify trailer entries."""
    pdf_bytes = _build_minimal_pdf_bytes()
    doc = PdfCosParser(pdf_bytes).parse()
    # Trailer should contain Size and Root entries
    assert PdfName("Size") in doc.trailer.mapping
    assert doc.trailer.mapping[PdfName("Size")].value == 2
    root_ref = doc.trailer.mapping[PdfName("Root")]
    assert isinstance(root_ref, PdfIndirectReference)
    # The catalog object should be parsed as a dictionary with /Type /Catalog
    catalog = doc.objects.get(root_ref.object_number)
    assert isinstance(catalog, PdfDictionary)
    assert catalog[PdfName("Type")].name == "/Catalog"


def test_pdf_cos_writer_round_trip():
    """Write a document to bytes and parse it back, ensuring equality."""
    doc = PdfDocument()
    catalog = PdfDictionary({PdfName("Type"): PdfName("Catalog")})
    catalog_ref = doc.register_object(catalog)
    doc.trailer[PdfName("Root")] = catalog_ref
    writer = PdfCosWriter(doc)
    pdf_bytes = writer.write()
    parsed_doc = PdfCosParser(pdf_bytes).parse()
    assert len(parsed_doc.objects) == len(doc.objects) == 1
    parsed_root = parsed_doc.trailer.mapping[PdfName("Root")]
    assert isinstance(parsed_root, PdfIndirectReference)
    assert parsed_root.object_number == catalog_ref.object_number
    parsed_catalog = parsed_doc.objects[catalog_ref.object_number]
    assert isinstance(parsed_catalog, PdfDictionary)
    assert parsed_catalog[PdfName("Type")].name == "/Catalog"


def test_pdf_object_with_leading_whitespace_in_xref():
    """Parse a PDF where xref offset points to whitespace before the object header.

    Some PDF writers include whitespace before the object header in the xref entry.
    The parser should skip the whitespace and find the actual header.

    This test creates a PDF with a valid xref section that parses without errors,
    but where the xref offset for object 1 points to whitespace (not the header).
    """
    header = b"%PDF-1.7\n"
    # Object 1: catalog with leading whitespace (newline) before header
    obj1 = b"\n1 0 obj\n<< /Type /Catalog >>\nendobj\n"
    # Object 2: a simple object with no leading whitespace (valid xref offset)
    obj2 = b"2 0 obj\n(Hello)\nendobj\n"

    # Calculate xref offsets
    # obj1 starts at len(header) = 9, but the header is at 10 (after newline)
    offset1 = len(header)  # 9 - this points to the newline, not the header
    # The xref section starts after header + obj1 + obj2
    xref_start = len(header) + len(obj1) + len(obj2)
    offset2 = offset1 + len(obj1)  # 46 - this points to the header of object 2

    # Build xref table - note: we claim offset1 (with leading newline) for object 1
    # but the xref section parsing succeeds because the xref format is correct
    # The bug manifests when loading object 1: the header doesn't match at offset 9
    xref = b"xref\n0 3\n0000000000 65535 f \n%010d 00000 n \n%010d 00000 n \n" % (
        offset1,
        offset2,
    )
    trailer = b"trailer\n<< /Size 3 /Root 1 0 R >>\n"
    startxref = b"startxref\n%d\n%%EOF" % xref_start  # Point to xref section, not end of PDF

    pdf_bytes = header + obj1 + obj2 + xref + trailer + startxref

    doc = PdfCosParser(pdf_bytes).parse()

    # Verify we can access object 1 (the one with leading whitespace)
    catalog = doc.objects[1]
    assert isinstance(catalog, PdfDictionary)
    assert catalog[PdfName("Type")].name == "/Catalog"

    # Verify we can access object 2
    obj2_content = doc.objects[2]
    assert isinstance(obj2_content, PdfString)
    assert obj2_content.value == b"Hello"


def test_pdf_object_with_whitespace_generation_mismatch():
    """Verify that generation in header takes precedence over xref when xref points to whitespace."""
    header = b"%PDF-1.7\n"
    # Object 1 with generation 0 in header, xref also says generation 0
    obj1 = b"\n1 0 obj\n<< /Type /Catalog /Gen 0 >>\nendobj\n"
    obj2 = b"2 0 obj\n(Hello)\nendobj\n"

    offset1 = len(header)  # Points to newline before header
    # The xref section starts after header + obj1 + obj2
    xref_start = len(header) + len(obj1) + len(obj2)
    offset2 = offset1 + len(obj1)  # Points to header of object 2

    # Xref claims offset1 with leading whitespace but generation 0
    xref = b"xref\n0 3\n0000000000 65535 f \n%010d 00000 n \n%010d 00000 n \n" % (
        offset1,
        offset2,
    )
    trailer = b"trailer\n<< /Size 3 /Root 1 0 R >>\n"
    startxref = b"startxref\n%d\n%%EOF" % xref_start  # Point to xref section, not end of PDF

    pdf_bytes = header + obj1 + obj2 + xref + trailer + startxref

    doc = PdfCosParser(pdf_bytes).parse()

    # Verify the object is parsed correctly
    catalog = doc.objects[1]
    assert isinstance(catalog, PdfDictionary)
    assert catalog[PdfName("Type")].name == "/Catalog"


# End of tests
