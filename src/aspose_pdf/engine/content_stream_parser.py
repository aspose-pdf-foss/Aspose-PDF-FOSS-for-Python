"""Content Stream Parser Module.

Implements a minimal PDF content-stream parser capable of extracting text
from a page's content stream.  The implementation follows the subset of the
PDF text operators required by the SDK.
"""

from __future__ import annotations

import codecs
import math
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from aspose_pdf.exceptions import (
    CONTENT_PARSER_RECOVERABLE,
    PdfResourceLimitException,
)
from aspose_pdf.load_limits import PdfLoadLimits, _coerce_limits, _LoadBudget

from .cos import decode_pdf_name
from .pdf_matrix import (
    identity_affine_decimal,
    multiply_pdf_affine,
    pdf_scalar_to_decimal,
)
from .predefined_cmaps import (
    PredefinedCMap,
    PredefinedCMapEncoding,
    character_collection,
    resolve_predefined_cmap,
    resolve_predefined_cmap_encoding,
    supported_cmap_names,
)
from .text_selection import validate_skip_artifacts


@dataclass
class _MarkedText:
    """Logical replacement text and visible content within one marked scope."""

    actual_text: str | None = None
    visible_text: bool = False
    skipped_artifact: bool = False


#: How far a `Do` chain of form XObjects is followed. A form may draw another,
#: and a malformed one may draw itself.
_MAX_FORM_DEPTH = 8


def _resolve_resource_budget(
    limits: PdfLoadLimits | None,
    budget: _LoadBudget | None,
) -> _LoadBudget:
    """Return a validated budget for a font-resource parsing operation."""
    if budget is None:
        return _LoadBudget(_coerce_limits(limits))
    if not isinstance(budget, _LoadBudget):
        raise TypeError("budget must be a _LoadBudget instance or None")
    if limits is not None and limits != budget.limits:
        raise ValueError("limits must match budget.limits")
    return budget


class _CMapString:
    """A ``(string)`` in a CMap: it is data, never an operator or a name."""


_CMAP_STRING = _CMapString()
_CMAP_WHITESPACE = frozenset(" \t\r\n\f\x00")
_CMAP_DELIMITERS = frozenset("()<>[]{}/%")


def _cmap_tokens(text: str, budget: _LoadBudget, context: str) -> Iterator[Any]:
    """The tokens of a CMap (Adobe Technical Note 5014; ISO 32000-1 9.7.5).

    ``<hex>`` arrives as :class:`bytes` (whitespace inside ignored, an odd
    final digit taken as followed by 0, as 7.3.4.3 says), an integer as
    :class:`int`, a name as ``"/Name"``, and an operator or any other word --
    ``beginbfchar``, ``def``, ``[`` -- as itself. Comments are dropped and a
    string is one opaque token.

    CMaps are PostScript, so line breaks mean nothing: the readers used to go
    line by line and matched an operator only at the end of a line, and a CMap
    written on one line, or with entries on its ``begin``/``end`` lines, gave
    no mappings at all.
    """
    n = len(text)
    pos = 0
    count = 0
    while pos < n:
        ch = text[pos]
        if ch in _CMAP_WHITESPACE:
            pos += 1
            continue
        if ch == "%":
            while pos < n and text[pos] not in "\r\n":
                pos += 1
            continue
        count += 1
        budget.check(count, "max_container_items", f"{context} tokens")
        if ch == "(":
            depth = 0
            while pos < n:
                c = text[pos]
                if c == "\\":
                    pos += 2
                    continue
                if c == "(":
                    depth += 1
                elif c == ")":
                    depth -= 1
                    if depth == 0:
                        pos += 1
                        break
                pos += 1
            yield _CMAP_STRING
            continue
        if ch == "<":
            if text.startswith("<<", pos):
                pos += 2
                yield "<<"
                continue
            end = text.find(">", pos + 1)
            if end < 0:
                end = n
            digits = "".join(text[pos + 1 : end].split())
            pos = end + 1
            if len(digits) % 2:
                digits += "0"
            try:
                yield bytes.fromhex(digits)
            except ValueError:
                yield _CMAP_STRING
            continue
        if ch == ">":
            pos += 2 if text.startswith(">>", pos) else 1
            yield ">>"
            continue
        if ch in "[]{}":
            pos += 1
            yield ch
            continue
        start = pos
        pos += 1
        while pos < n and text[pos] not in _CMAP_WHITESPACE and text[pos] not in _CMAP_DELIMITERS:
            pos += 1
        word = text[start:pos]
        if word.isdigit() or (word[:1] in "+-" and word[1:].isdigit()):
            yield int(word)
        else:
            yield word


def _cmap_blocks(
    text: str, kinds: frozenset[str], budget: _LoadBudget, context: str
) -> Iterator[tuple[str, list[Any]]]:
    """Each ``begin<kind> ... end<kind>`` block of *kinds* with its operands.

    A ``[ ... ]`` among the operands arrives as one list. A block that never
    reaches its ``end`` gives nothing, as pdfium and pdfminer read it.
    """
    kind: str | None = None
    operands: list[Any] = []
    array: list[Any] | None = None
    for token in _cmap_tokens(text, budget, context):
        if isinstance(token, str) and token[:1] != "/":
            if token.startswith("begin"):
                kind = token[5:] if token[5:] in kinds else None
                operands, array = [], None
                continue
            if kind is not None and token == "end" + kind:
                yield kind, operands
                kind = None
                continue
        if kind is None:
            continue
        if token == "[":
            array = []
        elif token == "]":
            if array is not None:
                operands.append(array)
            array = None
        elif array is not None:
            array.append(token)
        else:
            operands.append(token)


def _check_cmap_input(
    cmap_bytes: bytes,
    budget: _LoadBudget,
    context: str,
) -> None:
    budget.check(
        len(cmap_bytes),
        "max_decoded_stream_bytes",
        f"{context} bytes",
    )


def _put_bounded(
    target: dict[Any, Any],
    key: Any,
    value: Any,
    budget: _LoadBudget,
    context: str,
) -> None:
    if key not in target:
        budget.check(
            len(target) + 1,
            "max_container_items",
            context,
        )
    target[key] = value


def _add_bounded(
    target: set[int],
    value: int,
    budget: _LoadBudget,
    context: str,
) -> None:
    if value not in target:
        budget.check(
            len(target) + 1,
            "max_container_items",
            context,
        )
    target.add(value)


def load_cid_widths(
    w_obj: Any,
    *,
    limits: PdfLoadLimits | None = None,
    budget: _LoadBudget | None = None,
) -> dict[int, int]:
    """Parse a CIDFont /W array (plain Python lists) into code -> width."""
    active_budget = _resolve_resource_budget(limits, budget)
    out: dict[int, int] = {}
    if not isinstance(w_obj, list):
        return out
    active_budget.check(1, "max_nesting_depth", "CID width array nesting")
    active_budget.check(
        len(w_obj),
        "max_container_items",
        "CID width array items",
    )
    i = 0
    n = len(w_obj)
    while i < n:
        first = w_obj[i]
        if i + 1 >= n:
            break
        second = w_obj[i + 1]
        if isinstance(second, list):
            active_budget.check(2, "max_nesting_depth", "CID width array nesting")
            active_budget.check(
                len(second),
                "max_container_items",
                "CID width subarray items",
            )
            if isinstance(first, (int, float)):
                code0 = int(first)
                for j, w in enumerate(second):
                    if isinstance(w, (int, float)):
                        _put_bounded(
                            out,
                            code0 + j,
                            int(w),
                            active_budget,
                            "CID width mappings",
                        )
            i += 2
        elif i + 2 < n:
            third = w_obj[i + 2]
            if (
                isinstance(first, (int, float))
                and isinstance(second, (int, float))
                and isinstance(third, (int, float))
            ):
                c1, c2, w = int(first), int(second), int(third)
                if c2 >= c1:
                    active_budget.check(
                        c2 - c1 + 1,
                        "max_container_items",
                        "CID width range entries",
                    )
                    for code in range(c1, c2 + 1):
                        _put_bounded(
                            out,
                            code,
                            w,
                            active_budget,
                            "CID width mappings",
                        )
            i += 3
        else:
            i += 1
    return out


def load_cid_vertical_metrics(
    w2_obj: Any,
    *,
    limits: PdfLoadLimits | None = None,
    budget: _LoadBudget | None = None,
) -> dict[int, tuple[float, float, float]]:
    """Parse a CIDFont /W2 array into CID -> ``(w1y, v1x, v1y)``."""
    active_budget = _resolve_resource_budget(limits, budget)
    out: dict[int, tuple[float, float, float]] = {}
    if not isinstance(w2_obj, list):
        return out
    active_budget.check(1, "max_nesting_depth", "CID vertical width nesting")
    active_budget.check(
        len(w2_obj),
        "max_container_items",
        "CID vertical width array items",
    )

    def finite_number(value: Any) -> float | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        try:
            result = float(value)
        except (OverflowError, ValueError):
            return None
        if not math.isfinite(result) or abs(result) > 1_000_000_000:
            return None
        return result

    i = 0
    while i < len(w2_obj):
        first_value = finite_number(w2_obj[i])
        if (
            first_value is None
            or first_value != int(first_value)
            or not 0 <= first_value <= 0xFFFF
        ):
            i += 1
            continue
        first = int(first_value)
        if i + 1 >= len(w2_obj):
            break
        second = w2_obj[i + 1]
        if isinstance(second, list):
            active_budget.check(2, "max_nesting_depth", "CID vertical width nesting")
            active_budget.check(
                len(second),
                "max_container_items",
                "CID vertical width subarray items",
            )
            triples = len(second) // 3
            active_budget.check(
                triples,
                "max_container_items",
                "CID vertical width mappings",
            )
            for offset in range(triples):
                values = tuple(
                    finite_number(second[offset * 3 + component])
                    for component in range(3)
                )
                if all(value is not None for value in values):
                    _put_bounded(
                        out,
                        first + offset,
                        values,
                        active_budget,
                        "CID vertical width mappings",
                    )
            i += 2
            continue
        if i + 4 >= len(w2_obj):
            break
        last_value = finite_number(second)
        metrics = tuple(finite_number(w2_obj[i + j]) for j in range(2, 5))
        if (
            last_value is not None
            and last_value == int(last_value)
            and 0 <= last_value <= 0xFFFF
            and int(last_value) >= first
            and all(value is not None for value in metrics)
        ):
            last = int(last_value)
            active_budget.check(
                last - first + 1,
                "max_container_items",
                "CID vertical width range entries",
            )
            for cid in range(first, last + 1):
                _put_bounded(
                    out,
                    cid,
                    metrics,
                    active_budget,
                    "CID vertical width mappings",
                )
        i += 5
    return out


def _utf16_destination(destination: bytes, offset: int = 0) -> str | None:
    """A ToUnicode destination string, its last code unit moved on by *offset*.

    9.10.3: across a ``bfrange`` the destination's last byte -- in practice its
    last UTF-16 unit -- counts up, so ``<00660066>`` gives "ff", "fg", "fh" and
    a surrogate pair ``<D835DC00>`` gives U+1D400 onwards. Read as one integer,
    both overflowed ``chr`` and the whole range was dropped.
    """
    if not destination or len(destination) % 2:
        return None
    last = int.from_bytes(destination[-2:], "big") + offset
    if last > 0xFFFF:
        return None
    try:
        return (destination[:-2] + last.to_bytes(2, "big")).decode("utf-16-be")
    except UnicodeError:
        return None


def parse_to_unicode_cmap(
    cmap_bytes: bytes,
    *,
    limits: PdfLoadLimits | None = None,
    budget: _LoadBudget | None = None,
) -> dict[bytes, str]:
    """Parse a ToUnicode CMap stream into a code-bytes -> unicode-text map."""
    active_budget = _resolve_resource_budget(limits, budget)
    _check_cmap_input(cmap_bytes, active_budget, "ToUnicode CMap")
    mapping: dict[bytes, str] = {}
    text = cmap_bytes.decode("latin-1")
    context = "ToUnicode CMap mappings"
    for kind, operands in _cmap_blocks(
        text, frozenset({"bfchar", "bfrange"}), active_budget, "ToUnicode CMap"
    ):
        if kind == "bfchar":
            for src, dst in zip(operands[0::2], operands[1::2]):
                if not isinstance(src, bytes) or not isinstance(dst, bytes):
                    continue
                value = _utf16_destination(dst)
                if value is not None:
                    _put_bounded(mapping, src, value, active_budget, context)
            continue
        for low, high, dst in zip(operands[0::3], operands[1::3], operands[2::3]):
            if not isinstance(low, bytes) or not isinstance(high, bytes):
                continue
            if not low:
                continue
            # Codes take the low bound's length; pdfium and MuPDF do not
            # insist that the high bound match it.
            start = int.from_bytes(low, "big")
            end = int.from_bytes(high, "big")
            if end < start:
                continue
            active_budget.check(
                end - start + 1, "max_container_items", "ToUnicode bfrange entries"
            )
            for offset, code in enumerate(range(start, end + 1)):
                if isinstance(dst, list):
                    # One destination per code, each used as it stands.
                    if offset >= len(dst):
                        break
                    item = dst[offset]
                    value = _utf16_destination(item) if isinstance(item, bytes) else None
                elif isinstance(dst, bytes):
                    value = _utf16_destination(dst, offset)
                else:
                    break
                if value is not None:
                    _put_bounded(
                        mapping, code.to_bytes(len(low), "big"), value, active_budget, context
                    )
    return mapping


def parse_encoding_cmap(
    cmap_bytes: bytes,
    *,
    limits: PdfLoadLimits | None = None,
    budget: _LoadBudget | None = None,
) -> tuple[dict[bytes, int], list[int]]:
    """Parse a CID Encoding CMap into ``(code-bytes -> CID, sorted code lengths)``.

    Reads ``codespacerange`` (for the code lengths), ``cidrange`` and
    ``cidchar``; the CID destinations are decimal integers. Predefined imports
    (``usecmap``) are ignored here. Named predefined CMaps are handled by the
    separate bundled resolver rather than by this embedded-stream parser.
    """
    active_budget = _resolve_resource_budget(limits, budget)
    _check_cmap_input(cmap_bytes, active_budget, "CID Encoding CMap")
    code_to_cid: dict[bytes, int] = {}
    lengths: set[int] = set()
    text = cmap_bytes.decode("latin-1")
    for kind, operands in _cmap_blocks(
        text,
        frozenset({"codespacerange", "cidrange", "cidchar"}),
        active_budget,
        "CID Encoding CMap",
    ):
        if kind == "codespacerange":
            for bound in operands:
                if isinstance(bound, bytes) and bound:
                    _add_bounded(
                        lengths, len(bound), active_budget, "CID Encoding CMap code lengths"
                    )
        elif kind == "cidrange":
            for low, high, cid in zip(operands[0::3], operands[1::3], operands[2::3]):
                if not (isinstance(low, bytes) and isinstance(high, bytes)):
                    continue
                if not isinstance(cid, int) or not low or len(low) != len(high):
                    continue
                a, b = int.from_bytes(low, "big"), int.from_bytes(high, "big")
                if b < a:
                    continue
                active_budget.check(
                    b - a + 1, "max_container_items", "CID Encoding CMap range entries"
                )
                _add_bounded(
                    lengths, len(low), active_budget, "CID Encoding CMap code lengths"
                )
                for offset, code in enumerate(range(a, b + 1)):
                    _put_bounded(
                        code_to_cid,
                        code.to_bytes(len(low), "big"),
                        cid + offset,
                        active_budget,
                        "CID Encoding CMap mappings",
                    )
        else:
            for code, cid in zip(operands[0::2], operands[1::2]):
                if not isinstance(code, bytes) or not code or not isinstance(cid, int):
                    continue
                _put_bounded(
                    code_to_cid, code, cid, active_budget, "CID Encoding CMap mappings"
                )
                _add_bounded(
                    lengths, len(code), active_budget, "CID Encoding CMap code lengths"
                )
    return code_to_cid, sorted(lengths)


def parse_encoding_cmap_wmode(
    cmap_bytes: bytes,
    *,
    limits: PdfLoadLimits | None = None,
    budget: _LoadBudget | None = None,
) -> int:
    """Return an embedded Encoding CMap's bounded ``WMode`` value."""
    active_budget = _resolve_resource_budget(limits, budget)
    _check_cmap_input(cmap_bytes, active_budget, "CID Encoding CMap")
    window: deque[Any] = deque(maxlen=3)
    for token in _cmap_tokens(
        cmap_bytes.decode("latin-1"), active_budget, "CID Encoding CMap"
    ):
        window.append(token)
        if len(window) == 3 and window[0] == "/WMode" and window[2] == "def":
            return window[1] if window[1] in (0, 1) else 0
    return 0


def parse_encoding_cmap_codespaces(
    cmap_bytes: bytes,
    *,
    limits: PdfLoadLimits | None = None,
    budget: _LoadBudget | None = None,
) -> tuple[tuple[bytes, bytes], ...]:
    """Return validated codespace ranges from an embedded Encoding CMap."""
    active_budget = _resolve_resource_budget(limits, budget)
    _check_cmap_input(cmap_bytes, active_budget, "CID Encoding CMap")
    ranges: list[tuple[bytes, bytes]] = []
    for _kind, operands in _cmap_blocks(
        cmap_bytes.decode("latin-1"),
        frozenset({"codespacerange"}),
        active_budget,
        "CID Encoding CMap",
    ):
        for low, high in zip(operands[0::2], operands[1::2]):
            if not (isinstance(low, bytes) and isinstance(high, bytes)):
                continue
            if not low or len(low) != len(high) or low > high:
                continue
            active_budget.check(
                len(ranges) + 1, "max_container_items", "CID Encoding CMap codespaces"
            )
            ranges.append((low, high))
    return tuple(ranges)


class ContentStreamParser:
    """Parse a PDF content stream and extract plain text.

    Parameters
    ----------
    content_stream: bytes
        Raw bytes of the page content stream.
    resources: dict
        Dictionary containing PDF resources (fonts, XObjects, …).
    limits: PdfLoadLimits, optional
        Resource limits applied while tokenizing the content stream.
    budget: _LoadBudget, optional
        Per-document budget shared with the PDF loader and lazy operations.
    """

    def __init__(
        self,
        content_stream: bytes,
        resources: dict[str, Any],
        *,
        limits: PdfLoadLimits | None = None,
        budget: _LoadBudget | None = None,
        hidden_oc_names: frozenset[str] | None = None,
        skip_artifacts: bool = False,
    ):
        self._skip_artifacts = validate_skip_artifacts(skip_artifacts)
        self._recover_text = False
        if budget is None:
            self._limits = _coerce_limits(limits)
            self._budget = _LoadBudget(self._limits)
        else:
            if not isinstance(budget, _LoadBudget):
                raise TypeError("budget must be a _LoadBudget instance or None")
            if limits is not None and limits != budget.limits:
                raise ValueError("limits must match budget.limits")
            self._limits = budget.limits
            self._budget = budget
        self._budget.check(
            len(content_stream),
            "max_content_stream_bytes",
            "PDF content stream bytes",
        )
        self._token_count = 0
        self._data = content_stream
        # We process text as latin1 strings to preserve byte values 1:1 while allowing string ops
        self._text = content_stream.decode("latin1")
        self._len = len(self._text)
        self._pos = 0

        self._resources = resources
        self._in_text = False
        self._current_font: dict[str, Any] | None = None
        self._font_encoding_map: dict[int, str] | None = None
        self._to_unicode_map: dict[bytes, str] | None = None
        self._predefined_cmap: PredefinedCMap | None = None
        self._predefined_encoding: PredefinedCMapEncoding | None = None
        self._embedded_encoding_map: dict[bytes, int] | None = None
        self._embedded_encoding_lengths: tuple[int, ...] = ()
        self._embedded_encoding_codespaces: tuple[tuple[bytes, bytes], ...] = ()
        self._opaque_composite = False
        self._buffer: list[str] = []
        self._marked_content: list[_MarkedText] = []
        self._artifact_depth = 0
        self._skipped_artifacts = False
        # Names in /Resources /Properties whose optional content group the
        # document's default configuration turns off: text inside
        # ``/OC /name BDC ... EMC`` for one of them is not extracted, because a
        # viewer does not show it.
        self._hidden_oc_names = frozenset(hidden_oc_names or ())
        self._oc_hidden_depth = 0
        self._font_size: float = 12.0
        self._last_glyph_width: int = (
            500  # thousandths of text space unit (em fraction)
        )
        self._rendering_mode: int = 0  # PDF text rendering mode (0=visible, 3=invisible)
        self._widths_by_code: dict[int, int] | None = None
        self._width_fn: Any = None
        self._default_glyph_width: int = 1000
        self._is_cid_identity: bool = False
        # Text-object position, and the leading a `T*` moves by. The leading is
        # graphics state (9.3.1) and survives BT; the position does not.
        self._text_x: float = 0.0
        self._text_y: float = 0.0
        self._leading: float = 0.0
        self._pending_move: bool = False
        #: Set when the text that follows must start a new line whatever its
        #: baseline says -- after a form XObject, whose text was positioned by
        #: a matrix of its own.
        self._force_break: bool = False
        #: Where the last string was shown. ``_text_x`` is the start of the
        #: current *line*, which is all the positioning operators set: the pen is
        #: not advanced by the width of what is drawn, because the question a
        #: separator answers only needs to know whether a move went forward.
        self._last_shown_x: float | None = None
        self._gs_stack: list[dict[str, str | None]] = []
        #: How many form XObjects deep this parser is, so a form that draws
        #: itself cannot recurse forever.
        self._form_depth = 0

        self.WHITESPACE = " \t\n\r\x0c"
        self.DELIMITERS = "()<>[]{}/%"

        # Operand counts for operators that often appear between BT and ET; without these,
        # unknown ops are mistaken for operands and corrupt Tj/TJ stack binding.
        self._FIXED_OP_ARITY: dict[str, int] = {
            "BT": 0,
            "ET": 0,
            "Tf": 2,
            "Td": 2,
            "TD": 2,
            "Tm": 6,
            "T*": 0,
            "Tj": 1,
            "TJ": 1,
            # ISO 32000-1 table 109: `string '` takes one operand, where
            # `aw ac string "` takes three. Asking for three left the
            # operator short and it was skipped, so every `'` in a file
            # dropped the line of text it drew.
            "'": 1,
            '"': 3,
            "Tc": 1,
            "Tw": 1,
            "Tz": 1,
            "TL": 1,
            "Tr": 1,
            "Ts": 1,
            "d0": 2,
            "d1": 2,
            "q": 0,
            "Q": 0,
            "cm": 6,
            "w": 1,
            "J": 1,
            "j": 1,
            "M": 1,
            "d": 2,
            "ri": 1,
            "i": 1,
            "gs": 1,
            "m": 2,
            "l": 2,
            "c": 6,
            "v": 4,
            "y": 4,
            "re": 4,
            "S": 0,
            "s": 0,
            "f": 0,
            "F": 0,
            "f*": 0,
            "B": 0,
            "B*": 0,
            "b": 0,
            "b*": 0,
            "n": 0,
            "W": 0,
            "W*": 0,
            "rg": 3,
            "RG": 3,
            "g": 1,
            "G": 1,
            "k": 4,
            "K": 4,
            "CS": 1,
            "cs": 1,
            "sh": 1,
            "Do": 1,
            "BX": 0,
            "EX": 0,
            # An inline image reaches the operator loop as `BI`, the image
            # itself, then `EI` -- the tokenizer having read its dictionary and
            # samples as one operand. Declaring the arity keeps the operand
            # stack from carrying every image on a page to the end of it.
            "BI": 0,
            "EI": 1,
            "BMC": 1,
            "BDC": 2,
            "EMC": 0,
            "MP": 1,
            "DP": 2,
        }
        self._VARIABLE_COLOR_OPS = frozenset({"sc", "scn", "SC", "SCN"})

    # ---------------------------------------------------------------------
    # Public API
    # ---------------------------------------------------------------------
    def extract_text(self) -> str:
        """Extract and return the textual content of the stream.

        Afterwards :attr:`showed_text` says whether the stream asked for any
        text to be drawn at all. The empty string means two different things --
        a page that draws no text, and a stream this parser could not follow --
        and the caller has to tell them apart before reaching for a fallback
        that reads raw bytes.
        """
        self._buffer = []
        self.showed_text = False
        self._in_text = False
        self._last_shown_y: float | None = None
        self._last_shown_x: float | None = None
        self._force_break = False
        self._marked_content = []
        self._oc_hidden_depth = 0
        self._artifact_depth = 0
        self._skipped_artifacts = False
        self._gs_stack = [{"nonstroking_cs": None, "stroking_cs": None}]
        stack: list[Any] = []

        for token in self._tokenize():
            if isinstance(token, str) and token in self._VARIABLE_COLOR_OPS:
                need = self._color_components_arity(token in ("SC", "SCN"))
                if need > len(stack):
                    continue
                if need:
                    del stack[-need:]
                continue

            if isinstance(token, str) and token in self._FIXED_OP_ARITY:
                needed = self._FIXED_OP_ARITY[token]
                if token == "BDC":
                    operands = self._marked_operands(stack)
                    if operands is None:
                        continue
                else:
                    if needed > len(stack):
                        continue
                    operands = stack[-needed:] if needed else []
                    if needed:
                        del stack[-needed:]

                if token == "q":
                    self._check_container_items(
                        len(self._gs_stack) + 1,
                        "PDF graphics state stack items",
                    )
                    self._gs_stack.append(dict(self._gs_stack[-1]))
                elif token == "Q":
                    if len(self._gs_stack) > 1:
                        self._gs_stack.pop()
                elif token == "cs" and operands:
                    self._set_colorspace_name(operands[0], nonstroking=True)
                elif token == "CS" and operands:
                    self._set_colorspace_name(operands[0], nonstroking=False)
                elif token == "Do" and operands:
                    self._show_form_xobject(operands[-1])
                elif token in {"BMC", "BDC", "EMC"}:
                    self._handle_marked_content(token, operands)
                elif token in {
                    "BT",
                    "ET",
                    "Tf",
                    "Td",
                    "TD",
                    "Tm",
                    "T*",
                    "Tj",
                    "TJ",
                    "'",
                    '"',
                    "Tc",
                    "Tw",
                    "Tz",
                    "TL",
                    "Tr",
                    "Ts",
                    "d0",
                    "d1",
                }:
                    self._handle_operator(token, operands)
                continue

            self._check_container_items(
                len(stack) + 1,
                "PDF content operand stack items",
            )
            stack.append(token)

        return "".join(self._buffer)

    @staticmethod
    def _decode_actual_text(value: Any) -> str | None:
        if isinstance(value, str):
            return value
        if not isinstance(value, (bytes, bytearray)):
            return None
        raw = bytes(value)
        if raw.startswith(b"\xfe\xff"):
            return raw[2:].decode("utf-16-be", errors="replace")
        if raw.startswith(b"\xff\xfe"):
            return raw[2:].decode("utf-16-le", errors="replace")
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("latin-1", errors="replace")

    def _marked_operands(self, stack: list[Any]) -> list[Any] | None:
        """Consume BDC operands, including flattened inline property lists.

        The tokenizer retains dictionary delimiters as tokens. Find their
        matching opener so the marked-content tag is not mistaken for a value
        inside the property list. Inline ActualText keeps its existing behavior;
        named property lists continue to supply logical replacement text.
        """
        if stack and stack[-1] == ">>":
            depth = 0
            for index in range(len(stack) - 1, -1, -1):
                if stack[index] == ">>":
                    depth += 1
                    self._check_nesting(depth, "PDF marked-content property depth")
                elif stack[index] == "<<":
                    depth -= 1
                    if depth == 0:
                        if index == 0:
                            return None
                        operands = [stack[index - 1], None]
                        del stack[index - 1 :]
                        return operands
        # The authoring API also writes bare /Artifact BDC sequences.
        if (
            len(stack) == 1
            and isinstance(stack[0], str)
            and decode_pdf_name(stack[0]).lstrip("/") == "Artifact"
        ):
            return [stack.pop()]
        if len(stack) < 2:
            return None
        operands = stack[-2:]
        del stack[-2:]
        return operands

    def _note_visible_text(self) -> None:
        if self._marked_content and not (self._oc_hidden_depth or self._artifact_depth):
            self._marked_content[-1].visible_text = True

    def _note_skipped_artifact(self) -> None:
        self._skipped_artifacts = True
        if self._marked_content:
            self._marked_content[-1].skipped_artifact = True

    def _handle_marked_content(self, op: str, operands: list[Any]) -> None:
        if op == "EMC":
            suppressed = bool(self._oc_hidden_depth or self._artifact_depth)
            if self._oc_hidden_depth:
                self._oc_hidden_depth -= 1
            if self._artifact_depth:
                self._artifact_depth -= 1
            if not self._marked_content:
                return
            frame = self._marked_content.pop()
            if self._marked_content:
                self._marked_content[-1].visible_text |= frame.visible_text
                self._marked_content[-1].skipped_artifact |= frame.skipped_artifact
            if (
                frame.actual_text is not None
                and not suppressed
                and not self._inside_actual_text()
                and (not frame.skipped_artifact or frame.visible_text)
            ):
                self._buffer.append(frame.actual_text)
            return
        self._check_nesting(len(self._marked_content) + 1, "PDF marked-content depth")
        self._check_container_items(
            len(self._marked_content) + 1, "PDF marked-content stack items"
        )
        tag = operands[0] if operands else None
        if self._artifact_depth:
            self._artifact_depth += 1
        elif (
            self._skip_artifacts
            and isinstance(tag, str)
            and decode_pdf_name(tag).lstrip("/") == "Artifact"
        ):
            self._artifact_depth = 1
        if self._artifact_depth:
            self._note_skipped_artifact()
        if self._oc_hidden_depth:
            self._oc_hidden_depth += 1
        elif op == "BDC" and self._hidden_oc_names and len(operands) >= 2:
            tag = operands[0]
            name = operands[-1]
            if (
                isinstance(tag, str)
                and tag.lstrip("/") == "OC"
                and isinstance(name, str)
                and name.lstrip("/") in self._hidden_oc_names
            ):
                self._oc_hidden_depth = 1

        actual_text = None
        if op == "BDC" and len(operands) >= 2:
            property_name = operands[-1]
            if isinstance(property_name, str):
                properties = self._resources.get("Properties")
                if isinstance(properties, dict):
                    value = properties.get(property_name.lstrip("/"))
                    if isinstance(value, dict):
                        actual_text = self._decode_actual_text(value.get("ActualText"))
        self._marked_content.append(
            _MarkedText(actual_text=actual_text, skipped_artifact=bool(self._artifact_depth))
        )

    def _inside_actual_text(self) -> bool:
        return any(frame.actual_text is not None for frame in self._marked_content)

    def _text_suppressed(self) -> bool:
        """True when the current run must not reach the output buffer."""
        return (
            bool(self._oc_hidden_depth or self._artifact_depth)
            or self._inside_actual_text()
        )

    def _top_gs(self) -> dict[str, str | None]:
        return self._gs_stack[-1]

    def _set_colorspace_name(self, name_obj: Any, *, nonstroking: bool) -> None:
        if not isinstance(name_obj, str):
            return
        key = "nonstroking_cs" if nonstroking else "stroking_cs"
        self._top_gs()[key] = name_obj.lstrip("/")

    def _color_components_arity(self, stroking: bool) -> int:
        """Operand count for sc/SC (PDF) given current colorspace name on the stack."""
        key = "stroking_cs" if stroking else "nonstroking_cs"
        raw = self._top_gs().get(key) or "DeviceGray"
        cs = raw.replace("/", "").split("#")[0]

        if cs in ("DeviceGray", "Indexed"):
            return 1
        if cs in ("DeviceRGB", "CalRGB", "Lab"):
            return 3
        if cs in ("DeviceCMYK", "CalCMYK"):
            return 4
        if cs == "Pattern":
            return 1
        if cs.startswith("ICCBased"):
            return 3
        return 1

    def best_effort_extract_text(self) -> str:
        """Robust fallback: extract all strings/hex-strings regardless of BT/ET state.

        This method tokenizes the stream and collects all literal and hex strings
        found, including those nested in arrays (useful for partially broken TJ).
        It bypasses operator arity checks and text state (BT/ET) to maximize
        recovery from malformed or complex streams.
        With artifact filtering enabled, only recognized show operators are
        recovered, retaining marked-content visibility instead of raw strings.
        """
        if self._skip_artifacts:
            # Recover recognized show operators outside BT/ET while retaining
            # marked-content visibility. Raw-string recovery would revive artifacts.
            self._recover_text = True
            try:
                return self.extract_text()
            except PdfResourceLimitException:
                raise
            except CONTENT_PARSER_RECOVERABLE:
                return ""
            finally:
                self._recover_text = False
        self._buffer = []
        try:
            for token in self._tokenize():
                if isinstance(token, bytes):
                    # Literal or Hex string
                    self._buffer.append(self._decode_bytes(token))
                elif isinstance(token, list):
                    # Array (could contain strings for TJ)
                    for item in token:
                        if isinstance(item, bytes):
                            self._buffer.append(self._decode_bytes(item))
                        elif isinstance(item, (int, float)) and item < -200:
                            self._buffer.append(" ")
        except PdfResourceLimitException:
            raise
        except CONTENT_PARSER_RECOVERABLE:
            return ""

        return "".join(self._buffer).strip()

    # ---------------------------------------------------------------------
    # Internal helpers
    # ---------------------------------------------------------------------
    def _separate_from_previous_show(self) -> None:
        """Put a line break or a space before text, or nothing at all.

        Decided where the text is shown rather than where the position moved,
        because a move only matters once something is drawn after it -- and the
        answer depends on the baseline it was drawn at, which is what tells a
        new line from a shift along the current one.
        """
        if self._force_break:
            if self._buffer:
                self._buffer.append("\n")
        elif self._last_shown_y is None:
            pass
        elif abs(self._text_y - self._last_shown_y) > 1e-6:
            self._buffer.append("\n")
        elif self._pending_move:
            # Same baseline, so the move was along the line -- unless it did not
            # advance along it. A move back to where the last string started, or
            # behind it, puts this text *over* that text rather than after it,
            # and a space would read as two words side by side.
            if (
                self._last_shown_x is not None
                and self._text_x <= self._last_shown_x + 1e-6
            ):
                self._buffer.append("\n")
            else:
                self._buffer.append(" ")
        self._pending_move = False
        self._force_break = False
        self._last_shown_y = self._text_y
        self._last_shown_x = self._text_x

    def _move_text_position(self, op: str, ops: list[Any]) -> bool:
        """Apply a text-positioning operator; True if it began a new line.

        Only the vertical translation is tracked, which is what decides the
        question: ``Td`` moves relative to the start of the current line, ``TD``
        does that and sets the leading, ``T*`` steps down by the leading, and
        ``Tm`` replaces the matrix outright. A rotated ``Tm`` makes the
        translation an approximation of the baseline; a line break is still the
        right reading of it changing.
        """
        previous = self._text_y
        previous_x = self._text_x
        if op == "Tm":
            self._text_y = float(ops[5]) if len(ops) >= 6 and isinstance(
                ops[5], (int, float)
            ) else previous
            self._text_x = float(ops[4]) if len(ops) >= 5 and isinstance(
                ops[4], (int, float)
            ) else previous_x
        elif op == "T*":
            # Back to the start of the line, one leading down -- and the start of
            # the line is exactly what is tracked, so there is nothing to set.
            self._text_y = previous - self._leading
        elif len(ops) >= 2 and isinstance(ops[1], (int, float)):
            if op == "TD":
                self._leading = -float(ops[1])
            self._text_y = previous + float(ops[1])
            if isinstance(ops[0], (int, float)):
                # 9.4.2: Td and TD offset the current *line* matrix, so they
                # accumulate rather than being absolute.
                self._text_x = previous_x + float(ops[0])
        return (
            abs(self._text_y - previous) > 1e-6
            or abs(self._text_x - previous_x) > 1e-6
        )

    def _handle_operator(self, op: str, ops: list[Any]) -> None:
        if op == "BT":
            self._begin_text_object()
            self._in_text = True
            return
        if op == "ET":
            self._in_text = False
            return

        # Strict mode: only process if in text object
        if not self._in_text and not self._recover_text:
            return

        if op == "TL":
            if ops and isinstance(ops[0], (int, float)):
                self._leading = float(ops[0])
            return

        if op in {"Tc", "Tw", "Tz", "Ts", "d0", "d1"}:
            return

        if op == "Tr":
            # Text rendering mode: 0=visible (default), 3=invisible but searchable
            # ISO 32000-1 9.3.6
            if ops and isinstance(ops[0], (int, float)):
                self._rendering_mode = int(ops[0])
            return

        if op == "Tf":
            # ops: [font_name (name), font_size (number)]
            font_name = ops[0]
            # Remove leading slash if present (it should be a name object, usually str)
            if isinstance(font_name, str) and font_name.startswith("/"):
                font_name = font_name[1:]

            font_key = str(font_name)
            self._current_font = self._font_resource(font_key)
            if len(ops) >= 2 and isinstance(ops[1], (int, float)):
                self._font_size = float(ops[1])
            self._prepare_font_maps()
            return

        if op in {"Td", "TD", "Tm", "T*"}:
            self._move_text_position(op, ops)
            self._pending_move = True
            return

        if op == "Tj":
            # ops: [bytes]
            if not ops:
                return
            self.showed_text = True
            raw = ops[0]
            if isinstance(raw, bytes) and raw:
                self._note_visible_text()
            self._note_glyph_widths_from_bytes(raw)
            if not self._text_suppressed():
                self._emit_text(raw)
            return

        if op == "TJ":
            # ops: [list]
            if not ops:
                return
            array = ops[0]
            if not isinstance(array, list):
                return
            self.showed_text = True

            for element in array:
                if isinstance(element, bytes):
                    if element:
                        self._note_visible_text()
                    self._note_glyph_widths_from_bytes(element)
                    if not self._text_suppressed():
                        self._emit_text(element)
                elif isinstance(element, (int, float)):
                    # TJ numbers: thousandths of a text space unit; large negative
                    # gaps often separate words — compare to last glyph width.
                    #
                    # Unless the words are already separated. A justified line
                    # holds both a space *and* a displacement at every gap --
                    # the space is the text, the displacement is the slack that
                    # spreads the line (and in a composite font a displacement
                    # is the only way to spread it, since /Tw cannot reach a
                    # two-byte code). Counting both reads one space as two,
                    # which is what pdfminer.six does with such a line and
                    # pdfium does not. A gap that follows a space needs no
                    # second one: the word boundary is already there.
                    adj = float(element)
                    if adj < 0:
                        lw = max(self._last_glyph_width, 1)
                        separated = bool(self._buffer) and self._buffer[-1].endswith(
                            (" ", "\n")
                        )
                        if (
                            not self._text_suppressed()
                            and not separated
                            and -adj > max(100.0, 0.3 * float(lw))
                        ):
                            self._emit_gap()
            return

        if op in {"'", '"'}:
            # Both step down one line and then show: the quote operators are
            # T* with a string, and the double-quote form sets the spacing too.
            self._move_text_position("T*", [])
            self._pending_move = True
            if ops:
                self.showed_text = True
                if isinstance(ops[-1], bytes) and ops[-1]:
                    self._note_visible_text()
            if ops and not self._text_suppressed():
                self._emit_text(ops[-1])
            return

    def _emit_text(self, raw: bytes) -> None:
        """Append a show operand with the separators implied by its position."""
        self._separate_from_previous_show()
        self._buffer.append(self._decode_bytes(raw))

    def _emit_gap(self) -> None:
        """Append the word gap implied by a TJ adjustment."""
        self._buffer.append(" ")

    def _begin_text_object(self) -> None:
        """``BT``: start the text matrix at the identity, and nothing else.

        ISO 32000-1 9.4.1 gives ``BT`` two jobs -- the text matrix and the text
        *line* matrix -- and 9.3.1 puts everything else a text object uses in
        the **graphics** state: the font and its size, ``Tc``, ``Tw``, ``Tz``,
        ``TL``, ``Tr``, ``Ts``. Those outlive a text object, so a page that
        selects a font once and then opens a text object per line still has its
        font in the second one. Clearing them here read that page's text with
        no font at all, dropping every character its encoding was needed for.

        Where text was last *shown* is not reset either: a page built one text
        object per line has a ``BT`` between every pair of them, and the
        question a separator answers is whether this text is on the same line
        as the text before it -- not whether it is in the same text object.
        """
        self._text_x = 0.0
        self._text_y = 0.0
        self._pending_move = False

    def _load_cid_widths(self, w_obj: Any) -> dict[int, int]:
        """Parse a CIDFont /W array into code -> width (thousandths)."""
        return load_cid_widths(w_obj, budget=self._budget)

    def _load_simple_widths(self, font: dict[str, Any]) -> dict[int, int]:
        out: dict[int, int] = {}
        first = font.get("FirstChar")
        widths = font.get("Widths")
        if not isinstance(widths, list) or not isinstance(first, (int, float)):
            return out
        base = int(first)
        for idx, w in enumerate(widths):
            if isinstance(w, (int, float)):
                out[base + idx] = int(w)
        return out

    def _font_resource(self, font_key: str) -> dict | None:
        """The font dictionary *font_key* names, or ``None``.

        A damaged file may hold anything where a resource dictionary or a font
        belongs -- a number, a string, a dangling reference. None of it is a
        font, and none of it should stop the page's text being read: without
        metrics the text still comes out, which is what every reference reader
        does with such a page. This is the only place ``_current_font`` is set,
        so everything downstream may take it for a dictionary or ``None``.
        """
        resources = self._resources if isinstance(self._resources, dict) else {}
        fonts = resources.get("Font")
        if not isinstance(fonts, dict):
            return None
        font = fonts.get(font_key)
        return font if isinstance(font, dict) else None

    def _apply_metrics_from_font(self) -> None:
        """Populate width tables from font dict (simple, Type0 / CID)."""
        self._widths_by_code = None
        self._width_fn = None
        self._default_glyph_width = 1000
        self._is_cid_identity = False
        if not self._current_font:
            return
        st = self._current_font.get("Subtype")
        enc = self._current_font.get("Encoding")
        enc_s = (enc if isinstance(enc, str) else "").replace("/", "")

        if st == "Type0":
            desc = self._current_font.get("DescendantFonts")
            cid: dict[str, Any] | None = None
            if isinstance(desc, list) and desc and isinstance(desc[0], dict):
                cid = desc[0]
            if cid:
                dw = cid.get("DW", 1000)
                if isinstance(dw, (int, float)):
                    self._default_glyph_width = int(dw)
                w_entry = cid.get("W")
                self._widths_by_code = self._load_cid_widths(w_entry)
                if enc_s in ("Identity-H", "Identity-V"):
                    self._is_cid_identity = True
            return

        wmap = self._load_simple_widths(self._current_font)
        base = self._current_font.get("BaseFont")
        if wmap:
            # The font answered for itself, which is the first word on it.
            self._widths_by_code = wmap
            dw = self._current_font.get("MissingWidth", 1000)
            if isinstance(dw, (int, float)):
                self._default_glyph_width = int(dw)
        elif isinstance(base, str):
            # No /Widths, which is how a Standard 14 font is usually written:
            # its metrics are the reader's to know. Guessing 1000 for every
            # glyph made the word-gap threshold about four times too wide, so a
            # TJ array's ordinary word spacing was read as kerning and the words
            # ran together.
            from .text_metrics import substitute_width_fn

            self._width_fn = substitute_width_fn(base.lstrip("/"))

    def _note_glyph_widths_from_bytes(self, data: Any) -> None:
        if not isinstance(data, bytes) or not data:
            return
        wtable = self._widths_by_code
        if self._embedded_encoding_map is not None:
            for _offset, _length, cid in self._embedded_encoding_units(data):
                self._last_glyph_width = (
                    wtable.get(cid, self._default_glyph_width)
                    if wtable is not None and cid is not None
                    else self._default_glyph_width
                )
            return
        if self._predefined_encoding is not None:
            for _offset, _length, cid in self._predefined_encoding.decode_units(
                data,
                budget=self._budget,
            ):
                if cid is None:
                    self._last_glyph_width = self._default_glyph_width
                else:
                    self._last_glyph_width = (
                        wtable.get(cid, self._default_glyph_width)
                        if wtable
                        else self._default_glyph_width
                    )
            return
        if self._predefined_cmap is not None:
            for _offset, _length, cid, _text in self._predefined_cmap.decode_units(
                data,
                budget=self._budget,
            ):
                if cid is None:
                    self._last_glyph_width = self._default_glyph_width
                else:
                    self._last_glyph_width = (
                        wtable.get(cid, self._default_glyph_width)
                        if wtable
                        else self._default_glyph_width
                    )
            return
        if self._is_cid_identity:
            i = 0
            while i + 1 < len(data):
                cid = int.from_bytes(data[i : i + 2], "big")
                w = (
                    wtable.get(cid, self._default_glyph_width)
                    if wtable
                    else self._default_glyph_width
                )
                self._last_glyph_width = w
                i += 2
            if i < len(data):
                b = data[i]
                w = (
                    wtable.get(b, self._default_glyph_width)
                    if wtable
                    else self._default_glyph_width
                )
                self._last_glyph_width = w
            return
        if wtable:
            for b in data:
                self._last_glyph_width = wtable.get(b, self._default_glyph_width)
        elif self._width_fn is not None:
            for b in data:
                self._last_glyph_width = int(self._width_fn(b))
        else:
            self._last_glyph_width = self._default_glyph_width

    def _embedded_encoding_units(
        self,
        data: bytes,
    ) -> list[tuple[int, int, int | None]]:
        """Tokenize bytes with the current embedded Encoding CMap."""
        mapping = self._embedded_encoding_map
        if mapping is None:
            return []
        spaces_by_length: dict[int, list[tuple[int, int]]] = {}
        for low, high in self._embedded_encoding_codespaces:
            spaces_by_length.setdefault(len(low), []).append(
                (int.from_bytes(low, "big"), int.from_bytes(high, "big"))
            )
        units: list[tuple[int, int, int | None]] = []
        offset = 0
        if spaces_by_length:
            lengths = sorted(spaces_by_length)
            while offset < len(data):
                matched: bytes | None = None
                for length in lengths:
                    if offset + length > len(data):
                        continue
                    candidate = data[offset : offset + length]
                    value = int.from_bytes(candidate, "big")
                    if any(
                        low <= value <= high
                        for low, high in spaces_by_length[length]
                    ):
                        matched = candidate
                        break
                take = len(matched) if matched is not None else 1
                cid = mapping.get(matched) if matched is not None else None
                self._budget.check(
                    len(units) + 1,
                    "max_container_items",
                    "embedded Encoding CMap decoded units",
                )
                units.append((offset, take, cid))
                offset += take
            return units

        lengths = sorted(self._embedded_encoding_lengths, reverse=True)
        minimum_length = lengths[-1] if lengths else 1
        while offset < len(data):
            matched: bytes | None = None
            for length in lengths:
                if offset + length > len(data):
                    continue
                candidate = data[offset : offset + length]
                if candidate in mapping:
                    matched = candidate
                    break
            take = (
                len(matched)
                if matched is not None
                else min(minimum_length, len(data) - offset)
            )
            self._budget.check(
                len(units) + 1,
                "max_container_items",
                "embedded Encoding CMap decoded units",
            )
            units.append(
                (offset, take, mapping.get(matched) if matched is not None else None)
            )
            offset += take
        return units

    def _prepare_font_maps(self) -> None:
        if not self._current_font:
            return

        self._font_encoding_map = None
        self._to_unicode_map = None
        self._predefined_cmap = None
        self._predefined_encoding = None
        self._embedded_encoding_map = None
        self._embedded_encoding_lengths = ()
        self._embedded_encoding_codespaces = ()
        self._opaque_composite = False
        self._apply_metrics_from_font()

        subtype = self._current_font.get("Subtype")
        encoding = self._current_font.get("Encoding")

        # 1. ToUnicode CMap (High Priority)
        to_unicode = self._current_font.get("ToUnicode")
        if to_unicode:
            # If it's a reference, follow it (simple_pdf handles this in resources extraction usually,
            # but let's be safe if it's raw bytes or a stream object)
            cmap_bytes = b""
            if isinstance(to_unicode, bytes):
                cmap_bytes = to_unicode
            elif isinstance(to_unicode, dict):
                content = to_unicode.get("content")
                if isinstance(content, (bytes, bytearray)):
                    cmap_bytes = bytes(content)
            elif hasattr(to_unicode, "content"):
                cmap_bytes = to_unicode.content

            if cmap_bytes:
                self._to_unicode_map = self._parse_to_unicode(cmap_bytes)
                if self._to_unicode_map and subtype != "Type0":
                    self._font_encoding_map = None
                    return

        if subtype == "Type0":
            if isinstance(encoding, str):
                descendants = self._current_font.get("DescendantFonts")
                cid_font = (
                    descendants[0]
                    if isinstance(descendants, list)
                    and descendants
                    and isinstance(descendants[0], dict)
                    else None
                )
                collection = character_collection(
                    cid_font.get("CIDSystemInfo") if cid_font else None
                )
                if self._to_unicode_map:
                    self._predefined_encoding = resolve_predefined_cmap_encoding(
                        encoding,
                        collection,
                        budget=self._budget,
                    )
                    if (
                        self._predefined_encoding is None
                        and encoding.lstrip("/") in supported_cmap_names()
                    ):
                        self._to_unicode_map = None
                        self._opaque_composite = True
                        return
                else:
                    self._predefined_cmap = resolve_predefined_cmap(
                        encoding,
                        collection,
                        budget=self._budget,
                    )
            elif isinstance(encoding, dict):
                encoding_content = encoding.get("content")
                if isinstance(encoding_content, (bytes, bytearray)):
                    cmap, lengths = parse_encoding_cmap(
                        bytes(encoding_content),
                        budget=self._budget,
                    )
                    if cmap:
                        self._embedded_encoding_map = cmap
                        self._embedded_encoding_lengths = tuple(lengths)
                        self._embedded_encoding_codespaces = (
                            parse_encoding_cmap_codespaces(
                                bytes(encoding_content),
                                budget=self._budget,
                            )
                        )
                if self._to_unicode_map and self._embedded_encoding_map is None:
                    self._to_unicode_map = None
                    self._opaque_composite = True
                    return
            if self._to_unicode_map:
                if self._predefined_encoding is None and not self._is_cid_identity:
                    self._opaque_composite = True
                return
            if self._predefined_cmap is not None or self._is_cid_identity:
                return
            self._opaque_composite = True
            return

        # 2. Encoding Registry (Simple / Base Fonts)
        enc = self._current_font.get("Encoding")
        base_enc = None
        differences = None

        if isinstance(enc, dict):
            # Encoding dictionary with /Differences
            base_enc = enc.get("BaseEncoding")
            differences = enc.get("Differences")
        elif isinstance(enc, str):
            base_enc = enc

        # Default maps for standard encodings
        if base_enc == "WinAnsiEncoding":
            self._font_encoding_map = {
                i: codecs.decode(bytes([i]), "cp1252", errors="replace")
                for i in range(256)
            }
        elif base_enc == "MacRomanEncoding":
            self._font_encoding_map = {
                i: codecs.decode(bytes([i]), "mac_roman", errors="replace")
                for i in range(256)
            }
        elif base_enc == "StandardEncoding":
            # StandardEncoding is roughly latin1 but with some differences in PDF
            # For simplicity, we use latin1 as a baseline
            self._font_encoding_map = {
                i: codecs.decode(bytes([i]), "latin1", errors="replace")
                for i in range(256)
            }
        elif base_enc == "PDFDocEncoding":
            # PDFDocEncoding is used for strings in dictionaries, but sometimes in fonts too
            self._font_encoding_map = {
                i: codecs.decode(bytes([i]), "latin1", errors="replace")
                for i in range(256)
            }
        else:
            # Fallback to Latin-1 or Standard Encoding heuristic
            self._font_encoding_map = {
                i: bytes([i]).decode("latin1", errors="ignore") for i in range(256)
            }

        # Apply /Differences if present
        if differences and isinstance(differences, list):
            # Format: [CODE name1 name2 CODE name3 ...]
            curr_code = 0
            for item in differences:
                if isinstance(item, (int, float)):
                    curr_code = int(item)
                elif isinstance(item, str):
                    glyph_name = item.lstrip("/")
                    # Map common glyph names to Unicode
                    unicode_char = self._map_glyph_to_unicode(glyph_name)
                    if unicode_char:
                        self._font_encoding_map[curr_code] = unicode_char
                    curr_code += 1

    def _map_glyph_to_unicode(self, name: str) -> str | None:
        """Map a PDF glyph name to Unicode via the Adobe Glyph List algorithm.

        Handles the full Adobe Glyph List plus the algorithmic ``uniXXXX`` /
        ``uXXXX`` forms, ligature (underscore) and variant (period) components.
        """
        if len(name) == 1:
            return name
        from .agl import glyph_name_to_unicode

        return glyph_name_to_unicode(name)

    def _decode_bytes(self, data: bytes) -> str:
        if not isinstance(data, bytes):
            return ""

        if self._to_unicode_map:
            if self._embedded_encoding_map is not None:
                return "".join(
                    self._to_unicode_map.get(
                        data[offset : offset + length],
                        "\ufffd",
                    )
                    if cid is not None
                    else "\ufffd"
                    for offset, length, cid in self._embedded_encoding_units(data)
                )
            if self._predefined_encoding is not None:
                return "".join(
                    self._to_unicode_map.get(
                        data[offset : offset + length],
                        "\ufffd",
                    )
                    if cid is not None
                    else "\ufffd"
                    for offset, length, cid in self._predefined_encoding.decode_units(
                        data,
                        budget=self._budget,
                    )
                )
            if self._is_cid_identity:
                return "".join(
                    self._to_unicode_map.get(data[i : i + 2], "\ufffd")
                    if len(data[i : i + 2]) == 2
                    else "\ufffd"
                    for i in range(0, len(data), 2)
                )

            out: list[str] = []
            i = 0
            lengths = sorted(
                {len(key) for key in self._to_unicode_map if key},
                reverse=True,
            )
            minimum_length = lengths[-1] if lengths else 1

            while i < len(data):
                matched = None
                # Greedy match longest key
                for key_len in lengths:
                    if i + key_len > len(data):
                        continue
                    chunk = data[i : i + key_len]
                    if chunk in self._to_unicode_map:
                        matched = self._to_unicode_map[chunk]
                        i += key_len
                        break
                if matched is None:
                    out.append("\ufffd")
                    i += min(minimum_length, len(data) - i)
                else:
                    out.append(matched)
            return "".join(out)

        if self._predefined_cmap is not None:
            return "".join(
                text if text is not None else "\ufffd"
                for _offset, _length, _cid, text
                in self._predefined_cmap.decode_units(data, budget=self._budget)
            )

        if self._is_cid_identity and not self._to_unicode_map:
            out: list[str] = []
            j = 0
            while j + 1 < len(data):
                code = int.from_bytes(data[j : j + 2], "big")
                try:
                    out.append(chr(code))
                except ValueError:
                    out.append("\ufffd")
                j += 2
            if j < len(data):
                out.append(
                    bytes([data[j]]).decode("latin1", errors="replace"),
                )
            return "".join(out)

        if self._font_encoding_map:
            parts: list[str] = []
            for b in data:
                ch = self._font_encoding_map.get(b)
                if ch:
                    parts.append(ch)
                else:
                    parts.append(bytes([b]).decode("latin1", errors="replace"))
            return "".join(parts)

        if self._opaque_composite:
            return "\ufffd" if data else ""

        return data.decode("utf-8", errors="ignore")

    def _parse_to_unicode(self, cmap_bytes: bytes) -> dict[bytes, str]:
        return parse_to_unicode_cmap(cmap_bytes, budget=self._budget)

    # ---------------------------------------------------------------------
    # Tokenizer
    # ---------------------------------------------------------------------
    def _count_token(self) -> None:
        self._token_count += 1
        self._budget.check(
            self._token_count,
            "max_content_tokens",
            "PDF content stream tokens",
        )

    def _check_nesting(self, depth: int, context: str) -> None:
        self._budget.check(depth, "max_nesting_depth", context)

    def _check_container_items(self, count: int, context: str) -> None:
        self._budget.check(count, "max_container_items", context)

    def _skip_ws(self):
        while self._pos < self._len and self._text[self._pos] in self.WHITESPACE:
            self._pos += 1

    def _tokenize(self) -> Iterator[Any]:
        self._pos = 0
        self._token_count = 0
        while self._pos < self._len:
            self._skip_ws()
            if self._pos >= self._len:
                break

            ch = self._text[self._pos]

            if ch == "%":
                # Comment
                while self._pos < self._len and self._text[self._pos] not in "\r\n":
                    self._pos += 1
                continue

            if ch == "(":
                token = self._read_string()
                self._count_token()
                yield token
                continue

            if ch == "<":
                if self._pos + 1 < self._len and self._text[self._pos + 1] == "<":
                    # Dict start << (yield as operator or separate tokens?)
                    # For text parser, usually we don't care about dicts inside text?
                    # But ToUnicode map parsing might need it?
                    # ToUnicode parsing is done separately on the stream.
                    # Here we are parsing content stream. << could be inline image dict.
                    self._pos += 2
                    self._count_token()
                    yield "<<"
                    continue
                token = self._read_hex_string()
                self._count_token()
                yield token
                continue

            if ch == ">":
                if self._pos + 1 < self._len and self._text[self._pos + 1] == ">":
                    self._pos += 2
                    self._count_token()
                    yield ">>"
                    continue
                self._pos += 1
                continue  # Unexpected >

            if ch == "[":
                yield self._read_array(1)
                continue

            if ch == "]":
                # Should not happen if _read_array consumes it, but robustness
                self._pos += 1
                continue

            if ch == "/":
                token = self._read_name()
                self._count_token()
                yield token
                continue

            # Number or Operator
            token = self._read_number_or_operator()
            self._count_token()
            yield token
            if token == "BI":
                yield from self._read_inline_image()

    def _show_form_xobject(self, operand: Any) -> None:
        """Read the text a ``Do``-ed form XObject shows.

        A form is part of the page it is drawn on -- the renderer walks into
        one, and so must whatever is reading the page's text. Headers, footers,
        stamps and anything a layout tool reuses live in forms, and skipping
        them read those pages as blank.

        The form's own ``/Resources`` govern inside it (ISO 32000-1 8.10.1),
        falling back to the page's when it declares none.
        """
        if self._artifact_depth or self._oc_hidden_depth:
            return
        if self._form_depth >= _MAX_FORM_DEPTH:
            return
        name = str(operand).lstrip("/")
        xobjects = self._resources.get("XObject")
        form = xobjects.get(name) if isinstance(xobjects, dict) else None
        if not isinstance(form, dict) or form.get("Subtype") != "Form":
            return
        content = form.get("content")
        if not isinstance(content, (bytes, bytearray)):
            return
        # 8.10.1: a form's /Resources should be a complete set, and where it is
        # absent -- or empty, which older writers use to mean the same -- the
        # page's stand in.
        resources = form.get("Resources")
        nested = ContentStreamParser(
            bytes(content),
            resources if isinstance(resources, dict) and resources else self._resources,
            budget=self._budget,
            hidden_oc_names=self._hidden_oc_names,
            skip_artifacts=self._skip_artifacts,
        )
        nested._form_depth = self._form_depth + 1
        text = nested.extract_text()
        if self._skip_artifacts:
            self.showed_text |= nested.showed_text
            if nested._skipped_artifacts:
                self._note_skipped_artifact()
        if not text:
            return
        if self._skip_artifacts:
            self._note_visible_text()
            if self._inside_actual_text():
                return
        if self._buffer:
            self._buffer.append("\n")
        self._buffer.append(text)
        # The form's text was placed by a matrix of its own, so the next thing
        # the page shows is on no line of ours: it starts a new one. Saying
        # "nothing has been shown yet" instead ran the two together with no
        # separator at all.
        self._last_shown_y = None
        self._last_shown_x = None
        self._force_break = True

    def _read_inline_image(self) -> Iterator[Any]:
        """Lex a ``BI`` image as one thing and yield it with its ``EI``.

        The samples between ``ID`` and ``EI`` are not tokens (ISO 32000-1
        8.9.7): lexed as if they were, a photograph's bytes spell operators
        nobody wrote and open strings that close nowhere, so everything drawn
        after the image is lost. They arrive here as a single
        :class:`~.inline_image.InlineImage` operand instead, which is also all
        a caller needs to paint it.
        """
        from .inline_image import scan_inline_image

        image, self._pos = scan_inline_image(
            self._text, self._pos, limits=self._limits
        )
        if image is None:
            # A dictionary we could not read. The position is wherever it
            # stopped parsing, so carry on lexing rather than lose the page.
            return
        self._count_token()
        yield image
        self._count_token()
        yield "EI"

    def _read_string(self) -> bytes:
        # Assumes at "("
        self._pos += 1
        depth = 1
        self._check_nesting(depth, "PDF content string nesting")
        acc = bytearray()

        while self._pos < self._len and depth > 0:
            c = self._text[self._pos]
            if c == "\\":
                self._pos += 1
                if self._pos >= self._len:
                    break
                esc = self._text[self._pos]
                if esc == "n":
                    acc.append(10)  # \n
                elif esc == "r":
                    acc.append(13)  # \r
                elif esc == "t":
                    acc.append(9)  # \t
                elif esc == "b":
                    acc.append(8)  # \b
                elif esc == "f":
                    acc.append(12)  # \f
                elif esc == "(":
                    acc.append(40)
                elif esc == ")":
                    acc.append(41)
                elif esc == "\\":
                    acc.append(92)
                elif esc.isdigit():
                    # Octal
                    octal = esc
                    # check next 2 chars
                    for _ in range(2):
                        if (
                            self._pos + 1 < self._len
                            and self._text[self._pos + 1].isdigit()
                        ):
                            self._pos += 1
                            octal += self._text[self._pos]
                    acc.append(int(octal, 8))
                else:
                    acc.append(ord(esc))
            elif c == "(":
                depth += 1
                self._check_nesting(depth, "PDF content string nesting")
                acc.append(ord(c))
            elif c == ")":
                depth -= 1
                if depth > 0:
                    acc.append(ord(c))
            else:
                acc.append(ord(c))
            self._pos += 1

        return bytes(acc)

    def _read_hex_string(self) -> bytes:
        # Assumes at "<"
        self._pos += 1
        acc = []
        while self._pos < self._len:
            c = self._text[self._pos]
            if c == ">":
                self._pos += 1
                break
            if c in self.WHITESPACE:
                self._pos += 1
                continue
            acc.append(c)
            self._pos += 1

        hex_str = "".join(acc)
        if len(hex_str) % 2 == 1:
            hex_str += "0"
        try:
            return bytes.fromhex(hex_str)
        except ValueError:
            return b""

    def _read_array(self, depth: int) -> list[Any]:
        # Assumes at "["; returns list of tokens inside
        self._check_nesting(depth, "PDF content array nesting")
        self._count_token()
        self._pos += 1
        arr = []
        while self._pos < self._len:
            self._skip_ws()
            if self._pos >= self._len:
                break
            if self._text[self._pos] == "]":
                self._pos += 1
                break

            # Recursively read one token
            # But since we flattened _tokenize, we need a way to read ONE token.
            # We can replicate checks or extract a _read_next_token helper.
            # Let's verify what types are allowed in array. Integers, floats, strings, names.
            # Arrays can be nested? Yes.

            ch = self._text[self._pos]
            token = None
            if ch == "(":
                token = self._read_string()
            elif ch == "<":
                if self._pos + 1 < self._len and self._text[self._pos + 1] == "<":
                    self._pos += 2
                    token = "<<"
                else:
                    token = self._read_hex_string()
            elif ch == "[":
                token = self._read_array(depth + 1)
            elif ch == "/":
                token = self._read_name()
            elif ch in "%]":
                # % comment, ] end
                if ch == "%":
                    # skip comment
                    while self._pos < self._len and self._text[self._pos] not in "\r\n":
                        self._pos += 1
                    continue
                # if ] should have handled by loop check.
                pass
            elif ch == ">":
                self._pos += (
                    2
                    if self._pos + 1 < self._len
                    and self._text[self._pos + 1] == ">"
                    else 1
                )
                token = ">>"
            else:
                token = self._read_number_or_operator()

            if token is not None:
                if ch != "[":
                    self._count_token()
                self._check_container_items(
                    len(arr) + 1,
                    "PDF content array items",
                )
                arr.append(token)

        return arr

    def _read_name(self) -> str:
        # Assumes at "/"
        start = self._pos
        self._pos += 1
        while (
            self._pos < self._len
            and self._text[self._pos] not in self.WHITESPACE + self.DELIMITERS
        ):
            self._pos += 1
        # Include / or not? PDF spec says name object includes /.
        # But for 'Tf' lookups we often strip it.
        # Let's keep / to be correct token.
        return self._text[start : self._pos]

    def _read_number_or_operator(self) -> int | float | str:
        start = self._pos
        while (
            self._pos < self._len
            and self._text[self._pos] not in self.WHITESPACE + self.DELIMITERS
        ):
            self._pos += 1

        chunk = self._text[start : self._pos]
        try:
            if "." in chunk:
                return float(chunk)
            return int(chunk)
        except ValueError:
            return chunk


def parse_image_placements_from_content(
    content: bytes,
    *,
    limits: PdfLoadLimits | None = None,
    budget: _LoadBudget | None = None,
) -> list[tuple[str, tuple[Decimal, ...]]]:
    """Parse PDF content stream and extract image placements (Do operator with matrix).

    Returns a list of (xobject_name, matrix) for each Do operator, where matrix
    is (a, b, c, d, e, f) in PDF order as Decimals. Affine composition uses
    :mod:`aspose_pdf.engine.pdf_matrix` so large translations are not rounded
    away during ``cm`` chaining. Callers coerce to ``float`` where
    needed for API surfaces.
    """
    if budget is None:
        resolved_limits = _coerce_limits(limits)
        active_budget = _LoadBudget(resolved_limits)
    else:
        if not isinstance(budget, _LoadBudget):
            raise TypeError("budget must be a _LoadBudget instance or None")
        if limits is not None and limits != budget.limits:
            raise ValueError("limits must match budget.limits")
        active_budget = budget
    active_budget.check(
        len(content),
        "max_content_stream_bytes",
        "image placement content stream bytes",
    )

    result: list[tuple[str, tuple[Decimal, ...]]] = []
    IDENTITY = identity_affine_decimal()
    token_count = 0

    def _count_token() -> None:
        nonlocal token_count
        token_count += 1
        active_budget.check(
            token_count,
            "max_content_tokens",
            "image placement content tokens",
        )

    def _check_nesting(depth: int, context: str) -> None:
        active_budget.check(depth, "max_nesting_depth", context)

    def _tokenize(data: bytes) -> Iterator[Any]:
        text = data.decode("latin1", errors="replace")
        i = 0
        n = len(text)
        ws = " \t\n\r\x0c"
        while i < n:
            while i < n and text[i] in ws:
                i += 1
            if i >= n:
                break
            if text[i] == "%":
                while i < n and text[i] not in "\r\n":
                    i += 1
                continue
            if text[i] == "/":
                start = i
                i += 1
                while i < n and text[i] not in ws + "()<>[]{}/%":
                    i += 1
                _count_token()
                yield text[start:i]
                continue
            if text[i] == "(":
                i += 1
                depth = 1
                _count_token()
                _check_nesting(depth, "image placement string nesting")
                while i < n and depth > 0:
                    if text[i] == "\\" and i + 1 < n:
                        i += 2
                        continue
                    if text[i] == "(":
                        depth += 1
                        _check_nesting(depth, "image placement string nesting")
                    elif text[i] == ")":
                        depth -= 1
                    i += 1
                continue
            if text[i] == ")":
                i += 1
                continue
            if text[i] == "<":
                if i + 1 < n and text[i + 1] == "<":
                    i += 2
                    depth = 1
                    _count_token()
                    _check_nesting(depth, "image placement dictionary nesting")
                    while i < n and depth > 0:
                        if text[i] == "(":
                            i += 1
                            while i < n:
                                if text[i] == "\\" and i + 1 < n:
                                    i += 2
                                    continue
                                if text[i] == ")":
                                    i += 1
                                    break
                                i += 1
                            continue
                        if i + 1 < n and text[i : i + 2] == "<<":
                            depth += 1
                            _check_nesting(
                                depth,
                                "image placement dictionary nesting",
                            )
                            i += 2
                            continue
                        if i + 1 < n and text[i : i + 2] == ">>":
                            depth -= 1
                            i += 2
                            continue
                        i += 1
                    continue
                i += 1
                _count_token()
                while i < n and text[i] != ">":
                    i += 1 if text[i] in ws else 2
                if i < n:
                    i += 1
                continue
            if text[i] == ">":
                i += 2 if i + 1 < n and text[i + 1] == ">" else 1
                continue
            if text[i] == "[":
                i += 1
                depth = 1
                _count_token()
                _check_nesting(depth, "image placement array nesting")
                while i < n and depth > 0:
                    if text[i] == "[":
                        depth += 1
                        _check_nesting(depth, "image placement array nesting")
                    elif text[i] == "]":
                        depth -= 1
                    i += 1
                continue
            if text[i] == "]":
                i += 1
                continue
            start = i
            while i < n and text[i] not in ws + "()<>[]{}/%":
                i += 1
            chunk = text[start:i]
            try:
                token = float(chunk) if "." in chunk else int(chunk)
            except ValueError:
                token = chunk
            _count_token()
            yield token

    ctm_stack: list[tuple[Decimal, ...]] = [IDENTITY]
    ctm: tuple[Decimal, ...] = IDENTITY
    recent: deque[Any] = deque(maxlen=6)

    for t in _tokenize(content):
        if t == "q":
            active_budget.check(
                len(ctm_stack) + 1,
                "max_container_items",
                "image placement graphics state stack items",
            )
            active_budget.check(
                len(ctm_stack) + 1,
                "max_nesting_depth",
                "image placement graphics state depth",
            )
            ctm_stack.append(ctm)
        elif t == "Q":
            if len(ctm_stack) > 1:
                ctm_stack.pop()
                ctm = ctm_stack[-1]
        elif t == "cm":
            if len(recent) == 6:
                vals_d: list[Decimal] = []
                for v in recent:
                    if isinstance(v, (int, float)):
                        vals_d.append(pdf_scalar_to_decimal(v))
                    else:
                        vals_d = []
                        break
                if len(vals_d) == 6:
                    ctm = multiply_pdf_affine(tuple(vals_d), ctm)
                    ctm_stack[-1] = ctm
        elif t == "Do":
            if recent:
                name = recent[-1]
                if isinstance(name, str):
                    name = name.lstrip("/")
                active_budget.check(
                    len(result) + 1,
                    "max_container_items",
                    "image placement results",
                )
                result.append((str(name), ctm))
        recent.append(t)

    return result
