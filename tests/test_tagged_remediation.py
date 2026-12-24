"""Public tagged-PDF remediation API tests."""

from __future__ import annotations

import io

import pytest

from aspose_pdf import Document, StructureElement, TaggedContent
from aspose_pdf.engine.cos import PdfArray, PdfDictionary, PdfName, PdfNumber
from aspose_pdf.engine.simple_pdf import SimplePdf
from aspose_pdf.exceptions import PdfValidationException

_TWO_BLOCKS = (
    b"BT /F1 24 Tf 1 0 0 1 72 700 Tm (Heading) Tj ET\n"
    b"BT /F1 12 Tf 1 0 0 1 72 680 Tm (Body text) Tj ET"
)


def _auto_tagged_document() -> Document:
    document = Document()
    document._engine_pdf = SimplePdf(
        pages=[(0, 0, 612, 792)], page_contents=[_TWO_BLOCKS]
    )
    document._engine_pdf._ensure_cos()
    assert document.auto_tag() == 2
    return document


def test_tagged_content_is_public_and_edits_roundtrip() -> None:
    document = _auto_tagged_document()

    tagged = document.tagged_content
    assert isinstance(tagged, TaggedContent)
    heading, body = tagged.root_elements
    assert isinstance(heading, StructureElement)
    assert [heading.structure_type, body.structure_type] == ["H1", "P"]
    assert heading.page_number == 1
    assert heading.mcids == (0,)
    assert heading.parent is None

    heading.structure_type = "Figure"
    heading.alt_text = "Диаграмма продаж"
    heading.actual_text = "Sales chart"
    tagged.set_reading_order([body, heading])

    output = io.BytesIO()
    document.save(output)
    reloaded = Document().load_from(output.getvalue())
    first, second = reloaded.tagged_content.root_elements

    assert [first.structure_type, second.structure_type] == ["P", "Figure"]
    assert second.alt_text == "Диаграмма продаж"
    assert second.actual_text == "Sales chart"
    assert reloaded.tagged_content.element_for_mcid(1, 0) == second


def test_reparent_and_remove_clean_parent_tree_mappings() -> None:
    document = _auto_tagged_document()
    tagged = document.tagged_content
    heading, body = tagged.root_elements

    section = tagged.add_element("Sect", index=0)
    heading.move_to(section)

    assert [element.structure_type for element in tagged.root_elements] == [
        "Sect",
        "P",
    ]
    assert section.children == [heading]
    assert heading.parent == section

    section.remove()

    assert tagged.root_elements == [body]
    assert tagged.element_for_mcid(1, 0) is None
    assert tagged.element_for_mcid(1, 1) == body
    with pytest.raises(PdfValidationException, match="no longer attached"):
        _ = heading.structure_type


def test_add_element_repairs_missing_mcid_mapping() -> None:
    content = b"/Figure <</MCID 3>> BDC q Q EMC"
    document = Document()
    document._engine_pdf = SimplePdf(
        pages=[(0, 0, 612, 792)], page_contents=[content]
    )
    document._engine_pdf._ensure_cos()

    figure = document.tagged_content.add_element(
        "Figure",
        page_number=1,
        mcids=[3],
        alt_text="Decorative divider",
    )

    assert figure.page_number == 1
    assert figure.mcids == (3,)
    assert document.tagged_content.element_for_mcid(1, 3) == figure
    with pytest.raises(PdfValidationException, match="already mapped"):
        document.tagged_content.add_element("P", page_number=1, mcids=[3])

    document.convert_to_pdfua(title="Remediated document")
    result = document.validate_pdfua()
    assert not any("MCID 3" in warning for warning in result.warnings)


def test_reading_order_preserves_non_structure_kids() -> None:
    content = b"/Sect <</MCID 0>> BDC q Q EMC"
    document = Document()
    document._engine_pdf = SimplePdf(
        pages=[(0, 0, 612, 792)], page_contents=[content]
    )
    document._engine_pdf._ensure_cos()
    tagged = document.tagged_content

    section = tagged.add_element("Sect", page_number=1, mcids=[0])
    first = section.add_child("P")
    second = section.add_child("Figure", alt_text="Chart")
    section.set_reading_order([second, first])

    assert section.mcids == (0,)
    assert section.children == [second, first]
    raw_kids = document._engine_pdf._resolve(
        section._element.mapping.get(PdfName("K"))
    )
    assert isinstance(raw_kids, PdfArray)
    assert isinstance(document._engine_pdf._resolve(raw_kids.items[0]), PdfNumber)


def test_move_rejects_descendant_parent_and_foreign_elements() -> None:
    document = _auto_tagged_document()
    tagged = document.tagged_content
    parent = tagged.add_element("Sect")
    child = parent.add_child("P")

    with pytest.raises(PdfValidationException, match="descendant"):
        parent.move_to(child)

    foreign = _auto_tagged_document().tagged_content.root_elements[0]
    with pytest.raises(ValueError, match="different document"):
        tagged.move(foreign)


def test_invalid_move_index_does_not_detach_element() -> None:
    document = _auto_tagged_document()
    tagged = document.tagged_content
    heading, body = tagged.root_elements

    with pytest.raises(IndexError, match="out of range"):
        heading.move_to(index=10)

    assert tagged.root_elements == [heading, body]
    assert tagged.element_for_mcid(1, 0) == heading


def test_remediation_handles_parent_tree_number_tree_kids() -> None:
    document = _auto_tagged_document()
    engine = document._engine_pdf
    catalog = engine._resolve(engine._cos_doc.trailer.get(PdfName("Root")))
    struct_root = engine._resolve(catalog.mapping.get(PdfName("StructTreeRoot")))
    parent_tree = engine._resolve(struct_root.mapping.get(PdfName("ParentTree")))
    nums = parent_tree.mapping.pop(PdfName("Nums"))
    leaf = engine._cos_doc.register_object(PdfDictionary({PdfName("Nums"): nums}))
    parent_tree.mapping[PdfName("Kids")] = PdfArray([leaf])

    tagged = document.tagged_content
    heading, body = tagged.root_elements
    assert tagged.element_for_mcid(1, 0) == heading

    heading.remove()
    assert tagged.element_for_mcid(1, 0) is None
    assert tagged.element_for_mcid(1, 1) == body

    figure = tagged.add_element(
        "Figure", page_number=1, mcids=[2], alt_text="Chart"
    )
    assert tagged.element_for_mcid(1, 2) == figure
    assert PdfName("Kids") not in parent_tree.mapping
    assert isinstance(parent_tree.mapping.get(PdfName("Nums")), PdfArray)


def test_alternative_text_is_an_alias_for_alt_text() -> None:
    """Test that alternative_text is a working alias for alt_text."""
    document = _auto_tagged_document()
    tagged = document.tagged_content
    heading, body = tagged.root_elements

    # Test 1: Setting alt_text and reading via alternative_text
    heading.alt_text = "Alt1"
    assert heading.alternative_text == "Alt1"

    # Test 2: Setting alternative_text and reading via alt_text
    heading.alternative_text = "Alt2"
    assert heading.alt_text == "Alt2"

    # Test 3: Both properties return the same value
    heading.alt_text = "Shared"
    assert heading.alt_text == heading.alternative_text == "Shared"

    # Test 4: Setting alternative_text to None removes the entry
    heading.alternative_text = None
    assert heading.alt_text is None
    assert heading.alternative_text is None

    # Test 5: Setting alternative_text to empty string removes the entry
    body.alt_text = "BodyAlt"
    body.alternative_text = ""
    assert body.alt_text is None
    assert body.alternative_text is None

    # Test 6: Setting non-string raises TypeError via alternative_text
    with pytest.raises(TypeError, match="Alt text must be a string or None"):
        heading.alternative_text = 123

    with pytest.raises(TypeError, match="Alt text must be a string or None"):
        heading.alternative_text = ["list", "not", "allowed"]


def test_root_element_returns_first_element() -> None:
    """Test that root_element returns the first root element."""
    document = _auto_tagged_document()
    tagged = document.tagged_content
    heading, body = tagged.root_elements

    # root_element should return the first element (by value equality)
    assert tagged.root_element == heading
    assert tagged.root_element != body
    assert tagged.root_element.structure_type == "H1"


def test_root_element_is_none_when_empty() -> None:
    """Test that root_element returns None when no structure tree exists."""
    document = Document()
    # Auto-tag creates a structure tree; we need one without
    tagged = document.tagged_content

    # Without auto-tagging or manual element addition, root_elements should be empty
    assert tagged.root_elements == []
    # root_element should return None
    assert tagged.root_element is None


def test_root_element_matches_root_elements_first() -> None:
    """Test that root_element is equivalent to root_elements[0]."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    # Verify root_element returns the same as root_elements[0]
    assert tagged.root_element == tagged.root_elements[0]


def test_append_child_moves_element_to_children() -> None:
    """Test that append_child moves an existing element as a child."""
    document = _auto_tagged_document()
    tagged = document.tagged_content
    heading, body = tagged.root_elements

    # Append heading directly to body (both are root elements)
    # This moves heading from being a root element to being a child of body
    body.append_child(heading)

    # Verify heading is now a child of body
    assert body.children == [heading]
    assert heading.parent == body
    # Verify heading is no longer a root element
    assert tagged.root_elements == [body]


def test_append_child_validates_element_type() -> None:
    """Test that append_child raises TypeError for non-StructureElement."""
    document = _auto_tagged_document()
    tagged = document.tagged_content
    root_element = tagged.root_element

    with pytest.raises(TypeError, match="element must be a StructureElement"):
        root_element.append_child("not an element")


def test_append_child_validates_document_ownership() -> None:
    """Test that append_child raises ValueError for elements from different documents."""
    document1 = _auto_tagged_document()
    document2 = _auto_tagged_document()
    tagged1 = document1.tagged_content
    tagged2 = document2.tagged_content

    root1 = tagged1.root_element
    root2 = tagged2.root_element

    with pytest.raises(ValueError, match="different document"):
        root1.append_child(root2)


def test_append_child_preserves_element_identity() -> None:
    """Test that append_child preserves the element's identity (not creating a copy)."""
    document = _auto_tagged_document()
    tagged = document.tagged_content
    heading = tagged.root_element

    section = tagged.add_element("Sect")
    section.append_child(heading)

    # The element's underlying object should be the same
    assert section.children[0]._element is heading._element
    # The element should still be equal
    assert section.children[0] == heading


def test_tagged_content_set_title() -> None:
    """Test that TaggedContent.set_title sets the document title."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    tagged.set_title("Test Tagged Document")

    assert document.title == "Test Tagged Document"

    # Test that the title persists after save and load
    output = io.BytesIO()
    document.save(output)
    reloaded = Document().load_from(output.getvalue())
    assert reloaded.title == "Test Tagged Document"


def test_tagged_content_set_language() -> None:
    """Test that TaggedContent.set_language sets the document language."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    tagged.set_language("en-US")

    assert document.language == "en-US"

    # Test that the language persists after save and load
    output = io.BytesIO()
    document.save(output)
    reloaded = Document().load_from(output.getvalue())
    assert reloaded.language == "en-US"


def test_tagged_content_create_sect_element() -> None:
    """Test that TaggedContent.create_sect_element creates a Section element."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    sect = tagged.create_sect_element()

    assert isinstance(sect, StructureElement)
    assert sect.structure_type == "Sect"
    assert sect.parent is None
    assert sect in tagged.root_elements


def test_tagged_content_create_header_element() -> None:
    """Test that TaggedContent.create_header_element creates Header elements."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    h1 = tagged.create_header_element(1)
    h2 = tagged.create_header_element(2)
    h6 = tagged.create_header_element(6)

    assert h1.structure_type == "H1"
    assert h2.structure_type == "H2"
    assert h6.structure_type == "H6"


def test_tagged_content_create_header_element_invalid_level() -> None:
    """Test that TaggedContent.create_header_element validates level."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    with pytest.raises(ValueError, match="level must be between 1 and 6"):
        tagged.create_header_element(0)

    with pytest.raises(ValueError, match="level must be between 1 and 6"):
        tagged.create_header_element(7)

    with pytest.raises(TypeError, match="level must be an integer"):
        tagged.create_header_element("1")


def test_tagged_content_create_paragraph_element() -> None:
    """Test that TaggedContent.create_paragraph_element creates a P element."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    p = tagged.create_paragraph_element()

    assert isinstance(p, StructureElement)
    assert p.structure_type == "P"


def test_tagged_content_create_span_element() -> None:
    """Test that TaggedContent.create_span_element creates a Span element."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    span = tagged.create_span_element()

    assert isinstance(span, StructureElement)
    assert span.structure_type == "Span"


def test_tagged_content_create_link_element() -> None:
    """Test that TaggedContent.create_link_element creates a Link element."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    link = tagged.create_link_element()

    assert isinstance(link, StructureElement)
    assert link.structure_type == "Link"


def test_tagged_content_create_figure_element() -> None:
    """Test that TaggedContent.create_figure_element creates a Figure element."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    figure = tagged.create_figure_element()

    assert isinstance(figure, StructureElement)
    assert figure.structure_type == "Figure"


def test_tagged_content_create_note_element() -> None:
    """Test that TaggedContent.create_note_element creates a Note element."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    note = tagged.create_note_element()

    assert isinstance(note, StructureElement)
    assert note.structure_type == "Note"


def test_tagged_content_title_language_methods() -> None:
    """Test that Title and Language set via TaggedContent methods work correctly."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    # Test set_title
    tagged.set_title("Document Title")
    assert document.title == "Document Title"

    # Test set_language
    tagged.set_language("fr-FR")
    assert document.language == "fr-FR"

    # Test that both persist after save and load
    output = io.BytesIO()
    document.save(output)
    reloaded = Document().load_from(output.getvalue())

    assert reloaded.title == "Document Title"
    assert reloaded.language == "fr-FR"


def test_tagged_content_convenience_methods() -> None:
    """Test that convenience methods create correct structure elements."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    # Test all convenience methods
    sect = tagged.create_sect_element()
    h1 = tagged.create_header_element(1)
    h2 = tagged.create_header_element(2)
    h3 = tagged.create_header_element(3)
    h4 = tagged.create_header_element(4)
    h5 = tagged.create_header_element(5)
    h6 = tagged.create_header_element(6)
    p = tagged.create_paragraph_element()
    span = tagged.create_span_element()
    link = tagged.create_link_element()
    figure = tagged.create_figure_element()
    note = tagged.create_note_element()

    assert sect.structure_type == "Sect"
    assert h1.structure_type == "H1"
    assert h2.structure_type == "H2"
    assert h3.structure_type == "H3"
    assert h4.structure_type == "H4"
    assert h5.structure_type == "H5"
    assert h6.structure_type == "H6"
    assert p.structure_type == "P"
    assert span.structure_type == "Span"
    assert link.structure_type == "Link"
    assert figure.structure_type == "Figure"
    assert note.structure_type == "Note"


def test_tagged_content_create_table_element() -> None:
    """Test that TaggedContent.create_table_element creates a Table element."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    table = tagged.create_table_element()

    assert isinstance(table, StructureElement)
    assert table.structure_type == "Table"
    assert table.parent is None
    assert table in tagged.root_elements


def test_struct_tree_root_element_exists() -> None:
    """Test that TaggedContent.struct_tree_root_element returns the StructTreeRoot element."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    struct_tree_root = tagged.struct_tree_root_element

    assert isinstance(struct_tree_root, StructureElement)
    assert struct_tree_root.structure_type == "Document"
    assert struct_tree_root.parent is None
    # StructTreeRoot contains the root_elements, it's not one of them
    assert struct_tree_root.children == tagged.root_elements


def test_struct_tree_root_element_child_elements() -> None:
    """Test that struct_tree_root_element.child_elements returns child structure elements."""
    document = _auto_tagged_document()
    tagged = document.tagged_content

    struct_tree_root = tagged.struct_tree_root_element
    child_elements = struct_tree_root.child_elements

    assert isinstance(child_elements, list)
    assert all(isinstance(elem, StructureElement) for elem in child_elements)
    assert len(child_elements) == len(struct_tree_root.children)
    assert child_elements == struct_tree_root.children


def test_struct_tree_root_element_creates_when_needed() -> None:
    """Test that struct_tree_root_element creates the structure tree if needed."""
    document = Document()
    tagged = document.tagged_content

    struct_tree_root = tagged.struct_tree_root_element

    # After first access, the structure tree should be created
    assert isinstance(struct_tree_root, StructureElement)
    assert struct_tree_root.structure_type == "Document"
    # Re-access should return the same element
    struct_tree_root_2 = tagged.struct_tree_root_element
    assert isinstance(struct_tree_root_2, StructureElement)
    assert struct_tree_root_2._element is struct_tree_root._element
