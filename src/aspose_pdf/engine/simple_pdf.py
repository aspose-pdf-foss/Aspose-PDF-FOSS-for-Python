"""
SimplePdf - Native Python PDF engine for aspose_pdf SDK.
Provides parsing, writing, and manipulation of PDF documents.
"""

from __future__ import annotations

import datetime
import hashlib
import logging
import math
import mmap
import re
import struct
import zlib
from collections import namedtuple
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
)

from ..exceptions import (
    CONTENT_PARSER_RECOVERABLE,
    PDF_OPERATION_ERRORS,
    PDF_STREAM_DECODE_ERRORS,
    AsposePdfException,
    FontEmbeddingException,
    PdfIOException,
    PdfParseException,
    PdfResourceLimitException,
    PdfSecurityException,
    PdfValidationException,
)
from ..load_limits import PdfLoadLimits, _coerce_limits, _LoadBudget, _read_limited
from ..signature import PdfSignature
from . import conformance, page_labels
from .content_authoring import (
    AuthoredImage,
    build_cid_text_stream,
    build_image_stream,
    build_positioned_cid_text_stream,
    build_text_stream,
    prepare_image,
    safe_resource_name,
    wrap_artifact,
    wrap_marked_content,
)
from .content_isolation import Isolation, isolation_for
from .content_stream_parser import (
    ContentStreamParser,
    parse_image_placements_from_content,
)
from .cos import (
    AnnotationName,
    PdfArray,
    PdfBoolean,
    PdfDictionary,
    PdfDocument,
    PdfIndirectReference,
    PdfName,
    PdfNull,
    PdfNumber,
    PdfStream,
    PdfString,
    annotation_value_to_cos,
    decode_pdf_text_string,
)
from .data.xmp import (
    STANDARD_XMP_NAMESPACES,
    XmpArray,
    XmpField,
    XmpPacket,
    parse_xmp,
    serialize_xmp,
)
from .encryption import (
    IDENTITY_ALGORITHM,
    EncryptionUtils,
    attach_document_decryption,
    decrypt_object_in_place,
    normalize_encryption_algorithm,
)
from .file_output import write_file_atomically
from .filters import StreamDecoder
from .form_fields import (
    field_attribute,
    field_quadding,
    form_value,
    list_box_top_index,
    validate_choice_value,
    validate_top_index,
)
from .image_fitting import fit_image_geometry, validate_anchor, validate_fit_box
from .incremental_update import IncrementalUpdate
from .pdf_matrix import affine_decimal_to_float, image_placement_bbox
from .pdf_parser_cos import PdfCosParser, pdf_header_offset, pdf_header_version
from .pdf_writer_cos import PdfCosWriter
from .pubsec import PUBSEC_FILTER, subfilter_for
from .redaction import RedactionContext, clear_alternate_text
from .text_edit import redact_text_in_content, replace_text_in_content

if TYPE_CHECKING:
    import datetime

    from ..font_registry import FontDescriptor
    from ..optimization import OptimizationOptions
    from ..text_layout import TextLayoutOptions

logger = logging.getLogger("aspose_pdf")


def _info_cos_text(value: Any) -> str | None:
    """The text ``doc.info`` shows for an ``/Info`` value, or ``None``.

    ``/Info`` is mostly text strings, but 14.3.3 types ``/Trapped`` as a
    **name** and lets a producer add entries of its own of any type at all.
    Rendering one used to be ``str(value)`` on whatever the parser returned, so
    a name arrived as ``"PdfName(/True)"`` -- the repr of a COS wrapper -- and
    was written back out as a *string* containing it. Every type gets its own
    rendering here, and what has no faithful text (an array, a dictionary, a
    null) gets ``None``: it stays in the file untouched rather than being
    flattened into a string.
    """
    if isinstance(value, PdfString):
        return decode_pdf_text_string(value)
    if isinstance(value, PdfName):
        return value.name.lstrip("/")
    if isinstance(value, PdfBoolean):
        return "true" if value.value else "false"
    if isinstance(value, PdfNumber):
        return str(value.value)
    return None


def _ordered_box(values) -> tuple[float, float, float, float]:
    """A rectangle as ``(x0, y0, x1, y1)`` with its corners put in order.

    ISO 32000-1 7.9.5: a rectangle names any two diagonally opposite corners,
    so one written back-to-front describes the same rectangle.
    """
    x0, y0, x1, y1 = (float(v) for v in values[:4])
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


DEFAULT_MEDIA_BOX = (0.0, 0.0, 612.0, 792.0)


def _usable_media_box(items, to_number) -> tuple[float, float, float, float]:
    """A page's media box from its ``/MediaBox`` items, or US Letter instead.

    A page has to have a size, so a ``/MediaBox`` that cannot give one is
    replaced rather than passed on: too few entries, an entry that is not a
    number, one that is infinite or NaN, or a rectangle with no area. All of
    those used to come through as they stood -- coordinates that are not numbers
    became zeroes -- and a page of no area then could not be rendered at all,
    while ``rect`` reported a size the page cannot have. **pdfium and MuPDF both
    answer US Letter for every one of those shapes**, and MuPDF puts it in the
    media box itself rather than only using it to draw with, which is what this
    does.

    The corners come back ordered (7.9.5), so ``[612 792 0 0]`` reads as the
    rectangle it describes -- again MuPDF's answer. A rectangle at negative
    coordinates is a real rectangle and is kept: both references keep it too.
    """
    if items is None or len(items) < 4:
        return DEFAULT_MEDIA_BOX
    values = []
    for item in items[:4]:
        number = to_number(item)
        if number is None:
            return DEFAULT_MEDIA_BOX
        try:
            value = float(number)
        except (TypeError, ValueError, OverflowError):
            return DEFAULT_MEDIA_BOX
        if not math.isfinite(value):
            return DEFAULT_MEDIA_BOX
        values.append(value)
    box = _ordered_box(values)
    if box[2] <= box[0] or box[3] <= box[1]:
        return DEFAULT_MEDIA_BOX
    return box


def _authored_box(
    rect, box_name: str, *, require_area: bool = False
) -> tuple[float, float, float, float]:
    """A page box a caller asked for, as four numbers, or a refusal that says why.

    A rectangle is four numbers and nothing else, and an infinity has no decimal
    form to write (7.3.3), so both are refused here rather than at save time.

    *require_area* is for the ``/MediaBox`` alone. The other boxes may be written
    exactly as asked for, empty ones included: a reader intersects them with the
    media box and falls back where nothing is left, which is what this package
    does too (see :meth:`SimplePdf.get_page_box`) -- the file keeps the bytes it
    was given. The media box is the one box that cannot be read that way, because
    a page has to have a size: an empty one is replaced with US Letter on the way
    back in (see :func:`_usable_media_box`), so accepting it on the way out would
    make the assignment look as though it had never happened.
    """
    if rect is None:
        raise PdfValidationException(f"{box_name} must be four numbers, not None.")
    try:
        values = [float(value) for value in tuple(rect)]
    except (TypeError, ValueError):
        raise PdfValidationException(
            f"{box_name} must be four numbers (x0, y0, x1, y1)."
        ) from None
    if len(values) != 4:
        raise PdfValidationException(f"{box_name} must be four numbers (x0, y0, x1, y1).")
    if not all(math.isfinite(value) for value in values):
        raise PdfValidationException(f"{box_name} numbers must be finite.")
    if require_area:
        ordered = _ordered_box(values)
        if ordered[2] <= ordered[0] or ordered[3] <= ordered[1]:
            raise PdfValidationException(
                f"{box_name} must have a width and a height above zero."
            )
    return (values[0], values[1], values[2], values[3])


def _same_gstate(existing: dict[Any, Any], wanted: dict[Any, Any]) -> bool:
    """Whether an ``/ExtGState`` already on the page is the one being asked for.

    Compared by what it *says*, not by identity: two dictionaries with the same
    alpha and blend mode are the same state, and reusing the one that is there
    keeps a page that draws a hundred transparent paths to one resource.
    """
    if set(existing) != set(wanted):
        return False
    for key, value in wanted.items():
        other = existing[key]
        if isinstance(value, PdfNumber) and isinstance(other, PdfNumber):
            if abs(float(other.value) - float(value.value)) > 1e-9:
                return False
        elif isinstance(value, PdfName) and isinstance(other, PdfName):
            if other.name != value.name:
                return False
        else:
            return False
    return True


def _trapped_name(text: str) -> str:
    """The ``/Trapped`` name for *text*.

    14.3.3 types the entry as a name whose values are ``/True``, ``/False``
    and ``/Unknown``, so ``"true"``, ``"True"`` and ``"/True"`` all mean the
    same thing and are written the one way a reader compares against. A value
    outside the three is passed through as a name rather than replaced: what
    the file says is not ours to reinterpret, and it was the *type* that was
    wrong. An empty value is the entry's own default, ``/Unknown``.
    """
    stripped = text.strip().lstrip("/")
    if not stripped:
        return "Unknown"
    return {"true": "True", "false": "False", "unknown": "Unknown"}.get(
        stripped.lower(), stripped
    )


def _info_entry(key: Any, value: Any) -> tuple[str, str | bytes]:
    """An ``/Info`` key and the text it carries, or a refusal that says why.

    The document information dictionary maps **names** to **text strings**
    (ISO 32000-1 14.3.3), dates among them, written in the
    ``D:YYYYMMDDHHmmSSOHH'mm'`` form of 7.9.4. Anything else used to reach the
    COS layer and fail there with ``PdfString value must be bytes or str`` (or
    ``PdfName must be a string``) -- three frames from the assignment, naming
    neither the entry nor what was expected, and at *save* time rather than
    when it was set. Setting ``CreationDate`` to a ``datetime`` is the natural
    mistake, so the refusal names it.
    """
    if not isinstance(key, str):
        raise PdfValidationException(
            f"Document info key must be a string, not {type(key).__name__}."
        )
    if isinstance(value, (str, bytes, bytearray)):
        return key, value
    hint = ""
    if hasattr(value, "strftime"):
        hint = (
            " A date is written as a PDF date string, e.g. "
            "value.strftime(\"D:%Y%m%d%H%M%S+00'00'\")."
        )
    elif key == "Trapped":
        hint = (
            ' /Trapped is written as a name (14.3.3): pass "True", "False"'
            ' or "Unknown".'
        )
    raise PdfValidationException(
        f"Document info entry {key!r} must be a string, not "
        f"{type(value).__name__}.{hint}"
    )


# Enough for any real form; a field tree cannot make the check unbounded.
_SIGNED_FIELD_SCAN_LIMIT = 10_000

@dataclass
class _AuthoredFontResource:
    """Mutable COS objects associated with one authored font on one page."""

    authored_font: Any
    resource_name: str
    type0_font: PdfDictionary
    cid_font: PdfDictionary
    descriptor: PdfDictionary
    font_stream: PdfStream
    to_unicode_stream: PdfStream
    cid_to_gid_stream: PdfStream | None


def _trim_der_padding(data: bytes) -> bytes:
    """Trim trailing placeholder padding from a DER blob (e.g. signature
    ``/Contents``) by reading the outer TLV length, so it parses without a
    BER fallback.  Falls back to *data* unchanged when the header is unusable.
    """
    if len(data) < 2 or data[0] == 0:
        return data
    length_octet = data[1]
    if length_octet < 0x80:
        total = 2 + length_octet
    else:
        num = length_octet & 0x7F
        if num == 0 or len(data) < 2 + num:
            return data
        total = 2 + num + int.from_bytes(data[2 : 2 + num], "big")
    return data[:total] if 0 < total <= len(data) else data

def _glyph_name_to_unicode(name: str) -> int | None:
    """Resolve a glyph name to a single Unicode codepoint via the Adobe Glyph List.

    Uses the full AGL algorithm (see :mod:`aspose_pdf.engine.agl`), covering
    named glyphs (``aacute``, ``Euro``, ``afii10017`` …) as well as the
    algorithmic ``uniXXXX``/``uXXXX`` forms. The same resolution the *encoder*
    inverts, so a code read back and a character written out agree.
    """
    from .agl import glyph_name_to_scalar

    return glyph_name_to_scalar(name)


# Maximum /First nesting depth for outline trees; deeper chains raise.
OUTLINE_TREE_MAX_DEPTH = 32


def _outline_link_absent(link: Any) -> bool:
    """True if *link* is missing or PDF null (treat as no First/Next).

    Regular objects must not use ``null`` for required outline-item dictionaries;
    absent vs null both terminate sibling chains and skip child extraction.
    """
    if link is None:
        return True
    from .cos import PdfNull

    return isinstance(link, PdfNull)


def collect_name_tree_entries(root: Any, resolve: Any, budget: Any) -> list:
    """Return a name tree's leaves as a flat ``[key, value, ...]`` list.

    A name-tree node holds its entries either directly in ``/Names`` or splits
    them across ``/Kids`` sub-nodes (ISO 32000-1 7.9.6). Producers balance large
    trees into the nested form, so reading ``/Names`` alone silently misses
    every entry such a document carries. Kids are visited in order, preserving
    the tree's sort order; depth, cumulative entry count, and revisited nodes
    are bounded like any other document graph.
    """
    from .cos import PdfArray, PdfDictionary, PdfName

    entries: list = []
    seen: set[int] = set()
    stack: list[tuple[Any, int]] = [(root, 1)]
    while stack:
        node, depth = stack.pop()
        if not isinstance(node, PdfDictionary):
            continue
        node_id = id(node)
        if node_id in seen:
            continue
        seen.add(node_id)
        budget.check(depth, "max_nesting_depth", "embedded-file name tree depth")
        names_arr = resolve(node.mapping.get(PdfName("Names")))
        if isinstance(names_arr, PdfArray):
            entries.extend(names_arr.items)
            budget.check(
                len(entries),
                "max_container_items",
                "embedded-file name tree entries",
            )
        kids = resolve(node.mapping.get(PdfName("Kids")))
        if isinstance(kids, PdfArray):
            budget.check(
                len(kids.items),
                "max_container_items",
                "embedded-file name tree kids",
            )
            for kid in reversed(kids.items):
                stack.append((resolve(kid), depth + 1))
    return entries


def encrypt_metadata_flag(enc: Any, resolve: Any) -> bool:
    """Whether the security handler *enc* encrypts the ``/Metadata`` stream.

    ``/EncryptMetadata false`` leaves the XMP packet readable to a tool that
    has no password, which is the entire point of the entry. Both the
    ``/Encrypt`` dictionary and the crypt filter it selects may carry the flag;
    the filter wins. *resolve* dereferences an indirect value, so the same
    reading serves a reader (which has an extractor) and a writer (which has
    the document).
    """
    from .cos import PdfBoolean, PdfDictionary, PdfName

    if not isinstance(enc, PdfDictionary):
        return True
    crypt_filter = None
    stmf = resolve(enc.mapping.get(PdfName("StmF")))
    if isinstance(stmf, PdfName) and stmf.name != "/Identity":
        cf = resolve(enc.mapping.get(PdfName("CF")))
        if isinstance(cf, PdfDictionary):
            crypt_filter = resolve(cf.mapping.get(PdfName(stmf.name)))
    for source in (crypt_filter, enc):
        if not isinstance(source, PdfDictionary):
            continue
        flag = resolve(source.mapping.get(PdfName("EncryptMetadata")))
        if isinstance(flag, PdfBoolean):
            return bool(flag.value)
    return True


def _effective_encryption_password(password: str | None) -> str | None:
    """Return a non-empty stripped password, or None if missing/blank."""
    if password is None:
        return None
    s = password.strip()
    return s if s else None


# Regular PDF name characters (ISO 32000 7.3.5): printable ASCII minus
# whitespace and the delimiter set; everything else is written as ``#XX``.
def _encode_mime_name(mime: str) -> PdfName:
    """A MIME media type as a PDF name (``text/plain`` -> ``/text#2Fplain``).

    The escaping is the writer's, not this function's: a name escapes whatever
    it holds. The type is stripped and forced to ASCII first, because a media
    type is a token from a registry, not free text.
    """
    from .cos import PdfName

    return PdfName(str(mime).strip().encode("ascii", "replace").decode("ascii"))


def _decode_mime_name(name: Any) -> str | None:
    """The media type a ``/Subtype`` name holds, or ``None`` if it holds none."""
    from .cos import PdfName

    if not isinstance(name, PdfName):
        return None
    return name.name.lstrip("/") or None


def _format_pdf_date(value: Any) -> str | None:
    """Format *value* as a PDF date string (``D:YYYYMMDDHHmmSS`` + optional zone).

    Accepts a :class:`datetime.datetime`, an already-formatted string (used as
    is), or ``None``.
    """
    if value is None:
        return None
    import datetime as _dt

    if isinstance(value, str):
        return value
    if isinstance(value, _dt.datetime):
        text = value.strftime("D:%Y%m%d%H%M%S")
        offset = value.utcoffset()
        if offset is None:
            return text
        total = int(offset.total_seconds())
        if total == 0:
            return text + "Z"
        sign = "+" if total > 0 else "-"
        total = abs(total)
        return f"{text}{sign}{total // 3600:02d}'{(total % 3600) // 60:02d}'"
    return None


# PDF date (ISO 32000 7.9.4): ``D:YYYYMMDDHHmmSSOHH'mm'`` with every component
# after the year optional and the zone being ``Z``, ``+`` or ``-``.
_PDF_DATE_RE = re.compile(
    r"^(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?"
    r"([Zz]|[+\-]\d{2}'?(?:\d{2}'?)?)?"
)


def _parse_pdf_date(value: Any) -> datetime.datetime | None:
    """Parse a PDF date string into a :class:`datetime.datetime`.

    The inverse of :func:`_format_pdf_date`: accepts an optional ``D:`` prefix,
    fills missing month/day with ``01`` and missing time fields with ``0``, and
    maps a ``Z`` / ``+HH'mm'`` / ``-HH'mm'`` suffix to a fixed-offset timezone (a
    naive datetime when no zone is present). Returns ``None`` when *value* is not
    a recognisable date string.
    """
    import datetime as _dt

    if not isinstance(value, str):
        return None
    text = value.strip()
    if text[:2].upper() == "D:":
        text = text[2:]
    match = _PDF_DATE_RE.match(text)
    if not match or not match.group(1):
        return None
    year, month, day, hh, mm, ss, tz = match.groups()
    try:
        result = _dt.datetime(
            int(year), int(month or 1), int(day or 1),
            int(hh or 0), int(mm or 0), int(ss or 0),
        )
    except ValueError:
        return None
    if tz:
        if tz in ("Z", "z"):
            result = result.replace(tzinfo=_dt.UTC)
        else:
            digits = tz[1:].replace("'", "")
            offset = _dt.timedelta(
                hours=int(digits[0:2] or 0), minutes=int(digits[2:4] or 0)
            )
            sign = 1 if tz[0] == "+" else -1
            result = result.replace(tzinfo=_dt.timezone(sign * offset))
    return result


def _pack_bilevel(samples: bytes, width: int, height: int) -> bytes:
    """Pack 8-bit coverage back into one bit per sample, MSB first, row-padded."""
    row_bytes = (width + 7) // 8
    out = bytearray(row_bytes * height)
    for y in range(height):
        base = y * width
        row = y * row_bytes
        for x in range(width):
            if samples[base + x] >= 128:
                out[row + (x >> 3)] |= 0x80 >> (x & 7)
    return bytes(out)


def _pdf_text_string(value: Any) -> PdfString:
    """Encode a Python value as a PDF text string."""
    return PdfString(str(value))


# RC4 implementation replaced by cryptography library

# ---------------------------------------------------------------------------
# Text extraction types
# ---------------------------------------------------------------------------
TextFragment = namedtuple("TextFragment", ["page_index", "text"])


class TextFragmentCollection:
    """Collection of TextFragment objects."""

    def __init__(self) -> None:
        self._fragments: list[TextFragment] = []

    def add(self, fragment: TextFragment) -> TextFragmentCollection:
        if fragment is None:
            return self
        self._fragments.append(fragment)
        return self

    def remove(self, fragment: TextFragment) -> None:
        if fragment not in self._fragments:
            raise AsposePdfException("Fragment not found in collection")
        self._fragments.remove(fragment)

    def clear(self) -> None:
        self._fragments.clear()

    def contains(self, fragment: TextFragment) -> bool:
        return fragment in self._fragments

    def item(self, index: int) -> TextFragment:
        return self._fragments[index]

    def __iter__(self):
        return iter(self._fragments)

    def __len__(self) -> int:
        return len(self._fragments)

    def get_enumerator(self):
        return iter(self._fragments)


class TextFragmentAbsorber:
    """Absorber that extracts text fragments from a SimplePdf instance."""

    def __init__(self) -> None:
        self.fragments: list[TextFragment] = []

    def reset(self) -> None:
        """Clear collected fragments."""
        self.fragments.clear()

    def visit(self, pdf: SimplePdf) -> None:
        """Collect text fragments using the sophisticated ContentStreamParser."""
        self.fragments.clear()
        pdf._page_text_cursor = 0
        while pdf.has_next_page_text():
            page_idx = pdf._page_text_cursor
            try:
                text = pdf.get_next_page_text()
                if text:
                    # Split into fragments by newline
                    for line in text.split("\n"):
                        if line.strip():
                            self.fragments.append(TextFragment(page_idx + 1, line.strip()))
            except PdfResourceLimitException:
                raise
            except CONTENT_PARSER_RECOVERABLE:
                continue

    def remove_all_text(self, pdf: SimplePdf) -> None:
        """Remove all visible text from PDF by clearing page contents."""
        self.fragments.clear()
        if hasattr(pdf, "page_contents"):
            pdf.page_contents = [b""] * len(pdf.page_contents)

    def apply_for_all_fragments(self, action) -> None:
        """Apply a function to all fragments."""
        for fragment in self.fragments:
            action(fragment)


# ---------------------------------------------------------------------------
# Image placement types
# ---------------------------------------------------------------------------
class ImagePlacement:
    """Represents an image placement on a page."""

    def __init__(self, name: str, page_index: int, data: bytes) -> None:
        self.name = name
        self.page_index = page_index
        self.data = data
        self._hidden = False

    def save(self, path: str | Path) -> None:
        """Save image to file."""
        write_file_atomically(path, self.data)

    def replace(self, new_data: bytes) -> None:
        """Replace image data."""
        self.data = new_data

    def hide(self) -> None:
        """Mark image as hidden."""
        self._hidden = True


class ImagePlacementAbsorber:
    """Absorber that finds image placements in a PDF."""

    def __init__(self) -> None:
        self.image_placements: list[ImagePlacement] = []

    def visit(self, pdf: SimplePdf) -> None:
        """Find all image placements in the PDF."""
        self.image_placements.clear()
        images = getattr(pdf, "images", {})
        page_map = getattr(pdf, "_page_image_map", {})

        for page_idx, img_names in page_map.items():
            for name in img_names:
                if name in images:
                    self.image_placements.append(
                        ImagePlacement(name, page_idx, images[name])
                    )

        # Fallback: if no page map, assign all images to page 0
        if not page_map and images:
            for name, data in images.items():
                self.image_placements.append(ImagePlacement(name, 0, data))


class LazyImageDict(dict):
    """Dictionary that decodes image streams on demand to save memory."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._loaders: dict[str, Any] = {}

    def add_loader(self, name: str, loader: Any) -> None:
        """Add a lazy loader for an image name."""
        self._loaders[name] = loader

    def __getitem__(self, key: str) -> bytes:
        if key in self._loaders:
            loader = self._loaders[key]
            try:
                data = loader()
            except PdfResourceLimitException:
                raise
            except PDF_STREAM_DECODE_ERRORS as e:
                logger.error(f"Failed to lazy-decode image {key}: {e}")
                data = b""
            self._loaders.pop(key, None)
            super().__setitem__(key, data)
            return data
        return super().__getitem__(key)

    def __setitem__(self, key: str, value: Any) -> None:
        if key in self._loaders:
            self._loaders.pop(key)
        super().__setitem__(key, value)

    def get(self, key: str, default: Any = None) -> Any:
        if key in self or key in self._loaders:
            return self[key]
        return default

    def __contains__(self, key: object) -> bool:
        return super().__contains__(key) or (
            isinstance(key, str) and key in self._loaders
        )

    def __len__(self) -> int:
        return super().__len__() + len(self._loaders)

    def keys(self):
        return set(super().keys()).union(self._loaders.keys())

    def __iter__(self):
        return iter(self.keys())

    def items(self):
        for k in self.keys():
            yield k, self[k]

    def values(self):
        for k in self.keys():
            yield self[k]

    def pop(self, key: str, *args) -> Any:
        if key in self._loaders:
            loader = self._loaders[key]
            try:
                data = loader()
            except PdfResourceLimitException:
                raise
            except PDF_STREAM_DECODE_ERRORS as e:
                logger.error(f"Failed to lazy-decode image {key} during pop: {e}")
                data = b""
            self._loaders.pop(key, None)
            return data
        return super().pop(key, *args)

    def copy(self) -> LazyImageDict:
        new_dict = LazyImageDict(super().copy())
        new_dict._loaders = dict(self._loaders)
        return new_dict


# ---------------------------------------------------------------------------
# PDF/A helpers
# ---------------------------------------------------------------------------


def _minimal_srgb_icc_profile() -> bytes:
    """Generate a minimal but structurally valid sRGB ICC v2 profile (~448 bytes)."""

    def s15f16(v: float) -> bytes:
        return struct.pack(">i", round(v * 65536))

    def xyz_type(x: float, y: float, z: float) -> bytes:
        return b"XYZ " + b"\x00\x00\x00\x00" + s15f16(x) + s15f16(y) + s15f16(z)

    def curve_type(gamma: float) -> bytes:
        return (
            b"curv"
            + b"\x00\x00\x00\x00"
            + struct.pack(">I", 1)
            + struct.pack(">H", round(gamma * 256))
        )

    def text_type(text: str) -> bytes:
        return b"text\x00\x00\x00\x00" + text.encode("ascii") + b"\x00"

    tags = [
        (b"desc", text_type("sRGB IEC61966-2.1")),
        (b"cprt", text_type("Copyright (c) 1998 Hewlett-Packard Company")),
        (b"wtpt", xyz_type(0.95047, 1.00000, 1.08883)),
        (b"rXYZ", xyz_type(0.43607, 0.22249, 0.01392)),
        (b"gXYZ", xyz_type(0.38515, 0.71687, 0.09708)),
        (b"bXYZ", xyz_type(0.14308, 0.06061, 0.71410)),
        (b"rTRC", curve_type(2.2)),
        (b"gTRC", curve_type(2.2)),
        (b"bTRC", curve_type(2.2)),
    ]

    header_size = 128
    tag_count = len(tags)
    tag_table_size = 4 + tag_count * 12
    offset = header_size + tag_table_size

    tag_entries: list[tuple[bytes, int, int]] = []
    tag_data_chunks: list[bytes] = []
    for sig, data in tags:
        padded = data + b"\x00" * ((-len(data)) % 4)
        tag_entries.append((sig, offset, len(data)))
        tag_data_chunks.append(padded)
        offset += len(padded)

    tag_data = b"".join(tag_data_chunks)
    total_size = offset

    d50_x = round(0.96420 * 65536)
    d50_y = round(1.00000 * 65536)
    d50_z = round(0.82491 * 65536)

    header = b""
    header += struct.pack(">I", total_size)  # 0-3:   profile size
    header += b"\x00\x00\x00\x00"  # 4-7:   CMM type (none)
    header += b"\x02\x10\x00\x00"  # 8-11:  version 2.1.0
    header += b"mntr"  # 12-15: profile class (monitor)
    header += b"RGB "  # 16-19: data color space
    header += b"XYZ "  # 20-23: PCS
    header += struct.pack(">6H", 2001, 8, 1, 0, 0, 0)  # 24-35: date/time
    header += b"acsp"  # 36-39: file signature
    header += b"MSFT"  # 40-43: primary platform
    header += struct.pack(">I", 0)  # 44-47: profile flags
    header += struct.pack(">I", 0)  # 48-51: device manufacturer
    header += struct.pack(">I", 0)  # 52-55: device model
    header += struct.pack(">Q", 0)  # 56-63: device attributes (8 bytes)
    header += struct.pack(">I", 0)  # 64-67: rendering intent
    header += struct.pack(">i", d50_x)  # 68-71: illuminant X (D50)
    header += struct.pack(">i", d50_y)  # 72-75: illuminant Y
    header += struct.pack(">i", d50_z)  # 76-79: illuminant Z
    header += struct.pack(">I", 0)  # 80-83: profile creator
    header += b"\x00" * 16  # 84-99: profile ID
    header += b"\x00" * 28  # 100-127: reserved

    assert len(header) == 128, f"ICC header must be 128 bytes, got {len(header)}"

    tag_table = struct.pack(">I", tag_count)
    for sig, off, size in tag_entries:
        tag_table += sig + struct.pack(">II", off, size)

    return header + tag_table + tag_data


#: The PDF/A conformance levels this library knows, as
#: ``normalised level -> (part, conformance letter or None)``. PDF/A-4 has no
#: "a" level -- ISO 19005-4 dropped the accessible/basic/unicode distinction --
#: and its base level carries no conformance letter at all; ``e`` (engineering)
#: and ``f`` (embedded files) are its two variants.
PDFA_LEVELS: dict[str, tuple[str, str | None]] = {
    "1a": ("1", "A"),
    "1b": ("1", "B"),
    "2a": ("2", "A"),
    "2b": ("2", "B"),
    "2u": ("2", "U"),
    "3a": ("3", "A"),
    "3b": ("3", "B"),
    "3u": ("3", "U"),
    "4": ("4", None),
    "4e": ("4", "E"),
    "4f": ("4", "F"),
}

#: Parts that identify themselves with an ``xmp`` revision year as well as a
#: part number. Only PDF/A-4 does (ISO 19005-4:2020).
PDFA_REVISIONS: dict[str, str] = {"4": "2020"}

#: The PDF header version each PDF/A part is written against.
PDFA_HEADER_VERSION: dict[str, str] = {"1": "1.4", "2": "1.7", "3": "1.7", "4": "2.0"}

#: PDF/UA parts, and the revision year each identifies itself with. ISO 14289-1
#: predates the ``rev`` property, so only part 2 carries one.
PDFUA_REVISIONS: dict[int, str | None] = {1: None, 2: "2024"}

#: The PDF 2.0 standard structure namespace. PDF/UA-2 draws its structure
#: element types from it rather than from the unqualified names part 1 used.
PDF2_STRUCTURE_NS = "http://iso.org/pdf2/ssn"

#: Ceiling on a structure-tree walk, so a malformed or hostile tree cannot
#: turn a conversion into an unbounded traversal.
_MAX_STRUCT_ELEMENTS = 100_000

#: One RGBA pixel with every sample zero: a fully transparent image. Hiding an
#: image means redefining it as this, which is how MuPDF's ``delete_image``
#: works -- the page keeps drawing something, and that something is nothing.
_TRANSPARENT_PIXEL_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
    b"\x1f\x15\xc4\x89"
    b"\x00\x00\x00\x0bIDATx\x9cc`\x00\x02\x00\x00\x05\x00\x01z^\xab?"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _pdfa_level_parts(level: str) -> tuple[str, str | None]:
    """Resolve a level string to ``(part, conformance)``, or raise.

    An unrecognised level used to fall back to PDF/A-1b, so asking for a level
    that does not exist quietly produced a document claiming a different one.
    """
    normalised = _normalize_pdfa_level_short(level)
    try:
        return PDFA_LEVELS[normalised]
    except KeyError:
        raise PdfValidationException(
            f"Unknown PDF/A level {level!r}; expected one of "
            f"{', '.join(sorted(PDFA_LEVELS))}"
        ) from None


def _make_pdfa_xmp(level: str, title: str) -> bytes:
    """Return a minimal UTF-8 XMP metadata packet declaring PDF/A conformance.

    Built from the XMP data model and rendered with
    :func:`aspose_pdf.engine.data.xmp.serialize_xmp` so the PDF/A packet shares
    the package's single XMP serializer.
    """
    part, conformance = _pdfa_level_parts(level)
    pdfaid = STANDARD_XMP_NAMESPACES["pdfaid"]
    dc = STANDARD_XMP_NAMESPACES["dc"]
    packet = XmpPacket()
    packet.add(XmpField(prefix="pdfaid", name="part", namespace_uri=pdfaid, value=part))
    revision = PDFA_REVISIONS.get(part)
    if revision is not None:
        packet.add(
            XmpField(
                prefix="pdfaid", name="rev", namespace_uri=pdfaid, value=revision
            )
        )
    if conformance is not None:
        packet.add(
            XmpField(
                prefix="pdfaid",
                name="conformance",
                namespace_uri=pdfaid,
                value=conformance,
            )
        )
    packet.add(
        XmpField(
            prefix="dc",
            name="title",
            namespace_uri=dc,
            value=XmpArray(
                kind="Alt",
                items=[XmpField(value=title, language="x-default")],
            ),
        )
    )
    return serialize_xmp(packet)


def _finite_number(value: Any, name: str) -> float:
    """*value* as a finite number, refused when it cannot be a measurement."""
    if isinstance(value, bool):
        raise PdfValidationException(f"{name} must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise PdfValidationException(f"{name} must be a number") from None
    if not math.isfinite(number):
        raise PdfValidationException(f"{name} must be finite")
    return number


def _positive_factor(value: Any, name: str) -> float:
    """*value* as a finite number above zero.

    A factor of zero collapses the page to a line and a negative one turns it
    inside out; both are refused rather than written, since neither is what a
    caller asking to resize a page meant.
    """
    number = _finite_number(value, name)
    if number <= 0.0:
        raise PdfValidationException(f"{name} must be above zero")
    return number


def _pdfx_trapped_name(value: Any) -> str:
    """``"True"`` or ``"False"`` for *value*, or raise.

    ``/Trapped`` may also be ``/Unknown`` in a plain PDF, and that is its
    default -- but PDF/X exists so that a printer does not have to guess, so a
    conversion that wrote ``Unknown`` would produce a file failing its own
    trapping clause. Refusing is better than writing one of the two answers at
    random.
    """
    if isinstance(value, bool):
        return "True" if value else "False"
    text = str(value).strip().lstrip("/").lower()
    if text in ("true", "yes", "1"):
        return "True"
    if text in ("false", "no", "0"):
        return "False"
    raise PdfValidationException(
        f"trapped must say True or False, not {value!r}: PDF/X requires "
        "/Trapped to state whether the file has been trapped."
    )


def _pdfx_xmp_timestamp() -> str:
    """The current time as the ISO 8601 form XMP dates take."""
    return (
        datetime.datetime.now(datetime.UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _pdfx_uuid() -> str:
    """A fresh ``uuid:`` identifier for the ``xmpMM`` document/instance keys."""
    raw = EncryptionUtils.generate_file_id().hex()
    return (
        f"uuid:{raw[0:8]}-{raw[8:12]}-{raw[12:16]}-{raw[16:20]}-{raw[20:32]}"
    )


def _pdfx_profile_bytes(
    source: bytes | bytearray | str | Path | None, budget: Any
) -> bytes | None:
    """ICC profile bytes from *source*, or ``None`` when none was given.

    A path is read through the load budget, as every other file this package
    opens is: an output intent profile is input of unknown size.
    """
    if source is None:
        return None
    if isinstance(source, (bytes, bytearray)):
        data = bytes(source)
    else:
        path = Path(source)
        if not path.is_file():
            raise PdfIOException(f"ICC profile file does not exist: {path}")
        if budget is not None:
            budget.check_input(path.stat().st_size)
        data = path.read_bytes()
    if _icc_profile_color_space(data) is None:
        raise PdfValidationException(
            "icc_profile is not a usable ICC profile: its header does not "
            "declare the 'acsp' signature with a Gray, RGB or CMYK data "
            "colour space."
        )
    return data


def _pdfx_profile_description(data: bytes) -> str | None:
    """The profile's own ``desc`` tag, which names the printing condition.

    ICC.1 clause 7.3: the tag table follows the 128-byte header, each entry
    being a signature and an offset/size pair. The ``desc`` tag of a v2 profile
    is a ``textDescriptionType`` whose ASCII form is length-prefixed; a v4
    profile stores ``mluc``, which is not read here -- a caller naming the
    condition itself is the better answer either way.
    """
    if len(data) < 132:
        return None
    try:
        count = struct.unpack(">I", data[128:132])[0]
        if count > 200:
            return None
        for i in range(count):
            entry = 132 + i * 12
            if entry + 12 > len(data):
                return None
            signature = data[entry : entry + 4]
            if signature != b"desc":
                continue
            offset, size = struct.unpack(">II", data[entry + 4 : entry + 12])
            if offset + size > len(data) or size < 12:
                return None
            tag = data[offset : offset + size]
            if tag[:4] != b"desc":
                return None
            length = struct.unpack(">I", tag[8:12])[0]
            if length == 0 or 12 + length > len(tag):
                return None
            text = tag[12 : 12 + length].split(b"\x00")[0]
            return text.decode("ascii", errors="replace").strip() or None
    except (struct.error, ValueError, IndexError):
        return None
    return None


def _append_kid(element: PdfDictionary, kid: Any) -> None:
    """Add *kid* to *element*'s ``/K``, whatever shape it is in already."""
    existing = element.mapping.get(PdfName("K"))
    if existing is None:
        element.mapping[PdfName("K")] = kid
        return
    if isinstance(existing, PdfArray):
        existing.items.append(kid)
        return
    element.mapping[PdfName("K")] = PdfArray([existing, kid])


def _make_pdfx_xmp(
    rules: Any,
    title: str | None,
    *,
    document_id: str,
    instance_id: str,
    timestamp: str,
) -> bytes:
    """Return a UTF-8 XMP packet identifying a PDF/X file.

    Which schema carries the identification depends on the part: ``pdfx`` up to
    ISO 15930-6, the separate PDF/X ID schema (``pdfxid``) from ISO 15930-7 on.
    Part 4 additionally asks for the document to identify itself and date itself
    (ISO 15930-7 6.10), so the ``xmpMM`` identifiers and the three XMP dates go
    in for it; the earlier parts have no such clause and are left with the
    identification and the title alone.
    """
    uri = STANDARD_XMP_NAMESPACES[rules.xmp_prefix]
    packet = XmpPacket()
    packet.add(
        XmpField(
            prefix=rules.xmp_prefix,
            name="GTS_PDFXVersion",
            namespace_uri=uri,
            value=rules.xmp_version,
        )
    )
    if rules.info_conformance is not None:
        packet.add(
            XmpField(
                prefix=rules.xmp_prefix,
                name="GTS_PDFXConformance",
                namespace_uri=uri,
                value=rules.info_conformance,
            )
        )
    if rules.part >= 4:
        xmp_ns = STANDARD_XMP_NAMESPACES["xmp"]
        mm = STANDARD_XMP_NAMESPACES["xmpMM"]
        for name in ("CreateDate", "ModifyDate", "MetadataDate"):
            packet.add(
                XmpField(
                    prefix="xmp", name=name, namespace_uri=xmp_ns, value=timestamp
                )
            )
        packet.add(
            XmpField(
                prefix="xmpMM",
                name="DocumentID",
                namespace_uri=mm,
                value=document_id,
            )
        )
        packet.add(
            XmpField(
                prefix="xmpMM",
                name="InstanceID",
                namespace_uri=mm,
                value=instance_id,
            )
        )
        packet.add(
            XmpField(
                prefix="xmpMM", name="VersionID", namespace_uri=mm, value="1"
            )
        )
        packet.add(
            XmpField(
                prefix="xmpMM",
                name="RenditionClass",
                namespace_uri=mm,
                value="default",
            )
        )
    if title:
        packet.add(
            XmpField(
                prefix="dc",
                name="title",
                namespace_uri=STANDARD_XMP_NAMESPACES["dc"],
                value=XmpArray(
                    kind="Alt",
                    items=[XmpField(value=title, language="x-default")],
                ),
            )
        )
    return serialize_xmp(packet)


def _make_pdfua_xmp(title: str, part: int = 1) -> bytes:
    """Return a minimal UTF-8 XMP packet declaring PDF/UA conformance.

    Emits ``pdfuaid:part`` plus a ``dc:title``, rendered through the package's
    shared XMP serializer. Part 2 (ISO 14289-2) also carries ``pdfuaid:rev``.
    """
    if part not in PDFUA_REVISIONS:
        raise PdfValidationException(
            f"Unknown PDF/UA part {part!r}; expected 1 or 2"
        )
    pdfuaid = STANDARD_XMP_NAMESPACES["pdfuaid"]
    dc = STANDARD_XMP_NAMESPACES["dc"]
    packet = XmpPacket()
    packet.add(
        XmpField(prefix="pdfuaid", name="part", namespace_uri=pdfuaid, value=str(part))
    )
    revision = PDFUA_REVISIONS[part]
    if revision is not None:
        packet.add(
            XmpField(
                prefix="pdfuaid", name="rev", namespace_uri=pdfuaid, value=revision
            )
        )
    packet.add(
        XmpField(
            prefix="dc",
            name="title",
            namespace_uri=dc,
            value=XmpArray(
                kind="Alt",
                items=[XmpField(value=title, language="x-default")],
            ),
        )
    )
    return serialize_xmp(packet)


def _normalize_pdfa_level_short(level: str) -> str:
    """Normalize to short form like ``1b``, ``2a``."""
    v = level.strip().lower()
    if v.startswith("pdf/a-"):
        v = v[6:]
    elif v.startswith("pdfa-"):
        v = v[5:]
    return v


def _parse_expected_pdfaid(level_short: str) -> tuple[str, str | None] | None:
    """Return ``(part, conformance letter or None)``, or *None* for a bad level.

    PDF/A-4's base level has no conformance letter at all, so ``None`` in the
    second position means "the packet must not declare one" -- not "anything
    goes".
    """
    return PDFA_LEVELS.get(_normalize_pdfa_level_short(level_short))


def _extract_xmp_pdfaid_revision(xmp_bytes: bytes) -> str | None:
    """Extract ``pdfaid:rev`` from an XMP packet, or ``None``."""
    text = xmp_bytes.decode("utf-8", errors="replace")
    match = re.search(r"pdfaid:rev\s*>([^<]+)</", text, re.IGNORECASE)
    if match is None:
        match = re.search(
            r"pdfaid:rev\s*=\s*[\"\']([^\"\']+)[\"\']", text, re.IGNORECASE
        )
    return match.group(1).strip() if match else None


def _extract_xmp_pdfaid_fields(xmp_bytes: bytes) -> tuple[str | None, str | None]:
    """Extract ``pdfaid:part`` and ``pdfaid:conformance`` from an XMP packet (regex)."""
    text = xmp_bytes.decode("utf-8", errors="replace")
    part: str | None = None
    conf: str | None = None
    mp = re.search(r"pdfaid:part\s*>([^<]+)</", text, re.IGNORECASE)
    if mp:
        part = mp.group(1).strip()
    mc = re.search(r"pdfaid:conformance\s*>([^<]+)</", text, re.IGNORECASE)
    if mc:
        conf = mc.group(1).strip().upper()
    if part is None:
        mp = re.search(r"pdfaid:part\s*=\s*[\"']([^\"']+)[\"']", text, re.IGNORECASE)
        if mp:
            part = mp.group(1).strip()
    if conf is None:
        mc = re.search(
            r"pdfaid:conformance\s*=\s*[\"']([^\"']+)[\"']", text, re.IGNORECASE
        )
        if mc:
            conf = mc.group(1).strip().upper()
    return part, conf


def _scan_resources_for_device_colors(
    obj: Any, rgb: list[bool], cmyk: list[bool], gray: list[bool] | None = None
) -> None:
    """Recursively mark ``DeviceRGB``/``DeviceGray``/``DeviceCMYK`` usage.

    Gray is tracked separately from RGB: PDF/A ties each device family to the
    output intent's own colour space, and DeviceGray is satisfied by any of
    them, so folding it into *rgb* would flag a valid CMYK-intent document.
    """
    if isinstance(obj, str):
        name = obj.replace("/", "")
        if name == "DeviceRGB":
            rgb[0] = True
        elif name == "DeviceGray":
            if gray is not None:
                gray[0] = True
        elif name == "DeviceCMYK":
            cmyk[0] = True
    elif isinstance(obj, dict):
        for v in obj.values():
            _scan_resources_for_device_colors(v, rgb, cmyk, gray)
    elif isinstance(obj, list):
        for it in obj:
            _scan_resources_for_device_colors(it, rgb, cmyk, gray)


# Device colour can be selected by operator as well as by name: `k`/`K` set
# DeviceCMYK, `rg`/`RG` DeviceRGB and `g`/`G` DeviceGray, none of which mention
# a colour space. Each operator is anchored to its numeric operands and a token
# boundary, which keeps `rg` from reading as `g` and avoids matching letters
# inside names or strings. This is a scan, not a full parse — the same
# heuristic level as the surrounding checks.
_DEVICE_COLOR_OPERATORS: tuple[tuple[Any, str], ...] = (
    (re.compile(rb"(?:^|[\s\]>)])(?:[-+.\d]+\s+){4}[kK](?=[\s\[</(%]|$)"), "cmyk"),
    (re.compile(rb"(?:^|[\s\]>)])(?:[-+.\d]+\s+){3}(?:rg|RG)(?=[\s\[</(%]|$)"), "rgb"),
    (re.compile(rb"(?:^|[\s\]>)])(?:[-+.\d]+\s+)[gG](?=[\s\[</(%]|$)"), "gray"),
)


def _scan_content_for_device_colors(
    content: bytes, rgb: list[bool], cmyk: list[bool], gray: list[bool]
) -> None:
    """Mark device colour used by a content stream, by name or by operator."""
    flags = {"rgb": rgb, "cmyk": cmyk, "gray": gray}
    for name, key in (
        (b"/DeviceRGB", "rgb"),
        (b"/DeviceCMYK", "cmyk"),
        (b"/DeviceGray", "gray"),
    ):
        if name in content:
            flags[key][0] = True
    for pattern, key in _DEVICE_COLOR_OPERATORS:
        if not flags[key][0] and pattern.search(content):
            flags[key][0] = True


# Where a font of each kind keeps its program (ISO 32000-1 tables 122 and 126).
# A program under any other key is not an embedded font: a reader draws nothing
# from a TrueType program hung off a /Type1 font, and veraPDF says so too.
_FONT_PROGRAM_KEYS: dict[str, tuple[str, ...]] = {
    "Type1": ("FontFile", "FontFile3"),
    "MMType1": ("FontFile", "FontFile3"),
    "TrueType": ("FontFile2", "FontFile3"),
    "CIDFontType0": ("FontFile3",),
    "CIDFontType2": ("FontFile2", "FontFile3"),
}
_ANY_FONT_PROGRAM_KEY = ("FontFile", "FontFile2", "FontFile3")


# ICC profile header: bytes 16-19 hold the data colour space signature and
# bytes 36-39 the 'acsp' file signature (ICC.1 clause 7.2).
_ICC_HEADER_MIN = 128
_ICC_SPACE_BY_SIGNATURE = {
    b"GRAY": "Gray",
    b"RGB ": "RGB",
    b"CMYK": "CMYK",
}


def _icc_profile_color_space(data: bytes) -> str | None:
    """Return ``"Gray"``/``"RGB"``/``"CMYK"`` for an ICC profile, else ``None``.

    ``None`` means the stream is not a usable ICC profile, or declares a space
    PDF/A output intents do not use for device colour (Lab, a named space, …).
    """
    if len(data) < _ICC_HEADER_MIN or data[36:40] != b"acsp":
        return None
    return _ICC_SPACE_BY_SIGNATURE.get(bytes(data[16:20]))


def _collect_filter_names(filter_obj: Any, resolve_fn: Any) -> list[str]:
    """Return PDF /Filter name strings without leading slash."""
    filter_obj = resolve_fn(filter_obj)
    names: list[str] = []
    if isinstance(filter_obj, PdfName):
        names.append(filter_obj.name.lstrip("/"))
    elif isinstance(filter_obj, PdfArray):
        for f in filter_obj.items:
            fo = resolve_fn(f)
            if isinstance(fo, PdfName):
                names.append(fo.name.lstrip("/"))
    return names


def _is_standard14_base_font_name(base: str | None) -> bool:
    """Check if a font name matches one of the 14 standard PDF font names (normalized).

    This function normalizes the font name by removing non-alphanumeric characters
    and lowercasing it. For example, both "TimesRoman" and "Times-Roman" return True.
    Use this to check if a font name *could* be a standard font.

    Note: This does NOT check if the font name is EXACTLY one of the 14 standard names.
    For that, use _is_exact_standard14_font_name.
    """
    if not base:
        return False
    bn = base.split("+")[-1]
    key = re.sub(r"[^a-z0-9]", "", bn.lower())
    standard = {
        "helvetica",
        "helveticabold",
        "helveticaoblique",
        "helveticaboldoblique",
        "timesroman",
        "timesbold",
        "timesitalic",
        "timesbolditalic",
        "courier",
        "courierbold",
        "courieroblique",
        "courierboldoblique",
        "symbol",
        "zapfdingbats",
    }
    return key in standard


def _is_exact_standard14_font_name(base: str | None) -> bool:
    """Check if a font name exactly matches one of the 14 standard PDF font names.

    Unlike _is_standard14_base_font_name, this requires an exact match (case-sensitive)
    with the canonical names (e.g., "Times-Roman" with hyphen, not "TimesRoman").

    PDF readers recognize only exact standard names as having built-in metrics.
    Aliases like "TimesRoman" must include /Widths and /FontDescriptor.
    """
    if not base:
        return False
    bn = base.split("+")[-1]
    # The exact 14 standard font names as defined by ISO 32000-1
    standard_names = {
        "Courier",
        "Courier-Bold",
        "Courier-Oblique",
        "Courier-BoldOblique",
        "Helvetica",
        "Helvetica-Bold",
        "Helvetica-Oblique",
        "Helvetica-BoldOblique",
        "Times-Roman",
        "Times-Bold",
        "Times-Italic",
        "Times-BoldItalic",
        "Symbol",
        "ZapfDingbats",
    }
    return bn in standard_names


def _add_standard_font_metrics(pdf: SimplePdf, font_dict: PdfDictionary, font_name: str) -> None:
    """Add /Widths and /FontDescriptor for a standard font alias.

    When a font name is not exactly one of the 14 standard names (e.g.,
    "TimesRoman" instead of "Times-Roman"), PDF readers don't recognize it
    as having built-in metrics, so we must provide /Widths and /FontDescriptor.

    This function uses the metrics from the corresponding standard font to
    populate these entries, ensuring PDF compliance without changing the
    font name written to the PDF.

    Args:
        pdf: The SimplePdf instance for object registration.
        font_dict: The font dictionary to update.
        font_name: The font name (may be an alias like "TimesRoman").
    """
    from .std_metrics import _STANDARD_FONT_NAME_MAP, BOUNDS, WIDTHS

    # Determine which standard font this alias corresponds to by normalizing
    # the name and looking up in the standard name map
    key = re.sub(r"[^a-z0-9]", "", font_name.lower())

    # Map normalized name to the exact standard font name using the shared map
    standard_name = _STANDARD_FONT_NAME_MAP.get(key)
    if standard_name is None:
        return

    # Get the standard font metrics
    widths = WIDTHS.get(standard_name)
    bounds = BOUNDS.get(standard_name)

    if widths is None:
        return

    # Add /Widths array (codes 32-126 for printable ASCII)
    first_char = 32
    last_char = 32 + len(widths) - 1
    font_dict.mapping[PdfName("FirstChar")] = PdfNumber(first_char)
    font_dict.mapping[PdfName("LastChar")] = PdfNumber(last_char)
    font_dict.mapping[PdfName("Widths")] = PdfArray(
        [PdfNumber(w) for w in widths]
    )

    # Add /FontDescriptor with metrics from the standard font
    # Use the original font_name as the FontName to preserve what the user specified
    descriptor = PdfDictionary({
        PdfName("Type"): PdfName("FontDescriptor"),
        PdfName("FontName"): PdfName(font_name),
        PdfName("Flags"): PdfNumber(32),  # Default flags for standard fonts
        PdfName("ItalicAngle"): PdfNumber(0.0),
        PdfName("Ascent"): PdfNumber(bounds[0] if bounds else 750),
        PdfName("Descent"): PdfNumber(bounds[1] if bounds else -250),
        PdfName("CapHeight"): PdfNumber(bounds[0] if bounds else 750),
        PdfName("StemV"): PdfNumber(80),  # Default stem V
    })

    # Add FontBBox for the standard font
    if bounds:
        # FontBBox is (llx, lly, urx, ury) - use standard values for PDF fonts
        # Standard fonts typically have similar bounding boxes
        bbox = (-25, -250, 1000, 882)
        font_dict.mapping[PdfName("FontBBox")] = PdfArray(
            [PdfNumber(v) for v in bbox]
        )

    # Register the descriptor and add it to the font dictionary
    font_dict.mapping[PdfName("FontDescriptor")] = pdf._cos_doc.register_object(
        descriptor
    )


def _resource_signature(
    pdf: SimplePdf, obj: Any, active: set[tuple[str, int]] | None = None
) -> Any:
    """Return a stable, hashable representation of a COS resource."""
    if active is None:
        active = set()

    if isinstance(obj, PdfIndirectReference):
        marker = ("ref", obj.object_number)
        if marker in active:
            return ("cycle", marker)
        active.add(marker)
        try:
            return _resource_signature(pdf, pdf._resolve(obj), active)
        finally:
            active.remove(marker)

    if isinstance(obj, PdfStream):
        marker = ("obj", id(obj))
        if marker in active:
            return ("cycle", marker)
        active.add(marker)
        try:
            mapping = tuple(
                sorted(
                    (
                        key.name,
                        _resource_signature(pdf, value, active),
                    )
                    for key, value in obj.mapping.items()
                    if key != PdfName("Length")
                )
            )
            return ("stream", mapping, bytes(obj.content))
        finally:
            active.remove(marker)

    if isinstance(obj, PdfDictionary):
        marker = ("obj", id(obj))
        if marker in active:
            return ("cycle", marker)
        active.add(marker)
        try:
            return (
                "dict",
                tuple(
                    sorted(
                        (
                            key.name,
                            _resource_signature(pdf, value, active),
                        )
                        for key, value in obj.mapping.items()
                    )
                ),
            )
        finally:
            active.remove(marker)

    if isinstance(obj, PdfArray):
        return (
            "array",
            tuple(_resource_signature(pdf, item, active) for item in obj.items),
        )
    if isinstance(obj, PdfName):
        return ("name", obj.name)
    if isinstance(obj, PdfString):
        return ("string", bytes(obj.value))
    if isinstance(obj, PdfNumber):
        return ("number", obj.value)
    if isinstance(obj, PdfBoolean):
        return ("boolean", obj.value)
    if obj is None:
        return ("null",)
    if isinstance(obj, (bytes, bytearray)):
        return ("bytes", bytes(obj))
    if isinstance(obj, (str, int, float, bool)):
        return (type(obj).__name__, obj)
    return (type(obj).__name__, repr(obj))


def destination_from_cos(obj: Any, resolve: Any, page_index_of: Any) -> Any:
    """Rebuild the :class:`Destination` *obj* describes, or ``None``.

    An array that starts with a reference to a *page* is a destination. Only
    such a destination is typed: the page is an object reference, and a list of
    plain numbers and names -- all a plain-value channel can otherwise carry --
    cannot express one. A remote destination (``GoToR``) names its page by
    *number* in another file, so it is deliberately left alone; typing it would
    make it write back as a reference into *this* document.

    Returns ``None`` when *obj* is not a destination, and
    :data:`_UNRESOLVED_DESTINATION` when it is one this document cannot
    represent -- the page has since been deleted, or the entry names a view
    ISO 32000-1 does not define. Half-converting those would only offer the
    caller something to write back malformed.
    """
    from ..interactive import destination_from_spec

    if not isinstance(obj, PdfArray) or len(obj.items) < 2:
        return None
    if not isinstance(obj.items[0], PdfIndirectReference):
        return None
    target = resolve(obj.items[0])
    if not isinstance(target, PdfDictionary):
        return None
    type_name = target.mapping.get(PdfName("Type"))
    if not isinstance(type_name, PdfName) or type_name.name.lstrip("/") != "Page":
        return None

    page = page_index_of(obj.items[0])
    if page is None:
        return _UNRESOLVED_DESTINATION
    kind = resolve(obj.items[1])
    if not isinstance(kind, PdfName):
        return _UNRESOLVED_DESTINATION
    params: list[float | None] = []
    for item in obj.items[2:]:
        value = resolve(item)
        if isinstance(value, PdfNumber):
            params.append(float(value.value))
        elif isinstance(value, PdfNull) or value is None:
            params.append(None)
        else:
            return _UNRESOLVED_DESTINATION
    built = destination_from_spec(kind.name.lstrip("/"), page + 1, params)
    return _UNRESOLVED_DESTINATION if built is None else built


#: Keys for the general action decoder. Hide validates its target types
#: separately; both paths keep conversion flat and bounded.
_ACTION_SPEC_KEYS = ("S", "D", "F", "URI", "N", "JS", "Flags", "Fields", "NewWindow")


def action_from_cos(obj: Any, resolve: Any, page_index_of: Any) -> Any:
    """Rebuild the :class:`Action` the ``/A`` dictionary *obj* describes."""
    from ..interactive import action_from_spec

    if not isinstance(obj, PdfDictionary):
        return None

    if resolve(obj.mapping.get(PdfName("S"))) == PdfName("Hide"):
        # This typed action covers field-name targets only. Preserve other
        # target shapes and action chains rather than returning a partial view.
        if PdfName("Next") in obj.mapping:
            return None
        targets = resolve(obj.mapping.get(PdfName("T")))
        targets = targets.items if isinstance(targets, PdfArray) else [targets]
        fields = []
        for target in targets:
            target = resolve(target)
            if not isinstance(target, PdfString):
                return None
            fields.append(decode_pdf_text_string(target))
        hide = resolve(obj.mapping.get(PdfName("H"), PdfBoolean(True)))
        if not isinstance(hide, PdfBoolean):
            return None
        return action_from_spec({"S": "Hide", "T": fields, "H": hide.value})

    def plain(value: Any) -> Any:
        value = resolve(value)
        if isinstance(value, PdfName):
            return value.name.lstrip("/")
        if isinstance(value, PdfString):
            return decode_pdf_text_string(value)
        if isinstance(value, PdfNumber):
            return value.value
        return None

    remote = resolve(obj.mapping.get(PdfName("S"))) == PdfName("GoToR")
    if remote and PdfName("Next") in obj.mapping:
        return None
    spec: dict[str, Any] = {}
    for key in _ACTION_SPEC_KEYS:
        raw = obj.mapping.get(PdfName(key))
        if raw is None:
            continue
        if key == "D":
            if remote:
                resolved = resolve(raw)
                if isinstance(resolved, PdfString):
                    spec[key] = resolved.value.decode("latin-1")
                elif isinstance(resolved, PdfName):
                    spec[key] = AnnotationName(resolved.name.removeprefix("/"))
                elif isinstance(resolved, PdfArray):
                    spec[key] = [plain(entry) for entry in resolved.items]
                elif resolved is None or isinstance(resolved, PdfNull):
                    spec[key] = None
                else:
                    return None
                continue
            destination = destination_from_cos(raw, resolve, page_index_of)
            if destination is _UNRESOLVED_DESTINATION:
                return None
            if destination is None:
                # Retain a destination's plain shape when no typed local view
                # is available.
                resolved = resolve(raw)
                destination = (
                    [plain(entry) for entry in resolved.items]
                    if isinstance(resolved, PdfArray)
                    else plain(raw)
                )
            spec[key] = destination
        elif key == "NewWindow":
            if not remote:
                continue
            value = resolve(raw)
            if value is None or isinstance(value, PdfNull):
                continue
            if not isinstance(value, PdfBoolean):
                return None
            spec[key] = value.value
        elif key == "Fields":
            resolved = resolve(raw)
            if not isinstance(resolved, PdfArray):
                return None
            spec[key] = [plain(entry) for entry in resolved.items]
        else:
            spec[key] = plain(raw)
    return action_from_spec(spec)


#: Returned for an annotation entry shaped like a destination whose page is not
#: one this document has. Distinct from ``None``, which means "not a
#: destination", because the two lead to opposite handling: one is surfaced as
#: the plain array it is, the other is not surfaced at all.
_UNRESOLVED_DESTINATION = object()


def named_destinations(catalog: Any, resolve: Any, budget: _LoadBudget) -> dict[Any, Any]:
    """Every named destination the catalog defines (ISO 32000-1 12.3.2.3).

    Keyed ``bytes`` for the ``/Names /Dests`` name tree (PDF 1.2) and ``str``
    for the older ``/Dests`` dictionary (PDF 1.1). A value is the entry as
    written: the destination array, or a dictionary holding it as ``/D``.
    """
    found: dict[Any, Any] = {}
    if not isinstance(catalog, PdfDictionary):
        return found
    legacy = resolve(catalog.mapping.get(PdfName("Dests")))
    if isinstance(legacy, PdfDictionary):
        for key, value in legacy.mapping.items():
            if isinstance(key, PdfName):
                _put_named(found, key.name.lstrip("/"), value, budget)
    names = resolve(catalog.mapping.get(PdfName("Names")))
    tree = resolve(names.mapping.get(PdfName("Dests"))) if isinstance(names, PdfDictionary) else None
    stack = [(tree, 1)]
    seen: set[int] = set()
    while stack:
        node, depth = stack.pop()
        if not isinstance(node, PdfDictionary) or id(node) in seen:
            continue
        seen.add(id(node))
        budget.check(depth, "max_nesting_depth", "named destination tree depth")
        pairs = resolve(node.mapping.get(PdfName("Names")))
        if isinstance(pairs, PdfArray):
            for key, value in zip(pairs.items[0::2], pairs.items[1::2]):
                key = resolve(key)
                if isinstance(key, PdfString):
                    _put_named(found, key.value, value, budget)
        kids = resolve(node.mapping.get(PdfName("Kids")))
        if isinstance(kids, PdfArray):
            stack.extend((resolve(kid), depth + 1) for kid in kids.items)
    return found


def _put_named(found: dict[Any, Any], key: Any, value: Any, budget: _LoadBudget) -> None:
    if key not in found:
        budget.check(len(found) + 1, "max_container_items", "named destinations")
        found[key] = value


#: "Nothing was said about this", which ``None`` cannot mean where ``None``
#: already means "remove the entry".
_UNSET = object()


def _border_style_letter(style: Any) -> str:
    """The ``/BS /S`` letter *style* names (Table 166), by word or by letter."""
    names = {
        "solid": "S",
        "dashed": "D",
        "beveled": "B",
        "bevelled": "B",
        "inset": "I",
        "underline": "U",
    }
    letter = names.get(str(style).strip().lower(), str(style).strip().lstrip("/"))
    if letter not in ("S", "D", "B", "I", "U"):
        raise PdfValidationException(
            "A border style is solid, dashed, beveled, inset or underline "
            "(/BS /S: S, D, B, I, U)."
        )
    return letter


def _default_appearance_colour(text: str) -> str | None:
    """The colour operator a ``/DA`` string ends with, or ``None``.

    Rewriting one entry of a ``/DA`` must not change the others, and the colour is
    the part with no fixed spelling: ``0 g``, ``1 0 0 rg`` and ``0 0 0 1 k`` are
    all it. The last colour operator in the string is the one in force.
    """
    tokens = text.split()
    for index in range(len(tokens) - 1, -1, -1):
        operator = tokens[index]
        if operator in ("g", "rg", "k"):
            count = {"g": 1, "rg": 3, "k": 4}[operator]
            if index >= count:
                return " ".join(tokens[index - count : index + 1])
    return None


def _destination_name_bytes(name: Any) -> bytes:
    """A destination name as the byte string a name tree keys on.

    12.3.2.3 keys the tree on byte strings and compares them literally, so the
    name is encoded with latin-1 -- the codec that maps one character to one
    byte and back. A character outside it has no byte to be, and is refused
    rather than written as a replacement that would never be found again.
    """
    if not isinstance(name, str):
        raise PdfValidationException("A destination name must be a string.")
    if not name:
        raise PdfValidationException("A destination name cannot be empty.")
    try:
        return name.encode("latin-1")
    except UnicodeEncodeError:
        raise PdfValidationException(
            f"The destination name {name!r} has characters a name tree's byte "
            "keys cannot hold; use Latin-1 characters."
        ) from None


def explicit_destination(target: Any, resolve: Any, named: dict[Any, Any]) -> Any:
    """The destination array *target* stands for, following a name; else ``None``.

    A string is looked up in the name tree first and a name in the ``/Dests``
    dictionary first, each falling back to the other, since writers mix the
    two up and pdfium and MuPDF accept either.
    """
    target = resolve(target)
    if isinstance(target, PdfArray):
        return target
    if isinstance(target, PdfString):
        keys: tuple[Any, ...] = (target.value, target.value.decode("latin-1"))
    elif isinstance(target, PdfName):
        name = target.name.lstrip("/")
        keys = (name, name.encode("latin-1", "replace"))
    else:
        return None
    for key in keys:
        if key in named:
            entry = resolve(named[key])
            if isinstance(entry, PdfDictionary):
                entry = resolve(entry.mapping.get(PdfName("D")))
            return entry if isinstance(entry, PdfArray) else None
    return None


def loaded_target_page_reference(loaded: Any, resolve: Any, named: dict[Any, Any]) -> Any:
    """The page reference an outline item's loaded target lands on, or ``None``.

    Through a ``/GoTo`` action's ``/D`` and through a named destination --
    reading only a ``/Dest`` array put every bookmark written as an action or
    by name on page 1. ``None`` for no target, an action that goes somewhere
    else, a name the document does not define, and a remote destination, whose
    page is a number in another file.
    """
    if loaded is None:
        return None
    key, raw = loaded
    target = resolve(raw)
    if key == "A":
        if not isinstance(target, PdfDictionary):
            return None
        if resolve(target.mapping.get(PdfName("S"))) != PdfName("GoTo"):
            return None
        target = target.mapping.get(PdfName("D"))
    array = explicit_destination(target, resolve, named)
    if array is None or not array.items:
        return None
    page = array.items[0]
    return page if isinstance(page, PdfIndirectReference) else None


# ---------------------------------------------------------------------------
# SimplePdf - main document class
# ---------------------------------------------------------------------------
@dataclass
class SimplePdf:
    """
    Native Python PDF document representation.

    Fields:
        pages: List of MediaBox tuples (x0, y0, x1, y1)
        page_contents: List of bytes (content streams)
        images: Dict mapping image name -> image bytes
        metadata: Dict of document metadata
        encrypted: Whether document is encrypted
        password: Document password if encrypted
    """

    pages: list[tuple[float, float, float, float]] = field(default_factory=list)
    page_contents: list[bytes] = field(default_factory=list)
    images: dict[str, bytes] = field(default_factory=LazyImageDict)
    metadata: dict[str, str] = field(default_factory=dict)
    encrypted: bool = False
    password: str | None = None
    O: bytes | None = None  # noqa: E741  # PDF encryption /O entry
    U: bytes | None = None
    P: int = -4
    encryption_key: bytes | None = None
    encryption_algorithm: str = "RC4"  # RC4, AES-128, AES-256
    # How the bytes still sitting in the COS graph are encrypted. Unlike
    # ``encryption_key``, which describes what the *writer* should do and is
    # cleared by ``decrypt()``, this survives for as long as those bytes do:
    # images and form XObjects are decoded on demand, long after load.
    _cos_decrypt_key: bytes | None = None
    _cos_decrypt_algorithm: str = "AES-256"
    # (certificate, private_key) the document was opened with, for a
    # public-key (/Adobe.PubSec) file. Kept so decrypt() can re-derive the key.
    _credential: tuple[Any, Any] | bytes | None = None
    # The owner password given to ``encrypt`` in this session. ``password``
    # holds the user password; the owner password also unlocks the protection
    # it sets, and ``decrypt``/``change_passwords`` have to know it to say so.
    _owner_password: str | None = None
    # Recipients to encrypt for on the next save: [(certificate, /P)].
    _recipients: list[tuple[Any, int]] | None = None
    # The CMS envelopes those recipients produced. The file key is a hash over
    # them, so /Recipients must carry these exact bytes.
    _recipient_envelopes: list[bytes] | None = None
    signature: dict[str, str] | None = None
    signing_creds: tuple[Any, Any] | None = None
    pades: bool = False  # emit a CAdES/PAdES signature (ETSI.CAdES.detached)
    certify_permissions: int | None = None  # DocMDP /P (1/2/3) -> certifying
    extra_certs: list[Any] | None = None  # extra certs embedded for the chain
    timestamp_url: str | None = None  # RFC 3161 TSA URL (online, opt-in)
    timestamp_tsa: tuple[Any, Any] | None = None  # local (cert, key) TSA
    timestamp_timeout: float = 10.0
    attachments: dict[str, bytes] = field(default_factory=dict)
    # Optional per-attachment metadata keyed by the same name as ``attachments``:
    # {"mime": str, "description": str, "creation_date": datetime|str,
    #  "mod_date": datetime|str, "compress": bool}. Absent entries use defaults.
    attachment_meta: dict[str, dict] = field(default_factory=dict)
    # Typed metadata read back from a loaded document's /Filespec + /EmbeddedFile
    # objects, keyed by attachment name: {"mime": str, "description": str,
    # "creation_date": datetime, "mod_date": datetime}. Populated at load; only
    # names that carried metadata appear.
    attachment_read_meta: dict[str, dict] = field(default_factory=dict)
    fonts: dict[str, Any] = field(default_factory=dict)
    extgstates: dict[str, Any] = field(default_factory=dict)
    signatures: list[PdfSignature] = field(default_factory=list)
    pdf_version: str = "1.7"
    file_id: list[bytes] | None = None
    _page_obj_ids: list[int] = field(default_factory=list)
    _content_obj_ids: list[int] = field(default_factory=list)
    _cos_doc: PdfDocument | None = field(default=None, init=False, repr=False)
    # When True, a full COS rewrite (``to_bytes``) packs objects into an
    # object stream and emits a cross-reference stream. Set by ``optimize``.
    _use_object_streams: bool = field(default=False, init=False, repr=False)
    # The original revision remains available for lazy reads, but must never
    # be copied to an output after any successful text redaction.
    _redacted: bool = field(default=False, init=False, repr=False)
    # Set by ``Document.sanitize``: an appended revision would carry the
    # unsanitized one in front of it in the same file, so everything taken out
    # would still be there to read. Same consequence as redaction, different
    # cause, so the two are kept apart rather than one reused for both.
    _sanitized: bool = field(default=False, init=False, repr=False)
    # Deferred graphs to render at save time. Keys are page indices (0-based),
    # values are lists of (Graph, needs_rerender) tuples.
    _deferred_graphs: dict[int, list[Any]] = field(default_factory=dict)

    _raw_bytes: bytes | mmap.mmap | None = field(
        default=None, init=False, repr=False
    )
    _disposed: bool = field(default=False, init=False, repr=False)
    # Page index -> the content bytes last found to leave no graphics state
    # behind; compared by identity, so any rewrite of a page's content is
    # simply read again.
    _isolated_page_contents: dict[int, bytes] = field(
        default_factory=dict, init=False, repr=False
    )
    _extracted_text: str | None = field(default=None, init=False, repr=False)
    _image_names: list[str] | None = field(default=None, init=False, repr=False)
    _image_cursor: int = field(default=0, init=False, repr=False)
    _page_text_cursor: int = field(default=0, init=False, repr=False)
    _page_image_map: dict[int, list[str]] = field(
        default_factory=dict, init=False, repr=False
    )
    _original_page_count: int | None = field(
        default=None, init=False, repr=False
    )  # Track original state
    _original_metadata: dict[str, str] | None = field(
        default=None, init=False, repr=False
    )  # Track original metadata
    _original_encrypted: bool | None = field(
        default=None, init=False, repr=False
    )  # Track original encryption state
    _image_sizes: dict[str, tuple[int, int]] = field(
        default_factory=dict, init=False, repr=False
    )  # Map image name -> (width, height)
    _image_meta: dict[str, dict[str, Any]] = field(
        default_factory=dict, init=False, repr=False
    )  # Map image name -> reconstruction metadata (cs/bpc/palette/filter/...)
    _image_matrix_map: dict[tuple[int, str], tuple[float, ...]] = field(
        default_factory=dict, init=False, repr=False
    )  # (page_idx, name) -> matrix
    _image_rect_map: dict[tuple[int, str], tuple[float, float, float, float]] = field(
        default_factory=dict, init=False, repr=False
    )  # (page_idx, name) -> (x,y,w,h)
    _outlines_data: list[dict] = field(default_factory=list, init=False, repr=False)
    _lazy: bool = field(default=False, init=False, repr=False)
    _page_refs: list[int] = field(default_factory=list, init=False, repr=False)
    _page_cache_valid: bool = field(default=False, init=False, repr=False)
    _xmp_packet: XmpPacket | None = field(default=None, init=False, repr=False)
    _xmp_loaded: bool = field(default=False, init=False, repr=False)
    _xmp_dirty: bool = field(default=False, init=False, repr=False)
    _load_limits: PdfLoadLimits = field(
        default_factory=PdfLoadLimits, init=False, repr=False
    )
    _load_budget: _LoadBudget = field(
        default_factory=_LoadBudget, init=False, repr=False
    )
    _authored_font_cache: dict[tuple[int, str, str], _AuthoredFontResource] = field(
        default_factory=dict, init=False, repr=False
    )
    _stamp_id_counter: int = field(default=0, init=False, repr=False)

    MIN_MMAP_SIZE = 50 * 1024 * 1024  # 50MB

    @property
    def load_limits(self) -> PdfLoadLimits:
        """Return the loading, processing, and authoring limits for this document."""
        return self._load_limits

    def __enter__(self) -> SimplePdf:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.dispose()

    def _get_next_stamp_id(self) -> str:
        """Generate a unique stamp annotation identifier.

        Returns a unique string that will be stored in the annotation's
        ``/NM`` entry. The ID is stable: deleting one stamp does not change
        the IDs of other stamps.
        """
        self._stamp_id_counter += 1
        return f"stamp_{self._stamp_id_counter}"

    def _ensure_not_disposed(self) -> None:
        if self._disposed:
            raise AsposePdfException("Document has been disposed")

    def _ensure_cos(self) -> None:
        """Initialize a minimal COS document if not already present."""
        if self._cos_doc is not None:
            return

        from .cos import PdfArray, PdfDictionary, PdfDocument, PdfName, PdfNumber

        self._cos_doc = PdfDocument()

        # Minimal PDF structure: Catalog -> Pages
        pages = PdfDictionary(
            {
                PdfName("Type"): PdfName("Pages"),
                PdfName("Count"): PdfNumber(0),
                PdfName("Kids"): PdfArray([]),
                # /Resources is required and *inheritable* (ISO 32000-1 table
                # 30). It goes on the tree root rather than on each page so a
                # page that has none still inherits one -- putting an empty
                # dictionary on the page itself would instead shadow whatever a
                # caller hung on an ancestor.
                PdfName("Resources"): PdfDictionary({}),
            }
        )
        pages_ref = self._cos_doc.register_object(pages)

        root = PdfDictionary(
            {PdfName("Type"): PdfName("Catalog"), PdfName("Pages"): pages_ref}
        )
        root_ref = self._cos_doc.register_object(root)

        self._cos_doc.trailer.mapping[PdfName("Root")] = root_ref

        # Sync existing pages if any (converting simple rects to COS Page objects)
        for i, (rect, content) in enumerate(zip(self.pages, self.page_contents)):
            self._create_cos_page(i, rect, content)

    def _ensure_pages_tree_has_resources(self) -> None:
        """Ensure the Pages tree has a /Resources dictionary."""
        if self._cos_doc is None:
            return
        from .cos import PdfName

        root = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if root is None:
            return
        pages_ref = root.mapping.get(PdfName("Pages"))
        pages = self._resolve(pages_ref)
        if pages is not None and isinstance(pages, PdfDictionary):
            if PdfName("Resources") not in pages.mapping:
                pages.mapping[PdfName("Resources")] = PdfDictionary({})

    #: Page-level keys a copied page must not inherit verbatim. ``/Parent``
    #: names the tree node the *source* hangs from, and ``/Annots`` is rebuilt
    #: so the two pages do not share annotation objects. ``/Contents`` is not
    #: listed because the copy is always given a stream of its own below --
    #: excluding it here as well would say the same thing twice.
    _PAGE_COPY_SKIP = ("Parent", "Annots")

    def _create_cos_page(
        self,
        index: int,
        rect: tuple[float, float, float, float],
        content: bytes,
        source: PdfDictionary | None = None,
    ) -> None:
        if self._cos_doc is None:
            return
        from .cos import (
            PdfArray,
            PdfDictionary,
            PdfName,
            PdfNumber,
            PdfStream,
        )

        # Get Pages root
        root_ref = self._cos_doc.trailer.mapping.get(PdfName("Root"))
        root = self._resolve(root_ref)
        pages_ref = root.mapping.get(PdfName("Pages"))
        pages_dict = self._resolve(pages_ref)

        # Create Page object
        # /Resources is required and inheritable (ISO 32000-1 table 30).
        # Ensure the Pages tree has Resources (it may be missing in loaded PDFs)
        self._ensure_pages_tree_has_resources()
        # Pages inherit Resources from the parent Pages tree, which always
        # has an empty Resources dictionary. External readers that follow
        # the parent chain can find it there.
        page = PdfDictionary(
            {
                PdfName("Type"): PdfName("Page"),
                PdfName("Parent"): pages_ref,
                PdfName("MediaBox"): PdfArray([PdfNumber(v) for v in rect]),
            }
        )
        if source is not None:
            # A copy keeps everything the page declared -- /Resources above all,
            # without which its content stream references nothing and the page
            # draws blank -- plus /Rotate, /CropBox and the rest. Resource
            # objects are shared by reference, which is what a PDF does anyway;
            # the content stream is not, so editing one page leaves the other
            # alone.
            for key, value in source.mapping.items():
                if key.name.lstrip("/") not in self._PAGE_COPY_SKIP:
                    page.mapping[key] = value

        # A copy always gets its own stream, empty or not: sharing the source's
        # would let an edit to either page show on both, and an inherited
        # /Contents is exactly what would be left behind for a page whose
        # content is empty.
        if content or source is not None:
            content_stream = PdfStream(mapping={}, content=content)
            content_ref = self._cos_doc.register_object(content_stream)
            page.mapping[PdfName("Contents")] = content_ref
            if hasattr(self, "_content_obj_ids"):
                if index < len(self._content_obj_ids):
                    self._content_obj_ids[index] = content_ref.object_number
                else:
                    self._content_obj_ids.append(content_ref.object_number)

        page_ref = self._cos_doc.register_object(page)

        # Add to Pages kids
        kids = pages_dict.mapping.get(PdfName("Kids"))
        if isinstance(kids, PdfArray):
            if index < len(kids.items):
                kids.items.insert(index, page_ref)
            else:
                kids.items.append(page_ref)

        pages_dict.mapping[PdfName("Count")] = PdfNumber(len(kids.items))

        if hasattr(self, "_page_obj_ids"):
            if index < len(self._page_obj_ids):
                self._page_obj_ids.insert(index, page_ref.object_number)
            else:
                self._page_obj_ids.append(page_ref.object_number)

    @property
    def page_count(self) -> int:
        return len(self.pages)

    def _ensure_page_cache(self) -> None:
        """Populate the page reference cache if it's invalid (resolves O(N^2)
        traversal)."""
        if self._page_cache_valid and self._page_refs:
            return

        if not self._cos_doc:
            self._ensure_cos()

        from .cos import PdfArray, PdfDictionary, PdfName

        root_ref = self._cos_doc.trailer.mapping.get(PdfName("Root"))
        root = self._resolve(root_ref)
        if not root:
            return
        pages_ref = root.mapping.get(PdfName("Pages"))
        if not pages_ref:
            return

        self._page_refs = []

        def traverse(node_ref):
            node = self._resolve(node_ref)
            if not isinstance(node, PdfDictionary):
                return

            node_type = self._resolve(node.mapping.get(PdfName("Type")))
            if isinstance(node_type, PdfName) and node_type.name == "/Page":
                if hasattr(node_ref, "object_number"):
                    self._page_refs.append(node_ref.object_number)
                return

            kids = self._resolve(node.mapping.get(PdfName("Kids")))
            if isinstance(kids, PdfArray):
                for kid in kids.items:
                    traverse(kid)

        traverse(pages_ref)
        self._page_cache_valid = True

    def _get_page_dict(self, page_index: int) -> Any | None:
        """Find the page dictionary for the given index, using cache for O(1)
        retrieval."""
        if not self._cos_doc:
            if not self.pages:
                return None
            self._ensure_cos()

        self._ensure_page_cache()
        if page_index < 0 or page_index >= len(self._page_refs):
            # Fallback: if cache is empty but we have pages, try to rebuild once
            if not self._page_refs and self.pages:
                self._page_cache_valid = False
                self._ensure_page_cache()

            if page_index < 0 or page_index >= len(self._page_refs):
                return None

        obj_num = self._page_refs[page_index]
        return self._cos_doc.objects.get(obj_num)

    def _get_page_resources(self, page_index: int) -> dict[str, Any]:
        """Return the resources dictionary for a specific page."""
        page_dict = self._get_page_dict(page_index)
        if page_dict:
            from .cos import PdfName

            resources = self._resolve(page_dict.mapping.get(PdfName("Resources")))
            if resources:
                return self._convert_cos_to_dict(resources)
        return {}

    def _get_inherited_attr(self, page_dict: Any, key: str) -> Any:
        """Resolve an inheritable page attribute, walking up the /Parent chain."""
        from .cos import PdfDictionary, PdfName

        # First pass: walk the chain to detect cycles
        node = page_dict
        seen: set[int] = set()
        depth = 0
        while isinstance(node, PdfDictionary):
            depth += 1
            self._load_budget.check(
                depth,
                "max_nesting_depth",
                "inherited page attribute depth",
            )
            node_id = id(node)
            if node_id in seen:
                raise PdfParseException("Page parent chain contains a cycle")
            seen.add(node_id)
            node = self._resolve(node.mapping.get(PdfName("Parent")))

        # Second pass: find the attribute, starting from the original page
        node = page_dict
        while isinstance(node, PdfDictionary):
            val = node.mapping.get(PdfName(key))
            if val is not None:
                return self._resolve(val)
            node = self._resolve(node.mapping.get(PdfName("Parent")))
        return None

    def get_page_rotation(self, page_index: int) -> int:
        """Return the page's clockwise rotation in degrees (0/90/180/270)."""
        page = self._get_page_dict(page_index)
        if page is None:
            return 0
        value = self._get_number(self._get_inherited_attr(page, "Rotate"))
        if value is None:
            return 0
        return int(value) % 360

    def set_page_rotation(self, page_index: int, degrees: int) -> None:
        """Set the page's /Rotate, normalised to ``[0, 360)``."""
        from .cos import PdfName, PdfNumber

        page = self._get_page_dict(page_index)
        if page is None:
            return
        page.mapping[PdfName("Rotate")] = PdfNumber(int(degrees) % 360)

    def get_page_tab_order(self, page_index: int) -> str | None:
        """Read the page-local /Tabs name without decoding content streams."""
        self._ensure_not_disposed()
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            return None
        value = self._resolve(page.mapping.get(PdfName("Tabs")))
        if not isinstance(value, PdfName):
            return None
        return {"/R": "row", "/C": "column", "/S": "structure"}.get(value.name)

    def set_page_tab_order(self, page_index: int, order: str | None) -> None:
        """Validate a tab-order setting and write or remove this page's /Tabs."""
        self._ensure_not_disposed()
        name = None
        if order is not None:
            if not isinstance(order, str):
                raise TypeError("tab_order must be a string or None")
            name = {
                "row": "R",
                "r": "R",
                "column": "C",
                "c": "C",
                "structure": "S",
                "s": "S",
            }.get(order.strip().lower())
            if name is None:
                raise PdfValidationException(
                    "tab_order must be 'row', 'column', 'structure', R, C, S or None"
                )
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            raise PdfValidationException("Page index out of range")
        if name is None:
            page.mapping.pop(PdfName("Tabs"), None)
        else:
            page.mapping[PdfName("Tabs")] = PdfName(name)

    def get_page_crop_box(self, page_index: int):
        """The crop box in effect for a page, or ``None`` when it is the media box.

        ISO 32000-1 Table 30: the crop box "shall be intersected with the media
        box" to decide what of the page is visible. A file may state one that
        reaches outside -- the entry is written as it stands, and qpdf, pdfium
        and MuPDF all keep those bytes -- so the intersection is taken here,
        where the answer is used. Without it a page whose crop box was larger
        than its media box rendered at the crop box's size, inventing sheet that
        the document does not describe, and one reaching off an edge placed its
        content by a corner that is not on the page.

        ``None`` means "the media box", which is what the callers fall back to:
        that covers an absent or unreadable entry, and also one whose
        intersection with the media box has no area -- an empty rectangle, or one
        lying entirely off the page. pdfium and MuPDF both show the whole media
        box for those.

        The corners come back ordered. 7.9.5 lets a rectangle name any two
        opposite corners, so an inverted entry is normalised rather than refused.
        """
        from .cos import PdfArray

        page = self._get_page_dict(page_index)
        if page is None:
            return None
        box = self._get_inherited_attr(page, "CropBox")
        if not isinstance(box, PdfArray) or len(box.items) < 4:
            return None
        try:
            values = [float(self._get_number(v) or 0) for v in box.items[:4]]
        except (TypeError, ValueError):
            return None
        if not all(math.isfinite(v) for v in values):
            return None
        crop = _ordered_box(values)

        media = self._page_media_box(page_index)
        if media is None:
            # Nothing sound to intersect against; the media box is defaulted
            # elsewhere, and clipping to a box that is itself being invented
            # would be guessing twice.
            return crop
        effective = (
            max(crop[0], media[0]),
            max(crop[1], media[1]),
            min(crop[2], media[2]),
            min(crop[3], media[3]),
        )
        if effective[2] <= effective[0] or effective[3] <= effective[1]:
            return None
        return effective

    def _page_media_box(self, page_index: int):
        """The page's media box with its corners ordered, or ``None`` if unusable."""
        try:
            box = self.pages[page_index]
        except (IndexError, TypeError):
            return None
        if not isinstance(box, (list, tuple)) or len(box) < 4:
            return None
        try:
            values = [float(v) for v in box[:4]]
        except (TypeError, ValueError, OverflowError):
            return None
        if not all(math.isfinite(v) for v in values):
            return None
        ordered = _ordered_box(values)
        if ordered[2] <= ordered[0] or ordered[3] <= ordered[1]:
            return None
        return ordered

    def set_page_media_box(self, page_index: int, rect) -> None:
        """Set the page's ``/MediaBox`` -- the sheet every other box is cut from.

        The size is held in two places: ``pages[i]``, which ``rect`` and the
        renderer read, and the page dictionary's ``/MediaBox``, which is what a
        save writes. Both are set here, because a size in only one of them is a
        document that renders at one size and opens at another.

        The entry is written **on the page**, which is where it takes effect even
        for a page that was inheriting one from a page-tree node (Table 30 makes
        ``/MediaBox`` inheritable, and a value on the page overrides the node's).
        The other pages under that node keep theirs.

        The corners are ordered on the way in, unlike the other boxes: this value
        is not only written but *interpreted*, by ``rect`` and by everything that
        measures the page, and ordering is what a reader does with it (7.9.5).
        """
        self._ensure_not_disposed()
        box = _ordered_box(_authored_box(rect, "MediaBox", require_area=True))
        if page_index < 0 or page_index >= len(self.pages):
            raise PdfValidationException("Page index out of range")
        self.pages[page_index] = box
        page = self._get_page_dict(page_index)
        if isinstance(page, PdfDictionary):
            page.mapping[PdfName("MediaBox")] = PdfArray(
                [PdfNumber(value) for value in box]
            )

    #: The boxes 14.11.2 adds for production, and what each one defaults to when
    #: the page does not state it. None of the three is inheritable.
    _PRODUCTION_BOXES = ("BleedBox", "TrimBox", "ArtBox")

    def get_page_box(self, page_index: int, box_name: str):
        """The page's ``/BleedBox``, ``/TrimBox`` or ``/ArtBox``, or ``None``.

        ISO 32000-1 14.11.2: each of the three defaults to the **crop** box when
        the page does not state it, and none of them "shall ordinarily extend
        beyond the boundaries of the media box" -- where one does, it is
        effectively reduced to its intersection with the media box. The
        intersection is taken here, where the answer is used, exactly as it is
        for the crop box; the file keeps the bytes it came with.

        ``None`` means "the default", which the caller falls back to: an absent
        entry, one that is not four finite numbers, and one whose intersection
        with the media box has no area all answer ``None`` rather than a
        rectangle no sheet contains.

        Unlike ``/MediaBox`` and ``/CropBox``, these three are **not
        inheritable** (Table 30 marks only the first two, with ``/Resources`` and
        ``/Rotate``), so the page's own dictionary is the only place consulted: a
        ``/TrimBox`` on a page-tree node is not this page's trim box.
        """
        if box_name not in self._PRODUCTION_BOXES:
            raise PdfValidationException(
                "get_page_box reads BleedBox, TrimBox or ArtBox; the media and "
                "crop boxes have their own accessors."
            )
        page = self._get_page_dict(page_index)
        if page is None:
            return None
        box = self._resolve(page.mapping.get(PdfName(box_name)))
        if not isinstance(box, PdfArray) or len(box.items) < 4:
            return None
        try:
            values = [float(self._get_number(v) or 0) for v in box.items[:4]]
        except (TypeError, ValueError):
            return None
        if not all(math.isfinite(v) for v in values):
            return None
        stated = _ordered_box(values)

        media = self._page_media_box(page_index)
        if media is None:
            # Nothing sound to reduce against; the media box is defaulted
            # elsewhere, and clipping to a box that is itself being invented
            # would be guessing twice -- the same reading the crop box takes.
            return stated
        effective = (
            max(stated[0], media[0]),
            max(stated[1], media[1]),
            min(stated[2], media[2]),
            min(stated[3], media[3]),
        )
        if effective[2] <= effective[0] or effective[3] <= effective[1]:
            return None
        return effective

    def set_page_box(self, page_index: int, box_name: str, rect) -> None:
        """Set one of the page's five boxes; ``rect=None`` removes the entry.

        Removing an entry is how a page goes back to the default its box has --
        the crop box to the media box, the production boxes to the crop box --
        which is a thing no rectangle can express. The media box has no default
        to go back to and keeps its value.
        """
        self._ensure_not_disposed()
        if box_name == "MediaBox":
            if rect is None:
                raise PdfValidationException(
                    "A page cannot be without a /MediaBox: it is the box that "
                    "gives the page its size, and the one the others are cut from."
                )
            self.set_page_media_box(page_index, rect)
            return
        if box_name != "CropBox" and box_name not in self._PRODUCTION_BOXES:
            raise PdfValidationException(
                "A page box is one of MediaBox, CropBox, BleedBox, TrimBox or "
                "ArtBox."
            )
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            raise PdfValidationException("Page index out of range")
        if rect is None:
            page.mapping.pop(PdfName(box_name), None)
            return
        box = _authored_box(rect, box_name)
        page.mapping[PdfName(box_name)] = PdfArray([PdfNumber(value) for value in box])

    def _register_replacing(self, existing: Any, obj: Any):
        """Register *obj*, taking over *existing*'s object number if it has one.

        A catalog entry that is rewritten -- the XMP metadata stream, the output
        intent, its array -- used to be registered as a *new* object each time
        and the catalog pointed at that, leaving the one before it in the file
        with nothing referring to it. Converting a document to PDF/A twice left
        two XMP packets and two ICC profiles behind, a third conversion three,
        and the file grew by about a kilobyte each time for nothing. Taking the
        number over replaces the object where it stands.

        Only entries the catalog owns are replaced this way. A stream that other
        objects may also point at -- an ICC profile, which a page's
        ``/ICCBased`` colour space could share -- is not: there the caller keeps
        what is already there when it holds the right bytes.
        """
        if isinstance(existing, PdfIndirectReference):
            number = existing.object_number
            if number in self._cos_doc.objects:
                obj._obj_number = number
        return self._cos_doc.register_object(obj)

    def _existing_output_intent(self, intents_ref: Any):
        """The first ``/OutputIntents`` entry and its profile, as references.

        ``(None, None)`` when the catalog has no usable array, which is the
        first conversion of a document.
        """
        array = self._resolve(intents_ref)
        if not isinstance(array, PdfArray) or not array.items:
            return None, None
        intent_ref = array.items[0]
        intent = self._resolve(intent_ref)
        if not isinstance(intent, PdfDictionary):
            return intent_ref, None
        return intent_ref, intent.mapping.get(PdfName("DestOutputProfile"))

    def _keep_or_register_profile(self, profile_ref: Any, icc_bytes: bytes):
        """The reference to use for the output intent's ICC profile.

        The profile that is already there is kept when it holds exactly these
        bytes -- which is the case for a document converted a second time, since
        the profile written is always the same one. Its object number is never
        taken over for different bytes: a ``/DestOutputProfile`` stream can also
        be a page's ``/ICCBased`` colour space, and overwriting it would change
        the page's colours.
        """
        if isinstance(profile_ref, PdfIndirectReference):
            existing = self._resolve(profile_ref)
            if isinstance(existing, PdfStream):
                try:
                    same = self._decode_cos_stream(existing, profile_ref) == icc_bytes
                except PdfResourceLimitException:
                    raise
                except PDF_OPERATION_ERRORS:
                    same = False
                if same:
                    return profile_ref
        # ``/N`` and ``/Alternate`` come from the profile's own header rather
        # than being assumed: a PDF/X output intent is usually a CMYK profile,
        # and an ICC stream declaring three components for a four-component
        # profile is a stream a reader cannot use as a colour space. sRGB, the
        # only profile the PDF/A conversion writes, resolves to the same 3 and
        # /DeviceRGB this used to hard-code.
        space = _icc_profile_color_space(icc_bytes)
        components, alternate = {
            "Gray": (1, "DeviceGray"),
            "RGB": (3, "DeviceRGB"),
            "CMYK": (4, "DeviceCMYK"),
        }.get(space or "", (3, "DeviceRGB"))
        icc_stream = PdfStream(
            content=icc_bytes,
            mapping={
                PdfName("N"): PdfNumber(components),
                PdfName("Alternate"): PdfName(alternate),
                PdfName("Length"): PdfNumber(len(icc_bytes)),
            },
        )
        return self._cos_doc.register_object(icc_stream)

    def set_page_crop_box(self, page_index: int, rect) -> None:
        """Set the page's /CropBox to *rect* ``(x0, y0, x1, y1)``."""
        from .cos import PdfArray, PdfName, PdfNumber

        page = self._get_page_dict(page_index)
        if page is None:
            return
        page.mapping[PdfName("CropBox")] = PdfArray(
            [PdfNumber(float(v)) for v in rect[:4]]
        )

    def _update_page_count_recursive(self, node_ref: Any, delta: int) -> None:
        """Update /Count in the page tree nodes up to the root (Structural
        Integrity fix)."""
        from .cos import PdfDictionary, PdfName, PdfNumber

        curr_ref = node_ref
        seen: set[int] = set()
        depth = 0
        while curr_ref:
            node = self._resolve(curr_ref)
            if not isinstance(node, PdfDictionary):
                break
            depth += 1
            self._load_budget.check(
                depth,
                "max_nesting_depth",
                "page parent chain depth",
            )
            node_id = id(node)
            if node_id in seen:
                raise PdfParseException("Page parent chain contains a cycle")
            seen.add(node_id)

            if PdfName("Count") in node.mapping:
                count_obj = node.mapping[PdfName("Count")]
                if isinstance(count_obj, PdfNumber):
                    node.mapping[PdfName("Count")] = PdfNumber(count_obj.value + delta)

            curr_ref = node.mapping.get(PdfName("Parent"))

    def _is_form_xobject(self, value: Any) -> bool:
        """Whether *value* is a form XObject, whose content is text to read.

        A form's content stream is part of the page's text: the renderer walks
        into one, and so must whatever is reading. An **image** XObject's
        stream is not, and inlining megabytes of samples into a resource
        dictionary to look for words in them would be worse than useless.
        """
        from .cos import PdfName, PdfStream

        resolved = self._resolve(value)
        return (
            isinstance(resolved, PdfStream)
            and isinstance(resolved.mapping.get(PdfName("Subtype")), PdfName)
            and resolved.mapping[PdfName("Subtype")].name.lstrip("/") == "Form"
        )

    def _convert_cos_to_dict(
        self,
        obj: Any,
        *,
        _depth: int = 0,
        _active: set[int] | None = None,
        _item_count: list[int] | None = None,
        _include_stream_content: bool = False,
    ) -> Any:
        """Convert COS objects to standard Python types recursively."""
        from .cos import (
            PdfArray,
            PdfBoolean,
            PdfDictionary,
            PdfIndirectReference,
            PdfName,
            PdfNumber,
            PdfStream,
            PdfString,
        )

        source_ref = obj if isinstance(obj, PdfIndirectReference) else None
        obj = self._resolve(obj)
        active = _active if _active is not None else set()
        item_count = _item_count if _item_count is not None else [0]
        if isinstance(obj, PdfStream):
            depth = _depth + 1
            self._load_budget.check(
                depth,
                "max_nesting_depth",
                "COS resource conversion depth",
            )
            self._load_budget.check(
                len(obj.mapping),
                "max_container_items",
                "COS resource stream dictionary items",
            )
            obj_id = id(obj)
            if obj_id in active:
                # A resource graph that points back at itself is malformed,
                # but it is *decoration hanging off a page*, not the page: a
                # form that lists itself among its own resources should cost
                # that one edge, not the page's fonts, its images, and its
                # ability to be drawn at all. The edge is dropped and the rest
                # is converted. (A cyclic **page tree** is a different matter
                # and is still refused -- there is no document behind it.)
                logger.warning(
                    "Dropping a circular reference in a COS resource graph."
                )
                return {}
            active.add(obj_id)
            try:
                result: dict[str, Any] = {}
                for key, value in obj.mapping.items():
                    item_count[0] += 1
                    self._load_budget.check(
                        item_count[0],
                        "max_container_items",
                        "converted COS resource items",
                    )
                    result[key.name.lstrip("/")] = self._convert_cos_to_dict(
                        value,
                        _depth=depth,
                        _active=active,
                        _item_count=item_count,
                    )
                if _include_stream_content:
                    try:
                        result["content"] = self._decode_cos_stream(obj, source_ref)
                    except PdfResourceLimitException:
                        raise
                    except PDF_OPERATION_ERRORS:
                        result["content"] = bytes(obj.content)
                return result
            finally:
                active.remove(obj_id)
        elif isinstance(obj, PdfDictionary):
            depth = _depth + 1
            self._load_budget.check(
                depth,
                "max_nesting_depth",
                "COS resource conversion depth",
            )
            self._load_budget.check(
                len(obj.mapping),
                "max_container_items",
                "COS resource dictionary items",
            )
            obj_id = id(obj)
            if obj_id in active:
                logger.warning(
                    "Dropping a circular reference in a COS resource graph."
                )
                return {}
            active.add(obj_id)
            try:
                result: dict[str, Any] = {}
                for key, value in obj.mapping.items():
                    item_count[0] += 1
                    self._load_budget.check(
                        item_count[0],
                        "max_container_items",
                        "converted COS resource items",
                    )
                    key_name = key.name.lstrip("/")
                    result[key_name] = self._convert_cos_to_dict(
                        value,
                        _depth=depth,
                        _active=active,
                        _item_count=item_count,
                        _include_stream_content=(
                            key_name in {"Encoding", "ToUnicode"}
                            or self._is_form_xobject(value)
                        ),
                    )
                return result
            finally:
                active.remove(obj_id)
        elif isinstance(obj, PdfArray):
            depth = _depth + 1
            self._load_budget.check(
                depth,
                "max_nesting_depth",
                "COS resource conversion depth",
            )
            self._load_budget.check(
                len(obj.items),
                "max_container_items",
                "COS resource array items",
            )
            obj_id = id(obj)
            if obj_id in active:
                logger.warning(
                    "Dropping a circular reference in a COS resource graph."
                )
                return []
            active.add(obj_id)
            try:
                result_list: list[Any] = []
                for value in obj.items:
                    item_count[0] += 1
                    self._load_budget.check(
                        item_count[0],
                        "max_container_items",
                        "converted COS resource items",
                    )
                    result_list.append(
                        self._convert_cos_to_dict(
                            value,
                            _depth=depth,
                            _active=active,
                            _item_count=item_count,
                        )
                    )
                return result_list
            finally:
                active.remove(obj_id)
        elif isinstance(obj, PdfName):
            return obj.name.lstrip("/")
        elif isinstance(obj, PdfString):
            return obj.value
        elif isinstance(obj, PdfNumber):
            return obj.value
        elif isinstance(obj, PdfBoolean):
            return obj.value
        return obj

    def _resolve(self, obj: Any) -> Any:
        """Dereference an indirect reference, returning the actual object."""
        if isinstance(obj, PdfIndirectReference) and self._cos_doc:
            return self._cos_doc.get_object(obj)
        return obj

    def _get_name(self, obj: Any) -> str | None:
        """Return the string value of a PdfName, or None."""
        from .cos import PdfName

        obj = self._resolve(obj)
        if isinstance(obj, PdfName):
            return obj.name.lstrip("/")
        return None

    def _get_number(self, obj: Any) -> float | None:
        """Return the numeric value, or None."""
        from .cos import PdfNumber

        obj = self._resolve(obj)
        if isinstance(obj, PdfNumber):
            return obj.value
        return None

    # ---------------------------------------------------------------------------
    # Factory methods
    # ---------------------------------------------------------------------------
    @classmethod
    def from_file(
        cls,
        path: str | Path,
        password: str | None = None,
        *,
        credential: tuple[Any, Any] | bytes | None = None,
        limits: PdfLoadLimits | None = None,
    ) -> SimplePdf:
        """Load PDF from file path, using memory-mapping for large files."""
        resolved_limits = _coerce_limits(limits)
        budget = _LoadBudget(resolved_limits)
        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError(f"File not found: {path}")

        file_size = p.stat().st_size
        budget.check_input(file_size)
        # Use mmap for files larger than 50MB
        if file_size > cls.MIN_MMAP_SIZE:
            logger.info(
                f"Large file detected ({file_size / 1024 / 1024:.2f} MB). "
                "Using memory-mapped processing."
            )
            with open(p, "rb") as f:
                # Note: mmap keeps the file open; we must close it in dispose()
                mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
            try:
                return cls.from_bytes(
                    mm,
                    password,
                    credential=credential,
                    limits=resolved_limits,
                    _budget=budget,
                )
            except BaseException:
                mm.close()
                raise
        else:
            with p.open("rb") as stream:
                data = _read_limited(stream, budget)
            return cls.from_bytes(
                data,
                password,
                credential=credential,
                limits=resolved_limits,
                _budget=budget,
            )

    @classmethod
    def from_bytes(
        cls,
        data: bytes | bytearray,
        password: str | None = None,
        *,
        credential: tuple[Any, Any] | bytes | None = None,
        limits: PdfLoadLimits | None = None,
        _budget: _LoadBudget | None = None,
    ) -> SimplePdf:
        """Parse PDF from raw bytes using PdfCosParser."""
        resolved_limits = _coerce_limits(limits)
        budget = _budget or _LoadBudget(resolved_limits)
        budget.check_input(len(data))
        if isinstance(data, bytearray):
            data = bytes(data)
        if pdf_header_offset(data) is None:
            raise PdfParseException(
                "Data does not start with a PDF header (none in the first 1024 bytes)"
            )

        cos_doc = PdfCosParser(
            data, limits=resolved_limits, budget=budget
        ).parse()

        extractor = CosExtractor(
            cos_doc,
            data,
            limits=resolved_limits,
            budget=budget,
            credential=credential,
        )

        password = extractor.unlock(password)

        pdf = cls()
        pdf._load_limits = resolved_limits
        pdf._load_budget = budget
        pdf._cos_doc = cos_doc
        pdf._raw_bytes = data
        pdf._credential = credential

        pdf.pages = extractor.extract_pages()
        pdf.page_contents = extractor.extract_page_contents()
        pdf.images = extractor.extract_images()
        pdf.metadata = extractor.extract_metadata()
        pdf.signature = extractor.extract_signature()
        att_entries = extractor.extract_attachment_entries()
        pdf.attachments = {name: payload for name, payload, _meta in att_entries}
        pdf.attachment_read_meta = {
            name: meta for name, _payload, meta in att_entries if meta
        }
        pdf.signatures = extractor.extract_signatures(data)
        pdf.fonts = extractor.extract_fonts()
        pdf.extgstates = extractor.extract_extgstates()
        pdf._page_obj_ids = getattr(extractor, "_cached_page_obj_ids", [])
        pdf._content_obj_ids = getattr(extractor, "_cached_content_obj_ids", [])
        pdf._page_image_map = extractor.extract_images_per_page()
        pdf._image_sizes = extractor.extract_image_sizes()
        pdf._image_meta = extractor.extract_image_meta()
        pdf._image_matrix_map, pdf._image_rect_map = (
            extractor.extract_image_placements()
        )

        # --- Feature 5 metadata ---
        # PDF version from header (e.g. b"%PDF-1.4\n...")
        version = pdf_header_version(data)
        if version:
            pdf.pdf_version = version

        pdf.file_id = extractor.extract_file_id()
        pdf._outlines_data = extractor.extract_outlines()

        if extractor.detect_encryption():
            pdf.encrypted = True
            pdf.password = password
            pdf.P = extractor.extract_permissions()
            pdf.encryption_key = extractor._stream_decrypt_key
            pdf.encryption_algorithm = extractor._stream_decrypt_algorithm
            pdf._cos_decrypt_key = extractor._stream_decrypt_key
            pdf._cos_decrypt_algorithm = extractor._stream_decrypt_algorithm

            # Extract and store U and O values from the encryption dictionary
            # These are needed for get_encryption_info() after decryption
            from .cos import PdfName, PdfString

            def as_bytes(obj: Any) -> bytes | None:
                o = extractor._resolve(obj)
                if isinstance(o, PdfString):
                    raw = o.value
                    return raw if isinstance(raw, bytes) else raw.encode("latin-1")
                return None

            enc_ref = extractor._doc.trailer.mapping.get(PdfName("Encrypt"))
            enc = extractor._resolve(enc_ref)
            if isinstance(enc, PdfDictionary):
                pdf.U = as_bytes(enc.mapping.get(PdfName("U")))
                pdf.O = as_bytes(enc.mapping.get(PdfName("O")))

        # No page is invented for a document whose page tree is empty or absent:
        # it used to be given a blank Letter sheet here, so a caller was told the
        # file had a page, rendered it and got a sheet the file never described.
        # MuPDF reports 0 pages for such a file too, and ``repair()`` is where
        # asking for a page to be added belongs.

        # One content entry per page, for the pages there are.
        if not pdf.page_contents or len(pdf.page_contents) < len(pdf.pages):
            while len(pdf.page_contents) < len(pdf.pages):
                pdf.page_contents.append(b"")

        # Record original state for modification tracking
        pdf._original_page_count = len(pdf.pages)
        pdf._original_metadata = dict(pdf.metadata)
        pdf._original_encrypted = pdf.encrypted

        return pdf

    @classmethod
    def load_from(
        cls,
        source: str | Path | bytes | bytearray,
        *,
        limits: PdfLoadLimits | None = None,
    ) -> SimplePdf:
        """Load from file path or bytes."""
        if isinstance(source, (str, Path)):
            return cls.from_file(source, limits=limits)
        elif isinstance(source, (bytes, bytearray)):
            resolved_limits = _coerce_limits(limits)
            budget = _LoadBudget(resolved_limits)
            budget.check_input(len(source))
            data = bytes(source) if isinstance(source, bytearray) else source
            return cls.from_bytes(
                data,
                limits=resolved_limits,
                _budget=budget,
            )
        else:
            raise TypeError("source must be a file path or bytes")

    @classmethod
    def from_file_lazy(
        cls,
        path: str | Path,
        password: str | None = None,
        *,
        credential: tuple[Any, Any] | bytes | None = None,
        limits: PdfLoadLimits | None = None,
    ) -> SimplePdf:
        """Open a PDF in streaming/lazy mode for memory-efficient page processing.

        Unlike :meth:`from_file`, this method does **not** decode page content
        streams upfront.  Instead it:

        * memory-maps the file (always, regardless of file size),
        * parses the COS cross-reference table and object table,
        * extracts only page MediaBoxes and stores their COS object IDs,
        * leaves ``page_contents`` empty.

        Page content is decoded on demand via :meth:`get_page_content`.  This
        is particularly useful for large PDFs where only a subset of pages
        needs to be processed, avoiding the cost of decoding every stream.

        Parameters
        ----------
        path:
            File system path to the PDF.
        password:
            Required when the document has an ``/Encrypt`` dictionary (same as
            :meth:`from_bytes`). Whitespace-only values are treated as missing.
            When the encryption dictionary includes ``/U`` and ``/O`` (and
            ``/UE``/``/OE`` for AES-256 style security), the password must
            unlock those values before page metadata is populated. Lazy mode
            still does not guarantee correct stream decryption for all producer
            variants once a password is supplied.

        Returns
        -------
        SimplePdf
            A ``SimplePdf`` instance with ``_lazy=True`` and empty
            ``page_contents``.
        """
        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        resolved_limits = _coerce_limits(limits)
        budget = _LoadBudget(resolved_limits)
        budget.check_input(p.stat().st_size)

        f = open(p, "rb")
        try:
            mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        finally:
            f.close()

        parse_ok = False
        try:
            cos_doc = PdfCosParser(
                mm, limits=resolved_limits, budget=budget
            ).parse()
            parse_ok = True
        finally:
            if not parse_ok:
                mm.close()

        extractor = CosExtractor(
            cos_doc,
            mm,
            limits=resolved_limits,
            budget=budget,
            credential=credential,
        )
        try:
            password = extractor.unlock(password)
        except BaseException:
            mm.close()
            raise

        pdf = cls()
        pdf._load_limits = resolved_limits
        pdf._load_budget = budget
        pdf._cos_doc = cos_doc
        pdf._raw_bytes = mm
        pdf._lazy = True
        pdf._credential = credential

        # Discovered resource containers
        pdf.images = LazyImageDict()
        pdf.fonts = {}
        pdf.extgstates = {}
        pdf._page_image_map = {}

        try:
            pdf.pages = extractor.extract_pages_lazy(
                pdf.images, pdf._page_image_map, pdf.fonts, pdf.extgstates
            )
            pdf._page_obj_ids = list(extractor._page_obj_ids)
            pdf._image_sizes = extractor.extract_image_sizes()
            pdf._image_meta = extractor.extract_image_meta()
            pdf.page_contents = []  # loaded on demand via get_page_content()
            pdf.metadata = extractor.extract_metadata()

            try:
                version = pdf_header_version(mm)
            except (ValueError, TypeError, OSError):
                version = None
            if version:
                pdf.pdf_version = version

            pdf.file_id = extractor.extract_file_id()
            pdf._outlines_data = extractor.extract_outlines()

            # Descriptions of the document, like the metadata and the outlines
            # above. Deferring these did not make the load lazier, it made them
            # *absent*: a signed document reported no signatures at all, and an
            # empty ``attachments`` read as "the caller removed them all", so
            # the next save dropped the embedded-files name tree and the
            # attachment was gone from the file with nothing said. Only page
            # content and the resources a page reaches are deferred here; the
            # payloads these read are bounded by the same load limits as any
            # other stream.
            pdf.signature = extractor.extract_signature()
            att_entries = extractor.extract_attachment_entries()
            pdf.attachments = {name: payload for name, payload, _meta in att_entries}
            pdf.attachment_read_meta = {
                name: meta for name, _payload, meta in att_entries if meta
            }
            pdf.signatures = extractor.extract_signatures(mm)

            if extractor.detect_encryption():
                pdf.encrypted = True
                pdf.password = password
                pdf.P = extractor.extract_permissions()
                pdf.encryption_key = extractor._stream_decrypt_key
                pdf.encryption_algorithm = extractor._stream_decrypt_algorithm
                pdf._cos_decrypt_key = extractor._stream_decrypt_key
                pdf._cos_decrypt_algorithm = extractor._stream_decrypt_algorithm

            pdf._original_page_count = len(pdf.pages)
            pdf._original_metadata = dict(pdf.metadata)
            pdf._original_encrypted = pdf.encrypted

            logger.info(
                "Lazy-loaded PDF (%d pages, mmap). Page content streams will be "
                "decoded on demand.",
                len(pdf.pages),
            )
        except BaseException:
            pdf._raw_bytes = None
            mm.close()
            raise
        return pdf

    def get_page_content(self, index: int) -> bytes:
        """Return the decoded content stream for the page at *index*.

        In normal (non-lazy) mode this is equivalent to
        ``self.page_contents[index]``.  In lazy mode the content stream is
        decoded from the COS document on demand so that only one page's worth
        of content needs to be in memory at a time.

        Parameters
        ----------
        index:
            Zero-based page index.

        Returns
        -------
        bytes
            Decoded content stream bytes, or ``b""`` if unavailable.
        """
        if index < len(self.page_contents):
            return self.page_contents[index]
        if self._lazy and self._cos_doc and index < len(self._page_obj_ids):
            extractor = CosExtractor(
                self._cos_doc,
                self._raw_bytes,
                stream_decrypt_key=self.encryption_key,
                stream_decrypt_algorithm=self.encryption_algorithm,
                limits=self._load_limits,
                budget=self._load_budget,
            )
            extractor._page_obj_ids = list(self._page_obj_ids)
            return extractor.get_page_content(index)
        return b""

    def iter_page_content_streams(self):
        """Yield decoded content streams for each page, one at a time.

        In normal mode the pre-loaded ``page_contents`` list is iterated.  In
        lazy mode each stream is decoded from the COS document on demand,
        keeping only one page's content in memory at a time.

        Yields
        ------
        bytes
            Decoded content stream for each page in order.
        """
        page_count = len(self.pages)
        if self._lazy and self._cos_doc:
            extractor = CosExtractor(
                self._cos_doc,
                self._raw_bytes,
                stream_decrypt_key=self.encryption_key,
                stream_decrypt_algorithm=self.encryption_algorithm,
                limits=self._load_limits,
                budget=self._load_budget,
            )
            extractor._page_obj_ids = list(self._page_obj_ids)
            for i in range(page_count):
                yield extractor.get_page_content(i)
        else:
            for i in range(page_count):
                if i < len(self.page_contents):
                    yield self.page_contents[i]
                else:
                    yield b""

    @classmethod
    def from_bytes_safe(
        cls,
        data: bytes | bytearray,
        password: str | None = None,
        *,
        limits: PdfLoadLimits | None = None,
    ) -> SimplePdf:
        """Load PDF with automatic repair on error.

        Unlike from_bytes(), this method attempts to repair
        the PDF if parsing fails, always returning a usable PDF.

        Args:
            data: Raw PDF bytes
            password: Optional password for encrypted PDFs

        Returns:
            SimplePdf instance (potentially repaired)
        """
        resolved_limits = _coerce_limits(limits)
        budget = _LoadBudget(resolved_limits)
        budget.check_input(len(data))
        if isinstance(data, bytearray):
            data = bytes(data)
        try:
            pdf = cls.from_bytes(
                data,
                password,
                limits=resolved_limits,
                _budget=budget,
            )
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS as exc:
            # Tolerating parse failure — log at WARNING for operability.
            logger.warning(
                "SimplePdf.from_bytes_safe: eager parse failed; using minimal "
                "fallback document and repair(): %s",
                exc,
            )
            # Try minimal parsing - create empty PDF
            pdf = cls()
            pdf._load_limits = resolved_limits
            pdf._load_budget = budget
            pdf.pages = [(0, 0, 612, 792)]
            pdf.page_contents = [b""]
            pdf._raw_bytes = data

        pdf.repair()
        return pdf

    @classmethod
    def load_cos(
        cls,
        source: str | Path | bytes | bytearray,
        *,
        limits: PdfLoadLimits | None = None,
    ) -> SimplePdf:
        """Load PDF using the generic COS parser (preserves all data)."""
        resolved_limits = _coerce_limits(limits)
        budget = _LoadBudget(resolved_limits)
        if isinstance(source, (str, Path)):
            p = Path(source)
            if not p.is_file():
                raise FileNotFoundError(f"File not found: {source}")
            budget.check_input(p.stat().st_size)
            with p.open("rb") as stream:
                data = _read_limited(stream, budget)
        elif isinstance(source, (bytes, bytearray)):
            budget.check_input(len(source))
            data = bytes(source) if isinstance(source, bytearray) else source
        else:
            raise TypeError("source must be a file path or bytes")

        doc = PdfCosParser(
            data, limits=resolved_limits, budget=budget
        ).parse()
        pdf = cls()
        pdf._load_limits = resolved_limits
        pdf._load_budget = budget
        pdf._cos_doc = doc
        pdf._raw_bytes = data

        # Probe the catalog for /Pages so a malformed root surfaces as a warning.
        try:
            root = doc.trailer.get(PdfName("Root"))
            if isinstance(root, dict) or hasattr(root, "__getitem__"):
                _ = root[PdfName("Pages")]
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS as exc:
            logger.warning(
                "SimplePdf.load_cos: could not inspect catalog /Pages: %s",
                exc,
            )

        return pdf

    @classmethod
    def merge(cls, *pdfs: SimplePdf) -> SimplePdf:
        """Return a new document holding every page of *pdfs*, in order.

        This used to be a second, older merge: it copied page rectangles and
        content bytes into a fresh model and pooled the sources' images under
        renamed keys, so a merged page had no ``/Resources`` of its own and every
        page in the result carried every image in it. It is the same operation
        :meth:`append` performs, and now the same code -- which is what
        ``PdfFileEditor.concatenate`` and the low-code merger reach through.
        """
        merged = cls()
        for pdf in pdfs:
            if not isinstance(pdf, SimplePdf):
                raise TypeError("All items to merge must be SimplePdf instances")
            merged.append(pdf)
        return merged

    # ---------------------------------------------------------------------------
    # Save / serialize
    # ---------------------------------------------------------------------------
    def save(self, path: str | Path) -> None:
        self._ensure_not_disposed()
        write_file_atomically(path, self.to_bytes())

    def save_cos(self, path: str | Path) -> None:
        """Save PDF using the generic COS writer (preserves all data)."""
        self._ensure_not_disposed()
        if self._cos_doc is None:
            raise AsposePdfException("No COS document loaded (use load_cos)")
        if self._redacted:
            self.save(path)
            return
        writer = PdfCosWriter(self._cos_doc)
        data = writer.write()
        write_file_atomically(path, data)

    def _register_at(self, obj: Any, number: int | None) -> PdfIndirectReference:
        """Register *obj*, taking over object *number* when one was offered.

        The syncs below rebuild whole sub-trees from the in-memory model on
        every save. Letting each rebuild claim fresh object numbers means a
        document that merely opened and saved unchanged comes back larger every
        time, trailing the previous copy behind as garbage -- and an
        incremental save appends the lot, because a rebuilt object under a new
        number can never compare equal to the one it replaces. Writing the
        rebuild back into the slots it already occupies keeps a save that
        changed nothing byte-for-byte identical.
        """
        if number is not None:
            obj._obj_number = number
        return self._cos_doc.register_object(obj)

    def _loaded_target_page(self, loaded: Any) -> Any:
        """The page reference an outline item's loaded target names, or ``None``.

        ``None`` covers everything that does not name a page of this document:
        no target at all, an action that goes somewhere else, a named
        destination, and a remote destination -- whose page is a *number* in
        another file.
        """
        return loaded_target_page_reference(
            loaded, self._resolve, self._named_destinations()
        )

    def _explicit_loaded_target(self, loaded: Any) -> Any:
        """*loaded* with a named destination replaced by the one it names.

        ``None`` when the name is not defined here; any other target is
        returned as it is.
        """
        if loaded is None:
            return None
        key, raw = loaded
        target = self._resolve(raw)
        named = self._named_destinations()
        if key == "Dest":
            if not isinstance(target, (PdfString, PdfName)):
                return loaded
            explicit = explicit_destination(target, self._resolve, named)
            return None if explicit is None else ("Dest", explicit)
        if not isinstance(target, PdfDictionary):
            return loaded
        name = self._resolve(target.mapping.get(PdfName("D")))
        if self._resolve(target.mapping.get(PdfName("S"))) != PdfName("GoTo") or not isinstance(
            name, (PdfString, PdfName)
        ):
            return loaded
        explicit = explicit_destination(name, self._resolve, named)
        if explicit is None:
            return None
        action = PdfDictionary(dict(target.mapping))
        action.mapping[PdfName("D")] = explicit
        return ("A", action)

    def _with_named_destinations_resolved(self, obj: PdfDictionary) -> dict[Any, Any]:
        """*obj*'s entries, a named destination replaced by the one it names.

        For copying into another document, which does not receive this one's
        names: a link's ``/Dest`` or a ``/GoTo`` action's ``/D`` given as a name
        would go nowhere there, or wherever that document uses the same name.
        A name this document does not define becomes ``null``. A remote
        (``/GoToR``) destination names a place in its own file and is left alone.
        """
        mapping = obj.mapping
        if PdfName("Dest") in mapping:
            key = PdfName("Dest")
        elif PdfName("D") in mapping and self._resolve(mapping.get(PdfName("S"))) == PdfName("GoTo"):
            key = PdfName("D")
        else:
            return mapping
        name = self._resolve(mapping[key])
        if not isinstance(name, (PdfString, PdfName)):
            return mapping
        explicit = explicit_destination(name, self._resolve, self._named_destinations())
        return {**mapping, key: PdfNull() if explicit is None else explicit}

    def _named_destinations(self) -> dict[Any, Any]:
        """The catalog's named destinations, read once per catalog."""
        if self._cos_doc is None:
            return {}
        catalog = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        cached = getattr(self, "_named_destination_cache", None)
        if cached is not None and cached[0] is catalog:
            return cached[1]
        found = named_destinations(catalog, self._resolve, self._load_budget)
        self._named_destination_cache = (catalog, found)
        return found

    # -- named destinations (ISO 32000-1 12.3.2.3) --------------------------

    def _dests_tree_entries(self, catalog: Any) -> dict[bytes, Any]:
        """The ``/Names /Dests`` tree's entries, by key, the tree only.

        :func:`named_destinations` merges in the older ``/Dests`` *dictionary*
        as well, which is a different place with different keys; a write has to
        know which of the two it is editing.
        """
        entries: dict[bytes, Any] = {}
        if not isinstance(catalog, PdfDictionary):
            return entries
        names = self._resolve(catalog.mapping.get(PdfName("Names")))
        if not isinstance(names, PdfDictionary):
            return entries
        stack = [(self._resolve(names.mapping.get(PdfName("Dests"))), 1)]
        seen: set[int] = set()
        while stack:
            node, depth = stack.pop()
            if not isinstance(node, PdfDictionary) or id(node) in seen:
                continue
            seen.add(id(node))
            self._load_budget.check(
                depth, "max_nesting_depth", "named destination tree depth"
            )
            pairs = self._resolve(node.mapping.get(PdfName("Names")))
            if isinstance(pairs, PdfArray):
                for key, value in zip(pairs.items[0::2], pairs.items[1::2]):
                    key = self._resolve(key)
                    if isinstance(key, PdfString) and key.value not in entries:
                        self._load_budget.check(
                            len(entries) + 1,
                            "max_container_items",
                            "named destinations",
                        )
                        entries[key.value] = value
            kids = self._resolve(node.mapping.get(PdfName("Kids")))
            if isinstance(kids, PdfArray):
                stack.extend((self._resolve(kid), depth + 1) for kid in kids.items)
        return entries

    def _write_dests_tree(self, catalog: PdfDictionary, entries: dict[bytes, Any]) -> None:
        """Replace ``/Names /Dests`` with one node holding *entries*, key order.

        A name tree is searched by key, so its ``/Names`` array has to stay
        sorted (12.3.2.3 and 7.9.6). The whole tree is rewritten as a single
        ordered node rather than spliced into: a value is carried over as the
        *same* object or reference it already was, so no entry is copied, lost or
        changed -- only the shape of the tree is, and a one-node tree is a tree.
        """
        names = self._resolve(catalog.mapping.get(PdfName("Names")))
        if not entries:
            if isinstance(names, PdfDictionary):
                names.mapping.pop(PdfName("Dests"), None)
                if not names.mapping:
                    catalog.mapping.pop(PdfName("Names"), None)
            self._named_destination_cache = None
            return
        if not isinstance(names, PdfDictionary):
            names = PdfDictionary()
            catalog.mapping[PdfName("Names")] = names
        items: list[Any] = []
        for key in sorted(entries):
            items.append(PdfString(key))
            items.append(entries[key])
        names.mapping[PdfName("Dests")] = PdfDictionary(
            {PdfName("Names"): PdfArray(items)}
        )
        self._named_destination_cache = None

    def named_destination_entries(self) -> dict[str, Any]:
        """Every named destination, by name, as the entry the file holds.

        Keys come back as text decoded with latin-1, which is the one codec that
        round-trips a name tree's **byte** strings unchanged: 12.3.2.3 compares
        those keys byte for byte, so a lossy decode would be a name that no
        longer finds its destination. The older ``/Dests`` dictionary's names are
        included, and win where both define the same one, which is how
        :func:`explicit_destination` resolves them.
        """
        self._ensure_not_disposed()
        found: dict[str, Any] = {}
        for key, value in self._named_destinations().items():
            name = key.decode("latin-1") if isinstance(key, bytes) else str(key)
            found.setdefault(name, value)
        return found

    def named_destination(self, name: str) -> Any:
        """The destination array *name* stands for, or ``None``."""
        self._ensure_not_disposed()
        return explicit_destination(
            PdfString(str(name).encode("latin-1", "replace")),
            self._resolve,
            self._named_destinations(),
        )

    def named_destination_target(self, name: str) -> Any:
        """The typed destination *name* lands on, or ``None``.

        ``None`` covers a name nothing defines and a destination this API has no
        class for -- one into another file, one whose page has been deleted, or a
        view ISO 32000-1 does not define. The entry itself is untouched either
        way; the caller is told what can be read, not what the file holds.
        """
        array = self.named_destination(name)
        if array is None:
            return None
        destination = self._destination_from_cos(array)
        return None if destination is _UNRESOLVED_DESTINATION else destination

    def set_named_destination(self, name: str, destination: Any) -> None:
        """Define or replace the named destination *name*.

        The entry goes where the name already lives: a name the older ``/Dests``
        dictionary defines is updated there, so a document that uses the PDF 1.1
        form keeps using it, and everything else goes into the ``/Names /Dests``
        tree.
        """
        self._ensure_not_disposed()
        self._ensure_cos()
        catalog = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(catalog, PdfDictionary):
            raise PdfValidationException("The document has no catalog to name a destination in.")
        key = _destination_name_bytes(name)
        array = self._destination_cos(destination, self._make_page_ref)
        legacy = self._resolve(catalog.mapping.get(PdfName("Dests")))
        legacy_key = PdfName(key.decode("latin-1"))
        if isinstance(legacy, PdfDictionary) and legacy_key in legacy.mapping:
            legacy.mapping[legacy_key] = array
            self._named_destination_cache = None
            return
        entries = self._dests_tree_entries(catalog)
        entries[key] = array
        self._write_dests_tree(catalog, entries)

    def remove_named_destination(self, name: str) -> bool:
        """Remove the named destination *name*; ``True`` when there was one.

        Both places are cleared, so a name defined in the ``/Dests`` dictionary
        *and* in the name tree does not come back from the other one.
        """
        self._ensure_not_disposed()
        if self._cos_doc is None:
            return False
        catalog = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(catalog, PdfDictionary):
            return False
        key = _destination_name_bytes(name)
        removed = False
        legacy = self._resolve(catalog.mapping.get(PdfName("Dests")))
        if isinstance(legacy, PdfDictionary):
            if legacy.mapping.pop(PdfName(key.decode("latin-1")), None) is not None:
                removed = True
                if not legacy.mapping:
                    catalog.mapping.pop(PdfName("Dests"), None)
        entries = self._dests_tree_entries(catalog)
        if key in entries:
            del entries[key]
            self._write_dests_tree(catalog, entries)
            removed = True
        if removed:
            self._named_destination_cache = None
        return removed

    def clear_named_destinations(self) -> None:
        """Remove every named destination, from both places they live."""
        self._ensure_not_disposed()
        if self._cos_doc is None:
            return
        catalog = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(catalog, PdfDictionary):
            return
        catalog.mapping.pop(PdfName("Dests"), None)
        self._write_dests_tree(catalog, {})

    def _loaded_target_still_lands(self, loaded: Any) -> bool:
        """True unless the target names a page this document no longer has.

        Deleting a page leaves the page object in the file, so a destination
        naming it still *parses*; it simply goes nowhere. Writing that back
        would preserve a bookmark by making it dead, so the item falls back to
        its page index instead.
        """
        page = self._loaded_target_page(loaded)
        return page is None or self._page_index_of(page) is not None

    def outline_items(self) -> list[dict]:
        """The outline model with every page index resolved as it stands now.

        An item loaded from a file keeps the target the file held, page
        reference and all, so the bookmark follows its page through inserts and
        deletes. The index beside it is a *view* of that reference, and would
        otherwise still be the one the page had when the document was opened.
        """

        def refreshed(items: list[dict]) -> list[dict]:
            out = []
            for item in items:
                entry = dict(item)
                page = self._loaded_target_page(item.get("loaded_target"))
                index = self._page_index_of(page) if page is not None else None
                if index is not None:
                    entry["page_index"] = index
                entry["children"] = refreshed(item.get("children", []))
                out.append(entry)
            return out

        return refreshed(self._outlines_data)

    def _outline_slots(self, root: PdfDictionary) -> list[int]:
        """Object numbers the catalog's outline tree occupies, in build order.

        Document order -- the root, then each item before its children --
        matches the order :meth:`_inject_outlines_to_cos` allocates in, so an
        unchanged tree lands back exactly where it was.
        """
        outlines_ref = root.mapping.get(PdfName("Outlines"))
        if not isinstance(outlines_ref, PdfIndirectReference):
            return []
        outlines = self._resolve(outlines_ref)
        if not isinstance(outlines, PdfDictionary):
            return []

        slots = [outlines_ref.object_number]
        seen = {outlines_ref.object_number}
        limit = self._load_limits.max_objects or 250000

        # An explicit stack rather than recursion: nesting depth here is
        # whatever the document says, and a deep chain of /First links would
        # otherwise be bounded by Python's own recursion limit. A sibling is
        # pushed before the children so the children come off first, which is
        # the order the rebuild allocates in.
        stack: list[Any] = [outlines.mapping.get(PdfName("First"))]
        while stack and len(slots) < limit:
            ref = stack.pop()
            if not isinstance(ref, PdfIndirectReference):
                continue
            number = ref.object_number
            if number in seen:
                continue  # a malformed tree that loops back on itself
            item = self._resolve(ref)
            if not isinstance(item, PdfDictionary):
                continue
            seen.add(number)
            slots.append(number)
            stack.append(item.mapping.get(PdfName("Next")))
            stack.append(item.mapping.get(PdfName("First")))
        return slots

    def _inject_outlines_to_cos(self, outline_items: list[dict]) -> None:
        """Build outline tree from _outlines_data and add /Outlines to the Catalog."""
        if not outline_items or self._cos_doc is None:
            return

        root_ref = self._cos_doc.trailer.mapping.get(PdfName("Root"))
        root = self._resolve(root_ref)
        if not isinstance(root, PdfDictionary):
            return

        if not self._page_reference_numbers():
            return

        # The tree already in the catalog is a list of slots to write into,
        # handed out in the same order the rebuild allocates.
        slots = iter(self._outline_slots(root))

        def next_slot() -> int | None:
            return next(slots, None)

        def build_outline_item(
            item: dict, parent_ref: PdfIndirectReference
        ) -> tuple[PdfIndirectReference, int] | None:
            """Write one item, and say how many rows it shows when open.

            That number is what ``/Count`` is made of (Table 153): the items a
            viewer would draw under this one, which is each child plus, for a
            child that is itself open, everything *it* shows.
            """
            flags = (1 if item.get("is_italic") else 0) | (
                2 if item.get("is_bold") else 0
            )

            outline_dict = PdfDictionary(
                {
                    PdfName("Title"): PdfString(item.get("title", "")),
                    PdfName("Parent"): parent_ref,
                }
            )
            # Registered before its children so numbers are handed out in
            # document order; the dictionary is filled in below, and the graph
            # holds this same object.
            item_ref = self._register_at(outline_dict, next_slot())
            loaded = item.get("loaded_target")
            target = item.get("target")
            page_index = item.get("page_index", 0)
            if loaded is not None and (
                page_index is None or self._loaded_target_still_lands(loaded)
            ):
                # What the file held, unchanged -- including the page it names
                # by reference, so the bookmark follows its page rather than an
                # index that another edit has since moved out from under it. A
                # target that landed on no page when it was read is written back
                # as it was, having no index to fall back to.
                outline_dict.mapping[PdfName(loaded[0])] = loaded[1]
            elif target is not None:
                cos_target, key = self._interactive_target_cos(target)
                outline_dict.mapping[PdfName(key)] = cos_target
            elif page_index is None:
                # A bookmark with no target at all (Table 153 makes both /Dest
                # and /A optional). Saving used to give it one: page 1.
                pass
            else:
                page_ref = self._make_page_ref(page_index)
                outline_dict.mapping[PdfName("Dest")] = PdfArray(
                    [page_ref, PdfName("Fit")]
                )
            if flags:
                outline_dict.mapping[PdfName("F")] = PdfNumber(flags)

            color = item.get("color")
            if color is not None:
                outline_dict.mapping[PdfName("C")] = PdfArray(
                    [PdfNumber(float(value)) for value in color]
                )

            children = item.get("children", [])
            child_refs: list[PdfIndirectReference] = []
            visible = 0
            for child in children:
                built = build_outline_item(child, item_ref)
                if built is None:
                    continue
                child_ref, child_visible = built
                child_refs.append(child_ref)
                visible += 1 + (child_visible if child.get("open") else 0)

            if child_refs:
                outline_dict.mapping[PdfName("First")] = child_refs[0]
                outline_dict.mapping[PdfName("Last")] = child_refs[-1]
                # Positive when the item is open, negative when it is closed, and
                # the magnitude is the same either way: what opening it shows.
                outline_dict.mapping[PdfName("Count")] = PdfNumber(
                    visible if item.get("open") else -visible
                )

            if child_refs:
                for i, ref in enumerate(child_refs):
                    obj = self._cos_doc.get_object(ref)
                    if isinstance(obj, PdfDictionary):
                        obj.mapping[PdfName("Parent")] = item_ref
                        if i > 0:
                            obj.mapping[PdfName("Prev")] = child_refs[i - 1]
                        if i < len(child_refs) - 1:
                            obj.mapping[PdfName("Next")] = child_refs[i + 1]

            return item_ref, visible

        outline_root = PdfDictionary({PdfName("Type"): PdfName("Outlines")})
        outline_root_ref = self._register_at(outline_root, next_slot())

        item_refs: list[PdfIndirectReference] = []
        root_visible = 0
        for item in outline_items:
            built = build_outline_item(item, outline_root_ref)
            if built is None:
                continue
            ref, visible = built
            item_refs.append(ref)
            root_visible += 1 + (visible if item.get("open") else 0)
        # The root's /Count is every row the panel shows (Table 152): the
        # top-level items plus whatever the open ones have unfolded.
        outline_root.mapping[PdfName("Count")] = PdfNumber(root_visible)

        if item_refs:
            outline_root.mapping[PdfName("First")] = item_refs[0]
            outline_root.mapping[PdfName("Last")] = item_refs[-1]
            for i, ref in enumerate(item_refs):
                obj = self._cos_doc.get_object(ref)
                if isinstance(obj, PdfDictionary):
                    obj.mapping[PdfName("Parent")] = outline_root_ref
                    if i > 0:
                        obj.mapping[PdfName("Prev")] = item_refs[i - 1]
                    if i < len(item_refs) - 1:
                        obj.mapping[PdfName("Next")] = item_refs[i + 1]

        root.mapping[PdfName("Outlines")] = outline_root_ref

    def _sync_pages_to_cos(self) -> None:
        """Sync Python-level pages to the COS document.

        Creates any pages that are not yet in the COS document, and updates the
        ``/Contents`` of existing pages to match the current ``page_contents``
        if they differ. This ensures that edits made to pages (e.g., via
        :meth:`_append_content_to_page`) are properly reflected in the COS
        before serialization.
        """
        if not self._cos_doc:
            return
        root = self._resolve(self._cos_doc.trailer.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            return
        tree = self._resolve(root.mapping.get(PdfName("Pages")))
        if not isinstance(tree, PdfDictionary):
            return

        cos_page_count = len(getattr(self, "_page_obj_ids", []))

        # Create new pages that don't exist in the COS yet
        for i in range(cos_page_count, len(self.pages)):
            rect = self.pages[i]
            content = self.page_contents[i] if i < len(self.page_contents) else b""
            self._create_cos_page(i, rect, content)

        # Update /Contents for existing pages if page_contents has been edited
        # and differs from what's in the COS
        for i in range(min(cos_page_count, len(self.pages))):
            if i < len(self.page_contents) and self.page_contents[i]:
                # Read the current COS /Contents to check if it needs updating
                page = self._get_page_dict(i)
                if not isinstance(page, PdfDictionary):
                    continue

                contents_key = PdfName("Contents")
                existing_entry = page.mapping.get(contents_key)

                # Get the content that should be in the page
                should_be_content = self.page_contents[i]

                # If the COS /Contents is empty or doesn't match, update it
                # We compare by checking if we need to update - if page_contents
                # has content but COS doesn't, or they differ significantly
                needs_update = False
                if existing_entry is None:
                    needs_update = True
                else:
                    # Check if the content matches by reading the decoded content
                    current_cos_content = self.get_page_content(i)
                    if current_cos_content != should_be_content:
                        needs_update = True

                if needs_update:
                    # Rebuild the /Contents from page_contents
                    # First remove the old /Contents reference
                    if existing_entry is not None:
                        old_content = self._resolve(existing_entry)
                        # If it's a single stream, remove it; if it's an array, we'll replace it
                        if isinstance(old_content, PdfStream):
                            # The stream object will be orphaned; that's fine for save
                            pass

                    # Create a new content stream with the current page_contents
                    content_stream = PdfStream(
                        mapping={}, content=should_be_content
                    )
                    content_ref = self._cos_doc.register_object(content_stream)
                    page.mapping[contents_key] = content_ref

                    # Update _content_obj_ids if present
                    if hasattr(self, "_content_obj_ids"):
                        if i < len(self._content_obj_ids):
                            self._content_obj_ids[i] = content_ref.object_number
                        else:
                            self._content_obj_ids.append(content_ref.object_number)

        self._page_cache_valid = False

    def _drop_removed_info_entries(self, info_dict: PdfDictionary) -> None:
        """Remove ``/Info`` entries the caller took out of ``metadata``.

        ``doc.info`` is a dictionary, so ``del``, ``pop``, ``clear`` and
        assigning a smaller one all mean *remove that entry* -- but the sync
        only ever wrote the keys it found, so nothing could be deleted through
        it at all. A document stripped of its metadata before being shared kept
        every entry, and no error said otherwise.

        An entry ``doc.info`` never showed (an array, a dictionary -- anything
        :func:`_info_cos_text` cannot render) is not the dictionary's to
        remove: the caller cannot have deleted what they could not see. Those
        stay, and are named in a warning when something else was removed, so
        "I cleared the metadata" is never quietly untrue.
        """
        removed: list[str] = []
        kept: list[str] = []
        for key in list(info_dict.mapping):
            name = key.name.lstrip("/")
            if name in self.metadata:
                continue
            if _info_cos_text(self._resolve(info_dict.mapping[key])) is None:
                kept.append(name)
                continue
            del info_dict.mapping[key]
            removed.append(name)
        if removed and kept:
            logger.warning(
                "Removed /Info %s; kept %s, whose values have no text form and "
                "so were never in this document's info dictionary view.",
                ", ".join(sorted(removed)),
                ", ".join(sorted(kept)),
            )

    def _sync_metadata_to_cos(self) -> None:
        """Write self.metadata into the COS /Info dictionary before serialization."""
        if not self._cos_doc:
            return
        info_ref = self._cos_doc.trailer.mapping.get(PdfName("Info"))
        info_dict = self._resolve(info_ref) if info_ref else None
        if not isinstance(info_dict, PdfDictionary):
            if not self.metadata:
                return  # nothing to write and no dictionary to prune
            info_dict = PdfDictionary()
            new_ref = self._cos_doc.register_object(info_dict)
            self._cos_doc.trailer.mapping[PdfName("Info")] = new_ref
        self._drop_removed_info_entries(info_dict)
        for k, v in self.metadata.items():
            name, text = _info_entry(k, v)
            key = PdfName(name)
            existing = self._resolve(info_dict.mapping.get(key))
            if existing is not None and _info_cos_text(existing) == text:
                # Unchanged since it was read: leave the file's own object
                # alone, whatever its type. Rewriting it as a string is how a
                # producer's `/Revision 7` or `/Approved true` used to become
                # `(7)` and `(true)` on a save that touched nothing.
                continue
            if name == "Trapped":
                if isinstance(text, (bytes, bytearray)):
                    text = bytes(text).decode("latin-1")
                info_dict.mapping[key] = PdfName(_trapped_name(text))
                continue
            info_dict.mapping[key] = PdfString(text)

    def _attachment_slots(self, catalog: PdfDictionary) -> dict[str, tuple]:
        """Object numbers each embedded file already occupies, keyed by name.

        Keyed by name rather than by position so adding one attachment does not
        renumber the rest -- an incremental save would then append every one of
        them.
        """
        names_dict = self._resolve(catalog.mapping.get(PdfName("Names")))
        if not isinstance(names_dict, PdfDictionary):
            return {}
        embedded = self._resolve(names_dict.mapping.get(PdfName("EmbeddedFiles")))
        if not isinstance(embedded, PdfDictionary):
            return {}

        slots: dict[str, tuple] = {}
        items = collect_name_tree_entries(embedded, self._resolve, self._load_budget)
        for index in range(0, len(items) - 1, 2):
            key, value = self._resolve(items[index]), items[index + 1]
            if not isinstance(key, PdfString) or not isinstance(
                value, PdfIndirectReference
            ):
                continue
            filespec = self._resolve(value)
            if not isinstance(filespec, PdfDictionary):
                continue
            ef = self._resolve(filespec.mapping.get(PdfName("EF")))
            stream_number = None
            if isinstance(ef, PdfDictionary):
                for ef_key in (PdfName("F"), PdfName("UF")):
                    candidate = ef.mapping.get(ef_key)
                    if isinstance(candidate, PdfIndirectReference):
                        stream_number = candidate.object_number
                        break
            slots[decode_pdf_text_string(key)] = (value.object_number, stream_number)
        return slots

    def _embed_attachment(
        self, name: str, data: bytes, meta: dict, *,
        filespec_slot: int | None = None, stream_slot: int | None = None,
        budget: _LoadBudget | None = None,
    ) -> PdfIndirectReference:
        """Build one embedded Filespec, optionally reusing document-level slots."""
        params = PdfDictionary({PdfName("Size"): PdfNumber(len(data))})
        for date_key, meta_key in (("CreationDate", "creation_date"),
                                   ("ModDate", "mod_date")):
            formatted = _format_pdf_date(meta.get(meta_key))
            if formatted:
                params.mapping[PdfName(date_key)] = PdfString(formatted)

        ef_mapping = {
            PdfName("Type"): PdfName("EmbeddedFile"),
            PdfName("Params"): params,
            # A media type is required of every embedded file by PDF/A-3
            # (ISO 19005-3 6.8) and PDF/A-4 (ISO 19005-4 6.9), which name
            # the value to use when it is not known; harmless otherwise and
            # a valid optional key (ISO 32000-1 table 45), exactly like the
            # /AFRelationship below. Without it veraPDF failed every
            # PDF/A-4f file carrying an attachment added without ``mime=``.
            PdfName("Subtype"): _encode_mime_name(
                meta.get("mime") or "application/octet-stream"
            ),
        }

        content = data
        if meta.get("compress", True):
            compressed = zlib.compress(data, 9)
            ratio = budget.limits.max_compression_ratio if budget is not None else None
            if len(compressed) < len(data) and (
                ratio is None or len(data) <= max(1, len(compressed)) * ratio
            ):  # never inflate tiny payloads or exceed an authored stream policy
                content = compressed
                ef_mapping[PdfName("Filter")] = PdfName("FlateDecode")

        if budget is not None:
            budget.check(len(content), "max_object_bytes", "embedded file stream bytes")
        ef_stream = PdfStream(mapping=ef_mapping, content=content)
        ef_ref = self._register_at(ef_stream, stream_slot)
        filespec_mapping = {
            PdfName("Type"): PdfName("Filespec"),
            PdfName("F"): PdfString(name),
            PdfName("UF"): PdfString(name),
            PdfName("EF"): PdfDictionary(
                {PdfName("F"): ef_ref, PdfName("UF"): ef_ref}
            ),
            # Required by PDF/A-3 for every embedded file; harmless
            # otherwise and a valid optional Filespec key (ISO 32000-2).
            PdfName("AFRelationship"): PdfName(
                meta.get("relationship") or "Unspecified"
            ),
        }
        description = meta.get("description")
        if description:
            filespec_mapping[PdfName("Desc")] = PdfString(description)
        fs_ref = self._register_at(
            PdfDictionary(filespec_mapping), filespec_slot
        )
        return fs_ref

    def _sync_attachments_to_cos(self) -> None:
        """Write ``self.attachments`` into the catalog name tree before save.

        Each ``name -> bytes`` entry is embedded as an ``/EmbeddedFile`` stream
        wrapped in a ``/Filespec`` dictionary, and the document-level
        ``/Names /EmbeddedFiles`` name tree is rebuilt from the mapping (ISO
        32000-1 name trees and embedded file streams).  Optional per-attachment
        metadata in :attr:`attachment_meta` adds the MIME ``/Subtype``, a
        ``/Desc`` description and ``/Params`` creation/modification dates; the
        payload is Flate-compressed when that makes it smaller.
        """
        if not self._cos_doc:
            return
        catalog = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(catalog, PdfDictionary):
            return
        if not self.attachments:
            # All attachments were removed: drop any existing embedded-files tree
            # so the save reflects the removal instead of keeping a stale copy,
            # and with it the /AF array that pointed at those file specs.
            names_dict = self._resolve(catalog.mapping.get(PdfName("Names")))
            if isinstance(names_dict, PdfDictionary):
                names_dict.mapping.pop(PdfName("EmbeddedFiles"), None)
            catalog.mapping.pop(PdfName("AF"), None)
            return

        # Name trees must be ordered by key, so emit names sorted.
        slots = self._attachment_slots(catalog)
        array_items: list[Any] = []
        associated: list[Any] = []
        for name in sorted(self.attachments):
            filespec_slot, stream_slot = slots.get(name, (None, None))
            data = bytes(self.attachments[name])
            # What the file carried, under whatever the caller has since set:
            # reading the MIME type, description and dates and then writing
            # them back out is the difference between a round trip and quiet
            # data loss.
            meta = {
                **(self.attachment_read_meta.get(name) or {}),
                **(self.attachment_meta.get(name) or {}),
            }

            fs_ref = self._embed_attachment(
                name, data, meta, filespec_slot=filespec_slot, stream_slot=stream_slot
            )
            array_items.append(PdfString(name))
            array_items.append(fs_ref)
            associated.append(fs_ref)

        # An embedded file has to be an *associated* file: PDF/A-3 (ISO 19005-3
        # 6.8) and PDF/A-4 (ISO 19005-4 6.9) require every one of them to be
        # reachable from an /AF array saying which part of the document it
        # belongs to, and veraPDF checks exactly that -- `isAssociatedFile`. The
        # catalog's array is the one that means "the document as a whole", which
        # is what a plain attachment is associated with. Written for every
        # document, like the /AFRelationship and /Subtype above: it is a valid
        # optional catalog key (ISO 32000-2 7.7.2) and nothing else reads it.
        catalog.mapping[PdfName("AF")] = PdfArray(associated)

        embedded = PdfDictionary({PdfName("Names"): PdfArray(array_items)})
        names_dict = self._resolve(catalog.mapping.get(PdfName("Names")))
        if not isinstance(names_dict, PdfDictionary):
            names_dict = PdfDictionary()
            catalog.mapping[PdfName("Names")] = names_dict
        names_dict.mapping[PdfName("EmbeddedFiles")] = embedded

    @property
    def xmp_packet(self) -> XmpPacket:
        """The document's XMP metadata as an :class:`XmpPacket`.

        Lazily parses the catalog ``/Metadata`` stream on first access (an empty
        packet when the document has none).  To persist edits, assign the packet
        back (``pdf.xmp_packet = packet``); in-place edits to the returned packet
        are also detected and written on the next full save.
        """
        self._ensure_not_disposed()
        if not self._xmp_loaded:
            self._xmp_packet = self._load_xmp_packet()
            self._xmp_loaded = True
        return self._xmp_packet  # type: ignore[return-value]

    @xmp_packet.setter
    def xmp_packet(self, value: XmpPacket | None) -> None:
        self._ensure_not_disposed()
        self._xmp_packet = value if value is not None else XmpPacket()
        self._xmp_loaded = True
        self._xmp_dirty = True

    def hidden_oc_property_names(self, page_index: int) -> frozenset[str]:
        """Return the page's ``/Properties`` names that name a hidden layer.

        Content inside ``/OC /name BDC ... EMC`` for one of these names is not
        shown by a viewer, so it is not extracted either.
        """
        if self._cos_doc is None:
            return frozenset()
        from .optional_content import OptionalContent

        try:
            state = OptionalContent(self)
            if not state.present:
                return frozenset()
            page = self._get_page_dict(page_index)
            if page is None:
                return frozenset()
            resources = self._resolve_resources_cos(page)
            if not isinstance(resources, PdfDictionary):
                return frozenset()
            properties = self._resolve(resources.mapping.get(PdfName("Properties")))
            if not isinstance(properties, PdfDictionary):
                return frozenset()
            hidden = {
                key.name.lstrip("/")
                for key, value in properties.mapping.items()
                if not state.is_visible(value)
            }
            return frozenset(hidden)
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return frozenset()

    def _decode_cos_stream(self, stream: Any, source_ref: Any = None) -> bytes:
        """Decode a COS stream (decryption + filters) via a ``CosExtractor``."""
        key = self._cos_decrypt_key or self.encryption_key
        algorithm = (
            self._cos_decrypt_algorithm
            if self._cos_decrypt_key
            else self.encryption_algorithm
        )
        extractor = CosExtractor(
            self._cos_doc,
            self._raw_bytes or b"",
            stream_decrypt_key=key,
            stream_decrypt_algorithm=algorithm,
            limits=self._load_limits,
            budget=self._load_budget,
        )
        return extractor._decode_stream(stream, source_ref)

    def _load_xmp_packet(self) -> XmpPacket:
        """Resolve and parse the catalog ``/Metadata`` XMP stream (best effort)."""
        if self._cos_doc is None:
            return XmpPacket()
        root = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            return XmpPacket()
        meta_ref = root.mapping.get(PdfName("Metadata"))
        meta = self._resolve(meta_ref)
        if not isinstance(meta, PdfStream):
            return XmpPacket()
        try:
            return parse_xmp(self._decode_cos_stream(meta, meta_ref))
        except PdfResourceLimitException:
            raise
        except Exception:
            logger.warning("Could not parse catalog /Metadata XMP", exc_info=True)
            return XmpPacket()

    def _sync_xmp_to_cos(self) -> None:
        """Write the managed XMP packet into the catalog ``/Metadata`` stream.

        Writes when the packet was explicitly set, or when an accessed packet's
        serialized form differs from the stored one (so in-place edits persist
        without reformatting untouched metadata).
        """
        if self._cos_doc is None or not self._xmp_loaded or self._xmp_packet is None:
            return
        root = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            return

        serialized = serialize_xmp(self._xmp_packet)
        existing_ref = root.mapping.get(PdfName("Metadata"))
        if not self._xmp_dirty:
            existing = self._resolve(existing_ref)
            if isinstance(existing, PdfStream):
                try:
                    current = serialize_xmp(
                        parse_xmp(self._decode_cos_stream(existing, existing_ref))
                    )
                    if current == serialized:
                        return
                except PdfResourceLimitException:
                    raise
                except Exception:
                    pass
            elif not self._xmp_packet.fields:
                return

        xmp_stream = PdfStream(
            content=serialized,
            mapping={
                PdfName("Type"): PdfName("Metadata"),
                PdfName("Subtype"): PdfName("XML"),
                PdfName("Length"): PdfNumber(len(serialized)),
            },
        )
        xmp_ref = self._register_replacing(existing_ref, xmp_stream)
        root.mapping[PdfName("Metadata")] = xmp_ref

    def to_bytes(self) -> bytes:
        """Serialize PDF to bytes, preserving structure when possible."""
        self._ensure_not_disposed()

        # Signing goes through the one signing implementation: the document is
        # serialized unsigned around an authored field, then that field is
        # filled by ``sign_field`` on the saved bytes -- which is what a
        # byte-range signature actually covers. Routing it through the writer
        # this engine used to keep beside the COS one forced a structure-losing
        # rewrite of any document that had an object graph, discarding its
        # annotations, outlines and form fields.
        if self.signing_creds:
            return self._to_bytes_signed()

        # One writer. A document assembled in memory rather than loaded has no
        # COS graph yet, so it is given one and serialised the same way as any
        # other: a second writer meant every feature had to be built twice, and
        # the ones only it knew about did nothing through the public API.
        self._ensure_cos()
        if self._cos_doc is not None:
            # Ensure outlines are synced before save
            outline_items = getattr(self, "_outlines_data", None)
            if outline_items:
                self._inject_outlines_to_cos(outline_items)

            # Cache is used during write in some cases, ensure it's valid
            self._ensure_page_cache()

            self._sync_pages_to_cos()
            self._sync_metadata_to_cos()
            self._sync_xmp_to_cos()
            self._sync_attachments_to_cos()
            # Fix any streams that are compressed but missing /Filter
            # This handles annotation appearance streams from loaded PDFs.
            # Run compress_streams with only_fix_missing_filter=True to add /Filter
            # to already-compressed streams without compressing anything.
            self.compress_streams(include_fonts=False, only_fix_missing_filter=True)
            encryption = self._writer_encryption()
            self._sync_file_id_to_cos(replace=encryption is not None)
            if self._redacted or self._sanitized:
                # Include only the live graph, not replaced content, old
                # property dictionaries or source object/xref streams.
                #
                # For sanitizing this is not a tidy-up but the point of it:
                # dropping the reference to an embedded file or a comment
                # leaves the object itself in the document, unreachable but
                # written out all the same -- so the attachment's bytes and
                # the reviewer's note would still be in the file, findable
                # with any COS tool.
                self.garbage_collect()
            writer = PdfCosWriter(
                self._cos_doc,
                pdf_version=self.pdf_version,
                use_object_streams=self._use_object_streams,
                encryption=encryption,
            )
            return writer.write()

        # _ensure_cos above builds one for a document that had none, so this is
        # the shape of a disposed engine rather than a document to write.
        raise AsposePdfException("No COS document to write")

    def _reachable_object_ids(self) -> set:
        """Return the object numbers reachable from the trailer.

        Traversal starts at *every* trailer entry (``/Root``, ``/Info``,
        ``/Encrypt``, ``/ID`` …) so document metadata and encryption
        dictionaries are never mistaken for garbage.
        """
        if self._cos_doc is None:
            return set()

        from .cos import PdfArray, PdfDictionary, PdfIndirectReference

        reachable_ids = set()
        visited_literal_ids = set()
        to_visit = list(self._cos_doc.trailer.mapping.values())

        # Traverse the object graph
        while to_visit:
            current = to_visit.pop()

            if isinstance(current, PdfIndirectReference):
                obj_id = current.object_number
                if obj_id not in reachable_ids:
                    reachable_ids.add(obj_id)
                    obj = self._cos_doc.objects.get(obj_id)
                    if obj:
                        to_visit.append(obj)
                continue

            # For non-indirect containers, we must track their Python id() to avoid
            # infinite loops in case of literal circular references.
            if isinstance(current, (PdfDictionary, PdfArray)):
                lit_id = id(current)
                if lit_id in visited_literal_ids:
                    continue
                visited_literal_ids.add(lit_id)

                if isinstance(current, PdfDictionary):
                    for val in current.mapping.values():
                        if isinstance(
                            val, (PdfIndirectReference, PdfDictionary, PdfArray)
                        ):
                            to_visit.append(val)
                elif isinstance(current, PdfArray):
                    for item in current.items:
                        if isinstance(
                            item, (PdfIndirectReference, PdfDictionary, PdfArray)
                        ):
                            to_visit.append(item)

        return reachable_ids

    def garbage_collect(self) -> int:
        """Remove unreachable COS objects from the document.
        Returns the number of objects removed.
        """
        if self._cos_doc is None:
            return 0

        reachable_ids = self._reachable_object_ids()

        # Removal of unreachable indirect objects
        original_count = len(self._cos_doc.objects)
        unreachable_ids = set(self._cos_doc.objects.keys()) - reachable_ids
        for obj_id in unreachable_ids:
            del self._cos_doc.objects[obj_id]

        removed_count = original_count - len(self._cos_doc.objects)
        if removed_count > 0:
            logger.info(
                f"Garbage collection removed {removed_count} unreachable objects."
            )

        return removed_count

    def _to_bytes_signed(self) -> bytes:
        """Serialize the document and sign it through :func:`sign_field`.

        Whole-document signing and field signing used to be two
        implementations: this one synthesised its own field and patched its own
        byte range inside the legacy writer, which meant a signed save rebuilt
        the file from the in-memory model and threw away whatever the COS
        writer would have preserved. There is one path now -- author the field,
        save normally, then fill it as an incremental revision.
        """
        from .sign_field import sign_field

        cert, key = self.signing_creds
        details = self.signature or {}
        field_name = self._ensure_signature_field(
            details.get("Name") or "Signature1"
        )
        creds, self.signing_creds = self.signing_creds, None
        try:
            unsigned = self.to_bytes()
        finally:
            self.signing_creds = creds
        # The bytes just written may be encrypted; the appended revision has to
        # be encrypted the same way, with the same key and the same exemptions.
        return sign_field(
            unsigned,
            field_name,
            cert,
            key,
            pades=self.pades,
            reason=details.get("Reason") or None,
            location=details.get("Location") or None,
            contact=details.get("ContactInfo") or None,
            signer_name=details.get("Name") or None,
            extra_certs=self.extra_certs,
            tsa=self.timestamp_tsa,
            timestamp_url=self.timestamp_url,
            timestamp_timeout=self.timestamp_timeout,
            certify_permissions=self.certify_permissions,
            limits=getattr(self, "load_limits", None),
            encryption=self._writer_encryption(),
        )

    def _ensure_signature_field(self, name: str) -> str:
        """Return the name of a signature field to fill, authoring one if needed.

        A caller who already authored a field with this name -- with its own
        seed value, lock dictionary and visible widget -- gets that field
        filled rather than a second one appended beside it. Whether the field
        is one that *may* be filled (a ``/FT /Sig`` that is not already signed)
        is not decided here: ``sign_field`` rules on that for every signer, and
        duplicating the rule would only let the two drift apart.
        """
        self._ensure_cos()
        for existing, _field in self._iter_form_fields():
            if existing == name:
                return name
        if not self.pages:
            raise PdfValidationException("A document with no pages cannot be signed")
        self.create_form_field(
            name,
            "signature",
            # An invisible signature: a zero-size widget, which is what a
            # whole-document signature has always been here.
            [{"page_index": 0, "rect": (0.0, 0.0, 0.0, 0.0)}],
        )
        return name

    def write_signature_appearance(
        self,
        field_name: str,
        spec: Any,
        *,
        signer_name: str | None = None,
        reason: str | None = None,
        location: str | None = None,
        contact: str | None = None,
        when: Any = None,
    ) -> None:
        """Draw *spec* into the ``/AP /N`` of every widget of a signature field.

        A signature field is invisible until something is drawn in it: nothing
        in the signature dictionary says what it looks like (12.7.4.5), so the
        appearance is an ordinary annotation appearance stream and this is what
        writes one. It replaces whatever the widget showed -- the empty box an
        unsigned field is authored with -- so a field signed twice would show
        the later signature, which is why signing refuses a signed field.

        The text is :meth:`compose_lines`' four lines unless *spec* carries its
        own, drawn in Helvetica or in the font *spec* names, at a size that
        fits the box when none is given. The caller passes the signature's own
        ``/Reason``, ``/Location``, ``/ContactInfo`` and ``/Name``, so what is
        drawn and what the dictionary says cannot disagree.
        """
        from datetime import datetime

        from . import signature_appearance as layout
        from .content_authoring import normalize_color, prepare_image
        from .text_faces import _EmbeddedFace, _StandardFace

        self._ensure_cos()
        widgets = self._signature_widgets(field_name)
        if not widgets:
            raise PdfValidationException(
                f"Signature field '{field_name}' has no widget to draw an "
                "appearance in."
            )

        if spec.draws_text:
            if spec.text is not None:
                text = [spec.text]
            else:
                moment = when or datetime.now().astimezone()
                text = layout.compose_lines(
                    name=signer_name if spec.show_name else None,
                    date=(
                        moment.strftime(spec.date_format) if spec.show_date else None
                    ),
                    reason=reason if spec.show_reason else None,
                    location=location if spec.show_location else None,
                    contact=contact if spec.show_contact else None,
                    labels=spec.labels,
                )
        else:
            text = []

        face = (
            _EmbeddedFace(self, spec.font)
            if spec.font is not None
            else _StandardFace(self, "Helvetica")
        )
        image = None
        if spec.image is not None:
            data = spec.image
            if isinstance(data, Path):
                data = data.read_bytes()
            image = prepare_image(
                bytes(data), limits=self._load_limits, budget=self._load_budget
            )

        text_op = self._field_color_operator(
            list(normalize_color(spec.text_color)) if spec.text_color is not None
            else [0.0],
            stroke=False,
        )
        background_op = (
            self._field_color_operator(
                list(normalize_color(spec.background)), stroke=False
            )
            if spec.background is not None
            else None
        )
        border_op = (
            self._field_color_operator(
                list(normalize_color(spec.border_color)), stroke=True
            )
            if spec.border_color is not None
            else None
        )

        for widget in widgets:
            self._draw_signature_widget(
                widget, spec, face, text, image, text_op, background_op, border_op
            )

    def _draw_signature_widget(
        self,
        widget: PdfDictionary,
        spec: Any,
        face: Any,
        text: list[str],
        image: Any,
        text_op: str,
        background_op: str | None,
        border_op: str | None,
    ) -> None:
        """Build and attach one widget's appearance, sized to its own rectangle."""
        from . import signature_appearance as layout

        rect = self._get_cos_rect(widget.mapping.get(PdfName("Rect")))
        llx, urx = min(rect[0], rect[2]), max(rect[0], rect[2])
        lly, ury = min(rect[1], rect[3]), max(rect[1], rect[3])
        width, height = urx - llx, ury - lly
        if width <= 0 or height <= 0:
            raise PdfValidationException(
                "A signature appearance needs a widget with an area to draw "
                f"in; this one's rectangle is {width:g} by {height:g}. Give "
                "the field a rectangle, or sign without an appearance."
            )

        if image is not None:
            aspect = (image.width / image.height) if image.height else 1.0
            image_area, text_area = layout.image_box(
                width,
                height,
                position=spec.image_position,
                fraction=spec.image_fraction,
                aspect=aspect,
            )
        else:
            image_area = None
            text_area = (
                layout.PADDING,
                layout.PADDING,
                max(0.0, width - 2.0 * layout.PADDING),
                max(0.0, height - 2.0 * layout.PADDING),
            )

        placement = layout.fit(face, text, text_area, size=spec.font_size)
        if image_area is not None:
            placement = replace(placement, image=image_area)

        resources: dict[PdfName, Any] = {}
        font_resource = "F1"
        if placement.lines:
            resources[PdfName("Font")] = PdfDictionary(
                {PdfName(font_resource): self._appearance_font_value(face)}
            )
        image_resource = None
        if image is not None and image_area and image_area[2] > 0:
            image_resource = "Im1"
            resources[PdfName("XObject")] = PdfDictionary(
                {PdfName(image_resource): self._register_image_xobject(image)}
            )

        content = layout.draw(
            placement,
            width=width,
            height=height,
            face=face,
            font_resource=font_resource,
            text_color_op=text_op,
            background_op=background_op,
            border_op=border_op,
            border_width=spec.border_width,
            image_resource=image_resource,
        )
        widget.mapping[PdfName("AP")] = self._register_annotation_appearance(
            (llx, lly, urx, ury),
            {"N": content},
            PdfDictionary(resources) if resources else None,
        )

    def _appearance_font_value(self, face: Any) -> Any:
        """The font an appearance stream's ``/Resources`` points at for *face*.

        An embedded face is the whole Type0 graph the authoring path builds, so
        the appearance draws the same glyphs a page would. A standard face is a
        plain Type 1 dictionary written inline -- it names a font every reader
        has, and carries no program to share.
        """
        from .std_fonts import StandardFonts
        from .text_faces import _EmbeddedFace

        if isinstance(face, _EmbeddedFace):
            type0_ref, _parts = self._build_type0_font_graph(face.authored)
            return type0_ref
        font = PdfDictionary(
            {
                PdfName("Type"): PdfName("Font"),
                PdfName("Subtype"): PdfName("Type1"),
                PdfName("BaseFont"): PdfName(face.name),
            }
        )
        declared = StandardFonts.declared_encoding(face.name)
        if declared is not None:
            font.mapping[PdfName("Encoding")] = PdfName(declared)
        return font

    def _signature_widgets(self, field_name: str) -> list[PdfDictionary]:
        """Every widget annotation of the signature field called *field_name*.

        A field is either merged with its one widget -- the terminal case, a
        dictionary carrying both ``/FT`` and ``/Rect`` -- or has ``/Kids``
        holding them separately (12.7.4.1). Both shapes are walked, so a field
        shown on several pages gets the appearance on each.
        """
        for name, entry in self._iter_form_fields():
            if name != field_name:
                continue
            if self._resolve(entry.mapping.get(PdfName("FT"))) != PdfName("Sig"):
                raise PdfValidationException(
                    f"Field '{field_name}' is not a signature field."
                )
            return list(self._widget_annotations(entry))
        raise PdfValidationException(f"No field called '{field_name}'.")

    def _widget_annotations(self, field: PdfDictionary):
        """Yield the widget annotations under *field*, merged or in ``/Kids``."""
        kids = self._resolve(field.mapping.get(PdfName("Kids")))
        if isinstance(kids, PdfArray) and kids.items:
            for kid_ref in kids.items:
                kid = self._resolve(kid_ref)
                if isinstance(kid, PdfDictionary):
                    yield from self._widget_annotations(kid)
        elif PdfName("Rect") in field.mapping:
            yield field

    def _iter_form_fields(self):
        """Yield ``(fully qualified name, field dictionary)`` for every AcroForm field."""
        root = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            return
        acroform = self._resolve(root.mapping.get(PdfName("AcroForm")))
        if not isinstance(acroform, PdfDictionary):
            return
        fields = self._resolve(acroform.mapping.get(PdfName("Fields")))
        if not isinstance(fields, PdfArray):
            return
        stack = [(item, "") for item in reversed(fields.items)]
        seen = 0
        while stack:
            ref, prefix = stack.pop()
            seen += 1
            if seen > 4096:  # a malformed field tree must not spin here
                return
            entry = self._resolve(ref)
            if not isinstance(entry, PdfDictionary):
                continue
            title = self._resolve(entry.mapping.get(PdfName("T")))
            partial = (
                decode_pdf_text_string(title) if isinstance(title, PdfString) else ""
            )
            name = f"{prefix}.{partial}" if prefix and partial else (prefix or partial)
            kids = self._resolve(entry.mapping.get(PdfName("Kids")))
            if isinstance(kids, PdfArray) and kids.items:
                for kid in reversed(kids.items):
                    stack.append((kid, name))
            yield name, entry

    def existing_signatures_bind(self) -> bool:
        """Whether the loaded file carries signatures a full rewrite would break.

        ISO 32000-1 12.7.2, table 219: ``/SigFlags`` bit 2, *AppendOnly*, says
        the file "contains signatures that may be invalidated if the file is
        saved (written) in a way that alters its previous contents, as opposed
        to an incremental update". A signed field -- one whose ``/V`` is a
        signature dictionary, which carries a ``/ByteRange`` -- says the same
        for a producer that did not set the flag.
        """
        if self._raw_bytes is None or self._cos_doc is None:
            return False
        root = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            return False
        acro = self._resolve(root.mapping.get(PdfName("AcroForm")))
        if not isinstance(acro, PdfDictionary):
            return False
        flags = self._resolve(acro.mapping.get(PdfName("SigFlags")))
        if isinstance(flags, PdfNumber) and int(flags.value) & 2:
            return True
        pending = list(self._resolve_list(acro.mapping.get(PdfName("Fields"))))
        visited = 0
        while pending and visited < _SIGNED_FIELD_SCAN_LIMIT:
            node = self._resolve(pending.pop())
            visited += 1
            if not isinstance(node, PdfDictionary):
                continue
            value = self._resolve(node.mapping.get(PdfName("V")))
            if isinstance(value, PdfDictionary) and PdfName("ByteRange") in value.mapping:
                return True
            pending.extend(self._resolve_list(node.mapping.get(PdfName("Kids"))))
        return False

    def can_append(self) -> bool:
        """Whether :meth:`to_bytes_incremental` can write this document.

        The same refusals it makes, asked without attempting the write:
        a document waiting to be signed, and a change of protection -- adding
        it, re-keying it, or taking it off -- which the preserved prefix cannot
        follow. Redacted documents require a full rewrite. A document with
        nothing to append to is not appendable either.
        """
        if (
            self._redacted
            or self._sanitized
            or self._raw_bytes is None
            or self._cos_doc is None
            or self.signing_creds
        ):
            return False
        if self.encrypted:
            return False
        return not (self._original_encrypted and not self._loaded_protection_active())

    def _resolve_list(self, value: Any) -> list:
        resolved = self._resolve(value)
        return list(resolved.items) if isinstance(resolved, PdfArray) else []

    def to_bytes_incremental(self) -> bytes:
        """Serialize the document as a byte-preserving incremental update.

        The original file bytes are emitted verbatim, followed by an appended
        revision holding only the objects added or modified since load, a
        cross-reference section for them, and a trailer chained to the previous
        ``startxref`` through ``/Prev``. Because the original bytes are
        preserved exactly, an existing digital signature stays valid: its signed
        ByteRange falls entirely within the untouched prefix.

        Change detection re-parses the pristine original and compares each
        materialized object's canonical serialization. Dictionary keys are
        emitted in sorted order, so the comparison is insensitive to key order
        and unchanged objects are never re-emitted.

        An encrypted document keeps its protection: the appended objects are
        enciphered with the file's own key, and ``/Encrypt`` is carried into the
        new trailer. What cannot be done incrementally is *changing* the
        protection -- adding it, removing it, or changing the password re-keys
        every object, and the objects in the preserved prefix cannot follow. Nor
        can a document waiting to be signed take this path: signing produces its
        own revision.

        Falls back to a full :meth:`to_bytes` when there is no base revision to
        append to (a document built from scratch).
        """
        self._ensure_not_disposed()
        if self._redacted:
            raise PdfSecurityException(
                "Incremental save is forbidden after text redaction: it would "
                "retain the removed text in the original revision. Use a full save."
            )
        if self._sanitized:
            raise PdfSecurityException(
                "Incremental save is forbidden after sanitizing: the revision "
                "it would append to still holds everything that was removed. "
                "Use a full save."
            )
        raw = self._raw_bytes
        if raw is None:
            # No base revision exists; a full serialization is the only
            # meaningful result.
            return self.to_bytes()
        if self.signing_creds:
            raise PdfSecurityException(
                "Incremental save is not supported for to-be-signed documents; "
                "use sign() for signing."
            )
        if self._cos_doc is None:
            # Minimal/parse-only document with no object graph to diff against.
            return bytes(raw)
        if getattr(self._cos_doc, "offset_shift", 0):
            # The file's offsets are all short by whatever was put in front of
            # it, and an appended revision would have to be written short by as
            # much to chain to them. Whatever signature it had was already
            # broken by the prefix, so nothing is lost by writing it whole -- a
            # file whose offsets are right again.
            return self.to_bytes()

        if self.encrypted and (
            (self.O is not None and self.U is not None) or self._recipient_envelopes
        ):
            # Streaming loads retain the encrypted flag without authoring new
            # protection; the existing dictionary and key remain reusable.
            # encrypt() or change_passwords() derives a fresh file key, so every
            # object in the prefix is enciphered under a key the new /Encrypt no
            # longer describes. Checked before the handler is built, because
            # building one writes a new /Encrypt into the graph -- a call that
            # is about to fail should not leave that behind.
            raise PdfSecurityException(
                "Incremental save cannot change a document's encryption; use "
                "save() for a full rewrite."
            )
        encryption = self._writer_encryption()
        if bool(self._original_encrypted) != (encryption is not None):
            raise PdfSecurityException(
                "Incremental save cannot add or remove encryption: the "
                "preserved prefix stays as it was written; use save() for a "
                "full rewrite."
            )

        raw = bytes(raw)

        # Push in-memory edits (new pages, outlines, metadata, XMP, attachments)
        # into the COS object graph so the diff below observes them. These are
        # the same syncs the full writer performs, minus /ID regeneration: the
        # file identifier must be preserved across an incremental revision.
        outline_items = getattr(self, "_outlines_data", None)
        if outline_items:
            self._inject_outlines_to_cos(outline_items)
        self._ensure_page_cache()
        self._sync_pages_to_cos()
        self._sync_metadata_to_cos()
        self._sync_xmp_to_cos()
        self._sync_attachments_to_cos()

        from .cos import PdfDictionary, PdfName, PdfNumber
        from .pdf_parser_cos import PdfCosParser

        pristine = PdfCosParser(
            raw, limits=self._load_limits, budget=self._load_budget
        ).parse()
        if encryption is not None:
            # The graph in memory was decrypted at load; the fresh parse has
            # not been, so the two are only comparable once both hold plain
            # values. Comparing ciphertext would also never match: AES picks a
            # new IV every time it enciphers.
            attach_document_decryption(
                pristine,
                encryption.key,
                encryption.algorithm,
                skip=encryption.exempt,
                encrypt_metadata=encryption.encrypt_metadata,
            )
        pristine_writer = PdfCosWriter(pristine)
        # One writer compares (plain, so unchanged objects match), one emits
        # (enciphered, so what is appended matches the rest of the file).
        writer = PdfCosWriter(self._cos_doc)
        emitter = PdfCosWriter(self._cos_doc, encryption=encryption)

        incr = IncrementalUpdate(
            raw, limits=self._load_limits, budget=self._load_budget
        )
        for obj_num in sorted(self._cos_doc.objects):
            obj = self._cos_doc.objects.get(obj_num)
            if obj is None:
                continue
            current = writer.serialize_object(obj)
            pristine_obj = pristine.objects.get(obj_num)
            if (
                pristine_obj is not None
                and pristine_writer.serialize_object(pristine_obj) == current
            ):
                continue  # unchanged; leave it in the preserved prefix
            incr.add_object(obj_num, emitter.indirect_object_bytes(obj_num, obj))

        if not incr.modified_objects:
            return raw  # nothing changed; the original bytes are the whole file

        objects_bytes = b"".join(
            incr.modified_objects[n] for n in sorted(incr.modified_objects)
        )
        append_origin = len(raw)
        xref_bytes = incr.build_incremental_xref(append_origin)
        xref_offset = append_origin + len(objects_bytes)
        prev_startxref = incr.find_startxref()

        highest = max(
            max(self._cos_doc.objects, default=0),
            max(self._cos_doc.generations, default=0),
            max((num for num, _, _ in incr.xref_entries), default=0),
        )

        # Build a classic trailer from the *current* trailer so newly referenced
        # /Root, /Info, or /AcroForm survive, but drop cross-reference-stream and
        # stale chaining keys that must not appear in a classic trailer.
        trailer = PdfDictionary(dict(self._cos_doc.trailer.mapping))
        # /Encrypt stays: the appended objects are enciphered, and a trailer
        # that omitted it would tell the reader they are not.
        for drop in (
            "Type", "Index", "W", "Length", "Filter", "DecodeParms",
            "XRefStm", "Prev", "Size",
        ):
            trailer.mapping.pop(PdfName(drop), None)
        if encryption is None:
            trailer.mapping.pop(PdfName("Encrypt"), None)
        if incr.previous_is_stream:
            # The revision being chained to ends in a cross-reference stream,
            # so this one must too: a classic trailer's /Prev may only name a
            # classic table (7.5.8.4).
            stream_number = highest + 1
            offsets: dict[int, int] = {}
            cursor = append_origin
            for number in sorted(incr.modified_objects):
                offsets[number] = cursor
                cursor += len(incr.modified_objects[number])
            keys = "".join(
                f" /{name.name.lstrip('/')} "
                + writer.serialize_object(value)
                for name, value in trailer.mapping.items()
            )
            return raw + objects_bytes + incr.build_incremental_xref_stream(
                offsets,
                stream_number,
                cursor,
                stream_number + 1,
                prev_startxref,
                extra=keys,
            )

        trailer.mapping[PdfName("Size")] = PdfNumber(highest + 1)
        trailer.mapping[PdfName("Prev")] = PdfNumber(prev_startxref)
        trailer_bytes = (
            b"trailer\n"
            + writer.serialize_object(trailer).encode("latin-1")
            + b"\nstartxref\n"
            + str(xref_offset).encode("ascii")
            + b"\n%%EOF\n"
        )
        return raw + objects_bytes + xref_bytes + trailer_bytes

    def _hydrate_image_info(self) -> None:
        """Populate image metadata and placement maps for lazy-loaded documents.

        This performs a full page tree traversal to discover images and their
        placements on pages, using the underlying COS document and raw bytes.
        """
        if not self._lazy or not self._cos_doc or not self._raw_bytes:
            return

        logger.info("Hydrating image information for lazy-loaded PDF.")
        extractor = CosExtractor(
            self._cos_doc,
            self._raw_bytes,
            stream_decrypt_key=self.encryption_key,
            stream_decrypt_algorithm=self.encryption_algorithm,
            limits=self._load_limits,
            budget=self._load_budget,
        )
        # Traverse page tree to find all resources; this populates caches in extractor
        # It also populates _page_obj_ids and _content_obj_ids
        _ = extractor.extract_pages()

        # Update high-level fields
        self.images = extractor.extract_images()
        self._page_image_map = extractor.extract_images_per_page()
        self._image_sizes = extractor.extract_image_sizes()
        self._image_meta = extractor.extract_image_meta()
        self._image_matrix_map, self._image_rect_map = (
            extractor.extract_image_placements()
        )

        # Also pull in fonts and extgstates while we've done the traversal
        self.fonts = extractor.extract_fonts()
        self.extgstates = extractor.extract_extgstates()

        # Update ID lists if they were missing or incomplete
        if not self._page_obj_ids:
            self._page_obj_ids = list(extractor._page_obj_ids)
        if not self._content_obj_ids:
            self._content_obj_ids = list(extractor._content_obj_ids)

        logger.info(
            f"Image hydration complete. Found {len(self.images)} images "
            f"across {len(self._page_image_map)} pages."
        )

    def dispose(self) -> None:
        """Release resources, including memory-mapped backing storage.

        Call this (or use the instance as a context manager) after loading via
        :meth:`from_file` / :meth:`from_file_lazy` when ``_raw_bytes`` is an
        ``mmap`` object, so the mapping and its file handle are not leaked.
        """
        if self._disposed:
            return
        if isinstance(self._raw_bytes, mmap.mmap):
            self._raw_bytes.close()
        self._raw_bytes = None
        self.pages.clear()
        self.page_contents.clear()
        self.images.clear()
        self.metadata.clear()
        self._authored_font_cache.clear()
        self._disposed = True
        logger.info("Document resources released.")

    def free_memory(self) -> None:
        """Free memory by clearing caches."""
        self._extracted_text = None
        self._image_names = None

    def close(self) -> None:
        """Close the document, releasing resources."""
        self.dispose()

    def get_next_attachment(self) -> tuple[str, bytes]:
        """Return the next attachment name and its data, advancing the cursor.

        The attachment iterator is lazily initialized on first call. If no more
        attachments are available a ``StopIteration`` is raised.
        """
        # Initialise iterator if it hasn't been prepared yet
        if self._attachment_names is None:
            self._attachment_names = list(self.attachments.keys())
            self._attachment_cursor = 0
        if self._attachment_cursor >= len(self._attachment_names):
            raise StopIteration("No more attachments")
        name = self._attachment_names[self._attachment_cursor]
        data = self.attachments[name]
        self._attachment_cursor += 1
        return name, data

    # ---------------------------------------------------------------------------
    # Encryption
    # ---------------------------------------------------------------------------
    def encrypt(
        self,
        user_password: str | None,
        owner_password: str | None = "",
        permissions: int = -4,
        algorithm: str = "AES-256",
    ) -> None:
        """Enable encryption for the document.

        Pass ``None`` or an empty string for ``user_password`` to create an
        owner-password-only document.

        *algorithm* is ``"AES-256"`` (the default), ``"AES-128"``, ``"RC4"``
        (128-bit), or ``"RC4-40"`` (40-bit). An unrecognised name raises instead
        of silently falling back to a weaker cipher.
        """
        self._ensure_not_disposed()
        algorithm = normalize_encryption_algorithm(algorithm)
        logger.info(f"Encrypting document with algorithm {algorithm}")
        self.P = permissions
        self._encryption_algorithm = algorithm
        self.password = user_password or ""
        self.encrypted = True
        self.encryption_algorithm = algorithm

        # owner_password defaults to "" in signature; treat empty string as None for fallback
        if not owner_password:
            owner_password = user_password or ""
        self._owner_password = owner_password

        # The file key is derived from the first element of the trailer /ID
        # (Algorithm 3.2 step (f)), so derivation and the /ID actually written
        # must be the same bytes -- otherwise every conforming reader computes
        # a different key and rejects the correct password.
        existing_id = self.file_id if isinstance(self.file_id, list) else None
        first_id = (
            existing_id[0]
            if existing_id and isinstance(existing_id[0], bytes) and existing_id[0]
            else None
        )
        if first_id is not None:
            self._file_id = first_id
        elif getattr(self, "_file_id", None) is None:
            self._file_id = EncryptionUtils.generate_file_id()
        second_id = (
            existing_id[1]
            if existing_id and len(existing_id) > 1 and isinstance(existing_id[1], bytes)
            else EncryptionUtils.generate_file_id()
        )
        self.file_id = [self._file_id, second_id]

        # Determine key length and revision based on algorithm
        if algorithm == "AES-256":
            # V5/R6 - 256-bit AES
            key_length = 32
            revision = 6

            # AES-256 R6 uses a very different key derivation (Algorithm 2.A)
            u_val, o_val, ue_val, oe_val, file_key = (
                EncryptionUtils.compute_user_owner_keys_v6(
                    user_password=user_password, owner_password=owner_password
                )
            )
            self.U = u_val
            self.O = o_val
            self.UE = ue_val
            self.OE = oe_val
            self.encryption_key = file_key

            # Encrypt permissions
            self.Perms = EncryptionUtils.encrypt_perms_v6(self.encryption_key, self.P)
        else:
            if algorithm == "AES-128":
                # V4/R4 - 128-bit AES
                key_length = 16
                revision = 4
            elif algorithm == "RC4-40":
                # V1/R2 - 40-bit RC4 (legacy)
                key_length = 5  # 40-bit RC4
                revision = 2
            else:
                # V2/R3 - 128-bit RC4 (legacy)
                key_length = 16  # 128-bit RC4
                revision = 3

            # Compute O value per Algorithm 3.3
            self.O = EncryptionUtils.compute_owner_key_v4(
                user_password=user_password,
                owner_password=owner_password,
                key_length=key_length,
                revision=revision,
            )

            # Compute U value and encryption key per Algorithm 3.4/3.5
            self.U, self.encryption_key = EncryptionUtils.compute_user_key_v4(
                password=user_password,
                o_value=self.O,
                p_value=self.P,
                file_id=self._file_id,
                key_length=key_length,
                revision=revision,
            )

        # Store revision for reference during writing
        self._encryption_revision = revision
        self._encryption_key_length = key_length

    def _sync_file_id_to_cos(self, *, replace: bool) -> None:
        """Ensure the trailer carries a ``/ID``, generating one if it has none.

        With *replace* the document's own ``file_id`` overwrites whatever is
        there. That is what an encrypted save needs: every revision below 5
        derives the file key from ``/ID[0]`` (ISO 32000-1 Algorithm 2, step
        (f)), so the bytes ``encrypt()`` derived from and the bytes the trailer
        carries must be the same. When they are not, every conforming reader
        computes a different key and rejects the correct password -- this
        library included, on the very next load.
        """
        id_key = PdfName("ID")
        present = id_key in self._cos_doc.trailer.mapping
        if present and not (replace and self.file_id):
            return
        if not self.file_id:
            self.file_id = [
                EncryptionUtils.generate_file_id(),
                EncryptionUtils.generate_file_id(),
            ]
        first = self.file_id[0]
        second = self.file_id[1] if len(self.file_id) > 1 else first
        self._cos_doc.trailer.mapping[id_key] = PdfArray(
            [PdfString(first), PdfString(second)]
        )

    def _writer_encryption(self) -> Any:
        """The handler the COS writer applies, or ``None`` to write in clear.

        Two different situations arrive here. A caller who has just invoked
        ``encrypt()`` wants a *new* ``/Encrypt`` dictionary, written from the
        values that call computed. A document that was merely *opened* with a
        password wants the dictionary it already carries: its ``/O`` and ``/U``
        bind the file key, so rewriting them would silently change the
        password. The second case is the common one -- opening a document
        unlocks its graph, and saving has to put the lock back.
        """
        if self._cos_doc is None:
            return None
        from .pdf_writer_cos import WriterEncryption

        trailer = self._cos_doc.trailer.mapping
        enc_key = PdfName("Encrypt")

        # Streaming loads can retain the encrypted flag, but only protection
        # authored in this session has new password values or CMS envelopes.
        # Rebuilding a loaded dictionary with empty U/O would change its key.
        if (
            self.encrypted
            and self.encryption_key
            and ((self.O is not None and self.U is not None) or self._recipient_envelopes)
        ):
            dictionary = self._encryption_dictionary()
            existing = trailer.get(enc_key)
            if (
                isinstance(existing, PdfIndirectReference)
                and existing.object_number in self._cos_doc.objects
            ):
                # Reuse the slot so nothing that points at it goes stale.
                self._cos_doc.objects[existing.object_number] = dictionary
                reference = existing
            else:
                reference = self._cos_doc.register_object(dictionary)
            trailer[enc_key] = reference
            key = self.encryption_key
            algorithm = self.encryption_algorithm
            exempt = {reference.object_number}
            metadata = True
        else:
            reference = trailer.get(enc_key)
            if reference is None or not self._cos_decrypt_key:
                return None
            key = self._cos_decrypt_key
            algorithm = self._cos_decrypt_algorithm
            exempt = (
                {reference.object_number}
                if isinstance(reference, PdfIndirectReference)
                else set()
            )
            metadata = encrypt_metadata_flag(self._resolve(reference), self._resolve)

        if normalize_encryption_algorithm(algorithm) == IDENTITY_ALGORITHM:
            # /StmF and /StrF both name Identity: the document is "encrypted"
            # only in that it carries permissions.
            return None
        return WriterEncryption(
            key, algorithm, frozenset(exempt), encrypt_metadata=metadata
        )

    def _encryption_dictionary(self) -> PdfDictionary:
        """Build the ``/Encrypt`` dictionary for the values just computed.

        The declared revision has to match the derivation actually used:
        RC4 with a 128-bit key is ``/V 2 /R 3``, AES-128 is ``/V 4 /R 4`` with
        an ``AESV2`` crypt filter, and AES-256 is ``/V 5 /R 6`` with ``AESV3``,
        ``/UE``, ``/OE`` and the encrypted ``/Perms`` that revision 6 readers
        validate. Writing a revision whose key derivation differs from the one
        used here would leave the file readable only by this library.

        Both writers serialise this one dictionary. Keeping a second, textual
        copy for the legacy writer is how the two drift apart, and a drifted
        ``/Encrypt`` is a file nobody can open.
        """
        if self._recipient_envelopes:
            return self._public_key_encryption_dictionary()
        algorithm = normalize_encryption_algorithm(self.encryption_algorithm)
        entries: dict[PdfName, Any] = {
            PdfName("Filter"): PdfName("Standard"),
            PdfName("O"): PdfString(self.O or b""),
            PdfName("U"): PdfString(self.U or b""),
            PdfName("P"): PdfNumber(self.P),
        }
        if algorithm == "RC4-40":
            # V1/R2 - 40-bit RC4 (legacy)
            key_bits = 8 * len(self.encryption_key or b"\x00" * 5)
            entries[PdfName("V")] = PdfNumber(1)
            entries[PdfName("R")] = PdfNumber(2)
            entries[PdfName("Length")] = PdfNumber(key_bits)
            return PdfDictionary(entries)
        if algorithm == "RC4":
            # V2/R3 - 128-bit RC4 (legacy)
            key_bits = 8 * len(self.encryption_key or b"\x00" * 16)
            entries[PdfName("V")] = PdfNumber(2)
            entries[PdfName("R")] = PdfNumber(3)
            entries[PdfName("Length")] = PdfNumber(key_bits)
            return PdfDictionary(entries)

        if algorithm == "AES-128":
            version, revision, bits, cfm, cf_length = 4, 4, 128, "AESV2", 16
        else:  # AES-256
            version, revision, bits, cfm, cf_length = 5, 6, 256, "AESV3", 32
            ue_val = getattr(self, "UE", None)
            oe_val = getattr(self, "OE", None)
            perms = getattr(self, "Perms", None)
            if ue_val and oe_val:
                entries[PdfName("UE")] = PdfString(ue_val)
                entries[PdfName("OE")] = PdfString(oe_val)
            if perms:
                entries[PdfName("Perms")] = PdfString(perms)
        entries[PdfName("V")] = PdfNumber(version)
        entries[PdfName("R")] = PdfNumber(revision)
        entries[PdfName("Length")] = PdfNumber(bits)
        entries[PdfName("CF")] = PdfDictionary(
            {
                PdfName("StdCF"): PdfDictionary(
                    {
                        PdfName("Type"): PdfName("CryptFilter"),
                        PdfName("CFM"): PdfName(cfm),
                        PdfName("AuthEvent"): PdfName("DocOpen"),
                        PdfName("Length"): PdfNumber(cf_length),
                    }
                )
            }
        )
        entries[PdfName("StmF")] = PdfName("StdCF")
        entries[PdfName("StrF")] = PdfName("StdCF")
        entries[PdfName("EncryptMetadata")] = PdfBoolean(True)
        return PdfDictionary(entries)

    def _public_key_encryption_dictionary(self) -> PdfDictionary:
        """Build the public-key (``/Adobe.PubSec``) security dictionary.

        There is no ``/O``, ``/U`` or ``/P`` here: the seed and each
        recipient's permissions live inside the CMS envelopes, and the file key
        is a hash over the seed and every envelope. The envelope bytes must
        therefore survive exactly -- a single re-encoded byte changes the hash
        and locks every reader out, this library included.

        ``/V 4`` and ``/V 5`` carry ``/Recipients`` inside the crypt filter
        rather than at the dictionary level (ISO 32000-2, 7.6.5.2), which is
        why the entry sits under ``/CF``.
        """
        algorithm = normalize_encryption_algorithm(self.encryption_algorithm)
        envelopes = self._recipient_envelopes or []
        if algorithm == "AES-256":
            version, revision, bits, cfm, cf_length = 5, 6, 256, "AESV3", 32
        elif algorithm == "AES-128":
            version, revision, bits, cfm, cf_length = 4, 4, 128, "AESV2", 16
        else:  # RC4-128 through a crypt filter
            version, revision, bits, cfm, cf_length = 4, 4, 128, "V2", 16
        crypt_filter = PdfDictionary(
            {
                PdfName("Type"): PdfName("CryptFilter"),
                PdfName("CFM"): PdfName(cfm),
                PdfName("AuthEvent"): PdfName("DocOpen"),
                PdfName("Length"): PdfNumber(cf_length),
                PdfName("Recipients"): PdfArray(
                    [PdfString(blob) for blob in envelopes]
                ),
                PdfName("EncryptMetadata"): PdfBoolean(True),
            }
        )
        return PdfDictionary(
            {
                PdfName("Filter"): PdfName(PUBSEC_FILTER),
                PdfName("SubFilter"): PdfName(subfilter_for(algorithm)),
                PdfName("V"): PdfNumber(version),
                PdfName("R"): PdfNumber(revision),
                PdfName("Length"): PdfNumber(bits),
                PdfName("CF"): PdfDictionary(
                    {PdfName("DefaultCryptFilter"): crypt_filter}
                ),
                PdfName("StmF"): PdfName("DefaultCryptFilter"),
                PdfName("StrF"): PdfName("DefaultCryptFilter"),
            }
        )

    def encrypt_for_recipients(
        self,
        recipients: list[tuple[Any, int]],
        *,
        algorithm: str = "AES-256",
        ignore_key_usage: bool = False,
    ) -> None:
        """Encrypt for certificate *recipients* with the public-key handler.

        Each entry pairs an ``x509.Certificate`` with the ``/P`` flags that
        recipient gets. Unlike the standard handler there is no password and no
        owner/user split: possession of a listed private key is what opens the
        document, and each recipient's permissions travel inside its own
        envelope.

        The file key is a hash of the shared seed and *all* recipient
        envelopes, so the envelopes written to ``/Recipients`` must be the exact
        bytes hashed here -- they are kept and written verbatim.
        """
        self._ensure_not_disposed()
        from .pubsec import build_envelopes, compute_file_key, normalize_permissions

        algorithm = normalize_encryption_algorithm(algorithm)
        if not recipients:
            raise PdfSecurityException(
                "Public-key encryption needs at least one recipient certificate"
            )
        logger.info(
            f"Encrypting document for {len(recipients)} recipient(s) "
            f"with algorithm {algorithm}"
        )
        seed, envelopes = build_envelopes(
            recipients, algorithm=algorithm, ignore_key_usage=ignore_key_usage
        )
        key_length = {"AES-256": 32, "AES-128": 16}.get(algorithm, 16)
        self.encryption_key = compute_file_key(
            seed,
            envelopes,
            key_length=key_length,
            sha256=algorithm == "AES-256",
            encrypt_metadata=True,
        )
        self._recipients = [
            (certificate, normalize_permissions(permissions))
            for certificate, permissions in recipients
        ]
        self._recipient_envelopes = envelopes
        self.encrypted = True
        self.password = ""
        self.encryption_algorithm = algorithm
        self._encryption_algorithm = algorithm
        self._encryption_key_length = key_length
        self._encryption_revision = 6 if algorithm == "AES-256" else 4
        # A public-key document states no document-wide /P; report the first
        # recipient's flags so `permissions` still answers something truthful.
        self.P = self._recipients[0][1]

    def check_pdfa_compliance(self, level: str = "1b") -> list[str]:
        """Return the list of PDF/A compliance **errors** (heuristic).

        Thin wrapper over :meth:`check_pdfa_compliance_detailed` that discards
        the warnings, preserving the historical errors-only return type used by
        :meth:`convert_to_pdfa` and existing callers.

        Args:
            level: PDF/A level to check against (e.g., '1b', '2b', '3b')

        Returns:
            List of non-compliance errors found.
        """
        return self.check_pdfa_compliance_detailed(level)[0]

    def check_pdfa_compliance_detailed(
        self, level: str = "1b", *, _depth: int = 0
    ) -> tuple[list[str], list[str]]:
        """Check the document against PDF/A standards (heuristic).

        Rule-of-thumb structural checks only — suitable for signals, not
        certification. See :class:`~aspose_pdf.pdfa.PdfAValidationResult`
        ``is_heuristic``. Covers encryption, metadata/XMP, fonts, output
        intents and device colour, plus the extended catalog/page/annotation/
        action/transparency rules in :mod:`aspose_pdf.engine.conformance`.

        Args:
            level: PDF/A level to check against (e.g., '1b', '2b', '3b')

        Returns:
            Tuple of ``(errors, warnings)``. Errors break conformance;
            warnings are advisory (e.g. missing annotation appearances).

        ``_depth`` is internal: PDF/A-4 requires an attached PDF to conform to
        PDF/A itself, so a validation can descend into one, and the counter is
        what stops it descending for ever.
        """
        self._ensure_not_disposed()
        logger.info("Beginning PDF/A compliance check.")
        problems = []

        # 1. Prohibited: Encryption
        if self.encrypted:
            problems.append("Encryption is prohibited by PDF/A.")

        # 2. Required: Metadata - only validate when the document has been loaded
        # from a file or bytes (i.e., has a live COS structure).  A brand-new
        # in-memory SimplePdf() that hasn't been persisted yet is intentionally
        # skipped here.
        # Part 4 is the exception: ISO 19005-4 6.1.3 *forbids* the information
        # dictionary unless the catalog carries a /PieceInfo, and allows nothing
        # but /ModDate in it where it is allowed -- so a title there would be the
        # violation rather than the requirement. The XMP ``dc:title`` is where a
        # part-4 document names itself, and the conversion still writes one.
        level_short = _normalize_pdfa_level_short(level)
        if self._cos_doc is not None and not level_short.startswith("4"):
            if not self.metadata.get("Title"):
                problems.append("PDF/A requires a Title in metadata.")
        if level_short.startswith("4"):
            problems.extend(self._pdfa4_info_problems())

        # 3. Prohibited: JavaScript and Actions
        if self._cos_doc:
            try:
                root = self._resolve(self._cos_doc.trailer.get(PdfName("Root")))
                if isinstance(root, PdfDictionary):
                    if PdfName("Names") in root:
                        names = self._resolve(root[PdfName("Names")])
                        if (
                            isinstance(names, PdfDictionary)
                            and PdfName("JavaScript") in names
                        ):
                            problems.append("PDF/A prohibits JavaScript.")
                    if PdfName("OpenAction") in root:
                        problems.append("PDF/A prohibits OpenAction.")
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                pass

        # 4. Embedded files, permitted only from PDF/A-3 on. The comparison
        # here used to be against the literal "3", which no real level string
        # ever equals -- so PDF/A-3, the part that exists to carry
        # attachments, rejected them too.
        level_norm = _normalize_pdfa_level_short(level)
        if self.attachments and level_norm[:1] not in ("3", "4"):
            problems.append(
                "PDF/A-1 and PDF/A-2 prohibit embedded files."
            )

        # 5. Required: Font embedding, ToUnicode (level A), symbolic-font mapping
        #
        # Every font *used for rendering* has to be embedded, which is more than
        # the fonts a page's own /Resources names: this walked pages only, and so
        # passed a document whose form fields are drawn with the unembedded
        # /Helv in the AcroForm's /DR -- which veraPDF fails. See
        # :meth:`_rendering_font_dictionaries`.
        if self._cos_doc:
            for font, where in self._rendering_font_dictionaries():
                subtype = self._get_name(font.mapping.get(PdfName("Subtype")))
                if subtype == "Type3":
                    continue  # Type 3 fonts are self-contained

                base_font = font.mapping.get(PdfName("BaseFont"))
                base_name = self._get_name(base_font)
                standard_subset = _is_standard14_base_font_name(base_name)
                carrier, kind = self._font_program_carrier(font)
                if carrier is None:
                    problems.append(
                        f"Composite font {base_font} in {where} names no "
                        "descendant font."
                    )
                    continue
                descriptor = self._resolve(
                    carrier.mapping.get(PdfName("FontDescriptor"))
                )
                if not isinstance(descriptor, PdfDictionary):
                    problems.append(
                        f"Font {base_font} in {where} missing FontDescriptor."
                    )
                    continue
                allowed = _FONT_PROGRAM_KEYS.get(kind or "", _ANY_FONT_PROGRAM_KEY)
                embedded = any(PdfName(k) in descriptor.mapping for k in allowed)
                if not embedded:
                    present = [
                        k
                        for k in ("FontFile", "FontFile2", "FontFile3")
                        if PdfName(k) in descriptor.mapping
                    ]
                    if present:
                        problems.append(
                            f"Font {base_font} in {where} is /{kind} but carries"
                            f" its program as /{present[0]}, which is not a"
                            f" program a /{kind} font can have."
                        )
                    else:
                        problems.append(f"Font {base_font} in {where} is not embedded.")

                flags_val = descriptor.mapping.get(PdfName("Flags"))
                flags_n = int(flags_val.value) if isinstance(flags_val, PdfNumber) else 0
                has_tounicode = PdfName("ToUnicode") in font.mapping
                has_encoding = font.mapping.get(PdfName("Encoding")) is not None
                # Symbolic font: valid PDF/A text mapping needs Encoding or ToUnicode
                if (flags_n & 4) != 0 and not (has_tounicode or has_encoding):
                    problems.append(
                        f"Symbolic font {base_font} in {where} "
                        "requires an Encoding or ToUnicode map."
                    )
                # Level A: non-standard fonts must be searchable (ToUnicode)
                if level_norm.endswith("a") and not standard_subset and not has_tounicode:
                    problems.append(
                        f"Font {base_font} in {where} missing required"
                        " ToUnicode map for PDF/A level A."
                    )

        # 6. OutputIntents + device color spaces (content-level)
        #
        # ISO 19005-1 6.2.3.3: a device colour space is permitted only when the
        # output intent's destination profile uses that same space. An sRGB
        # intent therefore does not license DeviceCMYK content. DeviceGray is
        # satisfied by any output intent.
        if self._cos_doc:
            rgb_flag: list[bool] = [False]
            cmyk_flag: list[bool] = [False]
            gray_flag: list[bool] = [False]
            for i in range(len(self.pages)):
                page_resources = self._get_page_resources(i)
                if page_resources:
                    _scan_resources_for_device_colors(
                        page_resources, rgb_flag, cmyk_flag, gray_flag
                    )
                # Through ``get_page_content``: ``page_contents`` is empty while
                # a document is lazy, and reading it here skipped the scan on
                # every page of a streamed document -- which then passed with
                # CMYK content under an RGB OutputIntent that the same file,
                # opened eagerly, fails.
                _scan_content_for_device_colors(
                    self.get_page_content(i), rgb_flag, cmyk_flag, gray_flag
                )
            has_rgb = rgb_flag[0]
            has_cmyk = cmyk_flag[0]
            has_gray = gray_flag[0]

            root = self._resolve(self._cos_doc.trailer.get(PdfName("Root")))
            if isinstance(root, PdfDictionary):
                oi_ref = root.get(PdfName("OutputIntents"))
                oi = self._resolve(oi_ref)
                intent_spaces: set[str] = set()
                if isinstance(oi, PdfArray):
                    for ir in oi.items:
                        intent = self._resolve(ir)
                        if not isinstance(intent, PdfDictionary):
                            continue
                        prof = self._resolve(intent.get(PdfName("DestOutputProfile")))
                        if not isinstance(prof, PdfStream):
                            continue
                        try:
                            data = self._decode_cos_stream(prof, None)
                        except PdfResourceLimitException:
                            raise
                        except PDF_OPERATION_ERRORS:
                            continue
                        space = _icc_profile_color_space(data)
                        if space is not None:
                            intent_spaces.add(space)
                if not isinstance(oi, PdfArray) or len(oi.items) == 0:
                    problems.append(
                        "PDF/A: Catalog /OutputIntents with a valid ICC "
                        "profile is required."
                    )
                elif not intent_spaces:
                    if has_rgb or has_cmyk or has_gray:
                        problems.append(
                            "PDF/A: OutputIntents must include DestOutputProfile "
                            "pointing to a valid ICC profile stream when "
                            "device color spaces are used."
                        )
                else:
                    for used, space in ((has_rgb, "RGB"), (has_cmyk, "CMYK")):
                        if used and space not in intent_spaces:
                            problems.append(
                                f"PDF/A: Device{space} content requires an "
                                f"OutputIntent whose DestOutputProfile is a "
                                f"{space} profile; found "
                                f"{sorted(intent_spaces)}."
                            )

        # 7. XMP pdfaid fields vs. declared validation level
        if self._cos_doc:
            root = self._resolve(self._cos_doc.trailer.get(PdfName("Root")))
            if isinstance(root, PdfDictionary):
                metadata_ref = root.get(PdfName("Metadata"))
                if not metadata_ref:
                    problems.append(
                        "PDF/A requires an XMP Metadata stream in the Catalog."
                    )
                else:
                    metadata_stream = self._resolve(metadata_ref)
                    if isinstance(metadata_stream, PdfStream):
                        xmp_bytes = metadata_stream.content
                        expected = _parse_expected_pdfaid(level_norm)
                        xm_part, xm_conf = _extract_xmp_pdfaid_fields(xmp_bytes)
                        if expected is None:
                            problems.append(
                                "Cannot validate XMP pdfaid fields: "
                                f"unrecognized level {level!r}."
                            )
                        else:
                            exp_part, exp_conf = expected
                            if xm_part is None:
                                problems.append(
                                    "XMP metadata must declare pdfaid:part."
                                )
                            elif xm_part != exp_part:
                                problems.append(
                                    f"XMP pdfaid:part is {xm_part!r} "
                                    "but validation level "
                                    f"requires part {exp_part!r}."
                                )
                            if exp_conf is None:
                                # PDF/A-4 base: declaring a conformance letter
                                # would claim one of the variants instead.
                                if xm_conf is not None:
                                    problems.append(
                                        f"PDF/A-{exp_part} declares no "
                                        "conformance level, but the XMP "
                                        f"metadata says {xm_conf!r}."
                                    )
                            elif xm_conf is None:
                                problems.append(
                                    "XMP metadata must declare "
                                    "pdfaid:conformance."
                                )
                            elif xm_conf != exp_conf:
                                problems.append(
                                    f"XMP pdfaid:conformance is {xm_conf!r} "
                                    "but validation level "
                                    f"requires {exp_conf!r}."
                                )
                            wanted_rev = PDFA_REVISIONS.get(exp_part)
                            if wanted_rev is not None:
                                got_rev = _extract_xmp_pdfaid_revision(xmp_bytes)
                                if got_rev != wanted_rev:
                                    problems.append(
                                        f"PDF/A-{exp_part} requires XMP "
                                        f"pdfaid:rev = {wanted_rev}; got "
                                        f"{got_rev!r}."
                                    )

        # 8. Prohibited stream filters: LZWDecode (PDF/A-1) and Crypt (all parts).
        if self._cos_doc:
            is_part1 = level_norm.startswith("1")
            lzw_flagged = False
            crypt_flagged = False
            for obj in self._cos_doc.objects.values():
                if not isinstance(obj, PdfStream):
                    continue
                names = _collect_filter_names(
                    obj.mapping.get(PdfName("Filter")), self._resolve
                )
                if is_part1 and not lzw_flagged and "LZWDecode" in names:
                    problems.append("LZWDecode is prohibited in PDF/A-1.")
                    lzw_flagged = True
                if not crypt_flagged and "Crypt" in names:
                    problems.append("PDF/A prohibits the Crypt stream filter.")
                    crypt_flagged = True
                if crypt_flagged and (lzw_flagged or not is_part1):
                    break

        # 8b. CIDFontType2 fonts must declare /CIDToGIDMap (Identity or a stream).
        if self._cos_doc:
            for obj in self._cos_doc.objects.values():
                if not isinstance(obj, PdfDictionary):
                    continue
                if self._get_name(obj.get(PdfName("Subtype"))) != "CIDFontType2":
                    continue
                if PdfName("CIDToGIDMap") not in obj:
                    base = obj.get(PdfName("BaseFont"))
                    problems.append(
                        f"CIDFontType2 font {base} requires /CIDToGIDMap for PDF/A."
                    )

        # 9. Extended structural rules (catalog actions, AcroForm, annotations,
        #    actions, transparency, optional content, version, file id, ...).
        ext_errors, warnings = conformance.pdfa_extended(
            self, level_norm, _depth=_depth
        )
        problems.extend(ext_errors)

        if problems:
            logger.warning(
                f"PDF/A compliance check failed for level {level}: "
                f"{len(problems)} issues found."
            )
        else:
            logger.info(f"PDF/A compliance check passed for level {level}.")

        return problems, warnings

    def check_pdfx_compliance(
        self, standard: str = "PDF/X-4"
    ) -> tuple[list[str], list[str]]:
        """Check the document against a PDF/X conformance level (heuristic).

        PDF/X (ISO 15930) is about *print exchange*: a conforming file carries
        everything a printer needs and nothing that would make the result depend
        on the reader -- every font embedded, one output intent naming the
        printing condition the colour was prepared for, a stated trim size, and
        a stated trapping status.

        Rule-of-thumb structural checks only, as for PDF/A, and with one
        difference worth knowing: **no free validator checks PDF/X**, so these
        rules have not been cross-checked against a reference implementation the
        way the PDF/A ones have been against veraPDF. See
        :class:`~aspose_pdf.pdfx.PdfXValidationResult`.

        Args:
            standard: ``"PDF/X-1a:2001"``, ``"PDF/X-1a:2003"``,
                ``"PDF/X-3:2002"``, ``"PDF/X-3:2003"`` or ``"PDF/X-4"``, in any
                of the spellings
                :func:`aspose_pdf.engine.conformance.normalize_pdfx_standard`
                accepts.

        Returns:
            Tuple of ``(errors, warnings)``. Errors break conformance; warnings
            are advisory -- an annotation over the trimmed area, or a part-4
            metadata entry whose normative strength this library does not claim
            to settle.
        """
        self._ensure_not_disposed()
        name = conformance.normalize_pdfx_standard(standard)
        rules = conformance.PDFX_STANDARDS[name]
        logger.info("Beginning PDF/X compliance check for %s.", name)

        errors: list[str] = []
        warnings: list[str] = []

        if self.encrypted:
            errors.append(
                "PDF/X prohibits encryption and access control "
                f"({conformance.pdfx_cite(rules, 'encryption')})."
            )

        if self._cos_doc is not None:
            errors.extend(self._pdfx_font_problems(rules))
            errors.extend(self._pdfx_content_colour_problems(rules))
            extended_errors, extended_warnings = conformance.pdfx_extended(self, rules)
            errors.extend(extended_errors)
            warnings.extend(extended_warnings)
            warnings.extend(self._pdfx_metadata_warnings(rules))

        if errors:
            logger.warning(
                "PDF/X compliance check failed for %s: %d issues found.",
                name,
                len(errors),
            )
        else:
            logger.info("PDF/X compliance check passed for %s.", name)
        return errors, warnings

    def _pdfx_font_problems(self, rules: Any) -> list[str]:
        """Fonts used for rendering that carry no embedded program.

        Every part of ISO 15930 requires it, for the same reason PDF/A does: a
        file whose text depends on a font the receiver happens to have is not a
        blind exchange. The walk is ``_rendering_font_dictionaries``, so a form
        field's ``/DR`` font counts as much as a page's own.
        """
        clause = conformance.pdfx_cite(rules, "fonts")
        problems: list[str] = []
        for font, where in self._rendering_font_dictionaries():
            subtype = self._get_name(font.mapping.get(PdfName("Subtype")))
            if subtype == "Type3":
                continue  # a Type 3 font carries its glyphs as content streams
            base_font = font.mapping.get(PdfName("BaseFont"))
            # A composite font keeps both its descriptor and its program on the
            # descendant (9.7.4); looking for them here reported every embedded
            # CID font as carrying no descriptor at all.
            carrier, kind = self._font_program_carrier(font)
            descriptor = (
                self._resolve(carrier.mapping.get(PdfName("FontDescriptor")))
                if carrier is not None
                else None
            )
            if not isinstance(descriptor, PdfDictionary):
                problems.append(
                    f"Font {base_font} in {where} has no /FontDescriptor, so it "
                    f"cannot carry an embedded program ({clause})."
                )
                continue
            allowed = _FONT_PROGRAM_KEYS.get(kind or "", _ANY_FONT_PROGRAM_KEY)
            if not any(PdfName(key) in descriptor.mapping for key in allowed):
                problems.append(
                    f"PDF/X requires every font embedded; {base_font} in {where} "
                    f"is not ({clause})."
                )
        return problems

    def _pdfx_content_colour_problems(self, rules: Any) -> list[str]:
        """RGB selected by operator rather than by a named colour space.

        The resource walk in :mod:`~aspose_pdf.engine.conformance` sees the
        colour spaces a page names; ``rg``/``RG`` name none -- they select
        DeviceRGB directly -- so the content itself is scanned for them. Only
        part 1 restricts the colour model this way; parts 3 and 4 permit RGB
        under the output intent.
        """
        if rules.allows_device_independent_colour:
            return []
        clause = conformance.pdfx_cite(rules, "colour")
        for i in range(len(self.pages)):
            rgb = [False]
            cmyk = [False]
            gray = [False]
            _scan_content_for_device_colors(
                self.get_page_content(i), rgb, cmyk, gray
            )
            if rgb[0]:
                return [
                    f"{rules.name} permits CMYK, grey and spot colour only; the "
                    f"content of page {i + 1} selects RGB ({clause})."
                ]
        return []

    def _pdfx_metadata_warnings(self, rules: Any) -> list[str]:
        """Part-4 metadata entries whose absence is reported, not failed.

        ISO 15930-7 6.10 ("Metadata and document identification") asks a PDF/X-4
        file to date and identify itself in XMP. Which of those entries are
        normative and which recommended is not something this library has been
        able to settle against the published text, so a missing one is a warning
        rather than an error -- and the converter writes all of them, so a file
        this library produces carries them either way.
        """
        if rules.part < 4:
            return []
        root = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            return []
        metadata = self._resolve(root.mapping.get(PdfName("Metadata")))
        if not isinstance(metadata, PdfStream):
            return []  # the missing packet is already an error
        text = metadata.content.decode("utf-8", errors="replace")
        missing = [
            name
            for name in (
                "xmp:CreateDate",
                "xmp:ModifyDate",
                "xmp:MetadataDate",
                "xmpMM:DocumentID",
                "xmpMM:VersionID",
                "xmpMM:RenditionClass",
            )
            if conformance._xmp_value(text, name) is None
        ]
        if not missing:
            return []
        return [
            f"{rules.name} dates and identifies itself in XMP; the packet does "
            "not declare " + ", ".join(missing) + " (ISO 15930-7 6.10)."
        ]

    def check_pdfua_compliance(self, part: int = 1) -> tuple[list[str], list[str]]:
        """Inspect catalog-level PDF/UA prerequisites (heuristic only).

        Verifies a *tagged-PDF shell*: ``/StructTreeRoot``, ``/MarkInfo`` with
        ``/Marked true``, a document title shown via ViewerPreferences
        ``/DisplayDocTitle true``, and an XMP ``pdfuaid:part`` declaration;
        recommends ``/Lang``. *part* selects ISO 14289-1 (the default) or
        ISO 14289-2, which is defined on PDF 2.0 and identifies itself with a
        revision year and namespaced structure types. This is not PDF/UA
        certification — see :class:`~aspose_pdf.pdfua.PdfUaValidationResult`.
        """
        self._ensure_not_disposed()
        if part not in PDFUA_REVISIONS:
            raise PdfValidationException(
                f"Unknown PDF/UA part {part!r}; expected 1 or 2"
            )
        errors: list[str] = []
        warnings: list[str] = []
        if self._cos_doc is None:
            errors.append("No document loaded")
            return errors, warnings
        try:
            root_ref = self._cos_doc.trailer.get(PdfName("Root"))
            root = self._resolve(root_ref)
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            errors.append("Could not resolve document catalog.")
            return errors, warnings
        if not isinstance(root, PdfDictionary):
            errors.append("Invalid document catalog.")
            return errors, warnings

        str_ref = root.get(PdfName("StructTreeRoot"))
        if str_ref is None:
            errors.append("PDF/UA requires Catalog /StructTreeRoot.")
        else:
            struct_root = self._resolve(str_ref)
            if not isinstance(struct_root, PdfDictionary):
                errors.append("Catalog /StructTreeRoot must be a dictionary.")
            elif self._get_name(struct_root.get(PdfName("Type"))) != "StructTreeRoot":
                errors.append(
                    "StructTreeRoot dictionary must have /Type /StructTreeRoot."
                )

        mi_ref = root.get(PdfName("MarkInfo"))
        if mi_ref is None:
            errors.append("PDF/UA requires Catalog /MarkInfo.")
        else:
            mark_info = self._resolve(mi_ref)
            if not isinstance(mark_info, PdfDictionary):
                errors.append("Catalog /MarkInfo must be a dictionary.")
            else:
                marked = self._resolve(mark_info.get(PdfName("Marked")))
                if not isinstance(marked, PdfBoolean) or not marked.value:
                    errors.append("PDF/UA requires MarkInfo /Marked true.")

        if root.get(PdfName("Lang")) is None:
            warnings.append(
                "PDF/UA: Catalog /Lang is recommended for natural language "
                "of the document."
            )

        ext_errors, ext_warnings = conformance.pdfua_extended(self, part)
        errors.extend(ext_errors)
        warnings.extend(ext_warnings)

        return errors, warnings

    def decrypt(self, password: str) -> None:
        """Decrypt the document with password."""
        self._ensure_not_disposed()
        if not self._password_unlocks(password):
            raise PdfSecurityException("Incorrect password")
        if not self.encrypted:
            return
        if self._cos_doc is not None and self.encryption_key is None:
            probe = CosExtractor(
                self._cos_doc,
                self._raw_bytes or b"",
                limits=self._load_limits,
                budget=self._load_budget,
                credential=self._credential,
            )
            self.encryption_key = probe.extract_decryption_key(password)
            if self.encryption_key is not None:
                self.encryption_algorithm = (
                    probe.encryption_algorithm_name()
                )
                self._cos_decrypt_key = self.encryption_key
                self._cos_decrypt_algorithm = self.encryption_algorithm

        if self._lazy and self._cos_doc and self._raw_bytes is not None:
            n = len(self.pages)
            while len(self.page_contents) < n:
                self.page_contents.append(b"")
            for i in range(n):
                ext = CosExtractor(
                    self._cos_doc,
                    self._raw_bytes,
                    stream_decrypt_key=self.encryption_key,
                    stream_decrypt_algorithm=self.encryption_algorithm,
                    limits=self._load_limits,
                    budget=self._load_budget,
                )
                ext._page_obj_ids = list(self._page_obj_ids)
                self.page_contents[i] = ext.get_page_content(i)

        # The page contents are plain now, but images, form XObjects and every
        # other stream are still encrypted where they sit in the COS graph, so
        # the key they need is kept in ``_cos_decrypt_key``.
        self.encrypted = False
        self.encryption_key = None

    def add_password(self, password: str) -> None:
        """Add password protection."""
        self._ensure_not_disposed()
        self.encrypt(password)

    def remove_password(self) -> None:
        """Remove password protection, so the next save writes a plain file."""
        self._ensure_not_disposed()
        self.password = None
        self._owner_password = None
        self.encrypted = False
        self.encryption_key = None
        self._drop_encryption_from_cos()

    def _drop_encryption_from_cos(self) -> None:
        """Take the ``/Encrypt`` dictionary out of the graph, object and all.

        Clearing the flags alone is not enough: the writer decides from the
        graph, so a trailer that still names an ``/Encrypt`` would put the lock
        straight back on. The dictionary object goes too rather than being left
        unreferenced -- it carries the ``/O`` and ``/U`` password hashes, which
        have no business surviving into a file whose protection was just
        removed.
        """
        if self._cos_doc is None:
            return
        reference = self._cos_doc.trailer.mapping.pop(PdfName("Encrypt"), None)
        if isinstance(reference, PdfIndirectReference):
            self._cos_doc.objects.pop(reference.object_number, None)
        self._cos_decrypt_key = None

    def change_passwords(
        self,
        old_password: str,
        new_user_password: str,
        new_owner_password: str | None = None,
        *,
        permissions: int | None = None,
        algorithm: str | None = None,
    ) -> None:
        """Change document passwords, keeping everything else the protection says.

        The new passwords guard the same permissions with the same cipher. It
        used to re-encrypt with ``encrypt``'s defaults, so changing a password
        on a document that forbade printing and copying produced one that
        allowed both (``/P`` -4) -- and moved it to AES-256 whatever it had
        been. A document with no protection simply gains one, with the
        defaults, since there is nothing to keep.

        *permissions* and *algorithm* change those too, which is the one
        operation that otherwise needs a decrypt and a re-encrypt: ``None``
        keeps what the document has, which is what makes the defaults above the
        defaults.
        """
        self._ensure_not_disposed()
        if not self._password_unlocks(old_password):
            raise PdfSecurityException("Incorrect old password")
        protected = self.encrypted or self._loaded_protection_active()
        kept_permissions = self.P if protected else -4
        kept_algorithm = self.encryption_algorithm if protected else "AES-256"
        self.encrypt(
            new_user_password,
            new_owner_password or "",
            permissions=kept_permissions if permissions is None else int(permissions),
            algorithm=kept_algorithm if algorithm is None else algorithm,
        )

    def _loaded_protection_active(self) -> bool:
        """Whether the ``/Encrypt`` the document was loaded with still applies."""
        return self._cos_doc is not None and (
            PdfName("Encrypt") in self._cos_doc.trailer.mapping
        )

    def _password_unlocks(self, password: str) -> bool:
        """Whether *password* opens the protection this document now carries.

        Protection set in this session is checked against the passwords it was
        given, user or owner. Protection the document was loaded with is
        checked against its own ``/Encrypt`` dictionary, which knows both. A
        certificate recipient is unlocked by its credential, while a CMS
        password recipient uses its password. A document with no protection
        has nothing to unlock.

        ``decrypt`` used to skip this for a loaded document -- its ``encrypted``
        flag describes what the *next save* will do, and is off after a load --
        so ``decrypt("anything")`` took the protection off.
        """
        if self.encrypted:
            if self._recipients:
                return True
            return password in (self.password, self._owner_password)
        if self._loaded_protection_active():
            probe = CosExtractor(
                self._cos_doc,
                self._raw_bytes or b"",
                limits=self._load_limits,
                budget=self._load_budget,
                credential=self._credential,
            )
            return probe.encryption_password_allows_access(password)
        return True

    # ---------------------------------------------------------------------------
    # Page content authoring
    # ---------------------------------------------------------------------------
    def _validate_page_index(self, page_index: int) -> None:
        if page_index < 0 or page_index >= len(self.pages):
            raise IndexError("Page index out of range.")

    def _materialize_page_contents_for_edit(self) -> None:
        """Decode lazy page contents before in-place content edits."""
        if self._lazy and self._cos_doc:
            extractor = CosExtractor(
                self._cos_doc,
                self._raw_bytes or b"",
                stream_decrypt_key=self.encryption_key,
                stream_decrypt_algorithm=self.encryption_algorithm,
                limits=self._load_limits,
                budget=self._load_budget,
            )
            extractor._page_obj_ids = list(self._page_obj_ids)
            self.page_contents = [
                extractor.get_page_content(i) for i in range(len(self.pages))
            ]
            self._lazy = False

        while len(self.page_contents) < len(self.pages):
            self.page_contents.append(b"")

    def _append_content_to_page(self, page_index: int, content: bytes) -> None:
        self._ensure_not_disposed()
        self._validate_page_index(page_index)
        if not content:
            return
        sections = getattr(self, "_open_graphics_sections", None)
        if sections:
            buffered = sections.get(page_index)
            if buffered:
                # A graphics section is open on this page: its content is
                # collected and appended as *one* balanced fragment when the
                # section closes. Appending the ``q`` on its own instead would
                # leave the page's content unbalanced, and content isolation --
                # which exists to stop exactly that leaking into what comes next
                # -- would close it again before the very next fragment.
                buffered[-1].append(bytes(content))
                return
        self._materialize_page_contents_for_edit()
        if self._cos_doc is None:
            self._ensure_cos()

        current = self.page_contents[page_index]
        # What the page's own content leaves behind -- a ``cm`` never undone, a
        # clip, a dash, ``3 Tr`` -- would otherwise apply to everything
        # appended after it, so it is saved before that content and restored
        # after it (see :mod:`.content_isolation`).
        if self._isolated_page_contents.get(page_index) is current:
            isolation = Isolation()
        else:
            isolation = isolation_for(current, budget=self._load_budget)
            if not isolation.complete:
                logger.warning(
                    "Page %d: its content changes the graphics state and then "
                    "restores more than it saved; that state cannot be undone "
                    "without changing how the page draws, so content appended "
                    "to it may be affected by it.",
                    page_index + 1,
                )
        current = isolation.opening + current
        separator = (
            b"" if not current or current.endswith((b"\n", b"\r", b" ")) else b"\n"
        )
        appended = isolation.closing + content
        updated = current + separator + appended
        self.page_contents[page_index] = updated
        self._extracted_text = None
        # Remember the page once what was appended leaves nothing behind either,
        # so authoring many fragments onto one page does not re-read its whole
        # content each time. (A page that could not be isolated is remembered
        # too: reading it again would only find the same.)
        if not isolation_for(content, budget=self._load_budget).needed:
            self._isolated_page_contents[page_index] = updated

        self._append_content_to_cos_page(
            page_index, appended, opening=isolation.opening
        )

    def _append_content_to_cos_page(
        self, page_index: int, content: bytes, *, opening: bytes = b""
    ) -> None:
        """Append *content* to the page's ``/Contents``, *opening* before them.

        The page's existing streams are referenced, never rewritten, so an
        incremental save only adds objects. The page gets an array of its own
        rather than an edit of the one it had: an array object can be shared by
        several pages, and appending to it would draw on all of them.
        """
        if self._cos_doc is None:
            return
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            return

        contents_key = PdfName("Contents")
        existing_entry = page.mapping.get(contents_key)
        new_ref = self._cos_doc.register_object(PdfStream(content=content, mapping={}))
        if existing_entry is None:
            page.mapping[contents_key] = new_ref
        else:
            existing_obj = self._resolve(existing_entry)
            if isinstance(existing_obj, PdfArray):
                existing = list(existing_obj.items)
            else:
                if isinstance(existing_obj, PdfStream) and not isinstance(
                    existing_entry, PdfIndirectReference
                ):
                    existing_entry = self._cos_doc.register_object(existing_obj)
                existing = [existing_entry]
            if opening:
                existing.insert(
                    0,
                    self._cos_doc.register_object(
                        PdfStream(content=opening, mapping={})
                    ),
                )
            page.mapping[contents_key] = PdfArray([*existing, new_ref])

        while len(self._content_obj_ids) < len(self.pages):
            self._content_obj_ids.append(0)
        if page_index < len(self._content_obj_ids):
            self._content_obj_ids[page_index] = 0

    def _ensure_direct_page_resources(self, page_index: int) -> PdfDictionary:
        self._ensure_cos()
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            raise PdfValidationException("Page dictionary is unavailable.")

        resources_key = PdfName("Resources")
        direct = self._resolve(page.mapping.get(resources_key))
        if isinstance(direct, PdfDictionary):
            return direct

        inherited = self._resolve_resources_cos(page)
        mapping = (
            dict(inherited.mapping) if isinstance(inherited, PdfDictionary) else {}
        )
        resources = PdfDictionary(mapping)
        page.mapping[resources_key] = resources
        return resources

    def begin_page_layer(self, page_index: int, object_number: int) -> None:
        """Open an optional content section on a page for *object_number*.

        Registers the group in the page's ``/Resources /Properties`` (reusing
        the name if it is already there) and appends the ``BDC`` that opens the
        section. Content appended afterwards belongs to the layer until
        :meth:`end_page_layer` closes it.
        """
        self._ensure_not_disposed()
        self._validate_page_index(page_index)
        properties = self._ensure_resource_subdict(page_index, "Properties")
        reference = self._cos_doc.reference(object_number)
        name: str | None = None
        for key, value in properties.mapping.items():
            if (
                isinstance(value, PdfIndirectReference)
                and value.object_number == object_number
            ):
                name = key.name.lstrip("/")
                break
        if name is None:
            name = self._unique_resource_name(properties, "oc")
            properties.mapping[PdfName(name)] = reference
        self._append_content_to_page(
            page_index, b"/OC /" + name.encode("ascii") + b" BDC"
        )

    def end_page_layer(self, page_index: int) -> None:
        """Close the optional content section opened by :meth:`begin_page_layer`."""
        self._ensure_not_disposed()
        self._validate_page_index(page_index)
        self._append_content_to_page(page_index, b"EMC")

    def _ensure_resource_subdict(
        self, page_index: int, resource_kind: str
    ) -> PdfDictionary:
        resources = self._ensure_direct_page_resources(page_index)
        key = PdfName(resource_kind)
        current = self._resolve(resources.mapping.get(key))
        if isinstance(current, PdfDictionary):
            subdict = PdfDictionary(dict(current.mapping))
        else:
            subdict = PdfDictionary()
        resources.mapping[key] = subdict
        return subdict

    def _unique_resource_name(
        self,
        subdict: PdfDictionary,
        prefix: str,
        requested_name: str | None = None,
    ) -> str:
        requested = safe_resource_name(requested_name, prefix)
        if requested and PdfName(requested) not in subdict.mapping:
            return requested
        counter = 1
        while True:
            candidate = f"{prefix}{counter}"
            if PdfName(candidate) not in subdict.mapping:
                return candidate
            counter += 1

    def _coerce_structure_type(self, tag: str | None) -> str | None:
        if tag is None:
            return None
        name = str(tag).strip().lstrip("/")
        if not name:
            return None
        safe = safe_resource_name(name, "Tag")
        if safe != name:
            raise PdfValidationException(
                "Structure tag must be a simple PDF name, such as 'P' or 'Figure'."
            )
        return name

    def _page_ref_for_structure(self, page_index: int) -> PdfIndirectReference:
        self._ensure_page_cache()
        if page_index < len(self._page_refs) and self._page_refs[page_index] > 0:
            return self._cos_doc.reference(self._page_refs[page_index])
        page = self._get_page_dict(page_index)
        obj_num = getattr(page, "_obj_number", None)
        if obj_num:
            return self._cos_doc.reference(obj_num)
        if isinstance(page, PdfDictionary):
            ref = self._cos_doc.register_object(page)
            return ref
        raise PdfValidationException("Page dictionary is unavailable.")

    def _ensure_struct_tree_root(self) -> tuple[PdfDictionary, PdfIndirectReference]:
        self._ensure_cos()
        root = self._resolve(self._cos_doc.trailer.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            raise PdfValidationException("Document catalog is unavailable.")

        struct_entry = root.mapping.get(PdfName("StructTreeRoot"))
        struct_root = self._resolve(struct_entry)
        if not isinstance(struct_root, PdfDictionary):
            struct_root = PdfDictionary(
                {
                    PdfName("Type"): PdfName("StructTreeRoot"),
                    PdfName("K"): PdfArray([]),
                }
            )
            struct_ref = self._cos_doc.register_object(struct_root)
            root.mapping[PdfName("StructTreeRoot")] = struct_ref
        elif isinstance(struct_entry, PdfIndirectReference):
            struct_ref = struct_entry
            struct_root.mapping.setdefault(PdfName("Type"), PdfName("StructTreeRoot"))
            struct_root.mapping.setdefault(PdfName("K"), PdfArray([]))
        else:
            struct_root.mapping.setdefault(PdfName("Type"), PdfName("StructTreeRoot"))
            struct_root.mapping.setdefault(PdfName("K"), PdfArray([]))
            struct_ref = self._cos_doc.register_object(struct_root)
            root.mapping[PdfName("StructTreeRoot")] = struct_ref

        parent_tree = self._resolve(struct_root.mapping.get(PdfName("ParentTree")))
        if not isinstance(parent_tree, PdfDictionary):
            parent_tree = PdfDictionary({PdfName("Nums"): PdfArray([])})
            struct_root.mapping[PdfName("ParentTree")] = parent_tree
        elif not isinstance(
            self._resolve(parent_tree.get(PdfName("Nums"))), PdfArray
        ) and not isinstance(
            self._resolve(parent_tree.get(PdfName("Kids"))), PdfArray
        ):
            parent_tree.mapping[PdfName("Nums")] = PdfArray([])

        mark_info = self._resolve(root.mapping.get(PdfName("MarkInfo")))
        if not isinstance(mark_info, PdfDictionary):
            mark_info = PdfDictionary({})
            root.mapping[PdfName("MarkInfo")] = mark_info
        mark_info.mapping[PdfName("Marked")] = PdfBoolean(True)
        suspects = self._resolve(mark_info.mapping.get(PdfName("Suspects")))
        if isinstance(suspects, PdfBoolean) and suspects.value:
            mark_info.mapping[PdfName("Suspects")] = PdfBoolean(False)

        return struct_root, struct_ref

    def _parent_tree_array_for_page(
        self, struct_root: PdfDictionary, page: PdfDictionary
    ) -> PdfArray:
        parent_tree = self._resolve(struct_root.mapping.get(PdfName("ParentTree")))
        if not isinstance(parent_tree, PdfDictionary):
            parent_tree = PdfDictionary({PdfName("Nums"): PdfArray([])})
            struct_root.mapping[PdfName("ParentTree")] = parent_tree
        nums = self._resolve(parent_tree.mapping.get(PdfName("Nums")))
        if not isinstance(nums, PdfArray):
            pairs = self._tagged_number_tree_pairs(parent_tree)
            nums = PdfArray(
                [item for key, array in pairs for item in (PdfNumber(key), array)]
            )
            parent_tree.mapping[PdfName("Nums")] = nums
            parent_tree.mapping.pop(PdfName("Kids"), None)
            parent_tree.mapping.pop(PdfName("Limits"), None)

        key_obj = self._resolve(page.mapping.get(PdfName("StructParents")))
        if isinstance(key_obj, PdfNumber):
            key = int(key_obj.value)
        else:
            used_keys: list[int] = []
            for item in nums.items[0::2]:
                num = self._resolve(item)
                if isinstance(num, PdfNumber):
                    used_keys.append(int(num.value))
            next_key_obj = self._resolve(
                struct_root.mapping.get(PdfName("ParentTreeNextKey"))
            )
            next_key = (
                int(next_key_obj.value)
                if isinstance(next_key_obj, PdfNumber)
                else (max(used_keys) + 1 if used_keys else 0)
            )
            key = next_key
            page.mapping[PdfName("StructParents")] = PdfNumber(key)
            struct_root.mapping[PdfName("ParentTreeNextKey")] = PdfNumber(key + 1)

        for i in range(0, len(nums.items) - 1, 2):
            num = self._resolve(nums.items[i])
            if isinstance(num, PdfNumber) and int(num.value) == key:
                arr = self._resolve(nums.items[i + 1])
                if isinstance(arr, PdfArray):
                    return arr
                replacement = PdfArray([])
                nums.items[i + 1] = replacement
                return replacement

        arr = PdfArray([])
        insert_at = len(nums.items)
        for i in range(0, len(nums.items) - 1, 2):
            num = self._resolve(nums.items[i])
            if isinstance(num, PdfNumber) and int(num.value) > key:
                insert_at = i
                break
        nums.items[insert_at:insert_at] = [PdfNumber(key), arr]
        return arr

    def _append_struct_root_kid(
        self, struct_root: PdfDictionary, elem_ref: PdfIndirectReference
    ) -> None:
        kids = self._resolve(struct_root.mapping.get(PdfName("K")))
        if isinstance(kids, PdfArray):
            kids.items.append(elem_ref)
        elif kids is None:
            struct_root.mapping[PdfName("K")] = PdfArray([elem_ref])
        else:
            struct_root.mapping[PdfName("K")] = PdfArray([kids, elem_ref])

    def _tagged_struct_tree_root(
        self, *, create: bool = False
    ) -> tuple[PdfDictionary, PdfIndirectReference] | None:
        if create:
            return self._ensure_struct_tree_root()
        self._ensure_cos()
        catalog = self._resolve(self._cos_doc.trailer.get(PdfName("Root")))
        if not isinstance(catalog, PdfDictionary):
            return None
        root_entry = catalog.mapping.get(PdfName("StructTreeRoot"))
        struct_root = self._resolve(root_entry)
        if not isinstance(struct_root, PdfDictionary):
            return None
        if isinstance(root_entry, PdfIndirectReference):
            root_ref = root_entry
        else:
            root_ref = self._cos_doc.register_object(struct_root)
            catalog.mapping[PdfName("StructTreeRoot")] = root_ref
        return struct_root, root_ref

    def _tagged_is_struct_element(self, value: Any) -> bool:
        element = self._resolve(value)
        return isinstance(element, PdfDictionary) and isinstance(
            self._resolve(element.mapping.get(PdfName("S"))), PdfName
        )

    def _tagged_kid_entries(
        self, parent: PdfDictionary
    ) -> list[tuple[Any, PdfDictionary, int | None]]:
        raw_kids = parent.mapping.get(PdfName("K"))
        kids = self._resolve(raw_kids)
        entries: list[tuple[Any, PdfDictionary, int | None]] = []
        if isinstance(kids, PdfArray):
            for index, raw in enumerate(kids.items):
                child = self._resolve(raw)
                if self._tagged_is_struct_element(child):
                    entries.append((raw, child, index))
        elif self._tagged_is_struct_element(kids):
            entries.append((raw_kids, kids, None))
        return entries

    def _tagged_find_location(
        self, target: PdfDictionary
    ) -> tuple[PdfDictionary, Any, int | None] | None:
        root_data = self._tagged_struct_tree_root()
        if root_data is None:
            return None
        struct_root, _root_ref = root_data
        stack = [struct_root]
        visited: set[int] = set()
        while stack:
            parent = stack.pop()
            parent_id = id(parent)
            if parent_id in visited:
                continue
            visited.add(parent_id)
            for raw, child, index in self._tagged_kid_entries(parent):
                if child is target:
                    return parent, raw, index
                stack.append(child)
        return None

    def _tagged_require_attached(self, element: PdfDictionary) -> None:
        # The StructTreeRoot itself is the root of the tree, not contained within it.
        # When accessed via TaggedContent.struct_tree_root_element, the StructTreeRoot
        # is created on demand and should not raise an exception.
        root_data = self._tagged_struct_tree_root()
        if root_data is not None and element is root_data[0]:
            return  # StructTreeRoot is the tree root, always "attached"
        if self._tagged_find_location(element) is None:
            raise PdfValidationException(
                "Structure element is no longer attached to this document."
            )

    def _tagged_element_ref(
        self, element: PdfDictionary
    ) -> PdfIndirectReference:
        object_number = getattr(element, "_obj_number", None)
        if object_number is not None:
            return self._cos_doc.reference(object_number)
        element_ref = self._cos_doc.register_object(element)
        location = self._tagged_find_location(element)
        if location is not None:
            parent, _raw, index = location
            if index is None:
                parent.mapping[PdfName("K")] = element_ref
            else:
                kids = self._resolve(parent.mapping.get(PdfName("K")))
                if isinstance(kids, PdfArray):
                    kids.items[index] = element_ref
        return element_ref

    def _tagged_insert_child(
        self,
        parent: PdfDictionary,
        child_ref: PdfIndirectReference,
        index: int | None,
    ) -> None:
        raw_kids = parent.mapping.get(PdfName("K"))
        kids = self._resolve(raw_kids)
        if isinstance(kids, PdfArray):
            array = kids
        elif raw_kids is None:
            array = PdfArray([])
            parent.mapping[PdfName("K")] = array
        else:
            array = PdfArray([raw_kids])
            parent.mapping[PdfName("K")] = array

        structural_positions = [
            offset
            for offset, item in enumerate(array.items)
            if self._tagged_is_struct_element(item)
        ]
        child_count = len(structural_positions)
        if index is None:
            index = child_count
        if isinstance(index, bool) or not isinstance(index, int):
            raise TypeError("index must be an integer or None")
        if index < 0 or index > child_count:
            raise IndexError("structure element index is out of range")
        if index < child_count:
            insert_at = structural_positions[index]
        elif structural_positions:
            insert_at = structural_positions[-1] + 1
        else:
            insert_at = len(array.items)
        array.items.insert(insert_at, child_ref)

    def _tagged_remove_child(
        self, parent: PdfDictionary, index: int | None
    ) -> None:
        if index is None:
            parent.mapping.pop(PdfName("K"), None)
            return
        kids = self._resolve(parent.mapping.get(PdfName("K")))
        if isinstance(kids, PdfArray) and 0 <= index < len(kids.items):
            del kids.items[index]

    def _tagged_parent_tree_arrays(self) -> list[PdfArray]:
        root_data = self._tagged_struct_tree_root()
        if root_data is None:
            return []
        struct_root, _root_ref = root_data
        parent_tree = self._resolve(struct_root.mapping.get(PdfName("ParentTree")))
        if not isinstance(parent_tree, PdfDictionary):
            return []
        return [array for _key, array in self._tagged_number_tree_pairs(parent_tree)]

    def _tagged_number_tree_pairs(
        self, root: PdfDictionary
    ) -> list[tuple[int, PdfArray]]:
        pairs: dict[int, PdfArray] = {}
        stack: list[tuple[PdfDictionary, int]] = [(root, 0)]
        visited: set[int] = set()
        while stack:
            node, depth = stack.pop()
            self._load_budget.check(
                depth + 1,
                "max_nesting_depth",
                "ParentTree number-tree depth",
            )
            node_id = id(node)
            if node_id in visited:
                raise PdfParseException("ParentTree number tree contains a cycle")
            visited.add(node_id)
            nums = self._resolve(node.mapping.get(PdfName("Nums")))
            if isinstance(nums, PdfArray):
                self._load_budget.check(
                    len(nums.items),
                    "max_container_items",
                    "ParentTree number-tree items",
                )
                for offset in range(0, len(nums.items) - 1, 2):
                    key = self._resolve(nums.items[offset])
                    array = self._resolve(nums.items[offset + 1])
                    if isinstance(key, PdfNumber) and isinstance(array, PdfArray):
                        pairs[int(key.value)] = array
            kids = self._resolve(node.mapping.get(PdfName("Kids")))
            if isinstance(kids, PdfArray):
                self._load_budget.check(
                    len(kids.items),
                    "max_container_items",
                    "ParentTree number-tree children",
                )
                for raw_child in reversed(kids.items):
                    child = self._resolve(raw_child)
                    if isinstance(child, PdfDictionary):
                        stack.append((child, depth + 1))
        return sorted(pairs.items())

    def _tagged_existing_parent_array(
        self, page: PdfDictionary
    ) -> PdfArray | None:
        key_obj = self._resolve(page.mapping.get(PdfName("StructParents")))
        if not isinstance(key_obj, PdfNumber):
            return None
        root_data = self._tagged_struct_tree_root()
        if root_data is None:
            return None
        struct_root, _root_ref = root_data
        parent_tree = self._resolve(struct_root.mapping.get(PdfName("ParentTree")))
        if not isinstance(parent_tree, PdfDictionary):
            return None
        key = int(key_obj.value)
        for candidate, array in self._tagged_number_tree_pairs(parent_tree):
            if candidate == key:
                return array
        return None

    def _tagged_clear_parent_mappings(self, elements: set[int]) -> None:
        for array in self._tagged_parent_tree_arrays():
            for index, item in enumerate(array.items):
                mapped = self._resolve(item)
                if isinstance(mapped, PdfDictionary) and id(mapped) in elements:
                    array.items[index] = PdfNull()

    def _tagged_root_elements(self) -> list[PdfDictionary]:
        root_data = self._tagged_struct_tree_root()
        if root_data is None:
            return []
        return [child for _raw, child, _index in self._tagged_kid_entries(root_data[0])]

    def _tagged_children(self, element: PdfDictionary) -> list[PdfDictionary]:
        self._tagged_require_attached(element)
        return [child for _raw, child, _index in self._tagged_kid_entries(element)]

    def _tagged_parent(self, element: PdfDictionary) -> PdfDictionary | None:
        location = self._tagged_find_location(element)
        if location is None:
            self._tagged_require_attached(element)
            # StructTreeRoot has no parent
            root_data = self._tagged_struct_tree_root()
            if root_data is not None and element is root_data[0]:
                return None
            parent = None
        else:
            parent = location[0]
        root_data = self._tagged_struct_tree_root()
        return None if root_data is not None and parent is root_data[0] else parent

    def _tagged_add_element(
        self,
        structure_type: str,
        *,
        parent: PdfDictionary | None = None,
        index: int | None = None,
        page_number: int | None = None,
        mcids: Sequence[int] = (),
        alt_text: str | None = None,
        actual_text: str | None = None,
    ) -> PdfDictionary:
        tag_name = self._coerce_structure_type(structure_type)
        if tag_name is None:
            raise PdfValidationException("Structure type must not be empty.")
        root_data = self._tagged_struct_tree_root(create=True)
        if root_data is None:
            raise PdfValidationException("Structure tree root is unavailable.")
        struct_root, root_ref = root_data
        target_parent = struct_root if parent is None else parent
        if parent is not None:
            self._tagged_require_attached(parent)
        child_count = len(self._tagged_kid_entries(target_parent))
        if index is not None:
            if isinstance(index, bool) or not isinstance(index, int):
                raise TypeError("index must be an integer or None")
            if index < 0 or index > child_count:
                raise IndexError("structure element index is out of range")

        normalized_mcids: list[int] = []
        for mcid in mcids:
            if isinstance(mcid, bool) or not isinstance(mcid, int) or mcid < 0:
                raise PdfValidationException("MCIDs must be non-negative integers.")
            if mcid in normalized_mcids:
                raise PdfValidationException("MCIDs must not contain duplicates.")
            normalized_mcids.append(mcid)
        if normalized_mcids and page_number is None:
            raise PdfValidationException("page_number is required when MCIDs are set.")

        page: PdfDictionary | None = None
        parent_array: PdfArray | None = None
        page_ref: PdfIndirectReference | None = None
        if page_number is not None:
            if isinstance(page_number, bool) or not isinstance(page_number, int):
                raise TypeError("page_number must be an integer or None")
            page = self._get_page_dict(page_number - 1)
            if not isinstance(page, PdfDictionary):
                raise IndexError("page_number is out of range")
            page_ref = self._page_ref_for_structure(page_number - 1)
            parent_array = self._parent_tree_array_for_page(struct_root, page)
            for mcid in normalized_mcids:
                if mcid < len(parent_array.items) and isinstance(
                    self._resolve(parent_array.items[mcid]), PdfDictionary
                ):
                    raise PdfValidationException(
                        f"MCID {mcid} on page {page_number} is already mapped."
                    )

        parent_ref = (
            root_ref if target_parent is struct_root else self._tagged_element_ref(target_parent)
        )
        element = PdfDictionary(
            {
                PdfName("Type"): PdfName("StructElem"),
                PdfName("S"): PdfName(tag_name),
                PdfName("P"): parent_ref,
            }
        )
        if page_ref is not None:
            element.mapping[PdfName("Pg")] = page_ref
        if len(normalized_mcids) == 1:
            element.mapping[PdfName("K")] = PdfNumber(normalized_mcids[0])
        elif normalized_mcids:
            element.mapping[PdfName("K")] = PdfArray(
                [PdfNumber(mcid) for mcid in normalized_mcids]
            )
        if alt_text is not None:
            element.mapping[PdfName("Alt")] = _pdf_text_string(alt_text)
        if actual_text is not None:
            element.mapping[PdfName("ActualText")] = _pdf_text_string(actual_text)
        element_ref = self._cos_doc.register_object(element)
        self._tagged_insert_child(target_parent, element_ref, index)

        if parent_array is not None:
            for mcid in normalized_mcids:
                while len(parent_array.items) <= mcid:
                    parent_array.items.append(PdfNull())
                parent_array.items[mcid] = element_ref
        return element

    def _tagged_move_element(
        self,
        element: PdfDictionary,
        *,
        parent: PdfDictionary | None,
        index: int | None,
    ) -> None:
        root_data = self._tagged_struct_tree_root()
        if root_data is None:
            self._tagged_require_attached(element)
        struct_root, root_ref = root_data
        self._tagged_require_attached(element)
        target_parent = struct_root if parent is None else parent
        if parent is not None:
            self._tagged_require_attached(parent)
        if target_parent is element:
            raise PdfValidationException("A structure element cannot contain itself.")

        stack = [element]
        visited: set[int] = set()
        while stack:
            current = stack.pop()
            if id(current) in visited:
                continue
            visited.add(id(current))
            if current is target_parent:
                raise PdfValidationException(
                    "A structure element cannot be moved below its descendant."
                )
            stack.extend(child for _raw, child, _index in self._tagged_kid_entries(current))

        location = self._tagged_find_location(element)
        if location is None:
            self._tagged_require_attached(element)
        old_parent, _raw, old_index = location
        target_child_count = len(self._tagged_kid_entries(target_parent))
        if old_parent is target_parent:
            target_child_count -= 1
        if index is not None:
            if isinstance(index, bool) or not isinstance(index, int):
                raise TypeError("index must be an integer or None")
            if index < 0 or index > target_child_count:
                raise IndexError("structure element index is out of range")

        element_ref = self._tagged_element_ref(element)
        parent_ref = (
            root_ref if target_parent is struct_root else self._tagged_element_ref(target_parent)
        )
        location = self._tagged_find_location(element)
        if location is None:
            self._tagged_require_attached(element)
        old_parent, _raw, old_index = location
        self._tagged_remove_child(old_parent, old_index)
        self._tagged_insert_child(target_parent, element_ref, index)
        element.mapping[PdfName("P")] = parent_ref

    def _tagged_set_reading_order(
        self,
        elements: Sequence[PdfDictionary],
        *,
        parent: PdfDictionary | None,
    ) -> None:
        root_data = self._tagged_struct_tree_root()
        if root_data is None:
            if elements:
                raise PdfValidationException("Structure tree is unavailable.")
            return
        struct_root, _root_ref = root_data
        target_parent = struct_root if parent is None else parent
        if parent is not None:
            self._tagged_require_attached(parent)
        entries = self._tagged_kid_entries(target_parent)
        existing = [child for _raw, child, _index in entries]
        if len(elements) != len(existing) or {id(item) for item in elements} != {
            id(item) for item in existing
        }:
            raise PdfValidationException(
                "Reading order must contain every direct child exactly once."
            )
        raw_by_id = {id(child): raw for raw, child, _index in entries}
        kids = self._resolve(target_parent.mapping.get(PdfName("K")))
        if isinstance(kids, PdfArray):
            positions = [index for _raw, _child, index in entries if index is not None]
            for position, element in zip(positions, elements):
                kids.items[position] = raw_by_id[id(element)]
        elif len(elements) == 1:
            target_parent.mapping[PdfName("K")] = raw_by_id[id(elements[0])]

    def _tagged_remove_element(self, element: PdfDictionary) -> None:
        location = self._tagged_find_location(element)
        if location is None:
            self._tagged_require_attached(element)
        removed: set[int] = set()
        stack = [element]
        while stack:
            current = stack.pop()
            if id(current) in removed:
                continue
            removed.add(id(current))
            stack.extend(child for _raw, child, _index in self._tagged_kid_entries(current))
        parent, _raw, index = location
        self._tagged_remove_child(parent, index)
        self._tagged_clear_parent_mappings(removed)

    def _tagged_element_for_mcid(
        self, page_number: int, mcid: int
    ) -> PdfDictionary | None:
        if isinstance(page_number, bool) or not isinstance(page_number, int):
            raise TypeError("page_number must be an integer")
        if isinstance(mcid, bool) or not isinstance(mcid, int) or mcid < 0:
            raise PdfValidationException("mcid must be a non-negative integer")
        page = self._get_page_dict(page_number - 1)
        if not isinstance(page, PdfDictionary):
            raise IndexError("page_number is out of range")
        parent_array = self._tagged_existing_parent_array(page)
        if parent_array is None or mcid >= len(parent_array.items):
            return None
        element = self._resolve(parent_array.items[mcid])
        if not self._tagged_is_struct_element(element):
            return None
        return element

    def _tagged_element_page_number(self, element: PdfDictionary) -> int | None:
        self._tagged_require_attached(element)
        page = self._resolve(element.mapping.get(PdfName("Pg")))
        if not isinstance(page, PdfDictionary):
            return None
        for index in range(len(self.pages)):
            if self._get_page_dict(index) is page:
                return index + 1
        return None

    def _tagged_element_mcids(self, element: PdfDictionary) -> tuple[int, ...]:
        self._tagged_require_attached(element)
        kids = self._resolve(element.mapping.get(PdfName("K")))
        items = kids.items if isinstance(kids, PdfArray) else [kids]
        result: list[int] = []
        for item in items:
            resolved = self._resolve(item)
            if isinstance(resolved, PdfNumber):
                value = int(resolved.value)
            elif isinstance(resolved, PdfDictionary):
                mcid = self._resolve(resolved.mapping.get(PdfName("MCID")))
                if not isinstance(mcid, PdfNumber):
                    continue
                value = int(mcid.value)
            else:
                continue
            if value not in result:
                result.append(value)
        return tuple(result)

    def _tagged_element_type(self, element: PdfDictionary) -> str:
        self._tagged_require_attached(element)
        # The StructTreeRoot is a special case - it doesn't have an "S" entry
        # but the .NET API returns "Document" for it
        root_data = self._tagged_struct_tree_root()
        if root_data is not None and element is root_data[0]:
            return "Document"
        return self._get_name(element.mapping.get(PdfName("S"))) or ""

    def _tagged_set_element_type(
        self, element: PdfDictionary, structure_type: str
    ) -> None:
        self._tagged_require_attached(element)
        tag_name = self._coerce_structure_type(structure_type)
        if tag_name is None:
            raise PdfValidationException("Structure type must not be empty.")
        element.mapping[PdfName("S")] = PdfName(tag_name)

    def _tagged_element_text(
        self, element: PdfDictionary, key: str
    ) -> str | None:
        self._tagged_require_attached(element)
        value = self._resolve(element.mapping.get(PdfName(key)))
        return decode_pdf_text_string(value) if isinstance(value, PdfString) else None

    def _tagged_set_element_text(
        self, element: PdfDictionary, key: str, value: str | None
    ) -> None:
        self._tagged_require_attached(element)
        if value is None or value == "":
            element.mapping.pop(PdfName(key), None)
        elif not isinstance(value, str):
            raise TypeError(f"{key} text must be a string or None")
        else:
            element.mapping[PdfName(key)] = _pdf_text_string(value)

    def _artifact_properties(
        self,
        artifact: Any,
        *,
        tag: str | None = None,
        alt: str | None = None,
        actual_text: str | None = None,
    ) -> dict[str, Any] | None:
        """What ``artifact=`` asks for, as :func:`wrap_artifact` keywords.

        ``None``/``False`` is no marking, ``True`` the bare ``/Artifact`` that
        says "this is decoration" and nothing more, and a string the artifact
        type (``Pagination``, ``Layout``, ``Page``).

        Asking for an artifact *and* a tag is refused rather than one of the two
        being dropped: ISO 14289-1 7.1 has content be real or be an artifact, and
        a caller who has said both has not decided which this is.
        """
        if artifact is None or artifact is False:
            return None
        if tag is not None or alt is not None or actual_text is not None:
            raise PdfValidationException(
                "Content is either tagged or an artifact, not both: drop tag=/"
                "alt=/actual_text= or drop artifact=."
            )
        if artifact is True:
            return {}
        return {"artifact_type": str(artifact)}

    def _register_marked_content(
        self,
        page_index: int,
        tag: str | None,
        *,
        alt: str | None = None,
        actual_text: str | None = None,
    ) -> tuple[str, int] | None:
        tag_name = self._coerce_structure_type(tag)
        if tag_name is None:
            return None
        struct_root, struct_ref = self._ensure_struct_tree_root()
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            raise PdfValidationException("Page dictionary is unavailable.")
        page_ref = self._page_ref_for_structure(page_index)
        parent_array = self._parent_tree_array_for_page(struct_root, page)
        mcid = len(parent_array.items)
        elem = PdfDictionary(
            {
                PdfName("Type"): PdfName("StructElem"),
                PdfName("S"): PdfName(tag_name),
                PdfName("P"): struct_ref,
                PdfName("Pg"): page_ref,
                PdfName("K"): PdfNumber(mcid),
            }
        )
        if alt is not None:
            elem.mapping[PdfName("Alt")] = PdfString(str(alt))
        if actual_text is not None:
            elem.mapping[PdfName("ActualText")] = PdfString(str(actual_text))
        elem_ref = self._cos_doc.register_object(elem)
        parent_array.items.append(elem_ref)
        self._append_struct_root_kid(struct_root, elem_ref)
        return tag_name, mcid

    def _register_grouped_marked_content(
        self,
        page_index: int,
        tag: str | None,
        count: int,
        *,
        alt: str | None = None,
        actual_text: str | None = None,
    ) -> tuple[str, list[int]] | None:
        """Create one StructElem spanning *count* marked-content sequences.

        Allocates *count* MCIDs on the page and points each at the same element,
        so a paragraph split across several lines/text objects is a single ``/P``
        with a ``/K`` array of MCIDs. Returns ``(tag_name, [mcid, ...])``.
        """
        tag_name = self._coerce_structure_type(tag)
        if tag_name is None or count <= 0:
            return None
        struct_root, struct_ref = self._ensure_struct_tree_root()
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            raise PdfValidationException("Page dictionary is unavailable.")
        page_ref = self._page_ref_for_structure(page_index)
        parent_array = self._parent_tree_array_for_page(struct_root, page)
        elem = PdfDictionary(
            {
                PdfName("Type"): PdfName("StructElem"),
                PdfName("S"): PdfName(tag_name),
                PdfName("P"): struct_ref,
                PdfName("Pg"): page_ref,
            }
        )
        if alt is not None:
            elem.mapping[PdfName("Alt")] = PdfString(str(alt))
        if actual_text is not None:
            elem.mapping[PdfName("ActualText")] = PdfString(str(actual_text))
        elem_ref = self._cos_doc.register_object(elem)
        mcids: list[int] = []
        for _ in range(count):
            mcids.append(len(parent_array.items))
            parent_array.items.append(elem_ref)
        if len(mcids) == 1:
            elem.mapping[PdfName("K")] = PdfNumber(mcids[0])
        else:
            elem.mapping[PdfName("K")] = PdfArray([PdfNumber(m) for m in mcids])
        self._append_struct_root_kid(struct_root, elem_ref)
        return tag_name, mcids

    def _register_spanning_marked_content(
        self,
        tag: str | None,
        parts: Sequence[tuple[int, int]],
        *,
        alt: str | None = None,
        actual_text: str | None = None,
    ) -> dict[int, list[int]] | None:
        """One StructElem whose content lies on **several pages**.

        A marked-content id belongs to the page it is on, so an element with
        kids on more than one page cannot just list numbers: ISO 32000-1 14.7.4.3
        has it name each one with a marked-content reference --
        ``<< /Type /MCR /Pg <page> /MCID n >>`` -- and only the ids on the
        element's own ``/Pg`` may be written as bare numbers. That is what a
        paragraph continued onto the next page needs, so that it stays one
        paragraph to a reader instead of becoming two.

        *parts* is ``[(page_index, how many sequences on it), ...]`` in reading
        order. Returns ``{page_index: [mcid, ...]}``, or ``None`` when there is
        no tag or nothing to mark.
        """
        tag_name = self._coerce_structure_type(tag)
        if tag_name is None:
            return None
        wanted = [(int(page), int(count)) for page, count in parts if int(count) > 0]
        if not wanted:
            return None
        struct_root, struct_ref = self._ensure_struct_tree_root()
        own_page_index = wanted[0][0]
        own_page_ref = self._page_ref_for_structure(own_page_index)
        elem = PdfDictionary(
            {
                PdfName("Type"): PdfName("StructElem"),
                PdfName("S"): PdfName(tag_name),
                PdfName("P"): struct_ref,
                PdfName("Pg"): own_page_ref,
            }
        )
        if alt is not None:
            elem.mapping[PdfName("Alt")] = PdfString(str(alt))
        if actual_text is not None:
            elem.mapping[PdfName("ActualText")] = PdfString(str(actual_text))
        elem_ref = self._cos_doc.register_object(elem)

        kids: list[Any] = []
        mcids: dict[int, list[int]] = {}
        for page_index, count in wanted:
            page = self._get_page_dict(page_index)
            if not isinstance(page, PdfDictionary):
                raise PdfValidationException("Page dictionary is unavailable.")
            page_ref = self._page_ref_for_structure(page_index)
            parent_array = self._parent_tree_array_for_page(struct_root, page)
            on_page: list[int] = []
            for _ in range(count):
                mcid = len(parent_array.items)
                parent_array.items.append(elem_ref)
                on_page.append(mcid)
                if page_index == own_page_index:
                    kids.append(PdfNumber(mcid))
                else:
                    kids.append(
                        PdfDictionary(
                            {
                                PdfName("Type"): PdfName("MCR"),
                                PdfName("Pg"): page_ref,
                                PdfName("MCID"): PdfNumber(mcid),
                            }
                        )
                    )
            mcids[page_index] = on_page
        elem.mapping[PdfName("K")] = (
            kids[0] if len(kids) == 1 else PdfArray(kids)
        )
        self._append_struct_root_kid(struct_root, elem_ref)
        return mcids

    def _register_list_marked_content(
        self, page_index: int, items: list[list[Any]]
    ) -> list[tuple[int, int, str, int]] | None:
        """Build a nested ``/L`` → ``/LI`` → ``/LBody`` structure for *items*.

        Each item (a list of line elements) becomes an ``/LI`` whose ``/LBody``
        owns the item's line MCIDs. An item indented past the one before it
        starts a sub-list *inside* that item's ``/LBody``, which is where
        ISO 32000-1 puts a nested list -- flattening it would tell a reader the
        sub-items are siblings of the item they belong to. Returns the marks
        ``(start, end, "LBody", mcid)`` for every line, or ``None`` if empty.
        """
        struct_root, struct_ref = self._ensure_struct_tree_root()
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            raise PdfValidationException("Page dictionary is unavailable.")
        page_ref = self._page_ref_for_structure(page_index)
        parent_array = self._parent_tree_array_for_page(struct_root, page)

        l_elem = PdfDictionary(
            {
                PdfName("Type"): PdfName("StructElem"),
                PdfName("S"): PdfName("L"),
                PdfName("P"): struct_ref,
                PdfName("Pg"): page_ref,
            }
        )
        l_ref = self._cos_doc.register_object(l_elem)

        marks: list[tuple[int, int, str, int]] = []
        # One frame per open list level: the /L element, its /LI children so
        # far, and the /LBody a deeper level would nest inside.
        stack: list[dict[str, Any]] = [
            {"elem": l_elem, "ref": l_ref, "kids": [], "last_body": None}
        ]

        def open_list(parent_body_ref: Any) -> None:
            nested = PdfDictionary(
                {
                    PdfName("Type"): PdfName("StructElem"),
                    PdfName("S"): PdfName("L"),
                    PdfName("P"): parent_body_ref,
                    PdfName("Pg"): page_ref,
                }
            )
            nested_ref = self._cos_doc.register_object(nested)
            stack.append(
                {"elem": nested, "ref": nested_ref, "kids": [], "last_body": None}
            )

        def close_list() -> None:
            frame = stack.pop()
            if not frame["kids"]:
                return
            frame["elem"].mapping[PdfName("K")] = PdfArray(frame["kids"])
            parent_body = stack[-1]["last_body"]
            if parent_body is not None:
                existing = parent_body.mapping.get(PdfName("K"))
                kids = (
                    list(existing.items)
                    if isinstance(existing, PdfArray)
                    else ([existing] if existing is not None else [])
                )
                kids.append(frame["ref"])
                parent_body.mapping[PdfName("K")] = PdfArray(kids)

        for item in items:
            if not item:
                continue
            depth = min(getattr(item[0], "depth", 0), len(stack) - 1 + 1)
            bullet = getattr(item[0], "bullet", None)
            while len(stack) - 1 > depth:
                close_list()
            if depth == len(stack) and stack[-1]["last_body"] is not None:
                open_list(stack[-1]["last_body_ref"])
            frame = stack[-1]
            li_elem = PdfDictionary(
                {
                    PdfName("Type"): PdfName("StructElem"),
                    PdfName("S"): PdfName("LI"),
                    PdfName("P"): frame["ref"],
                    PdfName("Pg"): page_ref,
                }
            )
            li_ref = self._cos_doc.register_object(li_elem)
            lbody_elem = PdfDictionary(
                {
                    PdfName("Type"): PdfName("StructElem"),
                    PdfName("S"): PdfName("LBody"),
                    PdfName("P"): li_ref,
                    PdfName("Pg"): page_ref,
                }
            )
            lbody_ref = self._cos_doc.register_object(lbody_elem)
            mcids: list[int] = []
            for line in item:
                mcid = len(parent_array.items)
                parent_array.items.append(lbody_ref)
                mcids.append(mcid)
                marks.append((line.start, line.end, "LBody", mcid))
            lbody_elem.mapping[PdfName("K")] = (
                PdfNumber(mcids[0])
                if len(mcids) == 1
                else PdfArray([PdfNumber(m) for m in mcids])
            )
            if bullet is not None:
                lbl_elem = PdfDictionary(
                    {
                        PdfName("Type"): PdfName("StructElem"),
                        PdfName("S"): PdfName("Lbl"),
                        PdfName("P"): li_ref,
                        PdfName("Pg"): page_ref,
                    }
                )
                lbl_ref = self._cos_doc.register_object(lbl_elem)
                lbl_mcid = len(parent_array.items)
                parent_array.items.append(lbl_ref)
                lbl_elem.mapping[PdfName("K")] = PdfNumber(lbl_mcid)
                marks.append((bullet.start, bullet.end, "Lbl", lbl_mcid))
                li_elem.mapping[PdfName("K")] = PdfArray([lbl_ref, lbody_ref])
            else:
                li_elem.mapping[PdfName("K")] = lbody_ref
            frame["kids"].append(li_ref)
            frame["last_body"] = lbody_elem
            frame["last_body_ref"] = lbody_ref

        while len(stack) > 1:
            close_list()
        root_frame = stack[0]
        if not root_frame["kids"]:
            return None
        l_elem.mapping[PdfName("K")] = PdfArray(root_frame["kids"])
        self._append_struct_root_kid(struct_root, l_ref)
        return marks

    def _register_authored_list(
        self,
        items: Sequence[Mapping[str, Any]],
        *,
        numbering_for: Callable[[int], str | None] | None = None,
    ) -> list[dict[str, Any]] | None:
        """Build a nested ``/L`` → ``/LI`` → ``/Lbl``/``/LBody`` for new content.

        The sibling of :meth:`_register_list_marked_content`, which re-tags
        content already on the page by byte range. This one is for content about
        to be *written*: each item says its ``depth``, whether it has a
        ``label`` (and on which page), and which page each of its lines will
        land on, and gets back the marked-content ids to wrap those fragments
        with.

        A marked-content id belongs to the page it is on, so an item -- or a
        whole list -- continuing onto the next page names the ids that are not
        on its own element's page with marked-content references (14.7.4.3),
        exactly as :meth:`_register_spanning_marked_content` does for a
        paragraph. A list broken over three pages is still one list.

        *numbering_for* answers, per depth, the ``/ListNumbering`` of Table 345
        -- ``Decimal``, ``LowerAlpha``, ``Disc`` and the rest -- or ``None`` for
        a marker no standard value describes. It is what tells a reader that
        cannot see the glyphs whether the list is ordered.

        Returns one dict per item, ``{"label": mcid | None, "lines": [mcid]}``,
        in the order the items were given.
        """
        if not items:
            return None
        struct_root, struct_ref = self._ensure_struct_tree_root()

        def page_ref(index: int) -> Any:
            if not isinstance(self._get_page_dict(index), PdfDictionary):
                raise PdfValidationException("Page dictionary is unavailable.")
            return self._page_ref_for_structure(index)

        def parents(index: int) -> PdfArray:
            page = self._get_page_dict(index)
            if not isinstance(page, PdfDictionary):
                raise PdfValidationException("Page dictionary is unavailable.")
            return self._parent_tree_array_for_page(struct_root, page)

        def element(kind: str, parent: Any, index: int) -> tuple[PdfDictionary, Any]:
            elem = PdfDictionary(
                {
                    PdfName("Type"): PdfName("StructElem"),
                    PdfName("S"): PdfName(kind),
                    PdfName("P"): parent,
                    PdfName("Pg"): page_ref(index),
                }
            )
            return elem, self._cos_doc.register_object(elem)

        def claim(owner_ref: Any, owner_page: int, index: int) -> tuple[int, Any]:
            """One id on page *index* for *owner_ref*: a number, or an ``/MCR``."""
            array = parents(index)
            mcid = len(array.items)
            array.items.append(owner_ref)
            if index == owner_page:
                return mcid, PdfNumber(mcid)
            return mcid, PdfDictionary(
                {
                    PdfName("Type"): PdfName("MCR"),
                    PdfName("Pg"): page_ref(index),
                    PdfName("MCID"): PdfNumber(mcid),
                }
            )

        def numbering(elem: PdfDictionary, depth: int) -> None:
            value = numbering_for(depth) if numbering_for is not None else None
            if not value:
                return
            elem.mapping[PdfName("A")] = PdfDictionary(
                {
                    PdfName("O"): PdfName("List"),
                    PdfName("ListNumbering"): PdfName(value),
                }
            )

        def first_page_of(item: Mapping[str, Any], fallback: int) -> int:
            label = item.get("label")
            if label is not None:
                return int(label)
            lines = item.get("lines") or ()
            return int(lines[0]) if lines else fallback

        start_page = first_page_of(items[0], 0)
        root, root_ref = element("L", struct_ref, start_page)
        numbering(root, 0)
        # One frame per open depth: the /L it is, the /LI kids collected so far,
        # and the /LBody (with its reference) a deeper list nests inside.
        stack: list[dict[str, Any]] = [
            {"elem": root, "ref": root_ref, "kids": [], "body": None, "body_ref": None}
        ]
        marks: list[dict[str, Any]] = []

        def close() -> None:
            frame = stack.pop()
            if not frame["kids"]:
                return
            frame["elem"].mapping[PdfName("K")] = PdfArray(frame["kids"])
            parent_body = stack[-1]["body"]
            if parent_body is not None:
                _append_kid(parent_body, frame["ref"])

        for item in items:
            depth = max(0, int(item.get("depth", 0)))
            while len(stack) - 1 > depth:
                close()
            while len(stack) - 1 < depth and stack[-1]["body_ref"] is not None:
                nested, nested_ref = element(
                    "L", stack[-1]["body_ref"], first_page_of(item, start_page)
                )
                numbering(nested, len(stack))
                stack.append(
                    {
                        "elem": nested,
                        "ref": nested_ref,
                        "kids": [],
                        "body": None,
                        "body_ref": None,
                    }
                )
            frame = stack[-1]

            line_pages = [int(page) for page in item.get("lines", ())]
            label_page = item.get("label")
            own_page = first_page_of(item, start_page)
            list_item, list_item_ref = element("LI", frame["ref"], own_page)
            kids: list[Any] = []
            label_mcid: int | None = None
            if label_page is not None:
                label, label_ref = element("Lbl", list_item_ref, int(label_page))
                label_mcid, kid = claim(label_ref, int(label_page), int(label_page))
                label.mapping[PdfName("K")] = kid
                kids.append(label_ref)
            body_page = line_pages[0] if line_pages else own_page
            body, body_ref = element("LBody", list_item_ref, body_page)
            body_kids: list[Any] = []
            line_mcids: list[int] = []
            for page in line_pages:
                mcid, kid = claim(body_ref, body_page, page)
                line_mcids.append(mcid)
                body_kids.append(kid)
            if body_kids:
                body.mapping[PdfName("K")] = (
                    body_kids[0] if len(body_kids) == 1 else PdfArray(body_kids)
                )
            kids.append(body_ref)
            list_item.mapping[PdfName("K")] = (
                kids[0] if len(kids) == 1 else PdfArray(kids)
            )
            frame["kids"].append(list_item_ref)
            frame["body"] = body
            frame["body_ref"] = body_ref
            marks.append({"label": label_mcid, "lines": line_mcids})

        while len(stack) > 1:
            close()
        if not stack[0]["kids"]:
            return None
        root.mapping[PdfName("K")] = PdfArray(stack[0]["kids"])
        self._append_struct_root_kid(struct_root, root_ref)
        return marks

    def _register_table_marked_content(
        self, page_index: int, rows: list[list[Any]]
    ) -> list[tuple[int, int, str, int]] | None:
        """Build a nested ``/Table`` → ``/TR`` → ``/TD`` structure for *rows*.

        Each row is a ``/TR`` and each cell a ``/TD`` owning that cell's MCID.
        A cell that covers several columns gets a ``/ColSpan``, and a column a
        row leaves blank gets a ``/TD`` with no content -- a table read by a
        screen reader has to have a cell in every column, or the columns after
        the gap shift left and the row means something else. Returns the marks
        ``(start, end, "TD", mcid)`` for every cell, or ``None`` if empty.
        """
        struct_root, struct_ref = self._ensure_struct_tree_root()
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            raise PdfValidationException("Page dictionary is unavailable.")
        page_ref = self._page_ref_for_structure(page_index)
        parent_array = self._parent_tree_array_for_page(struct_root, page)

        def struct_elem(tag: str, parent: Any) -> tuple[PdfDictionary, Any]:
            elem = PdfDictionary(
                {
                    PdfName("Type"): PdfName("StructElem"),
                    PdfName("S"): PdfName(tag),
                    PdfName("P"): parent,
                    PdfName("Pg"): page_ref,
                }
            )
            return elem, self._cos_doc.register_object(elem)

        table_elem, table_ref = struct_elem("Table", struct_ref)
        tr_refs: list[Any] = []
        marks: list[tuple[int, int, str, int]] = []
        columns = max(
            (cell.column + cell.span for row in rows for cell in row), default=0
        )
        for row in rows:
            if not row:
                continue
            tr_elem, tr_ref = struct_elem("TR", table_ref)
            td_refs: list[Any] = []
            next_column = 0
            for cell in row:
                for _ in range(next_column, cell.column):
                    blank_elem, blank_ref = struct_elem("TD", tr_ref)
                    del blank_elem  # an empty cell holds no marked content
                    td_refs.append(blank_ref)
                td_elem, td_ref = struct_elem("TD", tr_ref)
                if cell.span > 1:
                    td_elem.mapping[PdfName("ColSpan")] = PdfNumber(cell.span)
                mcid = len(parent_array.items)
                parent_array.items.append(td_ref)
                td_elem.mapping[PdfName("K")] = PdfNumber(mcid)
                marks.append((cell.start, cell.end, "TD", mcid))
                td_refs.append(td_ref)
                next_column = cell.column + cell.span
            for _ in range(next_column, columns):
                blank_elem, blank_ref = struct_elem("TD", tr_ref)
                del blank_elem
                td_refs.append(blank_ref)
            tr_elem.mapping[PdfName("K")] = PdfArray(td_refs)
            tr_refs.append(tr_ref)

        if not tr_refs:
            return None
        table_elem.mapping[PdfName("K")] = PdfArray(tr_refs)
        self._append_struct_root_kid(struct_root, table_ref)
        return marks

    def auto_tag(
        self,
        image_alt: str | Callable[[str], str] | None = "Image",
    ) -> int:
        """Heuristically tag existing page content into the structure tree.

        Text objects (``BT`` ... ``ET``) and image paints (``/Name Do``) are
        located with their page position, sorted into reading order
        (top-to-bottom, then left-to-right) and grouped: consecutive body-text
        lines of similar size and spacing collapse into one ``/P`` paragraph
        (spanning several marked-content sequences), while a dominant-size line
        becomes an ``/H1`` and each image becomes a ``/Figure`` with ``/Alt``.
        Every group is linked through the page ``/StructParents`` and the
        ``/StructTreeRoot /ParentTree``.  Pages that already carry marked content
        are skipped.  Returns the number of structure elements created.

        ``image_alt`` controls the figure alternate text: a string used for
        every image, a callable mapping an image's resource name to its alt
        text, or ``None`` to leave images untagged (text only).  Image alt text
        cannot be inferred, so the default placeholder needs human review.

        This is a heuristic aid -- reading order is geometric and paragraph
        grouping is proximity-based (it cannot see columns, lists or tables) --
        so the result is a real (if coarse) tag tree, not certified accessibility.
        """
        self._ensure_not_disposed()
        if self._cos_doc is None:
            raise AsposePdfException(
                "auto_tag requires a document loaded from file or bytes."
            )
        if self.encrypted:
            raise AsposePdfException("Decrypt the document before auto-tagging.")
        total = 0
        for index in range(len(self.pages)):
            total += self._auto_tag_page(index, image_alt)
        if total:
            logger.info("Auto-tagged %d structure element(s).", total)
        return total

    def _auto_tag_page(
        self,
        page_index: int,
        image_alt: str | Callable[[str], str] | None,
    ) -> int:
        from .auto_tag import (
            TextObject,
            build_tagged_content,
            choose_tags,
            detect_columns,
            detect_tables,
            find_layout_elements,
            group_rows,
            has_marked_content,
        )

        try:
            content = self.get_page_content(page_index)
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return 0
        if not content or has_marked_content(
            content,
            limits=self._load_limits,
            budget=self._load_budget,
        ):
            return 0

        elements = find_layout_elements(
            content,
            limits=self._load_limits,
            budget=self._load_budget,
        )
        # Tag text objects (P vs H1) by font size, reusing the shared heuristic.
        text_elems = [e for e in elements if e.kind == "text"]
        text_tags = choose_tags(
            [TextObject(e.start, e.end, e.font_size, e.text_length) for e in text_elems]
        )
        for elem, tag in zip(text_elems, text_tags):
            elem.tag = tag
        # Tag image XObjects as figures (form XObjects and untagged text drop out).
        if image_alt is not None:
            image_names = self._image_xobject_names(page_index)
            if image_names:
                for elem in elements:
                    if (
                        elem.kind == "xobject"
                        and elem.name is not None
                        and elem.name.lstrip("/") in image_names
                    ):
                        elem.tag = "Figure"
                        elem.alt = self._figure_alt(image_alt, elem.name)

        tagged = [e for e in elements if e.tag is not None]
        if not tagged:
            return 0
        # Split into column bands first so a multi-column page is read
        # column-by-column; within each band, pull out aligned tables and hand
        # the remaining flow to paragraph/list structuring.
        marks: list[tuple[int, int, str, int]] = []
        created = 0
        for column in detect_columns(tagged):
            for seg_kind, seg_rows in detect_tables(group_rows(column)):
                if seg_kind == "table":
                    table_marks = self._register_table_marked_content(
                        page_index, seg_rows
                    )
                    if table_marks:
                        marks.extend(table_marks)
                        created += 1
                else:
                    flow = [e for row in seg_rows for e in row]
                    c, m = self._emit_flow_groups(page_index, flow)
                    created += c
                    marks.extend(m)
        if not marks:
            return 0
        self._set_page_content(page_index, build_tagged_content(content, marks))
        return created

    def _emit_flow_groups(
        self, page_index: int, flow: list[Any]
    ) -> tuple[int, list[tuple[int, int, str, int]]]:
        """Structure non-table *flow* elements into paragraphs, headings, lists.

        Returns ``(created, marks)``: consecutive list-item paragraphs collapse
        into one nested ``/L``; every other paragraph/heading/figure is a single
        flat structure element.
        """
        from .auto_tag import (
            assign_list_depths,
            attach_image_bullets,
            group_into_paragraphs,
            is_list_item,
        )

        # A drawn marker has to be paired with its line before grouping, or the
        # image becomes a standalone /Figure between loose paragraphs.
        attach_image_bullets(flow)
        bullets = {id(e.bullet) for e in flow if e.bullet is not None}
        groups = group_into_paragraphs(
            [e for e in flow if id(e) not in bullets]
        )
        marks: list[tuple[int, int, str, int]] = []
        created = 0
        i, total = 0, len(groups)
        while i < total:
            if is_list_item(groups[i]):
                run = [groups[i]]
                j = i + 1
                while j < total and is_list_item(groups[j]):
                    run.append(groups[j])
                    j += 1
                if len(run) >= 2:
                    assign_list_depths(run)
                    item_marks = self._register_list_marked_content(page_index, run)
                    if item_marks:
                        marks.extend(item_marks)
                        created += 1
                    i = j
                    continue
            group = groups[i]
            i += 1
            registered = self._register_grouped_marked_content(
                page_index, group[0].tag, len(group), alt=group[0].alt
            )
            if registered is None:
                continue
            tag_name, mcids = registered
            for elem, mcid in zip(group, mcids):
                marks.append((elem.start, elem.end, tag_name, mcid))
            created += 1
        return created, marks

    def _figure_alt(
        self, image_alt: str | Callable[[str], str], name: str
    ) -> str:
        if callable(image_alt):
            try:
                return str(image_alt(name.lstrip("/")))
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                return "Image"
        return str(image_alt)

    def _image_xobject_names(self, page_index: int) -> set[str]:
        """Return the names of image (not form) XObjects in a page's resources."""
        names: set[str] = set()
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            return names
        resources = self._resolve_resources_cos(page)
        if not isinstance(resources, PdfDictionary):
            return names
        xobjects = self._resolve(resources.mapping.get(PdfName("XObject")))
        if not isinstance(xobjects, PdfDictionary):
            return names
        for key, value in xobjects.mapping.items():
            obj = self._resolve(value)
            if isinstance(obj, PdfStream):
                subtype = self._resolve(obj.mapping.get(PdfName("Subtype")))
                if isinstance(subtype, PdfName) and subtype.name.lstrip("/") == "Image":
                    names.add(key.name.lstrip("/"))
        return names

    #: How a page's content is fitted to a new sheet. ``fit`` keeps the aspect
    #: ratio and leaves a margin on the long side; ``fill`` keeps it and lets
    #: the content run past the short side; ``stretch`` scales the two axes
    #: apart so the content fills the sheet exactly.
    RESIZE_MODES = ("fit", "fill", "stretch")

    #: Annotation entries that are geometry in default user space, and how to
    #: read each one: a rectangle, a run of ``x y`` points, a list of such runs,
    #: or the four **distances** of a difference rectangle (Table 164's ``/RD``,
    #: which insets a rectangle rather than naming a point in it).
    _ANNOTATION_GEOMETRY: ClassVar[dict[str, str]] = {
        "Rect": "rect",
        "QuadPoints": "points",
        "Vertices": "points",
        "L": "points",
        "CL": "points",
        "InkList": "point-lists",
        "RD": "insets",
    }

    def scale_page_content(
        self,
        page_index: int,
        sx: float,
        sy: float | None = None,
        *,
        dx: float = 0.0,
        dy: float = 0.0,
        scale_boxes: bool = False,
    ) -> None:
        """Multiply everything the page draws by ``(sx, sy)``, then move it.

        The page's own operators are not rewritten: the whole content stream is
        put inside one ``q`` ... ``Q`` with the matrix at the top, which is both
        cheaper and exact (see
        :func:`.content_isolation.wrap_in_force`). Its **annotations** are moved
        with it -- a rectangle, the points of a markup or a shape, an ink
        stroke, and the insets of a ``/RD`` -- because an appearance stream is
        fitted to its ``/Rect`` by the reader (12.5.5), so the rectangle is what
        carries the appearance along.

        With *scale_boxes* the five page boxes are transformed too. Without it
        they are left alone, which is what shrinking content inside the sheet it
        is already on wants.

        Raises
        ------
        PdfValidationException
            If a factor is not a positive finite number, or the page's content
            carries a ``Q`` that would restore the transform away -- a page that
            cannot be wrapped without changing how it draws.
        """
        from .content_authoring import format_number
        from .content_isolation import wrap_in_force

        self._ensure_not_disposed()
        self._validate_page_index(page_index)
        factor_x = _positive_factor(sx, "sx")
        factor_y = factor_x if sy is None else _positive_factor(sy, "sy")
        shift_x = _finite_number(dx, "dx")
        shift_y = _finite_number(dy, "dy")
        if (factor_x, factor_y, shift_x, shift_y) == (1.0, 1.0, 0.0, 0.0):
            return  # the identity: nothing to say and nothing to rewrite

        content = self.get_page_content(page_index)
        matrix = " ".join(
            format_number(value)
            for value in (factor_x, 0.0, 0.0, factor_y, shift_x, shift_y)
        )
        if content:
            wrapped = wrap_in_force(
                content,
                (matrix + " cm").encode("ascii"),
                budget=self._load_budget,
            )
            if wrapped is None:
                operation = "translated" if factor_x == factor_y == 1.0 else "scaled"
                raise PdfValidationException(
                    f"The content of page {page_index + 1} cannot be {operation}: it "
                    "restores a graphics state it never saved, so putting a "
                    "transform around it would change how the page itself "
                    "draws."
                )
            self._load_budget.check(
                len(wrapped), "max_content_stream_bytes", "transformed page content"
            )
            self._set_page_content(page_index, wrapped)

        def place(x: float, y: float) -> tuple[float, float]:
            return factor_x * x + shift_x, factor_y * y + shift_y

        if scale_boxes:
            media = self._page_media_box(page_index)
            if media is not None:
                x0, y0 = place(media[0], media[1])
                x1, y1 = place(media[2], media[3])
                self.set_page_media_box(page_index, (x0, y0, x1, y1))
            page = self._get_page_dict(page_index)
            if isinstance(page, PdfDictionary):
                for name in ("CropBox", *self._PRODUCTION_BOXES):
                    self._scale_number_array(
                        page, name, "rect", factor_x, factor_y, shift_x, shift_y
                    )
        self._scale_page_annotations(
            page_index, factor_x, factor_y, shift_x, shift_y
        )
        for key, matrix in self._image_matrix_map.items():
            if key[0] == page_index:
                a, b, c, d, e, f = matrix
                self._image_matrix_map[key] = (
                    factor_x * a, factor_y * b, factor_x * c, factor_y * d,
                    factor_x * e + shift_x, factor_y * f + shift_y,
                )
        for key, (x, y, width, height) in self._image_rect_map.items():
            if key[0] == page_index:
                self._image_rect_map[key] = (
                    factor_x * x + shift_x, factor_y * y + shift_y,
                    factor_x * width, factor_y * height,
                )
        self._extracted_text = None

    def _scale_page_annotations(
        self, page_index: int, sx: float, sy: float, dx: float, dy: float
    ) -> None:
        """Move every annotation on a page with the content it annotates."""
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            return
        annots = self._resolve(page.mapping.get(PdfName("Annots")))
        if not isinstance(annots, PdfArray):
            return
        for reference in annots.items:
            annotation = self._resolve(reference)
            if not isinstance(annotation, PdfDictionary):
                continue
            for name, kind in self._ANNOTATION_GEOMETRY.items():
                self._scale_number_array(annotation, name, kind, sx, sy, dx, dy)

    def _scale_number_array(
        self,
        owner: PdfDictionary,
        name: str,
        kind: str,
        sx: float,
        sy: float,
        dx: float,
        dy: float,
    ) -> None:
        """Transform one geometry entry of *owner*, if it has a usable one.

        An entry that is not the numbers it should be is left exactly as it is:
        a damaged annotation is not this operation's to repair, and a guess at
        what it meant would move something to the wrong place.
        """
        value = self._resolve(owner.mapping.get(PdfName(name)))
        if value is None:
            return
        if kind == "point-lists":
            if not isinstance(value, PdfArray):
                return
            for index, entry in enumerate(value.items):
                resolved = self._resolve(entry)
                if isinstance(resolved, PdfArray):
                    scaled = self._scaled_numbers(
                        resolved, "points", sx, sy, dx, dy
                    )
                    if scaled is not None:
                        value.items[index] = scaled
            return
        if not isinstance(value, PdfArray):
            return
        scaled = self._scaled_numbers(value, kind, sx, sy, dx, dy)
        if scaled is not None:
            owner.mapping[PdfName(name)] = scaled

    def _scaled_numbers(
        self, array: PdfArray, kind: str, sx: float, sy: float, dx: float, dy: float
    ) -> PdfArray | None:
        """*array* transformed, or ``None`` when it is not the geometry it claims."""
        numbers: list[float] = []
        for item in array.items:
            number = self._pdf_number(item)
            if number is None:
                return None
            numbers.append(number)
        if kind == "rect":
            if len(numbers) != 4:
                return None
            out = [
                sx * numbers[0] + dx,
                sy * numbers[1] + dy,
                sx * numbers[2] + dx,
                sy * numbers[3] + dy,
            ]
        elif kind == "insets":
            # Distances, not points: an inset scales but is never shifted.
            if len(numbers) != 4:
                return None
            out = [sx * numbers[0], sy * numbers[1], sx * numbers[2], sy * numbers[3]]
        else:
            if not numbers or len(numbers) % 2:
                return None
            out = []
            for index in range(0, len(numbers), 2):
                out.append(sx * numbers[index] + dx)
                out.append(sy * numbers[index + 1] + dy)
        return PdfArray([PdfNumber(value) for value in out])

    def resize_page(
        self,
        page_index: int,
        width: float,
        height: float,
        *,
        mode: str = "fit",
    ) -> None:
        """Give the page a new sheet size and scale its content onto it.

        Where :meth:`set_page_media_box` changes the sheet and leaves the
        drawing where it was -- so a smaller sheet crops it and a larger one
        pads it -- this scales the drawing with the sheet. The content is
        **centred**: a ``fit`` onto a sheet of another shape leaves an even
        margin on the long side rather than pinning the content to a corner.

        The sheet keeps its origin, as the ``size`` setter does, and the crop and
        production boxes travel with the content. A page whose media box is
        unusable is measured as US Letter, which is the size everything else in
        the package reads for one.
        """
        self._ensure_not_disposed()
        self._validate_page_index(page_index)
        if mode not in self.RESIZE_MODES:
            raise PdfValidationException(
                "mode is one of: " + ", ".join(self.RESIZE_MODES)
            )
        target_width = _positive_factor(width, "width")
        target_height = _positive_factor(height, "height")
        # A page whose media box is unusable -- missing, malformed, or without
        # area -- is measured as US Letter here, which is what ``rect`` and the
        # renderer already answer for one, so a resize scales from the sheet the
        # rest of the package believes it is on.
        x0, y0, x1, y1 = self._page_media_box(page_index) or DEFAULT_MEDIA_BOX
        current_width = x1 - x0
        current_height = y1 - y0
        ratio_x = target_width / current_width
        ratio_y = target_height / current_height
        if mode == "fit":
            sx = sy = min(ratio_x, ratio_y)
        elif mode == "fill":
            sx = sy = max(ratio_x, ratio_y)
        else:
            sx, sy = ratio_x, ratio_y
        # Centre what is left over, measured from the sheet's own origin.
        dx = x0 * (1.0 - sx) + (target_width - sx * current_width) / 2.0
        dy = y0 * (1.0 - sy) + (target_height - sy * current_height) / 2.0
        self.scale_page_content(
            page_index, sx, sy, dx=dx, dy=dy, scale_boxes=True
        )
        self.set_page_media_box(
            page_index, (x0, y0, x0 + target_width, y0 + target_height)
        )

    def _set_page_content(self, page_index: int, content: bytes) -> None:
        """Replace a page's content stream(s) with a single decoded stream."""
        # A lazy page reads from its COS entry; updating it does not require
        # filling the eager cache with every other page's decoded content.
        if not (self._lazy and self._cos_doc is not None):
            self._materialize_page_contents_for_edit()
        self._ensure_cos()
        if page_index < len(self.page_contents):
            self.page_contents[page_index] = content
        page = self._get_page_dict(page_index)
        if isinstance(page, PdfDictionary):
            new_ref = self._cos_doc.register_object(
                PdfStream(content=content, mapping={})
            )
            page.mapping[PdfName("Contents")] = new_ref
        self._isolated_page_contents.pop(page_index, None)
        while len(self._content_obj_ids) < len(self.pages):
            self._content_obj_ids.append(0)
        if page_index < len(self._content_obj_ids):
            self._content_obj_ids[page_index] = 0

    def replace_text(
        self,
        search: str | re.Pattern[str],
        replacement: str,
        *,
        page_index: int | None = None,
        pages: Iterable[int] | None = None,
        case_sensitive: bool = True,
        max_count: int = 0,
        regex: bool = False,
        font: FontDescriptor | bytes | bytearray | str | Path | None = None,
        layout: TextLayoutOptions | None = None,
    ) -> int:
        """Replace existing text in simple page-content text-showing operands.

        This edits literal and hex string operands used by ``Tj``, ``'``, ``"``
        and individual string elements inside ``TJ`` arrays. A phrase split
        across several ``TJ`` elements or across consecutive show operators (e.g.
        two adjacent ``Tj``) is matched and rewritten across the boundary; it
        does not perform layout reflow. Returns the number of replacements made.

        A replacement that contains right-to-left or complex-script characters is
        shaped (HarfBuzz + Unicode bidi) instead of encoded code-for-code: it is
        reused in the run's own embedded font when that font already carries every
        shaped glyph, otherwise a shaping-capable ``font`` is embedded and the
        replacement drawn at the match position. Reshaping needs the optional
        ``text-layout`` extra; without a usable path the edit raises rather than
        emit misshaped glyphs.

        With ``regex=True`` -- or a compiled :class:`re.Pattern` as *search*,
        which needs no flag -- the search is a regular expression and
        *replacement* is a template whose ``\\1`` and ``\\g<name>`` expand to
        what each match captured. The pattern is matched against one logical run
        at a time, so ``^``/``$`` anchor to the run and not to a line.
        """
        self._ensure_not_disposed()
        if not isinstance(replacement, str):
            raise TypeError("replacement must be a string")
        max_count = int(max_count)
        if max_count < 0:
            raise ValueError("max_count must be greater than or equal to zero")

        from aspose_pdf.text_layout import TextLayoutOptions

        from .text_edit import Reshaper, prepare_search
        from .text_layout import needs_shaping

        search = prepare_search(
            search, regex=regex, case_sensitive=case_sensitive
        )
        if isinstance(search, str) and search == "":
            raise ValueError("search must not be empty")

        if layout is not None and not isinstance(layout, TextLayoutOptions):
            raise TypeError("layout must be a TextLayoutOptions instance or None")
        wants_reshape = needs_shaping(replacement)
        author_layout = layout if layout is not None else TextLayoutOptions()

        if page_index is not None and pages is not None:
            raise PdfValidationException(
                "page_index and pages cannot be used together. "
                "Use page_index for a single page or pages for multiple pages."
            )

        self._materialize_page_contents_for_edit()
        if page_index is not None:
            self._validate_page_index(page_index)
            indices = (page_index,)
        elif pages is not None:
            # pages is already an _EngineSelection from the decorator
            # Iterate over it to get zero-based indices
            indices = tuple(pages)
        else:
            indices = range(len(self.pages))

        total = 0
        metric_cache: dict[int, Any] = {}
        codec_cache: dict[int, Any] = {}
        for index in indices:
            remaining = 0 if max_count == 0 else max_count - total
            if max_count and remaining <= 0:
                break
            content = (
                self.page_contents[index] if index < len(self.page_contents) else b""
            )
            metric_for_name = self._build_simple_font_metrics(
                index,
                shared_cache=metric_cache,
            )
            codec_for_name = self._build_text_codecs(
                index,
                metric_for_name=metric_for_name,
                shared_cache=codec_cache,
            )
            reshaper = (
                Reshaper(can_author=font is not None, budget=self._load_budget)
                if wants_reshape
                else None
            )
            updated, count = replace_text_in_content(
                content,
                search,
                replacement,
                case_sensitive=case_sensitive,
                max_count=remaining,
                codec_for_name=codec_for_name,
                metric_for_name=metric_for_name,
                reshaper=reshaper,
                limits=self._load_limits,
                budget=self._load_budget,
            )
            if count:
                self._set_page_content(index, updated)
                total += count
                if reshaper is not None:
                    self._author_reshaped_runs(index, reshaper, font, author_layout)

            remaining = 0 if max_count == 0 else max_count - total
            if max_count and remaining <= 0:
                continue

            def edit_form(form_content: bytes, resources: Any, limit: int):
                metric = self._build_simple_font_metrics(
                    index,
                    shared_cache=metric_cache,
                    resources=resources,
                )
                codec = self._build_text_codecs(
                    index,
                    metric_for_name=metric,
                    shared_cache=codec_cache,
                    resources=resources,
                )
                form_reshaper = (
                    Reshaper(can_author=False, budget=self._load_budget)
                    if wants_reshape
                    else None
                )
                form_updated, form_count = replace_text_in_content(
                    form_content,
                    search,
                    replacement,
                    case_sensitive=case_sensitive,
                    max_count=limit,
                    codec_for_name=codec,
                    metric_for_name=metric,
                    reshaper=form_reshaper,
                    limits=self._load_limits,
                    budget=self._load_budget,
                )
                return form_updated, form_count, resources

            total += self._edit_page_form_xobjects(
                index,
                updated,
                edit_form,
                remaining,
            )

        if total:
            self._extracted_text = None
        return total

    def _author_reshaped_runs(
        self,
        page_index: int,
        reshaper: Any,
        font: Any,
        layout: TextLayoutOptions,
    ) -> None:
        """Draw the shaped replacements the edit deferred to the author branch.

        Each request carries the matched run's text-rendering matrix (validated
        upright and uniformly scaled) and the target pen in that run's text
        space, so the shaped glyphs land at the removed text's baseline.
        """
        for request in reshaper.author_requests:
            a, _b, _c, _d, e, f = request.origin_trm
            self.add_text_to_page(
                page_index,
                request.text,
                a * request.pen_x + e,
                a * request.pen_y + f,
                font_size=request.size * a,
                font=font,
                layout=layout,
                color=(0.0, 0.0, 0.0),
            )

    def redact_text(
        self,
        search: str | re.Pattern[str],
        *,
        page_index: int | None = None,
        pages: Iterable[int] | None = None,
        case_sensitive: bool = True,
        max_count: int = 0,
        regex: bool = False,
        overlay: bool = False,
        overlay_color: tuple = (0.0, 0.0, 0.0),
        overlay_text: str | None = None,
        overlay_text_alignment: str | None = None,
        overlay_text_repeat: bool = False,
    ) -> int:
        """Remove existing text from simple page-content text-showing operands.

        When *overlay* is true, a filled rectangle (``overlay_color``, a
        DeviceRGB triple of 0..1, default black) is drawn over each removed
        run's location -- the classic redaction bar. Simple single-byte fonts
        and composite (Type0) fonts are tracked: Identity-H/V (the code is the
        CID), embedded Encoding CMaps, and bundled Adobe predefined CMaps, with
        match text from ToUnicode, Adobe collection data, or a reconstructed
        CIDFontType2 cmap. Vertical fonts use /W2 and /DW2. The bar is cosmetic:
        text is already removed, so an unresolved run is left unmarked.

        If *overlay_text* is provided, the specified text is drawn on top of
        each redacted area. The *overlay_text_alignment* parameter controls
        the horizontal alignment of the overlay text (LEFT, CENTER, RIGHT).

        A match disables incremental writes. Full saves discard unreachable
        objects, including replaced streams and old object-stream storage.
        Alternate text attached to edited runs is removed; unsafe structure
        mappings and unsupported form metadata raise instead of retaining it.

        With ``regex=True`` -- or a compiled :class:`re.Pattern` as *search* --
        the search is a regular expression, which is what redacting a shape
        rather than a phrase needs: an account number, a date, a card. The
        overlay bars are placed from the same spans the removal used, so they
        land on the text that went.
        """
        self._ensure_not_disposed()
        from .text_edit import prepare_search

        search = prepare_search(
            search, regex=regex, case_sensitive=case_sensitive
        )
        if isinstance(search, str) and search == "":
            raise ValueError("search must not be empty")
        max_count = int(max_count)
        if max_count < 0:
            raise ValueError("max_count must be greater than or equal to zero")

        if page_index is not None and pages is not None:
            raise PdfValidationException(
                "page_index and pages cannot be used together. "
                "Use page_index for a single page or pages for multiple pages."
            )

        self._materialize_page_contents_for_edit()
        if page_index is not None:
            self._validate_page_index(page_index)
            indices = (page_index,)
        elif pages is not None:
            # pages is already an _EngineSelection from the decorator
            # Iterate over it to get zero-based indices
            indices = tuple(pages)
        else:
            indices = range(len(self.pages))

        total = 0
        metric_cache: dict[int, Any] = {}
        codec_cache: dict[int, Any] = {}
        for index in indices:
            remaining = 0 if max_count == 0 else max_count - total
            if max_count and remaining <= 0:
                break
            content = (
                self.page_contents[index] if index < len(self.page_contents) else b""
            )
            metric_for_name = self._build_simple_font_metrics(
                index,
                shared_cache=metric_cache,
            )
            codec_for_name = self._build_text_codecs(
                index,
                metric_for_name=metric_for_name,
                shared_cache=codec_cache,
            )
            page = self._get_page_dict(index)
            resources = self._resolve_resources_cos(page) if page is not None else None
            context = self._redaction_context(resources)
            quads = []
            if overlay:
                from .text_locate import locate_matches

                quads = locate_matches(
                    content,
                    search,
                    metric_for_name,
                    case_sensitive=case_sensitive,
                    max_count=remaining,
                    limits=self._load_limits,
                    budget=self._load_budget,
                )
            updated, count = redact_text_in_content(
                content,
                search,
                case_sensitive=case_sensitive,
                max_count=remaining,
                codec_for_name=codec_for_name,
                metric_for_name=metric_for_name,
                limits=self._load_limits,
                budget=self._load_budget,
                context=context,
            )
            if count:
                self._mark_text_redacted()
                cleaned_resources = self._finish_redaction(page, resources, context)
                if isinstance(page, PdfDictionary) and cleaned_resources is not resources:
                    page.mapping[PdfName("Resources")] = cleaned_resources
                if overlay and quads:
                    # The quads are in default user space, so the bars have to
                    # be drawn in the initial state, not in whatever the page's
                    # content left behind.
                    isolation = isolation_for(updated, budget=self._load_budget)
                    if isolation.needed:
                        updated = (
                            isolation.opening + updated + b"\n" + isolation.closing
                        )
                    updated = self._append_redaction_overlay(
                        updated, quads, overlay_color, overlay_text, overlay_text_alignment, overlay_text_repeat
                    )
                self._set_page_content(index, updated)
                total += count

            remaining = 0 if max_count == 0 else max_count - total
            if max_count and remaining <= 0:
                continue

            def edit_form(form_content: bytes, resources: Any, limit: int):
                metric = self._build_simple_font_metrics(
                    index,
                    shared_cache=metric_cache,
                    resources=resources,
                )
                codec = self._build_text_codecs(
                    index,
                    metric_for_name=metric,
                    shared_cache=codec_cache,
                    resources=resources,
                )
                form_quads = []
                form_context = self._redaction_context(resources)
                if overlay:
                    from .text_locate import locate_matches

                    form_quads = locate_matches(
                        form_content,
                        search,
                        metric,
                        case_sensitive=case_sensitive,
                        max_count=limit,
                        limits=self._load_limits,
                        budget=self._load_budget,
                    )
                form_updated, form_count = redact_text_in_content(
                    form_content,
                    search,
                    case_sensitive=case_sensitive,
                    max_count=limit,
                    codec_for_name=codec,
                    metric_for_name=metric,
                    limits=self._load_limits,
                    budget=self._load_budget,
                    context=form_context,
                )
                if form_count:
                    if form_context.sanitized_properties:
                        raise PdfValidationException(
                            "Safe redaction of named alternate-text properties in "
                            "Form XObjects is not supported."
                        )
                    self._mark_text_redacted()
                    resources = self._finish_redaction(None, resources, form_context)
                if form_count and overlay and form_quads:
                    form_isolation = isolation_for(
                        form_updated,
                        budget=self._load_budget,
                    )
                    if form_isolation.needed:
                        form_updated = (
                            form_isolation.opening
                            + form_updated
                            + b"\n"
                            + form_isolation.closing
                        )
                    form_updated = self._append_redaction_overlay(
                        form_updated,
                        form_quads,
                        overlay_color,
                        overlay_text,
                        overlay_text_alignment,
                        overlay_text_repeat,
                    )
                return form_updated, form_count, resources

            total += self._edit_page_form_xobjects(
                index,
                updated,
                edit_form,
                remaining,
                redaction=True,
            )

        if total:
            self._extracted_text = None
        return total

    def _mark_text_redacted(self) -> None:
        """Prevent historical writes and detach inherited resource storage.

        A page-local cleaned resource dictionary otherwise leaves the old
        property lists and forms reachable through its parent Pages dictionary.
        Resolve every leaf before clearing the inherited entries, preserving
        resources used by pages outside the requested redaction scope.
        """
        if self._redacted:
            return
        self._redacted = True
        ancestors: dict[int, PdfDictionary] = {}
        for index in range(len(self.pages)):
            page = self._get_page_dict(index)
            if not isinstance(page, PdfDictionary):
                continue
            resources = self._resolve_resources_cos(page)
            if isinstance(resources, PdfDictionary):
                page.mapping[PdfName("Resources")] = resources
            parent = self._resolve(page.mapping.get(PdfName("Parent")))
            while isinstance(parent, PdfDictionary) and id(parent) not in ancestors:
                ancestors[id(parent)] = parent
                self._load_budget.check(
                    len(ancestors), "max_container_items", "redaction page ancestors"
                )
                parent = self._resolve(parent.mapping.get(PdfName("Parent")))
        for ancestor in ancestors.values():
            ancestor.mapping.pop(PdfName("Resources"), None)

    def _redaction_context(self, resources: Any) -> RedactionContext:
        properties = (
            self._resolve(resources.mapping.get(PdfName("Properties")))
            if isinstance(resources, PdfDictionary) else None
        )

        def resolve_property(name: str):
            if isinstance(properties, PdfDictionary):
                return self._resolve(properties.mapping.get(PdfName(name)))
            return None

        return RedactionContext(property_for_name=resolve_property)

    def _finish_redaction(
        self, owner: PdfDictionary | None, resources: Any, context: RedactionContext
    ) -> Any:
        """Remove alternate descriptions of changed runs without changing siblings."""
        if owner is not None and context.mcids:
            parents = self._tagged_existing_parent_array(owner)
            visited: set[int] = set()
            for mcid in context.mcids:
                element = (
                    self._resolve(parents.items[mcid])
                    if parents is not None and mcid < len(parents.items) else None
                )
                if (
                    (PdfName("StructParents") in owner.mapping
                     or self._tagged_struct_tree_root() is not None)
                    and not isinstance(element, PdfDictionary)
                ):
                    raise PdfValidationException(
                        "Cannot resolve structure parents for safe text redaction"
                    )
                while isinstance(element, PdfDictionary) and id(element) not in visited:
                    visited.add(id(element))
                    self._load_budget.check(
                        len(visited), "max_container_items", "redacted structure ancestors"
                    )
                    clear_alternate_text(element)
                    element = self._resolve(element.mapping.get(PdfName("P")))
        if not context.retired_properties or not isinstance(resources, PdfDictionary):
            return resources
        properties = self._resolve(resources.mapping.get(PdfName("Properties")))
        if not isinstance(properties, PdfDictionary):
            return resources
        xobjects = self._resolve(resources.mapping.get(PdfName("XObject")))
        if isinstance(xobjects, PdfDictionary):
            for name in context.invoked_xobjects:
                form = self._resolve(xobjects.mapping.get(PdfName(name)))
                if (
                    not isinstance(form, PdfStream)
                    or self._get_name(form.mapping.get(PdfName("Subtype"))) != "Form"
                ):
                    continue
                own = self._resolve(form.mapping.get(PdfName("Resources")))
                if not isinstance(own, PdfDictionary) or not own.mapping:
                    raise PdfValidationException(
                        "Cannot safely remove marked-content properties inherited "
                        "by Form XObjects"
                    )
        retired = {
            id(self._resolve(properties.mapping.get(PdfName(name))))
            for name in context.retired_properties
        }
        for name, value in properties.mapping.items():
            if (
                name.name.lstrip("/") not in context.retired_properties
                and id(self._resolve(value)) in retired
            ):
                raise PdfValidationException(
                    "Cannot safely redact aliased marked-content properties"
                )
        cleaned = PdfDictionary(dict(properties.mapping))
        for name in context.retired_properties:
            cleaned.mapping.pop(PdfName(name), None)
        result = PdfDictionary(dict(resources.mapping))
        result.mapping[PdfName("Properties")] = cleaned
        return result

    def _redact_form_metadata(
        self,
        content: bytes,
        before: PdfDictionary,
        after: PdfDictionary,
        owner: PdfDictionary | None = None,
    ) -> tuple[bytes, PdfDictionary]:
        """Clear marked-content descriptions surrounding changed form invocations."""
        from .text_edit import _apply_replacements, _lex

        old = self._resolve(before.mapping.get(PdfName("XObject")))
        new = self._resolve(after.mapping.get(PdfName("XObject")))
        if not isinstance(old, PdfDictionary) or not isinstance(new, PdfDictionary):
            return content, after
        changed = {
            name for name, ref in new.mapping.items()
            if ref is not old.mapping.get(name)
        }
        tokens = _lex(content, budget=self._load_budget)
        invocations = []
        for previous, token in pairwise(tokens):
            if token.kind == "word" and token.value == "Do" and previous.kind == "name":
                name = RedactionContext._read(
                    content, (previous.start, previous.end), self._load_budget
                )
                if name in changed:
                    invocations.append((token.start, token.end, b""))
        if not invocations:
            return content, after
        context = self._redaction_context(after)
        edits = context.metadata_edits(content, tokens, invocations, self._load_budget)
        if owner is None and context.sanitized_properties:
            raise PdfValidationException(
                "Safe redaction of named alternate-text properties in Form XObjects "
                "is not supported."
            )
        resources = self._finish_redaction(owner, after, context)
        return _apply_replacements(content, edits, budget=self._load_budget), resources

    def _edit_page_form_xobjects(
        self,
        page_index: int,
        page_content: bytes,
        editor: Callable[[bytes, Any, int], tuple[bytes, int, Any]],
        max_count: int,
        *,
        redaction: bool = False,
    ) -> int:
        """Edit reachable form streams without mutating forms shared by other pages."""
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary) or self._cos_doc is None:
            return 0
        resources = self._resolve_resources_cos(page)
        if not isinstance(resources, PdfDictionary):
            return 0
        memo: dict[tuple[int, int], tuple[Any, bool]] = {}
        cloned, count = self._edit_form_resources(
            resources,
            page_content,
            editor,
            max_count,
            memo,
            set(),
            0,
            redaction=redaction,
        )
        if cloned is not None:
            if redaction:
                updated, cloned = self._redact_form_metadata(
                    page_content, resources, cloned, page
                )
                if updated != page_content:
                    self._set_page_content(page_index, updated)
            page.mapping[PdfName("Resources")] = cloned
        return count

    def _edit_form_resources(
        self,
        resources: Any,
        content: bytes,
        editor: Callable[[bytes, Any, int], tuple[bytes, int, Any]],
        max_count: int,
        memo: dict[tuple[int, int], tuple[Any, bool]],
        active: set[tuple[int, int]],
        depth: int,
        *,
        redaction: bool = False,
    ) -> tuple[PdfDictionary | None, int]:
        """Copy and update the form references reached by ``Do`` operators."""
        from .content_stream_parser import _MAX_FORM_DEPTH

        if depth >= _MAX_FORM_DEPTH or not isinstance(resources, PdfDictionary):
            if redaction and depth >= _MAX_FORM_DEPTH:
                raise PdfValidationException("Form nesting is too deep for safe redaction")
            return None, 0
        xobjects = self._resolve(resources.mapping.get(PdfName("XObject")))
        if not isinstance(xobjects, PdfDictionary):
            return None, 0

        try:
            placements = parse_image_placements_from_content(
                content,
                limits=self._load_limits,
                budget=self._load_budget,
            )
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            if redaction:
                raise
            return None, 0

        replacements: dict[PdfName, Any] = {}
        total = 0
        for name, _matrix in placements:
            remaining = 0 if max_count == 0 else max_count - total
            if max_count and remaining <= 0:
                break
            key_name = PdfName(name)
            source_ref = xobjects.mapping.get(key_name)
            form = self._resolve(source_ref)
            if not isinstance(form, PdfStream):
                continue
            if self._get_name(form.mapping.get(PdfName("Subtype"))) != "Form":
                continue

            own_resources = self._resolve(form.mapping.get(PdfName("Resources")))
            effective_resources = (
                own_resources
                if isinstance(own_resources, PdfDictionary) and own_resources.mapping
                else resources
            )
            object_key = (
                source_ref.object_number
                if isinstance(source_ref, PdfIndirectReference)
                else id(form)
            )
            memo_key = (object_key, id(effective_resources))
            cached = memo.get(memo_key)
            if cached is not None:
                cached_ref, changed = cached
                if changed:
                    replacements[key_name] = cached_ref
                continue
            if memo_key in active:
                if redaction:
                    raise PdfValidationException("Cyclic Form XObjects prevent safe redaction")
                continue
            active.add(memo_key)
            try:
                try:
                    form_content = self._decode_cos_stream(form, source_ref)
                except PdfResourceLimitException:
                    raise
                except PDF_OPERATION_ERRORS:
                    if redaction:
                        raise
                    memo[memo_key] = (source_ref, False)
                    continue
                updated, direct_count, edited_resources = editor(
                    form_content,
                    effective_resources,
                    remaining,
                )
                nested_remaining = (
                    0 if max_count == 0 else max_count - total - direct_count
                )
                if max_count and nested_remaining <= 0:
                    nested_resources, nested_count = None, 0
                else:
                    nested_resources, nested_count = self._edit_form_resources(
                        edited_resources,
                        updated,
                        editor,
                        nested_remaining,
                        memo,
                        active,
                        depth + 1,
                        redaction=redaction,
                    )
            finally:
                active.discard(memo_key)

            count = direct_count + nested_count
            if not count:
                memo[memo_key] = (source_ref, False)
                continue

            if redaction and PdfName("StructParents") in form.mapping:
                raise PdfValidationException(
                    "Safe text redaction of tagged Form XObjects is not supported; "
                    "their structure references cannot be preserved safely."
                )

            if redaction and nested_resources is not None:
                updated, nested_resources = self._redact_form_metadata(
                    updated, edited_resources, nested_resources
                )

            mapping = dict(form.mapping)
            if redaction:
                for key in ("ActualText", "Alt", "E"):
                    mapping.pop(PdfName(key), None)
            for filter_key in ("Filter", "DecodeParms", "Length"):
                mapping.pop(PdfName(filter_key), None)
            if nested_resources is not None:
                mapping[PdfName("Resources")] = nested_resources
            elif edited_resources is not effective_resources:
                mapping[PdfName("Resources")] = edited_resources
            clone_ref = self._cos_doc.register_object(
                PdfStream(content=updated, mapping=mapping)
            )
            memo[memo_key] = (clone_ref, True)
            replacements[key_name] = clone_ref
            total += count

        if not replacements:
            return None, total
        cloned_xobjects = PdfDictionary(dict(xobjects.mapping))
        cloned_xobjects.mapping.update(replacements)
        if redaction:
            used = {PdfName(name) for name, _matrix in placements}
            replaced_objects = {
                id(self._resolve(xobjects.mapping[name])) for name in replacements
            }
            for name, ref in xobjects.mapping.items():
                if name not in used and id(self._resolve(ref)) in replaced_objects:
                    cloned_xobjects.mapping.pop(name, None)
        cloned_resources = PdfDictionary(dict(resources.mapping))
        cloned_resources.mapping[PdfName("XObject")] = cloned_xobjects
        return cloned_resources, total

    @staticmethod
    def _append_redaction_overlay(
        content: bytes, quads: list, color: tuple,
        overlay_text: str | None = None,
        overlay_text_alignment: str | None = None,
        overlay_text_repeat: bool = False,
    ) -> bytes:
        """Append filled quads (in default user space) over redacted runs.

        The bar takes grey, RGB and CMYK, like every other authored colour: a
        redaction over a CMYK page used to be forced through an RGB operator,
        which is a colour conversion nobody asked for in a print workflow. A
        colour that cannot be read is refused rather than quietly drawn black --
        the bar is what makes the removal visible, so the wrong one is worse than
        an error.
        The bars are marked as a ``Layout`` artifact: they are a visual device
        laid over the page, not something the document says, and ISO 14289-1 7.1
        wants every mark on a tagged page to say which of the two it is. The
        ``/BBox`` is what the bars together cover, so a reader that honours
        artifacts knows their extent without reading the paths.

        If *overlay_text* is provided, the text is drawn on top of the redaction
        bars with the specified *overlay_text_alignment* (LEFT, CENTER, RIGHT).
        If *overlay_text_repeat* is True, the text is repeated to fill the area.
        """
        from .content_authoring import color_operator, wrap_artifact

        operator = color_operator(color, stroking=False)
        parts = [b"q\n", operator.encode("ascii") + b"\n"]
        corners: list[tuple[float, float]] = []
        for quad in quads:
            (x0, y0), (x1, y1), (x2, y2), (x3, y3) = quad
            corners.extend(((x0, y0), (x1, y1), (x2, y2), (x3, y3)))
            parts.append(
                (
                    f"{x0:.3f} {y0:.3f} m {x1:.3f} {y1:.3f} l "
                    f"{x2:.3f} {y2:.3f} l {x3:.3f} {y3:.3f} l h f\n"
                ).encode("ascii")
            )
        parts.append(b"Q\n")
        bars = wrap_artifact(
            b"".join(parts),
            artifact_type="Layout",
            bbox=(
                min(x for x, _y in corners),
                min(y for _x, y in corners),
                max(x for x, _y in corners),
                max(y for _x, y in corners),
            )
            if corners
            else None,
        )
        result = content + b"\n" + bars

        # Draw overlay text if specified
        if overlay_text and overlay_text_alignment and corners:
            # Calculate text position based on alignment
            # Find the bounding box of all quads
            min_x = min(x for x, _y in corners)
            max_x = max(x for x, _y in corners)
            min(y for _x, y in corners)
            max_y = max(y for _x, y in corners)

            # Calculate text position (roughly centered vertically, aligned horizontally)
            # Use a default font size and position the text based on alignment
            text_width = len(overlay_text) * 0.5  # Rough width estimate
            text_height = 10.0  # Default font size

            if overlay_text_alignment.lstrip('/').upper() == "L":
                # Left aligned - position at left edge, slightly above bottom
                text_x = min_x + 2
            elif overlay_text_alignment.lstrip('/').upper() == "R":
                # Right aligned - position at right edge
                text_x = max_x - text_width - 2
            else:  # CENTER or default
                # Center aligned - position in middle
                text_x = min_x + (max_x - min_x - text_width) / 2

            # Position text near the top of the redaction area
            text_y = max_y - 2

            # Draw the text using show_text (simplified version)
            # We need to create a simple text stream
            text_stream_parts = [b"q\n", b"BT\n", f"/F1 {text_height:.3f} Tf\n".encode("latin-1"), b"0 g\n"]

            if overlay_text_repeat and corners:
                # Repeat the text to fill the area horizontally
                # Calculate how many times to repeat based on width
                text_width = len(overlay_text) * 0.5  # Rough width estimate
                available_width = max_x - min_x

                if available_width > 0 and text_width > 0:
                    # Calculate number of repetitions
                    repeat_count = max(1, int(available_width / (text_width + 2)))

                    # Draw text at multiple positions
                    for i in range(repeat_count):
                        pos_x = min_x + i * (text_width + 2)
                        text_stream_parts.append(f"{pos_x:.3f} {text_y:.3f} Tm\n".encode("latin-1"))
                        text_stream_parts.append(f"({overlay_text}) Tj\n".encode("latin-1"))
                else:
                    # Single draw if we can't calculate repeat count
                    text_stream_parts.append(f"{text_x:.3f} {text_y:.3f} Tm\n".encode("latin-1"))
                    text_stream_parts.append(f"({overlay_text}) Tj\n".encode("latin-1"))
            else:
                # Single draw without repeating
                text_stream_parts.append(f"{text_x:.3f} {text_y:.3f} Tm\n".encode("latin-1"))
                text_stream_parts.append(f"({overlay_text}) Tj\n".encode("latin-1"))

            text_stream_parts.append(b"ET\n")
            text_stream_parts.append(b"Q\n")
            text_stream = b"".join(text_stream_parts)

            result = result + b"\n" + text_stream

        return result

    def _pdf_number(self, obj: Any) -> float | None:
        obj = self._resolve(obj)
        if isinstance(obj, PdfNumber):
            return float(obj.value)
        if isinstance(obj, (int, float)):
            return float(obj)
        return None

    def _build_simple_font_metrics(
        self,
        page_index: int,
        *,
        shared_cache: dict[int, Any] | None = None,
        resources: Any = None,
    ):
        """Return a font-metric resolver for a page or explicit resources."""
        from .cos import PdfDictionary, PdfName

        fonts_cos = None
        if not isinstance(resources, PdfDictionary):
            page_dict = self._get_page_dict(page_index)
            if isinstance(page_dict, PdfDictionary):
                resources = self._resolve_resources_cos(page_dict)
        if isinstance(resources, PdfDictionary):
            fonts_cos = self._resolve(resources.mapping.get(PdfName("Font")))
        cache: dict[str, Any] = {}

        def resolver(name: str):
            if name in cache:
                return cache[name]
            metric = None
            if isinstance(fonts_cos, PdfDictionary):
                font_dict = self._resolve(fonts_cos.mapping.get(PdfName(name)))
                if isinstance(font_dict, PdfDictionary):
                    font_key = id(font_dict)
                    if shared_cache is not None and font_key in shared_cache:
                        metric = shared_cache[font_key]
                    else:
                        metric = self._simple_font_metric(font_dict)
                        if shared_cache is not None:
                            shared_cache[font_key] = metric
            cache[name] = metric
            return metric

        return resolver

    def _simple_font_metric(self, font_dict: Any):
        """Build a ``SimpleFontMetric``/``CompositeFontMetric``, or None."""
        from .cos import PdfArray, PdfDictionary, PdfName
        from .text_locate import SimpleFontMetric

        if self._get_name(font_dict.mapping.get(PdfName("Subtype"))) == "Type0":
            return self._composite_font_metric(font_dict)
        descriptor = self._resolve(font_dict.mapping.get(PdfName("FontDescriptor")))
        ascent, descent, missing = 800.0, -200.0, 0.0
        if isinstance(descriptor, PdfDictionary):
            a = self._pdf_number(descriptor.mapping.get(PdfName("Ascent")))
            d = self._pdf_number(descriptor.mapping.get(PdfName("Descent")))
            mw = self._pdf_number(descriptor.mapping.get(PdfName("MissingWidth")))
            ascent = a if a is not None else ascent
            descent = d if d is not None else descent
            missing = mw if mw is not None else missing
        first = self._pdf_number(font_dict.mapping.get(PdfName("FirstChar")))
        widths = self._resolve(font_dict.mapping.get(PdfName("Widths")))
        if first is not None and isinstance(widths, PdfArray):
            first_i = int(first)
            wlist = [self._pdf_number(it) for it in widths.items]
            wlist = [w if w is not None else missing for w in wlist]

            def width_of(code: int, _w=wlist, _f=first_i, _m=missing) -> float:
                idx = code - _f
                return _w[idx] if 0 <= idx < len(_w) else _m

            return SimpleFontMetric(width_of=width_of, ascent=ascent, descent=descent)
        # No /Widths (common for the Standard 14): use a bundled substitute's
        # metrics, which are metric-compatible with Helvetica/Times/Courier.
        return self._substitute_font_metric(font_dict, descriptor, ascent, descent)

    def _composite_font_metric(self, font_dict: Any):
        """Build a ``CompositeFontMetric`` for a Type0 font, or None.

        Handles Identity-H/V (the code is the two-byte CID) and embedded
        Encoding CMap streams (parsed for a code -> CID map of any byte length),
        plus the exact bundled Adobe predefined CJK CMaps. Match text comes
        from ToUnicode, the predefined collection mapping, or an embedded
        CIDFontType2 reconstruction. Vertical metrics honor /W2 and /DW2.
        """
        from .content_stream_parser import (
            load_cid_vertical_metrics,
            load_cid_widths,
            parse_encoding_cmap,
            parse_encoding_cmap_codespaces,
            parse_encoding_cmap_wmode,
        )
        from .cos import PdfArray, PdfDictionary, PdfName, PdfStream
        from .text_edit import CidTextCodec, predefined_cmap_codec
        from .text_locate import CompositeFontMetric

        code_to_text = self._font_to_unicode_map(font_dict)
        has_to_unicode = bool(code_to_text)
        descendants = self._resolve(font_dict.mapping.get(PdfName("DescendantFonts")))
        if not isinstance(descendants, PdfArray) or not descendants.items:
            return None
        cid_font = self._resolve(descendants.items[0])
        if not isinstance(cid_font, PdfDictionary):
            return None

        encoding_ref = font_dict.mapping.get(PdfName("Encoding"))
        encoding_obj = self._resolve(encoding_ref)
        enc_name = self._get_name(encoding_ref)
        code_to_cid = None
        vertical = False
        predefined = None
        valid_codes = None
        codespaces = None
        if enc_name in ("Identity-H", "Identity-V", "Identity"):
            vertical = enc_name == "Identity-V"  # code stays the two-byte CID
            codespaces = ((b"\x00\x00", b"\xff\xff"),)
            if not code_to_text:
                code_to_text = self._reconstruct_composite_code_to_text(font_dict)
        elif isinstance(encoding_obj, PdfStream):
            try:
                data = self._decode_cos_stream(encoding_obj, encoding_ref)
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                return None
            cmap, _lengths = parse_encoding_cmap(
                data,
                budget=self._load_budget,
            )
            if not cmap:
                return None
            valid_codes = cmap
            codespaces = parse_encoding_cmap_codespaces(
                data,
                budget=self._load_budget,
            )
            stream_wmode = self._pdf_number(
                encoding_obj.mapping.get(PdfName("WMode"))
            )
            vertical = (
                stream_wmode == 1
                if stream_wmode is not None
                else parse_encoding_cmap_wmode(data, budget=self._load_budget) == 1
            )

            def code_to_cid(code: bytes, _m=cmap) -> int | None:
                return _m.get(code)
        else:
            if has_to_unicode:
                encoding = self._predefined_cmap_encoding_for_font(
                    font_dict,
                    cid_font,
                )
                if encoding is None:
                    return None
                vertical = encoding.vertical
                codespaces = encoding.codespaces
                valid_codes = frozenset(
                    code for code in code_to_text if encoding.cid_for(code) is not None
                )
                code_to_cid = encoding.cid_for
            else:
                predefined = self._predefined_cmap_for_font(font_dict, cid_font)
                if predefined is None:
                    return None
                vertical = predefined.vertical
                valid_codes = predefined.code_to_cid
                codespaces = predefined.codespaces
                code_to_text = predefined.code_to_text

                def code_to_cid(
                    code: bytes,
                    _m=predefined.code_to_cid,
                ) -> int | None:
                    return _m.get(code)

        if not code_to_text:
            return None

        default_width = self._pdf_number(cid_font.mapping.get(PdfName("DW")))
        if default_width is None:
            default_width = 1000.0
        widths = load_cid_widths(
            self._convert_cos_to_dict(cid_font.mapping.get(PdfName("W"))),
            budget=self._load_budget,
        )
        descriptor = self._resolve(cid_font.mapping.get(PdfName("FontDescriptor")))
        ascent, descent = 800.0, -200.0
        if isinstance(descriptor, PdfDictionary):
            a = self._pdf_number(descriptor.mapping.get(PdfName("Ascent")))
            d = self._pdf_number(descriptor.mapping.get(PdfName("Descent")))
            ascent = a if a is not None else ascent
            descent = d if d is not None else descent

        def width_of(cid: int, _w=widths, _dw=default_width) -> float:
            return float(_w.get(cid, _dw))

        vertical_metrics_of = None
        if vertical:
            default_v1y = 880.0
            default_w1y = -1000.0

            def finite_vertical_metric(value: Any) -> float | None:
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    return None
                try:
                    result = float(value)
                except (OverflowError, ValueError):
                    return None
                if not math.isfinite(result) or abs(result) > 1_000_000_000:
                    return None
                return result

            dw2 = self._convert_cos_to_dict(
                cid_font.mapping.get(PdfName("DW2"))
            )
            if isinstance(dw2, list) and len(dw2) >= 2:
                v1y = finite_vertical_metric(dw2[0])
                w1y = finite_vertical_metric(dw2[1])
                if v1y is not None:
                    default_v1y = v1y
                if w1y is not None:
                    default_w1y = w1y
            vertical_metrics = load_cid_vertical_metrics(
                self._convert_cos_to_dict(cid_font.mapping.get(PdfName("W2"))),
                budget=self._load_budget,
            )

            def vertical_metrics_of(
                cid: int,
                _metrics=vertical_metrics,
                _w1y=default_w1y,
                _v1y=default_v1y,
                _width_of=width_of,
            ) -> tuple[float, float, float]:
                return _metrics.get(cid, (_w1y, _width_of(cid) / 2.0, _v1y))

        if predefined is not None:
            codec = predefined_cmap_codec(
                predefined,
                budget=self._load_budget,
            )
        else:
            codec = CidTextCodec(
                code_to_text,
                codespaces=codespaces,
                valid_codes=valid_codes,
                opaque_unknown=True,
                budget=self._load_budget,
            )
        # An embedded, horizontal, Identity-encoded CIDFontType2 can be shaped in
        # place by the edit reshape path: its /FontFile2 is a valid SFNT and the
        # two-byte show code is the CID, so gid -> cid -> code is exact.
        shaping_program = None
        gid_to_cid = None
        if (
            not vertical
            and enc_name in ("Identity-H", "Identity")
            and self._get_name(cid_font.mapping.get(PdfName("Subtype")))
            == "CIDFontType2"
            and isinstance(descriptor, PdfDictionary)
        ):
            program = self._load_embedded_font_program(descriptor, "FontFile2")
            if program:
                shaping_program = program
                gid_to_cid = self._build_gid_to_cid(cid_font)

        return CompositeFontMetric(
            width_of=width_of,
            code_to_text=code_to_text,
            code_to_cid=code_to_cid,
            vertical=vertical,
            vertical_metrics_of=vertical_metrics_of,
            codec=codec,
            ascent=ascent,
            descent=descent,
            shaping_program=shaping_program,
            gid_to_cid=gid_to_cid,
        )

    def _predefined_cmap_for_font(self, font_dict: Any, cid_font: Any = None):
        """Resolve a named CMap against the descendant font's CIDSystemInfo."""
        from .cos import PdfArray, PdfDictionary, PdfName
        from .predefined_cmaps import character_collection, resolve_predefined_cmap

        if not isinstance(cid_font, PdfDictionary):
            descendants = self._resolve(
                font_dict.mapping.get(PdfName("DescendantFonts"))
            )
            if not isinstance(descendants, PdfArray) or not descendants.items:
                return None
            cid_font = self._resolve(descendants.items[0])
        if not isinstance(cid_font, PdfDictionary):
            return None
        collection = character_collection(
            self._convert_cos_to_dict(
                cid_font.mapping.get(PdfName("CIDSystemInfo"))
            )
        )
        return resolve_predefined_cmap(
            self._get_name(font_dict.mapping.get(PdfName("Encoding"))),
            collection,
            budget=self._load_budget,
        )

    def _predefined_cmap_encoding_for_font(
        self,
        font_dict: Any,
        cid_font: Any = None,
    ):
        """Resolve compact code-to-CID data for a named CMap."""
        from .cos import PdfArray, PdfDictionary, PdfName
        from .predefined_cmaps import (
            character_collection,
            resolve_predefined_cmap_encoding,
        )

        if not isinstance(cid_font, PdfDictionary):
            descendants = self._resolve(
                font_dict.mapping.get(PdfName("DescendantFonts"))
            )
            if not isinstance(descendants, PdfArray) or not descendants.items:
                return None
            cid_font = self._resolve(descendants.items[0])
        if not isinstance(cid_font, PdfDictionary):
            return None
        collection = character_collection(
            self._convert_cos_to_dict(
                cid_font.mapping.get(PdfName("CIDSystemInfo"))
            )
        )
        return resolve_predefined_cmap_encoding(
            self._get_name(font_dict.mapping.get(PdfName("Encoding"))),
            collection,
            budget=self._load_budget,
        )

    def _composite_code_to_text(self, font_dict: Any):
        """Return a Type0 font's code-bytes -> text map, or None.

        Prefers the ToUnicode CMap (encoding-agnostic); falls back to
        a bundled Adobe predefined CMap, then reconstructing the map from an
        embedded CIDFontType2 program when ToUnicode is absent.
        """
        to_unicode = self._font_to_unicode_map(font_dict)
        if to_unicode:
            from .cos import PdfName
            from .predefined_cmaps import supported_cmap_names

            encoding_name = self._get_name(
                font_dict.mapping.get(PdfName("Encoding"))
            )
            if encoding_name in supported_cmap_names():
                encoding = self._predefined_cmap_encoding_for_font(font_dict)
                if encoding is None:
                    return None
                return {
                    code: text
                    for code, text in to_unicode.items()
                    if encoding.cid_for(code) is not None
                }
            return to_unicode
        predefined = self._predefined_cmap_for_font(font_dict)
        if predefined is not None:
            return predefined.code_to_text
        return self._reconstruct_composite_code_to_text(font_dict)

    def _reconstruct_composite_code_to_text(
        self, font_dict: Any
    ) -> dict[bytes, str] | None:
        """Reconstruct code -> text for an embedded CIDFontType2 w/o ToUnicode.

        Only Identity encodings with an embedded ``/FontFile2`` are handled: the
        font's Unicode ``cmap`` is inverted to ``gid -> codepoint`` and re-keyed
        by CID (via the ``CIDToGIDMap``), giving the two-byte code -> text map
        Identity-H/V show strings use. Predefined CMaps are resolved separately
        by :meth:`_composite_code_to_text`; this helper remains Identity-only.
        """
        from .cos import PdfArray, PdfDictionary, PdfName
        from .font_subset import read_unicode_cmap

        if self._get_name(font_dict.mapping.get(PdfName("Encoding"))) not in (
            "Identity-H",
            "Identity-V",
            "Identity",
        ):
            return None
        descendants = self._resolve(font_dict.mapping.get(PdfName("DescendantFonts")))
        if not isinstance(descendants, PdfArray) or not descendants.items:
            return None
        cid_font = self._resolve(descendants.items[0])
        if not isinstance(cid_font, PdfDictionary):
            return None
        if self._get_name(cid_font.mapping.get(PdfName("Subtype"))) != "CIDFontType2":
            return None
        descriptor = self._resolve(cid_font.mapping.get(PdfName("FontDescriptor")))
        program = self._load_embedded_font_program(descriptor, "FontFile2")
        if not program:
            return None
        try:
            uni = read_unicode_cmap(program)  # {codepoint: gid}
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return None
        if not uni:
            return None
        gid_to_cp: dict[int, int] = {}
        for cp, gid in uni.items():
            if gid not in gid_to_cp or cp < gid_to_cp[gid]:
                gid_to_cp[gid] = cp  # lowest codepoint wins on collision
        gid_to_cid = self._build_gid_to_cid(cid_font)
        result: dict[bytes, str] = {}
        for gid, cp in gid_to_cp.items():
            cid = gid_to_cid(gid)
            if cid is None or not 0 <= cid <= 0xFFFF:
                continue
            try:
                result[cid.to_bytes(2, "big")] = chr(cp)
            except (ValueError, OverflowError):
                continue
        return result or None

    def _load_embedded_font_program(
        self, descriptor: Any, key: str
    ) -> bytes | None:
        """Return the decoded bytes of a font descriptor's embedded program."""
        from .cos import PdfDictionary, PdfName, PdfStream

        if not isinstance(descriptor, PdfDictionary):
            return None
        ref = descriptor.mapping.get(PdfName(key))
        stream = self._resolve(ref)
        if not isinstance(stream, PdfStream):
            return None
        try:
            return self._decode_cos_stream(stream, ref)
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return None

    def _build_gid_to_cid(self, cid_font: Any):
        """Return a ``gid -> cid`` callable inverting a CIDFont's CIDToGIDMap."""
        from .cos import PdfName, PdfStream

        ref = cid_font.mapping.get(PdfName("CIDToGIDMap"))
        mapping = self._resolve(ref)
        if isinstance(mapping, PdfStream):
            try:
                data = self._decode_cos_stream(mapping, ref)
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                data = b""
            self._load_budget.check(
                len(data) // 2,
                "max_container_items",
                "CIDToGIDMap entries",
            )
            inverse: dict[int, int] = {}
            for cid in range(len(data) // 2):
                gid = (data[2 * cid] << 8) | data[2 * cid + 1]
                inverse.setdefault(gid, cid)
                self._load_budget.check(
                    len(inverse),
                    "max_container_items",
                    "CIDToGIDMap inverse entries",
                )
            return lambda gid, _inv=inverse: _inv.get(gid)
        # /Identity (or absent) means glyph id equals CID.
        return lambda gid: gid

    def _font_to_unicode_map(self, font_dict: Any) -> dict[bytes, str] | None:
        """Parse a font's ToUnicode CMap into a two-byte code -> text map."""
        from .content_stream_parser import parse_to_unicode_cmap
        from .cos import PdfName, PdfStream

        ref = font_dict.mapping.get(PdfName("ToUnicode"))
        stream = self._resolve(ref)
        if not isinstance(stream, PdfStream):
            return None
        try:
            data = self._decode_cos_stream(stream, ref)
        except PdfResourceLimitException:
            raise
        except Exception:
            return None
        mapping = parse_to_unicode_cmap(
            data,
            budget=self._load_budget,
        )
        return mapping or None

    def _build_text_codecs(
        self,
        page_index: int,
        *,
        metric_for_name=None,
        shared_cache: dict[int, Any] | None = None,
        resources: Any = None,
    ):
        """Return a ``name -> CidTextCodec|None`` resolver for resources.

        A codec is produced for any Type0 font whose code -> text map can be
        built from ToUnicode, a bundled predefined CMap, or an embedded
        CIDFontType2 program. Every unresolved Type0 font receives an opaque
        codec so editing can never fall back to bytewise Latin-1 matching.
        """
        from .content_stream_parser import (
            parse_encoding_cmap,
            parse_encoding_cmap_codespaces,
        )
        from .cos import PdfDictionary, PdfName, PdfStream
        from .text_edit import (
            CidTextCodec,
            opaque_composite_codec,
            predefined_cmap_codec,
        )

        fonts_cos = None
        if not isinstance(resources, PdfDictionary):
            page_dict = self._get_page_dict(page_index)
            if isinstance(page_dict, PdfDictionary):
                resources = self._resolve_resources_cos(page_dict)
        if isinstance(resources, PdfDictionary):
            fonts_cos = self._resolve(resources.mapping.get(PdfName("Font")))
        cache: dict[str | None, Any] = {}

        def resolver(name: str | None):
            if name in cache:
                return cache[name]
            codec = None
            if name is not None and isinstance(fonts_cos, PdfDictionary):
                font_dict = self._resolve(fonts_cos.mapping.get(PdfName(name)))
                if (
                    isinstance(font_dict, PdfDictionary)
                    and self._get_name(font_dict.mapping.get(PdfName("Subtype")))
                    == "Type0"
                ):
                    font_key = id(font_dict)
                    if shared_cache is not None and font_key in shared_cache:
                        codec = shared_cache[font_key]
                        cache[name] = codec
                        return codec
                    metric = metric_for_name(name) if metric_for_name else None
                    metric_codec = getattr(metric, "codec", None)
                    if metric_codec is not None:
                        codec = metric_codec
                        if shared_cache is not None:
                            shared_cache[font_key] = codec
                        cache[name] = codec
                        return codec

                    code_to_text = self._font_to_unicode_map(font_dict)
                    codespaces = None
                    valid_codes = None
                    predefined = None
                    if code_to_text:
                        encoding_ref = font_dict.mapping.get(PdfName("Encoding"))
                        enc_name = self._get_name(encoding_ref)
                        encoding_obj = self._resolve(encoding_ref)
                        if enc_name in ("Identity-H", "Identity-V", "Identity"):
                            codespaces = ((b"\x00\x00", b"\xff\xff"),)
                        elif isinstance(encoding_obj, PdfStream):
                            try:
                                data = self._decode_cos_stream(
                                    encoding_obj,
                                    encoding_ref,
                                )
                            except PdfResourceLimitException:
                                raise
                            except PDF_OPERATION_ERRORS:
                                data = b""
                            if data:
                                valid_codes, _lengths = parse_encoding_cmap(
                                    data,
                                    budget=self._load_budget,
                                )
                                codespaces = parse_encoding_cmap_codespaces(
                                    data,
                                    budget=self._load_budget,
                                )
                        else:
                            encoding = self._predefined_cmap_encoding_for_font(
                                font_dict
                            )
                            if encoding is not None:
                                codespaces = encoding.codespaces
                                valid_codes = frozenset(
                                    code
                                    for code in code_to_text
                                    if encoding.cid_for(code) is not None
                                )
                            else:
                                from .predefined_cmaps import supported_cmap_names

                                if enc_name in supported_cmap_names():
                                    code_to_text = None
                    else:
                        predefined = self._predefined_cmap_for_font(font_dict)
                        if predefined is not None:
                            code_to_text = predefined.code_to_text
                            codespaces = predefined.codespaces
                            valid_codes = predefined.code_to_cid
                    if not code_to_text:
                        code_to_text = self._reconstruct_composite_code_to_text(
                            font_dict
                        )
                    if code_to_text:
                        if predefined is not None:
                            codec = predefined_cmap_codec(
                                predefined,
                                budget=self._load_budget,
                            )
                        else:
                            codec = CidTextCodec(
                                code_to_text,
                                codespaces=codespaces,
                                valid_codes=valid_codes,
                                opaque_unknown=True,
                                budget=self._load_budget,
                            )
                    else:
                        codec = opaque_composite_codec()
                    if shared_cache is not None:
                        shared_cache[font_key] = codec
            cache[name] = codec
            return codec

        return resolver

    def _substitute_font_metric(
        self, font_dict: Any, descriptor: Any, ascent: float, descent: float
    ):
        from .cos import PdfDictionary, PdfName
        from .text_locate import SimpleFontMetric
        from .text_metrics import substitute_width_fn

        base = self._get_name(font_dict.mapping.get(PdfName("BaseFont")))
        flags, italic_angle, font_weight = 0, 0.0, None
        if isinstance(descriptor, PdfDictionary):
            f = self._pdf_number(descriptor.mapping.get(PdfName("Flags")))
            ia = self._pdf_number(descriptor.mapping.get(PdfName("ItalicAngle")))
            fw = self._pdf_number(descriptor.mapping.get(PdfName("FontWeight")))
            flags = int(f) if f is not None else 0
            italic_angle = ia if ia is not None else 0.0
            font_weight = fw
        width_of = substitute_width_fn(
            base, flags=flags, italic_angle=italic_angle, font_weight=font_weight
        )
        if width_of is None:
            return None
        return SimpleFontMetric(width_of=width_of, ascent=ascent, descent=descent)

    def _register_standard_font_resource(
        self, page_index: int, base_font: str = "Helvetica"
    ) -> str:
        from ..font_registry import FontRegistry
        from .std_fonts import StandardFonts

        raw_font_name = str(base_font or "Helvetica").lstrip("/")
        # Normalize font name using FontRegistry to handle common aliases
        # (e.g., "TimesNewRoman" -> "TimesRoman", "Arial" -> "Helvetica")
        font_name = FontRegistry.STANDARD_FONTS.get(raw_font_name, raw_font_name)
        fonts = self._ensure_resource_subdict(page_index, "Font")
        for key, value in fonts.mapping.items():
            font = self._resolve(value)
            if not isinstance(font, PdfDictionary):
                continue
            subtype = self._resolve(font.mapping.get(PdfName("Subtype")))
            existing_base = self._resolve(font.mapping.get(PdfName("BaseFont")))
            if (
                isinstance(subtype, PdfName)
                and subtype.name == "/Type1"
                and isinstance(existing_base, PdfName)
                and existing_base.name.lstrip("/") == font_name
            ):
                return key.name.lstrip("/")
        # Also check with raw font name for backward compatibility
        for key, value in fonts.mapping.items():
            font = self._resolve(value)
            if not isinstance(font, PdfDictionary):
                continue
            subtype = self._resolve(font.mapping.get(PdfName("Subtype")))
            existing_base = self._resolve(font.mapping.get(PdfName("BaseFont")))
            if (
                isinstance(subtype, PdfName)
                and subtype.name == "/Type1"
                and isinstance(existing_base, PdfName)
                and existing_base.name.lstrip("/") == raw_font_name
            ):
                return key.name.lstrip("/")

        resource_name = self._unique_resource_name(fonts, "F", "F1")
        font_dict = PdfDictionary(
            {
                PdfName("Type"): PdfName("Font"),
                PdfName("Subtype"): PdfName("Type1"),
                PdfName("BaseFont"): PdfName(font_name),
            }
        )
        # Say which encoding the codes in the content stream are in. Without it
        # a reader falls back to the font's built-in one -- StandardEncoding for
        # the text faces, which has no accented letters at all, so every code
        # above 127 drew something else. A symbolic font is the exception: its
        # built-in encoding is the point of it.
        declared = StandardFonts.declared_encoding(font_name)
        if declared is not None:
            font_dict.mapping[PdfName("Encoding")] = PdfName(declared)
        # For standard font aliases that don't have the exact standard name,
        # add /Widths and /FontDescriptor so PDF readers can properly render
        # the font even though they don't recognize it as a standard font.
        # Exact standard names (e.g., "Times-Roman") rely on built-in metrics
        # and don't need these entries.
        if not _is_exact_standard14_font_name(font_name) and _is_standard14_base_font_name(font_name):
            _add_standard_font_metrics(self, font_dict, font_name)
        fonts.mapping[PdfName(resource_name)] = font_dict
        self.fonts[resource_name] = self._convert_cos_to_dict(font_dict)
        return resource_name

    @staticmethod
    def _authored_font_cos_value(value: Any) -> Any:
        """Convert authored-font metadata into the corresponding COS value."""

        if isinstance(
            value,
            (
                PdfArray,
                PdfDictionary,
                PdfName,
                PdfNumber,
                PdfString,
                PdfBoolean,
                PdfStream,
                PdfIndirectReference,
            ),
        ):
            return value
        if isinstance(value, bool):
            return PdfBoolean(value)
        if isinstance(value, (int, float)):
            return PdfNumber(value)
        if isinstance(value, (list, tuple)):
            return PdfArray(
                [SimplePdf._authored_font_cos_value(item) for item in value]
            )
        if isinstance(value, (bytes, bytearray)):
            return PdfString(bytes(value))
        if isinstance(value, str):
            return PdfName(value)
        raise PdfValidationException("Unsupported authored font metadata value.")

    @classmethod
    def _authored_cid_widths(cls, widths: Any) -> PdfArray:
        """Return a PDF ``/W`` array from authored CID width metadata."""

        if isinstance(widths, PdfArray):
            return widths
        if isinstance(widths, dict):
            items: list[Any] = []
            for cid, width in sorted(widths.items(), key=lambda item: int(item[0])):
                items.extend(
                    [
                        PdfNumber(int(cid)),
                        PdfArray([PdfNumber(float(width))]),
                    ]
                )
            return PdfArray(items)
        if isinstance(widths, (list, tuple)):
            if all(
                isinstance(item, (list, tuple)) and len(item) == 2
                for item in widths
            ):
                items = []
                for cid, width in widths:
                    items.extend(
                        [
                            PdfNumber(int(cid)),
                            PdfArray([PdfNumber(float(width))]),
                        ]
                    )
                return PdfArray(items)
            return PdfArray([cls._authored_font_cos_value(item) for item in widths])
        raise PdfValidationException("Authored font CID widths are invalid.")

    def _refresh_authored_font_resource(
        self, resource: _AuthoredFontResource
    ) -> None:
        """Refresh mutable streams and metrics after the font gains glyphs."""

        authored = resource.authored_font
        base_name = str(authored.base_name).lstrip("/")
        program = bytes(authored.embedded_program())
        resource.font_stream.content = program
        resource.font_stream.mapping.pop(PdfName("Filter"), None)
        resource.font_stream.mapping.pop(PdfName("DecodeParms"), None)
        resource.font_stream.mapping[PdfName("Length")] = PdfNumber(len(program))
        if str(authored.font_file_key).lstrip("/") in ("FontFile", "FontFile2"):
            resource.font_stream.mapping[PdfName("Length1")] = PdfNumber(len(program))

        cmap = bytes(authored.to_unicode_cmap())
        resource.to_unicode_stream.content = cmap
        resource.to_unicode_stream.mapping.pop(PdfName("Filter"), None)
        resource.to_unicode_stream.mapping.pop(PdfName("DecodeParms"), None)
        resource.to_unicode_stream.mapping[PdfName("Length")] = PdfNumber(len(cmap))

        resource.type0_font.mapping[PdfName("BaseFont")] = PdfName(base_name)
        resource.cid_font.mapping[PdfName("BaseFont")] = PdfName(base_name)
        resource.cid_font.mapping[PdfName("W")] = self._authored_cid_widths(
            authored.cid_widths()
        )
        resource.descriptor.mapping[PdfName("FontName")] = PdfName(base_name)

        cid_to_gid = authored.cid_to_gid_bytes()
        if cid_to_gid is None:
            if str(authored.cid_font_subtype).lstrip("/") == "CIDFontType2":
                resource.cid_font.mapping[PdfName("CIDToGIDMap")] = PdfName(
                    "Identity"
                )
            else:
                resource.cid_font.mapping.pop(PdfName("CIDToGIDMap"), None)
            resource.cid_to_gid_stream = None
        else:
            mapping = bytes(cid_to_gid)
            if resource.cid_to_gid_stream is None:
                resource.cid_to_gid_stream = PdfStream(content=mapping, mapping={})
                ref = self._cos_doc.register_object(resource.cid_to_gid_stream)
                resource.cid_font.mapping[PdfName("CIDToGIDMap")] = ref
            else:
                resource.cid_to_gid_stream.content = mapping
            resource.cid_to_gid_stream.mapping.pop(PdfName("Filter"), None)
            resource.cid_to_gid_stream.mapping.pop(PdfName("DecodeParms"), None)
            resource.cid_to_gid_stream.mapping[PdfName("Length")] = PdfNumber(
                len(mapping)
            )

    def _register_authored_font_resource(
        self, page_index: int, authored: Any
    ) -> _AuthoredFontResource:
        """Create and register an embedded Type0 font graph for one page."""

        self._ensure_cos()
        fonts = self._ensure_resource_subdict(page_index, "Font")
        resource_name = self._unique_resource_name(fonts, "F", "F1")
        type0_ref, parts = self._build_type0_font_graph(authored)
        fonts.mapping[PdfName(resource_name)] = type0_ref
        resource = _AuthoredFontResource(
            authored_font=authored,
            resource_name=resource_name,
            type0_font=parts["type0_font"],
            cid_font=parts["cid_font"],
            descriptor=parts["descriptor"],
            font_stream=parts["font_stream"],
            to_unicode_stream=parts["to_unicode_stream"],
            cid_to_gid_stream=parts["cid_to_gid_stream"],
        )
        self.fonts[resource_name] = parts["type0_font"]
        return resource

    def _build_type0_font_graph(self, authored: Any) -> tuple[Any, dict[str, Any]]:
        """Register the Type0 font COS graph; return ``(type0_ref, parts)``.

        Shared by page authoring (``_register_authored_font_resource``) and the
        AcroForm ``/DR`` field-font path; the caller registers ``type0_ref`` into
        the appropriate ``/Font`` resource dictionary.
        """
        base_name = str(authored.base_name).lstrip("/")
        program = bytes(authored.embedded_program())

        font_stream_mapping: dict[PdfName, Any] = {
            PdfName("Length"): PdfNumber(len(program))
        }
        font_file_key = str(authored.font_file_key).lstrip("/")
        if font_file_key in ("FontFile", "FontFile2"):
            font_stream_mapping[PdfName("Length1")] = PdfNumber(len(program))
        font_file_subtype = getattr(authored, "font_file_subtype", None)
        if font_file_subtype:
            font_stream_mapping[PdfName("Subtype")] = PdfName(
                str(font_file_subtype).lstrip("/")
            )
        font_stream = PdfStream(content=program, mapping=font_stream_mapping)
        font_stream_ref = self._cos_doc.register_object(font_stream)

        descriptor_mapping: dict[PdfName, Any] = {
            PdfName("Type"): PdfName("FontDescriptor"),
            PdfName("FontName"): PdfName(base_name),
            PdfName(font_file_key): font_stream_ref,
        }
        for key, value in dict(authored.descriptor_metrics).items():
            descriptor_mapping[PdfName(str(key).lstrip("/"))] = (
                self._authored_font_cos_value(value)
            )
        descriptor = PdfDictionary(descriptor_mapping)
        descriptor_ref = self._cos_doc.register_object(descriptor)

        cid_to_gid_data = authored.cid_to_gid_bytes()
        cid_to_gid_stream: PdfStream | None = None
        cid_to_gid_value: Any = None
        if cid_to_gid_data is not None:
            mapping = bytes(cid_to_gid_data)
            cid_to_gid_stream = PdfStream(
                content=mapping,
                mapping={PdfName("Length"): PdfNumber(len(mapping))},
            )
            cid_to_gid_value = self._cos_doc.register_object(cid_to_gid_stream)

        cid_font_mapping: dict[PdfName, Any] = {
            PdfName("Type"): PdfName("Font"),
            PdfName("Subtype"): PdfName(
                str(authored.cid_font_subtype).lstrip("/")
            ),
            PdfName("BaseFont"): PdfName(base_name),
            PdfName("CIDSystemInfo"): PdfDictionary(
                {
                    PdfName("Registry"): PdfString("Adobe"),
                    PdfName("Ordering"): PdfString("Identity"),
                    PdfName("Supplement"): PdfNumber(0),
                }
            ),
            PdfName("FontDescriptor"): descriptor_ref,
            PdfName("DW"): PdfNumber(1000),
            PdfName("W"): self._authored_cid_widths(authored.cid_widths()),
        }
        if cid_to_gid_value is not None:
            cid_font_mapping[PdfName("CIDToGIDMap")] = cid_to_gid_value
        elif str(authored.cid_font_subtype).lstrip("/") == "CIDFontType2":
            cid_font_mapping[PdfName("CIDToGIDMap")] = PdfName("Identity")
        cid_font = PdfDictionary(cid_font_mapping)
        cid_font_ref = self._cos_doc.register_object(cid_font)

        cmap = bytes(authored.to_unicode_cmap())
        to_unicode_stream = PdfStream(
            content=cmap,
            mapping={PdfName("Length"): PdfNumber(len(cmap))},
        )
        to_unicode_ref = self._cos_doc.register_object(to_unicode_stream)
        type0_font = PdfDictionary(
            {
                PdfName("Type"): PdfName("Font"),
                PdfName("Subtype"): PdfName("Type0"),
                PdfName("BaseFont"): PdfName(base_name),
                PdfName("Encoding"): PdfName("Identity-H"),
                PdfName("DescendantFonts"): PdfArray([cid_font_ref]),
                PdfName("ToUnicode"): to_unicode_ref,
            }
        )
        type0_ref = self._cos_doc.register_object(type0_font)
        return type0_ref, {
            "type0_font": type0_font,
            "cid_font": cid_font,
            "descriptor": descriptor,
            "font_stream": font_stream,
            "to_unicode_stream": to_unicode_stream,
            "cid_to_gid_stream": cid_to_gid_stream,
        }

    def _register_actual_text_property(self, page_index: int, text: str) -> str:
        """Register a named marked-content property list carrying ActualText."""
        properties = self._ensure_resource_subdict(page_index, "Properties")
        property_name = self._unique_resource_name(properties, "AT")
        property_list = PdfDictionary(
            {PdfName("ActualText"): _pdf_text_string(text)}
        )
        properties.mapping[PdfName(property_name)] = self._cos_doc.register_object(
            property_list
        )
        return property_name

    def _register_page_image(
        self,
        page_index: int,
        image: AuthoredImage,
        requested_name: str | None = None,
    ) -> tuple[str, str]:
        xobjects = self._ensure_resource_subdict(page_index, "XObject")
        resource_name = self._unique_resource_name(xobjects, "Im", requested_name)
        image_ref = self._register_image_xobject(image)
        xobjects.mapping[PdfName(resource_name)] = image_ref

        # Resource names are local to a page; the extraction views need one
        # key per object, including images authored on different pages.
        key = resource_name
        suffix = 2
        while key in self.images:
            key = f"{resource_name}#{suffix}"
            suffix += 1
        self.images[key] = image.decoded_data
        self._image_sizes[key] = (image.width, image.height)
        self._image_meta[key] = {
            **image.meta,
            "object_number": image_ref.object_number,
        }
        self._page_image_map.setdefault(page_index, []).append(key)
        return resource_name, key

    def _register_image_xobject(self, image: AuthoredImage) -> PdfIndirectReference:
        """Register *image* as an image XObject, with its ``/SMask`` if it has one."""
        mapping, content = self._image_xobject_parts(image)
        return self._cos_doc.register_object(
            PdfStream(content=content, mapping=mapping)
        )

    def _image_xobject_parts(
        self, image: AuthoredImage
    ) -> tuple[dict[Any, Any], bytes]:
        """The dictionary and the bytes an image XObject for *image* is made of.

        Separate from registering it, because replacing an image writes these
        onto the object that is already there: registering a second one and
        copying it over would leave the copy behind as garbage in the file.

        A PNG's transparency -- an alpha channel or a ``tRNS`` chunk -- becomes
        a soft mask (ISO 32000-1 11.6.5.3), a DeviceGray image of the same size
        holding each pixel's opacity. Dropped, a logo with a transparent
        background was placed as an opaque rectangle.
        """
        mapping = {
            PdfName("Type"): PdfName("XObject"),
            PdfName("Subtype"): PdfName("Image"),
            PdfName("Width"): PdfNumber(image.width),
            PdfName("Height"): PdfNumber(image.height),
            PdfName("ColorSpace"): PdfName(image.color_space),
            PdfName("BitsPerComponent"): PdfNumber(image.bits_per_component),
        }
        if image.filter_name:
            mapping[PdfName("Filter")] = PdfName(image.filter_name)
        if image.alpha is not None:
            mask = PdfStream(
                content=zlib.compress(image.alpha, 9),
                mapping={
                    PdfName("Type"): PdfName("XObject"),
                    PdfName("Subtype"): PdfName("Image"),
                    PdfName("Width"): PdfNumber(image.width),
                    PdfName("Height"): PdfNumber(image.height),
                    PdfName("ColorSpace"): PdfName("DeviceGray"),
                    PdfName("BitsPerComponent"): PdfNumber(8),
                    PdfName("Filter"): PdfName("FlateDecode"),
                },
            )
            mapping[PdfName("SMask")] = self._cos_doc.register_object(mask)
        return mapping, image.stream_data

    def _find_image_xobject(
        self, page_index: int, resource_name: str
    ) -> tuple[PdfStream, int | None] | None:
        """Find an image by its public key or page resource name and its ID."""
        if self._cos_doc is None:
            return None
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            return None
        resources = self._resolve_resources_cos(page)
        if not isinstance(resources, PdfDictionary):
            return None
        xobjects = self._resolve(resources.mapping.get(PdfName("XObject")))
        if not isinstance(xobjects, PdfDictionary):
            return None
        # Public image keys acquire suffixes when different pages or imported
        # documents reuse a resource name. Resolve that key by object identity
        # before trying a literal resource name, which may name another image.
        number = self._image_meta.get(str(resource_name), {}).get("object_number")
        ref = xobjects.mapping.get(PdfName(str(resource_name)))
        if number is not None:
            for candidate in xobjects.mapping.values():
                if getattr(candidate, "object_number", None) == number:
                    ref = candidate
                    break
        entry = self._resolve(ref)
        if not isinstance(entry, PdfStream):
            return None
        if self._get_name(entry.mapping.get(PdfName("Subtype"))) != "Image":
            return None
        return entry, getattr(ref, "object_number", None)

    def replace_page_image(
        self, page_index: int, resource_name: str, data: bytes | bytearray
    ) -> bool:
        """Redefine the image a page draws as *resource_name*; ``True`` if it did.

        Accept a page resource name or a document-wide image key exposed by
        image extraction. Imported keys still identify their copied XObjects.

        The image XObject's *own definition* is rewritten and the page's drawing
        operations are left alone, so the new image appears exactly where the old
        one was -- at the same size, under the same rotation and skew. That is
        what MuPDF's ``Page.replace_image`` does, and the reason it is done by
        redefining the object rather than by editing content: the placement lives
        in the content stream, and only the picture changes.

        An image XObject is one object, whatever draws it, so a page that shows
        the same image twice -- or another page that shows it -- shows the new one
        too. The samples that were there are replaced rather than covered, so a
        full save does not carry them; an incremental save appends the new
        definition and leaves the previous revision as it was, which is what an
        incremental update means.
        """
        self._ensure_not_disposed()
        self._validate_page_index(page_index)
        self._ensure_cos()
        found = self._find_image_xobject(page_index, resource_name)
        if found is None:
            return False
        target, object_number = found

        from .content_authoring import prepare_image

        image = prepare_image(
            bytes(data), limits=self._load_limits, budget=self._load_budget
        )
        mapping, content = self._image_xobject_parts(image)
        # Everything the old image said about itself goes with it: a stale
        # /DecodeParms, /Decode, /Mask or /SMask describes samples that are no
        # longer there, and a reader that believed one would decode noise.
        target.mapping.clear()
        target.mapping.update(mapping)
        target.content = content
        # These bytes have not been through the security handler, so a save of
        # an encrypted document has to put them through it. Every path that
        # resolves a stream decrypts it first, so the flag is already what this
        # sets it to -- it is here to say what is true of content just made,
        # not to correct a state that was observed.
        target.content_decrypted = True

        names = [
            name
            for name, meta in self._image_meta.items()
            if object_number is not None and meta.get("object_number") == object_number
        ] or [str(resource_name)]
        for name in names:
            self.images[name] = image.decoded_data
            self._image_sizes[name] = (image.width, image.height)
            self._image_meta[name] = dict(image.meta)
            if object_number is not None:
                self._image_meta[name]["object_number"] = object_number
        return True

    def hide_page_image(self, page_index: int, resource_name: str) -> bool:
        """Make the image a page draws as *resource_name* invisible.

        The image is redefined as a single fully transparent pixel, which is how
        MuPDF's ``Page.delete_image`` does it: the drawing operation stays, so
        nothing about the page's content can break, and there is nothing left to
        draw. The samples that were there are replaced, not merely hidden, so a
        full save does not carry them.
        """
        return self.replace_page_image(
            page_index, resource_name, _TRANSPARENT_PIXEL_PNG
        )

    def add_text_to_page(
        self,
        page_index: int,
        text: str,
        x: float,
        y: float,
        *,
        font_size: float = 12.0,
        font_name: str | None = None,
        font: FontDescriptor | bytes | bytearray | str | Path | None = None,
        color: Sequence[float] = (0.0, 0.0, 0.0),
        tag: str | None = None,
        actual_text: str | None = None,
        artifact: bool | str | None = None,
        layout: TextLayoutOptions | None = None,
        font_style: int = 0,
        invisible: bool = False,
    ) -> None:
        """Append positioned text to a page content stream."""
        self._ensure_not_disposed()
        self._validate_page_index(page_index)
        try:
            size = float(font_size)
        except (TypeError, ValueError):
            raise PdfValidationException("font_size must be a positive number.")
        if size <= 0:
            raise PdfValidationException("font_size must be a positive number.")
        if layout is not None:
            from aspose_pdf.text_layout import TextLayoutOptions

            if not isinstance(layout, TextLayoutOptions):
                raise TypeError("layout must be a TextLayoutOptions instance or None")
            if font is None:
                raise PdfValidationException(
                    "Complex text layout requires an embedded primary font."
                )
            content = self._build_laid_out_text_content(
                page_index,
                str(text),
                float(x),
                float(y),
                size,
                font_name,
                font,
                color,
                layout,
                invisible=invisible,
            )
        elif font is None:
            from .std_fonts import StandardFonts

            base = str(font_name or "Helvetica").lstrip("/")
            resource = self._register_standard_font_resource(page_index, base)
            content = build_text_stream(
                text,
                x,
                y,
                resource,
                size,
                color,
                StandardFonts.get_default_encoding(base),
                font_style=font_style,
                invisible=invisible,
            )
        else:
            # Check if the font is a Standard 14 font
            from aspose_pdf.font_registry import FontDescriptor

            from .font_authoring import prepare_authored_font
            from .std_fonts import StandardFonts

            if isinstance(font, FontDescriptor) and font.is_standard:
                # Use the Standard 14 font path for standard fonts
                base = str(font.name).lstrip("/")
                resource = self._register_standard_font_resource(page_index, base)
                content = build_text_stream(
                    text,
                    x,
                    y,
                    resource,
                    size,
                    color,
                    StandardFonts.get_default_encoding(base),
                    font_style=font_style,
                    invisible=invisible,
                )
            else:
                # Use the embedded font path for non-standard fonts
                try:
                    prepared = prepare_authored_font(
                        font,
                        font_name=font_name,
                        limits=self._load_limits,
                    )
                except FontEmbeddingException as exc:
                    raise FontEmbeddingException(
                        f"Font preparation failed: {exc}"
                    ) from exc
                key = (page_index, prepared.fingerprint, prepared.base_name)
                authored_resource = self._authored_font_cache.get(key)
                if authored_resource is None:
                    authored = prepared
                else:
                    authored = authored_resource.authored_font
                encoded = authored.encode(str(text))
                if authored_resource is None:
                    authored_resource = self._register_authored_font_resource(
                        page_index, authored
                    )
                    self._authored_font_cache[key] = authored_resource
                else:
                    self._refresh_authored_font_resource(authored_resource)
                resource = authored_resource.resource_name
                content = build_cid_text_stream(encoded, x, y, resource, size, color, invisible=invisible)
        properties = self._artifact_properties(
            artifact, tag=tag, actual_text=actual_text
        )
        if properties is not None:
            content = wrap_artifact(content, **properties)
        else:
            mark = self._register_marked_content(
                page_index,
                tag or ("P" if actual_text is not None or layout is not None else None),
                actual_text=(actual_text if actual_text is not None else str(text))
                if layout is not None
                else actual_text,
            )
            if mark is not None:
                content = wrap_marked_content(content, mark[0], mark[1])
        self._append_content_to_page(page_index, content)

    def _build_laid_out_text_content(
        self,
        page_index: int,
        text: str,
        x: float,
        y: float,
        font_size: float,
        font_name: str | None,
        primary_font: FontDescriptor | bytes | bytearray | str | Path,
        color: Sequence[float],
        layout: TextLayoutOptions,
        invisible: bool = False,
    ) -> bytes:
        from .font_authoring import prepare_authored_font
        from .text_layout import layout_text

        sources = (primary_font, *layout.fallback_fonts)
        authored_fonts: list[Any] = []
        cache_keys: list[tuple[int, str, str]] = []
        resources: list[_AuthoredFontResource | None] = []
        for index, source in enumerate(sources):
            try:
                prepared = prepare_authored_font(
                    source,
                    font_name=font_name if index == 0 else None,
                    limits=self._load_limits,
                )
            except FontEmbeddingException as exc:
                label = "primary" if index == 0 else f"fallback {index}"
                raise FontEmbeddingException(
                    f"The {label} layout font could not be prepared: {exc}"
                ) from exc
            key = (page_index, prepared.fingerprint, prepared.base_name)
            cached = self._authored_font_cache.get(key)
            authored_fonts.append(
                prepared if cached is None else cached.authored_font
            )
            cache_keys.append(key)
            resources.append(cached)

        result = layout_text(text, authored_fonts, layout, font_size=font_size)
        encoded_lines: list[
            tuple[str, list[tuple[bytes, int, float, float]]]
        ] = []
        used_fonts: set[int] = set()
        line_height = layout.line_height or font_size * 1.2
        for line_index, line in enumerate(result.lines):
            available = max(
                0.0,
                (layout.max_width or line.width * font_size)
                - line.width * font_size,
            )
            alignment = layout.alignment
            if alignment == "start":
                alignment = "right" if line.base_direction == "rtl" else "left"
            elif alignment == "end":
                alignment = "left" if line.base_direction == "rtl" else "right"
            if alignment == "center":
                line_offset = available / 2.0
            elif alignment == "right":
                line_offset = available
            else:
                line_offset = 0.0
            baseline = y - line_index * line_height
            glyphs: list[tuple[bytes, int, float, float]] = []
            for glyph in line.glyphs:
                encoded = authored_fonts[glyph.font_index].encode_glyph(
                    glyph.gid, glyph.unicode_text
                )
                used_fonts.add(glyph.font_index)
                glyphs.append(
                    (
                        encoded,
                        glyph.font_index,
                        x + line_offset + glyph.x * font_size,
                        baseline + glyph.y * font_size,
                    )
                )
            property_name = self._register_actual_text_property(
                page_index, line.actual_text
            )
            encoded_lines.append((property_name, glyphs))

        resource_names: dict[int, str] = {}
        for font_index in sorted(used_fonts):
            resource = resources[font_index]
            if resource is None:
                resource = self._register_authored_font_resource(
                    page_index, authored_fonts[font_index]
                )
                self._authored_font_cache[cache_keys[font_index]] = resource
                resources[font_index] = resource
            else:
                self._refresh_authored_font_resource(resource)
            resource_names[font_index] = resource.resource_name

        stream_lines: list[
            tuple[str, list[tuple[bytes, str, float, float]]]
        ] = []
        for property_name, glyphs in encoded_lines:
            stream_lines.append(
                (
                    property_name,
                    [
                        (encoded, resource_names[index], glyph_x, glyph_y)
                        for encoded, index, glyph_x, glyph_y in glyphs
                    ],
                )
            )
        return build_positioned_cid_text_stream(stream_lines, font_size, color, invisible=invisible)

    def add_image_to_page(
        self,
        page_index: int,
        data: bytes,
        x: float,
        y: float,
        width: float | None = None,
        height: float | None = None,
        *,
        fit: str = "stretch",
        anchor: str = "center",
        pixel_width: int | None = None,
        pixel_height: int | None = None,
        color_space: str = "DeviceRGB",
        bits_per_component: int = 8,
        name: str | None = None,
        tag: str | None = None,
        alt: str | None = None,
        actual_text: str | None = None,
        artifact: bool | str | None = None,
    ) -> str:
        """Register an image XObject and append a placement operation to a page."""
        self._ensure_not_disposed()
        self._validate_page_index(page_index)
        box = validate_fit_box(x, y, width, height, fit)
        alignment = validate_anchor(anchor)
        image = prepare_image(
            bytes(data),
            pixel_width=pixel_width,
            pixel_height=pixel_height,
            color_space=color_space,
            bits_per_component=bits_per_component,
            limits=self._load_limits,
            budget=self._load_budget,
        )
        placement_width = image.width if width is None else width
        placement_height = image.height if height is None else height
        if box is not None:
            x, y, placement_width, placement_height = fit_image_geometry(
                image.width, image.height, box, fit, alignment
            )
        resource_name, image_key = self._register_page_image(page_index, image, name)
        content = build_image_stream(
            resource_name, x, y, placement_width, placement_height,
            clip=box if fit == "cover" else None,
        )
        properties = self._artifact_properties(
            artifact, tag=tag, alt=alt, actual_text=actual_text
        )
        if properties is not None:
            content = wrap_artifact(content, **properties)
        else:
            mark = self._register_marked_content(
                page_index,
                tag
                or ("Figure" if alt is not None or actual_text is not None else None),
                alt=alt,
                actual_text=actual_text,
            )
            if mark is not None:
                content = wrap_marked_content(content, mark[0], mark[1])
        self._append_content_to_page(page_index, content)
        self._image_matrix_map[(page_index, image_key)] = (
            float(placement_width),
            0.0,
            0.0,
            float(placement_height),
            float(x),
            float(y),
        )
        self._image_rect_map[(page_index, image_key)] = (
            float(x),
            float(y),
            float(placement_width),
            float(placement_height),
        )
        return resource_name

    def _register_page_ext_gstate(
        self,
        page_index: int,
        *,
        fill_opacity: float | None = None,
        stroke_opacity: float | None = None,
        blend_mode: str | None = None,
    ) -> str | None:
        """Register an ``/ExtGState`` on the page for the alpha and blend asked for.

        ``None`` when nothing was asked for, so a plain drawing writes no state
        and no resource. An identical state already on the page is **reused**:
        drawing a hundred half-transparent paths otherwise left a hundred
        dictionaries in the file saying the same thing.
        """
        from .content_authoring import BLEND_MODES

        mapping: dict[Any, Any] = {}
        for key, value in (("ca", fill_opacity), ("CA", stroke_opacity)):
            if value is None:
                continue
            alpha = float(value)
            if not 0.0 <= alpha <= 1.0:
                raise PdfValidationException("Opacity must be between 0 and 1.")
            mapping[PdfName(key)] = PdfNumber(alpha)
        if blend_mode is not None:
            name = str(blend_mode).strip().lstrip("/")
            if name not in BLEND_MODES:
                raise PdfValidationException(
                    f"{blend_mode!r} is not a blend mode of ISO 32000-1 11.3.5; "
                    "use one of: " + ", ".join(BLEND_MODES)
                )
            mapping[PdfName("BM")] = PdfName(name)
        if not mapping:
            return None
        mapping[PdfName("Type")] = PdfName("ExtGState")
        states = self._ensure_resource_subdict(page_index, "ExtGState")
        for key, value in states.mapping.items():
            existing = self._resolve(value)
            if isinstance(existing, PdfDictionary) and _same_gstate(
                existing.mapping, mapping
            ):
                return key.name.lstrip("/")
        name = self._unique_resource_name(states, "GS")
        states.mapping[PdfName(name)] = PdfDictionary(mapping)
        return name

    def draw_path_on_page(
        self,
        page_index: int,
        path: Any,
        *,
        stroke_color: Any = (0.0, 0.0, 0.0),
        fill_color: Any = None,
        line_width: float = 1.0,
        even_odd: bool = False,
        line_cap: Any = None,
        line_join: Any = None,
        miter_limit: float | None = None,
        dash: Any = None,
        opacity: float | None = None,
        fill_opacity: float | None = None,
        stroke_opacity: float | None = None,
        blend_mode: str | None = None,
        transform: Any = None,
        tag: str | None = None,
        alt: str | None = None,
        actual_text: str | None = None,
        artifact: bool | str | None = None,
    ) -> None:
        """Append a path -- lines, curves, shapes -- to a page content stream."""
        from .content_authoring import build_path_stream

        self._ensure_not_disposed()
        self._validate_page_index(page_index)
        gstate = self._register_page_ext_gstate(
            page_index,
            fill_opacity=fill_opacity if fill_opacity is not None else opacity,
            stroke_opacity=stroke_opacity if stroke_opacity is not None else opacity,
            blend_mode=blend_mode,
        )
        content = build_path_stream(
            path,
            stroke_color=stroke_color,
            fill_color=fill_color,
            line_width=line_width,
            even_odd=even_odd,
            line_cap=line_cap,
            line_join=line_join,
            miter_limit=miter_limit,
            dash=dash,
            transform=transform,
            ext_gstate=gstate,
        )
        properties = self._artifact_properties(
            artifact, tag=tag, alt=alt, actual_text=actual_text
        )
        if properties is not None:
            content = wrap_artifact(content, **properties)
        else:
            mark = self._register_marked_content(
                page_index,
                tag
                or ("Figure" if alt is not None or actual_text is not None else None),
                alt=alt,
                actual_text=actual_text,
            )
            if mark is not None:
                content = wrap_marked_content(content, mark[0], mark[1])
        self._append_content_to_page(page_index, content)

    def begin_page_graphics(
        self,
        page_index: int,
        *,
        transform: Any = None,
        clip: Any = None,
        clip_even_odd: bool = False,
        opacity: float | None = None,
        fill_opacity: float | None = None,
        stroke_opacity: float | None = None,
        blend_mode: str | None = None,
    ) -> None:
        """Open a graphics state section on a page: ``q``, then what was asked for.

        Everything appended until :meth:`end_page_graphics` is drawn under it --
        text and images included, which is how either of those is rotated or made
        transparent. A clipping path is taken with ``W n`` (ISO 32000-1 8.5.4),
        which paints nothing itself and confines what follows to its inside.
        """
        from .content_authoring import (
            build_graphics_state,
            paint_operator,
            path_operators,
        )

        self._ensure_not_disposed()
        self._validate_page_index(page_index)
        gstate = self._register_page_ext_gstate(
            page_index,
            fill_opacity=fill_opacity if fill_opacity is not None else opacity,
            stroke_opacity=stroke_opacity if stroke_opacity is not None else opacity,
            blend_mode=blend_mode,
        )
        parts = ["q"]
        parts.extend(build_graphics_state(transform=transform, ext_gstate=gstate))
        if clip is not None:
            parts.append(path_operators(clip))
            parts.append(
                paint_operator(
                    has_fill=False, has_stroke=False, even_odd=clip_even_odd, clip=True
                )
            )
        if not hasattr(self, "_open_graphics_sections"):
            self._open_graphics_sections = {}
        stack = self._open_graphics_sections.setdefault(page_index, [])
        stack.append([" ".join(parts).encode("ascii")])

    def end_page_graphics(self, page_index: int) -> None:
        """Close the section :meth:`begin_page_graphics` opened, and write it.

        The whole section -- its state, and everything drawn inside it -- is
        appended as one balanced ``q ... Q`` fragment here. A nested section
        closes into the one around it, so the outer state stays open until its own
        turn.
        """
        self._ensure_not_disposed()
        self._validate_page_index(page_index)
        stack = getattr(self, "_open_graphics_sections", {}).get(page_index)
        if not stack:
            raise PdfValidationException(
                "No graphics section is open on this page to close."
            )
        collected = stack.pop()
        collected.append(b"Q")
        fragment = b"\n".join(
            stripped for stripped in (part.strip() for part in collected) if stripped
        )
        if not stack:
            self._open_graphics_sections.pop(page_index, None)
        self._append_content_to_page(page_index, fragment)

    def draw_rectangle_on_page(
        self,
        page_index: int,
        x: float,
        y: float,
        width: float,
        height: float,
        *,
        stroke_color: Any = (0.0, 0.0, 0.0),
        fill_color: Any = None,
        line_width: float = 1.0,
        tag: str | None = None,
        alt: str | None = None,
        actual_text: str | None = None,
        **style: Any,
    ) -> None:
        """Append a rectangle path to a page content stream.

        One ``re`` subpath through :meth:`draw_path_on_page`, so a rectangle takes
        the same dash, cap, join, opacity and transform as any other path -- and
        writes the same bytes it always did when it takes none of them.
        """
        from aspose_pdf.paths import GraphicsPath

        self.draw_path_on_page(
            page_index,
            GraphicsPath().rect(x, y, width, height),
            stroke_color=stroke_color,
            fill_color=fill_color,
            line_width=line_width,
            tag=tag,
            alt=alt,
            actual_text=actual_text,
            **style,
        )

    def draw_line_on_page(
        self,
        page_index: int,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        stroke_color: Any = (0.0, 0.0, 0.0),
        line_width: float = 1.0,
        tag: str | None = None,
        alt: str | None = None,
        actual_text: str | None = None,
        **style: Any,
    ) -> None:
        """Append a stroked line segment to a page content stream.

        A two-point path through :meth:`draw_path_on_page`, so a line takes the
        same dash, cap, opacity and transform as any other path -- and writes the
        same bytes it always did when it takes none of them.
        """
        from aspose_pdf.paths import GraphicsPath

        self.draw_path_on_page(
            page_index,
            GraphicsPath().move_to(x1, y1).line_to(x2, y2),
            stroke_color=stroke_color,
            fill_color=None,
            line_width=line_width,
            tag=tag,
            alt=alt,
            actual_text=actual_text,
            **style,
        )

    # ---------------------------------------------------------------------------
    # Image handling
    # ---------------------------------------------------------------------------
    def add_image(self, name: str, data: bytes) -> None:
        self._ensure_not_disposed()
        self.images[name] = data

    def save_image(
        self, name: str, path: str | Path, *, color_space: str | None = None
    ) -> Path:
        """Save an extracted image as a real, openable image file.

        Reconstructs a proper file from the decoded samples plus the captured
        image metadata (``_image_meta``): raster codecs become PNG — applying
        CMYK/Indexed/Gray→RGB colour conversion — DCT/JPEG keeps its JPEG bytes,
        and JPX uses Pillow when installed. ``color_space`` (``"RGB"``/``"Gray"``)
        forces a conversion of reconstructed raster output. When no metadata is
        available the decoded bytes are written verbatim (back-compatible).

        Returns the path actually written; the suffix is adjusted to the produced
        format when the requested one would mislabel the file.
        """
        from .image_export import resolve_output_path

        path = Path(path)
        out_bytes, produced_ext = self.image_file(
            name, target_ext=path.suffix, color_space=color_space
        )
        out_path = resolve_output_path(path, produced_ext)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        write_file_atomically(out_path, out_bytes)
        return out_path

    def image_file(
        self,
        name: str,
        *,
        target_ext: str | None = None,
        color_space: str | None = None,
    ) -> tuple[bytes, str]:
        """An extracted image as a real image file: ``(bytes, format)``.

        What :meth:`save_image` writes, for a caller that wants the bytes --
        the decoded samples reconstructed into PNG, or the original JPEG/JPX
        payload where the file already holds one. The format is the one
        actually produced, which may not be the *target_ext* asked for.
        """
        self._ensure_not_disposed()
        if name not in self.images:
            raise KeyError(name)
        from .image_export import reconstruct_image_file

        meta, decoded = self._image_meta.get(name), self.images[name]
        converted = self._converted_image_for_export(meta)
        if converted is not None:
            meta, decoded = converted
        return reconstruct_image_file(
            meta, decoded, target_ext, color_space, limits=self._load_limits
        )

    def _converted_image_for_export(
        self, meta: dict | None
    ) -> tuple[dict, bytes] | None:
        """Device-RGB metadata and samples for an image in a converted space.

        The metadata captured at load names Lab as RGB and Separation as grey,
        so a Lab, Separation or DeviceN image -- or a palette over one -- was
        exported as its raw components painted as colour. Those go through the
        same conversion the renderer and ``optimize`` use; anything else, or an
        image whose stream cannot be found, is left to the metadata as before.
        """
        from .cos import PdfName, PdfStream

        if not meta or self._cos_doc is None or meta.get("object_number") is None:
            return None
        stream = self._resolve(self._cos_doc.objects.get(meta["object_number"]))
        if not isinstance(stream, PdfStream):
            return None
        if not self._is_converted_image_space(stream.mapping.get(PdfName("ColorSpace"))):
            return None
        width, height = int(meta.get("width") or 0), int(meta.get("height") or 0)
        if width <= 0 or height <= 0:
            return None
        brought = self._image_device_samples(stream, width, height)
        if brought is None:
            return None
        samples, _comps, _space = brought
        rgb_meta = {
            key: value
            for key, value in meta.items()
            if key not in ("palette", "palette_base_comps", "decode")
        }
        rgb_meta.update({"cs_kind": "rgb", "n_comps": 3, "bpc": 8, "filter": None})
        return rgb_meta, samples

    def get_attach_names(self) -> list[str]:
        """Return list of attachment names."""
        self._ensure_not_disposed()
        return list(self.attachments.keys())

    def has_next_attachment(self) -> bool:
        """Check if there are more attachments to iterate over.

        Initializes the attachment name list and cursor on first call.
        """
        if self._attachment_names is None:
            self._attachment_names = list(self.attachments.keys())
            self._attachment_cursor = 0
        return self._attachment_cursor < len(self._attachment_names)

    def extract_image(self) -> None:
        """Prepare image iterator."""
        self._image_names = list(self.images.keys())
        self._image_cursor = 0

    def has_next_image(self) -> bool:
        if self._image_names is None:
            self._image_names = list(self.images.keys())
            self._image_cursor = 0
        return self._image_cursor < len(self._image_names)

    def get_next_image(self) -> tuple[str, bytes]:
        if self._image_names is None:
            self._image_names = list(self.images.keys())
            self._image_cursor = 0
        if self._image_cursor >= len(self._image_names):
            raise StopIteration("No more images")
        name = self._image_names[self._image_cursor]
        data = self.images[name]
        self._image_cursor += 1
        return name, data

    # ---------------------------------------------------------------------------
    # Text extraction
    # ---------------------------------------------------------------------------
    def extract_page_text(
        self, page_index: int, *, clip=None, skip_artifacts: bool = False,
        exclude_regions=None,
    ) -> str:
        """The text one page's content streams say, its line breaks kept.

        The single place a page's content is parsed for text: the whole
        document, the page-at-a-time cursor and the public ``Page`` accessor
        all come through here, where they each used to repeat the same
        parse-with-resources dance.
        """
        self._ensure_not_disposed()
        from .text_selection import validate_skip_artifacts

        skip_artifacts = validate_skip_artifacts(skip_artifacts)
        from .text_region import validate_exclude_regions

        exclusions = validate_exclude_regions(exclude_regions, limits=self._load_limits)
        if page_index < 0 or page_index >= len(self.pages):
            return ""
        if clip is not None or exclusions:
            from .text_region import extract_region

            return extract_region(
                self, page_index, clip, skip_artifacts=skip_artifacts,
                exclude_regions=exclusions,
            )
        # Through ``get_page_content``, which serves both modes: reading
        # ``page_contents`` directly meant a document opened with
        # ``open_streaming`` -- where that list is empty until something
        # materialises it -- extracted **no text at all**, from any page,
        # silently returning "" rather than decoding the page on demand.
        stream = self.get_page_content(page_index)
        resources = {}
        if self._cos_doc:
            try:
                page = self._get_page_dict(page_index)
                inherited = self._resolve_resources_cos(page)
                if inherited is not None:
                    resources = self._convert_cos_to_dict(inherited) or {}
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                resources = {}

        def parse() -> ContentStreamParser:
            return ContentStreamParser(
                stream,
                resources,
                limits=self._load_limits,
                budget=self._load_budget,
                hidden_oc_names=self.hidden_oc_property_names(page_index),
                skip_artifacts=skip_artifacts,
            )

        try:
            parser = parse()
            text = parser.extract_text()
            # An empty result is not a failure. A page may legibly draw no text,
            # or only whitespace -- and the extractor strips that, so it comes
            # back empty too. Treating that as a failure sent it to the
            # best-effort pass, which reads every string in the stream as raw
            # bytes: for a composite font those are two-byte CIDs, so extracting
            # a page whose only text was a space returned ``'\x00\x01'``. The
            # fallback is for a stream this parser could not follow, which is
            # what ``showed_text`` tells apart.
            if text or (parser.showed_text and not skip_artifacts):
                return text
            # Filtered recovery still follows marked scopes; it can recover a
            # damaged body even when valid text shows occurred only in artifacts.
            return parse().best_effort_extract_text()
        except PdfResourceLimitException:
            raise
        except CONTENT_PARSER_RECOVERABLE:
            try:
                return parse().best_effort_extract_text()
            except PdfResourceLimitException:
                raise
            except CONTENT_PARSER_RECOVERABLE:
                return ""

    def extract_text(
        self,
        *,
        pages: Iterable[int] | None = None,
        clip=None,
        skip_artifacts: bool = False,
        exclude_regions=None,
    ) -> str:
        """Extract all or selected pages, keeping one line break between pages."""
        self._ensure_not_disposed()
        from .text_selection import page_indexes, validate_skip_artifacts

        skip_artifacts = validate_skip_artifacts(skip_artifacts)
        from .text_region import validate_exclude_regions

        exclusions = validate_exclude_regions(exclude_regions, limits=self._load_limits)
        if pages is not None or clip is not None or skip_artifacts or exclusions:
            indexes = page_indexes(pages, len(self.pages), limits=self._load_limits)
            rectangle = None
            if clip is not None:
                from .text_region import validate_clip

                rectangle = validate_clip(clip)
            # Filtered results must not replace the default full-document text cache.
            return "\n".join(
                self.extract_page_text(
                    index, clip=rectangle, skip_artifacts=skip_artifacts,
                    exclude_regions=exclusions,
                )
                for index in (range(len(self.pages)) if indexes is None else indexes)
            )
        if self._extracted_text is not None:
            return self._extracted_text
        # ``len(self.pages)`` is the page count; ``page_contents`` is a cache
        # that is empty while the document is lazy, which is how a document
        # opened with ``open_streaming`` used to extract as the empty string.
        self._extracted_text = "\n".join(
            self.extract_page_text(index) for index in range(len(self.pages))
        )
        self._page_text_cursor = 0
        return self._extracted_text

    def get_text(self) -> str:
        if self._extracted_text is None:
            self.extract_text()
        return self._extracted_text

    def get_next_page_text(self) -> str:
        """Return text for next page, advancing cursor."""
        self._ensure_not_disposed()
        if self._page_text_cursor >= len(self.pages):
            raise StopIteration("No more pages")
        self._page_text_cursor += 1
        return self.extract_page_text(self._page_text_cursor - 1)

    def has_next_page_text(self) -> bool:
        return self._page_text_cursor < len(self.pages)

    # ---------------------------------------------------------------------------
    # Page manipulation
    # ---------------------------------------------------------------------------
    def extract_pages(self, selection: Iterable[int] | slice) -> SimplePdf:
        """Return new PDF with selected pages."""
        if isinstance(selection, slice):
            indices = list(range(*selection.indices(len(self.pages))))
        else:
            indices = list(selection)

        if not indices:
            raise PdfValidationException("Selection of pages is empty")

        max_index = len(self.pages) - 1
        for i in indices:
            if i < 0 or i > max_index:
                raise IndexError(f"Page index out of range: {i}")

        new_pdf = SimplePdf()
        new_pdf._load_limits = self._load_limits
        new_pdf._load_budget = _LoadBudget(self._load_limits)
        new_pdf.append(self, indices)
        new_pdf.metadata = dict(self.metadata)
        new_pdf.pdf_version = self.pdf_version
        return new_pdf

    def delete_pages(self, start_index: int, count: int) -> None:
        """Delete range of pages."""
        self._ensure_not_disposed()
        if count <= 0:
            return
        if start_index < 0 or start_index >= len(self.pages):
            raise PdfValidationException("start_index out of range")

        # Delete pages one by one from the same start_index
        # because each deletion shifts subsequent pages.
        for _ in range(count):
            if start_index >= len(self.pages):
                break
            self.delete(start_index)

    def delete(self, index: int) -> None:
        """Delete a single page at index with COS synchronization."""
        self._ensure_not_disposed()
        if index < 0 or index >= len(self.pages):
            raise PdfValidationException("Index out of range")

        del self.pages[index]
        # ``page_contents`` is empty while the document is lazy -- content is
        # decoded per page through ``_page_obj_ids``, which is kept in step
        # just below. Deleting from it unconditionally is what made
        # ``open_streaming(...)`` + ``pages.delete(...)`` raise ``IndexError``
        # for every index. Materialising instead would decode every page of
        # the document streaming mode exists to avoid loading.
        if index < len(self.page_contents):
            del self.page_contents[index]

        if hasattr(self, "_page_obj_ids") and index < len(self._page_obj_ids):
            del self._page_obj_ids[index]
        if hasattr(self, "_content_obj_ids") and index < len(self._content_obj_ids):
            del self._content_obj_ids[index]

        if self._cos_doc:
            self._delete_cos_page(index)
            ranges = self.page_label_ranges()
            if ranges is not None:
                # Deleting every page leaves no range, and nothing to label.
                self.set_page_label_ranges(
                    page_labels.ranges_after_delete(ranges, index, len(self.pages)) or None
                )

        self._page_cache_valid = False
        self._authored_font_cache.clear()

        # Re-map images (Shift indices)
        new_image_map = {}
        for idx, imgs in self._page_image_map.items():
            if idx < index:
                new_image_map[idx] = imgs
            elif idx > index:
                new_image_map[idx - 1] = imgs
        self._page_image_map = new_image_map

    def _delete_cos_page(self, index: int) -> None:
        """Remove a page from the COS page tree and update counts (Nested
        Tree support)."""
        if not self._cos_doc:
            return

        from .cos import PdfArray, PdfDictionary, PdfIndirectReference, PdfName

        # Use cache to find the specific leaf page object
        self._ensure_page_cache()
        if index < 0 or index >= len(self._page_refs):
            return

        obj_num = self._page_refs[index]
        page_dict = self._cos_doc.objects.get(obj_num)
        if not isinstance(page_dict, PdfDictionary):
            return

        self._clear_link_targets_to_page(obj_num)

        parent_ref = page_dict.mapping.get(PdfName("Parent"))
        if not parent_ref:
            return

        # 1. Remove leaf from its parent's Kids array
        parent = self._resolve(parent_ref)
        if isinstance(parent, PdfDictionary) and PdfName("Kids") in parent.mapping:
            kids = parent.mapping[PdfName("Kids")]
            if isinstance(kids, PdfArray):
                for i, kid in enumerate(kids.items):
                    if (
                        isinstance(kid, PdfIndirectReference)
                        and kid.object_number == obj_num
                    ):
                        del kids.items[i]
                        break

        # 2. Recursively update /Count in all ancestors (Structural Integrity fix)
        self._update_page_count_recursive(parent_ref, -1)

    def _clear_link_targets_to_page(self, object_number: int) -> None:
        """Remove local annotation targets that name a page being deleted."""
        if self._cos_doc is None:
            return
        catalog = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        named = named_destinations(catalog, self._resolve, self._load_budget)

        def targets_deleted_page(target: Any) -> bool:
            destination = explicit_destination(target, self._resolve, named)
            if destination is None or not destination.items:
                return False
            page = destination.items[0]
            return (
                isinstance(page, PdfIndirectReference)
                and page.object_number == object_number
            )

        for page_number in self._page_refs:
            if page_number == object_number:
                continue
            page = self._cos_doc.objects.get(page_number)
            if not isinstance(page, PdfDictionary):
                continue
            annotations = self._resolve(page.mapping.get(PdfName("Annots")))
            if not isinstance(annotations, PdfArray):
                continue
            for annotation_ref in annotations.items:
                annotation = self._resolve(annotation_ref)
                if not isinstance(annotation, PdfDictionary):
                    continue
                destination = annotation.mapping.get(PdfName("Dest"))
                if targets_deleted_page(destination):
                    annotation.mapping.pop(PdfName("Dest"), None)
                action = self._resolve(annotation.mapping.get(PdfName("A")))
                if not isinstance(action, PdfDictionary):
                    continue
                action_type = self._resolve(action.mapping.get(PdfName("S")))
                if action_type != PdfName("GoTo"):
                    continue
                if targets_deleted_page(action.mapping.get(PdfName("D"))):
                    annotation.mapping.pop(PdfName("A"), None)

    #: The page entries (ISO 32000-1 7.7.3.4) a page inherits from the /Pages
    #: nodes above it, which a move across the tree must not lose.
    _PAGE_INHERITED = ("Resources", "MediaBox", "CropBox", "Rotate")

    def _clear_page_inheritance(self) -> None:
        """Remove inherited properties from pages.

        This is used before re-inheriting after a page move, so that pages
        pick up the new inherited values from their new parent nodes.
        """
        if self._cos_doc is None:
            return

        from .cos import PdfDictionary, PdfIndirectReference, PdfName

        catalog = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        pages_ref = (
            catalog.mapping.get(PdfName("Pages"))
            if isinstance(catalog, PdfDictionary)
            else None
        )
        if not isinstance(pages_ref, PdfIndirectReference):
            return

        stack = [pages_ref]
        seen: set[int] = set()
        while stack:
            node_ref = stack.pop()
            node = self._resolve(node_ref)
            if not isinstance(node, PdfDictionary):
                continue
            number = node_ref.object_number
            if number in seen:
                continue
            seen.add(number)
            node_type = self._resolve(node.mapping.get(PdfName("Type")))
            if isinstance(node_type, PdfName) and node_type.name == "/Page":
                # Remove inherited properties from this page
                for key in self._PAGE_INHERITED:
                    name = PdfName(key)
                    if name in node.mapping:
                        del node.mapping[name]
                continue
            kids = self._resolve(node.mapping.get(PdfName("Kids")))
            if isinstance(kids, PdfArray) and kids.items:
                for kid in kids.items:
                    if isinstance(kid, PdfIndirectReference):
                        stack.append(kid)

    def _refresh_pages_list(self) -> None:
        """Update self.pages from the current page tree.

        This is called after page tree changes (e.g., page moves) to ensure
        the cached page rectangles reflect any inherited property changes.
        """
        if self._cos_doc is None:
            return

        # Clear the cached pages list
        self.pages = []
        # Re-traverse the page tree to get the current MediaBoxes
        root_ref = self._cos_doc.trailer.mapping.get(PdfName("Root"))
        if isinstance(root_ref, PdfIndirectReference):
            root = self._resolve(root_ref)
            if isinstance(root, PdfDictionary):
                pages_ref = root.mapping.get(PdfName("Pages"))
                if isinstance(pages_ref, PdfIndirectReference):
                    self._refresh_pages_from_node(pages_ref)
        # Debug: check if pages list is correct
        # print(f"_refresh_pages_list: pages = {self.pages}")

    def _refresh_pages_from_node(
        self, node_ref: Any, _depth: int = 1
    ) -> None:
        """Recursively traverse page tree and collect MediaBoxes."""
        from .cos import PdfArray, PdfDictionary, PdfName

        node = self._resolve(node_ref)
        if not isinstance(node, PdfDictionary):
            return
        self._load_budget.check(_depth, "max_nesting_depth", "page tree depth")

        node_type = self._get_name(node.mapping.get(PdfName("Type")))

        if node_type == "Page":
            mbox_obj = node.mapping.get(PdfName("MediaBox"))
            mbox = _usable_media_box(
                mbox_obj.items if isinstance(mbox_obj, PdfArray) else None,
                self._get_number,
            )
            self.pages.append(mbox)
        else:
            # Intermediate node - recurse into kids
            kids = self._resolve(node.mapping.get(PdfName("Kids")))
            if isinstance(kids, PdfArray) and kids.items:
                for kid in kids.items:
                    if isinstance(kid, PdfIndirectReference):
                        self._refresh_pages_from_node(kid, _depth + 1)

    def _materialize_page_inheritance(self) -> bool:
        """Write what each page inherits from its ancestors onto the page itself.

        A page tree may nest intermediate ``/Pages`` nodes, and ``/Resources``,
        ``/MediaBox``, ``/CropBox`` and ``/Rotate`` inherit down it (ISO 32000-1
        7.7.3.4). Reordering the tree moves pages under a different ancestor, so
        anything a page only inherits must be written on the page first or the
        move silently restyles it. Returns whether the tree was nested, the only
        case that needs this.
        """
        if self._cos_doc is None:
            return False

        from .cos import PdfArray, PdfDictionary, PdfIndirectReference, PdfName

        catalog = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        pages_ref = (
            catalog.mapping.get(PdfName("Pages"))
            if isinstance(catalog, PdfDictionary)
            else None
        )
        if not isinstance(pages_ref, PdfIndirectReference):
            return False

        nested = False
        seen: set[int] = set()
        # An explicit stack rather than recursion: an untrusted document may
        # nest the tree deeper than Python's own recursion limit allows.
        stack: list[tuple[PdfIndirectReference, dict[PdfName, object], int]] = [
            (pages_ref, {}, 1)
        ]
        while stack:
            node_ref, inherited, depth = stack.pop()
            node = self._resolve(node_ref)
            if not isinstance(node, PdfDictionary):
                continue
            self._load_budget.check(depth, "max_nesting_depth", "page tree depth")
            number = node_ref.object_number
            if number in seen:
                continue  # a malformed tree that loops back on itself
            seen.add(number)
            node_type = self._resolve(node.mapping.get(PdfName("Type")))
            if isinstance(node_type, PdfName) and node_type.name == "/Page":
                if inherited:
                    for key, value in inherited.items():
                        # Always inherit from parent; overwrite any existing value
                        node.mapping[key] = value
                continue
            # An intermediate node: its own inheritable entries apply to
            # everything below it unless a nearer ancestor already supplied one.
            child_inherited = dict(inherited)
            for key in self._PAGE_INHERITED:
                name = PdfName(key)
                if name in node.mapping and name not in child_inherited:
                    child_inherited[name] = self._resolve(node.mapping[name])
            kids = self._resolve(node.mapping.get(PdfName("Kids")))
            if isinstance(kids, PdfArray) and kids.items:
                nested = True
                for kid in kids.items:
                    if isinstance(kid, PdfIndirectReference):
                        stack.append((kid, child_inherited, depth + 1))
        return nested

    def move_page(self, source_index: int, target_index: int) -> None:
        """Move a page from *source_index* to *target_index* (both 0-based).

        The page itself moves: it keeps its object, so the links, bookmarks and
        named destinations that name it keep landing on it, and the form fields
        whose widgets sit on it stay whole -- which a copy-then-delete reorder
        cannot promise. Page labels follow their pages, the way an interleave
        or an assembly of pages from several documents does.

        Raises
        ------
        IndexError
            If either index is not an existing page.
        """
        self._ensure_not_disposed()
        count = len(self.pages)
        if not 0 <= source_index < count:
            raise IndexError(f"Page index out of range: {source_index}")
        if not 0 <= target_index < count:
            raise IndexError(f"Page index out of range: {target_index}")
        if source_index == target_index:
            return
        self._ensure_page_cache()
        if len(self._page_refs) != count:
            raise PdfValidationException(
                f"The page tree names {len(self._page_refs)} page(s) but "
                f"{count} page(s) are known; the document is malformed"
            )
        self._materialize_page_inheritance()
        # Refresh the cached pages list to reflect the inherited values
        # before the move, so _order_pages reorders the correct values.
        self._refresh_pages_list()
        # A position list, where position *target_index* takes the page that
        # *source_index* held: the permutation _order_pages applies to the page
        # tree and every view of it.
        order = list(range(count))
        order.insert(target_index, order.pop(source_index))
        from .interleave import _order_pages

        _order_pages(self, order)
        # The _order_pages function flattens the page tree, so the intermediate
        # nodes are no longer referenced. The pages already have their inherited
        # values written onto them from _materialize_page_inheritance(), so we
        # don't need to do anything else.
        # Refresh the cached pages list to update the MediaBox from the page tree.
        self._refresh_pages_list()

    def reverse(self) -> None:
        """Reverse the order of pages in-place.

        The first page becomes the last, the second-to-last becomes the second,
        etc. The method modifies the collection and the underlying document;
        no new document is created.

        If the document is empty or has one page, the method is a no-op.

        The operation preserves all page metadata and properties (e.g., rotation,
        annotations, form fields, page labels, bookmarks that point to pages).
        """
        self._ensure_not_disposed()
        count = len(self.pages)
        if count <= 1:
            return

        # Ensure page cache is valid before reordering
        self._ensure_page_cache()
        if len(self._page_refs) != count:
            raise PdfValidationException(
                f"The page tree names {len(self._page_refs)} page(s) but "
                f"{count} page(s) are known; the document is malformed"
            )

        # Materialize page inheritance so pages retain their properties
        self._materialize_page_inheritance()

        # Refresh the cached pages list to reflect inherited values
        # before the reversal, so _order_pages reorders the correct values.
        self._refresh_pages_list()

        # Create reversed order list: [n-1, n-2, ..., 1, 0]
        order = list(range(count - 1, -1, -1))

        from .interleave import _order_pages

        _order_pages(self, order)

        # Refresh the cached pages list to update the MediaBox from the page tree.
        self._refresh_pages_list()


    def add(self, page: Any) -> None:
        """Add a page to the end with COS synchronization."""
        self.insert(len(self.pages), page)

    def copy_page(self, source_index: int, at_index: int) -> None:
        """Insert a copy of this document's page *source_index* at *at_index*.

        The copy keeps what the page declares -- resources, rotation, boxes --
        because a page without its ``/Resources`` draws nothing: every font and
        image its content names resolves to no object. Annotations are copied
        as new objects so the two pages do not share them, except **widget**
        annotations, which are a form field's presence on a page: duplicating
        one would put a single field in two places, where typing in either
        changes both.
        """
        self._ensure_not_disposed()
        self._ensure_cos()
        if source_index < 0 or source_index >= len(self.pages):
            raise PdfValidationException("Source page index out of range")
        source = self._get_page_dict(source_index)
        if not isinstance(source, PdfDictionary):
            raise PdfValidationException("Source page is not a page dictionary")
        self.insert(
            at_index,
            (self.pages[source_index], self.get_page_content(source_index)),
            _source=source,
        )
        target = at_index if at_index <= len(self.pages) - 1 else len(self.pages) - 1
        self._copy_page_annotations(source, target)

    def _copy_page_annotations(self, source: PdfDictionary, target_index: int) -> None:
        """Give the page at *target_index* its own copies of *source*'s annots."""
        annots = self._resolve(source.mapping.get(PdfName("Annots")))
        if not isinstance(annots, PdfArray) or not annots.items:
            return
        page_ref = self._cos_doc.reference(self._page_obj_ids[target_index])
        page = self._resolve(page_ref)
        copied: list[Any] = []
        for item in annots.items:
            annot = self._resolve(item)
            if not isinstance(annot, PdfDictionary):
                continue
            if self._get_name(annot.mapping.get(PdfName("Subtype"))) == "Widget":
                continue
            clone = PdfDictionary(dict(annot.mapping))
            clone.mapping[PdfName("P")] = page_ref
            copied.append(self._cos_doc.register_object(clone))
        if copied:
            page.mapping[PdfName("Annots")] = PdfArray(copied)

    def insert(self, index: int, page: Any, *, _source: Any = None) -> None:
        """Insert a page at index with COS synchronization."""
        self._ensure_not_disposed()
        self._ensure_cos()  # Ensure COS doc exists for new PDFs
        if index < 0 or index > len(self.pages):
            raise PdfValidationException("Index out of range")

        if isinstance(page, tuple) and len(page) >= 2:
            media_box, content = page[0], page[1] if len(page) > 1 else b""
        else:
            media_box = getattr(page, "media_box", (0, 0, 612, 792))
            content = getattr(page, "content", b"")

        self.pages.insert(index, media_box)
        self.page_contents.insert(index, content if isinstance(content, bytes) else b"")

        if hasattr(self, "_page_obj_ids"):
            self._page_obj_ids.insert(index, 0)
        if hasattr(self, "_content_obj_ids"):
            self._content_obj_ids.insert(index, 0)

        # Shift image map
        new_image_map = {}
        for idx, imgs in self._page_image_map.items():
            if idx < index:
                new_image_map[idx] = imgs
            else:
                new_image_map[idx + 1] = imgs
        self._page_image_map = new_image_map

        self._page_cache_valid = False
        self._authored_font_cache.clear()
        if self._cos_doc:
            self._create_cos_page(index, media_box, content, _source)
            ranges = self.page_label_ranges()
            if ranges is not None:
                self.set_page_label_ranges(page_labels.ranges_after_insert(ranges, index))

    def add_page_break(self) -> None:
        """Add a blank page."""
        self._ensure_not_disposed()
        self.add(((0, 0, 612, 792), b""))

    # ---------------------------------------------------------------------------
    # Page labels
    # ---------------------------------------------------------------------------
    def page_label_ranges(self) -> list[tuple[int, page_labels.LabelRange]] | None:
        """The ``/PageLabels`` ranges by first page, or ``None`` when there are none."""
        self._ensure_not_disposed()
        return page_labels.read_ranges(self)

    def set_page_label_ranges(
        self, ranges: list[tuple[int, page_labels.LabelRange]] | None
    ) -> None:
        """Replace the ``/PageLabels`` ranges; ``None`` removes the labels."""
        self._ensure_not_disposed()
        self._ensure_cos()
        page_labels.write_ranges(self, ranges)

    def _page_label_values(self) -> list[page_labels.LabelValue] | None:
        """Every page's label rule and number, or ``None`` without labels."""
        ranges = self.page_label_ranges()
        return None if ranges is None else page_labels.label_values(ranges, len(self.pages))

    def page_label(self, index: int) -> str | None:
        """The label a viewer shows for page *index*, or ``None`` without labels."""
        ranges = self.page_label_ranges()
        return None if ranges is None else page_labels.label_at(ranges, index)

    # ---------------------------------------------------------------------------
    # Annotations
    # ---------------------------------------------------------------------------

    def _register_annotation_appearance(
        self,
        rect: tuple[float, float, float, float],
        ap_spec: dict[str, Any],
        resources: PdfDictionary | None = None,
    ) -> PdfIndirectReference:
        """Create a registered /AP dictionary with /N form XObject for *ap_spec*.

        *ap_spec* must be ``{\"N\": bytes}`` — PDF content bytes in the form's
        coordinate system (origin lower-left of the annotation rectangle, width
        and height matching ``Rect``). *resources* is an optional ``/Resources``
        dictionary for the form (e.g. an ``/ExtGState`` for blend modes).
        """
        if self._cos_doc is None:
            raise AsposePdfException("COS document required for annotation appearance")
        n_raw = ap_spec.get("N")
        if not isinstance(n_raw, (bytes, bytearray)):
            raise TypeError("AP['N'] must be bytes")
        n_bytes = bytes(n_raw)
        llx, lly, urx, ury = (
            float(rect[0]),
            float(rect[1]),
            float(rect[2]),
            float(rect[3]),
        )
        w = urx - llx
        h = ury - lly
        mapping = {
            PdfName("Type"): PdfName("XObject"),
            PdfName("Subtype"): PdfName("Form"),
            PdfName("FormType"): PdfNumber(1),
            PdfName("BBox"): PdfArray(
                [
                    PdfNumber(0),
                    PdfNumber(0),
                    PdfNumber(w),
                    PdfNumber(h),
                ]
            ),
        }
        if isinstance(resources, PdfDictionary):
            mapping[PdfName("Resources")] = resources
        stream = PdfStream(content=n_bytes, mapping=mapping)
        stream_ref = self._cos_doc.register_object(stream)
        ap_dict = PdfDictionary({PdfName("N"): stream_ref})
        return self._cos_doc.register_object(ap_dict)

    def _button_icon_spec(self, mk: PdfDictionary):
        """Return ``(name, ref, width, height)`` for a widget's ``/MK /I``."""
        ref = mk.mapping.get(PdfName("I"))
        form = self._resolve(ref)
        if not isinstance(form, PdfStream):
            return None
        bbox = self._cos_number_list(form.mapping.get(PdfName("BBox")))
        if not bbox or len(bbox) != 4:
            return None
        width = abs(float(bbox[2]) - float(bbox[0]))
        height = abs(float(bbox[3]) - float(bbox[1]))
        if width <= 0 or height <= 0:
            return None
        return ("Icon", ref, width, height)

    def _register_form_xobject(
        self, w: float, h: float, gen: Any
    ) -> PdfIndirectReference:
        """Register a form XObject (``BBox [0 0 w h]``) from a GeneratedAppearance."""
        resources = self._build_appearance_resources(
            gen.ext_gstates, gen.fonts, getattr(gen, "xobjects", None)
        )
        mapping = {
            PdfName("Type"): PdfName("XObject"),
            PdfName("Subtype"): PdfName("Form"),
            PdfName("FormType"): PdfNumber(1),
            PdfName("BBox"): PdfArray(
                [PdfNumber(0), PdfNumber(0), PdfNumber(w), PdfNumber(h)]
            ),
        }
        if isinstance(resources, PdfDictionary):
            mapping[PdfName("Resources")] = resources
        return self._cos_doc.register_object(
            PdfStream(content=gen.content, mapping=mapping)
        )

    def _build_appearance_resources(
        self,
        ext_gstates: dict[str, dict[str, Any]],
        fonts: dict[str, dict[str, Any]] | None = None,
        xobjects: dict[str, Any] | None = None,
    ) -> PdfDictionary | None:
        """Build a form ``/Resources`` for generated ExtGState/Font/XObject."""
        if not ext_gstates and not fonts and not xobjects:
            return None
        resources = PdfDictionary({})
        if xobjects:
            resources.mapping[PdfName("XObject")] = PdfDictionary(
                {PdfName(name): ref for name, ref in xobjects.items()}
            )
        if ext_gstates:
            gs_dict = PdfDictionary({})
            for name, params in ext_gstates.items():
                entry = PdfDictionary({})
                for key, value in params.items():
                    if key == "BM":
                        entry.mapping[PdfName("BM")] = PdfName(str(value))
                    elif key in ("ca", "CA"):
                        entry.mapping[PdfName(key)] = PdfNumber(float(value))
                gs_dict.mapping[PdfName(str(name))] = entry
            resources.mapping[PdfName("ExtGState")] = gs_dict
        if fonts:
            font_dict = PdfDictionary({})
            for name, spec in fonts.items():
                fd = PdfDictionary({PdfName("Type"): PdfName("Font")})
                for key, value in spec.items():
                    fd.mapping[PdfName(str(key))] = PdfName(str(value))
                font_dict.mapping[PdfName(str(name))] = (
                    self._cos_doc.register_object(fd)
                )
            resources.mapping[PdfName("Font")] = font_dict
        return resources

    def generate_annotation_appearance(
        self, page_index: int, annot_index: int, *, force: bool = False
    ) -> bool:
        """Synthesise an ``/AP /N`` appearance for one annotation.

        Returns ``True`` when the annotation has an appearance after the call —
        either because one already existed (and *force* is ``False``) or because
        one was generated. Returns ``False`` for unsupported subtypes or when the
        required geometry is missing. With *force*, an existing appearance is
        regenerated.
        """
        self._ensure_not_disposed()
        self._ensure_cos()
        if self._cos_doc is None:
            return False
        if page_index < 0 or page_index >= len(self._page_obj_ids):
            return False
        page_id = self._page_obj_ids[page_index]
        page_dict = self._cos_doc.objects.get(page_id) if page_id else None
        if not isinstance(page_dict, PdfDictionary):
            return False
        annots = self._resolve(page_dict.mapping.get(PdfName("Annots")))
        if not isinstance(annots, PdfArray):
            return False
        if annot_index < 0 or annot_index >= len(annots.items):
            return False
        annot = self._resolve(annots.items[annot_index])
        if not isinstance(annot, PdfDictionary):
            return False

        has_ap = isinstance(
            self._resolve(annot.mapping.get(PdfName("AP"))), PdfDictionary
        )
        if has_ap and not force:
            return True

        stream = self.build_annotation_appearance(annot)
        if stream is None:
            return False
        rect = self._get_cos_rect(annot.mapping.get(PdfName("Rect")))
        annot.mapping[PdfName("AP")] = self._register_annotation_appearance(
            rect,
            {"N": stream.content},
            self._resolve(stream.mapping.get(PdfName("Resources"))),
        )
        return True

    def build_annotation_appearance(self, annot: PdfDictionary) -> PdfStream | None:
        """The appearance an annotation describes but does not carry.

        An annotation without an ``/AP`` is not invisible: a reader draws it
        from the properties it does carry -- a ``Square``'s ``/IC`` and ``/C``,
        a ``Line``'s ``/L``, a ``Highlight``'s ``/QuadPoints`` (ISO 32000-1
        12.5.2, and the note in 12.5.5 that a viewer generates what is missing).

        The stream is built and handed back rather than stored, so a renderer
        can draw an annotation without writing to the document it is drawing.
        :meth:`generate_appearance` is the same thing kept.
        """
        from .appearance import build_appearance

        subtype = self._get_cos_name(annot.mapping.get(PdfName("Subtype")))
        rect = self._get_cos_rect(annot.mapping.get(PdfName("Rect")))
        props = self._extract_annotation_properties(annot)
        # /Contents is a reserved key (not surfaced as a property) but text-bearing
        # subtypes (FreeText, Stamp) need it, so add its decoded text here.
        contents = self._resolve(annot.mapping.get(PdfName("Contents")))
        if isinstance(contents, PdfString):
            props.setdefault("Contents", decode_pdf_text_string(contents))
        generated = build_appearance(subtype, rect, props)
        if generated is None:
            return None
        width = float(rect[2]) - float(rect[0])
        height = float(rect[3]) - float(rect[1])
        mapping = {
            PdfName("Type"): PdfName("XObject"),
            PdfName("Subtype"): PdfName("Form"),
            PdfName("FormType"): PdfNumber(1),
            PdfName("BBox"): PdfArray(
                [PdfNumber(0), PdfNumber(0), PdfNumber(width), PdfNumber(height)]
            ),
        }
        resources = self._build_appearance_resources(
            generated.ext_gstates, generated.fonts
        )
        if isinstance(resources, PdfDictionary):
            mapping[PdfName("Resources")] = resources
        return PdfStream(content=generated.content, mapping=mapping)

    def generate_appearances(
        self, page_index: int | None = None, *, force: bool = False
    ) -> int:
        """Generate missing appearances across a page (or all pages).

        Returns the number of appearances created. Annotations that already have
        an appearance are left untouched unless *force* is given.
        """
        self._ensure_not_disposed()
        self._ensure_cos()
        if self._cos_doc is None:
            return 0
        pages = (
            range(len(self.pages)) if page_index is None else [page_index]
        )
        created = 0
        for pi in pages:
            existing = self.get_annotations(pi)
            for ai, entry in enumerate(existing):
                had_ap = bool(entry.get("has_AP", False))
                if had_ap and not force:
                    continue
                if self.generate_annotation_appearance(pi, ai, force=force):
                    created += 1
        return created

    def get_annotations(self, page_index: int) -> list[dict[str, Any]]:
        """Get annotations for a page."""
        self._ensure_not_disposed()
        if self._cos_doc is None:
            return []
        if page_index < 0 or page_index >= len(self.pages):
            return []
        page_dict = self._get_page_dict(page_index)
        if not isinstance(page_dict, PdfDictionary):
            return []

        annots = page_dict.mapping.get(PdfName("Annots"))
        if annots is None:
            return []

        resolved_annots = self._resolve(annots)
        if not isinstance(resolved_annots, PdfArray):
            return []
        self._load_budget.check(
            len(resolved_annots.items),
            "max_container_items",
            "page annotation entries",
        )

        results = []
        for annot_ref in resolved_annots.items:
            annot_dict = self._resolve(annot_ref)
            if isinstance(annot_dict, PdfDictionary):
                entry: dict[str, Any] = {
                    "Subtype": self._get_cos_name(
                        annot_dict.mapping.get(PdfName("Subtype"))
                    ),
                    "Rect": self._get_cos_rect(annot_dict.mapping.get(PdfName("Rect"))),
                    "Contents": self._get_cos_string(
                        annot_dict.mapping.get(PdfName("Contents"))
                    ),
                    "T": self._get_cos_string(annot_dict.mapping.get(PdfName("T"))),
                    "has_AP": False,
                }
                ap = self._resolve(annot_dict.mapping.get(PdfName("AP")))
                if isinstance(ap, PdfDictionary):
                    n = self._resolve(ap.get(PdfName("N")))
                    if isinstance(n, PdfDictionary):
                        entry["has_AP"] = True
                    if isinstance(n, PdfStream):
                        entry["AP_N"] = n.content
                entry["Properties"] = self._extract_annotation_properties(annot_dict)
                results.append(entry)
                self._load_budget.check(
                    len(results),
                    "max_container_items",
                    "extracted page annotations",
                )
        return results

    def get_annotation(self, page_index: int, annot_index: int) -> dict[str, Any] | None:
        """Get a single annotation by index without scanning all annotations.

        This is an optimized version of get_annotations() when you only need
        one annotation. It resolves the annotation reference directly without
        scanning the entire /Annots array.
        """
        self._ensure_not_disposed()
        if self._cos_doc is None:
            return None
        if page_index < 0 or page_index >= len(self.pages):
            return None
        page_dict = self._get_page_dict(page_index)
        if not isinstance(page_dict, PdfDictionary):
            return None

        annots = page_dict.mapping.get(PdfName("Annots"))
        if annots is None:
            return None

        resolved_annots = self._resolve(annots)
        if not isinstance(resolved_annots, PdfArray):
            return None

        if annot_index < 0 or annot_index >= len(resolved_annots.items):
            return None

        annot_ref = resolved_annots.items[annot_index]
        annot_dict = self._resolve(annot_ref)
        if not isinstance(annot_dict, PdfDictionary):
            return None

        entry: dict[str, Any] = {
            "Subtype": self._get_cos_name(
                annot_dict.mapping.get(PdfName("Subtype"))
            ),
            "Rect": self._get_cos_rect(annot_dict.mapping.get(PdfName("Rect"))),
            "Contents": self._get_cos_string(
                annot_dict.mapping.get(PdfName("Contents"))
            ),
            "T": self._get_cos_string(annot_dict.mapping.get(PdfName("T"))),
            "has_AP": False,
        }
        ap = self._resolve(annot_dict.mapping.get(PdfName("AP")))
        if isinstance(ap, PdfDictionary):
            n = self._resolve(ap.get(PdfName("N")))
            if isinstance(n, PdfDictionary):
                entry["has_AP"] = True
            if isinstance(n, PdfStream):
                entry["AP_N"] = n.content
        entry["Properties"] = self._extract_annotation_properties(annot_dict)
        return entry

    # Keys handled explicitly elsewhere (or unsafe to round-trip generically);
    # every other entry of an annotation dictionary travels through the generic
    # property channel so all subtypes preserve their defining attributes.
    _RESERVED_ANNOT_KEYS = frozenset(
        {
            "/Type",
            "/Subtype",
            "/Rect",
            "/Contents",
            "/T",
            "/AP",
            "/P",
            "/Parent",
        }
    )

    def _annotation_cos_to_value(
        self,
        obj: Any,
        *,
        _depth: int = 0,
        _active: set[int] | None = None,
        _item_count: list[int] | None = None,
    ) -> Any:
        """Convert a COS annotation property value into a plain Python value."""
        obj = self._resolve(obj)
        active = _active if _active is not None else set()
        item_count = _item_count if _item_count is not None else [0]
        if (
            isinstance(obj, PdfDictionary)
            and self._get_name(obj.mapping.get(PdfName("Type"))) == "Page"
        ):
            # A page is never a property *value*. Inlining one copied the
            # page into the property, and since a page lists the annotations
            # on it, the walk came back to the annotation it started from --
            # which is where the "cycle" came from. A page named where a
            # destination belongs is handled as an array below; this is every
            # other place a reference to one turns up.
            return None
        if isinstance(obj, PdfDictionary) and self._is_annotation_dict(obj):
            # Nor is another annotation. A note's /Popup is an annotation
            # whose /Parent is the note, and a reply's /IRT is the note it
            # answers: inlined, the walk went note -> popup -> note -> popup
            # and raised "cycle" for every comment Acrobat writes. Each of
            # them is on the page's own /Annots and read there; an update
            # writes only the entries it changes, so these references stay.
            return None
        if isinstance(obj, PdfBoolean):
            return obj.value
        if isinstance(obj, PdfNumber):
            return obj.value
        if isinstance(obj, PdfName):
            return AnnotationName(obj.name.lstrip("/"))
        if isinstance(obj, PdfStream):
            # Stream-valued entries (rare for annotations) are not surfaced here.
            return None
        if isinstance(obj, PdfString):
            return decode_pdf_text_string(obj)
        if isinstance(obj, PdfArray):
            destination = self._destination_from_cos(obj)
            if destination is _UNRESOLVED_DESTINATION:
                return None
            if destination is not None:
                return destination
            depth = _depth + 1
            self._load_budget.check(
                depth,
                "max_nesting_depth",
                "annotation property depth",
            )
            self._load_budget.check(
                len(obj.items),
                "max_container_items",
                "annotation property array items",
            )
            obj_id = id(obj)
            if obj_id in active:
                raise PdfParseException("Annotation property graph contains a cycle")
            active.add(obj_id)
            try:
                result: list[Any] = []
                for item in obj.items:
                    item_count[0] += 1
                    self._load_budget.check(
                        item_count[0],
                        "max_container_items",
                        "converted annotation property items",
                    )
                    result.append(
                        self._annotation_cos_to_value(
                            item,
                            _depth=depth,
                            _active=active,
                            _item_count=item_count,
                        )
                    )
                return result
            finally:
                active.remove(obj_id)
        if isinstance(obj, PdfDictionary):
            depth = _depth + 1
            self._load_budget.check(
                depth,
                "max_nesting_depth",
                "annotation property depth",
            )
            self._load_budget.check(
                len(obj.mapping),
                "max_container_items",
                "annotation property dictionary items",
            )
            obj_id = id(obj)
            if obj_id in active:
                raise PdfParseException("Annotation property graph contains a cycle")
            active.add(obj_id)
            try:
                result_dict: dict[str, Any] = {}
                for key, value in obj.mapping.items():
                    item_count[0] += 1
                    self._load_budget.check(
                        item_count[0],
                        "max_container_items",
                        "converted annotation property items",
                    )
                    if isinstance(key, PdfName):
                        result_dict[key.name.lstrip("/")] = (
                            self._annotation_cos_to_value(
                                value,
                                _depth=depth,
                                _active=active,
                                _item_count=item_count,
                            )
                        )
                return result_dict
            finally:
                active.remove(obj_id)
        return None

    def _extract_annotation_properties(
        self, annot_dict: PdfDictionary
    ) -> dict[str, Any]:
        """Collect type-specific annotation entries for the public surface."""
        props: dict[str, Any] = {}
        item_count = [0]
        for key, value in annot_dict.mapping.items():
            if not isinstance(key, PdfName):
                continue
            if key.name in self._RESERVED_ANNOT_KEYS:
                continue
            converted = self._annotation_cos_to_value(
                value,
                _item_count=item_count,
            )
            if converted is not None:
                props[key.name.lstrip("/")] = converted
                self._load_budget.check(
                    len(props),
                    "max_container_items",
                    "annotation properties",
                )
        return props

    def _apply_annotation_properties(
        self, annot: PdfDictionary, properties: dict[str, Any]
    ) -> None:
        """Write type-specific properties onto *annot* (``None`` removes a key)."""
        for name, value in properties.items():
            pdf_key = PdfName(str(name))
            if pdf_key.name in self._RESERVED_ANNOT_KEYS:
                continue
            if value is None:
                annot.mapping.pop(pdf_key, None)
            else:
                annot.mapping[pdf_key] = self._annotation_property_to_cos(value)

    def _annotation_property_to_cos(self, value: Any) -> Any:
        """Like :func:`annotation_value_to_cos`, but resolving destinations.

        ``cos.py`` knows nothing of pages, so it cannot turn a
        :class:`~aspose_pdf.interactive.Destination` back into the page
        reference it came from. The recursion is here because a destination
        also appears nested, as the ``/D`` of a ``/GoTo`` action.
        """
        from ..interactive import Destination

        if isinstance(value, Destination):
            return self._destination_cos(value, self._make_page_ref)
        if isinstance(value, dict):
            # Action subtype keys "S" and "N" must be PdfName per ISO 32000-1 Table 196.
            # Check if this is an action dictionary (has "S" key with a known action subtype value)
            # and handle "S"/"N" specially.
            known_action_subtypes = frozenset(
                {"URI", "GoTo", "GoToR", "Named", "Launch", "Hide", "SubmitForm", "ResetForm"}
            )
            s_value = value.get("S")
            is_action = isinstance(s_value, str) and s_value in known_action_subtypes
            return PdfDictionary(
                {
                    PdfName(str(key)): (
                        PdfName(str(item))
                        if is_action and key in ("S", "N")
                        else self._annotation_property_to_cos(item)
                    )
                    for key, item in value.items()
                }
            )
        if isinstance(value, (list, tuple)):
            return PdfArray([self._annotation_property_to_cos(item) for item in value])
        return annotation_value_to_cos(value)

    def _get_cos_name(self, val: Any) -> str:
        if isinstance(val, PdfName):
            return val.name.lstrip("/")
        return ""

    def _get_cos_rect(self, val: Any) -> tuple[float, float, float, float]:
        if isinstance(val, PdfArray) and len(val.items) >= 4:
            try:
                return tuple(float(getattr(i, "value", i)) for i in val.items[:4])
            except (TypeError, ValueError):
                pass
        return (0, 0, 0, 0)

    def _get_cos_string(self, val: Any) -> str:
        if isinstance(val, PdfString):
            return decode_pdf_text_string(val)
        return ""

    def add_annotation(self, page_index: int, data: dict[str, Any]) -> int | None:
        """Add an annotation to a page, and return the index it was added at."""
        self._ensure_not_disposed()
        self._ensure_cos()
        if self._cos_doc is None:
            return
        if page_index < 0 or page_index >= len(self._page_obj_ids):
            return

        page_id = self._page_obj_ids[page_index]
        if page_id == 0:
            return

        page_dict = self._cos_doc.objects.get(page_id)
        if not isinstance(page_dict, PdfDictionary):
            return

        # Create annotation dictionary
        annot = PdfDictionary(
            {
                PdfName("Type"): PdfName("Annot"),
                PdfName("Subtype"): PdfName(data.get("Subtype", "Text")),
                PdfName("Rect"): PdfArray(
                    [PdfNumber(v) for v in data.get("Rect", (0, 0, 100, 100))]
                ),
                PdfName("Contents"): PdfString(data.get("Contents", "")),
            }
        )
        if data.get("T"):
            annot.mapping[PdfName("T")] = PdfString(data["T"])
        if data.get("DA"):
            # DA can be a string (for FreeText annotations) - write as PdfString
            annot.mapping[PdfName("DA")] = PdfString(data["DA"])

        ap_spec = data.get("AP")
        if isinstance(ap_spec, dict) and isinstance(
            ap_spec.get("N"), (bytes, bytearray)
        ):
            rect = tuple(float(x) for x in data.get("Rect", (0, 0, 100, 100)))
            try:
                annot.mapping[PdfName("AP")] = self._register_annotation_appearance(
                    rect, ap_spec
                )
            except TypeError:
                pass

        properties = data.get("Properties")
        if isinstance(properties, dict):
            self._apply_annotation_properties(annot, properties)

        annot_ref = self._cos_doc.register_object(annot)

        annots_ref = page_dict.mapping.get(PdfName("Annots"))
        if annots_ref is None:
            annots_array = PdfArray([annot_ref])
            page_dict.mapping[PdfName("Annots")] = annots_array
        else:
            annots_array = self._resolve(annots_ref)
            if isinstance(annots_array, PdfArray):
                annots_array.items.append(annot_ref)
        # The index it landed at, which is what a caller linking one annotation
        # to another has to name it by.
        return len(annots_array.items) - 1 if isinstance(annots_array, PdfArray) else None

    # -- typed interactive targets (actions / destinations) ---------------

    def _make_page_ref(self, index: int) -> Any:
        """Reference the page at *index* as the page tree currently lists it.

        ``_page_obj_ids`` is a shadow list maintained by hand across edits and
        it is wrong between an edit and the next save: an inserted page leaves
        a ``0`` placeholder behind, which both shifts every page after it and
        serialises as ``0 0 R`` -- object 0 is the head of the free list
        (ISO 32000-1 7.5.4) and is never a real object, so a viewer following
        the destination arrives nowhere. The tree walk is the account that is
        right at every moment.
        """
        refs = self._page_reference_numbers()
        if not refs:
            raise PdfValidationException("the document has no page to point at")
        idx = max(0, min(int(index), len(refs) - 1))
        return self._cos_doc.reference(refs[idx])

    def _page_reference_numbers(self) -> list[int]:
        """Object numbers of the pages, in the order the page tree lists them.

        The cache itself, for reading: a destination is resolved once per
        annotation entry and copying the list each time would cost more than
        the lookup.
        """
        self._ensure_page_cache()
        return self._page_refs

    def _page_index_of(self, ref: Any) -> int | None:
        """Zero-based index of the page *ref* names, or ``None`` for no page.

        *ref* is an indirect reference; its caller has already established
        that, because a destination that names its page any other way is not
        one this document can resolve.
        """
        refs = self._page_reference_numbers()
        try:
            return refs.index(ref.object_number)
        except ValueError:
            return None

    def _is_annotation_dict(self, obj: PdfDictionary) -> bool:
        """Whether *obj* is an annotation dictionary (ISO 32000-1 12.5.2).

        ``/Type /Annot`` is optional, so an untyped dictionary with the two
        entries every annotation must have -- ``/Subtype`` and ``/Rect`` --
        counts too.
        """
        kind = self._get_name(obj.mapping.get(PdfName("Type")))
        if kind is not None:
            return kind == "Annot"
        return PdfName("Subtype") in obj.mapping and PdfName("Rect") in obj.mapping

    def _destination_from_cos(self, obj: Any) -> Any:
        """This document's view of :func:`destination_from_cos`."""
        return destination_from_cos(obj, self._resolve, self._page_index_of)

    def _destination_cos(self, dest: Any, make_ref: Any) -> PdfArray:
        from .cos import PdfNull

        kind, params = dest._spec()
        from aspose_pdf._page_numbers import page_index

        items: list[Any] = [make_ref(page_index(dest.page)), PdfName(kind)]
        for param in params:
            items.append(PdfNull() if param is None else PdfNumber(float(param)))
        return PdfArray(items)

    def _action_cos(self, action: Any) -> PdfDictionary:
        from aspose_pdf.pages import Page

        from ..interactive import Destination, FitDestination

        spec = action._spec()
        mapping: dict[Any, Any] = {PdfName("Type"): PdfName("Action")}
        for key, value in spec.items():
            pdf_key = PdfName(key)
            if key in ("S", "N"):
                mapping[pdf_key] = PdfName(str(value))
            elif key == "D" and spec.get("S") == "GoToR" and isinstance(value, str):
                mapping[pdf_key] = (
                    PdfName(str(value))
                    if isinstance(value, AnnotationName)
                    else PdfString(_destination_name_bytes(value))
                )
            elif isinstance(value, Destination):
                if spec.get("S") == "GoToR":  # remote page *number*, not a ref
                    mapping[pdf_key] = self._destination_cos(
                        value, lambda index: PdfNumber(int(index))
                    )
                else:
                    mapping[pdf_key] = self._destination_cos(value, self._make_page_ref)
            elif isinstance(value, Page):
                # Convert Page to FitDestination for GoTo actions
                destination = FitDestination(page=value.number)
                mapping[pdf_key] = self._destination_cos(destination, self._make_page_ref)
            elif isinstance(value, bool):
                mapping[pdf_key] = PdfBoolean(value)
            elif isinstance(value, int):
                mapping[pdf_key] = PdfNumber(value)
            elif isinstance(value, (list, tuple)):
                # /Fields and /T carry fully qualified field names.
                mapping[pdf_key] = PdfArray(
                    [_pdf_text_string(str(item)) for item in value]
                )
            else:
                # Handle XYZExplicitDestination by converting to Destination
                # Check for XYZExplicitDestination using duck typing
                if hasattr(value, "_to_destination"):
                    destination = value._to_destination()
                    mapping[pdf_key] = self._destination_cos(
                        destination, self._make_page_ref
                    )
                else:
                    mapping[pdf_key] = PdfString(str(value))
        return PdfDictionary(mapping)

    def _interactive_target_cos(self, target: Any) -> tuple[Any, str]:
        """Return ``(cos_object, key)`` where key is ``Dest`` or ``A``."""
        from ..interactive import Action, Destination

        if isinstance(target, Destination):
            return self._destination_cos(target, self._make_page_ref), "Dest"
        if isinstance(target, Action):
            return self._action_cos(target), "A"
        if isinstance(target, str):
            # A named destination: the name itself goes in /Dest (12.3.2.3), and
            # the catalog says where it lands. Reading one back gives the name
            # again, so this is the inverse of what the property channel reports.
            return PdfString(_destination_name_bytes(target)), "Dest"
        # Handle XYZExplicitDestination by converting to Destination
        if hasattr(target, "_to_destination"):
            destination = target._to_destination()
            return self._destination_cos(destination, self._make_page_ref), "Dest"
        raise TypeError(
            "target must be an Action, a Destination, or the name of one"
        )

    def _build_button_icon(self, data: bytes) -> tuple[Any, int, int]:
        """Wrap image *data* in a form XObject usable as ``/MK /I``.

        A button icon must be a *form* XObject (ISO 32000-1 table 189), so the
        image is registered on its own and drawn by a one-operator form whose
        BBox is the image's pixel box. Returns ``(form_ref, width, height)``.
        """
        from .content_authoring import prepare_image

        image = prepare_image(
            bytes(data), limits=self._load_limits, budget=self._load_budget
        )
        image_ref = self._register_image_xobject(image)

        content = (
            f"q {image.width} 0 0 {image.height} 0 0 cm /Icon Do Q\n"
        ).encode("ascii")
        form = PdfStream(
            content=content,
            mapping={
                PdfName("Type"): PdfName("XObject"),
                PdfName("Subtype"): PdfName("Form"),
                PdfName("FormType"): PdfNumber(1),
                PdfName("BBox"): PdfArray(
                    [
                        PdfNumber(0),
                        PdfNumber(0),
                        PdfNumber(image.width),
                        PdfNumber(image.height),
                    ]
                ),
                PdfName("Resources"): PdfDictionary(
                    {
                        PdfName("XObject"): PdfDictionary(
                            {PdfName("Icon"): image_ref}
                        )
                    }
                ),
                PdfName("Length"): PdfNumber(len(content)),
            },
        )
        return self._cos_doc.register_object(form), image.width, image.height

    def _widget_action_cos(self, target: Any) -> PdfDictionary:
        """Return an ``/A`` action dict for a widget; a Destination becomes GoTo."""
        from ..interactive import Action, Destination, GoToAction

        if isinstance(target, Destination):
            target = GoToAction(target)
        if not isinstance(target, Action):
            raise TypeError("a button action must be an Action or Destination")
        return self._action_cos(target)

    def add_link(
        self,
        page_index: int,
        rect: Sequence[float],
        target: Any,
    ) -> None:
        """Add a ``/Link`` annotation with a typed action or destination."""
        self._ensure_not_disposed()
        self._ensure_cos()
        if self._cos_doc is None:
            return
        if page_index < 0 or page_index >= len(self._page_obj_ids):
            return
        page_id = self._page_obj_ids[page_index]
        page_dict = self._cos_doc.objects.get(page_id) if page_id else None
        if not isinstance(page_dict, PdfDictionary):
            return
        cos_target, key = self._interactive_target_cos(target)
        annot = PdfDictionary(
            {
                PdfName("Type"): PdfName("Annot"),
                PdfName("Subtype"): PdfName("Link"),
                PdfName("Rect"): PdfArray([PdfNumber(float(v)) for v in rect]),
                PdfName("Border"): PdfArray(
                    [PdfNumber(0), PdfNumber(0), PdfNumber(0)]
                ),
                PdfName(key): cos_target,
            }
        )
        annot_ref = self._cos_doc.register_object(annot)
        annots_ref = page_dict.mapping.get(PdfName("Annots"))
        if annots_ref is None:
            page_dict.mapping[PdfName("Annots")] = PdfArray([annot_ref])
        else:
            annots_array = self._resolve(annots_ref)
            if isinstance(annots_array, PdfArray):
                annots_array.items.append(annot_ref)

    def _annotation_refs(self, page_index: int) -> list[Any]:
        """The page's ``/Annots`` entries, as the references the array holds."""
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            return []
        annots = self._resolve(page.mapping.get(PdfName("Annots")))
        return list(annots.items) if isinstance(annots, PdfArray) else []

    def _annotation_ref(self, page_index: int, annot_index: int) -> Any:
        """The reference to one annotation, or a refusal naming the index."""
        refs = self._annotation_refs(page_index)
        if annot_index < 0 or annot_index >= len(refs):
            raise PdfValidationException("Annotation index out of range")
        ref = refs[annot_index]
        if not isinstance(ref, PdfIndirectReference):
            raise PdfValidationException(
                "That annotation is written inline in the page, so nothing can "
                "point at it; only an indirect object has a reference."
            )
        return ref

    def annotation_links(self, page_index: int, annot_index: int) -> dict[str, Any]:
        """What one annotation says about the others around it, by index.

        ``in_reply_to`` is the annotation this one replies to (``/IRT``),
        ``popup`` its popup window (``/Popup``), ``parent`` the annotation a popup
        belongs to (``/Parent``), and ``replies`` every annotation on the page
        whose ``/IRT`` names this one.

        These are **references between annotations**, which the plain property
        channel deliberately drops: a reference is not a value, and handing one
        out as a nested dictionary would let a caller write back a copy of an
        annotation that already exists. Indices are what the public surface names
        annotations by, so indices are what this answers with.
        """
        self._ensure_not_disposed()
        refs = self._annotation_refs(page_index)
        if annot_index < 0 or annot_index >= len(refs):
            raise PdfValidationException("Annotation index out of range")
        numbers = {
            ref.object_number: index
            for index, ref in enumerate(refs)
            if isinstance(ref, PdfIndirectReference)
        }
        annot = self._resolve(refs[annot_index])
        links: dict[str, Any] = {
            "in_reply_to": None,
            "popup": None,
            "parent": None,
            "replies": [],
        }
        if not isinstance(annot, PdfDictionary):
            return links
        for key, name in (("IRT", "in_reply_to"), ("Popup", "popup"), ("Parent", "parent")):
            value = annot.mapping.get(PdfName(key))
            if isinstance(value, PdfIndirectReference):
                links[name] = numbers.get(value.object_number)
        own = refs[annot_index]
        if isinstance(own, PdfIndirectReference):
            # Try to read replies from parent's /Replies array for O(1) lookups
            parent_annot = self._resolve(own)
            if isinstance(parent_annot, PdfDictionary):
                replies_array = parent_annot.mapping.get(PdfName("Replies"))
                if isinstance(replies_array, PdfArray):
                    for ref in replies_array.items:
                        if isinstance(ref, PdfIndirectReference):
                            idx = numbers.get(ref.object_number)
                            if idx is not None and idx != annot_index:
                                links["replies"].append(idx)
                else:
                    # Fallback to scanning if /Replies array is missing or invalid,
                    # then populate the array for future O(1) lookups
                    replies_indices = []
                    for index, ref in enumerate(refs):
                        other = self._resolve(ref)
                        if index == annot_index or not isinstance(other, PdfDictionary):
                            continue
                        irt = other.mapping.get(PdfName("IRT"))
                        if (
                            isinstance(irt, PdfIndirectReference)
                            and irt.object_number == own.object_number
                        ):
                            replies_indices.append(index)
                    # Populate the /Replies array for O(1) lookups in the future
                    # Note: We always create the array if we found replies, so we don't
                    # need a separate fallback scan
                    if replies_indices:
                        replies_array = PdfArray([])
                        parent_annot.mapping[PdfName("Replies")] = replies_array
                        for idx in replies_indices:
                            replies_array.items.append(refs[idx])
                    links["replies"].extend(replies_indices)
        return links

    def add_annotation_reply(
        self, page_index: int, parent_index: int, data: dict[str, Any]
    ) -> tuple[int, Any]:
        """Add an annotation that replies to the one at *parent_index*.

        ISO 32000-1 12.5.6.2: a reply is an ordinary markup annotation carrying
        ``/IRT``, the annotation it is in reply to, and ``/RT /Reply`` to say that
        it replies rather than grouping. A viewer shows the two as one thread.

        Returns:
            A tuple of (index, reference) for the newly created reply annotation.
        """
        parent_ref = self._annotation_ref(page_index, parent_index)
        payload = dict(data)
        properties = dict(payload.get("Properties") or {})
        properties.setdefault("RT", AnnotationName("Reply"))
        payload["Properties"] = properties
        index = self.add_annotation(page_index, payload)
        if index is None:
            raise PdfValidationException("The reply could not be added to the page")
        reply_ref = self._annotation_ref(page_index, index)
        annot = self._resolve(reply_ref)
        if isinstance(annot, PdfDictionary):
            annot.mapping[PdfName("IRT")] = parent_ref

        # Add reply to parent's /Replies array for O(1) lookups
        parent_annot = self._resolve(parent_ref)
        if isinstance(parent_annot, PdfDictionary):
            replies_array = parent_annot.mapping.get(PdfName("Replies"))
            if not isinstance(replies_array, PdfArray):
                replies_array = PdfArray([])
                parent_annot.mapping[PdfName("Replies")] = replies_array
            replies_array.items.append(reply_ref)

        return index, reply_ref

    def add_annotation_popup(
        self,
        page_index: int,
        parent_index: int,
        rect: Any,
        *,
        is_open: bool = False,
    ) -> tuple[int, Any]:
        """Add the popup window of the annotation at *parent_index*.

        Linked both ways, as 12.5.6.14 requires: the popup's ``/Parent`` names the
        annotation it belongs to and that annotation's ``/Popup`` names the popup.
        One alone leaves a window a viewer cannot associate with anything.

        Returns:
            A tuple of (index, reference) for the newly created popup annotation.
        """
        parent_ref = self._annotation_ref(page_index, parent_index)
        index = self.add_annotation(
            page_index,
            {
                "Subtype": "Popup",
                "Rect": rect,
                "Contents": "",
                "Properties": {"Open": bool(is_open)},
            },
        )
        if index is None:
            raise PdfValidationException("The popup could not be added to the page")
        popup_ref = self._annotation_ref(page_index, index)
        popup = self._resolve(popup_ref)
        parent = self._resolve(parent_ref)
        if isinstance(popup, PdfDictionary):
            popup.mapping[PdfName("Parent")] = parent_ref
        if isinstance(parent, PdfDictionary):
            parent.mapping[PdfName("Popup")] = popup_ref
        return index, popup_ref

    def insert_annotation(
        self, page_index: int, annot_index: int, data: dict[str, Any]
    ) -> None:
        """Insert an annotation at a specific index on a page."""
        self._ensure_not_disposed()
        self._ensure_cos()
        if self._cos_doc is None:
            return
        if page_index < 0 or page_index >= len(self._page_obj_ids):
            return

        page_id = self._page_obj_ids[page_index]
        if page_id == 0:
            return

        page_dict = self._cos_doc.objects.get(page_id)
        if not isinstance(page_dict, PdfDictionary):
            return

        annot = PdfDictionary(
            {
                PdfName("Type"): PdfName("Annot"),
                PdfName("Subtype"): PdfName(data.get("Subtype", "Text")),
                PdfName("Rect"): PdfArray(
                    [PdfNumber(v) for v in data.get("Rect", (0, 0, 100, 100))]
                ),
                PdfName("Contents"): PdfString(data.get("Contents", "")),
            }
        )
        if data.get("T"):
            annot.mapping[PdfName("T")] = PdfString(data["T"])

        ap_spec = data.get("AP")
        if isinstance(ap_spec, dict) and isinstance(
            ap_spec.get("N"), (bytes, bytearray)
        ):
            rect = tuple(float(x) for x in data.get("Rect", (0, 0, 100, 100)))
            try:
                annot.mapping[PdfName("AP")] = self._register_annotation_appearance(
                    rect, ap_spec
                )
            except TypeError:
                pass

        properties = data.get("Properties")
        if isinstance(properties, dict):
            self._apply_annotation_properties(annot, properties)

        annot_ref = self._cos_doc.register_object(annot)

        annots_ref = page_dict.mapping.get(PdfName("Annots"))
        if annots_ref is None:
            annots_array = PdfArray([annot_ref])
            page_dict.mapping[PdfName("Annots")] = annots_array
        else:
            annots_array = self._resolve(annots_ref)
            if isinstance(annots_array, PdfArray):
                if annot_index < 0:
                    annot_index = 0
                if annot_index > len(annots_array.items):
                    annot_index = len(annots_array.items)
                annots_array.items.insert(annot_index, annot_ref)

    def clear_annotations(self, page_index: int) -> None:
        """Remove all annotations from a page."""
        self._ensure_not_disposed()
        if self._cos_doc is None:
            return
        if page_index < 0 or page_index >= len(self._page_obj_ids):
            return

        page_id = self._page_obj_ids[page_index]
        page_dict = self._cos_doc.objects.get(page_id)
        if not isinstance(page_dict, PdfDictionary):
            return

        annots_ref = page_dict.mapping.get(PdfName("Annots"))
        if annots_ref is None:
            return

        annots_array = self._resolve(annots_ref)
        if isinstance(annots_array, PdfArray):
            annots_array.items.clear()

    def update_annotation(
        self, page_index: int, annot_index: int, data: dict[str, Any]
    ) -> None:
        """Update an existing annotation."""
        self._ensure_not_disposed()
        if self._cos_doc is None:
            return
        if page_index < 0 or page_index >= len(self.pages):
            return

        page_dict = self._get_page_dict(page_index)
        if not isinstance(page_dict, PdfDictionary):
            return

        annots_ref = page_dict.mapping.get(PdfName("Annots"))
        if annots_ref is None:
            return

        annots_array = self._resolve(annots_ref)
        if not isinstance(annots_array, PdfArray) or annot_index >= len(
            annots_array.items
        ):
            return

        annot_ref = annots_array.items[annot_index]
        annot_dict = self._resolve(annot_ref)
        if not isinstance(annot_dict, PdfDictionary):
            return

        if "Contents" in data:
            annot_dict.mapping[PdfName("Contents")] = PdfString(data["Contents"])
        if "Rect" in data:
            annot_dict.mapping[PdfName("Rect")] = PdfArray(
                [PdfNumber(v) for v in data["Rect"]]
            )
        if "T" in data:
            annot_dict.mapping[PdfName("T")] = PdfString(data["T"])

        if "AP" in data:
            ap_spec = data["AP"]
            if ap_spec is None:
                annot_dict.mapping.pop(PdfName("AP"), None)
            elif isinstance(ap_spec, dict) and isinstance(
                ap_spec.get("N"), (bytes, bytearray)
            ):
                rect = self._get_cos_rect(annot_dict.mapping.get(PdfName("Rect")))
                annot_dict.mapping[PdfName("AP")] = (
                    self._register_annotation_appearance(rect, ap_spec)
                )

        properties = data.get("Properties")
        if isinstance(properties, dict):
            self._apply_annotation_properties(annot_dict, properties)

    def delete_annotation(self, page_index: int, annot_index: int) -> None:
        """Delete an annotation from a page."""
        self._ensure_not_disposed()
        if self._cos_doc is None:
            return
        if page_index < 0 or page_index >= len(self._page_obj_ids):
            return

        page_id = self._page_obj_ids[page_index]
        page_dict = self._cos_doc.objects.get(page_id)
        if not isinstance(page_dict, PdfDictionary):
            return

        annots_ref = page_dict.mapping.get(PdfName("Annots"))
        if annots_ref is None:
            return

        annots_array = self._resolve(annots_ref)
        if not isinstance(annots_array, PdfArray) or annot_index >= len(
            annots_array.items
        ):
            return

        # Remove this annotation's reference from its parent's /Replies array
        annot_ref = annots_array.items[annot_index]
        if isinstance(annot_ref, PdfIndirectReference):
            annot = self._resolve(annot_ref)
            if isinstance(annot, PdfDictionary):
                irt = annot.mapping.get(PdfName("IRT"))
                if isinstance(irt, PdfIndirectReference):
                    # This annotation is in reply to another; remove it from parent's /Replies
                    parent_annot = self._resolve(irt)
                    if isinstance(parent_annot, PdfDictionary):
                        replies_array = parent_annot.mapping.get(PdfName("Replies"))
                        if isinstance(replies_array, PdfArray):
                            try:
                                replies_array.items.remove(annot_ref)
                            except ValueError:
                                pass  # Already removed or not in array

        del annots_array.items[annot_index]

    #: Page entries the import supplies itself: ``/Parent`` names a node in the
    #: *other* document's tree, and ``/Contents`` is rebuilt from the bytes.
    #: Page entries an import must not copy. ``/Parent`` and ``/Contents`` are
    #: rebuilt for the copy. ``/StructParents`` is a **key into the source
    #: document's** ``/ParentTree`` (ISO 32000-1 14.7.4.4), and the structure
    #: tree is not what a merge takes -- see the merge boundaries in
    #: ``supported-features.md`` -- so carrying the key over pointed the page's
    #: marked content at whatever this document happens to keep under that
    #: number: another page's headings, or nothing at all.
    _PAGE_IMPORT_SKIP = ("Parent", "Contents", "StructParents")

    #: Inheritable page attributes (ISO 32000-1 table 30). They may sit on an
    #: ancestor of the page, which the import deliberately does not follow, so
    #: they are resolved and written onto the copy.
    _INHERITABLE_PAGE_KEYS = ("Resources", "MediaBox", "CropBox", "Rotate")

    def append(
        self,
        other: SimplePdf,
        pages: Sequence[int] | None = None,
        at: int | None = None,
    ) -> None:
        """Append another document's pages, as the pages they are.

        Appending used to carry across a page's rectangle and its content
        bytes and nothing else -- no ``/Resources``, so every font and image the
        content named resolved to no object; the page drew blank, or worse,
        drew with whatever the *target* happened to have registered under the
        same name. Annotations, form fields, bookmarks and attachments were
        dropped outright.

        *pages* names a subset in the order to take it, for extracting part of
        a document. What belongs to the pages still comes -- their annotations,
        the fields their widgets belong to, the optional content groups their
        content names -- while the document's embedded files do not: a subset
        of pages is a different document, and its attachments were not part of
        what was asked for. A bookmark comes only if the page it points at did.

        *at* places them at a position rather than after the last page. That is
        inserting rather than appending, but it is the same import either way
        and the difference is one index, which is why there is no second
        routine for it.
        """
        self._ensure_not_disposed()
        self._ensure_cos()
        other._ensure_cos()
        other._ensure_page_cache()

        whole = pages is None
        selection = range(len(other.pages)) if whole else list(pages)
        # Pages brought in keep the labels they had, and so do the pages
        # already here; read both before any page moves.
        own_labels = self._page_label_values()
        their_labels = other._page_label_values()

        # Every source page is created first, so that a reference to any of
        # them -- an annotation's /P, a bookmark's destination, a widget shared
        # by a field on another page -- resolves to the copy instead of
        # importing the page again and dragging the whole source tree behind it.
        imported: dict[int, Any] = {}
        positions: dict[int, int] = {}
        copied: list[tuple[Any, Any]] = []
        target = (
            len(self.pages) if at is None else max(0, min(int(at), len(self.pages)))
        )
        for offset, index in enumerate(selection):
            where = target + offset
            self.insert(where, (other.pages[index], other.get_page_content(index)))
            self._ensure_page_cache()
            new_ref = self._cos_doc.reference(self._page_refs[where])
            imported[other._page_refs[index]] = new_ref
            positions[index] = where
            copied.append((other._get_page_dict(index), new_ref))

        if own_labels is not None or their_labels is not None:
            # A document without labels contributes empty ones, as qpdf's
            # assembled files do; neither having any leaves the result bare.
            none = [(page_labels.NO_LABEL, 1)]
            own = own_labels if own_labels is not None else none * (len(self.pages) - len(copied))
            brought = [their_labels[i] if their_labels is not None else none[0] for i in selection]
            self.set_page_label_ranges(
                page_labels.ranges_from_values(own[:target] + brought + own[target:])
            )

        for source, new_ref in copied:
            self._import_page_entries(other, source, new_ref, imported)

        self._merge_acroform(other, imported, whole=whole)
        self._merge_optional_content(other, imported, whole=whole)
        self._merge_structure_tree(other, imported, copied)
        self._merge_outlines(other, imported, positions)
        self._merge_image_views(other, positions, imported)
        if whole:
            self._merge_attachments(other)
        self._page_cache_valid = False

    def _merge_structure_tree(
        self,
        other: SimplePdf,
        imported: dict[int, Any],
        copied: list[tuple[Any, Any]],
    ) -> None:
        """Bring the appended pages' structure elements across with them.

        ISO 32000-1 14.7.2: a tagged document's logical structure lives in a
        tree of elements, each naming the page its content sits on through
        ``/Pg`` and reached from that page through ``/StructParents`` -- a key
        into the document's own ``/ParentTree``. Appending used to leave the
        tree behind and strip the key, so an imported page kept its
        ``BDC``-marked content with nothing describing it: a document that still
        said ``/MarkInfo /Marked true`` while half its pages were, to a reader
        or an assistive tool, untagged. Merging is how an accessible report gets
        assembled out of parts, so the elements travel now: each page's entry in
        the source parent tree is imported under a fresh key of ours, and the
        top-level elements that describe the pages taken are re-parented onto
        our ``/StructTreeRoot``.

        Elements describing pages that were *not* taken do not come: a subset of
        pages is a different document, and a structure element whose ``/Pg`` is
        missing describes nothing.
        """
        source_catalog = other._resolve(
            other._cos_doc.trailer.mapping.get(PdfName("Root"))
        )
        if not isinstance(source_catalog, PdfDictionary):
            return
        source_root = other._resolve(
            source_catalog.mapping.get(PdfName("StructTreeRoot"))
        )
        if not isinstance(source_root, PdfDictionary):
            return
        source_tree = other._resolve(source_root.mapping.get(PdfName("ParentTree")))
        source_pairs = (
            dict(other._tagged_number_tree_pairs(source_tree))
            if isinstance(source_tree, PdfDictionary)
            else {}
        )

        # What the pages taken are described by, page by page, before anything
        # is created here: an empty result means there is nothing to merge and
        # no reason to turn an untagged document into a tagged one.
        work: list[tuple[PdfDictionary, PdfArray]] = []
        for source_page, new_ref in copied:
            if not isinstance(source_page, PdfDictionary):
                continue
            key = other._resolve(source_page.mapping.get(PdfName("StructParents")))
            if not isinstance(key, PdfNumber):
                continue
            entry = source_pairs.get(int(key.value))
            if isinstance(entry, PdfArray) and entry.items:
                page = self._resolve(new_ref)
                if isinstance(page, PdfDictionary):
                    work.append((page, entry))
        if not work:
            return

        struct_root, struct_ref = self._ensure_struct_tree_root()
        own_kids = self._resolve(struct_root.mapping.get(PdfName("K")))
        if not isinstance(own_kids, PdfArray):
            own_kids = PdfArray([] if own_kids is None else [own_kids])
            struct_root.mapping[PdfName("K")] = own_kids

        # Which elements describe a page that came: one is kept when its own
        # /Pg is among them, or when a descendant's is. The subtrees are
        # imported first, pruned to those, so the generic import cannot drag an
        # element whose page stayed behind -- it would arrive with a null /Pg,
        # describing nothing.
        taken = set(imported)
        keep = self._structure_elements_to_keep(other, source_root, taken)
        source_kids = other._resolve(source_root.mapping.get(PdfName("K")))
        tops = (
            list(source_kids.items)
            if isinstance(source_kids, PdfArray)
            else (
                [source_root.mapping.get(PdfName("K"))]
                if source_kids is not None
                else []
            )
        )
        for top in tops:
            if getattr(top, "object_number", None) not in keep:
                continue
            self._graft_structure_top(
                other, top, imported, keep, taken, struct_ref, own_kids
            )

        # Then each page's entry, which indexes those same elements by MCID.
        for page, entry in work:
            own_entry = self._parent_tree_array_for_page(struct_root, page)
            for item in entry.items:
                own_entry.items.append(self._import_object(other, item, imported))

        for name in ("RoleMap", "ClassMap"):
            source_map = other._resolve(source_root.mapping.get(PdfName(name)))
            if not isinstance(source_map, PdfDictionary):
                continue
            own_map = self._resolve(struct_root.mapping.get(PdfName(name)))
            if not isinstance(own_map, PdfDictionary):
                own_map = PdfDictionary({})
                struct_root.mapping[PdfName(name)] = own_map
            for key, value in source_map.mapping.items():
                # Ours wins a disagreement: the target document's own roles are
                # what its existing elements were written against.
                own_map.mapping.setdefault(
                    key, self._import_object(other, value, imported)
                )

    def _graft_structure_top(
        self,
        other: SimplePdf,
        source_top: Any,
        imported: dict[int, Any],
        keep: set[int],
        taken: set[int],
        struct_ref: Any,
        own_kids: PdfArray,
    ) -> None:
        """Hang an imported top-level element off our structure root.

        ISO 14289-2 8.2.5.2 wants a single ``Document`` element at the root, so
        two documents' ``Document`` elements are spliced into one rather than
        set side by side -- which is the same rule
        :meth:`_wrap_structure_in_document` applies when converting.
        """
        brought = self._import_structure_element(
            other, source_top, imported, keep, taken
        )
        element = self._resolve(brought)
        if not isinstance(element, PdfDictionary):
            return
        own_document = None
        if self._get_name(element.mapping.get(PdfName("S"))) == "Document":
            for candidate in own_kids.items:
                existing = self._resolve(candidate)
                if (
                    isinstance(existing, PdfDictionary)
                    and existing is not element
                    and self._get_name(existing.mapping.get(PdfName("S")))
                    == "Document"
                ):
                    own_document = (candidate, existing)
                    break
        if own_document is None:
            element.mapping[PdfName("P")] = struct_ref
            own_kids.items.append(brought)
            return
        target_ref, target = own_document
        children = self._resolve(target.mapping.get(PdfName("K")))
        if not isinstance(children, PdfArray):
            children = PdfArray([] if children is None else [children])
            target.mapping[PdfName("K")] = children
        incoming = self._resolve(element.mapping.get(PdfName("K")))
        items = (
            incoming.items
            if isinstance(incoming, PdfArray)
            else ([element.mapping.get(PdfName("K"))] if incoming is not None else [])
        )
        for child in items:
            resolved = self._resolve(child)
            if isinstance(resolved, PdfDictionary):
                resolved.mapping[PdfName("P")] = target_ref
            children.items.append(child)

    def _structure_elements_to_keep(
        self, other: SimplePdf, source_root: PdfDictionary, taken: set[int]
    ) -> set[int]:
        """The structure elements that describe at least one page being taken."""
        kids = other._resolve(source_root.mapping.get(PdfName("K")))
        tops = (
            list(kids.items)
            if isinstance(kids, PdfArray)
            else ([source_root.mapping.get(PdfName("K"))] if kids is not None else [])
        )
        keep: set[int] = set()

        def visit(ref: Any, depth: int) -> bool:
            self._load_budget.check(
                depth + 1, "max_nesting_depth", "structure element depth"
            )
            element = other._resolve(ref)
            if not isinstance(element, PdfDictionary):
                return False
            number = getattr(ref, "object_number", None)
            if number is not None and number in keep:
                return True
            page = element.mapping.get(PdfName("Pg"))
            wanted = getattr(page, "object_number", None) in taken
            children = other._resolve(element.mapping.get(PdfName("K")))
            items = (
                children.items
                if isinstance(children, PdfArray)
                else (
                    [element.mapping.get(PdfName("K"))]
                    if children is not None
                    else []
                )
            )
            for child in items:
                if isinstance(other._resolve(child), PdfDictionary) and visit(
                    child, depth + 1
                ):
                    wanted = True
            if wanted and number is not None:
                keep.add(number)
            return wanted

        for top in tops:
            visit(top, 0)
        return keep

    def _import_structure_element(
        self,
        other: SimplePdf,
        ref: Any,
        imported: dict[int, Any],
        keep: set[int],
        taken: set[int],
        depth: int = 0,
    ) -> Any:
        """Import one structure element, pruned to the pages being taken.

        ``/K`` is rebuilt rather than copied: a marked-content id belongs to the
        element's own ``/Pg``, so it survives only when that page came, and a
        child element survives only when something in its subtree did. ``/P`` --
        a structure element's parent, which is ``/P`` and not ``/Parent``
        (ISO 32000-1 table 323) -- is rebuilt too, since the parent is a
        different object here.
        """
        self._load_budget.check(
            depth + 1, "max_nesting_depth", "imported structure element depth"
        )
        number = getattr(ref, "object_number", None)
        if number is not None and number in imported:
            return imported[number]
        source = other._resolve(ref)
        if not isinstance(source, PdfDictionary):
            return PdfNull()
        element = PdfDictionary({})
        new_ref: Any = element
        if number is not None:
            new_ref = self._cos_doc.register_object(element)
            imported[number] = new_ref

        own_page = getattr(source.mapping.get(PdfName("Pg")), "object_number", None)
        on_a_taken_page = own_page in taken
        for key, value in source.mapping.items():
            if key.name.lstrip("/") in ("K", "P"):
                continue
            element.mapping[key] = self._import_object(other, value, imported)

        children = other._resolve(source.mapping.get(PdfName("K")))
        items = (
            children.items
            if isinstance(children, PdfArray)
            else ([source.mapping.get(PdfName("K"))] if children is not None else [])
        )
        kept: list[Any] = []
        for child in items:
            resolved = other._resolve(child)
            if isinstance(resolved, PdfDictionary) and PdfName("S") in resolved.mapping:
                if getattr(child, "object_number", None) not in keep:
                    continue
                brought = self._import_structure_element(
                    other, child, imported, keep, taken, depth + 1
                )
                child_element = self._resolve(brought)
                if isinstance(child_element, PdfDictionary):
                    child_element.mapping[PdfName("P")] = new_ref
                kept.append(brought)
            elif on_a_taken_page:
                # A marked-content id, or an /OBJR naming an annotation: both
                # mean something only on a page that came.
                kept.append(self._import_object(other, child, imported))
        element.mapping[PdfName("K")] = PdfArray(kept)
        return new_ref

    def _merge_image_views(
        self, other: SimplePdf, positions: dict[int, int], imported: dict[int, Any]
    ) -> None:
        """Carry the by-name views of the images the appended pages carry.

        The images themselves travel in the object graph, each page keeping its
        own resource names. These are the flat, document-wide views the public
        image API reads -- keyed by a name that has to be unique across the
        merged document, where the sources' names are not. Shared XObjects keep
        one key; independently imported objects need separate keys even with
        identical samples, so editing one does not change the other's views.
        """
        renamed: dict[str, str] = {}
        for name, data in other.images.items():
            meta = dict(other._image_meta.get(name, {}))
            source_number = meta.pop("object_number", None)
            copied = imported.get(source_number)
            object_number = getattr(copied, "object_number", None)
            if object_number is not None:
                meta["object_number"] = object_number
            key = name
            suffix = 2
            while key in self.images and (
                self.images[key] != data
                or (
                    object_number is not None
                    and self._image_meta.get(key, {}).get("object_number")
                    != object_number
                )
            ):
                key = f"{name}_{suffix}"
                suffix += 1
            self.images[key] = data
            renamed[name] = key
            if meta:
                self._image_meta.setdefault(key, meta)

        for source_index, target_index in positions.items():
            names = other._page_image_map.get(source_index)
            if names:
                self._page_image_map[target_index] = [
                    renamed.get(name, name) for name in names
                ]

        for name, value in other._image_sizes.items():
            self._image_sizes.setdefault(renamed.get(name, name), value)
        for view in ("_image_matrix_map", "_image_rect_map"):
            mine = getattr(self, view)
            for (page, name), value in getattr(other, view).items():
                if page in positions:
                    mine[positions[page], renamed.get(name, name)] = value

    def _import_page_entries(
        self, other: SimplePdf, source: Any, new_ref: Any, imported: dict[int, Any]
    ) -> None:
        """Copy *source*'s entries onto the page *new_ref* names."""
        if not isinstance(source, PdfDictionary):
            return
        page = self._resolve(new_ref)
        for key, value in source.mapping.items():
            if key.name.lstrip("/") in self._PAGE_IMPORT_SKIP:
                continue
            page.mapping[key] = self._import_object(other, value, imported)
        for name in self._INHERITABLE_PAGE_KEYS:
            if PdfName(name) in page.mapping:
                continue
            value = other._get_inherited_attr(source, name)
            if value is not None:
                page.mapping[PdfName(name)] = self._import_object(
                    other, value, imported
                )
        self._drop_imported_structure_keys(page)

    def _drop_imported_structure_keys(self, page: PdfDictionary) -> None:
        """Remove parent-tree keys the imported page brought with it.

        An annotation indexes the structure tree the same way its page does
        (14.7.4.4), through ``/StructParent``. Both keys mean "look me up in
        *my* document's ``/ParentTree``", and that document is not this one.
        """
        annots = self._resolve(page.mapping.get(PdfName("Annots")))
        if not isinstance(annots, PdfArray):
            return
        for ref in annots.items:
            annot = self._resolve(ref)
            if isinstance(annot, PdfDictionary):
                annot.mapping.pop(PdfName("StructParent"), None)

    def _import_object(
        self,
        other: SimplePdf,
        obj: Any,
        imported: dict[int, Any],
        _depth: int = 0,
    ) -> Any:
        """Copy *obj* out of *other*'s object graph into this one.

        An indirect reference is registered before its target is copied, so a
        graph that points back at itself -- which any page with annotations
        does -- is copied once rather than followed forever.

        The pages being copied are in *imported* before anything else is. A
        reference to any other page of *other* -- a link to a page that was not
        taken -- becomes ``null``, as qpdf writes it: copied, the page came
        along with its content as an orphan, and a table of contents linking
        every page brought the whole source document into an extract of one.
        """
        self._load_budget.check(_depth, "max_nesting_depth", "imported object depth")
        if isinstance(obj, PdfIndirectReference):
            existing = imported.get(obj.object_number)
            if existing is not None:
                return existing
            target = other._resolve(obj)
            if (
                isinstance(target, PdfDictionary)
                and other._get_name(target.mapping.get(PdfName("Type"))) == "Page"
            ):
                return PdfNull()
            placeholder = self._cos_doc.register_object(PdfNull())
            imported[obj.object_number] = placeholder
            self._cos_doc.objects[placeholder.object_number] = self._import_object(
                other, target, imported, _depth
            )
            return placeholder
        if isinstance(obj, PdfStream):
            # Plaintext by construction, which is the default: the stream was
            # reached through the other document's object store, so its handler
            # has already run, and the copy is not enciphered under any key of
            # ours. Carrying the source's flag would offer this document's key
            # a payload that was never encrypted with it.
            return PdfStream(
                content=obj.content,
                mapping={
                    key: self._import_object(other, value, imported, _depth + 1)
                    for key, value in obj.mapping.items()
                },
            )
        if isinstance(obj, PdfDictionary):
            self._load_budget.check(
                len(obj.mapping), "max_container_items", "imported dictionary entries"
            )
            return PdfDictionary(
                {
                    key: self._import_object(other, value, imported, _depth + 1)
                    for key, value in other._with_named_destinations_resolved(
                        obj
                    ).items()
                }
            )
        if isinstance(obj, PdfArray):
            self._load_budget.check(
                len(obj.items), "max_container_items", "imported array items"
            )
            return PdfArray(
                [
                    self._import_object(other, item, imported, _depth + 1)
                    for item in obj.items
                ]
            )
        return obj

    def _merge_acroform(
        self, other: SimplePdf, imported: dict[int, Any], *, whole: bool = True
    ) -> None:
        """Adopt the fields the appended pages' widgets belong to.

        The widgets arrive with their pages, and a widget without its field in
        ``/AcroForm /Fields`` is a control the form does not know about: it
        draws, and nothing reads or fills it. A field whose fully qualified name
        is already taken is renamed rather than dropped or merged -- two fields
        of the same name are *one* field in PDF, so keeping the name would make
        filling either change both.

        Taking a **subset** of pages leaves the other way round to guard as
        well: a field none of whose widgets came has nothing to show and
        nothing to fill here. A whole document brings every page, so it brings
        every field -- including one whose widgets were never placed, which is
        the author's to keep.
        """
        source_root = other._resolve(other._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(source_root, PdfDictionary):
            return
        source_acro = other._resolve(source_root.mapping.get(PdfName("AcroForm")))
        if not isinstance(source_acro, PdfDictionary):
            return
        source_fields = other._resolve(source_acro.mapping.get(PdfName("Fields")))
        if not isinstance(source_fields, PdfArray) or not source_fields.items:
            return

        acro, fields = self._ensure_acroform_for_authoring()
        taken = {name for name, _ in self._iter_form_fields()}
        for item in source_fields.items:
            if not whole and not self._field_widget_came(other, item, imported):
                continue
            copied = self._import_object(other, item, imported)
            field = self._resolve(copied)
            if not isinstance(field, PdfDictionary):
                continue
            title = self._resolve(field.mapping.get(PdfName("T")))
            name = decode_pdf_text_string(title) if isinstance(title, PdfString) else ""
            if name in taken:
                unique = name
                suffix = 2
                while unique in taken:
                    unique = f"{name}_{suffix}"
                    suffix += 1
                field.mapping[PdfName("T")] = _pdf_text_string(unique)
                name = unique
            taken.add(name)
            fields.items.append(copied)

        for key in ("DR", "DA", "Q"):
            source_value = source_acro.mapping.get(PdfName(key))
            if source_value is None or PdfName(key) in acro.mapping:
                continue
            acro.mapping[PdfName(key)] = self._import_object(
                other, source_value, imported
            )

    def _field_widget_came(
        self, other: SimplePdf, field_ref: Any, imported: dict[int, Any], _depth: int = 0
    ) -> bool:
        """Whether any of *field_ref*'s widgets is on a page that was imported.

        A widget is a field's presence on a page, so a field none of whose
        widgets came across has nothing to show and nothing to fill: adopting
        it puts a control in ``/AcroForm /Fields`` that no page draws. Every
        page of a whole-document merge comes, so this only ever excludes
        anything when a *subset* was taken.
        """
        self._load_budget.check(_depth, "max_nesting_depth", "form field depth")
        if isinstance(field_ref, PdfIndirectReference) and (
            field_ref.object_number in imported
        ):
            return True
        field = other._resolve(field_ref)
        if not isinstance(field, PdfDictionary):
            return False
        kids = other._resolve(field.mapping.get(PdfName("Kids")))
        if not isinstance(kids, PdfArray):
            return False
        return any(
            self._field_widget_came(other, kid, imported, _depth + 1)
            for kid in kids.items
        )

    def _merge_optional_content(
        self, other: SimplePdf, imported: dict[int, Any], *, whole: bool = True
    ) -> None:
        """List the appended document's layers among ours.

        An optional content group reached only through a page's ``/OC`` is not
        a layer any viewer offers to switch: membership of ``/OCProperties
        /OCGs`` is what makes it one.

        Taking a **subset** of pages takes only the layers those pages reach:
        one nothing in the subset names would sit in the viewer's panel,
        switchable and governing nothing. A whole document keeps them all, an
        empty layer being as much the author's as a full one.
        """
        from .optional_content import _config_of, _properties_of

        source_catalog = other._resolve(
            other._cos_doc.trailer.mapping.get(PdfName("Root"))
        )
        if not isinstance(source_catalog, PdfDictionary):
            return
        source_properties = other._resolve(
            source_catalog.mapping.get(PdfName("OCProperties"))
        )
        if not isinstance(source_properties, PdfDictionary):
            return
        source_groups = other._resolve(source_properties.mapping.get(PdfName("OCGs")))
        if not isinstance(source_groups, PdfArray) or not source_groups.items:
            return

        properties = _properties_of(self, create=True)
        groups = self._resolve(properties.mapping.get(PdfName("OCGs")))
        config = _config_of(self, properties)
        source_config = other._resolve(source_properties.mapping.get(PdfName("D")))
        off = (
            other._resolve(source_config.mapping.get(PdfName("OFF")))
            if isinstance(source_config, PdfDictionary)
            else None
        )
        hidden = {
            item.object_number
            for item in (off.items if isinstance(off, PdfArray) else [])
            if isinstance(item, PdfIndirectReference)
        }

        for item in source_groups.items:
            if (
                not whole
                and isinstance(item, PdfIndirectReference)
                and item.object_number not in imported
            ):
                continue
            copied = self._import_object(other, item, imported)
            groups.items.append(copied)
            order = self._resolve(config.mapping.get(PdfName("Order")))
            if isinstance(order, PdfArray):
                order.items.append(copied)
            # A group starts visible unless the source said otherwise, and its
            # state has to be restated here: the configuration it came from is
            # not the one this document reads.
            if isinstance(item, PdfIndirectReference) and item.object_number in hidden:
                config_off = self._resolve(config.mapping.get(PdfName("OFF")))
                if not isinstance(config_off, PdfArray):
                    config_off = PdfArray([])
                    config.mapping[PdfName("OFF")] = config_off
                config_off.items.append(copied)

    def _merge_outlines(
        self, other: SimplePdf, imported: dict[int, Any], positions: dict[int, int]
    ) -> None:
        """Append the other document's bookmarks, retargeted at the copies.

        *positions* maps a source page index to where that page landed here. A
        bookmark whose page is not in it did not come across -- only part of the
        document was taken -- and neither does the bookmark: pointing it at
        whatever now sits at its old index would send the reader somewhere the
        original never named. Its children go with it, since a bookmark tree
        cannot skip a level. A bookmark that lands on no page -- a URI, no
        target -- is not tied to one and comes across as it is.

        A named destination is carried as the destination it names: the other
        document's names are not merged, so the name would mean nothing here,
        or whatever this document happens to call by the same name.
        """
        source_items = other.outline_items()
        if not source_items:
            return

        def retargeted(items: list[dict]) -> list[dict]:
            out = []
            for item in items:
                page = item.get("page_index", 0)
                index = None if page is None else positions.get(page)
                if page is not None and index is None:
                    continue
                entry = dict(item)
                loaded = other._explicit_loaded_target(item.get("loaded_target"))
                if page is None and other._loaded_target_page(loaded) is not None:
                    # It names a page the other document does not have: a dead
                    # link, and importing it would copy that page's object in.
                    loaded = None
                entry["loaded_target"] = (
                    None
                    if loaded is None
                    else (loaded[0], self._import_object(other, loaded[1], imported))
                )
                target = item.get("target")
                if target is not None and hasattr(target, "page"):
                    entry["target"] = replace(target, page=index + 1)
                entry["page_index"] = index
                entry["children"] = retargeted(item.get("children", []))
                out.append(entry)
            return out

        self._outlines_data = list(self._outlines_data) + retargeted(source_items)

    def _merge_attachments(self, other: SimplePdf) -> None:
        """Take the other document's embedded files, keeping ours on a clash.

        A name is the key of the document's embedded-file name tree, so two
        files cannot share one; the newcomer is given a numbered name rather
        than replacing a file that is already there.
        """
        for name, payload in other.attachments.items():
            unique = name
            suffix = 2
            while unique in self.attachments:
                stem, dot, extension = name.rpartition(".")
                unique = (
                    f"{stem}_{suffix}{dot}{extension}"
                    if dot
                    else f"{name}_{suffix}"
                )
                suffix += 1
            self.attachments[unique] = payload
            meta = other.attachment_read_meta.get(name)
            if meta:
                self.attachment_read_meta[unique] = dict(meta)
            meta = other.attachment_meta.get(name)
            if meta:
                self.attachment_meta[unique] = dict(meta)

    # ---------------------------------------------------------------------------
    # Attachments
    # ---------------------------------------------------------------------------
    def get_attachment(self, name: str) -> bytes:
        """Get attachment by name."""
        self._ensure_not_disposed()
        if name not in self.attachments:
            raise KeyError(name)
        return self.attachments[name]

    # ---------------------------------------------------------------------------
    # Signature
    # ---------------------------------------------------------------------------
    # ---------------------------------------------------------------------------
    # Validation/Repair/Optimization
    # ---------------------------------------------------------------------------
    def _page_tree_is_consistent(self, root: PdfDictionary) -> bool:
        """True when the catalog's page tree is one the format describes.

        What a walk of the object graph cannot tell on its own, because every
        shape below is a graph that traverses perfectly well:

        * ``/Pages`` resolves to a node -- the catalog's one required child.
        * Every node is reached once, so no page is listed twice.
        * ``/Count`` agrees with the pages there are; a reader that trusts it
          and a reader that walks would otherwise disagree.
        * A node's ``/Parent`` is the node that lists it. Everything a page
          inherits -- resources, boxes, rotation -- is resolved up that chain,
          so a parent that does not list the page hands it another page's.
        * Every page has a ``/MediaBox``, on itself or above it. It is the one
          entry a page cannot do without: without it there is no page to draw
          on, and a reader can only guess a size.
        """
        pages_ref = root.mapping.get(PdfName("Pages"))
        found = 0
        seen: set[int] = set()
        stack: list[tuple[Any, Any, bool]] = [(pages_ref, None, False)]
        while stack:
            ref, parent_ref, boxed = stack.pop()
            node = self._resolve(ref)
            if not isinstance(node, PdfDictionary):
                return False
            if isinstance(ref, PdfIndirectReference):
                if ref.object_number in seen:
                    return False
                seen.add(ref.object_number)
            if parent_ref is not None:
                own_parent = node.mapping.get(PdfName("Parent"))
                if (
                    not isinstance(own_parent, PdfIndirectReference)
                    or not isinstance(parent_ref, PdfIndirectReference)
                    or own_parent.object_number != parent_ref.object_number
                ):
                    return False
            boxed = boxed or PdfName("MediaBox") in node.mapping
            kids = self._resolve(node.mapping.get(PdfName("Kids")))
            if isinstance(kids, PdfArray):
                for kid in kids.items:
                    stack.append((kid, ref, boxed))
            elif not boxed:
                return False
            else:
                found += 1

        tree = self._resolve(pages_ref)
        declared = self._get_number(self._resolve(tree.mapping.get(PdfName("Count"))))
        if declared is not None and int(declared) != found:
            return False
        return found == len(self.pages)

    def validate(self, max_depth: int = 100) -> bool:
        """Validate PDF structure and integrity.

        Checks:
        1. Basic page structure (MediaBox presence)
        2. COS document integrity (if loaded)
        3. Metadata dictionary consistency
        4. Cross-reference table consistency (if COS doc exists)
        5. Circular references and deep recursion in COS graph
        """
        self._ensure_not_disposed()

        # 1. Basic check: must have at least one page
        if not self.pages:
            return False

        # 2. Check MediaBox for each page
        for mbox in self.pages:
            if not isinstance(mbox, tuple) or len(mbox) != 4:
                return False

        # 3. COS graph validation (if available)
        if self._cos_doc:
            try:
                # Check root catalog presence
                from .cos import PdfArray, PdfDictionary, PdfIndirectReference, PdfName

                root_ref = self._cos_doc.trailer.get(PdfName("Root"))
                if not root_ref:
                    return False
                root = self._resolve(root_ref)
                if not isinstance(root, PdfDictionary):
                    return False

                # Check cross-reference consistency
                if not hasattr(self._cos_doc, "objects") or not self._cos_doc.objects:
                    return False

                # 5. Walk the graph with an explicit stack so a hostile
                #    document cannot exhaust Python's recursion limit, and a
                #    visited set so it terminates. There is deliberately no
                #    cycle *test*: a PDF object graph is not a tree, and the
                #    back-references it is built from -- a page's /Parent, an
                #    annotation's /P, an outline's /Prev -- are required by the
                #    format. Calling those corruption failed every conforming
                #    document, which is what this used to do.
                seen: set[tuple[str, int]] = set()
                checked_nodes = 0
                stack: list[tuple[Any, int]] = [(self._cos_doc.trailer, 0)]
                while stack:
                    obj, depth = stack.pop()
                    if isinstance(obj, PdfIndirectReference):
                        key = ("ref", obj.object_number)
                        resolved = self._cos_doc.get_object(obj)
                        # A reference to an object the file does not have is
                        # *legal* -- ISO 32000-1 7.3.10 makes it null -- so it
                        # ends the walk rather than failing it.
                        children = [resolved] if resolved is not None else []
                    elif isinstance(obj, PdfDictionary):
                        key = ("direct", id(obj))
                        self._load_budget.check(
                            len(obj.mapping),
                            "max_container_items",
                            "COS validation child entries",
                        )
                        children = list(obj.mapping.values())
                    elif isinstance(obj, PdfArray):
                        key = ("direct", id(obj))
                        self._load_budget.check(
                            len(obj.items),
                            "max_container_items",
                            "COS validation child entries",
                        )
                        children = list(obj.items)
                    else:
                        continue

                    if key in seen:
                        continue
                    if depth > max_depth:
                        return False
                    self._load_budget.check(
                        depth + 1,
                        "max_nesting_depth",
                        "COS validation graph depth",
                    )
                    checked_nodes += 1
                    self._load_budget.check(
                        checked_nodes,
                        "max_container_items",
                        "COS validation graph nodes",
                    )
                    seen.add(key)
                    for child in children:
                        stack.append((child, depth + 1))

                if not self._page_tree_is_consistent(root):
                    return False

            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                return False

        # 4. Metadata consistency
        if self.metadata and not isinstance(self.metadata, dict):
            return False

        return True

    def check(self) -> bool:
        """Check PDF integrity. Alias for validate()."""
        return self.validate()

    def repair(self) -> bool:
        """Attempt to repair PDF structure issues.

        Fixes:
        - Page/content count mismatch
        - Empty pages list (adds default page)
        - Missing metadata dict
        - Invalid MediaBox values (normalizes to A4)
        - Invalid image references
        - Missing default fonts ( Helvetica)

        Returns:
            True if repair succeeded, False if PDF is too corrupted
        """
        self._ensure_not_disposed()

        # 1. Ensure at least one page exists
        if not self.pages:
            self.pages = [(0, 0, 612, 792)]

        # 2. Ensure page_contents matches pages count. Not while the document
        # is lazy: its cache is empty on purpose, and padding it with b"" made
        # every page of a streamed document read as blank from then on, since
        # ``get_page_content`` trusts a cache entry that is there.
        if not (self._lazy and not self.page_contents):
            while len(self.page_contents) < len(self.pages):
                self.page_contents.append(b"")
            while len(self.page_contents) > len(self.pages):
                self.page_contents.pop()

        # 3. Ensure metadata is a dict
        if not isinstance(self.metadata, dict):
            self.metadata = {}

        # 4. Validate and normalize MediaBox values
        for i, mbox in enumerate(self.pages):
            if not isinstance(mbox, tuple) or len(mbox) != 4:
                self.pages[i] = (0, 0, 612, 792)  # Default A4/Letter
            else:
                try:
                    # Fix order (x0 < x1, y0 < y1)
                    x0, y0, x1, y1 = (float(v) for v in mbox)
                    if x0 > x1:
                        x0, x1 = x1, x0
                    if y0 > y1:
                        y0, y1 = y1, y0
                    self.pages[i] = (x0, y0, x1, y1)
                except (ValueError, TypeError):
                    self.pages[i] = (0, 0, 612, 792)

        # 5. Check if _cos_doc is present, if not, try a safe re-parsing if
        # data available
        if not self._cos_doc and self._raw_bytes:
            try:
                from .pdf_parser_cos import PdfCosParser

                parser = PdfCosParser(
                    self._raw_bytes,
                    limits=self._load_limits,
                    budget=self._load_budget,
                )
                self._cos_doc = parser.parse()
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS as exc:
                logger.warning(
                    "SimplePdf.repair: COS re-parse failed; continuing without "
                    "refreshed _cos_doc: %s",
                    exc,
                )

        # 6. Ensure Root and Pages exist in COS doc if it's there
        if self._cos_doc:
            from .cos import PdfArray, PdfDictionary, PdfName

            if PdfName("Root") not in self._cos_doc.trailer:
                # Try to find Catalog or create one
                catalog = PdfDictionary({PdfName("Type"): PdfName("Catalog")})
                cat_ref = self._cos_doc.register_object(catalog)
                self._cos_doc.trailer[PdfName("Root")] = cat_ref

            root = self._resolve(self._cos_doc.trailer.get(PdfName("Root")))
            if isinstance(root, PdfDictionary):
                if PdfName("Pages") not in root:
                    pages_dict = PdfDictionary(
                        {
                            PdfName("Type"): PdfName("Pages"),
                            PdfName("Kids"): PdfArray([]),
                            PdfName("Count"): 0,
                        }
                    )
                    pages_ref = self._cos_doc.register_object(pages_dict)
                    root[PdfName("Pages")] = pages_ref

        # 7. Put the model's pages into the page tree, which the step above
        #    has just made sure exists. A salvaged document has its pages in
        #    the model and not in the tree, and a repair that leaves the two
        #    disagreeing has not repaired the thing that was wrong: the file
        #    came out with /Count 0 while the model claimed a page.
        self._sync_pages_to_cos()

        # 8. Remove invalid image references
        valid_images = {}
        for name, data in self.images.items():
            if isinstance(name, str) and isinstance(data, (bytes, bytearray)):
                valid_images[name] = bytes(data)
        self.images = valid_images

        logger.info("Repair process completed")
        return True

    def optimize(
        self,
        options: OptimizationOptions | None = None,
        *,
        compress_streams: bool = True,
    ) -> None:
        """Perform PDF optimization driven by *options*.

        Honors :class:`~aspose_pdf.optimization.OptimizationOptions`:

        * ``remove_duplicate_images`` - collapse byte-identical images.
        * ``link_duplicate_streams`` / ``allow_reuse_page_content`` - share a
          single copy of byte-identical content streams.
        * ``remove_unused_objects`` - garbage-collect unreachable objects;
          ``remove_unused_streams`` prunes only unreachable streams when full GC
          is off.
        * ``compress_fonts`` - include embedded font programs in Flate
          compression.
        * ``unembed_fonts`` - drop the embedded program of Standard-14 fonts
          (safe; custom fonts are kept). See :meth:`_unembed_fonts`.
        * ``subset_fonts`` - strip unused glyphs from embedded TrueType programs
          (off by default). See :meth:`_subset_fonts`.
        * ``use_object_streams`` - record that the next full rewrite should pack
          objects into an object stream + cross-reference stream (the largest
          file-size lever); honored by :meth:`to_bytes` via :class:`PdfCosWriter`.

        ``image_compression_quality`` re-encodes eligible RGB/grayscale image
        XObjects as baseline JPEG at that quality; ``image_max_dimension`` caps
        the longest pixel side (downscaling first). See
        :meth:`_recompress_images_cos`. The private ``compress_streams`` keyword
        lets callers (e.g. the low-code ``Optimizer``) suppress stream
        compression entirely, which also disables object-stream packing.
        """
        self._ensure_not_disposed()
        if options is None:
            from ..optimization import OptimizationOptions

            options = OptimizationOptions()

        logger.info("Starting PDF optimization")

        # 1. Image deduplication. On a COS document, collapse content-identical
        # image XObjects across the object graph; otherwise fall back to the
        # simple name->bytes model (self.images + self.page_contents).
        if options.remove_duplicate_images:
            if self._cos_doc is not None:
                try:
                    self._dedup_images_cos()
                except PdfResourceLimitException:
                    raise
                except PDF_OPERATION_ERRORS as exc:
                    logger.warning(
                        "SimplePdf.optimize: image dedup skipped: %s", exc
                    )
            else:
                self._dedup_images()

        # 1b. Recompress / downscale images (COS graph). Runs after dedup so a
        # shared image is recompressed once, and before GC/compression.
        if self._cos_doc is not None and (
            options.image_compression_quality is not None
            or options.image_max_dimension is not None
            or options.image_target_dpi is not None
        ):
            try:
                self._recompress_images_cos(
                    options.image_compression_quality,
                    options.image_max_dimension,
                    options.image_target_dpi,
                    options.image_progressive,
                )
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS as exc:
                logger.warning(
                    "SimplePdf.optimize: image recompression skipped: %s", exc
                )

        # 2. Link byte-identical content streams (COS graph)
        if self._cos_doc is not None and options.link_duplicate_streams:
            try:
                self._link_duplicate_streams(options.allow_reuse_page_content)
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS as exc:
                logger.warning("SimplePdf.optimize: stream linking skipped: %s", exc)

        # 2b. Unembed Standard-14 font programs (COS graph). Runs before GC so
        # the freed font-program streams are also swept by full collection.
        if self._cos_doc is not None and options.unembed_fonts:
            try:
                self._unembed_fonts()
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS as exc:
                logger.warning(
                    "SimplePdf.optimize: font unembedding skipped: %s", exc
                )

        # 2c. Subset embedded TrueType fonts to the glyphs actually used. Runs
        # before GC/compression so the smaller font program is what gets swept
        # and Flate-compressed.
        if self._cos_doc is not None and options.subset_fonts:
            try:
                self._subset_fonts()
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS as exc:
                logger.warning(
                    "SimplePdf.optimize: font subsetting skipped: %s", exc
                )

        # 3. Garbage collection / unused-stream removal (COS graph)
        if self._cos_doc is not None:
            try:
                if options.remove_unused_objects:
                    self.garbage_collect()
                elif options.remove_unused_streams:
                    self._prune_unused_streams()
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS as exc:
                logger.warning(
                    "SimplePdf.optimize: garbage-collection skipped: %s", exc
                )

        # 4. Stream compression (COS graph), independent of GC success
        if self._cos_doc is not None and compress_streams:
            try:
                self.compress_streams(include_fonts=options.compress_fonts)
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS as exc:
                logger.warning(
                    "SimplePdf.optimize: stream compression skipped: %s", exc
                )

        # 5. Remember whether a full rewrite should pack objects into an object
        # stream + cross-reference stream (the largest size lever). Tied to the
        # private ``compress_streams`` switch so the low-code "no compression"
        # path still emits a classic, uncompressed xref table.
        if self._cos_doc is not None:
            self._use_object_streams = (
                bool(options.use_object_streams) and compress_streams
            )
        self._authored_font_cache.clear()

    def _dedup_images(self) -> None:
        """Collapse byte-identical images, rewriting page-content references."""
        hashes: dict = {}
        duplicates = []
        for name, data in self.images.items():
            h = hashlib.md5(data).hexdigest()
            if h in hashes:
                duplicates.append((name, hashes[h]))
            else:
                hashes[h] = name

        for dup_name, orig_name in duplicates:
            # Replace references in page contents
            pattern = rb"/" + dup_name.encode() + rb"\b"
            replacement = rb"/" + orig_name.encode()
            for i in range(len(self.page_contents)):
                self.page_contents[i] = re.sub(
                    pattern, replacement, self.page_contents[i]
                )
            del self.images[dup_name]

    def _dedup_images_cos(self) -> None:
        """Collapse content-identical image XObjects across the COS graph.

        Unlike :meth:`_link_duplicate_streams` (which only merges streams whose
        stored bytes match) this compares the *decoded* image samples plus the
        geometry/colour-space/soft-mask, so two image XObjects with identical
        pixels but different stored bytes (e.g. one stored raw, one Flate) are
        merged. Duplicates are repointed at one canonical object and removed.
        """
        if self._cos_doc is None:
            return
        from .cos import PdfName, PdfStream

        subtype_key = PdfName("Subtype")
        image_name = PdfName("Image")
        objects = self._cos_doc.objects

        canonical: dict = {}
        remap: dict = {}
        for obj_num in sorted(objects.keys()):
            obj = objects[obj_num]
            if not isinstance(obj, PdfStream):
                continue
            if obj.mapping.get(subtype_key) != image_name:
                continue
            key = self._image_identity_key(obj)
            if key is None:
                continue
            if key in canonical:
                remap[obj_num] = canonical[key]
            else:
                canonical[key] = obj_num

        if not remap:
            return
        self._remap_references(remap)
        for dup_num in remap:
            objects.pop(dup_num, None)
        logger.info("Image dedup collapsed %d duplicate image(s).", len(remap))

    def _image_identity_key(self, stream: Any, _depth: int = 0):
        """Return a content-identity tuple for an image XObject, or ``None``.

        ``None`` means the image cannot be keyed safely and must not be merged.
        """
        from .cos import PdfName, PdfStream

        if _depth > 4:
            return None
        m = stream.mapping
        width = self._get_number(m.get(PdfName("Width")))
        height = self._get_number(m.get(PdfName("Height")))
        if width is None or height is None:
            return None

        payload = self._image_payload_hash(stream)
        if payload is None:
            return None

        # Fold a soft mask's own identity in: an image with a soft mask must not
        # collapse with the same base pixels carrying a different (or no) mask.
        smask = self._resolve(m.get(PdfName("SMask")))
        if isinstance(smask, PdfStream):
            smask_key = self._image_identity_key(smask, _depth + 1)
            if smask_key is None:
                return None
        elif smask is None:
            smask_key = None
        else:
            return None

        return (
            int(width),
            int(height),
            self._get_number(m.get(PdfName("BitsPerComponent"))),
            repr(self._convert_cos_to_dict(m.get(PdfName("ColorSpace")))),
            repr(self._convert_cos_to_dict(m.get(PdfName("ImageMask")))),
            repr(self._convert_cos_to_dict(m.get(PdfName("Decode")))),
            smask_key,
            payload,
        )

    def _image_payload_hash(self, stream: Any):
        """Hash an image's pixels: decoded when cheap, else the stored bytes."""
        from .cos import PdfArray, PdfName

        # Opaque image codecs whose raw samples we cannot cheaply recover; key
        # on the encoded bytes + codec so only byte-identical copies collapse.
        opaque = {
            "DCTDecode",
            "DCT",
            "JPXDecode",
            "CCITTFaxDecode",
            "CCF",
            "JBIG2Decode",
        }
        filt = self._resolve(stream.mapping.get(PdfName("Filter")))
        names: list = []
        if isinstance(filt, PdfName):
            names = [filt.name.lstrip("/")]
        elif isinstance(filt, PdfArray):
            names = [self._get_name(f) or "" for f in filt.items]
        terminal = names[-1] if names else None

        # An opaque codec is compared as stored: decoding a JPEG to compare
        # pixels would call two visually identical images the same stream.
        if terminal in opaque:
            return ("enc", terminal, hashlib.md5(stream.content).digest())
        try:
            raw = self._decode_cos_stream(stream)
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return ("raw", hashlib.md5(stream.content).digest())
        return ("dec", hashlib.md5(raw).digest())

    # ------------------------------------------------------------------
    # Image recompression / downscaling (image_compression_quality)
    # ------------------------------------------------------------------
    _OPAQUE_IMAGE_FILTERS = frozenset(
        {"DCTDecode", "DCT", "JPXDecode", "CCITTFaxDecode", "CCF", "JBIG2Decode"}
    )
    _JPEG_FILTERS = frozenset({"DCTDecode", "DCT"})

    # How deep to follow nested form XObjects when measuring display size.
    _DISPLAY_SIZE_MAX_DEPTH = 8

    def _image_display_sizes(self) -> dict[int, tuple[float, float]]:
        """Map each placed image XObject's object number to its largest on-page
        display size in points (for effective-DPI downsampling).

        Form XObjects are followed, composing each form's ``/Matrix`` with the
        CTM at its ``Do``, so an image drawn only inside a form is measured in
        page space like any other. An image that is never placed stays absent
        from the map and the caller leaves it untouched, its DPI being unknown.
        """
        from .cos import PdfDictionary

        sizes: dict[int, tuple[float, float]] = {}
        for i in range(len(self.pages)):
            page = self._get_page_dict(i)
            if not isinstance(page, PdfDictionary):
                continue
            resources = self._resolve_resources_cos(page)
            if not isinstance(resources, PdfDictionary):
                continue
            try:
                content = self.get_page_content(i)
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                continue
            self._collect_display_sizes(
                content, resources, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), sizes, set(), 0
            )
        return sizes

    def _collect_display_sizes(
        self,
        content: bytes,
        resources: Any,
        ctm: tuple[float, float, float, float, float, float],
        sizes: dict[int, tuple[float, float]],
        active: set[int],
        depth: int,
    ) -> None:
        """Accumulate on-page sizes for images placed by *content*."""
        from .auto_tag import _mul, find_xobject_placements
        from .cos import PdfArray, PdfDictionary, PdfName, PdfStream

        if depth > self._DISPLAY_SIZE_MAX_DEPTH:
            return
        self._load_budget.check(
            depth + 1, "max_nesting_depth", "image display-size form nesting"
        )
        xobjects = self._resolve(resources.mapping.get(PdfName("XObject")))
        if not isinstance(xobjects, PdfDictionary):
            return
        by_name: dict[str, Any] = {
            key.name.lstrip("/"): value for key, value in xobjects.mapping.items()
        }

        for name, placement in find_xobject_placements(
            content,
            initial_ctm=ctm,
            limits=self._load_limits,
            budget=self._load_budget,
        ):
            ref = by_name.get(name.lstrip("/"))
            target = self._resolve(ref)
            if not isinstance(target, PdfStream):
                continue
            subtype = self._get_name(target.mapping.get(PdfName("Subtype")))
            if subtype == "Image":
                if not isinstance(ref, PdfIndirectReference):
                    continue
                a, b, c, d = placement[0], placement[1], placement[2], placement[3]
                width = (a * a + b * b) ** 0.5
                height = (c * c + d * d) ** 0.5
                pw, ph = sizes.get(ref.object_number, (0.0, 0.0))
                sizes[ref.object_number] = (max(pw, width), max(ph, height))
                continue
            if subtype != "Form":
                continue
            marker = id(target)
            if marker in active:
                continue  # a form drawing itself; do not recurse forever.
            inner_resources = self._resolve(target.mapping.get(PdfName("Resources")))
            if not isinstance(inner_resources, PdfDictionary):
                inner_resources = resources  # forms may inherit page resources.
            # A form's own /Matrix applies before the CTM at its Do.
            form_matrix = self._resolve(target.mapping.get(PdfName("Matrix")))
            inner_ctm = placement
            if isinstance(form_matrix, PdfArray) and len(form_matrix.items) == 6:
                values = [self._get_number(v) for v in form_matrix.items]
                if all(v is not None for v in values):
                    inner_ctm = _mul(tuple(float(v) for v in values), placement)
            try:
                inner_content = self._decode_cos_stream(target, ref)
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                continue
            active.add(marker)
            try:
                self._collect_display_sizes(
                    inner_content, inner_resources, inner_ctm, sizes,
                    active, depth + 1,
                )
            finally:
                active.discard(marker)

    def _recompress_images_cos(
        self,
        quality: int | None,
        max_dim: int | None,
        target_dpi: int | None = None,
        progressive: bool = False,
    ) -> None:
        """Recompress and/or downscale eligible RGB/grayscale image XObjects.

        With *quality* set, eligible images are re-encoded as baseline JPEG
        (``/DCTDecode``) at that quality; *max_dim* caps the longest pixel side
        and *target_dpi* caps the effective resolution at the image's on-page
        display size, downscaling first.  An image is rewritten only when the
        result is smaller and its colour model is reproduced exactly, so masks,
        odd colour spaces and images carrying a ``/Decode`` array are untouched.
        """
        if self._cos_doc is None:
            return
        if quality is None and max_dim is None and target_dpi is None:
            return
        from .cos import PdfName, PdfStream

        display_sizes = self._image_display_sizes() if target_dpi else {}

        objects = self._cos_doc.objects
        # Objects used as soft masks / stencil masks must not be lossily
        # recompressed — JPEG ringing on a sharp mask is visible.
        mask_targets: set = set()
        # A mask is not placed by the content stream; it is displayed at the
        # size of the image that carries it, so it inherits that display size.
        mask_display_sizes: dict[int, tuple[float, float]] = {}
        for owner_num, obj in objects.items():
            if not isinstance(obj, PdfStream):
                continue
            for key in (PdfName("SMask"), PdfName("Mask")):
                ref = obj.mapping.get(key)
                if isinstance(ref, PdfIndirectReference):
                    mask_targets.add(ref.object_number)
                    owner_size = display_sizes.get(owner_num)
                    if owner_size is not None:
                        previous = mask_display_sizes.get(
                            ref.object_number, (0.0, 0.0)
                        )
                        mask_display_sizes[ref.object_number] = (
                            max(previous[0], owner_size[0]),
                            max(previous[1], owner_size[1]),
                        )

        count = 0
        for obj_num in sorted(objects.keys()):
            stream = objects[obj_num]
            if not isinstance(stream, PdfStream):
                continue
            # A mask may still be downscaled — only its *lossy* re-encoding is
            # off the table, because JPEG ringing on a sharp mask is visible.
            is_mask = obj_num in mask_targets
            if is_mask and max_dim is None and target_dpi is None:
                continue
            if self._recompress_one_image(
                stream,
                None if is_mask else quality,
                max_dim, target_dpi,
                display_sizes.get(obj_num) or mask_display_sizes.get(obj_num),
                progressive,
            ):
                count += 1
        if count:
            logger.info("Recompressed/resized %d image(s).", count)

    def _decode_array_is_inversion(self, decode: Any) -> bool:
        """True for a ``/Decode`` array that only inverts every component.

        That is ``[1 0]`` repeated per component — the common form on inverted
        CMYK and gray scans. Inverting the samples reproduces it exactly, so the
        array can then be dropped.
        """
        from .cos import PdfArray

        if not isinstance(decode, PdfArray) or not decode.items:
            return False
        if len(decode.items) % 2:
            return False
        values = [self._get_number(item) for item in decode.items]
        if any(value is None for value in values):
            return False
        return all(
            float(values[i]) == 1.0 and float(values[i + 1]) == 0.0
            for i in range(0, len(values), 2)
        )

    def _recompress_one_image(
        self,
        stream: Any,
        quality: int | None,
        max_dim: int | None,
        target_dpi: int | None = None,
        display_size: tuple[float, float] | None = None,
        progressive: bool = False,
    ) -> bool:
        from . import jpeg_encoder
        from .cos import PdfBoolean, PdfName, PdfNumber
        from .image_resample import downscale, fit_within

        m = stream.mapping
        if m.get(PdfName("Subtype")) != PdfName("Image"):
            return False
        width = self._get_number(m.get(PdfName("Width")))
        height = self._get_number(m.get(PdfName("Height")))
        if not width or not height:
            return False
        width, height = int(width), int(height)
        mask = self._resolve(m.get(PdfName("ImageMask")))
        if isinstance(mask, PdfBoolean) and mask.value:
            return self._recompress_stencil(
                stream, width, height, max_dim, target_dpi, display_size
            )
        # A /Decode array remaps samples. The inverting form ([1 0] per
        # component) is reproduced exactly by inverting the samples and dropping
        # the array; any other mapping we do not attempt.
        inverted = False
        decode = self._resolve(m.get(PdfName("Decode")))
        if decode is not None:
            if not self._decode_array_is_inversion(decode):
                return False
            inverted = True

        new_w, new_h = (
            fit_within(width, height, max_dim) if max_dim else (width, height)
        )
        # Cap the effective resolution at the image's on-page display size:
        # bring both axes to <= target_dpi, preserving aspect and only shrinking.
        if target_dpi and display_size:
            dw, dh = display_size
            if dw > 0 and dh > 0:
                scale = min(
                    1.0,
                    target_dpi * dw / (72.0 * new_w),
                    target_dpi * dh / (72.0 * new_h),
                )
                if scale < 1.0:
                    new_w = max(1, round(new_w * scale))
                    new_h = max(1, round(new_h * scale))
        resized = new_w != width or new_h != height
        if quality is None and not resized:
            return False  # nothing to do for this image.

        names = self._filter_names(stream)
        terminal = names[-1] if names else None
        is_jpeg = terminal in self._JPEG_FILTERS
        brought = self._image_device_samples(stream, width, height)
        if brought is None:
            return False
        samples, comps, space = brought

        if inverted and space is None:
            # Still in the image's own device space. Samples that were converted
            # -- a palette expanded, a tint or Lab value mapped -- went through
            # the /Decode on the way, and inverting them again undid it.
            samples = bytes(255 - value for value in samples)
        if resized:
            samples = downscale(samples, width, height, comps, new_w, new_h)

        if quality is None and not is_jpeg:
            # Loss-free downscale of a raster image: keep it lossless (Flate).
            from .filters import StreamEncoder

            new_content = StreamEncoder.encode(bytes(samples), "FlateDecode")
            new_filter = "FlateDecode"
        else:
            try:
                new_content = jpeg_encoder.encode(
                    new_w, new_h, comps, samples,
                    quality if quality is not None else 90,
                    progressive=progressive,
                )
            except (ValueError, OverflowError):
                return False
            new_filter = "DCTDecode"

        if len(new_content) >= len(stream.content):
            return False  # never grow the file.

        stream.content = new_content
        m[PdfName("Filter")] = PdfName(new_filter)
        m.pop(PdfName("DecodeParms"), None)
        if inverted:
            m.pop(PdfName("Decode"), None)  # now folded into the samples.
        if space is not None:
            # The samples left their original space behind -- an Indexed
            # palette expanded, a Lab or Separation value converted -- so the
            # dictionary has to say what they are now.
            m[PdfName("ColorSpace")] = PdfName(space)
        m[PdfName("BitsPerComponent")] = PdfNumber(8)
        m[PdfName("Width")] = PdfNumber(new_w)
        m[PdfName("Height")] = PdfNumber(new_h)
        m[PdfName("Length")] = PdfNumber(len(new_content))
        return True

    def _image_device_samples(
        self, stream: Any, width: int, height: int
    ) -> tuple[bytes, int, str | None] | None:
        """Bring an image to 8-bit device samples: ``(samples, comps, space)``.

        *space* is the colour space name to write when the samples no longer
        live in the one the dictionary names -- an expanded palette, a
        converted Lab or Separation value -- and ``None`` when they still do.

        Every codec the library can read is fair game here: a CCITT, JBIG2 or
        JPEG 2000 payload is decoded like any other, and sub-byte or 16-bit
        samples are normalised. Returning ``None`` means the image stays
        exactly as it was.
        """
        from . import dct
        from .cos import PdfArray, PdfName
        from .image_export import to_8bpc_bytes

        m = stream.mapping
        names = self._filter_names(stream)
        terminal = names[-1] if names else None
        cs_obj = m.get(PdfName("ColorSpace"))

        if terminal in self._JPEG_FILTERS:
            decoded = dct.decode(stream.content, limits=self._load_limits)
            if decoded is None or decoded.width != width or decoded.height != height:
                return None
            if decoded.components not in (1, 3, 4):
                return None
            return decoded.samples, decoded.components, None

        if terminal == "JPXDecode":
            from .jpx import decode_to_rgb

            try:
                result = decode_to_rgb(stream.content, limits=self._load_limits)
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                return None
            if result is None:
                return None
            jpx_w, jpx_h, rgb = result
            if jpx_w != width or jpx_h != height:
                return None
            # The codestream carries its own colour space; the samples come
            # back as RGB whatever the dictionary claimed.
            return rgb, 3, "DeviceRGB"

        bpc = int(self._get_number(m.get(PdfName("BitsPerComponent"))) or 8)
        if bpc not in (1, 2, 4, 8, 16):
            return None
        source_comps = self._image_source_components(cs_obj)
        if source_comps is None:
            return None
        try:
            raw = self._decode_cos_stream(stream)
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return None
        if not raw:
            return None
        samples = to_8bpc_bytes(raw, bpc, width, height, source_comps)
        need = width * height * source_comps
        if len(samples) < need:
            return None
        samples = samples[:need]
        decode_obj = self._resolve(m.get(PdfName("Decode")))
        decode = (
            [float(self._get_number(v) or 0.0) for v in decode_obj.items]
            if isinstance(decode_obj, PdfArray)
            else None
        )
        return self._samples_to_device(
            cs_obj, samples, bpc, width, height, decode=decode
        )

    def _image_source_components(self, cs_obj: Any) -> int | None:
        """How many components a sample carries in the image's own space."""
        from .cos import PdfArray

        direct = self._cs_components(cs_obj)
        if direct is not None:
            return direct
        cs = self._resolve(cs_obj)
        if not isinstance(cs, PdfArray) or not cs.items:
            return None
        head = self._get_name(cs.items[0])
        if head in ("Indexed", "I"):
            return 1
        if head == "Separation":
            return 1
        if head == "Lab":
            return 3
        if head in ("DeviceN", "NChannel") and len(cs.items) >= 2:
            names = self._resolve(cs.items[1])
            return len(names.items) if isinstance(names, PdfArray) else None
        return None

    def _samples_to_device(
        self,
        cs_obj: Any,
        samples: bytes,
        bpc: int,
        width: int,
        height: int,
        *,
        decode: list[float] | None = None,
    ) -> tuple[bytes, int, str | None] | None:
        """Convert samples out of a non-device space, or pass them through."""
        from .cos import PdfArray, PdfStream
        from .image_export import (
            convert_samples_to_rgb,
            decode_indices,
            indexed_to_rgb,
        )
        from .shading import image_sample_ranges

        direct = self._cs_components(cs_obj)
        if direct is not None:
            return samples, direct, None

        cs = self._resolve(cs_obj)
        if not isinstance(cs, PdfArray) or not cs.items:
            return None
        head = self._get_name(cs.items[0])

        converted = self._is_converted_image_space(cs)
        if head in ("Indexed", "I") and len(cs.items) >= 4 and not converted:
            base_comps = self._cs_components(cs.items[1]) or 3
            lookup = self._resolve(cs.items[3])
            if isinstance(lookup, PdfStream):
                try:
                    palette = self._decode_cos_stream(lookup)
                except PdfResourceLimitException:
                    raise
                except PDF_OPERATION_ERRORS:
                    return None
            else:
                palette = self._string_bytes(lookup)
            if not palette:
                return None
            # ``indexed_to_rgb`` wants the original indices, not the 8-bit
            # widening: a 4-bit index of 3 must stay 3, not become 51.
            indices = self._reduce_indices(samples, bpc)
            if decode is not None:
                indices = bytes(decode_indices(list(indices), decode, bpc))
            rgb = indexed_to_rgb(indices, palette, 8, width, height, base_comps)
            if len(rgb) < width * height * 3:
                return None
            return rgb[: width * height * 3], 3, "DeviceRGB"

        # Everything else only means a colour through the space's converter, fed
        # component values -- through the image's /Decode, and over the range
        # each component spans (a Lab L* runs to 100, an index to 2^bpc - 1)
        # rather than as bytes over 255.
        converter = self._device_converter(cs_obj)
        if converter is None:
            return None
        if head in ("Indexed", "I"):
            comps, ranges = 1, None
        elif converted:
            ranges = image_sample_ranges(self, cs_obj)
            comps = len(ranges)
        else:
            comps = self._image_source_components(cs_obj) or 1
            ranges = [(0.0, 1.0)] * comps
        rgb = convert_samples_to_rgb(
            samples, width, height, comps, bpc, decode, ranges, converter
        )
        return rgb, 3, "DeviceRGB"

    def _is_converted_image_space(self, cs: Any) -> bool:
        """Whether *cs* (or the base of an Indexed *cs*) needs a converter.

        Lab, Separation and DeviceN/NChannel samples are components, not device
        colour; so are the palette entries of an Indexed space over one of them.
        """
        from .cos import PdfArray

        cs = self._resolve(cs)
        if not isinstance(cs, PdfArray) or not cs.items:
            return False
        head = self._get_name(cs.items[0])
        if head in ("Indexed", "I") and len(cs.items) >= 2:
            base = self._resolve(cs.items[1])
            if not isinstance(base, PdfArray) or not base.items:
                return False
            head = self._get_name(base.items[0])
        return head in ("Lab", "Separation", "DeviceN", "NChannel")

    @staticmethod
    def _reduce_indices(samples: bytes, bpc: int) -> bytes:
        """Undo the 8-bit widening ``to_8bpc_bytes`` applies to sub-byte data."""
        if bpc >= 8:
            return samples
        peak = (1 << bpc) - 1
        return bytes((value * peak) // 255 for value in samples)

    def _device_converter(self, cs_obj: Any):
        from .shading import build_color_converter

        try:
            return build_color_converter(
                self,
                cs_obj,
                limits=self._load_limits,
                budget=self._load_budget,
            )
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return None

    def _recompress_stencil(
        self,
        stream: Any,
        width: int,
        height: int,
        max_dim: int | None,
        target_dpi: int | None,
        display_size: tuple[float, float] | None,
    ) -> bool:
        """Downscale a stencil mask, keeping it one bit per sample.

        A ``/ImageMask`` is a shape, not a picture: JPEG would smear its edges
        into grey, so the only safe saving is fewer samples. Coverage is
        averaged over each destination cell and thresholded back to a bit, and
        the result is re-packed and Flate-encoded.
        """
        from .cos import PdfName, PdfNumber
        from .filters import StreamEncoder
        from .image_export import to_8bpc_bytes
        from .image_resample import downscale, fit_within

        new_w, new_h = (
            fit_within(width, height, max_dim) if max_dim else (width, height)
        )
        if target_dpi and display_size:
            dw, dh = display_size
            if dw > 0 and dh > 0:
                scale = min(
                    1.0,
                    target_dpi * dw / (72.0 * new_w),
                    target_dpi * dh / (72.0 * new_h),
                )
                if scale < 1.0:
                    new_w = max(1, round(new_w * scale))
                    new_h = max(1, round(new_h * scale))
        if new_w == width and new_h == height:
            return False
        try:
            raw = self._decode_cos_stream(stream)
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return False
        expanded = to_8bpc_bytes(raw, 1, width, height, 1)
        if len(expanded) < width * height:
            return False
        smaller = downscale(expanded[: width * height], width, height, 1, new_w, new_h)
        packed = _pack_bilevel(smaller, new_w, new_h)
        new_content = StreamEncoder.encode(packed, "FlateDecode")
        if len(new_content) >= len(stream.content):
            return False
        m = stream.mapping
        stream.content = new_content
        m[PdfName("Filter")] = PdfName("FlateDecode")
        m.pop(PdfName("DecodeParms"), None)
        m[PdfName("Width")] = PdfNumber(new_w)
        m[PdfName("Height")] = PdfNumber(new_h)
        m[PdfName("BitsPerComponent")] = PdfNumber(1)
        m[PdfName("Length")] = PdfNumber(len(new_content))
        return True

    def _string_bytes(self, obj: Any) -> bytes:
        from .cos import PdfString

        obj = self._resolve(obj)
        if isinstance(obj, PdfString):
            raw = obj.value
            return raw if isinstance(raw, bytes) else str(raw).encode("latin-1")
        return b""

    def _filter_names(self, stream: Any) -> list:
        from .cos import PdfArray, PdfName

        filt = self._resolve(stream.mapping.get(PdfName("Filter")))
        if isinstance(filt, PdfName):
            return [filt.name.lstrip("/")]
        if isinstance(filt, PdfArray):
            return [self._get_name(f) or "" for f in filt.items]
        return []

    def _cs_components(self, cs: Any) -> int | None:
        """Return the component count of an image colour space (1/3/4) or None.

        Device/calibrated gray and RGB, DeviceCMYK, and ICCBased with N=1/3/4 are
        mapped; Indexed/Separation/DeviceN/Lab/Pattern return ``None`` so the
        caller leaves those images untouched.
        """
        from .cos import PdfArray, PdfName, PdfStream

        cs = self._resolve(cs)
        if isinstance(cs, PdfName):
            return {
                "DeviceGray": 1, "G": 1, "CalGray": 1,
                "DeviceRGB": 3, "RGB": 3, "CalRGB": 3,
                "DeviceCMYK": 4, "CMYK": 4,
            }.get(cs.name.lstrip("/"))
        if isinstance(cs, PdfArray) and cs.items:
            head = self._get_name(cs.items[0])
            if head == "ICCBased" and len(cs.items) > 1:
                profile = self._resolve(cs.items[1])
                if isinstance(profile, PdfStream):
                    n = self._get_number(profile.mapping.get(PdfName("N")))
                    return int(n) if n in (1, 3, 4) else None
                return None
            if head == "CalGray":
                return 1
            if head == "CalRGB":
                return 3
        return None

    def _unembed_fonts(self) -> None:
        """Drop embedded font programs for Standard-14 fonts (safe unembedding).

        Only fonts whose ``/BaseFont`` (after stripping a subset prefix such as
        ``ABCDEF+``) is one of the 14 standard fonts are unembedded: PDF viewers
        substitute those from built-in metrics, so rendering is preserved.
        Custom embedded fonts are left untouched. The freed ``/FontFile*``
        streams are deleted here when they become unreferenced (full garbage
        collection, if enabled, is a backstop).
        """
        if self._cos_doc is None:
            return

        from .cos import PdfDictionary, PdfIndirectReference, PdfName
        from .std_fonts import StandardFonts

        type_key = PdfName("Type")
        font_type = PdfName("Font")
        base_font_key = PdfName("BaseFont")
        descriptor_key = PdfName("FontDescriptor")
        file_keys = (PdfName("FontFile"), PdfName("FontFile2"), PdfName("FontFile3"))

        orphan_ids: set = set()
        unembedded = 0
        for obj in list(self._cos_doc.objects.values()):
            if not isinstance(obj, PdfDictionary) or obj.get(type_key) != font_type:
                continue
            base = self._get_name(obj.get(base_font_key))
            if base is None:
                continue
            # Strip a 6-uppercase-letter subset prefix, e.g. "ABCDEF+Helvetica".
            if (
                len(base) > 7
                and base[6] == "+"
                and base[:6].isalpha()
                and base[:6].isupper()
            ):
                base = base[7:]
            if not StandardFonts.is_standard_font(base):
                continue
            descriptor = self._resolve(obj.get(descriptor_key))
            if not isinstance(descriptor, PdfDictionary):
                continue
            for fk in file_keys:
                ref = descriptor.get(fk)
                if ref is None:
                    continue
                if isinstance(ref, PdfIndirectReference):
                    orphan_ids.add(ref.object_number)
                del descriptor[fk]
                unembedded += 1

        # Delete font-program streams that are no longer referenced (guards the
        # pathological case of a stream shared with a font we did not touch).
        if orphan_ids:
            reachable = self._reachable_object_ids()
            for obj_num in orphan_ids:
                if obj_num not in reachable:
                    self._cos_doc.objects.pop(obj_num, None)

        if unembedded:
            logger.info("Unembedded %d Standard-14 font program(s).", unembedded)

    # -- Font subsetting ---------------------------------------------------

    def _subset_fonts(self) -> None:
        """Strip unused glyphs from embedded TrueType and CFF font programs.

        Glyph usage is gathered from page (and form-XObject) content streams.
        TrueType programs (``/FontFile2``) and name-keyed CFF programs
        (``/FontFile3``) are subset using glyph-erasure that preserves glyph
        numbering so ``cmap``/``charset``/``CIDToGIDMap`` stay valid (see
        :mod:`aspose_pdf.engine.font_subset` and
        :mod:`aspose_pdf.engine.font_subset_cff`). Fonts whose code->glyph
        mapping cannot be resolved confidently are left untouched.
        """
        if self._cos_doc is None:
            return
        from .cos import PdfName, PdfNumber

        usage = self._collect_used_glyph_codes()
        if not usage:
            return

        objects = self._cos_doc.objects
        # Merge keep-sets per program so a font file shared by several font
        # dictionaries is subset once to the union of glyphs they need.
        plans: dict = {}
        for font_objnum, codes in usage.items():
            plan = self._plan_font_subset(objects.get(font_objnum), codes)
            if plan is None:
                continue
            ff_stream, keep_gids, program, subsetter = plan
            slot = plans.get(id(ff_stream))
            if slot is None:
                plans[id(ff_stream)] = [ff_stream, set(keep_gids), program, subsetter]
            else:
                slot[1] |= keep_gids

        subset_count = 0
        for ff_stream, keep_gids, program, subsetter in plans.values():
            new_program = subsetter(program, keep_gids)
            if new_program is None:
                continue
            # Store the subset program uncompressed; the later compression pass
            # re-Flates it when compress_fonts is on.
            ff_stream.content = new_program
            ff_stream.mapping.pop(PdfName("Filter"), None)
            ff_stream.mapping.pop(PdfName("DecodeParms"), None)
            ff_stream.mapping[PdfName("Length")] = PdfNumber(len(new_program))
            if PdfName("Length2") in ff_stream.mapping:
                # Type 1 (/FontFile): cleartext (/Length1) and trailer (/Length3)
                # are unchanged; only the eexec section (/Length2) resized.
                l1 = self._pdf_number(ff_stream.mapping.get(PdfName("Length1"))) or 0
                l3 = self._pdf_number(ff_stream.mapping.get(PdfName("Length3"))) or 0
                ff_stream.mapping[PdfName("Length2")] = PdfNumber(
                    len(new_program) - int(l1) - int(l3)
                )
            else:
                ff_stream.mapping[PdfName("Length1")] = PdfNumber(len(new_program))
            subset_count += 1

        if subset_count:
            logger.info("Subset %d embedded font program(s).", subset_count)

    def _plan_font_subset(self, font: Any, codes: set):
        """Return ``(fontfile_stream, keep_gids, program, subsetter)`` or ``None``."""
        from .cos import PdfDictionary, PdfName

        if not isinstance(font, PdfDictionary):
            return None
        subtype = self._get_name(font.mapping.get(PdfName("Subtype")))
        if subtype == "Type0":
            return self._plan_type0_subset(font, codes)
        if subtype == "TrueType":
            return self._plan_simple_truetype_subset(font, codes)
        if subtype in ("Type1", "MMType1"):
            # A simple font is backed by either /FontFile (Type 1) or /FontFile3
            # (CFF); try each.
            plan = self._plan_type1_subset(font, codes)
            if plan is not None:
                return plan
            return self._plan_simple_cff_subset(font, codes)
        return None

    def _simple_encoding_names(self, font: Any):
        """Resolve a simple font's ``/Encoding`` to code -> glyph name tables.

        Returns ``(base_map, diff_map, late_map)``: the predefined base
        encoding's names, the ``/Differences`` overlay, and names to try only
        *after* the font program's own encoding. ``base_map`` is empty when the
        font names no base, in which case the caller falls back to the font
        program's own built-in encoding. All four names PDF 32000-1 Table 114
        allows are bundled; anything else is a malformed ``/BaseEncoding``
        rather than an unsupported one, and returns ``None`` so the caller keeps
        the font whole rather than guess which table was meant.

        ``late_map`` exists for MacRomanEncoding, whose PDF table is a subset of
        the Mac OS Roman character set. The 48 codes it leaves undefined belong
        to the font's own encoding; naming them from Mac OS Roman *first* would
        resolve a code to a glyph the font happens to have under that name while
        its own encoding put something else there -- keeping the wrong glyph and
        erasing the used one.
        """
        from .agl import base_encoding_table
        from .cos import PdfArray, PdfDictionary, PdfName, PdfNumber

        enc = self._resolve(font.mapping.get(PdfName("Encoding")))
        base_name = None
        differences = None
        if isinstance(enc, PdfName):
            base_name = enc.name.lstrip("/")
        elif isinstance(enc, PdfDictionary):
            base_name = self._get_name(enc.mapping.get(PdfName("BaseEncoding")))
            differences = self._resolve(enc.mapping.get(PdfName("Differences")))

        base_map: dict[int, str] = {}
        if base_name is not None:
            table = base_encoding_table(base_name)
            if table is None:
                return None
            for code, glyph in enumerate(table):
                if glyph:
                    base_map[code] = glyph

        diff_map: dict[int, str] = {}
        if isinstance(differences, PdfArray):
            current = 0
            for item in differences.items:
                item = self._resolve(item)
                if isinstance(item, PdfNumber):
                    current = int(item.value)
                elif isinstance(item, PdfName):
                    diff_map[current] = item.name.lstrip("/")
                    current += 1
        late_map: dict[int, str] = {}
        if base_name == "MacRomanEncoding":
            from .agl import mac_os_roman_supplement

            late_map = dict(mac_os_roman_supplement())
        return base_map, diff_map, late_map

    def _plan_type1_subset(self, font: Any, codes: set):
        """Plan a subset for a simple Type 1 (``/FontFile``) font.

        Unused glyphs' charstrings are emptied while every glyph name is kept
        (see :func:`aspose_pdf.engine.font_subset_type1.subset_type1`). The kept
        glyph names come from the effective simple-font encoding: the PDF
        ``/Differences`` over the predefined base encoding over the font's own
        built-in encoding. Type 1 glyph names *are* the names those tables carry,
        so no glyph-name-to-Unicode step is involved. A used code that resolves
        to no name, or to a name the font does not define, bails and keeps the
        font whole.
        """
        from functools import partial

        from .cos import PdfName
        from .font_subset_type1 import subset_type1
        from .type1_outlines import Type1Outlines

        descriptor = self._resolve(font.mapping.get(PdfName("FontDescriptor")))
        located = self._fontfile(descriptor)
        if located is None:
            return None
        ff_stream, ff_ref = located
        l1 = self._pdf_number(ff_stream.mapping.get(PdfName("Length1")))
        l2 = self._pdf_number(ff_stream.mapping.get(PdfName("Length2")))
        if l1 is None or l2 is None:
            return None
        length1, length2 = int(l1), int(l2)
        try:
            program = self._decode_cos_stream(ff_stream, ff_ref)
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return None
        outlines = Type1Outlines(program, length1, length2)
        if not outlines.ok:
            return None
        keep_names = self._type1_used_names(font, outlines, codes)
        if keep_names is None:
            return None
        subsetter = partial(subset_type1, length1=length1, length2=length2)
        return ff_stream, keep_names, program, subsetter

    def _type1_used_names(self, font: Any, outlines: Any, codes: set):
        """Resolve the used glyph names of a simple Type 1 font, or ``None``.

        Names come from ``/Differences``, then the predefined base encoding, then
        the font's own built-in encoding, and last the Mac OS Roman names for
        the codes PDF's MacRomanEncoding leaves to the font.
        """
        resolved = self._simple_encoding_names(font)
        if resolved is None:
            return None  # base encoding we do not bundle -> bail.
        base_map, diff_map, late_map = resolved
        builtin = outlines.builtin_encoding
        keep = {".notdef"}
        for code_bytes in codes:
            for b in code_bytes:
                name = (
                    diff_map.get(b)
                    or base_map.get(b)
                    or builtin.get(b)
                    or late_map.get(b)
                )
                if name is None or name not in outlines.name_to_gid:
                    return None  # unresolved/absent used glyph -> bail (no erase).
                keep.add(name)
        if len(keep) <= 1:
            return None
        return keep

    def _fontfile(self, descriptor: Any):
        """Return ``(stream, ref)`` for a descriptor's ``/FontFile`` or ``None``."""
        return self._font_program_stream(descriptor, "FontFile")

    def _plan_simple_cff_subset(self, font: Any, codes: set):
        """Plan a subset for a simple Type1 font backed by a name-keyed CFF.

        A used code is resolved to a glyph name through ``/Differences`` and the
        predefined base encoding, then to a glyph id through the CFF charset;
        failing that, through the CFF's own built-in encoding (code -> gid), and
        finally through StandardEncoding, which is what a CFF with a predefined
        encoding means. A CID-keyed CFF, a ``/FontFile`` (Type1, not CFF), an
        unrecognised base encoding, or any unresolved used code bails, keeping
        the font whole rather than risk erasing a used glyph.

        A ``/FontFile3`` may also hold OpenType CFF2 (PDF 2.0). CFF2 has no
        charset and so no glyph names at all; its codes resolve through the
        sfnt's own ``cmap``, the same route a simple ``/TrueType`` font takes.
        """
        from .agl import base_encoding_table
        from .cff_outlines import CffOutlines
        from .cos import PdfName
        from .font_subset_cff import is_cff2, subset_cff, subset_cff2

        descriptor = self._resolve(font.mapping.get(PdfName("FontDescriptor")))
        located = self._fontfile3(descriptor)
        if located is None:
            return None
        ff_stream, ff_ref = located
        try:
            program = self._decode_cos_stream(ff_stream, ff_ref)
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return None
        if is_cff2(program):
            keep = self._sfnt_cmap_keep(font, program, codes)
            if keep is None:
                return None
            return ff_stream, keep, program, subset_cff2
        outlines = CffOutlines(program)
        if not outlines.ok or outlines._is_cid:
            return None  # CID-keyed CFF is subset through the Type0 path only.
        resolved = self._simple_encoding_names(font)
        if resolved is None:
            return None  # base encoding we do not bundle -> bail.
        base_map, diff_map, late_map = resolved
        code_to_gid = outlines.encoding_code_to_gid()
        name_to_gid = outlines.name_to_gid()
        # A CFF with a predefined encoding exposes no custom code -> gid table;
        # StandardEncoding is what that means, so resolve through names instead.
        standard = () if code_to_gid else (base_encoding_table("StandardEncoding") or ())
        keep = {0}
        for code_bytes in codes:
            for b in code_bytes:
                name = diff_map.get(b) or base_map.get(b)
                if name is None and standard and b < len(standard):
                    name = standard[b] or None
                gid = name_to_gid.get(name) if name else None
                if gid is None:
                    gid = code_to_gid.get(b)
                if gid is None and b in late_map:
                    # Only now: the font's own encoding had nothing to say.
                    gid = name_to_gid.get(late_map[b])
                if gid is None:
                    return None  # unresolved used code -> bail (never erase it).
                keep.add(gid)
        if len(keep) <= 1:
            return None
        return ff_stream, keep, program, subset_cff

    def _plan_type0_subset(self, font: Any, codes: set):
        from .cos import PdfArray, PdfDictionary, PdfName
        from .font_subset import subset_truetype
        from .font_subset_cff import is_cff2, subset_cff, subset_cff2

        # Only Identity encodings let us read CIDs straight from the codes.
        encoding = self._get_name(font.mapping.get(PdfName("Encoding")))
        if encoding not in ("Identity-H", "Identity-V"):
            return None
        descendants = self._resolve(font.mapping.get(PdfName("DescendantFonts")))
        cidfont = None
        if isinstance(descendants, PdfArray) and descendants.items:
            cidfont = self._resolve(descendants.items[0])
        if not isinstance(cidfont, PdfDictionary):
            return None
        cid_subtype = self._get_name(cidfont.mapping.get(PdfName("Subtype")))
        descriptor = self._resolve(cidfont.mapping.get(PdfName("FontDescriptor")))
        if cid_subtype == "CIDFontType2":  # TrueType outlines (/FontFile2)
            located = self._fontfile2(descriptor)
            subsetter = subset_truetype
        elif cid_subtype == "CIDFontType0":  # CFF outlines (/FontFile3)
            located = self._fontfile3(descriptor)
            subsetter = subset_cff
        else:
            return None
        if located is None:
            return None
        ff_stream, ff_ref = located
        try:
            program = self._decode_cos_stream(ff_stream, ff_ref)
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return None
        if cid_subtype == "CIDFontType0" and is_cff2(program):
            # A PDF 2.0 CIDFontType0 may carry OpenType CFF2 instead of bare CFF.
            subsetter = subset_cff2

        # Resolve CID -> GID. CIDFontType2 uses /CIDToGIDMap. A CIDFontType0 with
        # a CID-keyed CFF (/CIDFontType0C) maps CID -> GID through the CFF charset;
        # a name-keyed CFF uses the CID as the glyph index directly (PDF 32000
        # 9.7.4.2), which the identity fallback yields.
        if cid_subtype == "CIDFontType0":
            from .font_subset_cff import cff_charset_cid_to_gid

            charset_map = cff_charset_cid_to_gid(program)
            if charset_map is not None:
                cid_to_gid = charset_map.get
            else:
                cid_to_gid = lambda cid: cid  # noqa: E731
        else:
            cid_to_gid = self._build_cid_to_gid(cidfont)
        keep = {0}
        for code_bytes in codes:
            for i in range(0, len(code_bytes) - 1, 2):
                cid = (code_bytes[i] << 8) | code_bytes[i + 1]
                gid = cid_to_gid(cid)
                if gid is not None:
                    keep.add(gid)
        return ff_stream, keep, program, subsetter

    def _plan_simple_truetype_subset(self, font: Any, codes: set):
        from .cos import PdfName
        from .font_subset import subset_truetype

        descriptor = self._resolve(font.mapping.get(PdfName("FontDescriptor")))
        located = self._fontfile2(descriptor)
        if located is None:
            return None
        ff_stream, ff_ref = located
        try:
            program = self._decode_cos_stream(ff_stream, ff_ref)
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return None

        keep = self._sfnt_cmap_keep(font, program, codes)
        if keep is None:
            return None
        return ff_stream, keep, program, subset_truetype

    def _sfnt_cmap_keep(self, font: Any, program: bytes, codes: set):
        """Return the keep-GID set resolved through an sfnt's own cmap, or ``None``.

        Shared by the simple ``/TrueType`` plan and a simple font backed by
        OpenType CFF2: both carry a ``cmap`` and neither has glyph names to go
        through. A symbol cmap maps the font's byte codes straight to glyph ids;
        otherwise the PDF ``/Encoding`` gives code -> Unicode and the font's
        Unicode cmap gives Unicode -> gid.
        """
        from .font_subset import read_symbol_code_to_gid

        code_to_gid = read_symbol_code_to_gid(program)
        if code_to_gid:
            keep = {0}
            for code_bytes in codes:
                for b in code_bytes:
                    gid = code_to_gid.get(b)
                    if gid is None:
                        gid = code_to_gid.get(0xF000 | b)
                    if gid is not None:
                        keep.add(gid)
            if len(keep) <= 1:
                return None
            return keep

        # To stay safe this bails (keeping the font whole) the moment any *used*
        # code cannot be resolved, so a used glyph is never erased.
        return self._simple_truetype_unicode_keep(font, program, codes)

    def _simple_truetype_unicode_keep(self, font: Any, program: bytes, codes: set):
        """Return the keep-GID set for a simple TrueType via /Encoding, or None."""
        from .font_subset import read_unicode_cmap

        uni_to_gid = read_unicode_cmap(program)
        if not uni_to_gid:
            return None
        code_to_unicode = self._simple_code_to_unicode(font)
        if not code_to_unicode:
            return None
        keep = {0}
        for code_bytes in codes:
            for b in code_bytes:
                uni = code_to_unicode.get(b)
                if uni is None:
                    return None  # unresolved used code -> bail (never erase it).
                gid = uni_to_gid.get(uni)
                if gid is None:
                    return None  # used glyph absent from the cmap -> bail.
                keep.add(gid)
        if len(keep) <= 1:
            return None
        return keep

    def _simple_code_to_unicode(self, font: Any):
        """Build a ``byte code -> unicode`` map from a simple font's /Encoding.

        Codes are resolved to glyph names through the bundled Standard/WinAnsi/
        MacRoman tables and the ``/Differences`` overlay, then to a scalar
        through the Adobe Glyph List. The bundled tables are the authority here,
        not the stdlib codecs: PDF's WinAnsiEncoding maps 0xA0 and 0xAD to
        ``space`` and ``hyphen`` where cp1252 gives NBSP and a soft hyphen, and
        MacRomanEncoding maps 0xDB to ``currency`` where mac_roman gives the euro
        sign — which would keep the wrong glyph and erase the used one. A code
        that cannot be resolved is left unmapped so the caller bails.
        """
        resolved = self._simple_encoding_names(font)
        if resolved is None:
            return {}
        base_map, diff_map, late_map = resolved
        mapping: dict[int, int] = {}
        # The late names go in first so the base and /Differences overwrite them.
        for code, glyph in late_map.items():
            uni = _glyph_name_to_unicode(glyph)
            if uni is not None:
                mapping[code] = uni
        for code, glyph in base_map.items():
            uni = _glyph_name_to_unicode(glyph)
            if uni is not None:
                mapping[code] = uni
        for code, glyph in diff_map.items():
            uni = _glyph_name_to_unicode(glyph)
            if uni is None:
                mapping.pop(code, None)  # force a bail if this code is used.
            else:
                mapping[code] = uni
        return mapping

    def _fontfile2(self, descriptor: Any):
        """Return ``(stream, ref)`` for a descriptor's ``/FontFile2`` or ``None``."""
        return self._font_program_stream(descriptor, "FontFile2")

    def _fontfile3(self, descriptor: Any):
        """Return ``(stream, ref)`` for a descriptor's ``/FontFile3`` or ``None``."""
        return self._font_program_stream(descriptor, "FontFile3")

    def _font_program_stream(self, descriptor: Any, key: str):
        """Return ``(stream, ref)`` for a descriptor's ``/<key>`` stream or ``None``."""
        from .cos import PdfDictionary, PdfName, PdfStream

        if not isinstance(descriptor, PdfDictionary):
            return None
        ref = descriptor.mapping.get(PdfName(key))
        stream = self._resolve(ref)
        if isinstance(stream, PdfStream):
            return stream, ref
        return None

    def _build_cid_to_gid(self, cidfont: Any):
        """Return a ``cid -> gid`` callable for a CIDFontType2's CIDToGIDMap."""
        from .cos import PdfName, PdfStream

        ref = cidfont.mapping.get(PdfName("CIDToGIDMap"))
        mapping = self._resolve(ref)
        if isinstance(mapping, PdfStream):
            try:
                data = self._decode_cos_stream(mapping, ref)
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                data = b""

            def lookup(cid: int, _d: bytes = data):
                off = cid * 2
                if 0 <= off and off + 2 <= len(_d):
                    return (_d[off] << 8) | _d[off + 1]
                return None

            return lookup
        # /Identity (or absent) means glyph id equals CID.
        return lambda cid: cid

    def _collect_used_glyph_codes(self) -> dict:
        """Map embedded-font object numbers to the show-text operand bytes used."""
        usage: dict = {}
        visited: set = set()
        for i in range(len(self.pages)):
            page = self._get_page_dict(i)
            if page is None:
                continue
            resources = self._resolve_resources_cos(page)
            if resources is None:
                continue
            try:
                content = self.get_page_content(i)
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                continue
            self._scan_content_for_glyphs(content, resources, usage, visited, 0)
        return usage

    def _resolve_resources_cos(self, node: Any):
        """Resolve a page/XObject ``/Resources`` dict, walking inherited /Parent."""
        from .cos import PdfDictionary, PdfName

        seen: set[int] = set()
        current = node
        depth = 0
        while isinstance(current, PdfDictionary):
            depth += 1
            self._load_budget.check(
                depth,
                "max_nesting_depth",
                "inherited resource depth",
            )
            current_id = id(current)
            if current_id in seen:
                raise PdfParseException("Resource parent chain contains a cycle")
            seen.add(current_id)
            res = self._resolve(current.mapping.get(PdfName("Resources")))
            if isinstance(res, PdfDictionary):
                return res
            parent = current.mapping.get(PdfName("Parent"))
            if parent is None:
                break
            current = self._resolve(parent)
        return None

    def _scan_content_for_glyphs(
        self, content: bytes, resources: Any, usage: dict, visited: set, depth: int
    ) -> None:
        from .content_stream_parser import ContentStreamParser
        from .cos import PdfName

        font_dict = self._resolve(resources.mapping.get(PdfName("Font")))
        xobject_dict = self._resolve(resources.mapping.get(PdfName("XObject")))

        try:
            tokens = list(
                ContentStreamParser(
                    content,
                    {},
                    limits=self._load_limits,
                    budget=self._load_budget,
                )._tokenize()
            )
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return

        operands: list = []
        current_font: int | None = None
        for tok in tokens:
            is_operator = (
                isinstance(tok, str)
                and not tok.startswith("/")
                and tok not in ("<<", ">>")
            )
            if not is_operator:
                operands.append(tok)
                continue

            if tok == "Tf":
                name = None
                for operand in reversed(operands):
                    if isinstance(operand, str) and operand.startswith("/"):
                        name = operand[1:]
                        break
                current_font = self._font_resource_objnum(font_dict, name)
            elif tok in ("Tj", "'", '"') and current_font is not None:
                for operand in operands:
                    if isinstance(operand, (bytes, bytearray)):
                        usage.setdefault(current_font, set()).add(bytes(operand))
            elif tok == "TJ" and current_font is not None:
                for operand in operands:
                    if isinstance(operand, list):
                        for element in operand:
                            if isinstance(element, (bytes, bytearray)):
                                usage.setdefault(current_font, set()).add(
                                    bytes(element)
                                )
            elif tok == "Do" and depth < 4:
                for operand in operands:
                    if isinstance(operand, str) and operand.startswith("/"):
                        self._recurse_form_xobject(
                            operand[1:], xobject_dict, resources, usage, visited, depth
                        )
            operands = []

    def _font_resource_objnum(self, font_dict: Any, name: str | None):
        from .cos import PdfDictionary, PdfIndirectReference, PdfName

        if name is None or not isinstance(font_dict, PdfDictionary):
            return None
        ref = font_dict.mapping.get(PdfName(name))
        if isinstance(ref, PdfIndirectReference):
            return ref.object_number
        return None

    def _recurse_form_xobject(
        self,
        name: str,
        xobject_dict: Any,
        parent_resources: Any,
        usage: dict,
        visited: set,
        depth: int,
    ) -> None:
        from .cos import PdfDictionary, PdfIndirectReference, PdfName, PdfStream

        if not isinstance(xobject_dict, PdfDictionary):
            return
        ref = xobject_dict.mapping.get(PdfName(name))
        xobj = self._resolve(ref)
        if not isinstance(xobj, PdfStream):
            return
        if self._get_name(xobj.mapping.get(PdfName("Subtype"))) != "Form":
            return
        key = ref.object_number if isinstance(ref, PdfIndirectReference) else id(xobj)
        if key in visited:
            return
        visited.add(key)
        try:
            content = self._decode_cos_stream(xobj, ref)
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return
        sub_resources = self._resolve(xobj.mapping.get(PdfName("Resources")))
        if not isinstance(sub_resources, PdfDictionary):
            sub_resources = parent_resources
        self._scan_content_for_glyphs(content, sub_resources, usage, visited, depth + 1)

    def _link_duplicate_streams(self, allow_reuse_page_content: bool = True) -> None:
        """Point references at one canonical copy of each byte-identical stream.

        Two streams are duplicates when their dictionaries (excluding
        ``/Length``) and their raw content bytes match. The duplicate objects
        are repointed and removed. When *allow_reuse_page_content* is False,
        streams used as page ``/Contents`` are left untouched.
        """
        if self._cos_doc is None:
            return

        from .cos import (
            PdfArray,
            PdfDictionary,
            PdfIndirectReference,
            PdfName,
            PdfStream,
        )

        objects = self._cos_doc.objects

        # Optionally protect page-content streams from being shared.
        protected: set = set()
        if not allow_reuse_page_content:
            contents_key = PdfName("Contents")
            type_key = PdfName("Type")
            page_name = PdfName("Page")
            for obj in objects.values():
                if isinstance(obj, PdfDictionary) and obj.get(type_key) == page_name:
                    contents = obj.get(contents_key)
                    if isinstance(contents, PdfIndirectReference):
                        protected.add(contents.object_number)
                    elif isinstance(contents, PdfArray):
                        for item in contents.items:
                            if isinstance(item, PdfIndirectReference):
                                protected.add(item.object_number)

        length_name = PdfName("Length")

        def stream_key(stream: PdfStream):
            dict_sig = tuple(
                sorted(
                    (k.name, repr(v))
                    for k, v in stream.mapping.items()
                    if k != length_name
                )
            )
            return (dict_sig, hashlib.md5(stream.content).digest())

        canonical: dict = {}
        remap: dict = {}
        for obj_num in sorted(objects.keys()):
            obj = objects[obj_num]
            if not isinstance(obj, PdfStream) or obj_num in protected:
                continue
            key = stream_key(obj)
            if key in canonical:
                remap[obj_num] = canonical[key]
            else:
                canonical[key] = obj_num

        if not remap:
            return

        self._remap_references(remap)
        for dup_num in remap:
            objects.pop(dup_num, None)
        logger.info("Stream linking collapsed %d duplicate stream(s).", len(remap))

    def _remap_references(self, remap: dict) -> None:
        """Rewrite, in place, every indirect reference whose target is remapped."""
        if self._cos_doc is None or not remap:
            return

        from .cos import PdfArray, PdfDictionary, PdfIndirectReference

        seen: set = set()
        stack = list(self._cos_doc.objects.values())
        stack.extend(self._cos_doc.trailer.mapping.values())
        while stack:
            current = stack.pop()
            if isinstance(current, PdfIndirectReference):
                if current.object_number in remap:
                    current.object_number = remap[current.object_number]
                continue
            if isinstance(current, (PdfDictionary, PdfArray)):
                lit_id = id(current)
                if lit_id in seen:
                    continue
                seen.add(lit_id)
                if isinstance(current, PdfDictionary):
                    stack.extend(current.mapping.values())
                else:
                    stack.extend(current.items)

    def _prune_unused_streams(self) -> None:
        """Remove only unreachable stream objects (narrow garbage collection)."""
        if self._cos_doc is None:
            return
        from .cos import PdfStream

        reachable = self._reachable_object_ids()
        removed = 0
        for obj_num in list(self._cos_doc.objects.keys()):
            if obj_num in reachable:
                continue
            if isinstance(self._cos_doc.objects[obj_num], PdfStream):
                del self._cos_doc.objects[obj_num]
                removed += 1
        if removed:
            logger.info("Removed %d unused stream object(s).", removed)

    def compress_streams(
        self, *, include_fonts: bool = True, only_fix_missing_filter: bool = False
    ) -> None:
        """Compress uncompressed streams using FlateDecode.

        When *include_fonts* is False, embedded font programs
        (``/FontFile``/``/FontFile2``/``/FontFile3``) are left uncompressed.

        When *only_fix_missing_filter* is True, only streams that are already
        zlib-compressed but missing ``/Filter`` will get the filter added.
        Uncompressed streams will NOT be compressed. This is used during save
        to fix annotation appearance streams from loaded PDFs without re-compressing
        newly created content.
        """
        if not self._cos_doc:
            return

        from .cos import PdfDictionary, PdfIndirectReference, PdfName, PdfStream

        font_program_ids: set = set()
        if not include_fonts:
            font_keys = (
                PdfName("FontFile"),
                PdfName("FontFile2"),
                PdfName("FontFile3"),
            )
            for obj in self._cos_doc.objects.values():
                if isinstance(obj, PdfDictionary):
                    for fk in font_keys:
                        ref = obj.get(fk)
                        if isinstance(ref, PdfIndirectReference):
                            font_program_ids.add(ref.object_number)

        logger.info("Compressing PDF streams")
        filter_key = PdfName("Filter")
        length_key = PdfName("Length")
        flate_name = PdfName("FlateDecode")
        for obj_num, obj in self._cos_doc.objects.items():
            if not isinstance(obj, PdfStream) or obj_num in font_program_ids:
                continue
            # If already compressed with FlateDecode, nothing to do
            if filter_key in obj and obj[filter_key] == flate_name:
                continue
            # Check if stream is already compressed (zlib header like 0x78 0x9c or 0x48 0x89)
            # but missing /Filter - this is the bug we need to fix
            # Zlib header: CMF (bits 0-3 = CM 8 for deflate, bits 4-7 = CINFO)
            # FLG (check bits ensure (CMF*256+FLG) % 31 == 0)
            if len(obj.content) >= 2:
                cmf = obj.content[0]
                flg = obj.content[1]
                # Check if this is a zlib header: CM=8 (deflate) and valid check
                if (cmf & 0x0F) == 8 and (cmf * 256 + flg) % 31 == 0:
                    # Stream appears to be zlib-compressed but lacks /Filter
                    # Add /Filter /FlateDecode to fix the bug
                    obj[filter_key] = flate_name
                    obj[length_key] = len(obj.content)
                    continue
            # Only compress if not already compressed and not in "fix only" mode
            if only_fix_missing_filter:
                continue
            if filter_key in obj:
                continue
            try:
                compressed = zlib.compress(obj.content, 9)
            except (zlib.error, ValueError, TypeError) as exc:
                logger.warning(
                    "SimplePdf.compress_streams: skipped stream compression: %s",
                    exc,
                )
                continue
            # Only use compression if it actually reduces size
            if len(compressed) < len(obj.content):
                obj.content = compressed
                obj[filter_key] = flate_name
                obj[length_key] = len(obj.content)
        self._authored_font_cache.clear()

    def optimize_resources(
        self, options: OptimizationOptions | None = None
    ) -> None:
        """Optimize embedded resources (alias of :meth:`optimize`)."""
        self.optimize(options)

    def _flatten_appearance_matrix(
        self, form: Any, coords: list[float]
    ) -> tuple[float, float, float, float, float, float]:
        """Matrix mapping a form XObject's transformed /BBox onto the annot /Rect.

        Implements the appearance-placement step of ISO 32000-1 12.5.5: the form
        /BBox is transformed by the form /Matrix, and the resulting quadrilateral's
        bounding box is mapped (scale + translate) onto the annotation rectangle.
        The form's own /Matrix is re-applied by the ``Do`` operator, so this
        matrix is concatenated *before* drawing.
        """
        rx0, rx1 = min(coords[0], coords[2]), max(coords[0], coords[2])
        ry0, ry1 = min(coords[1], coords[3]), max(coords[1], coords[3])

        bbox = self._resolve(form.mapping.get(PdfName("BBox")))
        bvals = None
        if isinstance(bbox, PdfArray) and len(bbox.items) >= 4:
            try:
                bvals = [float(self._resolve(c).value) for c in bbox.items[:4]]
            except (AttributeError, ValueError):
                bvals = None
        if bvals is None:
            # No usable BBox: fall back to a pure translation onto the rect origin.
            return (1.0, 0.0, 0.0, 1.0, rx0, ry0)

        m = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
        matrix = self._resolve(form.mapping.get(PdfName("Matrix")))
        if isinstance(matrix, PdfArray) and len(matrix.items) >= 6:
            try:
                m = [float(self._resolve(c).value) for c in matrix.items[:6]]
            except (AttributeError, ValueError):
                m = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]

        bx0, by0, bx1, by1 = bvals
        corners = [(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)]
        txs = [m[0] * x + m[2] * y + m[4] for x, y in corners]
        tys = [m[1] * x + m[3] * y + m[5] for x, y in corners]
        tx0, tx1 = min(txs), max(txs)
        ty0, ty1 = min(tys), max(tys)
        tw, th = tx1 - tx0, ty1 - ty0
        sx = (rx1 - rx0) / tw if tw else 1.0
        sy = (ry1 - ry0) / th if th else 1.0
        return (sx, 0.0, 0.0, sy, rx0 - sx * tx0, ry0 - sy * ty0)

    def _need_appearances_requested(self) -> bool:
        """Whether the AcroForm's ``/NeedAppearances`` is ``true``."""
        if self._cos_doc is None:
            return False
        root = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            return False
        acro = self._resolve(root.mapping.get(PdfName("AcroForm")))
        if not isinstance(acro, PdfDictionary):
            return False
        flag = self._resolve(acro.mapping.get(PdfName("NeedAppearances")))
        return isinstance(flag, PdfBoolean) and bool(flag.value)

    def flatten(
        self,
        *,
        fields: bool | Iterable[str] = True,
        annotations: bool = True,
        pages: Iterable[int] | None = None,
        strict: bool = True,
    ) -> None:
        """Bake selected fields and annotations into page content."""
        from .flatten import flatten

        flatten(self, fields=fields, annotations=annotations, pages=pages, strict=strict)

    def get_form_fields(self) -> dict[str, dict[str, Any]]:
        """Extract all form fields with values and types."""
        self._ensure_not_disposed()
        if not self._cos_doc:
            return {}

        extractor = CosExtractor(
            self._cos_doc,
            b"",
            limits=self._load_limits,
            budget=self._load_budget,
        )
        return extractor.extract_form_fields()

    @staticmethod
    def _form_field_name_parts(name: str) -> list[str]:
        """Validate and split a fully qualified AcroForm field name."""
        if not isinstance(name, str):
            raise TypeError("Field name must be a string")
        if not name or "\x00" in name:
            raise PdfValidationException("Field name must be a non-empty text string")
        parts = name.split(".")
        if any(not part for part in parts):
            raise PdfValidationException(
                "Field name must not contain empty hierarchy components"
            )
        return parts

    @staticmethod
    def _form_state_name(value: Any, *, label: str, sanitize: bool = False) -> str:
        """Validate a value that will be serialized as a PDF appearance-state name.

        Parameters
        ----------
        value : Any
            The value to convert to a state name.
        label : str
            Label for error messages.
        sanitize : bool, default False
            If True, replace invalid characters with underscores instead of raising.
        """
        name = str(value)
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            if sanitize:
                # Replace invalid characters with underscores
                name = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
            elif name == "Off":
                raise PdfValidationException(
                    f"{label} must be a simple PDF name other than 'Off'"
                )
            else:
                raise PdfValidationException(
                    f"{label} must be a simple PDF name other than 'Off'"
                )
        return name

    def _ensure_acroform_for_authoring(self) -> tuple[PdfDictionary, PdfArray]:
        """Return a writable AcroForm dictionary and its root /Fields array."""
        self._ensure_cos()
        if self._cos_doc is None:
            raise AsposePdfException("COS document required for form authoring")
        root = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            raise PdfValidationException("Document catalog is missing")

        acro = self._resolve(root.mapping.get(PdfName("AcroForm")))
        if not isinstance(acro, PdfDictionary):
            acro = PdfDictionary({PdfName("Fields"): PdfArray([])})
            root.mapping[PdfName("AcroForm")] = self._cos_doc.register_object(acro)

        fields = self._resolve(acro.mapping.get(PdfName("Fields")))
        if not isinstance(fields, PdfArray):
            fields = PdfArray([])
            acro.mapping[PdfName("Fields")] = fields

        if not isinstance(self._resolve(acro.mapping.get(PdfName("DA"))), PdfString):
            acro.mapping[PdfName("DA")] = PdfString(b"/Helv 12 Tf 0 g")
        self._resolve_field_font("Helv", acro)
        acro.mapping[PdfName("NeedAppearances")] = PdfBoolean(False)
        return acro, fields

    def _field_partial_name(self, field: PdfDictionary) -> str | None:
        value = self._resolve(field.mapping.get(PdfName("T")))
        return decode_pdf_text_string(value) if isinstance(value, PdfString) else None

    def _find_named_field(
        self, fields: PdfArray, partial_name: str
    ) -> tuple[Any, PdfDictionary] | None:
        for field_ref in fields.items:
            field = self._resolve(field_ref)
            if (
                isinstance(field, PdfDictionary)
                and self._field_partial_name(field) == partial_name
            ):
                return field_ref, field
        return None

    def _ensure_form_parent_path(
        self, root_fields: PdfArray, parts: Sequence[str]
    ) -> tuple[PdfIndirectReference | None, PdfArray]:
        """Create non-terminal parent fields for the requested name path."""
        if self._cos_doc is None:
            raise AsposePdfException("COS document required for form authoring")
        siblings = root_fields
        parent_ref: PdfIndirectReference | None = None
        for part in parts:
            found = self._find_named_field(siblings, part)
            if found is not None:
                found_ref, parent = found
                if PdfName("FT") in parent.mapping or PdfName("Rect") in parent.mapping:
                    raise PdfValidationException(
                        f"Field hierarchy conflicts with existing field '{part}'"
                    )
                kids = self._resolve(parent.mapping.get(PdfName("Kids")))
                if not isinstance(kids, PdfArray):
                    kids = PdfArray([])
                    parent.mapping[PdfName("Kids")] = kids
                if not isinstance(found_ref, PdfIndirectReference):
                    found_ref = self._cos_doc.register_object(parent)
                parent_ref = found_ref
                siblings = kids
                continue

            parent = PdfDictionary(
                {
                    PdfName("T"): _pdf_text_string(part),
                    PdfName("Kids"): PdfArray([]),
                }
            )
            if parent_ref is not None:
                parent.mapping[PdfName("Parent")] = parent_ref
            parent_ref = self._cos_doc.register_object(parent)
            siblings.items.append(parent_ref)
            siblings = parent.mapping[PdfName("Kids")]
        return parent_ref, siblings

    def _form_widget_page(
        self, page_index: Any, rect: Any, *, allow_empty: bool = False
    ) -> tuple[PdfDictionary, PdfIndirectReference, tuple[float, float, float, float]]:
        if isinstance(page_index, bool) or not isinstance(page_index, int):
            raise TypeError("Page index must be an integer")
        self._validate_page_index(page_index)
        # Convert Rectangle objects to tuple for compatibility with Aspose.PDF for Python via .NET
        if rect is not None:
            from aspose_pdf.forms import Rectangle
            if isinstance(rect, Rectangle):
                # Rectangle stores (x, y, width, height) but library uses (x0, y0, x1, y1)
                rect = (rect.x, rect.y, rect.x + rect.width, rect.y + rect.height)
        if (
            not isinstance(rect, (list, tuple))
            or len(rect) != 4
            or any(isinstance(value, bool) for value in rect)
        ):
            raise PdfValidationException("Field rectangle must contain four numbers")
        try:
            coords = tuple(float(value) for value in rect)
        except (TypeError, ValueError) as exc:
            raise PdfValidationException(
                "Field rectangle must contain four numbers"
            ) from exc
        if not all(math.isfinite(value) for value in coords):
            raise PdfValidationException("Field rectangle values must be finite")
        if coords[2] < coords[0] or coords[3] < coords[1]:
            raise PdfValidationException("Field rectangle must not be inverted")
        if not allow_empty and (coords[2] == coords[0] or coords[3] == coords[1]):
            raise PdfValidationException("Field rectangle must have positive dimensions")

        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            raise PdfValidationException("Page dictionary is missing")
        self._ensure_page_cache()
        page_ref = self._cos_doc.reference(self._page_refs[page_index])
        return page, page_ref, coords

    @staticmethod
    def _choice_option_to_cos(option: Any) -> Any:
        if isinstance(option, str):
            return _pdf_text_string(option)
        if (
            isinstance(option, (list, tuple))
            and len(option) == 2
            and all(isinstance(value, str) for value in option)
        ):
            return PdfArray([_pdf_text_string(option[0]), _pdf_text_string(option[1])])
        raise PdfValidationException(
            "Choice options must be strings or (export_value, display_value) pairs"
        )

    # ISO 32000-1 table 234 (/SV /Ff): 1-based bit positions Filter=1,
    # SubFilter=2, V=3, Reasons=4, LegalAttestation=5, AddRevInfo=6,
    # DigestMethod=7. A set bit makes that entry a requirement, not a hint.
    # ISO 32000-1 table 234: the /Ff bit that makes each /SV entry binding.
    # /MDP has no bit of its own -- it always binds.
    _SEED_REQUIRED_BITS: ClassVar[dict[str, int]] = {
        "filter": 1 << 0,
        "sub_filter": 1 << 1,
        "v": 1 << 2,
        "reasons": 1 << 3,
        "legal_attestation": 1 << 4,
        "add_rev_info": 1 << 5,
        "digest_method": 1 << 6,
        "lock_document": 1 << 7,
        "appearance_filter": 1 << 8,
    }
    _SEED_LOCK_DOCUMENT: ClassVar[frozenset[str]] = frozenset(
        {"true", "false", "auto"}
    )

    def _signature_seed_value_cos(self, spec: Mapping[str, Any]) -> PdfDictionary:
        """Build a signature field's ``/SV`` seed value dictionary.

        Recognised keys: ``filter``, ``sub_filter`` (a sequence of names),
        ``digest_method`` (a sequence of names), ``reasons`` (a sequence of
        text strings), ``v`` (the handler version a signer must implement),
        ``legal_attestation`` (a sequence of text strings), ``add_rev_info``,
        ``lock_document`` (``true``/``false``/``auto``), ``appearance_filter``,
        ``mdp`` (``{"p": 0-3}``, which binds whether or not it is listed as
        required), ``timestamp`` (``{"url": ..., "required": bool}``) and
        ``required`` (a subset of the above whose constraints a signer must
        honour rather than merely prefer).
        """
        if not isinstance(spec, Mapping):
            raise TypeError("seed_value must be a mapping")
        unknown = set(spec) - {
            "filter", "sub_filter", "digest_method", "reasons", "required",
            "v", "legal_attestation", "add_rev_info", "lock_document",
            "appearance_filter", "mdp", "timestamp",
        }
        if unknown:
            raise PdfValidationException(
                f"Unknown seed value entries: {sorted(unknown)}"
            )

        sv: dict[PdfName, Any] = {PdfName("Type"): PdfName("SV")}
        filter_name = spec.get("filter")
        if filter_name is not None:
            sv[PdfName("Filter")] = PdfName(str(filter_name))
        for key, entry in (("sub_filter", "SubFilter"), ("digest_method", "DigestMethod")):
            values = spec.get(key)
            if values is None:
                continue
            if isinstance(values, str) or not isinstance(values, Sequence):
                raise PdfValidationException(f"seed value '{key}' must be a sequence")
            if not values:
                raise PdfValidationException(f"seed value '{key}' must not be empty")
            sv[PdfName(entry)] = PdfArray([PdfName(str(item)) for item in values])
        reasons = spec.get("reasons")
        if reasons is not None:
            if isinstance(reasons, str) or not isinstance(reasons, Sequence):
                raise PdfValidationException("seed value 'reasons' must be a sequence")
            if not reasons:
                raise PdfValidationException("seed value 'reasons' must not be empty")
            sv[PdfName("Reasons")] = PdfArray(
                [_pdf_text_string(str(item)) for item in reasons]
            )

        version = spec.get("v")
        if version is not None:
            if isinstance(version, bool) or not isinstance(version, int):
                raise PdfValidationException("seed value 'v' must be an integer")
            sv[PdfName("V")] = PdfNumber(version)
        attestation = spec.get("legal_attestation")
        if attestation is not None:
            if isinstance(attestation, str) or not isinstance(attestation, Sequence):
                raise PdfValidationException(
                    "seed value 'legal_attestation' must be a sequence"
                )
            sv[PdfName("LegalAttestation")] = PdfArray(
                [_pdf_text_string(str(item)) for item in attestation]
            )
        add_rev_info = spec.get("add_rev_info")
        if add_rev_info is not None:
            sv[PdfName("AddRevInfo")] = PdfBoolean(bool(add_rev_info))
        lock_document = spec.get("lock_document")
        if lock_document is not None:
            setting = str(lock_document)
            if setting not in self._SEED_LOCK_DOCUMENT:
                raise PdfValidationException(
                    "seed value 'lock_document' must be true, false or auto"
                )
            sv[PdfName("LockDocument")] = PdfName(setting)
        appearance = spec.get("appearance_filter")
        if appearance is not None:
            sv[PdfName("AppearanceFilter")] = _pdf_text_string(str(appearance))
        mdp = spec.get("mdp")
        if mdp is not None:
            if not isinstance(mdp, Mapping):
                raise TypeError("seed value 'mdp' must be a mapping")
            p = mdp.get("p")
            if isinstance(p, bool) or not isinstance(p, int) or not 0 <= p <= 3:
                raise PdfValidationException("seed value 'mdp' needs 'p' in 0..3")
            sv[PdfName("MDP")] = PdfDictionary({PdfName("P"): PdfNumber(p)})
        timestamp = spec.get("timestamp")
        if timestamp is not None:
            if not isinstance(timestamp, Mapping):
                raise TypeError("seed value 'timestamp' must be a mapping")
            unknown_ts = set(timestamp) - {"url", "required"}
            if unknown_ts:
                raise PdfValidationException(
                    f"Unknown seed value timestamp entries: {sorted(unknown_ts)}"
                )
            entry: dict[PdfName, Any] = {}
            url = timestamp.get("url")
            if url is not None:
                entry[PdfName("URL")] = _pdf_text_string(str(url))
            if timestamp.get("required"):
                entry[PdfName("Ff")] = PdfNumber(1)
            if not entry:
                raise PdfValidationException(
                    "seed value 'timestamp' needs a 'url' or 'required'"
                )
            sv[PdfName("TimeStamp")] = PdfDictionary(entry)

        required = spec.get("required") or ()
        if isinstance(required, str) or not isinstance(required, Sequence):
            raise PdfValidationException("seed value 'required' must be a sequence")
        flags = 0
        for key in required:
            bit = self._SEED_REQUIRED_BITS.get(str(key))
            if bit is None:
                raise PdfValidationException(
                    f"Cannot mark unknown seed value entry as required: {key!r}"
                )
            if str(key) not in spec:
                raise PdfValidationException(
                    f"Seed value entry {key!r} is required but not supplied"
                )
            flags |= bit
        if flags:
            sv[PdfName("Ff")] = PdfNumber(flags)
        return PdfDictionary(sv)

    def _signature_field_lock_cos(self, spec: Mapping[str, Any]) -> PdfDictionary:
        """Build a signature field's ``/Lock`` dictionary (ISO 32000-1 12.7.4.5).

        ``action`` is ``All``, ``Include`` or ``Exclude``; the latter two name
        the affected fields in ``fields``. Signing turns this into a FieldMDP
        transform so a verifier can enforce it.
        """
        if not isinstance(spec, Mapping):
            raise TypeError("field_lock must be a mapping")
        unknown = set(spec) - {"action", "fields"}
        if unknown:
            raise PdfValidationException(
                f"Unknown field lock entries: {sorted(unknown)}"
            )
        action = str(spec.get("action", "All"))
        if action not in ("All", "Include", "Exclude"):
            raise PdfValidationException(
                "Field lock action must be 'All', 'Include', or 'Exclude'"
            )
        lock: dict[PdfName, Any] = {
            PdfName("Type"): PdfName("SigFieldLock"),
            PdfName("Action"): PdfName(action),
        }
        names = spec.get("fields")
        if action == "All":
            if names:
                raise PdfValidationException(
                    "Field lock action 'All' does not take a field list"
                )
        else:
            if isinstance(names, str) or not isinstance(names, Sequence) or not names:
                raise PdfValidationException(
                    f"Field lock action {action!r} requires a non-empty 'fields' list"
                )
            lock[PdfName("Fields")] = PdfArray(
                [_pdf_text_string(str(item)) for item in names]
            )
        return PdfDictionary(lock)

    def create_form_field(
        self,
        name: str,
        field_type: str,
        widgets: Sequence[dict[str, Any]],
        *,
        value: Any = None,
        flags: int = 0,
        options: Sequence[Any] | None = None,
        top_index: int = 0,
        default_appearance: str | None = None,
        alignment: int = 0,
        caption: str = "",
        on_value: str = "Yes",
        action: Any = None,
        border_color: Any = None,
        background: Any = None,
        border_width: float | None = None,
        border_style: Any = None,
        rotation: int | None = None,
        font: Any = None,
        icon: bytes | None = None,
        seed_value: Mapping[str, Any] | None = None,
        field_lock: Mapping[str, Any] | None = None,
    ) -> None:
        """Create a terminal AcroForm field and its widget annotations."""
        self._ensure_not_disposed()
        supported = {
            "text", "checkbox", "radio", "listbox", "combobox", "pushbutton",
            "signature",
        }
        if field_type not in supported:
            raise PdfValidationException(f"Unsupported form field type: {field_type}")
        parts = self._form_field_name_parts(name)
        if not widgets:
            raise PdfValidationException("At least one field widget is required")
        if alignment not in (0, 1, 2):
            raise PdfValidationException("Field alignment must be 0, 1, or 2")
        if isinstance(flags, bool) or not isinstance(flags, int) or flags < 0:
            raise PdfValidationException("Field flags must be a non-negative integer")

        prepared_widgets = []
        for spec in widgets:
            if not isinstance(spec, dict):
                raise TypeError("Widget specifications must be dictionaries")
            page, page_ref, rect = self._form_widget_page(
                spec.get("page_index"),
                spec.get("rect"),
                # A zero-size widget is how a signature says "invisible"
                # (ISO 32000-1 12.7.4.5); for every other field it is a mistake.
                allow_empty=field_type == "signature",
            )
            prepared_widgets.append((spec, page, page_ref, rect))

        radio_states: list[str] = []
        if field_type == "radio":
            for spec, _page, _page_ref, _rect in prepared_widgets:
                radio_states.append(
                    self._form_state_name(spec.get("export_value"), label="Radio value", sanitize=True)
                )
            if len(set(radio_states)) != len(radio_states):
                raise PdfValidationException("Radio values must be unique")
            # Compare sanitized values
            value_state = self._form_state_name(value, label="Radio value", sanitize=True) if value is not None else None
            if value_state is not None and value_state not in radio_states:
                raise PdfValidationException("Selected radio value is not one of the options")
        if field_type == "checkbox":
            on_value = self._form_state_name(on_value, label="Checkbox on_value")

        choice_options = list(options or [])
        option_cos = [self._choice_option_to_cos(item) for item in choice_options]
        if field_type in ("listbox", "combobox") and not option_cos:
            raise PdfValidationException("Choice fields require at least one option")
        if field_type == "listbox":
            validate_top_index(top_index, len(choice_options))
        elif top_index != 0:
            raise PdfValidationException("top_index applies only to listbox fields")

        existing = self.get_form_fields()
        if name in existing:
            raise PdfValidationException(f"Form field '{name}' already exists")
        acro, root_fields = self._ensure_acroform_for_authoring()
        if self._cos_doc is None:
            raise AsposePdfException("COS document required for form authoring")
        parent_ref, siblings = self._ensure_form_parent_path(root_fields, parts[:-1])
        if self._find_named_field(siblings, parts[-1]) is not None:
            raise PdfValidationException(f"Form field '{name}' already exists")

        # An embedded Type0 (CID) field font: register it in /DR, point /DA at
        # it, and bake a CID-encoded /AP so non-Latin values render.
        type0_field_name = None
        type0_field_ref = None
        type0_field_size = 12.0
        type0_field_resource = None
        authored_field_font = None
        if font is not None and field_type == "text":
            from .field_appearance import parse_default_appearance
            from .font_authoring import prepare_authored_font

            authored_field_font = prepare_authored_font(font, limits=self._load_limits)
            type0_field_name, type0_field_ref, type0_field_resource = (
                self._embed_type0_dr_font(acro, authored_field_font)
            )
            _n, parsed_size, _c = parse_default_appearance(
                default_appearance or "/Helv 12 Tf 0 g"
            )
            type0_field_size = parsed_size or 12.0
            default_appearance = f"/{type0_field_name} {type0_field_size:g} Tf 0 g"

        ft_name = {
            "checkbox": "Btn",
            "radio": "Btn",
            "pushbutton": "Btn",
            "listbox": "Ch",
            "combobox": "Ch",
            "signature": "Sig",
        }.get(field_type, "Tx")
        field_map: dict[PdfName, Any] = {
            PdfName("FT"): PdfName(ft_name),
            PdfName("T"): _pdf_text_string(parts[-1]),
            PdfName("Ff"): PdfNumber(flags),
        }
        if parent_ref is not None:
            field_map[PdfName("Parent")] = parent_ref
        if field_type in ("text", "listbox", "combobox"):
            da = default_appearance or "/Helv 12 Tf 0 g"
            field_map[PdfName("DA")] = PdfString(da.encode("ascii"))
            field_map[PdfName("Q")] = PdfNumber(alignment)
        if option_cos:
            field_map[PdfName("Opt")] = PdfArray(option_cos)
            if field_type == "listbox":
                field_map[PdfName("TI")] = PdfNumber(top_index)
            if field_type == "listbox" and isinstance(value, (list, tuple)):
                export_values = [
                    item if isinstance(item, str) else item[0]
                    for item in choice_options
                ]
                selected_indices = sorted(
                    export_values.index(str(item))
                    for item in value
                    if str(item) in export_values
                )
                field_map[PdfName("I")] = PdfArray(
                    [PdfNumber(index) for index in selected_indices]
                )

        if field_type == "checkbox":
            state = on_value if bool(value) else "Off"
            field_map[PdfName("V")] = PdfName(state)
            field_map[PdfName("DV")] = PdfName(state)
        elif field_type == "radio":
            state = str(value) if value is not None else "Off"
            field_map[PdfName("V")] = PdfName(state)
            field_map[PdfName("DV")] = PdfName(state)
        elif field_type not in ("pushbutton", "signature") and not (
            field_type in ("listbox", "combobox") and value is None
        ):
            if isinstance(value, (list, tuple)):
                pdf_value = PdfArray([_pdf_text_string(item) for item in value])
            else:
                pdf_value = _pdf_text_string("" if value is None else value)
            field_map[PdfName("V")] = pdf_value
            field_map[PdfName("DV")] = pdf_value

        if seed_value is not None:
            if field_type != "signature":
                raise PdfValidationException(
                    "A seed value applies to signature fields only"
                )
            field_map[PdfName("SV")] = self._signature_seed_value_cos(seed_value)
        if field_lock is not None:
            if field_type != "signature":
                raise PdfValidationException(
                    "A field lock applies to signature fields only"
                )
            field_map[PdfName("Lock")] = self._signature_field_lock_cos(field_lock)

        field = PdfDictionary(field_map)
        field_ref = self._cos_doc.register_object(field)
        siblings.items.append(field_ref)

        kid_refs = []
        for index, (spec, page, page_ref, rect) in enumerate(prepared_widgets):
            mk_map: dict[PdfName, Any] = {
                PdfName("BC"): PdfArray([PdfNumber(0)]),
                PdfName("BG"): PdfArray(
                    [
                        PdfNumber(
                            0.95
                            if field_type in ("checkbox", "radio", "pushbutton")
                            else 1
                        )
                    ]
                ),
            }
            # The appearance characteristics every field takes, not only a push
            # button: a border colour, a background, and the border's width and
            # style. The defaults are what this has always written, so a field
            # that asks for none of them comes out byte for byte as before.
            from .content_authoring import normalize_color

            if border_color is not None:
                mk_map[PdfName("BC")] = PdfArray(
                    [PdfNumber(float(c)) for c in normalize_color(border_color)]
                )
            if background is not None:
                mk_map[PdfName("BG")] = PdfArray(
                    [PdfNumber(float(c)) for c in normalize_color(background)]
                )
            if rotation is not None:
                degrees = int(rotation)
                if degrees % 90 != 0:
                    raise PdfValidationException(
                        "A widget's rotation is a multiple of 90 degrees (/MK /R)."
                    )
                mk_map[PdfName("R")] = PdfNumber(degrees % 360)
            widget_map: dict[PdfName, Any] = {
                PdfName("Type"): PdfName("Annot"),
                PdfName("Subtype"): PdfName("Widget"),
                PdfName("Rect"): PdfArray([PdfNumber(coord) for coord in rect]),
                PdfName("P"): page_ref,
                PdfName("Parent"): field_ref,
                PdfName("F"): PdfNumber(4),
                PdfName("BS"): PdfDictionary(
                    {PdfName("W"): PdfNumber(1), PdfName("S"): PdfName("S")}
                ),
            }
            if border_width is not None or border_style is not None:
                bs_map = {PdfName("W"): PdfNumber(1), PdfName("S"): PdfName("S")}
                if border_width is not None:
                    width = float(border_width)
                    if width < 0:
                        raise PdfValidationException(
                            "A border width cannot be negative."
                        )
                    bs_map[PdfName("W")] = PdfNumber(width)
                if border_style is not None:
                    bs_map[PdfName("S")] = PdfName(_border_style_letter(border_style))
                widget_map[PdfName("BS")] = PdfDictionary(bs_map)
            if field_type == "checkbox":
                widget_map[PdfName("AS")] = PdfName(on_value)
                mk_map[PdfName("CA")] = PdfString(b"4")
            elif field_type == "radio":
                widget_map[PdfName("AS")] = PdfName(radio_states[index])
            elif field_type == "pushbutton":
                mk_map[PdfName("CA")] = _pdf_text_string(caption)
                widget_map[PdfName("H")] = PdfName("P")
                if action is not None:
                    widget_map[PdfName("A")] = self._widget_action_cos(action)
                if icon is not None:
                    icon_ref, _icon_w, _icon_h = self._build_button_icon(icon)
                    mk_map[PdfName("I")] = icon_ref
                    # Proportional, always-scale, centred — the /IF default,
                    # written out so a viewer that re-renders agrees with the
                    # appearance baked below.
                    mk_map[PdfName("IF")] = PdfDictionary(
                        {
                            PdfName("SW"): PdfName("A"),
                            PdfName("S"): PdfName("P"),
                            PdfName("A"): PdfArray(
                                [PdfNumber(0.5), PdfNumber(0.5)]
                            ),
                        }
                    )
                    # /TP: 1 = icon only, 2 = caption below the icon.
                    mk_map[PdfName("TP")] = PdfNumber(2 if caption else 1)
            widget_map[PdfName("MK")] = PdfDictionary(mk_map)
            if authored_field_font is not None:
                encoded = (
                    authored_field_font.encode(str(value)) if value else b""
                )
                widget_map[PdfName("AP")] = self._build_type0_field_appearance(
                    rect,
                    type0_field_name,
                    type0_field_size,
                    encoded,
                    type0_field_ref,
                    PdfDictionary(widget_map),
                )

            widget_ref = self._cos_doc.register_object(PdfDictionary(widget_map))
            kid_refs.append(widget_ref)
            annots = self._resolve(page.mapping.get(PdfName("Annots")))
            if not isinstance(annots, PdfArray):
                annots = PdfArray([])
                page.mapping[PdfName("Annots")] = annots
            annots.items.append(widget_ref)
        field.mapping[PdfName("Kids")] = PdfArray(kid_refs)

        if type0_field_resource is not None:
            # The embedded program, /W and /CIDToGIDMap were written before the
            # value was encoded, so they describe a font with no glyphs. Rewrite
            # them now that every widget has asked for its CIDs.
            self._refresh_authored_font_resource(type0_field_resource)

        inherited = self._acroform_inherited(acro)
        self._gen_field_appearance_rec(field_ref, inherited, acro)
        acro.mapping[PdfName("NeedAppearances")] = PdfBoolean(False)

        if field_type == "signature":
            # The catalog must advertise that a signature field exists (ISO
            # 32000-1 SigFlags bit 1). Preserve any bits already present (e.g.
            # AppendOnly from an existing signature) and only add SignaturesExist.
            existing_flags = self._resolve(acro.mapping.get(PdfName("SigFlags")))
            flags_val = (
                int(existing_flags.value)
                if isinstance(existing_flags, PdfNumber)
                else 0
            )
            acro.mapping[PdfName("SigFlags")] = PdfNumber(flags_val | 1)

    def remove_form_field(self, name: str) -> bool:
        """Remove one terminal field and its widget annotations."""
        self._ensure_not_disposed()
        parts = self._form_field_name_parts(name)
        if self._cos_doc is None:
            return False
        root = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            return False
        acro = self._resolve(root.mapping.get(PdfName("AcroForm")))
        if not isinstance(acro, PdfDictionary):
            return False
        fields = self._resolve(acro.mapping.get(PdfName("Fields")))
        if not isinstance(fields, PdfArray):
            return False

        widget_numbers: set[int] = set()
        widget_objects: set[int] = set()
        removed = self._remove_form_field_rec(
            fields, parts, widget_numbers, widget_objects
        )
        if not removed:
            return False

        for page_index in range(len(self.pages)):
            page = self._get_page_dict(page_index)
            if not isinstance(page, PdfDictionary):
                continue
            annots = self._resolve(page.mapping.get(PdfName("Annots")))
            if not isinstance(annots, PdfArray):
                continue
            kept = []
            for annot_ref in annots.items:
                annot = self._resolve(annot_ref)
                obj_num = (
                    annot_ref.object_number
                    if isinstance(annot_ref, PdfIndirectReference)
                    else None
                )
                if obj_num in widget_numbers or id(annot) in widget_objects:
                    continue
                kept.append(annot_ref)
            annots.items[:] = kept

        if not fields.items:
            root.mapping.pop(PdfName("AcroForm"), None)
        return True

    def _remove_form_field_rec(
        self,
        fields: PdfArray,
        parts: Sequence[str],
        widget_numbers: set[int],
        widget_objects: set[int],
    ) -> bool:
        for index, field_ref in enumerate(list(fields.items)):
            field = self._resolve(field_ref)
            if not isinstance(field, PdfDictionary):
                continue
            if self._field_partial_name(field) != parts[0]:
                continue
            if len(parts) == 1:
                self._collect_form_widgets(
                    field_ref, field, widget_numbers, widget_objects
                )
                fields.items.pop(index)
                return True
            kids = self._resolve(field.mapping.get(PdfName("Kids")))
            if not isinstance(kids, PdfArray):
                return False
            removed = self._remove_form_field_rec(
                kids, parts[1:], widget_numbers, widget_objects
            )
            if removed and not kids.items and PdfName("FT") not in field.mapping:
                fields.items.pop(index)
            return removed
        return False

    def _collect_form_widgets(
        self,
        field_ref: Any,
        field: PdfDictionary,
        widget_numbers: set[int],
        widget_objects: set[int],
    ) -> None:
        if PdfName("Rect") in field.mapping:
            if isinstance(field_ref, PdfIndirectReference):
                widget_numbers.add(field_ref.object_number)
            widget_objects.add(id(field))
        kids = self._resolve(field.mapping.get(PdfName("Kids")))
        if not isinstance(kids, PdfArray):
            return
        for kid_ref in kids.items:
            kid = self._resolve(kid_ref)
            if not isinstance(kid, PdfDictionary):
                continue
            if isinstance(kid_ref, PdfIndirectReference):
                widget_numbers.add(kid_ref.object_number)
            widget_objects.add(id(kid))

    @staticmethod
    def _painted_color(painted: list[Any], rect: tuple[float, float, float, float]):
        """The colour of the smallest painted text box the match sits inside."""
        x = (rect[0] + rect[2]) / 2.0
        y = (rect[1] + rect[3]) / 2.0
        best = None
        for element in painted:
            if not (element.llx <= x <= element.urx and element.lly <= y <= element.ury):
                continue
            area = (element.urx - element.llx) * (element.ury - element.lly)
            if best is None or area < best[0]:
                best = (area, element)
        if best is None:
            return None
        element = best[1]
        return element.fill_color if element.fill_color is not None else element.stroke_color

    def locate_text(
        self,
        page_index: int,
        search: str | re.Pattern[str],
        *,
        case_sensitive: bool = True,
        max_count: int = 0,
    ) -> list[Any]:
        """Where *search* appears on a page: box, quads, font, size and colour.

        The matches are the ones :meth:`redact_text` would remove -- the same
        walker, decoding and span alignment -- so a run whose pen cannot be
        tracked yields nothing rather than a guess. The colour is the painted
        colour of the text element the match sits in, resolved through its
        colour space by the graphics absorber.
        """
        from dataclasses import replace

        from .graphics_absorb import absorb_page_graphics
        from .text_locate import locate_text

        self._ensure_not_disposed()
        self._validate_page_index(page_index)
        if not search:
            return []  # every position matches an empty string; none is a place
        found = locate_text(
            self.get_page_content(page_index),
            search,
            self._build_simple_font_metrics(page_index),
            case_sensitive=case_sensitive,
            max_count=max_count,
            limits=self._load_limits,
            budget=self._load_budget,
        )
        if not found:
            return []
        painted = [
            element
            for element in absorb_page_graphics(self, page_index)
            if element.kind == "text"
        ]
        return [
            replace(item, color=self._painted_color(painted, item.rect)) for item in found
        ]

    # -- field appearance characteristics and actions (12.5.6.19, 12.6.3) ---

    def _field_and_widgets(
        self, name: str
    ) -> tuple[PdfDictionary, list[PdfDictionary]]:
        """The field dictionary *name* names, and the widgets that show it.

        A terminal field either carries its own widget -- the merged form, where
        one dictionary is both -- or has ``/Kids`` that are the widget
        annotations. Both shapes are legal (12.7.3.1) and both are returned the
        same way: the field, and the dictionaries a viewer draws.
        """
        self._ensure_not_disposed()
        if self._cos_doc is None:
            raise AsposePdfException("No document loaded")
        for field_name, candidate in self._iter_form_fields():
            if field_name != name:
                continue
            kids = self._resolve(candidate.mapping.get(PdfName("Kids")))
            widgets: list[PdfDictionary] = []
            if isinstance(kids, PdfArray):
                for kid in kids.items:
                    widget = self._resolve(kid)
                    if isinstance(widget, PdfDictionary) and (
                        self._get_name(widget.mapping.get(PdfName("Subtype")))
                        == "Widget"
                        or PdfName("Rect") in widget.mapping
                    ):
                        widgets.append(widget)
            if not widgets and PdfName("Rect") in candidate.mapping:
                widgets = [candidate]
            return candidate, widgets
        raise PdfValidationException(f"Form field '{name}' does not exist")

    @staticmethod
    def _mk_dict(widget: PdfDictionary, *, create: bool) -> PdfDictionary | None:
        """A widget's ``/MK`` appearance characteristics, made if asked for."""
        existing = widget.mapping.get(PdfName("MK"))
        if isinstance(existing, PdfDictionary):
            return existing
        if not create:
            return None
        made = PdfDictionary()
        widget.mapping[PdfName("MK")] = made
        return made

    def set_field_appearance(
        self,
        name: str,
        *,
        border_color: Any = _UNSET,
        background_color: Any = _UNSET,
        border_width: Any = _UNSET,
        border_style: Any = _UNSET,
        rotation: Any = _UNSET,
        text_color: Any = _UNSET,
        font_size: Any = _UNSET,
        font_name: Any = _UNSET,
    ) -> None:
        """Set how a field's widgets look: ``/MK``, ``/BS``, ``/R`` and ``/DA``.

        Only what is passed is touched, so setting the background keeps the
        border. ``None`` removes an entry, which is what makes a field borderless
        or transparent again. The appearance streams are **not** rebuilt here --
        ``generate_field_appearances`` does that, and a caller setting several
        things wants one rebuild rather than one per entry.
        """
        from .content_authoring import normalize_color

        field, widgets = self._field_and_widgets(name)
        if not widgets:
            raise PdfValidationException(
                f"Form field '{name}' has no widget to give an appearance to"
            )
        for widget in widgets:
            for key, value in (("BC", border_color), ("BG", background_color)):
                if value is _UNSET:
                    continue
                mk = self._mk_dict(widget, create=value is not None)
                if value is None:
                    if mk is not None:
                        mk.mapping.pop(PdfName(key), None)
                        if not mk.mapping:
                            widget.mapping.pop(PdfName("MK"), None)
                    continue
                mk.mapping[PdfName(key)] = PdfArray(
                    [PdfNumber(float(channel)) for channel in normalize_color(value)]
                )
            if rotation is not _UNSET:
                mk = self._mk_dict(widget, create=rotation is not None)
                if rotation is None:
                    if mk is not None:
                        mk.mapping.pop(PdfName("R"), None)
                        if not mk.mapping:
                            widget.mapping.pop(PdfName("MK"), None)
                else:
                    degrees = int(rotation)
                    if degrees % 90 != 0:
                        raise PdfValidationException(
                            "A widget's rotation is a multiple of 90 degrees (/MK /R)."
                        )
                    mk.mapping[PdfName("R")] = PdfNumber(degrees % 360)
            if border_width is not _UNSET or border_style is not _UNSET:
                self._set_widget_border(widget, border_width, border_style)
        if text_color is not _UNSET or font_size is not _UNSET or font_name is not _UNSET:
            self._set_field_default_appearance(field, text_color, font_size, font_name)

    def _set_widget_border(
        self, widget: PdfDictionary, width: Any, style: Any
    ) -> None:
        """Change a widget's ``/BS`` entries, leaving the ones not named alone."""
        bs = self._resolve(widget.mapping.get(PdfName("BS")))
        if not isinstance(bs, PdfDictionary):
            bs = PdfDictionary()
        else:
            bs = PdfDictionary(dict(bs.mapping))
        if width is not _UNSET:
            if width is None:
                bs.mapping.pop(PdfName("W"), None)
            else:
                value = float(width)
                if value < 0:
                    raise PdfValidationException("A border width cannot be negative.")
                bs.mapping[PdfName("W")] = PdfNumber(value)
        if style is not _UNSET:
            if style is None:
                bs.mapping.pop(PdfName("S"), None)
            else:
                bs.mapping[PdfName("S")] = PdfName(_border_style_letter(style))
        if bs.mapping:
            widget.mapping[PdfName("BS")] = bs
        else:
            widget.mapping.pop(PdfName("BS"), None)

    def _set_field_default_appearance(
        self, field: PdfDictionary, text_color: Any, font_size: Any, font_name: Any = _UNSET
    ) -> None:
        """Rewrite a field's ``/DA``, keeping the part that was not asked about."""
        from .content_authoring import color_operator
        from .field_appearance import parse_default_appearance

        current = self._resolve(field.mapping.get(PdfName("DA")))
        text = (
            decode_pdf_text_string(current) if isinstance(current, PdfString) else ""
        )
        resource, size, _color = parse_default_appearance(text or "/Helv 12 Tf 0 g")
        resource = resource or "Helv"
        # Update font name if provided
        if font_name is not _UNSET:
            if font_name is None:
                resource = "Helv"
            else:
                resource = str(font_name)
        if font_size is not _UNSET:
            if font_size is None:
                size = 0.0
            else:
                size = float(font_size)
                if size < 0 or not math.isfinite(size):
                    raise PdfValidationException(
                        "A field's font size is 0 (auto) or above."
                    )
        size = 0.0 if size is None else float(size)
        if text_color is _UNSET:
            # Keep whatever colour operator the string already ends with.
            colour = _default_appearance_colour(text) or "0 g"
        elif text_color is None:
            colour = "0 g"
        else:
            colour = color_operator(text_color, stroking=False)
        field.mapping[PdfName("DA")] = PdfString(
            f"/{resource} {size:g} Tf {colour}".encode("ascii")
        )

    def get_field_appearance(self, name: str) -> dict[str, Any]:
        """How a field's first widget looks: the ``/MK``, ``/BS`` and ``/DA`` values."""
        from .field_appearance import parse_default_appearance

        field, widgets = self._field_and_widgets(name)
        result: dict[str, Any] = {
            "border_color": None,
            "background_color": None,
            "border_width": None,
            "border_style": None,
            "rotation": None,
            "text_color": None,
            "font_size": None,
        }
        if widgets:
            widget = widgets[0]
            mk = self._resolve(widget.mapping.get(PdfName("MK")))
            if isinstance(mk, PdfDictionary):
                for key, field_name in (
                    ("BC", "border_color"),
                    ("BG", "background_color"),
                ):
                    value = self._cos_number_list(mk.mapping.get(PdfName(key)))
                    if value:
                        result[field_name] = tuple(float(item) for item in value)
                rotation = self._get_number(mk.mapping.get(PdfName("R")))
                if rotation is not None:
                    result["rotation"] = int(rotation) % 360
            bs = self._resolve(widget.mapping.get(PdfName("BS")))
            if isinstance(bs, PdfDictionary):
                width = self._get_number(bs.mapping.get(PdfName("W")))
                if width is not None:
                    result["border_width"] = float(width)
                style = self._get_name(bs.mapping.get(PdfName("S")))
                if style is not None:
                    result["border_style"] = style
        da = self._resolve(field.mapping.get(PdfName("DA")))
        if isinstance(da, PdfString):
            text = decode_pdf_text_string(da)
            _resource, size, colour = parse_default_appearance(text)
            result["font_size"] = float(size) if size is not None else None
            # ``parse_default_appearance`` hands the colour back as the operator
            # it is written with -- "0 g", "1 0 0 rg" -- so the components are
            # every token but the last.
            tokens = colour.split()
            if len(tokens) >= 2:
                try:
                    result["text_color"] = tuple(
                        float(item) for item in tokens[:-1]
                    )
                except ValueError:
                    result["text_color"] = None
        return result

    def get_field_actions(self, name: str) -> dict[str, Any]:
        """A field's actions by ``/AA`` key, the widget's among them.

        ``/A`` -- what a widget does when it is activated -- is reported under the
        key ``A``, since it is the same kind of thing to a caller even though the
        standard keeps it outside ``/AA``.
        """
        field, widgets = self._field_and_widgets(name)
        actions: dict[str, Any] = {}
        for holder in ([field, *widgets] if widgets and widgets[0] is not field else [field]):
            aa = self._resolve(holder.mapping.get(PdfName("AA")))
            if isinstance(aa, PdfDictionary):
                for key, value in aa.mapping.items():
                    if isinstance(key, PdfName):
                        actions[key.name.lstrip("/")] = action_from_cos(
                            self._resolve(value), self._resolve, self._page_index_of
                        )
        for widget in widgets:
            activation = widget.mapping.get(PdfName("A"))
            if activation is not None:
                actions["A"] = action_from_cos(
                    self._resolve(activation), self._resolve, self._page_index_of
                )
        return actions

    def set_field_action(self, name: str, key: str, action: Any) -> None:
        """Set one of a field's actions; *action* of ``None`` removes it.

        ``/K``, ``/F``, ``/V`` and ``/C`` go on the **field**, which is where a
        viewer looks for the formatting and validation of a value; the rest go on
        each **widget**, which is what the mouse and the keyboard reach. ``A`` is
        the widget's activation action.
        """
        field, widgets = self._field_and_widgets(name)
        if key == "A":
            for widget in widgets:
                if action is None:
                    widget.mapping.pop(PdfName("A"), None)
                else:
                    widget.mapping[PdfName("A")] = self._action_cos(action)
            return
        holders = [field] if key in ("K", "F", "V", "C") else (widgets or [field])
        for holder in holders:
            self._set_additional_action(holder, key, action)

    def _set_additional_action(
        self, holder: PdfDictionary, key: str, action: Any
    ) -> None:
        """Set one ``/AA`` entry on *holder*, removing the dictionary when empty."""
        aa = self._resolve(holder.mapping.get(PdfName("AA")))
        if not isinstance(aa, PdfDictionary):
            if action is None:
                return
            aa = PdfDictionary()
            holder.mapping[PdfName("AA")] = aa
        if action is None:
            aa.mapping.pop(PdfName(key), None)
            if not aa.mapping:
                holder.mapping.pop(PdfName("AA"), None)
            return
        aa.mapping[PdfName(key)] = self._action_cos(action)

    def get_page_actions(self, page_index: int) -> dict[str, Any]:
        """A page's ``/AA`` actions by key (``O`` on open, ``C`` on close)."""
        self._ensure_not_disposed()
        page = self._get_page_dict(page_index)
        actions: dict[str, Any] = {}
        if not isinstance(page, PdfDictionary):
            return actions
        aa = self._resolve(page.mapping.get(PdfName("AA")))
        if isinstance(aa, PdfDictionary):
            for key, value in aa.mapping.items():
                if isinstance(key, PdfName):
                    actions[key.name.lstrip("/")] = action_from_cos(
                        self._resolve(value), self._resolve, self._page_index_of
                    )
        return actions

    def set_page_action(self, page_index: int, key: str, action: Any) -> None:
        """Set one of a page's ``/AA`` actions; ``None`` removes it."""
        self._ensure_not_disposed()
        self._ensure_cos()
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            raise PdfValidationException("Page index out of range")
        self._set_additional_action(page, key, action)

    def get_document_actions(self) -> dict[str, Any]:
        """The catalog's ``/AA`` actions by key (``WC``, ``WS``, ``DS``, ``WP``, ``DP``)."""
        self._ensure_not_disposed()
        actions: dict[str, Any] = {}
        if self._cos_doc is None:
            return actions
        catalog = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(catalog, PdfDictionary):
            return actions
        aa = self._resolve(catalog.mapping.get(PdfName("AA")))
        if isinstance(aa, PdfDictionary):
            for key, value in aa.mapping.items():
                if isinstance(key, PdfName):
                    actions[key.name.lstrip("/")] = action_from_cos(
                        self._resolve(value), self._resolve, self._page_index_of
                    )
        return actions

    def set_document_action(self, key: str, action: Any) -> None:
        """Set one of the catalog's ``/AA`` actions; ``None`` removes it."""
        self._ensure_not_disposed()
        self._ensure_cos()
        catalog = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(catalog, PdfDictionary):
            raise PdfValidationException("The document has no catalog")
        self._set_additional_action(catalog, key, action)

    # -- page transitions and durations (ISO 32000-1 14.12) --------------------

    def get_page_transition(self, page_index: int) -> dict[str, Any] | None:
        """A page's ``/Trans`` transition dictionary or ``None``."""
        self._ensure_not_disposed()
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            return None
        trans = self._resolve(page.mapping.get(PdfName("Trans")))
        if isinstance(trans, PdfDictionary):
            result: dict[str, Any] = {}
            for key, value in trans.mapping.items():
                if isinstance(key, PdfName):
                    name = key.name.lstrip("/")
                    resolved = self._resolve(value)
                    if isinstance(resolved, PdfName):
                        result[name] = resolved.name.lstrip("/")
                    elif isinstance(resolved, PdfNumber):
                        result[name] = resolved.value
                    elif isinstance(resolved, PdfArray):
                        result[name] = [self._resolve(v) for v in resolved.items]
                    else:
                        result[name] = resolved
            return result
        return None

    def set_page_transition(self, page_index: int, value: dict[str, Any] | None) -> None:
        """Set a page's ``/Trans`` transition or remove it with ``None``."""
        self._ensure_not_disposed()
        self._ensure_cos()
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            raise PdfValidationException("Page index out of range")
        if value is None:
            page.mapping.pop(PdfName("Trans"), None)
        else:
            # Validate required Type key
            if "Type" not in value:
                raise PdfValidationException(
                    "Transition dictionary must contain a 'Type' key specifying the transition effect"
                )

            # Validate Type is a string
            trans_type = value["Type"]
            if not isinstance(trans_type, str):
                raise PdfValidationException(
                    f"Transition 'Type' must be a string, got {type(trans_type).__name__}"
                )

            # Validate Type value against known transition types
            valid_types = {"Split", "Blinds", "Box", "Wipe", "Dissolve", "Glitter"}
            if trans_type not in valid_types:
                raise PdfValidationException(
                    f"Invalid transition type '{trans_type}'. "
                    f"Valid types are: {', '.join(sorted(valid_types))}"
                )

            trans = PdfDictionary()
            for key, val in value.items():
                if isinstance(val, bool):
                    trans.mapping[PdfName(key)] = PdfBoolean(val)
                elif isinstance(val, (int, float)):
                    trans.mapping[PdfName(key)] = PdfNumber(val)
                elif isinstance(val, str):
                    trans.mapping[PdfName(key)] = PdfName(val)
                elif isinstance(val, (list, tuple)):
                    arr = PdfArray()
                    for v in val:
                        if isinstance(v, str):
                            arr.items.append(PdfName(v))
                        elif isinstance(v, (int, float)):
                            arr.items.append(PdfNumber(v))
                        elif isinstance(v, bool):
                            arr.items.append(PdfBoolean(v))
                        else:
                            arr.items.append(PdfNumber(v))
                    trans.mapping[PdfName(key)] = arr
                else:
                    trans.mapping[PdfName(key)] = PdfNumber(val)
            page.mapping[PdfName("Trans")] = trans

    def get_page_duration(self, page_index: int) -> float | None:
        """A page's ``/Dur`` duration in seconds or ``None``."""
        self._ensure_not_disposed()
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            return None
        dur = self._resolve(page.mapping.get(PdfName("Dur")))
        if isinstance(dur, PdfNumber):
            return dur.value
        return None

    def set_page_duration(self, page_index: int, value: float | None) -> None:
        """Set a page's ``/Dur`` duration or remove it with ``None``."""
        self._ensure_not_disposed()
        self._ensure_cos()
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            raise PdfValidationException("Page index out of range")
        if value is None:
            page.mapping.pop(PdfName("Dur"), None)
        else:
            try:
                dur_val = float(value)
            except (TypeError, ValueError):
                raise PdfValidationException("Duration must be a number")
            page.mapping[PdfName("Dur")] = PdfNumber(dur_val)

    # -- document-level JavaScript (/Names /JavaScript, 12.6.4.17) ----------

    def _javascript_tree_entries(self, catalog: Any) -> dict[bytes, Any]:
        """The ``/Names /JavaScript`` tree's entries, by key."""
        entries: dict[bytes, Any] = {}
        if not isinstance(catalog, PdfDictionary):
            return entries
        names = self._resolve(catalog.mapping.get(PdfName("Names")))
        if not isinstance(names, PdfDictionary):
            return entries
        stack = [(self._resolve(names.mapping.get(PdfName("JavaScript"))), 1)]
        seen: set[int] = set()
        while stack:
            node, depth = stack.pop()
            if not isinstance(node, PdfDictionary) or id(node) in seen:
                continue
            seen.add(id(node))
            self._load_budget.check(
                depth, "max_nesting_depth", "document JavaScript tree depth"
            )
            pairs = self._resolve(node.mapping.get(PdfName("Names")))
            if isinstance(pairs, PdfArray):
                for key, value in zip(pairs.items[0::2], pairs.items[1::2]):
                    key = self._resolve(key)
                    if isinstance(key, PdfString) and key.value not in entries:
                        self._load_budget.check(
                            len(entries) + 1,
                            "max_container_items",
                            "document JavaScript entries",
                        )
                        entries[key.value] = value
            kids = self._resolve(node.mapping.get(PdfName("Kids")))
            if isinstance(kids, PdfArray):
                stack.extend((self._resolve(kid), depth + 1) for kid in kids.items)
        return entries

    def document_javascript(self) -> dict[str, str]:
        """The document-level scripts by name, in the order they will run.

        12.6.4.17: the catalog's ``/Names /JavaScript`` name tree holds scripts a
        viewer runs when the document opens, and it runs them **in key order** --
        which is why the names are usually written to sort the way they are meant
        to run.
        """
        self._ensure_not_disposed()
        if self._cos_doc is None:
            return {}
        catalog = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        scripts: dict[str, str] = {}
        for key, value in sorted(self._javascript_tree_entries(catalog).items()):
            action = self._resolve(value)
            if not isinstance(action, PdfDictionary):
                continue
            source = self._resolve(action.mapping.get(PdfName("JS")))
            if isinstance(source, PdfString):
                scripts[key.decode("latin-1")] = decode_pdf_text_string(source)
            elif isinstance(source, PdfStream):
                try:
                    scripts[key.decode("latin-1")] = self._decode_cos_stream(
                        source, value
                    ).decode("utf-8", "replace")
                except PDF_OPERATION_ERRORS:
                    continue
        return scripts

    def set_document_javascript(self, name: str, script: str | None) -> None:
        """Add, replace or remove (``None``) a document-level script."""
        self._ensure_not_disposed()
        self._ensure_cos()
        catalog = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(catalog, PdfDictionary):
            raise PdfValidationException("The document has no catalog")
        key = _destination_name_bytes(name)
        entries = self._javascript_tree_entries(catalog)
        if script is None:
            if key not in entries:
                return
            del entries[key]
        else:
            # Written **into** the tree rather than registered as an object of
            # its own: a name tree's value may be a direct dictionary, and an
            # indirect one would stay in the file as an orphan when the script is
            # removed -- a deleted script whose source is still readable.
            entries[key] = PdfDictionary(
                {
                    PdfName("Type"): PdfName("Action"),
                    PdfName("S"): PdfName("JavaScript"),
                    PdfName("JS"): _pdf_text_string(str(script)),
                }
            )
        names = self._resolve(catalog.mapping.get(PdfName("Names")))
        if not entries:
            if isinstance(names, PdfDictionary):
                names.mapping.pop(PdfName("JavaScript"), None)
                if not names.mapping:
                    catalog.mapping.pop(PdfName("Names"), None)
            return
        if not isinstance(names, PdfDictionary):
            names = PdfDictionary()
            catalog.mapping[PdfName("Names")] = names
        items: list[Any] = []
        for entry_key in sorted(entries):
            items.append(PdfString(entry_key))
            items.append(entries[entry_key])
        names.mapping[PdfName("JavaScript")] = PdfDictionary(
            {PdfName("Names"): PdfArray(items)}
        )

    def clear_document_javascript(self) -> None:
        """Remove every document-level script."""
        self._ensure_not_disposed()
        if self._cos_doc is None:
            return
        catalog = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(catalog, PdfDictionary):
            return
        names = self._resolve(catalog.mapping.get(PdfName("Names")))
        if isinstance(names, PdfDictionary):
            names.mapping.pop(PdfName("JavaScript"), None)
            if not names.mapping:
                catalog.mapping.pop(PdfName("Names"), None)

    def refresh_field_appearance(self, name: str) -> None:
        """Refresh the named field using inherited attributes, leaving siblings alone."""
        from .form_fields import field_dictionary

        self._ensure_not_disposed()
        field = field_dictionary(self, name)
        if field is None:
            raise KeyError(f"Field '{name}' not found")
        root = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        acro = self._resolve(root.mapping.get(PdfName("AcroForm"))) if isinstance(root, PdfDictionary) else None
        if not isinstance(acro, PdfDictionary):
            return
        inherited = self._acroform_inherited(acro)
        for key, label in (("V", "v"), ("RV", "rv"), ("Opt", "opt")):
            inherited[label] = field_attribute(self, field, key)
        inherited["q"] = field_quadding(self, field)
        for key, label in (("Ff", "ff"), ("MaxLen", "max_len")):
            value = field_attribute(self, field, key)
            if isinstance(value, PdfNumber):
                inherited[label] = int(value.value)
        ft = field_attribute(self, field, "FT")
        if isinstance(ft, PdfName):
            inherited["ft"] = ft.name.lstrip("/")
        da = self._get_cos_string(field_attribute(self, field, "DA"))
        if da:
            inherited["da"] = da
        self._gen_field_appearance_rec(field, inherited, acro)

    def _build_field_map(self) -> dict[str, tuple[Any, PdfDictionary, Any]]:
        """Build a map from fully qualified field names to (field_ref, field_obj, top_ref).

        Returns a dictionary mapping each field's fully qualified name to a tuple
        of (field_reference, field_object, top_level_field_reference). The top_level_reference
        is the one to use for appearance refresh, which is the parent group that has
        inheritable attributes like MaxLen. This enables O(1) field lookup
        instead of scanning all fields for each update.
        """
        field_map: dict[str, tuple[Any, PdfDictionary, Any]] = {}

        if not self._cos_doc:
            return field_map

        root_ref = self._cos_doc.trailer.mapping.get(PdfName("Root"))
        root = self._resolve(root_ref)
        if not isinstance(root, PdfDictionary):
            return field_map

        acroform_ref = root.mapping.get(PdfName("AcroForm"))
        acroform = self._resolve(acroform_ref)
        if not isinstance(acroform, PdfDictionary):
            return field_map

        fields_ref = acroform.mapping.get(PdfName("Fields"))
        fields = self._resolve(fields_ref)
        if not isinstance(fields, PdfArray):
            return field_map

        # Populate the map by traversing the field tree once
        # Each top-level field_ref is passed as the "top" reference for its descendants
        for field_ref in fields.items:
            self._populate_field_map_rec(
                PdfArray([field_ref]), field_map, "", field_ref
            )

        return field_map

    def _populate_field_map_rec(
        self,
        fields_arr: Any,
        field_map: dict[str, tuple[Any, PdfDictionary, Any]],
        prefix: str,
        top_ref: Any,
    ) -> None:
        """Recursively populate the field map with all field names and references.

        Args:
            fields_arr: Array of field references to process
            field_map: Dictionary to populate with field_name -> (field_ref, field_obj, top_ref)
            prefix: Current path prefix for building full field names
            top_ref: The top-level field reference (for appearance refresh)
        """
        for field_ref in fields_arr.items:
            field_obj = self._resolve(field_ref)
            if not isinstance(field_obj, PdfDictionary):
                continue

            t = field_obj.mapping.get(PdfName("T"))
            t = self._resolve(t)
            if not isinstance(t, PdfString):
                # A nameless node's kids are named from the node above it.
                # Pass the same top_ref to all descendants
                kids = self._resolve(field_obj.mapping.get(PdfName("Kids")))
                if isinstance(kids, PdfArray):
                    self._populate_field_map_rec(kids, field_map, prefix, top_ref)
                continue

            local_name = decode_pdf_text_string(t)
            full_name = f"{prefix}.{local_name}" if prefix else local_name

            # Store the reference for this field and the top-level reference for appearance refresh
            field_map[full_name] = (field_ref, field_obj, top_ref)

            # Recurse into kids, passing the same top_ref
            kids = field_obj.mapping.get(PdfName("Kids"))
            kids = self._resolve(kids)
            if isinstance(kids, PdfArray):
                self._populate_field_map_rec(kids, field_map, full_name, top_ref)

    def set_field_value(self, name: str, value: Any, field_map: dict[str, tuple[Any, PdfDictionary, Any]] | None = None) -> None:
        """Set the value of a form field by name.

        If field_map is provided, use it for O(1) lookup instead of scanning all fields.
        """
        self._ensure_not_disposed()
        if not self._cos_doc:
            return

        # Build field map if not provided (backward compatible path)
        if field_map is None:
            field_map = self._build_field_map()

        # Look up the field directly
        if name not in field_map:
            return

        _field_ref, field_obj, top_ref = field_map[name]

        root_ref = self._cos_doc.trailer.mapping.get(PdfName("Root"))
        root = self._resolve(root_ref)
        if not isinstance(root, PdfDictionary):
            return

        acroform_ref = root.mapping.get(PdfName("AcroForm"))
        acroform = self._resolve(acroform_ref)
        if not isinstance(acroform, PdfDictionary):
            return

        # Update the field value
        pdf_val = self._value_to_pdf(field_obj, value)
        if pdf_val is not None:
            if field_attribute(self, field_obj, "FT") == PdfName("Tx"):
                from .form_rich_text import plain_text_changes

                field_obj.mapping.update(plain_text_changes(self, field_obj))
            field_obj.mapping[PdfName("V")] = pdf_val
            self._update_choice_indices(field_obj, pdf_val)
        elif field_attribute(self, field_obj, "FT") == PdfName("Ch"):
            # An explicit empty value prevents a cleared child from
            # reading its parent's current /V again on the next refresh.
            field_obj.mapping[PdfName("V")] = PdfNull()
            field_obj.mapping.pop(PdfName("I"), None)

        # Refresh appearance using the top-level reference (has inheritable attributes like MaxLen)
        self._refresh_field_appearance(top_ref, acroform)

    def _update_field_value_rec(
        self, fields_arr: Any, target_name: str, value: Any, prefix: str = ""
    ) -> bool:
        for field_ref in fields_arr.items:
            field_obj = self._resolve(field_ref)
            if not isinstance(field_obj, PdfDictionary):
                continue

            t = field_obj.mapping.get(PdfName("T"))
            t = self._resolve(t)
            if not isinstance(t, PdfString):
                # A nameless node's kids are named from the node above it.
                kids = self._resolve(field_obj.mapping.get(PdfName("Kids")))
                if isinstance(kids, PdfArray) and self._update_field_value_rec(
                    kids, target_name, value, prefix
                ):
                    return True
                continue

            local_name = decode_pdf_text_string(t)
            full_name = f"{prefix}.{local_name}" if prefix else local_name

            if full_name == target_name:
                pdf_val = self._value_to_pdf(field_obj, value)
                if pdf_val is not None:
                    if field_attribute(self, field_obj, "FT") == PdfName("Tx"):
                        from .form_rich_text import plain_text_changes

                        field_obj.mapping.update(plain_text_changes(self, field_obj))
                    field_obj.mapping[PdfName("V")] = pdf_val
                    self._update_choice_indices(field_obj, pdf_val)
                elif field_attribute(self, field_obj, "FT") == PdfName("Ch"):
                    # An explicit empty value prevents a cleared child from
                    # reading its parent's current /V again on the next refresh.
                    field_obj.mapping[PdfName("V")] = PdfNull()
                    field_obj.mapping.pop(PdfName("I"), None)
                return True

            kids = field_obj.mapping.get(PdfName("Kids"))
            kids = self._resolve(kids)
            if isinstance(kids, PdfArray):
                if self._update_field_value_rec(kids, target_name, value, full_name):
                    return True
        return False

    def _value_to_pdf(self, field_obj: Any, value: Any) -> Any | None:
        """Convert Python value to appropriate PDF object for form field /V."""
        # Both are inheritable (table 220): a kid of a parent that states the
        # type is a field of that type.
        ft = field_attribute(self, field_obj, "FT")
        ff = field_attribute(self, field_obj, "Ff")
        ff_val = int(ff.value) if isinstance(ff, PdfNumber) else 0
        is_radio = bool(ff_val & (1 << 15))
        is_pushbutton = bool(ff_val & (1 << 16))
        is_checkbox = (
            isinstance(ft, PdfName)
            and ft.name == "/Btn"
            and not is_radio
            and not is_pushbutton
        )
        is_choice = isinstance(ft, PdfName) and ft.name == "/Ch"

        if is_pushbutton:
            return None
        if is_checkbox:
            on_name = self._checkbox_on_name(field_obj)
            checked = value in (True, "Yes", "1", "On", "yes", "true", on_name)
            return PdfName(on_name if checked else "Off")
        if is_radio:
            if value is None or str(value) == "Off":
                return PdfName("Off")
            return PdfName(self._form_state_name(value, label="Radio value"))
        if is_choice:
            exports = [
                export for export, _display in self._choice_options_for_appearance(
                    field_attribute(self, field_obj, "Opt")
                )
            ]
            value = validate_choice_value(
                value,
                exports,
                combo=bool(ff_val & (1 << 17)),
                editable=bool(ff_val & (1 << 18)),
                multiselect=bool(ff_val & (1 << 21)),
            )
            if value is None:
                return None
            if isinstance(value, (list, tuple)):
                return PdfArray([_pdf_text_string(v) for v in value])
            return _pdf_text_string(value)
        return _pdf_text_string(value)

    def _update_choice_indices(self, field_obj: PdfDictionary, pdf_value: Any) -> None:
        """Keep a multiselect choice field's /I array aligned with /V."""
        ft = field_attribute(self, field_obj, "FT")
        if not (isinstance(ft, PdfName) and ft.name == "/Ch"):
            return
        if not isinstance(pdf_value, PdfArray):
            field_obj.mapping.pop(PdfName("I"), None)
            return
        exports = [
            export for export, _display in self._choice_options_for_appearance(
                field_attribute(self, field_obj, "Opt")
            )
        ]
        indices = sorted(
            exports.index(decode_pdf_text_string(item)) for item in pdf_value.items
        )
        field_obj.mapping[PdfName("I")] = PdfArray(
            [PdfNumber(index) for index in indices]
        )

    def _checkbox_on_name(self, field_obj: PdfDictionary) -> str:
        """Return the on-state name declared by a checkbox widget."""
        kids = self._resolve(field_obj.mapping.get(PdfName("Kids")))
        candidates = kids.items if isinstance(kids, PdfArray) else [field_obj]
        for candidate in candidates:
            widget = self._resolve(candidate)
            if not isinstance(widget, PdfDictionary):
                continue
            ap = self._resolve(widget.mapping.get(PdfName("AP")))
            if isinstance(ap, PdfDictionary):
                normal = self._resolve(ap.mapping.get(PdfName("N")))
                if isinstance(normal, PdfDictionary) and not isinstance(normal, PdfStream):
                    for key in normal.mapping:
                        if isinstance(key, PdfName) and key.name != "/Off":
                            return key.name.lstrip("/")
            state = self._resolve(widget.mapping.get(PdfName("AS")))
            if isinstance(state, PdfName) and state.name != "/Off":
                return state.name.lstrip("/")
        return "Yes"

    def _acroform_inherited(self, acro: PdfDictionary) -> dict[str, Any]:
        """The field attributes an AcroForm hands down to the fields under it.

        One definition, because the two that existed had drifted: the bulk
        generator never seeded ``rv``, so a rich-text field reached by that path
        could not inherit an ancestor's ``/RV`` while the same field reached
        while being authored could.
        """
        return {
            "da": self._get_cos_string(acro.mapping.get(PdfName("DA"))) or None,
            "q": field_quadding(self, acro),
            "ft": None,
            "ff": 0,
            "v": None,
            "rv": None,
            "opt": None,
            "max_len": None,
        }

    def _refresh_field_appearance(self, field_ref: Any, acro: PdfDictionary) -> None:
        """Rebuild one field's widget appearances from the value it now holds.

        An appearance stream *is* what a reader draws: unless the AcroForm sets
        ``/NeedAppearances``, ISO 32000-1 12.7.3.3 lets a reader trust the
        stream and never look at ``/V``. Changing a value without rebuilding
        the stream therefore leaves the field showing its old value in every
        reader that follows the rule -- while ours, and any other that
        regenerates anyway, shows the new one. Disagreeing readers are worse
        than either answer.
        """
        try:
            self._gen_field_appearance_rec(
                field_ref, self._acroform_inherited(acro), acro
            )
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            logger.warning("Could not refresh field appearance", exc_info=True)

    def generate_field_appearances(
        self, *, drop_need_appearances: bool = True, keep_existing: bool = False
    ) -> int:
        """Regenerate ``/AP`` appearance streams for AcroForm fields from their values.

        With *keep_existing*, a text, choice or signature widget that already
        has a normal appearance keeps it, and only the ones without get built;
        check boxes and radio buttons have their ``/AS`` pointed at their value
        either way, since that selects among appearances rather than replacing
        one.

        Builds the variable-text appearance of every text and choice field from
        its ``/V`` and ``/DA`` — so the value is visible without relying on the
        viewer honouring ``/NeedAppearances`` — and points each check box / radio
        widget's ``/AS`` at the appearance state matching its value. Field
        attributes (``/DA``, ``/Q``, ``/FT``, ``/Ff``, ``/V``) are inherited from
        ancestors per ISO 32000-1. Returns the number of widgets updated; when
        *drop_need_appearances* is true and at least one was updated, the AcroForm
        ``/NeedAppearances`` flag is cleared.
        """
        self._ensure_not_disposed()
        self._ensure_cos()
        if self._cos_doc is None:
            return 0
        root = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            return 0
        acro = self._resolve(root.mapping.get(PdfName("AcroForm")))
        if not isinstance(acro, PdfDictionary):
            return 0
        fields = self._resolve(acro.mapping.get(PdfName("Fields")))
        if not isinstance(fields, PdfArray):
            return 0

        inherited = self._acroform_inherited(acro)
        updated = 0
        for field_ref in fields.items:
            updated += self._gen_field_appearance_rec(
                field_ref, inherited, acro, keep_existing=keep_existing
            )

        if updated and drop_need_appearances:
            acro.mapping[PdfName("NeedAppearances")] = PdfBoolean(False)
        return updated

    def _gen_field_appearance_rec(
        self,
        field_ref: Any,
        inherited: dict[str, Any],
        acro: PdfDictionary,
        *,
        keep_existing: bool = False,
    ) -> int:
        field = self._resolve(field_ref)
        if not isinstance(field, PdfDictionary):
            return 0

        # Each node overrides the attributes it declares; the rest are inherited.
        da = self._get_cos_string(field.mapping.get(PdfName("DA"))) or inherited["da"]
        q_obj = self._resolve(field.mapping.get(PdfName("Q")))
        q = int(q_obj.value) if isinstance(q_obj, PdfNumber) else inherited["q"]
        ft_obj = self._resolve(field.mapping.get(PdfName("FT")))
        ft = ft_obj.name.lstrip("/") if isinstance(ft_obj, PdfName) else inherited["ft"]
        ff_obj = self._resolve(field.mapping.get(PdfName("Ff")))
        ff = int(ff_obj.value) if isinstance(ff_obj, PdfNumber) else inherited["ff"]
        v_raw = field.mapping.get(PdfName("V"))
        v = v_raw if v_raw is not None else inherited["v"]
        # /RV is a field-level entry like /V, so a field with a separate widget
        # keeps it on the field. Reading it off the widget alone means a rich
        # text field renders its plain /V and the markup is never seen.
        rv_raw = field.mapping.get(PdfName("RV"))
        rv = rv_raw if rv_raw is not None else inherited.get("rv")
        opt_raw = field.mapping.get(PdfName("Opt"))
        opt = opt_raw if opt_raw is not None else inherited.get("opt")
        length_obj = self._resolve(field.mapping.get(PdfName("MaxLen")))
        max_len = int(length_obj.value) if isinstance(length_obj, PdfNumber) else inherited.get("max_len")

        child = {
            "da": da, "q": q, "ft": ft, "ff": ff, "v": v, "rv": rv, "opt": opt,
            "max_len": max_len,
        }

        count = 0
        kids = self._resolve(field.mapping.get(PdfName("Kids")))
        if isinstance(kids, PdfArray) and kids.items:
            for kid_ref in kids.items:
                count += self._gen_field_appearance_rec(
                    kid_ref, child, acro, keep_existing=keep_existing
                )
        elif PdfName("Rect") in field.mapping:
            # Terminal (merged field + widget) annotation.
            try:
                if self._set_widget_appearance(
                    field, ft, ff or 0, q or 0, v, da, acro, opt, rv,
                    keep_existing=keep_existing,
                    max_length=max_len,
                ):
                    count += 1
            except PdfResourceLimitException:
                raise
            except Exception:
                logger.warning("Could not generate field appearance", exc_info=True)
        return count

    def _set_widget_appearance(
        self,
        widget: PdfDictionary,
        ft: str | None,
        ff: int,
        q: int,
        v: Any,
        da: str | None,
        acro: PdfDictionary,
        opt: Any = None,
        rv: Any = None,
        *,
        keep_existing: bool = False,
        max_length: int | None = None,
    ) -> bool:
        if (
            keep_existing
            and ft in ("Tx", "Ch", "Sig")
            and self._has_normal_appearance(widget)
        ):
            return False
        rect = self._get_cos_rect(widget.mapping.get(PdfName("Rect")))
        llx, urx = min(rect[0], rect[2]), max(rect[0], rect[2])
        lly, ury = min(rect[1], rect[3]), max(rect[1], rect[3])
        w, h = urx - llx, ury - lly
        if w <= 0 or h <= 0:
            return False
        rect_n = (llx, lly, urx, ury)

        is_radio = bool(ff & (1 << 15))
        if ft == "Btn":
            if ff & (1 << 16):
                return self._ensure_push_button_appearance(widget, rect_n, w, h)
            # Synthesise check/radio glyph appearances when the widget has none,
            # then point /AS at the state matching /V.
            self._ensure_button_appearance_streams(widget, is_radio, v)
            return self._set_button_widget_state(widget, v, is_radio)
        if ft in ("Tx", "Ch"):
            return self._set_text_widget_appearance(
                widget, ft, ff, q, v, da, acro, rect_n, w, h, opt, rv, max_length
            )
        if ft == "Sig":
            # An unsigned signature field shows an empty box: draw only the /MK
            # background and border, no value text.
            box_content = self._field_widget_box_content(widget, w, h)
            widget.mapping[PdfName("AP")] = self._register_annotation_appearance(
                rect_n, {"N": box_content}, None
            )
            return True
        return False

    def _has_normal_appearance(self, widget: PdfDictionary) -> bool:
        """Whether *widget* already says how it looks (an ``/AP /N`` stream)."""
        ap = self._resolve(widget.mapping.get(PdfName("AP")))
        if not isinstance(ap, PdfDictionary):
            return False
        normal = self._resolve(ap.mapping.get(PdfName("N")))
        if isinstance(normal, PdfStream):
            return True
        return isinstance(normal, PdfDictionary) and any(
            isinstance(self._resolve(v), PdfStream) for v in normal.mapping.values()
        )

    def _set_text_widget_appearance(
        self,
        widget: PdfDictionary,
        ft: str,
        ff: int,
        q: int,
        v: Any,
        da: str | None,
        acro: PdfDictionary,
        rect: tuple[float, float, float, float],
        w: float,
        h: float,
        opt: Any = None,
        rv: Any = None,
        max_length: int | None = None,
    ) -> bool:
        from .field_appearance import (
            build_list_box_appearance,
            build_text_appearance,
            parse_default_appearance,
        )

        text = self._choice_value_to_text(v, opt) if ft == "Ch" else self._field_value_to_text(v)
        font_name, size, color = parse_default_appearance(da or "/Helv 0 Tf 0 g")
        font_name = font_name or "Helv"
        multiline = ft == "Tx" and bool(ff & (1 << 12))
        password = ft == "Tx" and bool(ff & (1 << 13))
        if password:
            text = "*" * len(text)
        box_content = self._field_widget_box_content(widget, w, h)
        # Rich-text fields (Ff bit 26) render their /RV styled markup.
        if ft == "Tx" and (ff & (1 << 25)) and not password:
            rich = self._rich_text_widget_appearance(
                widget, size, color, q, w, h, font_name, acro, rv
            )
            if rich is not None:
                content, resources = rich
                widget.mapping[PdfName("AP")] = self._register_annotation_appearance(
                    rect, {"N": box_content + content}, resources
                )
                return True
        font_ref, used_name = self._resolve_field_font(font_name, acro)
        font_obj = self._resolve(font_ref)
        # A Type0 (CID) field font's /AP is baked with CID codes at authoring
        # time; the simple-font path here cannot re-encode it, so keep the baked
        # appearance rather than overwrite it with mis-encoded bytes.
        if (
            isinstance(font_obj, PdfDictionary)
            and self._get_name(font_obj.mapping.get(PdfName("Subtype"))) == "Type0"
        ):
            return isinstance(
                self._resolve(widget.mapping.get(PdfName("AP"))), PdfDictionary
            )
        # Glyph-metric advances for wrap/quadding: the field font's /Widths, or
        # a bundled substitute's metrics; None (e.g. Type0) -> flat estimate.
        width_fn = None
        if isinstance(font_obj, PdfDictionary):
            metric = self._simple_font_metric(font_obj)
            if metric is not None:
                width_fn = metric.width_of
        option_pairs = self._choice_options_for_appearance(opt)
        if ft == "Ch" and not (ff & (1 << 17)) and option_pairs:
            selected = self._field_value_strings(v)
            content = build_list_box_appearance(
                option_pairs,
                selected,
                w,
                h,
                font_name=used_name,
                font_size=size,
                color_op=color,
                quadding=q if q in (0, 1, 2) else 0,
                top_index=list_box_top_index(self, widget, len(option_pairs)),
                width_fn=width_fn,
            )
        else:
            content = build_text_appearance(
                text,
                w,
                h,
                font_name=used_name,
                font_size=size,
                color_op=color,
                quadding=q if q in (0, 1, 2) else 0,
                multiline=multiline,
                width_fn=width_fn,
                comb_length=(
                    max_length
                    if ft == "Tx" and (ff & (1 << 24))
                    and not (ff & ((1 << 12) | (1 << 13) | (1 << 20)))
                    else None
                ),
            )
        content = box_content + content
        resources = PdfDictionary(
            {PdfName("Font"): PdfDictionary({PdfName(used_name): font_ref})}
        )
        widget.mapping[PdfName("AP")] = self._register_annotation_appearance(
            rect, {"N": content}, resources
        )
        return True

    def _rich_text_widget_appearance(
        self,
        widget: PdfDictionary,
        size: float,
        color: str,
        quadding: Any,
        w: float,
        h: float,
        font_name: str = "Helv",
        acro: PdfDictionary | None = None,
        rv: Any = None,
    ) -> tuple[bytes, PdfDictionary | None] | None:
        """Build a rich-text field appearance from ``/RV``, or ``None``.

        *rv* comes down the field tree, which is also where a merged
        field/widget's own value comes from: the recursion reads ``/RV`` off
        every node it visits, and a merged widget is the node.
        """
        value = self._resolve(rv)
        rc = decode_pdf_text_string(value) if isinstance(value, PdfString) else None
        if not rc or not rc.strip():
            return None
        from .rich_text import RichStyle, build_rich_text_content

        # The field's /DA names the font its text is meant to be in: it seeds
        # the family markup without a font-family inherits, and -- when the
        # form actually carries that font -- supplies the face itself.
        document_font, font_ref = self._rich_text_document_font(font_name, acro)
        default = RichStyle(
            size=size if size > 0 else 12.0,
            color=color or "0 g",
            family=document_font.family if document_font else "sans",
        )
        align = quadding if quadding in (0, 1, 2) else 0
        built = build_rich_text_content(
            rc,
            w,
            h,
            default_style=default,
            padding=2.0,
            default_align=align,
            document_font=document_font,
        )
        if built is None:
            return None
        body, fonts = built
        content = ("/Tx BMC\nq\n" + "\n".join(body) + "\nQ\nEMC\n").encode(
            "latin-1", "replace"
        )
        synthesised = {name: spec for name, spec in fonts.items() if spec}
        resources = self._build_appearance_resources({}, synthesised)
        if font_ref is not None and font_name in fonts:
            resources = self._with_font_reference(resources, font_name, font_ref)
        return content, resources

    def _with_font_reference(
        self, resources: PdfDictionary | None, name: str, ref: Any
    ) -> PdfDictionary:
        """Add an existing font resource to a generated ``/Resources``.

        The synthesised Standard-14 faces are built from specs; the document's
        own font is not built at all -- it already exists, and the appearance
        has to point at that object rather than a copy, or a viewer resolves a
        different font from the one the field declares.
        """
        if resources is None:
            resources = PdfDictionary({})
        fonts = self._resolve(resources.mapping.get(PdfName("Font")))
        if not isinstance(fonts, PdfDictionary):
            fonts = PdfDictionary({})
            resources.mapping[PdfName("Font")] = fonts
        fonts.mapping[PdfName(name)] = ref
        return resources

    def _rich_text_document_font(
        self, font_name: str, acro: PdfDictionary | None
    ) -> tuple[Any, Any]:
        """``(DocumentFont, font reference)`` for the field's own font.

        Both are ``None`` when the form does not carry the resource, or when it
        carries a composite font: a Type0's appearance is written in CID codes,
        and this layout writes the same PDFDocEncoded literals the plain field
        path does, so drawing rich text with it would mis-encode every word.
        """
        from .rich_text import DocumentFont
        from .std_font_data import family_from_name

        if not isinstance(acro, PdfDictionary):
            return None, None
        dr = self._resolve(acro.mapping.get(PdfName("DR")))
        if not isinstance(dr, PdfDictionary):
            return None, None
        fonts = self._resolve(dr.mapping.get(PdfName("Font")))
        if not isinstance(fonts, PdfDictionary):
            return None, None
        ref = fonts.mapping.get(PdfName(font_name))
        font = self._resolve(ref)
        if not isinstance(font, PdfDictionary):
            return None, None
        if not isinstance(ref, PdfIndirectReference):
            # A /DR font kept as a direct dictionary cannot be referenced from
            # an appearance's resources; give it an object number, as the plain
            # field path does, so both point at the same font.
            ref = self._cos_doc.register_object(font)
            fonts.mapping[PdfName(font_name)] = ref
        if self._get_name(font.mapping.get(PdfName("Subtype"))) == "Type0":
            return None, None
        base = self._get_name(font.mapping.get(PdfName("BaseFont")))
        family = family_from_name(base) if base else None
        metric = self._simple_font_metric(font)
        return (
            DocumentFont(
                resource=font_name,
                family=family or "sans",
                width_of=getattr(metric, "width_of", None),
            ),
            ref,
        )

    def _field_value_to_text(self, v: Any) -> str:
        """Render a form-field ``/V`` value as display text."""
        v = self._resolve(v)
        if isinstance(v, PdfString):
            return decode_pdf_text_string(v)
        if isinstance(v, PdfName):
            return v.name.lstrip("/")
        if isinstance(v, PdfArray):  # multi-select choice
            parts = []
            for item in v.items:
                item = self._resolve(item)
                if isinstance(item, PdfString):
                    parts.append(decode_pdf_text_string(item))
                elif isinstance(item, PdfName):
                    parts.append(item.name.lstrip("/"))
            return "\n".join(parts)
        return ""

    def _field_value_strings(self, value: Any) -> list[str]:
        value = self._resolve(value)
        if isinstance(value, PdfArray):
            result = []
            for item in value.items:
                item = self._resolve(item)
                if isinstance(item, PdfString):
                    result.append(decode_pdf_text_string(item))
                elif isinstance(item, PdfName):
                    result.append(item.name.lstrip("/"))
            return result
        text = self._field_value_to_text(value)
        return [text] if text else []

    def _choice_options_for_appearance(self, options: Any) -> list[tuple[str, str]]:
        option_array = self._resolve(options)
        if not isinstance(option_array, PdfArray):
            return []
        result: list[tuple[str, str]] = []
        for option in option_array.items:
            option = self._resolve(option)
            if isinstance(option, PdfString):
                text = decode_pdf_text_string(option)
                result.append((text, text))
            elif isinstance(option, PdfArray) and len(option.items) >= 2:
                export = self._resolve(option.items[0])
                display = self._resolve(option.items[1])
                if isinstance(export, PdfString) and isinstance(display, PdfString):
                    result.append(
                        (
                            decode_pdf_text_string(export),
                            decode_pdf_text_string(display),
                        )
                    )
        return result

    def _choice_value_to_text(self, value: Any, options: Any) -> str:
        """Map choice export values to their display strings for appearances."""
        selected = self._field_value_to_text(value).split("\n")
        option_array = self._resolve(options)
        if not isinstance(option_array, PdfArray):
            return "\n".join(selected)

        displays: dict[str, str] = {}
        for option in option_array.items:
            option = self._resolve(option)
            if isinstance(option, PdfString):
                text = decode_pdf_text_string(option)
                displays[text] = text
            elif isinstance(option, PdfArray) and len(option.items) >= 2:
                export = self._resolve(option.items[0])
                display = self._resolve(option.items[1])
                if isinstance(export, PdfString) and isinstance(display, PdfString):
                    displays[decode_pdf_text_string(export)] = decode_pdf_text_string(
                        display
                    )
        return "\n".join(displays.get(item, item) for item in selected)

    @staticmethod
    def _field_color_operator(components: list | None, *, stroke: bool) -> str:
        if not components:
            return ""
        values = " ".join(f"{float(value):g}" for value in components)
        operators = {1: ("G", "g"), 3: ("RG", "rg"), 4: ("K", "k")}
        pair = operators.get(len(components))
        return f"{values} {pair[0 if stroke else 1]}" if pair else ""

    def _field_widget_box_content(
        self, widget: PdfDictionary, w: float, h: float
    ) -> bytes:
        """Draw a widget's /MK background and /BS border into its appearance."""
        mk = self._resolve(widget.mapping.get(PdfName("MK")))
        if not isinstance(mk, PdfDictionary):
            return b""
        background = self._field_color_operator(
            self._cos_number_list(mk.mapping.get(PdfName("BG"))), stroke=False
        )
        border = self._field_color_operator(
            self._cos_number_list(mk.mapping.get(PdfName("BC"))), stroke=True
        )
        width = self._button_border_width(widget)
        lines = ["q"]
        if background:
            lines += [background, f"0 0 {w:g} {h:g} re", "f"]
        if border and width > 0:
            inset = width / 2.0
            rw, rh = w - width, h - width
            if rw > 0 and rh > 0:
                lines += [
                    border,
                    f"{width:g} w",
                    f"{inset:g} {inset:g} {rw:g} {rh:g} re",
                    "S",
                ]
        lines.append("Q")
        return ("\n".join(lines) + "\n").encode("ascii")

    def _resolve_field_font(
        self, font_name: str, acro: PdfDictionary
    ) -> tuple[Any, str]:
        """Resolve a ``/DR`` font by name, synthesising Helvetica as a fallback.

        Returns ``(font_reference, resource_name)``; the resource name always
        equals *font_name* so the generated ``Tf`` operator matches the form's
        ``/Resources /Font`` key.
        """
        dr = self._resolve(acro.mapping.get(PdfName("DR")))
        fonts = (
            self._resolve(dr.mapping.get(PdfName("Font")))
            if isinstance(dr, PdfDictionary)
            else None
        )
        if isinstance(fonts, PdfDictionary):
            existing = fonts.mapping.get(PdfName(font_name))
            if existing is not None:
                ref = (
                    existing
                    if isinstance(existing, PdfIndirectReference)
                    else self._cos_doc.register_object(self._resolve(existing))
                )
                return ref, font_name

        font_dict = PdfDictionary(
            {
                PdfName("Type"): PdfName("Font"),
                PdfName("Subtype"): PdfName("Type1"),
                PdfName("BaseFont"): PdfName("Helvetica"),
                PdfName("Encoding"): PdfName("WinAnsiEncoding"),
            }
        )
        font_ref = self._cos_doc.register_object(font_dict)
        # Cache in the AcroForm default resources so later fields reuse it.
        if not isinstance(dr, PdfDictionary):
            dr = PdfDictionary({})
            acro.mapping[PdfName("DR")] = dr
        fonts = self._resolve(dr.mapping.get(PdfName("Font")))
        if not isinstance(fonts, PdfDictionary):
            fonts = PdfDictionary({})
            dr.mapping[PdfName("Font")] = fonts
        fonts.mapping[PdfName(font_name)] = font_ref
        return font_ref, font_name

    def _ensure_push_button_appearance(
        self,
        widget: PdfDictionary,
        rect: tuple[float, float, float, float],
        w: float,
        h: float,
    ) -> bool:
        """Create a caption-only normal appearance for a push button when absent."""
        ap = self._resolve(widget.mapping.get(PdfName("AP")))
        if isinstance(ap, PdfDictionary):
            normal = self._resolve(ap.mapping.get(PdfName("N")))
            if isinstance(normal, PdfStream):
                return True

        caption = ""
        border_color = background = None
        icon = None
        caption_position = 0
        mk = self._resolve(widget.mapping.get(PdfName("MK")))
        if isinstance(mk, PdfDictionary):
            ca = self._resolve(mk.mapping.get(PdfName("CA")))
            if isinstance(ca, PdfString):
                caption = decode_pdf_text_string(ca)
            border_color = self._cos_number_list(mk.mapping.get(PdfName("BC")))
            background = self._cos_number_list(mk.mapping.get(PdfName("BG")))
            icon = self._button_icon_spec(mk)
            tp = self._get_number(mk.mapping.get(PdfName("TP")))
            caption_position = int(tp) if tp is not None else 0

        from .appearance import build_push_button_appearance

        border_width = self._button_border_width(widget)
        # Rollover (R) and down (D) faces shade a base background; the normal (N)
        # face keeps the widget's own background (possibly none) so it is
        # unchanged from the caption-only behavior.
        base = background if background else [0.85, 0.85, 0.85]
        states = (
            ("N", background),
            ("R", [min(1.0, channel + 0.1) for channel in base]),
            ("D", [max(0.0, channel - 0.15) for channel in base]),
        )
        ap_dict = PdfDictionary({})
        for key, bg_color in states:
            generated = build_push_button_appearance(
                w,
                h,
                caption=caption,
                border_color=border_color,
                bg_color=bg_color,
                border_width=border_width,
                icon=icon,
                caption_position=caption_position,
            )
            ap_dict.mapping[PdfName(key)] = self._register_form_xobject(
                w, h, generated
            )
        widget.mapping[PdfName("AP")] = self._cos_doc.register_object(ap_dict)
        return True

    def _embed_type0_dr_font(
        self, acro: PdfDictionary, authored: Any
    ) -> tuple[str, Any, _AuthoredFontResource]:
        """Embed a Type0 font in the AcroForm ``/DR``.

        Returns ``(name, ref, resource)``. The graph is built before the field
        value has been encoded, so it starts out empty: the *resource* holds the
        mutable streams, and the caller must pass it to
        :meth:`_refresh_authored_font_resource` once the value's glyphs have
        been requested, exactly as the page-text path does.
        """
        dr = self._resolve(acro.mapping.get(PdfName("DR")))
        if not isinstance(dr, PdfDictionary):
            dr = PdfDictionary({})
            acro.mapping[PdfName("DR")] = dr
        fonts = self._resolve(dr.mapping.get(PdfName("Font")))
        if not isinstance(fonts, PdfDictionary):
            fonts = PdfDictionary({})
            dr.mapping[PdfName("Font")] = fonts
        name = self._unique_resource_name(fonts, "F", "F1")
        type0_ref, parts = self._build_type0_font_graph(authored)
        fonts.mapping[PdfName(name)] = type0_ref
        resource = _AuthoredFontResource(
            authored_font=authored,
            resource_name=name,
            type0_font=parts["type0_font"],
            cid_font=parts["cid_font"],
            descriptor=parts["descriptor"],
            font_stream=parts["font_stream"],
            to_unicode_stream=parts["to_unicode_stream"],
            cid_to_gid_stream=parts["cid_to_gid_stream"],
        )
        return name, type0_ref, resource

    def _build_type0_field_appearance(
        self,
        rect: tuple[float, float, float, float],
        type0_name: str,
        size: float,
        encoded: bytes,
        font_ref: Any,
        widget: PdfDictionary | None = None,
    ) -> Any:
        """Bake a left-aligned single-line ``/AP`` for a Type0 field value.

        The value is shown as its Identity-H CID codes (two-byte hex), so a
        non-Latin field value renders through the embedded CID font. The
        widget's ``/MK`` background and ``/BS`` border are painted underneath
        it, as they are for a Standard-14 field, so the box is visible whether
        or not the value draws anything.
        """
        w = float(rect[2]) - float(rect[0])
        h = float(rect[3]) - float(rect[1])
        baseline = max(2.0, (h - size) / 2.0 + size * 0.2)
        frame = (
            self._field_widget_box_content(widget, w, h)
            if widget is not None
            else b""
        )
        content = frame + (
            "/Tx BMC\nq\nBT\n"
            f"/{type0_name} {size:g} Tf\n0 g\n2 {baseline:g} Td\n"
            f"<{encoded.hex().upper()}> Tj\nET\nQ\nEMC\n"
        ).encode("latin-1")
        resources = PdfDictionary(
            {PdfName("Font"): PdfDictionary({PdfName(type0_name): font_ref})}
        )
        return self._register_annotation_appearance(rect, {"N": content}, resources)

    def _cos_number_list(self, obj: Any) -> list | None:
        """Coerce a COS array of numbers to a ``list[float]`` (or ``None``)."""
        obj = self._resolve(obj)
        if not isinstance(obj, PdfArray):
            return None
        out: list = []
        for item in obj.items:
            num = self._pdf_number(item)
            if num is None:
                return None
            out.append(num)
        return out or None

    def _button_border_width(self, widget: PdfDictionary) -> float:
        bs = self._resolve(widget.mapping.get(PdfName("BS")))
        if isinstance(bs, PdfDictionary):
            w = self._pdf_number(bs.mapping.get(PdfName("W")))
            if w is not None:
                return max(0.0, w)
        return 1.0

    def _button_on_name(self, widget: PdfDictionary, v: Any) -> str:
        """The on-state name for a synthesised button: ``/AS``, then ``/V``, else On."""
        for src in (widget.mapping.get(PdfName("AS")), v):
            res = self._resolve(src)
            name: str | None = None
            if isinstance(res, PdfName):
                name = res.name.lstrip("/")
            elif isinstance(res, PdfString):
                name = decode_pdf_text_string(res)
            if name and name != "Off":
                return name
        return "On"

    def _ensure_button_appearance_streams(
        self, widget: PdfDictionary, is_radio: bool, v: Any
    ) -> None:
        """Synthesise ``/AP /N`` Off/On states when a button widget has none.

        A check box / radio widget with no on-state appearance renders blank; we
        draw the ``/MK`` background and border plus a check-mark (ZapfDingbats
        ``/CA`` caption) or radio dot so the control is visible. Widgets that
        already carry an on-state appearance are left untouched.
        """
        ap = self._resolve(widget.mapping.get(PdfName("AP")))
        if isinstance(ap, PdfDictionary):
            n = self._resolve(ap.mapping.get(PdfName("N")))
            if isinstance(n, PdfDictionary):
                for key in n.mapping:
                    if isinstance(key, PdfName) and key.name.lstrip("/") != "Off":
                        return  # already has an on-state appearance
        rect = self._get_cos_rect(widget.mapping.get(PdfName("Rect")))
        llx, urx = min(rect[0], rect[2]), max(rect[0], rect[2])
        lly, ury = min(rect[1], rect[3]), max(rect[1], rect[3])
        w, h = urx - llx, ury - lly
        if w <= 0 or h <= 0:
            return

        from .appearance import build_button_appearance

        border_color = background = caption = None
        mk = self._resolve(widget.mapping.get(PdfName("MK")))
        if isinstance(mk, PdfDictionary):
            border_color = self._cos_number_list(mk.mapping.get(PdfName("BC")))
            background = self._cos_number_list(mk.mapping.get(PdfName("BG")))
            ca = self._resolve(mk.mapping.get(PdfName("CA")))
            if isinstance(ca, PdfString):
                caption = decode_pdf_text_string(ca)
        if border_color is None:
            border_color = [0.0]  # a visible default border
        bw = self._button_border_width(widget)
        on_name = self._button_on_name(widget, v)

        off_gen = build_button_appearance(
            w, h, on=False, radio=is_radio,
            border_color=border_color, bg_color=background, border_width=bw,
        )
        on_gen = build_button_appearance(
            w, h, on=True, radio=is_radio, caption=caption,
            border_color=border_color, bg_color=background, border_width=bw,
        )
        n_dict = PdfDictionary(
            {
                PdfName("Off"): self._register_form_xobject(w, h, off_gen),
                PdfName(on_name): self._register_form_xobject(w, h, on_gen),
            }
        )
        if not isinstance(ap, PdfDictionary):
            ap = PdfDictionary({})
            widget.mapping[PdfName("AP")] = ap
        ap.mapping[PdfName("N")] = n_dict

    def _set_button_widget_state(
        self, widget: PdfDictionary, v: Any, is_radio: bool
    ) -> bool:
        """Point a check box / radio widget's ``/AS`` at the state matching ``/V``."""
        on_state: str | None = None
        ap = self._resolve(widget.mapping.get(PdfName("AP")))
        if isinstance(ap, PdfDictionary):
            n = self._resolve(ap.mapping.get(PdfName("N")))
            if isinstance(n, PdfDictionary):
                for key in n.mapping:
                    if isinstance(key, PdfName) and key.name != "/Off":
                        on_state = key.name.lstrip("/")
                        break

        v_res = self._resolve(v)
        value_name: str | None = None
        if isinstance(v_res, PdfName):
            value_name = v_res.name.lstrip("/")
        elif isinstance(v_res, PdfString):
            value_name = decode_pdf_text_string(v_res)

        off_like = (None, "", "Off", "0", "false", "No")
        if is_radio:
            chosen = on_state if (on_state and value_name == on_state) else "Off"
        elif on_state is not None:
            on = value_name == on_state or value_name not in off_like
            chosen = on_state if on else "Off"
        else:
            chosen = value_name if value_name not in off_like else "Off"

        widget.mapping[PdfName("AS")] = PdfName(chosen)
        return True

    def convert_to_pdfa(
        self,
        level: str = "1b",
        *,
        font_lookup_directory: str | Path | None = None,
    ) -> list[str]:
        """Convert this document to PDF/A format in-place.

        Modifies the COS object graph to satisfy the most common PDF/A
        structural requirements:

        - Removes ``/OpenAction`` and ``/AA`` (additional actions) from the
          document catalog.
        - Removes ``/JavaScript`` from the ``/Names`` tree.
        - Removes ``/EmbeddedFiles`` from the ``/Names`` tree (for levels other
          than PDF/A-3).
        - Ensures the ``/Info`` dictionary contains a ``/Title`` entry.
        - Injects an XMP metadata stream (``/Metadata``) into the catalog
          declaring the chosen PDF/A part and conformance level.
        - Adds an ``/OutputIntents`` array with an sRGB ICC v2 profile so that
          device colours are unambiguously specified.

        Font embedding is *not* performed automatically (it requires access to
        the raw font binary data).  Any unembedded fonts are reported as
        warnings in the returned list.

        Args:
            level: Target PDF/A conformance level string, e.g. ``"1b"``,
                ``"2b"``, ``"3b"``.  Case-insensitive.

        Returns:
            A list of remaining compliance issues that could *not* be fixed
            automatically (typically font-embedding warnings).  An empty list
            means the document should now pass ``check_pdfa_compliance()``.

        Raises:
            AsposePdfException: If the document is disposed, has no loaded COS
                structure (use ``from_file`` / ``from_bytes`` first), or is
                encrypted (PDF/A prohibits encryption).
        """
        self._ensure_not_disposed()

        if self._cos_doc is None:
            raise AsposePdfException(
                "convert_to_pdfa requires a document loaded from file or bytes. "
                "Use SimplePdf.from_file() or SimplePdf.from_bytes() first."
            )

        if self.encrypted:
            raise AsposePdfException(
                "PDF/A prohibits encryption. "
                "Decrypt the document before converting to PDF/A."
            )

        root = self._resolve(self._cos_doc.trailer.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            raise AsposePdfException(
                "Cannot locate the PDF catalog (/Root). The document may be corrupt."
            )

        level_norm = _normalize_pdfa_level_short(level)
        _pdfa_level_parts(level_norm)  # reject a level that does not exist

        # 1. Remove prohibited content from the catalog
        for key in (PdfName("OpenAction"), PdfName("AA")):
            if key in root.mapping:
                del root.mapping[key]
        # Optional content (layers) is prohibited in PDF/A-1.
        if level_norm.startswith("1") and PdfName("OCProperties") in root.mapping:
            del root.mapping[PdfName("OCProperties")]
        # AcroForm: drop NeedAppearances and dynamic XFA.
        acro = self._resolve(root.mapping.get(PdfName("AcroForm")))
        if isinstance(acro, PdfDictionary):
            acro.mapping.pop(PdfName("NeedAppearances"), None)
            acro.mapping.pop(PdfName("XFA"), None)

        # Parts 1 and 2 prohibit embedded files, so the attachments go whether or
        # not the document has been saved yet. This used to sit inside the
        # ``/Names`` branch below, and a document has no ``/Names`` dictionary
        # until a save writes one -- so an attachment added in this session
        # survived the conversion, which then only warned about it. The warning
        # is still returned for anything that cannot be removed.
        if level_norm[:1] not in ("3", "4"):
            self.attachments.clear()
            self.attachment_read_meta.clear()
            root.mapping.pop(PdfName("AF"), None)

        names_obj = self._resolve(root.mapping.get(PdfName("Names")))
        if isinstance(names_obj, PdfDictionary):
            if PdfName("JavaScript") in names_obj.mapping:
                del names_obj.mapping[PdfName("JavaScript")]
            if level_norm[:1] not in ("3", "4"):
                if PdfName("EmbeddedFiles") in names_obj.mapping:
                    del names_obj.mapping[PdfName("EmbeddedFiles")]
            else:
                # PDF/A-3 and PDF/A-4 permit embedded files, but every Filespec
                # must declare an /AFRelationship saying what it is for. Stamp a
                # default on any that lack one.
                ef_tree = self._resolve(
                    names_obj.mapping.get(PdfName("EmbeddedFiles"))
                )
                if isinstance(ef_tree, PdfDictionary):
                    for value in conformance._iter_name_tree_values(
                        self, ef_tree, set(), 0
                    ):
                        filespec = self._resolve(value)
                        if isinstance(filespec, PdfDictionary):
                            filespec.mapping.setdefault(
                                PdfName("AFRelationship"), PdfName("Unspecified")
                            )

        # Page-level remediation: strip page additional actions and normalise
        # annotation flags (set Print, clear Hidden/NoView/Invisible).
        self._pdfa_remediate_pages()

        # 2. /Info. Parts 1 to 3 require a /Title; **part 4 forbids the
        # dictionary altogether** (ISO 19005-4 6.1.3), so converting to it has
        # to take /Info away rather than fill it in -- veraPDF fails a part-4
        # file that carries one. Either way this goes through ``metadata``,
        # which is the one thing that writes /Info: an entry put straight into
        # the COS dict is invisible to ``doc.info`` and would be removed by the
        # next save as a key the caller had deleted.
        # The title is read first either way: the XMP packet below still carries
        # a ``dc:title``, which part 4 allows -- it is the /Info dictionary it
        # forbids, not the title itself.
        title = self.metadata.get("Title", "").strip() or "Untitled"
        if level_norm.startswith("4"):
            self._pdfa4_restrict_info(root)
        else:
            self.metadata["Title"] = title

        # 3. Inject XMP metadata stream into the catalog
        xmp_bytes = _make_pdfa_xmp(level, title)
        xmp_stream = PdfStream(
            content=xmp_bytes,
            mapping={
                PdfName("Type"): PdfName("Metadata"),
                PdfName("Subtype"): PdfName("XML"),
                PdfName("Length"): PdfNumber(len(xmp_bytes)),
            },
        )
        xmp_ref = self._register_replacing(
            root.mapping.get(PdfName("Metadata")), xmp_stream
        )
        root.mapping[PdfName("Metadata")] = xmp_ref

        # 4. Add /OutputIntents with an sRGB ICC v2 profile. Converting a
        # document that already carries this apparatus replaces it rather than
        # appending a second copy beside it.
        intents_existing = root.mapping.get(PdfName("OutputIntents"))
        intent_existing, profile_existing = self._existing_output_intent(
            intents_existing
        )

        icc_bytes = _minimal_srgb_icc_profile()
        icc_ref = self._keep_or_register_profile(profile_existing, icc_bytes)

        output_intent = PdfDictionary(
            {
                PdfName("Type"): PdfName("OutputIntent"),
                PdfName("S"): PdfName("GTS_PDFA1"),
                PdfName("OutputConditionIdentifier"): PdfString("sRGB IEC61966-2.1"),
                PdfName("Info"): PdfString("sRGB IEC61966-2.1"),
                PdfName("DestOutputProfile"): icc_ref,
            }
        )
        intent_ref = self._register_replacing(intent_existing, output_intent)

        intents_array = PdfArray([intent_ref])
        intents_ref = self._register_replacing(intents_existing, intents_array)
        root.mapping[PdfName("OutputIntents")] = intents_ref

        # 5. Ensure a trailer /ID is present (required by PDF/A).
        if PdfName("ID") not in self._cos_doc.trailer.mapping:
            id1 = EncryptionUtils.generate_file_id()
            id2 = EncryptionUtils.generate_file_id()
            self.file_id = [id1, id2]
            self._cos_doc.trailer.mapping[PdfName("ID")] = PdfArray(
                [PdfString(id1), PdfString(id2)]
            )

        # 6. Set the PDF header version the part is defined against
        # (PDF/A-1 -> 1.4, PDF/A-2/3 -> 1.7, PDF/A-4 -> 2.0). Parts 1-3 cap it;
        # part 4 *is* PDF 2.0, so an older header is wrong rather than merely
        # conservative and is raised to it.
        target = PDFA_HEADER_VERSION[level_norm[:1]]
        limit = float(target)
        current = conformance._parse_pdf_version(self.pdf_version or "")
        if current is None or current > limit or (limit >= 2.0 and current < limit):
            self.pdf_version = target

        # 7. Automatic font embedding. The bundled metric-compatible
        # substitutes go in first, since the Standard-14 families need no
        # external font and are the same on every machine; what is left is
        # resolved against the font sources the caller named -- a directory
        # here, or the document's own ``font_substitution``, which is what the
        # renderer already substitutes from.
        self.embed_missing_fonts(lookup_directory=font_lookup_directory)
        # Normalize DeviceCMYK content color to RGB under the sRGB OutputIntent.
        self._normalize_cmyk_content()
        # PDF/A-1 forbids transparency groups; drop the ones that are inert.
        if level_norm.startswith("1"):
            dropped = self._drop_inert_transparency_groups()
            if dropped:
                logger.info("Removed %d inert transparency group(s).", dropped)

        logger.info(
            "PDF/A conversion complete for level %s. Checking remaining issues.", level
        )

        # 8. Return any compliance issues that remain (e.g. font warnings,
        #    transparency or prohibited annotations that cannot be auto-fixed).
        return self.check_pdfa_compliance(level)

    def convert_to_pdfx(
        self,
        standard: str = "PDF/X-4",
        *,
        icc_profile: bytes | bytearray | str | Path | None = None,
        output_condition_identifier: str | None = None,
        output_condition: str | None = None,
        registry_name: str = "http://www.color.org",
        trapped: str | bool = "False",
        title: str | None = None,
        font_lookup_directory: str | Path | None = None,
    ) -> list[str]:
        """Bring this document toward a PDF/X conformance level, in place.

        What the conversion can do on its own:

        - Strips what PDF/X prohibits outright: document and page additional
          actions, document-level JavaScript, XFA, and -- for the parts written
          against PDF 1.4 -- optional content.
        - Gives every page a ``/TrimBox`` when it has neither trim nor art box,
          taking the crop box (or the media box) as the trimmed size, and drops
          the ``/ArtBox`` where a page carries both, since PDF/X asks for one of
          the two and not for both.
        - States the trapping status, which PDF/X requires and ISO 32000-1
          leaves optional.
        - Writes the identification the part asks for, in the place the part
          asks for it: the information dictionary plus the ``pdfx`` XMP schema
          up to ISO 15930-6, the ``pdfxid`` schema alone for PDF/X-4 (and the
          legacy information-dictionary keys are *removed* for it).
        - Writes the output intent, and embeds *icc_profile* as its
          ``/DestOutputProfile``.
        - Embeds the bundled substitutes for any unembedded Standard-14 font, as
          the PDF/A conversion does.

        What it will not do is **invent a printing condition**. The output
        intent is the promise a PDF/X file makes about the press it was prepared
        for, so where one is needed and none is available -- no *icc_profile*,
        no usable intent already in the document -- the conversion leaves the
        requirement in the list it returns rather than embedding a profile
        nobody chose. The one exception is a standard that permits an RGB intent
        (parts 3 and 4): there the bundled sRGB profile is a real, registered
        characterization, so it is used as the default and logged. Part 1 admits
        no RGB intent, so converting to it without a CMYK profile reports the
        profile as missing.

        Colour is **not converted**: a part-1 target with RGB content reports
        the RGB rather than guessing a separation for it, exactly as an
        unembeddable font is reported rather than substituted.

        Args:
            standard: the target level; see :meth:`check_pdfx_compliance`.
            icc_profile: the characterized printing condition, as ICC profile
                bytes or a path to a ``.icc``/``.icm`` file.
            output_condition_identifier: ``/OutputConditionIdentifier``, the
                name of that printing condition (for example
                ``"FOGRA39"``). Defaults to the profile's own description where
                one can be read, and otherwise to ``"Custom"``.
            output_condition: ``/OutputCondition``, a human-readable note about
                the intended printing condition.
            registry_name: ``/RegistryName``, where the identifier is registered.
            trapped: ``True``/``False`` (or the strings), written to ``/Trapped``.
                ``"Unknown"`` is refused: PDF/X exists to answer this question.
            title: ``dc:title`` for the XMP packet, and ``/Title`` for parts
                that keep an information dictionary. Defaults to the document's
                existing title.
            font_lookup_directory: searched for the programs of unembedded
                fonts before the bundled substitutes are tried.

        Returns:
            The compliance issues that remain, which is
            ``check_pdfx_compliance(standard)[0]``. An empty list means the
            document now passes this library's checks for that level.

        Raises:
            AsposePdfException: if the document is disposed, has no loaded COS
                structure, or is encrypted (PDF/X prohibits encryption).
            PdfValidationException: if *trapped* is not a yes-or-no answer.
            ValueError: if *standard* is not a level this library knows.
        """
        self._ensure_not_disposed()

        if self._cos_doc is None:
            raise AsposePdfException(
                "convert_to_pdfx requires a document loaded from file or bytes. "
                "Use SimplePdf.from_file() or SimplePdf.from_bytes() first."
            )
        if self.encrypted:
            raise AsposePdfException(
                "PDF/X prohibits encryption. "
                "Decrypt the document before converting to PDF/X."
            )
        root = self._resolve(self._cos_doc.trailer.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            raise AsposePdfException(
                "Cannot locate the PDF catalog (/Root). The document may be corrupt."
            )

        name = conformance.normalize_pdfx_standard(standard)
        rules = conformance.PDFX_STANDARDS[name]
        trapped_name = _pdfx_trapped_name(trapped)

        # 1. Prohibited constructs, at the catalog and on every page.
        root.mapping.pop(PdfName("AA"), None)
        if not rules.allows_optional_content:
            root.mapping.pop(PdfName("OCProperties"), None)
        names_obj = self._resolve(root.mapping.get(PdfName("Names")))
        if isinstance(names_obj, PdfDictionary):
            names_obj.mapping.pop(PdfName("JavaScript"), None)
        acro = self._resolve(root.mapping.get(PdfName("AcroForm")))
        if isinstance(acro, PdfDictionary):
            acro.mapping.pop(PdfName("XFA"), None)
        for i in range(len(self.pages)):
            page = self._get_page_dict(i)
            if isinstance(page, PdfDictionary):
                page.mapping.pop(PdfName("AA"), None)

        # 2. The trimmed size of every page.
        self._pdfx_ensure_trim_boxes()

        # 3. Trapping status and title, both in the information dictionary.
        resolved_title = (
            title
            if title is not None
            else (self.metadata.get("Title", "").strip() or None)
        )
        self.metadata["Trapped"] = trapped_name
        if resolved_title:
            self.metadata["Title"] = resolved_title

        # 4. Identification, in the place this part puts it.
        if rules.info_version is None:
            # Part 4 identifies itself in XMP alone, and a stale
            # information-dictionary key contradicts it.
            for key in ("GTS_PDFXVersion", "GTS_PDFXConformance"):
                self.metadata.pop(key, None)
        else:
            self.metadata["GTS_PDFXVersion"] = rules.info_version
            if rules.info_conformance is not None:
                self.metadata["GTS_PDFXConformance"] = rules.info_conformance
            else:
                self.metadata.pop("GTS_PDFXConformance", None)

        # 5. The XMP packet, unfiltered as every standard here requires.
        xmp_bytes = _make_pdfx_xmp(
            rules,
            resolved_title,
            document_id=_pdfx_uuid(),
            instance_id=_pdfx_uuid(),
            timestamp=_pdfx_xmp_timestamp(),
        )
        xmp_stream = PdfStream(
            content=xmp_bytes,
            mapping={
                PdfName("Type"): PdfName("Metadata"),
                PdfName("Subtype"): PdfName("XML"),
                PdfName("Length"): PdfNumber(len(xmp_bytes)),
            },
        )
        root.mapping[PdfName("Metadata")] = self._register_replacing(
            root.mapping.get(PdfName("Metadata")), xmp_stream
        )

        # 6. The output intent.
        self._pdfx_write_output_intent(
            root,
            rules,
            icc_profile=icc_profile,
            identifier=output_condition_identifier,
            condition=output_condition,
            registry_name=registry_name,
        )

        # 7. A file identifier, which the identification clause asks for.
        if PdfName("ID") not in self._cos_doc.trailer.mapping:
            id1 = EncryptionUtils.generate_file_id()
            id2 = EncryptionUtils.generate_file_id()
            self.file_id = [id1, id2]
            self._cos_doc.trailer.mapping[PdfName("ID")] = PdfArray(
                [PdfString(id1), PdfString(id2)]
            )

        # 8. The header version. ISO 15930-4 clause 5 says the header shall not
        # be used to decide conformance, so this is not a requirement being
        # satisfied -- it is the file describing the features it may now use.
        # It is only ever raised: lowering it would misdescribe what is there.
        current = conformance._parse_pdf_version(self.pdf_version or "")
        target = float(rules.base_pdf_version)
        if current is None or current < target:
            self.pdf_version = rules.base_pdf_version

        # 9. Fonts, as for PDF/A: the bundled substitutes first, then whatever
        # font sources the caller named.
        self.embed_missing_fonts(lookup_directory=font_lookup_directory)

        logger.info("PDF/X conversion complete for %s.", name)
        return self.check_pdfx_compliance(name)[0]

    def _pdfx_ensure_trim_boxes(self) -> None:
        """Give every page one of the two boxes PDF/X asks for.

        A page with neither gets a ``/TrimBox`` of its crop box -- which is the
        area a reader already shows, so the trimmed size this states is the page
        as it looks -- falling back to the media box. A page carrying *both*
        loses its ``/ArtBox``: the two are two answers to one question, and the
        trim box is the one that names the finished sheet.
        """
        for i in range(len(self.pages)):
            page = self._get_page_dict(i)
            if not isinstance(page, PdfDictionary):
                continue
            has_trim = PdfName("TrimBox") in page.mapping
            has_art = PdfName("ArtBox") in page.mapping
            if has_trim and has_art:
                del page.mapping[PdfName("ArtBox")]
                logger.info(
                    "Page %d carried both /TrimBox and /ArtBox; kept the trim box.",
                    i + 1,
                )
                continue
            if has_trim or has_art:
                continue
            rect = self.get_page_crop_box(i) or self._page_media_box(i)
            if rect is None:
                continue
            page.mapping[PdfName("TrimBox")] = PdfArray(
                [PdfNumber(float(v)) for v in rect[:4]]
            )

    def _pdfx_write_output_intent(
        self,
        root: PdfDictionary,
        rules: Any,
        *,
        icc_profile: bytes | bytearray | str | Path | None,
        identifier: str | None,
        condition: str | None,
        registry_name: str,
    ) -> None:
        """Write the ``/GTS_PDFX`` output intent, or leave the lack of one.

        An intent already in the document is replaced rather than joined, so
        converting twice does not leave two of them; its profile stream is kept
        when it holds the same bytes (see :meth:`_keep_or_register_profile`).
        """
        profile_bytes = _pdfx_profile_bytes(icc_profile, self._load_budget)
        existing_intents = root.mapping.get(PdfName("OutputIntents"))
        intent_existing, profile_existing = self._existing_output_intent(
            existing_intents
        )

        if profile_bytes is None:
            kept = self._pdfx_usable_profile(profile_existing, rules)
            if kept is not None:
                profile_bytes = kept
            elif rules.allows_device_independent_colour:
                # A standard that accepts an RGB intent can have a real one: the
                # bundled sRGB profile is the characterization it names, not a
                # made-up press condition.
                profile_bytes = _minimal_srgb_icc_profile()
                identifier = identifier or "sRGB IEC61966-2.1"
                condition = condition or "sRGB IEC61966-2.1"
                logger.info(
                    "No ICC profile supplied for %s; using the bundled sRGB "
                    "profile as the output intent.",
                    rules.name,
                )
            else:
                logger.warning(
                    "No CMYK ICC profile supplied for %s, and the document "
                    "carries none; the output intent is left unwritten.",
                    rules.name,
                )
                return

        space = _icc_profile_color_space(profile_bytes)
        icc_ref = self._keep_or_register_profile(profile_existing, profile_bytes)
        intent = PdfDictionary(
            {
                PdfName("Type"): PdfName("OutputIntent"),
                PdfName("S"): PdfName(conformance.PDFX_OUTPUT_INTENT_SUBTYPE),
                PdfName("OutputConditionIdentifier"): PdfString(
                    identifier or _pdfx_profile_description(profile_bytes) or "Custom"
                ),
                PdfName("DestOutputProfile"): icc_ref,
            }
        )
        if condition:
            intent.mapping[PdfName("OutputCondition")] = PdfString(condition)
            intent.mapping[PdfName("Info")] = PdfString(condition)
        elif space is not None:
            intent.mapping[PdfName("Info")] = PdfString(
                f"{space} output intent"
            )
        if registry_name:
            intent.mapping[PdfName("RegistryName")] = PdfString(registry_name)

        intent_ref = self._register_replacing(intent_existing, intent)
        intents_ref = self._register_replacing(
            existing_intents, PdfArray([intent_ref])
        )
        root.mapping[PdfName("OutputIntents")] = intents_ref

    def _pdfx_usable_profile(self, profile_ref: Any, rules: Any) -> bytes | None:
        """The bytes of an existing ``/DestOutputProfile`` this part can use."""
        profile = self._resolve(profile_ref)
        if not isinstance(profile, PdfStream):
            return None
        try:
            data = self._decode_cos_stream(profile, profile_ref)
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return None
        space = _icc_profile_color_space(data)
        if space is None:
            return None
        if space == "RGB" and not rules.allows_device_independent_colour:
            return None
        return data

    def _pdfa4_info_problems(self) -> list[str]:
        """``/Info`` violations of ISO 19005-4 6.1.3, which only part 4 has.

        Test 4: the ``Info`` key shall not be in the trailer unless the catalog
        has a ``/PieceInfo``. Test 5: where it is there, the dictionary shall
        hold nothing but ``/ModDate``. veraPDF enforces both, and this used to
        report a part-4 file carrying a full information dictionary as valid.
        """
        if self._cos_doc is None:
            return []

        # What the next save would write, not only what the graph holds now:
        # ``metadata`` is where /Info comes from, and an entry set through
        # ``doc.info`` has not reached the trailer yet. Reading only one of the
        # two would pass a document that is about to be written non-conformant.
        keys = {str(name) for name in self.metadata}
        info = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Info")))
        if isinstance(info, PdfDictionary):
            keys |= {key.name.lstrip("/") for key in info.mapping}
        if not keys:
            return []

        root = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not (isinstance(root, PdfDictionary) and PdfName("PieceInfo") in root.mapping):
            return [
                "PDF/A-4 prohibits /Info in the trailer unless the catalog has "
                "a /PieceInfo (ISO 19005-4 6.1.3)."
            ]
        extra = sorted(name for name in keys if name != "ModDate")
        if extra:
            return [
                "PDF/A-4 allows only /ModDate in /Info; found "
                + ", ".join(f"/{name}" for name in extra)
                + " (ISO 19005-4 6.1.3)."
            ]
        return []

    def _pdfa4_restrict_info(self, root: PdfDictionary) -> None:
        """Bring ``/Info`` within what PDF/A-4 allows (ISO 19005-4 6.1.3).

        Two rules, and veraPDF enforces both: the ``Info`` key shall not be in
        the trailer at all unless the catalog carries a ``/PieceInfo``, and where
        it is allowed the dictionary shall hold nothing but ``/ModDate``. Part 4
        dropped the ``/Title`` requirement that parts 1 to 3 have and replaced it
        with this prohibition, so a document converted to part 4 loses the
        information dictionary it would have gained under any earlier part.

        Both halves are needed. ``metadata`` is what the save writes ``/Info``
        from, so clearing it is what keeps the dictionary out; and dropping the
        COS entries as well catches the ones that view cannot see --
        ``_drop_removed_info_entries`` deliberately keeps an entry whose value
        has no text form, which would otherwise survive into a part-4 file.
        """
        keep = PdfName("PieceInfo") in root.mapping
        mod_date = self.metadata.get("ModDate")
        self.metadata.clear()

        info_ref = self._cos_doc.trailer.mapping.get(PdfName("Info"))
        info_dict = self._resolve(info_ref)
        if not keep:
            self._cos_doc.trailer.mapping.pop(PdfName("Info"), None)
            return

        if isinstance(info_dict, PdfDictionary):
            if mod_date is None:
                existing = self._resolve(info_dict.mapping.get(PdfName("ModDate")))
                mod_date = _info_cos_text(existing) if existing is not None else None
            for key in list(info_dict.mapping):
                if key != PdfName("ModDate"):
                    del info_dict.mapping[key]
        if mod_date is not None:
            self.metadata["ModDate"] = mod_date

    def _pdfa_remediate_pages(self) -> None:
        """Strip page additional actions and normalise annotation flags.

        For every annotation other than ``/Popup`` this sets the Print flag and
        clears the Hidden, NoView and Invisible flags, matching the PDF/A rule
        that annotations be visible when printed. Prohibited annotation
        subtypes and transparency are *not* removed here (that would discard
        content); they remain in the issues returned by ``convert_to_pdfa``.
        """
        if self._cos_doc is None:
            return
        for i in range(len(self.pages)):
            page = self._get_page_dict(i)
            if not isinstance(page, PdfDictionary):
                continue
            page.mapping.pop(PdfName("AA"), None)
            annots = self._resolve(page.mapping.get(PdfName("Annots")))
            if not isinstance(annots, PdfArray):
                continue
            for ref in annots.items:
                annot = self._resolve(ref)
                if not isinstance(annot, PdfDictionary):
                    continue
                if self._get_name(annot.mapping.get(PdfName("Subtype"))) == "Popup":
                    continue
                flags_obj = self._resolve(annot.mapping.get(PdfName("F")))
                flags = int(flags_obj.value) if isinstance(flags_obj, PdfNumber) else 0
                flags |= conformance.ANNOT_FLAG_PRINT
                flags &= ~(
                    conformance.ANNOT_FLAG_HIDDEN
                    | conformance.ANNOT_FLAG_NOVIEW
                    | conformance.ANNOT_FLAG_INVISIBLE
                )
                annot.mapping[PdfName("F")] = PdfNumber(flags)

    def convert_to_pdfua(
        self,
        *,
        language: str = "en",
        title: str | None = None,
        auto_tag: bool = False,
        part: int = 1,
    ) -> list[str]:
        """Add the catalog-level PDF/UA prerequisites to this document in place.

        Creates the *structural shell* a PDF/UA-1 document needs at the catalog
        level: a ``/StructTreeRoot`` (an empty one is created if absent),
        ``/MarkInfo`` with ``/Marked true``, a document ``/Lang``,
        ``/ViewerPreferences`` with ``/DisplayDocTitle true``, an ``/Info``
        ``/Title``, and an XMP metadata stream declaring ``pdfuaid:part = 1``
        (merged into any existing packet so a combined PDF/A + PDF/UA identifier
        is preserved).

        This makes :meth:`check_pdfua_compliance` pass. By default it does **not**
        generate a real tag tree, alternate texts, or reading order — those
        require semantic knowledge of the content. Pass ``auto_tag=True`` to
        heuristically tag existing page text (see :meth:`auto_tag`) into a real
        (if coarse) structure tree first. Either way the result is a PDF/UA-ready
        document, not certified accessibility.

        Args:
            language: BCP 47 language tag written to the catalog ``/Lang``.
            title: Document title; falls back to any existing title, else
                ``"Untitled"``.
            auto_tag: When ``True``, infer a structure tree from existing page
                text before building the shell (one ``/P``/``/H1`` per text
                object). Images and fine reading order are still not inferred.

        Returns:
            Remaining PDF/UA issues (empty when the shell is complete).

        Raises:
            AsposePdfException: If the document is disposed, has no loaded COS
                structure, or is encrypted.
        """
        self._ensure_not_disposed()
        if self._cos_doc is None:
            raise AsposePdfException(
                "convert_to_pdfua requires a document loaded from file or bytes. "
                "Use SimplePdf.from_file() or SimplePdf.from_bytes() first."
            )
        if self.encrypted:
            raise AsposePdfException(
                "Decrypt the document before adding PDF/UA structure."
            )

        # Optionally infer a real tag tree from existing page text first; the
        # shell built below only fills the catalog-level prerequisites and uses
        # setdefault, so it never clobbers the auto-tagged structure.
        if auto_tag:
            self.auto_tag()

        root = self._resolve(self._cos_doc.trailer.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            raise AsposePdfException(
                "Cannot locate the PDF catalog (/Root). The document may be corrupt."
            )

        # Resolve a title (argument > metadata > existing /Info > "Untitled").
        title = (title or self.metadata.get("Title", "") or "").strip()
        info_ref = self._cos_doc.trailer.get(PdfName("Info"))
        info_dict = self._resolve(info_ref)
        if not title and isinstance(info_dict, PdfDictionary):
            existing = self._resolve(info_dict.mapping.get(PdfName("Title")))
            if isinstance(existing, PdfString) and existing.value:
                title = decode_pdf_text_string(existing)
        if not title:
            title = "Untitled"

        # /Info /Title, through ``metadata`` for the reason given in
        # ``convert_to_pdfa``: /Info has one writer.
        self.metadata["Title"] = title

        # /StructTreeRoot shell
        struct_root = self._resolve(root.mapping.get(PdfName("StructTreeRoot")))
        if not isinstance(struct_root, PdfDictionary):
            struct_root = PdfDictionary(
                {
                    PdfName("Type"): PdfName("StructTreeRoot"),
                    PdfName("K"): PdfArray([]),
                }
            )
            root.mapping[PdfName("StructTreeRoot")] = self._cos_doc.register_object(
                struct_root
            )
        else:
            struct_root.mapping.setdefault(PdfName("Type"), PdfName("StructTreeRoot"))
        # A /ParentTree is required once the tree carries marked content; add an
        # empty one so the shell is structurally complete and stays valid as
        # real tagging is layered on later.
        struct_root.mapping.setdefault(
            PdfName("ParentTree"), PdfDictionary({PdfName("Nums"): PdfArray([])})
        )

        # /MarkInfo /Marked true (and never /Suspects true)
        mark_info = self._resolve(root.mapping.get(PdfName("MarkInfo")))
        if not isinstance(mark_info, PdfDictionary):
            mark_info = PdfDictionary({})
            root.mapping[PdfName("MarkInfo")] = mark_info
        mark_info.mapping[PdfName("Marked")] = PdfBoolean(True)
        suspects = self._resolve(mark_info.mapping.get(PdfName("Suspects")))
        if isinstance(suspects, PdfBoolean) and suspects.value:
            mark_info.mapping[PdfName("Suspects")] = PdfBoolean(False)

        # /Lang
        root.mapping[PdfName("Lang")] = PdfString(language)

        # /ViewerPreferences /DisplayDocTitle true
        viewer = self._resolve(root.mapping.get(PdfName("ViewerPreferences")))
        if not isinstance(viewer, PdfDictionary):
            viewer = PdfDictionary({})
            root.mapping[PdfName("ViewerPreferences")] = viewer
        viewer.mapping[PdfName("DisplayDocTitle")] = PdfBoolean(True)

        # Pages carrying annotations require structure tab order (/Tabs /S).
        for i in range(len(self.pages)):
            page = self._get_page_dict(i)
            if not isinstance(page, PdfDictionary):
                continue
            annots = self._resolve(page.mapping.get(PdfName("Annots")))
            if isinstance(annots, PdfArray) and annots.items:
                page.mapping[PdfName("Tabs")] = PdfName("S")

        # XMP metadata declaring pdfuaid:part (merged into any existing packet).
        self._inject_pdfua_xmp(root, title, part)
        if part >= 2:
            # ISO 14289-2 is defined on PDF 2.0, and its structure types come
            # from the PDF 2.0 standard structure namespace rather than the
            # unqualified names part 1 used.
            self.pdf_version = "2.0"
            namespace_ref = self._declare_structure_namespace(root)
            if namespace_ref is not None:
                self._retag_into_namespace(root, namespace_ref)
            self._wrap_structure_in_document(root, namespace_ref)

        # PDF/UA requires every font used for rendering to be embedded
        # (ISO 14289-1 7.21.4.1, ISO 14289-2 8.4.5.5.1), which this used to
        # leave undone: a converted document failed its own check, and veraPDF,
        # for a Standard-14 font the converter can perfectly well supply. The
        # document's own font sources are consulted too, so a named font is
        # supplied here exactly as it is for PDF/A.
        self.embed_missing_fonts()

        logger.info("PDF/UA structure added; checking remaining issues.")
        return self.check_pdfua_compliance(part)[0]

    def _wrap_structure_in_document(self, root: PdfDictionary, namespace_ref: Any) -> None:
        """Give the structure tree the single ``Document`` root part 2 requires.

        ISO 14289-2 8.2.5.2, by way of ISO 32000-2 Annex L and ISO/TS 32005:
        "the structure tree root shall contain a single Document structure
        element as its only child". veraPDF states it three ways -- exactly one
        ``Document``, and no ``Hn`` or ``P`` directly under the root -- and
        failed every PDF/UA-2 document this converter produced, because the
        authored elements were attached to the root itself. Part 1 does not ask
        for the wrapper, which is why its output passed all along.

        Whatever the root held becomes the ``Document``'s children, in order,
        each re-parented to it. A root that already has one ``Document`` and
        nothing else is left alone, so converting twice changes nothing.
        """
        struct_entry = root.mapping.get(PdfName("StructTreeRoot"))
        struct_root = self._resolve(struct_entry)
        if not isinstance(struct_root, PdfDictionary):
            return

        kids = self._resolve(struct_root.mapping.get(PdfName("K")))
        if isinstance(kids, PdfArray):
            existing = list(kids.items)
        elif kids is None:
            existing = []
        else:
            existing = [struct_root.mapping.get(PdfName("K"))]

        if len(existing) == 1:
            only = self._resolve(existing[0])
            if (
                isinstance(only, PdfDictionary)
                and self._get_name(only.mapping.get(PdfName("S"))) == "Document"
            ):
                return

        document = PdfDictionary(
            {
                PdfName("Type"): PdfName("StructElem"),
                PdfName("S"): PdfName("Document"),
                PdfName("K"): PdfArray(existing),
            }
        )
        if namespace_ref is not None:
            document.mapping[PdfName("NS")] = namespace_ref
        if isinstance(struct_entry, PdfIndirectReference):
            document.mapping[PdfName("P")] = struct_entry
        document_ref = self._cos_doc.register_object(document)

        for item in existing:
            child = self._resolve(item)
            if isinstance(child, PdfDictionary):
                child.mapping[PdfName("P")] = document_ref
        struct_root.mapping[PdfName("K")] = PdfArray([document_ref])

    def _declare_structure_namespace(self, root: PdfDictionary) -> Any:
        """Declare the PDF 2.0 standard structure namespace; return its reference."""
        struct_root = self._resolve(root.mapping.get(PdfName("StructTreeRoot")))
        if not isinstance(struct_root, PdfDictionary):
            return None
        namespaces = self._resolve(struct_root.mapping.get(PdfName("Namespaces")))
        if not isinstance(namespaces, PdfArray):
            namespaces = PdfArray([])
            struct_root.mapping[PdfName("Namespaces")] = namespaces
        for item in namespaces.items:
            entry = self._resolve(item)
            if not isinstance(entry, PdfDictionary):
                continue
            uri = self._resolve(entry.mapping.get(PdfName("NS")))
            if isinstance(uri, PdfString) and (
                decode_pdf_text_string(uri) == PDF2_STRUCTURE_NS
            ):
                return item
        namespace = PdfDictionary(
            {
                PdfName("Type"): PdfName("Namespace"),
                PdfName("NS"): _pdf_text_string(PDF2_STRUCTURE_NS),
            }
        )
        reference = self._cos_doc.register_object(namespace)
        namespaces.items.append(reference)
        return reference

    def _retag_into_namespace(self, root: PdfDictionary, namespace_ref: Any) -> int:
        """Point every structure element at the PDF 2.0 standard namespace.

        Declaring the namespace on the structure root says it exists; it is
        each element's ``/NS`` that says the element's type is *drawn from* it.
        Without this a tree built for part 1 keeps unqualified names, which is
        what ISO 14289-2 replaced.

        An element that already names a namespace keeps it: that is somebody's
        deliberate choice, and a type from another vocabulary does not become a
        standard one by being relabelled. Returns how many elements were moved.
        """
        struct_root = self._resolve(root.mapping.get(PdfName("StructTreeRoot")))
        if not isinstance(struct_root, PdfDictionary):
            return 0
        moved = 0
        seen: set[int] = set()
        stack = [struct_root.mapping.get(PdfName("K"))]
        while stack:
            if len(seen) > _MAX_STRUCT_ELEMENTS:
                break
            node = self._resolve(stack.pop())
            if isinstance(node, PdfArray):
                stack.extend(node.items)
                continue
            if not isinstance(node, PdfDictionary):
                continue
            key = id(node)
            if key in seen:
                continue
            seen.add(key)
            if PdfName("S") in node.mapping:
                if PdfName("NS") not in node.mapping:
                    node.mapping[PdfName("NS")] = namespace_ref
                    moved += 1
                kids = node.mapping.get(PdfName("K"))
                if kids is not None:
                    stack.append(kids)
        return moved

    def _inject_pdfua_xmp(
        self, root: PdfDictionary, title: str, part: int = 1
    ) -> None:
        """Ensure the catalog ``/Metadata`` XMP declares ``pdfuaid:part = 1``.

        Merges into an existing XMP packet when one is present so a document
        that is already PDF/A keeps its ``pdfaid`` identifier.
        """
        xmp_bytes: bytes | None = None
        existing = self._resolve(root.mapping.get(PdfName("Metadata")))
        if isinstance(existing, PdfStream):
            try:
                packet = XmpPacket.parse(existing.content)
                packet.set_value(
                    "pdfuaid",
                    "part",
                    str(part),
                    uri=STANDARD_XMP_NAMESPACES["pdfuaid"],
                )
                revision = PDFUA_REVISIONS[part]
                if revision is not None:
                    packet.set_value(
                        "pdfuaid",
                        "rev",
                        revision,
                        uri=STANDARD_XMP_NAMESPACES["pdfuaid"],
                    )
                if packet.get("dc", "title") is None:
                    packet.add(
                        XmpField(
                            prefix="dc",
                            name="title",
                            namespace_uri=STANDARD_XMP_NAMESPACES["dc"],
                            value=XmpArray(
                                kind="Alt",
                                items=[XmpField(value=title, language="x-default")],
                            ),
                        )
                    )
                xmp_bytes = serialize_xmp(packet)
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                xmp_bytes = None
        if xmp_bytes is None:
            xmp_bytes = _make_pdfua_xmp(title, part)

        xmp_stream = PdfStream(
            content=xmp_bytes,
            mapping={
                PdfName("Type"): PdfName("Metadata"),
                PdfName("Subtype"): PdfName("XML"),
                PdfName("Length"): PdfNumber(len(xmp_bytes)),
            },
        )
        root.mapping[PdfName("Metadata")] = self._register_replacing(
            root.mapping.get(PdfName("Metadata")), xmp_stream
        )

    def _remove_pdfua_compliance(self, root: PdfDictionary) -> None:
        """Remove PDF/UA compliance markers from the document catalog.

        This removes:
        - /MarkInfo dictionary (entirely if present)
        - /StructTreeRoot dictionary (entirely if present)
        - /Lang entry from the catalog
        - pdfuaid:part and pdfuaid:rev from XMP metadata
        """
        # Remove /MarkInfo
        if root.mapping.get(PdfName("MarkInfo")) is not None:
            del root.mapping[PdfName("MarkInfo")]

        # Remove /StructTreeRoot
        if root.mapping.get(PdfName("StructTreeRoot")) is not None:
            del root.mapping[PdfName("StructTreeRoot")]

        # Remove /Lang
        if root.mapping.get(PdfName("Lang")) is not None:
            del root.mapping[PdfName("Lang")]

        # Remove PDF/UA identifiers from XMP metadata
        self._remove_pdfua_from_xmp(root)

        # Garbage collect unreachable objects to ensure old PDF/UA data
        # is not written to the file.
        self.garbage_collect()

    def _remove_pdfua_from_xmp(self, root: PdfDictionary) -> None:
        """Remove pdfuaid:part and pdfuaid:rev from the XMP metadata."""
        existing = self._resolve(root.mapping.get(PdfName("Metadata")))
        if not isinstance(existing, PdfStream):
            return

        try:
            packet = XmpPacket.parse(existing.content)

            # Remove pdfuaid:part
            part_field = packet.get("pdfuaid", "part")
            if part_field is not None:
                # Find and remove the field from the packet's fields
                for i, fld in enumerate(packet.fields):
                    if fld is part_field:
                        del packet.fields[i]
                        break

            # Remove pdfuaid:rev
            rev_field = packet.get("pdfuaid", "rev")
            if rev_field is not None:
                for i, fld in enumerate(packet.fields):
                    if fld is rev_field:
                        del packet.fields[i]
                        break

            # If the XMP packet has no other fields, we can leave it empty
            # or remove the Metadata entry entirely. We keep the XMP packet
            # but with the PDF/UA identifiers removed.
            new_xmp_bytes = serialize_xmp(packet)

            new_xmp_stream = PdfStream(
                content=new_xmp_bytes,
                mapping={
                    PdfName("Type"): PdfName("Metadata"),
                    PdfName("Subtype"): PdfName("XML"),
                    PdfName("Length"): PdfNumber(len(new_xmp_bytes)),
                },
            )
            root.mapping[PdfName("Metadata")] = self._register_replacing(
                existing, new_xmp_stream
            )
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            # If we can't parse/modify the XMP, just skip it
            pass

    def _remove_pdfa_compliance(self, root: PdfDictionary) -> None:
        """Remove PDF/A compliance markers from the document catalog.

        This removes:
        - /OutputIntents array (entirely if present)
        - pdfaid:part, pdfaid:rev, pdfaid:conformance from XMP metadata
        """
        # Remove /OutputIntents
        if root.mapping.get(PdfName("OutputIntents")) is not None:
            del root.mapping[PdfName("OutputIntents")]

        # Remove PDF/A identifiers from XMP metadata
        self._remove_pdfa_from_xmp(root)

        # Garbage collect unreachable objects to ensure old PDF/A data
        # is not written to the file.
        self.garbage_collect()

    def _remove_pdfa_from_xmp(self, root: PdfDictionary) -> None:
        """Remove pdfaid:part, pdfaid:rev, and pdfaid:conformance from XMP metadata."""
        existing = self._resolve(root.mapping.get(PdfName("Metadata")))
        if not isinstance(existing, PdfStream):
            return

        try:
            packet = XmpPacket.parse(existing.content)

            # Remove pdfaid:part
            part_field = packet.get("pdfaid", "part")
            if part_field is not None:
                for i, fld in enumerate(packet.fields):
                    if fld is part_field:
                        del packet.fields[i]
                        break

            # Remove pdfaid:rev
            rev_field = packet.get("pdfaid", "rev")
            if rev_field is not None:
                for i, fld in enumerate(packet.fields):
                    if fld is rev_field:
                        del packet.fields[i]
                        break

            # Remove pdfaid:conformance
            conf_field = packet.get("pdfaid", "conformance")
            if conf_field is not None:
                for i, fld in enumerate(packet.fields):
                    if fld is conf_field:
                        del packet.fields[i]
                        break

            new_xmp_bytes = serialize_xmp(packet)

            new_xmp_stream = PdfStream(
                content=new_xmp_bytes,
                mapping={
                    PdfName("Type"): PdfName("Metadata"),
                    PdfName("Subtype"): PdfName("XML"),
                    PdfName("Length"): PdfNumber(len(new_xmp_bytes)),
                },
            )
            root.mapping[PdfName("Metadata")] = self._register_replacing(
                existing, new_xmp_stream
            )
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            # If we can't parse/modify the XMP, just skip it
            pass

    def embed_missing_fonts(
        self,
        *,
        options: Any = None,
        lookup_directory: Path | str | None = None,
        bundled: bool = True,
    ) -> list[str]:
        """Embed a real program for every non-embedded font a face can be found for.

        PDF/A, PDF/UA and PDF/X all require every font used for rendering to be
        embedded, and a document that names ``Arial`` without carrying it cannot
        be made to conform by any amount of rewriting -- the program is not in
        the file. What *can* be done is to supply it, which is what this does:
        the font sources the renderer already substitutes from
        (:class:`~aspose_pdf.font_substitution.FontSubstitutionOptions` -- named
        directories, programs handed over, the machine's own fonts) are indexed
        by their **real** ``name`` tables and a face is resolved for each
        missing font, exactly as the rasterizer resolves one to draw with. The
        difference is that this writes it into the file, so the document carries
        the font from then on.

        The face is matched on the font's own ``/BaseFont`` name, refined by the
        descriptor's bold/italic signals, and its advances are **not** imposed
        on the page: the document's own ``/Widths`` stay, so a substituted face
        changes which glyphs are drawn and never where they sit. That is the
        same contract the renderer's substitution has always had, and what a
        viewer does with a font it does not have -- with the same consequence,
        that a face whose advances differ from the named font's draws at the
        named font's spacing, which can run its glyphs together.

        The program is attached through the key its kind uses and ``/Subtype``
        is corrected to match (ISO 32000-1 Table 122), since a TrueType program
        under a ``/Type1`` font is not an embedded font at all. A directory
        named here is searched the same way: by what each face *is*, not by
        what its file is called. Matching filenames meant ``arial.ttf`` was
        missed for ``Arial``, ``Arial.otf`` produced a Type 1 key over an
        OpenType program -- which the compliance check then reported as not
        embedded at all -- and the AcroForm's own fonts were never looked at.

        A **Standard-14** family, and Symbol and ZapfDingbats, need no font
        source at all: they are supplied from the bundled metric-compatible
        faces first, which is why this is worth calling with no arguments.
        Pass ``bundled=False`` to use only the sources named.

        Returns the fonts it could **not** supply, one message each: a name no
        indexed face answers to, a face whose outlines cannot be attached to
        that kind of font, and a composite font, whose CIDs index its original
        program's glyphs (see ``supported-features.md``). An empty list means
        every missing font now has a program.
        """
        from .font_resolver import resolver_for

        self._ensure_not_disposed()
        if self._cos_doc is None:
            return []
        if options is None and lookup_directory is not None:
            from aspose_pdf.font_substitution import FontSubstitutionOptions

            options = FontSubstitutionOptions(directories=[Path(lookup_directory)])
        if options is None:
            options = getattr(self, "_font_substitution", None)
        if bundled:
            self._embed_standard14_fonts()
        # No font source named is not the same as nothing to say: the fonts
        # the bundled faces could not cover are still missing, and the caller
        # asked which ones. The walk below reports them.
        resolver = resolver_for(options)

        from .font_authoring import prepare_authored_font
        from .font_subset import read_unicode_cmap
        from .glyph_outlines import TrueTypeOutlines

        unsupplied: list[str] = []
        cache: dict[bytes, dict | None] = {}

        def entry_for(face: Any) -> dict | None:
            """The attachable form of a resolved face, built once per program."""
            if face.data in cache:
                return cache[face.data]
            outlines = TrueTypeOutlines(face.data)
            if not outlines.ok:
                cache[face.data] = None
                return None
            try:
                metrics = prepare_authored_font(face.data).descriptor_metrics
            except FontEmbeddingException:
                cache[face.data] = None
                return None
            stream = PdfStream(
                bytes(face.data),
                {
                    PdfName("Length"): PdfNumber(len(face.data)),
                    PdfName("Length1"): PdfNumber(len(face.data)),
                },
            )
            cache[face.data] = {
                "ref": self._cos_doc.register_object(stream),
                "metrics": metrics,
                "unicode_to_gid": read_unicode_cmap(face.data) or {},
                "outlines": outlines,
                "upem": outlines.units_per_em or 1000,
                "key": face.name,
            }
            return cache[face.data]

        for font, where in self._rendering_font_dictionaries():
            subtype = self._get_name(font.mapping.get(PdfName("Subtype")))
            if subtype == "Type3":
                continue  # a Type 3 font carries its glyphs as content streams
            base_font = self._get_name(font.mapping.get(PdfName("BaseFont")))
            label = f"{base_font or '(unnamed font)'} in {where}"
            if subtype == "Type0":
                message = self._embed_descendant_font(font, where, resolver, entry_for)
                if message:
                    unsupplied.append(message)
                continue
            if subtype not in ("Type1", "MMType1", "TrueType"):
                continue
            descriptor = self._resolve(font.mapping.get(PdfName("FontDescriptor")))
            if isinstance(descriptor, PdfDictionary) and any(
                PdfName(key) in descriptor.mapping
                for key in ("FontFile", "FontFile2", "FontFile3")
            ):
                continue  # already embedded
            flags, italic, weight = self._descriptor_signals(descriptor)
            face = (
                resolver.by_name(
                    base_font, flags=flags, italic_angle=italic, font_weight=weight
                )
                if resolver is not None
                else None
            )
            if face is None:
                unsupplied.append(
                    f"No font source answers to {label}; name a directory or "
                    "hand over the program through FontSubstitutionOptions."
                )
                continue
            if face.is_cff:
                unsupplied.append(
                    f"The face found for {label} ({face.name}) keeps its "
                    "outlines in a CFF table, which cannot be attached to a "
                    f"/{subtype} font as a TrueType program."
                )
                continue
            entry = entry_for(face)
            if entry is None:
                unsupplied.append(
                    f"The face found for {label} ({face.name}) is not a usable "
                    "font program."
                )
                continue
            self._apply_embedded_substitute(font, descriptor, base_font, entry)
            logger.info("Embedded %s for %s", face.name, label)
        return unsupplied

    def _embed_descendant_font(
        self, font: PdfDictionary, where: str, resolver: Any, entry_for: Any
    ) -> str | None:
        """Supply a program for a composite font, or say why it cannot be.

        A ``CIDFontType2`` selects glyphs by **glyph index**, through
        ``/CIDToGIDMap``, so another program's glyphs are not the ones its CIDs
        name: the map has to be rebuilt. It can be, when the font says what its
        codes mean -- ``/ToUnicode`` gives the character for each CID and the
        face's own ``cmap`` gives that character's glyph -- which is the same
        route the renderer takes to draw a substituted composite font. The
        document's ``/W`` is left alone, so nothing moves.

        A ``CIDFontType0`` is refused: its CIDs index a CID-keyed CFF's charset,
        which no amount of remapping turns into a TrueType glyph order. So is a
        font whose ``/Encoding`` is not an Identity CMap, because then
        ``/ToUnicode``'s codes are not its CIDs.
        """
        base_font = self._get_name(font.mapping.get(PdfName("BaseFont")))
        label = f"{base_font or '(unnamed font)'} in {where}"
        descendants = self._resolve(font.mapping.get(PdfName("DescendantFonts")))
        items = descendants.items if isinstance(descendants, PdfArray) else []
        descendant = self._resolve(items[0]) if items else None
        if not isinstance(descendant, PdfDictionary):
            return f"The composite font {label} names no descendant font."
        kind = self._get_name(descendant.mapping.get(PdfName("Subtype")))
        descriptor = self._resolve(descendant.mapping.get(PdfName("FontDescriptor")))
        if isinstance(descriptor, PdfDictionary) and any(
            PdfName(key) in descriptor.mapping
            for key in ("FontFile", "FontFile2", "FontFile3")
        ):
            return None  # already embedded
        if kind != "CIDFontType2":
            return (
                f"{label} is a /{kind}, whose CIDs index a CID-keyed CFF's own "
                "charset; a replacement program cannot be mapped onto them."
            )
        # The rebuilt map is indexed by CID, and the only thing that says what
        # each CID means is /ToUnicode -- which is keyed by *character code*.
        # Under an Identity encoding the two are the same number (9.7.4.2);
        # under a predefined CMap a code reaches its CID through that CMap, so
        # taking codes for CIDs would index the table at the wrong places and
        # draw wrong glyphs. Better to say so than to do that quietly.
        encoding = self._get_name(font.mapping.get(PdfName("Encoding")))
        if encoding not in ("Identity-H", "Identity-V"):
            named = f"/{encoding}" if encoding else "an embedded CMap"
            return (
                f"{label} maps its codes to CIDs through {named}, so its "
                "/ToUnicode does not say what each CID means and a glyph map "
                "for another program cannot be built from it."
            )
        cid_to_unicode = self._cid_to_unicode(font)
        if not cid_to_unicode:
            return (
                f"{label} carries no /ToUnicode map, so there is nothing to say "
                "which character each CID stands for and no way to find it in "
                "another font."
            )
        flags, italic, weight = self._descriptor_signals(descriptor)
        face = None
        if resolver is not None:
            face = resolver.by_name(
                base_font, flags=flags, italic_angle=italic, font_weight=weight
            )
        if face is None and resolver is not None:
            # Nothing answers to the name, but a composite font also says which
            # character collection it is written for (9.7.3), and that is enough
            # to pick a face that covers the script.
            ordering = self._cid_system_ordering(descendant)
            face = resolver.by_ordering(
                ordering,
                serif=bool(flags & 2),
                bold=bool(weight and weight >= 600),
                italic=bool(italic),
            )
        if face is None:
            return (
                f"No font source answers to {label}; name a directory or hand "
                "over the program through FontSubstitutionOptions."
            )
        if face.is_cff:
            return (
                f"The face found for {label} ({face.name}) keeps its outlines "
                "in a CFF table, which a /CIDFontType2 cannot carry."
            )
        entry = entry_for(face)
        if entry is None:
            return (
                f"The face found for {label} ({face.name}) is not a usable "
                "font program."
            )
        if not isinstance(descriptor, PdfDictionary):
            descriptor = PdfDictionary({PdfName("Type"): PdfName("FontDescriptor")})
            descendant.mapping[PdfName("FontDescriptor")] = (
                self._cos_doc.register_object(descriptor)
            )
        descriptor.mapping[PdfName("FontFile2")] = entry["ref"]
        if base_font and PdfName("FontName") not in descriptor.mapping:
            descriptor.mapping[PdfName("FontName")] = PdfName(base_font)
        metrics = entry["metrics"]
        for name, value in (
            ("Flags", PdfNumber(int(metrics.get("Flags", 4)))),
            ("ItalicAngle", PdfNumber(float(metrics.get("ItalicAngle", 0.0)))),
            ("Ascent", PdfNumber(int(metrics.get("Ascent", 880)))),
            ("Descent", PdfNumber(int(metrics.get("Descent", -120)))),
            ("CapHeight", PdfNumber(int(metrics.get("CapHeight", 880)))),
            ("StemV", PdfNumber(int(metrics.get("StemV", 80)))),
        ):
            descriptor.mapping.setdefault(PdfName(name), value)
        bbox = metrics.get("FontBBox")
        if isinstance(bbox, (tuple, list)) and len(bbox) == 4:
            descriptor.mapping.setdefault(
                PdfName("FontBBox"), PdfArray([PdfNumber(int(v)) for v in bbox])
            )
        self._write_cid_to_gid_map(descendant, cid_to_unicode, entry)
        logger.info("Embedded %s for %s, remapping its CIDs", face.name, label)
        return None

    def _write_cid_to_gid_map(
        self, descendant: PdfDictionary, cid_to_unicode: dict, entry: dict
    ) -> None:
        """Point each CID at the glyph the supplied face holds for its character.

        A stream of two-byte glyph indices, indexed by CID (ISO 32000-1 9.7.4.2).
        A CID whose character the face does not have becomes glyph 0 -- the
        notdef box, which is the honest answer for a character the supplied font
        cannot draw, and better than a glyph belonging to something else.
        """
        unicode_to_gid = entry["unicode_to_gid"]
        highest = max(cid_to_unicode)
        self._load_budget.check(
            (highest + 1) * 2,
            "max_decoded_stream_bytes",
            "CIDToGIDMap for a supplied font",
        )
        table = bytearray((highest + 1) * 2)
        for cid, text in cid_to_unicode.items():
            if not text:
                continue
            gid = unicode_to_gid.get(ord(text[0]), 0)
            table[cid * 2] = (gid >> 8) & 0xFF
            table[cid * 2 + 1] = gid & 0xFF
        stream = PdfStream(
            bytes(table), {PdfName("Length"): PdfNumber(len(table))}
        )
        descendant.mapping[PdfName("CIDToGIDMap")] = self._cos_doc.register_object(
            stream
        )

    def _cid_system_ordering(self, descendant: PdfDictionary) -> str | None:
        """The character collection a descendant font declares, if any."""
        info = self._resolve(descendant.mapping.get(PdfName("CIDSystemInfo")))
        if not isinstance(info, PdfDictionary):
            return None
        ordering = self._resolve(info.mapping.get(PdfName("Ordering")))
        if isinstance(ordering, PdfString):
            return decode_pdf_text_string(ordering).strip() or None
        return None

    def _cid_to_unicode(self, font: PdfDictionary) -> dict[int, str]:
        """``CID -> text`` from a composite font's ``/ToUnicode``.

        The map is keyed by *character code*, which for the Identity encodings
        a composite font almost always uses is the CID itself (9.7.4.2). A code
        of another width is not a CID and is left out rather than guessed at:
        the point of the map here is to find each CID's character in another
        font, and a wrong character draws a wrong glyph.
        """
        codes = self._font_to_unicode_map(font) or {}
        out: dict[int, str] = {}
        for code, text in codes.items():
            if len(code) != 2 or not text:
                continue
            out[(code[0] << 8) | code[1]] = text
        return out

    def _font_program_carrier(
        self, font: PdfDictionary
    ) -> tuple[PdfDictionary | None, str | None]:
        """The dictionary that holds *font*'s program, and the kind that decides its key.

        A simple font is its own carrier. A **composite** font is not: Table 121
        gives a Type 0 font no ``/FontDescriptor`` at all, and 9.7.4 puts it on
        the descendant along with the program. Looking for the descriptor on the
        Type 0 font reported every CID font -- embedded or not -- as missing
        one, so a document carrying a perfectly good font could not be made to
        validate.

        ``(None, None)`` for a composite font that names no descendant, which is
        a malformed font rather than an unembedded one.
        """
        subtype = self._get_name(font.mapping.get(PdfName("Subtype")))
        if subtype != "Type0":
            return font, subtype
        descendants = self._resolve(font.mapping.get(PdfName("DescendantFonts")))
        items = descendants.items if isinstance(descendants, PdfArray) else []
        descendant = self._resolve(items[0]) if items else None
        if not isinstance(descendant, PdfDictionary):
            return None, None
        return descendant, self._get_name(descendant.mapping.get(PdfName("Subtype")))

    def _descriptor_signals(
        self, descriptor: Any
    ) -> tuple[int, float, float | None]:
        """Return ``(flags, italic_angle, font_weight)`` from a FontDescriptor."""
        flags, italic, weight = 0, 0.0, None
        if isinstance(descriptor, PdfDictionary):
            value = self._get_number(descriptor.mapping.get(PdfName("Flags")))
            if value is not None:
                flags = int(value)
            value = self._get_number(descriptor.mapping.get(PdfName("ItalicAngle")))
            if value is not None:
                italic = float(value)
            value = self._get_number(descriptor.mapping.get(PdfName("FontWeight")))
            if value is not None:
                weight = float(value)
        return flags, italic, weight

    def _rendering_font_dictionaries(self) -> list[tuple[PdfDictionary, str]]:
        """Every font dictionary this document renders with, and where it is.

        A page's own ``/Resources`` is not all of them. A form field's
        appearance is drawn with the fonts in the AcroForm's ``/DR``, an
        annotation's with the ones in its appearance stream's ``/Resources``,
        and a form XObject or a pattern brings its own. PDF/A and PDF/UA both
        require every font *used for rendering* to be embedded (ISO 19005-1
        6.3.4, ISO 19005-4 6.2.10.4.1, ISO 14289-1 7.21.4.1), and veraPDF reads
        that literally -- it fails a file whose only unembedded font is the
        ``/Helv`` in a form's default resources, which walking pages alone never
        finds.

        Each entry is the font dictionary and a phrase naming where it was
        reached, for a message that says which font a caller has to deal with --
        the **first** place it was reached, which is all a message needs.
        :meth:`_rendering_font_occurrences` is the same walk reporting every
        place, which is what an inventory wants.
        """
        found: list[tuple[PdfDictionary, str]] = []
        seen: set[int] = set()
        for font, _page_index, where in self._rendering_font_occurrences():
            if id(font) in seen:
                continue
            seen.add(id(font))
            found.append((font, where))
        return found

    def _rendering_font_occurrences(
        self,
    ) -> list[tuple[PdfDictionary, int | None, str]]:
        """Every *place* a font dictionary is reached, not every font.

        ``(font, page index or None, phrase)``: the same font may be reached
        from several pages, and the same page may reach several fonts. A
        ``None`` page is a font that belongs to no page -- the AcroForm's
        default resources, whose ``/Helv`` draws field appearances wherever the
        fields are.

        See :meth:`_rendering_font_dictionaries`, which is this reduced to one
        entry per font.
        """
        found: list[tuple[PdfDictionary, int | None, str]] = []
        visited: set[tuple[int, int | None]] = set()

        def add_fonts(
            resources: Any, where: str, page_index: int | None, depth: int = 0
        ) -> None:
            resources = self._resolve(resources)
            if not isinstance(resources, PdfDictionary) or depth > 8:
                return
            # Keyed by page as well as by resource dictionary: a resource
            # dictionary shared between pages is reached once *per page*, which
            # is the point of recording occurrences.
            mark = (id(resources), page_index)
            if mark in visited:
                return
            visited.add(mark)
            fonts = self._resolve(resources.mapping.get(PdfName("Font")))
            if isinstance(fonts, PdfDictionary):
                for font_ref in fonts.mapping.values():
                    font = self._resolve(font_ref)
                    if isinstance(font, PdfDictionary):
                        found.append((font, page_index, where))
            # A form XObject or a tiling pattern draws with resources of its own.
            for key in ("XObject", "Pattern"):
                nested = self._resolve(resources.mapping.get(PdfName(key)))
                if not isinstance(nested, PdfDictionary):
                    continue
                for entry in nested.mapping.values():
                    entry = self._resolve(entry)
                    if isinstance(entry, PdfDictionary):
                        add_fonts(
                            entry.mapping.get(PdfName("Resources")),
                            where,
                            page_index,
                            depth + 1,
                        )

        for index in range(len(self.pages)):
            page = self._get_page_dict(index)
            if not isinstance(page, PdfDictionary):
                continue
            where = f"page {index + 1}"
            add_fonts(page.mapping.get(PdfName("Resources")), where, index)
            annotations = self._resolve(page.mapping.get(PdfName("Annots")))
            if isinstance(annotations, PdfArray):
                for annotation in annotations.items:
                    annotation = self._resolve(annotation)
                    if not isinstance(annotation, PdfDictionary):
                        continue
                    appearance = self._resolve(annotation.mapping.get(PdfName("AP")))
                    if not isinstance(appearance, PdfDictionary):
                        continue
                    for stream in appearance.mapping.values():
                        stream = self._resolve(stream)
                        if isinstance(stream, PdfDictionary):
                            # /N may be a stream, or a dictionary of states.
                            add_fonts(
                                stream.mapping.get(PdfName("Resources")),
                                f"an annotation appearance on {where}",
                                index,
                            )
                            for state in stream.mapping.values():
                                state = self._resolve(state)
                                if isinstance(state, PdfDictionary):
                                    add_fonts(
                                        state.mapping.get(PdfName("Resources")),
                                        f"an annotation appearance on {where}",
                                        index,
                                    )

        catalog = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if isinstance(catalog, PdfDictionary):
            acroform = self._resolve(catalog.mapping.get(PdfName("AcroForm")))
            if isinstance(acroform, PdfDictionary):
                add_fonts(
                    acroform.mapping.get(PdfName("DR")),
                    "the form's default resources",
                    None,
                )
        return found

    def _embed_standard14_fonts(self) -> None:
        """Embed bundled substitutes for non-embedded Standard-14/symbol fonts.

        Standard-14 families and Symbol/ZapfDingbats resolve to bundled,
        metric-compatible faces (Liberation / DejaVu); any other non-embedded
        font returns no substitute key and is left for a lookup directory,
        remaining in the reported issues. Descriptor metrics and per-code
        ``/Widths`` come from the substitute, so the embedded font is
        self-consistent and renders as before.
        """
        if not self._cos_doc:
            return
        from .font_authoring import prepare_authored_font
        from .font_subset import read_unicode_cmap
        from .glyph_outlines import TrueTypeOutlines
        from .std_font_data import load_substitute_sfnt, resolve_substitute_key
        from .std_fonts import StandardFonts

        cache: dict[str, dict | None] = {}

        def substitute_for(key: str) -> dict | None:
            if key in cache:
                return cache[key]
            sfnt = load_substitute_sfnt(key)
            outlines = TrueTypeOutlines(sfnt) if sfnt else None
            if not sfnt or outlines is None or not outlines.ok:
                cache[key] = None
                return None
            try:
                metrics = prepare_authored_font(sfnt).descriptor_metrics
            except FontEmbeddingException:
                cache[key] = None
                return None
            stream = PdfStream(
                bytes(sfnt),
                {
                    PdfName("Length"): PdfNumber(len(sfnt)),
                    PdfName("Length1"): PdfNumber(len(sfnt)),
                },
            )
            cache[key] = {
                "ref": self._cos_doc.register_object(stream),
                "metrics": metrics,
                "unicode_to_gid": read_unicode_cmap(sfnt) or {},
                "outlines": outlines,
                "upem": outlines.units_per_em or 1000,
                "key": key,
            }
            return cache[key]

        for font, _where in self._rendering_font_dictionaries():
            subtype = self._get_name(font.mapping.get(PdfName("Subtype")))
            if subtype not in ("Type1", "TrueType", "MMType1"):
                continue  # composite fonts embed through their own path
            descriptor = self._resolve(font.mapping.get(PdfName("FontDescriptor")))
            if isinstance(descriptor, PdfDictionary) and any(
                PdfName(k) in descriptor.mapping
                for k in ("FontFile", "FontFile2", "FontFile3")
            ):
                continue  # already embedded
            base_font = self._get_name(font.mapping.get(PdfName("BaseFont")))
            clean = base_font.split("+")[-1] if base_font else ""
            if not StandardFonts.is_standard_font(clean):
                continue  # only Standard-14/Symbol/ZapfDingbats auto-embed;
                # arbitrary custom fonts still need the lookup directory
            flags, italic, weight = self._descriptor_signals(descriptor)
            key = resolve_substitute_key(
                clean, flags=flags, italic_angle=italic, font_weight=weight
            )
            if key is None:
                continue  # unrecognized custom font stays reported
            entry = substitute_for(key)
            if entry is not None:
                self._apply_embedded_substitute(font, descriptor, base_font, entry)

    def _apply_embedded_substitute(
        self, font: PdfDictionary, descriptor: Any, base_font: str | None, entry: dict
    ) -> None:
        """Attach the substitute program, descriptor metrics, and /Widths."""
        if not isinstance(descriptor, PdfDictionary):
            descriptor = PdfDictionary({PdfName("Type"): PdfName("FontDescriptor")})
            font.mapping[PdfName("FontDescriptor")] = self._cos_doc.register_object(
                descriptor
            )
        descriptor.mapping[PdfName("FontFile2")] = entry["ref"]
        # The substitute is an sfnt, and a font program may only be attached
        # through the key its kind uses: /FontFile2 is TrueType's (ISO 32000-1
        # table 122). Leaving the dictionary saying /Type1 put a TrueType
        # program under a Type 1 font, which is not an embedded font at all --
        # veraPDF reports exactly that, "the font program is not embedded",
        # while a naive look for any FontFile* key thinks it is there.
        font.mapping[PdfName("Subtype")] = PdfName("TrueType")
        if base_font and PdfName("FontName") not in descriptor.mapping:
            descriptor.mapping[PdfName("FontName")] = PdfName(base_font)
        metrics = entry["metrics"]
        for name, value in (
            ("Flags", PdfNumber(int(metrics.get("Flags", 32)))),
            ("ItalicAngle", PdfNumber(float(metrics.get("ItalicAngle", 0.0)))),
            ("Ascent", PdfNumber(int(metrics.get("Ascent", 728)))),
            ("Descent", PdfNumber(int(metrics.get("Descent", -210)))),
            ("CapHeight", PdfNumber(int(metrics.get("CapHeight", 688)))),
            ("StemV", PdfNumber(int(metrics.get("StemV", 80)))),
        ):
            descriptor.mapping.setdefault(PdfName(name), value)
        bbox = metrics.get("FontBBox")
        if isinstance(bbox, (tuple, list)) and len(bbox) == 4:
            descriptor.mapping.setdefault(
                PdfName("FontBBox"), PdfArray([PdfNumber(int(v)) for v in bbox])
            )
        if PdfName("Widths") not in font.mapping:
            first, last, widths = self._substitute_widths(font, entry)
            font.mapping[PdfName("FirstChar")] = PdfNumber(first)
            font.mapping[PdfName("LastChar")] = PdfNumber(last)
            font.mapping[PdfName("Widths")] = PdfArray(
                [PdfNumber(w) for w in widths]
            )

    def _winansi_code_to_unicode(self) -> dict[int, int]:
        """WinAnsiEncoding code -> Unicode scalar, via the bundled tables."""
        from .agl import base_encoding_table, glyph_name_to_unicode

        table = base_encoding_table("WinAnsiEncoding") or ()
        result: dict[int, int] = {}
        for code in range(min(256, len(table))):
            name = table[code]
            if name:
                mapped = glyph_name_to_unicode(name)
                if mapped is not None and len(mapped) == 1:
                    result[code] = ord(mapped)
        return result

    def _substitute_widths(
        self, font: PdfDictionary, entry: dict
    ) -> tuple[int, int, list[int]]:
        """Per-code advances (1000 units) for the embedded substitute face."""
        from .std_font_data import substitute_code_to_unicode

        first, last = 32, 255
        symbolic = substitute_code_to_unicode(entry["key"])
        if symbolic is not None:
            code_to_unicode = dict(symbolic)
        else:
            # Standard-14 Latin fonts often omit /Encoding; default to WinAnsi and
            # overlay any explicit /Encoding + /Differences the font declares.
            code_to_unicode = self._winansi_code_to_unicode()
            code_to_unicode.update(self._simple_code_to_unicode(font) or {})
        unicode_to_gid = entry["unicode_to_gid"]
        outlines = entry["outlines"]
        upem = entry["upem"]
        missing = int(entry["metrics"].get("MissingWidth", 0))
        widths: list[int] = []
        for code in range(first, last + 1):
            width = missing
            unicode_value = code_to_unicode.get(code)
            if unicode_value is not None:
                gid = unicode_to_gid.get(unicode_value)
                if gid:
                    advance = outlines.advance_width(gid)
                    if advance is not None:
                        width = round(advance * 1000 / upem)
            widths.append(width)
        return first, last, widths

    def _normalize_cmyk_content(self) -> None:
        """Rewrite DeviceCMYK color in page and form-XObject content to RGB.

        Converts the ``k``/``K`` operators and ``/DeviceCMYK`` color-space fills/
        strokes (``cs``/``CS`` + 4-operand ``sc``/``scn``) using the naive device
        conversion the renderer already applies, so appearance is unchanged, and
        rewrites CMYK **image XObjects** (``/DeviceCMYK`` and ICC-CMYK) to
        DeviceRGB. ``/Separation`` and ``/DeviceN`` are not touched and remain in
        the reported issues.
        """
        if not self._cos_doc:
            return
        # Every page, read through ``get_page_content``: counting
        # ``page_contents`` rewrote nothing on a streamed document, which came
        # out of ``convert_to_pdfa`` with its CMYK operators intact under the
        # sRGB OutputIntent the conversion had just installed. Only a page that
        # is actually rewritten materialises the document.
        for i in range(len(self.pages)):
            rewritten = self._rewrite_cmyk_content(self.get_page_content(i))
            if rewritten is not None:
                self._set_page_content(i, rewritten)
        # Image and form XObjects reachable from page resources. The COS
        # dictionary is needed here, not the plain-dict view _get_page_resources
        # returns, because these objects are rewritten in place.
        seen: set[int] = set()
        # Image metadata (colour space, bpc, filter) is resolved by CosExtractor;
        # it reads the same live COS objects, so rewrites here still land.
        extractor = CosExtractor(self._cos_doc, b"", budget=self._load_budget)
        spaces: set[int] = set()
        for i in range(len(self.pages)):
            resources = self._cos_page_resources(i)
            if isinstance(resources, PdfDictionary):
                self._normalize_cmyk_xobjects(resources, seen, 0, extractor, spaces)

    # How deep to follow form XObjects when deciding whether a transparency
    # group is inert.
    _TRANSPARENCY_SCAN_MAX_DEPTH = 8

    def _resources_use_transparency(
        self, resources: Any, seen: set[int], depth: int
    ) -> bool:
        """True if anything reachable from *resources* actually uses transparency.

        Deliberately conservative: every ``/ExtGState`` in the dictionary counts,
        not only the ones the content stream selects with ``gs``. Over-reporting
        merely keeps a group that could have been removed; under-reporting would
        silently change the page.
        """
        if not isinstance(resources, PdfDictionary):
            return False
        if depth > self._TRANSPARENCY_SCAN_MAX_DEPTH:
            return True  # too deep to prove inert; assume it matters.
        self._load_budget.check(
            depth + 1, "max_nesting_depth", "transparency scan nesting"
        )

        gs_dict = self._resolve(resources.mapping.get(PdfName("ExtGState")))
        if isinstance(gs_dict, PdfDictionary):
            for ref in gs_dict.mapping.values():
                if self._extgstate_is_transparent(self._resolve(ref)):
                    return True

        xobjects = self._resolve(resources.mapping.get(PdfName("XObject")))
        if isinstance(xobjects, PdfDictionary):
            for ref in xobjects.mapping.values():
                target = self._resolve(ref)
                if not isinstance(target, PdfStream):
                    continue
                marker = id(target)
                if marker in seen:
                    continue
                seen.add(marker)
                subtype = self._get_name(target.mapping.get(PdfName("Subtype")))
                if subtype == "Image":
                    if isinstance(
                        self._resolve(target.mapping.get(PdfName("SMask"))),
                        PdfStream,
                    ) or target.mapping.get(PdfName("Mask")) is not None:
                        return True
                    continue
                if subtype != "Form":
                    continue
                # A nested group is itself transparency, whether or not its own
                # content uses any.
                group = self._resolve(target.mapping.get(PdfName("Group")))
                if isinstance(group, PdfDictionary) and (
                    self._get_name(group.mapping.get(PdfName("S"))) == "Transparency"
                ):
                    return True
                inner = self._resolve(target.mapping.get(PdfName("Resources")))
                if self._resources_use_transparency(inner, seen, depth + 1):
                    return True

        patterns = self._resolve(resources.mapping.get(PdfName("Pattern")))
        if isinstance(patterns, PdfDictionary):
            for ref in patterns.mapping.values():
                target = self._resolve(ref)
                if not isinstance(target, (PdfStream, PdfDictionary)):
                    continue
                marker = id(target)
                if marker in seen:
                    continue
                seen.add(marker)
                inner = self._resolve(target.mapping.get(PdfName("Resources")))
                if self._resources_use_transparency(inner, seen, depth + 1):
                    return True
        return False

    def _extgstate_is_transparent(self, gs: Any) -> bool:
        """True if an ExtGState sets a soft mask, a real blend, or alpha < 1."""
        if not isinstance(gs, PdfDictionary):
            return False
        if isinstance(self._resolve(gs.mapping.get(PdfName("SMask"))), PdfDictionary):
            return True
        blend = self._resolve(gs.mapping.get(PdfName("BM")))
        names = (
            [self._get_name(item) for item in blend.items]
            if isinstance(blend, PdfArray)
            else [self._get_name(blend)]
        )
        if any(name not in (None, "Normal", "Compatible") for name in names):
            return True
        for key in ("CA", "ca"):
            alpha = self._get_number(gs.mapping.get(PdfName(key)))
            if alpha is not None and float(alpha) < 1.0 - 1e-9:
                return True
        return False

    def _drop_inert_transparency_groups(self) -> int:
        """Remove ``/Group /S /Transparency`` where nothing is actually transparent.

        PDF/A-1 forbids transparency groups outright, but a great many producers
        stamp one on every page and form whether or not anything inside uses
        transparency. Such a group has no effect on the rendered result, so
        dropping it is lossless — unlike flattening real transparency, which
        needs the page composited against its actual backdrop.

        Returns the number of groups removed.
        """
        if self._cos_doc is None:
            return 0
        removed = 0

        def is_group(obj: Any) -> bool:
            group = self._resolve(obj.mapping.get(PdfName("Group")))
            return isinstance(group, PdfDictionary) and (
                self._get_name(group.mapping.get(PdfName("S"))) == "Transparency"
            )

        for index in range(len(self.pages)):
            page = self._get_page_dict(index)
            if not isinstance(page, PdfDictionary) or not is_group(page):
                continue
            resources = self._cos_page_resources(index)
            if not self._resources_use_transparency(resources, set(), 0):
                page.mapping.pop(PdfName("Group"), None)
                removed += 1

        for obj in list(self._cos_doc.objects.values()):
            if not isinstance(obj, PdfStream):
                continue
            if self._get_name(obj.mapping.get(PdfName("Subtype"))) != "Form":
                continue
            if not is_group(obj):
                continue
            inner = self._resolve(obj.mapping.get(PdfName("Resources")))
            if not self._resources_use_transparency(inner, set(), 0):
                obj.mapping.pop(PdfName("Group"), None)
                removed += 1
        return removed

    def _cos_page_resources(self, page_index: int) -> PdfDictionary | None:
        """Return a page's ``/Resources`` as the live COS dictionary.

        ``_get_page_resources`` converts to plain Python containers, which are
        copies — mutating them would not reach the document. ``/Resources`` is
        inheritable, so the ``/Parent`` chain is walked when the page itself
        does not carry one.
        """
        page = self._get_page_dict(page_index)
        if not isinstance(page, PdfDictionary):
            return None
        resources = self._get_inherited_attr(page, "Resources")
        return resources if isinstance(resources, PdfDictionary) else None

    def _normalize_cmyk_xobjects(
        self,
        resources: PdfDictionary,
        seen: set[int],
        depth: int,
        extractor: CosExtractor,
        spaces: set[int],
    ) -> None:
        if depth > 8:
            return
        # Named colour spaces the content selects with cs/CS.
        named = self._resolve(resources.mapping.get(PdfName("ColorSpace")))
        if isinstance(named, PdfDictionary):
            for cs_ref in named.mapping.values():
                self._convert_cmyk_alternate_colorspace(cs_ref, extractor, spaces)
        xobjects = self._resolve(resources.mapping.get(PdfName("XObject")))
        if not isinstance(xobjects, PdfDictionary):
            return
        for ref in xobjects.mapping.values():
            stream = self._resolve(ref)
            if not isinstance(stream, PdfStream) or id(stream) in seen:
                continue
            seen.add(id(stream))
            subtype = self._get_name(stream.mapping.get(PdfName("Subtype")))
            if subtype == "Image":
                # A Separation/DeviceN image keeps its tint samples: repointing
                # the space is enough, and cheaper than rewriting pixels.
                if not self._convert_cmyk_alternate_colorspace(
                    stream.mapping.get(PdfName("ColorSpace")), extractor, spaces
                ):
                    self._convert_cmyk_image_xobject(stream, ref, extractor)
                continue
            if subtype != "Form":
                continue
            try:
                data = self._decode_cos_stream(stream, ref)
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                continue
            rewritten = self._rewrite_cmyk_content(data)
            if rewritten is not None:
                stream.content = rewritten
                stream.mapping[PdfName("Length")] = PdfNumber(len(rewritten))
                stream.mapping.pop(PdfName("Filter"), None)
                stream.mapping.pop(PdfName("DecodeParms"), None)
            inner = self._resolve(stream.mapping.get(PdfName("Resources")))
            if isinstance(inner, PdfDictionary):
                self._normalize_cmyk_xobjects(
                    inner, seen, depth + 1, extractor, spaces
                )

    # Total grid samples allowed when resampling one tint transform. The grid
    # is size**inputs, so the per-axis resolution shrinks as inputs grow.
    _TINT_RESAMPLE_BUDGET = 4096

    def _tint_grid_size(self, inputs: int) -> int:
        """Return the per-axis sample count for an *inputs*-dimensional grid."""
        size = 2
        while (size + 1) ** inputs <= self._TINT_RESAMPLE_BUDGET:
            size += 1
        return min(size, 256)

    def _convert_cmyk_alternate_colorspace(
        self, cs_obj: Any, extractor: CosExtractor, seen: set[int]
    ) -> bool:
        """Repoint a ``/Separation``/``/DeviceN`` space from CMYK to DeviceRGB.

        PDF has no way to compose the existing tint transform with a CMYK->RGB
        conversion, so the composition is *resampled* into a Type 0 (sampled)
        function whose range is DeviceRGB. The space keeps its kind, its
        colorant names and its component count, so content streams that select
        it and pass tint values need no rewriting at all.

        Returns ``True`` when the space was rewritten.
        """
        from .shading import build_color_converter

        cs = self._resolve(cs_obj)
        if not isinstance(cs, PdfArray) or len(cs.items) < 4:
            return False
        if id(cs) in seen:
            return False
        head = self._get_name(cs.items[0])
        if head not in ("Separation", "DeviceN", "NChannel"):
            return False
        kind, _n, _pal, _base = extractor._resolve_colorspace(cs.items[2])
        if kind != "cmyk":
            return False

        if head == "Separation":
            inputs = 1
        else:
            names = self._resolve(cs.items[1])
            inputs = len(names.items) if isinstance(names, PdfArray) else 0
        if inputs < 1:
            return False

        try:
            convert = build_color_converter(self, cs, budget=self._load_budget)
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return False

        size = self._tint_grid_size(inputs)
        total = size**inputs
        self._load_budget.check(
            total * 3,
            "max_decoded_stream_bytes",
            "PDF/A tint transform resample",
        )

        # Type 0 sample order: the FIRST input varies fastest (ISO 32000-1 7.10.2).
        samples = bytearray(total * 3)
        divisor = float(size - 1)
        for index in range(total):
            remainder = index
            coords = []
            for _ in range(inputs):
                coords.append((remainder % size) / divisor)
                remainder //= size
            try:
                rgb = convert(coords if inputs > 1 else [coords[0]])
            except PdfResourceLimitException:
                raise
            except PDF_OPERATION_ERRORS:
                return False
            offset = index * 3
            samples[offset] = max(0, min(255, int(rgb[0])))
            samples[offset + 1] = max(0, min(255, int(rgb[1])))
            samples[offset + 2] = max(0, min(255, int(rgb[2])))

        packed = zlib.compress(bytes(samples))
        unit = [PdfNumber(0), PdfNumber(1)]
        function = PdfStream(
            packed,
            {
                PdfName("FunctionType"): PdfNumber(0),
                PdfName("Domain"): PdfArray(unit * inputs),
                PdfName("Range"): PdfArray(unit * 3),
                PdfName("Size"): PdfArray([PdfNumber(size)] * inputs),
                PdfName("BitsPerSample"): PdfNumber(8),
                PdfName("Filter"): PdfName("FlateDecode"),
                PdfName("Length"): PdfNumber(len(packed)),
            },
        )
        cs.items[2] = PdfName("DeviceRGB")
        cs.items[3] = self._cos_doc.register_object(function)
        seen.add(id(cs))
        return True

    def _convert_cmyk_image_xobject(
        self, stream: Any, ref: Any, extractor: CosExtractor
    ) -> bool:
        """Rewrite one CMYK image XObject to 8-bit DeviceRGB in place.

        Covers ``/DeviceCMYK`` and ICC-CMYK (``/ICCBased`` with ``/N 4``),
        whatever the stream filter — a DCTDecode payload is decoded through the
        same JPEG path the renderer uses (Adobe de-inversion and YCCK included),
        so the converted pixels match what the page already drew. The result is
        re-encoded as FlateDecode, which is lossless and always available.
        Returns ``True`` when the image was converted.
        """
        from .rasterizer import _decode_image_to_rgb

        meta = extractor._resolve_image_meta(stream)
        if meta.get("cs_kind") != "cmyk":
            return False
        width = int(meta.get("width") or 0)
        height = int(meta.get("height") or 0)
        if width <= 0 or height <= 0:
            return False
        self._load_budget.check_image_pixels(width, height, "PDF/A CMYK image")

        try:
            data = self._decode_cos_stream(stream, ref)
            converted = _decode_image_to_rgb(
                meta, data, limits=self._load_budget.limits
            )
        except PdfResourceLimitException:
            raise
        except PDF_OPERATION_ERRORS:
            return False
        if converted is None:
            return False
        out_width, out_height, rgb = converted
        if len(rgb) != out_width * out_height * 3:
            return False
        self._load_budget.reserve_decoded(len(rgb), "PDF/A CMYK image RGB bytes")

        packed = zlib.compress(rgb)
        stream.content = packed
        stream.mapping[PdfName("ColorSpace")] = PdfName("DeviceRGB")
        stream.mapping[PdfName("BitsPerComponent")] = PdfNumber(8)
        stream.mapping[PdfName("Width")] = PdfNumber(out_width)
        stream.mapping[PdfName("Height")] = PdfNumber(out_height)
        stream.mapping[PdfName("Filter")] = PdfName("FlateDecode")
        stream.mapping[PdfName("Length")] = PdfNumber(len(packed))
        # The old parameters described the CMYK payload, not this one.
        stream.mapping.pop(PdfName("DecodeParms"), None)
        stream.mapping.pop(PdfName("Decode"), None)
        return True

    def _rewrite_cmyk_content(self, content: bytes) -> bytes | None:
        """Return *content* with DeviceCMYK color rewritten to RGB, or None."""
        if b" k" not in content and b" K" not in content and b"DeviceCMYK" not in content:
            return None
        from .text_edit import _lex

        def fmt(value: float) -> str:
            value = max(0.0, min(1.0, value))
            if value in (0.0, 1.0):
                return str(int(value))
            return f"{value:.5f}".rstrip("0").rstrip(".")

        def to_rgb(c: float, m: float, y: float, k: float) -> str:
            r, g, b = (1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)
            return f"{fmt(r)} {fmt(g)} {fmt(b)}"

        tokens = _lex(content, budget=self._load_budget)
        out = bytearray()
        operands: list[Any] = []
        fill_cmyk = stroke_cmyk = False
        changed = False

        def numeric(count: int) -> list[float] | None:
            if len(operands) < count:
                return None
            values: list[float] = []
            for token in operands[-count:]:
                if token.kind != "word":
                    return None
                try:
                    values.append(float(token.value))
                except ValueError:
                    return None
            return values

        def flush_before(count: int) -> None:
            for token in operands[: len(operands) - count]:
                out.extend(content[token.start : token.end])
                out.extend(b" ")

        def flush_all() -> None:
            for token in operands:
                out.extend(content[token.start : token.end])
                out.extend(b" ")

        def is_number(value: str) -> bool:
            try:
                float(value)
                return True
            except ValueError:
                return False

        for token in tokens:
            # Operands (numbers, names, strings, arrays, dicts) buffer; only a
            # non-numeric ``word`` is an operator.
            if token.kind != "word" or token.value in ("<<", ">>") or is_number(
                token.value
            ):
                operands.append(token)
                continue
            op = token.value
            handled = False
            if op in ("k", "K"):
                values = numeric(4)
                if values is not None:
                    flush_before(4)
                    out.extend(
                        f"{to_rgb(*values)} {'rg' if op == 'k' else 'RG'} ".encode()
                    )
                    if op == "k":
                        fill_cmyk = False
                    else:
                        stroke_cmyk = False
                    changed = handled = True
            elif op in ("cs", "CS"):
                is_cmyk = bool(
                    operands
                    and operands[-1].kind == "name"
                    and operands[-1].value == "/DeviceCMYK"
                )
                if op == "cs":
                    fill_cmyk = is_cmyk
                else:
                    stroke_cmyk = is_cmyk
                if is_cmyk:
                    flush_before(1)
                    out.extend(f"/DeviceRGB {op} ".encode())
                    changed = handled = True
            elif op in ("sc", "scn", "SC", "SCN"):
                cmyk = fill_cmyk if op in ("sc", "scn") else stroke_cmyk
                if cmyk:
                    values = numeric(4)
                    if values is not None:
                        flush_before(4)
                        out.extend(f"{to_rgb(*values)} {op} ".encode())
                        changed = handled = True
            elif op in ("g", "rg"):
                fill_cmyk = False
            elif op in ("G", "RG"):
                stroke_cmyk = False
            if not handled:
                flush_all()
                out.extend(content[token.start : token.end])
                out.extend(b" ")
            operands = []
        flush_all()
        return bytes(out) if changed else None

    def extract_images(self) -> dict[str, bytes]:
        """Return all cached images from the document.

        Returns a dict mapping image resource names (e.g., "Im1") to their
        decoded byte data. If no images have been extracted yet, returns an
        empty dict.

        This method is used by the high-level API (Document.extract_images,
        Page.extract_images) to retrieve image data.
        """
        if hasattr(self, "_cached_images"):
            return self._cached_images
        return {}

    def extract_images_per_page(self) -> dict[int, list[str]]:
        """Return a mapping of page indices to image resource names.

        The mapping is 0-based: key is the zero-based page index, value is
        the list of image resource names on that page.

        If no page-image mapping has been computed yet, returns an empty dict.
        """
        if hasattr(self, "_cached_pmap"):
            return self._cached_pmap
        return {}

    def _add_radio_option(
        self, field_name: str, value: str, rect: tuple[float, float, float, float]
    ) -> None:
        """Add a widget to an existing radio button field.

        Parameters
        ----------
        field_name : str
            The fully qualified name of the radio button field.
        value : str
            The export value of the new radio option (becomes the appearance state name).
        rect : tuple of float
            The widget rectangle (x0, y0, x1, y1) in page coordinates.

        Notes
        -----
        This is an internal method used by RadioButtonField.add_option().
        """
        self._ensure_not_disposed()
        if self._cos_doc is None:
            raise AsposePdfException("COS document required for form authoring")

        # Validate the value with sanitization to handle spaces and other invalid chars
        state_name = self._form_state_name(value, label="Radio value", sanitize=True)

        # Get the field
        parts = self._form_field_name_parts(field_name)
        root = self._resolve(self._cos_doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(root, PdfDictionary):
            raise PdfValidationException("Document catalog is missing")

        acro = self._resolve(root.mapping.get(PdfName("AcroForm")))
        if not isinstance(acro, PdfDictionary):
            raise PdfValidationException("Document has no AcroForm")

        fields = self._resolve(acro.mapping.get(PdfName("Fields")))
        if not isinstance(fields, PdfArray):
            raise PdfValidationException("AcroForm has no Fields array")

        # Find the field
        field_ref, field = self._find_named_field(fields, parts[-1])
        if field_ref is None:
            raise KeyError(f"Field '{field_name}' not found")

        # Check that it's a radio button
        ff_obj = self._resolve(field.mapping.get(PdfName("Ff")))
        ff_val = int(ff_obj.value) if isinstance(ff_obj, PdfNumber) else 0
        is_radio = bool(ff_val & (1 << 15))  # Ff bit 16 = Radio
        if not is_radio:
            raise PdfValidationException(
                f"Field '{field_name}' is not a radio button field"
            )

        # Get page and page reference
        page_index = 0  # Default to first page; in practice, user should specify
        try:
            page = self._get_page_dict(page_index)
        except (ValueError, IndexError):
            raise PdfValidationException(f"Invalid page index: {page_index}")
        if not isinstance(page, PdfDictionary):
            raise PdfValidationException("Page dictionary is missing")

        page_ref = self._cos_doc.reference(self._page_refs[page_index])

        # Create the new widget
        mk_map: dict[PdfName, Any] = {
            PdfName("BC"): PdfArray([PdfNumber(0)]),
            PdfName("BG"): PdfArray([PdfNumber(0.95)]),
        }
        widget_map: dict[PdfName, Any] = {
            PdfName("Type"): PdfName("Annot"),
            PdfName("Subtype"): PdfName("Widget"),
            PdfName("Rect"): PdfArray([PdfNumber(float(c)) for c in rect]),
            PdfName("P"): page_ref,
            PdfName("Parent"): field_ref,
            PdfName("F"): PdfNumber(4),
            PdfName("BS"): PdfDictionary({PdfName("W"): PdfNumber(1), PdfName("S"): PdfName("S")}),
            PdfName("MK"): PdfDictionary(mk_map),
            PdfName("AS"): PdfName(state_name),
        }

        widget_ref = self._cos_doc.register_object(PdfDictionary(widget_map))

        # Add widget to page's Annots
        annots = self._resolve(page.mapping.get(PdfName("Annots")))
        if not isinstance(annots, PdfArray):
            annots = PdfArray([])
            page.mapping[PdfName("Annots")] = annots
        annots.items.append(widget_ref)

        # Add widget reference to field's Kids
        kids = self._resolve(field.mapping.get(PdfName("Kids")))
        if not isinstance(kids, PdfArray):
            kids = PdfArray([])
            field.mapping[PdfName("Kids")] = kids
        kids.items.append(widget_ref)

        # Regenerate field appearance
        self._refresh_field_appearance(field_ref, acro)
        acro.mapping[PdfName("NeedAppearances")] = PdfBoolean(False)

# ---------------------------------------------------------------------------
# COS Extractor — extracts high-level data from PdfDocument COS graph
# ---------------------------------------------------------------------------
class CosExtractor:
    """Extract pages, streams, images and metadata from a PdfDocument.

    Works entirely on the typed COS object model produced by PdfCosParser.
    """

    def __init__(
        self,
        doc: PdfDocument,
        raw_data: bytes,
        *,
        stream_decrypt_key: bytes | None = None,
        stream_decrypt_algorithm: str = "AES-256",
        limits: PdfLoadLimits | None = None,
        budget: _LoadBudget | None = None,
        credential: tuple[Any, Any] | bytes | None = None,
    ) -> None:
        self._doc = doc
        self._raw = raw_data
        self._limits = _coerce_limits(limits)
        self._budget = budget or _LoadBudget(self._limits)
        self._stream_decrypt_key = stream_decrypt_key
        self._stream_decrypt_algorithm = stream_decrypt_algorithm
        # (certificate, private_key) for an /Adobe.PubSec document; password
        # recipients use the regular password argument instead.
        self._credential = credential
        self._pubsec_permissions: int | None = None
        from .cos import PdfName

        # cache frequently used names
        self._N = PdfName
        self._image_sizes: dict[str, tuple[int, int]] = {}
        self._image_meta: dict[str, dict[str, Any]] = {}
        # Resource names are page-local -- two pages routinely both call their
        # image /Im0 -- so images are stored under a key that is unique across
        # the document, and each page's own names map to it.
        self._image_key_by_object: dict[int, str] = {}
        self._image_key_by_page: dict[tuple[int, str], str] = {}
        self._page_obj_ids: list[int] = []
        self._content_obj_ids: list[int] = []
        self._seen_page_nodes: set[tuple[str, int]] = set()

    def empty_user_password_opens(self) -> bool:
        """True if the empty user password derives a valid file key.

        A document encrypted with an owner password only leaves the user
        password empty (ISO 32000-1 7.6.3.3): every reader opens it without
        asking, and only the permission flags apply. Verification must
        actually succeed -- a dictionary too incomplete to verify is not
        treated as open.
        """
        if not self.detect_encryption() or self.uses_public_key_security():
            return False
        try:
            return self.extract_decryption_key("") is not None
        except PdfSecurityException:
            return False

    def unlock(self, password: str | None) -> str:
        """Verify the document's credentials, attach decryption, return the password.

        Both handlers converge here so the two load paths (eager and lazy) share
        one policy. The standard handler accepts the password -- with an absent
        one meaning "try the empty user password", which is how an
        owner-password-only document opens. The public-key handler accepts
        either a certificate/private-key pair or a CMS password recipient; a
        missing credential and a wrong one are reported apart.
        """
        if not self.detect_encryption():
            return password or ""
        if self.uses_public_key_security():
            if self._credential is None and password is None:
                raise PdfSecurityException(
                    "This document uses /Adobe.PubSec for certificate "
                    "recipients or CMS password recipients; supply a recipient "
                    "certificate and private key, a password, or a pre-shared "
                    "key-encryption key"
                )
            self.attach_stream_decryption(password or "")
            if self._stream_decrypt_key is None:
                raise PdfSecurityException(
                    "The supplied recipient credential did not yield a usable "
                    "file key"
                )
            return password or ""
        effective = _effective_encryption_password(password)
        if effective is None:
            if not self.empty_user_password_opens():
                raise PdfSecurityException(
                    "Password required for encrypted document"
                )
            effective = ""
        elif not self.encryption_password_allows_access(effective):
            raise PdfSecurityException("Incorrect password")
        self.attach_stream_decryption(effective)
        return effective

    def attach_stream_decryption(self, password: str) -> None:
        """Configure per-object decryption after the password is verified."""
        if not self.detect_encryption():
            return
        key = self.extract_decryption_key(password)
        if key is not None:
            self._stream_decrypt_key = key
            self._stream_decrypt_algorithm = (
                self.encryption_algorithm_name()
            )
            self._attach_object_decryption()

    def _attach_object_decryption(self) -> None:
        """Decrypt objects as they are materialized, once each.

        Strings and stream bytes in an encrypted document share one per-object
        key (ISO 32000-1 7.6.2), so both are handled here. The ``/Encrypt``
        dictionary is exempt, and so is a signature's ``/Contents``, which is
        written *over* the encrypted bytes rather than inside them.

        Decrypting a stream's payload at materialization rather than at first
        decode is what makes an encrypted PDF that uses object streams
        readable at all: the ``/ObjStm`` has to be plain before it can be
        inflated and split into the objects it carries, which happens inside
        the object store, well before any caller asks to decode a stream.
        """
        from .cos import PdfName

        store = getattr(self._doc, "objects", None)
        attach = getattr(store, "attach_object_decryptor", None)
        if not callable(attach):
            return
        key = self._stream_decrypt_key
        algorithm = self._stream_decrypt_algorithm
        if not key or algorithm == "Identity":
            return

        skip: set[int] = set()
        enc_ref = self._doc.trailer.mapping.get(PdfName("Encrypt"))
        if isinstance(enc_ref, PdfIndirectReference):
            skip.add(enc_ref.object_number)

        max_depth = self._limits.max_nesting_depth or 100

        encrypt_metadata = self._encrypt_metadata_enabled()

        def decrypt(obj_num: int, gen: int, obj: Any) -> None:
            decrypt_object_in_place(
                obj,
                obj_num,
                gen,
                key,
                algorithm,
                encrypt_metadata=encrypt_metadata,
                max_depth=max_depth,
            )

        attach(decrypt, skip=skip)

    def _encrypt_metadata_enabled(self) -> bool:
        """Whether this document's handler encrypts the ``/Metadata`` stream."""
        from .cos import PdfName

        return encrypt_metadata_flag(
            self._resolve(self._doc.trailer.mapping.get(PdfName("Encrypt"))),
            self._resolve,
        )

    # ----- helpers ----------------------------------------------------------
    def _resolve(self, obj: Any) -> Any:
        """Dereference an indirect reference, returning the actual object."""
        if isinstance(obj, PdfIndirectReference):
            return self._doc.get_object(obj)
        return obj

    def _get_name(self, obj: Any) -> str | None:
        """Return the string value of a PdfName, or None."""
        from .cos import PdfName

        obj = self._resolve(obj)
        if isinstance(obj, PdfName):
            return obj.name.lstrip("/")
        return None

    def _get_number(self, obj: Any) -> float | None:
        from .cos import PdfNumber

        obj = self._resolve(obj)
        if isinstance(obj, PdfNumber):
            return obj.value
        return None

    def _get_dict(self, obj: Any) -> Any | None:
        from .cos import PdfDictionary

        obj = self._resolve(obj)
        if isinstance(obj, PdfDictionary):
            return obj
        return None

    def _dict_get(self, d: Any, key: str) -> Any:
        """Lookup *key* in a PdfDictionary (resolving the value reference)."""
        from .cos import PdfDictionary, PdfName

        if not isinstance(d, PdfDictionary):
            return None
        val = d.mapping.get(PdfName(key))
        return self._resolve(val) if val is not None else None

    def _enter_page_tree_node(self, node_ref: Any, node: Any, depth: int) -> None:
        """Apply traversal limits and reject cycles in a PDF page tree."""
        self._budget.check(depth, "max_nesting_depth", "page tree depth")
        if isinstance(node_ref, PdfIndirectReference):
            key = ("ref", node_ref.object_number)
        else:
            key = ("direct", id(node))
        if key in self._seen_page_nodes:
            raise PdfParseException(
                "Cycle or repeated node detected in the PDF page tree"
            )
        self._seen_page_nodes.add(key)

    def _image_dimensions(
        self, stream: Any, image_name: str
    ) -> tuple[int, int] | None:
        """Validate declared image geometry before any image codec runs."""
        width_value = self._get_number(stream.mapping.get(PdfName("Width")))
        height_value = self._get_number(stream.mapping.get(PdfName("Height")))
        if width_value is None or height_value is None:
            return None
        if (
            not math.isfinite(float(width_value))
            or not math.isfinite(float(height_value))
            or int(width_value) != width_value
            or int(height_value) != height_value
            or width_value <= 0
            or height_value <= 0
        ):
            raise PdfValidationException(
                f"Invalid image dimensions for {image_name}: "
                f"{width_value}x{height_value}"
            )
        width = int(width_value)
        height = int(height_value)
        self._budget.check_image_pixels(width, height, f"image {image_name}")
        return width, height

    # ----- page tree --------------------------------------------------------
    def _traverse_page_tree(
        self,
        node_ref: Any,
        pages_out: list,
        contents_out: list,
        images_out: dict,
        page_image_map: dict,
        fonts_out: dict,
        extgstates_out: dict,
        _depth: int = 1,
    ) -> None:
        from .cos import PdfArray, PdfDictionary, PdfName, PdfStream

        node = self._resolve(node_ref)
        if not isinstance(node, PdfDictionary):
            return
        self._enter_page_tree_node(node_ref, node, _depth)

        obj_id = (
            node_ref.object_number if isinstance(node_ref, PdfIndirectReference) else 0
        )

        node_type = self._get_name(node.mapping.get(PdfName("Type")))

        if node_type == "Page":
            # -- MediaBox ---------------------------------------------------
            mbox_obj = self._dict_get(node, "MediaBox")
            mbox = _usable_media_box(
                mbox_obj.items if isinstance(mbox_obj, PdfArray) else None,
                self._get_number,
            )
            pages_out.append(mbox)
            self._budget.check_pages(len(pages_out))
            self._page_obj_ids.append(obj_id)

            # -- Contents stream(s) -----------------------------------------
            contents_ref = node.mapping.get(PdfName("Contents"))
            if isinstance(contents_ref, PdfIndirectReference):
                self._content_obj_ids.append(contents_ref.object_number)
            else:
                self._content_obj_ids.append(0)

            content_bytes = self._read_content_stream(contents_ref)
            contents_out.append(content_bytes)

            # -- Images from /Resources/XObject -----------------------------
            page_idx = len(pages_out) - 1
            resources = self._dict_get(node, "Resources")
            if resources:
                xobj = self._dict_get(resources, "XObject")
                if isinstance(xobj, PdfDictionary):
                    for name_key, ref in xobj.mapping.items():
                        img_obj = self._resolve(ref)
                        if isinstance(img_obj, PdfStream):
                            subtype = self._get_name(
                                img_obj.mapping.get(PdfName("Subtype"))
                            )
                            if subtype == "Image":
                                img_name = self._image_key(
                                    name_key.name.lstrip("/"), ref, page_idx
                                )
                                dimensions = self._image_dimensions(
                                    img_obj, img_name
                                )
                                # Lazy decoding: store a loader instead of bytes
                                if isinstance(images_out, LazyImageDict):

                                    def make_loader(
                                        s=img_obj,
                                        r=ref,
                                    ):
                                        return self._decode_stream(
                                            s,
                                            r
                                            if isinstance(
                                                r,
                                                PdfIndirectReference,
                                            )
                                            else None,
                                        )

                                    images_out.add_loader(img_name, make_loader)
                                else:
                                    images_out[img_name] = self._decode_stream(
                                        img_obj,
                                        ref
                                        if isinstance(ref, PdfIndirectReference)
                                        else None,
                                    )
                                # Extract dimensions
                                if dimensions is not None:
                                    self._image_sizes[img_name] = dimensions
                                self._image_meta[img_name] = self._resolve_image_meta(
                                    img_obj
                                )
                                if isinstance(ref, PdfIndirectReference):
                                    # Where the stream itself lives, for the
                                    # conversions the metadata cannot carry.
                                    self._image_meta[img_name]["object_number"] = (
                                        ref.object_number
                                    )
                                page_image_map.setdefault(page_idx, []).append(img_name)

                # -- Fonts --------------------------------------------------
                fonts = self._dict_get(resources, "Font")
                if isinstance(fonts, PdfDictionary):
                    for name_key, ref in fonts.mapping.items():
                        font_name = name_key.name.lstrip("/")
                        fonts_out[font_name] = self._resolve(ref)

                # -- ExtGState ----------------------------------------------
                extgs = self._dict_get(resources, "ExtGState")
                if isinstance(extgs, PdfDictionary):
                    for name_key, ref in extgs.mapping.items():
                        gs_name = name_key.name.lstrip("/")
                        extgstates_out[gs_name] = self._resolve(ref)
            return

        # Pages node — recurse into /Kids
        kids = node.mapping.get(PdfName("Kids"))
        kids_arr = self._resolve(kids)
        if isinstance(kids_arr, PdfArray):
            self._budget.check(
                len(kids_arr.items),
                "max_container_items",
                "page tree child entries",
            )
            for child_ref in kids_arr.items:
                self._traverse_page_tree(
                    child_ref,
                    pages_out,
                    contents_out,
                    images_out,
                    page_image_map,
                    fonts_out,
                    extgstates_out,
                    _depth + 1,
                )

    def _read_content_stream(self, ref: Any) -> bytes:
        """Read and decode a /Contents entry (may be stream or array of streams)."""
        from .cos import PdfArray, PdfIndirectReference, PdfStream

        obj = self._resolve(ref)
        content_limit = self._limits.max_content_stream_bytes
        if isinstance(obj, PdfStream):
            src_ref = ref if isinstance(ref, PdfIndirectReference) else None
            return self._decode_stream(
                obj,
                src_ref,
                context="page content stream",
                max_output_bytes=content_limit,
            )
        if isinstance(obj, PdfArray):
            self._budget.check(
                len(obj.items),
                "max_container_items",
                "page content stream entries",
            )
            parts: list[bytes] = []
            total = 0
            for item in obj.items:
                resolved = self._resolve(item)
                if isinstance(resolved, PdfStream):
                    src_ref = item if isinstance(item, PdfIndirectReference) else None
                    separator_bytes = 1 if parts else 0
                    remaining = (
                        None
                        if content_limit is None
                        else content_limit - total - separator_bytes
                    )
                    if remaining is not None and remaining < 0:
                        self._budget.check(
                            total + separator_bytes,
                            "max_content_stream_bytes",
                            "combined page content stream",
                        )
                    part = self._decode_stream(
                        resolved,
                        src_ref,
                        context="page content stream",
                        max_output_bytes=remaining,
                    )
                    total += separator_bytes + len(part)
                    self._budget.check(
                        total,
                        "max_content_stream_bytes",
                        "combined page content stream",
                    )
                    parts.append(part)
            return b"\n".join(parts)
        return b""

    def _decode_stream(
        self,
        stream: Any,
        source_ref: Any = None,
        *,
        context: str = "PDF stream",
        max_output_bytes: int | None = None,
    ) -> bytes:
        """Decode a PdfStream: Standard security decryption (if configured),
        then filters."""
        from .cos import (
            PdfArray,
            PdfIndirectReference,
            PdfName,
        )
        from .cos import (
            PdfStream as PdfStreamCls,
        )

        if not isinstance(stream, PdfStreamCls):
            return b""

        data = stream.content
        obj_id = 0
        gen_id = 0
        if isinstance(source_ref, PdfIndirectReference):
            obj_id = source_ref.object_number
            gen_id = source_ref.gen_number
        subtype = self._get_name(stream.mapping.get(PdfName("Subtype")))
        image_dimensions = None
        if subtype == "Image":
            image_dimensions = self._image_dimensions(
                stream, f"object {obj_id}" if obj_id else "stream"
            )
        # ``content_decrypted`` is the whole story: the object store already
        # ran the security handler over anything it materialized, and a stream
        # authored after load was never encrypted to begin with. Deciding from
        # the key alone would decrypt one of those a second time.
        if self._stream_decrypt_key and data and not stream.content_decrypted:
            data = EncryptionUtils.decrypt_object_data(
                self._stream_decrypt_key,
                self._stream_decrypt_algorithm,
                obj_id,
                data,
                gen_id,
            )

        filter_obj = stream.mapping.get(PdfName("Filter"))
        parms_obj = stream.mapping.get(PdfName("DecodeParms"))

        if filter_obj is None:
            self._budget.check(
                len(data),
                "max_decoded_stream_bytes",
                context,
            )
            if max_output_bytes is not None and len(data) > max_output_bytes:
                raise PdfResourceLimitException(
                    f"Resource limit exceeded for {context}: {len(data)} exceeds "
                    f"max_content_stream_bytes={max_output_bytes}"
                )
            self._budget.reserve_decoded(len(data), context)
            return data

        # Normalize filter list
        filter_obj = self._resolve(filter_obj)
        if isinstance(filter_obj, PdfName):
            filter_names = [filter_obj.name.lstrip("/")]
        elif isinstance(filter_obj, PdfArray):
            filter_names = [self._get_name(f) or "" for f in filter_obj.items]
        else:
            self._budget.reserve_decoded(len(data), context)
            return data

        # Normalize parms list
        parms_obj = self._resolve(parms_obj)
        if isinstance(parms_obj, PdfArray):
            parms_list = [
                self._cos_dict_to_plain(self._resolve(p)) for p in parms_obj.items
            ]
        elif parms_obj is not None:
            parms_list = [self._cos_dict_to_plain(parms_obj)]
        else:
            parms_list = [None] * len(filter_names)

        # Pad if needed
        while len(parms_list) < len(filter_names):
            parms_list.append(None)
        if image_dimensions is not None:
            width, height = image_dimensions
            for index, filter_name in enumerate(filter_names):
                if filter_name in {"CCITTFaxDecode", "CCF"}:
                    if not isinstance(parms_list[index], dict):
                        parms_list[index] = {}
                    parms_list[index].setdefault("Columns", width)
                    parms_list[index].setdefault("Rows", height)

        try:
            decoded = StreamDecoder.decode(
                data,
                filter_names if len(filter_names) > 1 else filter_names[0],
                parms_list[0] if len(parms_list) == 1 else parms_list,
                limits=self._limits,
                max_output_bytes=max_output_bytes,
            )
        except PdfResourceLimitException:
            raise
        except PDF_STREAM_DECODE_ERRORS:
            # Handing the still-compressed bytes back is useful only where the
            # caller can make something of them: a DCT or JPX image carries its
            # own decoder and is passed through on purpose, and a damaged
            # content stream is worth whatever can be recovered from it. For any
            # other image codec those bytes are not samples -- painting them is
            # a rectangle of noise -- so the failure is reported instead.
            if subtype == "Image" and not (
                filter_names
                and filter_names[-1] in {"DCTDecode", "DCT", "JPXDecode"}
            ):
                raise
            decoded = data
            if max_output_bytes is not None and len(decoded) > max_output_bytes:
                raise PdfResourceLimitException(
                    f"Resource limit exceeded for {context}: {len(decoded)} exceeds "
                    f"max_content_stream_bytes={max_output_bytes}"
                )
        self._budget.reserve_decoded(len(decoded), context)
        return decoded

    def _cos_dict_to_plain(self, obj: Any) -> dict | None:
        """Convert PdfDictionary to plain dict with string keys for StreamDecoder."""
        from .cos import cos_dict_to_plain

        return cos_dict_to_plain(obj, self._resolve)

    # ----- public API -------------------------------------------------------
    def extract_pages(self) -> list[tuple[float, float, float, float]]:
        pages: list = []
        contents: list = []
        images = LazyImageDict()
        pmap: dict = {}
        fonts: dict = {}
        extgs: dict = {}
        self._seen_page_nodes.clear()
        root = self._dict_get(self._doc.trailer, "Root")
        if root:
            pages_node = self._dict_get(root, "Pages")
            if pages_node:
                self._traverse_page_tree(
                    pages_node, pages, contents, images, pmap, fonts, extgs
                )
        self._cached_contents = contents
        self._cached_images = images
        self._cached_pmap = pmap
        self._cached_fonts = fonts
        self._cached_extgs = extgs
        # Update SimplePdf fields with extracted IDs
        self._cached_page_obj_ids = self._page_obj_ids
        self._cached_content_obj_ids = self._content_obj_ids
        return pages

    def extract_page_contents(self) -> list[bytes]:
        if hasattr(self, "_cached_contents"):
            return self._cached_contents
        return []

    # ----- lazy page tree traversal (for streaming mode) --------------------

    def _traverse_page_tree_lazy(
        self,
        node_ref: Any,
        pages_out: list,
        images_out: dict,
        page_image_map: dict,
        fonts_out: dict,
        extgstates_out: dict,
        _depth: int = 1,
    ) -> None:
        """Traverse the page tree collecting MediaBoxes, object IDs, and
        resource metadata.

        Unlike ``_traverse_page_tree`` this method does **not** decode content
        streams. It records page bounding boxes and COS object numbers, and
        discovers image/font metadata so they are available in lazy mode.
        """
        from .cos import PdfArray, PdfDictionary, PdfName, PdfStream

        node = self._resolve(node_ref)
        if not isinstance(node, PdfDictionary):
            return
        self._enter_page_tree_node(node_ref, node, _depth)

        node_type = self._get_name(node.mapping.get(PdfName("Type")))

        if node_type == "Page":
            mbox_obj = self._dict_get(node, "MediaBox")
            mbox = _usable_media_box(
                mbox_obj.items if isinstance(mbox_obj, PdfArray) else None,
                self._get_number,
            )
            pages_out.append(mbox)
            self._budget.check_pages(len(pages_out))
            obj_id = (
                node_ref.object_number
                if isinstance(node_ref, PdfIndirectReference)
                else 0
            )
            self._page_obj_ids.append(obj_id)

            # Image and resource discovery (LZY-01)
            page_idx = len(pages_out) - 1
            resources = self._dict_get(node, "Resources")
            if resources:
                xobj = self._dict_get(resources, "XObject")
                if isinstance(xobj, PdfDictionary):
                    for name_key, ref in xobj.mapping.items():
                        img_obj = self._resolve(ref)
                        if isinstance(img_obj, PdfStream):
                            subtype = self._get_name(
                                img_obj.mapping.get(PdfName("Subtype"))
                            )
                            if subtype == "Image":
                                img_name = self._image_key(
                                    name_key.name.lstrip("/"), ref, page_idx
                                )
                                dimensions = self._image_dimensions(
                                    img_obj, img_name
                                )
                                # Lazy decoding: store a loader
                                if isinstance(images_out, LazyImageDict):
                                    images_out.add_loader(
                                        img_name,
                                        lambda s=img_obj, r=ref: self._decode_stream(
                                            s,
                                            r
                                            if isinstance(
                                                r,
                                                PdfIndirectReference,
                                            )
                                            else None,
                                        ),
                                    )
                                else:
                                    # Fallback if not using LazyImageDict
                                    pass

                                # Extract dimensions for Absorbers
                                if dimensions is not None:
                                    self._image_sizes[img_name] = dimensions
                                self._image_meta[img_name] = self._resolve_image_meta(
                                    img_obj
                                )
                                if isinstance(ref, PdfIndirectReference):
                                    # Where the stream itself lives, for the
                                    # conversions the metadata cannot carry.
                                    self._image_meta[img_name]["object_number"] = (
                                        ref.object_number
                                    )
                                page_image_map.setdefault(page_idx, []).append(img_name)

                # Collect Font metadata
                fonts = self._dict_get(resources, "Font")
                if isinstance(fonts, PdfDictionary):
                    for name_key, ref in fonts.mapping.items():
                        font_name = name_key.name.lstrip("/")
                        fonts_out[font_name] = self._resolve(ref)

                # Collect ExtGState metadata
                extgs = self._dict_get(resources, "ExtGState")
                if isinstance(extgs, PdfDictionary):
                    for name_key, ref in extgs.mapping.items():
                        gs_name = name_key.name.lstrip("/")
                        extgstates_out[gs_name] = self._resolve(ref)
            return

        # Pages node — recurse into /Kids
        kids = node.mapping.get(PdfName("Kids"))
        kids_arr = self._resolve(kids)
        if isinstance(kids_arr, PdfArray):
            self._budget.check(
                len(kids_arr.items),
                "max_container_items",
                "page tree child entries",
            )
            for child_ref in kids_arr.items:
                self._traverse_page_tree_lazy(
                    child_ref,
                    pages_out,
                    images_out,
                    page_image_map,
                    fonts_out,
                    extgstates_out,
                    _depth + 1,
                )

    def extract_pages_lazy(
        self,
        images_out: dict,
        page_image_map: dict,
        fonts_out: dict,
        extgstates_out: dict,
    ) -> list[tuple[float, float, float, float]]:
        """Return page MediaBoxes and discover resources without decoding streams.

        Page object IDs are stored in ``self._page_obj_ids`` so that
        :meth:`get_page_content` can decode content on demand.
        """
        pages: list = []
        self._seen_page_nodes.clear()
        root = self._dict_get(self._doc.trailer, "Root")
        if root:
            pages_node = self._dict_get(root, "Pages")
            if pages_node:
                self._traverse_page_tree_lazy(
                    pages_node,
                    pages,
                    images_out,
                    page_image_map,
                    fonts_out,
                    extgstates_out,
                )
        self._cached_page_obj_ids = list(self._page_obj_ids)
        return pages

    def get_page_content(self, page_index: int) -> bytes:
        """Decode and return the content stream for the page at *page_index*.

        Used in streaming/lazy mode where ``page_contents`` is not pre-loaded.
        """
        ids = getattr(self, "_page_obj_ids", [])
        if page_index >= len(ids):
            return b""
        page_obj_id = ids[page_index]
        page_obj = self._doc.objects.get(page_obj_id)
        if page_obj is None:
            return b""
        from .cos import PdfName

        contents_ref = page_obj.mapping.get(PdfName("Contents"))
        if contents_ref is None:
            return b""
        return self._read_content_stream(contents_ref)

    def extract_fonts(self) -> dict[str, Any]:
        if hasattr(self, "_cached_fonts"):
            return self._cached_fonts
        return {}

    def extract_extgstates(self) -> dict[str, Any]:
        if hasattr(self, "_cached_extgs"):
            return self._cached_extgs
        return {}

    def extract_images(self) -> dict[str, bytes]:
        if hasattr(self, "_cached_images"):
            return self._cached_images
        return {}

    def extract_images_per_page(self) -> dict[int, list[str]]:
        if hasattr(self, "_cached_pmap"):
            return self._cached_pmap
        return {}

    def extract_image_sizes(self) -> dict[str, tuple[int, int]]:
        return dict(self._image_sizes)

    def extract_image_meta(self) -> dict[str, dict[str, Any]]:
        """Return per-image reconstruction metadata gathered during traversal."""
        return dict(self._image_meta)

    def _image_key(self, name: str, ref: Any, page_index: int) -> str:
        """Return the document-wide key image *name* on *page_index* is stored under.

        The same XObject reused on several pages keeps one key (and one copy of
        its bytes). A *different* object that wants a name already taken gets a
        numbered suffix, so neither image is silently lost -- which is what
        happened when both were stored under the bare resource name.
        """
        obj_number = (
            ref.object_number if isinstance(ref, PdfIndirectReference) else None
        )
        key = self._image_key_by_object.get(obj_number) if obj_number else None
        if key is None:
            key = name
            if key in self._image_sizes or key in self._image_meta:
                index = 2
                while f"{name}#{index}" in self._image_meta:
                    index += 1
                key = f"{name}#{index}"
            if obj_number is not None:
                self._image_key_by_object[obj_number] = key
        self._image_key_by_page[(page_index, name)] = key
        return key

    def _resolve_image_meta(self, img_obj: Any) -> dict[str, Any]:
        """Resolve reconstruction metadata for an image XObject stream.

        Captures geometry, bits-per-component, the terminal stream filter, the
        ``/Decode`` array, soft-mask presence, and a resolved colour space
        (including an ``/Indexed`` palette) so the image can later be rebuilt as
        a real file by :mod:`aspose_pdf.engine.image_export`.
        """
        from .cos import PdfArray, PdfBoolean, PdfName, PdfStream

        m = img_obj.mapping
        meta: dict[str, Any] = {}
        w = self._get_number(m.get(PdfName("Width")))
        h = self._get_number(m.get(PdfName("Height")))
        meta["width"] = int(w) if w is not None else 0
        meta["height"] = int(h) if h is not None else 0
        bpc = self._get_number(m.get(PdfName("BitsPerComponent")))
        meta["bpc"] = int(bpc) if bpc is not None else 8

        im = self._resolve(m.get(PdfName("ImageMask")))
        is_mask = isinstance(im, PdfBoolean) and im.value
        if is_mask:
            meta["bpc"] = 1
            meta["cs_kind"] = "gray"
            meta["n_comps"] = 1

        filt = self._resolve(m.get(PdfName("Filter")))
        names: list[str] = []
        if isinstance(filt, PdfName):
            names = [filt.name.lstrip("/")]
        elif isinstance(filt, PdfArray):
            names = [self._get_name(f) or "" for f in filt.items]
        meta["filter"] = names[-1] if names else None

        decode = self._resolve(m.get(PdfName("Decode")))
        if isinstance(decode, PdfArray):
            vals: list[float] = []
            for it in decode.items:
                n = self._get_number(it)
                vals.append(float(n) if n is not None else 0.0)
            meta["decode"] = vals

        meta["smask"] = isinstance(self._resolve(m.get(PdfName("SMask"))), PdfStream)

        if not is_mask:
            cs = self._resolve(m.get(PdfName("ColorSpace")))
            kind, ncomps, palette, base_comps = self._resolve_colorspace(cs)
            meta["cs_kind"] = kind
            if ncomps is not None:
                meta["n_comps"] = ncomps
            if palette is not None:
                meta["palette"] = palette
                meta["palette_base_comps"] = base_comps
        return meta

    def _resolve_colorspace(self, cs: Any, _depth: int = 0):
        """Resolve a ``/ColorSpace`` to ``(kind, n_comps, palette, base_comps)``.

        ``kind`` is one of ``"gray"``/``"rgb"``/``"cmyk"``/``"indexed"``/
        ``"unknown"``. For indexed spaces ``palette`` holds the lookup bytes and
        ``base_comps`` the components per palette entry.
        """
        from .cos import PdfArray, PdfName, PdfStream, PdfString

        if _depth > 4:
            return ("unknown", None, None, None)
        if isinstance(cs, PdfName):
            name = cs.name.lstrip("/")
            if name in ("DeviceGray", "G", "CalGray"):
                return ("gray", 1, None, None)
            if name in ("DeviceRGB", "RGB", "CalRGB"):
                return ("rgb", 3, None, None)
            if name in ("DeviceCMYK", "CMYK"):
                return ("cmyk", 4, None, None)
            return ("unknown", None, None, None)
        if isinstance(cs, PdfArray) and cs.items:
            head = self._get_name(cs.items[0])
            if head == "ICCBased" and len(cs.items) >= 2:
                stream = self._resolve(cs.items[1])
                n = (
                    self._get_number(stream.mapping.get(PdfName("N")))
                    if isinstance(stream, PdfStream)
                    else None
                )
                n = int(n) if n is not None else None
                kind = {1: "gray", 3: "rgb", 4: "cmyk"}.get(n or 0, "unknown")
                return (kind, n, None, None)
            if head in ("Indexed", "I") and len(cs.items) >= 4:
                base = self._resolve(cs.items[1])
                _, base_comps, _, _ = self._resolve_colorspace(base, _depth + 1)
                lookup = self._resolve(cs.items[3])
                palette = None
                if isinstance(lookup, PdfString):
                    palette = bytes(lookup.value)
                elif isinstance(lookup, PdfStream):
                    try:
                        palette = self._decode_stream(lookup, cs.items[3])
                    except PdfResourceLimitException:
                        raise
                    except PDF_STREAM_DECODE_ERRORS:
                        palette = lookup.content
                return ("indexed", 1, palette, base_comps or 3)
            if head in ("CalRGB", "Lab"):
                return ("rgb", 3, None, None)
            if head == "CalGray":
                return ("gray", 1, None, None)
            if head == "DeviceN" and len(cs.items) >= 2:
                colorants = self._resolve(cs.items[1])
                nc = (
                    len(colorants.items) if isinstance(colorants, PdfArray) else None
                )
                return ("unknown", nc, None, None)
            if head == "Separation":
                return ("gray", 1, None, None)
        return ("unknown", None, None, None)

    def extract_image_placements(
        self,
    ) -> tuple[
        dict[tuple[int, str], tuple[float, ...]],
        dict[tuple[int, str], tuple[float, float, float, float]],
    ]:
        """Extract image placement matrix and rect from page content streams.

        Returns (matrix_map, rect_map) where keys are (page_idx, image_name).
        matrix is (a,b,c,d,e,f), rect is (x,y,width,height) in PDF points.
        """
        matrix_map: dict[tuple[int, str], tuple[float, ...]] = {}
        rect_map: dict[tuple[int, str], tuple[float, float, float, float]] = {}
        contents = getattr(self, "_cached_contents", [])
        page_image_map = getattr(self, "_cached_pmap", {})

        for page_idx, content in enumerate(contents):
            image_keys = set(page_image_map.get(page_idx, ()))
            if not image_keys:
                continue
            placements = parse_image_placements_from_content(
                content,
                limits=self._limits,
                budget=self._budget,
            )
            for name, matrix_dec in placements:
                # The content stream names a page-local resource; the image is
                # stored under a document-wide key.
                image_key = self._image_key_by_page.get((page_idx, name), name)
                if image_key not in image_keys:
                    continue
                key = (page_idx, image_key)
                if key not in matrix_map:
                    matrix_map[key] = affine_decimal_to_float(matrix_dec)
                    rect_map[key] = image_placement_bbox(matrix_dec)
        return matrix_map, rect_map

    def extract_metadata(self) -> dict[str, str]:
        from .cos import PdfDictionary, PdfName

        info_ref = self._doc.trailer.mapping.get(PdfName("Info"))
        info = self._resolve(info_ref) if info_ref else None
        if not isinstance(info, PdfDictionary):
            return {}
        metadata: dict[str, str] = {}
        for k, v in info.mapping.items():
            text = _info_cos_text(self._resolve(v))
            if text is not None:
                metadata[k.name.lstrip("/")] = text
        return metadata

    def encryption_algorithm_name(self) -> str:
        """Return the crypt algorithm the document's security handler uses.

        One of ``RC4``, ``AES-128``, ``AES-256`` or ``Identity``. ``/V`` 1 and 2
        are RC4 (40-bit and 128-bit). ``/V`` 4 and 5 name a crypt filter in
        ``/CF`` through ``/StmF``, and its ``/CFM`` decides: ``V2`` is RC4,
        ``AESV2`` is AES-128, ``AESV3`` is AES-256 and ``None`` means the
        streams are not encrypted at all. A ``/V`` 4+ dictionary with no usable
        crypt filter falls back to the revision's usual cipher.

        The standard and public-key handlers share this machinery -- they
        differ only in how the file key is derived -- so both are read here. A
        third-party handler is not, and reports the modern default.
        """
        from .cos import PdfDictionary, PdfName, PdfNumber

        enc_ref = self._doc.trailer.mapping.get(PdfName("Encrypt"))
        enc = self._resolve(enc_ref)
        if not isinstance(enc, PdfDictionary):
            return "AES-256"
        filt = self._get_name(enc.mapping.get(PdfName("Filter")))
        if filt is not None and filt not in ("Standard", PUBSEC_FILTER):
            return "AES-256"
        v = self._get_number(enc.mapping.get(PdfName("V")))
        r_obj = self._resolve(enc.mapping.get(PdfName("R")))
        r: int | None = None
        if isinstance(r_obj, PdfNumber):
            r = int(r_obj.value)
        v_int = int(v) if v is not None else (5 if (r or 0) >= 5 else 0)
        if v_int < 4:
            # /V 0-3 predate crypt filters: the standard handler is RC4 there,
            # with the key length taken from /Length.
            return "RC4"
        cfm = self._stream_crypt_filter_method(enc)
        if cfm is None or (cfm == "None" and filt == PUBSEC_FILTER):
            crypt_filter = self._public_key_crypt_filter(enc)
            if crypt_filter is not None:
                cfm = self._get_name(crypt_filter.mapping.get(PdfName("CFM"))) or cfm
        if cfm == "V2":
            return "RC4"
        if cfm == "AESV2":
            return "AES-128"
        if cfm == "AESV3":
            return "AES-256"
        if cfm == "None":
            return "Identity"
        return "AES-256" if v_int >= 5 or (r or 0) >= 5 else "AES-128"

    def _stream_crypt_filter_method(self, enc: Any) -> str | None:
        """Return the ``/CFM`` of the crypt filter ``/StmF`` selects, or None."""
        from .cos import PdfDictionary, PdfName

        if not isinstance(enc, PdfDictionary):
            return None
        stmf = self._get_name(enc.mapping.get(PdfName("StmF")))
        if stmf is None:
            # ISO 32000-1 7.6.5: /StmF defaults to Identity, i.e. streams are
            # left in the clear even though the document is encrypted.
            return "None"
        if stmf == "Identity":
            return "None"
        cf = self._resolve(enc.mapping.get(PdfName("CF")))
        if not isinstance(cf, PdfDictionary):
            return None
        crypt_filter = self._resolve(cf.mapping.get(PdfName(stmf)))
        if not isinstance(crypt_filter, PdfDictionary):
            return None
        return self._get_name(crypt_filter.mapping.get(PdfName("CFM")))

    def _crypt_filter_key_length(self, enc: Any) -> int | None:
        """Return the key length in bytes declared by the ``/StmF`` filter."""
        from .cos import PdfDictionary, PdfName, PdfNumber

        if not isinstance(enc, PdfDictionary):
            return None
        stmf = self._get_name(enc.mapping.get(PdfName("StmF")))
        if stmf is None or stmf == "Identity":
            return None
        cf = self._resolve(enc.mapping.get(PdfName("CF")))
        if not isinstance(cf, PdfDictionary):
            return None
        crypt_filter = self._resolve(cf.mapping.get(PdfName(stmf)))
        if not isinstance(crypt_filter, PdfDictionary):
            return None
        length = self._resolve(crypt_filter.mapping.get(PdfName("Length")))
        if not isinstance(length, PdfNumber):
            return None
        value = int(length.value)
        # /CF /Length is in bytes, but producers exist that write bits.
        if value > 40:
            value //= 8
        return max(5, min(32, value)) if value > 0 else None

    def _public_key_crypt_filter(self, enc: Any) -> Any:
        """The crypt filter holding ``/Recipients``, or ``None`` for /V < 4.

        ``/V`` 4 and 5 move the recipient list into the crypt filter that
        ``/StmF`` names. Producers do not agree on the name (``DefaultCryptFilter``
        and ``DEF`` both occur), so a ``/StmF`` that names nothing usable falls
        back to whichever ``/CF`` entry actually carries ``/Recipients``.
        """
        from .cos import PdfDictionary, PdfName

        cf = self._resolve(enc.mapping.get(PdfName("CF")))
        if not isinstance(cf, PdfDictionary):
            return None
        stmf = self._get_name(enc.mapping.get(PdfName("StmF")))
        if stmf and stmf != "Identity":
            candidate = self._resolve(cf.mapping.get(PdfName(stmf)))
            if isinstance(candidate, PdfDictionary) and (
                candidate.mapping.get(PdfName("Recipients")) is not None
            ):
                return candidate
        for value in cf.mapping.values():
            candidate = self._resolve(value)
            if isinstance(candidate, PdfDictionary) and (
                candidate.mapping.get(PdfName("Recipients")) is not None
            ):
                return candidate
        return None

    def _recipient_blobs(self, container: Any) -> list[bytes]:
        """The raw ``/Recipients`` entries, in the array's own order."""
        from .cos import PdfArray, PdfDictionary, PdfName, PdfString

        if not isinstance(container, PdfDictionary):
            return []
        recipients = self._resolve(container.mapping.get(PdfName("Recipients")))
        if isinstance(recipients, PdfString):
            # A single recipient may be written as a bare string.
            recipients = PdfArray([recipients])
        if not isinstance(recipients, PdfArray):
            return []
        blobs: list[bytes] = []
        for item in recipients.items:
            value = self._resolve(item)
            if isinstance(value, PdfString):
                raw = value.value
                blobs.append(
                    raw if isinstance(raw, bytes) else raw.encode("latin-1")
                )
        return blobs

    def _public_key_decryption_key(
        self, enc: Any, password: str
    ) -> bytes | None:
        """Derive the file key from the recipient envelope we can open.

        Certificate credentials open key-transport and key-agreement entries;
        raw key bytes open KEK entries, and otherwise *password* opens a CMS
        password-recipient entry. A present but wrong credential raises rather
        than producing a garbage file key.
        """
        from .cos import PdfBoolean, PdfName, PdfNumber
        from .pubsec import (
            compute_file_key,
            open_envelopes,
            open_kek_envelopes,
            open_password_envelopes,
        )

        crypt_filter = self._public_key_crypt_filter(enc)
        container = crypt_filter if crypt_filter is not None else enc
        blobs = self._recipient_blobs(container)
        if not blobs:
            raise PdfSecurityException(
                "The public-key /Encrypt dictionary carries no /Recipients"
            )
        cfm = None
        if crypt_filter is not None:
            cfm = self._get_name(crypt_filter.mapping.get(PdfName("CFM")))
        if cfm == "AESV3":
            key_length, sha256 = 32, True
        elif cfm == "AESV2":
            key_length, sha256 = 16, False
        else:
            key_length, sha256 = 5, False
            length_obj = self._resolve(enc.mapping.get(PdfName("Length")))
            if isinstance(length_obj, PdfNumber):
                key_length = max(5, min(32, int(length_obj.value) // 8))
            cf_length = None
            if crypt_filter is not None:
                cf_length = self._resolve(
                    crypt_filter.mapping.get(PdfName("Length"))
                )
            if isinstance(cf_length, PdfNumber):
                value = int(cf_length.value)
                if value > 40:  # producers write bits here as well as bytes
                    value //= 8
                key_length = max(5, min(32, value))

        encrypt_metadata = True
        for source in (crypt_filter, enc):
            if source is None:
                continue
            flag = self._resolve(source.mapping.get(PdfName("EncryptMetadata")))
            if isinstance(flag, PdfBoolean):
                encrypt_metadata = bool(flag.value)
                break

        if isinstance(self._credential, tuple):
            certificate, private_key = self._credential
            payload = open_envelopes(blobs, certificate, private_key)
        elif isinstance(self._credential, bytes):
            payload = open_kek_envelopes(blobs, self._credential)
        else:
            payload = open_password_envelopes(blobs, password)
        self._pubsec_permissions = payload.permissions
        return compute_file_key(
            payload.seed,
            blobs,
            key_length=key_length,
            sha256=sha256,
            encrypt_metadata=encrypt_metadata,
        )

    def encryption_filter(self) -> str | None:
        """Return the ``/Encrypt /Filter`` name (the security handler), or None."""
        from .cos import PdfDictionary, PdfName

        enc = self._resolve(self._doc.trailer.mapping.get(PdfName("Encrypt")))
        if not isinstance(enc, PdfDictionary):
            return None
        return self._get_name(enc.mapping.get(PdfName("Filter")))

    def uses_public_key_security(self) -> bool:
        """True when the document uses the ``/Adobe.PubSec`` handler."""
        return self.encryption_filter() == PUBSEC_FILTER

    def extract_decryption_key(self, password: str) -> bytes | None:
        """Derive the file encryption key from *password* or a certificate.

        The standard handler derives it from its document password;
        ``/Adobe.PubSec`` derives it from a certificate envelope when a
        credential is present, or from a CMS password-recipient envelope.
        """
        if not self.detect_encryption():
            return None
        from .cos import PdfBoolean, PdfDictionary, PdfName, PdfNumber, PdfString

        enc_ref = self._doc.trailer.mapping.get(PdfName("Encrypt"))
        enc = self._resolve(enc_ref)
        if not isinstance(enc, PdfDictionary):
            return None

        if self._get_name(enc.mapping.get(PdfName("Filter"))) == PUBSEC_FILTER:
            return self._public_key_decryption_key(enc, password)

        def as_bytes(obj: Any) -> bytes | None:
            o = self._resolve(obj)
            if isinstance(o, PdfString):
                raw = o.value
                return raw if isinstance(raw, bytes) else raw.encode("latin-1")
            return None

        u_b = as_bytes(enc.mapping.get(PdfName("U")))
        o_b = as_bytes(enc.mapping.get(PdfName("O")))
        if u_b is None or o_b is None or len(u_b) < 16 or len(o_b) < 16:
            return None

        v = self._get_number(enc.mapping.get(PdfName("V")))
        r_obj = self._resolve(enc.mapping.get(PdfName("R")))
        r: int | None = None
        if isinstance(r_obj, PdfNumber):
            r = int(r_obj.value)

        p_val = self.extract_permissions()
        fid = self.extract_file_id()
        file_id = fid[0] if fid else b""

        encrypt_metadata = True
        em_obj = self._resolve(enc.mapping.get(PdfName("EncryptMetadata")))
        if isinstance(em_obj, PdfBoolean):
            encrypt_metadata = bool(em_obj.value)

        if v is not None and v >= 5 and r is not None and r >= 5:
            ue_b = as_bytes(enc.mapping.get(PdfName("UE"))) or b""
            oe_b = as_bytes(enc.mapping.get(PdfName("OE"))) or b""
            user_material = len(u_b) >= 48 and bool(ue_b)
            owner_material = len(o_b) >= 48 and bool(oe_b)
            if not user_material and not owner_material:
                raise PdfSecurityException(
                    "Cannot verify password: encryption uses revision 5+ security "
                    "but /UE and /OE (or valid /U / /O lengths) are missing"
                )
            return EncryptionUtils.verify_password_v6(
                password, u_b, o_b, ue_b, oe_b, r if r is not None else 6
            )

        key_length = 16
        length_obj = self._resolve(enc.mapping.get(PdfName("Length")))
        if isinstance(length_obj, PdfNumber):
            Lbits = int(length_obj.value)
            key_length = max(5, min(32, Lbits // 8))
        cf_length = self._crypt_filter_key_length(enc)
        if cf_length is not None:
            key_length = cf_length
        if r == 2:
            # Revision 2 is 40-bit RC4 whatever /Length claims.
            key_length = 5

        rev = r if r is not None else 4
        return EncryptionUtils.verify_password_v4(
            password,
            u_b,
            o_b,
            p_val,
            file_id,
            key_length,
            rev,
            encrypt_metadata,
        )

    def encryption_password_allows_access(self, password: str) -> bool:
        """True if *password* is correct, or verification is unavailable
        (minimal /Encrypt dict)."""
        if not self.detect_encryption():
            return True
        from .cos import PdfDictionary, PdfName, PdfString

        enc_ref = self._doc.trailer.mapping.get(PdfName("Encrypt"))
        enc = self._resolve(enc_ref)
        if not isinstance(enc, PdfDictionary):
            return True

        def as_bytes(obj: Any) -> bytes | None:
            o = self._resolve(obj)
            if isinstance(o, PdfString):
                raw = o.value
                return raw if isinstance(raw, bytes) else raw.encode("latin-1")
            return None

        u_b = as_bytes(enc.mapping.get(PdfName("U")))
        o_b = as_bytes(enc.mapping.get(PdfName("O")))
        if u_b is None or o_b is None or len(u_b) < 16 or len(o_b) < 16:
            return True

        return self.extract_decryption_key(password) is not None

    def detect_encryption(self) -> bool:
        from .cos import PdfName

        return PdfName("Encrypt") in self._doc.trailer.mapping

    def extract_file_id(self) -> list[bytes] | None:
        """Return the two-element /ID array from the trailer, or None."""
        from .cos import PdfArray, PdfName, PdfString

        id_ref = self._doc.trailer.mapping.get(PdfName("ID"))
        id_obj = self._resolve(id_ref)
        if not isinstance(id_obj, PdfArray) or len(id_obj.items) < 2:
            return None
        result: list[bytes] = []
        for item in id_obj.items[:2]:
            item = self._resolve(item)
            if isinstance(item, PdfString):
                raw = item.value
                result.append(raw if isinstance(raw, bytes) else raw.encode("latin-1"))
            else:
                result.append(b"")
        return result

    def extract_permissions(self) -> int:
        """Return the effective ``/P`` flags, or ``-4`` when none are stated.

        A public-key document has no document-wide ``/P``: each recipient's
        envelope carries its own, so once one has been opened those flags are
        what apply to this reader.
        """
        from .cos import PdfDictionary, PdfName, PdfNumber

        if self._pubsec_permissions is not None:
            return self._pubsec_permissions
        enc_ref = self._doc.trailer.mapping.get(PdfName("Encrypt"))
        enc = self._resolve(enc_ref)
        if isinstance(enc, PdfDictionary):
            p_val = enc.mapping.get(PdfName("P"))
            p_val = self._resolve(p_val)
            if isinstance(p_val, PdfNumber):
                return int(p_val.value)
        return -4

    def extract_outlines(self) -> list[dict]:
        """Return a list of outline-item dicts from the catalog /Outlines tree.

        A bookmark tree is decoration: a document whose own is unreadable still
        has its pages, and every reference reader opens such a file. So damage
        here costs the bookmarks and not the document -- an object that will not
        parse, a list that ends nowhere, a loop -- while a resource limit still
        stops the read, because that is the caller's ceiling and not the file's
        fault.
        """
        from .cos import PdfDictionary, PdfName

        root_ref = self._doc.trailer.mapping.get(PdfName("Root"))
        try:
            root = self._resolve(root_ref)
            if not isinstance(root, PdfDictionary):
                return []
            outlines_ref = root.mapping.get(PdfName("Outlines"))
            outlines = self._resolve(outlines_ref)
            if not isinstance(outlines, PdfDictionary):
                return []
            first_ref = outlines.mapping.get(PdfName("First"))
            if _outline_link_absent(first_ref):
                return []
            return self._collect_outline_items(
                first_ref,
                named=named_destinations(root, self._resolve, self._budget),
                _visited=set(),
                _node_count=[0],
            )
        except PdfResourceLimitException:
            raise
        except (PdfParseException, PdfValidationException) as exc:
            logger.warning("Could not read the outline tree: %s", exc)
            return []

    def _collect_outline_items(
        self,
        item_ref: Any,
        depth: int = 0,
        *,
        named: dict[Any, Any] | None = None,
        _visited: set[tuple[str, int]] | None = None,
        _node_count: list[int] | None = None,
    ) -> list[dict]:
        """Recursively walk the outline linked list, returning dicts.

        A cycle, a link to a missing object or to something that is not a
        dictionary, and nesting past :data:`OUTLINE_TREE_MAX_DEPTH` each end the
        walk where they are found, with a warning: the bookmarks read so far are
        what the file holds, and a damaged bookmark list is no reason to refuse
        the pages. A resource limit still raises.
        """
        from .cos import PdfDictionary, PdfName, PdfNumber, PdfString

        if depth > OUTLINE_TREE_MAX_DEPTH:
            # A ceiling on the *file*, to stop runaway recursion, and not the
            # caller's: the branch below it is dropped, with the bookmarks above
            # it kept. The caller's own ``max_nesting_depth`` is checked next
            # and does raise, because that ceiling is theirs to set.
            logger.warning(
                "Outline tree nests deeper than %d; dropping the rest of the branch.",
                OUTLINE_TREE_MAX_DEPTH,
            )
            return []
        self._budget.check(
            depth + 1,
            "max_nesting_depth",
            "outline tree depth",
        )
        items: list[dict] = []
        visited = _visited if _visited is not None else set()
        node_count = _node_count if _node_count is not None else [0]
        while not _outline_link_absent(item_ref):
            item = self._resolve(item_ref)
            if item is None:
                # ISO 32000-1 7.3.10: a reference to an object that is not
                # there is a reference to null, which ends the list. The
                # bookmarks before it are still bookmarks.
                logger.warning("Outline list ends at a missing object; dropping the rest.")
                break
            if not isinstance(item, PdfDictionary):
                logger.warning("Dropping an outline item that is not a dictionary.")
                break
            if isinstance(item_ref, PdfIndirectReference):
                cycle_key = ("ref", item_ref.object_number)
            else:
                cycle_key = ("direct", id(item))
            if cycle_key in visited:
                # A list that points back at itself is stopped where it closes,
                # the way a cyclic resource graph is: the items read so far are
                # what the file holds, and refusing the document over its
                # bookmarks would lose the pages too.
                logger.warning("Dropping a circular reference in the outline tree.")
                break
            visited.add(cycle_key)
            node_count[0] += 1
            self._budget.check(
                node_count[0],
                "max_container_items",
                "outline tree items",
            )

            # Title
            title = ""
            title_obj = self._resolve(item.mapping.get(PdfName("Title")))
            if isinstance(title_obj, PdfString):
                title = decode_pdf_text_string(title_obj)

            # The target, kept exactly as the file holds it so that saving
            # writes back what was read, plus a typed view of it where this
            # API has a class for it and the page index it lands on.
            loaded_target = None
            target = None
            for key in ("Dest", "A"):
                raw = item.mapping.get(PdfName(key))
                if raw is None:
                    continue
                loaded_target = (key, raw)
                target = self._outline_target(key, self._resolve(raw))
                break
            # ``None`` where it lands on no page of this document: no target,
            # a URI, a name nobody defined, a page that is not in the tree.
            page_ref = loaded_target_page_reference(
                loaded_target, self._resolve, named
            )
            page_index = None if page_ref is None else self._outline_page_index(page_ref)

            # Style flags (/F bit 1 = italic, bit 2 = bold)
            flags = 0
            flags_obj = self._resolve(item.mapping.get(PdfName("F")))
            if isinstance(flags_obj, PdfNumber):
                flags = int(flags_obj.value)

            # Title colour (/C), three DeviceRGB numbers; anything else is not a
            # colour and is read as none rather than as part of one.
            color = None
            color_obj = self._resolve(item.mapping.get(PdfName("C")))
            if isinstance(color_obj, PdfArray) and len(color_obj.items) == 3:
                channels = [self._resolve(value) for value in color_obj.items]
                if all(isinstance(value, PdfNumber) for value in channels):
                    color = tuple(
                        min(1.0, max(0.0, float(value.value))) for value in channels
                    )

            # /Count is positive for an item a viewer shows unfolded (Table 153).
            count_obj = self._resolve(item.mapping.get(PdfName("Count")))
            is_open = isinstance(count_obj, PdfNumber) and count_obj.value > 0

            # Children
            children: list[dict] = []
            first_child = item.mapping.get(PdfName("First"))
            if not _outline_link_absent(first_child):
                children = self._collect_outline_items(
                    first_child,
                    depth + 1,
                    named=named,
                    _visited=visited,
                    _node_count=node_count,
                )

            items.append(
                {
                    "title": title,
                    "page_index": page_index,
                    "is_bold": bool(flags & 2),
                    "is_italic": bool(flags & 1),
                    "color": color,
                    "open": is_open,
                    "target": target,
                    "loaded_target": loaded_target,
                    "children": children,
                }
            )

            item_ref = item.mapping.get(PdfName("Next"))
        return items

    def _outline_target(self, key: str, obj: Any) -> Any:
        """The typed view of an outline item's ``/Dest`` or ``/A``, if any.

        ``None`` for a target this API has no class for -- a named destination,
        an action type it does not model. The item keeps the target the file
        holds either way; this only decides whether it can also be read.
        """
        if key == "A":
            return action_from_cos(obj, self._resolve, self._outline_page_index)
        destination = destination_from_cos(
            obj, self._resolve, self._outline_page_index
        )
        return None if destination is _UNRESOLVED_DESTINATION else destination

    def _outline_page_index(self, ref: Any) -> int | None:
        """Zero-based index of the page *ref* names, or ``None`` for no page."""
        ids = getattr(self, "_page_obj_ids", [])
        try:
            return ids.index(ref.object_number)
        except ValueError:
            return None

    def extract_signature(self) -> dict[str, str] | None:
        from .cos import PdfDictionary, PdfName, PdfString

        sig_ref = self._doc.trailer.mapping.get(PdfName("Sig"))
        if sig_ref is None:
            sig_ref = self._doc.trailer.mapping.get(PdfName("Signature"))
        if sig_ref is None:
            return None
        sig_obj = self._resolve(sig_ref)
        if not isinstance(sig_obj, PdfDictionary):
            return None
        res = {}
        for field_name in ["Reason", "ContactInfo", "Location"]:
            val = sig_obj.mapping.get(PdfName(field_name))
            val = self._resolve(val)
            if isinstance(val, PdfString):
                res[field_name] = decode_pdf_text_string(val)
        return res if res else None

    def _dss_decryption(self) -> Any:
        """The handler that reads this document's streams, or ``None`` in clear."""
        if self._stream_decrypt_key is None:
            return None
        from .pdf_writer_cos import WriterEncryption

        return WriterEncryption(
            self._stream_decrypt_key, self._stream_decrypt_algorithm
        )

    def extract_signatures(self, data: bytes) -> list[PdfSignature]:
        from .cos import PdfArray, PdfDictionary, PdfName

        signatures: list[PdfSignature] = []

        # 1. Get AcroForm
        root = self._doc.trailer.mapping.get(PdfName("Root"))
        root = self._resolve(root)
        if isinstance(root, PdfDictionary):
            acroform = root.mapping.get(PdfName("AcroForm"))
            acroform = self._resolve(acroform)
            if isinstance(acroform, PdfDictionary):
                fields = acroform.mapping.get(PdfName("Fields"))
                fields = self._resolve(fields)
                if isinstance(fields, PdfArray):
                    self._budget.check(
                        len(fields.items),
                        "max_container_items",
                        "signature field entries",
                    )
                    visited: set[tuple[str, int]] = set()
                    node_count = [0]
                    for field_ref in fields.items:
                        self._collect_signatures_from_field(
                            field_ref,
                            signatures,
                            data,
                            _visited=visited,
                            _node_count=node_count,
                        )
        return signatures

    def _collect_signatures_from_field(
        self,
        field_ref: Any,
        signatures: list[PdfSignature],
        data: bytes,
        *,
        _depth: int = 1,
        _visited: set[tuple[str, int]] | None = None,
        _node_count: list[int] | None = None,
    ) -> None:
        from .cos import PdfArray, PdfDictionary, PdfName, PdfString

        self._budget.check(
            _depth,
            "max_nesting_depth",
            "signature field tree depth",
        )
        field_obj = self._resolve(field_ref)
        if not isinstance(field_obj, PdfDictionary):
            return
        visited = _visited if _visited is not None else set()
        node_count = _node_count if _node_count is not None else [0]
        if isinstance(field_ref, PdfIndirectReference):
            node_key = ("ref", field_ref.object_number)
        else:
            node_key = ("direct", id(field_obj))
        if node_key in visited:
            raise PdfParseException(
                "Signature field tree contains a cycle or repeated field"
            )
        visited.add(node_key)
        node_count[0] += 1
        self._budget.check(
            node_count[0],
            "max_container_items",
            "signature field tree items",
        )

        # Check FT
        ft = field_obj.mapping.get(PdfName("FT"))
        ft = self._resolve(ft)
        if isinstance(ft, PdfName) and ft.name == "/Sig":
            # Parse Signature Dictionary check
            v_ref = field_obj.mapping.get(PdfName("V"))
            v_obj = self._resolve(v_ref)
            if isinstance(v_obj, PdfDictionary):
                br = v_obj.mapping.get(PdfName("ByteRange"))
                br = self._resolve(br)
                contents = v_obj.mapping.get(PdfName("Contents"))
                contents = self._resolve(contents)

                if isinstance(br, PdfArray) and isinstance(contents, PdfString):
                    try:
                        byte_range = [int(self._get_number(x) or 0) for x in br.items]
                        # /Contents is zero-padded to a fixed placeholder; trim to
                        # the exact DER length so the PKCS#7 blob parses cleanly.
                        pkcs7_content = _trim_der_padding(contents.value)

                        t = field_obj.mapping.get(PdfName("T"))
                        t = self._resolve(t)
                        name = ""
                        if isinstance(t, PdfString):
                            name = decode_pdf_text_string(t)

                        sig = PdfSignature(
                            name=name,
                            contents=pkcs7_content,
                            byte_range=byte_range,
                            reference_data=data,
                            load_limits=self._limits,
                            _load_budget=self._budget,
                            # A /DSS in an encrypted document is enciphered
                            # like any other stream; validation reads it.
                            _decryption=self._dss_decryption(),
                        )

                        for key, attr in [
                            ("Reason", "reason"),
                            ("Location", "location"),
                            ("ContactInfo", "contact_info"),
                            ("M", "date"),
                        ]:
                            val = v_obj.mapping.get(PdfName(key))
                            val = self._resolve(val)
                            if isinstance(val, PdfString):
                                setattr(sig, attr, decode_pdf_text_string(val))

                        sub = self._resolve(v_obj.mapping.get(PdfName("SubFilter")))
                        if isinstance(sub, PdfName):
                            sig.sub_filter = sub.name.lstrip("/")

                        sig.docmdp_level = self._extract_docmdp_level(v_obj)

                        signatures.append(sig)
                        self._budget.check(
                            len(signatures),
                            "max_container_items",
                            "PDF signatures",
                        )
                    except (
                        ValueError,
                        TypeError,
                        KeyError,
                        IndexError,
                        AttributeError,
                    ):
                        pass

        # Recurse Kids
        kids = field_obj.mapping.get(PdfName("Kids"))
        kids = self._resolve(kids)
        if isinstance(kids, PdfArray):
            self._budget.check(
                len(kids.items),
                "max_container_items",
                "signature field child entries",
            )
            for kid_ref in kids.items:
                self._collect_signatures_from_field(
                    kid_ref,
                    signatures,
                    data,
                    _depth=_depth + 1,
                    _visited=visited,
                    _node_count=node_count,
                )

    def _extract_docmdp_level(self, v_obj: Any) -> int | None:
        """Return the DocMDP ``/P`` level of a certifying signature, if any."""
        from .cos import PdfArray, PdfDictionary, PdfName

        refs = self._resolve(v_obj.mapping.get(PdfName("Reference")))
        if not isinstance(refs, PdfArray):
            return None
        for ref in refs.items:
            ref = self._resolve(ref)
            if not isinstance(ref, PdfDictionary):
                continue
            method = self._resolve(ref.mapping.get(PdfName("TransformMethod")))
            if not (isinstance(method, PdfName) and method.name == "/DocMDP"):
                continue
            params = self._resolve(ref.mapping.get(PdfName("TransformParams")))
            if isinstance(params, PdfDictionary):
                p = self._get_number(self._resolve(params.mapping.get(PdfName("P"))))
                if p is not None:
                    return int(p)
            return 2  # DocMDP present without explicit /P -> default level 2
        return None

    def extract_form_fields(self) -> dict[str, dict[str, Any]]:
        """Extract all form fields with values and types.

        Returns
        -------
        dict
            Mapping of field name to
            {"value": ..., "type": "text"|"checkbox"|"radio"|"listbox"|
            "combobox"|"pushbutton"}.
        """
        from .cos import PdfArray, PdfDictionary, PdfName

        fields: dict[str, dict[str, Any]] = {}
        root = self._doc.trailer.mapping.get(PdfName("Root"))
        root = self._resolve(root)
        if isinstance(root, PdfDictionary):
            acroform = root.mapping.get(PdfName("AcroForm"))
            acroform = self._resolve(acroform)
            if isinstance(acroform, PdfDictionary):
                fields_arr = acroform.mapping.get(PdfName("Fields"))
                fields_arr = self._resolve(fields_arr)
                if isinstance(fields_arr, PdfArray):
                    self._budget.check(
                        len(fields_arr.items),
                        "max_container_items",
                        "form field entries",
                    )
                    visited: set[tuple[str, int]] = set()
                    node_count = [0]
                    for field_ref in fields_arr.items:
                        self._collect_fields_rec(
                            field_ref,
                            fields,
                            _visited=visited,
                            _node_count=node_count,
                        )
        return fields

    def _collect_fields_rec(
        self,
        field_ref: Any,
        fields: dict[str, dict[str, Any]],
        prefix: str = "",
        inherited_ft: PdfName | None = None,
        inherited_ff: int = 0,
        inherited_v: Any = None,
        *,
        _depth: int = 1,
        _visited: set[tuple[str, int]] | None = None,
        _node_count: list[int] | None = None,
    ) -> None:
        from .cos import PdfArray, PdfDictionary, PdfName, PdfString

        self._budget.check(
            _depth,
            "max_nesting_depth",
            "form field tree depth",
        )
        field_obj = self._resolve(field_ref)
        if not isinstance(field_obj, PdfDictionary):
            return
        visited = _visited if _visited is not None else set()
        node_count = _node_count if _node_count is not None else [0]
        if isinstance(field_ref, PdfIndirectReference):
            node_key = ("ref", field_ref.object_number)
        else:
            node_key = ("direct", id(field_obj))
        if node_key in visited:
            raise PdfParseException("Form field tree contains a cycle or repeated field")
        visited.add(node_key)
        node_count[0] += 1
        self._budget.check(
            node_count[0],
            "max_container_items",
            "form field tree items",
        )

        t = self._resolve(field_obj.mapping.get(PdfName("T")))
        if not isinstance(t, PdfString):
            # A node without a name (/T is optional) is transparent: its kids
            # take the name above it and inherit what it carries, as pdf.js,
            # qpdf and MuPDF read it. Without kids it is a widget, not a field.
            kids = self._resolve(field_obj.mapping.get(PdfName("Kids")))
            if not isinstance(kids, PdfArray):
                return
            from .cos import PdfNumber

            ft_obj = self._resolve(field_obj.mapping.get(PdfName("FT")))
            ff = self._resolve(field_obj.mapping.get(PdfName("Ff")))
            self._budget.check(len(kids.items), "max_container_items", "form field child entries")
            for kid_ref in kids.items:
                self._collect_fields_rec(
                    kid_ref,
                    fields,
                    prefix,
                    ft_obj if isinstance(ft_obj, PdfName) else inherited_ft,
                    int(ff.value) if isinstance(ff, PdfNumber) else inherited_ff,
                    self._resolve(field_obj.mapping[PdfName("V")])
                    if PdfName("V") in field_obj.mapping
                    else inherited_v,
                    _depth=_depth + 1,
                    _visited=visited,
                    _node_count=node_count,
                )
            return

        name = decode_pdf_text_string(t)
        full_name = f"{prefix}.{name}" if prefix else name

        from .cos import PdfNumber

        ft_obj = self._resolve(field_obj.mapping.get(PdfName("FT")))
        ft = ft_obj if isinstance(ft_obj, PdfName) else inherited_ft
        ff = self._resolve(field_obj.mapping.get(PdfName("Ff")))
        ff_val = int(ff.value) if isinstance(ff, PdfNumber) else inherited_ff
        is_radio = bool(ff_val & (1 << 15))  # Ff bit 16 = Radio
        is_pushbutton = bool(ff_val & (1 << 16))  # Ff bit 17 = Pushbutton
        is_checkbox = (
            isinstance(ft, PdfName)
            and ft.name == "/Btn"
            and not is_radio
            and not is_pushbutton
        )
        is_choice = isinstance(ft, PdfName) and ft.name == "/Ch"
        is_signature = isinstance(ft, PdfName) and ft.name == "/Sig"
        combo = is_choice and bool(ff_val & (1 << 17))  # Ff bit 18 = Combo

        kids = self._resolve(field_obj.mapping.get(PdfName("Kids")))
        named_field_child = False
        if isinstance(kids, PdfArray):
            for kid_ref in kids.items:
                kid = self._resolve(kid_ref)
                if isinstance(kid, PdfDictionary) and isinstance(
                    self._resolve(kid.mapping.get(PdfName("T"))), PdfString
                ):
                    named_field_child = True
                    break
        is_terminal = isinstance(ft, PdfName) and not named_field_child

        if is_pushbutton:
            field_type = "pushbutton"
        elif is_checkbox:
            field_type = "checkbox"
        elif is_radio:
            field_type = "radio"
        elif is_signature:
            field_type = "signature"
        elif is_choice:
            field_type = "combobox" if combo else "listbox"
        else:
            field_type = "text"

        # /V is inheritable (ISO 32000-1 table 220): a field without one takes
        # its parent's, as pdfium, pdf.js, qpdf and MuPDF all read it.
        if PdfName("V") in field_obj.mapping:
            v = self._resolve(field_obj.mapping.get(PdfName("V")))
        else:
            v = inherited_v
        # A signature field's /V is a signature dictionary, not a reportable form
        # value; surface it as unsigned (None) here — verification is separate.
        val = form_value(
            self._resolve,
            self._budget,
            v if is_terminal and not is_signature else None,
            field_type,
        )

        if is_terminal:
            fields[full_name] = {"value": val, "type": field_type}
            self._budget.check(
                len(fields),
                "max_container_items",
                "extracted form fields",
            )

        if isinstance(kids, PdfArray):
            self._budget.check(
                len(kids.items),
                "max_container_items",
                "form field child entries",
            )
            for kid_ref in kids.items:
                self._collect_fields_rec(
                    kid_ref,
                    fields,
                    full_name,
                    ft,
                    ff_val,
                    v,
                    _depth=_depth + 1,
                    _visited=visited,
                    _node_count=node_count,
                )

    def extract_attachment_entries(self) -> list[tuple[str, bytes, dict]]:
        """Walk ``/Names /EmbeddedFiles``, one entry per embedded file.

        Each entry is ``(name, decoded_bytes, metadata)``. *metadata* mirrors the
        keys written by ``_sync_attachments_to_cos`` and may carry ``mime`` (from
        the embedded file ``/Subtype``), ``description`` (the Filespec ``/Desc``)
        and ``creation_date`` / ``mod_date`` (:class:`datetime.datetime`, parsed
        from the embedded file ``/Params``). Absent fields are omitted.
        """
        from .cos import (
            PdfDictionary,
            PdfIndirectReference,
            PdfName,
            PdfStream,
            PdfString,
        )

        entries: list[tuple[str, bytes, dict]] = []

        # 1. Get Catalog
        catalog = self._resolve(self._doc.trailer.mapping.get(PdfName("Root")))
        if not isinstance(catalog, PdfDictionary):
            return entries

        # 2. Get Names
        names = self._resolve(catalog.mapping.get(PdfName("Names")))
        if not isinstance(names, PdfDictionary):
            return entries

        # 3. Get EmbeddedFiles
        emb_files = self._resolve(names.mapping.get(PdfName("EmbeddedFiles")))
        if not isinstance(emb_files, PdfDictionary):
            return entries

        # 4. Collect the tree's leaves as a flat [key, value, ...] list.
        items = self._collect_name_tree_entries(emb_files)
        for i in range(0, len(items), 2):
            if i + 1 >= len(items):
                break

            key_obj = self._resolve(items[i])
            val_obj = self._resolve(items[i + 1])

            filename = ""
            if isinstance(key_obj, PdfString):
                filename = decode_pdf_text_string(key_obj)

            if not filename or not isinstance(val_obj, PdfDictionary):
                continue

            # 5. Process FileSpec — /EF may use /F, /UF, or platform variants
            ef = self._resolve(val_obj.mapping.get(PdfName("EF")))
            if not isinstance(ef, PdfDictionary):
                continue

            f_ref = None
            f_stream = None
            for ef_key in (
                PdfName("F"),
                PdfName("UF"),
                PdfName("Unix"),
                PdfName("Mac"),
                PdfName("DOS"),
            ):
                cand_raw = ef.mapping.get(ef_key)
                cand = self._resolve(cand_raw)
                if isinstance(cand, PdfStream):
                    f_ref = (
                        cand_raw
                        if isinstance(cand_raw, PdfIndirectReference)
                        else None
                    )
                    f_stream = cand
                    break

            if not isinstance(f_stream, PdfStream):
                continue

            data = self._decode_stream(
                f_stream,
                f_ref if isinstance(f_ref, PdfIndirectReference) else None,
            )
            entries.append(
                (filename, data, self._read_filespec_meta(val_obj, f_stream))
            )

        return entries

    def _collect_name_tree_entries(self, root: Any) -> list:
        """Return a name tree's leaves as a flat ``[key, value, ...]`` list."""
        return collect_name_tree_entries(root, self._resolve, self._budget)

    def _read_filespec_meta(self, filespec: Any, ef_stream: Any) -> dict:
        """Read typed metadata from a ``/Filespec`` and its ``/EmbeddedFile`` stream.

        Reverses ``_sync_attachments_to_cos``: the MIME ``/Subtype`` on the
        embedded file stream, the ``/Desc`` on the file specification, and the
        ``/CreationDate`` / ``/ModDate`` in the stream's ``/Params``.
        """
        from .cos import PdfDictionary, PdfName, PdfString

        meta: dict = {}

        mime = _decode_mime_name(
            self._resolve(ef_stream.mapping.get(PdfName("Subtype")))
        )
        # "application/octet-stream" is what PDF/A-3 6.8 and PDF/A-4 6.9 say to
        # write when the type is not known, and it is what this library writes
        # for an attachment added without one -- so it carries no more
        # information than an absent /Subtype and is reported the same way,
        # exactly as "Unspecified" is for /AFRelationship below.
        if mime and mime != "application/octet-stream":
            meta["mime"] = mime

        desc = self._resolve(filespec.mapping.get(PdfName("Desc")))
        if isinstance(desc, PdfString):
            text = decode_pdf_text_string(desc)
            if text:
                meta["description"] = text

        rel = self._resolve(filespec.mapping.get(PdfName("AFRelationship")))
        if isinstance(rel, PdfName):
            rel_name = rel.name.lstrip("/")
            # "Unspecified" is the default; surface only a meaningful relationship.
            if rel_name and rel_name != "Unspecified":
                meta["relationship"] = rel_name

        params = self._resolve(ef_stream.mapping.get(PdfName("Params")))
        if isinstance(params, PdfDictionary):
            for date_key, meta_key in (
                ("CreationDate", "creation_date"),
                ("ModDate", "mod_date"),
            ):
                raw = self._resolve(params.mapping.get(PdfName(date_key)))
                if isinstance(raw, PdfString):
                    parsed = _parse_pdf_date(decode_pdf_text_string(raw))
                    if parsed is not None:
                        meta[meta_key] = parsed
        return meta

    def extract_attachments(self) -> dict[str, bytes]:
        """Return ``{name: bytes}`` for every embedded file.

        See :meth:`extract_attachment_entries` for the metadata-aware variant.
        """
        return {name: data for name, data, _meta in self.extract_attachment_entries()}

class PageCollection:
    """Collection wrapper for pages in SimplePdf."""

    def __init__(self, pdf: SimplePdf | None = None) -> None:
        self._pdf = pdf
        self._disposed = False
        self.pages: list[tuple[float, float, float, float]] = []
        self.page_contents: list[bytes] = []
        if pdf:
            self.pages = pdf.pages
            self.page_contents = pdf.page_contents

    def _ensure_not_disposed(self) -> None:
        if self._disposed:
            raise AsposePdfException("PageCollection has been disposed")

    @property
    def count(self) -> int:
        return len(self.pages)

    @property
    def is_read_only(self) -> bool:
        return False

    def contains(self, page: Any) -> bool:
        self._ensure_not_disposed()
        if hasattr(page, "identifier"):
            return any(
                getattr(p, "identifier", None) == page.identifier for p in self.pages
            )
        return page in self.pages

    def index_of(self, page: Any) -> int:
        self._ensure_not_disposed()
        for i, p in enumerate(self.pages):
            if p is page or p == page:
                return i
        raise PdfValidationException("Page not found in collection")

    def item(self, index: int) -> Any:
        self._ensure_not_disposed()
        if index < 0 or index >= len(self.pages):
            raise IndexError("Page index out of range")
        return self.pages[index]

    def get_enumerator(self):
        self._ensure_not_disposed()
        return iter(self.pages)

    def __iter__(self):
        return iter(self.pages)

    def __len__(self) -> int:
        return len(self.pages)

    def __getitem__(self, index: int) -> Any:
        return self.pages[index]
