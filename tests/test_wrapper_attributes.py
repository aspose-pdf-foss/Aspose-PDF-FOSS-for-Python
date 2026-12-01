"""A name these objects do not have is refused, not quietly kept.

``Page`` is rebuilt on every access -- ``pages[0] is pages[0]`` is ``False`` --
so an attribute set on a misspelling landed on a throwaway object and was gone
before the next statement. ``d.pages[0].rotate = 270`` is the case that found
this: the real property is ``rotation``, nothing complained, and the document
saved unrotated. ``Field`` and ``Form`` are cached rather than rebuilt, so a
typo there survived on the object and was still lost on save.

``layers.Layer``, ``layers.LayerConfiguration``, ``layers.LayerCollection`` and
``pages._LayerSection`` already declared ``__slots__``; the rest of the wrappers
now do too, which is all this takes -- Python then raises ``AttributeError`` for
a name that is not declared.
"""

from __future__ import annotations

import io

import pytest

from aspose_pdf import Document, Rotation
from aspose_pdf.annotations import Annotation, AnnotationCollection, LinkAnnotation
from aspose_pdf.forms import Field, Form
from aspose_pdf.outlines import OutlineCollection, OutlineItem
from aspose_pdf.pages import Page, PageCollection

SLOTTED = [
    Page, PageCollection, Annotation, LinkAnnotation, AnnotationCollection,
    Field, Form, OutlineItem, OutlineCollection,
]


@pytest.fixture
def document() -> Document:
    doc = Document()
    doc.pages.add()
    doc.pages[1].add_text("X", 50, 700)
    return doc


@pytest.mark.parametrize("cls", SLOTTED, ids=lambda c: c.__name__)
def test_no_wrapper_carries_an_instance_dict(cls):
    # A subclass that forgets its own __slots__ hands one back again, which is
    # why LinkAnnotation is in this list.
    assert "__dict__" not in dir(cls), f"{cls.__name__} still accepts any attribute"


# ``size`` used to be in this list and is not any more: a page now has a real
# ``size`` property, which assigns a PageSize or a (width, height) pair and
# refuses anything else with a validation error rather than an AttributeError.
# ``rotate`` is no longer in this list: it is now a valid property that accepts
# Rotation enum values or integer degrees.
@pytest.mark.parametrize(
    "name", ["rotate", "mediabox", "cropbox", "width", "height", "text"]
)
def test_a_name_a_page_does_not_have_is_refused(document, name):
    # `rotate` is now a valid property, so it doesn't raise AttributeError
    if name == "rotate":
        # Setting via rotate should update the rotation property
        from aspose_pdf import Rotation
        document.pages[1].rotate = Rotation.ON90
        assert document.pages[1].rotation == 90
    else:
        with pytest.raises(AttributeError):
            setattr(document.pages[1], name, 90)


def test_the_case_that_found_this(document):
    # `rotate` is now a valid property for Aspose.PDF for .NET compatibility.
    # The original case found this bug: setting `rotate` used to be silently
    # accepted as a typo and lost. Now `rotate` is a proper property.
    # Setting via rotate should update the rotation property.
    document.pages[1].rotate = Rotation.ON90
    assert document.pages[1].rotation == 90
    assert document.pages[1].rotate == 90

    # Also accept integer degrees
    document.pages[1].rotate = 180
    assert document.pages[1].rotation == 180
    assert document.pages[1].rotate == 180

    # Reading rotate should return the rotation as int
    assert isinstance(document.pages[1].rotate, int)


def test_the_real_properties_still_work_and_persist(document):
    document.pages[1].rotation = 90
    document.pages[1].crop_box = (0, 0, 300, 400)
    buffer = io.BytesIO()
    document.save(buffer)

    reloaded = Document(io.BytesIO(buffer.getvalue()))
    assert reloaded.pages[1].rotation == 90
    assert tuple(reloaded.pages[1].crop_box) == (0.0, 0.0, 300.0, 400.0)


def test_an_outline_items_own_attributes_are_writable_and_typos_are_not():
    item = OutlineItem("Title", 1)
    item.title = "Renamed"
    item.is_bold = True
    item.is_italic = True
    item.children.append(OutlineItem("Child", 1))
    item.page_index = 2          # a property
    assert (item.title, item.is_bold, item.is_italic) == ("Renamed", True, True)
    assert len(item.children) == 1 and item.page_index == 2

    for typo in ("bold", "italic", "titel", "page"):
        with pytest.raises(AttributeError):
            setattr(item, typo, True)


def test_a_field_refuses_a_name_it_does_not_have(document):
    document.form.add_text_field("name", 1, (10, 10, 100, 30), value="v")
    field = document.form["name"]
    field.value = "set through the property"
    assert document.form["name"].value == "set through the property"

    for typo in ("valu", "readonly", "fieldtype"):
        with pytest.raises(AttributeError):
            setattr(field, typo, "x")


def test_an_annotation_refuses_a_name_it_does_not_have(document):
    annotation = document.pages[1].annotations.add("Text", (10, 10, 30, 30), "note")
    annotation.title = "Author"          # a property, and it persists
    assert document.pages[1].annotations[0].title == "Author"

    for typo in ("titl", "subtyp", "rectangle"):
        with pytest.raises(AttributeError):
            setattr(annotation, typo, "x")


def test_a_lazily_built_annotation_collection_still_caches(document):
    # Page.annotations fills a slot on first use; an unset slot reads as absent,
    # so the `hasattr` guard behind it keeps working.
    first = document.pages[1].annotations
    assert document.pages[1].annotations is not first  # a new Page each time
    page = document.pages[1]
    assert page.annotations is page.annotations        # cached on one Page


def test_the_dict_helper_still_describes_a_slotted_object():
    # aspose_pdf.utils reads __dict__; a slotted object has none, so it reads
    # the declared names instead of falling back to a repr string.
    from aspose_pdf.utils import _object_to_dict, are_objects_json_equal

    described = _object_to_dict(OutlineItem("T", 3, is_bold=True))
    assert described == {
        "title": "T", "is_bold": True, "is_italic": False, "open": False,
        "children": [],
    }
    are_objects_json_equal(OutlineItem("T", 3), OutlineItem("T", 3))


def test_rotation_enum_is_available():
    """Rotation enum is exported at package level for Aspose.PDF for .NET compatibility."""
    from aspose_pdf import Rotation

    # Verify all values match Aspose.PDF for .NET
    assert Rotation.NONE.value == 0
    assert Rotation.ON90.value == 90
    assert Rotation.ON180.value == 180
    assert Rotation.ON270.value == 270
    assert Rotation.ON360.value == 360

    # Verify enum can be used with page.rotate
    doc = Document()
    doc.pages.add()
    page = doc.pages[1]

    # ON360 is equivalent to NONE (0 degrees) since 360° brings you back to start
    for rotation in Rotation:
        page.rotate = rotation
        # ON360 gets normalized to 0, same as NONE
        expected = 0 if rotation == Rotation.ON360 else rotation.value
        assert page.rotation == expected
        assert page.rotate == expected
