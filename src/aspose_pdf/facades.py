"""Facade layer: the task-shaped classes ported Aspose.PDF code reaches for.

Each facade binds a document, does one kind of work to it, and saves it --
`PdfFileInfo` for the information dictionary and the page geometry,
`PdfFileSecurity` for passwords and permissions, `PdfBookmarkEditor` for the
outline, `PdfAnnotationEditor` for annotations, `PdfFileStamp` for stamps and
running heads, `PdfPageEditor` for rotating, resizing and reordering pages,
`PdfXmpMetadata` for the XMP packet, and `PdfConverter` for rendering pages --
beside the original `PdfExtractor` and `PdfFileEditor`.

They add no capability: every one of them is a composition of the `Document` API
documented in `supported-features.md`. What they add is the shape, and one habit
of this layer worth stating once: **page numbers here are 1-based**, as they are
in the Aspose facades (and as `PdfFileEditor.extract` already was), while
everything else in the package counts pages from zero.

An operation that writes returns ``True`` or ``False`` and records why in
:attr:`last_exception`, rather than raising -- again the layer's own habit.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from enum import IntFlag
from pathlib import Path
from typing import Any, BinaryIO, ClassVar, Self, overload

from aspose_pdf.document import Document
from aspose_pdf.exceptions import (
    PDF_OPERATION_ERRORS,
    AsposePdfException,
    PdfResourceLimitException,
    PdfValidationException,
)
from aspose_pdf.forms import FieldType
from aspose_pdf.load_limits import PdfLoadLimits
from aspose_pdf.permissions import Permissions

# Add lowercase aliases to FieldType for .NET compatibility using setattr
# This allows accessing FieldType.text, FieldType.checkbox, etc.
for _lower, _upper in [
    ("text", "TEXT"),
    ("checkbox", "CHECKBOX"),
    ("radio", "RADIO"),
    ("listbox", "LISTBOX"),
    ("combobox", "COMBOBOX"),
    ("pushbutton", "PUSHBUTTON"),
    ("signature", "SIGNATURE"),
]:
    setattr(FieldType, _lower, getattr(FieldType, _upper))



class CryptoAlgorithm:
    """Represents the type of cryptographic algorithm used in encryption/decryption.

    Values:
        RC4x40: RC4 with key length 40.
        RC4x128: RC4 with key length 128.
        AESx128: AES with key length 128.
        AESx256: AES with key length 256.
        Custom: The custom encryption algorithm.
    """

    RC4x40 = "RC4-40"
    RC4x128 = "RC4"
    AESx128 = "AES-128"
    AESx256 = "AES-256"
    Custom = "Custom"


class KeySize:
    """Defines different key sizes which can be used to encrypt PDF documents.

    Values:
        x40: 40 bit key. Such key size is used with RC4 algorithm and pro.
        x128: 128 bit key. Both RC4 and AES algorithms can use such key size.
        x256: 256 bit key. Such key size can be used only with AES.
    """

    x40 = 40
    x128 = 128
    x256 = 256
    # Uppercase aliases to match Aspose.PDF for Python via .NET API
    X40 = 40
    X128 = 128
    X256 = 256


class Algorithm:
    """Defines the encryption algorithm to be used.

    Values:
        AES: Advanced Encryption Standard.
        RC4: Rivest Cipher 4.
    """

    AES = "AES"
    RC4 = "RC4"


class DocumentPrivilege:
    """Represents the privileges for accessing a PDF file.

    There are 4 ways using this class:
    1. Using predefined privilege directly.
    2. Based on a predefined privilege and change some specific permissions.
    3. Based on a predefined privilege and change some specific Adobe Professional permissions.
    4. Build from scratch.

    Attributes:
        allow_all: All permissions allowed.
        forbid_all: All permissions forbidden except screen readers (can be enabled via allow_screen_readers).
        allow_screen_readers: Whether screen readers are allowed (for forbid_all privilege). Settable.
        allow_print: Whether printing is allowed. Settable.
        allow_degraded_printing: Whether degraded printing is allowed. Settable (same as allow_print).
        allow_copy: Whether copying or extracting content is allowed. Settable.
        allow_modify_contents: Whether modifying document contents is allowed. Settable.
    """

    def __init__(
        self, _is_allow_all: bool = False, *, permissions: Permissions | None = None
    ) -> None:
        """Initialize a DocumentPrivilege.

        Args:
            _is_allow_all: Internal flag to mark allow_all privileges.
            permissions: Optional Permissions object to wrap. If provided, the
                permission properties will reflect the actual permissions from
                a PDF document. Must be passed as a keyword argument.
        """
        self._is_allow_all: bool = _is_allow_all
        self._allow_screen_readers: bool = False
        self._permissions: Permissions | None = permissions
        self._permission_overrides: dict[str, bool] | None = None

    @classmethod
    def from_permissions(cls, permissions: Permissions) -> DocumentPrivilege:
        """Create a DocumentPrivilege from actual document permissions.

        Args:
            permissions: The Permissions object from a PDF document.

        Returns:
            A DocumentPrivilege instance wrapping the given permissions.
        """
        return cls(permissions=permissions)

    @property
    def allow_screen_readers(self) -> bool:
        """Whether screen readers are allowed for accessibility."""
        if self._permissions is not None:
            return self._permissions.can_extract_for_accessibility
        return self._allow_screen_readers

    @allow_screen_readers.setter
    def allow_screen_readers(self, value: bool) -> None:
        """Set whether screen readers are allowed."""
        if self._permissions is not None:
            raise AttributeError("Cannot set allow_screen_readers on a DocumentPrivilege with actual document permissions")
        self._allow_screen_readers = bool(value)

    def _get_permissions(self) -> Permissions:
        """Convert this privilege to a Permissions object."""
        if self._permissions is not None:
            return self._permissions

        # Start with base permissions based on _is_allow_all and _allow_screen_readers
        if self._is_allow_all:
            base = Permissions.all()
        elif self._allow_screen_readers:
            base = Permissions.denying("print", "modify", "copy", "annotate", "fill_forms", "assemble", "print_high_resolution")
        else:
            base = Permissions.none()

        # Apply any permission overrides
        if self._permission_overrides is not None:
            for perm_name, value in self._permission_overrides.items():
                if value:
                    base = base.with_(perm_name)
                else:
                    base = base.without(perm_name)

        return base

    @property
    def allow_print(self) -> bool:
        """Whether printing is allowed."""
        if self._permissions is not None:
            return self._permissions.can_print
        if self._permission_overrides is not None and "print" in self._permission_overrides:
            return self._permission_overrides["print"]
        if self._is_allow_all:
            return True
        return False

    @allow_print.setter
    def allow_print(self, value: bool) -> None:
        """Set whether printing is allowed."""
        if self._permissions is not None:
            raise AttributeError("Cannot set allow_print on a DocumentPrivilege with actual document permissions")
        if self._permission_overrides is None:
            self._permission_overrides = {}
        self._permission_overrides["print"] = bool(value)

    @property
    def allow_degraded_printing(self) -> bool:
        """Whether degraded printing is allowed."""
        if self._permissions is not None:
            return self._permissions.can_print
        if self._permission_overrides is not None and "print" in self._permission_overrides:
            return self._permission_overrides["print"]
        if self._is_allow_all:
            return True
        return False

    @allow_degraded_printing.setter
    def allow_degraded_printing(self, value: bool) -> None:
        """Set whether degraded printing is allowed."""
        if self._permissions is not None:
            raise AttributeError("Cannot set allow_degraded_printing on a DocumentPrivilege with actual document permissions")
        if self._permission_overrides is None:
            self._permission_overrides = {}
        self._permission_overrides["print"] = bool(value)

    @property
    def allow_copy(self) -> bool:
        """Whether copying or extracting content is allowed."""
        if self._permissions is not None:
            return self._permissions.can_copy
        if self._permission_overrides is not None and "copy" in self._permission_overrides:
            return self._permission_overrides["copy"]
        if self._is_allow_all:
            return True
        return False

    @allow_copy.setter
    def allow_copy(self, value: bool) -> None:
        """Set whether copying or extracting content is allowed."""
        if self._permissions is not None:
            raise AttributeError("Cannot set allow_copy on a DocumentPrivilege with actual document permissions")
        if self._permission_overrides is None:
            self._permission_overrides = {}
        self._permission_overrides["copy"] = bool(value)

    @property
    def allow_modify_contents(self) -> bool:
        """Whether modifying document contents is allowed."""
        if self._permissions is not None:
            return self._permissions.can_modify
        if self._permission_overrides is not None and "modify" in self._permission_overrides:
            return self._permission_overrides["modify"]
        if self._is_allow_all:
            return True
        return False

    @allow_modify_contents.setter
    def allow_modify_contents(self, value: bool) -> None:
        """Set whether modifying document contents is allowed."""
        if self._permissions is not None:
            raise AttributeError("Cannot set allow_modify_contents on a DocumentPrivilege with actual document permissions")
        if self._permission_overrides is None:
            self._permission_overrides = {}
        self._permission_overrides["modify"] = bool(value)

    @property
    def allow_modify_annotations(self) -> bool:
        """Whether modifying annotations is allowed."""
        if self._permissions is not None:
            return self._permissions.can_annotate
        if self._permission_overrides is not None and "annotate" in self._permission_overrides:
            return self._permission_overrides["annotate"]
        if self._is_allow_all:
            return True
        return False

    @property
    def allow_fill_in(self) -> bool:
        """Whether filling in form fields is allowed."""
        if self._permissions is not None:
            return self._permissions.can_fill_forms
        if self._permission_overrides is not None and "fill_forms" in self._permission_overrides:
            return self._permission_overrides["fill_forms"]
        if self._is_allow_all:
            return True
        return False

    @property
    def allow_assembly(self) -> bool:
        """Whether document assembly is allowed."""
        if self._permissions is not None:
            return self._permissions.can_assemble
        if self._permission_overrides is not None and "assemble" in self._permission_overrides:
            return self._permission_overrides["assemble"]
        if self._is_allow_all:
            return True
        return False

    @property
    def degraded_printing(self) -> bool:
        """Alias for allow_degraded_printing."""
        return self.allow_degraded_printing

    @degraded_printing.setter
    def degraded_printing(self, value: bool) -> None:
        """Alias for allow_degraded_printing."""
        self.allow_degraded_printing = value

    @property
    def print(self) -> bool:
        """Alias for allow_print."""
        return self.allow_print

    @print.setter
    def print(self, value: bool) -> None:
        """Alias for allow_print."""
        self.allow_print = value

    @property
    def copy(self) -> bool:
        """Alias for allow_copy."""
        return self.allow_copy

    @copy.setter
    def copy(self, value: bool) -> None:
        """Alias for allow_copy."""
        self.allow_copy = value

    @property
    def modify_contents(self) -> bool:
        """Alias for allow_modify_contents."""
        return self.allow_modify_contents

    @modify_contents.setter
    def modify_contents(self, value: bool) -> None:
        """Alias for allow_modify_contents."""
        self.allow_modify_contents = value

    @classmethod
    def _allow_all_privilege(cls) -> DocumentPrivilege:
        """Create a DocumentPrivilege with all permissions allowed."""
        instance = cls(_is_allow_all=True)
        return instance

    @classmethod
    def _forbid_all_privilege(cls) -> DocumentPrivilege:
        """Create a DocumentPrivilege with all permissions forbidden."""
        return cls()


#: All permissions allowed.
DocumentPrivilege.allow_all = DocumentPrivilege._allow_all_privilege()

#: All permissions forbidden (except screen readers can be enabled).
DocumentPrivilege.forbid_all = DocumentPrivilege._forbid_all_privilege()

logger = logging.getLogger(__name__)


class _BoundFacade:
    """What every bound facade does the same way: bind, operate, save, dispose.

    A facade holds an open :class:`~aspose_pdf.document.Document`; the operations
    on it are the ones that document already offers. Nothing is written until
    :meth:`save`, so a facade can be bound, asked questions and thrown away
    without touching the file.
    """

    #: What a failed operation is logged as; a subclass needs no more than this.
    _what = "facade"

    def __init__(self) -> None:
        self._disposed: bool = False
        self._document: Any = None
        self._borrowed: bool = False
        self._password: str | None = None
        self._last_exception: BaseException | None = None

    # -- lifecycle ---------------------------------------------------------

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        """Close the facade and the document it holds."""
        self.dispose()

    def dispose(self) -> None:
        """Mark the facade disposed and release the document it bound."""
        if self._disposed:
            return
        self._disposed = True
        document, self._document = self._document, None
        borrowed, self._borrowed = self._borrowed, False
        self._last_exception = None
        # A document the caller handed over open stays open: the facade worked on
        # it in place and closing it would take it from under them.
        if document is not None and not borrowed:
            try:
                document.dispose()
            except PDF_OPERATION_ERRORS as exc:
                logger.warning(
                    "%s: dispose failed for the bound document: %s", self._what, exc
                )

    def _ensure_not_disposed(self) -> None:
        if self._disposed:
            raise AsposePdfException("Object has been disposed")

    # -- failures ----------------------------------------------------------

    @property
    def last_exception(self) -> BaseException | None:
        """Exception from the last failed operation, or ``None`` if none."""
        return self._last_exception

    def _operation_start(self) -> None:
        self._last_exception = None

    def _operation_fail(self, exc: BaseException) -> bool:
        logger.warning(
            "%s operation failed (%s): %s", self._what, type(exc).__name__, exc
        )
        self._last_exception = exc
        return False

    # -- binding -----------------------------------------------------------

    @property
    def password(self) -> str | None:
        """Password used when binding an encrypted document."""
        return self._password

    @password.setter
    def password(self, value: str | None) -> None:
        self._password = value

    def bind_pdf(
        self,
        source: Any,
        password: str | None = None,
        *,
        limits: PdfLoadLimits | None = None,
    ) -> Self:
        """Open *source* -- a path, bytes, a stream, or an open ``Document``.

        An open document is **borrowed**, not copied: the facade works on it in
        place and does not dispose of it. Anything else is opened here and closed
        when the facade is.

        Returns
        -------
        Self
            The facade instance, for method chaining.
        """
        self._ensure_not_disposed()
        from aspose_pdf.document import Document

        self.dispose_bound()
        if isinstance(source, Document):
            self._document = source
            self._borrowed = True
            return self
        pwd = self._password if password is None else password
        self._document = Document(source, password=pwd, limits=limits)
        self._borrowed = False
        return self

    def dispose_bound(self) -> None:
        """Release the document currently bound, if this facade opened it."""
        document, self._document = self._document, None
        borrowed, self._borrowed = self._borrowed, False
        if document is not None and not borrowed:
            try:
                document.dispose()
            except PDF_OPERATION_ERRORS as exc:
                logger.warning("%s: dispose failed while rebinding: %s", self._what, exc)

    @property
    def document(self) -> Any:
        """The bound document, for anything the facade does not wrap itself."""
        self._ensure_not_disposed()
        if self._document is None:
            raise AsposePdfException("No document is bound; call bind_pdf first")
        return self._document

    @property
    def is_bound(self) -> bool:
        """Whether a document is bound."""
        return not self._disposed and self._document is not None

    def save(self, destination: Any = None) -> bool:
        """Write the bound document to *destination*; ``True`` on success."""
        self._ensure_not_disposed()
        self._operation_start()
        try:
            self.document.save(destination)
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)

    # -- page numbers ------------------------------------------------------

    def _page_index(self, page_number: int) -> int:
        """A 1-based page number as the 0-based index everything else uses."""
        count = len(self.document.pages)
        try:
            number = int(page_number)
        except (TypeError, ValueError):
            raise AsposePdfException("A page number must be a whole number") from None
        if number < 1 or number > count:
            raise AsposePdfException(
                f"Page number {number} is outside this document's {count} pages"
            )
        return number - 1

    def _page_indices(self, page_numbers: Any) -> list[int]:
        """The 0-based indices *page_numbers* names, or every page for ``None``."""
        if page_numbers is None:
            return list(range(len(self.document.pages)))
        if isinstance(page_numbers, int) and not isinstance(page_numbers, bool):
            page_numbers = [page_numbers]
        return [self._page_index(number) for number in page_numbers]


class FormattedText:
    """Represents formatted text with text content.

    This class provides compatibility with Aspose.PDF for Python via .NET.
    It stores text content for use with PdfFileStamp.add_header and
    PdfFileStamp.add_footer.

    Constructor:
        FormattedText(text): Creates a FormattedText object with the specified text.

    The text argument is the only one supported. Other constructor overloads
    declared by Aspose.PDF for Python via .NET are not implemented and raise
    TypeError when called.
    """

    def __init__(self, text: str) -> None:
        """Initialize a FormattedText object with the specified text.

        Args:
            text: The text content to format. Must be a string.

        Raises:
            TypeError: If text is not a string or if additional arguments are provided.
        """
        if not isinstance(text, str):
            raise TypeError(
                "text argument must be a string, got "
                f"{type(text).__name__}"
            )
        self._text: str = text


class PdfExtractor:
    """Simple PDF text and image extractor.

    The extractor stores extracted page texts in `_page_texts` and tracks the
    position of the next unread page with `_current_index`.
    """

    def __init__(self) -> None:
        self._page_texts: list[str] = []
        self._current_index: int = 0
        self._disposed: bool = False
        self._attachments: dict = {}
        self._images: list[Any] = []
        self._image_index: int = 0
        self._bound_pdf = None
        self._password: str | None = None

    def close(self) -> None:
        """Close the extractor and release resources."""
        self.dispose()

    def __enter__(self) -> PdfExtractor:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def dispose(self) -> None:
        """Mark the extractor as disposed."""
        if self._disposed:
            return
        self._disposed = True
        self._page_texts.clear()
        self._attachments.clear()
        self._images.clear()
        if self._bound_pdf:
            if hasattr(self._bound_pdf, "dispose"):
                self._bound_pdf.dispose()
        self._bound_pdf = None

    def _ensure_not_disposed(self) -> None:
        if self._disposed:
            raise AsposePdfException("Object has been disposed")

    @property
    def password(self) -> str | None:
        """Optional owner/user password used when binding encrypted PDFs (maps .NET ``Password``)."""
        return self._password

    @password.setter
    def password(self, value: str | None) -> None:
        self._password = value

    def bind_pdf(
        self,
        source: str | Path | bytes | Document,
        password: str | None = None,
        *,
        limits: PdfLoadLimits | None = None,
    ) -> None:
        """Bind to a PDF source for extraction.

        For encrypted documents, pass ``password`` or set :attr:`PdfExtractor.password` first.
        An explicit ``password`` argument overrides the property for this call only.
        Use ``limits`` to constrain loading and subsequent text extraction.

        Parameters
        ----------
        source : str, Path, bytes, or Document
            PDF source: a file path, raw bytes, or an open ``Document`` instance.
            When a ``Document`` is passed, it is converted to bytes internally.
        """
        self._ensure_not_disposed()
        from aspose_pdf.engine.simple_pdf import SimplePdf

        pwd = self._password if password is None else password
        load_kwargs = {} if limits is None else {"limits": limits}
        if isinstance(source, (str, Path)):
            self._bound_pdf = SimplePdf.from_file(source, pwd, **load_kwargs)
        elif isinstance(source, Document):
            # If the document is encrypted and no password is stored, use the provided password
            # to unlock it before converting to bytes
            if source._engine_pdf and source._engine_pdf.encrypted and not source._password and pwd:
                source._engine_pdf.unlock(pwd)
                source._password = pwd
            self._bound_pdf = SimplePdf.from_bytes(source.to_bytes(), pwd, **load_kwargs)
        else:
            self._bound_pdf = SimplePdf.from_bytes(source, pwd, **load_kwargs)

    def extract_text(
        self,
        *,
        page_numbers: int | Iterable[int] | None = None,
        clip: Sequence[float] | None = None,
        skip_artifacts: bool = False,
        exclude_regions: Iterable[Sequence[float]] | None = None,
    ) -> None:
        """Extract text from all or selected pages of the bound document.

        Each page is read through the engine's own extractor, which is where
        page content is decoded on demand and a page that cannot be parsed
        is recovered from. Repeating the parse here instead meant a document
        whose content is loaded lazily extracted nothing at all, and a page
        with a damaged content stream lost text the engine reads.
        ``clip=(x0, y0, x1, y1)`` selects overlapping glyph bounds in unrotated
        PDF coordinates on each selected page, as :meth:`Document.extract_text`
        does. ``page_numbers`` uses one-based numbering: one integer or an
        iterable, preserving order and repeats. ``None`` selects all pages and
        ``[]`` selects none. The page-text cursor follows that selection.
        Results and cursor are replaced only after validation and extraction
        succeed; a failed call leaves the previous results/cursor intact.
        ``skip_artifacts=True`` excludes explicitly marked ``/Artifact`` text,
        including nested blocks and invoked forms, as on ``Document``.
        ``exclude_regions`` removes overlapping glyphs from each selected page,
        using the same PDF-coordinate rectangles as ``Document.extract_text``.
        """
        from aspose_pdf.engine.text_selection import (
            page_indexes,
            validate_skip_artifacts,
        )

        self._ensure_not_disposed()
        skip_artifacts = validate_skip_artifacts(skip_artifacts)
        from aspose_pdf.engine.text_region import validate_exclude_regions

        exclusions = validate_exclude_regions(
            exclude_regions,
            limits=None if self._bound_pdf is None else self._bound_pdf._load_limits,
        )
        if isinstance(page_numbers, int) and not isinstance(page_numbers, bool):
            page_numbers = (page_numbers,)
        indexes = page_indexes(
            page_numbers,
            0 if self._bound_pdf is None else len(self._bound_pdf.pages),
            one_based=True,
            limits=None if self._bound_pdf is None else self._bound_pdf._load_limits,
        )
        if clip is not None:
            from aspose_pdf.engine.text_region import validate_clip

            clip = validate_clip(clip)
        if self._bound_pdf is None:
            texts = []
        else:
            texts = [
                self._bound_pdf.extract_page_text(
                    index, clip=clip, skip_artifacts=skip_artifacts,
                    exclude_regions=exclusions,
                )
                for index in (
                    range(len(self._bound_pdf.pages)) if indexes is None else indexes
                )
            ]
        self._page_texts = texts
        self._current_index = 0

    def get_text(self) -> str:
        """Return all extracted text concatenated."""
        self._ensure_not_disposed()
        return "\n".join(self._page_texts)

    def get_next_page_text(self) -> str:
        """Return text for the next page, advancing cursor."""
        self._ensure_not_disposed()
        if self._current_index >= len(self._page_texts):
            raise StopIteration("No more page text")
        text = self._page_texts[self._current_index]
        self._current_index += 1
        return text

    def has_next_page_text(self) -> bool:
        """Return True if there is another page's text available."""
        self._ensure_not_disposed()
        return self._current_index < len(self._page_texts)

    def extract_image(self) -> None:
        """Collect the bound document's images, each as a real image file.

        What :meth:`get_next_image` hands back used to be the decoded samples
        -- the pixels, without the header that says how wide they are or what
        they mean -- so writing them to a ``.png`` produced a file nothing
        opens. Each image is now reconstructed the way ``save_image`` writes
        it (PNG for raster codecs, the original JPEG/JPX payload where the
        file holds one).
        """
        self._ensure_not_disposed()
        self._images.clear()
        self._image_index = 0
        if self._bound_pdf is None:
            return
        images = getattr(self._bound_pdf, "images", {})
        to_file = getattr(self._bound_pdf, "image_file", None)
        for name, data in images.items():
            if to_file is None:
                self._images.append((name, data, ""))
                continue
            try:
                file_bytes, produced = to_file(name)
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                file_bytes, produced = data, ""
            self._images.append((name, file_bytes, produced))

    def has_next_image(self) -> bool:
        """Return True if there is another image available."""
        self._ensure_not_disposed()
        return self._image_index < len(self._images)

    def get_next_image(self, destination: Any = None) -> Any:
        """The next image as an image file, advancing the cursor.

        Returns its bytes, or ``None`` once they are all read. With
        *destination* -- a path or a writable binary stream -- the file is
        written there too; a path's suffix is corrected to the format actually
        produced, and the path written is returned.
        """
        self._ensure_not_disposed()
        if self._image_index >= len(self._images):
            return None
        _name, file_bytes, produced = self._images[self._image_index]
        self._image_index += 1
        if destination is None:
            return file_bytes
        if hasattr(destination, "write"):
            destination.write(file_bytes)
            return file_bytes
        from aspose_pdf.engine.file_output import write_file_atomically
        from aspose_pdf.engine.image_export import resolve_output_path

        out_path = resolve_output_path(destination, produced)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        write_file_atomically(out_path, file_bytes)
        return out_path

    def get_next_image_name(self) -> str | None:
        """The name of the image :meth:`get_next_image` will hand back next."""
        self._ensure_not_disposed()
        if self._image_index >= len(self._images):
            return None
        return self._images[self._image_index][0]

    def extract_attachment(self) -> None:
        """Extract attachments from bound PDF."""
        self._ensure_not_disposed()
        self._attachments.clear()
        if self._bound_pdf is None:
            return
        attachments = getattr(self._bound_pdf, "attachments", {})
        self._attachments.update(attachments)

    def get_attachment(self, name: str) -> Any:
        """Return attached file by name."""
        self._ensure_not_disposed()
        if name not in self._attachments:
            raise AsposePdfException(f"Attachment '{name}' not found")
        return self._attachments[name]

    def get_attach_names(self) -> list[str]:
        """Return list of attachment names."""
        self._ensure_not_disposed()
        return list(self._attachments.keys())


class PdfFileEditor:
    """Facade for PDF file editing operations."""

    def __init__(self) -> None:
        self._disposed: bool = False
        self._pages: list[Any] = []
        self._last_exception: BaseException | None = None

    @property
    def last_exception(self) -> BaseException | None:
        """Exception from the last failed operation, or ``None`` if none."""
        return self._last_exception

    def _operation_start(self) -> None:
        self._last_exception = None

    def _operation_fail(self, exc: BaseException) -> bool:
        # Surface boolean API failures in default logs (WARNING+).
        logger.warning(
            "PdfFileEditor operation failed (%s): %s",
            type(exc).__name__,
            exc,
        )
        self._last_exception = exc
        return False

    def close(self) -> None:
        """Close the editor and release resources."""
        self.dispose()

    def __enter__(self) -> PdfFileEditor:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def dispose(self) -> None:
        """Mark the editor as disposed."""
        if self._disposed:
            return
        self._disposed = True
        self._pages.clear()
        self._last_exception = None

    def _ensure_not_disposed(self) -> None:
        if self._disposed:
            raise AsposePdfException("Object has been disposed")

    @overload
    def concatenate(self, src: str, dest: str) -> bool: ...
    @overload
    def concatenate(self, src: Path, dest: Path) -> bool: ...
    @overload
    def concatenate(
        self, first: str, second: str, output: str
    ) -> bool: ...
    @overload
    def concatenate(
        self, first: str, second: str, blank_page_file: str, output: str
    ) -> bool: ...
    @overload
    def concatenate(self, inputs: list[str], output: str) -> bool: ...
    @overload
    def concatenate(
        self, first: BinaryIO, second: BinaryIO, output: BinaryIO
    ) -> bool: ...
    @overload
    def concatenate(
        self,
        first: BinaryIO,
        second: BinaryIO,
        blank_page_stream: BinaryIO,
        output: BinaryIO,
    ) -> bool: ...
    @overload
    def concatenate(self, inputs: list[BinaryIO], output: BinaryIO) -> bool: ...
    def concatenate(
        self,
        *args: Any,
        inputs: list[str | Path | BinaryIO] | None = None,
        output: str | Path | BinaryIO | None = None,
    ) -> bool:
        """Concatenate PDF files or streams.

        This method has several overloads matching Aspose.PDF for Python via .NET:

        **File-based overloads:**
        - ``concatenate(src, dest)`` - Copy a single file to destination.
        - ``concatenate(first_input_file, sec_input_file, output_file)`` -
          Concatenate two files into one.
        - ``concatenate(first_input_file, sec_input_file, blank_page_file, output_file)`` -
          Concatenate two files with a blank page from a third file.
        - ``concatenate(input_files, output_file)`` - Concatenate a list of files.

        **Stream-based overloads:**
        - ``concatenate(input_stream, output_stream)`` - Copy a single stream to output.
        - ``concatenate(first_input_stream, sec_input_stream, output_stream)`` -
          Concatenate two streams into one.
        - ``concatenate(first_input_stream, sec_input_stream, blank_page_stream, output_stream)`` -
          Concatenate two streams with a blank page from a third stream.
        - ``concatenate(input_streams, output_stream)`` - Concatenate a list of streams.

        Args:
            *args: Variable arguments depending on the overload used.
                   File paths can be strings or pathlib.Path objects.
            inputs: List of input file paths or streams (keyword-only).
                    For file-based operations: list of ``str`` or ``pathlib.Path``.
                    For stream-based operations: list of ``BinaryIO``.
                    Used with ``output`` to specify inputs and output by name.
            output: Output file path or stream (keyword-only).
                    For file-based operations: ``str`` or ``pathlib.Path``.
                    For stream-based operations: ``BinaryIO``.
                    Used with ``inputs`` to specify inputs and output by name.

        Returns:
            True on success, False on failure (and :attr:`last_exception` says why).

        Examples
        --------
        Copy a single file::

            pdf_editor.concatenate("source.pdf", "output.pdf")

        Concatenate two files::

            pdf_editor.concatenate("file1.pdf", "file2.pdf", "output.pdf")

        Concatenate files with a blank page::

            pdf_editor.concatenate("file1.pdf", "file2.pdf", "blank.pdf", "output.pdf")

        Concatenate a list of files::

            pdf_editor.concatenate(["a.pdf", "b.pdf", "c.pdf"], "output.pdf")

        Using keyword arguments::

            pdf_editor.concatenate(inputs=["a.pdf", "b.pdf"], output="output.pdf")
        """
        try:
            self._ensure_not_disposed()
            self._operation_start()

            # Handle keyword arguments: inputs and output
            if inputs is not None or output is not None:
                # When keyword arguments are provided, verify no positional args are also given
                if args:
                    raise TypeError(
                        "concatenate() cannot mix positional and keyword arguments. "
                        "Use either positional arguments or keyword arguments (inputs=..., output=...), "
                        "not both."
                    )
                if inputs is not None and output is not None:
                    if len(inputs) == 0:
                        raise ValueError("inputs list cannot be empty")
                    args = (inputs, output)
                elif inputs is not None:
                    raise TypeError(
                        "concatenate() requires both 'inputs' and 'output' "
                        "to be provided as keyword arguments"
                    )
                else:
                    raise TypeError(
                        "concatenate() requires both 'inputs' and 'output' "
                        "to be provided as keyword arguments"
                    )

            # Detect overload based on argument count and types
            arg_count = len(args)

            # Helper to check if arg is a file path (str or Path)
            def _is_path(arg: Any) -> bool:
                return isinstance(arg, (str, Path))

            # 3-arg file: str|Path, str|Path, str|Path
            if (
                arg_count == 3
                and _is_path(args[0])
                and _is_path(args[1])
                and _is_path(args[2])
            ):
                return self._concatenate_files_two(
                    str(args[0]), str(args[1]), str(args[2])
                )

            # 4-arg file: str|Path, str|Path, str|Path, str|Path
            if (
                arg_count == 4
                and _is_path(args[0])
                and _is_path(args[1])
                and _is_path(args[2])
                and _is_path(args[3])
            ):
                return self._concatenate_files_two_with_blank(
                    str(args[0]), str(args[1]), str(args[2]), str(args[3])
                )

            # 2-arg file: str|Path, str|Path (single source to dest)
            if (
                arg_count == 2
                and _is_path(args[0])
                and _is_path(args[1])
            ):
                return self._concatenate_files_list([str(args[0])], str(args[1]))

            # 2-arg file: list[str|Path], str|Path
            if (
                arg_count == 2
                and isinstance(args[0], list)
                and _is_path(args[1])
                and all(_is_path(item) for item in args[0])
            ):
                return self._concatenate_files_list(
                    [str(item) for item in args[0]], str(args[1])
                )

            # 3-arg stream: BinaryIO, BinaryIO, BinaryIO (last is writable)
            if (
                arg_count == 3
                and hasattr(args[0], "read")
                and hasattr(args[1], "read")
                and hasattr(args[2], "write")
            ):
                return self._concatenate_streams_two(args[0], args[1], args[2])

            # 4-arg stream: BinaryIO, BinaryIO, BinaryIO, BinaryIO (last is writable)
            if (
                arg_count == 4
                and hasattr(args[0], "read")
                and hasattr(args[1], "read")
                and hasattr(args[2], "read")
                and hasattr(args[3], "write")
            ):
                return self._concatenate_streams_two_with_blank(
                    args[0], args[1], args[2], args[3]
                )

            # 2-arg stream: BinaryIO, BinaryIO (single stream to stream)
            if (
                arg_count == 2
                and hasattr(args[0], "read")
                and hasattr(args[1], "write")
            ):
                return self._concatenate_streams_list([args[0]], args[1])

            # 2-arg stream: list[BinaryIO], BinaryIO (last is writable)
            if (
                arg_count == 2
                and isinstance(args[0], list)
                and hasattr(args[1], "write")
                and all(hasattr(item, "read") for item in args[0])
            ):
                return self._concatenate_streams_list(args[0], args[1])

            # Unknown signature
            raise TypeError(
                "concatenate() received an unsupported signature. Valid overloads: "
                "concatenate(src, dest), "
                "concatenate(first, second, output), "
                "concatenate(first, second, blank, output), "
                "concatenate([inputs...], output) for files; "
                "concatenate(stream_in, stream_out), "
                "concatenate(first, second, output), "
                "concatenate(first, second, blank, output), "
                "concatenate([streams...], output) for streams."
            )

        except PDF_OPERATION_ERRORS as exc:
            # Let "unknown signature" and keyword-argument TypeErrors propagate; catch others
            if isinstance(exc, (TypeError, ValueError)):
                msg = str(exc)
                if "concatenate() received an unsupported signature" in msg or "requires both 'inputs' and 'output'" in msg or "cannot mix positional and keyword arguments" in msg or "inputs list cannot be empty" in msg:
                    raise
            return self._operation_fail(exc)
        except TypeError:
            raise

    def _concatenate_files_two(self, first: str, second: str, output: str) -> bool:
        """Concatenate two files (3-arg file overload)."""
        from aspose_pdf.engine.simple_pdf import SimplePdf

        docs: list[Any] = []
        result: Any = None
        try:
            docs.append(SimplePdf.from_file(first))
            docs.append(SimplePdf.from_file(second))

            result = SimplePdf.merge(*docs)
            result.save(output)
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        finally:
            for d in docs:
                try:
                    d.dispose()
                except PDF_OPERATION_ERRORS as exc:
                    logger.warning(
                        "PdfFileEditor: dispose failed during concatenate cleanup: %s",
                        exc,
                    )
            if result is not None:
                try:
                    result.dispose()
                except PDF_OPERATION_ERRORS as exc:
                    logger.warning(
                        "PdfFileEditor: dispose failed for merged result: %s",
                        exc,
                    )

    def _concatenate_files_two_with_blank(
        self, first: str, second: str, blank_page_file: str, output: str
    ) -> bool:
        """Concatenate two files with a blank page from a third file (4-arg file overload)."""
        from aspose_pdf import Document

        # Load the blank page file and add its first page to the result
        with Document(first) as doc1:
            with Document(second) as doc2:
                # Combine documents first
                combined = Document.concatenate([doc1, doc2])

                # Add blank page from third file (use its first page as blank)
                with Document(blank_page_file) as blank_doc:
                    # Add only the first page from blank_doc to combined, if it has any pages
                    if blank_doc.page_count > 0:
                        combined.append_pages(blank_doc, [1])

                combined.save(output)
        return True

    def _concatenate_files_list(self, inputs: list[str], output: str) -> bool:
        """Concatenate a list of files (2-arg list overload)."""
        self._ensure_not_disposed()
        self._operation_start()
        docs: list[Any] = []
        result: Any = None
        try:
            from aspose_pdf.engine.simple_pdf import SimplePdf

            for inp in inputs:
                docs.append(SimplePdf.from_file(inp))

            result = SimplePdf.merge(*docs)
            result.save(output)
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        finally:
            for d in docs:
                try:
                    d.dispose()
                except PDF_OPERATION_ERRORS as exc:
                    logger.warning(
                        "PdfFileEditor: dispose failed during concatenate cleanup: %s",
                        exc,
                    )
            if result is not None:
                try:
                    result.dispose()
                except PDF_OPERATION_ERRORS as exc:
                    logger.warning(
                        "PdfFileEditor: dispose failed for merged result: %s",
                        exc,
                    )

    def _concatenate_streams_two(
        self, first: BinaryIO, second: BinaryIO, output: BinaryIO
    ) -> bool:
        """Concatenate two streams (3-arg stream overload)."""
        from aspose_pdf import Document

        first_bytes = first.read()
        first.seek(0)
        second_bytes = second.read()
        second.seek(0)

        with Document(first_bytes) as doc1:
            with Document(second_bytes) as doc2:
                combined = Document.concatenate([doc1, doc2])
                combined.save(output)
        return True

    def _concatenate_streams_two_with_blank(
        self,
        first: BinaryIO,
        second: BinaryIO,
        blank_page_stream: BinaryIO,
        output: BinaryIO,
    ) -> bool:
        """Concatenate two streams with a blank page from a third stream (4-arg stream overload)."""
        from aspose_pdf import Document

        first_bytes = first.read()
        first.seek(0)
        second_bytes = second.read()
        second.seek(0)
        blank_bytes = blank_page_stream.read()
        blank_page_stream.seek(0)

        with Document(first_bytes) as doc1:
            with Document(second_bytes) as doc2:
                combined = Document.concatenate([doc1, doc2])

                with Document(blank_bytes) as blank_doc:
                    # Add only the first page from blank_doc to combined, if it has any pages
                    if blank_doc.page_count > 0:
                        combined.append_pages(blank_doc, [1])

                combined.save(output)
        return True

    def _concatenate_streams_list(
        self, inputs: list[BinaryIO], output: BinaryIO
    ) -> bool:
        """Concatenate a list of streams (2-arg stream overload)."""
        from aspose_pdf import Document

        input_docs: list[Any] = []
        try:
            for inp in inputs:
                inp_bytes = inp.read()
                inp.seek(0)
                input_docs.append(Document(inp_bytes))

            combined = Document.concatenate(input_docs)
            combined.save(output)
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        finally:
            for d in input_docs:
                try:
                    d.dispose()
                except PDF_OPERATION_ERRORS as exc:
                    logger.warning(
                        "PdfFileEditor: dispose failed during concatenate cleanup: %s",
                        exc,
                    )

    def try_concatenate(self, *args: Any, **kwargs: Any) -> bool:
        """Attempt to concatenate PDF files into one.

        This is an alias for :meth:`concatenate` for compatibility with Aspose.PDF for .NET.

        This method has several overloads:

        **File-based overloads:**
        - ``try_concatenate(src, dest)`` - Copy a single file to destination.
        - ``try_concatenate(first, second, output)`` - Concatenate two files into one.
        - ``try_concatenate(first, second, blank_page_file, output)`` - Concatenate two files with a blank page.
        - ``try_concatenate([inputs...], output)`` - Concatenate a list of files.

        **Stream-based overloads:**
        - ``try_concatenate(input_stream, output_stream)`` - Copy a single stream to output.
        - ``try_concatenate(first, second, output)`` - Concatenate two streams into one.
        - ``try_concatenate(first, second, blank_page_stream, output)`` - Concatenate two streams with a blank page.
        - ``try_concatenate([streams...], output)`` - Concatenate a list of streams.

        Args:
            *args: Variable arguments depending on the overload used.
                   File paths can be strings or pathlib.Path objects.
            **kwargs: Keyword arguments for some forms (e.g., ``inputs`` and ``output``).

        Returns:
            True on success, False on failure (and :attr:`last_exception` says why).

        Examples
        --------
        Copy a single file::

            pdf_editor.try_concatenate("source.pdf", "output.pdf")

        Concatenate two files::

            pdf_editor.try_concatenate("file1.pdf", "file2.pdf", "output.pdf")

        Concatenate a list of files::

            pdf_editor.try_concatenate(["a.pdf", "b.pdf", "c.pdf"], "output.pdf")
        """
        try:
            self._ensure_not_disposed()
            self._operation_start()

            # Helper to check if arg is a file path (str or Path)
            def _is_path(arg: Any) -> bool:
                return isinstance(arg, (str, Path))

            # Detect overload based on argument count and types
            arg_count = len(args)

            # 2-arg file: list[str|Path], str|Path
            if (
                arg_count == 2
                and isinstance(args[0], list)
                and _is_path(args[1])
                and all(_is_path(item) for item in args[0])
            ):
                return self._concatenate_files_list(
                    [str(item) for item in args[0]], str(args[1])
                )

            # 2-arg stream: list[BinaryIO], BinaryIO
            if (
                arg_count == 2
                and isinstance(args[0], list)
                and hasattr(args[1], "write")
                and all(hasattr(item, "read") for item in args[0])
            ):
                return self._concatenate_streams_list(args[0], args[1])

            # Delegates to concatenate() for all other signatures
            return self.concatenate(*args, **kwargs)

        except TypeError as exc:
            # Let "unknown signature" TypeErrors propagate
            msg = str(exc)
            if (
                "concatenate() received an unsupported signature" in msg
                or "requires both 'inputs' and 'output'" in msg
                or "cannot mix positional and keyword arguments" in msg
                or "inputs list cannot be empty" in msg
            ):
                raise
            return self._operation_fail(exc)
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)

    def make_n_up(
        self,
        source: str,
        destination: str,
        rows: int = 2,
        columns: int = 2,
        *,
        page_size: Any = None,
        margin: float = 0.0,
        gutter: float = 0.0,
        order: str = "row",
        crop_marks: bool = False,
        crop_mark_length: float = 9.0,
        crop_mark_offset: float = 3.0,
        crop_mark_width: float = 0.5,
    ) -> bool:
        """Impose *source* as ``rows x columns`` pages per sheet into *destination*.

        See :meth:`aspose_pdf.Document.n_up`, which this wraps with file I/O.

        Returns
        -------
        bool
            ``True`` on success, ``False`` on failure (and
            :attr:`last_exception` says why).
        """
        return self._impose(
            source,
            destination,
            lambda document: document.n_up(
                rows,
                columns,
                page_size=page_size,
                margin=margin,
                gutter=gutter,
                order=order,
                crop_marks=crop_marks,
                crop_mark_length=crop_mark_length,
                crop_mark_offset=crop_mark_offset,
                crop_mark_width=crop_mark_width,
            ),
        )

    def try_make_n_up(
        self,
        input_file: str,
        output_file: str,
        rows: int = 2,
        columns: int = 2,
        *,
        page_size: Any = None,
        margin: float = 0.0,
        gutter: float = 0.0,
        order: str = "row",
        crop_marks: bool = False,
        crop_mark_length: float = 9.0,
        crop_mark_offset: float = 3.0,
        crop_mark_width: float = 0.5,
    ) -> bool:
        """Attempt to impose *input_file* as ``rows x columns`` pages per sheet into *output_file*.

        This is an alias for :meth:`make_n_up` for compatibility with Aspose.PDF for .NET.
        All keyword arguments are forwarded to :meth:`make_n_up`.

        Returns
        -------
        bool
            ``True`` on success, ``False`` on failure (and
            :attr:`last_exception` says why).
        """
        return self.make_n_up(
            input_file,
            output_file,
            rows,
            columns,
            page_size=page_size,
            margin=margin,
            gutter=gutter,
            order=order,
            crop_marks=crop_marks,
            crop_mark_length=crop_mark_length,
            crop_mark_offset=crop_mark_offset,
            crop_mark_width=crop_mark_width,
        )

    def make_booklet(
        self,
        source: str,
        destination: str,
        *,
        page_size: Any = None,
        margin: float = 0.0,
        gutter: float = 0.0,
        crop_marks: bool = False,
        crop_mark_length: float = 9.0,
        crop_mark_offset: float = 3.0,
        crop_mark_width: float = 0.5,
    ) -> bool:
        """Impose *source* as a saddle-stitched booklet into *destination*.

        See :meth:`aspose_pdf.Document.booklet`, which this wraps with file I/O.
        """
        return self._impose(
            source,
            destination,
            lambda document: document.booklet(
                page_size=page_size, margin=margin, gutter=gutter,
                crop_marks=crop_marks, crop_mark_length=crop_mark_length,
                crop_mark_offset=crop_mark_offset, crop_mark_width=crop_mark_width,
            ),
        )

    def try_make_booklet(self, input_file: str, output_file: str) -> bool:
        """Attempt to create a booklet from *input_file* to *output_file*.

        This is an alias for :meth:`make_booklet` for compatibility with
        Aspose.PDF for .NET. The operation is performed with default settings.

        Returns
        -------
        bool
            ``True`` on success, ``False`` on failure (and
            :attr:`last_exception` says why).
        """
        try:
            return self.make_booklet(input_file, output_file)
        except PDF_OPERATION_ERRORS as exc:
            self._operation_fail(exc)
            return False

    def _impose(self, source: str, destination: str, impose: Any) -> bool:
        """Open *source*, impose it, write *destination*; dispose of both either way."""
        self._ensure_not_disposed()
        self._operation_start()
        from aspose_pdf.document import Document

        document = None
        imposed = None
        try:
            document = Document(source)
            imposed = impose(document)
            imposed.save(destination)
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        finally:
            for opened in (imposed, document):
                if opened is None:
                    continue
                try:
                    opened.dispose()
                except PDF_OPERATION_ERRORS as exc:
                    logger.warning(
                        "PdfFileEditor: dispose failed after imposing: %s", exc
                    )

    def extract(
        self,
        source: str,
        destination: str,
        page_from: int | None = None,
        page_to: int | None = None,
    ) -> bool:
        """Extract pages from source to destination.

        Args:
            source: Source file path
            destination: Output file path
            page_from: Start page (1-based)
            page_to: End page (1-based, inclusive)

        Returns:
            True on success, False on failure
        """
        self._ensure_not_disposed()
        self._operation_start()
        doc: Any = None
        result: Any = None
        try:
            from aspose_pdf.engine.simple_pdf import SimplePdf

            doc = SimplePdf.from_file(source)

            start = 1
            end = len(doc.pages)
            if page_from is not None:
                start = page_from
            if page_to is not None:
                end = page_to

            if start < 1 or end > len(doc.pages) or start > end:
                return self._operation_fail(
                    AsposePdfException(
                        f"Invalid page range: pages {start}-{end} "
                        f"(document has {len(doc.pages)} page(s))"
                    )
                )

            indices = list(range(start - 1, end))
            result = doc.extract_pages(indices)
            result.save(destination)
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        finally:
            if result is not None:
                try:
                    result.dispose()
                except PDF_OPERATION_ERRORS as exc:
                    logger.warning(
                        "PdfFileEditor: dispose failed for extract result: %s",
                        exc,
                    )
            if doc is not None:
                try:
                    doc.dispose()
                except PDF_OPERATION_ERRORS as exc:
                    logger.warning(
                        "PdfFileEditor: dispose failed for extract source: %s",
                        exc,
                    )

    def extract_pages(
        self, source: str, destination: str, pages: list[int]
    ) -> bool:
        """Extract arbitrary pages from source to destination.

        Args:
            source: Source file path
            destination: Output file path
            pages: List of 1-based page numbers to extract (duplicates allowed)

        Returns:
            True on success, False on failure

        Raises:
            ValueError: If pages list is empty, if any page number is <= 0, or if any page number exceeds the source document's page count
        """
        self._ensure_not_disposed()
        self._operation_start()
        doc: Any = None
        result: Any = None
        try:
            from aspose_pdf.engine.simple_pdf import SimplePdf

            doc = SimplePdf.from_file(source)

            page_count = len(doc.pages)
            if page_count == 0:
                return self._operation_fail(
                    AsposePdfException("Source document has no pages")
                )

            if not pages:
                raise ValueError("pages list must not be empty")

            for p in pages:
                if p <= 0:
                    raise ValueError(
                        f"Page number must be positive, got {p}"
                    )
                if p > page_count:
                    raise ValueError(
                        f"Page number {p} exceeds source document page count {page_count}"
                    )

            indices = [p - 1 for p in pages]
            result = doc.extract_pages(indices)
            result.save(destination)
            return True
        except ValueError:
            raise
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        finally:
            if result is not None:
                try:
                    result.dispose()
                except PDF_OPERATION_ERRORS as exc:
                    logger.warning(
                        "PdfFileEditor: dispose failed for extract_pages result: %s",
                        exc,
                    )
            if doc is not None:
                try:
                    doc.dispose()
                except PDF_OPERATION_ERRORS as exc:
                    logger.warning(
                        "PdfFileEditor: dispose failed for extract_pages source: %s",
                        exc,
                    )

    @overload
    def insert(
        self,
        source: str,
        insert_file: str,
        destination: str,
        position: int,
    ) -> bool: ...
    @overload
    def insert(
        self,
        source: str,
        position: int,
        insert_file: str,
        pages: Sequence[int],
        destination: str,
    ) -> bool: ...
    @overload
    def insert(
        self,
        source: str,
        position: int,
        insert_file: str,
        start_page: int,
        end_page: int,
        destination: str,
    ) -> bool: ...
    @overload
    def insert(
        self,
        source: BinaryIO,
        insert_stream: BinaryIO,
        destination: BinaryIO,
        position: int,
    ) -> bool: ...
    @overload
    def insert(
        self,
        source: BinaryIO,
        position: int,
        insert_stream: BinaryIO,
        pages: Sequence[int],
        destination: BinaryIO,
    ) -> bool: ...
    @overload
    def insert(
        self,
        source: BinaryIO,
        position: int,
        insert_stream: BinaryIO,
        start_page: int,
        end_page: int,
        destination: BinaryIO,
    ) -> bool: ...
    def insert(self, *args: Any, **kwargs: Any) -> bool:
        """Insert pages from one PDF into another.

        This method has several overloads matching Aspose.PDF for Python via .NET:

        **File-based overloads:**
        - ``insert(source, position, insert_file, destination)`` - Insert all pages.
        - ``insert(source, position, insert_file, pages, destination)`` -
          Insert specific pages (list of 1-based page numbers).
        - ``insert(source, position, insert_file, start_page, end_page, destination)`` -
          Insert a range of pages.

        **Stream-based overloads:**
        - ``insert(source, position, insert_stream, destination)`` - Insert all pages.
        - ``insert(source, position, insert_stream, pages, destination)`` -
          Insert specific pages.
        - ``insert(source, position, insert_stream, start_page, end_page, destination)`` -
          Insert a range of pages.

        Args:
            source: Source file path (base PDF) or stream
            position: Where to insert (1-based page number)
            insert_file: File containing pages to insert, or stream
            *args: Additional positional arguments depending on overload
            **kwargs: Keyword arguments (source, insert_file/insert_stream, destination/output_stream, position, pages, start_page, end_page) - either positional or keyword arguments may be used, but not both

        Returns:
            True on success, False on failure

        Note:
            Position must be between 1 and N+1 inclusive, where N is the number
            of pages in the base document.
            Mixing positional and keyword arguments is not supported.

        Returns:
            True on success, False on failure

        Note:
            Position must be between 1 and N+1 inclusive, where N is the number
            of pages in the base document.
        """
        try:
            self._ensure_not_disposed()
            self._operation_start()

            # Handle keyword arguments: normalize them to positional args for processing
            if args and not kwargs:
                # All positional - use as-is
                pass
            elif not args and kwargs:
                # All keyword - extract and build positional args
                source = kwargs.get("source")
                position = kwargs.get("position")
                insert_file = kwargs.get("insert_file")
                insert_stream = kwargs.get("insert_stream")
                # destination and output_stream are aliases for the same parameter
                output_file = kwargs.get("destination") or kwargs.get("output_stream")
                pages = kwargs.get("pages")
                start_page = kwargs.get("start_page")
                end_page = kwargs.get("end_page")

                # Validate that only one of insert_file or insert_stream is provided
                if insert_file is not None and insert_stream is not None:
                    raise TypeError("insert() requires either insert_file or insert_stream, not both")
                if insert_file is None and insert_stream is None:
                    raise TypeError("insert() requires either insert_file or insert_stream")

                # Determine if we're using file or stream overload
                # by checking if insert_stream is provided (stream) or insert_file (file)
                if insert_stream is not None:
                    # Stream-based overload
                    # For 4 args (all pages): source, position, insert_stream, output_stream
                    if pages is not None and (start_page is not None or end_page is not None):
                        raise TypeError("insert() requires either pages (list) or start_page/end_page, not both")
                    if pages is None and start_page is None and end_page is None:
                        args = (source, position, insert_stream, output_file)
                    elif start_page is None and end_page is None:
                        args = (source, position, insert_stream, pages, output_file)
                    else:
                        args = (source, position, insert_stream, start_page, end_page, output_file)
                else:
                    # File-based overload
                    # For 4 args (all pages): source, position, insert_file, output_file
                    if pages is not None and (start_page is not None or end_page is not None):
                        raise TypeError("insert() requires either pages (list) or start_page/end_page, not both")
                    if pages is None and start_page is None and end_page is None:
                        args = (source, position, insert_file, output_file)
                    elif start_page is None and end_page is None:
                        args = (source, position, insert_file, pages, output_file)
                    else:
                        args = (source, position, insert_file, start_page, end_page, output_file)
            else:
                # Mixed args and kwargs - not supported
                raise TypeError("insert() cannot mix positional and keyword arguments")

            # Detect overload based on argument count and types
            arg_count = len(args)

            # Helper to check if arg is a file path (str or Path)
            def _is_path(arg: Any) -> bool:
                return isinstance(arg, (str, Path))

            # Helper to check if arg is a stream (has read method)
            def _is_stream(arg: Any) -> bool:
                return hasattr(arg, "read") and hasattr(arg, "seek")

            # Helper to validate and normalize page range
            def _normalize_pages(pages_arg: Any) -> list[int]:
                """Convert pages argument to list of 1-based page indices."""
                if isinstance(pages_arg, int):
                    return [pages_arg]
                if isinstance(pages_arg, (list, tuple)):
                    result = list(pages_arg)
                    if not all(isinstance(p, int) for p in result):
                        raise PdfValidationException(
                            "Page numbers must be integers"
                        )
                    return result
                raise PdfValidationException(
                    "pages must be int or Sequence[int]"
                )

            # 4-arg file (old order): str, str, str, int
            if (
                arg_count == 4
                and _is_path(args[0])
                and _is_path(args[1])
                and _is_path(args[2])
                and isinstance(args[3], int)
            ):
                return self._insert_files_all(
                    str(args[0]), str(args[1]), str(args[2]), args[3]
                )

            # 4-arg file (new order): str, int, str, str
            if (
                arg_count == 4
                and _is_path(args[0])
                and isinstance(args[1], int)
                and _is_path(args[2])
                and _is_path(args[3])
            ):
                return self._insert_files_all_new(
                    str(args[0]), args[1], str(args[2]), str(args[3])
                )

            # 5-arg file (old order): str, str, str, int|Sequence[int], str
            if (
                arg_count == 5
                and _is_path(args[0])
                and _is_path(args[1])
                and _is_path(args[2])
                and isinstance(args[3], (int, list, tuple))
                and _is_path(args[4])
            ):
                pages = _normalize_pages(args[3])
                return self._insert_files_pages(
                    str(args[0]), str(args[1]), str(args[2]), pages, str(args[4])
                )

            # 5-arg file (new order): str, int, str, int|Sequence[int], str
            if (
                arg_count == 5
                and _is_path(args[0])
                and isinstance(args[1], int)
                and _is_path(args[2])
                and isinstance(args[3], (int, list, tuple))
                and _is_path(args[4])
            ):
                pages = _normalize_pages(args[3])
                return self._insert_files_pages_new(
                    str(args[0]), args[1], str(args[2]), pages, str(args[4])
                )

            # 6-arg file (old order): str, str, str, int, int, str
            if (
                arg_count == 6
                and _is_path(args[0])
                and _is_path(args[1])
                and _is_path(args[2])
                and isinstance(args[3], int)
                and isinstance(args[4], int)
                and _is_path(args[5])
            ):
                return self._insert_files_range(
                    str(args[0]),
                    str(args[1]),
                    str(args[2]),
                    args[3],
                    args[4],
                    str(args[5]),
                )

            # 6-arg file (new order): str, int, str, int, int, str
            if (
                arg_count == 6
                and _is_path(args[0])
                and isinstance(args[1], int)
                and _is_path(args[2])
                and isinstance(args[3], int)
                and isinstance(args[4], int)
                and _is_path(args[5])
            ):
                return self._insert_files_range_new(
                    str(args[0]), args[1], str(args[2]), args[3], args[4], str(args[5])
                )

            # 4-arg stream (old order): BinaryIO, BinaryIO, BinaryIO, int
            if (
                arg_count == 4
                and _is_stream(args[0])
                and _is_stream(args[1])
                and _is_stream(args[2])
                and isinstance(args[3], int)
            ):
                return self._insert_streams_all(
                    args[0], args[1], args[2], args[3]
                )

            # 4-arg stream (new order): BinaryIO, int, BinaryIO, BinaryIO
            if (
                arg_count == 4
                and _is_stream(args[0])
                and isinstance(args[1], int)
                and _is_stream(args[2])
                and _is_stream(args[3])
            ):
                return self._insert_streams_all_new(
                    args[0], args[1], args[2], args[3]
                )

            # 5-arg stream (old order): BinaryIO, BinaryIO, BinaryIO, int|Sequence[int], BinaryIO
            if (
                arg_count == 5
                and _is_stream(args[0])
                and _is_stream(args[1])
                and _is_stream(args[2])
                and isinstance(args[3], (int, list, tuple))
                and _is_stream(args[4])
            ):
                pages = _normalize_pages(args[3])
                return self._insert_streams_pages(
                    args[0], args[1], args[2], pages, args[4]
                )

            # 5-arg stream (new order): BinaryIO, int, BinaryIO, int|Sequence[int], BinaryIO
            if (
                arg_count == 5
                and _is_stream(args[0])
                and isinstance(args[1], int)
                and _is_stream(args[2])
                and isinstance(args[3], (int, list, tuple))
                and _is_stream(args[4])
            ):
                pages = _normalize_pages(args[3])
                return self._insert_streams_pages_new(
                    args[0], args[1], args[2], pages, args[4]
                )

            # 6-arg stream (old order): BinaryIO, BinaryIO, BinaryIO, int, int, BinaryIO
            if (
                arg_count == 6
                and _is_stream(args[0])
                and _is_stream(args[1])
                and _is_stream(args[2])
                and isinstance(args[3], int)
                and isinstance(args[4], int)
                and _is_stream(args[5])
            ):
                return self._insert_streams_range(
                    args[0], args[1], args[2], args[3], args[4], args[5]
                )

            # 6-arg stream (new order): BinaryIO, int, BinaryIO, int, int, BinaryIO
            if (
                arg_count == 6
                and _is_stream(args[0])
                and isinstance(args[1], int)
                and _is_stream(args[2])
                and isinstance(args[3], int)
                and isinstance(args[4], int)
                and _is_stream(args[5])
            ):
                return self._insert_streams_range_new(
                    args[0], args[1], args[2], args[3], args[4], args[5]
                )

            # Unknown signature
            raise TypeError("invalid arguments for insert")

        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except TypeError as exc:
            return self._operation_fail(exc)

    def _insert_files_all(self, source: str, insert_file: str, destination: str, position: int) -> bool:
        """Insert all pages from one file to another (4-arg file overload)."""
        from aspose_pdf import Document

        with Document(source) as target_doc:
            if position < 1:
                raise AsposePdfException("position must be >= 1")
            if position > len(target_doc.pages) + 1:
                raise AsposePdfException(
                    f"position must be <= {len(target_doc.pages) + 1}"
                )
            with Document(insert_file) as insert_doc:
                target_doc.insert_pages(position, insert_doc, list(range(1, len(insert_doc.pages) + 1)))
            target_doc.save(destination)
        return True

    def _insert_files_all_new(self, source: str, position: int, insert_file: str, destination: str) -> bool:
        """Insert all pages from one file to another (4-arg file overload, new order)."""
        return self._insert_files_all(source, insert_file, destination, position)

    def _insert_files_pages(self, source: str, insert_file: str, destination: str, pages: list[int], position: int) -> bool:
        """Insert specific pages from one file to another (5-arg file overload)."""
        from aspose_pdf import Document

        with Document(source) as target_doc:
            if position < 1:
                raise AsposePdfException("position must be >= 1")
            if position > len(target_doc.pages) + 1:
                raise AsposePdfException(
                    f"position must be <= {len(target_doc.pages) + 1}"
                )
            with Document(insert_file) as insert_doc:
                max_page = len(insert_doc.pages)
                for p in pages:
                    if p < 1 or p > max_page:
                        raise AsposePdfException(
                            f"Page {p} is out of range (document has {max_page} pages)"
                        )
                target_doc.insert_pages(position, insert_doc, pages)
            target_doc.save(destination)
        return True

    def _insert_files_pages_new(self, source: str, position: int, insert_file: str, pages: list[int], destination: str) -> bool:
        """Insert specific pages from one file to another (5-arg file overload, new order)."""
        return self._insert_files_pages(source, insert_file, destination, pages, position)

    def _insert_files_range(self, source: str, insert_file: str, destination: str, start_page: int, end_page: int, position: int) -> bool:
        """Insert a range of pages from one file to another (6-arg file overload, old order)."""
        from aspose_pdf import Document

        with Document(source) as target_doc:
            if position < 1:
                raise AsposePdfException("position must be >= 1")
            if position > len(target_doc.pages) + 1:
                raise AsposePdfException(
                    f"position must be <= {len(target_doc.pages) + 1}"
                )
            with Document(insert_file) as insert_doc:
                if start_page < 1:
                    raise PdfValidationException(f"start_page must be >= 1, got {start_page}")
                if end_page > len(insert_doc.pages):
                    raise PdfValidationException(
                        f"end_page ({end_page}) exceeds document page count ({len(insert_doc.pages)})"
                    )
                if start_page > end_page:
                    raise PdfValidationException(
                        f"start_page ({start_page}) cannot be greater than end_page ({end_page})"
                    )
                pages = list(range(start_page, end_page + 1))
                target_doc.insert_pages(position, insert_doc, pages)
            target_doc.save(destination)
        return True

    def _insert_files_range_new(self, source: str, position: int, insert_file: str, start_page: int, end_page: int, destination: str) -> bool:
        """Insert a range of pages from one file to another (6-arg file overload, new order)."""
        return self._insert_files_range(source, insert_file, destination, start_page, end_page, position)

    def _insert_streams_all(self, source: BinaryIO, insert_stream: BinaryIO, destination: BinaryIO, position: int) -> bool:
        """Insert all pages from one stream to another (4-arg stream overload, old order)."""
        from aspose_pdf import Document

        source_bytes = source.read()
        source.seek(0)

        with Document(source_bytes) as src_doc:
            if position < 1:
                raise AsposePdfException("position must be >= 1")
            if position > len(src_doc.pages) + 1:
                raise AsposePdfException(
                    f"position must be <= {len(src_doc.pages) + 1}"
                )

        insert_bytes = insert_stream.read()
        insert_stream.seek(0)

        with Document(source_bytes) as target_doc:
            with Document(insert_bytes) as insert_doc:
                target_doc.insert_pages(position, insert_doc, list(range(1, len(insert_doc.pages) + 1)))
            target_doc.save(destination)
        return True

    def _insert_streams_all_new(self, source: BinaryIO, position: int, insert_stream: BinaryIO, destination: BinaryIO) -> bool:
        """Insert all pages from one stream to another (4-arg stream overload, new order)."""
        return self._insert_streams_all(source, insert_stream, destination, position)

    def _insert_streams_pages(self, source: BinaryIO, insert_stream: BinaryIO, destination: BinaryIO, pages: list[int], position: int) -> bool:
        """Insert specific pages from one stream to another (5-arg stream overload, old order)."""
        from aspose_pdf import Document

        source_bytes = source.read()
        source.seek(0)

        with Document(source_bytes) as src_doc:
            if position < 1:
                raise AsposePdfException("position must be >= 1")
            if position > len(src_doc.pages) + 1:
                raise AsposePdfException(
                    f"position must be <= {len(src_doc.pages) + 1}"
                )

        insert_bytes = insert_stream.read()
        insert_stream.seek(0)

        with Document(source_bytes) as target_doc:
            with Document(insert_bytes) as insert_doc:
                max_page = len(insert_doc.pages)
                for p in pages:
                    if p < 1 or p > max_page:
                        raise AsposePdfException(
                            f"Page {p} is out of range (document has {max_page} pages)"
                        )
                target_doc.insert_pages(position, insert_doc, pages)
            target_doc.save(destination)
        return True

    def _insert_streams_pages_new(self, source: BinaryIO, position: int, insert_stream: BinaryIO, pages: list[int], destination: BinaryIO) -> bool:
        """Insert specific pages from one stream to another (5-arg stream overload, new order)."""
        return self._insert_streams_pages(source, insert_stream, destination, pages, position)

    def _insert_streams_range(self, source: BinaryIO, position: int, insert_stream: BinaryIO, start_page: int, end_page: int, destination: BinaryIO) -> bool:
        """Insert a range of pages from one stream to another (6-arg stream overload, new order)."""
        from aspose_pdf import Document

        source_bytes = source.read()
        source.seek(0)

        with Document(source_bytes) as target_doc:
            if position < 1:
                raise AsposePdfException("position must be >= 1")
            if position > len(target_doc.pages) + 1:
                raise AsposePdfException(
                    f"position must be <= {len(target_doc.pages) + 1}"
                )
            insert_bytes = insert_stream.read()
            insert_stream.seek(0)
            with Document(insert_bytes) as insert_doc:
                if start_page < 1:
                    raise AsposePdfException(f"start_page must be >= 1, got {start_page}")
                if end_page > len(insert_doc.pages):
                    raise AsposePdfException(
                        f"end_page ({end_page}) exceeds document page count ({len(insert_doc.pages)})"
                    )
                if start_page > end_page:
                    raise AsposePdfException(
                        f"start_page ({start_page}) cannot be greater than end_page ({end_page})"
                    )
                pages = list(range(start_page, end_page + 1))
                target_doc.insert_pages(position, insert_doc, pages)
            target_doc.save(destination)
        return True

    def _insert_streams_range_new(self, source: BinaryIO, position: int, insert_stream: BinaryIO, start_page: int, end_page: int, destination: BinaryIO) -> bool:
        """Insert a range of pages from one stream to another (6-arg stream overload, new order)."""
        return self._insert_streams_range(source, position, insert_stream, start_page, end_page, destination)

    def delete(
        self,
        source: str,
        destination: str,
        pages_to_delete: Any = None,
        page_to: int | None = None,
        page_from: int | None = None,
    ) -> bool:
        """Delete specified pages from a PDF.

        Args:
            source: Source file path
            destination: Output file path
            pages_to_delete: List of page numbers OR Start page (int)
            page_to: End page (int) - used if pages_to_delete is start page
            page_from: Start page (int) - used if keyword arguments

        Returns:
            True on success, False on failure
        """
        self._ensure_not_disposed()
        self._operation_start()
        doc: Any = None
        try:
            from aspose_pdf.engine.simple_pdf import SimplePdf

            doc = SimplePdf.from_file(source)

            indices = []

            # Case 1: pages_to_delete is a list
            if isinstance(pages_to_delete, list):
                indices = sorted([p - 1 for p in pages_to_delete], reverse=True)

            # Case 2: pages_to_delete is int (Start Page), page_to (End Page) passed positionally
            elif isinstance(pages_to_delete, int):
                start = pages_to_delete
                end = page_to if page_to is not None else start
                indices = sorted([p - 1 for p in range(start, end + 1)], reverse=True)

            # Case 3: Keyword arguments page_from / page_to
            elif page_from is not None and page_to is not None:
                indices = sorted(
                    [p - 1 for p in range(page_from, page_to + 1)], reverse=True
                )

            for idx in indices:
                if 0 <= idx < len(doc.pages):
                    doc.delete_pages(idx, 1)

            doc.save(destination)
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        finally:
            if doc is not None:
                try:
                    doc.dispose()
                except PDF_OPERATION_ERRORS as exc:
                    logger.warning(
                        "PdfFileEditor: dispose failed for delete source: %s",
                        exc,
                    )

    @overload
    def append(
        self,
        source: str,
        append_source: str,
        destination: str,
    ) -> bool: ...

    @overload
    def append(
        self,
        source: str,
        append_source: str | list[str],
        start_page: int,
        end_page: int,
        destination: str,
    ) -> bool: ...

    @overload
    def append(
        self,
        source: BinaryIO,
        append_source: BinaryIO,
        destination: BinaryIO,
    ) -> bool: ...

    @overload
    def append(
        self,
        source: BinaryIO,
        append_source: BinaryIO | list[BinaryIO],
        start_page: int,
        end_page: int,
        destination: BinaryIO,
    ) -> bool: ...

    def append(
        self,
        *args: Any,
        arg1: Any | None = None,
        arg2: Any | list[Any] | None = None,
        arg3: Any | None = None,
        arg4: int | None = None,
        arg5: Any | None = None,
        source: str | BinaryIO | None = None,
        append_source: str | list[str] | BinaryIO | list[BinaryIO] | None = None,
        destination: str | BinaryIO | None = None,
        start_page: int | None = None,
        end_page: int | None = None,
    ) -> bool:
        """Append pages from source documents to a target document.

        This method has several overloads matching Aspose.PDF for Python via .NET:

        **File-based overloads:**
        - ``append(source, append_source, destination)`` - Append all pages from
          one file to another.
        - ``append(source, append_source, start_page, end_page, destination)`` -
          Append a range of pages from one or more source files to a target file.

        **Stream-based overloads:**
        - ``append(source, append_source, destination)`` - Append all pages
          from one stream to another.
        - ``append(source, append_source, start_page, end_page, destination)`` -
          Append a range of pages from one or more source streams to a target stream.

        Args:
            source: For file-based: target file path (or input stream for stream-based)
            append_source: For file-based: source file path or list of source paths
                  (or source stream(s) for stream-based)
            destination: For file-based: destination file path (or output stream for stream-based)
            start_page: For range-based: start page (1-based, inclusive)
            end_page: For range-based: end page (1-based, inclusive)

        Returns:
            True on success, False on failure (and :attr:`last_exception` says why).

        Examples
        --------
        Append all pages from one file to another::

            pdf_editor.append("target.pdf", "source.pdf", "output.pdf")

        Append pages 1-2 from a single source file::

            pdf_editor.append("target.pdf", "source.pdf", 1, 2, "output.pdf")

        Append pages from multiple source files::

            pdf_editor.append("target.pdf", ["src1.pdf", "src2.pdf"], 1, 5, "output.pdf")

        Using keyword arguments::

            pdf_editor.append(source="target.pdf", append_source="source.pdf", destination="output.pdf")
        """
        try:
            self._ensure_not_disposed()
            self._operation_start()

            # Helper to check if arg is a file path (str)
            def _is_path(arg: Any) -> bool:
                return isinstance(arg, str)

            # Helper to check if arg is a stream (has read method)
            def _is_stream(arg: Any) -> bool:
                return hasattr(arg, 'read') and hasattr(arg, 'seek')

            # Helper to check if arg is a list of paths or streams
            def _is_path_list(arg: Any) -> bool:
                return isinstance(arg, list) and arg and all(isinstance(x, str) for x in arg)

            def _is_stream_list(arg: Any) -> bool:
                return isinstance(arg, list) and arg and all(hasattr(x, 'read') for x in arg)

            # Helper to check if arg is int (page number)
            def _is_int(arg: Any) -> bool:
                return isinstance(arg, int) and not isinstance(arg, bool)

            # Helper to check if arg is a BinaryIO
            def _is_binary_io(arg: Any) -> bool:
                return hasattr(arg, 'read') and hasattr(arg, 'seek')

            # Number of positional arguments (excluding keyword-only args)
            arg_count = len(args)

            # Helper to check if keyword args are provided (not None)
            def _kwarg_provided(name: str, value: Any) -> bool:
                return value is not None

            # Check for legacy keyword args (arg1, arg2, arg3, arg4, arg5)
            kw_arg1_provided = _kwarg_provided("arg1", arg1)
            kw_arg2_provided = _kwarg_provided("arg2", arg2)
            kw_arg3_provided = _kwarg_provided("arg3", arg3)
            kw_arg4_provided = _kwarg_provided("arg4", arg4)
            kw_arg5_provided = _kwarg_provided("arg5", arg5)
            any_legacy_kw_provided = kw_arg1_provided or kw_arg2_provided or kw_arg3_provided or kw_arg4_provided or kw_arg5_provided

            # Check for new keyword args (source, append_source, destination, start_page, end_page)
            kw_source_provided = _kwarg_provided("source", source)
            kw_append_source_provided = _kwarg_provided("append_source", append_source)
            kw_destination_provided = _kwarg_provided("destination", destination)
            kw_start_page_provided = _kwarg_provided("start_page", start_page)
            kw_end_page_provided = _kwarg_provided("end_page", end_page)
            any_new_kw_provided = kw_source_provided or kw_append_source_provided or kw_destination_provided or kw_start_page_provided or kw_end_page_provided

            # Check for duplicate parameter specifications (both positional and keyword for same param)
            # Mapping: arg1=source, arg2=append_source, arg3=start_page, arg4=end_page, arg5=destination
            duplicate_params = []

            # Check conflicts between legacy and new keyword names (regardless of positional args)
            if kw_source_provided and kw_arg1_provided:
                duplicate_params.append("source/arg1")
            if kw_append_source_provided and kw_arg2_provided:
                duplicate_params.append("append_source/arg2")
            if kw_start_page_provided and kw_arg3_provided:
                duplicate_params.append("start_page/arg3")
            if kw_end_page_provided and kw_arg4_provided:
                duplicate_params.append("end_page/arg4")
            if kw_destination_provided and kw_arg5_provided:
                duplicate_params.append("destination/arg5")

            # Check positional vs new keyword names
            if arg_count >= 1 and kw_source_provided:
                duplicate_params.append("source")
            if arg_count >= 2 and kw_append_source_provided:
                duplicate_params.append("append_source")
            if arg_count >= 3 and kw_start_page_provided:
                duplicate_params.append("start_page")
            if arg_count >= 4 and kw_end_page_provided:
                duplicate_params.append("end_page")
            if arg_count >= 5 and kw_destination_provided:
                duplicate_params.append("destination")

            # Check positional vs legacy keyword names
            if arg_count >= 1 and kw_arg1_provided:
                duplicate_params.append("arg1")
            if arg_count >= 2 and kw_arg2_provided:
                duplicate_params.append("arg2")
            if arg_count >= 3 and kw_arg3_provided:
                duplicate_params.append("arg3")
            if arg_count >= 4 and kw_arg4_provided:
                duplicate_params.append("arg4")
            if arg_count >= 5 and kw_arg5_provided:
                duplicate_params.append("arg5")

            if duplicate_params:
                raise TypeError(f"append() got multiple values for argument(s): {', '.join(duplicate_params)}")

            # Check for unexpected keyword arguments
            # Only source, append_source, destination, start_page, end_page are valid
            # Any other keyword should raise TypeError
            # (In Python, this is already handled by the function signature since we're using keyword-only args)
            # But we need to ensure no extra kwargs are passed - Python handles this automatically
            # when we don't use **kwargs. The current signature handles this correctly.

            # Helper to get value from either legacy (arg1-arg5) or new (source, ...) parameters
            # Legacy mapping: arg1=source, arg2=append_source, arg3=start_page, arg4=end_page, arg5=destination
            def _get_legacy_value(legacy_name: str) -> Any:
                if legacy_name == 'arg1':
                    return arg1
                elif legacy_name == 'arg2':
                    return arg2
                elif legacy_name == 'arg3':
                    return arg3
                elif legacy_name == 'arg4':
                    return arg4
                elif legacy_name == 'arg5':
                    return arg5
                return None

            def _get_new_value(name: str) -> Any:
                if name == 'source':
                    return source
                elif name == 'append_source':
                    return append_source
                elif name == 'destination':
                    return destination
                elif name == 'start_page':
                    return start_page
                elif name == 'end_page':
                    return end_page
                return None

            def _get_param(new_name: str, legacy_name: str | None = None) -> Any:
                # First try legacy value if provided
                if legacy_name:
                    val = _get_legacy_value(legacy_name)
                    if val is not None:
                        return val
                # Otherwise use new name
                return _get_new_value(new_name)

            # Helper to get effective value for a parameter, preferring positional over keyword
            def _effective_source():
                if arg_count >= 1:
                    return args[0]
                if kw_source_provided:
                    return source
                return arg1
            def _effective_append_source():
                if arg_count >= 2:
                    return args[1]
                if kw_append_source_provided:
                    return append_source
                return arg2
            def _effective_destination():
                if arg_count == 3:
                    return args[2]
                if arg_count == 5:
                    return args[4]
                if kw_destination_provided:
                    return destination
                # In 5-arg form: arg5 is destination, arg3 is start_page
                # In 3-arg form: arg3 is destination, arg5 is None
                # Since is_5arg_form is already computed, use it to determine
                if is_5arg_form:
                    if kw_arg5_provided:
                        return arg5
                    if kw_arg3_provided:
                        return arg3
                else:
                    if kw_arg3_provided:
                        return arg3
                    if kw_arg5_provided:
                        return arg5
                return None
            def _effective_start_page():
                if arg_count == 5:
                    return args[2]
                if kw_start_page_provided:
                    return start_page
                if kw_arg3_provided:
                    return arg3
                return None
            def _effective_end_page():
                if arg_count == 5:
                    return args[3]
                if kw_end_page_provided:
                    return end_page
                if kw_arg4_provided:
                    return arg4
                return None

            # Determine if we're in a keyword call or mixed call
            using_keywords = arg_count == 0 or (any_legacy_kw_provided or any_new_kw_provided)

            if using_keywords:
                # Determine if 5-arg or 3-arg form
                # 5-arg form requires start_page, end_page, AND destination
                # 5-arg form: check both legacy (arg3, arg4, arg5) and new (start_page, end_page, destination)
                is_5arg_form = ((kw_start_page_provided or kw_arg3_provided) and
                               (kw_end_page_provided or kw_arg4_provided) and
                               (kw_destination_provided or kw_arg5_provided))

                if is_5arg_form:
                    # 5-arg form
                    start_page_val = _effective_start_page()
                    end_page_val = _effective_end_page()
                    if not _is_int(start_page_val) or not _is_int(end_page_val):
                        raise TypeError("append() 5-arg: start_page and end_page must be integers")

                # Check required params for 3-arg or 5-arg
                kw_source = _effective_source()
                kw_append_source = _effective_append_source()
                kw_destination = _effective_destination()

                if kw_source is None or kw_append_source is None or kw_destination is None:
                    raise TypeError("append() requires source, append_source, and destination")

                if is_5arg_form:
                    # Validate start_page and end_page - can come from either legacy or new names
                    start_page_val = _effective_start_page()
                    end_page_val = _effective_end_page()
                    if not _is_int(start_page_val) or not _is_int(end_page_val):
                        raise TypeError("append() 5-arg: start_page and end_page must be integers")

                    # Get source, append_source, destination values using effective values
                    kw_source = _effective_source()
                    kw_append_source = _effective_append_source()
                    kw_start_page = _effective_start_page()
                    kw_end_page = _effective_end_page()
                    kw_destination = _effective_destination()

                    if _is_path(kw_source) and _is_path(kw_destination):
                        port_files: list[str] = []
                        if _is_path(kw_append_source):
                            port_files = [kw_append_source]
                        elif _is_path_list(kw_append_source):
                            port_files = kw_append_source
                        else:
                            raise TypeError("append() 5-arg file: append_source must be str or list[str]")
                        return self._append_files_range(kw_source, port_files, kw_start_page, kw_end_page, kw_destination)
                    if _is_binary_io(kw_source) and _is_binary_io(kw_destination):
                        port_streams: list[BinaryIO] = []
                        if _is_binary_io(kw_append_source):
                            port_streams = [kw_append_source]
                        elif _is_stream_list(kw_append_source):
                            port_streams = kw_append_source
                        else:
                            raise TypeError("append() 5-arg stream: append_source must be BinaryIO or list[BinaryIO]")
                        return self._append_streams_range(kw_source, port_streams, kw_start_page, kw_end_page, kw_destination)
                    raise TypeError("append() 5-arg: source, destination must be str or BinaryIO, start_page and end_page must be int")

                # 3-arg: source, append_source, destination (or arg1, arg2, arg3)
                kw_source = _effective_source()
                kw_append_source = _effective_append_source()
                kw_destination = _effective_destination()

                if kw_source is None or kw_append_source is None or kw_destination is None:
                    raise TypeError("append() 3-arg requires source, append_source, and destination")

                if _is_path(kw_source) and _is_path(kw_append_source) and _is_path(kw_destination):
                    return self._append_files_all(kw_source, kw_append_source, kw_destination)
                if _is_binary_io(kw_source) and _is_binary_io(kw_append_source) and _is_binary_io(kw_destination):
                    return self._append_streams_all(kw_source, kw_append_source, kw_destination)
                raise TypeError("append() 3-arg: all arguments must be str (file) or BinaryIO (stream)")

            # Positional call - determine overload by count and types
            # 3-arg file: str, str, str
            if arg_count == 3:
                if _is_path(args[0]) and _is_path(args[1]) and _is_path(args[2]):
                    return self._append_files_all(args[0], args[1], args[2])
                if _is_binary_io(args[0]) and _is_binary_io(args[1]) and _is_binary_io(args[2]):
                    return self._append_streams_all(args[0], args[1], args[2])
                raise TypeError("append() 3-arg: all arguments must be str (file) or BinaryIO (stream)")

            # 5-arg file: str, str|list[str], int, int, str
            if arg_count == 5:
                if _is_path(args[0]) and _is_int(args[2]) and _is_int(args[3]) and _is_path(args[4]):
                    if _is_path(args[1]):
                        port_files_list = [args[1]]
                    elif _is_path_list(args[1]):
                        port_files_list = args[1]
                    else:
                        raise TypeError(f"append() 5-arg file: arg2 must be str or list[str], got {type(args[1])}")
                    return self._append_files_range(args[0], port_files_list, args[2], args[3], args[4])

                # 5-arg stream: BinaryIO, BinaryIO|list[BinaryIO], int, int, BinaryIO
                if _is_binary_io(args[0]) and _is_int(args[2]) and _is_int(args[3]) and _is_binary_io(args[4]):
                    if _is_binary_io(args[1]):
                        port_streams_list = [args[1]]
                    elif _is_stream_list(args[1]):
                        port_streams_list = args[1]
                    else:
                        raise TypeError(f"append() 5-arg stream: arg2 must be BinaryIO or list[BinaryIO], got {type(args[1])}")
                    return self._append_streams_range(args[0], port_streams_list, args[2], args[3], args[4])

                raise TypeError(
                    "append() 5-arg requires (str or BinaryIO), (str or list[str] or BinaryIO or list[BinaryIO]), int, int, (str or BinaryIO)"
                )

            raise TypeError(
                f"append() takes 3 or 5 positional arguments but {arg_count} were given"
            )

        except PDF_OPERATION_ERRORS as exc:
            # Re-raise TypeErrors for programming errors (like mixing positional/keyword args)
            if isinstance(exc, TypeError):
                raise
            return self._operation_fail(exc)

    def _append_files_all(self, input_file: str, port_file: str, output_file: str) -> bool:
        """Append all pages from one file to another (3-arg file overload)."""
        from aspose_pdf import Document

        with Document(input_file) as target_doc:
            with Document(port_file) as src_doc:
                target_doc.append(src_doc)
            target_doc.save(output_file)
        return True

    def _validate_page_range(self, start_page: int, end_page: int, source_page_count: int) -> list[int]:
        """Validate page range and return 1-based page numbers."""
        if start_page < 1:
            raise PdfValidationException(f"start_page must be >= 1, got {start_page}")
        if end_page > source_page_count:
            raise PdfValidationException(
                f"end_page ({end_page}) exceeds source document page count ({source_page_count})"
            )
        if start_page > end_page:
            raise PdfValidationException(
                f"start_page ({start_page}) cannot be greater than end_page ({end_page})"
            )
        return list(range(start_page, end_page + 1))  # 1-based, inclusive

    def _append_files_range(
        self, input_file: str, port_files: list[str], start_page: int, end_page: int, output_file: str
    ) -> bool:
        """Append a range of pages from source files to target file (5-arg file overload)."""
        from aspose_pdf import Document

        with Document(input_file) as target_doc:
            for src_file in port_files:
                with Document(src_file) as src_doc:
                    page_indices = self._validate_page_range(start_page, end_page, src_doc.page_count)
                    target_doc.append_pages(src_doc, page_indices)

            target_doc.save(output_file)
        return True

    def _append_streams_all(self, input_stream: BinaryIO, port_stream: BinaryIO, output_stream: BinaryIO) -> bool:
        """Append all pages from one stream to another (3-arg stream overload)."""
        from aspose_pdf import Document

        input_bytes = input_stream.read()
        input_stream.seek(0)

        port_bytes = port_stream.read()
        port_stream.seek(0)

        with Document(input_bytes) as target_doc:
            with Document(port_bytes) as src_doc:
                target_doc.append(src_doc)
            target_doc.save(output_stream)
        return True

    def _append_streams_range(
        self,
        input_stream: BinaryIO,
        port_streams: list[BinaryIO],
        start_page: int,
        end_page: int,
        output_stream: BinaryIO,
    ) -> bool:
        """Append a range of pages from source streams to target stream (5-arg stream overload)."""
        from aspose_pdf import Document

        input_bytes = input_stream.read()
        input_stream.seek(0)

        with Document(input_bytes) as target_doc:
            for src_stream in port_streams:
                src_bytes = src_stream.read()
                src_stream.seek(0)
                with Document(src_bytes) as src_doc:
                    page_indices = self._validate_page_range(start_page, end_page, src_doc.page_count)
                    target_doc.append_pages(src_doc, page_indices)

            target_doc.save(output_stream)
        return True

    def add_page_break(self, input_path: str, output_path: str) -> bool:
        """Add a blank page to the PDF.

        Args:
            input_path: Source file path
            output_path: Output file path

        Returns:
            True on success, False on failure
        """
        self._ensure_not_disposed()
        self._operation_start()
        pdf: Any = None
        try:
            from aspose_pdf.engine.simple_pdf import SimplePdf

            pdf = SimplePdf.from_file(input_path)
            pdf.add_page_break()
            pdf.save(output_path)
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        finally:
            if pdf is not None:
                try:
                    pdf.dispose()
                except PDF_OPERATION_ERRORS as exc:
                    logger.warning(
                        "PdfFileEditor: dispose failed after add_page_break: %s",
                        exc,
                    )


class FormFieldFacade:
    """Class for representing field properties.

    This facade provides properties for setting field appearance:
    background_color, text_color, border_color, and alignment.

    The constructor accepts no arguments.

    Example::

        facade = FormFieldFacade()
        facade.background_color = Color.red
        facade.text_color = Color.blue
        facade.border_color = Color.green
        facade.alignment = FormFieldFacade.ALIGN_CENTER

    The following members are implemented for compatibility with
    Aspose.PDF for Python via .NET:

    - ``background_color``: Gets or sets the background color of the field.
    - ``text_color``: Gets or sets the text color of the field.
    - ``border_color``: Gets or sets the border color of the field.
    - ``alignment``: Gets or sets the text alignment of the field.
    """

    #: Defines alignment to center style.
    ALIGN_CENTER = 1

    #: Defines alignment to left style.
    ALIGN_LEFT = 0

    #: Defines alignment to right style.
    ALIGN_RIGHT = 2

    def __init__(self) -> None:
        """Initialize FormFieldFacade with default values."""
        self._background_color: Any = None
        self._text_color: Any = None
        self._border_color: Any = None
        self._alignment: int | None = None

    @property
    def background_color(self) -> Any:
        """Get the background color of the field.

        Returns
        -------
        Any
            The background color, or None if not set.
        """
        return self._background_color

    @background_color.setter
    def background_color(self, value: Any) -> None:
        """Set the background color of the field.

        Args:
            value: The background color. Accepts Color objects or color values.
        """
        self._background_color = value

    @property
    def text_color(self) -> Any:
        """Get the text color of the field.

        Returns
        -------
        Any
            The text color, or None if not set.
        """
        return self._text_color

    @text_color.setter
    def text_color(self, value: Any) -> None:
        """Set the text color of the field.

        Args:
            value: The text color. Accepts Color objects or color values.
        """
        self._text_color = value

    @property
    def border_color(self) -> Any:
        """Get the border color of the field.

        Returns
        -------
        Any
            The border color, or None if not set.
        """
        return self._border_color

    @border_color.setter
    def border_color(self, value: Any) -> None:
        """Set the border color of the field.

        Args:
            value: The border color. Accepts Color objects or color values.
        """
        self._border_color = value

    @property
    def alignment(self) -> int | None:
        """Get the text alignment of the field.

        Returns
        -------
        int | None
            The alignment value (0=left, 1=center, 2=right), or None if not set.
        """
        return self._alignment

    @alignment.setter
    def alignment(self, value: int | None) -> None:
        """Set the text alignment of the field.

        Args:
            value: The alignment value. Use ALIGN_LEFT (0), ALIGN_CENTER (1),
                   or ALIGN_RIGHT (2).

        Raises:
            TypeError: If value is not an integer or None.
        """
        if value is not None and not isinstance(value, int):
            raise TypeError(f"alignment must be an integer or None, got {type(value).__name__}")
        self._alignment = value


class PdfFileInfo(_BoundFacade):
    """The document information dictionary, and the geometry of its pages.

    The ``/Info`` entries ISO 32000-1 14.3.3 names are properties; anything else
    the dictionary holds is reachable with :meth:`get_meta_info` and
    :meth:`set_meta_info`. Page numbers are 1-based.

    The constructor accepts an optional source, which can be a file path,
    bytes, a stream, or an open Document:

        info = PdfFileInfo("report.pdf")
        info = PdfFileInfo("report.pdf", "password")
        info = PdfFileInfo(stream, "password")
        info = PdfFileInfo(document)

    Or use the no-arg constructor and bind later:

        info = PdfFileInfo()
        info.bind_pdf("report.pdf")
        info.title = "Quarterly report"
        info.save("report.pdf")
    """

    _what = "PdfFileInfo"

    def __init__(
        self,
        source: str | Path | bytes | bytearray | BinaryIO | Any = None,
        password: str | None = None,
    ) -> None:
        """Initialize PdfFileInfo, optionally binding to a source.

        Parameters
        ----------
        source : str, Path, bytes, bytearray, BinaryIO, or Document, optional
            The PDF to open. If a Document, it is borrowed (not disposed with
            this facade). If omitted, a new empty facade is created; call
            bind_pdf() later.
        password : str, optional
            Password for an encrypted *source*. Ignored if source is a Document.
        """
        super().__init__()
        if source is not None:
            self.bind_pdf(source, password)

    #: The ``/Info`` keys this facade names, by property.
    _KEYS: ClassVar[dict[str, str]] = {
        "title": "Title",
        "author": "Author",
        "subject": "Subject",
        "keywords": "Keywords",
        "creator": "Creator",
        "producer": "Producer",
        "creation_date": "CreationDate",
        "mod_date": "ModDate",
    }

    def get_meta_info(self, name: str, default: str | None = None) -> str | None:
        """One ``/Info`` entry by its own key, or *default*."""
        return self.document.info.get(str(name), default)

    def set_meta_info(self, name: str, value: str | None) -> None:
        """Set one ``/Info`` entry; ``None`` removes it."""
        info = dict(self.document.info)
        if value is None:
            info.pop(str(name), None)
        else:
            info[str(name)] = str(value)
        self.document.info = info

    def clear_meta_info(self) -> None:
        """Remove every ``/Info`` entry."""
        self.document.info = {}

    @property
    def meta_info(self) -> dict[str, str]:
        """Every ``/Info`` entry, as a plain dictionary."""
        return dict(self.document.info)

    @property
    def number_of_pages(self) -> int:
        """How many pages the document has."""
        return len(self.document.pages)

    @property
    def is_encrypted(self) -> bool:
        """Whether the document is still locked -- see ``Document.is_encrypted``."""
        return bool(self.document.is_encrypted)

    #: ``PdfFileInfo.IsPasswordProtected`` in the ported API, same answer.
    is_password_protected = is_encrypted

    @property
    def pdf_version(self) -> str:
        """The version in the file's header, e.g. ``"1.7"``."""
        return self.document.version

    def get_page_width(self, page_number: int) -> float:
        """The width of a page in points, from its media box."""
        return self.document._page_at(self._page_index(page_number)).size.width

    def get_page_height(self, page_number: int) -> float:
        """The height of a page in points, from its media box."""
        return self.document._page_at(self._page_index(page_number)).size.height

    def get_page_rotation(self, page_number: int) -> int:
        """A page's clockwise rotation in degrees."""
        return self.document._page_at(self._page_index(page_number)).rotation

    def get_page_box(self, page_number: int, boundary: str = "MediaBox"):
        """One of a page's five boxes, as ``(x0, y0, x1, y1)``."""
        return self.document._page_at(self._page_index(page_number)).get_box(boundary)

    def get_document_privilege(self) -> DocumentPrivilege:
        """Get the PDF document privilege settings.

        Returns:
            A DocumentPrivilege object with the document's actual permissions.
        """
        self._ensure_not_disposed()
        permissions = self.document.permissions
        return DocumentPrivilege(permissions=permissions)


def _info_property(key: str) -> property:
    """A property over one ``/Info`` entry."""

    def getter(self: PdfFileInfo) -> str | None:
        return self.document.info.get(key)

    def setter(self: PdfFileInfo, value: str | None) -> None:
        self.set_meta_info(key, value)

    return property(getter, setter, doc=f"The document's ``/{key}`` entry.")


for _name, _key in PdfFileInfo._KEYS.items():
    setattr(PdfFileInfo, _name, _info_property(_key))
del _name, _key


class PdfFileSecurity(_BoundFacade):
    """Passwords and permissions on the bound document.

    Each operation changes the document and answers ``True`` or ``False``;
    :meth:`save` writes the result::

        security = PdfFileSecurity()
        security.bind_pdf("report.pdf")
        security.encrypt_file("user", "owner")
        security.save("protected.pdf")
    """

    _what = "PdfFileSecurity"

    def encrypt_file(
        self,
        user_password: str = "",
        owner_password: str | None = None,
        permissions: int | Permissions | DocumentPrivilege = -4,
        key_size: KeySize | None = None,
        algorithm: str | Algorithm = "AES-256",
    ) -> bool:
        """Apply the standard security handler. See ``Document.encrypt``.

        Parameters
        ----------
        user_password : str
            Password required to open the document.
        owner_password : str, optional
            Password required to change security settings. Defaults to the
            user password if omitted.
        permissions : int, Permissions, or DocumentPrivilege
            What a reader may then do, as a ``/P`` word (ISO 32000-1 Table 22).
            A raw signed integer still works; build one by name with
            :class:`~aspose_pdf.permissions.Permissions` -- ``Permissions.denying("copy")``,
            ``Permissions.allowing("print", "print_high_resolution")`` -- which
            keeps the reserved bits as the standard requires, where ORing the
            bit values together by hand clears them. Defaults to
            :meth:`Permissions.all` (``-4``), every permission granted.
            A :class:`~aspose_pdf.facades.DocumentPrivilege` instance is also
            accepted.
        key_size : KeySize, optional
            Encryption key size. One of :class:`~aspose_pdf.facades.KeySize.x40`,
            :class:`~aspose_pdf.facades.KeySize.x128`, or :class:`~aspose_pdf.facades.KeySize.x256`.
            If provided, overrides the default algorithm selection based on key size.
        algorithm : str or Algorithm
            Encryption algorithm. One of ``"AES-256"`` (the default), ``"AES-128"``,
            ``"RC4"`` (128-bit), or ``"RC4-40"`` (40-bit). Alternatively, pass
            :class:`~aspose_pdf.facades.Algorithm.AES` or :class:`~aspose_pdf.facades.Algorithm.RC4`.

        Notes
        -----
        The *permissions* and *key_size* parameters are positional to match the
        Aspose.PDF for Python via .NET API. The *algorithm* parameter may be passed
        as a keyword argument after the positional arguments.
        """
        self._ensure_not_disposed()
        self._operation_start()
        try:
            # Handle KeySize and Algorithm enums for compatibility
            # Algorithm.AES and Algorithm.RC4 are class attributes with string values
            # KeySize.x40, x128, x256 are class attributes with integer values
            if key_size is not None:
                # KeySize takes precedence for determining encryption strength
                # Check if algorithm is an Algorithm class attribute (AES or RC4)
                if algorithm in (Algorithm.AES, Algorithm.RC4):
                    algo_str = algorithm
                else:
                    algo_str = algorithm
                # Determine the algorithm string based on key_size and algorithm
                if key_size == KeySize.x40:
                    algorithm = "RC4-40"
                elif key_size == KeySize.x128:
                    if algorithm in (Algorithm.RC4, "RC4"):
                        algorithm = "RC4"
                    elif algorithm in (Algorithm.AES, "AES"):
                        algorithm = "AES-128"
                    else:
                        algorithm = "AES-128"
                elif key_size == KeySize.x256:
                    algorithm = "AES-256"
                else:
                    algorithm = algo_str if isinstance(algo_str, str) else "AES-256"
            elif algorithm in (Algorithm.AES, Algorithm.RC4):
                # Algorithm enum provided without KeySize
                if algorithm == Algorithm.AES:
                    algorithm = "AES-256"
                else:  # RC4
                    algorithm = "RC4"

            self.document.encrypt(
                user_password,
                owner_password or user_password,
                permissions=permissions,
                algorithm=algorithm,
            )
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)

    def decrypt_file(self, password: str | None = None) -> bool:
        """Take the protection off, given a password the document accepts.

        Unconditional, as the low-code ``Decryptor`` is and for the same reason:
        ``Document.is_encrypted`` is about being *locked*, and a document opened
        with its password is not.
        """
        self._ensure_not_disposed()
        self._operation_start()
        try:
            self.document.decrypt(
                self._password if password is None else password
            )
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)

    def change_password(
        self,
        old_password: str,
        new_user_password: str = "",
        new_owner_password: str | None = None,
        *,
        permissions: int | Permissions | None = None,
        algorithm: str | None = None,
    ) -> bool:
        """Replace the passwords, given one that opens the document now.

        *permissions*, when given, takes a raw ``/P`` or a
        :class:`~aspose_pdf.permissions.Permissions`; ``None`` keeps the ones
        the document has.
        """
        self._ensure_not_disposed()
        self._operation_start()
        try:
            extra: dict[str, Any] = {}
            if permissions is not None:
                extra["permissions"] = permissions
            if algorithm is not None:
                extra["algorithm"] = algorithm
            self.document.change_passwords(
                old_password, new_user_password, new_owner_password, **extra
            )
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)

    def set_privilege(
        self,
        user_password: str | DocumentPrivilege = "",
        owner_password: str | None = None,
        privilege: DocumentPrivilege | None = None,
    ) -> bool:
        """Set PDF file security with the given privileges.

        This method can be called in two ways:

        1. ``set_privilege(privilege)`` - Sets PDF file security with empty
           user/owner passwords. The owner password will be added by a random string.
        2. ``set_privilege(user_password, owner_password, privilege)`` - Sets PDF
           file security with the given user and owner passwords.

        Parameters
        ----------
        user_password : str or DocumentPrivilege
            If a DocumentPrivilege is passed as the first argument, the method
            will use empty passwords. Otherwise, this is the user password string.
        owner_password : str, optional
            The owner password. Required when user_password is a string.
            If omitted when user_password is a string, defaults to user_password.
        privilege : DocumentPrivilege, optional
            The privilege settings to apply. Required when user_password is a string.

        Returns
        -------
        bool
            ``True`` if the operation succeeded, ``False`` otherwise.

        Raises
        ------
        AsposePdfException
            If the method is called with invalid arguments.

        Notes
        -----
        When called with a single DocumentPrivilege argument, the owner password
        will be generated automatically as a random string.
        """
        self._ensure_not_disposed()
        self._operation_start()

        # Check if first argument is a DocumentPrivilege (no-password form)
        if isinstance(user_password, DocumentPrivilege):
            privilege = user_password
            user_password = ""
            owner_password = None

        # Validate arguments
        if not isinstance(user_password, str):
            raise AsposePdfException(
                "user_password must be a string or DocumentPrivilege"
            )

        if privilege is None:
            raise AsposePdfException("privilege argument is required")

        try:
            # Convert DocumentPrivilege to Permissions
            permissions = privilege._get_permissions()

            # Generate owner password if not provided
            if owner_password is None:
                import secrets
                # Generate a random owner password as the .NET version does
                owner_password = secrets.token_urlsafe(16)

            # Apply the privileges using encrypt_file
            result = self.encrypt_file(
                user_password=str(user_password),
                owner_password=owner_password,
                permissions=permissions,
            )
            return result
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)


    @property
    def permissions(self) -> Permissions:
        """What a reader may do with the bound document (Table 22).

        A :class:`~aspose_pdf.permissions.Permissions`, so
        ``security.permissions.can_copy`` answers directly; it is still the
        ``int`` the raw ``/P`` was.
        """
        return self.document.permissions

    def get_encryption_info(self) -> dict[str, Any] | None:
        """Describe the encryption state of the bound document.

        Returns
        -------
        dict or None
            ``None`` if the document is not encrypted. Otherwise a dictionary
            with keys:

            * ``algorithm`` (str): The encryption algorithm, one of
              ``"RC4"``, ``"AES-128"``, ``"AES-256"``.
            * ``has_user_password`` (bool): ``True`` if the document has a
              user password set.
            * ``has_owner_password`` (bool): ``True`` if the document has an
              owner password set.
            * ``permissions`` (int): The raw ``/P`` value (Table 22).
            * ``key_length`` (int): The encryption key length in bits, or ``0``
              if unknown.

            If the encryption dictionary exists but is malformed,
            :exc:`~aspose_pdf.exceptions.PdfValidationException` is raised.
        """
        self._ensure_not_disposed()
        engine_pdf = self.document._engine_pdf
        if engine_pdf is None:
            raise AsposePdfException("No document is bound")

        # Check if the document was ever encrypted
        # Use _original_encrypted which is set even after decryption
        # _original_encrypted is None for files that were never encrypted
        was_encrypted = (
            self.document.is_encrypted
            or engine_pdf._original_encrypted is True
        )
        if not was_encrypted:
            return None

        from aspose_pdf.engine.cos import PdfDictionary, PdfName, PdfNumber, PdfString

        # Get the encryption dictionary from the engine's document
        # The Encrypt dictionary may still be accessible even after decryption
        enc_ref = engine_pdf._cos_doc.trailer.mapping.get(PdfName("Encrypt"))
        enc = engine_pdf._resolve(enc_ref)

        # If the Encrypt entry was removed (document was decrypted), we still have
        # access to the encryption_algorithm and P values that were stored
        # For U and O, we need to extract them from the encryption dictionary
        # if it still exists, or use a heuristic based on the algorithm type
        if not isinstance(enc, PdfDictionary):
            # The Encrypt entry was removed after decryption
            # We have stored algorithm and P, and U/O should be stored
            algorithm = engine_pdf.encryption_algorithm
            key_length = self._get_key_length_from_algorithm(algorithm)
            permissions = self.permissions

            # Use the stored U and O values
            has_user_password = engine_pdf.U is not None
            has_owner_password = engine_pdf.O is not None

            return {
                "algorithm": algorithm,
                "has_user_password": has_user_password,
                "has_owner_password": has_owner_password,
                "permissions": int(permissions),
                "key_length": key_length,
            }

        # Validate encryption dictionary structure
        # Required keys for a valid encryption dictionary
        required_keys = [PdfName("Filter"), PdfName("V"), PdfName("R")]
        for key in required_keys:
            if key not in enc.mapping:
                raise PdfValidationException(
                    f"The encryption dictionary is malformed: missing required key {key.name}"
                )

        # Extract algorithm name by parsing the encryption dictionary
        # (mimicking the engine's encryption_algorithm_name method)
        algorithm = self._extract_encryption_algorithm(enc, engine_pdf)

        # Determine key length based on algorithm and /Length entry
        key_length = 0
        length_obj = enc.mapping.get(PdfName("Length"))
        if isinstance(length_obj, PdfNumber):
            raw_bits = int(length_obj.value)
            # For AES encryption (/V >= 4), /Length is in bits
            # For RC4 encryption (/V < 4), /Length might be in bytes
            # Check /V to determine the units
            v = enc.mapping.get(PdfName("V"))
            v_int = engine_pdf._get_number(v)
            if v_int is not None and v_int >= 4:
                # AES encryption: /Length is already in bits
                key_length = raw_bits
            elif raw_bits > 40:
                # RC4: /Length might be in bytes
                key_length = raw_bits * 8
            else:
                # RC4: /Length is in bits
                key_length = raw_bits
        else:
            # Derive key length from algorithm
            key_length = self._get_key_length_from_algorithm(algorithm)

        # Check for user and owner password presence
        # U and O should be at least 16 bytes for standard encryption
        u_val = enc.mapping.get(PdfName("U"))
        o_val = enc.mapping.get(PdfName("O"))

        has_user_password = False
        has_owner_password = False

        def check_password_entry(val: Any) -> bool:
            """Check if a U/O entry indicates a password is set."""
            if not isinstance(val, PdfString):
                return False
            raw = val.value
            if isinstance(raw, str):
                raw = raw.encode("latin-1")
            return len(raw) >= 16

        if u_val is not None:
            has_user_password = check_password_entry(u_val)

        if o_val is not None:
            has_owner_password = check_password_entry(o_val)

        # Get permissions
        permissions = self.permissions

        return {
            "algorithm": algorithm,
            "has_user_password": has_user_password,
            "has_owner_password": has_owner_password,
            "permissions": int(permissions),
            "key_length": key_length,
        }

    @staticmethod
    def _extract_encryption_algorithm(enc: Any, engine: Any) -> str:
        """Extract the encryption algorithm from the encryption dictionary."""
        from aspose_pdf.engine.cos import PdfDictionary, PdfName, PdfNumber

        if not isinstance(enc, PdfDictionary):
            return "AES-256"

        filt = engine._get_name(enc.mapping.get(PdfName("Filter")))
        if filt is not None and filt not in ("Standard", "Adobe.PubSec"):
            return "AES-256"

        v = engine._get_number(enc.mapping.get(PdfName("V")))
        r_obj = engine._resolve(enc.mapping.get(PdfName("R")))
        r: int | None = None
        if isinstance(r_obj, PdfNumber):
            r = int(r_obj.value)
        v_int = int(v) if v is not None else (5 if (r or 0) >= 5 else 0)

        if v_int < 4:
            return "RC4"

        # For crypt filter methods
        cfm = None
        stmf = engine._get_name(enc.mapping.get(PdfName("StmF")))
        if stmf is not None and stmf != "Identity":
            cf = engine._resolve(enc.mapping.get(PdfName("CF")))
            if isinstance(cf, PdfDictionary):
                crypt_filter = engine._resolve(cf.mapping.get(PdfName(stmf)))
                if isinstance(crypt_filter, PdfDictionary):
                    cfm = engine._get_name(crypt_filter.mapping.get(PdfName("CFM")))

        if cfm == "V2":
            return "RC4"
        if cfm == "AESV2":
            return "AES-128"
        if cfm == "AESV3":
            return "AES-256"
        if cfm == "None":
            return "Identity"
        if v_int >= 5 or (r or 0) >= 5:
            return "AES-256"
        return "AES-128"

    @staticmethod
    def _get_key_length_from_algorithm(algorithm: str) -> int:
        """Return the key length in bits for a given algorithm."""
        if "AES-256" in algorithm:
            return 256
        elif "AES-128" in algorithm:
            return 128
        elif "RC440" in algorithm or "RC4-40" in algorithm:
            return 40
        elif "RC4" in algorithm:
            # RC4 is 128-bit
            return 128
        return 0


class PdfBookmarkEditor(_BoundFacade):
    """The document's outline, as the ported API edits it.

    Page numbers are 1-based; :class:`~aspose_pdf.outlines.OutlineItem` is what
    the entries are, so a bookmark's colour, open state and target are available
    on the items themselves.
    """

    _what = "PdfBookmarkEditor"

    def extract_bookmarks(self, *, nested: bool = True) -> list[Any]:
        """Every top-level bookmark, with its children (``nested=False`` flattens)."""
        items = list(self.document.outlines)
        if nested:
            return items

        flat: list[Any] = []

        def walk(entries: list[Any]) -> None:
            for entry in entries:
                flat.append(entry)
                walk(entry.children)

        walk(items)
        return flat

    def create_bookmark_of_page(
        self, title: str, page_number: int, **options: Any
    ) -> Any:
        """Add a top-level bookmark pointing at one page, and return it."""
        from aspose_pdf.outlines import OutlineItem

        index = self._page_index(page_number)
        return self.document.outlines.add(OutlineItem(title, index + 1, **options))

    def create_bookmarks(self, titles: Any) -> list[Any]:
        """Add a bookmark per ``(title, page_number)`` pair, in order."""
        created = []
        for title, page_number in titles:
            created.append(self.create_bookmark_of_page(title, page_number))
        return created

    def delete_bookmarks(self, title: str | None = None) -> int:
        """Delete every bookmark, or the top-level ones titled *title*.

        Returns how many were removed.
        """
        outlines = self.document.outlines
        if title is None:
            removed = len(outlines)
            outlines.clear()
            return removed
        doomed = [item for item in outlines if item.title == title]
        for item in doomed:
            outlines.remove(item)
        return len(doomed)

    def modify_bookmarks(self, s_title: str, d_title: str) -> None:
        """Rename all bookmarks whose title exactly matches *s_title* to *d_title*.

        The change is applied recursively to all levels of the outline tree.
        The bookmark's destination, style, and children are preserved.
        No error is raised if *s_title* is not found.

        Raises
        ------
        TypeError
            If *s_title* or *d_title* is not a string.
        """
        if not isinstance(s_title, str):
            raise TypeError(f"s_title must be a string, got {type(s_title).__name__}")
        if not isinstance(d_title, str):
            raise TypeError(f"d_title must be a string, got {type(d_title).__name__}")

        outlines = self.document.outlines

        def walk(entries: list[Any]) -> None:
            for entry in entries:
                if entry.title == s_title:
                    entry.title = d_title
                walk(entry.children)

        walk(list(outlines))


class PdfAnnotationEditor(_BoundFacade):
    """Reading, deleting and flattening annotations across pages.

    Page numbers are 1-based. The annotations themselves are the typed classes of
    :mod:`aspose_pdf.annotations`, so each one's own entries are available on it.
    """

    _what = "PdfAnnotationEditor"

    def extract_annotations(
        self,
        page_numbers: Any = None,
        subtypes: Any = None,
    ) -> list[Any]:
        """Every annotation on the pages named, optionally of certain subtypes."""
        wanted = None
        if subtypes is not None:
            wanted = {str(subtype).lstrip("/") for subtype in subtypes}
        found: list[Any] = []
        for index in self._page_indices(page_numbers):
            for annotation in self.document._page_at(index).annotations:
                if wanted is None or annotation.subtype in wanted:
                    found.append(annotation)
        return found

    def delete_annotations(
        self,
        subtype: Any = None,
        page_numbers: Any = None,
    ) -> int:
        """Delete annotations on the pages named; ``subtype`` narrows to one kind.

        Returns how many were deleted.
        """
        wanted = None if subtype is None else str(subtype).lstrip("/")
        deleted = 0
        for index in self._page_indices(page_numbers):
            annotations = self.document._page_at(index).annotations
            if wanted is None:
                deleted += len(annotations)
                annotations.clear()
                continue
            # Last first, so an index is never shifted before it is used.
            for position in range(len(annotations) - 1, -1, -1):
                if annotations[position].subtype == wanted:
                    annotations.delete(position)
                    deleted += 1
        return deleted

    def generate_appearances(self, *, force: bool = False) -> int:
        """Synthesise the missing ``/AP /N`` appearances. See ``Document``."""
        return self.document.generate_appearances(force=force)

    def flatten_annotations(self) -> bool:
        """Bake annotations -- and form fields -- into the page content."""
        self._ensure_not_disposed()
        self._operation_start()
        try:
            self.document._api_flatten()
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)


class PdfFileStamp(_BoundFacade):
    """Stamps, running heads and page numbers on the bound document.

    A header or a footer is a text stamp aligned to the top or the bottom of the
    page, which is what one is; :meth:`add_stamp` takes any
    :class:`~aspose_pdf.stamps.Stamp`, a :class:`~aspose_pdf.stamps.PageStamp`
    included, so a letterhead goes on through here too. Page numbers are 1-based.
    """

    _what = "PdfFileStamp"

    # Position constants for add_page_number
    POS_BOTTOM_LEFT = "POS_BOTTOM_LEFT"
    POS_BOTTOM_RIGHT = "POS_BOTTOM_RIGHT"
    POS_TOP_LEFT = "POS_TOP_LEFT"
    POS_TOP_RIGHT = "POS_TOP_RIGHT"
    POS_UPPER_RIGHT = "POS_UPPER_RIGHT"
    POS_TOP_CENTER = "POS_TOP_CENTER"
    POS_BOTTOM_CENTER = "POS_BOTTOM_CENTER"
    POS_CENTER = "POS_CENTER"

    def add_stamp(self, stamp: Any, page_numbers: Any = None) -> bool:
        """Put *stamp* on the pages named, or on every page."""
        self._ensure_not_disposed()
        self._operation_start()
        try:
            self.document._api_add_stamp(stamp, self._page_indices(page_numbers))
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)

    def add_header(
        self,
        text: str | FormattedText,
        font_size: float = 10.0,
        margin: float = 18.0,
        page_numbers: Any = None,
        **options: Any,
    ) -> bool:
        """Put *text* along the top of the pages named.

        Overloads:
            add_header(text)
            add_header(text, font_size)
            add_header(text, font_size, margin)
            add_header(text, font_size, margin, page_numbers)

        Args:
            text: The header text as a string, or a FormattedText object.
            font_size: Font size in points. Defaults to 10.0.
            margin: Margin from top edge in points. Defaults to 18.0.
            page_numbers: Pages to stamp, or ``None`` for all pages.
            **options: Additional stamp options.
        """
        if isinstance(text, FormattedText):
            text_value = text._text
        else:
            text_value = text
        return self._running_text(
            text_value, "Top", font_size, margin, page_numbers, options
        )

    def add_footer(
        self,
        text: str | FormattedText,
        font_size: float = 10.0,
        margin: float = 18.0,
        page_numbers: Any = None,
        **options: Any,
    ) -> bool:
        """Put *text* along the bottom of the pages named.

        Overloads:
            add_footer(text)
            add_footer(text, font_size)
            add_footer(text, font_size, margin)
            add_footer(text, font_size, margin, page_numbers)

        Args:
            text: The footer text as a string, or a FormattedText object.
            font_size: Font size in points. Defaults to 10.0.
            margin: Margin from bottom edge in points. Defaults to 18.0.
            page_numbers: Pages to stamp, or ``None`` for all pages.
            **options: Additional stamp options.
        """
        if isinstance(text, FormattedText):
            text_value = text._text
        else:
            text_value = text
        return self._running_text(
            text_value, "Bottom", font_size, margin, page_numbers, options
        )

    def add_page_number(
        self,
        template: Any = "{page}",
        *args: Any,
        starting_number: int = 1,
        font_size: float = 10.0,
        margin: float = 18.0,
        page_numbers: Any = None,
        **options: Any,
    ) -> bool:
        """Number pages with ``{page}``, ``{total}`` and the PDF's ``{label}``.

        The ``template`` may contain ``#`` which will be replaced with the page
        number, or ``{page}`` and ``{total}`` placeholders. The page number is
        placed at the bottom of the page, centered horizontally, unless ``x``
        and ``y`` coordinates are provided.

        Overloads:
            add_page_number(template)
            add_page_number(template, x, y)
            add_page_number(template, position, left_margin, right_margin, top_margin, bottom_margin)
            add_page_number(template, position)

        Args:
            template: Page number format string with ``#`` or ``{page}`` placeholder.
            x: X coordinate for page number placement (optional).
            y: Y coordinate for page number placement (optional).
            position: Position constant (``POS_BOTTOM_LEFT``, ``POS_BOTTOM_RIGHT``,
                ``POS_TOP_LEFT``, ``POS_TOP_RIGHT``, ``POS_UPPER_RIGHT``, ``POS_TOP_CENTER``, ``POS_BOTTOM_CENTER``
                or ``POS_CENTER``) when using position-based placement.
            left_margin, right_margin, top_margin, bottom_margin: Margins for
                position-based placement.
            starting_number: First page number to use. Defaults to 1.
            font_size: Font size in points. Defaults to 10.0.
            margin: Margin from page edge in points. Defaults to 18.0.
            page_numbers: Pages to stamp, or ``None`` for all pages.
            **options: Additional stamp options (``vertical_alignment``,
                ``horizontal_alignment``, etc.).

        Returns:
            ``True`` on success, ``False`` on failure.

        Raises:
            TypeError: If arguments do not match any supported overload.
        """
        from aspose_pdf.stamps import PageNumberStamp

        # Detect calling pattern based on positional arguments
        # The method signature allows: (template), (template, x, y), or (template, position, ...)

        # Extract known parameters from options (may override defaults)
        starting_number = options.pop("starting_number", starting_number)
        font_size = options.pop("font_size", font_size)
        margin = options.pop("margin", margin)
        page_numbers = options.pop("page_numbers", page_numbers)

        # Replace # with {page} for .NET API compatibility
        # # is the .NET placeholder, {page} is the FOSS placeholder
        # Use value from options if provided, otherwise use template
        text_value = options.pop("value", template)
        value = text_value.replace("#", "{page}")

        # args contains: (x, y) for coordinates, or (position, *margins) for position-based
        # Determine which pattern we have based on types
        num_args = len(args)

        # Determine if we're using coordinates or position-based placement
        # Position constants start with "POS_" and x, y are numeric
        if num_args >= 2 and not isinstance(args[0], str):
            # Coordinate-based placement: add_page_number(template, x, y)
            # Only accept exactly 2 coordinate arguments
            if num_args != 2:
                raise TypeError(
                    "add_page_number() with coordinates expects (template, x, y)"
                )
            # args[0] and args[1] are numeric coordinates
            x_indent = float(args[0])
            y_indent = float(args[1])
            vertical_alignment = options.pop("vertical_alignment", "Bottom")
            stamp = PageNumberStamp(
                value=value,
                starting_number=int(starting_number),
                font_size=float(font_size),
                vertical_alignment=vertical_alignment,
                x_indent=x_indent,
                y_indent=y_indent,
                **options,
            )
            return self.add_stamp(stamp, page_numbers)
        elif num_args >= 1 and isinstance(args[0], str):
            # Position-based placement: args[0] is a position string
            position = args[0]
            # Only accept exactly 1 (position only) or 5 (position + 4 margins) extra args
            if num_args == 1:
                # position only - use defaults for all margins
                left_margin = 0.0
                right_margin = 0.0
                top_margin = 0.0
                bottom_margin = 0.0
            elif num_args == 5:
                # template + position + left + right + top + bottom
                left_margin = float(args[1])
                right_margin = float(args[2])
                top_margin = float(args[3])
                bottom_margin = float(args[4])
            else:
                raise TypeError(
                    "add_page_number() with position expects (template, position) or "
                    "(template, position, left, right, top, bottom)"
                )

            # Determine alignment based on position
            h_align, v_align = self._position_to_alignment(position)

            # Calculate indents based on margins
            # left_margin moves content right from left edge, right_margin moves left from right edge
            # top_margin moves down from top edge, bottom_margin moves up from bottom edge
            x_indent = float(left_margin)
            # For right alignment, x_indent should be negative (move left from right edge)
            if h_align == "Right":
                x_indent = -float(right_margin)
            elif h_align == "Center":
                # Center: use average of left and right margins
                x_indent = (float(left_margin) - float(right_margin)) / 2

            y_indent = -float(top_margin) if v_align == "Top" else float(bottom_margin)
            # For bottom alignment, y_indent is already positive (move up from bottom)
            # For top alignment, y_indent is negative (move down from top)

            stamp = PageNumberStamp(
                value=value,
                starting_number=int(starting_number),
                font_size=float(font_size),
                horizontal_alignment=h_align,
                vertical_alignment=v_align,
                x_indent=x_indent,
                y_indent=y_indent,
                **options,
            )
            return self.add_stamp(stamp, page_numbers)
        elif num_args == 0:
            # Simple placement: add_page_number(template)
            # Default: centered at bottom with margin
            indent = -float(margin) if options.get("vertical_alignment", "Bottom") == "Top" else float(margin)
            stamp = PageNumberStamp(
                value=value,
                starting_number=int(starting_number),
                font_size=float(font_size),
                vertical_alignment=options.pop("vertical_alignment", "Bottom"),
                y_indent=indent,
                **options,
            )
            return self.add_stamp(stamp, page_numbers)
        else:
            # Unsupported combination
            raise TypeError(
                "add_page_number() expects (template), (template, x, y), "
                "(template, position), or (template, position, left, right, top, bottom)"
            )

    def _position_to_alignment(self, position: str) -> tuple[str, str]:
        """Convert position constant to horizontal/vertical alignment."""
        alignments = {
            "POS_BOTTOM_LEFT": ("Left", "Bottom"),
            "POS_BOTTOM_RIGHT": ("Right", "Bottom"),
            "POS_TOP_LEFT": ("Left", "Top"),
            "POS_TOP_RIGHT": ("Right", "Top"),
            "POS_UPPER_RIGHT": ("Right", "Top"),
            "POS_TOP_CENTER": ("Center", "Top"),
            "POS_BOTTOM_CENTER": ("Center", "Bottom"),
            "POS_CENTER": ("Center", "Center"),
        }
        if position not in alignments:
            raise ValueError(f"Unknown position '{position}'. Valid positions: {', '.join(alignments.keys())}")
        return alignments[position]

    def _running_text(
        self,
        text: str,
        edge: str,
        font_size: float,
        margin: float,
        page_numbers: Any,
        options: dict[str, Any],
    ) -> bool:
        """A header or a footer: a text stamp pinned to one edge of the page."""
        from aspose_pdf.stamps import TextStamp

        # The indent is measured from the edge the stamp is aligned to, so a
        # header moves *down* from the top and a footer *up* from the bottom.
        y_indent = options.pop("y_indent", -float(margin) if edge == "Top" else float(margin))
        stamp = TextStamp(
            value=text,
            font_size=font_size,
            vertical_alignment=edge,
            y_indent=y_indent,
            **options,
        )
        return self.add_stamp(stamp, page_numbers)


class PdfPageEditor(_BoundFacade):
    """Turning, resizing, moving and removing pages. Page numbers are 1-based."""

    _what = "PdfPageEditor"

    def rotate(
        self,
        degrees: int,
        page_numbers: Any = None,
        *,
        relative: bool = True,
    ) -> bool:
        """Turn the pages named by *degrees*, added to what each already says."""
        self._ensure_not_disposed()
        self._operation_start()
        try:
            for index in self._page_indices(page_numbers):
                page = self.document._page_at(index)
                page.rotation = page.rotation + degrees if relative else degrees
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)

    def resize(
        self,
        page_size: Any,
        page_numbers: Any = None,
        *,
        scale_content: bool = False,
        mode: str = "fit",
    ) -> bool:
        """Give the pages named a new size, keeping each box's origin.

        By default the **sheet** changes and the drawing stays where it was, so
        a smaller sheet crops it -- which is what this has always done. With
        *scale_content* the drawing is scaled onto the new sheet instead, in the
        *mode* :meth:`aspose_pdf.pages.Page.resize` describes.
        """
        self._ensure_not_disposed()
        self._operation_start()
        try:
            for index in self._page_indices(page_numbers):
                page = self.document._page_at(index)
                if scale_content:
                    page.resize(page_size, mode=mode)
                else:
                    page.size = page_size
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)

    def crop(self, rect: Any, page_numbers: Any = None) -> bool:
        """Set the crop box of the pages named to ``(x0, y0, x1, y1)``."""
        self._ensure_not_disposed()
        self._operation_start()
        try:
            for index in self._page_indices(page_numbers):
                self.document._page_at(index).crop_box = rect
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)

    def get_page_rotation(self, page: int) -> int:
        """A page's clockwise rotation in degrees: 0, 90, 180, or 270.

        Page numbers are 1-based.
        """
        self._ensure_not_disposed()
        if self._document is None:
            raise PdfValidationException("No document is bound")
        try:
            index = self._page_index(page)
        except AsposePdfException as exc:
            raise ValueError(str(exc)) from exc
        return int(self.document._page_at(index).rotation)

    def move_page(self, page_number: int, new_position: int) -> bool:
        """Move a page to *new_position* (1-based), shifting the rest along."""
        self._ensure_not_disposed()
        self._operation_start()
        try:
            pages = self.document.pages
            index = self._page_index(page_number)
            count = len(pages)
            target = int(new_position)
            if target < 1 or target > count:
                raise AsposePdfException(
                    f"Position {target} is outside this document's {count} pages"
                )
            destination = target - 1
            if destination == index:
                return True
            # Copied in, then the original dropped: the copy carries the page's
            # resources, boxes, rotation and annotations with it. Moving a page
            # *forward* inserts one place beyond the destination, because dropping
            # the original then shifts everything after it back by one -- insert at
            # the destination itself and the page lands one short of where it was
            # asked for.
            if destination > index:
                pages.insert(destination + 2, pages[index + 1])
                pages.delete(index + 1)
            else:
                pages.insert(destination + 1, pages[index + 1])
                pages.delete(index + 2)
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)

    def delete_pages(self, page_numbers: Any) -> bool:
        """Delete the pages named."""
        self._ensure_not_disposed()
        self._operation_start()
        try:
            indices = sorted(set(self._page_indices(page_numbers)), reverse=True)
            if len(indices) >= len(self.document.pages):
                raise AsposePdfException(
                    "Removing every page would leave no document behind"
                )
            for index in indices:
                self.document.pages.delete((index) + 1)
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)


class PdfXmpMetadata(_BoundFacade):
    """The document's XMP packet, read and written by prefix and name.

    ``aspose_pdf.xmp`` is the full data model; this is the two operations ported
    code uses most::

        xmp = PdfXmpMetadata()
        xmp.bind_pdf("report.pdf")
        xmp.set_value("dc", "title", "Quarterly report")
        xmp.save("report.pdf")
    """

    _what = "PdfXmpMetadata"

    @property
    def packet(self) -> Any:
        """The :class:`~aspose_pdf.xmp.XmpPacket` itself."""
        return self.document.xmp_metadata

    def get_value(self, prefix: str, name: str, default: Any = None) -> Any:
        """One XMP property's value, by namespace prefix (or URI) and name.

        A **language alternative** -- which is what ``dc:title`` and
        ``dc:description`` are -- reads as its default text rather than as the
        array it is written as, and a plain array as a list of its values. The
        field itself, qualifiers and all, is one line away through
        :attr:`packet`.
        """
        packet = self.packet
        field = packet.get(prefix, name)
        if field is None:
            return default
        text = packet.get_localized_text(prefix, name)
        if text is not None:
            return text
        values = packet.get_array(prefix, name)
        if values is not None:
            return values
        return getattr(field, "value", field)

    def set_value(self, prefix: str, name: str, value: Any, *, uri: str = "") -> None:
        """Set one XMP property, and write the packet back to the document."""
        from aspose_pdf.xmp import NamespaceProvider

        packet = self.packet
        packet.set_value(prefix, name, value, uri=uri)
        # Ensure the packet has a namespace_provider and register the prefix->uri mapping
        # Only register if prefix is non-empty to preserve existing behavior for empty-prefix calls
        if uri and packet.namespace_provider is None:
            packet.namespace_provider = NamespaceProvider(include_defaults=True)
        if uri and prefix and packet.namespace_provider is not None:
            packet.namespace_provider.register(prefix, uri)
        self.document.xmp_metadata = packet

    def get_prefix_by_namespace_uri(self, namespace_uri: str) -> str:
        """Return the prefix bound to *namespace_uri*, or an empty string if unknown."""
        if not namespace_uri:
            return ""
        provider = self.packet.namespace_provider
        # Try the packet's provider first (includes custom registrations)
        if provider is not None:
            result = provider.get_prefix(namespace_uri)
            if result:
                return result
        # Fall back to standard XMP namespaces
        from aspose_pdf.engine.data.xmp import _STANDARD_URI_TO_PREFIX
        return _STANDARD_URI_TO_PREFIX.get(namespace_uri, "")

    def sync_from_info(self) -> None:
        """Copy the ``/Info`` entries into the XMP packet (``Document.sync_metadata``)."""
        self.document.sync_metadata(direction="info_to_xmp")

    def sync_to_info(self) -> None:
        """Copy the XMP packet's values into the ``/Info`` dictionary."""
        self.document.sync_metadata(direction="xmp_to_info")


class PdfConverter(_BoundFacade):
    """Rendering the bound document's pages, one image at a time.

    The ported shape: :meth:`do_convert` renders, then :meth:`has_next_image` and
    :meth:`get_next_image` walk the results. Page numbers are 1-based.
    """

    _what = "PdfConverter"

    def __init__(self) -> None:
        super().__init__()
        self._images: list[bytes] = []
        self._image_index = 0
        self._dpi: float = 150.0

    @property
    def resolution(self) -> float:
        """The resolution pages are rendered at, in dots per inch."""
        return self._dpi

    @resolution.setter
    def resolution(self, value: float) -> None:
        dpi = float(value)
        if dpi <= 0:
            raise AsposePdfException("A resolution must be above zero")
        self._dpi = dpi

    def do_convert(
        self,
        page_numbers: Any = None,
        *,
        image_format: str = "png",
        quality: int = 85,
        mode: str = "rgb",
        lossless: bool = False,
        method: int = 4,
        threshold: int = 128,
        dither: bool = False,
    ) -> bool:
        """Render pages as PNG/JPEG/TIFF or optional WebP for ``get_next_image``.

        ``lossless`` and ``method`` apply to WebP only; ``quality`` applies to
        JPEG/WebP. WebP requires the optional ``images`` extra.
        ``mode`` can be ``"bilevel"`` for 1-bit output; use ``threshold`` and ``dither``
        for bilevel conversion.
        """
        self._ensure_not_disposed()
        self._operation_start()
        try:
            self._images = []
            self._image_index = 0
            kind = str(image_format).strip().lower().lstrip(".")
            for index in self._page_indices(page_numbers):
                raster = self.document._api_render_page(index, dpi=self._dpi)
                if kind in ("jpg", "jpeg"):
                    self._images.append(raster.to_jpeg(quality=quality, mode=mode, threshold=threshold, dither=dither))
                elif kind in ("tif", "tiff"):
                    self._images.append(raster.to_tiff(mode=mode, threshold=threshold, dither=dither))
                elif kind == "png":
                    self._images.append(raster.to_png(mode=mode, threshold=threshold, dither=dither))
                elif kind == "webp":
                    self._images.append(
                        raster.to_webp(
                            quality=quality, mode=mode, lossless=lossless, method=method, threshold=threshold, dither=dither
                        )
                    )
                else:
                    raise AsposePdfException(
                        f"Unsupported image format {image_format!r}; use png, "
                        "jpeg, tiff or webp"
                    )
            return True
        except PDF_OPERATION_ERRORS as exc:
            self._images = []
            return self._operation_fail(exc)

    def has_next_image(self) -> bool:
        """Whether another rendered page is waiting."""
        self._ensure_not_disposed()
        return self._image_index < len(self._images)

    def get_next_image(self, destination: Any = None) -> Any:
        """The next rendered page's bytes, written to *destination* if given."""
        self._ensure_not_disposed()
        if not self.has_next_image():
            return None
        data = self._images[self._image_index]
        self._image_index += 1
        if destination is None:
            return data
        if hasattr(destination, "write"):
            destination.write(data)
            return data
        from aspose_pdf.engine.file_output import write_file_atomically

        path = Path(destination)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_file_atomically(path, data)
        return path

    def save_as_tiff(self, destination: Any, page_numbers: Any = None, **options: Any) -> bool:
        """Render the pages named into one multi-page TIFF file."""
        self._ensure_not_disposed()
        self._operation_start()
        try:
            self.document._api_save_as_tiff(
                destination,
                pages=self._page_indices(page_numbers),
                dpi=self._dpi,
                **options,
            )
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)

    def dispose(self) -> None:
        """Release the rendered images along with the document."""
        self._images = []
        self._image_index = 0
        super().dispose()


class FormEditor(_BoundFacade):
    """Class for editing forms (adding/deleting fields etc).

    Provides methods to add form fields to a PDF document.

    The constructor accepts an optional source, which can be a file path,
    bytes, a stream, or an open Document:

        editor = FormEditor("PdfForm.pdf", "output.pdf")
        editor = FormEditor(stream, output_stream)
        editor = FormEditor(document, "output.pdf")
        editor = FormEditor(document, output_stream)

    Or use the no-arg constructor and bind later:

        editor = FormEditor()
        editor.bind_pdf("PdfForm.pdf")
        editor.add_field("text", "fieldname", 1, 20, 100, 220, 140)
        editor.save("output.pdf")

    The following members are implemented for compatibility with
    Aspose.PDF for Python via .NET:

    - ``bind_pdf(src_file)``: Binds PDF document for editing.
    - ``bind_pdf(src_stream)``: Binds PDF document from a stream.
    - ``bind_pdf(src_doc)``: Binds an existing Document.
    - ``add_field(field_type, field_name, page_num, llx, lly, urx, ury)``: Add field of specified type.
    - ``add_field(field_type, field_name, init_value, page_num, llx, lly, urx, ury)``: Add field with initial value.
    - ``save()``: Saves changes into destination file.
    - ``save(dest_file)``: Saves changes to a destination file.
    - ``save(dest_stream)``: Saves changes to a destination stream.
    - ``items``: Gets or sets items which will be added to newly created list box or combo box.
    - ``set_field_limit(field_name, field_limit)``: Sets maximum character count of a text field.

    Field types supported: ``text``, ``checkbox``, ``radio``, ``listbox``,
    ``combobox``, ``pushbutton``, ``signature``.
    """

    _what = "FormEditor"

    def __init__(
        self,
        source: str | Path | bytes | bytearray | BinaryIO | Any = None,
        *args: Any,
    ) -> None:
        """Initialize FormEditor, optionally binding to a source.

        The constructor supports the following signatures for compatibility with
        Aspose.PDF for Python via .NET:

        - FormEditor()
        - FormEditor(src_file_name, dest_file_name)
        - FormEditor(src_stream, dest_stream)
        - FormEditor(src_file_name, dest_stream)
        - FormEditor(src_stream, dest_file_name)
        - FormEditor(document)
        - FormEditor(document, dest_file_name)
        - FormEditor(document, dest_stream)

        Parameters
        ----------
        source : str, Path, bytes, bytearray, BinaryIO, or Document, optional
            The PDF to open. If a Document, it is borrowed (not disposed with
            this facade). If omitted, a new empty facade is created; call
            bind_pdf() later.
        *args : Any
            Destination arguments (dest_file_name or dest_stream) for API
            compatibility.

        Raises
        ------
        TypeError
            If arguments don't match any supported signature.
        """
        super().__init__()
        self._dest: Any = None
        self._facade: Any = None
        self._items: list[str] | None = None
        total_positional = 1 + len(args)  # source + args

        if total_positional == 1:
            # FormEditor() or FormEditor(source)
            if source is not None:
                self.bind_pdf(source)
        elif total_positional == 2:
            # FormEditor(source, dest_file_name) or FormEditor(source, dest_stream) or FormEditor(document)
            second_arg = args[0]
            if isinstance(second_arg, str):
                # Second arg is a string - accept any path (not just .pdf)
                self._dest = second_arg
                if source is not None:
                    self.bind_pdf(source)
            elif isinstance(second_arg, Path):
                # Second arg is a dest Path
                self._dest = second_arg
                if source is not None:
                    self.bind_pdf(source)
            elif hasattr(second_arg, "read"):
                # Second arg is a dest stream
                self._dest = second_arg
                if source is not None:
                    self.bind_pdf(source)
            elif isinstance(second_arg, Document):
                # FormEditor(source, Document) - source is borrowed
                if source is not None:
                    self.bind_pdf(source)
            else:
                # Unknown type for dest argument
                raise TypeError(
                    f"FormEditor() second argument must be a file path, stream, or Document, got {type(second_arg).__name__}"
                )
        elif total_positional >= 3:
            # 3+ positional args - not supported
            raise TypeError(
                f"FormEditor() takes 1-2 positional arguments but {total_positional} were given"
            )

    def bind_pdf(
        self,
        source: Any,
        password: str | None = None,
        *,
        limits: PdfLoadLimits | None = None,
    ) -> None:
        """Bind PDF document for editing.

        Parameters
        ----------
        source : str, Path, bytes, bytearray, BinaryIO, or Document
            The PDF to open. If a Document, it is borrowed (not disposed with
            this facade).
        password : str, optional
            Password for encrypted documents.
        limits : PdfLoadLimits, optional
            Load limits for resource-constrained environments.

        Raises
        ------
        AsposePdfException
            If the facade is disposed or no document is provided.
        """
        super().bind_pdf(source, password, limits=limits)

    @property
    def items(self) -> list[str] | None:
        """Get items which will be added to newly created list box or combo box.

        Returns
        -------
        list[str] | None
            The stored items, or ``None`` if no items have been set.

        Examples
        --------
        >>> editor = FormEditor()
        >>> editor.items = ["Australia", "New Zealand", "Malaysia"]
        >>> items = editor.items
        """
        return self._items

    @items.setter
    def items(self, value: list[str] | None) -> None:
        """Set items which will be added to newly created list box or combo box.

        Parameters
        ----------
        value : list[str] | None
            The items to store. If ``None``, clears any stored items.

        Examples
        --------
        >>> editor = FormEditor()
        >>> editor.items = ["Australia", "New Zealand", "Malaysia"]
        """
        if value is None:
            self._items = None
        else:
            items_list = list(value)
            for item in items_list:
                if isinstance(item, str):
                    continue
                elif isinstance(item, (list, tuple)) and len(item) == 2:
                    if not all(isinstance(s, str) for s in item):
                        raise TypeError(
                            "items elements must be strings or (export, display) string pairs"
                        )
                else:
                    raise TypeError(
                        "items elements must be strings or (export, display) string pairs"
                    )
            self._items = items_list

    @property
    def facade(self) -> Any:
        """Get the FormFieldFacade instance for field appearance.

        Returns
        -------
        FormFieldFacade | None
            The facade instance, or ``None`` if not set.

        Examples
        --------
        >>> editor = FormEditor()
        >>> facade = pdf_facades.FormFieldFacade()
        >>> editor.facade = facade
        """
        return self._facade

    @facade.setter
    def facade(self, value: Any) -> None:
        """Set the FormFieldFacade instance for field appearance.

        Parameters
        ----------
        value : FormFieldFacade | None
            The facade instance to use, or ``None`` to clear.

        Raises
        ------
        TypeError
            If value is not a FormFieldFacade instance.

        Examples
        --------
        >>> editor = FormEditor()
        >>> facade = pdf_facades.FormFieldFacade()
        >>> editor.facade = facade
        """
        if value is not None:
            from aspose_pdf.facades import FormFieldFacade
            if not isinstance(value, FormFieldFacade):
                raise TypeError(
                    f"facade must be a FormFieldFacade instance, got {type(value).__name__}"
                )
        self._facade = value

    def decorate_field(self, field_name: str) -> bool:
        """Apply facade properties to a form field.

        Parameters
        ----------
        field_name : str
            The name of the field to decorate.

        Returns
        -------
        bool
            ``True`` on success, ``False`` on failure (check ``last_exception``).

        Raises
        ------
        AsposePdfException
            If the facade is disposed or no document is bound.
        TypeError
            If no facade is set or field_name is not a string.

        Examples
        --------
        >>> editor = FormEditor("document.pdf", "output.pdf")
        >>> facade = pdf_facades.FormFieldFacade()
        >>> facade.background_color = Color.red
        >>> facade.text_color = Color.blue
        >>> facade.border_color = Color.green
        >>> facade.alignment = pdf_facades.FormFieldFacade.ALIGN_CENTER
        >>> editor.facade = facade
        >>> editor.decorate_field("First Name")
        True
        """
        self._ensure_not_disposed()
        self._operation_start()
        try:
            if self._facade is None:
                raise TypeError("No facade is set; assign facade first")
            if not isinstance(field_name, str):
                raise TypeError(f"field_name must be a string, got {type(field_name).__name__}")

            # Get the field from the form
            form = self.document.form
            if field_name not in form.field_names:
                raise PdfValidationException(f"Field '{field_name}' not found")

            # Get the engine to call set_field_appearance directly
            engine = self.document._engine_pdf

            # Apply background_color if set
            if self._facade._background_color is not None:
                engine.set_field_appearance(field_name, background_color=self._facade._background_color)

            # Apply text_color if set
            if self._facade._text_color is not None:
                engine.set_field_appearance(field_name, text_color=self._facade._text_color)

            # Apply border_color if set
            if self._facade._border_color is not None:
                engine.set_field_appearance(field_name, border_color=self._facade._border_color)

            # Apply alignment if set (uses /Q entry for proper text alignment)
            if self._facade._alignment is not None:
                # Convert ALIGN_* constants (0=left, 1=center, 2=right) to PDF quadding values
                from aspose_pdf.engine.form_field_edit import set_parameter
                from aspose_pdf.engine.form_fields import field_dictionary
                # Get the field dictionary
                field_dict = field_dictionary(engine, field_name)
                if field_dict is not None:
                    set_parameter(engine, field_dict, "text", "alignment", self._facade._alignment)
                    # Refresh appearance after setting alignment
                    engine.refresh_field_appearance(field_name)

            # Regenerate appearances to apply changes (keep_existing=False by default)
            form.generate_appearances(keep_existing=False)

            return True

        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except (TypeError, PdfValidationException) as exc:
            return self._operation_fail(exc)

    def _parse_add_field_args(
        self, num_args: int, args: tuple[Any, ...]
    ) -> tuple[Any, Any, Any, Any, Any, Any, list | None]:
        """Parse add_field arguments and extract init_value, coordinates, and options.

        This method handles both .NET signature (init_value as 3rd arg) and
        traditional signature (init_value as last arg), as well as listbox/combobox
        with optional options parameter.

        Parameters
        ----------
        num_args : int
            Number of positional arguments after field_type and field_name.
        args : tuple
            The positional arguments.

        Returns
        -------
        tuple
            (init_value, page_num, llx, lly, urx, ury, options)
        """
        options = None
        init_value = None
        page_num = None
        llx = None
        lly = None
        urx = None
        ury = None

        # Helper to parse 6-arg signature (no options)
        def parse_6_args(args: tuple[Any, ...]) -> tuple[Any, Any, Any, Any, Any, Any]:
            if isinstance(args[0], (int, float)) and not isinstance(args[0], bool):
                # args[0] is page_num (traditional signature)
                return args[0], args[1], args[2], args[3], args[4], args[5]
            else:
                # args[0] is init_value (NET signature)
                return args[1], args[2], args[3], args[4], args[5], args[0]

        if num_args == 7:
            # Check if options are provided (last or second-to-last arg is a list)
            if isinstance(args[-1], (list, tuple)):
                # NET signature with options: init_value, page_num, llx, lly, urx, ury, options
                options = args[-1]
                init_value = args[0]
                page_num = args[1]
                llx = args[2]
                lly = args[3]
                urx = args[4]
                ury = args[5]
            elif isinstance(args[-2], (list, tuple)):
                # Traditional signature with options: page_num, llx, lly, urx, ury, options, init_value
                options = args[-2]
                page_num = args[0]
                llx = args[1]
                lly = args[2]
                urx = args[3]
                ury = args[4]
                init_value = args[6]
            else:
                # No options - parse as 6-arg signature
                page_num, llx, lly, urx, ury, init_value = parse_6_args(args)
        elif num_args == 6:
            # Check if options are provided (last arg is a list)
            if isinstance(args[-1], (list, tuple)):
                # Traditional signature with options: page_num, llx, lly, urx, ury, options
                options = args[-1]
                page_num = args[0]
                llx = args[1]
                lly = args[2]
                urx = args[3]
                ury = args[4]
                init_value = None
            else:
                # Parse 6-arg signature (no options)
                page_num, llx, lly, urx, ury, init_value = parse_6_args(args)
        elif num_args == 5:
            # Traditional signature without init_value
            page_num = args[0]
            llx = args[1]
            lly = args[2]
            urx = args[3]
            ury = args[4]
            init_value = None

        return init_value, page_num, llx, lly, urx, ury, options

    def add_field(
        self,
        field_type: str,
        field_name: str,
        *args: Any,
    ) -> bool:
        """Add a field of the specified type to the form.

        If the document has no pages, a page will be automatically created.

        Parameters
        ----------
        field_type : str
            The type of field to add. Supported types: ``text``, ``checkbox``,
            ``radio``, ``listbox``, ``combobox``, ``pushbutton``, ``signature``.
        field_name : str
            The name of the field.
        *args : Any
            Additional arguments depending on the field type:
            - For text, checkbox, radio, signature, pushbutton:
              ``page_num, llx, lly, urx, ury`` or
              ``page_num, llx, lly, urx, ury, init_value``
            - For listbox, combobox:
              ``page_num, llx, lly, urx, ury, options`` or
              ``page_num, llx, lly, urx, ury, options, init_value``

            If ``options`` is omitted for listbox or combobox, the ``items``
            property (if set) will be used as the options.

        Returns
        -------
        bool
            ``True`` on success, ``False`` on failure (check ``last_exception``).

        Raises
        ------
        TypeError
            If arguments don't match any supported signature.
        AsposePdfException
            If the facade is disposed or no document is bound.
        """
        self._ensure_not_disposed()
        if self._document is None:
            raise AsposePdfException("No document is bound; call bind_pdf first")

        # If the document has no pages, add one automatically
        if len(self._document.pages) == 0:
            self._document.pages.add()

        # Normalize field_type to string if it's a FieldType enum
        if isinstance(field_type, FieldType):
            field_type_str = field_type.name.lower()
        elif isinstance(field_type, str):
            field_type_str = field_type.lower()
        else:
            raise TypeError(f"field_type must be a string or FieldType enum, got {type(field_type).__name__}")

        # Determine the number of positional arguments after field_type and field_name
        num_args = len(args)

        try:
            if num_args < 5 or num_args > 7:
                raise TypeError(
                    f"add_field() takes 6-8 arguments ({num_args + 2} given)"
                )

            # Parse arguments based on signature (NET or traditional)
            init_value, page_num, llx, lly, urx, ury, options = self._parse_add_field_args(
                num_args, args
            )

            # Validate page number
            if isinstance(page_num, bool) or not isinstance(page_num, int):
                raise TypeError("page_num must be an integer")
            if page_num < 1:
                raise PdfValidationException("page_num must be a positive integer")

            # Validate coordinates
            for coord_name, coord_val in [
                ("llx", llx),
                ("lly", lly),
                ("urx", urx),
                ("ury", ury),
            ]:
                if isinstance(coord_val, bool) or not isinstance(coord_val, (int, float)):
                    raise TypeError(f"{coord_name} must be a number")
                if not (isinstance(coord_val, (int, float)) and float(coord_val) == coord_val):
                    raise TypeError(f"{coord_name} must be a number")

            rect = (float(llx), float(lly), float(urx), float(ury))

            # Check field type and handle accordingly
            form = self._document.form

            if field_type_str == "text":
                if init_value is None:
                    # No initial value
                    form.add_text_field(field_name, page_num, rect)
                else:
                    if not isinstance(init_value, str):
                        raise TypeError("Text field init_value must be a string")
                    form.add_text_field(field_name, page_num, rect, value=init_value)

            elif field_type_str == "checkbox":
                if init_value is None:
                    form.add_checkbox(field_name, page_num, rect)
                else:
                    if not isinstance(init_value, bool):
                        raise TypeError("Checkbox init_value must be a boolean")
                    form.add_checkbox(field_name, page_num, rect, checked=init_value)

            elif field_type_str == "radio":
                # Radio groups need options - this is more complex
                raise TypeError(
                    "add_field for radio field requires options; use add_radio_group"
                )

            elif field_type_str == "listbox":
                # For listbox, we need at least one option
                # Use stored items if no explicit options provided
                effective_options = options if options is not None else self._items
                if effective_options is not None:
                    # Use provided or stored options
                    if init_value is None:
                        form.add_list_box(field_name, page_num, rect, effective_options)
                    else:
                        form.add_list_box(field_name, page_num, rect, effective_options, value=init_value)
                else:
                    # Use default option
                    if init_value is None:
                        form.add_list_box(field_name, page_num, rect, ["Option 1"])
                    else:
                        form.add_list_box(field_name, page_num, rect, ["Option 1"], value=init_value)

            elif field_type_str == "combobox":
                # For combobox, use stored items if no explicit options provided
                effective_options = options if options is not None else self._items
                if effective_options is not None:
                    # Use provided or stored options
                    if init_value is None:
                        form.add_combo_box(field_name, page_num, rect, effective_options)
                    else:
                        form.add_combo_box(field_name, page_num, rect, effective_options, value=init_value)
                else:
                    # Use default option
                    if init_value is None:
                        form.add_combo_box(field_name, page_num, rect, ["Option 1"])
                    else:
                        form.add_combo_box(field_name, page_num, rect, ["Option 1"], value=init_value)

            elif field_type_str == "pushbutton":
                if init_value is None:
                    form.add_push_button(field_name, page_num, rect)
                else:
                    # For pushbutton, init_value is not typically used
                    form.add_push_button(field_name, page_num, rect)

            elif field_type_str == "signature":
                if init_value is None:
                    form.add_signature_field(field_name, page_num, rect)
                else:
                    # For signature, init_value is not used
                    form.add_signature_field(field_name, page_num, rect)

            else:
                raise TypeError(
                    f"Unknown field type '{field_type_str}'. Supported types: text, checkbox, radio, listbox, combobox, pushbutton, signature"
                )

            return True

        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)

    def set_field_limit(self, field_name: str, field_limit: int | None) -> bool:
        """Set maximum character count for a text field.

        Parameters
        ----------
        field_name : str
            The name of the text field.
        field_limit : int | None
            The maximum character count. Must be a positive integer.
            Pass ``None`` to remove the limit.

        Returns
        -------
        bool
            ``True`` on success, ``False`` on failure (check ``last_exception``).

        Raises
        ------
        AsposePdfException
            If the facade is disposed or no document is bound.

        Notes
        -----
        This method sets the ``/MaxLen`` entry on the field dictionary, which
        limits the number of characters a user can type into the text field in
        a PDF viewer. The limit applies to the decoded Unicode text. To remove
        the limit, pass ``None``.

        Examples
        --------
        >>> editor = FormEditor("document.pdf", "output.pdf")
        >>> editor.set_field_limit("Last Name", 10)
        True
        """
        self._ensure_not_disposed()
        self._operation_start()
        try:
            if not isinstance(field_name, str):
                raise TypeError("field_name must be a string")
            if isinstance(field_limit, bool) or not isinstance(field_limit, (int, type(None))):
                raise TypeError("field_limit must be an integer or None")

            if field_limit is not None and field_limit < 1:
                raise PdfValidationException("field_limit must be a positive integer or None")

            # Access the engine to get field map
            engine = self._document._engine_pdf
            if engine is None:
                raise PdfValidationException("No document engine available")

            # Build field map to check field exists and get its dictionary
            field_map = engine._build_field_map()
            if field_name not in field_map:
                raise PdfValidationException(f"Field '{field_name}' not found")

            # Get the field object from the map: (field_ref, field_obj, top_ref)
            _, field_obj, _ = field_map[field_name]

            # Check if it's a text field
            from aspose_pdf.engine.cos import PdfName
            from aspose_pdf.engine.form_fields import field_attribute

            ft = field_attribute(engine, field_obj, "FT")
            if ft != PdfName("Tx"):
                raise PdfValidationException(
                    f"Field '{field_name}' is not a text field (FT={ft})"
                )

            # Set /MaxLen on the field
            from aspose_pdf.engine.cos import PdfNumber
            if field_limit is None:
                field_obj.mapping.pop(PdfName("MaxLen"), None)
            else:
                field_obj.mapping[PdfName("MaxLen")] = PdfNumber(field_limit)

            # Refresh the field appearance to apply the new limit
            # Guard against missing private method for forward compatibility
            if hasattr(engine, "_refresh_field_appearance"):
                from aspose_pdf.engine.cos import PdfDictionary
                root_ref = engine._cos_doc.trailer.mapping.get(PdfName("Root"))
                root = engine._resolve(root_ref)
                if isinstance(root, PdfDictionary):
                    acroform_ref = root.mapping.get(PdfName("AcroForm"))
                    acroform = engine._resolve(acroform_ref)
                    if isinstance(acroform, PdfDictionary):
                        # Get the top-level field reference for appearance refresh
                        _, _, top_ref = field_map[field_name]
                        engine._refresh_field_appearance(top_ref, acroform)

            return True

        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except (TypeError, PdfValidationException) as exc:
            return self._operation_fail(exc)

    def save(self, destination: Any = None) -> bool:
        """Save changes to the destination file or stream.

        Parameters
        ----------
        destination : str, Path, or BinaryIO, optional
            The destination file path or stream. If None, the destination
            specified in the constructor is used.

        Returns
        -------
        bool
            ``True`` on success, ``False`` on failure (check ``last_exception``).

        Raises
        ------
        AsposePdfException
            If the facade is disposed or no document is bound.
        """
        self._ensure_not_disposed()
        self._operation_start()
        try:
            dest = destination if destination is not None else self._dest
            self.document.save(dest)
            return True
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)


class Form(_BoundFacade):
    """Class representing Acro form object.

    Provides methods to read and write form field names and values from a PDF document.

    The constructor accepts an optional source, which can be a file path,
    bytes, a stream, or an open Document:

        form = Form("PdfForm.pdf")
        form = Form(stream)
        form = Form(document)

    Or use the no-arg constructor and bind later:

        form = Form()
        form.bind_pdf("PdfForm.pdf")
        field_names = form.field_names
        value = form.get_field("Field1")
        form.fill_field("Field1", "New Value")

    The following members are implemented for compatibility with
    Aspose.PDF for Python via .NET:

    - ``field_names``: Gets list of field names on the form.
    - ``get_field(field_name)``: Returns the field's value as a string.
    - ``fill_field(field_name, field_value)``: Fills a field with a value.
    - ``fill_fields(field_names, field_values, output)``: Fills multiple fields.
    - ``export_fdf(destination)``: Exports form data to FDF format.
    - ``export_xfdf(destination)``: Exports form data to XFDF format.
    - ``export_xml(destination)``: Exports form data to XML format.
    - ``import_fdf(source)``: Imports form data from FDF format.
    - ``import_xfdf(source)``: Imports form data from XFDF format.
    """

    _what = "Form"

    def __init__(
        self,
        source: str | Path | bytes | bytearray | BinaryIO | Any = None,
        *args: Any,
    ) -> None:
        """Initialize Form, optionally binding to a source.

        The constructor supports the following signatures for compatibility with
        Aspose.PDF for Python via .NET:

        - Form()
        - Form(src_file_name)
        - Form(src_stream)
        - Form(src_file_name, dest_file_name)
        - Form(src_file_name, dest_stream)
        - Form(src_stream, dest_file_name)
        - Form(src_stream, dest_stream)
        - Form(document)

        Only read operations are supported. The dest_* arguments are accepted
        for API compatibility but are ignored since this class only reads data.

        Parameters
        ----------
        source : str, Path, bytes, bytearray, BinaryIO, or Document, optional
            The PDF to open. If a Document, it is borrowed (not disposed with
            this facade). If omitted, a new empty facade is created; call
            bind_pdf() later.
        *args : Any
            Destination arguments (dest_file_name or dest_stream) for API
            compatibility. These are accepted but ignored.

        Raises
        ------
        TypeError
            If arguments don't match any supported signature.
        """
        super().__init__()
        total_positional = 1 + len(args)  # source + args

        # Handle different constructor signatures
        if total_positional == 1:
            # Form() or Form(source)
            if source is not None:
                self.bind_pdf(source)
        elif total_positional == 2:
            # Form(source, dest_file_name) or Form(source, dest_stream)
            second_arg = args[0]
            if isinstance(second_arg, str):
                # Second arg is a string - must be a dest file path ending in .pdf
                # or something that looks like a password (should raise TypeError)
                if second_arg.endswith((".pdf", ".PDF")):
                    # Second arg is a dest file path (ignored for read-only)
                    if source is not None:
                        self.bind_pdf(source)
                else:
                    # String that doesn't look like a dest file - likely a password
                    # which is not supported by the Form constructor
                    raise TypeError(
                        "Form() does not accept a password as second argument; "
                        "second argument must be a file path ending in .pdf or a stream"
                    )
            elif isinstance(second_arg, Path):
                # Second arg is a dest Path (ignored for read-only)
                if source is not None:
                    self.bind_pdf(source)
            elif hasattr(second_arg, "read"):
                # Second arg is a dest stream (ignored for read-only)
                if source is not None:
                    self.bind_pdf(source)
            elif isinstance(second_arg, Document):
                # Form(source, Document) - unusual but handle it
                if source is not None:
                    self.bind_pdf(source)
            else:
                # Unknown type for dest argument
                raise TypeError(
                    f"Form() second argument must be a file path, stream, or Document, got {type(second_arg).__name__}"
                )
        elif total_positional >= 3:
            # 3+ positional args - not supported
            raise TypeError(
                f"Form() takes 1-2 positional arguments but {total_positional} were given"
            )
    @property
    def field_names(self) -> list[str]:
        """Gets list of field names on the form.

        Returns a list of strings representing the fully qualified names
        of all form fields in the PDF document.

        Returns
        -------
        list[str]
            List of field names, or an empty list if no fields exist.
        """
        self._ensure_not_disposed()
        if self._document is None:
            raise AsposePdfException("No document is bound; call bind_pdf first")

        engine = self._document._engine_pdf
        if engine is None:
            return []

        fields = engine.get_form_fields()
        return sorted(fields.keys())

    def get_field(self, field_name: str) -> str | None:
        """Returns the field's value as a string.

        Parameters
        ----------
        field_name : str
            The fully qualified name of the field.

        Returns
        -------
        str or None
            The field's value as a string, or None if the field doesn't exist
            or has no value.

        Raises
        ------
        TypeError
            If field_name is not a string.
        AsposePdfException
            If no document is bound.
        """
        self._ensure_not_disposed()
        if not isinstance(field_name, str):
            raise TypeError(f"field_name must be a string, got {type(field_name).__name__}")

        if self._document is None:
            raise AsposePdfException("No document is bound; call bind_pdf first")

        engine = self._document._engine_pdf
        if engine is None:
            return None

        fields = engine.get_form_fields()
        if field_name not in fields:
            return None

        field_data = fields[field_name]
        value = field_data.get("value")

        # Convert value to string for compatibility with Aspose.PDF for Python via .NET
        if value is None:
            return None
        if isinstance(value, bool):
            return str(value)
        if isinstance(value, (list, tuple)):
            # For multi-select values, join with comma
            return ", ".join(str(v) for v in value)
        return str(value)


    def fill_field(self, field_name: str, field_value: Any) -> bool:
        """Fills the field with a valid value according to a fully qualified field name.

        Before filling the fields, every field's names and its corresponding valid values must be known.
        Both the field names and values are case sensitive.

        Parameters
        ----------
        field_name : str
            The fully qualified name of the field to fill.
        field_value : Any
            The value to set for the field. The type depends on the field type:
            - Text fields: string
            - Checkbox fields: boolean, "Yes"/"No", "1"/"0", "On"/"Off"
            - Radio button fields: integer index or string value
            - List box/Combo box fields: string or list of strings for multi-select

        Returns
        -------
        bool
            ``True`` if the field was successfully filled, ``False`` otherwise.

        Raises
        ------
        AsposePdfException
            If the facade is disposed or no document is bound.

        Examples
        --------
        Fill text fields::

            form = Form("form.pdf")
            form.fill_field("name", "John Doe")
            form.fill_field("address", "123 Main St")

        Fill checkbox::

            form.fill_field("subscribe", "Yes")

        Fill radio button by index::

            form.fill_field("gender", 0)  # Select first option

        Fill list box::

            form.fill_field("colors", "Red")
        """
        self._ensure_not_disposed()
        self._operation_start()

        if not isinstance(field_name, str):
            return self._operation_fail(
                TypeError(f"field_name must be a string, got {type(field_name).__name__}")
            )

        if self._document is None:
            return self._operation_fail(
                AsposePdfException("No document is bound; call bind_pdf first")
            )

        try:
            engine = self._document._engine_pdf
            if engine is None:
                return self._operation_fail(
                    AsposePdfException("No document engine available")
                )

            # Get the field to validate it exists and get its type
            fields = engine.get_form_fields()
            if field_name not in fields:
                return self._operation_fail(
                    KeyError(f"Field '{field_name}' not found")
                )

            # Use the engine's set_field_value method to fill the field
            engine.set_field_value(field_name, field_value)
            return True

        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except (TypeError, PdfValidationException) as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)

    def fill_fields(self, field_names: Sequence[str], field_values: Sequence[Any]) -> bool:
        """Fills multiple fields with values.

        This method fills multiple fields efficiently by using a pre-built field map
        for O(1) lookup of each field.

        Parameters
        ----------
        field_names : Sequence[str]
            A sequence of field names to fill.
        field_values : Sequence[Any]
            A sequence of values corresponding to the field names.

        Returns
        -------
        bool
            ``True`` if all fields were successfully filled, ``False`` otherwise.

        Raises
        ------
        AsposePdfException
            If the facade is disposed or no document is bound.
        TypeError
            If field_names or field_values is not a sequence.
        ValueError
            If field_names and field_values have different lengths.

        Examples
        --------
        Fill multiple text fields::

            form = Form("form.pdf")
            form.fill_fields(["name", "address"], ["John Doe", "123 Main St"])

        Fill checkbox and text field::

            form.fill_fields(["name", "subscribe"], ["John Doe", True])
        """
        self._ensure_not_disposed()
        self._operation_start()

        if not isinstance(field_names, (list, tuple)):
            return self._operation_fail(
                TypeError(f"field_names must be a sequence, got {type(field_names).__name__}")
            )

        if not isinstance(field_values, (list, tuple)):
            return self._operation_fail(
                TypeError(f"field_values must be a sequence, got {type(field_values).__name__}")
            )

        if len(field_names) != len(field_values):
            return self._operation_fail(
                ValueError(f"field_names and field_values must have the same length, got {len(field_names)} and {len(field_values)}")
            )

        try:
            engine = self._document._engine_pdf
            if engine is None:
                return self._operation_fail(
                    AsposePdfException("No document engine available")
                )

            # Build field map for efficient lookups
            field_map = engine._build_field_map()

            # Fill each field using the field map
            for name, value in zip(field_names, field_values):
                engine.set_field_value(name, value, field_map)

            return True

        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except (TypeError, PdfValidationException) as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)

    def export_fdf(self, destination: Any = None) -> bytes:
        """The form's data as FDF (ISO 32000-1 12.7.8), written to *destination* if given.

        Every field is listed by its partial name under its parents, with the
        value the document stores for it. A signature's value is not form data
        and is left out. *destination* is a path (replaced in one step) or a
        writable binary stream.

        Parameters
        ----------
        destination : str, Path, or BinaryIO, optional
            The destination file path or stream. If None, the FDF data is
            returned as bytes without writing to a file.

        Returns
        -------
        bytes
            The FDF data, or the number of bytes written if destination is given.

        Raises
        ------
        AsposePdfException
            If the facade is disposed or no document is bound.
        """
        self._ensure_not_disposed()
        self._operation_start()

        try:
            if self._document is None:
                return self._operation_fail(
                    AsposePdfException("No document is bound; call bind_pdf first")
                )

            return self._document.form.export_fdf(destination)
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)

    def export_xfdf(self, destination: Any = None) -> bytes:
        """The form's data as XFDF (ISO 19444-1), written to *destination* if given.

        See :meth:`export_fdf`.

        Parameters
        ----------
        destination : str, Path, or BinaryIO, optional
            The destination file path or stream. If None, the XFDF data is
            returned as bytes without writing to a file.

        Returns
        -------
        bytes
            The XFDF data, or the number of bytes written if destination is given.

        Raises
        ------
        AsposePdfException
            If the facade is disposed or no document is bound.
        """
        self._ensure_not_disposed()
        self._operation_start()

        try:
            if self._document is None:
                return self._operation_fail(
                    AsposePdfException("No document is bound; call bind_pdf first")
                )

            return self._document.form.export_xfdf(destination)
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)

    def export_xml(self, destination: Any = None) -> bytes:
        """The form's data as XML, written to *destination* if given.

        See :meth:`export_fdf`.

        Parameters
        ----------
        destination : str, Path, or BinaryIO, optional
            The destination file path or stream. If None, the XML data is
            returned as bytes without writing to a file.

        Returns
        -------
        bytes
            The XML data, or the number of bytes written if destination is given.

        Raises
        ------
        AsposePdfException
            If the facade is disposed or no document is bound.
        """
        self._ensure_not_disposed()
        self._operation_start()

        try:
            if self._document is None:
                return self._operation_fail(
                    AsposePdfException("No document is bound; call bind_pdf first")
                )

            return self._document.form.export_xml(destination)
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)

    def import_fdf(self, source: Any) -> list[str]:
        """Fill the form from FDF data and return the names of the fields it named.

        Each value is set as :attr:`Field.value` sets it, redrawing the field.
        Fields the document does not have are skipped, and a signature field's
        value is never imported. *source* is a path, bytes or a readable binary stream.

        Parameters
        ----------
        source : str, Path, bytes, or BinaryIO
            The FDF data source - a file path, bytes, or a readable binary stream.

        Returns
        -------
        list[str]
            A list of field names that were imported.

        Raises
        ------
        AsposePdfException
            If the facade is disposed or no document is bound.
        """
        self._ensure_not_disposed()
        self._operation_start()

        try:
            if self._document is None:
                return self._operation_fail(
                    AsposePdfException("No document is bound; call bind_pdf first")
                )

            return self._document.form.import_fdf(source)
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)

    def import_xfdf(self, source: Any) -> list[str]:
        """Fill the form from XFDF data; see :meth:`import_fdf`.

        Parameters
        ----------
        source : str, Path, bytes, or BinaryIO
            The XFDF data source - a file path, bytes, or a readable binary stream.

        Returns
        -------
        list[str]
            A list of field names that were imported.

        Raises
        ------
        AsposePdfException
            If the facade is disposed or no document is bound.
        """
        self._ensure_not_disposed()
        self._operation_start()

        try:
            if self._document is None:
                return self._operation_fail(
                    AsposePdfException("No document is bound; call bind_pdf first")
                )

            return self._document.form.import_xfdf(source)
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)


# Compatibility aliases for .NET-style lowercase field type names
text = FieldType.TEXT
checkbox = FieldType.CHECKBOX
radio = FieldType.RADIO
listbox = FieldType.LISTBOX
combobox = FieldType.COMBOBOX
pushbutton = FieldType.PUSHBUTTON
signature = FieldType.SIGNATURE


class ViewerPreference(IntFlag):
    """Bit flags for PDF viewer preferences (IntFlag).

    This class provides API compatibility with Aspose.PDF for Python via .NET.
    It is an IntFlag that can be combined using bitwise operators.

    Attributes
    ----------
    PAGE_LAYOUT_SINGLE_PAGE : int
        Page layout: single page at a time.
    PAGE_LAYOUT_ONE_COLUMN : int
        Page layout: one column.
    PAGE_LAYOUT_TWO_COLUMN_LEFT : int
        Page layout: two columns, odd pages on left.
    PAGE_LAYOUT_TWO_COLUMN_RIGHT : int
        Page layout: two columns, odd pages on right.
    PAGE_MODE_USE_NONE : int
        Page mode: show no extra panels.
    PAGE_MODE_USE_OUTLINES : int
        Page mode: show bookmarks panel.
    PAGE_MODE_USE_THUMBS : int
        Page mode: show page thumbnails.
    PAGE_MODE_FULL_SCREEN : int
        Page mode: full screen mode.
    PAGE_MODE_USE_OC : int
        Page mode: show optional content panel.
    PAGE_MODE_USE_ATTACHMENT : int
        Page mode: show attachments panel.
    HIDE_TOOLBAR : int
        Hide the viewer's toolbar.
    HIDE_MENUBAR : int
        Hide the viewer's menu bar.
    HIDE_WINDOW_UI : int
        Hide window UI elements (scroll bars, navigation).
    FIT_WINDOW : int
        Resize window to fit first page.
    CENTER_WINDOW : int
        Center window on screen.
    NON_FULL_SCREEN_PAGE_MODE_USE_NONE : int
        Non-full-screen page mode: show no panels.
    NON_FULL_SCREEN_PAGE_MODE_USE_OUTLINES : int
        Non-full-screen page mode: show bookmarks.
    NON_FULL_SCREEN_PAGE_MODE_USE_THUMBS : int
        Non-full-screen page mode: show thumbnails.
    NON_FULL_SCREEN_PAGE_MODE_USE_OC : int
        Non-full-screen page mode: show optional content.
    DIRECTION_L2R : int
        Reading direction: left to right.
    DIRECTION_R2L : int
        Reading direction: right to left.
    DISPLAY_DOC_TITLE : int
        Display document title in window title bar.
    SIMPLEX : int
        Print duplex: simplex (one-sided).
    DUPLEX_FLIP_SHORT_EDGE : int
        Print duplex: flip on short edge.
    DUPLEX_FLIP_LONG_EDGE : int
        Print duplex: flip on long edge.
    PRINT_SCALING_APP_DEFAULT : int
        Print scaling: application default.
    PRINT_SCALING_NONE : int
        Print scaling: none (actual size).
    PICK_TRAY_BY_PDF_SIZE : int
        Print tray selection by PDF size.
    """

    # Page layout flags
    PAGE_LAYOUT_SINGLE_PAGE = 1
    PAGE_LAYOUT_ONE_COLUMN = 2
    PAGE_LAYOUT_TWO_COLUMN_LEFT = 4
    PAGE_LAYOUT_TWO_COLUMN_RIGHT = 8

    # Page mode flags
    PAGE_MODE_USE_NONE = 16
    PAGE_MODE_USE_OUTLINES = 32
    PAGE_MODE_USE_THUMBS = 64
    PAGE_MODE_FULL_SCREEN = 128
    PAGE_MODE_USE_OC = 256
    PAGE_MODE_USE_ATTACHMENT = 512

    # Window preference flags
    HIDE_TOOLBAR = 1024
    HIDE_MENUBAR = 2048
    HIDE_WINDOW_UI = 4096
    FIT_WINDOW = 8192
    CENTER_WINDOW = 16384

    # Non-full-screen page mode flags
    NON_FULL_SCREEN_PAGE_MODE_USE_NONE = 32768
    NON_FULL_SCREEN_PAGE_MODE_USE_OUTLINES = 65536
    NON_FULL_SCREEN_PAGE_MODE_USE_THUMBS = 131072
    NON_FULL_SCREEN_PAGE_MODE_USE_OC = 262144

    # Direction flags
    DIRECTION_L2R = 524288
    DIRECTION_R2L = 1048576

    # Display flag
    DISPLAY_DOC_TITLE = 2097152

    # Print settings
    SIMPLEX = 4194304
    DUPLEX_FLIP_SHORT_EDGE = 8388608
    DUPLEX_FLIP_LONG_EDGE = 16777216
    PRINT_SCALING_APP_DEFAULT = 33554432
    PRINT_SCALING_NONE = 67108864

    # Print tray
    PICK_TRAY_BY_PDF_SIZE = 134217728


class PdfContentEditor(_BoundFacade):
    """Represents a class to edit PDF file's content.

    This facade provides a simple interface for binding a PDF document and saving it
    to a file or stream. It supports two constructor overloads and two save overloads.

    Constructors:
        PdfContentEditor() - Creates a new empty instance.
        PdfContentEditor(document) - Creates an instance bound to an existing document.

    Methods:
        save(dest) - Saves the PDF document to the specified file or stream.
        close() - Closes the opened document.
        get_viewer_preference() - Get current viewer preference flags as an int bitmask.

    Examples
    --------
    Create and save a new document::

        editor = PdfContentEditor()
        document = Document()
        document.pages.add(PageSize.A4)
        document.pages[1].add_text("Hello", 100, 300)
        editor.bind_pdf(document)
        editor.save("output.pdf")
        editor.close()

    Bind an existing document and save to a stream::

        with open("input.pdf", "rb") as f:
            doc = Document(f)
        editor = PdfContentEditor(doc)
        output_stream = BytesIO()
        editor.save(output_stream)
        editor.close()
    """

    _what = "PdfContentEditor"

    def __init__(
        self,
        source: str | Path | bytes | bytearray | BinaryIO | Any = None,
    ) -> None:
        """Initialize PdfContentEditor, optionally binding to a source.

        Parameters
        ----------
        source : str, Path, bytes, Document, or None
            PDF source to bind immediately: a file path, raw bytes, a stream,
            or an open ``Document`` instance. When ``None`` (the default), the
            facade is created unbound and must be bound later with ``bind_pdf``.
        """
        super().__init__()
        if source is not None:
            self.bind_pdf(source)

    def save(self, destination: Any = None) -> bool:
        """Write the bound document to *destination*; ``True`` on success.

        Parameters
        ----------
        destination : str, Path, or BinaryIO, optional
            File system path or any writable binary stream. When ``None``
            (the default) and the bound document has a file name, saves to
            that file; otherwise raises an error.

        Returns
        -------
        bool
            ``True`` on success, ``False`` on failure.
        """
        return super().save(destination)

    def close(self) -> None:
        """Close the facade and the document it holds."""
        return super().close()

    def get_viewer_preference(self) -> int:
        """Return the current viewer preference flags.

        This method reads all viewer preference settings from the bound document
        and returns them as a bitmask integer compatible with Aspose.PDF for
        Python via .NET's ViewerPreference IntFlag class.

        Returns
        -------
        int
            Bitmask of viewer preference flags. Each bit or combination of bits
            represents a specific viewer preference (page layout, page mode,
            toolbar visibility, window settings, etc.).

        Raises
        ------
        AsposePdfException
            If the facade is disposed or no document is bound.

        Examples
        --------
        Read current viewer preferences::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            preference = ViewerPreference(editor.get_viewer_preference())
            if preference & ViewerPreference.PAGE_MODE_USE_OUTLINES:
                print("Bookmarks panel is enabled")
            editor.close()

        """
        self._ensure_not_disposed()
        self._operation_start()
        try:
            if self._document is None:
                return self._operation_fail(
                    AsposePdfException("No document is bound; call bind_pdf first")
                )

            from aspose_pdf.viewer_preferences import (
                DuplexMode,
                PageLayout,
                PageMode,
                PrintScaling,
                ReadingDirection,
            )

            # Get document (for page_layout and page_mode) and viewer preferences
            doc = self._document
            doc_prefs = doc.viewer_preferences

            # Build bitmask from current preferences
            value = 0

            # Page layout flags - use Document.page_layout
            layout = doc.page_layout
            if layout == PageLayout.SINGLE_PAGE:
                value |= ViewerPreference.PAGE_LAYOUT_SINGLE_PAGE
            elif layout == PageLayout.ONE_COLUMN:
                value |= ViewerPreference.PAGE_LAYOUT_ONE_COLUMN
            elif layout == PageLayout.TWO_COLUMN_LEFT:
                value |= ViewerPreference.PAGE_LAYOUT_TWO_COLUMN_LEFT
            elif layout == PageLayout.TWO_COLUMN_RIGHT:
                value |= ViewerPreference.PAGE_LAYOUT_TWO_COLUMN_RIGHT
            elif layout == PageLayout.TWO_PAGE_LEFT:
                value |= ViewerPreference.PAGE_LAYOUT_TWO_COLUMN_LEFT | ViewerPreference.PAGE_LAYOUT_TWO_COLUMN_RIGHT
            elif layout == PageLayout.TWO_PAGE_RIGHT:
                value |= ViewerPreference.PAGE_LAYOUT_TWO_COLUMN_LEFT | ViewerPreference.PAGE_LAYOUT_TWO_COLUMN_RIGHT

            # Page mode flags - use Document.page_mode
            page_mode = doc.page_mode
            if page_mode == PageMode.USE_NONE:
                value |= ViewerPreference.PAGE_MODE_USE_NONE
            elif page_mode == PageMode.USE_OUTLINES:
                value |= ViewerPreference.PAGE_MODE_USE_OUTLINES
            elif page_mode == PageMode.USE_THUMBS:
                value |= ViewerPreference.PAGE_MODE_USE_THUMBS
            elif page_mode == PageMode.FULL_SCREEN:
                value |= ViewerPreference.PAGE_MODE_FULL_SCREEN
            elif page_mode == PageMode.USE_OC:
                value |= ViewerPreference.PAGE_MODE_USE_OC
            elif page_mode == PageMode.USE_ATTACHMENTS:
                value |= ViewerPreference.PAGE_MODE_USE_ATTACHMENT

            # Window preference flags
            if doc_prefs.hide_toolbar:
                value |= ViewerPreference.HIDE_TOOLBAR
            if doc_prefs.hide_menubar:
                value |= ViewerPreference.HIDE_MENUBAR
            if doc_prefs.hide_window_ui:
                value |= ViewerPreference.HIDE_WINDOW_UI
            if doc_prefs.fit_window:
                value |= ViewerPreference.FIT_WINDOW
            if doc_prefs.center_window:
                value |= ViewerPreference.CENTER_WINDOW
            if doc_prefs.display_doc_title:
                value |= ViewerPreference.DISPLAY_DOC_TITLE

            # Non-full-screen page mode
            non_fs_mode = doc_prefs.non_full_screen_page_mode
            if non_fs_mode == PageMode.USE_NONE:
                value |= ViewerPreference.NON_FULL_SCREEN_PAGE_MODE_USE_NONE
            elif non_fs_mode == PageMode.USE_OUTLINES:
                value |= ViewerPreference.NON_FULL_SCREEN_PAGE_MODE_USE_OUTLINES
            elif non_fs_mode == PageMode.USE_THUMBS:
                value |= ViewerPreference.NON_FULL_SCREEN_PAGE_MODE_USE_THUMBS
            elif non_fs_mode == PageMode.USE_OC:
                value |= ViewerPreference.NON_FULL_SCREEN_PAGE_MODE_USE_OC

            # Direction
            direction = doc_prefs.direction
            if direction == ReadingDirection.LEFT_TO_RIGHT:
                value |= ViewerPreference.DIRECTION_L2R
            elif direction == ReadingDirection.RIGHT_TO_LEFT:
                value |= ViewerPreference.DIRECTION_R2L

            # Print scaling
            print_scaling = doc_prefs.print_scaling
            if print_scaling == PrintScaling.APP_DEFAULT:
                value |= ViewerPreference.PRINT_SCALING_APP_DEFAULT
            elif print_scaling == PrintScaling.NONE:
                value |= ViewerPreference.PRINT_SCALING_NONE

            # Duplex
            duplex = doc_prefs.duplex
            if duplex == DuplexMode.SIMPLEX:
                value |= ViewerPreference.SIMPLEX
            elif duplex == DuplexMode.FLIP_SHORT_EDGE:
                value |= ViewerPreference.DUPLEX_FLIP_SHORT_EDGE
            elif duplex == DuplexMode.FLIP_LONG_EDGE:
                value |= ViewerPreference.DUPLEX_FLIP_LONG_EDGE

            # Pick tray by PDF size
            if doc_prefs.pick_tray_by_pdf_size:
                value |= ViewerPreference.PICK_TRAY_BY_PDF_SIZE

            return value

        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)

    def delete_image(self, page_number: Any = None, index: Any = None) -> bool:
        """Delete images from the bound document.

        This method supports two overloads that mirror Aspose.PDF for Python via .NET:

        **Overload 1: Delete specified images on a specified page**
        ``delete_image(page_number, index)``

        **Overload 2: Delete all images from the document**
        ``delete_image()``

        Parameters
        ----------
        page_number : int, optional
            1-based page index where images will be deleted. Required for Overload 1.
        index : list or int, optional
            Image index or list of indices (1-based) to delete from the specified page.
            Required for Overload 1. Can be a single integer or a list of integers.

        Returns
        -------
        bool
            ``True`` if the operation completed (even if no images were found to delete),
            ``False`` on failure. The method returns ``True`` as long as no error
            occurred; it does not indicate whether any images were actually hidden.

        Notes
        -----
        - For Overload 1, both page_number and index must be provided.
        - For Overload 2, call with no arguments to delete all images from all pages.
        - Image indices are 1-based and correspond to the order images appear on the page.
        - Images are made invisible by redefining their XObject as a transparent pixel.

        Examples
        --------
        Delete image at index 2 on page 1::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            editor.delete_image(1, [2])
            editor.save("output.pdf")

        Delete all images from the document::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            editor.delete_image()
            editor.save("output.pdf")
        """
        try:
            self._ensure_not_disposed()
            self._operation_start()
            if self._document is None:
                return self._operation_fail(
                    AsposePdfException("No document is bound; call bind_pdf first")
                )

            # Overload 2: delete all images from all pages
            if page_number is None and index is None:
                deleted = 0
                for page_idx in range(self.document.page_count):
                    engine = self.document._engine_pdf
                    page_map = getattr(engine, "_page_image_map", {})
                    image_names = page_map.get(page_idx, [])
                    for name in image_names:
                        if engine.hide_page_image(page_idx, name):
                            deleted += 1
                return True

            # Overload 1: delete specified images on specified page
            if page_number is None or index is None:
                return self._operation_fail(
                    AsposePdfException("Both page_number and index must be provided for Overload 1")
                )

            # Validate page number
            if not isinstance(page_number, int) or page_number < 1:
                raise TypeError(f"page_number must be a positive integer, got {page_number}")

            # Convert to 0-based index
            page_idx = page_number - 1

            # Validate page exists
            if page_idx >= self.document.page_count:
                return self._operation_fail(
                    AsposePdfException(f"Page {page_number} does not exist (document has {self.document.page_count} pages)")
                )

            # Normalize index to list
            if isinstance(index, int):
                indices = [index]
            elif isinstance(index, (list, tuple)):
                indices = list(index)
            else:
                raise TypeError(f"index must be an integer or list of integers, got {type(index).__name__}")

            # Validate indices are positive integers
            for i in indices:
                if not isinstance(i, int) or i < 1:
                    raise TypeError(f"index values must be positive integers, got {i}")

            # Get images on this page
            engine = self.document._engine_pdf
            page_map = getattr(engine, "_page_image_map", {})
            image_names = page_map.get(page_idx, [])

            # Map 1-based index to image name
            deleted = 0
            for idx in indices:
                # Convert 1-based index to 0-based
                image_idx = idx - 1
                if image_idx < len(image_names):
                    name = image_names[image_idx]
                    if engine.hide_page_image(page_idx, name):
                        deleted += 1

            return True

        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except (TypeError, AsposePdfException, PdfValidationException) as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)

    def create_rubber_stamp(
        self,
        page_number: int,
        rect: Any,
        icon: str,
        contents: Any,
        color: Any = None,
        appearance_file: Any = None,
    ) -> Any:
        """Create a rubber stamp (``Stamp``) annotation on the page.

        This method supports two overloads that mirror Aspose.PDF for Python via .NET:

        **Overload 1: Text-based stamp**
        ``create_rubber_stamp(page_number, rect, icon, contents, color=None)``

        Parameters
        ----------
        page_number : int
            1-based page index where the stamp annotation will be placed.
        rect : tuple[float, float, float, float] or Rectangle
            The annotation rectangle. Accepts a 4-element tuple (x0, y0, x1, y1)
            in user space units, or a Rectangle object from aspose.pydrawing.
        icon : str
            The stamp icon name, such as ``"Approved"``, ``"Draft"``, ``"Confidential"``,
            or a custom name. This corresponds to the ``/Name`` entry in the annotation.
        contents : str
            The annotation's contents (``/Contents``), a description or label text.
            This parameter is used in Overload 1 only; for Overload 2 it is ignored.
        color : Color or tuple or None, optional
            The color for the stamp. When ``None``, the default viewer color is used.

        **Overload 2: Custom appearance from file/stream**
        ``create_rubber_stamp(page_number, rect, icon, color, appearance_file)``

        Parameters
        ----------
        page_number : int
            1-based page index where the stamp annotation will be placed.
        rect : tuple[float, float, float, float] or Rectangle
            The annotation rectangle. Accepts a 4-element tuple (x0, y0, x1, y1)
            in user space units, or a Rectangle object from aspose.pydrawing.
        icon : str
            The stamp icon name (used when no appearance is provided).
        color : Color or tuple
            The color for the stamp.
        appearance_file : str, Path, bytes, or BinaryIO
            An image file path, raw bytes, or a binary stream. The image is used
            to create a custom appearance for the stamp. Supported formats depend
            on the installed image codecs.

        Returns
        -------
        StampAnnotation
            The created stamp annotation object.

        Notes
        -----
        When using Overload 1, the color argument accepts:
        - A :class:`~aspose_pdf.Color` instance
        - A tuple of 1 (gray), 3 (RGB), or 4 (CMYK) components in 0..1 or 0..255
        - A hex string ``"#rrggbb"`` or ``"#rgb"``
        - A named color from :class:`~aspose_pdf.Color` (e.g., ``Color.green``)

        Examples
        --------
        Add a text-based approved stamp::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            editor.create_rubber_stamp(1, (120, 450, 180, 60), "Approved", "Approved by reviewer", Color.green)
            editor.save("output.pdf")

        Add a stamp with a custom image appearance::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            editor.create_rubber_stamp(
                1,
                (120, 450, 180, 60),
                "CustomStamp",
                Color.blue,
                "stamp_image.png"
            )
            editor.save("output.pdf")
        """
        self._ensure_not_disposed()
        self._operation_start()
        try:
            # Convert to 0-based index
            index = page_number - 1
            page = self.document._page_at(index)

            # Convert rect to tuple if it's a Rectangle object
            rect_tuple = self._convert_rect_to_tuple(rect)
            rect_tuple = tuple(float(v) for v in rect_tuple)

            # Detect which overload is being used based on the type of the 4th and 5th parameters
            # Overload 1: (page_number, rect, icon, contents: str, color: Color|None)
            # Overload 2: (page_number, rect, icon, color: Color, appearance_file: str|Path|bytes|BinaryIO)
            #
            # The 4th parameter (contents/actual_color) can be:
            #   - Overload 1: a string (contents)
            #   - Overload 2: a Color object
            # The 5th parameter (color/appearance_file) can be:
            #   - Overload 1: a Color object (optional) or None
            #   - Overload 2: an appearance file path/bytes/stream (when 6th param)
            #   - Overload 2: a Color object (4th param), with appearance_file as 6th param
            #
            # We use the following logic:
            # 1. If appearance_file is explicitly provided (not None), use Overload 2
            # 2. If contents is not a string, use Overload 2 (contents is actually color)
            # 3. If contents is a string, use Overload 1 (contents is actual contents)

            # Check if appearance_file is explicitly provided as keyword argument
            if appearance_file is not None:
                # Overload 2: appearance_file is provided (as keyword or 6th positional)
                actual_color = contents
                actual_appearance_file = appearance_file
                use_appearance = True
            elif isinstance(contents, str):
                # Overload 1: contents is a string (the actual contents)
                actual_color = color
                actual_appearance_file = None
                use_appearance = False
            else:
                # Overload 2: contents is not a string, so it's actually the color
                actual_color = contents
                # The 5th parameter (color) could be:
                # - The color (for Overload 1 with explicit color)
                # - An appearance file (if caller passed 5 args without keyword)
                # We check if color is a file path, bytes, or stream-like
                # vs a Color object by using isinstance checks
                from aspose_pdf import Color

                is_color = isinstance(color, Color)
                is_file_like = isinstance(color, (str, bytes, bytearray)) or hasattr(color, "read")

                if is_file_like and not is_color:
                    # color is actually an appearance file
                    actual_appearance_file = color
                    use_appearance = True
                else:
                    # color is actually a color, so this is Overload 1 with explicit color
                    actual_appearance_file = None
                    use_appearance = False

            # If appearance_file is provided, create appearance from image
            if use_appearance:
                from pathlib import Path

                from aspose_pdf.engine.content_authoring import prepare_image
                from aspose_pdf.engine.cos import PdfDictionary, PdfName

                # Read the image file or stream into bytes
                if isinstance(actual_appearance_file, (str, Path)):
                    with open(actual_appearance_file, "rb") as f:
                        image_bytes = f.read()
                elif isinstance(actual_appearance_file, (bytes, bytearray)):
                    image_bytes = bytes(actual_appearance_file)
                elif hasattr(actual_appearance_file, "read"):
                    image_bytes = actual_appearance_file.read()
                    # Reset stream position if it's seekable
                    if hasattr(actual_appearance_file, "seek"):
                        try:
                            actual_appearance_file.seek(0)
                        except Exception:
                            pass
                else:
                    # Unknown type, treat as error
                    raise TypeError(
                        f"appearance_file must be a file path, bytes, or binary stream, got {type(actual_appearance_file).__name__}"
                    )

                # Parse the image into an AuthoredImage object
                image = prepare_image(
                    image_bytes,
                    limits=self.document._engine_pdf._load_limits,
                    budget=self.document._engine_pdf._load_budget,
                )
                # Register the image as an image XObject
                image_ref = self.document._engine_pdf._register_image_xobject(image)

                # Create PDF content that draws the image centered in the annotation rect
                llx, lly, urx, ury = rect_tuple
                width = urx - llx
                height = ury - lly
                image_width = float(image.width)
                image_height = float(image.height)
                # Calculate scale to fit while preserving aspect ratio
                scale_x = width / image_width if image_width > 0 else 1.0
                scale_y = height / image_height if image_height > 0 else 1.0
                scale = min(scale_x, scale_y)
                draw_width = image_width * scale
                draw_height = image_height * scale
                # Center the image in the rectangle
                x = (width - draw_width) / 2.0
                y = (height - draw_height) / 2.0

                from aspose_pdf.engine.content_authoring import format_number

                # PDF content: save state, scale/translate, draw image, restore state
                content = (
                    b"q "
                    + format_number(draw_width).encode("ascii")
                    + b" 0 0 "
                    + format_number(draw_height).encode("ascii")
                    + b" "
                    + format_number(x).encode("ascii")
                    + b" "
                    + format_number(y).encode("ascii")
                    + b" cm /Im0 Do Q\n"
                )

                # Add the appearance to the annotation using the appearance parameter
                annotation = page.annotations.add_stamp(
                    rect=rect_tuple,
                    icon=icon,
                    contents="",
                    appearance=content,
                )

                # Update the annotation's AP /N form XObject to include the image XObject in resources
                # The engine creates a form XObject for the appearance, we need to add the image reference
                engine = self.document._engine_pdf
                page_index = index
                # Get the annotation's reference from the page's annots array
                annot_refs = engine._annotation_refs(page_index)
                if annot_refs:
                    annot_ref = annot_refs[-1]  # Last annotation added
                    annot_dict = engine._resolve(annot_ref)
                    if isinstance(annot_dict, PdfDictionary):
                        ap_ref = annot_dict.mapping.get(PdfName("AP"))
                        if ap_ref:
                            ap_dict = engine._resolve(ap_ref)
                            if isinstance(ap_dict, PdfDictionary):
                                n_ref = ap_dict.mapping.get(PdfName("N"))
                                if n_ref:
                                    n_dict = engine._resolve(n_ref)
                                    if isinstance(n_dict, PdfDictionary):
                                        # Merge the image XObject into existing Resources, if any
                                        existing_res_ref = n_dict.mapping.get(PdfName("Resources"))
                                        if existing_res_ref:
                                            existing_res = engine._resolve(existing_res_ref)
                                            # Get existing XObject dict or create new one
                                            if isinstance(existing_res, PdfDictionary):
                                                existing_xobject_ref = existing_res.mapping.get(PdfName("XObject"))
                                                if existing_xobject_ref:
                                                    xobject_dict = engine._resolve(existing_xobject_ref)
                                                    if isinstance(xobject_dict, PdfDictionary):
                                                        # Merge into existing XObject dict
                                                        xobject_dict.mapping[PdfName("Im0")] = image_ref
                                                    else:
                                                        # Create new XObject dict with Im0
                                                        xobject_dict = PdfDictionary({})
                                                        xobject_dict.mapping[PdfName("Im0")] = image_ref
                                                        existing_res.mapping[PdfName("XObject")] = xobject_dict
                                                else:
                                                    # No existing XObject, add one with Im0
                                                    xobject_dict = PdfDictionary({})
                                                    xobject_dict.mapping[PdfName("Im0")] = image_ref
                                                    existing_res.mapping[PdfName("XObject")] = xobject_dict
                                            else:
                                                # Existing Resources is not a dict, replace it
                                                res_dict = PdfDictionary({})
                                                xobject_dict = PdfDictionary({})
                                                xobject_dict.mapping[PdfName("Im0")] = image_ref
                                                res_dict.mapping[PdfName("XObject")] = xobject_dict
                                                n_dict.mapping[PdfName("Resources")] = res_dict
                                        else:
                                            # No existing Resources, create new one with Im0
                                            res_dict = PdfDictionary({})
                                            xobject_dict = PdfDictionary({})
                                            xobject_dict.mapping[PdfName("Im0")] = image_ref
                                            res_dict.mapping[PdfName("XObject")] = xobject_dict
                                            n_dict.mapping[PdfName("Resources")] = res_dict

                # Apply color if specified
                if actual_color is not None:
                    annotation.interior_color = actual_color

                return annotation
            else:
                # Overload 1: text-based stamp
                # Ensure contents is a string
                if not isinstance(contents, str):
                    raise TypeError(
                        f"contents must be a string when appearance_file is not provided, got {type(contents).__name__}"
                    )

                annotation = page.annotations.add_stamp(
                    rect=rect_tuple,
                    icon=icon,
                    contents=contents,
                )

                # Apply interior color if specified
                if actual_color is not None:
                    annotation.interior_color = actual_color

                return annotation

        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except (TypeError, PdfValidationException) as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)

    def delete_stamp_by_id(self, *args: Any) -> bool:
        """Delete stamps from the bound document by their unique identifier.

        This method supports two overloads that mirror Aspose.PDF for Python via .NET:

        **Overload 1: Delete stamp from a specific page**
        ``delete_stamp_by_id(page_number, stamp_id)``

        **Overload 2: Delete stamp from all pages**
        ``delete_stamp_by_id(stamp_id)``

        Parameters
        ----------
        page_number : int, optional
            1-based page index where the stamp will be deleted. Required for Overload 1.
        stamp_id : int or str, optional
            The unique stamp identifier (stored in annotation's ``/NM`` entry).
            Can be a single string ID or a single integer (converted to "stamp_{id}").
            Required for Overload 1.

        Returns
        -------
        bool
            ``True`` if the operation completed successfully, ``False`` on failure.

        Notes
        -----
        - For Overload 1, both page_number and stamp_id must be provided.
        - For Overload 2, call with a single stamp_id argument to delete stamps
          with that ID from all pages.
        - Stamp IDs are stable unique identifiers generated when stamps are created.
          Deleting a stamp does not change the IDs of other stamps.
        - The stamp_id parameter accepts either the unique string identifier
          (e.g., "stamp_1") or an integer (e.g., 1 which becomes "stamp_1").

        Examples
        --------
        Delete stamp with ID 1 from page 1::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            editor.delete_stamp_by_id(1, 1)
            editor.save("output.pdf")

        Delete stamp with ID "stamp_2" from all pages::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            editor.delete_stamp_by_id("stamp_2")
            editor.save("output.pdf")
        """
        try:
            self._ensure_not_disposed()
            self._operation_start()
            if self._document is None:
                return self._operation_fail(
                    AsposePdfException("No document is bound; call bind_pdf first")
                )

            # Determine which overload to use based on number of arguments
            if len(args) == 1:
                # Overload 2: delete stamp from all pages with single stamp_id argument
                stamp_id = args[0]
                if isinstance(stamp_id, int):
                    stamp_ids = [f"stamp_{stamp_id}"]
                elif isinstance(stamp_id, str):
                    stamp_ids = [stamp_id]
                else:
                    raise TypeError(
                        f"stamp_id must be an integer or string, got {type(stamp_id).__name__}"
                    )

                # Search all pages for stamps with these IDs
                # We need to track indices carefully since deletion shifts them
                # Get all annotations first, then delete from the end per page
                annotations_to_delete = []
                for page_idx in range(self.document.page_count):
                    page = self.document._page_at(page_idx)
                    for annotation in page.annotations:
                        if annotation.get_property("NM") in stamp_ids:
                            annotations_to_delete.append((page_idx, annotation._index))

                # Delete from highest index to lowest per page to avoid index shifting issues
                for page_idx, index in sorted(annotations_to_delete, key=lambda x: (x[0], x[1]), reverse=True):
                    engine = self.document._engine_pdf
                    engine.delete_annotation(page_idx, index)

                return True

            elif len(args) == 2:
                # Overload 1: delete stamp from specific page
                page_number, stamp_id = args

                # Validate page number
                if not isinstance(page_number, int) or page_number < 1:
                    raise TypeError(f"page_number must be a positive integer, got {page_number}")

                # Convert to 0-based index
                page_idx = page_number - 1

                # Validate page exists
                if page_idx >= self.document.page_count:
                    return self._operation_fail(
                        AsposePdfException(f"Page {page_number} does not exist (document has {self.document.page_count} pages)")
                    )

                # Normalize stamp_id to list of IDs
                if isinstance(stamp_id, int):
                    stamp_ids = [f"stamp_{stamp_id}"]
                elif isinstance(stamp_id, str):
                    stamp_ids = [stamp_id]
                else:
                    raise TypeError(
                        f"stamp_id must be an integer or string, got {type(stamp_id).__name__}"
                    )

                # Find and delete stamps with matching IDs on this page
                page = self.document._page_at(page_idx)
                deleted = 0

                # We need to track indices carefully since deletion shifts them
                # Get all annotations first, then delete from the end
                annotations_to_delete = []
                for annotation in page.annotations:
                    if annotation.get_property("NM") in stamp_ids:
                        annotations_to_delete.append(annotation._index)

                # Delete from highest index to lowest to avoid index shifting issues
                for index in sorted(annotations_to_delete, reverse=True):
                    engine = self.document._engine_pdf
                    engine.delete_annotation(page_idx, index)
                    deleted += 1

                return True

            else:
                return self._operation_fail(
                    AsposePdfException(
                        "delete_stamp_by_id requires 1 or 2 arguments, "
                        f"got {len(args)} arguments"
                    )
                )

        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except (TypeError, AsposePdfException, PdfValidationException) as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)

    def delete_stamp_by_ids(self, *args: Any) -> bool:
        """Delete stamps from the bound document by their unique identifiers.

        This method supports two overloads that mirror Aspose.PDF for Python via .NET:

        **Overload 1: Delete stamps from a specific page**
        ``delete_stamp_by_ids(page_number, stamp_ids)``

        **Overload 2: Delete stamps from all pages**
        ``delete_stamp_by_ids(stamp_ids)``

        Parameters
        ----------
        page_number : int, optional
            1-based page index where the stamps will be deleted. Required for Overload 1.
        stamp_ids : list of int or str
            List of unique stamp identifiers (stored in annotation's ``/NM`` entry).
            Can be a list of string IDs or a list of integers (each converted to "stamp_{id}").
            Required for both overloads.

        Returns
        -------
        bool
            ``True`` if the operation completed successfully, ``False`` on failure.

        Notes
        -----
        - For Overload 1, both page_number and stamp_ids must be provided.
        - For Overload 2, call with a single list of stamp_ids to delete stamps
          with those IDs from all pages.
        - Stamp IDs are stable unique identifiers generated when stamps are created.
          Deleting stamps does not change the IDs of other stamps.
        - The stamp_ids parameter accepts a list of either string identifiers
          (e.g., ["stamp_1", "stamp_2"]) or integers (e.g., [1, 2] which become ["stamp_1", "stamp_2"]).

        Examples
        --------
        Delete stamps with IDs 1 and 2 from page 1::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            editor.delete_stamp_by_ids(1, [1, 2])
            editor.save("output.pdf")

        Delete stamps with IDs "stamp_2" and "stamp_3" from all pages::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            editor.delete_stamp_by_ids(["stamp_2", "stamp_3"])
            editor.save("output.pdf")
        """
        try:
            self._ensure_not_disposed()
            self._operation_start()
            if self._document is None:
                return self._operation_fail(
                    AsposePdfException("No document is bound; call bind_pdf first")
                )

            # Determine which overload to use based on number of arguments
            if len(args) == 1:
                # Overload 2: delete stamps from all pages with single stamp_ids argument
                stamp_ids_input = args[0]

                # Normalize stamp IDs using helper method
                ok, result = self._normalize_stamp_ids(stamp_ids_input)
                if not ok:
                    return self._operation_fail(result)
                stamp_ids = result

                # Search all pages for stamps with these IDs
                # We need to track indices carefully since deletion shifts them
                # Get all annotations first, then delete from the end per page
                annotations_to_delete = []
                for page_idx in range(self.document.page_count):
                    page = self.document._page_at(page_idx)
                    for annotation in page.annotations:
                        if annotation.get_property("NM") in stamp_ids:
                            annotations_to_delete.append((page_idx, annotation._index))

                # Delete from highest index to lowest per page to avoid index shifting issues
                for page_idx, index in sorted(annotations_to_delete, key=lambda x: (x[0], x[1]), reverse=True):
                    engine = self.document._engine_pdf
                    engine.delete_annotation(page_idx, index)

                return True

            elif len(args) == 2:
                # Overload 1: delete stamps from specific page
                page_number, stamp_ids_input = args

                # Validate page number
                if not isinstance(page_number, int) or page_number < 1:
                    return self._operation_fail(
                        AsposePdfException(
                            f"page_number must be a positive integer, got {page_number}"
                        )
                    )

                # Convert to 0-based index
                page_idx = page_number - 1

                # Validate page exists
                if page_idx >= self.document.page_count:
                    return self._operation_fail(
                        AsposePdfException(
                            f"Page {page_number} does not exist (document has {self.document.page_count} pages)"
                        )
                    )

                # Normalize stamp IDs using helper method
                ok, result = self._normalize_stamp_ids(stamp_ids_input)
                if not ok:
                    return self._operation_fail(result)
                stamp_ids = result

                # Find and delete stamps with matching IDs on this page
                page = self.document._page_at(page_idx)

                # We need to track indices carefully since deletion shifts them
                # Get all annotations first, then delete from the end
                annotations_to_delete = []
                for annotation in page.annotations:
                    if annotation.get_property("NM") in stamp_ids:
                        annotations_to_delete.append(annotation._index)

                # Delete from highest index to lowest to avoid index shifting issues
                for index in sorted(annotations_to_delete, reverse=True):
                    engine = self.document._engine_pdf
                    engine.delete_annotation(page_idx, index)

                return True

            else:
                return self._operation_fail(
                    AsposePdfException(
                        "delete_stamp_by_ids requires 1 or 2 arguments, "
                        f"got {len(args)} arguments"
                    )
                )

        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except (TypeError, AsposePdfException, PdfValidationException) as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)

    def _normalize_stamp_ids(self, stamp_ids_input: Any, allow_single: bool = False) -> tuple[bool, list[str] | AsposePdfException]:
        """Normalize stamp IDs to a list of string IDs.

        Parameters
        ----------
        stamp_ids_input : list, tuple, int, or str
            Input stamp IDs which can be a list/tuple of integers/strings,
            or a single integer/string if allow_single is True.
        allow_single : bool, optional
            If True, accept single int or str and convert to single-item list.
            Default False.

        Returns
        -------
        tuple[bool, list[str] | AsposePdfException]
            (True, list_of_string_ids) on success, (False, exception) on failure.
        """
        # Handle list/tuple input
        if isinstance(stamp_ids_input, (list, tuple)):
            stamp_ids = []
            for stamp_id in stamp_ids_input:
                if isinstance(stamp_id, int):
                    stamp_ids.append(f"stamp_{stamp_id}")
                elif isinstance(stamp_id, str):
                    stamp_ids.append(stamp_id)
                else:
                    return False, AsposePdfException(
                        f"Each stamp_id must be an integer or string, got {type(stamp_id).__name__}"
                    )
            # Deduplicate while preserving order
            stamp_ids = list(dict.fromkeys(stamp_ids))
            return True, stamp_ids

        # Handle single integer or string only if allow_single is True
        if allow_single:
            if isinstance(stamp_ids_input, int):
                return True, [f"stamp_{stamp_ids_input}"]
            elif isinstance(stamp_ids_input, str):
                return True, [stamp_ids_input]
            else:
                return False, AsposePdfException(
                    f"stamp_ids must be a list or tuple of integers or strings, got {type(stamp_ids_input).__name__}"
                )

        # Not allow_single and not a list/tuple
        return False, AsposePdfException(
            f"stamp_ids must be a list or tuple of integers or strings, got {type(stamp_ids_input).__name__}"
        )

    def create_polygon(
        self,
        line_info: Any,
        page_number: int,
        rect: Any,
        contents: str,
    ) -> Any:
        """Create a polygon annotation on the page.

        Parameters
        ----------
        line_info : LineInfo
            The LineInfo object containing border_style and vertice_coordinate.
        page_number : int
            1-based page index where the polygon annotation will be placed.
        rect : tuple[float, float, float, float] or Rectangle
            The annotation rectangle. Accepts a 4-element tuple (x0, y0, x1, y1)
            in user space units, or a Rectangle object from aspose.pydrawing.
        contents : str
            The annotation's contents (``/Contents``), a description or label text.

        Returns
        -------
        PolygonAnnotation
            The created polygon annotation object.

        Raises
        ------
        TypeError
            If line_info is not a LineInfo instance.

        Examples
        --------
        Add a polygon annotation::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            line_info = LineInfo()
            line_info.border_style = 0
            line_info.vertice_coordinate = [100, 200, 150, 260, 220, 220, 200, 160]
            editor.create_polygon(line_info, 1, (90, 150, 150, 120), "Polygon annotation")
            editor.save("output.pdf")
        """
        self._ensure_not_disposed()
        self._operation_start()
        try:
            # Validate line_info
            if not isinstance(line_info, LineInfo):
                raise TypeError(
                    f"line_info must be a LineInfo instance, got {type(line_info).__name__}"
                )

            # Convert to 0-based index
            index = page_number - 1
            page = self.document._page_at(index)

            # Convert rect to tuple if it's a Rectangle object
            rect_tuple = self._convert_rect_to_tuple(rect)

            # Extract border style and convert to PDF annotation border
            border_width, border_style, border_dash = self._get_annotation_border(line_info)

            # Create the polygon annotation with vertices
            annotation = page.annotations.add_polygon(
                vertices=line_info.vertice_coordinate,
                contents=contents,
                rect=tuple(float(v) for v in rect_tuple),
            )

            # Apply border style if specified
            if border_width is not None:
                annotation.border_width = border_width
            if border_style is not None:
                annotation.border_style = border_style
            if border_dash:
                annotation.border_dash = border_dash

            return annotation
        except TypeError:
            raise
        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except PdfValidationException as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)

    @staticmethod
    def _normalize_rect(rect: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
        """Normalize a rectangle so that x0 <= x1 and y0 <= y1.

        Parameters
        ----------
        rect : tuple[float, float, float, float]
            The rectangle as (x0, y0, x1, y1).

        Returns
        -------
        tuple[float, float, float, float]
            The normalized rectangle where x0 <= x1 and y0 <= y1.
        """
        x0, y0, x1, y1 = rect
        if x0 > x1:
            x0, x1 = x1, x0
        if y0 > y1:
            y0, y1 = y1, y0
        return (x0, y0, x1, y1)

    @staticmethod
    def _convert_rect_to_tuple(rect: Any) -> tuple[float, float, float, float]:
        """Convert a Rectangle object to a PDF annotation rectangle tuple.

        Parameters
        ----------
        rect : Any
            The rectangle to convert.

        Returns
        -------
        tuple[float, float, float, float]
            The rectangle as (x0, y0, x1, y1).

        Raises
        ------
        TypeError
            If rect is not a tuple/list of 4 numbers or a Rectangle-like object.
        ValueError
            If rect is a tuple/list with incorrect number of elements.

        Notes
        -----
        Rectangle-like objects are supported based on their attribute structure:
        - Objects with x, y, width, height attributes are converted to (x, y, x+width, y+height)
        - Objects with left, top, right, bottom attributes are used directly as coordinates
        - Objects with both sets of attributes will use x,y,width,height first
        - Self-referential objects (where attributes return the object itself) are rejected
        """
        # If it's already a tuple or list, return it
        if isinstance(rect, (tuple, list)):
            if len(rect) != 4:
                raise ValueError(f"rect must have 4 elements, got {len(rect)}")
            normalized = tuple(float(v) for v in rect)
            return PdfContentEditor._normalize_rect(normalized)

        # Handle Rectangle-like objects
        rect_type = type(rect).__name__
        if "Rectangle" in rect_type:
            # First try __dict__ to avoid triggering __getattr__ which may return self
            try:
                if hasattr(rect, "__dict__"):
                    attrs = rect.__dict__
                    if "x" in attrs and "y" in attrs:
                        x_val = attrs["x"]
                        y_val = attrs["y"]
                        width_val = attrs.get("width", None)
                        height_val = attrs.get("height", None)

                        # Only use real numeric values, not self-references
                        def _is_real_number(val: Any) -> bool:
                            # Check for self-reference: val is the same object as rect
                            if val is rect:
                                return False
                            return isinstance(val, (int, float)) and not isinstance(val, bool)

                        if _is_real_number(x_val) and _is_real_number(y_val):
                            left = float(x_val)
                            top = float(y_val)
                            if _is_real_number(width_val):
                                right = left + float(width_val)
                            else:
                                right = left + 1.0
                            if _is_real_number(height_val):
                                bottom = top + float(height_val)
                            else:
                                bottom = top + 1.0
                            result = (left, top, right, bottom)
                            return PdfContentEditor._normalize_rect(result)
            except (TypeError, ValueError, AttributeError):
                pass

            # Fall back to getattr with proper type checking
            try:
                if hasattr(rect, "x") and hasattr(rect, "y"):
                    x = getattr(rect, "x")
                    y = getattr(rect, "y")
                    width = getattr(rect, "width", None)
                    height = getattr(rect, "height", None)

                    # Check if values are self-references
                    def _is_real_number(val: Any) -> bool:
                        # Check for self-reference: val is the same object as rect
                        if val is rect:
                            return False
                        return isinstance(val, (int, float)) and not isinstance(val, bool)

                    if _is_real_number(x) and _is_real_number(y):
                        left = float(x)
                        top = float(y)
                        if _is_real_number(width):
                            right = left + float(width)
                        else:
                            right = left + 1.0
                        if _is_real_number(height):
                            bottom = top + float(height)
                        else:
                            bottom = top + 1.0
                        result = (left, top, right, bottom)
                        return PdfContentEditor._normalize_rect(result)
            except (TypeError, ValueError, AttributeError):
                pass

            # Try left, top, right, bottom if x,y,width,height didn't work
            # Note: objects with both sets of attributes will use x,y,width,height first
            try:
                if hasattr(rect, "left") and hasattr(rect, "top"):
                    left_val = getattr(rect, "left")
                    top_val = getattr(rect, "top")
                    right_val = getattr(rect, "right", None)
                    bottom_val = getattr(rect, "bottom", None)

                    def _is_real_number(val: Any) -> bool:
                        # Check for self-reference: val is the same object as rect
                        if val is rect:
                            return False
                        return isinstance(val, (int, float)) and not isinstance(val, bool)

                    if _is_real_number(left_val) and _is_real_number(top_val):
                        left = float(left_val)
                        top = float(top_val)
                        if _is_real_number(right_val):
                            right = float(right_val)
                        else:
                            right = left + 1.0
                        if _is_real_number(bottom_val):
                            bottom = float(bottom_val)
                        else:
                            bottom = top + 1.0
                        result = (left, top, right, bottom)
                        return PdfContentEditor._normalize_rect(result)
            except (TypeError, ValueError, AttributeError):
                pass

        # Check for Rectangle-like objects with left/top/right/bottom
        try:
            if hasattr(rect, "left") and hasattr(rect, "top") and hasattr(rect, "right") and hasattr(rect, "bottom"):
                result = (
                    float(getattr(rect, "left")),
                    float(getattr(rect, "top")),
                    float(getattr(rect, "right")),
                    float(getattr(rect, "bottom")),
                )
                return PdfContentEditor._normalize_rect(result)
        except (TypeError, ValueError):
            pass

        # Check for Rectangle-like objects with x/y/width/height
        try:
            if hasattr(rect, "x") and hasattr(rect, "y") and hasattr(rect, "width") and hasattr(rect, "height"):
                result = (
                    float(getattr(rect, "x")),
                    float(getattr(rect, "y")),
                    float(getattr(rect, "x")) + float(getattr(rect, "width")),
                    float(getattr(rect, "y")) + float(getattr(rect, "height")),
                )
                return PdfContentEditor._normalize_rect(result)
        except (TypeError, ValueError):
            pass

        # Try to iterate over the object (for tuple/list that passed initial check)
        try:
            normalized = tuple(float(v) for v in rect)
            return PdfContentEditor._normalize_rect(normalized)
        except (TypeError, ValueError):
            pass

        raise TypeError(
            f"rect must be a tuple/list of 4 numbers or a Rectangle-like object, got {type(rect).__name__}"
        )

    def _get_annotation_border(self, line_info: Any) -> tuple[float, str | None, tuple[float, ...]]:
        """Extract border properties from LineInfo for annotations.

        Parameters
        ----------
        line_info : LineInfo
            The LineInfo object containing border_style and vertice_coordinate.

        Returns
        -------
        tuple[float, str | None, tuple[float, ...]]
            A tuple of (border_width, border_style, border_dash).
        """
        border_width: float | None = None
        border_style: str | None = None
        border_dash: tuple[float, ...] = ()

        if line_info.border_style == 0:  # Solid
            border_width = 1.0
            border_style = "S"
        elif line_info.border_style == 1:  # Dashed
            border_width = 1.0
            border_style = "D"
            border_dash = (3, 2)
        elif line_info.border_style == 2:  # Beveled
            border_width = 1.0
            border_style = "B"
        elif line_info.border_style == 3:  # Insert
            border_width = 1.0
            border_style = "I"
        elif line_info.border_style == 4:  # Underline
            border_width = 1.0
            border_style = "U"

        return (border_width, border_style, border_dash)


    def add_document_attachment(
        self,
        file_attachment_path: Any,
        description_or_name: str,
        description: str | None = None,
        *,
        mime: str | None = None,
        creation_date=None,
        mod_date=None,
        relationship: str | None = None,
        compress: bool = True,
    ) -> None:
        """Add a document-level file attachment.

        This method supports two overloads that mirror Aspose.PDF for Python via .NET:

        **Overload 1: From file path**
        ``add_document_attachment(file_attachment_path, description)``

        **Overload 2: From stream with explicit name**
        ``add_document_attachment(attachment_stream, name, description)``

        Parameters
        ----------
        file_attachment_path : str, Path, or BinaryIO
            The file path (str or Path) or a binary stream (file-like object)
            containing the attachment data.
        description_or_name : str
            When *file_attachment_path* is a file path, this is the description.
            When *file_attachment_path* is a stream, this is the filename to use
            for the attachment (the description must be provided as the third argument).
        description : str, optional
            A human-readable description of the attachment (``/Desc`` entry).
            Required when *file_attachment_path* is a stream; ignored when it's a path.
        mime : str, optional
            The MIME type of the file (``/Subtype`` entry for the embedded file).
            Defaults to ``"application/octet-stream"``.
        creation_date : datetime or str, optional
            Creation date for the embedded file (stored in ``/Params``).
        mod_date : datetime or str, optional
            Modification date for the embedded file (stored in ``/Params``).
        relationship : str, optional
            The associated-file relationship (``/AFRelationship``).
            Must be one of: ``"Source"``, ``"Data"``, ``"Alternative"``,
            ``"Supplement"``, ``"EncryptedPayload"``, ``"FormData"``,
            ``"Schema"``, or ``"Unspecified"``. Defaults to ``"Unspecified"``.
        compress : bool, optional
            Whether to compress the attachment payload with Flate compression.
            Defaults to ``True``.

        Raises
        ------
        AsposePdfException
            If the facade is disposed or no document is bound.
        TypeError
            If file_attachment_path is not a file path or binary stream.

        Examples
        --------
        Add attachment from file path::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            editor.add_document_attachment("attachment.txt", "Attachment description")
            editor.save("output.pdf")

        Add attachment from stream with explicit name and description::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            with open("attachment.txt", "rb") as f:
                editor.add_document_attachment(f, "attachment.txt", "Attachment description")
            editor.save("output.pdf")
        """
        self._ensure_not_disposed()
        self._operation_start()

        if self._document is None:
            raise AsposePdfException("No document is bound; call bind_pdf first")

        # Determine if this is the 2-arg or 3-arg overload
        # Overload 1: (file_path, description)
        # Overload 2: (stream, name, description)
        if isinstance(file_attachment_path, (str, Path)):
            # Overload 1: file path
            file_path = Path(file_attachment_path)
            name = file_path.name
            content_path = file_attachment_path
            # Read file content
            with open(content_path, "rb") as f:
                content = f.read()
            desc = description_or_name
        elif hasattr(file_attachment_path, "read"):
            # Overload 2: stream
            # description_or_name is the filename, description is the description
            name = description_or_name
            content = file_attachment_path.read()
            desc = description
        else:
            raise TypeError(
                f"file_attachment_path must be a file path or binary stream, "
                f"got {type(file_attachment_path).__name__}"
            )

        # Ensure name is a string
        if not isinstance(name, str):
            raise TypeError(f"Filename must be a string, got {type(name).__name__}")

        # Ensure description is a string
        if desc is not None and not isinstance(desc, str):
            raise TypeError(f"Description must be a string, got {type(desc).__name__}")

        # Add the attachment to the document
        self._document.add_attachment(
            name=name,
            content=content,
            mime=mime,
            description=desc,
            creation_date=creation_date,
            mod_date=mod_date,
            relationship=relationship,
            compress=compress,
        )

    def create_file_attachment(
        self,
        rect: Any,
        contents: str,
        file_path: Any,
        page: int,
        name: str,
    ) -> Any:
        """Create a file attachment annotation on the page.

        This method creates a file attachment annotation (also known as a
        "paperclip" annotation) that embeds a file at a specific location
        on a page. The annotation appears as a clickable icon on the page.

        Parameters
        ----------
        rect : tuple[float, float, float, float] or Rectangle
            The annotation rectangle. Accepts a 4-element tuple (x0, y0, x1, y1)
            in user space units, or a Rectangle object from aspose.pydrawing.
        contents : str
            The annotation's contents (``/Contents``), a description or label text.
        file_path : str or Path
            The file path containing the attachment data.
        page : int
            1-based page index where the file attachment annotation will be placed.
        name : str
            The filename to use for the embedded file.

        Returns
        -------
        FileAttachmentAnnotation
            The created file attachment annotation object.

        Raises
        ------
        AsposePdfException
            If the facade is disposed or no document is bound.
        TypeError
            If file_path is not a file path (str or Path).

        Examples
        --------
        Add file attachment annotation from file path::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            editor.create_file_attachment(
                (100, 520, 120, 540),
                "Attachment annotation contents",
                "attachment.txt",
                1,
                "PushPin"
            )
            editor.save("output.pdf")
        """
        self._ensure_not_disposed()
        self._operation_start()
        try:
            # Validate page number
            if not isinstance(page, int) or page < 1:
                raise TypeError(f"page must be a positive integer, got {page}")

            # Convert to 0-based index
            page_index = page - 1

            # Get the page
            if page_index >= self.document.page_count:
                raise PdfValidationException(f"Page {page} does not exist (document has {self.document.page_count} pages)")

            page_obj = self.document._page_at(page_index)

            # Read file content from path
            if not isinstance(file_path, (str, Path)):
                raise TypeError(
                    f"file_path must be a file path (str or Path), "
                    f"got {type(file_path).__name__}"
                )

            Path(file_path)
            with open(file_path, "rb") as f:
                content = f.read()

            # Create FileSpecification
            from aspose_pdf import FileSpecification

            file_spec = FileSpecification(
                name=name,
                contents=content,
            )

            # Convert rect to tuple if it's a Rectangle object
            rect_tuple = self._convert_rect_to_tuple(rect)
            rect_tuple = tuple(float(v) for v in rect_tuple)

            # Add file attachment annotation
            annotation = page_obj.annotations.add_file_attachment(
                rect=rect_tuple,
                file=file_spec,
                contents=contents,
                title=name,
                icon="PushPin",
                compress=True,
            )

            return annotation

        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except (TypeError, PdfValidationException) as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)

    def create_square_circle(
        self,
        rect: Any,
        contents: str,
        clr: Any,
        square: bool,
        page: int,
        border_width: float,
    ) -> Any:
        """Create a square-circle annotation on the page.

        This method creates either a SquareAnnotation (when square=True) or a
        CircleAnnotation (when square=False) on the specified page.

        Parameters
        ----------
        rect : tuple[float, float, float, float] or Rectangle
            The annotation rectangle. Accepts a 4-element tuple (x0, y0, x1, y1)
            in user space units, or a Rectangle object from aspose.pydrawing.
        contents : str
            The annotation's contents (``/Contents``), a description or label text.
        clr : Color or tuple
            The color for the annotation border.
        square : bool
            If True, creates a SquareAnnotation; if False, creates a CircleAnnotation.
        page : int
            1-based page index where the annotation will be placed.
        border_width : float
            The width of the annotation border.

        Returns
        -------
        SquareAnnotation or CircleAnnotation
            The created annotation object.

        Examples
        --------
        Add a square annotation::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            editor.create_square_circle(
                (100, 300, 200, 400),
                "This is square annotation",
                Color.blue,
                True,
                1,
                3
            )
            editor.save("output.pdf")

        Add a circle annotation::

            editor = PdfContentEditor()
            editor.bind_pdf("document.pdf")
            editor.create_square_circle(
                (100, 300, 200, 400),
                "This is circle annotation",
                Color.blue,
                False,
                1,
                3
            )
            editor.save("output.pdf")
        """
        self._ensure_not_disposed()
        self._operation_start()
        try:
            # Validate page number
            if not isinstance(page, int) or page < 1:
                raise TypeError(f"page must be a positive integer, got {page}")

            # Convert to 0-based index
            page_index = page - 1

            # Get the page
            if page_index >= self.document.page_count:
                raise PdfValidationException(f"Page {page} does not exist (document has {self.document.page_count} pages)")

            page_obj = self.document._page_at(page_index)

            # Convert rect to tuple if it's a Rectangle object
            rect_tuple = self._convert_rect_to_tuple(rect)
            rect_tuple = tuple(float(v) for v in rect_tuple)

            # Determine the annotation subtype and call the appropriate method
            if square:
                annotation = page_obj.annotations.add_square(
                    rect=rect_tuple,
                    contents=contents,
                    color=clr,
                    border_width=float(border_width),
                )
            else:
                annotation = page_obj.annotations.add_circle(
                    rect=rect_tuple,
                    contents=contents,
                    color=clr,
                    border_width=float(border_width),
                )

            return annotation

        except PDF_OPERATION_ERRORS as exc:
            return self._operation_fail(exc)
        except (TypeError, PdfValidationException) as exc:
            return self._operation_fail(exc)
        except Exception as exc:
            return self._operation_fail(exc)


class LineInfo:
    """Represents the information of a line for polygon and polyline annotations.

    This class provides compatibility with Aspose.PDF for Python via .NET.
    It stores line properties used by PdfContentEditor.create_polygon method.

    Constructors:
        LineInfo() - Creates a new empty LineInfo instance.

    Properties:
        border_style: Gets or sets the border style of a line.
            0 represents solid, 1 represents dashed, 2 represents beveled,
            3 represents insert, 4 represents underline.
        vertice_coordinate: Gets or sets an array of numbers representing
            the alternating horizontal and vertical coordinates of each vertex.
    """

    def __init__(self) -> None:
        """Initialize a LineInfo object with default values.

        The border_style defaults to 0 (solid) and vertice_coordinate defaults
        to an empty list.
        """
        self._border_style: int = 0
        self._vertice_coordinate: list[float] = []

    @property
    def border_style(self) -> int:
        """The border style of the line.

        Returns the stored border style value (0=solid, 1=dashed, 2=beveled,
        3=insert, 4=underline).
        """
        return self._border_style

    @border_style.setter
    def border_style(self, value: int) -> None:
        """Set the border style.

        Args:
            value: The border style value (0=solid, 1=dashed, 2=beveled,
                3=insert, 4=underline).

        Raises:
            TypeError: If value is not an integer.
        """
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(
                f"border_style must be an integer, got {type(value).__name__}"
            )
        self._border_style = value

    @property
    def vertice_coordinate(self) -> list[float]:
        """The vertex coordinates of the line.

        Returns a list of numbers representing alternating horizontal and
        vertical coordinates of each vertex.
        """
        return list(self._vertice_coordinate)

    @vertice_coordinate.setter
    def vertice_coordinate(self, value: Any) -> None:
        """Set the vertex coordinates.

        Args:
            value: A list of numbers representing alternating horizontal and
                vertical coordinates.

        Raises:
            TypeError: If value is not a list or contains non-numeric values.
        """
        if value is None:
            self._vertice_coordinate = []
            return

        # Explicitly require a list type (not string, not any iterable)
        if not isinstance(value, list):
            raise TypeError(
                f"vertice_coordinate must be a list, got {type(value).__name__}"
            )

        # Validate and convert each element
        result: list[float] = []
        for i, item in enumerate(value):
            if isinstance(item, bool) or not isinstance(item, (int, float)):
                raise TypeError(
                    f"vertice_coordinate[{i}] must be a number, got {type(item).__name__}"
                )
            result.append(float(item))

        self._vertice_coordinate = result


class Stamp:
    """A stamp that can be applied to a PDF document.

    This class provides compatibility with Aspose.PDF for Python via .NET.
    Use :meth:`bind_image` to set the image for the stamp, then pass the stamp
    to :meth:`PdfFileStamp.add_stamp`.

    Constructor:
        Stamp(): Creates an empty stamp.

    Example:
        stamp = pdf_facades.Stamp()
        stamp.bind_image("logo.png")
        pdf_stamper.add_stamp(stamp)
    """

    def __init__(self) -> None:
        """Initialize an empty Stamp."""
        self._image: Any = None
        self._width: float | None = None
        self._height: float | None = None
        self.opacity: float = 1.0
        self.rotate: float = 0.0
        self.background: bool = False
        self.horizontal_alignment: Any = None
        self.vertical_alignment: Any = None
        self.x_indent: float = 0.0
        self.y_indent: float = 0.0
        self.zoom: float = 1.0
        self.artifact: bool = True
        self._image_stamp: Any = None
        from aspose_pdf.stamps import HorizontalAlignment, VerticalAlignment
        self.horizontal_alignment = HorizontalAlignment.CENTER
        self.vertical_alignment = VerticalAlignment.CENTER

    def bind_image(self, image: str | Path | bytes | bytearray) -> None:
        """Set the image for this stamp.

        Args:
            image: The image source - a file path (str or Path) or image data (bytes or bytearray).

        Raises:
            TypeError: If image is not a string, Path, bytes, or bytearray.
        """
        if isinstance(image, (str, Path)):
            self._image = str(image)
        elif isinstance(image, (bytes, bytearray)):
            self._image = bytes(image)
        else:
            raise TypeError(
                f"image must be a string, Path, bytes, or bytearray, got {type(image).__name__}"
            )

    def _get_image_stamp(self) -> Any:
        """Get or create the underlying ImageStamp."""
        if self._image_stamp is None:
            from aspose_pdf.stamps import ImageStamp

            self._image_stamp = ImageStamp(
                image=self._image,
                width=self._width,
                height=self._height,
                opacity=self.opacity,
                rotate=self.rotate,
                background=self.background,
                horizontal_alignment=self.horizontal_alignment,
                vertical_alignment=self.vertical_alignment,
                x_indent=self.x_indent,
                y_indent=self.y_indent,
                zoom=self.zoom,
                artifact=self.artifact,
            )
        return self._image_stamp

    def _placement(self) -> dict[str, Any]:
        """Return the placement dictionary."""
        return self._get_image_stamp()._placement()

    def _content(self, pdf: Any, page_index: int) -> tuple[bytes, tuple[float, float], Any]:
        """Return the stamp content."""
        return self._get_image_stamp()._content(pdf, page_index)

    def _reusable(self) -> bool:
        """Return whether the stamp can be reused across pages."""
        return self._get_image_stamp()._reusable()

    def _artifact(self) -> dict[str, Any] | None:
        """Return the artifact metadata."""
        return self._get_image_stamp()._artifact()
