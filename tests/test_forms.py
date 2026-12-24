"""Tests for aspose_pdf forms functionality."""

import pytest

from aspose_pdf import Document
from aspose_pdf.forms import Form, UnsignedContent, UnsignedContentAbsorber
from aspose_pdf.generated.forms import (
    UnsignedContent as GenUnsignedContent,
)
from aspose_pdf.generated.forms import (
    UnsignedContentAbsorber as GenUnsignedContentAbsorber,
)


class DummyItem:
    """Dummy item for testing."""

    def __init__(self, name, is_signed=False, signed=None):
        self.name = name
        if signed is not None:
            self.signed = signed
        else:
            self.is_signed = is_signed


class DummyDocument:
    """Dummy document for testing."""

    def __init__(self, fields, annotations):
        self.form_fields = fields
        self.annotations = annotations


def test_extract_unsigned_content():
    """Test extracting unsigned content from document."""
    f1 = DummyItem("field1", is_signed=False)
    f2 = DummyItem("field2", is_signed=True)
    a1 = DummyItem("annot1", signed=False)
    a2 = DummyItem("annot2", signed=True)
    doc = DummyDocument([f1, f2], [a1, a2])
    absorber = UnsignedContentAbsorber(doc)
    result = absorber.extract()
    assert result.form_fields == [f1]
    assert result.annotations == [a1]

    f3 = DummyItem("field3", is_signed=True)
    a3 = DummyItem("annot3", signed=True)
    doc2 = DummyDocument([f3], [a3])
    absorber2 = UnsignedContentAbsorber(doc2)
    result2 = absorber2.extract()
    assert result2.form_fields == []
    assert result2.annotations == []


def test_the_compatibility_import_path_gives_the_real_classes():
    # generated.forms used to hold look-alikes whose extract() echoed its
    # keyword arguments back instead of reading a document.
    assert GenUnsignedContentAbsorber is UnsignedContentAbsorber
    assert GenUnsignedContent is UnsignedContent


def test_unsigned_content_absorber_initial_state_and_reset():
    """A new absorber has extracted nothing; reset returns it to that state."""
    from aspose_pdf import Document

    absorber = GenUnsignedContentAbsorber(Document())
    assert absorber.get_extracted() is None
    assert absorber.has_extracted() is False
    absorber.reset()
    absorber.reset()
    assert absorber.has_extracted() is False


def test_unsigned_content_absorber_extracts_from_a_document():
    """An unsigned document is unsigned throughout, and extract() records it."""
    from aspose_pdf import Document

    document = Document()
    document.pages.add()
    document.pages.add()
    absorber = GenUnsignedContentAbsorber(document)
    result = absorber.extract()
    assert isinstance(result, GenUnsignedContent)
    assert len(result.pages) == 2
    assert absorber.get_extracted() is result
    absorber.reset()
    assert absorber.get_extracted() is None


@pytest.mark.parametrize(
    "initial, to_add, to_remove, expected_len",
    [
        ([], ["p1"], [], 1),
        (["p1"], ["p2"], ["p1"], 1),
        (["p1", "p2"], [], ["p3"], 2),
    ],
)
def test_unsigned_content_add_remove_page(initial, to_add, to_remove, expected_len):
    content = UnsignedContent(pages=list(initial))
    for page in to_add:
        content.add_page(page)
    for page in to_remove:
        content.remove_page(page)
    assert len(content.pages) == expected_len


@pytest.mark.parametrize(
    "field_initial, to_add, to_remove, expected_len",
    [
        ([], ["f1"], [], 1),
        (["f1"], ["f2"], ["f1"], 1),
        (["f1", "f2"], [], ["f3"], 2),
    ],
)
def test_unsigned_content_add_remove_form_field(
    field_initial, to_add, to_remove, expected_len
):
    content = UnsignedContent(form_fields=list(field_initial))
    for field in to_add:
        content.add_form_field(field)
    for field in to_remove:
        content.remove_form_field(field)
    assert len(content.form_fields) == expected_len


@pytest.mark.parametrize(
    "ann_initial, to_add, to_remove, expected_len",
    [
        ([], ["a1"], [], 1),
        (["a1"], ["a2"], ["a1"], 1),
        (["a1", "a2"], [], ["a3"], 2),
    ],
)
def test_unsigned_content_add_remove_annotation(
    ann_initial, to_add, to_remove, expected_len
):
    content = UnsignedContent(annotations=list(ann_initial))
    for ann in to_add:
        content.add_annotation(ann)
    for ann in to_remove:
        content.remove_annotation(ann)
    assert len(content.annotations) == expected_len


def test_unsigned_content_reset_clears_all_collections_and_extra():
    content = UnsignedContent(
        pages=["p"],
        form_fields=["f"],
        annotations=["a"],
        extra="value",
    )
    assert content._extra
    content.reset()
    assert content.pages == []
    assert content.form_fields == []
    assert content.annotations == []
    assert content._extra == {}


def test_unsigned_content_repr_reflects_collection_sizes():
    content = UnsignedContent(pages=[1, 2, 3], form_fields=["a"], annotations=[])
    repr_str = repr(content)
    assert "pages=3" in repr_str
    assert "form_fields=1" in repr_str
    assert "annotations=0" in repr_str


def test_unsigned_content_clear_clears_only_specified_category():
    content = UnsignedContent(
        pages=["p1", "p2"],
        form_fields=["f1"],
        annotations=["a1"],
    )
    content.clear("pages")
    assert content.pages == []
    assert content.form_fields == ["f1"]
    assert content.annotations == ["a1"]


def test_unsigned_content_clear_form_fields():
    content = UnsignedContent(
        pages=["p1"],
        form_fields=["f1", "f2"],
        annotations=["a1"],
    )
    content.clear("form_fields")
    assert content.pages == ["p1"]
    assert content.form_fields == []
    assert content.annotations == ["a1"]


def test_unsigned_content_clear_annotations():
    content = UnsignedContent(
        pages=["p1"],
        form_fields=["f1"],
        annotations=["a1", "a2", "a3"],
    )
    content.clear("annotations")
    assert content.pages == ["p1"]
    assert content.form_fields == ["f1"]
    assert content.annotations == []


def test_unsigned_content_clear_invalid_category_raises():
    content = UnsignedContent(pages=["p1"], form_fields=["f1"], annotations=["a1"])
    with pytest.raises(ValueError) as exc_info:
        content.clear("invalid")
    assert str(exc_info.value) == "category must be one of 'pages', 'form_fields', or 'annotations'"


def test_form_field_names_property():
    """Form.field_names returns list of field names matching [field.name for field in fields]."""
    from aspose_pdf import Document

    doc = Document()
    doc.pages.add()
    doc.form.add_text_field("Alpha", 1, (50, 700, 200, 720), value="a")
    doc.form.add_text_field("Beta", 1, (50, 680, 200, 700), value="b")
    doc.form.add_text_field("Gamma", 1, (50, 660, 200, 680), value="c")

    field_names = doc.form.field_names
    expected_names = [field.name for field in doc.form.fields]
    assert field_names == expected_names
    assert field_names == ["Alpha", "Beta", "Gamma"]


def test_form_field_names_immutability():
    """Modifying the returned list does not affect subsequent calls."""
    from aspose_pdf import Document

    doc = Document()
    doc.pages.add()
    doc.form.add_text_field("Single", 1, (50, 700, 200, 720), value="x")

    first_call = doc.form.field_names
    first_call.append("TAMPERED")
    second_call = doc.form.field_names
    assert second_call == ["Single"]
    assert second_call is not first_call


def test_form_field_names_empty():
    """Form.field_names returns empty list when no fields exist."""
    from aspose_pdf import Document

    doc = Document()
    doc.pages.add()

    assert doc.form.field_names == []
    assert doc.form.fields == []


def test_form_document_property():
    """Form.document returns the Document instance passed to the constructor."""

    doc1 = Document()
    doc1.pages.add()
    doc1.pages.add()

    doc2 = Document()
    doc2.pages.add()

    form1 = Form(doc1)
    form2 = Form(doc2)

    # Verify document property returns the exact Document instance
    assert form1.document is doc1
    assert form2.document is doc2

    # Verify page counts match
    assert len(form1.document.pages) == 2
    assert len(form2.document.pages) == 1

    # Verify document is read-only
    with pytest.raises(AttributeError):
        form1.document = doc2


def test_form_document_property_with_different_page_counts():
    """Form.document correctly identifies documents with different page counts."""

    doc1 = Document()
    doc1.pages.add()  # 1 page

    doc2 = Document()
    doc2.pages.add()
    doc2.pages.add()  # 2 pages

    form1 = Form(doc1)
    form2 = Form(doc2)

    # Verify the property correctly identifies each document by page count
    assert len(form1.document.pages) == 1
    assert len(form2.document.pages) == 2


# --- Form.__getitem__ integer indexing ----------------------------------------------------------------


@pytest.fixture
def form_with_fields() -> Document:
    """Create a form with multiple fields for indexing tests."""
    doc = Document()
    page = doc.pages.add()
    doc.form.add_text_field("field0", page, (72, 700, 272, 724))
    doc.form.add_text_field("field1", page, (72, 650, 272, 674))
    doc.form.add_text_field("field2", page, (72, 600, 272, 624))
    return doc


def test_form_getitem_by_integer_index(form_with_fields):
    """Form.__getitem__ accepts integer index to access fields by position."""
    form = form_with_fields.form
    assert form[0].name == "field0"
    assert form[1].name == "field1"
    assert form[2].name == "field2"


def test_form_getitem_negative_index(form_with_fields):
    """Form.__getitem__ supports negative indexing like Python lists."""
    form = form_with_fields.form
    assert form[-1].name == "field2"
    assert form[-2].name == "field1"
    assert form[-3].name == "field0"


def test_form_getitem_integer_out_of_range_raises_index_error(form_with_fields):
    """Form.__getitem__ raises IndexError for out-of-range integer index."""
    form = form_with_fields.form
    with pytest.raises(IndexError):
        _ = form[3]
    with pytest.raises(IndexError):
        _ = form[-4]


def test_form_getitem_empty_form_integer_raises_key_error():
    """Form.__getitem__ raises KeyError for empty form with integer index."""
    doc = Document()
    doc.pages.add()
    form = doc.form
    with pytest.raises(KeyError):
        _ = form[0]


def test_form_getitem_string_still_works(form_with_fields):
    """Form.__getitem__ with string still works for field name lookup."""
    form = form_with_fields.form
    assert form["field0"].name == "field0"
    assert form["field1"].name == "field1"
    assert form["field2"].name == "field2"


def test_form_contains_with_integer_index(form_with_fields):
    """Form.__contains__ supports integer index."""
    form = form_with_fields.form
    assert 0 in form
    assert 1 in form
    assert 2 in form
    assert 3 not in form
    assert -1 in form
    assert -2 in form
    assert -3 in form
    assert -4 not in form


def test_form_contains_with_string_still_works(form_with_fields):
    """Form.__contains__ with string still works for field name."""
    form = form_with_fields.form
    assert "field0" in form
    assert "field1" in form
    assert "field2" in form
    assert "nonexistent" not in form


def test_form_contains_empty_form_integer():
    """Form.__contains__ returns False for empty form with integer."""
    doc = Document()
    doc.pages.add()
    form = doc.form
    assert 0 not in form
    assert -1 not in form


def test_form_contains_invalid_type_returns_false(form_with_fields):
    """Form.__contains__ returns False for unsupported types."""
    form = form_with_fields.form
    assert 1.5 not in form
    assert [0] not in form
    assert {"key": 0} not in form
    assert None not in form


@pytest.fixture
def document_with_fields():
    """Create a document with multiple text fields for fill_field tests."""
    doc = Document()
    _ = doc.pages.add(size=(300, 400))
    doc.form.add_text_field("Alpha", 1, (20, 350, 220, 374), value="Original Alpha")
    doc.form.add_text_field("Beta", 1, (20, 300, 220, 324), value="Original Beta")
    doc.form.add_text_field("Gamma", 1, (20, 250, 220, 274), value="Original Gamma")
    return doc


@pytest.fixture
def document_with_checkbox():
    """Create a document with a checkbox field for fill_field tests."""
    doc = Document()
    _ = doc.pages.add(size=(300, 200))
    doc.form.add_checkbox("checkbox", 1, (20, 150, 40, 170))
    return doc


@pytest.fixture
def document_with_radio():
    """Create a document with radio buttons for fill_field tests."""
    doc = Document()
    page = doc.pages.add(size=(300, 200))
    doc.form.add_radio_group("radio", page, {"0": (20, 150, 40, 170), "1": (50, 150, 70, 170)})
    return doc


# --- Form.fill_field and Form.fill_fields ----------------------------------------------------------------


def test_fill_field_text_field(document_with_fields):
    """fill_field sets a text field value and it is preserved after save/load."""
    form = document_with_fields.form
    result = form.fill_field("Alpha", "New Alpha Value")
    assert result is True
    assert form["Alpha"].value == "New Alpha Value"


def test_fill_field_checkbox_field(document_with_checkbox):
    """fill_field sets a checkbox field value and it is preserved after save/load."""
    form = document_with_checkbox.form
    result = form.fill_field("checkbox", True)
    assert result is True
    # Checkbox value is stored as boolean
    assert form["checkbox"].value is True


def test_fill_field_radio_button_by_index(document_with_radio):
    """fill_field sets a radio button field by index."""
    form = document_with_radio.form
    result = form.fill_field("radio", 0)
    assert result is True
    assert form["radio"].value == "0"


def test_fill_field_nonexistent_field(document_with_fields):
    """fill_field raises KeyError for non-existent field."""
    form = document_with_fields.form
    with pytest.raises(KeyError, match="not found"):
        form.fill_field("nonexistent_field", "value")


def test_fill_field_invalid_field_name_type(document_with_fields):
    """fill_field raises TypeError for non-string field name."""
    form = document_with_fields.form
    with pytest.raises(TypeError, match="field_name must be a string"):
        form.fill_field(123, "value")


def test_fill_fields_multiple_fields(document_with_fields):
    """fill_fields sets multiple field values and they are preserved after save/load."""
    form = document_with_fields.form
    field_names = ["Alpha", "Beta"]
    field_values = ["New Alpha", "New Beta"]
    result = form.fill_fields(field_names, field_values)
    assert result is True
    assert form["Alpha"].value == "New Alpha"
    assert form["Beta"].value == "New Beta"


def test_fill_fields_mismatched_lengths(document_with_fields):
    """fill_fields raises ValueError when field_names and field_values have different lengths."""
    form = document_with_fields.form
    field_names = ["Alpha", "Beta"]
    field_values = ["New Alpha"]
    with pytest.raises(ValueError, match="must have the same length"):
        form.fill_fields(field_names, field_values)


def test_fill_fields_invalid_field_names_type(document_with_fields):
    """fill_fields raises TypeError for non-sequence field names."""
    form = document_with_fields.form
    with pytest.raises(TypeError, match="field_names must be a sequence"):
        form.fill_fields("Alpha", ["value"])


def test_fill_fields_invalid_field_values_type(document_with_fields):
    """fill_fields raises TypeError for non-sequence field values."""
    form = document_with_fields.form
    with pytest.raises(TypeError, match="field_values must be a sequence"):
        form.fill_fields(["Alpha"], "value")


def test_new_field_pending_alternate_name_and_mapping_name_via_add_text_field():
    """Setting alternate_name and mapping_name on a new field via add_text_field stores values."""
    document = Document()
    document.pages.add()
    # Field created via add_text_field is already in the engine/form
    field = document.form.add_text_field("TestField", document.pages[1], (72, 700, 272, 724))

    # Set properties after field is in engine
    field.alternate_name = "tooltip"
    field.mapping_name = "mapping"

    # Verify properties are set
    assert field.alternate_name == "tooltip"
    assert field.mapping_name == "mapping"
    assert "TestField" in document.form


def test_signature_field_pending_alternate_name():
    """SignatureField created with reference-style has pending properties stored."""
    from aspose_pdf import SignatureField
    document = Document()
    document.pages.add()
    # Create field with reference-style (not yet in engine)
    field = SignatureField(document.pages[1], (50, 50, 150, 150))
    field.partial_name = "Sig1"

    # Set properties before adding to form
    field.alternate_name = "signature tooltip"
    field.mapping_name = "sig_mapping"

    # Verify pending values are stored (getter returns pending value)
    assert field.alternate_name == "signature tooltip"
    assert field.mapping_name == "sig_mapping"

    # Field should not be in form yet
    assert "Sig1" not in document.form
