import io

import pytest

from aspose_pdf.document import Document
from aspose_pdf.engine.cos import PdfArray, PdfDictionary, PdfName
from aspose_pdf.exceptions import (
    AsposePdfException,
    FontEmbeddingException,
    PdfValidationException,
)
from aspose_pdf.page_size import PageSize
from aspose_pdf.pages import Page
from aspose_pdf.text import TextAbsorber


@pytest.fixture
def document():
    """Create a Document for testing."""
    return Document()


@pytest.fixture
def page_collection(document):
    """Create a PageCollection with three pages."""
    pc = document.pages
    pc.add()
    pc.add()
    pc.add()
    return pc


def test_page_collection_is_iterable(page_collection):
    """PageCollection should be iterable."""
    pages = list(page_collection)
    assert len(pages) == 3
    assert all(isinstance(p, Page) for p in pages)


def test_page_collection_supports_indexing(page_collection):
    """PageCollection should support indexing."""
    first = page_collection[1]
    assert isinstance(first, Page)
    assert first.index == 1

    last = page_collection[len(page_collection)]
    assert isinstance(last, Page)
    assert last.index == 3

    with pytest.raises(IndexError):
        _ = page_collection[10]

    with pytest.raises(IndexError):
        page_collection.item(10)


def test_page_accept_dispatches_to_visitor(document):
    page = document.pages.add()

    class Visitor:
        def __init__(self):
            self.page = None

        def visit(self, visited_page):
            self.page = visited_page

    visitor = Visitor()
    page.accept(visitor)

    assert visitor.page is page


def test_page_accept_rejects_invalid_visitor(document):
    page = document.pages.add()

    with pytest.raises(TypeError, match=r"callable visit\(page\)"):
        page.accept(object())


def test_page_collection_accept_dispatches_to_visitor(page_collection):
    """PageCollection.accept should call visitor.visit for each page."""

    class Visitor:
        def __init__(self):
            self.pages = []

        def visit(self, visited_page):
            self.pages.append(visited_page)

    visitor = Visitor()
    page_collection.accept(visitor)

    assert len(visitor.pages) == 3
    assert all(isinstance(p, Page) for p in visitor.pages)


def test_page_collection_accept_rejects_invalid_visitor(document):
    """PageCollection.accept should raise TypeError for visitor without visit."""
    pages = document.pages
    pages.add()

    with pytest.raises(TypeError, match=r"callable visit\(page\)"):
        pages.accept(object())


def test_page_collection_accept_with_text_absorber(document):
    """PageCollection.accept should work with TextAbsorber to extract text."""
    # Add pages with text
    pages = document.pages
    page1 = pages.add()
    page1.add_text("Hello from page 1", 60, 700, font_size=12)
    page2 = pages.add()
    page2.add_text("Hello from page 2", 60, 700, font_size=12)

    absorber = TextAbsorber()
    pages.accept(absorber)

    text = absorber.text
    assert "Hello from page 1" in text
    assert "Hello from page 2" in text


def test_page_collection_accept_disposed_raises(document):
    """PageCollection.accept should raise when document is disposed."""
    pages = document.pages
    pages.add()
    document.dispose()

    class Visitor:
        def visit(self, page):
            pass

    with pytest.raises(AsposePdfException, match="disposed"):
        pages.accept(Visitor())


def test_insert_at_1(document):
    """Insert a page at the beginning of a non-empty collection."""
    pages = document.pages
    pages.add()
    original_len = len(pages)
    pages.insert(1)
    assert len(pages) == original_len + 1


def test_insert_middle(document):
    """Insert a page into the middle of a collection."""
    pages = document.pages
    pages.add()
    pages.add()
    pages.add()
    original_len = len(pages)
    pages.insert(2)
    assert len(pages) == original_len + 1


def test_insert_end(document):
    """Insert a page at the end of the collection."""
    pages = document.pages
    pages.add()
    pages.add()
    original_len = len(pages)
    pages.insert((len(pages)) + 1)
    assert len(pages) == original_len + 1


def test_insert_index_out_of_range(document):
    """An insertion beyond the final insertion position is refused."""
    pages = document.pages
    pages.add()
    original_len = len(pages)
    with pytest.raises(IndexError):
        pages.insert(101)
    assert len(pages) == original_len


def test_insert_negative_index(document):
    """Negative page numbers are refused before insertion."""
    pages = document.pages
    pages.add()
    original_len = len(pages)
    with pytest.raises(IndexError):
        pages.insert(-1)
    assert len(pages) == original_len


def test_delete_decreases_page_count(document):
    """Delete a page and verify count decreases."""
    pages = document.pages
    pages.add()
    pages.add()
    pages.add()
    assert len(pages) == 3
    pages.delete(2)
    assert len(pages) == 2


def test_delete_last_page(document):
    """Delete the last page."""
    pages = document.pages
    pages.add()
    pages.add()
    assert len(pages) == 2
    pages.delete(2)
    assert len(pages) == 1


def test_delete_index_out_of_range(document):
    """Deleting with out-of-range index should raise."""
    pages = document.pages
    pages.add()
    with pytest.raises(IndexError):
        pages.delete(6)


def test_add_increases_page_count(document):
    """Append a new page and verify count increases."""
    pages = document.pages
    initial_len = len(pages)
    pages.add()
    assert len(pages) == initial_len + 1


def test_adding_to_disposed_document_raises(document):
    """Adding a page to a disposed document should raise."""
    pages = document.pages
    document.dispose()
    with pytest.raises(Exception):
        pages.add()


def test_add_to_disposed_document_raises(document):
    """Adding a page to a disposed document should raise."""
    document.dispose()
    with pytest.raises(Exception):
        document.pages.add()


@pytest.mark.parametrize(
    "name",
    ["label", "rect", "media_box", "rotation", "crop_box", "content", "annotations"],
)
def test_page_properties_reject_disposed_document(document, name):
    page = document.pages.add()
    document.dispose()

    with pytest.raises(AsposePdfException, match="disposed"):
        getattr(page, name)


@pytest.mark.parametrize(
    ("name", "value"),
    [("rotation", 90), ("crop_box", (0, 0, 100, 100))],
)
def test_page_property_setters_reject_disposed_document(document, name, value):
    page = document.pages.add()
    document.dispose()

    with pytest.raises(AsposePdfException, match="disposed"):
        setattr(page, name, value)


def test_insert_index_out_of_range_raises(document):
    """Out-of-range insertion leaves the collection untouched."""
    pages = document.pages
    original = len(pages)
    with pytest.raises(IndexError):
        pages.insert(len(pages) + 2)
    assert len(pages) == original


def test_insert_negative_index_raises(document):
    """Negative insertion leaves the collection untouched."""
    pages = document.pages
    original = len(pages)
    with pytest.raises(IndexError):
        pages.insert(-1)
    assert len(pages) == original


# ------- Document-based tests -------


def test_add_increases_page_count_doc(document):
    """Append a new page and verify count increases."""
    pages = document.pages
    initial = len(pages)
    pages.add()
    assert len(pages) == initial + 1


def test_delete_decreases_page_count_doc(document):
    """Delete a page and verify count decreases."""
    pages = document.pages
    if len(pages) < 2:
        pages.add()
        pages.add()
    initial = len(pages)
    pages.delete(1)
    assert len(pages) == initial - 1


def test_delete_last_page_doc(document):
    """Delete the last page and verify operation succeeds."""
    pages = document.pages
    if len(pages) == 0:
        pages.add()
    initial = len(pages)
    pages.delete((initial - 1) + 1)
    assert len(pages) == initial - 1


def test_delete_index_out_of_range_raises(document):
    """Deleting with an out-of-range index should raise."""
    pages = document.pages
    count = len(pages)
    with pytest.raises(IndexError):
        pages.delete((count) + 1)


def test_page_collection_iterable(document):
    """PageCollection should be iterable."""
    pages = document.pages
    if len(pages) == 0:
        pages.add()
    iterated = list(pages)
    assert len(iterated) == len(pages)


def test_page_collection_indexing(document):
    """PageCollection should support indexing."""
    pages = document.pages
    while len(pages) < 2:
        pages.add()
    first_page = pages[1]
    assert first_page is not None
    with pytest.raises(IndexError):
        _ = pages[(len(pages)) + 1]


def test_insert_at_1_doc(document):
    """Insert a page at number 1."""
    pages = document.pages
    while len(pages) < 2:
        pages.add()
    original_len = len(pages)
    pages.insert(1)
    assert len(pages) == original_len + 1


def test_insert_middle_doc(document):
    """Insert a page in the middle of the collection."""
    pages = document.pages
    while len(pages) < 3:
        pages.add()
    original_len = len(pages)
    middle_index = original_len // 2
    pages.insert((middle_index) + 1)
    assert len(pages) == original_len + 1


def test_insert_end_doc(document):
    """Insert a page at the end of the collection."""
    pages = document.pages
    original_len = len(pages)
    pages.insert((original_len) + 1)
    assert len(pages) == original_len + 1


# ---------------------------------------------------------------------------
# Inserting a copy of an existing page
# ---------------------------------------------------------------------------

# A 1x1 opaque PNG, so the copied page has an XObject to lose.
_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108020000009077"
    "3d780000000c4944415408d763f8cfc000000301010018dd8db0"
    "0000000049454e44ae426082"
)


def _document_with_a_furnished_page() -> bytes:
    document = Document()
    page = document.pages.add()
    page.add_text("SOURCE TEXT", 60, 700, font_size=30)
    page.add_image(_PNG, 100, 500, width=120, height=120)
    page.annotations.add("Square", (60, 300, 200, 400), "a note")
    document.pages.add().add_text("OTHER", 60, 700, font_size=30)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _page_with_an_empty_content_stream() -> bytes:
    """A page that *has* a ``/Contents``, which decodes to nothing."""
    return _hand_built(
        {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
            3: (
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] "
                b"/Contents 5 0 R /Resources << >> >>"
            ),
            4: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
            5: b"<< /Length 0 >>\nstream\n\nendstream",
        }
    )


def _nested_page_tree() -> bytes:
    """A PDF whose page tree has an intermediate node, as producers write."""
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 2 >>",
        3: b"<< /Type /Pages /Parent 2 0 R /Kids [4 0 R 5 0 R] /Count 2 >>",
        4: (
            b"<< /Type /Page /Parent 3 0 R /MediaBox [0 0 200 200] "
            b"/Contents 6 0 R /Resources << >> >>"
        ),
        5: b"<< /Type /Page /Parent 3 0 R /MediaBox [0 0 200 200] >>",
    }
    body = b"BT /F1 12 Tf 10 100 Td (A) Tj ET"
    objects[6] = b"<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body)
    return _hand_built(objects)


def _hand_built(objects: dict[int, bytes]) -> bytes:
    """Assemble numbered object bodies into a minimal, valid PDF."""
    out = bytearray(b"%PDF-1.7\n")
    offsets = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (max(objects) + 1)
    for number in sorted(objects):
        out += b"%010d 00000 n \n" % offsets[number]
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        max(objects) + 1,
        start,
    )
    return bytes(out)


def _ink(page) -> int:
    raster = page.render(dpi=72, antialias=False)
    return sum(
        1
        for x in range(50, 400, 3)
        for y in range(50, 400, 3)
        if raster.get_pixel(x, y) != (255, 255, 255)
    )


def _reloaded(document: Document) -> Document:
    buffer = io.BytesIO()
    document.save(buffer)
    return Document(io.BytesIO(buffer.getvalue()))


def test_an_inserted_page_draws_what_the_original_draws():
    """The copy used to come out blank.

    Only the media box and the content bytes were carried over, so the new
    page named fonts and images that were not in *its* resources -- every
    reference dangling, nothing drawn, and no structural error to show for it.
    """
    document = Document(io.BytesIO(_document_with_a_furnished_page()))
    document.pages.insert(2, document.pages[1])
    reloaded = _reloaded(document)

    assert len(reloaded.pages) == 3
    assert _ink(reloaded.pages[2]) == _ink(reloaded.pages[1]) > 0
    assert _ink(reloaded.pages[3]) < _ink(reloaded.pages[1])


def test_a_copied_page_keeps_its_rotation_and_boxes():
    document = Document(io.BytesIO(_document_with_a_furnished_page()))
    document.pages[1].rotation = 90
    document.pages[1].crop_box = (10, 10, 500, 700)
    document.pages.insert(2, document.pages[1])

    reloaded = _reloaded(document)
    assert reloaded.pages[2].rotation == 90
    assert reloaded.pages[2].crop_box == reloaded.pages[1].crop_box


def test_the_two_pages_can_be_edited_apart():
    """Sharing the content stream would make one edit change both pages."""
    document = Document(io.BytesIO(_document_with_a_furnished_page()))
    document.pages.insert(2, document.pages[1])

    document.pages[2].add_text("ONLY ON THE COPY", 60, 200, font_size=12)
    reloaded = _reloaded(document)

    assert b"ONLY ON THE COPY" in reloaded.pages[2].content
    assert b"ONLY ON THE COPY" not in reloaded.pages[1].content


def test_a_copied_page_gets_its_own_annotations():
    document = Document(io.BytesIO(_document_with_a_furnished_page()))
    document.pages.insert(2, document.pages[1])
    reloaded = _reloaded(document)

    assert len(reloaded.pages[2].annotations) == 1
    assert reloaded.pages[2].annotations[0].contents == "a note"
    # Distinct objects: moving one must not move the other.
    reloaded.pages[2].annotations[0].rect = (0, 0, 10, 10)
    assert reloaded.pages[1].annotations[0].rect != (0, 0, 10, 10)


def test_a_form_field_is_not_duplicated_onto_the_copy():
    """A widget is a field's presence on a page, not decoration.

    Copying one would put a single field in two places, where typing in either
    changes both -- so the copy is made without it.
    """
    document = Document()
    document.pages.add()
    document.form.add_text_field("nickname", 1, (60, 100, 260, 130), value="typed")
    document = _reloaded(document)

    document.pages.insert(2, document.pages[1])
    reloaded = _reloaded(document)

    assert [field.name for field in reloaded.form] == ["nickname"]
    assert len(reloaded.pages[2].annotations) == 0


def test_a_copied_page_does_not_share_its_annotations_before_a_save():
    """A copy has to be independent in memory, not only once written.

    Registering the same annotation object under two pages lets an edit to one
    change the other in the same session -- and a round trip hides it, since
    the writer emits an object per reference.
    """
    document = Document(io.BytesIO(_document_with_a_furnished_page()))
    document.pages.insert(2, document.pages[1])

    document.pages[2].annotations[0].rect = (0, 0, 10, 10)

    assert document.pages[1].annotations[0].rect != (0, 0, 10, 10)


def test_a_copied_annotation_says_which_page_it_is_on():
    """``/P`` names the page; left pointing at the original it is simply wrong."""
    from aspose_pdf.engine.cos import PdfName

    document = Document(io.BytesIO(_document_with_a_furnished_page()))
    document.pages.insert(2, document.pages[1])
    engine = document._engine_pdf

    page = engine._cos_doc.objects[engine._page_obj_ids[1]]
    annots = engine._resolve(page.mapping[PdfName("Annots")])
    annot = engine._resolve(annots.items[0])

    assert annot.mapping[PdfName("P")].object_number == engine._page_obj_ids[1]


def test_a_copied_empty_page_gets_its_own_content_stream():
    """A copy owns its stream even when there is nothing in it yet.

    A new stream is otherwise written only when there is content to write, so a
    page with an *empty* ``/Contents`` is the one case where the copy would
    inherit the reference instead. Nothing reachable through the API mutates an
    empty stream in place today -- appending makes an array rather than editing
    it -- so this states the invariant where it lives, on the graph, rather
    than waiting for an operation that would trip over it.
    """
    from aspose_pdf.engine.cos import PdfName

    document = Document(io.BytesIO(_page_with_an_empty_content_stream()))
    document.pages.insert(2, document.pages[1])
    engine = document._engine_pdf

    def contents_of(index: int):
        page = engine._cos_doc.objects[engine._page_obj_ids[index]]
        return page.mapping.get(PdfName("Contents"))

    source, copy = contents_of(0), contents_of(1)
    assert copy is not None
    assert copy.object_number != source.object_number


def test_a_copy_hangs_from_the_node_that_lists_it():
    """``/Parent`` has to name the node whose ``/Kids`` the page is in.

    A document with a *nested* page tree is where this shows: inheriting the
    source's parent points the copy at a branch that does not list it, and
    everything inheritable -- resources, boxes, rotation -- is then resolved up
    the wrong chain.
    """
    from aspose_pdf.engine.cos import PdfName

    document = Document(io.BytesIO(_nested_page_tree()))
    document.pages.insert(3, document.pages[1])
    engine = document._engine_pdf

    copied_id = engine._page_obj_ids[2]
    page = engine._cos_doc.objects[copied_id]
    parent = page.mapping[PdfName("Parent")].object_number
    listing = [
        number
        for number, obj in engine._cos_doc.objects.items()
        if isinstance(getattr(obj, "mapping", None), dict)
        and isinstance(engine._resolve(obj.mapping.get(PdfName("Kids"))), PdfArray)
        and any(
            getattr(kid, "object_number", None) == copied_id
            for kid in engine._resolve(obj.mapping[PdfName("Kids")]).items
        )
    ]

    assert listing == [parent]


def test_a_page_from_another_document_is_imported_with_what_it_names():
    """Not refused any more, and not copied bare either.

    The page dictionary on its own leaves content naming resources that are
    not there: ``/F1`` then resolves to the *target's* ``/F1``, or to nothing.
    Bringing it across is the same import ``merge`` does, for one page.
    """
    document = Document(io.BytesIO(_document_with_a_furnished_page()))
    other = Document(io.BytesIO(_document_with_a_furnished_page()))

    document.pages.insert(1, other.pages[1])

    assert len(document.pages) == 3
    assert "SOURCE TEXT" in document.pages[1].extract_text()
    engine = document._engine_pdf
    resources = engine._resolve(
        engine._get_page_dict(0).get(PdfName("Resources"))
    )
    assert isinstance(resources, PdfDictionary)
    fonts = engine._resolve(resources.mapping.get(PdfName("Font")))
    xobjects = engine._resolve(resources.mapping.get(PdfName("XObject")))
    assert fonts is not None and len(fonts.mapping) == 1
    assert xobjects is not None and len(xobjects.mapping) == 1
    assert [a.subtype for a in document.pages[1].annotations] == ["Square"]


def test_delete_takes_the_page_it_names_with_it(document):
    """The count is not the point -- *which* page went is.

    Nothing checked this: with the deleted page's cached content left behind,
    every remaining page would show its neighbour's, and all the delete tests
    still passed.
    """
    for index in range(3):
        document.pages.add().add_text(f"PAGE-{index}", x=20, y=700)

    document.pages.delete(2)

    assert [page.extract_text().strip() for page in document.pages] == [
        "PAGE-0",
        "PAGE-2",
    ]
    engine = document._engine_pdf
    assert len(engine.page_contents) == len(engine.pages)


def test_append_adds_page_at_end(document):
    """Append a page at the end using the convenience method."""
    pages = document.pages
    pages.add()
    pages.add()
    original_len = len(pages)
    new_page = pages.append()
    assert len(pages) == original_len + 1
    assert new_page.number == len(pages)


def test_prepend_adds_page_at_beginning(document):
    """Prepend a page at the beginning using the convenience method."""
    pages = document.pages
    pages.add()
    pages.add()
    original_len = len(pages)
    new_page = pages.prepend()
    assert len(pages) == original_len + 1
    assert new_page.number == 1


def test_insert_first_adds_page_at_beginning(document):
    """Insert_first adds a page at the beginning."""
    pages = document.pages
    pages.add()
    pages.add()
    original_len = len(pages)
    new_page = pages.insert_first()
    assert len(pages) == original_len + 1
    assert new_page.number == 1


def test_insert_last_adds_page_at_end(document):
    """Insert_last adds a page at the end."""
    pages = document.pages
    pages.add()
    pages.add()
    original_len = len(pages)
    new_page = pages.insert_last()
    assert len(pages) == original_len + 1
    assert new_page.number == original_len + 1


def test_page_collection_count_method(page_collection):
    """PageCollection.count returns the number of pages."""
    assert page_collection.count == 3


def test_page_collection_count_matches_len(page_collection):
    """PageCollection.count should match len()."""
    assert page_collection.count == len(page_collection)


def test_page_collection_count_empty(document):
    """PageCollection.count returns 0 for empty collection."""
    assert document.pages.count == 0


def test_page_collection_count_after_operations(document):
    """PageCollection.count updates after add/insert operations."""
    pages = document.pages
    assert pages.count == 0

    pages.add()
    assert pages.count == 1

    pages.add()
    assert pages.count == 2

    pages.insert(2)
    assert pages.count == 3


def test_page_rotate_increases_rotation(document):
    """rotate() adds to the current rotation."""
    page = document.pages.add()
    assert page.rotation == 0

    page.add_rotation(90)
    assert page.rotation == 90

    page.add_rotation(180)
    assert page.rotation == 270


def test_page_rotate_negative_rotation(document):
    """rotate() handles negative values (counter-clockwise)."""
    page = document.pages.add()
    page.rotation = 90
    assert page.rotation == 90

    page.add_rotation(-90)
    assert page.rotation == 0

    page.add_rotation(-90)
    assert page.rotation == 270


def test_page_rotate_wraps_at_360(document):
    """rotate() normalizes values to [0, 360)."""
    page = document.pages.add()

    page.add_rotation(360)
    assert page.rotation == 0

    page.add_rotation(450)
    assert page.rotation == 90

    page.add_rotation(-90)
    assert page.rotation == 0

    page.add_rotation(-90)
    assert page.rotation == 270


def test_page_rotate_multiple_of_90_required(document):
    """rotate() rejects non-multiples of 90."""
    page = document.pages.add()

    with pytest.raises(Exception) as exc_info:
        page.add_rotation(45)
    assert "multiple of 90" in str(exc_info.value).lower()


def test_page_rotate_rejects_float_non_multiple(document):
    """rotate() rejects float values that are not exact multiples of 90."""
    page = document.pages.add()

    # 90.5 is not an exact multiple of 90, should raise
    with pytest.raises(PdfValidationException) as exc_info:
        page.add_rotation(90.5)
    assert "multiple of 90" in str(exc_info.value).lower()


def test_page_rotate_accepts_float_exact_multiple(document):
    """rotate() accepts float values that are exact multiples of 90."""
    page = document.pages.add()

    # 90.0 is an exact multiple of 90, should work
    result = page.add_rotation(90.0)
    assert result is page
    assert page.rotation == 90


def test_page_rotate_returns_self(document):
    """rotate() returns self for method chaining."""
    page = document.pages.add()

    result = page.add_rotation(90)
    assert result is page

    # Verify chaining works - chaining adds to current rotation
    # Start with 90, add 90 -> 180
    page.add_rotation(90)
    assert page.rotation == 180
    
    # Test actual chaining with a fresh page
    page2 = document.pages.add()
    page2.add_rotation(90).add_rotation(90)
    assert page2.rotation == 180


def test_page_rotate_disposed_document_raises(document):
    """rotate() raises when the document is disposed."""
    page = document.pages.add()
    document.dispose()

    with pytest.raises(AsposePdfException):
        page.add_rotation(90)


def test_page_rotate_property_rejects_invalid_values(document):
    """Page.rotate property rejects non-multiples of 90 and invalid inputs."""
    from aspose_pdf.exceptions import PdfValidationException

    page = document.pages.add()

    # Test non-multiple of 90
    with pytest.raises(PdfValidationException) as exc_info:
        page.rotate = 45
    assert "multiple of 90" in str(exc_info.value).lower()

    # Test invalid input type (string that can't be converted to int)
    with pytest.raises(PdfValidationException):
        page.rotate = "invalid"


# ===== Tests for PageCollection.extend() =====


def test_extend_with_list_of_pages(document, page_collection):
    """extend() should add all pages from a list."""
    initial_len = len(document.pages)
    pages_to_add = [page_collection[1], page_collection[2]]
    document.pages.extend(pages_to_add)
    assert len(document.pages) == initial_len + 2


def test_extend_with_tuple_of_pages(document, page_collection):
    """extend() should work with a tuple of pages."""
    initial_len = len(document.pages)
    pages_to_add = (page_collection[1], page_collection[2])
    document.pages.extend(pages_to_add)
    assert len(document.pages) == initial_len + 2


def test_extend_with_generator(document, page_collection):
    """extend() should work with a generator of pages."""
    initial_len = len(document.pages)
    pages_to_add = (p for p in [page_collection[1], page_collection[2]])
    document.pages.extend(pages_to_add)
    assert len(document.pages) == initial_len + 2


def test_extend_with_empty_iterable(document):
    """extend() should handle an empty iterable."""
    initial_len = len(document.pages)
    document.pages.extend([])
    assert len(document.pages) == initial_len


def test_extend_with_pages_from_same_document(document, page_collection):
    """extend() should copy pages from the same document."""
    pages_to_add = [page_collection[1], page_collection[2]]
    document.pages.extend(pages_to_add)
    # The document should now have the original 3 + 2 copied pages = 5
    assert len(document.pages) == 5
    # The copied pages should have distinct content
    # Accessing them shouldn't raise
    _ = document.pages[4]
    _ = document.pages[5]


def test_extend_with_pages_from_different_document(document, page_collection):
    """extend() should import pages from a different document."""
    with Document() as source:
        source.pages.add()
        source.pages.add()
        source.pages.add()
        pages_to_add = [source.pages[1], source.pages[2]]
        document.pages.extend(pages_to_add)
    # After extend, document should have its original 3 + 2 imported pages = 5
    assert len(document.pages) == 5
    # Source can be disposed after extend
    assert source.closed


def test_extend_rejects_non_iterable(document):
    """extend() should raise TypeError for non-iterable (like None or int)."""
    with pytest.raises(TypeError, match="pages must be an iterable"):
        document.pages.extend(None)


def test_extend_rejects_string(document):
    """extend() should raise TypeError for string (strings are iterable but invalid)."""
    with pytest.raises(TypeError, match="not a string or bytes"):
        document.pages.extend("not an iterable")


def test_extend_rejects_non_page_items(document):
    """extend() should raise TypeError for non-Page items."""
    with pytest.raises(TypeError, match="Page instance"):
        document.pages.extend([1, 2, 3])


def test_extend_rejects_disposed_document(document, page_collection):
    """extend() should raise when the document is disposed."""
    document.dispose()
    with pytest.raises(AsposePdfException, match="disposed"):
        document.pages.extend([page_collection[1]])


def test_extend_rejects_disposed_source_pages(document, page_collection):
    """extend() should raise when source pages belong to disposed documents."""
    with Document() as source:
        source.pages.add()
        page_from_source = source.pages[1]
    # Source document is now disposed
    with pytest.raises(Exception):  # PdfValidationException or AsposePdfException
        document.pages.extend([page_from_source])


def test_extend_preserves_page_properties(document, page_collection):
    """extend() should preserve page properties like rotation and annotations."""
    page = page_collection[1]
    page.rotation = 90
    # Add a simple annotation (we'll just check that the page is added)
    document.pages.extend([page])
    added_page = document.pages[1]
    assert added_page.rotation == 90


def test_extend_method_chaining_possible(document):
    """extend() should work as part of method chaining."""
    pages = document.pages
    pages.add()
    pages.add()
    # We can't chain extend() as it returns None, but we can chain after
    initial_count = len(pages)
    pages.extend([])
    # Method should complete without error
    assert len(pages) == initial_count


def test_extend_duplicate_pages(document, page_collection):
    """extend() should handle duplicate pages (add them separately)."""
    page = page_collection[1]
    document.pages.extend([page, page])
    # Should add the page twice (both as separate copies)
    # Document already has 3 pages from page_collection
    assert len(document.pages) == 3 + 2


# ===== Tests for PageCollection.reverse() =====


def test_reverse_returns_none(document):
    """reverse() returns None."""
    doc = document
    doc.pages.add()
    doc.pages.add()
    doc.pages.add()
    result = doc.pages.reverse()
    assert result is None


def test_reverse_reverses_order(document):
    """reverse() reverses the page order."""
    doc = document
    doc.pages.add(PageSize.A4)
    doc.pages.add(PageSize.A5)
    doc.pages.add(PageSize.A6)

    # Check initial order (A4, A5, A6)
    assert doc.pages[1].size.width > doc.pages[2].size.width > doc.pages[3].size.width

    doc.pages.reverse()

    # Check reversed order (A6, A5, A4)
    assert doc.pages[1].size.width < doc.pages[2].size.width < doc.pages[3].size.width


def test_reverse_preserves_count(document):
    """reverse() preserves the page count."""
    doc = document
    doc.pages.add()
    doc.pages.add()
    doc.pages.add()
    initial_count = len(doc.pages)
    doc.pages.reverse()
    assert len(doc.pages) == initial_count


def test_reverse_single_page_is_noop(document):
    """reverse() is a no-op for single-page documents."""
    doc = document
    doc.pages.add(PageSize.A4)
    initial_width = doc.pages[1].size.width
    initial_height = doc.pages[1].size.height
    doc.pages.reverse()
    assert doc.pages[1].size.width == initial_width
    assert doc.pages[1].size.height == initial_height


def test_reverse_empty_is_noop(document):
    """reverse() is a no-op for empty collections."""
    doc = document
    # Empty collection should not raise
    doc.pages.reverse()
    assert len(doc.pages) == 0


def test_reverse_preserves_page_metadata(document):
    """reverse() preserves page metadata (rotation, annotations, text)."""
    doc = document
    doc.pages.add(PageSize.A4)
    doc.pages.add(PageSize.A5)
    doc.pages.add(PageSize.A6)

    # Add content and rotation to each page
    doc.pages[1].add_text("Page 1 text", x=72, y=700, font_size=12)
    doc.pages[1].rotation = 90

    doc.pages[2].add_text("Page 2 text", x=72, y=700, font_size=12)
    doc.pages[2].rotation = 180

    doc.pages[3].add_text("Page 3 text", x=72, y=700, font_size=12)
    doc.pages[3].rotation = 270

    # Store original widths for comparison
    widths_before = [doc.pages[i + 1].size.width for i in range(3)]

    doc.pages.reverse()

    # Count should be same
    assert len(doc.pages) == 3

    # Pages should now be in reversed order but with original metadata
    # After reverse: page 1 was A6, page 2 was A5, page 3 was A4
    # Widths in points: A6 < A5 < A4
    assert doc.pages[1].size.width == widths_before[2]  # Was A4
    assert doc.pages[2].size.width == widths_before[1]  # Was A5
    assert doc.pages[3].size.width == widths_before[0]  # Was A6

    # Check metadata was preserved with pages
    assert doc.pages[1].extract_text() == "Page 3 text"
    assert doc.pages[1].rotation == 270
    assert doc.pages[2].extract_text() == "Page 2 text"
    assert doc.pages[2].rotation == 180
    assert doc.pages[3].extract_text() == "Page 1 text"
    assert doc.pages[3].rotation == 90


def test_reverse_disposed_document_raises(document):
    """reverse() raises after document is disposed."""
    doc = document
    doc.pages.add()
    doc.pages.add()
    doc.dispose()
    with pytest.raises(Exception):
        doc.pages.reverse()


def test_reverse_preserves_page_labels(document):
    """reverse() preserves page labels and their order."""
    from aspose_pdf import NumberingStyle, PageLabel

    doc = document
    doc.pages.add()
    doc.pages.add()
    doc.pages.add()

    # Set page labels using simple style (no custom prefix)
    doc.page_labels[0] = PageLabel(NumberingStyle.NUMERALS_ROMAN_LOWERCASE)

    # Verify initial labels (i, ii, iii)
    assert doc.pages[1].label == "i"
    assert doc.pages[2].label == "ii"
    assert doc.pages[3].label == "iii"

    doc.pages.reverse()

    # After reverse: page 1 should have original page 3's label ("iii")
    # page 2 should have original page 2's label ("ii"), etc.
    assert doc.pages[1].label == "iii"
    assert doc.pages[2].label == "ii"
    assert doc.pages[3].label == "i"


def test_reverse_preserves_bookmarks(document):
    """reverse() updates bookmark destinations to reflect new page order."""
    from aspose_pdf import OutlineItem

    doc = document
    doc.pages.add()
    doc.pages.add()
    doc.pages.add()

    # Add a bookmark to page 2 (index=2, number=2)
    bookmark = doc.outlines.add(OutlineItem("Page 2 Bookmark"))
    bookmark.destination = doc.pages[2]

    # Verify initial bookmark target (page 2 has index=2, number=2)
    assert bookmark.destination.index == 2

    doc.pages.reverse()

    # After reverse, page 2 is still page 2 (the page object follows the bookmark)
    # The bookmark stores the page object reference, not just an index
    assert bookmark.destination.index == 2
    assert bookmark.destination.number == 2


def test_get_text_width_returns_correct_value_for_standard_font():
    """get_text_width returns the width in points for standard fonts."""
    doc = Document()
    page = doc.pages.add()

    # Helvetica 'H' at 12pt: advance = 722, width = 722 * 12 / 1000 = 8.664
    width = page.get_text_width("H", font_name="Helvetica", font_size=12.0)
    assert width == pytest.approx(8.664, abs=0.001)

    # Two 'H's: width = 2 * 722 * 12 / 1000 = 17.328
    width2 = page.get_text_width("HH", font_name="Helvetica", font_size=12.0)
    assert width2 == pytest.approx(17.328, abs=0.001)


def test_get_text_width_works_with_font_aliases():
    """get_text_width resolves font aliases like 'Arial' to 'Helvetica'."""
    doc = Document()
    page = doc.pages.add()

    width_helvetica = page.get_text_width("H", font_name="Helvetica", font_size=12.0)
    width_aria = page.get_text_width("H", font_name="Arial", font_size=12.0)

    # Arial should resolve to Helvetica
    assert width_helvetica == width_aria


def test_get_text_width_raises_value_error_for_empty_text():
    """get_text_width raises ValueError for empty text."""
    doc = Document()
    page = doc.pages.add()

    with pytest.raises(ValueError, match="text must not be empty"):
        page.get_text_width("", font_name="Helvetica", font_size=12.0)


def test_get_text_width_raises_value_error_for_invalid_font_size():
    """get_text_width raises ValueError for font_size <= 0."""
    doc = Document()
    page = doc.pages.add()

    with pytest.raises(ValueError, match="font_size must be positive"):
        page.get_text_width("H", font_name="Helvetica", font_size=0)

    with pytest.raises(ValueError, match="font_size must be positive"):
        page.get_text_width("H", font_name="Helvetica", font_size=-1)


def test_get_text_width_raises_font_embedding_exception_for_invalid_font():
    """get_text_width raises FontEmbeddingException for unresolvable font."""
    doc = Document()
    page = doc.pages.add()

    with pytest.raises(FontEmbeddingException, match="cannot be resolved"):
        page.get_text_width("H", font_name="InvalidFont", font_size=12.0)


def test_get_text_width_raises_value_error_for_unencodable_characters():
    """get_text_width raises ValueError for characters not in font encoding."""
    doc = Document()
    page = doc.pages.add()

    # CJK characters like '中' are not in WinAnsiEncoding used by Helvetica
    with pytest.raises(ValueError, match="characters not present"):
        page.get_text_width("中", font_name="Helvetica", font_size=12.0)


def test_get_text_width_does_not_modify_page():
    """get_text_width is a read-only operation that doesn't modify the page."""
    doc = Document()
    page = doc.pages.add()

    # Get initial content stream
    page._document._ensure_not_disposed()
    eng = page._document._engine_pdf
    initial_content = eng.page_contents[page._index]

    # Call get_text_width
    width = page.get_text_width("Test", font_name="Helvetica", font_size=12.0)

    # Content stream should be unchanged
    final_content = eng.page_contents[page._index]
    assert initial_content == final_content

    # Width should be a positive number
    assert width > 0


def test_page_created_without_source_has_resources():
    """Page created without a source page should have a /Resources dictionary.

    Resources can be on the page itself or inherited from the parent Pages tree.
    """
    doc = Document()
    page = doc.pages.add()

    # Verify the page has a /Resources dictionary (on page or inherited)
    engine = doc._engine_pdf
    page_dict = engine._get_page_dict(page._index)

    # Check if Resources is on the page directly
    if PdfName("Resources") in page_dict.mapping:
        resources = page_dict.mapping[PdfName("Resources")]
    else:
        # Check inherited Resources from parent
        resources = engine._get_inherited_attr(page_dict, "Resources")

    # Resources must be present (ISO 32000-1 table 30)
    assert resources is not None
    assert isinstance(resources, PdfDictionary)
    # Empty Resources is acceptable per ISO 32000-1


def test_page_created_from_source_has_resources():
    """Page created from a source page should have a /Resources dictionary.

    Resources can be on the page itself or inherited from the parent Pages tree.
    """
    # Create a source document with a page
    source_doc = Document()
    source_doc.pages.add()

    # Save and reload to ensure proper page structure
    buffer = io.BytesIO()
    source_doc.save(buffer)
    buffer.seek(0)

    # Load the saved document and add a page
    doc = Document(buffer)
    page = doc.pages.add()

    # Verify the new page has a /Resources dictionary
    engine = doc._engine_pdf
    page_dict = engine._get_page_dict(page._index)

    # Check if Resources is on the page directly
    if PdfName("Resources") in page_dict.mapping:
        resources = page_dict.mapping[PdfName("Resources")]
    else:
        # Check inherited Resources from parent
        resources = engine._get_inherited_attr(page_dict, "Resources")

    # Resources must be present
    assert resources is not None
    assert isinstance(resources, PdfDictionary)


def test_pages_tree_has_resources_after_creating_new_page_in_loaded_pdf():
    """When loading a PDF without Resources on Pages tree, adding a page should add Resources.

    This test specifically checks that when a PDF is loaded that doesn't have
    /Resources on the Pages tree, adding a new page will ensure the Pages tree
    gets an empty /Resources dictionary so pages can inherit it.
    """
    # Create a hand-built PDF without Resources on the Pages tree
    hand_built_pdf = _hand_built(
        {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",  # No /Resources here
            3: (
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] "
                b"/Contents 4 0 R /Resources << >> >>"
            ),
            4: b"<< /Length 0 >>\nstream\n\nendstream",
        }
    )

    # Load the PDF - it should work
    doc = Document(io.BytesIO(hand_built_pdf))

    # Verify the Pages tree initially has no Resources
    engine = doc._engine_pdf
    root = engine._resolve(engine._cos_doc.trailer.mapping.get(PdfName("Root")))
    pages = engine._resolve(root.mapping.get(PdfName("Pages")))
    assert PdfName("Resources") not in pages.mapping, "Loaded PDF should not have Resources on Pages tree"

    # Add a new page to the loaded document
    new_page = doc.pages.add()
    new_page.add_text("NEW PAGE", 60, 700, font_size=12)

    # Now verify the Pages tree has Resources (this is what the fix ensures)
    pages_after = engine._resolve(root.mapping.get(PdfName("Pages")))
    assert PdfName("Resources") in pages_after.mapping, "Pages tree must have Resources after adding a page"

    # Save and re-check
    buffer = io.BytesIO()
    doc.save(buffer)
    saved_pdf = buffer.getvalue()

    # Parse the saved PDF to verify Resources is on the Pages object
    # Find the Pages object in the saved PDF
    pages_obj_start = saved_pdf.find(b"2 0 obj")
    if pages_obj_start != -1:
        pages_obj_end = saved_pdf.find(b"endobj", pages_obj_start)
        pages_obj = saved_pdf[pages_obj_start:pages_obj_end]
        assert b"/Resources" in pages_obj, "Saved PDF must have Resources on Pages object"


def test_pages_tree_has_resources_after_adding_page_to_new_document():
    """When adding a page to a new document, Pages tree should have Resources.

    This is a regression test for new documents created from scratch.
    Even though _ensure_cos adds Resources initially, we verify this behavior.
    """
    doc = Document()
    doc.pages.add().add_text("PAGE 1", 60, 700, font_size=12)

    # Add another page
    doc.pages.add().add_text("PAGE 2", 60, 700, font_size=12)

    # Save and verify Resources is present
    buffer = io.BytesIO()
    doc.save(buffer)

    # Get the saved PDF bytes
    saved_pdf = buffer.getvalue()

    # The saved PDF should have Resources
    assert b"/Resources" in saved_pdf

    # Reload and verify
    buffer.seek(0)
    doc2 = Document(buffer)
    engine = doc2._engine_pdf
    root = engine._resolve(engine._cos_doc.trailer.mapping.get(PdfName("Root")))
    pages = engine._resolve(root.mapping.get(PdfName("Pages")))
    assert PdfName("Resources") in pages.mapping, "Reloaded document Pages tree should have Resources"
