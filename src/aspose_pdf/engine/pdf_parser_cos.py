# PDF COS Parser

"""Implementation of a minimal PDF COS parser.

The parser focuses on the essential PDF structures required for the SDK:

* ``startxref`` - locate the cross-reference table.
* Traditional ``xref`` table (not streams) - map object numbers to file offsets.
* ``trailer`` dictionary - contains the ``Root`` reference.
* PDF objects - numbers, booleans, null, strings, names, arrays, dictionaries,
  streams and indirect references.

Object bodies are loaded **lazily** on first access via ``PdfDocument.objects``
(uncompressed ``xref`` offsets plus object-stream entries). Memory scales with
objects actually read, not the full ``xref`` size.
"""

from __future__ import annotations

import io
import logging
import mmap
import re
import zlib
from collections.abc import Callable, Iterable, Iterator, MutableMapping
from typing import Any

from aspose_pdf.exceptions import PdfParseException, PdfResourceLimitException
from aspose_pdf.load_limits import (
    PdfLoadLimits,
    _coerce_limits,
    _LoadBudget,
    _read_limited,
)

from .cos import (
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
    cos_dict_to_plain,
    decode_pdf_name,
)

logger = logging.getLogger("aspose_pdf")


def _cos_buffer_rfind(buf, needle: bytes) -> int:
    """Return the last index of *needle* in *buf*, or -1.

    Supports :class:`bytes`, :class:`mmap.mmap`, and other buffers; falls back to
    a byte scan when ``rfind`` is not available (e.g. :class:`memoryview`).
    """

    finder = getattr(buf, "rfind", None)
    if callable(finder):
        return finder(needle)

    nlen = len(needle)
    blen = len(buf)
    if nlen == 0:
        return blen
    if nlen > blen:
        return -1
    for start in range(blen - nlen, -1, -1):
        matched = True
        for j in range(nlen):
            if buf[start + j] != needle[j]:
                matched = False
                break
        if matched:
            return start
    return -1


def _cos_dictionary_bytes_at(
    data: bytes, start: int, max_depth: int | None = None
) -> bytes | None:
    """Return the PDF dictionary bytes starting at *start*, using balanced ``<<``/``>>``.

    A DOTALL non-greedy regex such as ``<<.*?>>`` stops at the first ``>>``, which
    breaks trailers (and other dicts) that contain nested dictionaries. A ``<<``
    or ``>>`` inside a literal string or a comment is not a delimiter either, so
    both are stepped over whole.
    """
    if start < 0 or start + 2 > len(data) or data[start : start + 2] != b"<<":
        return None
    depth = 1
    i = start + 2
    n = len(data)
    while i < n:
        if data[i] == 0x25:  # '%' -- a comment runs to the end of its line
            while i < n and data[i] not in b"\r\n":
                i += 1
            continue
        if data[i] == 0x28:  # '(' -- a literal string, balanced, with escapes
            nesting = 0
            while i < n:
                byte = data[i]
                if byte == 0x5C:  # '\\'
                    i += 2
                    continue
                if byte == 0x28:
                    nesting += 1
                elif byte == 0x29:
                    nesting -= 1
                    if nesting == 0:
                        i += 1
                        break
                i += 1
            continue
        if i + 1 < n and data[i : i + 2] == b"<<":
            depth += 1
            if max_depth is not None and depth > max_depth:
                raise PdfResourceLimitException(
                    "Resource limit exceeded for COS dictionary nesting: "
                    f"{depth} exceeds max_nesting_depth={max_depth}"
                )
            i += 2
            continue
        if i + 1 < n and data[i : i + 2] == b">>":
            depth -= 1
            i += 2
            if depth == 0:
                return data[start:i]
            continue
        i += 1
    return None


_PDF_WS = b" \t\n\r\f\x00"

#: How far into the data the header may start. Acrobat's own rule (PDF Reference
#: 1.7, implementation note 13), and where pdfium stops looking; anything in
#: front of it -- a mail or HTTP header left in a saved attachment, a stray BOM
#: -- is not part of the document.
_HEADER_WINDOW = 1024


def pdf_header_offset(data) -> int | None:
    """Where ``%PDF-`` starts within the first 1024 bytes, or ``None``."""
    at = bytes(data[:_HEADER_WINDOW]).find(b"%PDF-")
    return None if at < 0 else at


def pdf_header_version(data) -> str | None:
    """The version the header line names, e.g. ``"1.7"``."""
    at = pdf_header_offset(data)
    if at is None:
        return None
    line = bytes(data[at : at + 32]).split(b"\n")[0].split(b"\r")[0]
    version = line[5:].strip().decode("ascii", errors="ignore")
    return version or None
_ENDSTREAM_KW = b"endstream"
_OBJECT_HEADER_RE = re.compile(rb"(\d+)\s+(\d+)\s+obj")
_ENDOBJ_RE = re.compile(rb"endobj")
_XREF_SUBSECTION_RE = re.compile(rb"(\d+)\s+(\d+)")


def _skip_pdf_whitespace(data, pos: int, limit: int) -> int:
    while pos < limit and data[pos] in _PDF_WS:
        pos += 1
    return pos


def _skip_pdf_whitespace_and_comments(data, pos: int, limit: int) -> int:
    """Whitespace and ``% … EOL`` comments (PDF 1.7) before ``endobj``."""
    while pos < limit:
        if data[pos] in _PDF_WS:
            pos += 1
            continue
        if data[pos] == 0x25:  # '%'
            pos += 1
            while pos < limit and data[pos] not in b"\r\n":
                pos += 1
            continue
        break
    return pos


_AFTER_ENDSTREAM = re.compile(rb"endobj|\d+\s+\d+\s+obj|xref|trailer|startxref")


def _find_closing_endstream(data, stream_start: int) -> int | None:
    """Offset of the ``endstream`` that closes the stream starting at *stream_start*.

    ``None`` when the input holds no such keyword at all, which means the file
    was cut off inside this stream: there is no later object whose keyword could
    be found instead, because the stream's own comes before any of theirs.

    Used when ``/Length`` cannot be trusted. The first token-shaped ``endstream``
    followed -- past white-space and comments -- by ``endobj`` closes it, or, where
    a writer left ``endobj`` out, by the next object, the cross-reference section
    or the end of the file. The word can occur in the data itself -- an
    uncompressed content stream may well say ``endstream`` or ``endobj`` -- and
    such an occurrence is followed by more data, not by one of those; and the
    stream's own keyword comes before any later object's, so the search never
    reaches into the next object.
    """
    tok, tlen = _ENDSTREAM_KW, len(_ENDSTREAM_KW)
    n = len(data)
    pos = stream_start
    while True:
        at = data.find(tok, pos)
        if at < 0:
            return None
        after = at + tlen
        before_ok = at == stream_start or data[at - 1] in _PDF_WS
        after_ok = after == n or data[after] in _PDF_WS or data[after] in b"()<>[]{}/%"
        if before_ok and after_ok:
            k = _skip_pdf_whitespace_and_comments(data, after, n)
            if k == n or _AFTER_ENDSTREAM.match(data, k):
                return at
        pos = after


def _extract_stream_bytes(data, stream_start: int, declared_length: int | None) -> bytes:
    """Stream payload bytes for ``stream`` ... ``endstream`` (ISO 32000-1 7.3.8.1).

    ``/Length`` is trusted when ``endstream`` follows the bytes it counts, even
    past an ``endobj`` that belongs to the data: the object used to end at the
    first ``endobj`` found, so a content stream merely containing that word made
    the document unreadable. A ``/Length`` that is wrong -- too long, too short,
    negative, the most common damage a transfer does to a file -- is replaced by
    the closing ``endstream``, as pdfium, MuPDF and qpdf do, where it used to
    fail the whole document. Found that way, the end-of-line before the keyword
    is left out: 7.3.8.1 says it is not part of the data.

    When there is no ``endstream`` at all the file was cut off inside this
    stream, and the stream is the bytes that are there. That is the same damage
    as a wrong ``/Length``, differing only in how far the loss reached, so it
    recovers the same way rather than failing the document: qpdf and MuPDF both
    read such a file, and the pages before the cut come back whole.
    """
    tok, tlen = _ENDSTREAM_KW, len(_ENDSTREAM_KW)
    n = len(data)
    if declared_length is not None:
        if declared_length >= 0:
            j = _skip_pdf_whitespace(data, stream_start + declared_length, n)
            if data[j : j + tlen] == tok:
                return bytes(data[stream_start : stream_start + declared_length])
        logger.warning(
            "stream /Length %d does not reach endstream; reading to the keyword",
            declared_length,
        )
    end_at = _find_closing_endstream(data, stream_start)
    if end_at is None:
        logger.warning(
            "stream at byte %d is not closed by endstream; the input ends "
            "inside it, so it is read to the end of the data",
            stream_start,
        )
        return bytes(data[stream_start:n])
    if end_at > stream_start and data[end_at - 1] == 0x0A:
        end_at -= 2 if end_at - 1 > stream_start and data[end_at - 2] == 0x0D else 1
    elif end_at > stream_start and data[end_at - 1] == 0x0D:
        end_at -= 1
    return bytes(data[stream_start:end_at])


_STRING_ESCAPES = {
    "n": 0x0A,
    "r": 0x0D,
    "t": 0x09,
    "b": 0x08,
    "f": 0x0C,
    "(": 0x28,
    ")": 0x29,
    "\\": 0x5C,
}


class _Tokenizer:
    """A tiny recursive-descent tokenizer for PDF syntax.

    The source is a ``str`` decoded with ``latin-1`` so that each byte maps to a
    Unicode code point preserving raw byte values for hex strings and streams.
    """

    def __init__(
        self,
        data: str,
        limits: PdfLoadLimits | None = None,
        *,
        start: int = 0,
        end: int | None = None,
    ) -> None:
        resolved_end = len(data) if end is None else end
        if start < 0 or resolved_end < start or resolved_end > len(data):
            raise ValueError("tokenizer bounds are outside the source text")
        self.s = data
        self.pos = start
        self.len = resolved_end
        self._limits = _coerce_limits(limits)

    def _check_depth(self, depth: int) -> None:
        limit = self._limits.max_nesting_depth
        if limit is not None and depth > limit:
            raise PdfResourceLimitException(
                f"Resource limit exceeded for COS nesting: {depth} exceeds "
                f"max_nesting_depth={limit}"
            )

    def _check_items(self, count: int) -> None:
        limit = self._limits.max_container_items
        if limit is not None and count > limit:
            raise PdfResourceLimitException(
                f"Resource limit exceeded for COS container items: {count} "
                f"exceeds max_container_items={limit}"
            )

    # ---------------------------------------------------------------------
    # Basic helpers
    # ---------------------------------------------------------------------
    def _peek(self) -> str:
        return self.s[self.pos] if self.pos < self.len else ""

    def _consume(self, n: int = 1) -> None:
        self.pos += n

    def _consume_whitespace(self) -> None:
        """Skip white-space and comments (ISO 32000-1 7.2.2, 7.2.3).

        A comment may stand anywhere white-space may, and ReportLab writes one
        into every trailer dictionary: read as a token, it failed the trailer,
        and the reconstruction that followed lost it too -- the document
        information, the file identifier and, in an encrypted file, the
        ``/Encrypt`` entry without which it cannot be opened at all. Form feed
        is white-space as well.
        """
        while self.pos < self.len:
            ch = self.s[self.pos]
            if ch in " \t\r\n\f\0":
                self.pos += 1
            elif ch == "%":
                while self.pos < self.len and self.s[self.pos] not in "\r\n":
                    self.pos += 1
            else:
                break

    # ---------------------------------------------------------------------
    # Token readers
    # ---------------------------------------------------------------------
    def read(self, _depth: int = 0) -> Any:
        self._check_depth(_depth)
        self._consume_whitespace()
        ch = self._peek()
        if ch == "<":
            if self.s.startswith("<<", self.pos):
                return self._read_dictionary(_depth + 1)
            else:
                return self._read_hex_string()
        if ch == "[":
            return self._read_array(_depth + 1)
        if ch == "(":
            return self._read_literal_string()
        if ch == "/":
            return self._read_name()
        if ch.isdigit() or ch in "+-.":
            # Could be a number or an indirect reference; resolve later. A real
            # may begin with its period -- ISO 32000-1 7.3.3 gives ".002" and
            # "-.002" as examples, and MuPDF and Ghostscript write them -- and
            # leaving "." out here made one such number, anywhere in a file,
            # fail the whole document.
            return self._read_number_or_reference()
        if ch in "tf":
            # true / false
            word = self._read_word()
            if word == "true":
                return PdfBoolean(True)
            if word == "false":
                return PdfBoolean(False)
        if ch == "n":
            word = self._read_word()
            if word == "null":
                return PdfNull()
        raise PdfParseException(f"Unexpected token at position {self.pos}: {ch!r}")

    # ---------------------------------------------------------------------
    # Individual token implementations
    # ---------------------------------------------------------------------
    def _read_word(self) -> str:
        start = self.pos
        while self.pos < self.len and self.s[self.pos].isalpha():
            self.pos += 1
        return self.s[start : self.pos]

    def _read_name(self) -> PdfName:
        self._consume()  # consume '/'
        start = self.pos
        while self.pos < self.len and self.s[self.pos] not in " \t\r\n<>[]()/":
            self.pos += 1
        return PdfName(decode_pdf_name(self.s[start : self.pos]))

    def _read_number(self) -> PdfNumber:
        start = self.pos
        # optional sign
        if self._peek() in "+-":
            self._consume()
        while self.pos < self.len and (
            self.s[self.pos].isdigit() or self.s[self.pos] == "."
        ):
            self._consume()
        num_str = self.s[start : self.pos]
        if "." in num_str:
            value: int | float = float(num_str)
        else:
            value = int(num_str)
        return PdfNumber(value)

    def _read_number_or_reference(self) -> Any:
        # Peek ahead to see if we have "num gen R"
        saved = self.pos
        first = self._read_number()
        self._consume_whitespace()
        # A second number only if there is a character to start one. At the
        # end of the input _peek() is "", and "" in "+-" is True, so a number
        # with nothing after it -- the last member of an object stream, often a
        # stream's /Length -- used to send the lookahead past the end and lose
        # the object.
        following = self._peek()
        if following and (following.isdigit() or following in "+-"):
            second = self._read_number()
            self._consume_whitespace()
            if self.s.startswith("R", self.pos):
                self._consume()  # consume 'R'
                return PdfIndirectReference(int(first.value), int(second.value))
        # not a reference - restore and return first number
        self.pos = saved
        return self._read_number()

    def _read_literal_string(self) -> PdfString:
        """Read ``( ... )`` into the bytes it stands for.

        ISO 32000-1 7.3.4.2. The escapes are the point: a backslash used to
        swallow the character after it, so every ``\\(``, ``\\)`` and ``\\\\``
        vanished from the value -- silently deleting those characters from any
        title, bookmark, annotation or field text that contained them. Bytes
        rather than text, because ``\\ddd`` names a byte and a literal string
        may hold any encoding.
        """
        self._consume()  # '(' opening
        result = bytearray()
        depth = 1
        while self.pos < self.len and depth > 0:
            ch = self._peek()
            self._consume()
            if ch == "\\":
                if self.pos >= self.len:
                    break
                escaped = self._peek()
                self._consume()
                if escaped in _STRING_ESCAPES:
                    result.append(_STRING_ESCAPES[escaped])
                elif escaped in "01234567":
                    digits = escaped
                    while (
                        len(digits) < 3
                        and self.pos < self.len
                        and self._peek() in "01234567"
                    ):
                        digits += self._peek()
                        self._consume()
                    # High-order overflow is ignored rather than an error.
                    result.append(int(digits, 8) & 0xFF)
                elif escaped in "\r\n":
                    # A backslash before an end-of-line continues the line and
                    # contributes nothing at all.
                    if escaped == "\r" and self._peek() == "\n":
                        self._consume()
                else:
                    # Any other character stands for itself, backslash dropped.
                    result.append(ord(escaped) & 0xFF)
                continue
            if ch == "(":
                depth += 1
                self._check_depth(depth)
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    break
            elif ch in "\r\n":
                # However an end-of-line is written inside the string, its
                # value is one line feed.
                if ch == "\r" and self._peek() == "\n":
                    self._consume()
                result.append(0x0A)
                continue
            result.append(ord(ch) & 0xFF)
        if depth != 0:
            raise PdfParseException("Unterminated PDF literal string")
        return PdfString(bytes(result))

    def _read_hex_string(self) -> PdfString:
        self._consume()  # '<' opening
        hex_chars = []
        while self.pos < self.len:
            ch = self._peek()
            if ch == ">":
                self._consume()
                break
            if ch in " \t\r\n":
                self._consume()
                continue
            hex_chars.append(ch)
            self._consume()
        hex_str = "".join(hex_chars)
        # Pad with a zero if odd length
        if len(hex_str) % 2 == 1:
            hex_str += "0"
        raw = bytes.fromhex(hex_str)
        return PdfString(raw)

    def _read_array(self, _depth: int = 1) -> PdfArray:
        self._check_depth(_depth)
        self._consume()  # '['
        items: list[Any] = []
        while True:
            self._consume_whitespace()
            if not self._peek():
                raise PdfParseException("Unterminated PDF array")
            if self._peek() == "]":
                self._consume()
                break
            items.append(self.read(_depth))
            self._check_items(len(items))
        return PdfArray(items)

    def _read_dictionary(self, _depth: int = 1) -> PdfDictionary:
        self._check_depth(_depth)
        self._consume(2)  # '<<'
        mapping: dict[PdfName, Any] = {}
        parsed_pairs = 0
        while True:
            self._consume_whitespace()
            if not self._peek():
                raise PdfParseException("Unterminated PDF dictionary")
            if self.s.startswith(">>", self.pos):
                self._consume(2)
                break
            key = self._read_name()
            value = self.read(_depth)
            mapping[key] = value
            parsed_pairs += 1
            self._check_items(parsed_pairs)
        return PdfDictionary(mapping)


class PdfCosParser:
    """Parse a PDF file (bytes) into a :class:`PdfDocument`.

    The implementation supports both classic cross-reference tables and
    PDF 1.5+ XRef Streams and Object Streams. It builds xref metadata up front
    and materializes each object body when first read through ``doc.objects``.
    """

    def __init__(
        self,
        data,
        *,
        limits: PdfLoadLimits | None = None,
        budget: _LoadBudget | None = None,
    ) -> None:
        self._limits = _coerce_limits(limits)
        self._budget = budget or _LoadBudget(self._limits)
        # Accept bytes, mmap, memoryview, or file-like. Avoid a full-stream
        # read() when the source is mmap-able (real file) or BytesIO (buffer view).
        if isinstance(data, mmap.mmap):
            self._data = data
        elif hasattr(data, "read"):
            mm: mmap.mmap | None = None
            if not isinstance(data, io.BytesIO):
                try:
                    fd = data.fileno()
                except (AttributeError, OSError):
                    fd = None
                else:
                    try:
                        mm = mmap.mmap(fd, 0, access=mmap.ACCESS_READ)
                    except OSError:
                        mm = None
            if mm is not None:
                self._data = mm
            elif isinstance(data, io.BytesIO):
                pos = data.tell()
                view = data.getbuffer()[pos:]
                try:
                    self._budget.check_input(len(view))
                    self._data = bytes(view)
                finally:
                    view.release()
            else:
                self._data = _read_limited(data, self._budget)
        else:
            self._data = data
        self._budget.check_input(len(self._data))
        self._objects: dict[int, Any] = {}
        self._generations: dict[int, int] = {}
        self._compressed_objects: dict[
            int, tuple[int, int]
        ] = {}  # obj_num -> (objstm_num, index)
        self.trailer: PdfDictionary = PdfDictionary()
        #: Offsets of streams whose indirect ``/Length`` is being resolved.
        self._resolving_lengths: set[int] = set()

    # ---------------------------------------------------------------------
    # Public API
    # ---------------------------------------------------------------------
    def parse(self) -> PdfDocument:
        doc = PdfDocument()
        try:
            self._compressed_objects.clear()
            self._generations.clear()
            startxref_offset = self._find_startxref()
            xref_offset = self._read_int_at(startxref_offset)
            shift = self._offset_shift(xref_offset)
            doc.offset_shift = shift

            # Process xref chain (may include multiple /Prev sections)
            all_xref: dict[int, int] = {}
            current_offset = xref_offset + shift
            trailer_dict = None
            seen_xref_offsets: set[int] = set()
            #: Object numbers a newer section has already answered for.
            claimed: set[int] = set()
            xref_sections = 0

            while current_offset is not None:
                if current_offset in seen_xref_offsets:
                    raise PdfResourceLimitException(
                        f"Cycle detected in xref /Prev chain at offset {current_offset}"
                    )
                if current_offset < 0 or current_offset >= len(self._data):
                    raise PdfParseException(
                        f"xref offset {current_offset} is outside the PDF input"
                    )
                seen_xref_offsets.add(current_offset)
                xref_sections += 1
                self._budget.check(
                    xref_sections, "max_xref_sections", "xref sections"
                )
                # Each section is read on its own so the chain can decide what
                # it is allowed to say. `_parse_xref_section` reports objects
                # living in object streams by writing into the parser, so the
                # sink is swapped for the call.
                outer, self._compressed_objects = self._compressed_objects, {}
                generations, self._generations = self._generations, {}
                try:
                    xref_table, trailer = self._parse_xref_section(current_offset)
                    self._merge_hybrid_xref_stream(xref_table, trailer, shift)
                    section_compressed = self._compressed_objects
                    section_generations = self._generations
                finally:
                    self._compressed_objects = outer
                    self._generations = generations
                # The chain is walked newest first, and the newest revision to
                # mention an object is the one that owns it -- *whichever form
                # it takes*. An object moved out of an object stream by a later
                # revision, or freed by one, otherwise kept answering from the
                # older copy: the merge was keeping newest-wins for plain
                # entries and letting compressed ones through unconditionally.
                for obj_num, off in xref_table.items():
                    if obj_num not in claimed:
                        claimed.add(obj_num)
                        all_xref[obj_num] = off + shift if off > 0 else 0
                        self._generations[obj_num] = section_generations.get(obj_num, 0)
                for obj_num, location in section_compressed.items():
                    if obj_num not in claimed:
                        claimed.add(obj_num)
                        self._compressed_objects[obj_num] = location
                        self._generations[obj_num] = 0
                self._budget.check_objects(
                    len(all_xref) + len(self._compressed_objects)
                )
                if trailer_dict is None:
                    trailer_dict = trailer
                # Check for /Prev
                prev_ref = trailer.mapping.get(PdfName("Prev"))
                if isinstance(prev_ref, PdfNumber):
                    current_offset = int(prev_ref.value) + shift
                else:
                    current_offset = None

            doc.xref_table = all_xref
            doc.trailer = trailer_dict
            self.trailer = trailer_dict

            reconstructed = False
        except (PdfParseException, ValueError, IndexError, zlib.error):
            # Recover only when the primary xref/startxref path failed for
            # xref-typical reasons. Broader ``Exception`` hid non-xref bugs
            # and produced partial/wrong graphs.
            self._compressed_objects.clear()
            self._generations.clear()
            all_xref, trailer_dict = self._reconstruct_xref()
            doc.xref_table = all_xref
            doc.trailer = trailer_dict
            self.trailer = trailer_dict
            reconstructed = True

        xref_used = {num: off for num, off in all_xref.items() if off > 0}
        if not xref_used and not self._compressed_objects and not reconstructed:
            # A table that parsed but names no object -- truncated to its free
            # entry, say -- is as useless as one that would not parse at all,
            # and the objects are usually still in the file. The scan that the
            # failure path would have run is run here too, so that the refusal
            # below only ever follows a reconstruction that found nothing.
            self._compressed_objects.clear()
            self._generations.clear()
            all_xref, recovered_trailer = self._reconstruct_xref()
            if trailer_dict is None or PdfName("Root") not in trailer_dict.mapping:
                trailer_dict = recovered_trailer
            doc.xref_table = all_xref
            doc.trailer = trailer_dict
            self.trailer = trailer_dict
            xref_used = {num: off for num, off in all_xref.items() if off > 0}

        if not xref_used and not self._compressed_objects:
            # Nothing in the input is a PDF object: no xref entry survived and
            # the reconstruction scan, which reads the whole file looking for
            # "N G obj", found nothing either. There is no graph to hand back,
            # and inventing one would let a caller act on a document that the
            # file does not describe. qpdf, pdfium and MuPDF all refuse such a
            # file; so do we.
            raise PdfParseException(
                "No PDF objects found in the input: it has a header but no body"
            )
        self._budget.check_objects(len(xref_used) + len(self._compressed_objects))
        lazy_map = LazyPdfObjectStore(self, xref_used, dict(self._compressed_objects))
        doc.objects = lazy_map
        doc.generations = self._generations
        self._objects = lazy_map

        # If Root is still missing, scan object numbers (load one at a time)
        if PdfName("Root") not in doc.trailer:
            candidate_ids = sorted(set(xref_used) | set(self._compressed_objects))
            for obj_num in candidate_ids:
                try:
                    obj = lazy_map[obj_num]
                except KeyError:
                    continue
                if isinstance(obj, PdfDictionary) and PdfName("Type") in obj.mapping:
                    if obj.mapping[PdfName("Type")] == PdfName("Catalog"):
                        doc.trailer[PdfName("Root")] = doc.reference(obj_num)
                        break

        return doc

    def get_object(self, ref: PdfIndirectReference) -> Any:
        """Retrieve a parsed object by its indirect reference."""
        if ref.gen_number != self._generations.get(ref.object_number, 0):
            return None
        return self._objects.get(ref.object_number)

    def _resolve(self, obj: Any) -> Any:
        """Dereference an indirect reference, returning the object itself."""
        if isinstance(obj, PdfIndirectReference) and self._objects is not None:
            return self.get_object(obj)
        return obj

    # ---------------------------------------------------------------------
    # XRef Section Parsing
    # ---------------------------------------------------------------------
    def _reconstruct_xref(self) -> tuple[dict[int, int], PdfDictionary]:
        """Scans the entire file for 'obj' markers to reconstruct a missing/corrupted XRef."""
        logger.warning(
            "XRef table missing or corrupted. Initiating full-file reconstruction scan."
        )
        xref_table: dict[int, int] = {}
        trailer = PdfDictionary()

        # Scan for "N G obj"
        obj_regex = re.compile(rb"(\d+)\s+(\d+)\s+obj")
        for match in obj_regex.finditer(self._data):
            obj_num = int(match.group(1))
            self._budget.check_object_id(obj_num)
            offset = match.start()
            # In a multi-update PDF, later objects override earlier ones
            xref_table[obj_num] = offset
            self._generations[obj_num] = int(match.group(2))
            self._budget.check_objects(len(xref_table))

        # Scan for "trailer" to find Root/Info (balanced dict — nested << >> safe)
        kw = b"trailer"
        pos = 0
        while True:
            idx = self._data.find(kw, pos)
            if idx == -1:
                break
            j = idx + len(kw)
            while j < len(self._data) and self._data[j] in b" \t\r\n":
                j += 1
            dict_bytes = _cos_dictionary_bytes_at(
                self._data, j, self._limits.max_nesting_depth
            )
            if dict_bytes is not None:
                try:
                    t = self._parse_dictionary(dict_bytes)
                    for k, v in t.mapping.items():
                        trailer[k] = v
                except PdfResourceLimitException:
                    raise
                except Exception:
                    pass
            pos = idx + 1

        self._rebuild_compressed_objects_from_objstms(xref_table)
        return xref_table, trailer

    def _object_stream_members_in_order(self, objstm: PdfStream) -> list[int]:
        """Object numbers stored in *objstm* header (PDF order), or empty if unusable."""
        from .filters import StreamDecoder

        n_obj = objstm.mapping.get(PdfName("N"))
        first_obj = objstm.mapping.get(PdfName("First"))
        if not isinstance(n_obj, PdfNumber) or not isinstance(first_obj, PdfNumber):
            return []
        n = int(n_obj.value)
        if n <= 0:
            return []
        self._budget.check_objects(n)

        filter_obj = objstm.mapping.get(PdfName("Filter"))
        filter_name = None
        if isinstance(filter_obj, PdfName):
            filter_name = filter_obj.name.lstrip("/")
        decode_parms = objstm.mapping.get(PdfName("DecodeParms"))

        content = objstm.content
        if filter_name:
            try:
                content = StreamDecoder.decode(
                    content,
                    filter_name,
                    decode_parms,
                    limits=self._limits,
                )
            except PdfResourceLimitException:
                raise
            except Exception:
                return []
        self._budget.reserve_decoded(
            len(content),
            "object stream",
        )

        try:
            text = content.decode("latin-1")
        except Exception:
            return []

        tokenizer = _Tokenizer(text, self._limits)
        nums: list[int] = []
        try:
            for _ in range(n):
                tokenizer._consume_whitespace()
                obj_num = int(tokenizer._read_number().value)
                self._budget.check_object_id(obj_num)
                tokenizer._consume_whitespace()
                tokenizer._read_number()
                nums.append(obj_num)
        except (ValueError, IndexError, AttributeError):
            return []
        return nums

    def _rebuild_compressed_objects_from_objstms(
        self, xref_table: dict[int, int]
    ) -> None:
        """Register object-stream members when xref metadata was rebuilt by scanning."""
        for stm_obj_num, off in xref_table.items():
            if off <= 0:
                continue
            try:
                obj = self._parse_object_at(off)
            except (PdfParseException, ValueError, IndexError, KeyError):
                continue
            if not isinstance(obj, PdfStream):
                continue
            if obj.mapping.get(PdfName("Type")) != PdfName("ObjStm"):
                continue
            for idx, member_num in enumerate(self._object_stream_members_in_order(obj)):
                if member_num == stm_obj_num:
                    continue
                if xref_table.get(member_num, 0) > 0:
                    continue
                self._compressed_objects[member_num] = (stm_obj_num, idx)
                self._generations[member_num] = 0

    def _offset_shift(self, xref_offset: int) -> int:
        """How far every offset in the file is off, if bytes were put before it.

        Something prepended to a finished file -- a mail or HTTP header left in
        front of a saved attachment -- moves every byte but changes no offset,
        so ``startxref`` points that many bytes short. When it does not land on
        a cross-reference section but lands on one moved by the header's
        position, that position is the shift; qpdf, MuPDF and pdfium all read
        such a file. A file whose offsets were written with the prefix already
        there needs none.
        """
        header_at = pdf_header_offset(self._data)
        if not header_at:
            return 0
        if self._looks_like_xref_section(xref_offset):
            return 0
        if self._looks_like_xref_section(xref_offset + header_at):
            return header_at
        return 0

    def _looks_like_xref_section(self, offset: int) -> bool:
        if offset < 0 or offset >= len(self._data):
            return False
        return self._data[offset : offset + 4] == b"xref" or bool(
            _OBJECT_HEADER_RE.match(self._data, offset)
        )

    def _merge_hybrid_xref_stream(
        self, xref_table: dict[int, int], trailer: PdfDictionary, shift: int = 0
    ) -> None:
        """Add a hybrid-reference file's ``/XRefStm`` entries to its section.

        ISO 32000-1 7.5.8.4: a file readable by PDF 1.4 software keeps its
        classic table for the objects such software can reach and indexes the
        rest -- those in object streams -- in a cross-reference stream named by
        the trailer's ``/XRefStm``. It is one revision: the stream answers for
        the objects the table does not list in use. Ignoring it left every
        object in an object stream unresolved, so such a document opened with
        no text, no metadata and whatever else lived there. A stream that does
        not parse is ignored, as a PDF 1.4 reader ignores it.
        """
        location = trailer.mapping.get(PdfName("XRefStm"))
        if not isinstance(location, PdfNumber):
            return
        offset = int(location.value) + shift
        if offset < 0 or offset >= len(self._data):
            return
        compressed, self._compressed_objects = self._compressed_objects, {}
        generations, self._generations = self._generations, {}
        try:
            stream_table, _stream_trailer = self._parse_xref_stream(offset)
            stream_compressed = self._compressed_objects
            stream_generations = self._generations
        except PdfResourceLimitException:
            raise
        except (PdfParseException, ValueError, IndexError, zlib.error):
            return
        finally:
            self._compressed_objects = compressed
            self._generations = generations
        # The table answers first: its in-use entries are kept, and the merge
        # into the chain lets a plain entry claim a number before a packed one.
        for obj_num, obj_offset in stream_table.items():
            if xref_table.get(obj_num, 0) <= 0:
                xref_table[obj_num] = obj_offset
                self._generations[obj_num] = stream_generations.get(obj_num, 0)
        for obj_num, location in stream_compressed.items():
            if xref_table.get(obj_num, 0) <= 0:
                xref_table.pop(obj_num, None)
                self._compressed_objects[obj_num] = location
                self._generations[obj_num] = 0

    def _parse_xref_section(self, offset: int) -> tuple[dict[int, int], PdfDictionary]:
        """Parse an xref section at the given offset.

        Detects whether it's a traditional xref table or an XRef Stream.
        """
        if self._data[offset : offset + 4] == b"xref":
            return self._parse_traditional_xref(offset)
        else:
            # XRef Stream (PDF 1.5+)
            return self._parse_xref_stream(offset)

    def _parse_xref_stream(self, offset: int) -> tuple[dict[int, int], PdfDictionary]:
        """Parse an XRef Stream (PDF 1.5+)."""
        from .filters import StreamDecoder

        stream_obj = self._parse_object_at(offset)
        if not isinstance(stream_obj, PdfStream):
            raise PdfParseException(f"Expected XRef Stream at offset {offset}")

        # The stream dictionary IS the trailer
        trailer = PdfDictionary(stream_obj.mapping)

        # Get /W array (field widths)
        w_obj = stream_obj.mapping.get(PdfName("W"))
        if not isinstance(w_obj, PdfArray) or len(w_obj.items) != 3:
            raise PdfParseException("XRef Stream missing or invalid /W array")
        w: list[int] = []
        for x in w_obj.items:
            if not isinstance(x, PdfNumber):
                raise PdfParseException(
                    "XRef Stream /W entries must be numbers",
                )
            wi = int(x.value)
            if wi < 0:
                raise PdfParseException(
                    "XRef Stream /W entries must be non-negative",
                )
            w.append(wi)
        entry_size = sum(w)
        if entry_size <= 0:
            raise PdfParseException(
                "XRef Stream /W widths must sum to a positive entry size",
            )

        # Get /Size (required for subsection layout)
        size_obj = stream_obj.mapping.get(PdfName("Size"))
        if not isinstance(size_obj, PdfNumber):
            raise PdfParseException("XRef Stream missing or invalid /Size")
        size = int(size_obj.value)
        if size < 1:
            raise PdfParseException("XRef Stream /Size must be at least 1")
        self._budget.check_objects(size)

        # Get /Index (optional, default [0, Size])
        index_obj = stream_obj.mapping.get(PdfName("Index"))
        if isinstance(index_obj, PdfArray):
            if len(index_obj.items) % 2:
                raise PdfParseException(
                    "XRef Stream /Index must contain start/count pairs"
                )
            index_data = []
            for item in index_obj.items:
                if not isinstance(item, PdfNumber):
                    raise PdfParseException(
                        "XRef Stream /Index entries must be numbers"
                    )
                index_data.append(int(item.value))
        else:
            index_data = [0, size]
        requested_entries = 0
        for i in range(0, len(index_data), 2):
            if i + 1 >= len(index_data):
                break
            count = index_data[i + 1]
            if count < 0:
                raise PdfParseException("XRef Stream /Index count must be non-negative")
            requested_entries += count
            start = index_data[i]
            if start < 0 or start + count > size:
                raise PdfParseException(
                    "XRef Stream /Index range must fit within /Size"
                )
            if count:
                self._budget.check_object_id(start + count - 1)
        self._budget.check_objects(requested_entries)
        expected_content_bytes = requested_entries * entry_size
        self._budget.check(
            expected_content_bytes,
            "max_decoded_stream_bytes",
            "xref stream bytes",
        )

        # Decode stream content
        filter_obj = stream_obj.mapping.get(PdfName("Filter"))
        filter_name = None
        if isinstance(filter_obj, PdfName):
            filter_name = filter_obj.name.lstrip("/")
        # No resolver: the cross-reference stream is parsed before any object
        # can be looked up, so its own /DecodeParms has to be a direct object.
        decode_parms = cos_dict_to_plain(stream_obj.mapping.get(PdfName("DecodeParms")))

        # The limit applies to what inflate produces, which a PNG predictor has
        # not been undone on yet: it prefixes every row with a filter-type byte
        # (ISO 32000-1 7.4.4.4), so that intermediate is one byte per entry
        # longer than the entries are. Sizing the limit to the entries alone
        # rejects the predictor'd cross-reference streams that most producers
        # write -- which is to say, most PDFs.
        inflated_bytes = expected_content_bytes
        if _png_predictor(decode_parms):
            inflated_bytes += requested_entries

        content = stream_obj.content
        if filter_name:
            content = StreamDecoder.decode(
                content,
                filter_name,
                decode_parms,
                limits=self._limits,
                max_output_bytes=inflated_bytes,
            )
        self._budget.reserve_decoded(len(content), "xref stream")
        if len(content) < expected_content_bytes:
            raise PdfParseException(
                "XRef Stream ends before all declared entries are present"
            )

        # Parse entries
        xref_table: dict[int, int] = {}
        pos = 0

        # Process subsections from /Index
        for i in range(0, len(index_data), 2):
            start_obj = index_data[i]
            count = index_data[i + 1] if i + 1 < len(index_data) else 0

            for j in range(count):
                obj_num = start_obj + j
                self._budget.check_object_id(obj_num)
                if pos + entry_size > len(content):
                    break

                # Read fields
                field1 = self._read_field(content, pos, w[0]) if w[0] > 0 else 1
                field2 = self._read_field(content, pos + w[0], w[1])
                field3 = (
                    self._read_field(content, pos + w[0] + w[1], w[2])
                    if w[2] > 0
                    else 0
                )
                pos += entry_size

                if field1 == 0:
                    # Freed. Recorded all the same, as offset zero: a revision
                    # that deletes an object has spoken for it, and without the
                    # entry an older section would put the object back.
                    xref_table.setdefault(obj_num, 0)
                    self._generations[obj_num] = field3
                elif field1 == 1:
                    # Uncompressed object: field2 = offset, field3 = gen
                    xref_table[obj_num] = field2
                    self._generations[obj_num] = field3
                elif field1 == 2:
                    # Compressed object: field2 = ObjStm number, field3 = index
                    self._budget.check_object_id(field2)
                    self._compressed_objects[obj_num] = (field2, field3)
                    self._generations[obj_num] = 0

        return xref_table, trailer

    def _read_field(self, data: bytes, offset: int, width: int) -> int:
        """Read a big-endian integer field from binary data."""
        if width == 0:
            return 0
        value = 0
        for i in range(width):
            if offset + i < len(data):
                value = (value << 8) | data[offset + i]
        return value

    # ---------------------------------------------------------------------
    # Object Stream Parsing
    # ---------------------------------------------------------------------
    def _parse_object_stream(self, objstm: PdfStream) -> dict[int, Any]:
        """Parse an Object Stream and extract all contained objects."""
        from .filters import StreamDecoder

        # Get /N (number of objects) and /First (offset of first object data)
        n_obj = objstm.mapping.get(PdfName("N"))
        first_obj = objstm.mapping.get(PdfName("First"))

        if not isinstance(n_obj, PdfNumber) or not isinstance(first_obj, PdfNumber):
            return {}

        n = int(n_obj.value)
        first = int(first_obj.value)
        if n < 0 or first < 0:
            raise PdfParseException("Object stream /N and /First must be non-negative")
        self._budget.check_objects(n)

        # Decode stream
        filter_obj = objstm.mapping.get(PdfName("Filter"))
        filter_name = None
        if isinstance(filter_obj, PdfName):
            filter_name = filter_obj.name.lstrip("/")
        decode_parms = cos_dict_to_plain(
            self._resolve(objstm.mapping.get(PdfName("DecodeParms"))), self._resolve
        )

        content = objstm.content
        if filter_name:
            content = StreamDecoder.decode(
                content,
                filter_name,
                decode_parms,
                limits=self._limits,
            )
        self._budget.reserve_decoded(
            len(content),
            "object stream",
        )

        text = content.decode("latin-1")
        if first > len(text):
            raise PdfParseException(
                "Object stream /First points past the decoded stream"
            )

        # Parse header: N pairs of "obj_num offset"
        tokenizer = _Tokenizer(text, self._limits, end=first)
        pairs = []
        for _ in range(n):
            tokenizer._consume_whitespace()
            obj_num = int(tokenizer._read_number().value)
            self._budget.check_object_id(obj_num)
            tokenizer._consume_whitespace()
            obj_offset = int(tokenizer._read_number().value)
            if obj_offset < 0:
                raise PdfParseException(
                    "Object stream object offsets must be non-negative"
                )
            pairs.append((obj_num, obj_offset))

        # Parse objects; do not drop per-object tokenizer failures silently.
        result: dict[int, Any] = {}
        for index, (obj_num, obj_offset) in enumerate(pairs):
            abs_offset = first + obj_offset
            if abs_offset < 0 or abs_offset > len(text):
                raise PdfParseException(
                    f"Object stream: object {obj_num} body offset out of range "
                    f"(first={first}, relative={obj_offset}, abs={abs_offset}, "
                    f"decoded_length={len(text)})"
                )
            if index + 1 < len(pairs):
                next_offset = pairs[index + 1][1]
                if next_offset < obj_offset:
                    raise PdfParseException(
                        "Object stream body offsets must be non-decreasing"
                    )
                body_end = first + next_offset
            else:
                body_end = len(text)
            if body_end > len(text):
                raise PdfParseException(
                    f"Object stream: object {obj_num} body extends past the "
                    "decoded stream"
                )
            self._budget.check(
                body_end - abs_offset,
                "max_object_bytes",
                f"object stream member {obj_num} bytes",
            )
            try:
                obj_tokenizer = _Tokenizer(
                    text,
                    self._limits,
                    start=abs_offset,
                    end=body_end,
                )
                obj = obj_tokenizer.read()
                result[obj_num] = obj
            except (ValueError, IndexError) as e:
                raise PdfParseException(
                    f"Failed to parse object {obj_num} in object stream "
                    f"(stream body offset {abs_offset})"
                ) from e

        return result

    # ---------------------------------------------------------------------
    # Traditional XRef Parsing
    # ---------------------------------------------------------------------
    def _parse_traditional_xref_row(self, pos: int) -> tuple[int, int, bytes, int]:
        """Parse one xref data row, skipping blank lines and '%' comments.

        Returns ``(byte_offset, generation, flag_first_byte, new_pos)``.
        ``flag_first_byte`` is ``b'n'`` or ``b'f'`` for in-use vs free.
        """
        while True:
            if pos >= len(self._data):
                raise PdfParseException("Incomplete xref entry")
            while pos < len(self._data) and self._data[pos] in b" \t\r\n":
                pos += 1
            if pos >= len(self._data):
                raise PdfParseException("Incomplete xref entry")
            line_start = pos
            while pos < len(self._data) and self._data[pos] not in b"\r\n":
                pos += 1
            raw = self._data[line_start:pos]
            while pos < len(self._data) and self._data[pos] in b"\r\n":
                pos += 1
            line = raw.strip()
            if not line:
                continue
            if line.startswith(b"%"):
                continue
            parts = line.split()
            if len(parts) < 3:
                raise PdfParseException("Invalid xref entry line")
            try:
                offset_val = int(parts[0])
                gen_val = int(parts[1])
            except ValueError as e:
                raise PdfParseException("Invalid xref entry line") from e
            flag_token = parts[2]
            if not flag_token:
                raise PdfParseException("Invalid xref entry line")
            return offset_val, gen_val, flag_token[:1], pos

    def _parse_traditional_xref(
        self, offset: int
    ) -> tuple[dict[int, int], PdfDictionary]:
        """Parse a traditional xref table and trailer."""
        pos = offset + 4
        # Skip possible whitespace / newline after 'xref'
        while pos < len(self._data) and self._data[pos] in b" \t\r\n":
            pos += 1
        xref_table: dict[int, int] = {}
        # Parse sections: start_obj count
        while True:
            while pos < len(self._data) and self._data[pos] in b" \t\r\n":
                pos += 1
            if pos + 7 <= len(self._data) and self._data[pos : pos + 7] == b"trailer":
                break
            # Read "start count"
            m = _XREF_SUBSECTION_RE.match(self._data, pos)
            if not m:
                raise PdfParseException("Invalid xref subsection header")
            start_obj = int(m.group(1))
            count = int(m.group(2))
            if count:
                self._budget.check_object_id(start_obj + count - 1)
            self._budget.check_objects(len(xref_table) + count)
            pos = m.end()
            # Skip newline after header
            while pos < len(self._data) and self._data[pos] in b"\r\n":
                pos += 1
            # Read each entry line (spacing between fields may vary)
            for i in range(count):
                offset_val, generation, flag, pos = self._parse_traditional_xref_row(pos)
                xref_table[start_obj + i] = offset_val if flag == b"n" else 0
                self._generations[start_obj + i] = generation
        # At this point 'trailer' keyword should be present
        if self._data[pos : pos + 7] != b"trailer":
            raise PdfParseException("trailer keyword not found after xref table")
        pos += len(b"trailer")
        # Skip whitespace before dictionary
        while pos < len(self._data) and self._data[pos] in b" \t\r\n":
            pos += 1
        # Extract the dictionary text (it starts with << and ends with >>)
        dict_start = pos
        dict_bytes = _cos_dictionary_bytes_at(
            self._data, dict_start, self._limits.max_nesting_depth
        )
        if dict_bytes is None:
            raise PdfParseException("Unable to parse trailer dictionary")
        trailer_dict = self._parse_dictionary(dict_bytes)
        return xref_table, trailer_dict

    # ---------------------------------------------------------------------
    # Helper methods
    # ---------------------------------------------------------------------
    def _find_startxref(self) -> int:
        # Search backwards for the literal "startxref"
        idx = _cos_buffer_rfind(self._data, b"startxref")
        if idx == -1:
            raise PdfParseException("startxref not found in PDF data")
        return idx + len(b"startxref")

    def _read_int_at(self, pos: int) -> int:
        # Skip whitespace and read an integer until newline or whitespace
        while pos < len(self._data) and self._data[pos] in b" \t\r\n":
            pos += 1
        end = pos
        while end < len(self._data) and self._data[end] in b"0123456789":
            end += 1
        return int(self._data[pos:end])

    def _parse_dictionary(self, data: bytes) -> PdfDictionary:
        text = data.decode("latin-1")
        tokenizer = _Tokenizer(text, self._limits)
        return tokenizer._read_dictionary()

    def _parse_object_at(self, offset: int) -> Any:
        # Find the "obj" keyword after the object number and generation
        obj_header_match = _OBJECT_HEADER_RE.match(self._data, offset)
        if not obj_header_match:
            raise PdfParseException(f"Object header not found at offset {offset}")
        content_start = obj_header_match.end()
        # Find the position of "endobj". A writer that left it out -- after the
        # last object, say -- is read to the end of the data; the tokenizer
        # stops at the end of the one object either way.
        end_match = _ENDOBJ_RE.search(self._data, content_start)
        content_end = end_match.start() if end_match else len(self._data)
        self._budget.check(
            content_end - content_start,
            "max_object_bytes",
            "indirect object bytes",
        )
        raw_content = self._data[content_start:content_end]
        # Decode for tokenizing - use latin-1 to keep raw bytes intact
        text = raw_content.decode("latin-1")
        tokenizer = _Tokenizer(text, self._limits)
        obj = tokenizer.read()
        # If the object is a dictionary followed by a stream, handle it
        tokenizer._consume_whitespace()
        if isinstance(obj, PdfDictionary) and tokenizer.s.startswith(
            "stream", tokenizer.pos
        ):
            # Consume 'stream' and following EOL
            tokenizer._consume(len("stream"))
            # According to spec, a newline follows the keyword
            if tokenizer._peek() in "\r\n":
                # Consume possible CRLF sequence
                if (
                    tokenizer._peek() == "\r"
                    and tokenizer.s[tokenizer.pos + 1 : tokenizer.pos + 2] == "\n"
                ):
                    tokenizer._consume(2)
                else:
                    tokenizer._consume()
            # Length entry gives byte count
            length = self._stream_length(obj.mapping.get(PdfName("Length")), offset)
            # Extract stream bytes from original data (preserve raw bytes)
            stream_start = content_start + tokenizer.pos
            stream_bytes = _extract_stream_bytes(self._data, stream_start, length)
            self._budget.check(
                len(stream_bytes), "max_object_bytes", "stream bytes"
            )
            # Construct PdfStream object. The bytes are as they sit in the
            # file, so they are still ciphertext when the document is
            # encrypted; the object decryptor marks them once it has run.
            stream_obj = PdfStream(content=bytes(stream_bytes), mapping=obj.mapping)
            stream_obj.content_decrypted = False
            return stream_obj
        return obj

    def _stream_length(self, length_obj: Any, offset: int) -> int | None:
        """``/Length`` as a number, following an indirect reference to one.

        pdfTeX, matplotlib and many others write ``/Length 12 0 R``. Unresolved,
        such a stream was measured by its ``endstream`` keyword instead, which is
        right almost always but not where the data itself ends in an end-of-line
        byte the writer did not follow with one of its own. ``None`` -- read to
        the keyword -- when the number cannot be had, including a length that
        refers back to the stream being read.
        """
        if isinstance(length_obj, PdfNumber):
            return int(length_obj.value)
        if not isinstance(length_obj, PdfIndirectReference) or not self._objects:
            return None
        resolving = self._resolving_lengths
        if offset in resolving:
            return None
        resolving.add(offset)
        try:
            target = self.get_object(length_obj)
        except PdfResourceLimitException:
            raise
        except (PdfParseException, KeyError, ValueError, IndexError):
            target = None
        finally:
            resolving.discard(offset)
        return int(target.value) if isinstance(target, PdfNumber) else None

    # ---------------------------------------------------------------------
    # End of class
    # ---------------------------------------------------------------------


def _png_predictor(decode_parms: Any) -> bool:
    """Whether *decode_parms* selects a PNG predictor (``/Predictor`` >= 10)."""
    if not isinstance(decode_parms, dict):
        return False
    predictor = decode_parms.get("Predictor", 1)
    return isinstance(predictor, (int, float)) and int(predictor) >= 10


class LazyPdfObjectStore(MutableMapping[int, Any]):
    """Object-number → COS object map that parses from a :class:`PdfCosParser` on demand."""

    def __init__(
        self,
        parser: PdfCosParser,
        xref_offsets: dict[int, int],
        compressed: dict[int, tuple[int, int]],
    ) -> None:
        self._parser = parser
        self._xref_offsets = dict(xref_offsets)
        self._compressed = dict(compressed)
        self._cache: dict[int, Any] = {}
        # Decrypts a freshly materialized object -- its strings and, for a
        # stream, its content bytes -- installed once the document password has
        # been verified. Objects that come out of an object stream are skipped:
        # the stream they lived in was decrypted as a whole, so what they hold
        # is already plain (ISO 32000-1 7.5.7).
        self._object_decryptor: Callable[[int, int, Any], None] | None = None
        self._decrypted: set[int] = set()

    def attach_object_decryptor(
        self,
        decryptor: Callable[[int, int, Any], None],
        *,
        skip: Iterable[int] = (),
    ) -> None:
        """Install *decryptor* and apply it to already-materialized objects.

        *decryptor* receives ``(object_number, generation, object)`` and
        decrypts that object in place. Objects in *skip* -- the ``/Encrypt``
        dictionary, which is never encrypted -- are left alone.

        Running here rather than at first *use* is what makes an object stream
        readable: its bytes have to be plain before they can be inflated and
        split into the objects inside, and that happens the moment the stream
        object itself is materialized.
        """
        self._object_decryptor = decryptor
        self._decrypted.update(int(n) for n in skip)
        for obj_num in list(self._cache):
            if obj_num in self._compressed:
                continue
            self._decrypt_object(int(obj_num), self._cache[obj_num])

    def _decrypt_object(self, obj_num: int, obj: Any) -> None:
        """Run the installed decryptor over *obj* exactly once."""
        if self._object_decryptor is None or obj_num in self._decrypted:
            return
        self._decrypted.add(obj_num)
        gen = 0
        offset = self._xref_offsets.get(obj_num)
        if offset is not None:
            # Skip leading whitespace and comments to find the actual object header.
            # Some PDF writers include whitespace or comments before the header.
            pos = _skip_pdf_whitespace_and_comments(self._parser._data, offset, len(self._parser._data))
            header = _OBJECT_HEADER_RE.match(self._parser._data, pos)
            # Only use the header if it matches the expected object number
            if header is not None and int(header.group(1)) == obj_num:
                gen = int(header.group(2))
        self._object_decryptor(obj_num, gen, obj)

    @property
    def materialized_count(self) -> int:
        """How many objects have been parsed into memory so far."""
        return len(self._cache)

    def _all_ids(self) -> set[int]:
        return set(self._cache) | set(self._xref_offsets) | set(self._compressed)

    def __bool__(self) -> bool:
        return len(self) > 0

    def __getitem__(self, obj_num: int) -> Any:
        if obj_num in self._cache:
            return self._cache[obj_num]
        if obj_num in self._compressed:
            return self._load_compressed(int(obj_num))
        if obj_num in self._xref_offsets:
            return self._load_uncompressed(int(obj_num))
        raise KeyError(obj_num)

    def _load_uncompressed(self, obj_num: int) -> Any:
        off = self._xref_offsets[obj_num]
        # Skip leading whitespace and comments to find the actual object header.
        # Some PDF writers include whitespace or comment lines before the header in the xref offset.
        pos = _skip_pdf_whitespace_and_comments(self._parser._data, off, len(self._parser._data))
        header = _OBJECT_HEADER_RE.match(self._parser._data, pos)
        generation = self._parser._generations.get(obj_num, 0)
        if header is None or (int(header[1]), int(header[2])) != (obj_num, generation):
            raise PdfParseException(
                f"Object {obj_num} generation {generation} disagrees with its header at byte offset {off}"
            )
        try:
            obj = self._parser._parse_object_at(pos)
        except PdfParseException:
            raise
        except (ValueError, IndexError) as e:
            # Tokenizer numeric / bounds failures must not become a bare KeyError
            # Callers need the real defect and object location.
            raise PdfParseException(
                f"Failed to parse PDF object {obj_num} at byte offset {off}"
            ) from e
        self._cache[obj_num] = obj
        self._decrypt_object(obj_num, obj)
        return obj

    def _load_compressed(self, obj_num: int) -> Any:
        stm_num, _ = self._compressed[obj_num]
        if stm_num not in self._cache:
            if stm_num not in self._xref_offsets:
                raise KeyError(obj_num)
            self._load_uncompressed(stm_num)
        stm = self._cache[stm_num]
        if not isinstance(stm, PdfStream):
            raise KeyError(obj_num)
        extracted = self._parser._parse_object_stream(stm)
        for k, v in extracted.items():
            number = int(k)
            # Only the members this stream is still the current home of. An
            # incremental update may re-issue one as a plain object, or move it
            # into another stream; the newest revision to mention an object
            # owns it, and caching the stale copy from in here would outrank
            # that for the life of the document.
            if self._compressed.get(number, (None, None))[0] != stm_num:
                continue
            self._cache[number] = v
            # Already covered by the object stream's own decryption.
            self._decrypted.add(number)
        if obj_num not in self._cache:
            raise KeyError(obj_num)
        return self._cache[obj_num]

    def __setitem__(self, obj_num: int, value: Any) -> None:
        self._cache[int(obj_num)] = value

    def __delitem__(self, obj_num: int) -> None:
        k = int(obj_num)
        self._cache.pop(k, None)
        self._xref_offsets.pop(k, None)
        self._compressed.pop(k, None)

    def __iter__(self) -> Iterator[int]:
        return iter(sorted(self._all_ids()))

    def __len__(self) -> int:
        return len(self._all_ids())

    def __contains__(self, obj_num: object) -> bool:
        if not isinstance(obj_num, int):
            return False
        return obj_num in self._all_ids()


# PDF COS Parser
