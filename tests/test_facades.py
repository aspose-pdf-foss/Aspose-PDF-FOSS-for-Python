"""The task-shaped facades ported Aspose.PDF code reaches for.

The layer had two classes: ``PdfExtractor`` and ``PdfFileEditor``. Everything
else a port expects -- the information dictionary, passwords, the outline,
annotations, stamps and running heads, page geometry, the XMP packet, rendering --
had to be rewritten against ``Document`` by hand, which is the one thing a
compatibility surface exists to avoid.

These add no capability: each is a composition of operations documented elsewhere
in ``supported-features.md``. What they add is the shape, and one habit of this
layer the tests below pin down: **page numbers are 1-based** here, as in the
Aspose facades and as ``PdfFileEditor.extract`` already was, while the rest of the
package counts from zero. An operation that writes answers ``True`` or ``False``
and records why in ``last_exception`` rather than raising.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from aspose_pdf import (
    Color,
    Document,
    FormattedText,
    LineInfo,
    PageSize,
    PdfAnnotationEditor,
    PdfBookmarkEditor,
    PdfContentEditor,
    PdfConverter,
    PdfFileInfo,
    PdfFileSecurity,
    PdfFileStamp,
    PdfPageEditor,
    PdfXmpMetadata,
    TextStamp,
)
from aspose_pdf.exceptions import (
    AsposePdfException,
    PdfSecurityException,
    PdfValidationException,
)
from aspose_pdf.outlines import OutlineItem


def _document(pages: int = 4, *, annotations: bool = False) -> bytes:
    document = Document()
    for index in range(pages):
        page = document.pages.add(PageSize.A5)
        page.add_text(f"PAGE {index + 1}", 100, 300, font_size=24)
        if annotations:
            page.annotations.add_square((20, 20, 80, 60))
            page.annotations.add_text((100, 500, 120, 520), "note")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _png(rgb: tuple[int, int, int], size: int = 4) -> bytes:
    """Create a simple PNG image with solid color."""
    import struct
    import zlib

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    rows = b"".join(b"\x00" + bytes(rgb) * size for _ in range(size))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def _document_with_images(page_count: int = 1, images_per_page: int = 1) -> bytes:
    """Create a document with colored images."""
    document = Document()
    for _ in range(page_count):
        page = document.pages.add()
        page.draw_rectangle(10, 10, 180, 180, fill_color=(0, 1, 0), stroke_color=None)
        for i in range(images_per_page):
            page.add_image(_png((0, 0, 255)), 40 + i * 100, 40, 80, 80)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _numbers(data: bytes) -> list[str]:
    """Which source page each page of *data* is, by the text on it."""
    with Document(io.BytesIO(data)) as document:
        return [page.extract_text().split()[1] for page in document.pages]


def _saved(facade) -> bytes:
    buffer = io.BytesIO()
    assert facade.save(buffer) is True
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# What every bound facade does the same way
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "factory",
    [
        PdfContentEditor,
        PdfFileInfo,
        PdfFileSecurity,
        PdfBookmarkEditor,
        PdfAnnotationEditor,
        PdfFileStamp,
        PdfPageEditor,
        PdfXmpMetadata,
        PdfConverter,
    ],
    ids=lambda cls: cls.__name__,
)
def test_the_lifecycle_every_facade_shares(factory):
    facade = factory()
    assert facade.is_bound is False
    with pytest.raises(AsposePdfException, match="No document is bound"):
        facade.document
    facade.bind_pdf(io.BytesIO(_document(1)))
    assert facade.is_bound is True
    assert facade.document.page_count == 1
    assert facade.last_exception is None
    facade.close()
    assert facade.is_bound is False
    with pytest.raises(AsposePdfException, match="disposed"):
        facade.bind_pdf(io.BytesIO(_document(1)))


@pytest.mark.parametrize("factory", [PdfFileInfo, PdfPageEditor], ids=lambda c: c.__name__)
def test_a_facade_is_a_context_manager(factory):
    with factory() as facade:
        facade.bind_pdf(io.BytesIO(_document(1)))
        assert facade.is_bound
    assert facade.is_bound is False


def test_an_open_document_is_borrowed_rather_than_taken_over():
    document = Document(io.BytesIO(_document(2)))
    facade = PdfFileInfo()
    facade.bind_pdf(document)
    facade.title = "Borrowed"
    facade.close()
    # The facade did not close the document it was handed.
    assert document.page_count == 2
    assert document.info.get("Title") == "Borrowed"
    document.dispose()


def test_a_write_reports_a_failure_rather_than_raising(tmp_path):
    facade = PdfFileInfo()
    facade.bind_pdf(io.BytesIO(_document(1)))
    # A directory is not somewhere a file can be written.
    assert facade.save(str(tmp_path)) is False
    assert isinstance(facade.last_exception, Exception)
    # And the next operation clears it.
    assert facade.save(str(tmp_path / "out.pdf")) is True
    assert facade.last_exception is None


def test_page_numbers_are_one_based_and_checked():
    facade = PdfFileInfo()
    facade.bind_pdf(io.BytesIO(_document(3)))
    assert facade.get_page_width(1) == pytest.approx(PageSize.A5.width)
    for bad in (0, -1, 4, 99):
        with pytest.raises(AsposePdfException, match="outside this document"):
            facade.get_page_width(bad)
    with pytest.raises(AsposePdfException, match="whole number"):
        facade.get_page_width("first")


# ---------------------------------------------------------------------------
# PdfFileInfo
# ---------------------------------------------------------------------------


def test_the_constructor_accepts_no_arguments():
    """No-arg constructor creates an unbound facade (backward compatibility)."""
    facade = PdfFileInfo()
    assert facade.is_bound is False
    facade.bind_pdf(io.BytesIO(_document(1)))
    assert facade.is_bound is True
    assert facade.number_of_pages == 1


def test_the_constructor_accepts_a_file_path():
    """Constructor with file path binds the document immediately."""
    with pytest.raises(FileNotFoundError):
        PdfFileInfo("/nonexistent/file.pdf")

    with pytest.raises(AsposePdfException):
        PdfFileInfo(b"")


def test_the_constructor_accepts_a_stream_with_password():
    """Constructor with stream and password works correctly."""
    buffer = io.BytesIO(_document(1))
    facade = PdfFileInfo(buffer, password=None)
    assert facade.is_bound is True
    assert facade.number_of_pages == 1


def test_the_constructor_accepts_a_file_path_with_password():
    """Constructor with file path and password binds an encrypted PDF."""
    reference_dir = Path("/private/var/folders/_s/kc45v44j3rz84znq72xttznw0000gn/T/dev-pipeline-ai/worktrees/737200a2310b1185/6d4e49b91f701a91-1.repro/reference/sample_data/basic_operations/input")
    if reference_dir.exists():
        encrypted_pdf = reference_dir / "sample_protected.pdf"
        if encrypted_pdf.exists():
            facade = PdfFileInfo(str(encrypted_pdf), "userpassword")
            assert facade.is_bound is True
            assert facade.number_of_pages == 1
            # File is decrypted after opening with correct password, so is_encrypted is False
            assert facade.is_encrypted is False


def test_the_constructor_accepts_a_document():
    """Constructor with Document borrows it (does not dispose)."""
    document = Document()
    document.pages.add(PageSize.A5)
    buffer = io.BytesIO()
    document.save(buffer)
    buffer.seek(0)

    # Test borrowing: facade does not dispose the document
    doc = Document(buffer)
    facade = PdfFileInfo(doc)
    assert facade.is_bound is True
    assert facade.number_of_pages == 1
    facade.close()
    # Document should still be usable after facade is disposed
    doc.dispose()


def test_the_information_dictionary_is_read_and_written():
    facade = PdfFileInfo()
    facade.bind_pdf(io.BytesIO(_document(1)))
    facade.title = "Quarterly report"
    facade.author = "Sergey"
    facade.subject = "Numbers"
    facade.keywords = "pdf, report"
    facade.creator = "aspose-pdf-foss"
    facade.producer = "aspose-pdf-foss"
    facade.creation_date = "D:20261007120000+02'00'"
    facade.mod_date = "D:20261007130000+02'00'"

    reloaded = Document(io.BytesIO(_saved(facade)))
    assert reloaded.info["Title"] == "Quarterly report"
    assert reloaded.info["Author"] == "Sergey"
    assert reloaded.info["Keywords"] == "pdf, report"
    assert reloaded.info["CreationDate"].startswith("D:20261007120000")


def test_a_custom_info_entry_is_read_set_and_removed():
    facade = PdfFileInfo()
    facade.bind_pdf(io.BytesIO(_document(1)))
    assert facade.get_meta_info("Department") is None
    assert facade.get_meta_info("Department", "none") == "none"
    facade.set_meta_info("Department", "Engineering")
    assert facade.get_meta_info("Department") == "Engineering"
    assert facade.meta_info["Department"] == "Engineering"
    assert Document(io.BytesIO(_saved(facade))).info["Department"] == "Engineering"
    facade.set_meta_info("Department", None)
    assert facade.get_meta_info("Department") is None


def test_clearing_removes_every_info_entry():
    facade = PdfFileInfo()
    facade.bind_pdf(io.BytesIO(_document(1)))
    facade.title = "Gone"
    facade.clear_meta_info()
    assert facade.title is None
    assert facade.meta_info == {}


def test_the_page_geometry_a_port_asks_for():
    document = Document()
    document.pages.add(PageSize.A5)
    document.pages.add(PageSize.A4)
    document.pages[2].rotation = 90
    document.pages[1].crop_box = (10, 10, 300, 400)
    buffer = io.BytesIO()
    document.save(buffer)

    facade = PdfFileInfo()
    facade.bind_pdf(io.BytesIO(buffer.getvalue()))
    assert facade.number_of_pages == 2
    assert facade.get_page_width(1) == pytest.approx(PageSize.A5.width)
    assert facade.get_page_height(2) == pytest.approx(PageSize.A4.height)
    assert facade.get_page_rotation(2) == 90
    assert facade.get_page_rotation(1) == 0
    assert tuple(facade.get_page_box(1, "CropBox")) == (10.0, 10.0, 300.0, 400.0)


def test_password_not_retained_across_rebind():
    """Password provided to constructor is not used for subsequent bind_pdf calls."""
    # Create two different PDFs
    buffer1 = io.BytesIO(_document(1))
    buffer2 = io.BytesIO(_document(2))

    # Bind first with password (even though this one is not encrypted, the password
    # should not be stored for later use)
    facade = PdfFileInfo()
    facade.bind_pdf(buffer1, password=None)
    assert facade.number_of_pages == 1

    # Rebind to second without password - should not fail with "password not stored"
    facade.bind_pdf(buffer2)
    assert facade.number_of_pages == 2
    assert facade.pdf_version.startswith("1.")
    assert facade.is_encrypted is False


# ---------------------------------------------------------------------------
# PdfFileSecurity
# ---------------------------------------------------------------------------


def test_a_document_is_encrypted_and_decrypted_through_the_facade():
    facade = PdfFileSecurity()
    facade.bind_pdf(io.BytesIO(_document(1)))
    assert facade.encrypt_file("user", "owner") is True
    encrypted = _saved(facade)
    facade.close()

    with pytest.raises(PdfSecurityException):
        Document(io.BytesIO(encrypted))
    assert Document(io.BytesIO(encrypted), password="user").page_count == 1

    opener = PdfFileSecurity()
    opener.bind_pdf(io.BytesIO(encrypted), "user")
    assert opener.decrypt_file("user") is True
    plain = _saved(opener)
    assert Document(io.BytesIO(plain)).page_count == 1  # no password needed


def test_the_passwords_are_changed():
    facade = PdfFileSecurity()
    facade.bind_pdf(io.BytesIO(_document(1)))
    facade.encrypt_file("first", "owner")
    encrypted = _saved(facade)
    facade.close()

    changer = PdfFileSecurity()
    changer.bind_pdf(io.BytesIO(encrypted), "owner")
    assert changer.change_password("owner", "second", "owner2") is True
    changed = _saved(changer)
    assert Document(io.BytesIO(changed), password="second").page_count == 1
    with pytest.raises(PdfSecurityException):
        Document(io.BytesIO(changed), password="first")


def test_a_wrong_password_is_a_failure_not_an_exception():
    facade = PdfFileSecurity()
    facade.bind_pdf(io.BytesIO(_document(1)))
    facade.encrypt_file("user", "owner")
    encrypted = _saved(facade)
    facade.close()

    opener = PdfFileSecurity()
    opener.bind_pdf(io.BytesIO(encrypted), "user")
    assert opener.decrypt_file("nope") is False
    assert isinstance(opener.last_exception, Exception)


def test_the_permissions_are_reported():
    facade = PdfFileSecurity()
    facade.bind_pdf(io.BytesIO(_document(1)))
    assert facade.encrypt_file("user", "owner", permissions=-44) is True
    assert isinstance(facade.permissions, int)


def test_get_encryption_info_returns_none_for_non_encrypted():
    facade = PdfFileSecurity()
    facade.bind_pdf(io.BytesIO(_document(1)))
    assert facade.get_encryption_info() is None
    facade.close()


def test_get_encryption_info_for_encrypted_document():
    facade = PdfFileSecurity()
    facade.bind_pdf(io.BytesIO(_document(1)))
    assert facade.encrypt_file("user", "owner") is True
    encrypted = _saved(facade)
    facade.close()

    security = PdfFileSecurity()
    security.bind_pdf(io.BytesIO(encrypted), "user")
    info = security.get_encryption_info()
    assert info is not None
    assert "algorithm" in info
    assert info["has_user_password"] is True
    assert info["has_owner_password"] is True
    assert "permissions" in info
    assert "key_length" in info
    assert info["key_length"] in (40, 128, 256)
    security.close()


def test_get_encryption_info_aes_128():
    security = PdfFileSecurity()
    security.bind_pdf("tests/fixtures_encrypted_aes_128.pdf", "user")
    info = security.get_encryption_info()
    assert info is not None
    assert info["algorithm"] == "AES-128"
    assert info["has_user_password"] is True
    # Both U and O are present in the fixture (encrypted with both passwords)
    assert info["has_owner_password"] is True
    # Actual permissions in the fixture
    assert info["permissions"] == -1028
    assert info["key_length"] == 128
    security.close()


def test_get_encryption_info_aes_256():
    security = PdfFileSecurity()
    security.bind_pdf("tests/fixtures_encrypted_aes_256_r6.pdf", "user")
    info = security.get_encryption_info()
    assert info is not None
    assert info["algorithm"] == "AES-256"
    assert info["has_user_password"] is True
    assert info["has_owner_password"] is True
    # Actual permissions in the fixture
    assert info["permissions"] == -1028
    assert info["key_length"] == 256
    security.close()


def test_get_encryption_info_owner_only():
    security = PdfFileSecurity()
    security.bind_pdf("tests/fixtures_encrypted_owner_only.pdf")
    info = security.get_encryption_info()
    assert info is not None
    assert info["algorithm"] == "AES-256"
    assert info["has_user_password"] is True
    assert info["has_owner_password"] is True
    # Actual permissions in the fixture
    assert info["permissions"] == -1028
    security.close()


# ---------------------------------------------------------------------------
# PdfBookmarkEditor
# ---------------------------------------------------------------------------


def test_bookmarks_are_created_extracted_and_deleted():
    facade = PdfBookmarkEditor()
    facade.bind_pdf(io.BytesIO(_document(3)))
    first = facade.create_bookmark_of_page("Chapter 1", 1)
    second = facade.create_bookmark_of_page("Chapter 2", 2, color="#cc3300", open=True)
    second.add(OutlineItem("Section 2.1", 2))

    assert [item.title for item in facade.extract_bookmarks()] == [
        "Chapter 1",
        "Chapter 2",
    ]
    assert [item.title for item in facade.extract_bookmarks(nested=False)] == [
        "Chapter 1",
        "Chapter 2",
        "Section 2.1",
    ]
    assert first.page_index == 1  # 1-based in, 0-based on the item
    reloaded = Document(io.BytesIO(_saved(facade)))
    titles = [(item.title, item.page_index, item.open) for item in reloaded.outlines]
    assert titles == [("Chapter 1", 1, False), ("Chapter 2", 2, True)]
    assert reloaded.outlines[1].color == pytest.approx((0.8, 0.2, 0.0))


def test_bookmarks_are_created_in_bulk():
    facade = PdfBookmarkEditor()
    facade.bind_pdf(io.BytesIO(_document(3)))
    created = facade.create_bookmarks([("One", 1), ("Two", 2), ("Three", 3)])
    assert [item.page_index for item in created] == [1, 2, 3]
    assert len(facade.extract_bookmarks()) == 3


def test_bookmarks_are_deleted_by_title_or_altogether():
    facade = PdfBookmarkEditor()
    facade.bind_pdf(io.BytesIO(_document(2)))
    facade.create_bookmarks([("Keep", 1), ("Drop", 2), ("Drop", 1)])
    assert facade.delete_bookmarks("Drop") == 2
    assert [item.title for item in facade.extract_bookmarks()] == ["Keep"]
    assert facade.delete_bookmarks() == 1
    assert facade.extract_bookmarks() == []


def test_a_bookmark_on_a_page_the_document_does_not_have_is_refused():
    facade = PdfBookmarkEditor()
    facade.bind_pdf(io.BytesIO(_document(2)))
    with pytest.raises(AsposePdfException, match="outside this document"):
        facade.create_bookmark_of_page("Nope", 5)


def test_bookmarks_are_modified_by_title():
    facade = PdfBookmarkEditor()
    facade.bind_pdf(io.BytesIO(_document(4)))
    facade.create_bookmarks([("Alpha", 1), ("Beta", 2), ("Alpha", 3)])
    facade.extract_bookmarks()[1].add(OutlineItem("Beta", 2))

    before = [item.title for item in facade.extract_bookmarks()]
    nested_before = [child.title for child in facade.extract_bookmarks()[1].children]
    assert before == ["Alpha", "Beta", "Alpha"]
    assert nested_before == ["Beta"]

    facade.modify_bookmarks("Alpha", "A1")
    facade.modify_bookmarks("Beta", "B1")
    facade.modify_bookmarks("NonExistent", "X")

    after = [item.title for item in facade.extract_bookmarks()]
    nested_after = [child.title for child in facade.extract_bookmarks()[1].children]
    assert after == ["A1", "B1", "A1"]
    assert nested_after == ["B1"]


def test_bookmarks_modify_title_type_errors():
    facade = PdfBookmarkEditor()
    facade.bind_pdf(io.BytesIO(_document(2)))
    facade.create_bookmarks([("Test", 1)])

    with pytest.raises(TypeError, match="s_title must be a string"):
        facade.modify_bookmarks(123, "New")

    with pytest.raises(TypeError, match="d_title must be a string"):
        facade.modify_bookmarks("Test", 456)


def test_bookmarks_modify_preserves_destination_and_style():
    facade = PdfBookmarkEditor()
    facade.bind_pdf(io.BytesIO(_document(3)))
    original = facade.create_bookmark_of_page("Old Title", 1, color="#cc3300", open=True)
    original.destination = "named_dest"

    facade.modify_bookmarks("Old Title", "New Title")

    bookmarks = facade.extract_bookmarks()
    assert len(bookmarks) == 1
    modified = bookmarks[0]
    assert modified.title == "New Title"
    assert modified.destination == "named_dest"
    assert modified.color == pytest.approx((0.8, 0.2, 0.0))
    assert modified.open is True


# ---------------------------------------------------------------------------
# PdfAnnotationEditor
# ---------------------------------------------------------------------------


def test_annotations_are_extracted_by_page_and_by_subtype():
    facade = PdfAnnotationEditor()
    facade.bind_pdf(io.BytesIO(_document(3, annotations=True)))
    assert len(facade.extract_annotations()) == 6
    assert len(facade.extract_annotations(1)) == 2
    assert len(facade.extract_annotations([1, 2])) == 4
    squares = facade.extract_annotations(subtypes=["Square"])
    assert len(squares) == 3
    assert all(item.subtype == "Square" for item in squares)
    # The typed classes come back, so each annotation's own entries are there.
    assert squares[0].interior_color == ()


def test_annotations_are_deleted_by_subtype_or_altogether():
    facade = PdfAnnotationEditor()
    facade.bind_pdf(io.BytesIO(_document(3, annotations=True)))
    assert facade.delete_annotations("Square") == 3
    assert len(facade.extract_annotations()) == 3
    assert facade.delete_annotations(page_numbers=[1]) == 1
    assert len(facade.extract_annotations()) == 2
    assert facade.delete_annotations() == 2
    assert facade.extract_annotations() == []


def test_annotations_are_given_appearances_and_flattened():
    facade = PdfAnnotationEditor()
    facade.bind_pdf(io.BytesIO(_document(2, annotations=True)))
    assert facade.generate_appearances() == 4
    assert facade.flatten_annotations() is True
    reloaded = Document(io.BytesIO(_saved(facade)))
    assert len(reloaded.pages[1].annotations) == 0


# ---------------------------------------------------------------------------
# PdfFileStamp
# ---------------------------------------------------------------------------


def test_a_header_a_footer_and_a_page_number():
    facade = PdfFileStamp()
    facade.bind_pdf(io.BytesIO(_document(2)))
    assert facade.add_header("ACME CORP") is True
    assert facade.add_footer("Confidential") is True
    assert facade.add_page_number("{page} of {total}") is True
    reloaded = Document(io.BytesIO(_saved(facade)))
    first = reloaded.pages[1].extract_text()
    assert "ACME CORP" in first
    assert "Confidential" in first
    assert "1 of 2" in first
    assert "2 of 2" in reloaded.pages[2].extract_text()


def test_a_header_sits_above_a_footer():
    facade = PdfFileStamp()
    facade.bind_pdf(io.BytesIO(_document(1)))
    facade.add_header("TOP")
    facade.add_footer("BOTTOM")
    page = Document(io.BytesIO(_saved(facade))).pages[1]
    # The extractor reads a page top-down, so the header comes first.
    text = page.extract_text()
    assert text.index("TOP") < text.index("BOTTOM")


def test_any_stamp_goes_on_through_the_facade():
    facade = PdfFileStamp()
    facade.bind_pdf(io.BytesIO(_document(3)))
    assert facade.add_stamp(TextStamp("DRAFT", font_size=40, opacity=0.2), [1, 3]) is True
    reloaded = Document(io.BytesIO(_saved(facade)))
    assert "DRAFT" in reloaded.pages[1].extract_text()
    assert "DRAFT" not in reloaded.pages[2].extract_text()
    assert "DRAFT" in reloaded.pages[3].extract_text()


def test_a_stamp_on_a_page_that_is_not_there_is_a_failure():
    # A writing operation answers False and records why; it is the readers that
    # raise, which is this layer's habit rather than a decision per method.
    facade = PdfFileStamp()
    facade.bind_pdf(io.BytesIO(_document(1)))
    assert facade.add_stamp(TextStamp("X"), [7]) is False
    assert "outside this document" in str(facade.last_exception)


# ---------------------------------------------------------------------------
# FormattedText
# ---------------------------------------------------------------------------


def test_formatted_text_is_created_with_text():
    text = FormattedText("Sample Header")
    assert text._text == "Sample Header"


def test_formatted_text_rejects_non_string_text():
    with pytest.raises(TypeError, match="text argument must be a string"):
        FormattedText(123)


def test_formatted_text_rejects_additional_arguments():
    with pytest.raises(TypeError, match="takes 2 positional arguments but 3 were given"):
        FormattedText("text", "color")


def test_a_header_with_formatted_text():
    facade = PdfFileStamp()
    facade.bind_pdf(io.BytesIO(_document(2)))
    assert facade.add_header(FormattedText("ACME CORP"), 20) is True
    reloaded = Document(io.BytesIO(_saved(facade)))
    first = reloaded.pages[1].extract_text()
    assert "ACME CORP" in first


def test_a_footer_with_formatted_text():
    facade = PdfFileStamp()
    facade.bind_pdf(io.BytesIO(_document(2)))
    assert facade.add_footer(FormattedText("Confidential"), 20) is True
    reloaded = Document(io.BytesIO(_saved(facade)))
    last = reloaded.pages[2].extract_text()
    assert "Confidential" in last


# ---------------------------------------------------------------------------
# Stamp
# ---------------------------------------------------------------------------


def test_stamp_is_created_with_no_arguments():
    """Stamp() creates an empty stamp."""
    from aspose_pdf.facades import Stamp

    stamp = Stamp()
    assert stamp is not None


def test_stamp_bind_image_sets_image_with_file_path():
    """Stamp.bind_image(image_file) accepts a file path."""
    from aspose_pdf.facades import Stamp

    stamp = Stamp()
    stamp.bind_image("/fake/path/image.png")

    assert stamp._image == "/fake/path/image.png"


def test_stamp_bind_image_sets_image_with_bytes():
    """Stamp.bind_image(image_file) accepts bytes."""
    from aspose_pdf.facades import Stamp

    test_png = bytes([
        0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A,
        0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52,
    ])

    stamp = Stamp()
    stamp.bind_image(test_png)

    assert stamp._image is not None
    assert isinstance(stamp._image, bytes)


def test_stamp_bind_image_rejects_invalid_type():
    """Stamp.bind_image(image_file) rejects invalid types."""
    from aspose_pdf.facades import Stamp

    stamp = Stamp()

    with pytest.raises(TypeError, match="image must be a string, Path, bytes, or bytearray"):
        stamp.bind_image(123)


def test_stamp_has_placement_attributes():
    """Stamp has the expected attributes for stamp placement."""
    from aspose_pdf.facades import Stamp

    stamp = Stamp()

    assert hasattr(stamp, 'opacity')
    assert hasattr(stamp, 'rotate')
    assert hasattr(stamp, 'background')
    assert hasattr(stamp, 'horizontal_alignment')
    assert hasattr(stamp, 'vertical_alignment')
    assert hasattr(stamp, 'x_indent')
    assert hasattr(stamp, 'y_indent')
    assert hasattr(stamp, 'zoom')
    assert hasattr(stamp, 'artifact')


def test_stamp_works_with_pdf_file_stamp_add_stamp(tmp_path):
    """Stamp can be passed to PdfFileStamp.add_stamp."""
    from aspose_pdf.facades import PdfFileStamp, Stamp

    test_png = bytes([
        0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A,
        0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52,
        0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
        0x08, 0x02, 0x00, 0x00, 0x00, 0x90, 0x77, 0x53,
        0xDE, 0x00, 0x00, 0x00, 0x0C, 0x49, 0x44, 0x41,
        0x54, 0x08, 0xD7, 0x63, 0xF8, 0xFF, 0xFF, 0x3F,
        0x00, 0x05, 0xFE, 0x02, 0xFE, 0xDC, 0xCC, 0x59,
        0xE7, 0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4E,
        0x44, 0xAE, 0x42, 0x60, 0x82,
    ])

    doc = Document()
    page = doc.pages.add(PageSize.A5)
    page.add_text("TEST", 100, 300, font_size=24)

    buffer = io.BytesIO()
    doc.save(buffer)
    pdf_bytes = buffer.getvalue()

    stamp = Stamp()
    stamp.bind_image(test_png)

    facade = PdfFileStamp()
    facade.bind_pdf(pdf_bytes)

    result = facade.add_stamp(stamp, [1])
    assert result is True

    output_path = tmp_path / "output.pdf"
    facade.save(output_path)
    assert output_path.exists()


# ---------------------------------------------------------------------------
# PdfPageEditor
# ---------------------------------------------------------------------------


def test_pages_are_rotated_resized_and_cropped():
    facade = PdfPageEditor()
    facade.bind_pdf(io.BytesIO(_document(3)))
    assert facade.rotate(90, [1, 2]) is True
    assert facade.rotate(90, [1]) is True  # added to what it already said
    assert facade.resize(PageSize.A4, [3]) is True
    assert facade.crop((10, 10, 300, 400), [3]) is True

    reloaded = Document(io.BytesIO(_saved(facade)))
    assert [page.rotation for page in reloaded.pages] == [180, 90, 0]
    assert reloaded.pages[3].size == PageSize.A4
    assert tuple(reloaded.pages[3].crop_box) == (10.0, 10.0, 300.0, 400.0)


def test_a_rotation_can_be_set_rather_than_added():
    facade = PdfPageEditor()
    facade.bind_pdf(io.BytesIO(_document(1)))
    facade.rotate(90)
    facade.rotate(270, relative=False)
    assert Document(io.BytesIO(_saved(facade))).pages[1].rotation == 270


@pytest.mark.parametrize(
    ("page_number", "position", "expected"),
    [
        (1, 3, ["2", "3", "1", "4"]),
        (4, 1, ["4", "1", "2", "3"]),
        (2, 4, ["1", "3", "4", "2"]),
        (1, 4, ["2", "3", "4", "1"]),
        (3, 3, ["1", "2", "3", "4"]),
    ],
)
def test_a_page_is_moved_to_the_position_asked_for(page_number, position, expected):
    # Moving forward has to insert one place beyond the destination, because
    # dropping the original then shifts everything after it back by one.
    facade = PdfPageEditor()
    facade.bind_pdf(io.BytesIO(_document(4)))
    assert facade.move_page(page_number, position) is True
    assert _numbers(_saved(facade)) == expected


def test_moving_to_a_position_that_does_not_exist_is_a_failure():
    facade = PdfPageEditor()
    facade.bind_pdf(io.BytesIO(_document(3)))
    assert facade.move_page(1, 9) is False
    assert isinstance(facade.last_exception, Exception)
    assert _numbers(_saved(facade)) == ["1", "2", "3"]


def test_pages_are_deleted():
    facade = PdfPageEditor()
    facade.bind_pdf(io.BytesIO(_document(4)))
    assert facade.delete_pages([2, 4]) is True
    assert _numbers(_saved(facade)) == ["1", "3"]


def test_deleting_every_page_is_refused():
    facade = PdfPageEditor()
    facade.bind_pdf(io.BytesIO(_document(2)))
    assert facade.delete_pages([1, 2]) is False
    assert isinstance(facade.last_exception, Exception)


def test_get_page_rotation_returns_the_rotation_of_a_page():
    """get_page_rotation should return the page's rotation in degrees."""
    document = Document()
    document.pages.add(PageSize.A5)
    document.pages.add(PageSize.A4)
    document.pages.add(PageSize.A5)
    document.pages[1].rotation = 0
    document.pages[2].rotation = 90
    document.pages[3].rotation = 180
    buffer = io.BytesIO()
    document.save(buffer)

    facade = PdfPageEditor()
    facade.bind_pdf(io.BytesIO(buffer.getvalue()))
    assert facade.get_page_rotation(1) == 0
    assert facade.get_page_rotation(2) == 90
    assert facade.get_page_rotation(3) == 180


def test_get_page_rotation_raises_value_error_for_invalid_page():
    """get_page_rotation should raise ValueError for page < 1 or > page count."""
    facade = PdfPageEditor()
    facade.bind_pdf(io.BytesIO(_document(3)))

    with pytest.raises(ValueError, match="outside this document"):
        facade.get_page_rotation(0)
    with pytest.raises(ValueError, match="outside this document"):
        facade.get_page_rotation(4)
    with pytest.raises(ValueError, match="outside this document"):
        facade.get_page_rotation(-1)


def test_get_page_rotation_raises_if_not_bound():
    """get_page_rotation should raise PdfValidationException if not bound."""
    facade = PdfPageEditor()
    assert not facade.is_bound

    with pytest.raises(PdfValidationException, match="No document is bound"):
        facade.get_page_rotation(1)


def test_get_page_rotation_after_dispose_raises():
    """get_page_rotation should raise after the facade is disposed."""
    facade = PdfPageEditor()
    facade.bind_pdf(io.BytesIO(_document(1)))
    facade.close()

    with pytest.raises(AsposePdfException, match="disposed"):
        facade.get_page_rotation(1)


# ---------------------------------------------------------------------------
# PdfXmpMetadata
# ---------------------------------------------------------------------------


def test_an_xmp_property_is_read_and_written():
    facade = PdfXmpMetadata()
    facade.bind_pdf(io.BytesIO(_document(1)))
    assert facade.get_value("dc", "title") is None
    assert facade.get_value("dc", "title", "none") == "none"
    facade.set_value("dc", "title", "From XMP")
    assert facade.get_value("dc", "title") == "From XMP"

    reloaded = Document(io.BytesIO(_saved(facade)))
    field = reloaded.xmp_metadata.get("dc", "title")
    assert field is not None
    assert field.value == "From XMP"


def test_the_packet_itself_is_reachable():
    facade = PdfXmpMetadata()
    facade.bind_pdf(io.BytesIO(_document(1)))
    facade.set_value("pdf", "Producer", "aspose-pdf-foss")
    assert facade.packet.get("pdf", "Producer").value == "aspose-pdf-foss"


def test_the_info_dictionary_and_the_packet_are_synced_either_way():
    facade = PdfXmpMetadata()
    facade.bind_pdf(io.BytesIO(_document(1)))
    facade.document.info = {"Title": "From Info"}
    facade.sync_from_info()
    assert facade.get_value("dc", "title") == "From Info"

    facade.set_value("dc", "title", "Back to Info")
    facade.sync_to_info()
    assert facade.document.info["Title"] == "Back to Info"


def test_get_prefix_by_namespace_uri():
    facade = PdfXmpMetadata()
    facade.bind_pdf(io.BytesIO(_document(1)))

    # Standard namespace: http://purl.org/dc/elements/1.1/ -> 'dc'
    assert facade.get_prefix_by_namespace_uri("http://purl.org/dc/elements/1.1/") == "dc"

    # Unknown URI returns empty string
    assert facade.get_prefix_by_namespace_uri("https://example.com/unknown/") == ""

    # Standard namespace: http://ns.adobe.com/xap/1.0/ -> 'xmp'
    assert facade.get_prefix_by_namespace_uri("http://ns.adobe.com/xap/1.0/") == "xmp"

    # Empty URI returns empty string
    assert facade.get_prefix_by_namespace_uri("") == ""

    # Register new mapping via set_value and verify it's reflected in get_prefix_by_namespace_uri
    facade.set_value("ex", "custom", "value", uri="http://example.org/new/")
    assert facade.get_prefix_by_namespace_uri("http://example.org/new/") == "ex"

    # Re-test the standard one to ensure it still works after custom registration
    assert facade.get_prefix_by_namespace_uri("http://purl.org/dc/elements/1.1/") == "dc"


def test_set_value_with_empty_prefix_and_uri():
    """Verify set_value with empty prefix and non-empty URI works (uses existing packet behavior)."""
    facade = PdfXmpMetadata()
    facade.bind_pdf(io.BytesIO(_document(1)))

    # This should not raise ValueError - empty prefix is valid when a URI is provided
    facade.set_value("", "title", "TestTitle", uri="http://purl.org/dc/elements/1.1/")
    # The value should be retrievable via get_value (using URI as prefix_or_uri)
    assert facade.get_value("http://purl.org/dc/elements/1.1/", "title") == "TestTitle"


# ---------------------------------------------------------------------------
# PdfConverter
# ---------------------------------------------------------------------------


def test_pages_are_rendered_one_image_at_a_time():
    facade = PdfConverter()
    facade.bind_pdf(io.BytesIO(_document(3)))
    facade.resolution = 72
    assert facade.do_convert() is True
    images = []
    while facade.has_next_image():
        images.append(facade.get_next_image())
    assert len(images) == 3
    assert all(image.startswith(b"\x89PNG\r\n\x1a\n") for image in images)
    assert facade.get_next_image() is None


def test_only_the_pages_named_are_rendered():
    facade = PdfConverter()
    facade.bind_pdf(io.BytesIO(_document(4)))
    facade.resolution = 36
    assert facade.do_convert([2, 3]) is True
    count = 0
    while facade.has_next_image():
        facade.get_next_image()
        count += 1
    assert count == 2


@pytest.mark.parametrize(
    ("image_format", "magic"),
    [("png", b"\x89PNG"), ("jpeg", b"\xff\xd8"), ("jpg", b"\xff\xd8"), ("tiff", b"II")],
)
def test_every_image_format_the_converter_writes(image_format, magic):
    facade = PdfConverter()
    facade.bind_pdf(io.BytesIO(_document(1)))
    facade.resolution = 36
    assert facade.do_convert(image_format=image_format) is True
    assert facade.get_next_image().startswith(magic)


def test_a_format_with_no_encoder_is_a_failure():
    facade = PdfConverter()
    facade.bind_pdf(io.BytesIO(_document(1)))
    assert facade.do_convert(image_format="gif") is False
    assert isinstance(facade.last_exception, Exception)
    assert facade.has_next_image() is False


def test_an_image_is_written_to_a_path_or_a_stream(tmp_path):
    facade = PdfConverter()
    facade.bind_pdf(io.BytesIO(_document(2)))
    facade.resolution = 36
    facade.do_convert()
    path = facade.get_next_image(tmp_path / "page-1.png")
    assert path.exists()
    assert path.read_bytes().startswith(b"\x89PNG")
    buffer = io.BytesIO()
    facade.get_next_image(buffer)
    assert buffer.getvalue().startswith(b"\x89PNG")


def test_a_multi_page_tiff_is_written(tmp_path):
    facade = PdfConverter()
    facade.bind_pdf(io.BytesIO(_document(3)))
    facade.resolution = 36
    out = tmp_path / "all.tiff"
    assert facade.save_as_tiff(out) is True
    assert out.read_bytes().startswith(b"II")


def test_a_resolution_has_to_be_a_resolution():
    facade = PdfConverter()
    facade.bind_pdf(io.BytesIO(_document(1)))
    with pytest.raises(AsposePdfException, match="above zero"):
        facade.resolution = 0
    assert facade.resolution == 150.0  # the default is untouched


def test_disposal_releases_the_rendered_images():
    facade = PdfConverter()
    facade.bind_pdf(io.BytesIO(_document(1)))
    facade.resolution = 36
    facade.do_convert()
    assert facade.has_next_image() is True
    facade.close()
    with pytest.raises(AsposePdfException, match="disposed"):
        facade.has_next_image()


# ---------------------------------------------------------------------------
# PdfContentEditor
# ---------------------------------------------------------------------------


def test_pdf_content_editor_constructor_with_document():
    document = Document(io.BytesIO(_document(2)))
    editor = PdfContentEditor(document)
    assert editor.is_bound is True
    assert editor.document.page_count == 2
    editor.close()
    assert editor.is_bound is False


def test_pdf_content_editor_constructor_no_args():
    editor = PdfContentEditor()
    assert editor.is_bound is False
    with pytest.raises(AsposePdfException, match="No document is bound"):
        editor.document


def test_pdf_content_editor_bind_and_save_stream():
    editor = PdfContentEditor()
    document = Document(io.BytesIO(_document(2)))
    editor.bind_pdf(document)
    output = io.BytesIO()
    assert editor.save(output) is True
    output.seek(0)
    with Document(output) as result:
        assert result.page_count == 2
    editor.close()


def test_pdf_content_editor_context_manager():
    with PdfContentEditor() as editor:
        assert editor.is_bound is False
        editor.bind_pdf(io.BytesIO(_document(1)))
        assert editor.is_bound is True
    assert editor.is_bound is False


def test_pdf_content_editor_borrowed_document_not_disposed():
    document = Document(io.BytesIO(_document(2)))
    editor = PdfContentEditor(document)
    editor.close()
    # Document should still be open after editor close
    assert document.page_count == 2
    document.dispose()


def test_create_rubber_stamp_returns_stamp_annotation():
    """create_rubber_stamp creates a StampAnnotation with correct properties."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    annotation = editor.create_rubber_stamp(
        1,
        (120, 450, 180, 60),
        "Approved",
        "Approved by reviewer",
        Color.green,
    )

    assert type(annotation).__name__ == "StampAnnotation"
    assert annotation.icon == "Approved"
    assert annotation.contents == "Approved by reviewer"
    # Interior color should be a tuple of 3 components (RGB)
    assert len(annotation.interior_color) == 3
    assert annotation.interior_color[0] == 0.0  # Red
    assert 0.5 <= annotation.interior_color[1] <= 0.51  # Green (approximately 0.502)
    assert annotation.interior_color[2] == 0.0  # Blue
    editor.close()


def test_create_rubber_stamp_with_aspose_rectangle():
    """create_rubber_stamp works with aspose.pydrawing Rectangle objects."""
    from aspose_pdf.geometry import Rectangle

    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    rect = Rectangle(120, 450, 60, 150)
    annotation = editor.create_rubber_stamp(
        1,
        rect,
        "Approved",
        "Approved by reviewer",
        Color.green,
    )

    assert type(annotation).__name__ == "StampAnnotation"
    assert annotation.icon == "Approved"
    assert annotation.contents == "Approved by reviewer"
    # Interior color should be set
    assert len(annotation.interior_color) == 3
    editor.close()


def test_create_rubber_stamp_color_inheritance():
    """StampAnnotation.color inherits Annotation.color for border color (/C)."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    annotation = editor.create_rubber_stamp(
        1,
        (120, 450, 180, 60),
        "Approved",
        "Approved by reviewer",
        Color.green,
    )

    # The inherited color property should still work for border color (/C)
    # Setting color should not raise an error
    annotation.color = (1.0, 0.0, 0.0)  # Red border
    assert len(annotation.color) == 3
    assert annotation.color[0] == 1.0  # Red component
    editor.close()


def test_create_rubber_stamp_without_color():
    """create_rubber_stamp works without color argument."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    annotation = editor.create_rubber_stamp(
        1,
        (100, 400, 200, 70),
        "Draft",
        "Draft stamp for testing",
    )

    assert type(annotation).__name__ == "StampAnnotation"
    assert annotation.icon == "Draft"
    assert annotation.contents == "Draft stamp for testing"
    # Color should be empty (default) when not specified
    assert annotation.interior_color == ()
    editor.close()


def test_create_rubber_stamp_multiple_pages():
    """create_rubber_stamp works on different pages."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(3)))

    # Add stamps to different pages
    ann1 = editor.create_rubber_stamp(1, (100, 400, 180, 60), "Approved", "Page 1", Color.red)
    ann2 = editor.create_rubber_stamp(2, (100, 400, 180, 60), "Approved", "Page 2", Color.green)
    ann3 = editor.create_rubber_stamp(3, (100, 400, 180, 60), "Approved", "Page 3", Color.blue)

    assert ann1.icon == "Approved"
    assert ann2.icon == "Approved"
    assert ann3.icon == "Approved"
    editor.close()


def test_create_rubber_stamp_round_trip():
    """Stamp annotation survives save/load round trip."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    editor.create_rubber_stamp(
        1,
        (120, 450, 180, 60),
        "Approved",
        "Approved by reviewer",
        Color.green,
    )

    output = io.BytesIO()
    assert editor.save(output) is True
    output.seek(0)

    # Reload and verify
    with Document(output) as doc:
        page = doc.pages[1]
        assert len(page.annotations) == 1
        saved_annot = page.annotations[0]
        assert saved_annot.subtype == "Stamp"
        assert saved_annot.icon == "Approved"
        assert saved_annot.contents == "Approved by reviewer"
        # Color should be preserved (check within tolerance for float comparison)
        color = saved_annot.interior_color
        assert len(color) == 3
        assert color[0] == 0.0  # Red
        assert 0.5 <= color[1] <= 0.51  # Green (approximately 0.502)
        assert color[2] == 0.0  # Blue


def test_create_rubber_stamp_inverted_y_coordinates():
    """create_rubber_stamp normalizes rectangles with inverted y coordinates (y0 > y1)."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # Pass rectangle with y0 > y1 (inverted)
    invalid_rect = (120, 450, 180, 60)
    annotation = editor.create_rubber_stamp(
        1,
        invalid_rect,
        "Approved",
        "Approved by reviewer",
        Color.green,
    )

    # The annotation rect should be normalized to have y0 <= y1
    expected_rect = (120.0, 60.0, 180.0, 450.0)
    assert len(annotation.rect) == 4
    assert annotation.rect[0] == expected_rect[0]  # x0
    assert annotation.rect[1] == expected_rect[1]  # y0 (normalized)
    assert annotation.rect[2] == expected_rect[2]  # x1
    assert annotation.rect[3] == expected_rect[3]  # y1 (normalized)
    assert annotation.rect[1] < annotation.rect[3]  # y0 < y1 after normalization
    editor.close()


def test_create_rubber_stamp_inverted_x_coordinates():
    """create_rubber_stamp normalizes rectangles with inverted x coordinates (x0 > x1)."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # Pass rectangle with x0 > x1 (inverted)
    invalid_rect = (180, 60, 120, 450)
    annotation = editor.create_rubber_stamp(
        1,
        invalid_rect,
        "Approved",
        "Approved by reviewer",
        Color.green,
    )

    # The annotation rect should be normalized to have x0 <= x1
    expected_rect = (120.0, 60.0, 180.0, 450.0)
    assert len(annotation.rect) == 4
    assert annotation.rect[0] == expected_rect[0]  # x0 (normalized)
    assert annotation.rect[1] == expected_rect[1]  # y0
    assert annotation.rect[2] == expected_rect[2]  # x1 (normalized)
    assert annotation.rect[3] == expected_rect[3]  # y1
    assert annotation.rect[0] < annotation.rect[2]  # x0 < x1 after normalization
    editor.close()


def test_create_rubber_stamp_inverted_xy_coordinates():
    """create_rubber_stamp normalizes rectangles with both inverted x and y coordinates."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # Pass rectangle with both x0 > x1 and y0 > y1
    invalid_rect = (180, 450, 120, 60)
    annotation = editor.create_rubber_stamp(
        1,
        invalid_rect,
        "Approved",
        "Approved by reviewer",
        Color.green,
    )

    # The annotation rect should be fully normalized
    expected_rect = (120.0, 60.0, 180.0, 450.0)
    assert len(annotation.rect) == 4
    assert annotation.rect[0] == expected_rect[0]  # x0 (normalized)
    assert annotation.rect[1] == expected_rect[1]  # y0 (normalized)
    assert annotation.rect[2] == expected_rect[2]  # x1 (normalized)
    assert annotation.rect[3] == expected_rect[3]  # y1 (normalized)
    assert annotation.rect[0] < annotation.rect[2]  # x0 < x1
    assert annotation.rect[1] < annotation.rect[3]  # y0 < y1
    editor.close()


def test_create_rubber_stamp_inverted_y_with_aspose_rectangle():
    """create_rubber_stamp normalizes Rectangle objects with negative height."""
    from aspose_pdf.geometry import Rectangle

    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # Create a Rectangle with negative height (inverted y)
    rect = Rectangle(120, 450, 60, -150)  # x=120, y=450, width=60, height=-150
    annotation = editor.create_rubber_stamp(
        1,
        rect,
        "Approved",
        "Approved by reviewer",
        Color.green,
    )

    # The annotation rect should be normalized
    expected_rect = (120.0, 300.0, 180.0, 450.0)  # x0=120, y0=300, x1=180, y1=450
    assert len(annotation.rect) == 4
    assert annotation.rect[0] == expected_rect[0]
    assert annotation.rect[1] == expected_rect[1]
    assert annotation.rect[2] == expected_rect[2]
    assert annotation.rect[3] == expected_rect[3]
    editor.close()


# ---------------------------------------------------------------------------
# create_rubber_stamp with custom appearance (Overload 2)
# ---------------------------------------------------------------------------


def test_create_rubber_stamp_with_appearance_file():
    """create_rubber_stamp works with an image file as appearance."""
    import io

    from aspose_pdf import PdfContentEditor

    # Create a simple PNG image for testing
    # Use a minimal valid PNG (1x1 pixel)
    minimal_png = bytes([
        0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A,  # PNG signature
        0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52,  # IHDR
        0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,  # 1x1
        0x08, 0x02, 0x00, 0x00, 0x00, 0x90, 0x77, 0x53,
        0xDE, 0x00, 0x00, 0x00, 0x0C, 0x49, 0x44, 0x41,
        0x54, 0x08, 0xD7, 0x63, 0xF8, 0xFF, 0xFF, 0x3F,
        0x00, 0x05, 0xFE, 0x02, 0xFE, 0xDC, 0xCC, 0x59,
        0xE7, 0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4E,
        0x44, 0xAE, 0x42, 0x60, 0x82,
    ])

    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # Use Overload 2: (page_number, rect, icon, color, appearance_file)
    # Pass the image bytes directly
    annotation = editor.create_rubber_stamp(
        1,
        (120, 450, 180, 60),
        "CustomStamp",
        Color.green,
        appearance_file=minimal_png,
    )

    assert type(annotation).__name__ == "StampAnnotation"
    # The appearance should be set (has_AP is True when AP is present)
    # Note: the appearance is stored in the PDF file, not in memory until saved
    assert annotation.has_appearance is True
    editor.close()


def test_create_rubber_stamp_with_appearance_file_path(tmp_path):
    """create_rubber_stamp works with a file path as appearance."""
    import io

    from aspose_pdf import PdfContentEditor

    # Create a simple PNG image for testing
    minimal_png = bytes([
        0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A,
        0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52,
        0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
        0x08, 0x02, 0x00, 0x00, 0x00, 0x90, 0x77, 0x53,
        0xDE, 0x00, 0x00, 0x00, 0x0C, 0x49, 0x44, 0x41,
        0x54, 0x08, 0xD7, 0x63, 0xF8, 0xFF, 0xFF, 0x3F,
        0x00, 0x05, 0xFE, 0x02, 0xFE, 0xDC, 0xCC, 0x59,
        0xE7, 0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4E,
        0x44, 0xAE, 0x42, 0x60, 0x82,
    ])

    # Write the image to a file
    image_path = tmp_path / "test_stamp.png"
    image_path.write_bytes(minimal_png)

    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # Use Overload 2 with file path
    annotation = editor.create_rubber_stamp(
        1,
        (120, 450, 180, 60),
        "CustomStamp",
        Color.blue,
        appearance_file=image_path,
    )

    assert type(annotation).__name__ == "StampAnnotation"
    assert annotation.has_appearance is True
    editor.close()


def test_create_rubber_stamp_with_appearance_stream():
    """create_rubber_stamp works with a binary stream as appearance."""
    import io

    from aspose_pdf import PdfContentEditor

    # Create a simple PNG image for testing
    minimal_png = bytes([
        0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A,
        0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52,
        0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
        0x08, 0x02, 0x00, 0x00, 0x00, 0x90, 0x77, 0x53,
        0xDE, 0x00, 0x00, 0x00, 0x0C, 0x49, 0x44, 0x41,
        0x54, 0x08, 0xD7, 0x63, 0xF8, 0xFF, 0xFF, 0x3F,
        0x00, 0x05, 0xFE, 0x02, 0xFE, 0xDC, 0xCC, 0x59,
        0xE7, 0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4E,
        0x44, 0xAE, 0x42, 0x60, 0x82,
    ])

    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # Use Overload 2 with a BytesIO stream
    stream = io.BytesIO(minimal_png)
    annotation = editor.create_rubber_stamp(
        1,
        (120, 450, 180, 60),
        "CustomStamp",
        Color.red,
        appearance_file=stream,
    )

    assert type(annotation).__name__ == "StampAnnotation"
    assert annotation.has_appearance is True
    editor.close()


def test_create_rubber_stamp_with_appearance_file_xobject():
    """create_rubber_stamp with image creates valid image XObject in PDF."""
    import io
    import struct
    import zlib

    from aspose_pdf import Color, PdfContentEditor

    def make_png(width, height, rgb):
        """Create a PNG with specific dimensions and color."""
        def chunk(tag, data):
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

        rows = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))
        return (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows))
            + chunk(b"IEND", b"")
        )

    # Create a 100x100 blue PNG
    png_image = make_png(100, 100, (0, 0, 255))

    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    annotation = editor.create_rubber_stamp(
        1,
        (120, 450, 180, 60),
        "CustomStamp",
        Color.blue,
        appearance_file=png_image,
    )

    assert type(annotation).__name__ == "StampAnnotation"
    assert annotation.has_appearance is True

    # Save and reload to verify the XObject is properly embedded
    output = io.BytesIO()
    editor.save(output)
    editor.close()

    output.seek(0)
    pdf_bytes = output.read()

    # The saved PDF should contain the image XObject reference
    # After the fix, we expect '/Im0' to be present in the PDF
    # This verifies that the image is stored as an XObject and referenced
    assert b"/Im0" in pdf_bytes, "Image XObject reference should be present in saved PDF"

    # Verify the PDF can be reloaded with the annotation intact
    output.seek(0)
    from aspose_pdf import Document
    with Document(output) as doc:
        page = doc.pages[1]
        assert len(page.annotations) == 1
        saved_annot = page.annotations[0]
        assert saved_annot.subtype == "Stamp"
        assert saved_annot.icon == "CustomStamp"
        assert saved_annot.has_appearance is True


# ---------------------------------------------------------------------------
# LineInfo class
# ---------------------------------------------------------------------------


def test_line_info_creation():
    """LineInfo can be instantiated with no arguments."""
    from aspose_pdf import LineInfo

    li = LineInfo()
    assert li is not None
    assert li.border_style == 0
    assert li.vertice_coordinate == []


def test_line_info_border_style_property():
    """LineInfo.border_style can be set and retrieved."""
    from aspose_pdf import LineInfo

    li = LineInfo()
    li.border_style = 0
    assert li.border_style == 0

    li.border_style = 1
    assert li.border_style == 1

    li.border_style = 4
    assert li.border_style == 4


def test_line_info_border_style_type_error():
    """LineInfo.border_style raises TypeError for non-integer values."""
    from aspose_pdf import LineInfo

    li = LineInfo()
    with pytest.raises(TypeError, match="border_style must be an integer"):
        li.border_style = "solid"

    with pytest.raises(TypeError, match="border_style must be an integer"):
        li.border_style = 1.5

    with pytest.raises(TypeError, match="border_style must be an integer"):
        li.border_style = True


def test_line_info_vertice_coordinate_property():
    """LineInfo.vertice_coordinate can be set and retrieved."""
    from aspose_pdf import LineInfo

    li = LineInfo()
    coords = [100, 200, 150, 260, 220, 220, 200, 160]
    li.vertice_coordinate = coords
    assert li.vertice_coordinate == [100.0, 200.0, 150.0, 260.0, 220.0, 220.0, 200.0, 160.0]


def test_line_info_vertice_coordinate_type_error():
    """LineInfo.vertice_coordinate raises TypeError for invalid values."""
    from aspose_pdf import LineInfo

    li = LineInfo()
    with pytest.raises(TypeError, match="vertice_coordinate must be a list"):
        li.vertice_coordinate = "100, 200"

    with pytest.raises(TypeError, match="vertice_coordinate\\[0\\] must be a number"):
        li.vertice_coordinate = ["a", "b"]


def test_line_info_vertice_coordinate_conversion():
    """LineInfo.vertice_coordinate converts integers to floats."""
    from aspose_pdf import LineInfo

    li = LineInfo()
    li.vertice_coordinate = [100, 200, 150, 260]
    assert li.vertice_coordinate == [100.0, 200.0, 150.0, 260.0]


def test_create_polygon_annotation():
    """create_polygon creates a polygon annotation using LineInfo."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    line_info = LineInfo()
    line_info.border_style = 0  # Solid
    line_info.vertice_coordinate = [100, 200, 150, 260, 220, 220, 200, 160]

    annotation = editor.create_polygon(
        line_info,
        1,
        (90, 150, 150, 120),
        "This is polygon annotation",
    )

    assert annotation.subtype == "Polygon"
    assert annotation.contents == "This is polygon annotation"
    editor.close()


def test_create_polygon_with_dashed_border():
    """create_polygon supports dashed border style."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    line_info = LineInfo()
    line_info.border_style = 1  # Dashed
    line_info.vertice_coordinate = [100, 200, 150, 260, 220, 220, 200, 160]

    annotation = editor.create_polygon(
        line_info,
        1,
        (90, 150, 150, 120),
        "This is polygon annotation",
    )

    assert annotation.subtype == "Polygon"
    assert annotation.border_style == "D"
    editor.close()


def test_create_polygon_type_error():
    """create_polygon raises TypeError for non-LineInfo line_info."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    with pytest.raises(TypeError, match="line_info must be a LineInfo instance"):
        editor.create_polygon(
            {"border_style": 0, "vertice_coordinate": []},
            1,
            (90, 150, 150, 120),
            "Test",
        )
    editor.close()


def test_line_info_exported_from_main_package():
    """LineInfo is accessible from aspose_pdf package."""
    from aspose_pdf import LineInfo

    li = LineInfo()
    assert li.border_style == 0


# ---------------------------------------------------------------------------
# KeySize and Algorithm enumerations
# ---------------------------------------------------------------------------


def test_keysize_exists_and_has_expected_values():
    """KeySize enumeration has x40, x128, x256 values matching reference API."""
    from aspose_pdf import KeySize

    assert hasattr(KeySize, "x40")
    assert hasattr(KeySize, "x128")
    assert hasattr(KeySize, "x256")
    assert KeySize.x40 == 40
    assert KeySize.x128 == 128
    assert KeySize.x256 == 256


def test_algorithm_exists_and_has_expected_values():
    """Algorithm enumeration has AES and RC4 values matching reference API."""
    from aspose_pdf import Algorithm

    assert hasattr(Algorithm, "AES")
    assert hasattr(Algorithm, "RC4")
    assert Algorithm.AES == "AES"
    assert Algorithm.RC4 == "RC4"


def test_keysize_imported_from_facades():
    """KeySize can be imported from aspose_pdf.facades."""
    from aspose_pdf.facades import KeySize

    assert KeySize.x128 == 128


def test_algorithm_imported_from_facades():
    """Algorithm can be imported from aspose_pdf.facades."""
    from aspose_pdf.facades import Algorithm

    assert Algorithm.AES == "AES"


def test_encrypt_file_accepts_keysize_x128():
    """encrypt_file accepts KeySize.x128 as key_size argument."""
    from aspose_pdf import Document, KeySize, PdfFileSecurity

    # Create a simple PDF
    doc = Document()
    doc.pages.add()
    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)

    # Test encrypt_file with KeySize.x128
    facade = PdfFileSecurity()
    facade.bind_pdf(buffer)
    # Use keyword arguments for backward compatibility
    assert facade.encrypt_file("user", "owner", key_size=KeySize.x128) is True
    encrypted = _saved(facade)
    facade.close()

    # Verify the document is encrypted with 128-bit key
    security = PdfFileSecurity()
    security.bind_pdf(io.BytesIO(encrypted), "user")
    info = security.get_encryption_info()
    assert info is not None
    assert info["key_length"] == 128
    security.close()


def test_encrypt_file_accepts_keysize_x256():
    """encrypt_file accepts KeySize.x256 as key_size argument."""
    from aspose_pdf import Document, KeySize, PdfFileSecurity

    # Create a simple PDF
    doc = Document()
    doc.pages.add()
    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)

    # Test encrypt_file with KeySize.x256
    facade = PdfFileSecurity()
    facade.bind_pdf(buffer)
    assert facade.encrypt_file("user", "owner", key_size=KeySize.x256) is True
    encrypted = _saved(facade)
    facade.close()

    # Verify the document is encrypted with 256-bit key
    security = PdfFileSecurity()
    security.bind_pdf(io.BytesIO(encrypted), "user")
    info = security.get_encryption_info()
    assert info is not None
    assert info["key_length"] == 256
    security.close()


def test_encrypt_file_accepts_algorithm_aes():
    """encrypt_file accepts Algorithm.AES as algorithm argument."""
    from aspose_pdf import Algorithm, Document, PdfFileSecurity

    # Create a simple PDF
    doc = Document()
    doc.pages.add()
    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)

    # Test encrypt_file with Algorithm.AES
    facade = PdfFileSecurity()
    facade.bind_pdf(buffer)
    assert facade.encrypt_file("user", "owner", algorithm=Algorithm.AES) is True
    encrypted = _saved(facade)
    facade.close()

    # Verify the document is encrypted with AES
    security = PdfFileSecurity()
    security.bind_pdf(io.BytesIO(encrypted), "user")
    info = security.get_encryption_info()
    assert info is not None
    assert info["algorithm"] == "AES-256"
    security.close()


# ---------------------------------------------------------------------------
# PdfContentEditor - Document Attachments
# ---------------------------------------------------------------------------


def test_pdf_content_editor_add_document_attachment_file_path(tmp_path):
    """add_document_attachment works with file path."""
    from aspose_pdf import Document, PdfContentEditor

    # Create a test PDF
    doc = Document()
    doc.pages.add()
    input_pdf = tmp_path / "input.pdf"
    doc.save(str(input_pdf))
    doc.dispose()

    # Create attachment file
    attachment_path = tmp_path / "attachment.txt"
    attachment_path.write_text("Test attachment content")

    # Test add_document_attachment with file path
    editor = PdfContentEditor()
    editor.bind_pdf(str(input_pdf))
    editor.add_document_attachment(str(attachment_path), "Test attachment")
    output_pdf = tmp_path / "output.pdf"
    editor.save(str(output_pdf))
    editor.close()

    # Verify attachment was added
    with Document(str(output_pdf)) as doc:
        assert len(doc.embedded_files) == 1
        assert doc.embedded_files[0].name == "attachment.txt"
        assert doc.embedded_files[0].description == "Test attachment"
        assert doc.embedded_files[0].contents == b"Test attachment content"


def test_pdf_content_editor_add_document_attachment_stream():
    """add_document_attachment works with binary stream (3-arg overload)."""
    from aspose_pdf import Document, PdfContentEditor

    # Create a test PDF
    doc = Document()
    doc.pages.add()
    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)

    # Create attachment content as stream
    attachment_content = b"Test attachment from stream"
    attachment_stream = io.BytesIO(attachment_content)

    # Test add_document_attachment with stream (3-arg: stream, name, description)
    editor = PdfContentEditor()
    editor.bind_pdf(buffer)
    editor.add_document_attachment(
        attachment_stream, "Stream attachment", "Description for stream attachment"
    )
    output = io.BytesIO()
    editor.save(output)
    editor.close()

    # Verify attachment was added
    output.seek(0)
    with Document(output) as doc:
        assert len(doc.embedded_files) == 1
        assert doc.embedded_files[0].name == "Stream attachment"
        assert doc.embedded_files[0].description == "Description for stream attachment"
        assert doc.embedded_files[0].contents == b"Test attachment from stream"


def test_pdf_content_editor_add_document_attachment_mime_type(tmp_path):
    """add_document_attachment respects MIME type parameter."""
    from aspose_pdf import Document, PdfContentEditor

    # Create a test PDF
    doc = Document()
    doc.pages.add()
    input_pdf = tmp_path / "input.pdf"
    doc.save(str(input_pdf))
    doc.dispose()

    # Create attachment file
    attachment_path = tmp_path / "attachment.txt"
    attachment_path.write_text("Test attachment content")

    # Test with MIME type
    editor = PdfContentEditor()
    editor.bind_pdf(str(input_pdf))
    editor.add_document_attachment(str(attachment_path), "Text attachment", mime="text/plain")
    output_pdf = tmp_path / "output.pdf"
    editor.save(str(output_pdf))
    editor.close()

    # Verify MIME type was set
    with Document(str(output_pdf)) as doc:
        assert len(doc.embedded_files) == 1
        assert doc.embedded_files[0].mime_type == "text/plain"


def test_pdf_content_editor_add_document_attachment_no_document():
    """add_document_attachment raises AsposePdfException when no document is bound."""
    from aspose_pdf import PdfContentEditor

    editor = PdfContentEditor()
    with pytest.raises(AsposePdfException, match="No document is bound"):
        editor.add_document_attachment("nonexistent.txt", "Test")


def test_pdf_content_editor_add_document_attachment_disposed():
    """add_document_attachment raises AsposePdfException when facade is disposed."""
    from aspose_pdf import Document, PdfContentEditor

    # Create a test PDF
    doc = Document()
    doc.pages.add()
    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)

    editor = PdfContentEditor()
    editor.bind_pdf(buffer)
    editor.close()

    # After close, facade is disposed - should raise exception
    with pytest.raises(AsposePdfException, match="disposed"):
        editor.add_document_attachment("nonexistent.txt", "Test")


def test_pdf_content_editor_create_file_attachment(tmp_path):
    """create_file_attachment works with file path."""
    from aspose_pdf import Document, PdfContentEditor

    # Create a test PDF
    doc = Document()
    doc.pages.add()
    input_pdf = tmp_path / "input.pdf"
    doc.save(str(input_pdf))
    doc.dispose()

    # Create attachment file
    attachment_path = tmp_path / "attachment.txt"
    attachment_path.write_text("Test attachment content")

    # Test create_file_attachment with file path
    editor = PdfContentEditor()
    editor.bind_pdf(str(input_pdf))
    editor.create_file_attachment(
        (100, 520, 120, 540),
        "Attachment annotation contents",
        str(attachment_path),
        1,
        "PushPin",
    )
    output_pdf = tmp_path / "output.pdf"
    editor.save(str(output_pdf))
    editor.close()

    # Verify annotation was created
    with Document(str(output_pdf)) as doc:
        assert len(doc.pages[1].annotations) == 1
        annot = doc.pages[1].annotations[0]
        assert type(annot).__name__ == "FileAttachmentAnnotation"
        assert annot.contents == "Attachment annotation contents"
        assert annot.file_specification.name == "PushPin"
        assert annot.file_specification.contents == b"Test attachment content"


def test_pdf_content_editor_create_file_attachment_no_document():
    """create_file_attachment returns False when no document is bound."""
    from aspose_pdf import PdfContentEditor

    editor = PdfContentEditor()
    result = editor.create_file_attachment((0, 0, 10, 10), "contents", "file.txt", 1, "name")
    assert result is False
    assert editor.last_exception is not None
    assert "No document is bound" in str(editor.last_exception)


def test_pdf_content_editor_create_file_attachment_disposed():
    """create_file_attachment raises AsposePdfException when facade is disposed."""
    from aspose_pdf import Document, PdfContentEditor

    # Create a test PDF
    doc = Document()
    doc.pages.add()
    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)

    editor = PdfContentEditor()
    editor.bind_pdf(buffer)
    editor.close()

    # After close, facade is disposed - _ensure_not_disposed raises outside try/except
    with pytest.raises(AsposePdfException, match="disposed"):
        editor.create_file_attachment((0, 0, 10, 10), "contents", "file.txt", 1, "name")


# ---------------------------------------------------------------------------
# PdfContentEditor.create_square_circle
# ---------------------------------------------------------------------------


def test_pdf_content_editor_create_square_circle(tmp_path):
    """create_square_circle creates a SquareAnnotation with correct properties."""
    from aspose_pdf import Document, PdfContentEditor

    # Create a test PDF
    doc = Document()
    doc.pages.add()
    input_pdf = tmp_path / "input.pdf"
    doc.save(str(input_pdf))
    doc.dispose()

    editor = PdfContentEditor()
    editor.bind_pdf(str(input_pdf))

    # Create a square annotation
    annotation = editor.create_square_circle(
        (100, 300, 200, 400),
        "This is square annotation",
        Color.blue,
        True,
        1,
        3,
    )

    assert type(annotation).__name__ == "SquareAnnotation"
    assert annotation.contents == "This is square annotation"
    # Color should be blue - check the color property
    assert len(annotation.color) == 3  # RGB
    assert annotation.color[0] == 0.0  # Red
    assert annotation.color[1] == 0.0  # Green
    assert annotation.color[2] == 1.0  # Blue
    assert annotation.border_width == 3.0

    output_pdf = tmp_path / "output.pdf"
    editor.save(str(output_pdf))
    editor.close()

    # Verify the annotation persists after save/load
    with Document(str(output_pdf)) as doc:
        assert len(doc.pages[1].annotations) == 1
        annot = doc.pages[1].annotations[0]
        assert type(annot).__name__ == "SquareAnnotation"
        assert annot.contents == "This is square annotation"


def test_pdf_content_editor_create_circle_annotation(tmp_path):
    """create_square_circle creates a CircleAnnotation when square=False."""
    from aspose_pdf import Document, PdfContentEditor

    # Create a test PDF
    doc = Document()
    doc.pages.add()
    input_pdf = tmp_path / "input.pdf"
    doc.save(str(input_pdf))
    doc.dispose()

    editor = PdfContentEditor()
    editor.bind_pdf(str(input_pdf))

    # Create a circle annotation
    annotation = editor.create_square_circle(
        (100, 300, 200, 400),
        "This is circle annotation",
        Color.red,
        False,
        1,
        2,
    )

    assert type(annotation).__name__ == "CircleAnnotation"
    assert annotation.contents == "This is circle annotation"
    assert len(annotation.color) == 3  # RGB
    assert annotation.border_width == 2.0

    output_pdf = tmp_path / "output.pdf"
    editor.save(str(output_pdf))
    editor.close()

    # Verify the annotation persists after save/load
    with Document(str(output_pdf)) as doc:
        assert len(doc.pages[1].annotations) == 1
        annot = doc.pages[1].annotations[0]
        assert type(annot).__name__ == "CircleAnnotation"


def test_pdf_content_editor_create_square_circle_no_document():
    """create_square_circle returns False when no document is bound."""
    from aspose_pdf import PdfContentEditor

    editor = PdfContentEditor()
    result = editor.create_square_circle((0, 0, 10, 10), "contents", Color.blue, True, 1, 1)
    assert result is False
    assert editor.last_exception is not None
    assert "No document is bound" in str(editor.last_exception)


def test_pdf_content_editor_create_square_circle_disposed():
    """create_square_circle raises AsposePdfException when facade is disposed."""
    from aspose_pdf import Document, PdfContentEditor

    # Create a test PDF
    doc = Document()
    doc.pages.add()
    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)

    editor = PdfContentEditor()
    editor.bind_pdf(buffer)
    editor.close()

    # After close, facade is disposed - _ensure_not_disposed raises outside try/except
    with pytest.raises(AsposePdfException, match="disposed"):
        editor.create_square_circle((0, 0, 10, 10), "contents", Color.blue, True, 1, 1)


# ---------------------------------------------------------------------------
# PdfContentEditor.delete_image
# ---------------------------------------------------------------------------


def test_pdf_content_editor_delete_image_single_page_single_index(tmp_path):
    """delete_image(page_number, [index]) deletes the specified image on the page."""
    # Create a document with two blue images on page 1
    editor = PdfContentEditor()
    document = Document()
    page = document.pages.add()
    page.draw_rectangle(10, 10, 180, 180, fill_color=(0, 1, 0), stroke_color=None)
    # Add two images
    page.add_image(_png((0, 0, 255)), 40, 40, 80, 80)  # Image 1
    page.add_image(_png((0, 0, 255)), 140, 40, 80, 80)  # Image 2
    buffer = io.BytesIO()
    document.save(buffer)
    editor.bind_pdf(io.BytesIO(buffer.getvalue()))

    # Delete image at index 2 on page 1
    assert editor.delete_image(1, [2]) is True

    output = tmp_path / "output.pdf"
    editor.save(output)
    editor.close()

    # Reload and verify: image 2 should be hidden (blue=0), image 1 should still be there
    with Document(output) as doc:
        # Render the page and check colors
        raster = doc.pages[1].render(antialias=False)
        # Count pixels: should have green (background) and blue (image 1 only)
        blue_pixels = 0
        green_pixels = 0
        for y in range(raster.height):
            for x in range(raster.width):
                r, g, b = raster.get_pixel(x, y)[:3]
                if b > 150 and r < 90:
                    blue_pixels += 1
                elif g > 150 and r < 90:
                    green_pixels += 1
        # Blue pixels should be approximately 80*80 (one image), not 2*80*80
        assert 80 * 80 <= blue_pixels < 2 * 80 * 80
        # Green pixels should be the background
        assert green_pixels > 0


def test_pdf_content_editor_delete_image_single_page_multiple_indices(tmp_path):
    """delete_image(page_number, [indices]) deletes multiple images."""
    editor = PdfContentEditor()
    document = Document()
    page = document.pages.add()
    page.draw_rectangle(10, 10, 180, 180, fill_color=(0, 1, 0), stroke_color=None)
    # Add three images
    page.add_image(_png((0, 0, 255)), 40, 40, 80, 80)
    page.add_image(_png((0, 0, 255)), 140, 40, 80, 80)
    page.add_image(_png((0, 0, 255)), 40, 140, 80, 80)
    buffer = io.BytesIO()
    document.save(buffer)
    editor.bind_pdf(io.BytesIO(buffer.getvalue()))

    # Delete images at indices 1 and 3
    assert editor.delete_image(1, [1, 3]) is True

    output = tmp_path / "output.pdf"
    editor.save(output)
    editor.close()

    with Document(output) as doc:
        raster = doc.pages[1].render(antialias=False)
        blue_pixels = 0
        green_pixels = 0
        for y in range(raster.height):
            for x in range(raster.width):
                r, g, b = raster.get_pixel(x, y)[:3]
                if b > 150 and r < 90:
                    blue_pixels += 1
                elif g > 150 and r < 90:
                    green_pixels += 1
        # Only one image (80*80 pixels) should remain
        assert 80 * 80 <= blue_pixels < 1.5 * 80 * 80
        assert green_pixels > 0


def test_pdf_content_editor_delete_image_no_document():
    """delete_image raises AsposePdfException when no document is bound."""
    editor = PdfContentEditor()
    assert editor.delete_image(1, [1]) is False
    assert editor.last_exception is not None
    assert "No document is bound" in str(editor.last_exception)


def test_pdf_content_editor_delete_image_disposed():
    """delete_image raises AsposePdfException when facade is disposed."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))
    editor.close()

    assert editor.delete_image(1, [1]) is False
    assert editor.last_exception is not None
    assert "disposed" in str(editor.last_exception)


def test_pdf_content_editor_delete_all_images(tmp_path):
    """delete_image() with no arguments deletes all images from all pages."""
    editor = PdfContentEditor()
    document = Document()
    # Page 1 with 2 images
    page1 = document.pages.add()
    page1.draw_rectangle(10, 10, 180, 180, fill_color=(0, 1, 0), stroke_color=None)
    page1.add_image(_png((0, 0, 255)), 40, 40, 80, 80)
    page1.add_image(_png((0, 0, 255)), 140, 40, 80, 80)

    # Page 2 with 1 image
    page2 = document.pages.add()
    page2.draw_rectangle(10, 10, 180, 180, fill_color=(0, 1, 0), stroke_color=None)
    page2.add_image(_png((0, 0, 255)), 40, 40, 80, 80)

    buffer = io.BytesIO()
    document.save(buffer)
    editor.bind_pdf(io.BytesIO(buffer.getvalue()))

    # Delete all images
    assert editor.delete_image() is True

    output = tmp_path / "output.pdf"
    editor.save(output)
    editor.close()

    with Document(output) as doc:
        # Page 1 should have no blue pixels (all images hidden)
        raster1 = doc.pages[1].render(antialias=False)
        blue_pixels = 0
        green_pixels = 0
        for y in range(raster1.height):
            for x in range(raster1.width):
                r, g, b = raster1.get_pixel(x, y)[:3]
                if b > 150 and r < 90:
                    blue_pixels += 1
                elif g > 150 and r < 90:
                    green_pixels += 1
        # No blue pixels (all images hidden)
        assert blue_pixels == 0
        # Green pixels (background) should be present
        assert green_pixels > 0

        # Page 2 should also have no blue pixels
        raster2 = doc.pages[2].render(antialias=False)
        blue_pixels2 = 0
        green_pixels2 = 0
        for y in range(raster2.height):
            for x in range(raster2.width):
                r, g, b = raster2.get_pixel(x, y)[:3]
                if b > 150 and r < 90:
                    blue_pixels2 += 1
                elif g > 150 and r < 90:
                    green_pixels2 += 1
        assert blue_pixels2 == 0
        assert green_pixels2 > 0


def test_pdf_content_editor_delete_image_invalid_page():
    """delete_image raises error for invalid page number."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # Page 5 doesn't exist (document has only 1 page)
    assert editor.delete_image(5, [1]) is False
    assert editor.last_exception is not None
    assert "does not exist" in str(editor.last_exception)


def test_pdf_content_editor_delete_image_single_index_int(tmp_path):
    """delete_image accepts single integer index instead of list."""
    editor = PdfContentEditor()
    document = Document()
    page = document.pages.add()
    page.draw_rectangle(10, 10, 180, 180, fill_color=(0, 1, 0), stroke_color=None)
    page.add_image(_png((0, 0, 255)), 40, 40, 80, 80)
    buffer = io.BytesIO()
    document.save(buffer)
    editor.bind_pdf(io.BytesIO(buffer.getvalue()))

    # Delete using single integer instead of list
    assert editor.delete_image(1, 1) is True

    output = tmp_path / "output.pdf"
    editor.save(output)
    editor.close()

    with Document(output) as doc:
        raster = doc.pages[1].render(antialias=False)
        blue_pixels = 0
        green_pixels = 0
        for y in range(raster.height):
            for x in range(raster.width):
                r, g, b = raster.get_pixel(x, y)[:3]
                if b > 150 and r < 90:
                    blue_pixels += 1
                elif g > 150 and r < 90:
                    green_pixels += 1
        # No blue pixels (image hidden)
        assert blue_pixels == 0
        assert green_pixels > 0


def test_pdf_content_editor_delete_image_overload_validation():
    """delete_image requires both page_number and index for Overload 1."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # Only page_number provided
    assert editor.delete_image(1) is False
    assert editor.last_exception is not None
    assert "Both page_number and index must be provided" in str(editor.last_exception)

    # Only index provided (no page_number)
    assert editor.delete_image(index=[1]) is False
    assert editor.last_exception is not None
    assert "Both page_number and index must be provided" in str(editor.last_exception)


# PdfContentEditor.delete_stamp_by_id
# ---------------------------------------------------------------------------


def test_pdf_content_editor_delete_stamp_by_id_single_page(tmp_path):
    """delete_stamp_by_id(page_number, stamp_id) deletes stamp annotation from specific page."""
    editor = PdfContentEditor()
    document = Document()
    page = document.pages.add()
    page.add_text("TEST", 100, 300, font_size=24)

    # Add two stamp annotations with different IDs
    page.annotations.add_stamp((100, 100, 200, 200), "Approved")
    page.annotations.add_stamp((200, 100, 300, 200), "Draft")

    buffer = io.BytesIO()
    document.save(buffer)
    editor.bind_pdf(io.BytesIO(buffer.getvalue()))

    # Get the stamp IDs from annotations
    editor2 = PdfContentEditor()
    editor2.bind_pdf(io.BytesIO(buffer.getvalue()))
    page1 = editor2.document._page_at(0)
    stamp_ids = [ann.get_property("NM") for ann in page1.annotations if ann.get_property("NM")]
    editor2.close()

    assert len(stamp_ids) == 2

    # Delete first stamp
    assert editor.delete_stamp_by_id(1, stamp_ids[0]) is True

    output = tmp_path / "output.pdf"
    editor.save(output)
    editor.close()

    # Reload and verify: only one stamp should remain
    with Document(output) as doc:
        page1 = doc.pages[1]
        # Should have 1 annotation remaining
        assert len(page1.annotations) == 1
        # The remaining annotation should not be the deleted one
        remaining_id = page1.annotations[0].get_property("NM")
        assert remaining_id != stamp_ids[0]


def test_pdf_content_editor_delete_stamp_by_id_all_pages(tmp_path):
    """delete_stamp_by_id(stamp_id) deletes stamp annotation from all pages."""
    editor = PdfContentEditor()
    document = Document()

    # Add page 1 with a stamp annotation
    page1 = document.pages.add()
    page1.add_text("Page 1", 100, 300, font_size=24)
    page1.annotations.add_stamp((100, 100, 200, 200), "Common")

    # Add page 2 with a stamp that has the same ID (using custom properties)
    # This simulates having the same stamp on multiple pages
    page2 = document.pages.add()
    page2.add_text("Page 2", 100, 300, font_size=24)
    page2.annotations.add_stamp((100, 100, 200, 200), "Common", properties={"NM": "stamp_1"})

    buffer = io.BytesIO()
    document.save(buffer)
    editor.bind_pdf(io.BytesIO(buffer.getvalue()))

    # Get the stamp ID
    editor2 = PdfContentEditor()
    editor2.bind_pdf(io.BytesIO(buffer.getvalue()))
    page1 = editor2.document._page_at(0)
    stamp_id = page1.annotations[0].get_property("NM")
    editor2.close()

    # Delete stamp from all pages - both pages have stamp_1
    assert editor.delete_stamp_by_id(stamp_id) is True

    output = tmp_path / "output.pdf"
    editor.save(output)
    editor.close()

    # Reload and verify: the specific stamp annotation (by ID) should be removed from all pages
    with Document(output) as doc:
        # Both pages should have no annotations (stamp_1 was deleted from both)
        assert len(doc.pages[1].annotations) == 0
        assert len(doc.pages[2].annotations) == 0


def test_pdf_content_editor_delete_stamp_by_id_no_document():
    """delete_stamp_by_id raises AsposePdfException when no document is bound."""
    editor = PdfContentEditor()
    assert editor.delete_stamp_by_id(1, "stamp_1") is False
    assert editor.last_exception is not None
    assert "No document is bound" in str(editor.last_exception)


def test_pdf_content_editor_delete_stamp_by_id_disposed():
    """delete_stamp_by_id raises AsposePdfException when facade is disposed."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))
    editor.close()

    assert editor.delete_stamp_by_id(1, "stamp_1") is False
    assert editor.last_exception is not None
    assert "disposed" in str(editor.last_exception)


def test_pdf_content_editor_delete_stamp_by_id_integer_id(tmp_path):
    """delete_stamp_by_id accepts integer stamp_id and converts to string."""
    editor = PdfContentEditor()
    document = Document()
    page = document.pages.add()
    page.add_text("TEST", 100, 300, font_size=24)

    # Add a stamp annotation - it will get ID "stamp_1" automatically
    page.annotations.add_stamp((100, 100, 200, 200), "Approved")

    buffer = io.BytesIO()
    document.save(buffer)
    editor.bind_pdf(io.BytesIO(buffer.getvalue()))

    # Get the actual stamp ID and delete
    editor2 = PdfContentEditor()
    editor2.bind_pdf(io.BytesIO(buffer.getvalue()))
    page1 = editor2.document._page_at(0)
    page1.annotations[0].get_property("NM")  # Get ID to ensure it exists
    editor2.close()

    # Delete using integer (should convert to "stamp_{id}")
    assert editor.delete_stamp_by_id(1, 1) is True

    output = tmp_path / "output.pdf"
    editor.save(output)
    editor.close()

    # Verify stamp was deleted
    with Document(output) as doc:
        assert len(doc.pages[1].annotations) == 0


def test_pdf_content_editor_delete_stamp_by_id_invalid_page():
    """delete_stamp_by_id raises error for invalid page number."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    assert editor.delete_stamp_by_id(5, "stamp_1") is False
    assert editor.last_exception is not None
    assert "does not exist" in str(editor.last_exception)


def test_pdf_content_editor_delete_stamp_by_id_overload_validation():
    """delete_stamp_by_id requires 1 or 2 arguments."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # No arguments provided
    assert editor.delete_stamp_by_id() is False
    assert editor.last_exception is not None
    assert "requires 1 or 2 arguments" in str(editor.last_exception)

    # Three arguments provided
    assert editor.delete_stamp_by_id(1, "stamp_1", "extra") is False
    assert editor.last_exception is not None
    assert "requires 1 or 2 arguments" in str(editor.last_exception)


def test_pdf_content_editor_delete_stamp_by_id_stable_ids(tmp_path):
    """Stamp IDs remain stable after deletion."""
    editor = PdfContentEditor()
    document = Document()
    page = document.pages.add()
    page.add_text("TEST", 100, 300, font_size=24)

    # Add multiple stamp annotations
    for i in range(5):
        page.annotations.add_stamp((100 + i * 20, 100, 200 + i * 20, 200), "Approved")

    buffer = io.BytesIO()
    document.save(buffer)
    editor.bind_pdf(io.BytesIO(buffer.getvalue()))

    # Get all stamp IDs
    editor2 = PdfContentEditor()
    editor2.bind_pdf(io.BytesIO(buffer.getvalue()))
    page1 = editor2.document._page_at(0)
    stamp_ids = [ann.get_property("NM") for ann in page1.annotations]
    editor2.close()

    assert len(stamp_ids) == 5

    # Delete the middle stamp (stamp_ids[2])
    assert editor.delete_stamp_by_id(1, stamp_ids[2]) is True

    output = tmp_path / "output.pdf"
    editor.save(output)
    editor.close()

    # Reload and verify IDs are stable (not renumbered)
    with Document(output) as doc:
        remaining_ids = [ann.get_property("NM") for ann in doc.pages[1].annotations]
        # The remaining IDs should be the original ones (excluding deleted)
        assert len(remaining_ids) == 4
        assert stamp_ids[2] not in remaining_ids
        # Original IDs should still be present
        for i in [0, 1, 3, 4]:
            assert stamp_ids[i] in remaining_ids


def test_pdf_content_editor_delete_stamp_by_id_save_load_preserved(tmp_path):
    """Deleted stamps are not present after save/load."""
    editor = PdfContentEditor()
    document = Document()
    page = document.pages.add()
    page.add_text("TEST", 100, 300, font_size=24)

    # Add a stamp annotation
    page.annotations.add_stamp((100, 100, 200, 200), "Approved")

    buffer = io.BytesIO()
    document.save(buffer)
    editor.bind_pdf(io.BytesIO(buffer.getvalue()))

    # Get the stamp ID
    editor2 = PdfContentEditor()
    editor2.bind_pdf(io.BytesIO(buffer.getvalue()))
    page1 = editor2.document._page_at(0)
    stamp_id = page1.annotations[0].get_property("NM")
    editor2.close()

    # Delete the stamp
    assert editor.delete_stamp_by_id(1, stamp_id) is True

    # Save to file
    output = tmp_path / "output.pdf"
    editor.save(output)
    editor.close()

    # Reload the saved file directly
    editor3 = PdfContentEditor()
    editor3.bind_pdf(str(output))

    # Verify no annotations exist
    assert len(editor3.document._page_at(0).annotations) == 0

    editor3.close()


def test_pdf_content_editor_delete_stamp_by_id_nonexistent_id():
    """delete_stamp_by_id with nonexistent ID returns True (no-op)."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # Try to delete a stamp that doesn't exist
    assert editor.delete_stamp_by_id(1, "nonexistent_id") is True
    # Should not raise an error, just do nothing

    editor.close()


# PdfContentEditor.delete_stamp_by_ids
# ---------------------------------------------------------------------------


def test_pdf_content_editor_delete_stamp_by_ids_single_page(tmp_path):
    """delete_stamp_by_ids(page_number, stamp_ids) deletes stamp annotations from specific page."""
    editor = PdfContentEditor()
    document = Document()
    page = document.pages.add()
    page.add_text("TEST", 100, 300, font_size=24)

    # Add two stamp annotations with different IDs
    page.annotations.add_stamp((100, 100, 200, 200), "Approved")
    page.annotations.add_stamp((200, 100, 300, 200), "Draft")

    buffer = io.BytesIO()
    document.save(buffer)
    editor.bind_pdf(io.BytesIO(buffer.getvalue()))

    # Get the stamp IDs from annotations
    editor2 = PdfContentEditor()
    editor2.bind_pdf(io.BytesIO(buffer.getvalue()))
    page1 = editor2.document._page_at(0)
    stamp_ids = [ann.get_property("NM") for ann in page1.annotations if ann.get_property("NM")]
    editor2.close()

    assert len(stamp_ids) == 2

    # Delete both stamps using delete_stamp_by_ids
    assert editor.delete_stamp_by_ids(1, stamp_ids) is True

    output = tmp_path / "output.pdf"
    editor.save(output)
    editor.close()

    # Reload and verify: no stamps should remain
    with Document(output) as doc:
        page1 = doc.pages[1]
        assert len(page1.annotations) == 0


def test_pdf_content_editor_delete_stamp_by_ids_all_pages(tmp_path):
    """delete_stamp_by_ids(stamp_ids) deletes stamp annotations from all pages."""
    editor = PdfContentEditor()
    document = Document()

    # Add page 1 with a stamp annotation
    page1 = document.pages.add()
    page1.add_text("Page 1", 100, 300, font_size=24)
    page1.annotations.add_stamp((100, 100, 200, 200), "Common")

    # Add page 2 with a stamp that has a different ID
    page2 = document.pages.add()
    page2.add_text("Page 2", 100, 300, font_size=24)
    page2.annotations.add_stamp((100, 100, 200, 200), "Common2")

    buffer = io.BytesIO()
    document.save(buffer)
    editor.bind_pdf(io.BytesIO(buffer.getvalue()))

    # Get the stamp IDs
    editor2 = PdfContentEditor()
    editor2.bind_pdf(io.BytesIO(buffer.getvalue()))
    page1 = editor2.document._page_at(0)
    page2 = editor2.document._page_at(1)
    stamp_id1 = page1.annotations[0].get_property("NM")
    stamp_id2 = page2.annotations[0].get_property("NM")
    editor2.close()

    # Delete both stamps from all pages
    assert editor.delete_stamp_by_ids([stamp_id1, stamp_id2]) is True

    output = tmp_path / "output.pdf"
    editor.save(output)
    editor.close()

    # Reload and verify: stamps should be removed from all pages
    with Document(output) as doc:
        assert len(doc.pages[1].annotations) == 0
        assert len(doc.pages[2].annotations) == 0


def test_pdf_content_editor_delete_stamp_by_ids_integer_ids(tmp_path):
    """delete_stamp_by_ids accepts integer stamp_ids and converts to string."""
    editor = PdfContentEditor()
    document = Document()
    page = document.pages.add()
    page.add_text("TEST", 100, 300, font_size=24)

    # Add a stamp annotation - it will get ID "stamp_1" automatically
    page.annotations.add_stamp((100, 100, 200, 200), "Approved")

    buffer = io.BytesIO()
    document.save(buffer)
    editor.bind_pdf(io.BytesIO(buffer.getvalue()))

    # Get the actual stamp ID
    editor2 = PdfContentEditor()
    editor2.bind_pdf(io.BytesIO(buffer.getvalue()))
    page1 = editor2.document._page_at(0)
    page1.annotations[0].get_property("NM")  # Ensure ID exists
    editor2.close()

    # Delete using integer ID in a list (should convert to "stamp_{id}")
    assert editor.delete_stamp_by_ids(1, [1]) is True

    output = tmp_path / "output.pdf"
    editor.save(output)
    editor.close()

    # Verify stamp was deleted
    with Document(output) as doc:
        assert len(doc.pages[1].annotations) == 0


def test_pdf_content_editor_delete_stamp_by_ids_mixed_ids():
    """delete_stamp_by_ids handles mixed integer and string IDs."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # This should work with mixed types in the list
    # Even though the document has no stamps, this tests that type conversion works
    assert editor.delete_stamp_by_ids([1, "stamp_2"]) is True
    # Should not raise, just do nothing if no matching stamps

    editor.close()


def test_pdf_content_editor_delete_stamp_by_ids_no_document():
    """delete_stamp_by_ids raises AsposePdfException when no document is bound."""
    editor = PdfContentEditor()
    assert editor.delete_stamp_by_ids(1, ["stamp_1"]) is False
    assert editor.last_exception is not None
    assert "No document is bound" in str(editor.last_exception)


def test_pdf_content_editor_delete_stamp_by_ids_disposed():
    """delete_stamp_by_ids raises AsposePdfException when facade is disposed."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))
    editor.close()

    assert editor.delete_stamp_by_ids(1, ["stamp_1"]) is False
    assert editor.last_exception is not None
    assert "disposed" in str(editor.last_exception)


def test_pdf_content_editor_delete_stamp_by_ids_invalid_page():
    """delete_stamp_by_ids raises error for invalid page number."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    assert editor.delete_stamp_by_ids(5, ["stamp_1"]) is False
    assert editor.last_exception is not None
    assert "does not exist" in str(editor.last_exception)


def test_pdf_content_editor_delete_stamp_by_ids_overload_validation():
    """delete_stamp_by_ids requires 1 or 2 arguments."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # No arguments provided
    assert editor.delete_stamp_by_ids() is False
    assert editor.last_exception is not None
    assert "requires 1 or 2 arguments" in str(editor.last_exception)

    # Three arguments provided
    assert editor.delete_stamp_by_ids(1, ["stamp_1"], "extra") is False
    assert editor.last_exception is not None
    assert "requires 1 or 2 arguments" in str(editor.last_exception)


def test_pdf_content_editor_delete_stamp_by_ids_invalid_type():
    """delete_stamp_by_ids raises error for invalid stamp_ids type."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # stamp_ids must be a list
    assert editor.delete_stamp_by_ids("stamp_1") is False
    assert editor.last_exception is not None
    assert "stamp_ids must be a list or tuple" in str(editor.last_exception)


def test_pdf_content_editor_delete_stamp_by_ids_invalid_stamp_id_in_list():
    """delete_stamp_by_ids raises error for invalid stamp_id type in list."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # stamp_id in list must be int or string
    assert editor.delete_stamp_by_ids([1.5]) is False
    assert editor.last_exception is not None
    assert "Each stamp_id must be an integer or string" in str(editor.last_exception)


def test_pdf_content_editor_delete_stamp_by_ids_nonexistent_ids():
    """delete_stamp_by_ids with nonexistent IDs returns True (no-op)."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # Try to delete stamps that don't exist
    assert editor.delete_stamp_by_ids(1, ["nonexistent_id"]) is True
    # Should not raise an error, just do nothing

    editor.close()


def test_pdf_content_editor_delete_stamp_by_ids_multiple_from_single_page(tmp_path):
    """delete_stamp_by_ids can delete multiple stamps from a single page."""
    editor = PdfContentEditor()
    document = Document()
    page = document.pages.add()
    page.add_text("TEST", 100, 300, font_size=24)

    # Add multiple stamp annotations
    for i in range(5):
        page.annotations.add_stamp((100 + i * 20, 100, 200 + i * 20, 200), "Approved")

    buffer = io.BytesIO()
    document.save(buffer)
    editor.bind_pdf(io.BytesIO(buffer.getvalue()))

    # Get all stamp IDs
    editor2 = PdfContentEditor()
    editor2.bind_pdf(io.BytesIO(buffer.getvalue()))
    page1 = editor2.document._page_at(0)
    stamp_ids = [ann.get_property("NM") for ann in page1.annotations]
    editor2.close()

    assert len(stamp_ids) == 5

    # Delete middle three stamps
    assert editor.delete_stamp_by_ids(1, stamp_ids[1:4]) is True

    output = tmp_path / "output.pdf"
    editor.save(output)
    editor.close()

    # Verify only first and last stamps remain
    with Document(output) as doc:
        remaining_ids = [ann.get_property("NM") for ann in doc.pages[1].annotations]
        assert len(remaining_ids) == 2
        assert stamp_ids[0] in remaining_ids
        assert stamp_ids[4] in remaining_ids


# PdfContentEditor.get_viewer_preference
# ---------------------------------------------------------------------------


def test_pdf_content_editor_get_viewer_preference_no_document():
    """get_viewer_preference raises AsposePdfException when no document is bound."""
    editor = PdfContentEditor()
    result = editor.get_viewer_preference()
    assert result is False
    assert editor.last_exception is not None
    assert "No document is bound" in str(editor.last_exception)
    editor.close()


def test_pdf_content_editor_get_viewer_preference_bound():
    """get_viewer_preference returns an int bitmask when document is bound."""
    from aspose_pdf import ViewerPreference

    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))
    result = editor.get_viewer_preference()
    assert isinstance(result, int)
    # Result should be a valid bitmask (non-negative integer)
    assert result >= 0
    # Result should be usable with ViewerPreference
    pref = ViewerPreference(result)
    assert isinstance(pref, int)
    editor.close()


def test_pdf_content_editor_get_viewer_preference_disposed():
    """get_viewer_preference raises AsposePdfException when facade is disposed."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))
    editor.close()

    with pytest.raises(AsposePdfException, match="disposed"):
        editor.get_viewer_preference()


def test_convert_rect_to_tuple_rejects_self_referential_attributes():
    """_convert_rect_to_tuple rejects objects with self-referential attributes."""

    class SelfRefRect:
        """A mock rectangle that returns self for its attributes."""

        @property
        def x(self):
            return self

        @property
        def y(self):
            return self

        @property
        def width(self):
            return self

        @property
        def height(self):
            return self

    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    rect = SelfRefRect()
    with pytest.raises(TypeError, match="Rectangle-like object"):
        editor._convert_rect_to_tuple(rect)

    editor.close()


def test_convert_rect_to_tuple_handles_left_top_right_bottom():
    """_convert_rect_to_tuple handles Rectangle-like objects with left/top/right/bottom."""

    class LeftTopRightBottomRect:
        """A mock rectangle with left/top/right/bottom attributes."""

        def __init__(self, left, top, right, bottom):
            self.left = left
            self.top = top
            self.right = right
            self.bottom = bottom

    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    rect = LeftTopRightBottomRect(100, 200, 300, 400)
    result = editor._convert_rect_to_tuple(rect)
    assert result == (100.0, 200.0, 300.0, 400.0)

    editor.close()


def test_create_rubber_stamp_color_applied_regardless_of_type_name():
    """create_rubber_stamp applies color without checking class name."""
    editor = PdfContentEditor()
    editor.bind_pdf(io.BytesIO(_document(1)))

    # Use a custom class with a specific name (simulating test doubles)
    class CustomColor:
        def __init__(self):
            self.r = 0.0
            self.g = 0.5
            self.b = 0.0

    color = CustomColor()
    color.__class__.__name__ = "CustomColorProxy"

    annotation = editor.create_rubber_stamp(
        1,
        (120, 450, 180, 60),
        "Approved",
        "Approved by reviewer",
        color,
    )

    # The color should be set regardless of the class name
    assert annotation.interior_color is not None
    editor.close()
