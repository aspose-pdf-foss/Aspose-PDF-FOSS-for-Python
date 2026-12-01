"""``PdfFileEditor.insert`` puts pages in, not just their drawings.

The facade's insert was the last of the model-only page copies: it handed
``insert_pages`` a list of page *rectangles* and a list of content *bytes*, so
what arrived was a page's drawing and nothing it drew with. No ``/Resources``,
so every font and image the content named resolved to no object; annotations,
links and form fields were dropped outright.

`Document.merge` and `PdfFileEditor.concatenate`/`extract` had already been
moved onto the real page import; this was the one left behind. It goes through
the same `SimplePdf.append` now, which grew an *at* so that inserting and
appending stay one routine rather than two.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from aspose_pdf import Document
from aspose_pdf.engine.cos import PdfDictionary, PdfName
from aspose_pdf.facades import PdfFileEditor
from aspose_pdf.interactive import FitDestination


def _rich(path: Path, label: str) -> None:
    """A one-page document that draws with a font and carries interaction."""
    document = Document()
    document.pages.add()
    document.pages[1].add_text(f"{label} text", x=40, y=700, font_size=18)
    document.form.add_text_field(f"{label}_field", 1, (40, 500, 300, 530), value=label)
    document.pages[1].add_link((40, 400, 200, 430), FitDestination(page=1))
    document.save(str(path))


def _facts(path: Path) -> dict:
    document = Document(str(path))
    engine = document._engine_pdf
    engine._ensure_page_cache()
    pages = []
    for index in range(len(document.pages)):
        page = engine._get_page_dict(index)
        resources = engine._resolve(engine._get_inherited_attr(page, "Resources"))
        annots = engine._resolve(page.mapping.get(PdfName("Annots")))
        pages.append(
            {
                "text": " ".join(document.pages[(index) + 1].extract_text().split()),
                "resources": sorted(name.name for name in resources.mapping)
                if isinstance(resources, PdfDictionary)
                else [],
                "annots": len(annots.items) if annots is not None else 0,
            }
        )
    root = engine._resolve(engine._cos_doc.trailer.mapping[PdfName("Root")])
    acro = engine._resolve(root.mapping.get(PdfName("AcroForm")))
    fields = []
    if isinstance(acro, PdfDictionary):
        for ref in engine._resolve(acro.mapping[PdfName("Fields")]).items:
            title = engine._resolve(engine._resolve(ref).mapping.get(PdfName("T")))
            if title is not None:
                fields.append(title.value.decode("latin-1").strip("\x00"))
    return {"pages": pages, "fields": sorted(fields)}


@pytest.fixture
def documents(tmp_path: Path) -> tuple[Path, Path]:
    base, other = tmp_path / "base.pdf", tmp_path / "other.pdf"
    _rich(base, "base")
    _rich(other, "other")
    return base, other


def test_the_inserted_page_brings_the_font_it_draws_with(documents, tmp_path):
    base, other = documents
    output = tmp_path / "out.pdf"
    assert PdfFileEditor().insert(str(base), str(other), str(output), 1) is True
    facts = _facts(output)
    assert facts["pages"][0]["text"] == "other text"
    assert "/Font" in facts["pages"][0]["resources"]


def test_the_inserted_page_brings_its_annotations(documents, tmp_path):
    base, other = documents
    output = tmp_path / "out.pdf"
    PdfFileEditor().insert(str(base), str(other), str(output), 1)
    # The link and the field's widget, exactly as on the page it came from.
    assert _facts(output)["pages"][0]["annots"] == _facts(other)["pages"][0]["annots"]


def test_the_inserted_page_brings_its_form_field(documents, tmp_path):
    base, other = documents
    output = tmp_path / "out.pdf"
    PdfFileEditor().insert(str(base), str(other), str(output), 1)
    assert _facts(output)["fields"] == ["base_field", "other_field"]


def test_insert_and_merge_agree(documents, tmp_path):
    base, other = documents
    inserted, merged = tmp_path / "ins.pdf", tmp_path / "mrg.pdf"
    # Insert at the end is what merge does, so the two must land the same file.
    PdfFileEditor().insert(str(base), str(other), str(inserted), 2)
    document = Document(str(base))
    document.merge(Document(str(other)))
    document.save(str(merged))
    assert _facts(inserted) == _facts(merged)


@pytest.mark.parametrize(
    ("position", "expected"),
    [
        (1, ["other text", "base text"]),
        (2, ["base text", "other text"]),
    ],
)
def test_the_position_is_where_the_page_lands(documents, tmp_path, position, expected):
    # documents fixture creates 1-page base and 1-page insert
    base, other = documents
    output = tmp_path / f"out{position}.pdf"
    PdfFileEditor().insert(str(base), str(other), str(output), position)
    assert [page["text"] for page in _facts(output)["pages"]] == expected


def test_insert_at_end_of_two_page_document(tmp_path: Path) -> None:
    # Test position=len+1 for a 2-page document
    base_path = tmp_path / "base.pdf"
    insert_path = tmp_path / "insert.pdf"
    output_path = tmp_path / "out.pdf"

    base = Document()
    base.pages.add().add_text("base 1", x=40, y=700)
    base.pages.add().add_text("base 2", x=40, y=700)
    base.save(str(base_path))

    insert = Document()
    insert.pages.add().add_text("other", x=40, y=700)
    insert.save(str(insert_path))

    PdfFileEditor().insert(str(base_path), str(insert_path), str(output_path), 3)

    facts = _facts(output_path)
    assert [page["text"] for page in facts["pages"]] == ["base 1", "base 2", "other"]


def test_position_zero_returns_false_and_sets_last_exception(documents, tmp_path):
    base, other = documents
    output = tmp_path / "out0.pdf"
    editor = PdfFileEditor()
    result = editor.insert(str(base), str(other), str(output), 0)
    assert result is False
    assert editor.last_exception is not None
    assert "position must be >= 1" in str(editor.last_exception)


def test_position_beyond_length_plus_one_returns_false_and_sets_last_exception(
    documents, tmp_path
):
    base, other = documents
    output = tmp_path / "out99.pdf"
    editor = PdfFileEditor()
    result = editor.insert(str(base), str(other), str(output), 99)
    assert result is False
    assert editor.last_exception is not None
    assert "position must be <=" in str(editor.last_exception)


def test_insert_into_empty_base_at_position_1(tmp_path: Path) -> None:
    # Test inserting at position=1 into an empty document (0 pages)
    base_path = tmp_path / "base.pdf"
    insert_path = tmp_path / "insert.pdf"
    output_path = tmp_path / "out.pdf"

    # Create empty base (no pages)
    base = Document()
    base.save(str(base_path))

    # Create document with one page to insert
    insert = Document()
    insert.pages.add().add_text("inserted", x=40, y=700)
    insert.save(str(insert_path))

    # Insert at position=1 (valid for empty document)
    editor = PdfFileEditor()
    result = editor.insert(str(base_path), str(insert_path), str(output_path), 1)
    assert result is True

    # Verify the inserted page is present
    output = Document(str(output_path))
    assert len(output.pages) == 1
    assert "inserted" in output.pages[1].extract_text()


def test_several_pages_keep_their_order(tmp_path):
    base, other = tmp_path / "base.pdf", tmp_path / "other.pdf"
    _rich(base, "base")
    document = Document()
    for index, label in enumerate(("one", "two", "three")):
        document.pages.add()
        document.pages[(index) + 1].add_text(f"{label} text", x=40, y=700)
    document.save(str(other))

    output = tmp_path / "out.pdf"
    PdfFileEditor().insert(str(base), str(other), str(output), 1)
    assert [page["text"] for page in _facts(output)["pages"]] == [
        "one text",
        "two text",
        "three text",
        "base text",
    ]


def test_a_bookmark_follows_its_page_to_where_it_landed(tmp_path):
    from aspose_pdf.outlines import OutlineItem

    base, other = tmp_path / "base.pdf", tmp_path / "other.pdf"
    _rich(base, "base")
    document = Document()
    for index, label in enumerate(("one", "two")):
        document.pages.add()
        document.pages[(index) + 1].add_text(f"{label} text", x=40, y=700)
    document.outlines.add(OutlineItem("second", page_index=2))
    document.save(str(other))

    output = tmp_path / "out.pdf"
    # The two pages land at 0 and 1, so the bookmark's page is 1 -- not the
    # last page of the result, which is where "append" would have put it.
    PdfFileEditor().insert(str(base), str(other), str(output), 1)
    result = Document(str(output))
    assert [page.extract_text().split()[0] for page in result.pages] == [
        "one",
        "two",
        "base",
    ]
    (bookmark,) = [item for item in result.outlines if item.title == "second"]
    assert bookmark.page_index == 2


# --- the engine's own entry point -------------------------------------------


def test_append_at_a_position_is_the_same_import_as_appending(tmp_path):
    from aspose_pdf.engine.simple_pdf import SimplePdf

    base, other = tmp_path / "base.pdf", tmp_path / "other.pdf"
    _rich(base, "base")
    _rich(other, "other")

    at_end = SimplePdf.from_file(str(base))
    at_end.append(SimplePdf.from_file(str(other)))
    at_start = SimplePdf.from_file(str(base))
    at_start.append(SimplePdf.from_file(str(other)), at=0)

    ending, starting = tmp_path / "e.pdf", tmp_path / "s.pdf"
    at_end.save(str(ending))
    at_start.save(str(starting))
    ordered = [page["text"] for page in _facts(ending)["pages"]]
    assert ordered == ["base text", "other text"]
    assert [page["text"] for page in _facts(starting)["pages"]] == ordered[::-1]
    # Same pages, whichever end they went on.
    assert _facts(ending)["fields"] == _facts(starting)["fields"]


@pytest.mark.parametrize("at", [-5, 99])
def test_a_position_outside_the_document_is_brought_inside(tmp_path, at):
    # The facade clamps before it calls, but the import is reachable on its own
    # and `insert` refuses an index out of range -- so it clamps too.
    from aspose_pdf.engine.simple_pdf import SimplePdf

    base, other = tmp_path / "base.pdf", tmp_path / "other.pdf"
    _rich(base, "base")
    _rich(other, "other")
    document = SimplePdf.from_file(str(base))
    document.append(SimplePdf.from_file(str(other)), at=at)
    output = tmp_path / f"out{at}.pdf"
    document.save(str(output))
    landed = [page["text"] for page in _facts(output)["pages"]]
    assert landed == (
        ["other text", "base text"] if at < 0 else ["base text", "other text"]
    )


def test_the_model_only_insert_is_gone():
    # `insert_pages` took rectangles and content bytes; nothing may reach for
    # it again by accident.
    from aspose_pdf.engine.simple_pdf import SimplePdf

    assert not hasattr(SimplePdf, "insert_pages")


# --- new overloads: 5-arg and 6-arg forms ------------------------------------


@pytest.fixture
def multi_page_documents(tmp_path: Path) -> tuple[Path, Path]:
    """Create base document with 3 pages and insert document with 4 pages."""
    base_path = tmp_path / "base_multi.pdf"
    insert_path = tmp_path / "insert_multi.pdf"

    # Base: 3 pages
    base = Document()
    for i in range(1, 4):
        page = base.pages.add()
        page.add_text(f"base page {i}", x=40, y=700)
    base.save(str(base_path))

    # Insert: 4 pages
    insert = Document()
    for i in range(1, 5):
        page = insert.pages.add()
        page.add_text(f"insert page {i}", x=40, y=700)
    insert.save(str(insert_path))

    return base_path, insert_path


def test_insert_pages_with_page_range_5_arg(multi_page_documents, tmp_path):
    """Test insert with 5 args: source, position, insert_file, pages list, destination."""
    base_path, insert_path = multi_page_documents
    output = tmp_path / "out_pages.pdf"

    # Insert pages 2 and 3 from insert document at position 2 in base
    editor = PdfFileEditor()
    assert editor.insert(str(base_path), 2, str(insert_path), [2, 3], str(output)) is True

    # Verify: [base page 1, insert page 2, insert page 3, base page 2, base page 3]
    result = Document(str(output))
    assert len(result.pages) == 5
    assert "base page 1" in result.pages[1].extract_text()
    assert "insert page 2" in result.pages[2].extract_text()
    assert "insert page 3" in result.pages[3].extract_text()


def test_insert_pages_with_page_range_6_arg(multi_page_documents, tmp_path):
    """Test insert with 6 args: source, position, insert_file, start_page, end_page, destination."""
    base_path, insert_path = multi_page_documents
    output = tmp_path / "out_range.pdf"

    # Insert pages 2-3 from insert document at position 2 in base
    editor = PdfFileEditor()
    assert editor.insert(str(base_path), 2, str(insert_path), 2, 3, str(output)) is True

    # Verify: [base page 1, insert page 2, insert page 3, base page 2, base page 3]
    result = Document(str(output))
    assert len(result.pages) == 5
    assert "insert page 2" in result.pages[2].extract_text()
    assert "insert page 3" in result.pages[3].extract_text()


def test_insert_single_page_as_int(multi_page_documents, tmp_path):
    """Test that single page number still works (backward compatible)."""
    base_path, insert_path = multi_page_documents
    output = tmp_path / "out_single.pdf"

    # Insert single page 2 at position 1
    editor = PdfFileEditor()
    assert editor.insert(str(base_path), 1, str(insert_path), 2, str(output)) is True

    result = Document(str(output))
    assert len(result.pages) == 4
    assert "insert page 2" in result.pages[1].extract_text()


def test_insert_page_range_invalid_page_numbers(multi_page_documents, tmp_path):
    """Test that invalid page numbers raise appropriate errors."""
    base_path, insert_path = multi_page_documents
    output = tmp_path / "out_invalid.pdf"

    editor = PdfFileEditor()

    # Page 5 doesn't exist in 4-page document
    result = editor.insert(str(base_path), 1, str(insert_path), 5, str(output))
    assert result is False
    assert editor.last_exception is not None
    assert "Page 5" in str(editor.last_exception)


def test_insert_page_range_out_of_order(multi_page_documents, tmp_path):
    """Test that out-of-range page numbers raise errors."""
    base_path, insert_path = multi_page_documents
    output = tmp_path / "out_oor.pdf"

    editor = PdfFileEditor()

    # start_page > end_page
    result = editor.insert(str(base_path), 1, str(insert_path), 3, 1, str(output))
    assert result is False
    assert editor.last_exception is not None
    assert "start_page" in str(editor.last_exception) and "cannot be greater" in str(editor.last_exception)


def test_insert_page_range_end_exceeds_document(multi_page_documents, tmp_path):
    """Test that end_page beyond document page count raises error."""
    base_path, insert_path = multi_page_documents
    output = tmp_path / "out_exceed.pdf"

    editor = PdfFileEditor()

    # 5 > 4 pages in insert document
    result = editor.insert(str(base_path), 1, str(insert_path), 1, 5, str(output))
    assert result is False
    assert editor.last_exception is not None
    assert "end_page" in str(editor.last_exception)


def test_insert_stream_with_page_range(multi_page_documents, tmp_path):
    """Test insert with streams and page range."""
    base_path, insert_path = multi_page_documents
    output = tmp_path / "out_stream_pages.pdf"

    with open(base_path, "rb") as src, open(insert_path, "rb") as insert, open(output, "wb") as dest:
        editor = PdfFileEditor()
        # Insert pages [1, 4] (first and last) from insert at position 1
        assert editor.insert(src, 1, insert, [1, 4], dest) is True

    result = Document(str(output))
    assert len(result.pages) == 5
    assert "insert page 1" in result.pages[1].extract_text()
    assert "insert page 4" in result.pages[2].extract_text()


def test_insert_stream_with_page_range_6_arg(multi_page_documents, tmp_path):
    """Test insert with streams and 6-arg page range form."""
    base_path, insert_path = multi_page_documents
    output = tmp_path / "out_stream_range.pdf"

    with open(base_path, "rb") as src, open(insert_path, "rb") as insert, open(output, "wb") as dest:
        editor = PdfFileEditor()
        # Insert pages 2-3 from insert at position 3
        assert editor.insert(src, 3, insert, 2, 3, dest) is True

    result = Document(str(output))
    assert len(result.pages) == 5
    assert "insert page 2" in result.pages[3].extract_text()
    assert "insert page 3" in result.pages[4].extract_text()


# --- keyword argument tests --------------------------------------------------


def test_insert_with_keyword_arguments_4_arg(documents, tmp_path):
    """Test insert with keyword arguments (4-arg form)."""
    base, other = documents
    output = tmp_path / "out_kwargs.pdf"

    editor = PdfFileEditor()
    result = editor.insert(
        source=str(base),
        insert_file=str(other),
        destination=str(output),
        position=1,
    )
    assert result is True

    result_doc = Document(str(output))
    assert len(result_doc.pages) == 2
    assert "other text" in result_doc.pages[1].extract_text()


def test_insert_with_keyword_arguments_5_arg(documents, tmp_path):
    """Test insert with keyword arguments (5-arg form with pages list)."""
    base, other = documents
    output = tmp_path / "out_kwargs5.pdf"

    editor = PdfFileEditor()
    result = editor.insert(
        source=str(base),
        position=1,
        insert_file=str(other),
        pages=[1],
        destination=str(output),
    )
    assert result is True

    result_doc = Document(str(output))
    assert len(result_doc.pages) == 2
    assert "other text" in result_doc.pages[1].extract_text()


def test_insert_with_keyword_arguments_6_arg(documents, tmp_path):
    """Test insert with keyword arguments (6-arg form with page range)."""
    base, other = documents
    output = tmp_path / "out_kwargs6.pdf"

    editor = PdfFileEditor()
    result = editor.insert(
        source=str(base),
        position=1,
        insert_file=str(other),
        start_page=1,
        end_page=1,
        destination=str(output),
    )
    assert result is True

    result_doc = Document(str(output))
    assert len(result_doc.pages) == 2
    assert "other text" in result_doc.pages[1].extract_text()


def test_insert_with_keyword_arguments_stream_4_arg(documents, tmp_path):
    """Test insert with keyword arguments using streams (4-arg form)."""
    base, other = documents
    output = tmp_path / "out_stream_kwargs.pdf"

    with open(base, "rb") as src, open(other, "rb") as insert, open(output, "wb") as dest:
        editor = PdfFileEditor()
        result = editor.insert(
            source=src,
            position=1,
            insert_stream=insert,
            destination=dest,
        )
        assert result is True

    result_doc = Document(str(output))
    assert len(result_doc.pages) == 2
    assert "other text" in result_doc.pages[1].extract_text()


def test_insert_with_keyword_arguments_stream_5_arg(documents, tmp_path):
    """Test insert with keyword arguments using streams (5-arg form with pages)."""
    base, other = documents
    output = tmp_path / "out_stream_kwargs5.pdf"

    with open(base, "rb") as src, open(other, "rb") as insert, open(output, "wb") as dest:
        editor = PdfFileEditor()
        result = editor.insert(
            source=src,
            position=1,
            insert_stream=insert,
            pages=[1],
            destination=dest,
        )
        assert result is True

    result_doc = Document(str(output))
    assert len(result_doc.pages) == 2
    assert "other text" in result_doc.pages[1].extract_text()


def test_insert_with_keyword_arguments_stream_6_arg(documents, tmp_path):
    """Test insert with keyword arguments using streams (6-arg form with page range)."""
    base, other = documents
    output = tmp_path / "out_stream_kwargs6.pdf"

    with open(base, "rb") as src, open(other, "rb") as insert, open(output, "wb") as dest:
        editor = PdfFileEditor()
        result = editor.insert(
            source=src,
            position=1,
            insert_stream=insert,
            start_page=1,
            end_page=1,
            destination=dest,
        )
        assert result is True

    result_doc = Document(str(output))
    assert len(result_doc.pages) == 2
    assert "other text" in result_doc.pages[1].extract_text()
